"""アイテム・インベントリ。"""
import random

# アイテムの種類
HEAL = "heal"  # HP 回復
ATK_UP = "atk_up"  # 攻撃力が永続的に上がる
DEF_UP = "def_up"  # 防御力が永続的に上がる
MAX_HP_UP = "max_hp_up"  # 最大 HP が永続的に上がる
WEAPON = "weapon"  # 装備すると攻撃力が上がる
ARMOR = "armor"  # 装備すると防御力が上がる
MATERIAL = "material"  # 敵が落とす素材。装備と合成すると特性が付く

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
    "Slime Gel": ("*", 11, MATERIAL, 0),
    "Bat Wing": ("*", 13, MATERIAL, 0),
    "Goblin Fang": ("*", 9, MATERIAL, 0),
    "Orc Tusk": ("*", 8, MATERIAL, 0),
    "Troll Blood": ("*", 3, MATERIAL, 0),
    "Wraith Dust": ("*", 6, MATERIAL, 0),
}

# 装備の特性: name -> (付く装備の種類, 段階ごとの説明)
# 同じ部位の装備どうしを合成すると、後に選んだ方の特性が先に選んだ方へ移る。
# 素材で同じ特性を重ねると段階が上がる (説明の数が、その特性の最高の段階)。
# 段階ごとの強さは entities.py の定数にある
TRAITS = {
    "Drain": (WEAPON, (
        "Heals 1/5 of damage dealt (max 2).",
        "Heals 1/4 of damage dealt (max 3).",
        "Heals 1/3 of damage dealt (max 4).",
    )),
    "Keen": (WEAPON, (
        "1 in 5 hits deal double damage.",
        "1 in 4 hits deal double damage.",
        "1 in 3 hits deal double damage.",
    )),
    "Sharp": (WEAPON, ("Your hits ignore enemy DEF.",)),
    "Fury": (WEAPON, (
        "ATK +3 while HP is half or less.",
        "ATK +5 while HP is half or less.",
        "ATK +7 while HP is half or less.",
    )),
    "Spikes": (ARMOR, (
        "Attackers take 1/2 the damage.",
        "Attackers take 3/4 the damage.",
        "Attackers take the full damage.",
    )),
    "Regen": (ARMOR, (
        "Heals 1 HP every 6 turns.",
        "Heals 1 HP every 5 turns.",
        "Heals 1 HP every 4 turns.",
    )),
    "Dodge": (ARMOR, (
        "1 in 6 enemy attacks miss.",
        "1 in 5 enemy attacks miss.",
        "1 in 4 enemy attacks miss.",
    )),
    "Feast": (ARMOR, ("Heals 3 HP per enemy defeated.",)),
}
MAX_TRAITS = 3  # 1つの装備に付けられる特性の数
# 回復系の特性。1つの装備に1つまでしか付けられない
HEALING_TRAITS = ("Drain", "Regen", "Feast")
# 装備している間のターン数で消える特性: name -> 付いたときの残りターン数
TRAIT_TURNS = {"Regen": 150}

# 素材と装備を合成したときに付く特性 (回復系の Regen と Drain は後半の敵の素材だけ)
MATERIAL_TRAITS = {
    "Slime Gel": "Spikes",
    "Bat Wing": "Dodge",
    "Goblin Fang": "Keen",
    "Orc Tusk": "Fury",
    "Troll Blood": "Regen",
    "Wraith Dust": "Drain",
}
TRAIT_CHANCE = 0.3  # 床に落ちる装備に特性が1つ付く確率
# 床に落ちる装備に回復系の特性が付き始めるフロア (Troll Blood を落とす Troll が出始める階)。
# 序盤に回復系の特性を拾うと、その後がほとんど危なくなくなるため
HEALING_TRAIT_FLOOR = 6

# 床に落ちるアイテム: name, 出現する最小フロア, 出やすさ
# (Hi-Potion と Life Herb は合成でしか作れない。素材は敵が落とす)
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


