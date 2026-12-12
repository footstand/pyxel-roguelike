"""ダンジョンの世界の状態と、行動・ターンの進め方 (画面の状態・入力・描画は持たない)。"""
import random
from collections import namedtuple

import crafting
from rules import FOV_RADIUS, ITEMS_PER_FLOOR, LAST_FLOOR, MAP_H, MAP_W
from dungeon import Dungeon
from entities import (
    BOSS_TYPE,
    DROP_CHANCE,
    FEAST_HEAL,
    Player,
    attack,
    is_occupied,
    spawn_boss,
    spawn_enemy,
)
from items import make_item, random_item, remove_item, use_item


# プレイ記録の形式の版 (項目を変えたら上げる)
RECORD_FORMAT = 1

# 覚えておく直近のメッセージの数 (長く遊んでも増え続けないための上限。画面に出す行数は layout.py で決める)
MESSAGE_HISTORY = 50

# インベントリのアイテムを使う・捨てる・合成した結果
# acted: ターンを消費したか / message: 出したメッセージ
# went_well: うまくいったか (できなかったときや、特性の段階上げに失敗したときは False)
# item: 合成の結果のアイテム (crafting.combine を参照。合成以外と、合成できなかったときは None)
# new_recipe: 合成で、初めてそのレシピのアイテムを作ったか
Outcome = namedtuple("Outcome", "acted message went_well item new_recipe", defaults=(None, False))

# 移動か攻撃をした結果
# acted: ターンを消費したか / reached_stairs: 移動して階段の上に来たか
MoveResult = namedtuple("MoveResult", "acted reached_stairs")

# プレイヤーの行動の後、敵が行動した結果
# damage_taken: 敵の攻撃で受けたダメージの合計 (Regen や Feast で回復した分は引かない)
TurnResult = namedtuple("TurnResult", "damage_taken")


def gear_record(item):
    """プレイ記録に書く装備 (名前と特性)。"""
    if item is None:
        return None
    return {"name": item.name, "traits": [item.trait_label(t) for t in item.traits]}


