"""合成: 装備の強化と特性、レシピ。"""
import random
from collections import namedtuple

from items import (
    ARMOR,
    ATK_UP,
    DEF_UP,
    HEALING_TRAITS,
    ITEM_TYPES,
    MATERIAL,
    MATERIAL_TRAITS,
    MAX_TRAITS,
    TRAITS,
    WEAPON,
    check_master_data,
    equipment_label,
    healing_trait,
    make_item,
    max_trait_level,
    remove_item,
    trait_label,
    trait_name,
)

# 合成レシピ: 材料2つ (id のアルファベット順) -> できるアイテムの id
# プレイヤーには、一度作るまで図鑑で "??? + ???" と見える
RECIPES = {
    ("potion", "potion"): "hi_potion",
    ("hi_potion", "hi_potion"): "elixir",
    ("guard_herb", "power_herb"): "life_herb",
    ("slime_gel", "slime_gel"): "potion",
}

# 装備を強化できる草: 装備の種類 -> 草の種類
UPGRADE_HERBS = {WEAPON: ATK_UP, ARMOR: DEF_UP}

# 素材で同じ特性を重ねて段階を上げるときの成功率: 上げた後の段階 -> 確率
# 失敗すると、素材はなくなり、その特性も装備から消える。回復系は効きすぎないよう低くする
STACK_CHANCE = {2: 0.7, 3: 0.5}
HEALING_STACK_CHANCE = {2: 0.5, 3: 0.2}


def upgrades(equipment_kind, item_kind):
    """その種類のアイテムで、その種類の装備を強化できるか (combine の 2)。"""
    return UPGRADE_HERBS.get(equipment_kind) == item_kind


def herb_upgrades():
    """草で装備を強化する組み合わせ: (装備の種類, 草の ItemType) のリスト。"""
    return [(kind, t) for kind in UPGRADE_HERBS for t in ITEM_TYPES.values() if upgrades(kind, t.kind)]


# 合成の結果
# message: ログ用メッセージ / acted: ターンを消費したか / went_well: うまくいったか
# item: 結果のアイテム (合成できなかったときは None)
Combined = namedtuple("Combined", "message acted went_well item")


def _refused(message):
    """合成しなかった (ターンも素材も使わない) ときの結果。"""
    return Combined(message, acted=False, went_well=False, item=None)


def _done(message, item, went_well=True):
    """合成した (ターンを消費した) ときの結果。"""
    return Combined(message, acted=True, went_well=went_well, item=item)


def combine(player, first, second, discard=None):
    """2つのアイテムを合成する。Combined を返す。

    結果のアイテムは、レシピならできたアイテム、それ以外は強化されたり特性が変わったりした装備
    (合成できなかったときは None)。

    合成できたらターンを消費する。素材で特性の段階を上げるのに失敗したときも、
    素材を使ったのでターンを消費する (うまくいったかは False)。

    1. 同じ部位の装備どうし: first が強化され、second はなくなる
       (second の強さの半分 (最低 1) だけ上がり、second の特性が first に移る。
       特性が MAX_TRAITS を超えるときは discard を捨てる)
    2. 装備 + 対応する草 (武器 + Power Herb / 防具 + Guard Herb):
       装備が草の効果ぶん強化される
    3. 装備 + 素材: 素材ごとに決まった特性 (MATERIAL_TRAITS) が装備に付く。
       特性が MAX_TRAITS を超えるときは discard を捨てる (付ける特性を選んだら合成しない)。
       装備にもうその特性があれば、確率 (stack_chance) で段階が上がり、失敗するとその特性が消える
    4. RECIPES にある組み合わせ: 2つが新しいアイテム1つになる
    """
    if first is second:
        return _refused("Choose two different items.")

    if _is_equipment_pair(first, second):
        traits = merged_traits(first, second)
        if discard in traits:
            traits.remove(discard)
        if len(traits) > MAX_TRAITS:
            return _refused("Choose a trait to discard.")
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
            message += f" Gains {', '.join(trait_name(t) for t in new_traits)}."
        if lost:  # 回復系が2つになるため引き継げなかった特性
            message += f" {', '.join(trait_name(t) for t in lost)} is lost (1 healing trait max)."
        return _done(message, first)

    for equipment, herb in ((first, second), (second, first)):
        if equipment.is_equipment and upgrades(equipment.kind, herb.kind):
            _upgrade(equipment, herb.value)
            remove_item(player, herb)
            return _done(f"You forge the {equipment.name}! (+{herb.value})", equipment)

    gear_and_material = _gear_and_material(first, second)
    if gear_and_material:
        return _apply_material(player, *gear_and_material, discard)

    result_id = RECIPES.get(recipe_key(first, second))
    if result_id is None:
        return _refused(f"The {first.name} and {second.name} don't mix.")
    items = player.inventory.items
    index = items.index(first)
    remove_item(player, first)
    remove_item(player, second)
    result = make_item(result_id)
    items.insert(min(index, len(items)), result)  # 1つめの材料があった位置に入れる
    return _done(f"You make a {result.name}!", result)


def recipe_key(first, second):
    """RECIPES を引くときのキー (2つの id をアルファベット順に並べたもの)。"""
    return tuple(sorted((first.id, second.id)))


def _is_equipment_pair(first, second):
    return first.is_equipment and first.kind == second.kind


