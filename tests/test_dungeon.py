"""ダンジョン生成の不変条件を、乱数のシードを変えながら確かめる。"""
import random
from collections import deque

from hypothesis import given, strategies as st

from dungeon import FLOOR, Dungeon
from rules import MAP_H, MAP_W


def reachable_from(dungeon, start):
    """start から上下左右に歩いて行けるマスの集合を返す。"""
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if dungeon.is_walkable(nx, ny) and (nx, ny) not in seen:
                seen.add((nx, ny))
                queue.append((nx, ny))
    return seen


@given(seed=st.integers(0, 2**32 - 1), has_stairs=st.booleans())
def test_all_rooms_reachable_from_start(seed, has_stairs):
    """開始部屋の中心から、すべての部屋の全マスと階段に歩いて行ける。"""
    random.seed(seed)
    dungeon = Dungeon(MAP_W, MAP_H, has_stairs=has_stairs)

    reachable = reachable_from(dungeon, dungeon.rooms[0].center())

    for room in dungeon.rooms:
        for y in range(room.y, room.y + room.h):
            for x in range(room.x, room.x + room.w):
                assert (x, y) in reachable, f"部屋 {vars(room)} のマス {(x, y)} に行けない"

    if has_stairs:
        assert dungeon.stairs in reachable, f"階段 {dungeon.stairs} に行けない"


# --- 視界 (compute_fov) ---

def in_circle(dx, dy, radius):
    """compute_fov と同じ「円の中」の判定 (距離の2乗が radius² + radius 以下)。"""
    return dx * dx + dy * dy <= radius * radius + radius


def make_fov_case(seed, data):
    """乱数の種からダンジョンを作り、その中の歩けるマスを1つ選んで返す。"""
    random.seed(seed)
    dungeon = Dungeon(MAP_W, MAP_H)
    walkable = [
        (x, y) for y in range(MAP_H) for x in range(MAP_W) if dungeon.is_walkable(x, y)
    ]
    return dungeon, data.draw(st.sampled_from(walkable), label="origin")


fov_args = dict(seed=st.integers(0, 2**32 - 1), radius=st.integers(1, 8), data=st.data())


@given(**fov_args)
def test_fov_stays_inside_circle_and_map(seed, radius, data):
    """自分のマスは見え、見えるマスはすべてマップの中かつ半径の円の中にある。"""
    dungeon, (cx, cy) = make_fov_case(seed, data)
    visible = dungeon.compute_fov(cx, cy, radius)

    assert (cx, cy) in visible
    for x, y in visible:
        assert dungeon.in_bounds(x, y)
        assert in_circle(x - cx, y - cy, radius), f"{(x, y)} は半径 {radius} の外"
    assert visible <= dungeon.explored


@given(**fov_args)
def test_fov_sees_all_eight_neighbors(seed, radius, data):
    """隣の8マスは、壁でも床でも必ず見える。"""
    dungeon, (cx, cy) = make_fov_case(seed, data)
    visible = dungeon.compute_fov(cx, cy, radius)

    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dungeon.in_bounds(cx + dx, cy + dy):
                assert (cx + dx, cy + dy) in visible


@given(**fov_args)
def test_fov_grows_with_radius(seed, radius, data):
    """半径を1つ大きくしても、今まで見えていたマスは見えなくならない。"""
    dungeon, (cx, cy) = make_fov_case(seed, data)
    smaller = dungeon.compute_fov(cx, cy, radius)
    larger = dungeon.compute_fov(cx, cy, radius + 1)

    assert smaller <= larger, f"半径を上げると見えなくなるマス: {sorted(smaller - larger)}"


@given(
    cx=st.integers(0, MAP_W - 1),
    cy=st.integers(0, MAP_H - 1),
    radius=st.integers(1, 8),
)
def test_fov_on_open_map_is_full_circle(cx, cy, radius):
    """壁が1つもないマップでは、円の中のマスがすべて見える。"""
    random.seed(0)
    dungeon = Dungeon(MAP_W, MAP_H)
    dungeon.tiles = [[FLOOR] * MAP_W for _ in range(MAP_H)]

    visible = dungeon.compute_fov(cx, cy, radius)

    expected = {
        (x, y)
        for y in range(MAP_H)
        for x in range(MAP_W)
        if in_circle(x - cx, y - cy, radius)
    }
    assert visible == expected, f"見えないマス: {sorted(expected - visible)}"
