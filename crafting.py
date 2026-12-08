"""合成: 装備の強化とレシピ."""
from items import ARMOR, ATK_UP, DEF_UP, WEAPON, make_item, remove_item

# 合成レシピ: 材料2つ (名前のアルファベット順) -> できるアイテム
RECIPES = {
    ("Potion", "Potion"): "Hi-Potion",
    ("Hi-Potion", "Hi-Potion"): "Elixir",
    ("Guard Herb", "Power Herb"): "Life Herb",
}

# 装備を強化できる草: 装備の種類 -> 草の種類
UPGRADE_HERBS = {WEAPON: ATK_UP, ARMOR: DEF_UP}


def combine(player, first, second):
    """2つのアイテムを合成する。(ログ用メッセージ, 合成できたか) を返す.

    1. 同じ部位の装備どうし: first が強化され、second はなくなる
       (second の強さの半分 (最低 1) だけ上がる)
    2. 装備 + 対応する草 (武器 + Power Herb / 防具 + Guard Herb):
       装備が草の効果ぶん強化される
    3. RECIPES にある組み合わせ: 2つが新しいアイテム1つになる
    """
    if first is second:
        return "Choose two different items.", False

    if first.is_equipment and first.kind == second.kind:
        gain = max(1, second.value // 2)
        _upgrade(first, gain)
        # 消える second を装備していたら、強化した first に持ち替える
        slot = "weapon" if first.kind == WEAPON else "armor"
        if getattr(player, slot) is second:
            setattr(player, slot, first)
        remove_item(player, second)
        return f"You forge the {first.name}! (+{gain})", True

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


def _upgrade(item, amount):
    item.value += amount
    item.plus += amount