def _gear_and_material(first, second):
    """装備と素材の組み合わせなら (装備, 素材) を、ちがえば None を返す (選んだ順は問わない)。"""
    for equipment, material in ((first, second), (second, first)):
        if equipment.is_equipment and material.kind == MATERIAL:
            return equipment, material
    return None


def _material_trait(equipment, material):
    """素材を装備に使ったときに付く特性と、使えない理由: (特性, 理由) を返す。使えるなら理由は None。

    装備にもうその特性があれば、段階上げとして使える (最高の段階かどうかは _raise_trait で調べる)。
    合成 (combine) と、合成の前の特性の数の確認 (traits_over_limit) の両方がこの判定を使う。
    """
    trait = MATERIAL_TRAITS[material.id]
    if TRAITS[trait].kind != equipment.kind:
        return trait, f"The {material.name} only works on {equipment_label(TRAITS[trait].kind)}."
    if trait not in equipment.traits and not _can_add(equipment.traits, trait):
        return trait, f"The {equipment.name} already has {trait_name(healing_trait(equipment))} (1 healing trait max)."
    return trait, None


def _apply_material(player, equipment, material, discard):
    trait, refusal = _material_trait(equipment, material)
    if refusal:
        return _refused(refusal)
    if trait in equipment.traits:
        return _raise_trait(player, equipment, material, trait)
    if discard == trait:
        return _refused(f"You keep the {equipment.name} as it is.")
    traits = equipment.traits + [trait]
    if discard in traits:
        traits.remove(discard)
    if len(traits) > MAX_TRAITS:
        return _refused("Choose a trait to discard.")
    equipment.set_traits(traits)
    remove_item(player, material)
    return _done(f"The {equipment.name} gains {trait_name(trait)}!", equipment)


def _raise_trait(player, equipment, material, trait):
    """素材で、装備にある同じ特性の段階を上げる。失敗するとその特性は消える。"""
    level = equipment.trait_level(trait)
    if level >= max_trait_level(trait):
        return _refused(f"{equipment.trait_label(trait)} on the {equipment.name} is at its max.")
    remove_item(player, material)
    if random.random() < stack_chance(trait, level + 1):
        equipment.raise_trait(trait)
        return _done(f"The {equipment.name}'s {trait_name(trait)} grows to {equipment.trait_label(trait)}!", equipment)
    equipment.set_traits([t for t in equipment.traits if t != trait])
    return _done(f"The {equipment.name}'s {trait_label(trait, level)} fades away...", equipment, went_well=False)


def stack_chance(trait, level):
    """素材で特性を段階 level に上げるときの成功率。"""
    chances = HEALING_STACK_CHANCE if trait in HEALING_TRAITS else STACK_CHANCE
    return chances[level]


def raise_preview(first, second):
    """装備と素材で特性の段階を上げる組み合わせなら (特性, 今の段階, 成功率) を、ちがえば None を返す。

    合成する前に、成功率を画面に出すために使う。
    """
    gear_and_material = _gear_and_material(first, second)
    if gear_and_material is None:
        return None
    equipment, material = gear_and_material
    trait = MATERIAL_TRAITS[material.id]
    level = equipment.trait_level(trait)
    if level and level < max_trait_level(trait):
        return trait, level, stack_chance(trait, level + 1)
    return None


def merged_traits(first, second):
    """同じ部位の装備どうしを合成したときの特性 (first の特性のあとに second の新しい特性)。

    回復系の特性は1つまでなので、first にすでにあれば second の回復系は引き継がない。
    """
    traits = list(first.traits)
    for trait in second.traits:
        if trait not in traits and _can_add(traits, trait):
            traits.append(trait)
    return traits


def _can_add(traits, trait):
    """回復系の特性は1つの装備に1つまで。"""
    return trait not in HEALING_TRAITS or not any(t in HEALING_TRAITS for t in traits)


def traits_over_limit(first, second):
    """合成で特性が MAX_TRAITS を超えるなら合わせた特性のリストを、超えなければ None を返す。

    同じ部位の装備どうしと、装備 + その装備に使える素材のときだけ特性が増える。
    """
    if first is second:
        return None
    gear_and_material = _gear_and_material(first, second)
    if _is_equipment_pair(first, second):
        traits = merged_traits(first, second)
    elif gear_and_material:
        traits = _traits_with_material(*gear_and_material)
    else:
        return None
    if traits is None:
        return None
    return traits if len(traits) > MAX_TRAITS else None


def _traits_with_material(equipment, material):
    """装備に素材の特性を新しく付けたときの特性のリスト。

    使えない組み合わせのときと、段階上げになる (もうその特性がある) ときは None を返す。
    """
    trait, refusal = _material_trait(equipment, material)
    if refusal or trait in equipment.traits:
        return None
    return equipment.traits + [trait]


def _upgrade(item, amount):
    item.value += amount
    item.plus += amount


def _master_data_problems():
    problems = []
    for key, result in RECIPES.items():
        if list(key) != sorted(key):
            problems.append(f"recipe {key} must list its ingredients in alphabetical order")
        for item_id in (*key, result):
            if item_id not in ITEM_TYPES:
                problems.append(f"recipe {key} uses an unknown item {item_id!r}")
    return problems


check_master_data("crafting.py", _master_data_problems())
