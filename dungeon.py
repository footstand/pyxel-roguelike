"""ダンジョン生成と階段。"""
import random
from collections import deque

WALL = 0
FLOOR = 1
STAIRS = 2

# 視界の 8 つの扇形。扇形内の座標 (dx, dy) をマップの向きに変える係数 (xx, xy, yx, yy)
OCTANTS = [
    (1, 0, 0, 1), (0, 1, 1, 0), (0, -1, 1, 0), (-1, 0, 0, 1),
    (-1, 0, 0, -1), (0, -1, -1, 0), (0, 1, -1, 0), (1, 0, 0, -1),
]


def in_fov_range(dx, dy, radius):
    """視点から (dx, dy) だけ離れたマスが、半径 radius の視界の円の中なら True。

    距離の2乗が radius² + radius 以下のマスを円の中とする (半径 radius + 0.5 の円とほぼ同じ)。
    """
    return dx * dx + dy * dy <= radius * radius + radius


def check_sizes(width, height, max_rooms, min_size, max_size):
    """部屋が2つ以上置ける大きさでなければ、理由を書いた ValueError を出す。

    部屋は外周の壁から1マス、ほかの部屋から1マス離して置くので、次の3つが要る。
    これを満たさないと、乱数の範囲が空になって落ちるか、部屋が2つできずに生成が終わらない。
    - 部屋の数の上限が2以上 (開始部屋と階段の部屋を分けるため)
    - 幅と高さが、部屋の最大サイズ + 2 以上
    - 幅か高さのどちらかが、最小の部屋2つと壁3マス分 (2 × min_size + 3) 以上
    """
    if max_rooms < 2:
        raise ValueError(f"max_rooms must be 2 or more to separate the start and goal rooms, got {max_rooms}")
    if not 1 <= min_size <= max_size:
        raise ValueError(f"room sizes must satisfy 1 <= min_size <= max_size, got min_size={min_size}, max_size={max_size}")
    if width < max_size + 2 or height < max_size + 2:
        raise ValueError(
            f"map {width}x{height} is too small for rooms up to {max_size} tiles: "
            f"width and height must be at least max_size + 2 = {max_size + 2}"
        )
    if max(width, height) < 2 * min_size + 3:
        raise ValueError(
            f"map {width}x{height} cannot fit two rooms of {min_size} tiles: "
            f"width or height must be at least 2 * min_size + 3 = {2 * min_size + 3}"
        )


class Room:
    def __init__(self, x, y, w, h):
        self.x = x
        self.y = y
        self.w = w
        self.h = h

    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2

    def intersects(self, other, margin=1):
        """部屋同士が重なる (または margin 未満の距離で隣接する) なら True。"""
        return (
            self.x - margin < other.x + other.w
            and other.x - margin < self.x + self.w
            and self.y - margin < other.y + other.h
            and other.y - margin < self.y + self.h
        )

    def random_point(self):
        return (
            random.randint(self.x, self.x + self.w - 1),
            random.randint(self.y, self.y + self.h - 1),
        )


