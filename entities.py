"""プレイヤー・敵・戦闘。"""
import random
from typing import NamedTuple

from items import ITEM_TYPES, MATERIAL, TRAITS, Inventory, Item, check_master_data, trait_name
from rules import LAST_FLOOR

DIRECTIONS = [(0, -1), (0, 1), (-1, 0), (1, 0)]

PLAYER_ID = "player"  # プレイヤーの id (敵の id と同じ表で、記号と色を引く)

# DEF がどれだけ高くても、攻撃側の ATK のこの割合 (1/3) のダメージは受ける
MIN_DAMAGE_DIVISOR = 3
# ボスだけは下限が高い (1/2)。防具を鍛えきっても、最後の戦いで攻撃が軽くなりすぎないようにする
BOSS_MIN_DAMAGE_DIVISOR = 2

# 装備の特性の強さ。段階のある特性は (段階1, 段階2, 段階3) の順
# (画面に出す説明文は、descriptions.py がこの値から作る)
CRITICAL_CHANCE = (1 / 5, 1 / 4, 1 / 3)  # Keen
DODGE_CHANCE = (1 / 6, 1 / 5, 1 / 4)  # Dodge
FURY_ATK = (3, 5, 7)  # Fury
DRAIN_DIVISOR = (5, 4, 3)  # Drain: 与えたダメージのこの割合 (1/5 など) だけ回復する
DRAIN_MAX = (2, 3, 4)  # Drain: 1回の攻撃で回復する量の上限
SPIKES_PERCENT = (50, 75, 100)  # Spikes: 受けたダメージのこの割合 (%) を返す
REGEN_INTERVAL = (6, 5, 4)  # Regen: このターン数ごとに REGEN_HEAL 回復
REGEN_HEAL = 1
FEAST_HEAL = 3  # Feast


def trait_strength(strengths, level):
    """上の表 (段階1, 段階2, 段階3) から、段階 level (1 から) の強さを引く。"""
    return strengths[level - 1]


# レベルアップで上がる能力値
LEVEL_UP_HP = 5
LEVEL_UP_ATK = 1


def exp_for_level(level):
    """そのレベルになるのに必要な経験値の合計。Lv2=10, Lv3=25, Lv4=45, ..."""
    n = level - 1
    return 10 * n + 5 * n * (n - 1) // 2


class Entity:
    def __init__(self, x, y, entity_id, name, hp, atk, defense):
        self.x = x
        self.y = y
        self.id = entity_id  # 記号と色は glyphs.py でこの id から決まる
        self.name = name  # メッセージに出す名前
        self.max_hp: int = hp
        self.hp: int = hp
        self.base_atk = atk
        self.base_defense = defense

    @property
    def atk(self):
        return self.base_atk

    @property
    def defense(self):
        return self.base_defense

    @property
    def is_alive(self):
        return self.hp > 0

    def take_damage(self, amount):
        self.hp = max(0, self.hp - amount)

    def heal(self, amount):
        """HP を回復し、実際に回復した量を返す。"""
        amount = min(amount, self.max_hp - self.hp)
        self.hp += amount
        return amount

    def has_trait(self, name):
        return False  # 特性は装備に付くので、装備のない敵は持たない

    def trait_level(self, name):
        return 0


class Player(Entity):
    def __init__(self, x=0, y=0):
        super().__init__(x, y, PLAYER_ID, "You", hp=30, atk=5, defense=1)
        self.exp = 0
        self.level = 1
        self.next_exp = exp_for_level(2)  # 次のレベルに必要な経験値の合計
        self.inventory = Inventory()
        self.weapon: Item | None = None
        self.armor: Item | None = None
        self.regen_turns = 0  # Regen で回復するまでの経過ターン

    def gain_exp(self, amount):
        """経験値を足す。レベルが上がったら上がった後のレベルのリストを返す。"""
        self.exp += amount
        gained = []
        while self.exp >= self.next_exp:
            self.level += 1
            self.max_hp += LEVEL_UP_HP
            self.hp += LEVEL_UP_HP
            self.base_atk += LEVEL_UP_ATK
            if self.level % 3 == 0:  # 3レベルごとに防御も上がる
                self.base_defense += 1
            self.next_exp = exp_for_level(self.level + 1)
            gained.append(self.level)
        return gained

    # 装備中の武器・防具のぶんを足した値
    @property
    def atk(self):
        atk = self.base_atk + (self.weapon.value if self.weapon else 0)
        fury = self.trait_level("fury")
        if fury and self.hp * 2 <= self.max_hp:
            atk += trait_strength(FURY_ATK, fury)
        return atk

    @property
    def defense(self):
        return self.base_defense + (self.armor.value if self.armor else 0)

    def has_trait(self, name):
        """装備中の武器か防具にその特性があるか。"""
        return self.trait_level(name) > 0

    def trait_level(self, name):
        """装備中の武器と防具にあるその特性の段階 (なければ 0)。"""
        return max((item.trait_level(name) for item in (self.weapon, self.armor) if item), default=0)

    def regenerate(self):
        """ターンの終わりに呼ぶ。Regen があれば数ターンごとに HP を 1 回復する。

        Regen は効いている間のターン数で消える (歩き回って何度でも全回復できないように)。
        消えたらログ用のメッセージを返す (なければ None)。
        """
        regen = self.trait_level("regen")
        if not regen:
            self.regen_turns = 0
            return None
        self.regen_turns += 1
        if self.regen_turns >= trait_strength(REGEN_INTERVAL, regen):
            self.regen_turns = 0
            self.heal(REGEN_HEAL)
        if self.armor and self.armor.wear_trait("regen"):
            return f"The {trait_name('regen')} on your {self.armor.name} wears off."
        return None


