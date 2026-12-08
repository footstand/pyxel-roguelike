"""キー入力の受け付けと、操作の一覧."""
import pyxel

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


def update(game):
    """1フレーム分の入力を処理する."""
    if game.confirm_quit:
        handle_quit_input(game)
        return
    if game.help_open:
        # ヘルプを開いている間はターンを進めない
        if pyxel.btnp(pyxel.KEY_H) or pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_BACKSPACE):
            game.help_open = False
        return
    if pyxel.btnp(pyxel.KEY_H):
        game.help_open = True
        return
    if pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_Q):
        game.confirm_quit = True
        return
    if game.game_over or game.victory:
        if pyxel.btnp(pyxel.KEY_R):
            game.reset()
        return
    if game.inventory_open:
        acted = handle_inventory_input(game)
    else:
        acted = handle_player_input(game)
    if acted:
        game.end_player_turn()


def handle_quit_input(game):
    """終了確認画面の入力。Y で終了、N か ESC で戻る."""
    if pyxel.btnp(pyxel.KEY_Y):
        pyxel.quit()
    if pyxel.btnp(pyxel.KEY_N) or pyxel.btnp(pyxel.KEY_ESCAPE):
        game.confirm_quit = False


def handle_player_input(game):
    """ダンジョン画面の入力。ターンを消費する行動をしたら True を返す."""
    for key, (dx, dy) in MOVE_KEYS.items():
        if pyxel.btnp(key, hold=10, repeat=4):
            return game.try_move(dx, dy)
    if pyxel.btnp(pyxel.KEY_SPACE):
        return True  # その場で待機
    if pyxel.btnp(pyxel.KEY_G):
        return game.pick_up(report_nothing=True)
    if pyxel.btnp(pyxel.KEY_I):
        game.open_inventory()  # 開くだけならターンを消費しない
        return False  # 同じフレームの ENTER で階段を降りないよう、ここで終える
    if pyxel.btnp(pyxel.KEY_RETURN):
        game.try_descend()
    return False


def handle_inventory_input(game):
    """インベントリ画面の入力。ターンを消費する行動をしたら True を返す."""
    if pyxel.btnp(pyxel.KEY_I) or pyxel.btnp(pyxel.KEY_BACKSPACE):
        if game.combine_first:
            game.combine_first = None  # 合成の選択だけ取り消す
        else:
            game.close_inventory()
        return False
    items = game.player.inventory.items
    if not items:
        return False
    if pyxel.btnp(pyxel.KEY_UP, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_W, hold=10, repeat=4):
        game.move_cursor(-1)
    if pyxel.btnp(pyxel.KEY_DOWN, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_S, hold=10, repeat=4):
        game.move_cursor(1)
    item = items[game.cursor]
    if pyxel.btnp(pyxel.KEY_RETURN) or pyxel.btnp(pyxel.KEY_Z):
        return game.use(item)
    if pyxel.btnp(pyxel.KEY_X):
        return game.drop(item)
    if pyxel.btnp(pyxel.KEY_C):
        return game.select_for_combine(item)
    return False