class Item:
    def __init__(self, base_name, char, color, kind, value):
        self.base_name = base_name
        self.char = char  # マップ上に表示する1文字
        self.color = color
        self.kind = kind
        self.value = value  # 回復量・上昇量など、種類ごとの効果の大きさ
        self.plus = 0  # 合成で強化された量 (装備のみ)
        self.traits = []  # 特性の名前 (装備のみ。TRAITS を参照)
        self.trait_levels = {}  # 特性の段階 (1 から。素材で重ねると上がる)
        self.trait_turns = {}  # TRAIT_TURNS にある特性の残りターン数
        self.x = 0  # 床に落ちているときの位置
        self.y = 0

    @property
    def name(self):
        return f"{self.base_name}+{self.plus}" if self.plus else self.base_name

    def set_traits(self, traits, *sources):
        """特性を traits に置き換える。

        段階は、自分と sources に付いていたうちの高い方を引き継ぐ。
        残りターン数は、自分か sources に付いていた分を引き継ぐ。
        """
        turns = {}
        levels = {}
        for trait in traits:
            levels[trait] = max([i.trait_level(trait) for i in (self, *sources)] + [1])
            if trait in TRAIT_TURNS:
                owners = [i for i in (self, *sources) if trait in i.trait_turns]
                turns[trait] = owners[0].trait_turns[trait] if owners else TRAIT_TURNS[trait]
        self.traits = list(traits)
        self.trait_levels = levels
        self.trait_turns = turns

    def trait_level(self, trait):
        """その特性の段階 (付いていなければ 0)。"""
        return self.trait_levels.get(trait, 1) if trait in self.traits else 0

    def raise_trait(self, trait):
        self.trait_levels[trait] = self.trait_level(trait) + 1

    def trait_label(self, trait):
        """画面に出す特性の名前 (段階が2以上なら "Keen2" のように数字を付ける)。"""
        return trait_label(trait, self.trait_level(trait))

    def trait_description(self, trait):
        return TRAITS[trait][1][self.trait_level(trait) - 1]

    def wear_trait(self, trait):
        """ターン数で消える特性の残りを1減らす。消えたら True を返す。"""
        if trait not in self.trait_turns:
            return False
        self.trait_turns[trait] -= 1
        if self.trait_turns[trait] > 0:
            return False
        self.set_traits([t for t in self.traits if t != trait])
        return True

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
        if self.kind == MATERIAL:
            trait = MATERIAL_TRAITS[self.base_name]
            return f"Material. Adds or raises {trait} on {equipment_label(TRAITS[trait][0])}."
        return f"Armor. DEF +{self.value} while equipped."


def trait_label(trait, level):
    """画面に出す特性の名前。段階が2以上なら "Keen2" のように数字を付ける。"""
    return f"{trait}{level}" if level >= 2 else trait


def max_trait_level(trait):
    return len(TRAITS[trait][1])


def healing_trait(item):
    """装備に付いている回復系の特性 (なければ None)。"""
    return next((t for t in item.traits if t in HEALING_TRAITS), None)


def equipment_label(kind):
    """メッセージで使う部位の呼び方 ("a weapon" / "armor")。"""
    return "a weapon" if kind == WEAPON else "armor"


def make_item(name):
    char, color, kind, value = ITEM_DATA[name]
    return Item(name, char, color, kind, value)


def random_item(floor):
    """フロアに応じたアイテムを1つ作る。"""
    candidates = [entry for entry in SPAWN_TABLE if entry[1] <= floor]
    weights = [entry[2] for entry in candidates]
    name = random.choices(candidates, weights)[0][0]
    item = make_item(name)
    if item.is_equipment and random.random() < TRAIT_CHANCE:
        traits = [t for t in traits_for(item.kind) if floor >= HEALING_TRAIT_FLOOR or t not in HEALING_TRAITS]
        item.set_traits([random.choice(traits)])
    return item


def traits_for(kind):
    """その種類の装備に付く特性の名前のリスト。"""
    return [name for name, (trait_kind, _) in TRAITS.items() if trait_kind == kind]


class Inventory:
    def __init__(self, capacity=10):
        self.capacity = capacity
        self.items = []

    @property
    def is_full(self):
        return len(self.items) >= self.capacity

    def add(self, item):
        """入れられたら True。いっぱいなら False。"""
        if self.is_full:
            return False
        self.items.append(item)
        return True

    def remove(self, item):
        self.items.remove(item)


def is_equipped(player, item):
    return player.weapon is item or player.armor is item


def use_item(player, item):
    """アイテムを使う/装備する。(ログ用メッセージ, ターンを消費したか) を返す。"""
    if item.kind == MATERIAL:
        return f"Combine the {item.name} with equipment to use it.", False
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


def remove_item(player, item):
    """インベントリから取り除く。装備中なら外す (床には置かない)。"""
    if player.weapon is item:
        player.weapon = None
    if player.armor is item:
        player.armor = None
    player.inventory.remove(item)
