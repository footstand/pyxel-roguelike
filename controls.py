"""キー入力の受け付けと、操作の一覧。"""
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
        ("I / B", "Inventory / Recipes"),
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


# キーの案内 (どのキーで何をするかは controls.py だけが知る)
KEY_HINTS = [
    "Move:Arrows/WASD  Wait:SPACE  Get:G  Items:I  Stairs:ENTER",
    "Press H to see all commands.",
]
STAIRS_HINT = "There are stairs here. Press ENTER to go down."
NEW_RECIPE_HINT = "New recipe! Press B to see your recipe book."


# キーボードのすべてのキー (インベントリの下の欄のメッセージを、どのキーでも消すため)
ALL_KEYS = [getattr(pyxel, name) for name in dir(pyxel) if name.startswith("KEY_") and name != "KEY_NONE"]


def show_key_hints(game):
    """ゲームを始めたときに、主な操作をログに出す。"""
    for hint in KEY_HINTS:
        game.log(hint)


def update(game, ui):
    """1フレーム分の入力を処理する。"""
    if ui.notice and any(pyxel.btnp(key) for key in ALL_KEYS):
        ui.notice = None  # 押したキーの処理で新しいメッセージが出れば、この後に出し直す
    if ui.confirm_quit:
        handle_quit_input(game, ui)
        return
    if ui.help_open:
        # ヘルプを開いている間はターンを進めない
        if pyxel.btnp(pyxel.KEY_H) or pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_BACKSPACE):
            ui.help_open = False
        return
    if ui.book_open:
        # 図鑑を開いている間もターンを進めない (インベントリの状態はそのまま残る)
        if pyxel.btnp(pyxel.KEY_B) or pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_BACKSPACE):
            ui.book_open = False
        return
    if pyxel.btnp(pyxel.KEY_H):
        ui.help_open = True
        return
    if pyxel.btnp(pyxel.KEY_B):
        ui.book_open = True
        return
    if game.game_over or game.victory:
        # 終わったゲームは失うものがないので、確認せずに終了する
        if pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_Q):
            game.quit()
            pyxel.quit()
        if pyxel.btnp(pyxel.KEY_R):
            game.reset()
            show_key_hints(game)
            ui.close_inventory()
        return
    if pyxel.btnp(pyxel.KEY_ESCAPE) or pyxel.btnp(pyxel.KEY_Q):
        ui.confirm_quit = True
        return
    if ui.inventory_open:
        acted, keep_open = handle_inventory_input(game, ui)
    else:
        acted, keep_open = handle_player_input(game, ui), False
    if acted:
        hp = game.player.hp
        game.end_player_turn()
        # 合成の後は結果が見えるよう開いたままにする。ただし敵が来ていたら、マップを見せるため閉じる
        in_danger = game.player.hp < hp or game.enemy_in_sight() or game.game_over or game.victory
        if ui.inventory_open and (not keep_open or in_danger):
            ui.close_inventory()


def handle_quit_input(game, ui):
    """終了確認画面の入力。Y で終了、N か ESC で戻る。"""
    if pyxel.btnp(pyxel.KEY_Y):
        game.quit()
        pyxel.quit()
    if pyxel.btnp(pyxel.KEY_N) or pyxel.btnp(pyxel.KEY_ESCAPE):
        ui.confirm_quit = False


def handle_player_input(game, ui):
    """ダンジョン画面の入力。ターンを消費する行動をしたら True を返す。"""
    for key, (dx, dy) in MOVE_KEYS.items():
        if pyxel.btnp(key, hold=10, repeat=4):
            return move(game, dx, dy)
    if pyxel.btnp(pyxel.KEY_SPACE):
        return True  # その場で待機
    if pyxel.btnp(pyxel.KEY_G):
        return game.pick_up(report_nothing=True)
    if pyxel.btnp(pyxel.KEY_I):
        ui.open_inventory()  # 開くだけならターンを消費しない
        return False  # 同じフレームの ENTER で階段を降りないよう、ここで終える
    if pyxel.btnp(pyxel.KEY_RETURN):
        game.try_descend()
    return False


def move(game, dx, dy):
    """移動か攻撃をする。ターンを消費したら True を返す。階段に乗ったら、降りるキーを知らせる。"""
    p = game.player
    before = (p.x, p.y)
    acted = game.try_move(dx, dy)
    if (p.x, p.y) != before and game.on_stairs():
        game.log(STAIRS_HINT)
    return acted


