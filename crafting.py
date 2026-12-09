"""合成: 装備の強化とレシピ."""
from items import ARMOR, ATK_UP, DEF_UP, MAX_TRAITS, WEAPON, make_item, remove_item

# 合成レシピ: 材料2つ (名前のアルファベット順) -> できるアイテム
RECIPES = {
    ("Potion", "Potion"): "Hi-Potion",
    ("Hi-Potion", "Hi-Potion"): "Elixir",
    ("Guard Herb", "Power Herb"): "Life Herb",
}

# 装備を強化できる草: 装備の種類 -> 草の種類
UPGRADE_HERBS = {WEAPON: ATK_UP, ARMOR: DEF_UP}


def combine(player, first, second, discard=None):
    """2つのアイテムを合成する。(ログ用メッセージ, 合成できたか) を返す.

    1. 同じ部位の装備どうし: first が強化され、second はなくなる
       (second の強さの半分 (最低 1) だけ上がり、second の特性が first に移る。
       特性が MAX_TRAITS を超えるときは discard を捨てる)
    2. 装備 + 対応する草 (武器 + Power Herb / 防具 + Guard Herb):
       装備が草の効果ぶん強化される
    3. RECIPES にある組み合わせ: 2つが新しいアイテム1つになる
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
        first.traits = traits
        # 消える second を装備していたら、強化した first に持ち替える
        slot = "weapon" if first.kind == WEAPON else "armor"
        if getattr(player, slot) is second:
            setattr(player, slot, first)
        remove_item(player, second)
        message = f"You forge the {first.name}! (+{gain})"
        if new_traits:
            message += f" Gains {', '.join(new_traits)}."
        return message, True

    for equipment, herb in ((first, second), (second, first)):
        if equipment.is_equipment and UPGRADE_HERBS[equipment.kind] == herb.kind:
            _upgrade(equipment, herb.value)
            remove_item(player, herb)
            return f"You forge the {equipment.name}! (+{herb.value})", True

    key = tuple(sorted((first.base_name, second.base_name)))
    result_name = RECIPES.get(key)
    if result_name is None:
        return f"The {first.name} and {second.name} don't mix.", False
    items = player.inventory.items
    index = items.index(first)
    remove_item(player, first)
    remove_item(player, second)
    result = make_item(result_name)
    items.insert(min(index, len(items)), result)  # 1つめの材料があった位置に入れる
    return f"You make a {result.name}!", True


def _is_equipment_pair(first, second):
    return first.is_equipment and first.kind == second.kind


def merged_traits(first, second):
    """同じ部位の装備どうしを合成したときの特性 (first の特性のあとに second の新しい特性)."""
    return first.traits + [t for t in second.traits if t not in first.traits]


def traits_over_limit(first, second):
    """合成で特性が MAX_TRAITS を超えるなら合わせた特性のリストを、超えなければ None を返す."""
    if first is second or not _is_equipment_pair(first, second):
        return None
    traits = merged_traits(first, second)
    return traits if len(traits) > MAX_TRAITS else None


def _upgrade(item, amount):
    item.value += amount
    item.plus += amount
