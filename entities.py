"""プレイヤー・敵・戦闘."""
import random

from items import HEALING_TRAITS, Inventory, Item

DIRECTIONS = [(0, -1), (0, 1), (-1, 0), (1, 0)]

# DEF がどれだけ高くても、攻撃側の ATK のこの割合 (1/3) のダメージは受ける
MIN_DAMAGE_DIVISOR = 3

# 装備の特性の強さ。段階のある特性は (段階1, 段階2, 段階3) の順
# (説明文は items.py の TRAITS にあるので、変えたら合わせて直す)
CRITICAL_CHANCE = (1 / 5, 1 / 4, 1 / 3)  # Keen
DODGE_CHANCE = (1 / 6, 1 / 5, 1 / 4)  # Dodge
FURY_ATK = (3, 5, 7)  # Fury
DRAIN_DIVISOR = (5, 4, 3)  # Drain: 与えたダメージのこの割合 (1/5 など) だけ回復する
DRAIN_MAX = (2, 3, 4)  # Drain: 1回の攻撃で回復する量の上限
SPIKES_PERCENT = (50, 75, 100)  # Spikes: 受けたダメージのこの割合 (%) を返す
REGEN_INTERVAL = (6, 5, 4)  # Regen: このターン数ごとに 1 回復
FEAST_HEAL = 3  # Feast

# レベルアップで上がる能力値
LEVEL_UP_HP = 5
LEVEL_UP_ATK = 1


def exp_for_level(level):
    """そのレベルになるのに必要な経験値の合計。Lv2=10, Lv3=25, Lv4=45, ..."""
    n = level - 1
    return 10 * n + 5 * n * (n - 1) // 2


class Entity:
    def __init__(self, x, y, name, char, color, hp, atk, defense):
        self.x = x
        self.y = y
        self.name = name
        self.char = char  # マップ上に表示する1文字
        self.color = color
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
        """HP を回復し、実際に回復した量を返す."""
        amount = min(amount, self.max_hp - self.hp)
        self.hp += amount
        return amount

    def has_trait(self, name):
        return False  # 特性は装備に付くので、装備のない敵は持たない

    def trait_level(self, name):
        return 0


class Player(Entity):
    def __init__(self, x=0, y=0):
        super().__init__(x, y, "You", "@", 10, hp=30, atk=5, defense=1)
        self.exp = 0
        self.level = 1
        self.next_exp = exp_for_level(2)  # 次のレベルに必要な経験値の合計
        self.inventory = Inventory()
        self.weapon: Item | None = None
        self.armor: Item | None = None
        self.regen_turns = 0  # Regen で回復するまでの経過ターン

    def gain_exp(self, amount):
        """経験値を足す。レベルが上がったら上がった後のレベルのリストを返す."""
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
        fury = self.trait_level("Fury")
        if fury and self.hp * 2 <= self.max_hp:
            atk += FURY_ATK[fury - 1]
        return atk

    @property
    def defense(self):
        return self.base_defense + (self.armor.value if self.armor else 0)

    def has_trait(self, name):
        """装備中の武器か防具のその特性が効いているか."""
        return name in self.active_traits()

    def trait_level(self, name):
        """効いているその特性の段階 (効いていなければ 0)."""
        if not self.has_trait(name):
            return 0
        return max(item.trait_level(name) for item in (self.weapon, self.armor) if item)

    def active_traits(self):
        """効いている特性のリスト。回復系は1つだけ効く (武器と防具の両方にあれば武器の方)."""
        traits = []
        for item in (self.weapon, self.armor):
            for trait in item.traits if item else []:
                if trait in HEALING_TRAITS and any(t in HEALING_TRAITS for t in traits):
                    continue
                traits.append(trait)
        return traits

    def regenerate(self):
        """ターンの終わりに呼ぶ。Regen があれば数ターンごとに HP を 1 回復する.

        Regen は効いている間のターン数で消える (歩き回って何度でも全回復できないように)。
        消えたらログ用のメッセージを返す (なければ None)。
        """
        regen = self.trait_level("Regen")
        if not regen:
            self.regen_turns = 0
            return None
        self.regen_turns += 1
        if self.regen_turns >= REGEN_INTERVAL[regen - 1]:
            self.regen_turns = 0
            self.heal(1)
        if self.armor and self.armor.wear_trait("Regen"):
            return f"The Regen on your {self.armor.name} wears off."
        return None


