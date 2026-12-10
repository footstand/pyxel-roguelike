"""プレイ記録: ゲームの出来事を、1行に1つの JSON (JSON Lines) でファイルに書く。

Game は出来事が起きるたびに recorder(entry) を呼ぶ。entry は dict で、
turn / floor / event / その出来事の項目 / その時点のプレイヤーの状態 (hp, max_hp, atk, def, lv) を持つ。
人のプレイでは、PlayLog がプレイ開始からの経過秒数 (elapsed) を足して書く。
"""
import json
import os
import time

LOG_DIR = "logs"


def write_line(file, entry):
    file.write(json.dumps(entry, ensure_ascii=False) + "\n")


class PlayLog:
    """人のプレイ用の recorder。"start" の出来事が来るたびに (R でやり直したときも) 新しいプレイとして記録する。

    ファイルは最初のターンが終わってから作る (やり直してすぐ終えたときに、空に近いファイルを残さない)。
    途中でゲームを終えても、そこまでの行が残るよう1行ごとに書き出す。
    """

    def __init__(self, directory=LOG_DIR):
        self.directory = directory
        self.file = None
        self.pending = []  # ファイルを作るまでためておく行
        self.started = None  # プレイを始めた時刻 (ファイル名にする)
        self.started_clock = None  # 経過秒数を測る基準 (time.monotonic の値)

    def __call__(self, entry):
        if entry["event"] == "start":
            self.close()
            self.started = time.localtime()
            self.started_clock = time.monotonic()
            entry = {**entry, "source": "human"}
        assert self.started_clock is not None, "the first entry must be a start event"
        elapsed = round(time.monotonic() - self.started_clock, 1)
        entry = {**entry, "elapsed": elapsed}
        file = self.file
        if file is None:
            self.pending.append(entry)
            if entry["turn"] == 0:  # まだ1ターンも終えていない
                return
            file = self.open()
            lines, self.pending = self.pending, []
        else:
            lines = [entry]
        for line in lines:
            write_line(file, line)
        file.flush()

    def close(self):
        if self.file:
            self.file.close()
        self.file = None
        self.pending = []

    def open(self):
        assert self.started is not None, "the first entry must be a start event"
        os.makedirs(self.directory, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", self.started)
        path = os.path.join(self.directory, f"{stamp}.jsonl")
        count = 1
        while os.path.exists(path):  # 同じ秒にやり直したときは上書きしない
            count += 1
            path = os.path.join(self.directory, f"{stamp}_{count}.jsonl")
        self.file = open(path, "w", encoding="utf-8")
        return self.file