class Dungeon:
    """部屋と通路でできた1フロア分のマップ。"""

    def __init__(self, width, height, max_rooms=8, min_size=3, max_size=7, has_stairs=True):
        check_sizes(width, height, max_rooms, min_size, max_size)
        self.width = width
        self.height = height
        # 部屋が2つ以上できるまで作り直す (開始部屋と階段部屋を分けるため)
        while True:
            self._generate(max_rooms, min_size, max_size)
            if len(self.rooms) >= 2:
                break
        self.goal_room = self._farthest_room()  # 階段かボスを置く部屋
        self.explored = set()  # 一度でも見たマス (地形を記憶として表示する)
        self.stairs = None
        if has_stairs:  # 最深階には階段を置かない
            self._place_stairs()

    # --- 生成 ---
    def _generate(self, max_rooms, min_size, max_size):
        self.tiles = [[WALL] * self.width for _ in range(self.height)]
        self.rooms = []
        for _ in range(max_rooms * 10):
            if len(self.rooms) >= max_rooms:
                break
            w = random.randint(min_size, max_size)
            h = random.randint(min_size, max_size)
            x = random.randint(1, self.width - w - 1)
            y = random.randint(1, self.height - h - 1)
            room = Room(x, y, w, h)
            if any(room.intersects(r) for r in self.rooms):
                continue
            self._carve_room(room)
            if self.rooms:
                self._carve_corridor(self.rooms[-1].center(), room.center())
            self.rooms.append(room)

    def _carve_room(self, room):
        for y in range(room.y, room.y + room.h):
            for x in range(room.x, room.x + room.w):
                self.tiles[y][x] = FLOOR

    def _carve_corridor(self, a, b):
        """2点を L 字の通路でつなぐ。"""
        (x1, y1), (x2, y2) = a, b
        if random.random() < 0.5:
            self._h_tunnel(x1, x2, y1)
            self._v_tunnel(y1, y2, x2)
        else:
            self._v_tunnel(y1, y2, x1)
            self._h_tunnel(x1, x2, y2)

    def _h_tunnel(self, x1, x2, y):
        for x in range(min(x1, x2), max(x1, x2) + 1):
            self.tiles[y][x] = FLOOR

    def _v_tunnel(self, y1, y2, x):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            self.tiles[y][x] = FLOOR

    def _farthest_room(self):
        """開始部屋 (rooms[0]) の中心から歩いて最も遠い部屋を返す。

        通路が交わって近道ができることがあるので、直線距離ではなく歩数で比べる。
        """
        start = self.rooms[0].center()
        steps = {start: 0}
        queue = deque([start])
        while queue:
            x, y = queue.popleft()
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if self.is_walkable(nx, ny) and (nx, ny) not in steps:
                    steps[(nx, ny)] = steps[(x, y)] + 1
                    queue.append((nx, ny))
        return max(self.rooms[1:], key=lambda room: steps[room.center()])

    def _place_stairs(self):
        """開始部屋から最も遠い部屋に階段を置く。"""
        x, y = self.goal_room.random_point()
        self.tiles[y][x] = STAIRS
        self.stairs = (x, y)

    # --- 参照 ---
    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def is_walkable(self, x, y):
        return self.in_bounds(x, y) and self.tiles[y][x] != WALL

    # --- 視界 ---
    def compute_fov(self, cx, cy, radius):
        """(cx, cy) から radius マス以内で、壁にさえぎられずに見えるマスの集合を返す。

        見えたマスは explored にも加える。壁そのものは見えるが、その先は見えない。
        視界を 8 つの扇形に分け、扇形ごとにシャドウキャスティングで調べる。
        """
        visible = {(cx, cy)}
        for xx, xy, yx, yy in OCTANTS:
            self._cast_light(visible, cx, cy, radius, 1, 1.0, 0.0, xx, xy, yx, yy)
        self.explored |= visible
        return visible

    def _cast_light(self, visible, cx, cy, radius, row, start, end, xx, xy, yx, yy):
        """1 つの扇形について、row 列目から外側へ向かって見えるマスを visible に加える。

        start と end は、まだ光が届いている角度の範囲 (傾き) を表す。
        壁があればその影になる角度を範囲から外し、壁が途切れた所から先は再帰で調べる。
        (xx, xy, yx, yy) は、扇形内の座標をマップの座標に変える向きである。
        """
        if start < end:
            return
        for j in range(row, radius + 1):
            dx, dy = -j - 1, -j
            blocked = False
            new_start = start
            while dx <= 0:
                dx += 1
                x = cx + dx * xx + dy * xy
                y = cy + dx * yx + dy * yy
                left_slope = (dx - 0.5) / (dy + 0.5)
                right_slope = (dx + 0.5) / (dy - 0.5)
                if start < right_slope:
                    continue
                if end > left_slope:
                    break
                in_map = self.in_bounds(x, y)
                if in_map and in_fov_range(dx, dy, radius):
                    visible.add((x, y))
                wall = not in_map or self.tiles[y][x] == WALL
                if blocked:
                    if wall:
                        new_start = right_slope
                        continue
                    blocked = False
                    start = new_start
                elif wall and j < radius:
                    blocked = True
                    self._cast_light(visible, cx, cy, radius, j + 1, start, left_slope, xx, xy, yx, yy)
                    new_start = right_slope
            if blocked:
                break
