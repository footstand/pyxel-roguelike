"""ゲームを自動で何度も遊び、難易度の目安 (クリア率など) を出すボット.

使い方 (リポジトリのルートで):
    uv run tools/bot.py                          # 今の設定で 300 回遊ぶ
    uv run tools/bot.py --runs 100 --seed 2
    uv run tools/bot.py --set game.DROP_CHANCE=0  # 設定値を差し替えて比べる
    uv run tools/bot.py --game DIR               # 別のフォルダにあるゲーム (古いコミットなど) を遊ぶ
    uv run tools/bot.py --style rush             # 敵を追わず、アイテムを拾ったら階段へ向かう
    uv run tools/bot.py --log logs/bot.jsonl     # プレイ記録を書く (全部のプレイを1ファイルに、"run" で区別する)

遊び方 (--style):
    explore (標準): 見える敵を追いかけて倒し、フロアを歩き回ってから階段へ向かう。人の遊び方に近い
    rush: 床のアイテムを拾ったら階段へ向かい、出会った敵だけ倒す

--set は "モジュール.名前=値" の形。from ... import で読み込まれた値は、
使う側のモジュールで差し替える (例: DROP_CHANCE は game.DROP_CHANCE)。

ボットはアイテムの場所を最初から知っているなど人と同じではないので、
数字そのものより、設定を変えたときの差を見るのに使う。
"""
import argparse
import ast
import importlib
import inspect
import json
import os
import random
import sys
from collections import Counter, deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 捨てる特性を選ぶときの優先度 (前ほど残す)
TRAIT_RANK = ["Drain", "Regen", "Keen", "Sharp", "Fury", "Spikes", "Dodge", "Feast"]
HEAL_AT = 0.4  # HP がこの割合以下になったら回復アイテムを使う
MID_FLOORS = range(4, 10)  # 中盤として HP の減り方を記録する階
MAX_ACTIONS = 30000  # 1回のプレイで行動する上限 (動けなくなったとき用)
# 素材で特性の段階を上げるのは、成功率がこれ以上のときだけ (人も、特性を失いやすい賭けはしないため)
RAISE_MIN_CHANCE = 0.5


