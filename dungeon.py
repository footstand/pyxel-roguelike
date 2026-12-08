"""ダンジョン生成と階段."""
import random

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

    def _place_stairs(self):
        """開始部屋 (rooms[0]) から最も遠い、最後の部屋に階段を置く."""
        x, y = self.rooms[-1].random_point()
        self.tiles[y][x] = STAIRS
        self.stairs = (x, y)

    # --- 参照 ---
    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def is_walkable(self, x, y):
        return self.in_bounds(x, y) and self.tiles[y][x] != WALL
