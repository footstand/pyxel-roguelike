"""ダンジョン生成の不変条件を、乱数のシードを変えながら確かめる。"""
import random
import signal
from collections import deque

import pytest
from hypothesis import assume, given, settings, strategies as st

from dungeon import FLOOR, WALL, Dungeon, in_fov_range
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

@given(radius=st.integers(1, 8), dx=st.integers(-10, 10), dy=st.integers(-10, 10))
def test_fov_range_reaches_radius_along_axes(radius, dx, dy):
    """円は真上下左右にちょうど radius マス届き、上下左右・斜めに対称な形をしている。"""
    for sx, sy in ((radius, 0), (-radius, 0), (0, radius), (0, -radius)):
        assert in_fov_range(sx, sy, radius)
    for sx, sy in ((radius + 1, 0), (-radius - 1, 0), (0, radius + 1), (0, -radius - 1)):
        assert not in_fov_range(sx, sy, radius)

    inside = in_fov_range(dx, dy, radius)
    for mx, my in ((-dx, dy), (dx, -dy), (dy, dx)):
        assert in_fov_range(mx, my, radius) == inside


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
        assert in_fov_range(x - cx, y - cy, radius), f"{(x, y)} は半径 {radius} の外"
    assert visible <= dungeon.explored


@given(**fov_args)
def test_fov_sees_all_eight_neighbors(seed, radius, data):
    """隣の8マスは、壁でも床でも必ず見える (半径が1以上のとき。半径0では自分のマスだけ)。"""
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
        if in_fov_range(x - cx, y - cy, radius)
    }
    assert visible == expected, f"見えないマス: {sorted(expected - visible)}"


# --- マップと部屋の大きさを変える ---

class GenerationTimeout(Exception):
    pass


def make_dungeon_within(seconds, *args, **kwargs):
    """Dungeon を作る。seconds 秒たっても終わらなければ GenerationTimeout を出す。

    部屋が2つ並ばない大きさでは生成が終わらないので、テスト全体が止まらないようにする。
    """
    def on_alarm(signum, frame):
        raise GenerationTimeout(f"{seconds} 秒たっても生成が終わらない: {args} {kwargs}")

    previous = signal.signal(signal.SIGALRM, on_alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return Dungeon(*args, **kwargs)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def fits_two_rooms(width, height, max_rooms, min_size, max_size):
    """部屋が2つ以上置ける大きさなら True (dungeon.check_sizes とは別に、テスト側で書いた条件)。

    部屋は外周の壁から1マス、ほかの部屋から1マス離して置く。そのため、部屋の数の上限は2以上、
    幅と高さは部屋の最大サイズ + 2 以上、どちらか一方は最小の部屋2つ分 (2 × min_size + 3) 以上が要る。
    """
    return (
        max_rooms >= 2
        and 1 <= min_size <= max_size
        and width >= max_size + 2
        and height >= max_size + 2
        and max(width, height) >= 2 * min_size + 3
    )


@st.composite
def map_and_room_sizes(draw):
    """部屋が必ず2つ置ける、マップの大きさと部屋の数・大きさの組を返す。"""
    max_rooms = draw(st.integers(2, 10))
    min_size = draw(st.integers(1, 6))
    max_size = draw(st.integers(min_size, 9))
    width = draw(st.integers(max_size + 2, 60))
    height = draw(st.integers(max_size + 2, 40))
    assume(fits_two_rooms(width, height, max_rooms, min_size, max_size))
    return width, height, max_rooms, min_size, max_size


@settings(deadline=None)
@given(sizes=map_and_room_sizes(), seed=st.integers(0, 2**32 - 1), has_stairs=st.booleans())
def test_any_valid_size_builds_a_connected_walled_map(sizes, seed, has_stairs):
    """大きさが足りていれば、生成は終わり、外周はすべて壁で、全部屋と階段に歩いて行ける。"""
    width, height, max_rooms, min_size, max_size = sizes
    random.seed(seed)
    dungeon = make_dungeon_within(
        2, width, height, max_rooms=max_rooms, min_size=min_size, max_size=max_size,
        has_stairs=has_stairs,
    )

    assert len(dungeon.tiles) == height and all(len(row) == width for row in dungeon.tiles)
    for x in range(width):
        assert dungeon.tiles[0][x] == WALL and dungeon.tiles[height - 1][x] == WALL
    for y in range(height):
        assert dungeon.tiles[y][0] == WALL and dungeon.tiles[y][width - 1] == WALL

    reachable = reachable_from(dungeon, dungeon.rooms[0].center())
    for room in dungeon.rooms:
        assert min_size <= room.w <= max_size and min_size <= room.h <= max_size
        assert room.center() in reachable
    if has_stairs:
        assert dungeon.stairs in reachable


@given(
    width=st.integers(1, 20),
    height=st.integers(1, 20),
    max_rooms=st.integers(0, 4),
    min_size=st.integers(0, 9),
    max_size=st.integers(0, 9),
    seed=st.integers(0, 2**32 - 1),
)
def test_too_small_size_stops_with_a_clear_error(width, height, max_rooms, min_size, max_size, seed):
    """部屋が2つ置けない大きさでは、生成を始める前に、理由を書いた ValueError で止まる。"""
    assume(not fits_two_rooms(width, height, max_rooms, min_size, max_size))
    random.seed(seed)

    with pytest.raises(ValueError, match="max_rooms|min_size|max_size"):
        make_dungeon_within(
            2, width, height, max_rooms=max_rooms, min_size=min_size, max_size=max_size
        )
