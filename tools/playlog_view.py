"""プレイ記録 (JSON Lines) を読み、プレイの経過を画面でたどるビューア。

使い方 (リポジトリのルートで):
    uv run tools/playlog_view.py                                # logs/ の一番新しい記録
    uv run tools/playlog_view.py logs/20261211-034704.jsonl
    uv run tools/playlog_view.py logs/bot.jsonl --run 3         # 1つのファイルに複数のプレイがあるときは番号で選ぶ

記録にはマップや位置が無いので、出来事・プレイヤーの状態・装備・HP の推移を表示する。
再生すると、人のプレイは実際に遊んだ時間 (elapsed) に合わせて、経過秒数が無い記録はターンに合わせて進む。

操作:
    SPACE: 再生・一時停止      LEFT / RIGHT: 出来事を1つ戻す・進める
    UP / DOWN: 前の階・次の階  HOME / END: 最初・最後
    - / +: 再生の速さ          グラフをクリック (ドラッグ): そのターンへ移る
    Q / ESC: 終了
"""
import argparse
import glob
import os
import sys

import pyxel

# tools/ から動かしても、リポジトリのルートにあるゲームのモジュールを読めるようにする
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from layout import LINE_H, SCREEN_H, SCREEN_W
from playlog_summary import load_runs, play_time, summarize
from text import TextRenderer

SPEEDS = (1, 2, 4, 8, 16, 32, 64)  # 1秒間に進める経過秒数 (またはターン数)
DEFAULT_SPEED = 3  # SPEEDS の何番目から始めるか
FPS = 30

# 画面のレイアウト
HEADER_Y = 2
STATUS_Y = HEADER_Y + LINE_H
GEAR_Y = STATUS_Y + LINE_H
CHART_X, CHART_Y = 26, GEAR_Y + LINE_H + 6
CHART_W, CHART_H = SCREEN_W - CHART_X - 6, 84
LIST_Y = CHART_Y + CHART_H + 6
LIST_LINES = 9  # 出来事の一覧に並べる行数
LIST_ABOVE = 4  # 今の出来事より前に並べる行数
FOOTER_Y = SCREEN_H - LINE_H

GEAR_KINDS = ("weapon", "armor")


def gear_timeline(events):
    """出来事ごとに、その時点の装備 {"weapon": ..., "armor": ...} を返す。

    装備は floor / combine / death / victory / quit の行にしか書かれないので、その間に
    use で装備を付け替えたときは名前だけ分かる (特性は None にして、分からないことを表す)。
    """
    gear = {kind: None for kind in GEAR_KINDS}
    timeline = []
    for e in events:
        if all(kind in e for kind in GEAR_KINDS):
            gear = {kind: e[kind] for kind in GEAR_KINDS}
        elif e["event"] == "use" and e.get("kind") in GEAR_KINDS:
            kind = e["kind"]
            current = gear[kind]
            # 装備中のものを使うと外れる
            gear = {**gear, kind: None if current and current["name"] == e["item"] else {"name": e["item"], "traits": None}}
        timeline.append(gear)
    return timeline


def gear_text(item):
    if item is None:
        return "-"
    if item["traits"] is None:
        return f"{item['name']} [?]"
    return f"{item['name']} [{' '.join(item['traits'])}]" if item["traits"] else item["name"]


def describe(e):
    """出来事を1行の文と色にする。"""
    kind = e["event"]
    if kind == "start":
        return "Start", 7
    if kind == "floor":
        return f"Arrive at floor {e['floor']} ({e['enemies']} enemies)", 10
    if kind == "attack":
        return f"You hit the {e['enemy']} for {e['damage']}", 7
    if kind == "hit_by":
        if e["damage"] == 0:
            return f"You dodge the {e['enemy']}", 6
        return f"The {e['enemy']} hits you for {e['damage']}", 8
    if kind == "defeat":
        gain = f" +{e['exp']} EXP" if e["exp"] else ""
        return f"Defeat the {e['enemy']}{gain}", 9
    if kind == "level_up":
        return f"Level up to {e['lv']}", 11
    if kind == "pick_up":
        return f"Pick up the {e['item']}", 12
    if kind == "use":
        return f"Use the {e['item']}", 12
    if kind == "drop":
        return f"Drop the {e['item']}", 13
    if kind == "combine":
        return f"{e['first']} + {e['second']}: {e['message']}", 14 if e["went_well"] else 13
    if kind == "death":
        return f"Killed by the {e['killed_by']}", 8
    if kind == "victory":
        return "Victory!", 10
    if kind == "quit":
        return "Quit the game", 5
    return kind, 7


