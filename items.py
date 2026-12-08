"""アイテム・インベントリ・合成."""
import random

# アイテムの種類
HEAL = "heal"  # HP 回復
ATK_UP = "atk_up"  # 攻撃力が永続的に上がる
DEF_UP = "def_up"  # 防御力が永続的に上がる
MAX_HP_UP = "max_hp_up"  # 最大 HP が永続的に上がる
WEAPON = "weapon"  # 装備すると攻撃力が上がる
ARMOR = "armor"  # 装備すると防御力が上がる

FULL_HEAL = 999

# name: (char, color, kind, value)
ITEM_DATA = {
    "Potion": ("!", 8, HEAL, 10),
    "Hi-Potion": ("!", 9, HEAL, 25),
    "Elixir": ("!", 14, HEAL, FULL_HEAL),
    "Power Herb": ("%", 11, ATK_UP, 1),
    "Guard Herb": ("%", 12, DEF_UP, 1),
    "Life Herb": ("%", 10, MAX_HP_UP, 5),
    "Dagger": (")", 6, WEAPON, 2),
    "Sword": (")", 7, WEAPON, 4),
    "Leather": ("[", 4, ARMOR, 1),
    "Chain Mail": ("[", 13, ARMOR, 3),
}

# 床に落ちるアイテム: name, 出現する最小フロア, 出やすさ
# (Hi-Potion と Life Herb は合成でしか作れない)
SPAWN_TABLE = [
    ("Potion", 1, 6),
    ("Elixir", 3, 1),
    ("Power Herb", 1, 2),
    ("Guard Herb", 2, 2),
    ("Dagger", 1, 2),
    ("Sword", 3, 1),
    ("Leather", 1, 2),
    ("Chain Mail", 3, 1),
]

# 合成レシピ: 材料2つ (名前のアルファベット順) -> できるアイテム
RECIPES = {
    ("Potion", "Potion"): "Hi-Potion",
    ("Hi-Potion", "Hi-Potion"): "Elixir",
    ("Guard Herb", "Power Herb"): "Life Herb",
}

# 装備を強化できる草: 装備の種類 -> 草の種類
UPGRADE_HERBS = {WEAPON: ATK_UP, ARMOR: DEF_UP}


class Item:
    def __init__(self, base_name, char, color, kind, value):
        self.base_name = base_name
        self.char = char  # マップ上に表示する1文字
        self.color = color
        self.kind = kind
        self.value = value  # 回復量・上昇量など、種類ごとの効果の大きさ
        self.plus = 0  # 合成で強化された量 (装備のみ)
        self.x = 0  # 床に落ちているときの位置
        self.y = 0

    @property
    def name(self):
        return f"{self.base_name}+{self.plus}" if self.plus else self.base_name

    @property
    def is_equipment(self):
        return self.kind in (WEAPON, ARMOR)

    def describe(self):
        if self.kind == HEAL:
            return "Fully heals HP." if self.value >= FULL_HEAL else f"Heals {self.value} HP."
        if self.kind == ATK_UP:
            return f"Raises ATK by {self.value} forever."
        if self.kind == DEF_UP:
            return f"Raises DEF by {self.value} forever."
        if self.kind == MAX_HP_UP:
            return f"Raises max HP by {self.value} forever."
        if self.kind == WEAPON:
            return f"Weapon. ATK +{self.value} while equipped."
        return f"Armor. DEF +{self.value} while equipped."


def make_item(name):
    char, color, kind, value = ITEM_DATA[name]
    return Item(name, char, color, kind, value)


def random_item(floor):
    """フロアに応じたアイテムを1つ作る."""
    candidates = [entry for entry in SPAWN_TABLE if entry[1] <= floor]
    weights = [entry[2] for entry in candidates]
    name = random.choices(candidates, weights)[0][0]
    return make_item(name)


class Inventory:
    def __init__(self, capacity=10):
        self.capacity = capacity
        self.items = []

    @property
    def is_full(self):
        return len(self.items) >= self.capacity

    def add(self, item):
        """入れられたら True。いっぱいなら False."""
        if self.is_full:
            return False
        self.items.append(item)
        return True

    def remove(self, item):
        self.items.remove(item)


def is_equipped(player, item):
    return player.weapon is item or player.armor is item


def use_item(player, item):
    """アイテムを使う/装備する。(ログ用メッセージ, ターンを消費したか) を返す."""
    if item.kind == HEAL:
        if player.hp >= player.max_hp:
            return "Your HP is already full.", False
        amount = min(item.value, player.max_hp - player.hp)
        player.hp += amount
        player.inventory.remove(item)
        return f"You drink the {item.name}. +{amount} HP", True
    if item.kind == ATK_UP:
        player.base_atk += item.value
        player.inventory.remove(item)
        return f"You eat the {item.name}. ATK +{item.value}", True
    if item.kind == DEF_UP:
        player.base_defense += item.value
        player.inventory.remove(item)
        return f"You eat the {item.name}. DEF +{item.value}", True
    if item.kind == MAX_HP_UP:
        player.max_hp += item.value
        player.hp += item.value
        player.inventory.remove(item)
        return f"You eat the {item.name}. Max HP +{item.value}", True
    return _toggle_equip(player, item), True


def _toggle_equip(player, item):
    slot = "weapon" if item.kind == WEAPON else "armor"
    if getattr(player, slot) is item:
        setattr(player, slot, None)
        return f"You take off the {item.name}."
    setattr(player, slot, item)  # 同じ部位の装備は自動で入れ替わる
    return f"You equip the {item.name}."


def drop_item(player, item):
    """インベントリから取り出す。装備中なら外す."""
    if player.weapon is item:
        player.weapon = None
    if player.armor is item:
        player.armor = None
    player.inventory.remove(item)


# --- 合成 ---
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
        drop_item(player, second)
        return f"You forge the {first.name}! (+{gain})", True

    for equipment, herb in ((first, second), (second, first)):
        if equipment.is_equipment and UPGRADE_HERBS[equipment.kind] == herb.kind:
            _upgrade(equipment, herb.value)
            drop_item(player, herb)
            return f"You forge the {equipment.name}! (+{herb.value})", True

    key = tuple(sorted((first.base_name, second.base_name)))
    result_name = RECIPES.get(key)
    if result_name is None:
        return f"The {first.name} and {second.name} don't mix.", False
    items = player.inventory.items
    index = items.index(first)
    drop_item(player, first)
    drop_item(player, second)
    result = make_item(result_name)
    items.insert(min(index, len(items)), result)  # 1つめの材料があった位置に入れる
    return f"You make a {result.name}!", True


def _upgrade(item, amount):
    item.value += amount
    item.plus += amount
