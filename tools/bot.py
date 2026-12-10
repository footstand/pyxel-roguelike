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

--game で古い版を遊べるように、新しい版にしかない機能 (素材、特性の段階、プレイ記録など) は
あるかどうかを確かめてから使う。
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
from types import ModuleType
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    # 実行時は main() で --game のフォルダを sys.path に足してから import するので、ここでは型の確認用にだけ読む
    from game import Game

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 捨てる特性を選ぶときの優先度 (前ほど残す)
TRAIT_RANK = ["Drain", "Regen", "Keen", "Sharp", "Fury", "Spikes", "Dodge", "Feast"]
HEAL_AT = 0.4  # HP がこの割合以下になったら回復アイテムを使う
MID_FLOORS = range(4, 10)  # 中盤として HP の減り方を記録する階
MAX_ACTIONS = 30000  # 1回のプレイで行動する上限 (動けなくなったとき用)
# 素材で特性の段階を上げるのは、成功率がこれ以上のときだけ (人も、特性を失いやすい賭けはしないため)
RAISE_MIN_CHANCE = 0.5
STEPS = ((0, -1), (0, 1), (-1, 0), (1, 0))


def traits_of(item):
    """装備の特性。特性がない古い版では空."""
    return getattr(item, "traits", [])


def distance(a, b):
    return abs(a.x - b.x) + abs(a.y - b.y)


