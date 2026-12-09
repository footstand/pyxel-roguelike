"""ゲームを自動で何度も遊び、難易度の目安 (クリア率など) を出すボット.

使い方 (リポジトリのルートで):
    uv run tools/bot.py                          # 今の設定で 300 回遊ぶ
    uv run tools/bot.py --runs 100 --seed 2
    uv run tools/bot.py --set game.DROP_CHANCE=0  # 設定値を差し替えて比べる
    uv run tools/bot.py --game DIR               # 別のフォルダにあるゲーム (古いコミットなど) を遊ぶ

--set は "モジュール.名前=値" の形。from ... import で読み込まれた値は、
使う側のモジュールで差し替える (例: DROP_CHANCE は game.DROP_CHANCE)。

ボットはマップ全体が見えていて床のアイテムを全部拾うので、人より強めに出る。
数字そのものより、設定を変えたときの差を見るのに使う。
"""
import argparse
import ast
import importlib
import os
import random
import sys
from collections import Counter, deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 捨てる特性を選ぶときの優先度 (前ほど残す)
TRAIT_RANK = ["Drain", "Regen", "Keen", "Sharp", "Fury", "Spikes", "Dodge", "Feast"]
HEAL_AT = 0.4  # HP がこの割合以下になったら回復アイテムを使う
MAX_ACTIONS = 30000  # 1回のプレイで行動する上限 (動けなくなったとき用)


class Bot:
    """1回のプレイ分の判断をする."""

    def __init__(self, game, items_module, last_floor):
        self.g = game
        self.I = items_module
        self.last_floor = last_floor
        self.material = getattr(items_module, "MATERIAL", None)  # 素材がない古い版にも対応する
        self.ignored = []  # 自分で捨てたアイテム (拾いに行かない)
        self.heals_used = 0
        self.at_last_floor = None  # 最深階に着いたときの能力値

    # --- 1ターンの行動 ---
    def play(self):
        g = self.g
        for _ in range(MAX_ACTIONS):
            if g.game_over or g.victory:
                return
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
        """アイテム → 階段 (最深階ではボス) の順に向かって1歩進む."""
        g, p = self.g, self.g.player
        if g.floor == self.last_floor:
            self.record_last_floor()
            goals = {(e.x, e.y) for e in g.enemies if e.is_boss}
        elif not p.inventory.is_full:
            goals = {(i.x, i.y) for i in g.floor_items if not any(i is x for x in self.ignored)}
        else:
            goals = set()
        goals.discard((p.x, p.y))
        if not goals and g.dungeon.stairs:
            if (p.x, p.y) == g.dungeon.stairs:
                g.try_descend()
                return
            goals = {g.dungeon.stairs}
        step = self.next_step(goals)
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
            if target and trait not in target.traits and len(target.traits) < I.MAX_TRAITS:
                if g.combine(target, m):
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
        prev = {start: None}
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

    def record_last_floor(self):
        if self.at_last_floor is None:
            p = self.g.player
            traits = sum(len(getattr(i, "traits", [])) for i in (p.weapon, p.armor) if i)
            self.at_last_floor = (p.level, p.atk, p.defense, p.max_hp, traits)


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
    parser.add_argument("--set", action="append", default=[], metavar="MODULE.NAME=VALUE")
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
    for _ in range(args.runs):
        bot = Bot(Game(), items, LAST_FLOOR)
        bot.play()
        g = bot.g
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

    n = args.runs
    print(f"clear {clears / n:.0%}  heals used/run {heals_used / n:.1f}  heals left/run {heals_left / n:.1f}  "
          f"HP at clear {sum(clear_hp) / max(1, len(clear_hp)):.0%}")
    if arrivals:
        avg = [sum(col) / len(arrivals) for col in zip(*arrivals)]
        print(f"at floor {LAST_FLOOR} ({len(arrivals)} runs): LV {avg[0]:.1f}  ATK {avg[1]:.1f}  "
              f"DEF {avg[2]:.1f}  max HP {avg[3]:.0f}  traits {avg[4]:.1f}")
    died = sorted(deaths.items(), key=lambda kv: (isinstance(kv[0], str), kv[0]))
    print("died on floor:", dict(died))


if __name__ == "__main__":
    main()
