"""ゲームの状態と、行動・ターンの進め方 (入力と描画は持たない)."""
import random

from config import FOV_RADIUS, ITEMS_PER_FLOOR, LAST_FLOOR, LOG_LINES, MAP_H, MAP_W
from dungeon import Dungeon
from entities import Player, attack, is_occupied, spawn_boss, spawn_enemy
from crafting import combine
from items import drop_item, random_item, use_item


class Game:
    def __init__(self):
        self.confirm_quit = False
        self.help_open = False
        self.reset()

    # --- 状態管理 ---
    def reset(self):
        self.floor = 1
        self.player = Player()
        self.messages = []
        self.game_over = False
        self.victory = False
        self.close_inventory()
        self.cursor = 0
        self.new_floor()
        self.log(f"Welcome! Defeat the boss on floor {LAST_FLOOR}.")
        self.log("Move:Arrows/WASD  Wait:SPACE  Get:G  Items:I  Stairs:ENTER")
        self.log("Press H to see all commands.")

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

    def update_fov(self):
        p = self.player
        self.visible = self.dungeon.compute_fov(p.x, p.y, FOV_RADIUS)

    def can_place_item(self, x, y):
        """階段の上と、すでにアイテムがある場所には置かない."""
        return (x, y) != self.dungeon.stairs and self.item_at(x, y) is None

    def log(self, text):
        """メッセージを追加する。表示は最新 LOG_LINES 行なので、それより古いものは捨てる.

        画面幅での折り返しは描画側で行う (1つのメッセージは1行以上になるので、LOG_LINES 個あれば足りる)。
        """
        self.messages.append(text)
        self.messages = self.messages[-LOG_LINES:]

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
        """ターン制: プレイヤーが1回行動したら敵も1回ずつ行動する."""
        self.enemy_turn()
        self.update_fov()

    def enemy_turn(self):
        for enemy in self.enemies:
            message = enemy.act(self.player, self.dungeon, self.enemies)
            if message:
                self.log(message)
            if not self.player.is_alive:
                self.game_over = True
                self.log("You died... Press R to restart.")
                return

    # --- プレイヤーの行動 (ターンを消費したら True を返す) ---
    def try_move(self, dx, dy):
        p = self.player
        nx, ny = p.x + dx, p.y + dy
        target = self.enemy_at(nx, ny)
        if target:
            self.log(attack(p, target))
            if not target.is_alive:
                self.enemies.remove(target)
                self.log(f"The {target.name} is defeated. +{target.exp} EXP")
                for level in p.gain_exp(target.exp):
                    self.log(f"Level up! You are now level {level}.")
                if target.is_boss:
                    self.victory = True
                    self.log("You conquered the dungeon! Press R to play again.")
                    return False  # クリアしたので敵のターンは発生しない
            return True
        if self.dungeon.is_walkable(nx, ny):
            p.x, p.y = nx, ny
            self.pick_up()  # 移動したら足元のアイテムを自動で拾う
            if (nx, ny) == self.dungeon.stairs:
                self.log("There are stairs here. Press ENTER to go down.")
            return True
        return False  # 壁にぶつかった場合はターンを消費しない

    def try_descend(self):
        """階段を降りる。新しいフロアに移るので敵のターンは発生しない."""
        if (self.player.x, self.player.y) != self.dungeon.stairs:
            self.log("There are no stairs here.")
            return
        self.floor += 1
        self.new_floor()
        self.log(f"You go down to floor {self.floor}.")
        if self.floor == LAST_FLOOR:
            self.log("You feel a terrible presence... The Dragon awaits!")

    def pick_up(self, report_nothing=False):
        """足元のアイテムを拾う。拾えたら True を返す."""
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
        return True

    # --- インベントリ ---
    def open_inventory(self):
        self.inventory_open = True
        self.cursor = 0
        self.combine_first = None  # 合成の1つめに選んだアイテム

    def close_inventory(self):
        self.inventory_open = False
        self.combine_first = None

    def move_cursor(self, step):
        items = self.player.inventory.items
        self.cursor = (self.cursor + step) % len(items)

    def use(self, item):
        message, acted = use_item(self.player, item)
        self.log(message)
        if acted:
            self.close_inventory()
        return acted

    def drop(self, item):
        p = self.player
        if not self.can_place_item(p.x, p.y):
            self.log("You can't drop it here.")
            return False
        drop_item(p, item)
        item.x, item.y = p.x, p.y
        self.floor_items.append(item)
        self.log(f"You drop the {item.name}.")
        self.close_inventory()
        return True

    def select_for_combine(self, item):
        """1回目の C で1つめを選び、2回目の C で合成する。合成できたら True."""
        if self.combine_first is None:
            self.combine_first = item
            return False
        if self.combine_first is item:
            self.combine_first = None  # 同じものをもう一度選んだら取り消し
            return False
        message, combined = combine(self.player, self.combine_first, item)
        self.log(message)
        self.combine_first = None
        if combined:
            self.close_inventory()
        return combined
