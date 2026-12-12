"""画面の描画 (マップ・UI・各種ウィンドウ)。"""
import pyxel

from layout import (
    BACKGROUND,
    BAR_EMPTY,
    DANGER,
    DIVIDER,
    GOOD,
    HIGHLIGHT,
    LINE_H,
    LOG_LINES,
    SCREEN_H,
    SCREEN_W,
    SELECTED_ROW,
    TEXT,
    TEXT_DIM,
    TEXT_HIDDEN,
    TILE,
    TRAIT,
    UI_Y,
    WARNING,
)
from controls import HELP_SECTIONS
from crafting import RECIPES, raise_preview
from descriptions import basic_rules, describe_item, trait_description
from dungeon import STAIRS, WALL
from entities import exp_for_level
from glyphs import entity_glyph, item_glyph
from items import MAX_TRAITS, is_equipped, item_name, merged_trait_level, trait_label, trait_name


NOTICE_LINES = 4  # インベントリの下の欄に出せるメッセージの行数
DETAIL_TOP = 88  # インベントリの下の欄の区切り線の、窓の下端からの距離
KEY_HINT_BOTTOM = 20  # 窓のいちばん下のキーの案内の、窓の下端からの距離
KEY_HINT_GAP = 6  # キーの案内の上に引く区切り線と、案内の文字との間


def draw(game, ui, writer):
    pyxel.cls(BACKGROUND)
    draw_map(game, writer)
    draw_items(game, writer)
    draw_entities(game, writer)
    draw_status(game, writer)
    if ui.inventory_open:
        draw_inventory(game, ui, writer)
    if game.game_over:
        draw_dialog(writer, DANGER, "GAME OVER", DANGER, "R:RESTART  Q:QUIT", TEXT)
    if game.victory:
        draw_dialog(writer, HIGHLIGHT, "YOU WIN!", HIGHLIGHT, "R:PLAY AGAIN  Q:QUIT", TEXT)
    if ui.book_open:
        draw_book(game, writer)
    if ui.help_open:
        draw_help(writer)
    if ui.confirm_quit:
        draw_dialog(writer, TEXT, "QUIT GAME?", TEXT, "Y:QUIT  N:BACK", TEXT_DIM)


def draw_map(game, writer):
    """見えているマスは明るく、以前に見たマスは暗く描く。未探索のマスは描かない。"""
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
            writer.glyph(item.x, item.y, *item_glyph(item), clear=True)


def draw_entities(game, writer):
    for entity in game.enemies + [game.player]:
        if (entity.x, entity.y) in game.visible:
            writer.glyph(entity.x, entity.y, *entity_glyph(entity), clear=True)


