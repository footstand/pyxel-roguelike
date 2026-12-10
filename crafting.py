"""合成: 装備の強化と特性、レシピ."""
from items import (
    ARMOR,
    ATK_UP,
    DEF_UP,
    HEALING_TRAITS,
    ITEM_DATA,
    MATERIAL,
    MATERIAL_TRAITS,
    MAX_TRAITS,
    TRAITS,
    WEAPON,
    equipment_label,
    healing_trait,
    make_item,
    remove_item,
)

# 合成レシピ: 材料2つ (名前のアルファベット順) -> できるアイテム
# プレイヤーには、一度作るまで図鑑で "??? + ???" と見える
RECIPES = {
    ("Potion", "Potion"): "Hi-Potion",
    ("Hi-Potion", "Hi-Potion"): "Elixir",
    ("Guard Herb", "Power Herb"): "Life Herb",
    ("Slime Gel", "Slime Gel"): "Potion",
}

# 装備を強化できる草: 装備の種類 -> 草の種類
UPGRADE_HERBS = {WEAPON: ATK_UP, ARMOR: DEF_UP}

# 図鑑で使う部位の名前と、強化で上がる能力
GEAR_NAMES = {WEAPON: ("Weapon", "ATK"), ARMOR: ("Armor", "DEF")}


def basic_rules():
    """図鑑に最初から載せる、レシピ以外の合成のルール: (組み合わせ, 結果) のリスト.

    combine の 1〜3 のルールを、UPGRADE_HERBS と ITEM_DATA から作る。
    """
    rules = [(f"{gear} + {gear}", "Upgrade + traits") for gear, _ in GEAR_NAMES.values()]
    for kind, herb_kind in UPGRADE_HERBS.items():
        gear, stat = GEAR_NAMES[kind]
        for herb, (_, _, item_kind, value) in ITEM_DATA.items():
            if item_kind == herb_kind:
                rules.append((f"{gear} + {herb}", f"{stat} +{value}"))
    rules.append(("Gear + Material", "Adds a trait"))
    return rules


def combine(player, first, second, discard=None):
    """2つのアイテムを合成する。(ログ用メッセージ, ターンを消費したか) を返す.

    合成できたときのほか、どのルールにも合わない組み合わせを試したときもターンを消費する
    (レシピを総当たりで探せないようにするため)。

    1. 同じ部位の装備どうし: first が強化され、second はなくなる
       (second の強さの半分 (最低 1) だけ上がり、second の特性が first に移る。
       特性が MAX_TRAITS を超えるときは discard を捨てる)
    2. 装備 + 対応する草 (武器 + Power Herb / 防具 + Guard Herb):
       装備が草の効果ぶん強化される
    3. 装備 + 素材: 素材ごとに決まった特性 (MATERIAL_TRAITS) が装備に付く。
       特性が MAX_TRAITS を超えるときは discard を捨てる (付ける特性を選んだら合成しない)
    4. RECIPES にある組み合わせ: 2つが新しいアイテム1つになる
    """
    if first is second:
        return "Choose two different items.", False

    if _is_equipment_pair(first, second):
        traits = merged_traits(first, second)
        if discard in traits:
            traits.remove(discard)
        if len(traits) > MAX_TRAITS:
            return "Choose a trait to discard.", False
        gain = max(1, second.value // 2)
        _upgrade(first, gain)
        new_traits = [t for t in traits if t not in first.traits]
        lost = [t for t in second.traits if t not in traits and t != discard]
        first.set_traits(traits, second)
        # 消える second を装備していたら、強化した first に持ち替える
        slot = "weapon" if first.kind == WEAPON else "armor"
        if getattr(player, slot) is second:
            setattr(player, slot, first)
        remove_item(player, second)
        message = f"You forge the {first.name}! (+{gain})"
        if new_traits:
            message += f" Gains {', '.join(new_traits)}."
        if lost:  # 回復系が2つになるため引き継げなかった特性
            message += f" {', '.join(lost)} is lost (1 healing trait max)."
        return message, True

    for equipment, herb in ((first, second), (second, first)):
        if equipment.is_equipment and UPGRADE_HERBS[equipment.kind] == herb.kind:
            _upgrade(equipment, herb.value)
            remove_item(player, herb)
            return f"You forge the {equipment.name}! (+{herb.value})", True

    for equipment, material in ((first, second), (second, first)):
        if equipment.is_equipment and material.kind == MATERIAL:
            return _apply_material(player, equipment, material, discard)

    result_name = RECIPES.get(recipe_key(first, second))
    if result_name is None:
        return f"The {first.name} and {second.name} don't mix. You waste a turn.", True
    items = player.inventory.items
    index = items.index(first)
    remove_item(player, first)
    remove_item(player, second)
    result = make_item(result_name)
    items.insert(min(index, len(items)), result)  # 1つめの材料があった位置に入れる
    return f"You make a {result.name}!", True


def recipe_key(first, second):
    """RECIPES を引くときのキー (2つの名前をアルファベット順に並べたもの)."""
    return tuple(sorted((first.base_name, second.base_name)))


def _is_equipment_pair(first, second):
    return first.is_equipment and first.kind == second.kind


def _apply_material(player, equipment, material, discard):
    trait = MATERIAL_TRAITS[material.base_name]
    if TRAITS[trait][0] != equipment.kind:
        return f"The {material.name} only works on {equipment_label(TRAITS[trait][0])}.", False
    if trait in equipment.traits:
        return f"The {equipment.name} already has {trait}.", False
    if not _can_add(equipment.traits, trait):
        return f"The {equipment.name} already has {healing_trait(equipment)} (1 healing trait max).", False
    if discard == trait:
        return f"You keep the {equipment.name} as it is.", False
    traits = equipment.traits + [trait]
    if discard in traits:
        traits.remove(discard)
    if len(traits) > MAX_TRAITS:
        return "Choose a trait to discard.", False
    equipment.set_traits(traits)
    remove_item(player, material)
    return f"The {equipment.name} gains {trait}!", True


def merged_traits(first, second):
    """同じ部位の装備どうしを合成したときの特性 (first の特性のあとに second の新しい特性).

    回復系の特性は1つまでなので、first にすでにあれば second の回復系は引き継がない。
    """
    traits = list(first.traits)
    for trait in second.traits:
        if trait not in traits and _can_add(traits, trait):
            traits.append(trait)
    return traits


def _can_add(traits, trait):
    """回復系の特性は1つの装備に1つまで."""
    return trait not in HEALING_TRAITS or not any(t in HEALING_TRAITS for t in traits)


def traits_over_limit(first, second):
    """合成で特性が MAX_TRAITS を超えるなら合わせた特性のリストを、超えなければ None を返す.

    同じ部位の装備どうしと、装備 + その装備に使える素材のときだけ特性が増える。
    """
    if first is second:
        return None
    if _is_equipment_pair(first, second):
        traits = merged_traits(first, second)
    else:
        traits = _traits_with_material(first, second) or _traits_with_material(second, first)
    if traits is None:
        return None
    return traits if len(traits) > MAX_TRAITS else None


def _traits_with_material(equipment, material):
    """装備に素材の特性を付けたときの特性のリスト。付けられない組み合わせなら None."""
    if not equipment.is_equipment or material.kind != MATERIAL:
        return None
    trait = MATERIAL_TRAITS[material.base_name]
    if TRAITS[trait][0] != equipment.kind or trait in equipment.traits:
        return None
    if not _can_add(equipment.traits, trait):
        return None
    return equipment.traits + [trait]


def _upgrade(item, amount):
    item.value += amount
    item.plus += amount