class Enemy(Entity):
    def __init__(self, x, y, enemy_type, hp, atk, exp, is_boss=False):
        super().__init__(x, y, enemy_type.id, enemy_type.name, hp, atk, enemy_type.defense)
        self.drop = enemy_type.drop  # 倒されたときに落とす素材の id (なければ None)
        self.sight = enemy_type.sight  # この距離以内ならプレイヤーを追いかける
        self.exp = exp  # 倒したときにもらえる経験値 (深い階ほど多い)
        self.is_boss = is_boss  # 倒すとゲームクリア

    def act(self, player, dungeon, enemies):
        """1ターン分行動する。ログに出すメッセージのリストを返す。"""
        dx = player.x - self.x
        dy = player.y - self.y
        distance = abs(dx) + abs(dy)
        if distance == 1:
            return attack(self, player)
        if distance <= self.sight:
            steps = _steps_toward(dx, dy)
        else:
            steps = random.sample(DIRECTIONS, len(DIRECTIONS))
        for sx, sy in steps:
            nx, ny = self.x + sx, self.y + sy
            if dungeon.is_walkable(nx, ny) and not is_occupied(nx, ny, player, enemies):
                self.x, self.y = nx, ny
                break
        return []


def _steps_toward(dx, dy):
    """目標方向への1歩の候補を、距離の大きい軸から順に返す。"""
    sx = (dx > 0) - (dx < 0)
    sy = (dy > 0) - (dy < 0)
    horizontal = (sx, 0)
    vertical = (0, sy)
    order = [horizontal, vertical] if abs(dx) >= abs(dy) else [vertical, horizontal]
    return [step for step in order if step != (0, 0)]


def is_occupied(x, y, player, enemies):
    if (player.x, player.y) == (x, y):
        return True
    return any((e.x, e.y) == (x, y) for e in enemies)


class EnemyType(NamedTuple):
    """敵の種類の定義 (マスターデータ)。記号と色は glyphs.py にある。"""
    id: str  # コードとほかの表から参照するときの名前
    name: str  # メッセージに出す名前
    hp: int
    atk: int
    defense: int
    exp: int  # 倒したときにもらえる経験値
    sight: int  # この距離以内ならプレイヤーを追いかける
    first_floor: int  # 出現する最初のフロア
    last_floor: int  # 出現する最後のフロア
    drop: str | None  # 倒されたときに DROP_CHANCE で落とす素材 (ITEM_TYPES の id)


# 後半は弱い敵が出なくなり、強い敵の割合が増える
ENEMY_TYPES = [
    EnemyType("slime", "Slime", hp=6, atk=3, defense=0, exp=2, sight=4, first_floor=1, last_floor=5,
              drop="slime_gel"),
    EnemyType("bat", "Bat", hp=5, atk=4, defense=0, exp=3, sight=6, first_floor=1, last_floor=6,
              drop="bat_wing"),
    EnemyType("goblin", "Goblin", hp=12, atk=5, defense=1, exp=5, sight=6, first_floor=2, last_floor=6,
              drop="goblin_fang"),
    EnemyType("orc", "Orc", hp=20, atk=7, defense=2, exp=10, sight=7, first_floor=4, last_floor=8,
              drop="orc_tusk"),
    EnemyType("troll", "Troll", hp=36, atk=9, defense=3, exp=16, sight=7, first_floor=6, last_floor=10,
              drop="troll_blood"),
    EnemyType("wraith", "Wraith", hp=26, atk=11, defense=1, exp=20, sight=9, first_floor=8, last_floor=10,
              drop="wraith_dust"),
    # 一撃が重く、後半の DEF でも攻撃が通る。後半の ATK でも一撃では倒れず、必ず殴り返してくる
    EnemyType("minotaur", "Minotaur", hp=45, atk=20, defense=2, exp=18, sight=7, first_floor=8, last_floor=10,
              drop=None),
]
DROP_CHANCE = 0.1

# 最深階にいるボス (素材は落とさない)
BOSS_TYPE = EnemyType("dragon", "Dragon", hp=340, atk=32, defense=4, exp=0, sight=10,
                      first_floor=LAST_FLOOR, last_floor=LAST_FLOOR, drop=None)


