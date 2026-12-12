"""アイテム・インベントリ。"""
import random
from collections import namedtuple
from typing import NamedTuple

# アイテムの種類
HEAL = "heal"  # HP 回復
ATK_UP = "atk_up"  # 攻撃力が永続的に上がる
DEF_UP = "def_up"  # 防御力が永続的に上がる
MAX_HP_UP = "max_hp_up"  # 最大 HP が永続的に上がる
WEAPON = "weapon"  # 装備すると攻撃力が上がる
ARMOR = "armor"  # 装備すると防御力が上がる
MATERIAL = "material"  # 敵が落とす素材。装備と合成すると特性が付く

ITEM_KINDS = (HEAL, ATK_UP, DEF_UP, MAX_HP_UP, WEAPON, ARMOR, MATERIAL)

FULL_HEAL = 999


def by_id(types):
    """マスターデータの定義のリストから、id で引く辞書を作る。id が重なっていたら止める。"""
    table = {}
    for t in types:
        if t.id in table:
            raise ValueError(f"master data: duplicate id {t.id!r}")
        table[t.id] = t
    return table


def check_master_data(source, problems):
    """マスターデータの検査で見つかった問題があれば、まとめて示して止める。"""
    if problems:
        raise ValueError(f"master data in {source}:\n" + "\n".join(f"  - {p}" for p in problems))


class ItemType(NamedTuple):
    """アイテムの種類の定義 (マスターデータ)。記号と色は glyphs.py、説明文は descriptions.py にある。"""
    id: str  # コードとほかの表から参照するときの名前
    name: str  # 画面とメッセージに出す名前
    kind: str
    value: int  # 回復量・上昇量など、種類ごとの効果の大きさ


ITEM_TYPES = by_id((
    ItemType("potion", "Potion", HEAL, 10),
    ItemType("hi_potion", "Hi-Potion", HEAL, 25),
    ItemType("elixir", "Elixir", HEAL, FULL_HEAL),
    ItemType("power_herb", "Power Herb", ATK_UP, 1),
    ItemType("guard_herb", "Guard Herb", DEF_UP, 1),
    ItemType("life_herb", "Life Herb", MAX_HP_UP, 5),
    ItemType("dagger", "Dagger", WEAPON, 2),
    ItemType("sword", "Sword", WEAPON, 4),
    ItemType("leather", "Leather", ARMOR, 1),
    ItemType("chain_mail", "Chain Mail", ARMOR, 3),
    ItemType("slime_gel", "Slime Gel", MATERIAL, 0),
    ItemType("bat_wing", "Bat Wing", MATERIAL, 0),
    ItemType("goblin_fang", "Goblin Fang", MATERIAL, 0),
    ItemType("orc_tusk", "Orc Tusk", MATERIAL, 0),
    ItemType("troll_blood", "Troll Blood", MATERIAL, 0),
    ItemType("wraith_dust", "Wraith Dust", MATERIAL, 0),
))


class TraitType(NamedTuple):
    """装備の特性の定義 (マスターデータ)。

    同じ部位の装備どうしを合成すると、後に選んだ方の特性が先に選んだ方へ移る。
    素材で同じ特性を重ねると段階が上がる。
    段階ごとの強さは entities.py の定数に、説明文は descriptions.py にある。
    """
    id: str
    name: str  # 画面とメッセージに出す名前
    kind: str  # 付く装備の種類
    max_level: int  # 最高の段階


TRAITS = by_id((
    TraitType("drain", "Drain", WEAPON, 3),
    TraitType("keen", "Keen", WEAPON, 3),
    TraitType("sharp", "Sharp", WEAPON, 1),
    TraitType("fury", "Fury", WEAPON, 3),
    TraitType("spikes", "Spikes", ARMOR, 3),
    TraitType("regen", "Regen", ARMOR, 3),
    TraitType("dodge", "Dodge", ARMOR, 3),
    TraitType("feast", "Feast", ARMOR, 1),
))
MAX_TRAITS = 3  # 1つの装備に付けられる特性の数
# 回復系の特性。1つの装備に1つまでしか付けられない
HEALING_TRAITS = ("drain", "regen", "feast")
# 装備している間のターン数で消える特性: 特性 -> 付いたときの残りターン数
TRAIT_TURNS = {"regen": 150}

# 素材と装備を合成したときに付く特性: 素材 -> 特性 (回復系の Regen と Drain は後半の敵の素材だけ)
MATERIAL_TRAITS = {
    "slime_gel": "spikes",
    "bat_wing": "dodge",
    "goblin_fang": "keen",
    "orc_tusk": "fury",
    "troll_blood": "regen",
    "wraith_dust": "drain",
}
TRAIT_CHANCE = 0.3  # 床に落ちる装備に特性が1つ付く確率
# 床に落ちる装備に回復系の特性が付き始めるフロア (Troll Blood を落とす Troll が出始める階)。
# 序盤に回復系の特性を拾うと、その後がほとんど危なくなくなるため
HEALING_TRAIT_FLOOR = 6


class Spawn(NamedTuple):
    """床に落ちるアイテムの出方。"""
    item: str  # ITEM_TYPES の id
    first_floor: int  # 出現する最小フロア
    weight: int  # 出やすさ


# (Hi-Potion と Life Herb は合成でしか作れない。素材は敵が落とす)
SPAWN_TABLE = [
    Spawn("potion", 1, 6),
    Spawn("elixir", 3, 1),
    Spawn("power_herb", 1, 2),
    Spawn("guard_herb", 2, 2),
    Spawn("dagger", 1, 2),
    Spawn("sword", 3, 1),
    Spawn("leather", 1, 2),
    Spawn("chain_mail", 3, 1),
]