class Bot:
    """1回のプレイ分の判断をする."""

    def __init__(self, game, items_module, last_floor, style="explore"):
        self.g = game
        self.style = style
        self.I = items_module
        self.last_floor = last_floor
        self.material = getattr(items_module, "MATERIAL", None)  # 素材がない古い版にも対応する
        self.ignored = []  # 自分で捨てたアイテム (拾いに行かない)
        self.target = None  # 追いかけている敵 (見えなくなっても倒すまで追う)
        self.heals_used = 0
        self.at_last_floor = None  # 最深階に着いたときの能力値
        self.lowest_hp = {}  # 階 -> その階で一番減ったときの HP の割合

    # --- 1ターンの行動 ---
    def play(self):
        g = self.g
        for _ in range(MAX_ACTIONS):
            if g.game_over or g.victory:
                return
            p = g.player
            ratio = p.hp / p.max_hp
            self.lowest_hp[g.floor] = min(ratio, self.lowest_hp.get(g.floor, ratio))
            if self.inventory_action():
                g.end_player_turn()
            elif self.attack():
                pass
            else:
                self.move()

    def attack(self):
        """隣の敵を攻撃する。隣に敵がいれば True."""
        g, p = self.g, self.g.player
        near = self.adjacent_enemies()
        if not near:
            return False
        target = min(near, key=lambda e: e.hp)
        if g.try_move(target.x - p.x, target.y - p.y):
            g.end_player_turn()
        return True

    def move(self):
        """目標に向かって1歩進む.

        explore: 見える敵 → アイテム → まだ見ていない所 → 階段 (最深階ではボス)
        rush: アイテム → 階段 (最深階ではボス)
        """
        g, p = self.g, self.g.player
        if g.floor == self.last_floor:
            self.record_last_floor()
        goals = set()
        target = None
        if self.style == "explore":
            target = self.chase_target()
            if target:
                goals = {(target.x, target.y)}
        if not goals and g.floor == self.last_floor:
            goals = {(e.x, e.y) for e in g.enemies if e.is_boss}
        if not goals and not p.inventory.is_full:
            goals = {(i.x, i.y) for i in g.floor_items if not any(i is x for x in self.ignored)}
        if not goals and self.style == "explore":
            goals = self.unexplored()
        goals.discard((p.x, p.y))
        if not goals and g.dungeon.stairs:
            if (p.x, p.y) == g.dungeon.stairs:
                g.try_descend()
                return
            goals = {g.dungeon.stairs}
        step = self.next_step(goals)
        if step is None and target:
            self.target = None  # 追う敵にたどり着けなければあきらめる (次のターンは別の目標へ)
        if step is None or g.try_move(*step):
            g.end_player_turn()  # 行き先がなければその場で待つ

    def inventory_action(self):
        """ターンを使うインベントリ操作を1つ行う。行ったら True."""
        g, p, I = self.g, self.g.player, self.I
        inv = p.inventory.items
        heals = sorted((i for i in inv if i.kind == I.HEAL), key=lambda i: i.value)
        if heals and p.hp <= p.max_hp * HEAL_AT:
            self.heals_used += 1
            return g.use(heals[0])
        if self.adjacent_enemies():
            return False  # 戦闘中は回復以外しない
        for item in inv:
            if item.kind in (I.ATK_UP, I.DEF_UP, I.MAX_HP_UP):
                return g.use(item)  # 草はすぐ食べる
        for kind, slot in ((I.WEAPON, "weapon"), (I.ARMOR, "armor")):
            gear = sorted((i for i in inv if i.kind == kind), key=self.score, reverse=True)
            if gear and getattr(p, slot) is not gear[0]:
                return g.use(gear[0])
            if len(gear) >= 2 and self.combine(gear[0], gear[1]):
                return True
        if self.material and self.use_materials():
            return True
        if p.inventory.is_full:
            return self.make_room()
        return False

    def use_materials(self):
        """装備中の装備に付けられる素材を合成し、Slime Gel が2つあれば Potion にする."""
        g, p, I = self.g, self.g.player, self.I
        inv = p.inventory.items
        for m in [i for i in inv if i.kind == self.material]:
            trait = I.MATERIAL_TRAITS[m.base_name]
            target = p.weapon if I.TRAITS[trait][0] == I.WEAPON else p.armor
            if not target:
                continue
            if trait in target.traits:
                # 段階は、成功率が RAISE_MIN_CHANCE 以上のときだけ上げる (段階がない古い版では何もしない)
                can_use = self.worth_raising(target, trait)
            else:
                can_use = len(target.traits) < I.MAX_TRAITS
            if can_use and g.combine(target, m):
                return True
        gels = [i for i in inv if i.base_name == "Slime Gel"]
        return len(gels) >= 2 and g.combine(gels[0], gels[1])

    def make_room(self):
        """バッグがいっぱいなら、Potion をまとめるか素材を1つ捨てる."""
        g, inv = self.g, self.g.player.inventory.items
        potions = [i for i in inv if i.base_name == "Potion"]
        if len(potions) >= 2 and g.combine(potions[0], potions[1]):
            return True
        for m in [i for i in inv if i.kind == self.material]:
            if g.drop(m):
                self.ignored.append(m)
                return True
        return False

    # --- 補助 ---
    def worth_raising(self, target, trait):
        """素材で特性の段階を上げるか。失敗すると特性が消えるので、成功率の低いときは上げない."""
        if not hasattr(self.I, "max_trait_level"):
            return False
        level = target.trait_level(trait)
        if level >= self.I.max_trait_level(trait):
            return False
        return importlib.import_module("crafting").stack_chance(trait, level + 1) >= RAISE_MIN_CHANCE

    def combine(self, a, b):
        g = self.g
        over = g.traits_over_limit(a, b) if hasattr(g, "traits_over_limit") else None
        if over:
            worst = max(over, key=TRAIT_RANK.index)
            return g.combine(a, b, discard=worst)
        return g.combine(a, b)

    @staticmethod
    def score(item):
        return item.value + 2 * len(getattr(item, "traits", []))

    def adjacent_enemies(self):
        p = self.g.player
        return [e for e in self.g.enemies if abs(e.x - p.x) + abs(e.y - p.y) == 1]

    def next_step(self, goals):
        """goals のどれかへの最短経路の1歩目 (dx, dy)。たどり着けなければ None."""
        g, p = self.g, self.g.player
        start = (p.x, p.y)
        prev = {start: start}  # マス -> 1つ前のマス (start は自分自身を指す)
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            if cur in goals:
                while prev[cur] != start:
                    cur = prev[cur]
                return cur[0] - p.x, cur[1] - p.y
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                nxt = (cur[0] + dx, cur[1] + dy)
                if nxt not in prev and g.dungeon.is_walkable(*nxt):
                    prev[nxt] = cur
                    queue.append(nxt)
        return None

    def chase_target(self):
        """追いかける敵。追っている敵が生きていればそのまま、いなければ見える敵から一番近いものを選ぶ.

        見える敵だけを目標にすると、壁で見えたり見えなくなったりする所で
        敵とアイテムの間を往復し続けることがあるので、一度選んだ敵は倒すまで追う。
        """
        g, p = self.g, self.g.player
        if any(e is self.target for e in g.enemies):  # 階を移ると敵のリストが入れ替わるので、前の階の敵は外れる
            return self.target
        visible = [e for e in g.enemies if (e.x, e.y) in g.visible]
        self.target = min(visible, key=lambda e: abs(e.x - p.x) + abs(e.y - p.y), default=None)
        return self.target

    def unexplored(self):
        """まだ見ていない、歩けるマス."""
        d = self.g.dungeon
        return {
            (x, y)
            for y in range(d.height)
            for x in range(d.width)
            if d.is_walkable(x, y) and (x, y) not in d.explored
        }

    def record_last_floor(self):
        if self.at_last_floor is None:
            p = self.g.player
            traits = sum(len(getattr(i, "traits", [])) for i in (p.weapon, p.armor) if i)
            self.at_last_floor = (p.level, p.atk, p.defense, p.max_hp, traits)


