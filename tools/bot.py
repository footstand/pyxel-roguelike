"""ゲームを自動で何度も遊び、難易度の目安 (クリア率など) を出すボット。

使い方 (リポジトリのルートで):
    uv run tools/bot.py                          # 今の設定で 300 回遊ぶ
    uv run tools/bot.py --runs 100 --seed 2
    uv run tools/bot.py --set game.DROP_CHANCE=0  # 設定値を差し替えて比べる
    uv run tools/bot.py --style rush             # 敵を追わず、アイテムを拾ったら階段へ向かう
    uv run tools/bot.py --log logs/bot.jsonl     # プレイ記録を書く (全部のプレイを1ファイルに、"run" で区別する)
    uv run tools/bot.py --jobs 1                 # 並列にせず1つのプロセスで遊ぶ (デバッグ用)

遊び方 (--style):
    explore (標準): 見える敵を追いかけて倒し、フロアを歩き回ってから階段へ向かう。人の遊び方に近い
    rush: 床のアイテムを拾ったら階段へ向かい、出会った敵だけ倒す

--set は "モジュール.名前=値" の形。from ... import で読み込まれた値は、
使う側のモジュールで差し替える (例: DROP_CHANCE は game.DROP_CHANCE)。

ボットはアイテムの場所を最初から知っているなど人と同じではないので、
数字そのものより、設定を変えたときの差を見るのに使う。
ゲームを変えたときの差を見るときは、変える前にも走らせて結果を残しておく。

プレイは CPU のコア数だけ並列に遊ぶ。乱数の種はプレイの番号ごとに --seed から決めるので、
並列にする数を変えても結果は同じになる。
"""
import argparse
import ast
import importlib
import json
import multiprocessing
import os
import random
import sys
from collections import Counter, deque
from typing import Literal

# tools/ から動かしても、リポジトリのルートにあるゲームのモジュールを読めるようにする
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crafting
import items
from entities import MIN_DAMAGE_DIVISOR
from rules import LAST_FLOOR
from game import Game

# 捨てる特性を選ぶときの優先度 (前ほど残す)
TRAIT_RANK = ["drain", "regen", "keen", "sharp", "fury", "spikes", "dodge", "feast"]
# 回復は、隣の敵からこの回数の攻撃 (一番大きいダメージで数える) を受けたら倒れうるときだけ使う。
# 人は敵の1発の重さを知っていて、HP 1〜2割までは回復せずに戦い続けるため
DANGER_HITS = 2
# 最深階ではボスを倒せば終わりで回復アイテムを残す意味がないので、HP がこの割合以下なら使う
LAST_FLOOR_HEAL_AT = 0.5
# 追っている敵がこの距離なら、隣に来るまで待って先に殴る (人は敵に先に殴らせないように待つ)
WAIT_DISTANCE = 2
WAIT_LIMIT = 2  # 1体の敵を待つのはこのターン数まで (壁で寄ってこない敵を待ち続けないように)
MID_FLOORS = range(4, 10)  # 中盤として HP の減り方を記録する階
MAX_ACTIONS = 30000  # 1回のプレイで行動を選ぶ回数の上限 (動けなくなったとき用)
# 素材で特性の段階を上げるのは、成功率がこれ以上のときだけ (人も、特性を失いやすい賭けはしないため)
RAISE_MIN_CHANCE = 0.5
STEPS = ((0, -1), (0, 1), (-1, 0), (1, 0))
SETTINGS = {}  # play_one が使う設定 (init_worker が入れる)


def distance(a, b):
    return abs(a.x - b.x) + abs(a.y - b.y)


