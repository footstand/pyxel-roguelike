"""画面に出す説明文: アイテムと特性の説明、レシピ図鑑の基本のルール (ゲームのルールには関わらない)。"""
from fractions import Fraction

from crafting import herb_upgrades
from entities import (
    CRITICAL_CHANCE,
    DODGE_CHANCE,
    DRAIN_DIVISOR,
    DRAIN_MAX,
    FEAST_HEAL,
    FURY_ATK,
    REGEN_HEAL,
    REGEN_INTERVAL,
    SPIKES_PERCENT,
    trait_strength,
)
from items import (
    ARMOR,
    ATK_UP,
    DEF_UP,
    FULL_HEAL,
    HEAL,
    MATERIAL,
    MATERIAL_TRAITS,
    MAX_HP_UP,
    TRAITS,
    WEAPON,
    check_master_data,
    equipment_label,
    trait_name,
)

# 特性の説明: 特性の id -> 段階 (1 から) を受け取って説明文を返す関数。
# 数値は entities.py の特性の強さから取るので、強さを変えれば説明も変わる
TRAIT_DESCRIPTIONS = {
    "drain": lambda lv: (f"Heals 1/{trait_strength(DRAIN_DIVISOR, lv)} of damage dealt"
                         f" (max {trait_strength(DRAIN_MAX, lv)})."),
    "keen": lambda lv: f"{one_in(trait_strength(CRITICAL_CHANCE, lv))} hits deal double damage.",
    "sharp": lambda lv: "Your hits ignore enemy DEF.",
    "fury": lambda lv: f"ATK +{trait_strength(FURY_ATK, lv)} while HP is half or less.",
    "spikes": lambda lv: f"Attackers take {share_of_damage(trait_strength(SPIKES_PERCENT, lv))}.",
    "regen": lambda lv: f"Heals {REGEN_HEAL} HP every {trait_strength(REGEN_INTERVAL, lv)} turns.",
    "dodge": lambda lv: f"{one_in(trait_strength(DODGE_CHANCE, lv))} enemy attacks miss.",
    "feast": lambda lv: f"Heals {FEAST_HEAL} HP per enemy defeated.",
}


def one_in(chance):
    """確率を "1 in 5" のように書く (1/N の形でなければ "30%" のように)。"""
    n = round(1 / chance)
    return f"1 in {n}" if abs(chance - 1 / n) < 1e-9 else f"{round(chance * 100)}%"


def share_of_damage(percent):
    """受けたダメージの割合 (%) を "1/2 the damage" "the full damage" のように書く。"""
    if percent >= 100:
        return "the full damage"
    fraction = Fraction(percent, 100)
    return f"{fraction.numerator}/{fraction.denominator} the damage"


# 図鑑で使う部位の名前と、強化で上がる能力
GEAR_NAMES = {WEAPON: ("Weapon", "ATK"), ARMOR: ("Armor", "DEF")}


def trait_description(trait, level, turns_left=None):
    """特性の説明。ターン数で消える特性は、文末の "." のかわりに残りのターン数 "(42 left)" を付ける。"""
    text = TRAIT_DESCRIPTIONS[trait](level)
    if turns_left is None:
        return text
    return f"{text.removesuffix('.')} ({turns_left} left)"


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

    crafting.combine の 1〜3 のルールを書く。どの草でどれだけ強化できるかは crafting.herb_upgrades から取る。
    """
    rules = [(f"{gear} + {gear}", "Upgrade + traits") for gear, _ in GEAR_NAMES.values()]
    for kind, herb in herb_upgrades():
        gear, stat = GEAR_NAMES[kind]
        rules.append((f"{gear} + {herb.name}", f"{stat} +{herb.value}"))
    rules.append(("Gear + Material", "Adds or raises trait"))  # 素材ごとに決まった特性
    return rules


def _master_data_problems():
    problems = []
    if set(TRAIT_DESCRIPTIONS) != set(TRAITS):
        problems.append(f"TRAIT_DESCRIPTIONS must match the traits: {sorted(set(TRAIT_DESCRIPTIONS) ^ set(TRAITS))}")
    return problems


check_master_data("descriptions.py", _master_data_problems())
