"""ダンジョン生成の不変条件を、乱数のシードを変えながら確かめる。"""
import random
from collections import deque

from hypothesis import given, strategies as st

from dungeon import Dungeon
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
    """開始部屋の中心から、すべての部屋の全マスに歩いて行ける。"""
    random.seed(seed)
    dungeon = Dungeon(MAP_W, MAP_H, has_stairs=has_stairs)

    reachable = reachable_from(dungeon, dungeon.rooms[0].center())

    for room in dungeon.rooms:
        for y in range(room.y, room.y + room.h):
            for x in range(room.x, room.x + room.w):
                assert (x, y) in reachable, f"部屋 {vars(room)} のマス {(x, y)} に行けない"
