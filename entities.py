"""プレイヤー・敵・戦闘."""
import random

from items import Inventory

DIRECTIONS = [(0, -1), (0, 1), (-1, 0), (1, 0)]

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
        self.max_hp = hp
        self.hp = hp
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


class Player(Entity):
    def __init__(self, x=0, y=0):
        super().__init__(x, y, "You", "@", 10, hp=30, atk=5, defense=1)
        self.exp = 0
        self.level = 1
        self.next_exp = exp_for_level(2)  # 次のレベルに必要な経験値の合計
        self.inventory = Inventory()
        self.weapon = None
        self.armor = None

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
        return self.base_atk + (self.weapon.value if self.weapon else 0)

    @property
    def defense(self):
        return self.base_defense + (self.armor.value if self.armor else 0)


class Enemy(Entity):
    def __init__(self, x, y, name, char, color, hp, atk, defense, exp, sight, is_boss=False):
        super().__init__(x, y, name, char, color, hp, atk, defense)
        self.exp = exp  # 倒したときにもらえる経験値
        self.sight = sight  # この距離以内ならプレイヤーを追いかける
        self.is_boss = is_boss  # 倒すとゲームクリア

    def act(self, player, dungeon, enemies):
        """1ターン分行動する。ログに出すメッセージを返す (なければ None)."""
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
        return None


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


# name, char, color, hp, atk, def, exp, sight, 出現する最小フロア
ENEMY_TYPES = [
    ("Slime", "s", 11, 6, 3, 0, 2, 4, 1),
    ("Bat", "b", 13, 5, 4, 0, 3, 6, 1),
    ("Goblin", "g", 9, 12, 5, 1, 5, 6, 2),
    ("Orc", "O", 8, 20, 7, 2, 10, 7, 4),
]


def spawn_enemy(x, y, floor):
    """フロアに応じた敵を1体作る。深い階ほど少し強くなる."""
    candidates = [t for t in ENEMY_TYPES if t[-1] <= floor]
    name, char, color, hp, atk, defense, exp, sight, _ = random.choice(candidates)
    bonus = (floor - 1) // 2
    return Enemy(x, y, name, char, color, hp + bonus * 2, atk + bonus, defense, exp + bonus, sight)


# 最深階にいるボス: name, char, color, hp, atk, def, exp, sight
BOSS_TYPE = ("Dragon", "D", 14, 60, 11, 3, 0, 10)


def spawn_boss(x, y):
    return Enemy(x, y, *BOSS_TYPE, is_boss=True)


def attack(attacker, defender):
    """攻撃を1回行い、ログ用のメッセージを返す."""
    damage = max(1, attacker.atk - defender.defense + random.randint(-1, 1))
    defender.take_damage(damage)
    if isinstance(attacker, Player):
        return f"You hit the {defender.name} for {damage}."
    return f"The {attacker.name} hits you for {damage}."