def draw_status(game, writer):
    """画面下のステータス (階・HP・ATK・DEF・レベル) とメッセージ欄。"""
    pyxel.line(0, UI_Y, SCREEN_W - 1, UI_Y, TEXT_DIM)
    p = game.player
    y = UI_Y + 4
    # 左から順に並べる (数字の桁が増えても重ならないように)
    x = writer.draw(6, y, f"FLOOR {game.floor}", TEXT) + 14
    x = writer.draw(x, y, f"HP {p.hp}/{p.max_hp}", TEXT) + 6

    # HP バー: 残りが少ないと赤くする
    hp_color = DANGER if p.hp <= p.max_hp // 4 else GOOD
    bar_w = 60
    pyxel.rect(x, y + 4, bar_w, 6, BAR_EMPTY)
    pyxel.rect(x, y + 4, bar_w * p.hp // p.max_hp, 6, hp_color)
    x += bar_w + 14

    x = writer.draw(x, y, f"ATK {p.atk}", TEXT) + 12
    x = writer.draw(x, y, f"DEF {p.defense}", TEXT) + 12
    x = writer.draw(x, y, f"LV {p.level}", TEXT) + 6

    # EXP バー: 今のレベルから次のレベルまでの進み具合
    prev = exp_for_level(p.level)
    exp_w = 40
    pyxel.rect(x, y + 4, exp_w, 6, BAR_EMPTY)
    pyxel.rect(x, y + 4, exp_w * (p.exp - prev) // (p.next_exp - prev), 6, HIGHLIGHT)

    # メッセージは画面幅に収まらなければ単語の区切りで折り返し、最新の LOG_LINES 行を出す
    # (1つのメッセージは1行以上になるので、折り返すのは最新の LOG_LINES 個で足りる)
    recent = game.messages[-LOG_LINES:]
    lines = [line for message in recent for line in writer.wrap(message, SCREEN_W - 8)]
    lines = lines[-LOG_LINES:]
    for i, line in enumerate(lines):
        color = TEXT if i == len(lines) - 1 else TEXT_DIM  # 最新の行だけ明るく
        writer.draw(6, UI_Y + 18 + i * LINE_H, line, color)


def draw_window(writer, title):
    """画面中央の大きなウィンドウの枠とタイトルを描き、左上の座標と大きさを返す。"""
    w, h = 296, SCREEN_H - 16
    x, y = (SCREEN_W - w) // 2, 8
    pyxel.rect(x, y, w, h, BACKGROUND)
    pyxel.rectb(x, y, w, h, TEXT)
    writer.draw(x + 10, y + 7, title, TEXT)
    pyxel.line(x + 4, y + 24, x + w - 5, y + 24, DIVIDER)
    return x, y, w, h


def draw_key_hint(writer, x, y, h, text, w=None):
    """ウィンドウのいちばん下に、キーの案内を描く。w を渡すと、案内の上に区切り線も引く。"""
    if w is not None:
        line_y = y + h - KEY_HINT_BOTTOM - KEY_HINT_GAP
        pyxel.line(x + 4, line_y, x + w - 5, line_y, DIVIDER)
    writer.draw(x + 10, y + h - KEY_HINT_BOTTOM, text, TEXT_DIM)


# --- インベントリ ---
def draw_inventory(game, ui, writer):
    """インベントリ: 上にアイテムの一覧、下の欄に選んでいるアイテムの説明や合成の案内を描く。"""
    inventory = game.player.inventory
    x, y, w, h = draw_window(writer, f"INVENTORY  {len(inventory.items)}/{inventory.capacity}")
    draw_item_rows(game, ui, writer, x, y, w)
    pyxel.line(x + 4, y + h - DETAIL_TOP, x + w - 5, y + h - DETAIL_TOP, DIVIDER)
    if ui.trait_choice:  # 捨てる特性を選んでいる間は、選択の窓を重ねる (キーの案内は窓の中に出す)
        draw_discard_detail(ui, writer, x, y, h)
        draw_trait_choice(ui, writer)
        return
    draw_detail_panel(game, ui, writer, x, y, w, h)
    if ui.combine_first:
        draw_key_hint(writer, x, y, h, "C:combine  B:book  I:cancel")
    else:
        draw_key_hint(writer, x, y, h, "ENTER:use  X:drop  C:combine  B:book  I:close")


def draw_item_rows(game, ui, writer, x, y, w):
    """アイテムの一覧。カーソルの行を明るくし、特性は行の右側に並べる。"""
    items = game.player.inventory.items
    if not items:
        writer.draw(x + 24, y + 32, "(empty)", TEXT_DIM)
    for i, item in enumerate(items):
        row_y = y + 32 + i * LINE_H
        if i == ui.cursor:
            pyxel.rect(x + 3, row_y - 1, w - 6, LINE_H, SELECTED_ROW)
            writer.draw(x + 10, row_y, ">", HIGHLIGHT)
        writer.draw(x + 24, row_y, *item_glyph(item))
        label = item.name + (" (E)" if is_equipped(game.player, item) else "")
        is_first = item is ui.combine_first
        writer.draw(x + 38, row_y, label, HIGHLIGHT if is_first else TEXT)
        if item.traits:
            labels = " ".join(item.trait_label(trait) for trait in item.traits)
            writer.draw(x + w - 28 - writer.width(labels), row_y, labels, TRAIT)
        if is_first:
            writer.draw(x + w - 20, row_y, "*", HIGHLIGHT)  # 合成の1つめの印


def detail_row_y(y, h, row):
    """インベントリの下の欄の row 行目 (0 から) の y 座標。"""
    return y + h - DETAIL_TOP + 6 + row * LINE_H


def draw_detail_panel(game, ui, writer, x, y, w, h):
    """インベントリの下の欄。

    合成の結果や失敗の理由 (notice) があれば、それだけを出す (ログはこの窓に隠れるので、ここに出す)。
    なければ、1行目に合成の案内かアイテムの説明を、2行目からは特性の段階上げの成功率か、
    カーソルのアイテムの特性を出す。
    """
    if ui.notice:
        draw_notice(ui, writer, x, y, w, h)
        return
    items = game.player.inventory.items
    if not items:
        return
    item = items[ui.cursor]
    # 1行目
    if ui.combine_first:
        writer.draw(x + 10, detail_row_y(y, h, 0), f"Combine {ui.combine_first.name} with?", HIGHLIGHT)
    else:
        writer.draw(x + 10, detail_row_y(y, h, 0), describe_item(item), TRAIT)
    # 2行目から: 特性の段階を上げる合成なら、選ぶ前に成功率を出す (特性の説明のかわりに)
    preview = raise_preview(ui.combine_first, item) if ui.combine_first else None
    if preview:
        draw_raise_chance(preview, writer, x, y, h)
    else:
        draw_item_traits(item, writer, x, y, h)


def draw_notice(ui, writer, x, y, w, h):
    """合成の結果や失敗の理由。うまくいったら緑、できなかったときや段階上げに失敗したときはオレンジ。"""
    messages, went_well = ui.notice
    color = GOOD if went_well else WARNING
    lines = [line for message in messages for line in writer.wrap(message, w - 20)]
    for i, line in enumerate(lines[-NOTICE_LINES:]):
        writer.draw(x + 10, detail_row_y(y, h, i), line, color)


def draw_raise_chance(preview, writer, x, y, h):
    """特性の段階を上げる合成の成功率と、失敗したときに起きること。"""
    trait, level, chance = preview
    text = f"{trait_label(trait, level)} -> {trait_label(trait, level + 1)}: {round(chance * 100)}%"
    writer.draw(x + 10, detail_row_y(y, h, 1), text, TEXT_DIM if chance >= 1 else WARNING)
    if chance < 1:
        writer.draw(x + 10, detail_row_y(y, h, 2), f"If it fails, {trait_name(trait)} is lost.", WARNING)


def draw_item_traits(item, writer, x, y, h):
    """アイテムの特性と、その説明 (ターン数で消える特性は残りのターン数も)。"""
    for i, trait in enumerate(item.traits):
        level = item.trait_level(trait)
        description = trait_description(trait, level, turns_left=item.trait_turns.get(trait))
        writer.draw(x + 10, detail_row_y(y, h, i + 1), f"{item.trait_label(trait)}: {description}", TEXT_DIM)


def draw_discard_detail(ui, writer, x, y, h):
    """捨てる特性を選んでいる間、下の欄にカーソルの特性の説明を出す。"""
    first, second, traits = ui.trait_choice
    trait = traits[ui.trait_cursor]
    level = merged_trait_level(trait, first, second)
    writer.draw(x + 10, detail_row_y(y, h, 0), f"{trait_label(trait, level)}: {trait_description(trait, level)}", TRAIT)


def draw_trait_choice(ui, writer):
    """合成で特性が枠からあふれたとき、捨てる特性を選ぶ小さなウィンドウ。"""
    first, second, traits = ui.trait_choice
    w, h = 240, 64 + len(traits) * LINE_H
    x, y = (SCREEN_W - w) // 2, 67  # アイテムの行の境目に合わせ、下の説明欄には重ねない
    pyxel.rect(x, y, w, h, BACKGROUND)
    pyxel.rectb(x, y, w, h, HIGHLIGHT)
    writer.draw(x + 10, y + 8, f"Too many traits (max {MAX_TRAITS}).", HIGHLIGHT)
    writer.draw(x + 10, y + 8 + LINE_H, "Choose one to discard.", TEXT)
    for i, trait in enumerate(traits):
        row_y = y + 12 + (i + 2) * LINE_H
        if i == ui.trait_cursor:
            pyxel.rect(x + 3, row_y - 1, w - 6, LINE_H, SELECTED_ROW)
            writer.draw(x + 10, row_y, ">", HIGHLIGHT)
        writer.draw(x + 24, row_y, trait_label(trait, merged_trait_level(trait, first, second)), TEXT)
    writer.draw(x + 10, y + h - 18, "ENTER:discard  I:cancel", TEXT_DIM)


# --- 図鑑・ヘルプ・ダイアログ ---
def draw_book(game, writer):
    """レシピ図鑑。基本のルールは最初から、レシピは作ったものだけ見せる。"""
    known = game.known_recipes
    x, y, w, h = draw_window(writer, f"RECIPE BOOK  {len(known)}/{len(RECIPES)}")
    row_y = y + 30
    sections = [
        ("BASICS", [(pair, result, True) for pair, result in basic_rules()]),
        ("RECIPES", [
            (" + ".join(item_name(i) for i in key), item_name(result), True) if key in known else ("??? + ???", "???", False)
            for key, result in RECIPES.items()
        ]),
    ]
    for title, rows in sections:
        writer.draw(x + 10, row_y, title, HIGHLIGHT)
        row_y += LINE_H
        for pair, result, is_known in rows:
            # 見つけた行は組み合わせを白、結果を灰色に。まだの行は両方とも暗くする
            writer.draw(x + 18, row_y, pair, TEXT if is_known else TEXT_HIDDEN)
            writer.draw(x + 166, row_y, result, TEXT_DIM if is_known else TEXT_HIDDEN)
            row_y += LINE_H
        row_y += 4
    draw_key_hint(writer, x, y, h, "B/ESC:close", w=w)


def draw_help(writer):
    x, y, w, h = draw_window(writer, "HELP")
    row_y = y + 30
    for title, commands in HELP_SECTIONS:
        writer.draw(x + 10, row_y, title, HIGHLIGHT)
        row_y += LINE_H
        for key, action in commands:
            writer.draw(x + 18, row_y, key, TEXT)
            writer.draw(x + 106, row_y, action, TEXT_DIM)
            row_y += LINE_H
        row_y += 4
    draw_key_hint(writer, x, y, h, "H/ESC:close", w=w)


def draw_dialog(writer, border, title, title_color, hint, hint_color):
    """マップ中央の小さなウィンドウ (ゲームオーバー・クリア・終了確認)。"""
    w, h = 200, 56
    x = (SCREEN_W - w) // 2
    y = (UI_Y - h) // 2
    pyxel.rect(x, y, w, h, BACKGROUND)
    pyxel.rectb(x, y, w, h, border)
    writer.center(y + 12, title, title_color)
    writer.center(y + 32, hint, hint_color)
