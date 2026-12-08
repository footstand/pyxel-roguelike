"""ダンジョン生成と階段."""
import random
from collections import deque

WALL = 0
FLOOR = 1
STAIRS = 2


class Room:
    def __init__(self, x, y, w, h):
        self.x = x
        self.y = y
        self.w = w
        self.h = h

    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2

    def intersects(self, other, margin=1):
        """部屋同士が重なる (または margin 未満の距離で隣接する) なら True."""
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
    """部屋と通路でできた1フロア分のマップ."""

    def __init__(self, width, height, max_rooms=8, min_size=3, max_size=7, has_stairs=True):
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
        """2点を L 字の通路でつなぐ."""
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
        """開始部屋 (rooms[0]) の中心から歩いて最も遠い部屋を返す.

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
        """開始部屋から最も遠い部屋に階段を置く."""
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
        """(cx, cy) から radius マス以内で、壁にさえぎられずに見えるマスの集合を返す.

        見えたマスは explored にも加える。壁そのものは見えるが、その先は見えない。
        """
        visible = set()
        for y in range(cy - radius, cy + radius + 1):
            for x in range(cx - radius, cx + radius + 1):
                if not self.in_bounds(x, y):
                    continue
                if (x - cx) ** 2 + (y - cy) ** 2 > radius * radius + radius:
                    continue  # 円形の範囲の外
                if self._has_line_of_sight(cx, cy, x, y):
                    visible.add((x, y))
        self.explored |= visible
        return visible

    def _has_line_of_sight(self, x1, y1, x2, y2):
        """2点を結ぶ直線 (ブレゼンハム) の途中に壁がなければ True."""
        dx, dy = abs(x2 - x1), -abs(y2 - y1)
        sx = 1 if x1 < x2 else -1
        sy = 1 if y1 < y2 else -1
        err = dx + dy
        x, y = x1, y1
        while (x, y) != (x2, y2):
            if (x, y) != (x1, y1) and self.tiles[y][x] == WALL:
                return False
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy
        return True