class Item:
    def __init__(self, item_type):
        self.id = item_type.id
        self.type_name = item_type.name  # 種類の表示名 (強化の +N を付ける前の名前)
        self.kind = item_type.kind
        self.value = item_type.value  # 合成で強化すると増える
        self.plus = 0  # 合成で強化された量 (装備のみ)
        self.traits = []  # 特性の id (装備のみ。TRAITS を参照)
        self.trait_levels = {}  # 特性の段階 (1 から。素材で重ねると上がる)
        self.trait_turns = {}  # TRAIT_TURNS にある特性の残りターン数
        self.x = 0  # 床に落ちているときの位置
        self.y = 0

    @property
    def name(self):
        return f"{self.type_name}+{self.plus}" if self.plus else self.type_name

    def set_traits(self, traits, *sources):
        """特性を traits に置き換える。

        段階は、自分と sources に付いていたうちの高い方を引き継ぐ。
        残りターン数は、自分か sources に付いていた分を引き継ぐ。
        """
        turns = {}
        levels = {}
        for trait in traits:
            levels[trait] = merged_trait_level(trait, self, *sources)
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


def merged_trait_level(trait, *items):
    """特性を合わせたときの段階: items に付いていたうちの高い方 (どれにもなければ、新しく付くので 1)。"""
    return max([item.trait_level(trait) for item in items] + [1])


def trait_name(trait):
    """画面とメッセージに出す特性の名前。"""
    return TRAITS[trait].name


def trait_label(trait, level):
    """画面に出す特性の名前。段階が2以上なら "Keen2" のように数字を付ける。"""
    name = trait_name(trait)
    return f"{name}{level}" if level >= 2 else name


def max_trait_level(trait):
    return TRAITS[trait].max_level


def healing_trait(item):
    """装備に付いている回復系の特性 (なければ None)。"""
    return next((t for t in item.traits if t in HEALING_TRAITS), None)


def equipment_label(kind):
    """メッセージで使う部位の呼び方 ("a weapon" / "armor")。"""
    return "a weapon" if kind == WEAPON else "armor"


def item_name(item_id):
    """画面とメッセージに出すアイテムの名前。"""
    return ITEM_TYPES[item_id].name


def make_item(item_id):
    return Item(ITEM_TYPES[item_id])


def random_item(floor):
    """フロアに応じたアイテムを1つ作る。"""
    candidates = [spawn for spawn in SPAWN_TABLE if spawn.first_floor <= floor]
    weights = [spawn.weight for spawn in candidates]
    item = make_item(random.choices(candidates, weights)[0].item)
    if item.is_equipment and random.random() < TRAIT_CHANCE:
        traits = [t for t in traits_for(item.kind) if floor >= HEALING_TRAIT_FLOOR or t not in HEALING_TRAITS]
        item.set_traits([random.choice(traits)])
    return item


def traits_for(kind):
    """その種類の装備に付く特性の id のリスト。"""
    return [t.id for t in TRAITS.values() if t.kind == kind]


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


# アイテムを使った結果
# message: ログ用メッセージ / acted: ターンを消費したか
Used = namedtuple("Used", "message acted")


def use_item(player, item):
    """アイテムを使う/装備する。Used を返す。"""
    if item.kind == MATERIAL:
        return Used(f"Combine the {item.name} with equipment to use it.", acted=False)
    if item.kind == HEAL:
        if player.hp >= player.max_hp:
            return Used("Your HP is already full.", acted=False)
        amount = min(item.value, player.max_hp - player.hp)
        player.hp += amount
        player.inventory.remove(item)
        return Used(f"You drink the {item.name}. +{amount} HP", acted=True)
    if item.kind == ATK_UP:
        player.base_atk += item.value
        player.inventory.remove(item)
        return Used(f"You eat the {item.name}. ATK +{item.value}", acted=True)
    if item.kind == DEF_UP:
        player.base_defense += item.value
        player.inventory.remove(item)
        return Used(f"You eat the {item.name}. DEF +{item.value}", acted=True)
    if item.kind == MAX_HP_UP:
        player.max_hp += item.value
        player.hp += item.value
        player.inventory.remove(item)
        return Used(f"You eat the {item.name}. Max HP +{item.value}", acted=True)
    return Used(_toggle_equip(player, item), acted=True)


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


def _master_data_problems():
    problems = []
    for t in ITEM_TYPES.values():
        if t.kind not in ITEM_KINDS:
            problems.append(f"item {t.id!r} has an unknown kind {t.kind!r}")
    for t in TRAITS.values():
        if t.kind not in (WEAPON, ARMOR):
            problems.append(f"trait {t.id!r} must go on a weapon or armor")
        if t.max_level < 1:
            problems.append(f"trait {t.id!r} needs a max level of 1 or more")
    for trait in (*HEALING_TRAITS, *TRAIT_TURNS):
        if trait not in TRAITS:
            problems.append(f"unknown trait {trait!r} in HEALING_TRAITS or TRAIT_TURNS")
    materials = {t.id for t in ITEM_TYPES.values() if t.kind == MATERIAL}
    if set(MATERIAL_TRAITS) != materials:
        problems.append(f"MATERIAL_TRAITS must list every material: {sorted(set(MATERIAL_TRAITS) ^ materials)}")
    for material, trait in MATERIAL_TRAITS.items():
        if trait not in TRAITS:
            problems.append(f"material {material!r} gives an unknown trait {trait!r}")
    for spawn in SPAWN_TABLE:
        if spawn.item not in ITEM_TYPES:
            problems.append(f"SPAWN_TABLE has an unknown item {spawn.item!r}")
        if spawn.first_floor < 1 or spawn.weight < 1:
            problems.append(f"SPAWN_TABLE entry for {spawn.item!r} needs a floor and weight of 1 or more")
    return problems


check_master_data("items.py", _master_data_problems())