# 2階進むごとに敵に足される能力値
FLOOR_HP_BONUS = 2
FLOOR_ATK_BONUS = 1.5


def spawn_enemy(x, y, floor):
    """フロアに応じた敵を1体作る。深い階ほど少し強くなる。"""
    candidates = [t for t in ENEMY_TYPES if t.first_floor <= floor <= t.last_floor]
    enemy_type = random.choice(candidates)
    bonus = (floor - 1) // 2
    return Enemy(
        x, y, enemy_type,
        hp=enemy_type.hp + bonus * FLOOR_HP_BONUS,
        atk=enemy_type.atk + int(bonus * FLOOR_ATK_BONUS),
        exp=enemy_type.exp + bonus,
    )


def spawn_boss(x, y):
    return Enemy(x, y, BOSS_TYPE, hp=BOSS_TYPE.hp, atk=BOSS_TYPE.atk, exp=BOSS_TYPE.exp, is_boss=True)


def min_damage(attacker):
    """attacker の攻撃が、相手の DEF がどれだけ高くても与えるダメージ (乱数の前)。"""
    boss = isinstance(attacker, Enemy) and attacker.is_boss
    return attacker.atk // (BOSS_MIN_DAMAGE_DIVISOR if boss else MIN_DAMAGE_DIVISOR)


def attack(attacker, defender):
    """攻撃を1回行い、ログ用のメッセージのリストを返す。

    装備の特性 (Dodge, Sharp, Keen, Drain, Spikes) もここで効く。
    特性は装備に付くので、持つのはプレイヤーだけである (敵の trait_level は常に 0)。
    そのため Dodge と Drain のメッセージは、プレイヤーがかわした・吸った文で書く。
    """
    by_player = isinstance(attacker, Player)
    dodge = defender.trait_level("dodge")
    if dodge and random.random() < trait_strength(DODGE_CHANCE, dodge):
        return [f"You dodge the {attacker.name}'s attack."]
    defense = 0 if attacker.has_trait("sharp") else defender.defense
    base = max(attacker.atk - defense, min_damage(attacker))
    damage = max(1, base + random.randint(-1, 1))
    keen = attacker.trait_level("keen")
    critical = keen > 0 and random.random() < trait_strength(CRITICAL_CHANCE, keen)
    if critical:
        damage *= 2
    defender.take_damage(damage)
    if by_player:
        hit = f"You hit the {defender.name} for {damage}."
    else:
        hit = f"The {attacker.name} hits you for {damage}."
    messages = [f"Critical! {hit}" if critical else hit]
    drain = attacker.trait_level("drain")
    if drain:
        amount = max(1, damage // trait_strength(DRAIN_DIVISOR, drain))
        healed = attacker.heal(min(trait_strength(DRAIN_MAX, drain), amount))
        if healed:
            messages.append(f"You drain {healed} HP.")
    spikes = defender.trait_level("spikes")
    if spikes:
        spike = max(1, damage * trait_strength(SPIKES_PERCENT, spikes) // 100)
        attacker.take_damage(spike)
        messages.append(f"{trait_name('spikes')} hit the {attacker.name} for {spike}.")
    return messages


def _master_data_problems():
    problems = []
    ids = [t.id for t in (*ENEMY_TYPES, BOSS_TYPE)] + [PLAYER_ID]
    for enemy_id in {i for i in ids if ids.count(i) > 1}:
        problems.append(f"duplicate id {enemy_id!r} among the player and enemies")
    for t in (*ENEMY_TYPES, BOSS_TYPE):
        if t.drop is not None and getattr(ITEM_TYPES.get(t.drop), "kind", None) != MATERIAL:
            problems.append(f"enemy {t.id!r} drops {t.drop!r}, which is not a material")
        if not 1 <= t.first_floor <= t.last_floor <= LAST_FLOOR:
            problems.append(f"enemy {t.id!r} needs floors within 1..{LAST_FLOOR}")
    for floor in range(1, LAST_FLOOR + 1):
        if not any(t.first_floor <= floor <= t.last_floor for t in ENEMY_TYPES):
            problems.append(f"no enemy appears on floor {floor}")
    # 段階のある特性の強さは、段階の数だけ並べる
    strengths = {
        "keen": CRITICAL_CHANCE, "dodge": DODGE_CHANCE, "fury": FURY_ATK, "drain": DRAIN_DIVISOR,
        "spikes": SPIKES_PERCENT, "regen": REGEN_INTERVAL,
    }
    for trait, values in strengths.items():
        if len(values) != TRAITS[trait].max_level:
            problems.append(f"trait {trait!r} has {len(values)} strengths for {TRAITS[trait].max_level} levels")
    if len(DRAIN_MAX) != TRAITS["drain"].max_level:
        problems.append("DRAIN_MAX must have one value per level of 'drain'")
    return problems


check_master_data("entities.py", _master_data_problems())
