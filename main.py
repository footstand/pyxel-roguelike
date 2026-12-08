"""ゲームループと画面・入力."""
import os
import random

import pyxel

from dungeon import STAIRS, WALL, Dungeon
from entities import Player, attack, exp_for_level, is_occupied, spawn_boss, spawn_enemy
from items import combine, drop_item, is_equipped, random_item, use_item

SCREEN_W = 384
SCREEN_H = 288
TILE = 12
MAP_W = SCREEN_W // TILE  # 32
MAP_H = 19  # 228px 分をマップ、残り 60px を UI に使う
UI_Y = MAP_H * TILE
LOG_LINES = 3
LINE_H = 14  # フォント 1行分の高さ

# マップの記号も UI の文字も、pyxel に同梱されている 12px のピクセルフォントで描く
# (見つからなければ pyxel 標準の 4x6 フォントにする)
FONT_PATH = os.path.join(
    os.path.dirname(pyxel.__file__), "examples", "assets", "PixelMplus12-Regular.ttf"
)
FONT_SIZE = 12
FONT_TOP = 1  # このフォントは描いた y の 1px 下から字が始まる

MOVE_KEYS = {
    pyxel.KEY_UP: (0, -1),
    pyxel.KEY_DOWN: (0, 1),
    pyxel.KEY_LEFT: (-1, 0),
    pyxel.KEY_RIGHT: (1, 0),
    pyxel.KEY_W: (0, -1),
    pyxel.KEY_S: (0, 1),
    pyxel.KEY_A: (-1, 0),
    pyxel.KEY_D: (1, 0),
}
ITEMS_PER_FLOOR = (2, 4)  # 1フロアに置くアイテム数の範囲
LAST_FLOOR = 10  # ボスがいる最深階
# H キーで開くヘルプに並べる操作の一覧
HELP_SECTIONS = [
    ("DUNGEON", [
        ("Arrows/WASD", "Move / Attack"),
        ("SPACE", "Wait 1 turn"),
        ("G", "Pick up item"),
        ("I", "Open inventory"),
        ("ENTER", "Go down stairs"),
        ("R", "Restart (game end)"),
        ("H", "Show this help"),
        ("ESC/Q", "Quit"),
    ]),
    ("INVENTORY", [
        ("Up/Down W/S", "Select item"),
        ("ENTER/Z", "Use / Equip"),
        ("X", "Drop"),
        ("C", "Combine 2 items"),
        ("I/BACKSPACE", "Close / Cancel"),
    ]),
]

FOV_RADIUS = 6  # プレイヤーの視界の半径 (マス)