def run_recorder(file, run):
    """1回のプレイの出来事を、プレイの番号 "run" を付けて file に書く recorder."""
    def record(entry):
        extra = {"source": "bot"} if entry["event"] == "start" else {}
        file.write(json.dumps({"run": run, **entry, **extra}) + "\n")
    return record


def apply_patches(patches):
    for patch in patches:
        target, value = patch.split("=", 1)
        module, name = target.rsplit(".", 1)
        setattr(importlib.import_module(module), name, ast.literal_eval(value))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--game", default=ROOT, help="遊ぶゲームのフォルダ")
    parser.add_argument("--style", choices=["explore", "rush"], default="explore", help="遊び方")
    parser.add_argument("--set", action="append", default=[], metavar="MODULE.NAME=VALUE")
    parser.add_argument("--log", metavar="PATH", help="プレイ記録 (JSON Lines) を書くファイル")
    args = parser.parse_args()

    sys.path.insert(0, os.path.abspath(args.game))
    from config import LAST_FLOOR
    from game import Game
    import items

    apply_patches(args.set)
    random.seed(args.seed)

    clears, heals_used, heals_left = 0, 0, 0
    clear_hp = []
    deaths = Counter()
    arrivals = []
    mid_lowest = []  # 中盤の各階で一番減ったときの HP の割合
    log_file = None
    if args.log:
        if "recorder" not in inspect.signature(Game).parameters:
            parser.error("--log: this version of the game cannot write play logs")
        os.makedirs(os.path.dirname(os.path.abspath(args.log)), exist_ok=True)
        log_file = open(args.log, "w", encoding="utf-8")
    for run in range(args.runs):
        if log_file:
            game = Game(recorder=run_recorder(log_file, run))
        else:
            game = Game()  # recorder を受け取らない古い版も遊べるように、記録しないときは渡さない
        bot = Bot(game, items, LAST_FLOOR, args.style)
        bot.play()
        g = bot.g
        mid_lowest += [ratio for floor, ratio in bot.lowest_hp.items() if floor in MID_FLOORS]
        heals_used += bot.heals_used
        heals_left += sum(1 for i in g.player.inventory.items if i.kind == items.HEAL)
        if bot.at_last_floor:
            arrivals.append(bot.at_last_floor)
        if g.victory:
            clears += 1
            clear_hp.append(g.player.hp / g.player.max_hp)
        elif g.game_over:
            deaths[g.floor] += 1
        else:
            deaths["stuck"] += 1

    if log_file:
        log_file.close()

    n = args.runs
    print(f"clear {clears / n:.0%}  heals used/run {heals_used / n:.1f}  heals left/run {heals_left / n:.1f}  "
          f"HP at clear {sum(clear_hp) / max(1, len(clear_hp)):.0%}")
    if mid_lowest:
        print(f"lowest HP on floors {MID_FLOORS.start}-{MID_FLOORS.stop - 1}: "
              f"avg {sum(mid_lowest) / len(mid_lowest):.0%}")
    if arrivals:
        avg = [sum(col) / len(arrivals) for col in zip(*arrivals)]
        print(f"at floor {LAST_FLOOR} ({len(arrivals)} runs): LV {avg[0]:.1f}  ATK {avg[1]:.1f}  "
              f"DEF {avg[2]:.1f}  max HP {avg[3]:.0f}  traits {avg[4]:.1f}")
    died = sorted(deaths.items(), key=lambda kv: (isinstance(kv[0], str), kv[0]))
    print("died on floor:", dict(died))


if __name__ == "__main__":
    main()