class Bot:
    """1回のプレイ分の判断をする.

    行動のメソッド (drink_potion, attack, organize_inventory, walk と、その中で呼ぶもの) は、
    ターンを使ったら True を返す。ターンを終わらせる (end_player_turn を呼ぶ) のは play だけ。
    """

    def __init__(self, game: "Game", items_module: ModuleType, last_floor: int,
                 style: Literal["explore", "rush"] = "explore"):
        self.game = game
        self.player = game.player
        self.items_module = items_module  # --game で選んだ版の items モジュール
        self.last_floor = last_floor
        self.style = style
        self.material_kind = getattr(items_module, "MATERIAL", None)  # 素材がない古い版では None
        self.dropped = []  # 自分で捨てたアイテム (拾いに行かない)
        self.target = None  # 追いかけている敵 (見えなくなっても倒すまで追う)
        # 集計用
        self.heals_used = 0
        self.arrival = None  # 最深階で最初に歩いたときの能力値 (dict)
        self.lowest_hp = {}  # 階 -> その階で一番減ったときの HP の割合

    def play(self):
        """クリアするか倒れるまで (または MAX_ACTIONS 回まで) 遊ぶ.

        ターンを使わない行動 (階段を降りる、壁にぶつかる) のあとは、ターンを終わらせずに次の行動を選ぶ。
        """
        game = self.game
        for _ in range(MAX_ACTIONS):
            if game.game_over or game.victory:
                return
            self.note_hp()
            if self.take_turn():
                game.end_player_turn()

    def take_turn(self):
        """行動を1つ行う。上から順に、できるものを選ぶ."""
        if self.drink_potion():
            return True
        enemies = self.adjacent_enemies()
        if enemies:
            return self.attack(enemies)  # 戦闘中は、回復以外のインベントリ操作をしない
        if self.organize_inventory():
            return True
        if self.game.floor == self.last_floor:
            self.note_arrival()  # 最深階で最初に歩く前の能力値を記録する
        return self.walk()

    # --- インベントリ ---
    def organize_inventory(self):
        """回復以外のインベントリ操作を1つ行う。上から順に、できるものを選ぶ."""
        items_module = self.items_module
        return (self.eat_herb()
                or self.update_gear("weapon", items_module.WEAPON)
                or self.update_gear("armor", items_module.ARMOR)
                or self.use_materials()
                or self.make_room())

    def drink_potion(self):
        """HP が減っていたら、回復量の一番小さい回復アイテムを使う."""
        player = self.player
        if player.hp > player.max_hp * HEAL_AT:
            return False
        heals = [i for i in player.inventory.items if i.kind == self.items_module.HEAL]
        if not heals:
            return False
        self.heals_used += 1
        return self.game.use(min(heals, key=lambda i: i.value))

    def eat_herb(self):
        """能力値を上げる草は、持っていればすぐ食べる."""
        items_module = self.items_module
        herbs = (items_module.ATK_UP, items_module.DEF_UP, items_module.MAX_HP_UP)
        for item in self.player.inventory.items:
            if item.kind in herbs:
                return self.game.use(item)
        return False

    def update_gear(self, slot, kind):
        """一番良い装備を身に着け、2番目に良い装備をそれに合成する."""
        gear = sorted((i for i in self.player.inventory.items if i.kind == kind), key=gear_score, reverse=True)
        if not gear:
            return False
        best = gear[0]
        if getattr(self.player, slot) is not best:
            return self.game.use(best)
        return len(gear) >= 2 and self.combine(best, gear[1])

    def combine(self, a, b):
        """合成する。特性が枠からあふれるときは TRAIT_RANK で一番後ろの特性を捨てる."""
        game = self.game
        over = game.traits_over_limit(a, b) if hasattr(game, "traits_over_limit") else None
        if over:
            return game.combine(a, b, discard=max(over, key=TRAIT_RANK.index))
        return game.combine(a, b)

    def use_materials(self):
        """身に着けている装備に付けられる素材を合成し、Slime Gel が2つあれば Potion にする."""
        if not self.material_kind:
            return False
        player, items_module = self.player, self.items_module
        inv = player.inventory.items
        for material in [i for i in inv if i.kind == self.material_kind]:
            trait = items_module.MATERIAL_TRAITS[material.base_name]
            gear = player.weapon if items_module.TRAITS[trait][0] == items_module.WEAPON else player.armor
            if not gear:
                continue
            if trait in gear.traits:
                worth_it = self.worth_raising(gear, trait)
            else:
                worth_it = len(gear.traits) < items_module.MAX_TRAITS
            if worth_it and self.game.combine(gear, material):
                return True
        gels = [i for i in inv if i.base_name == "Slime Gel"]
        return len(gels) >= 2 and self.game.combine(gels[0], gels[1])

    def worth_raising(self, gear, trait):
        """素材で特性の段階を上げるか。失敗すると特性が消えるので、成功率が低ければ上げない.

        段階がない古い版では上げない。
        """
        if not hasattr(self.items_module, "max_trait_level"):
            return False
        level = gear.trait_level(trait)
        if level >= self.items_module.max_trait_level(trait):
            return False
        crafting = importlib.import_module("crafting")  # --game で選んだ版のもの
        return crafting.stack_chance(trait, level + 1) >= RAISE_MIN_CHANCE

    def make_room(self):
        """バッグがいっぱいなら、Potion をまとめるか素材を1つ捨てる."""
        if not self.player.inventory.is_full:
            return False
        inv = self.player.inventory.items
        potions = [i for i in inv if i.base_name == "Potion"]
        if len(potions) >= 2 and self.game.combine(potions[0], potions[1]):
            return True
        for material in [i for i in inv if i.kind == self.material_kind]:
            if self.game.drop(material):
                self.dropped.append(material)
                return True
        return False

    # --- 戦闘 ---
    def adjacent_enemies(self):
        return [e for e in self.game.enemies if distance(e, self.player) == 1]

    def attack(self, enemies):
        """enemies (隣の敵) のうち、HP が一番少ないものを攻撃する."""
        enemy = min(enemies, key=lambda e: e.hp)
        # 倒してクリアしたときは False (敵のターンは来ない)
        return self.game.try_move(enemy.x - self.player.x, enemy.y - self.player.y)

    # --- 移動 ---
    def walk(self):
        """目標へ1歩進む。目標がなければ階段へ向かい、階段の上なら降りる."""
        here = (self.player.x, self.player.y)
        goals = self.choose_goals() - {here}
        if goals:
            return self.step_toward(goals)
        stairs = self.game.dungeon.stairs
        if stairs is None:
            return self.step_toward(set())  # 最深階には階段がない
        if here == stairs:
            self.game.try_descend()
            return False  # 新しい階に移るので、敵のターンは来ない
        return self.step_toward({stairs})

    def step_toward(self, goals):
        """goals のどれかへ1歩進む。たどり着けなければその場で待つ."""
        step = self.next_step(goals)
        if step is None:
            self.target = None  # 追う敵にたどり着けなければあきらめる (次のターンは別の目標へ)
            return True  # 待つのもターンを使う
        return self.game.try_move(*step)  # 壁にぶつかったときは False (ターンを使わない)

    def choose_goals(self):
        """行き先の候補 (マスの集合)。goal_candidates のうち、空でない最初のもの."""
        return next((goals for goals in self.goal_candidates() if goals), set())

    def goal_candidates(self):
        """行き先の候補を優先度の高い順に出す.

        explore: 追う敵 → (最深階なら) ボス → アイテム → まだ見ていない所
        rush: (最深階なら) ボス → アイテム
        """
        game = self.game
        if self.style == "explore":
            enemy = self.chase_target()
            yield {(enemy.x, enemy.y)} if enemy else set()
        if game.floor == self.last_floor:
            yield {(e.x, e.y) for e in game.enemies if e.is_boss}
        if not self.player.inventory.is_full:
            yield {(i.x, i.y) for i in game.floor_items if not any(i is d for d in self.dropped)}
        if self.style == "explore":
            yield self.unexplored()

    def chase_target(self):
        """追いかける敵。追っている敵が生きていればそのまま、いなければ見える敵から一番近いものを選ぶ.

        見える敵だけを目標にすると、壁で見えたり見えなくなったりする所で
        敵とアイテムの間を往復し続けることがあるので、一度選んだ敵は倒すまで追う。
        """
        game = self.game
        # 階を移ると敵のリストが入れ替わるので、前の階の敵はここで外れる
        if any(e is self.target for e in game.enemies):
            return self.target
        visible = [e for e in game.enemies if (e.x, e.y) in game.visible]
        self.target = min(visible, key=lambda e: distance(e, self.player), default=None)
        return self.target

    def unexplored(self):
        """まだ見ていない、歩けるマス."""
        dungeon = self.game.dungeon
        return {
            (x, y)
            for y in range(dungeon.height)
            for x in range(dungeon.width)
            if dungeon.is_walkable(x, y) and (x, y) not in dungeon.explored
        }

    def next_step(self, goals):
        """goals のどれかへの最短経路の1歩目 (dx, dy)。たどり着けなければ None (幅優先探索)."""
        start = (self.player.x, self.player.y)
        came_from = {start: start}  # マス -> 1つ前のマス (start は自分自身を指す)
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            if cur in goals:
                while came_from[cur] != start:  # ゴールから start の隣までさかのぼる
                    cur = came_from[cur]
                return cur[0] - start[0], cur[1] - start[1]
            for dx, dy in STEPS:
                nxt = (cur[0] + dx, cur[1] + dy)
                if nxt not in came_from and self.game.dungeon.is_walkable(*nxt):
                    came_from[nxt] = cur
                    queue.append(nxt)
        return None

    # --- 集計用の記録 ---
    def note_hp(self):
        ratio = self.player.hp / self.player.max_hp
        floor = self.game.floor
        self.lowest_hp[floor] = min(ratio, self.lowest_hp.get(floor, ratio))

    def note_arrival(self):
        if self.arrival is None:
            p = self.player
            self.arrival = {
                "LV": p.level, "ATK": p.atk, "DEF": p.defense, "max HP": p.max_hp,
                "traits": sum(len(traits_of(i)) for i in (p.weapon, p.armor) if i),
            }


