"""画面に出す説明文: アイテムと特性の説明、レシピ図鑑の基本のルール (ゲームのルールには関わらない)。"""
from crafting import UPGRADE_HERBS
from items import (
    ARMOR,
    ATK_UP,
    DEF_UP,
    FULL_HEAL,
    HEAL,
    ITEM_TYPES,
    MATERIAL,
    MATERIAL_TRAITS,
    MAX_HP_UP,
    TRAITS,
    WEAPON,
    check_master_data,
    equipment_label,
    trait_name,
)

# 特性の段階ごとの説明: 特性の id -> (段階1, 段階2, ...)。数は items.TRAITS の最高の段階に合わせる。
# 段階ごとの強さは entities.py の定数にあるので、変えたら合わせて直す
TRAIT_DESCRIPTIONS = {
    "drain": (
        "Heals 1/5 of damage dealt (max 2).",
        "Heals 1/4 of damage dealt (max 3).",
        "Heals 1/3 of damage dealt (max 4).",
    ),
    "keen": (
        "1 in 5 hits deal double damage.",
        "1 in 4 hits deal double damage.",
        "1 in 3 hits deal double damage.",
    ),
    "sharp": ("Your hits ignore enemy DEF.",),
    "fury": (
        "ATK +3 while HP is half or less.",
        "ATK +5 while HP is half or less.",
        "ATK +7 while HP is half or less.",
    ),
    "spikes": (
        "Attackers take 1/2 the damage.",
        "Attackers take 3/4 the damage.",
        "Attackers take the full damage.",
    ),
    "regen": (
        "Heals 1 HP every 6 turns.",
        "Heals 1 HP every 5 turns.",
        "Heals 1 HP every 4 turns.",
    ),
    "dodge": (
        "1 in 6 enemy attacks miss.",
        "1 in 5 enemy attacks miss.",
        "1 in 4 enemy attacks miss.",
    ),
    "feast": ("Heals 3 HP per enemy defeated.",),
}

# 図鑑で使う部位の名前と、強化で上がる能力
GEAR_NAMES = {WEAPON: ("Weapon", "ATK"), ARMOR: ("Armor", "DEF")}


def trait_description(trait, level):
    return TRAIT_DESCRIPTIONS[trait][level - 1]


def describe_item(item):
    if item.kind == HEAL:
        return "Fully heals HP." if item.value >= FULL_HEAL else f"Heals {item.value} HP."
    if item.kind == ATK_UP:
        return f"Raises ATK by {item.value} forever."
    if item.kind == DEF_UP:
        return f"Raises DEF by {item.value} forever."
    if item.kind == MAX_HP_UP:
        return f"Raises max HP by {item.value} forever."
    if item.kind == WEAPON:
        return f"Weapon. ATK +{item.value} while equipped."
    if item.kind == MATERIAL:
        trait = MATERIAL_TRAITS[item.id]
        return f"Material. Adds or raises {trait_name(trait)} on {equipment_label(TRAITS[trait].kind)}."
    return f"Armor. DEF +{item.value} while equipped."


def basic_rules():
    """図鑑に最初から載せる、レシピ以外の合成のルール: (組み合わせ, 結果) のリスト。

    crafting.combine の 1〜3 のルールを、UPGRADE_HERBS と ITEM_TYPES から作る。
    """
    rules = [(f"{gear} + {gear}", "Upgrade + traits") for gear, _ in GEAR_NAMES.values()]
    for kind, herb_kind in UPGRADE_HERBS.items():
        gear, stat = GEAR_NAMES[kind]
        for herb in ITEM_TYPES.values():
            if herb.kind == herb_kind:
                rules.append((f"{gear} + {herb.name}", f"{stat} +{herb.value}"))
    rules.append(("Gear + Material", "Adds or raises trait"))  # 素材ごとに決まった特性
    return rules


def _master_data_problems():
    problems = []
    if set(TRAIT_DESCRIPTIONS) != set(TRAITS):
        problems.append(f"TRAIT_DESCRIPTIONS must match the traits: {sorted(set(TRAIT_DESCRIPTIONS) ^ set(TRAITS))}")
    for trait, descriptions in TRAIT_DESCRIPTIONS.items():
        if trait in TRAITS and len(descriptions) != TRAITS[trait].max_level:
            problems.append(f"trait {trait!r} has {len(descriptions)} descriptions for {TRAITS[trait].max_level} levels")
    return problems


check_master_data("descriptions.py", _master_data_problems())