def max_hit(enemy, player):
    """enemy の1回の攻撃で受けうる一番大きいダメージ (entities.attack と同じ計算で、乱数の +1 を含む)。"""
    return max(enemy.atk - player.defense, enemy.atk // MIN_DAMAGE_DIVISOR) + 1


def gear_score(item):
    """装備の良さ。特性1つを value の 2 と同じに数える。"""
    return item.value + 2 * len(item.traits)


class Bot:
    """1回のプレイ分の判断をする。

    行動のメソッド (drink_potion, attack, organize_inventory, walk と、その中で呼ぶもの) は、
    ターンを使ったら True を返す。ターンを終わらせる (end_player_turn を呼ぶ) のは play だけ。
    """

    def __init__(self, game: Game, style: Literal["explore", "rush"] = "explore"):
        self.game = game
        self.player = game.player
        self.style = style
        self.dropped = []  # 自分で捨てたアイテム (拾いに行かない)
        self.target = None  # 追いかけている敵 (見えなくなっても倒すまで追う)
        self.waited = 0  # 追っている敵が隣に来るのを待ったターン数
        # 集計用
        self.heals_used = 0
        self.arrival = None  # 最深階で初めて歩く前の能力値 (dict)
        self.lowest_hp = {}  # 階 -> その階で一番減ったときの HP の割合
        self.walkable = set()  # 今の階の歩けるマス (unexplored で使う)
        self.walkable_dungeon = None  # walkable を作った階のダンジョン

    def play(self):
        """クリアするか倒れるまで (または MAX_ACTIONS 回まで) 遊ぶ。

        ターンを使わなかったとき (階段を降りた、壁にぶつかった、ボスを倒してクリアした) は、ターンを終わらせない。
        """
        game = self.game
        for _ in range(MAX_ACTIONS):
            if game.game_over or game.victory:
                return
            self.note_hp()
            if self.take_turn():
                game.end_player_turn()

    def take_turn(self):
        """行動を1つ行う。上から順に、できるものを選ぶ。"""
        if self.drink_potion():
            return True
        enemies = self.adjacent_enemies()
        if enemies:
            return self.attack(enemies)  # 戦闘中は、回復以外のインベントリ操作をしない
        if self.organize_inventory():
            return True
        if self.game.floor == LAST_FLOOR:
            self.note_arrival()
        return self.walk()

    # --- インベントリ ---
    def drink_potion(self):
        """回復アイテムを使うときなら使う (人の使い方に合わせる)。

        最深階より前: 隣の敵の攻撃 DANGER_HITS 回で倒れうるときだけ、回復量の一番大きいものを使う。
        最深階: 減った HP を無駄なく埋められるもの (回復量が減った分以下) があれば使い、
        なければ HP が LAST_FLOOR_HEAL_AT 以下のときに一番大きいものを使う。
        """
        player = self.player
        heals = [i for i in player.inventory.items if i.kind == items.HEAL]
        if not heals:
            return False
        if self.game.floor == LAST_FLOOR:
            missing = player.max_hp - player.hp
            fitting = [i for i in heals if i.value <= missing]
            if fitting:
                item = max(fitting, key=lambda i: i.value)
            elif player.hp <= player.max_hp * LAST_FLOOR_HEAL_AT:
                item = max(heals, key=lambda i: i.value)
            else:
                return False
        else:
            danger = DANGER_HITS * sum(max_hit(e, player) for e in self.adjacent_enemies())
            if player.hp > danger:
                return False
            item = max(heals, key=lambda i: i.value)
        if not self.game.use(item).acted:
            return False
        self.heals_used += 1
        return True

    def organize_inventory(self):
        """回復以外のインベントリ操作を1つ行う。上から順に、できるものを選ぶ。"""
        return (self.eat_herb()
                or self.update_gear("weapon", items.WEAPON)
                or self.update_gear("armor", items.ARMOR)
                or self.use_materials()
                or self.combine_two("slime_gel")  # Potion になる
                # 人と同じく、回復アイテムはそろったらすぐまとめて、大きい回復にしておく
                or self.combine_two("potion")  # Hi-Potion になる
                or self.combine_two("hi_potion")  # Elixir になる
                or self.make_room())

    def eat_herb(self):
        """能力値を上げる草は、持っていればすぐ食べる。"""
        herbs = (items.ATK_UP, items.DEF_UP, items.MAX_HP_UP)
        for item in self.player.inventory.items:
            if item.kind in herbs:
                return self.game.use(item).acted
        return False

    def update_gear(self, slot, kind):
        """一番良い装備を身に着ける。もう身に着けていれば、2番目に良い装備をそれに合成する。"""
        gear = sorted((i for i in self.player.inventory.items if i.kind == kind), key=gear_score, reverse=True)
        if not gear:
            return False
        best = gear[0]
        if getattr(self.player, slot) is not best:
            return self.game.use(best).acted
        return len(gear) >= 2 and self.merge_gear(best, gear[1])

    def merge_gear(self, a, b):
        """同じ部位の装備2つを合成する。特性が枠からあふれるときは TRAIT_RANK で一番後ろの特性を捨てる。"""
        over = self.game.traits_over_limit(a, b)
        if over:
            return self.game.combine(a, b, discard=max(over, key=TRAIT_RANK.index)).acted
        return self.game.combine(a, b).acted

    def use_materials(self):
        """身に着けている装備に、付けられる素材を1つ合成する。"""
        player = self.player
        inv = player.inventory.items
        for material in [i for i in inv if i.kind == items.MATERIAL]:
            trait = items.MATERIAL_TRAITS[material.id]
            gear_kind = items.TRAITS[trait].kind
            gear = player.weapon if gear_kind == items.WEAPON else player.armor
            if not gear:
                continue
            if trait in gear.traits:
                worth_it = self.worth_raising(gear, trait)
            else:
                worth_it = len(gear.traits) < items.MAX_TRAITS
            if worth_it and self.game.combine(gear, material).acted:
                return True
        return False

    def worth_raising(self, gear, trait):
        """素材で特性の段階を上げるかどうか。失敗すると特性が消えるので、成功率が低ければ上げない。"""
        level = gear.trait_level(trait)
        if level >= items.max_trait_level(trait):
            return False
        return crafting.stack_chance(trait, level + 1) >= RAISE_MIN_CHANCE

    def make_room(self):
        """バッグがいっぱいなら、素材を1つ捨てる。"""
        if not self.player.inventory.is_full:
            return False
        for material in [i for i in self.player.inventory.items if i.kind == items.MATERIAL]:
            if self.game.drop(material).acted:
                self.dropped.append(material)
                return True
        return False

    def combine_two(self, item_id):
        """item_id のアイテムが2つあれば、その2つを合成する (できる物は crafting.RECIPES を参照)。"""
        pair = [i for i in self.player.inventory.items if i.id == item_id][:2]
        return len(pair) == 2 and self.game.combine(*pair).acted

    # --- 戦闘 ---
    def adjacent_enemies(self):
        return [e for e in self.game.enemies if distance(e, self.player) == 1]

    def attack(self, enemies):
        """enemies (隣の敵) のうち、HP が一番少ないものを攻撃する。"""
        enemy = min(enemies, key=lambda e: e.hp)
        # 倒してクリアしたときは False (敵のターンは来ない)
        return self.game.try_move(enemy.x - self.player.x, enemy.y - self.player.y).acted

    # --- 移動 ---
    def walk(self):
        """目標へ1歩進む。目標がなければ階段へ向かい、階段の上なら降りる。"""
        here = (self.player.x, self.player.y)
        goals = self.choose_goals()
        if goals:
            if self.wait_for_target():
                return self.game.wait()
            return self.step_toward(goals)
        stairs = self.game.dungeon.stairs
        if stairs is None:
            return self.game.wait()  # 最深階には階段がない
        if here == stairs:
            self.game.try_descend()
            return False  # 新しい階に移るので、敵のターンは来ない
        return self.step_toward({stairs})

    def wait_for_target(self):
        """追っている敵が WAIT_DISTANCE にいれば、隣に来るのを待つ (待つなら True)。

        こちらから隣へ歩くと敵に先に殴られるが、待てば敵は寄ってくるだけで、先にこちらが殴れる。
        """
        enemy = self.target
        if enemy not in self.game.enemies or distance(enemy, self.player) != WAIT_DISTANCE:
            self.waited = 0
            return False
        if self.waited >= WAIT_LIMIT:
            return False
        self.waited += 1
        return True

    def step_toward(self, goals):
        """goals のどれかへ1歩進む。たどり着けなければその場で待つ。"""
        step = self.next_step(goals)
        if step is None:
            self.target = None  # 追う敵にたどり着けなければあきらめる (次のターンは別の目標へ)
            return self.game.wait()
        return self.game.try_move(*step).acted  # 壁にぶつかったときは False (ターンを使わない)

    def choose_goals(self):
        """行き先のマスの集合。次の順に見て、最初に見つかった種類のマスを行き先にする。

        explore: 追う敵 → アイテム → まだ見ていない所 → (最深階なら) ボス
            (人と同じく、最深階も歩き回ってアイテムと経験値を集めてからボスへ向かう。
            ボスは、向こうから来たときと、ほかにすることがなくなったときに戦う)
        rush: (最深階なら) ボス → アイテム
        どれもなければ空 (walk が階段へ向かう)。
        """
        game = self.game
        bosses = {(e.x, e.y) for e in game.enemies if e.is_boss}
        if self.style == "explore":
            enemy = self.chase_target()
            if enemy:
                return {(enemy.x, enemy.y)}
        elif bosses:
            return bosses
        if not self.player.inventory.is_full:
            # 自分で捨てたアイテムには向かわない。足元のアイテム (バッグがいっぱいで拾えなかったもの) は、
            # もういる所なので行き先にならない
            here = (self.player.x, self.player.y)
            loot = {(i.x, i.y) for i in game.floor_items if i not in self.dropped} - {here}
            if loot:
                return loot
        if self.style == "explore":
            return self.unexplored() or bosses
        return set()

    def chase_target(self):
        """追いかける敵。追っている敵が生きていればそのまま、いなければ見える敵から一番近いものを選ぶ。

        見える敵だけを目標にすると、壁で見えたり見えなくなったりする所で
        敵とアイテムの間を往復し続けることがあるので、一度選んだ敵は倒すまで追う。
        """
        game = self.game
        # 階を移ると敵のリストが入れ替わるので、前の階の敵はここで外れる
        if self.target in game.enemies:
            return self.target
        # ボスは、隣に来たとき (adjacent_enemies で戦う) か、することがなくなったとき (choose_goals) に戦う
        visible = [e for e in game.enemies if (e.x, e.y) in game.visible and not e.is_boss]
        self.target = min(visible, key=lambda e: distance(e, self.player), default=None)
        return self.target

    def unexplored(self):
        """まだ見ていない、歩けるマス。

        歩けるマスは階ごとに1回だけ数え、毎ターンはそこから見たマスを引く。
        """
        dungeon = self.game.dungeon
        if self.walkable_dungeon is not dungeon:
            self.walkable_dungeon = dungeon
            self.walkable = {
                (x, y)
                for y in range(dungeon.height)
                for x in range(dungeon.width)
                if dungeon.is_walkable(x, y)
            }
        return self.walkable - dungeon.explored

    def next_step(self, goals):
        """goals のどれかへの最短経路の1歩目 (dx, dy)。たどり着けなければ None (幅優先探索)。"""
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
        """最深階で初めて歩く前の能力値を記録する (2回目からは何もしない)。"""
        if self.arrival is None:
            p = self.player
            self.arrival = {
                "LV": p.level, "ATK": p.atk, "DEF": p.defense, "max HP": p.max_hp,
                "traits": sum(len(i.traits) for i in (p.weapon, p.armor) if i),
            }


class Stats:
    """全部のプレイの結果を集めて表示する。"""

    def __init__(self):
        self.runs = 0
        self.clears = 0
        self.heals_used = 0
        self.heals_left = 0
        self.clear_hp = []  # クリアしたときの HP の割合
        self.deaths = Counter()  # 倒れた階 -> 回数
        self.stuck = 0  # MAX_ACTIONS 回行動を選んでも終わらなかったプレイの数
        self.arrivals = []  # 最深階で初めて歩く前の能力値
        self.mid_lowest = []  # 中盤の各階で一番減ったときの HP の割合

    def add(self, result):
        """1回のプレイの結果 (play_one が返す dict) を加える。"""
        self.runs += 1
        self.heals_used += result["heals_used"]
        self.heals_left += result["heals_left"]
        self.mid_lowest += [ratio for floor, ratio in result["lowest_hp"].items() if floor in MID_FLOORS]
        if result["arrival"]:
            self.arrivals.append(result["arrival"])
        if result["outcome"] == "clear":
            self.clears += 1
            self.clear_hp.append(result["hp_ratio"])
        elif result["outcome"] == "died":
            self.deaths[result["floor"]] += 1
        else:
            self.stuck += 1

    def report(self):
        n = self.runs
        print(f"clear {self.clears / n:.0%}  heals used/run {self.heals_used / n:.1f}  "
              f"heals left/run {self.heals_left / n:.1f}  HP at clear {average(self.clear_hp):.0%}")
        if self.mid_lowest:
            print(f"lowest HP on floors {MID_FLOORS.start}-{MID_FLOORS.stop - 1}: "
                  f"avg {average(self.mid_lowest):.0%}")
        if self.arrivals:
            avg = {key: average([a[key] for a in self.arrivals]) for key in self.arrivals[0]}
            # max HP だけは整数で出す
            values = "  ".join(f"{key} {value:.0f}" if key == "max HP" else f"{key} {value:.1f}"
                               for key, value in avg.items())
            print(f"at floor {LAST_FLOOR} ({len(self.arrivals)} runs): {values}")
        died = dict(sorted(self.deaths.items()))
        if self.stuck:
            died["stuck"] = self.stuck
        print("died on floor:", died)


def average(values):
    return sum(values) / max(1, len(values))


def run_recorder(lines, run):
    """1回のプレイの出来事を、プレイの番号 "run" を付けた JSON の行にして lines に加える recorder。"""
    def record(entry):
        extra = {"source": "bot"} if entry["event"] == "start" else {}
        lines.append(json.dumps({"run": run, **entry, **extra}) + "\n")
    return record


def init_worker(patches, seed, style, log):
    """並列に遊ぶプロセスの準備。--set を反映し、play_one が使う設定を覚える。"""
    global SETTINGS
    apply_patches(patches)
    SETTINGS = {"seed": seed, "style": style, "log": log}


def play_one(run):
    """run 番目のプレイを遊び、(結果の dict, プレイ記録の行のリスト) を返す。

    乱数の種は --seed とプレイの番号から決めるので、どのプロセスで何番目に遊んでも同じプレイになる。
    """
    random.seed(f"{SETTINGS['seed']}-{run}")
    lines = []
    game = Game(recorder=run_recorder(lines, run) if SETTINGS["log"] else None)
    bot = Bot(game, SETTINGS["style"])
    bot.play()
    player = bot.player
    if game.victory:
        outcome = "clear"
    elif game.game_over:
        outcome = "died"
    else:
        outcome = "stuck"
    result = {
        "outcome": outcome,
        "floor": game.floor,
        "hp_ratio": player.hp / player.max_hp,
        "heals_used": bot.heals_used,
        "heals_left": sum(1 for i in player.inventory.items if i.kind == items.HEAL),
        "lowest_hp": bot.lowest_hp,
        "arrival": bot.arrival,
    }
    return result, lines


def apply_patches(patches):
    """--set の "モジュール.名前=値" を反映する。"""
    for patch in patches:
        target, value = patch.split("=", 1)
        module, name = target.rsplit(".", 1)
        setattr(importlib.import_module(module), name, ast.literal_eval(value))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--style", choices=["explore", "rush"], default="explore", help="遊び方")
    parser.add_argument("--set", action="append", default=[], metavar="MODULE.NAME=VALUE")
    parser.add_argument("--log", metavar="PATH", help="プレイ記録 (JSON Lines) を書くファイル")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1,
                        help="並列に遊ぶプロセスの数 (標準は CPU のコア数)")
    args = parser.parse_args()

    log_file = None
    if args.log:
        os.makedirs(os.path.dirname(os.path.abspath(args.log)), exist_ok=True)
        log_file = open(args.log, "w", encoding="utf-8")

    settings = (args.set, args.seed, args.style, bool(args.log))
    stats = Stats()
    runs = range(args.runs)
    if args.jobs <= 1:
        init_worker(*settings)
        results = map(play_one, runs)
        pool = None
    else:
        pool = multiprocessing.Pool(args.jobs, initializer=init_worker, initargs=settings)
        results = pool.imap(play_one, runs)  # 結果はプレイの番号の順に返る
    for result, lines in results:
        stats.add(result)
        if log_file:
            log_file.writelines(lines)
    if pool:
        pool.close()
        pool.join()

    if log_file:
        log_file.close()
    stats.report()


if __name__ == "__main__":
    main()