def gear_score(item):
    """装備の良さ。特性1つを強さ2と同じに数える."""
    return item.value + 2 * len(traits_of(item))


class Stats:
    """全部のプレイの結果を集めて表示する."""

    def __init__(self, items_module: ModuleType, last_floor: int):
        self.items_module = items_module
        self.last_floor = last_floor
        self.runs = 0
        self.clears = 0
        self.heals_used = 0
        self.heals_left = 0
        self.clear_hp = []  # クリアしたときの HP の割合
        self.deaths = Counter()  # 倒れた階 (動けなくなったときは "stuck") -> 回数
        self.arrivals = []  # 最深階に着いたときの能力値
        self.mid_lowest = []  # 中盤の各階で一番減ったときの HP の割合

    def add(self, bot):
        game, player = bot.game, bot.player
        self.runs += 1
        self.heals_used += bot.heals_used
        self.heals_left += sum(1 for i in player.inventory.items if i.kind == self.items_module.HEAL)
        self.mid_lowest += [ratio for floor, ratio in bot.lowest_hp.items() if floor in MID_FLOORS]
        if bot.arrival:
            self.arrivals.append(bot.arrival)
        if game.victory:
            self.clears += 1
            self.clear_hp.append(player.hp / player.max_hp)
        elif game.game_over:
            self.deaths[game.floor] += 1
        else:
            self.deaths["stuck"] += 1

    def print(self):
        n = self.runs
        print(f"clear {self.clears / n:.0%}  heals used/run {self.heals_used / n:.1f}  "
              f"heals left/run {self.heals_left / n:.1f}  HP at clear {average(self.clear_hp):.0%}")
        if self.mid_lowest:
            print(f"lowest HP on floors {MID_FLOORS.start}-{MID_FLOORS.stop - 1}: "
                  f"avg {average(self.mid_lowest):.0%}")
        if self.arrivals:
            avg = {key: average([a[key] for a in self.arrivals]) for key in self.arrivals[0]}
            print(f"at floor {self.last_floor} ({len(self.arrivals)} runs): LV {avg['LV']:.1f}  "
                  f"ATK {avg['ATK']:.1f}  DEF {avg['DEF']:.1f}  max HP {avg['max HP']:.0f}  "
                  f"traits {avg['traits']:.1f}")
        floors = sorted(k for k in self.deaths if k != "stuck")
        died = {k: self.deaths[k] for k in floors + ["stuck"] if self.deaths[k]}
        print("died on floor:", died)


def average(values):
    return sum(values) / max(1, len(values))


def run_recorder(file, run):
    """1回のプレイの出来事を、プレイの番号 "run" を付けて file に書く recorder."""
    def record(entry):
        extra = {"source": "bot"} if entry["event"] == "start" else {}
        file.write(json.dumps({"run": run, **entry, **extra}) + "\n")
    return record


def apply_patches(patches):
    """--set の "モジュール.名前=値" を反映する."""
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

    log_file = None
    if args.log:
        if "recorder" not in inspect.signature(Game).parameters:
            parser.error("--log: this version of the game cannot write play logs")
        os.makedirs(os.path.dirname(os.path.abspath(args.log)), exist_ok=True)
        log_file = open(args.log, "w", encoding="utf-8")

    stats = Stats(items, LAST_FLOOR)
    for run in range(args.runs):
        # recorder を受け取らない古い版も遊べるように、記録しないときは渡さない
        game = Game(recorder=run_recorder(log_file, run)) if log_file else Game()
        bot = Bot(game, items, LAST_FLOOR, args.style)
        bot.play()
        stats.add(bot)

    if log_file:
        log_file.close()
    stats.print()


if __name__ == "__main__":
    main()