class Viewer:
    def __init__(self, name, run):
        self.name = name
        self.events = run
        self.summary = summarize(run)
        self.gear = gear_timeline(run)
        # 人のプレイは経過秒数で、経過秒数が無い記録はターンで再生する
        self.timed = all("elapsed" in e for e in run)
        self.last_turn = max(1, run[-1]["turn"])
        self.top_hp = max(e["max_hp"] for e in run)
        self.index = 0
        self.playing = False
        self.speed = DEFAULT_SPEED
        self.clock = 0.0
        self.writer = TextRenderer()

    def time_of(self, e):
        return e["elapsed"] if self.timed else e["turn"]

    def seek(self, index):
        self.index = max(0, min(index, len(self.events) - 1))
        self.clock = self.time_of(self.events[self.index])

    def seek_turn(self, turn):
        """そのターンまでに起きた最後の出来事へ移る。"""
        index = 0
        for i, e in enumerate(self.events):
            if e["turn"] <= turn:
                index = i
        self.seek(index)

    def floor_starts(self):
        return [i for i, e in enumerate(self.events) if e["event"] in ("start", "floor")]

    # --- 入力 ---
    def update(self):
        if pyxel.btnp(pyxel.KEY_Q) or pyxel.btnp(pyxel.KEY_ESCAPE):
            pyxel.quit()
        if pyxel.btnp(pyxel.KEY_SPACE):
            if self.index == len(self.events) - 1:  # 最後まで見たら最初から
                self.seek(0)
            self.playing = not self.playing
        if pyxel.btnp(pyxel.KEY_RIGHT, hold=10, repeat=2):
            self.seek(self.index + 1)
        if pyxel.btnp(pyxel.KEY_LEFT, hold=10, repeat=2):
            self.seek(self.index - 1)
        if pyxel.btnp(pyxel.KEY_DOWN):
            self.seek(next((i for i in self.floor_starts() if i > self.index), len(self.events) - 1))
        if pyxel.btnp(pyxel.KEY_UP):
            # 階の途中なら、その階の始めへ戻る
            self.seek(max((i for i in self.floor_starts() if i < self.index), default=0))
        if pyxel.btnp(pyxel.KEY_HOME):
            self.seek(0)
        if pyxel.btnp(pyxel.KEY_END):
            self.seek(len(self.events) - 1)
        if pyxel.btnp(pyxel.KEY_MINUS):
            self.speed = max(0, self.speed - 1)
        if pyxel.btnp(pyxel.KEY_EQUALS) or pyxel.btnp(pyxel.KEY_PLUS) or pyxel.btnp(pyxel.KEY_KP_PLUS):
            self.speed = min(len(SPEEDS) - 1, self.speed + 1)
        if pyxel.btn(pyxel.MOUSE_BUTTON_LEFT) and self.in_chart(pyxel.mouse_x, pyxel.mouse_y):
            self.seek_turn(round((pyxel.mouse_x - CHART_X) / CHART_W * self.last_turn))
        if self.playing:
            self.advance()

    def advance(self):
        self.clock += SPEEDS[self.speed] / FPS
        while self.index + 1 < len(self.events) and self.time_of(self.events[self.index + 1]) <= self.clock:
            self.index += 1
        if self.index == len(self.events) - 1:
            self.playing = False

    @staticmethod
    def in_chart(x, y):
        return CHART_X <= x <= CHART_X + CHART_W and CHART_Y <= y <= CHART_Y + CHART_H

    # --- 描画 ---
    def draw(self):
        pyxel.cls(0)
        e = self.events[self.index]
        self.draw_header()
        self.draw_status(e)
        self.draw_gear(self.gear[self.index])
        self.draw_chart()
        self.draw_list()
        self.writer.draw(4, FOOTER_Y, "SPACE:PLAY  LEFT/RIGHT:STEP  UP/DOWN:FLOOR  -/+:SPEED  Q:QUIT", 5)

    def fit(self, text, max_w):
        """幅 max_w に収まらなければ、後ろを切って ".." を付ける。"""
        if self.writer.width(text) <= max_w:
            return text
        while text and self.writer.width(text + "..") > max_w:
            text = text[:-1]
        return text + ".."

    def draw_header(self):
        s = self.summary
        time = f"  {play_time(s['seconds'])}" if s["seconds"] is not None else ""
        color = 10 if s["result"] == "clear" else 8 if s["result"].startswith("died") else 7
        right = f"PLAY x{SPEEDS[self.speed]}" if self.playing else f"PAUSE x{SPEEDS[self.speed]}"
        right_x = SCREEN_W - 4 - self.writer.width(right)
        x = self.writer.draw(4, HEADER_Y, self.name + "  ", 7)
        self.writer.draw(x, HEADER_Y, self.fit(f"{s['result']}  {s['turns']} turns{time}", right_x - x - 6), color)
        self.writer.draw(right_x, HEADER_Y, right, 11 if self.playing else 13)

    def draw_status(self, e):
        w = self.writer
        time = f"  {play_time(e['elapsed'])}" if "elapsed" in e else ""
        x = w.draw(4, STATUS_Y, f"Turn {e['turn']}  Floor {e['floor']}{time}   LV {e['lv']}  ", 7)
        ratio = e["hp"] / e["max_hp"]
        hp_color = 8 if ratio <= 0.25 else 9 if ratio <= 0.5 else 11
        x = w.draw(x, STATUS_Y, f"HP {e['hp']}/{e['max_hp']}", hp_color)
        w.draw(x, STATUS_Y, f"  ATK {e['atk']}  DEF {e['def']}", 7)

    def draw_gear(self, gear):
        half = SCREEN_W // 2
        for i, (label, kind) in enumerate((("W:", "weapon"), ("A:", "armor"))):
            x = self.writer.draw(4 + i * half, GEAR_Y, label + " ", 6)
            self.writer.draw(x, GEAR_Y, self.fit(gear_text(gear[kind]), half - (x - i * half) - 6), 7)

    def chart_x(self, turn):
        return CHART_X + turn / self.last_turn * CHART_W

    def chart_y(self, hp):
        return CHART_Y + CHART_H - hp / self.top_hp * CHART_H

    def draw_chart(self):
        """HP (緑) と最大 HP (灰) の推移。縦線は階の変わり目、白い縦線が今のターン。"""
        w = self.writer
        pyxel.rectb(CHART_X, CHART_Y, CHART_W + 1, CHART_H + 1, 1)
        w.draw(CHART_X - 2 - w.width(str(self.top_hp)), CHART_Y, str(self.top_hp), 5)
        w.draw(CHART_X - 2 - w.width("0"), CHART_Y + CHART_H - 11, "0", 5)
        starts = [e for e in self.events if e["event"] == "floor"]
        for i, e in enumerate(starts):
            x = self.chart_x(e["turn"])
            if i:
                pyxel.line(x, CHART_Y + 1, x, CHART_Y + CHART_H - 1, 1)
            end = self.chart_x(starts[i + 1]["turn"]) if i + 1 < len(starts) else CHART_X + CHART_W
            label = str(e["floor"])
            if end - x >= w.width(label) + 4:  # 狭い階には番号を書かない
                w.draw(x + 2, CHART_Y + 1, label, 5)
        for a, b in zip(self.events, self.events[1:]):
            x1, x2 = self.chart_x(a["turn"]), self.chart_x(b["turn"])
            pyxel.line(x1, self.chart_y(a["max_hp"]), x2, self.chart_y(b["max_hp"]), 13)
            pyxel.line(x1, self.chart_y(a["hp"]), x2, self.chart_y(b["hp"]), 11)
        e = self.events[self.index]
        x = self.chart_x(e["turn"])
        pyxel.line(x, CHART_Y, x, CHART_Y + CHART_H, 7)
        pyxel.circ(x, self.chart_y(e["hp"]), 2, 10)

    def draw_list(self):
        first = max(0, min(self.index - LIST_ABOVE, len(self.events) - LIST_LINES))
        for row, i in enumerate(range(first, min(first + LIST_LINES, len(self.events)))):
            e = self.events[i]
            y = LIST_Y + row * LINE_H
            current = i == self.index
            if current:
                pyxel.rect(0, y - 1, SCREEN_W, LINE_H, 1)
            text, color = describe(e)
            x = self.writer.draw(4, y, f"T{e['turn']:>5}", 7 if current else 5)
            self.writer.draw(x + 8, y, self.fit(text, SCREEN_W - x - 12), color)


def latest_log():
    paths = sorted(glob.glob(os.path.join(ROOT, "logs", "*.jsonl")), key=os.path.getmtime)
    return paths[-1] if paths else None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", nargs="?", help="プレイ記録のファイル (省略すると logs/ の一番新しいもの)")
    parser.add_argument("--run", type=int, default=1, help="ファイルに複数のプレイがあるとき、何番目を見るか (1から)")
    args = parser.parse_args()
    path = args.path or latest_log()
    if path is None:
        sys.exit("no play records in logs/")
    runs = load_runs([path])
    if not runs:
        sys.exit(f"no records in {path}")
    if not 1 <= args.run <= len(runs):
        sys.exit(f"{path} has {len(runs)} runs (--run 1 to {len(runs)})")
    name = os.path.splitext(os.path.basename(path))[0]
    if len(runs) > 1:
        name += f" #{args.run}/{len(runs)}"
    pyxel.init(SCREEN_W, SCREEN_H, title="Play Log Viewer", fps=FPS, quit_key=pyxel.KEY_NONE)
    pyxel.mouse(True)
    viewer = Viewer(name, runs[args.run - 1])
    pyxel.run(viewer.update, viewer.draw)


if __name__ == "__main__":
    main()