def handle_inventory_input(game, ui):
    """インベントリ画面の入力。(ターンを消費したか, 開いたままにしたいか) を返す。

    合成でターンを消費したら、結果が見えるよう開いたままにしたい (閉じるかは update がターンの後に決める)。
    それ以外でターンを消費したら閉じる。
    ログはインベントリに隠れるので、合成の結果と、ターンを消費しなかったときのメッセージ (失敗の理由) は
    下の欄にも出す。
    """
    recipes = len(game.known_recipes)
    outcome, combining = handle_inventory_keys(game, ui)
    if outcome is None:  # カーソルを動かしただけなど、アイテムに何もしなかった
        return False, False
    acted = outcome.acted
    messages = [outcome.message]
    if len(game.known_recipes) > recipes:
        game.log(NEW_RECIPE_HINT)
        messages.append(NEW_RECIPE_HINT)
    if combining or not acted:
        # うまくいったら緑、できなかったときや特性の段階上げに失敗したときはオレンジ
        ui.show_notice(messages, 11 if outcome.went_well else 9)
    if acted and not combining:
        ui.close_inventory()
    return acted, acted and combining


def handle_inventory_keys(game, ui):
    """インベントリ画面のキーを処理する。(game.Outcome, 合成を試したか) を返す。

    アイテムを使う・捨てる・合成するのどれもしなかったら、Outcome のかわりに None を返す。
    """
    if ui.trait_choice:
        return handle_trait_choice_input(game, ui), True
    if pyxel.btnp(pyxel.KEY_I) or pyxel.btnp(pyxel.KEY_BACKSPACE):
        if ui.combine_first:
            ui.combine_first = None  # 合成の選択だけ取り消す
        else:
            ui.close_inventory()
        return None, False
    items = game.player.inventory.items
    if not items:
        return None, False
    if pyxel.btnp(pyxel.KEY_UP, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_W, hold=10, repeat=4):
        ui.move_cursor(-1, len(items))
    if pyxel.btnp(pyxel.KEY_DOWN, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_S, hold=10, repeat=4):
        ui.move_cursor(1, len(items))
    item = items[ui.cursor]
    if pyxel.btnp(pyxel.KEY_RETURN) or pyxel.btnp(pyxel.KEY_Z):
        return game.use(item), False
    if pyxel.btnp(pyxel.KEY_X):
        return game.drop(item), False
    if pyxel.btnp(pyxel.KEY_C):
        return select_for_combine(game, ui, item), True
    return None, False


def select_for_combine(game, ui, item):
    """1回目の C で1つめを選び、2回目の C で合成する。合成を試したら Outcome、まだなら None を返す。"""
    if ui.combine_first is None:
        ui.combine_first = item
        return None
    if ui.combine_first is item:
        ui.combine_first = None  # 同じものをもう一度選んだら取り消し
        return None
    first, ui.combine_first = ui.combine_first, None
    traits = game.traits_over_limit(first, item)
    if traits:
        ui.start_trait_choice(first, item, traits)  # 捨てる特性を選んでから合成する
        return None
    return combine(game, ui, first, item)


def combine(game, ui, first, second, discard=None):
    """合成し、合成できたら結果のアイテムにカーソルを合わせる。game.Outcome を返す。"""
    items = game.player.inventory.items
    before = list(items)
    outcome = game.combine(first, second, discard)
    if outcome.acted:
        # レシピなら新しくできたアイテム、それ以外は残った方の装備
        made = [item for item in items if item not in before]
        kept = [item for item in (first, second) if item in items]
        result = (made + kept or [None])[0]
        if result is not None:
            ui.cursor = items.index(result)
    return outcome


def handle_trait_choice_input(game, ui):
    """捨てる特性を選ぶ画面の入力。選んで合成を試したら Outcome、まだなら None を返す。"""
    first, second, traits = ui.trait_choice
    if pyxel.btnp(pyxel.KEY_I) or pyxel.btnp(pyxel.KEY_BACKSPACE):
        ui.cancel_trait_choice()  # 合成をやめて、インベントリに戻る
        return None
    if pyxel.btnp(pyxel.KEY_UP, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_W, hold=10, repeat=4):
        ui.trait_cursor = (ui.trait_cursor - 1) % len(traits)
    if pyxel.btnp(pyxel.KEY_DOWN, hold=10, repeat=4) or pyxel.btnp(pyxel.KEY_S, hold=10, repeat=4):
        ui.trait_cursor = (ui.trait_cursor + 1) % len(traits)
    if pyxel.btnp(pyxel.KEY_RETURN) or pyxel.btnp(pyxel.KEY_Z) or pyxel.btnp(pyxel.KEY_C):
        ui.cancel_trait_choice()  # 合成できなかったとき (素材の特性を捨てたときなど) も画面を閉じる
        return combine(game, ui, first, second, discard=traits[ui.trait_cursor])
    return None