class Game:
    font = None  # None なら pyxel 標準フォント

    def __init__(self):
        # ESC で即終了しないよう pyxel 標準の終了キーを無効にし、確認画面を出す
        pyxel.init(SCREEN_W, SCREEN_H, title="Pyxel Roguelike", quit_key=pyxel.KEY_NONE)
        self.confirm_quit = False
        self.help_open = False
        if os.path.exists(FONT_PATH):
            self.font = pyxel.Font(FONT_PATH, FONT_SIZE)
        self.reset()
        pyxel.run(self.update, self.draw)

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
        """メッセージを追加する。画面幅に収まらなければ単語の区切りで折り返す."""
        self.messages.extend(self.wrap(text, SCREEN_W - 8))
        self.messages = self.messages[-LOG_LINES:]

    def wrap(self, text, max_w):
        lines = []
        line = ""
        for word in text.split(" "):
            candidate = f"{line} {word}" if line else word
            if line and self.text_width(candidate) > max_w:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
        return lines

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

    # --- 更新 ---
    def update(self):
        if self.confirm_quit:
            self.handle_quit_input()
            return
        if self.help_open:
            # ヘルプを開いている間はターンを進めない
            if pyxel.btnp(pyxel.KEY_H) or pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_BACKSPACE):
                self.help_open = False
            return
        if pyxel.btnp(pyxel.KEY_H):
            self.help_open = True
            return
        if pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_Q):
            self.confirm_quit = True
            return
        if self.game_over or self.victory:
            if pyxel.btnp(pyxel.KEY_R):
                self.reset()
            return
        if self.inventory_open:
            acted = self.handle_inventory_input()
        else:
            acted = self.handle_player_input()
        # ターン制: プレイヤーが1回行動したら敵も1回ずつ行動する
        if acted:
            self.enemy_turn()
            self.update_fov()

    def handle_quit_input(self):
        """終了確認画面の入力。Y で終了、N か ESC で戻る."""
        if pyxel.btnp(pyxel.KEY_Y):
            pyxel.quit()
        if pyxel.btnp(pyxel.KEY_N) or pyxel.btnp(pyxel.KEY_ESCAPE):
            self.confirm_quit = False

    def handle_player_input(self):
        """入力を処理し、ターンを消費する行動をしたら True を返す."""
        for key, (dx, dy) in MOVE_KEYS.items():
            if pyxel.btnp(key, hold=10, repeat=4):
                return self.try_move(dx, dy)
        if pyxel.btnp(pyxel.KEY_SPACE):
            return True  # その場で待機
        if pyxel.btnp(pyxel.KEY_G):
            return self.pick_up(report_nothing=True)
        if pyxel.btnp(pyxel.KEY_I):
            self.open_inventory()  # 開くだけならターンを消費しない
        if pyxel.btnp(pyxel.KEY_RETURN):
            self.try_descend()  # 新しいフロアに移るので敵のターンは発生しない
        return False

    def open_inventory(self):
        self.inventory_open = True
        self.cursor = 0
        self.combine_first = None  # 合成の1つめに選んだアイテム

    def close_inventory(self):
        self.inventory_open = False
        self.combine_first = None

    def handle_inventory_input(self):
        """インベントリ画面の入力。ターンを消費する行動をしたら True を返す."""
        if pyxel.btnp(pyxel.KEY_I) or pyxel.btnp(pyxel.KEY_BACKSPACE):
            if self.combine_first:
                self.combine_first = None  # 合成の選択だけ取り消す
            else:
                self.close_inventory()
            return False
        items = self.player.inventory.items
        if not items:
            return False
        if pyxel.btnp(pyxel.KEY_UP, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_W, hold=10, repeat=4):
            self.cursor = (self.cursor - 1) % len(items)
        if pyxel.btnp(pyxel.KEY_DOWN, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_S, hold=10, repeat=4):
            self.cursor = (self.cursor + 1) % len(items)
        item = items[self.cursor]
        if pyxel.btnp(pyxel.KEY_RETURN) or pyxel.btnp(pyxel.KEY_Z):
            message, acted = use_item(self.player, item)
            self.log(message)
            if acted:
                self.close_inventory()
            return acted
        if pyxel.btnp(pyxel.KEY_X):
            return self.drop(item)
        if pyxel.btnp(pyxel.KEY_C):
            return self.select_for_combine(item)
        return False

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
        if (self.player.x, self.player.y) != self.dungeon.stairs:
            self.log("There are no stairs here.")
            return
        self.floor += 1
        self.new_floor()
        self.log(f"You go down to floor {self.floor}.")
        if self.floor == LAST_FLOOR:
            self.log("You feel a terrible presence... The Dragon awaits!")

    def enemy_turn(self):
        for enemy in self.enemies:
            message = enemy.act(self.player, self.dungeon, self.enemies)
            if message:
                self.log(message)
            if not self.player.is_alive:
                self.game_over = True
                self.log("You died... Press R to restart.")
                return

    # --- 描画 ---
    def draw(self):
        pyxel.cls(0)
        self.draw_map()
        self.draw_items()
        self.draw_entities()
        self.draw_ui()
        if self.inventory_open:
            self.draw_inventory()
        if self.game_over:
            self.draw_game_over()
        if self.victory:
            self.draw_victory()
        if self.help_open:
            self.draw_help()
        if self.confirm_quit:
            self.draw_confirm_quit()

    def draw_map(self):
        """見えているマスは明るく、以前に見たマスは暗く描く。未探索のマスは描かない."""
        for y, row in enumerate(self.dungeon.tiles):
            for x, tile in enumerate(row):
                if (x, y) in self.visible:
                    wall, floor, stairs, stairs_char = 5, 13, 4, 7
                elif (x, y) in self.dungeon.explored:
                    wall, floor, stairs, stairs_char = 1, 1, 1, 4
                else:
                    continue
                px, py = x * TILE, y * TILE
                if tile == WALL:
                    pyxel.rect(px, py, TILE, TILE, wall)
                elif tile == STAIRS:
                    pyxel.rect(px, py, TILE, TILE, stairs)
                    self.draw_glyph(x, y, ">", stairs_char)
                else:
                    pyxel.pset(px + TILE // 2, py + TILE // 2, floor)

    def draw_items(self):
        for item in self.floor_items:
            if (item.x, item.y) in self.visible:
                self.draw_glyph(item.x, item.y, item.char, item.color, clear=True)

    def draw_entities(self):
        for entity in self.enemies + [self.player]:
            if (entity.x, entity.y) in self.visible:
                self.draw_glyph(entity.x, entity.y, entity.char, entity.color, clear=True)

    def draw_glyph(self, tx, ty, char, color, clear=False):
        """マップのマス (tx, ty) の中央に1文字描く。clear なら先にマスを黒く塗る."""
        px, py = tx * TILE, ty * TILE
        if clear:
            pyxel.rect(px, py, TILE, TILE, 0)
        glyph_h = FONT_SIZE if self.font else 6
        top = FONT_TOP if self.font else 0
        pyxel.text(
            px + (TILE - self.text_width(char)) // 2,
            py + (TILE - glyph_h) // 2 - top,
            char,
            color,
            self.font,
        )

    def draw_ui(self):
        pyxel.line(0, UI_Y, SCREEN_W - 1, UI_Y, 13)
        p = self.player
        y = UI_Y + 4
        # 左から順に並べる (数字の桁が増えても重ならないように)
        x = self.ui_text(6, y, f"FLOOR {self.floor}", 7) + 14
        x = self.ui_text(x, y, f"HP {p.hp}/{p.max_hp}", 7) + 6

        # HP バー: 残りが少ないと赤くする
        hp_color = 8 if p.hp <= p.max_hp // 4 else 11
        bar_w = 60
        pyxel.rect(x, y + 4, bar_w, 6, 1)
        pyxel.rect(x, y + 4, bar_w * p.hp // p.max_hp, 6, hp_color)
        x += bar_w + 14

        x = self.ui_text(x, y, f"ATK {p.atk}", 7) + 12
        x = self.ui_text(x, y, f"DEF {p.defense}", 7) + 12
        x = self.ui_text(x, y, f"LV {p.level}", 7) + 6

        # EXP バー: 今のレベルから次のレベルまでの進み具合
        prev = exp_for_level(p.level)
        exp_w = 40
        pyxel.rect(x, y + 4, exp_w, 6, 1)
        pyxel.rect(x, y + 4, exp_w * (p.exp - prev) // (p.next_exp - prev), 6, 10)

        for i, message in enumerate(self.messages):
            color = 7 if i == len(self.messages) - 1 else 13
            self.ui_text(6, UI_Y + 18 + i * LINE_H, message, color)

    def draw_inventory(self):
        w, h = 280, SCREEN_H - 16
        x, y = (SCREEN_W - w) // 2, 8
        pyxel.rect(x, y, w, h, 0)
        pyxel.rectb(x, y, w, h, 7)
        inventory = self.player.inventory
        self.ui_text(x + 10, y + 7, f"INVENTORY  {len(inventory.items)}/{inventory.capacity}", 7)
        pyxel.line(x + 4, y + 24, x + w - 5, y + 24, 5)
        if not inventory.items:
            self.ui_text(x + 24, y + 32, "(empty)", 13)
        for i, item in enumerate(inventory.items):
            row_y = y + 32 + i * LINE_H
            if i == self.cursor:
                pyxel.rect(x + 3, row_y - 1, w - 6, LINE_H, 1)
                self.ui_text(x + 10, row_y, ">", 10)
            self.ui_text(x + 24, row_y, item.char, item.color)
            label = item.name + (" (E)" if is_equipped(self.player, item) else "")
            is_first = item is self.combine_first
            self.ui_text(x + 38, row_y, label, 10 if is_first else 7)
            if is_first:
                self.ui_text(x + w - 20, row_y, "*", 10)  # 合成の1つめの印
        pyxel.line(x + 4, y + h - 44, x + w - 5, y + h - 44, 5)
        if self.combine_first:
            self.ui_text(x + 10, y + h - 38, f"Combine {self.combine_first.name} with?", 10)
            self.ui_text(x + 10, y + h - 20, "C:combine  I:cancel", 13)
            return
        if inventory.items:
            self.ui_text(x + 10, y + h - 38, inventory.items[self.cursor].describe(), 6)
        self.ui_text(x + 10, y + h - 20, "ENTER:use  X:drop  C:combine  I:close", 13)

    def draw_game_over(self):
        w, h = 200, 56
        x = (SCREEN_W - w) // 2
        y = (UI_Y - h) // 2
        pyxel.rect(x, y, w, h, 0)
        pyxel.rectb(x, y, w, h, 8)
        self.text_center(y + 12, "GAME OVER", 8)
        self.text_center(y + 32, "PRESS R TO RESTART", 7)

    def draw_victory(self):
        w, h = 200, 56
        x = (SCREEN_W - w) // 2
        y = (UI_Y - h) // 2
        pyxel.rect(x, y, w, h, 0)
        pyxel.rectb(x, y, w, h, 10)
        self.text_center(y + 12, "YOU WIN!", 10)
        self.text_center(y + 32, "PRESS R TO PLAY AGAIN", 7)

    def draw_help(self):
        w, h = 280, SCREEN_H - 16
        x, y = (SCREEN_W - w) // 2, 8
        pyxel.rect(x, y, w, h, 0)
        pyxel.rectb(x, y, w, h, 7)
        self.ui_text(x + 10, y + 7, "HELP", 7)
        pyxel.line(x + 4, y + 24, x + w - 5, y + 24, 5)
        row_y = y + 30
        for title, commands in HELP_SECTIONS:
            self.ui_text(x + 10, row_y, title, 10)
            row_y += LINE_H
            for key, action in commands:
                self.ui_text(x + 18, row_y, key, 7)
                self.ui_text(x + 106, row_y, action, 13)
                row_y += LINE_H
            row_y += 4
        pyxel.line(x + 4, y + h - 26, x + w - 5, y + h - 26, 5)
        self.ui_text(x + 10, y + h - 20, "H/ESC:close", 13)

    def draw_confirm_quit(self):
        w, h = 200, 56
        x = (SCREEN_W - w) // 2
        y = (UI_Y - h) // 2
        pyxel.rect(x, y, w, h, 0)
        pyxel.rectb(x, y, w, h, 7)
        self.text_center(y + 12, "QUIT GAME?", 7)
        self.text_center(y + 32, "Y:QUIT  N:BACK", 13)

    # --- 文字 ---
    def ui_text(self, x, y, text, color):
        """フォントで描き、描いた文字列の右端の x を返す."""
        pyxel.text(x, y, text, color, self.font)
        return x + self.text_width(text)

    def text_width(self, text):
        return self.font.text_width(text) if self.font else len(text) * 4

    def text_center(self, y, text, color):
        self.ui_text((SCREEN_W - self.text_width(text)) // 2, y, text, color)


if __name__ == "__main__":
    Game()
