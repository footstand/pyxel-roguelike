"""マップとインベントリに描く記号と色 (ゲームのルールには関わらない)。

アイテムや敵を足したら、ここにも記号と色を足す (足りなければ読み込むときに止まる)。
"""
from entities import BOSS_TYPE, ENEMY_TYPES, PLAYER_ID
from items import ITEM_TYPES, check_master_data

# プレイヤーと敵: id -> (記号, 色)
ENTITY_GLYPHS = {
    PLAYER_ID: ("@", 10),
    "slime": ("s", 11),
    "bat": ("b", 13),
    "goblin": ("g", 9),
    "orc": ("O", 8),
    "troll": ("T", 3),
    "wraith": ("W", 6),
    "minotaur": ("M", 15),
    "dragon": ("D", 14),
}

# アイテム: id -> (記号, 色)
ITEM_GLYPHS = {
    "potion": ("!", 8),
    "hi_potion": ("!", 9),
    "elixir": ("!", 14),
    "power_herb": ("%", 11),
    "guard_herb": ("%", 12),
    "life_herb": ("%", 10),
    "dagger": (")", 6),
    "sword": (")", 7),
    "leather": ("[", 4),
    "chain_mail": ("[", 13),
    "slime_gel": ("*", 11),
    "bat_wing": ("*", 13),
    "goblin_fang": ("*", 9),
    "orc_tusk": ("*", 8),
    "troll_blood": ("*", 3),
    "wraith_dust": ("*", 6),
}

# ボスは残りHPが減ると色が変わる (残りの割合がこれ以下なら, 色)。弱っていくのが見て分かるように
BOSS_HP_COLORS = ((0.25, 8), (0.5, 9))


def entity_glyph(entity):
    """プレイヤーか敵の (記号, 色)。"""
    char, color = ENTITY_GLYPHS[entity.id]
    if getattr(entity, "is_boss", False):
        for ratio, hp_color in BOSS_HP_COLORS:
            if entity.hp <= entity.max_hp * ratio:
                return char, hp_color
    return char, color


def item_glyph(item):
    """アイテムの (記号, 色)。"""
    return ITEM_GLYPHS[item.id]


def _master_data_problems():
    problems = []
    entity_ids = {PLAYER_ID, BOSS_TYPE.id} | {t.id for t in ENEMY_TYPES}
    if set(ENTITY_GLYPHS) != entity_ids:
        problems.append(f"ENTITY_GLYPHS must match the player and enemies: {sorted(set(ENTITY_GLYPHS) ^ entity_ids)}")
    if set(ITEM_GLYPHS) != set(ITEM_TYPES):
        problems.append(f"ITEM_GLYPHS must match the items: {sorted(set(ITEM_GLYPHS) ^ set(ITEM_TYPES))}")
    return problems


check_master_data("glyphs.py", _master_data_problems())
