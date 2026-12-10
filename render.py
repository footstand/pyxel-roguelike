"""画面の描画 (マップ・UI・各種ウィンドウ)."""
import pyxel

from config import LINE_H, LOG_LINES, SCREEN_H, SCREEN_W, TILE, UI_Y
from controls import HELP_SECTIONS
from crafting import RECIPES, basic_rules, raise_preview
from dungeon import STAIRS, WALL
from entities import exp_for_level
from items import MAX_TRAITS, TRAITS, is_equipped, trait_label


NOTICE_LINES = 4  # インベントリの下の欄に出せるメッセージの行数


def draw(game, ui, writer):
    pyxel.cls(0)
    draw_map(game, writer)
    draw_items(game, writer)
    draw_entities(game, writer)
    draw_status(game, writer)
    if ui.inventory_open:
        draw_inventory(game, ui, writer)
    if game.game_over:
        draw_dialog(writer, 8, "GAME OVER", 8, "PRESS R TO RESTART", 7)
    if game.victory:
        draw_dialog(writer, 10, "YOU WIN!", 10, "PRESS R TO PLAY AGAIN", 7)
    if ui.book_open:
        draw_book(game, writer)
    if ui.help_open:
        draw_help(writer)
    if ui.confirm_quit:
        draw_dialog(writer, 7, "QUIT GAME?", 7, "Y:QUIT  N:BACK", 13)