class Game:
    def __init__(self, recorder=None):
        # 出来事を受け取る関数 (playlog.PlayLog など)。None なら記録しない
        self.recorder = recorder
        # 作ったことのあるレシピ (crafting.RECIPES のキー)。R でやり直しても忘れない
        self.known_recipes = set()
        self.reset()

    # --- 状態管理 ---
    def reset(self):
        self.floor = 1
        self.player = Player()
        self.turn = 0
        self.messages = []
        self.game_over = False
        self.victory = False
        self.record("start", format=RECORD_FORMAT)
        self.new_floor()
        self.log(f"Welcome! Defeat the boss on floor {LAST_FLOOR}.")

    def new_floor(self):
        is_last = self.floor == LAST_FLOOR
        self.dungeon = Dungeon(MAP_W, MAP_H, has_stairs=not is_last)
        self.player.x, self.player.y = self.dungeon.rooms[0].center()
        self.enemies = []
        if is_last:  # 階段のかわりに、開始部屋から最も遠い部屋にボスを置く
            self.enemies.append(spawn_boss(*self.dungeon.goal_room.center()))
        for room in self.dungeon.rooms[1:]:
            for _ in range(random.randint(0, 1 + self.floor // 2)):
                x, y = room.random_point()
                if not is_occupied(x, y, self.player, self.enemies):
                    self.enemies.append(spawn_enemy(x, y, self.floor))
        self.floor_items = []
        for _ in range(random.randint(*ITEMS_PER_FLOOR)):
            x, y = random.choice(self.dungeon.rooms).random_point()
            if self.can_place_item(x, y):
                item = random_item(self.floor)
                item.x, item.y = x, y
                self.floor_items.append(item)
        self.update_fov()
        self.record("floor", enemies=len(self.enemies), **self.gear_fields())

    def update_fov(self):
        p = self.player
        self.visible = self.dungeon.compute_fov(p.x, p.y, FOV_RADIUS)

    def can_place_item(self, x, y):
        """階段の上と、すでにアイテムがある場所には置かない。"""
        return (x, y) != self.dungeon.stairs and self.item_at(x, y) is None

    def log(self, text):
        """メッセージを追加する。最新 MESSAGE_HISTORY 個より古いものは捨てる。"""
        self.messages.append(text)
        self.messages = self.messages[-MESSAGE_HISTORY:]

    def record(self, event, **fields):
        """プレイ記録に出来事を1つ書く。その時点のプレイヤーの状態も一緒に書く。"""
        if self.recorder is None:
            return
        p = self.player
        self.recorder({
            "turn": self.turn, "floor": self.floor, "event": event, **fields,
            "hp": p.hp, "max_hp": p.max_hp, "atk": p.atk, "def": p.defense, "lv": p.level,
        })

    def quit(self):
        """ゲームを終了する前に呼ぶ。プレイ記録に、終えたときのターン数と状態を残す。"""
        self.record("quit", **self.gear_fields())

    def gear_fields(self):
        return {"weapon": gear_record(self.player.weapon), "armor": gear_record(self.player.armor)}

    def on_stairs(self):
        return (self.player.x, self.player.y) == self.dungeon.stairs

    def enemy_in_sight(self):
        return any((enemy.x, enemy.y) in self.visible for enemy in self.enemies)

    def enemy_at(self, x, y):
        for enemy in self.enemies:
            if (enemy.x, enemy.y) == (x, y):
                return enemy
        return None

    def item_at(self, x, y):
        for item in self.floor_items:
            if (item.x, item.y) == (x, y):
                return item
        return None

    # --- ターン ---
    def end_player_turn(self):
        """ターン制: プレイヤーが1回行動したら敵も1回ずつ行動する。TurnResult を返す。"""
        self.turn += 1
        damage_taken = self.enemy_turn()
        self.update_fov()
        if not self.game_over:
            message = self.player.regenerate()
            if message:
                self.log(message)
        return TurnResult(damage_taken)

    def enemy_turn(self):
        """敵が1回ずつ行動する。敵の攻撃で受けたダメージの合計を返す。"""
        p = self.player
        damage_taken = 0
        for enemy in list(self.enemies):  # 防具の Spikes で倒れた敵はリストから消える
            adjacent = abs(enemy.x - p.x) + abs(enemy.y - p.y) == 1  # 隣にいる敵は攻撃してくる
            hp = p.hp
            for message in enemy.act(p, self.dungeon, self.enemies):
                self.log(message)
            if adjacent:  # damage が 0 なら Dodge でかわした
                damage_taken += hp - p.hp
                self.record("hit_by", enemy=enemy.name, damage=hp - p.hp)
            # 死亡の判定を先にする (Spikes で敵と相打ちになっても、Feast で生き返ったりクリアになったりしない)
            if not self.player.is_alive:
                self.game_over = True
                self.log("You died...")
                self.record("death", killed_by=enemy.name, **self.gear_fields())
                return damage_taken
            if not enemy.is_alive:
                self.defeat(enemy)
                if self.victory:
                    return damage_taken
        return damage_taken

    def defeat(self, enemy):
        """倒した敵を取り除き、経験値と特性 Feast の回復を与え、素材を落とす。ボスならクリア。"""
        p = self.player
        self.enemies.remove(enemy)
        gain = f" +{enemy.exp} EXP" if enemy.exp else ""
        self.log(f"The {enemy.name} is defeated.{gain}")
        self.record("defeat", enemy=enemy.name, exp=enemy.exp)
        for level in p.gain_exp(enemy.exp):
            self.log(f"Level up! You are now level {level}.")
            self.record("level_up")
        if p.has_trait("feast"):
            healed = p.heal(FEAST_HEAL)
            if healed:
                self.log(f"You feel refreshed. +{healed} HP")
        self.drop_material(enemy)
        if enemy.is_boss:
            self.victory = True
            self.log("You conquered the dungeon!")
            self.record("victory", **self.gear_fields())

    def drop_material(self, enemy):
        """倒れた敵がいたマスに、確率で素材を落とす (アイテムが置けないマスなら落とさない)。"""
        if enemy.drop is None or random.random() >= DROP_CHANCE:
            return
        if not self.can_place_item(enemy.x, enemy.y):
            return
        item = make_item(enemy.drop)
        item.x, item.y = enemy.x, enemy.y
        self.floor_items.append(item)
        self.log(f"The {enemy.name} drops a {item.name}.")

    # --- プレイヤーの行動 (ターンを消費したかは戻り値で伝える。戻り値の形はメソッドごとに docstring に書く) ---
    def try_move(self, dx, dy):
        """隣のマスへ移動する。敵がいれば攻撃する。MoveResult を返す。"""
        p = self.player
        nx, ny = p.x + dx, p.y + dy
        target = self.enemy_at(nx, ny)
        if target:
            hp = target.hp
            for message in attack(p, target):
                self.log(message)
            self.record("attack", enemy=target.name, damage=hp - target.hp)
            if not target.is_alive:
                self.defeat(target)
                if self.victory:
                    return MoveResult(acted=False, reached_stairs=False)  # クリアしたので敵のターンは発生しない
            return MoveResult(acted=True, reached_stairs=False)
        if self.dungeon.is_walkable(nx, ny):
            p.x, p.y = nx, ny
            self.pick_up()  # 移動したら足元のアイテムを自動で拾う
            return MoveResult(acted=True, reached_stairs=self.on_stairs())
        return MoveResult(acted=False, reached_stairs=False)  # 壁にぶつかった場合はターンを消費しない

    def wait(self):
        """その場で1ターン待つ。待機はいつでもでき、ターンを消費するので True を返す。"""
        return True

    def try_descend(self):
        """階段を降りる。新しいフロアに移るので敵のターンは発生しない。"""
        if not self.on_stairs():
            self.log("There are no stairs here.")
            return
        self.floor += 1
        self.new_floor()
        self.log(f"You go down to floor {self.floor}.")
        if self.floor == LAST_FLOOR:
            self.log(f"You feel a terrible presence... The {BOSS_TYPE.name} awaits!")

    def pick_up(self, report_nothing=False):
        """足元のアイテムを拾う。拾えたら True を返す。"""
        p = self.player
        item = self.item_at(p.x, p.y)
        if item is None:
            if report_nothing:
                self.log("There is nothing here.")
            return False
        if not p.inventory.add(item):
            self.log(f"You see the {item.name}, but your bag is full.")
            return False
        self.floor_items.remove(item)
        self.log(f"You pick up the {item.name}.")
        self.record("pick_up", item=item.name)
        return True

    # --- インベントリのアイテム (Outcome を返す) ---
    def use(self, item):
        name = item.name
        used = use_item(self.player, item)
        self.log(used.message)
        if used.acted:
            self.record("use", item=name, kind=item.kind)
        # 使うことには失敗がないので、ターンを消費したらうまくいったことになる
        return Outcome(acted=used.acted, message=used.message, went_well=used.acted)

    def drop(self, item):
        p = self.player
        if not self.can_place_item(p.x, p.y):
            message = "You can't drop it here."
            self.log(message)
            return Outcome(acted=False, message=message, went_well=False)
        remove_item(p, item)
        item.x, item.y = p.x, p.y
        self.floor_items.append(item)
        message = f"You drop the {item.name}."
        self.log(message)
        self.record("drop", item=item.name)
        return Outcome(acted=True, message=message, went_well=True)

    def combine(self, first, second, discard=None):
        """合成する。discard は、特性が枠からあふれるときに捨てる特性。

        レシピのアイテムを初めて作ったら、図鑑に記録する (Outcome の new_recipe が True になる)。
        """
        key = crafting.recipe_key(first, second)
        names = (first.name, second.name)
        combined = crafting.combine(self.player, first, second, discard)
        self.log(combined.message)
        if combined.acted:
            self.record("combine", first=names[0], second=names[1], went_well=combined.went_well,
                        message=combined.message, **self.gear_fields())
        new_recipe = combined.acted and key in crafting.RECIPES and key not in self.known_recipes
        if new_recipe:
            self.known_recipes.add(key)
        return Outcome(acted=combined.acted, message=combined.message, went_well=combined.went_well,
                       item=combined.item, new_recipe=new_recipe)

    def traits_over_limit(self, first, second):
        """合成で特性が枠からあふれるなら、合わせた特性のリストを返す (あふれなければ None)。"""
        return crafting.traits_over_limit(first, second)