class Enemy(Entity):
    def __init__(self, x, y, name, char, color, hp, atk, defense, exp, sight, is_boss=False):
        super().__init__(x, y, name, char, color, hp, atk, defense)
        self.exp = exp  # 倒したときにもらえる経験値
        self.sight = sight  # この距離以内ならプレイヤーを追いかける
        self.is_boss = is_boss  # 倒すとゲームクリア

    def act(self, player, dungeon, enemies):
        """1ターン分行動する。ログに出すメッセージのリストを返す."""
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
    """目標方向への1歩の候補を、距離の大きい軸から順に返す."""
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


# name, char, color, hp, atk, def, exp, sight, 出現する最初と最後のフロア
# (後半は弱い敵が出なくなり、強い敵の割合が増える)
ENEMY_TYPES = [
    ("Slime", "s", 11, 6, 3, 0, 2, 4, 1, 5),
    ("Bat", "b", 13, 5, 4, 0, 3, 6, 1, 6),
    ("Goblin", "g", 9, 12, 5, 1, 5, 6, 2, 8),
    ("Orc", "O", 8, 20, 7, 2, 10, 7, 4, 10),
    ("Troll", "T", 3, 36, 9, 3, 16, 7, 6, 10),
    ("Wraith", "W", 6, 26, 11, 1, 20, 9, 8, 10),
]


# 2階進むごとに敵に足される能力値
FLOOR_HP_BONUS = 2
FLOOR_ATK_BONUS = 1.5


def spawn_enemy(x, y, floor):
    """フロアに応じた敵を1体作る。深い階ほど少し強くなる."""
    candidates = [t for t in ENEMY_TYPES if t[-2] <= floor <= t[-1]]
    name, char, color, hp, atk, defense, exp, sight, _, _ = random.choice(candidates)
    bonus = (floor - 1) // 2
    return Enemy(
        x, y, name, char, color,
        hp + bonus * FLOOR_HP_BONUS, atk + int(bonus * FLOOR_ATK_BONUS), defense, exp + bonus, sight,
    )


# 敵が倒されたときに落とす素材 (ボスは落とさない)
ENEMY_DROPS = {
    "Slime": "Slime Gel",
    "Bat": "Bat Wing",
    "Goblin": "Goblin Fang",
    "Orc": "Orc Tusk",
    "Troll": "Troll Blood",
    "Wraith": "Wraith Dust",
}
DROP_CHANCE = 0.1


# 最深階にいるボス: name, char, color, hp, atk, def, exp, sight
BOSS_TYPE = ("Dragon", "D", 14, 300, 28, 4, 0, 10)


def spawn_boss(x, y):
    return Enemy(x, y, *BOSS_TYPE, is_boss=True)


def attack(attacker, defender):
    """攻撃を1回行い、ログ用のメッセージのリストを返す.

    装備の特性 (Dodge, Sharp, Keen, Drain, Spikes) もここで効く。
    """
    by_player = isinstance(attacker, Player)
    dodge = defender.trait_level("Dodge")
    if dodge and random.random() < DODGE_CHANCE[dodge - 1]:
        return [f"You dodge the {attacker.name}'s attack."]
    defense = 0 if attacker.has_trait("Sharp") else defender.defense
    base = max(attacker.atk - defense, attacker.atk // MIN_DAMAGE_DIVISOR)
    damage = max(1, base + random.randint(-1, 1))
    keen = attacker.trait_level("Keen")
    critical = keen > 0 and random.random() < CRITICAL_CHANCE[keen - 1]
    if critical:
        damage *= 2
    defender.take_damage(damage)
    if by_player:
        hit = f"You hit the {defender.name} for {damage}."
    else:
        hit = f"The {attacker.name} hits you for {damage}."
    messages = [f"Critical! {hit}" if critical else hit]
    drain = attacker.trait_level("Drain")
    if drain:
        healed = attacker.heal(min(DRAIN_MAX[drain - 1], max(1, damage // DRAIN_DIVISOR[drain - 1])))
        if healed:
            messages.append(f"You drain {healed} HP.")
    spikes = defender.trait_level("Spikes")
    if spikes:
        spike = max(1, damage * SPIKES_PERCENT[spikes - 1] // 100)
        attacker.take_damage(spike)
        messages.append(f"Spikes hit the {attacker.name} for {spike}.")
    return messages