def draw_map(game, writer):
    """見えているマスは明るく、以前に見たマスは暗く描く。未探索のマスは描かない."""
    for y, row in enumerate(game.dungeon.tiles):
        for x, tile in enumerate(row):
            if (x, y) in game.visible:
                wall, floor, stairs, stairs_char = 5, 13, 4, 7
            elif (x, y) in game.dungeon.explored:
                wall, floor, stairs, stairs_char = 1, 1, 1, 4
            else:
                continue
            px, py = x * TILE, y * TILE
            if tile == WALL:
                pyxel.rect(px, py, TILE, TILE, wall)
            elif tile == STAIRS:
                pyxel.rect(px, py, TILE, TILE, stairs)
                writer.glyph(x, y, ">", stairs_char)
            else:
                pyxel.pset(px + TILE // 2, py + TILE // 2, floor)


def draw_items(game, writer):
    for item in game.floor_items:
        if (item.x, item.y) in game.visible:
            writer.glyph(item.x, item.y, item.char, item.color, clear=True)


# ボスは残りHPが減ると色が変わる (残りの割合がこれ以下なら, 色)。弱っていくのが見て分かるように
BOSS_HP_COLORS = ((0.25, 8), (0.5, 9))


def entity_color(entity):
    if getattr(entity, "is_boss", False):
        for ratio, color in BOSS_HP_COLORS:
            if entity.hp <= entity.max_hp * ratio:
                return color
    return entity.color


def draw_entities(game, writer):
    for entity in game.enemies + [game.player]:
        if (entity.x, entity.y) in game.visible:
            writer.glyph(entity.x, entity.y, entity.char, entity_color(entity), clear=True)


def draw_status(game, writer):
    """画面下のステータス (階・HP・ATK・DEF・レベル) とメッセージ欄."""
    pyxel.line(0, UI_Y, SCREEN_W - 1, UI_Y, 13)
    p = game.player
    y = UI_Y + 4
    # 左から順に並べる (数字の桁が増えても重ならないように)
    x = writer.draw(6, y, f"FLOOR {game.floor}", 7) + 14
    x = writer.draw(x, y, f"HP {p.hp}/{p.max_hp}", 7) + 6

    # HP バー: 残りが少ないと赤くする
    hp_color = 8 if p.hp <= p.max_hp // 4 else 11
    bar_w = 60
    pyxel.rect(x, y + 4, bar_w, 6, 1)
    pyxel.rect(x, y + 4, bar_w * p.hp // p.max_hp, 6, hp_color)
    x += bar_w + 14

    x = writer.draw(x, y, f"ATK {p.atk}", 7) + 12
    x = writer.draw(x, y, f"DEF {p.defense}", 7) + 12
    x = writer.draw(x, y, f"LV {p.level}", 7) + 6

    # EXP バー: 今のレベルから次のレベルまでの進み具合
    prev = exp_for_level(p.level)
    exp_w = 40
    pyxel.rect(x, y + 4, exp_w, 6, 1)
    pyxel.rect(x, y + 4, exp_w * (p.exp - prev) // (p.next_exp - prev), 6, 10)

    # メッセージは画面幅に収まらなければ単語の区切りで折り返し、最新の LOG_LINES 行を出す
    lines = [line for message in game.messages for line in writer.wrap(message, SCREEN_W - 8)]
    lines = lines[-LOG_LINES:]
    for i, line in enumerate(lines):
        color = 7 if i == len(lines) - 1 else 13
        writer.draw(6, UI_Y + 18 + i * LINE_H, line, color)


def draw_window(writer, title):
    """画面中央の大きなウィンドウの枠とタイトルを描き、左上の座標と大きさを返す."""
    w, h = 296, SCREEN_H - 16
    x, y = (SCREEN_W - w) // 2, 8
    pyxel.rect(x, y, w, h, 0)
    pyxel.rectb(x, y, w, h, 7)
    writer.draw(x + 10, y + 7, title, 7)
    pyxel.line(x + 4, y + 24, x + w - 5, y + 24, 5)
    return x, y, w, h


def draw_inventory(game, ui, writer):
    inventory = game.player.inventory
    x, y, w, h = draw_window(writer, f"INVENTORY  {len(inventory.items)}/{inventory.capacity}")
    if not inventory.items:
        writer.draw(x + 24, y + 32, "(empty)", 13)
    for i, item in enumerate(inventory.items):
        row_y = y + 32 + i * LINE_H
        if i == ui.cursor:
            pyxel.rect(x + 3, row_y - 1, w - 6, LINE_H, 1)
            writer.draw(x + 10, row_y, ">", 10)
        writer.draw(x + 24, row_y, item.char, item.color)
        label = item.name + (" (E)" if is_equipped(game.player, item) else "")
        is_first = item is ui.combine_first
        writer.draw(x + 38, row_y, label, 10 if is_first else 7)
        if item.traits:  # 特性は行の右側に並べる (効いていない特性は暗くする)
            off = inactive_traits(game.player, item)
            # カーソル行は背景が色 1 で、色 5 だと溶け込むので灰色にする
            off_color = 13 if i == ui.cursor else 5
            labels = [item.trait_label(trait) for trait in item.traits]
            tx = x + w - 28 - writer.width(" ".join(labels))
            for trait, label in zip(item.traits, labels):
                tx = writer.draw(tx, row_y, label, off_color if trait in off else 6) + writer.width(" ")
        if is_first:
            writer.draw(x + w - 20, row_y, "*", 10)  # 合成の1つめの印
    # 下の欄: 選んでいるアイテムの説明と特性 (合成中は1行目に合成の案内を出す)
    pyxel.line(x + 4, y + h - 88, x + w - 5, y + h - 88, 5)
    if ui.trait_choice:  # 捨てる特性を選んでいる間は、その特性の説明を出す
        first, second, traits = ui.trait_choice
        trait = traits[ui.trait_cursor]
        level = choice_level(first, second, trait)
        writer.draw(x + 10, y + h - 82, f"{trait_label(trait, level)}: {TRAITS[trait][1][level - 1]}", 6)
        draw_trait_choice(ui, writer)
        return
    if ui.notice:  # 合成の結果や失敗の理由 (ログはこの窓に隠れるので、ここに出す)
        messages, color = ui.notice
        lines = [line for message in messages for line in writer.wrap(message, w - 20)]
        for i, line in enumerate(lines[-NOTICE_LINES:]):
            writer.draw(x + 10, y + h - 82 + i * LINE_H, line, color)
    elif ui.combine_first:
        writer.draw(x + 10, y + h - 82, f"Combine {ui.combine_first.name} with?", 10)
    elif inventory.items:
        writer.draw(x + 10, y + h - 82, inventory.items[ui.cursor].describe(), 6)
    # 特性の段階を上げる合成なら、選ぶ前に成功率を出す (特性の説明のかわりに)
    preview = None
    if ui.combine_first and inventory.items and not ui.notice:
        preview = raise_preview(ui.combine_first, inventory.items[ui.cursor])
    if preview:
        trait, level, chance = preview
        text = f"{trait_label(trait, level)} -> {trait_label(trait, level + 1)}: {round(chance * 100)}%"
        writer.draw(x + 10, y + h - 68, text, 13 if chance >= 1 else 9)
        if chance < 1:
            writer.draw(x + 10, y + h - 54, f"If it fails, {trait} is lost.", 9)
    elif inventory.items and not ui.notice:
        item = inventory.items[ui.cursor]
        off = inactive_traits(game.player, item)
        for i, trait in enumerate(item.traits):
            label = item.trait_label(trait)
            if trait in off:
                text, color = f"{label} (off): Only 1 healing trait works.", 5
            else:
                text, color = f"{label}: {item.trait_description(trait)}", 13
                if trait in item.trait_turns:  # ターン数で消える特性は残りも出す
                    text = f"{text[:-1]} ({item.trait_turns[trait]} left)"
            writer.draw(x + 10, y + h - 68 + i * LINE_H, text, color)
    if ui.combine_first:
        writer.draw(x + 10, y + h - 20, "C:combine  B:book  I:cancel", 13)
    else:
        writer.draw(x + 10, y + h - 20, "ENTER:use  X:drop  C:combine  B:book  I:close", 13)


def inactive_traits(player, item):
    """装備中のアイテムで、回復系が重なって効いていない特性のリスト."""
    if not is_equipped(player, item):
        return []
    active = player.active_traits()
    return [t for t in item.traits if t not in active]


def draw_trait_choice(ui, writer):
    """合成で特性が枠からあふれたとき、捨てる特性を選ぶ小さなウィンドウ."""
    first, second, traits = ui.trait_choice
    w, h = 240, 64 + len(traits) * LINE_H
    x, y = (SCREEN_W - w) // 2, 67  # アイテムの行の境目に合わせ、下の説明欄には重ねない
    pyxel.rect(x, y, w, h, 0)
    pyxel.rectb(x, y, w, h, 10)
    writer.draw(x + 10, y + 8, f"Too many traits (max {MAX_TRAITS}).", 10)
    writer.draw(x + 10, y + 8 + LINE_H, "Choose one to discard.", 7)
    for i, trait in enumerate(traits):
        row_y = y + 12 + (i + 2) * LINE_H
        if i == ui.trait_cursor:
            pyxel.rect(x + 3, row_y - 1, w - 6, LINE_H, 1)
            writer.draw(x + 10, row_y, ">", 10)
        writer.draw(x + 24, row_y, trait_label(trait, choice_level(first, second, trait)), 7)
    writer.draw(x + 10, y + h - 18, "ENTER:discard  I:cancel", 13)


def choice_level(first, second, trait):
    """捨てる特性を選ぶ画面での、特性の段階 (合成すると高い方が残る。素材の特性は 1)."""
    return max(first.trait_level(trait), second.trait_level(trait), 1)


def draw_book(game, writer):
    """レシピ図鑑。基本のルールは最初から、レシピは作ったものだけ見せる."""
    known = game.known_recipes
    x, y, w, h = draw_window(writer, f"RECIPE BOOK  {len(known)}/{len(RECIPES)}")
    row_y = y + 30
    sections = [
        ("BASICS", [(pair, result, True) for pair, result in basic_rules()]),
        ("RECIPES", [
            (" + ".join(key), result, True) if key in known else ("??? + ???", "???", False)
            for key, result in RECIPES.items()
        ]),
    ]
    for title, rows in sections:
        writer.draw(x + 10, row_y, title, 10)
        row_y += LINE_H
        for pair, result, is_known in rows:
            # 見つけた行は組み合わせを白、結果を灰色に。まだの行は両方とも暗くする
            writer.draw(x + 18, row_y, pair, 7 if is_known else 5)
            writer.draw(x + 166, row_y, result, 13 if is_known else 5)
            row_y += LINE_H
        row_y += 4
    pyxel.line(x + 4, y + h - 26, x + w - 5, y + h - 26, 5)
    writer.draw(x + 10, y + h - 20, "B/ESC:close", 13)


def draw_help(writer):
    x, y, w, h = draw_window(writer, "HELP")
    row_y = y + 30
    for title, commands in HELP_SECTIONS:
        writer.draw(x + 10, row_y, title, 10)
        row_y += LINE_H
        for key, action in commands:
            writer.draw(x + 18, row_y, key, 7)
            writer.draw(x + 106, row_y, action, 13)
            row_y += LINE_H
        row_y += 4
    pyxel.line(x + 4, y + h - 26, x + w - 5, y + h - 26, 5)
    writer.draw(x + 10, y + h - 20, "H/ESC:close", 13)


def draw_dialog(writer, border, title, title_color, hint, hint_color):
    """マップ中央の小さなウィンドウ (ゲームオーバー・クリア・終了確認)."""
    w, h = 200, 56
    x = (SCREEN_W - w) // 2
    y = (UI_Y - h) // 2
    pyxel.rect(x, y, w, h, 0)
    pyxel.rectb(x, y, w, h, border)
    writer.center(y + 12, title, title_color)
    writer.center(y + 32, hint, hint_color)
