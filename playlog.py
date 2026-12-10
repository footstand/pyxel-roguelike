"""プレイ記録: ゲームの出来事を、1行に1つの JSON (JSON Lines) でファイルに書く.

Game は出来事が起きるたびに recorder(entry) を呼ぶ。entry は dict で、
turn / floor / event / その出来事の項目 / その時点のプレイヤーの状態 (hp, max_hp, atk, def, lv) を持つ。
"""
import json
import os
import time

LOG_DIR = "logs"


def write_line(file, entry):
    file.write(json.dumps(entry, ensure_ascii=False) + "\n")


class PlayLog:
    """人のプレイ用の recorder。"start" の出来事が来るたびに (R でやり直したときも) 新しいファイルを開く.

    途中でゲームを終えても、そこまでの行が残るよう1行ごとに書き出す。
    """

    def __init__(self, directory=LOG_DIR):
        self.directory = directory
        self.file = None

    def __call__(self, entry):
        if entry["event"] == "start":
            self.open()
            entry = {**entry, "source": "human"}
        if self.file is None:
            return
        write_line(self.file, entry)
        self.file.flush()

    def open(self):
        if self.file:
            self.file.close()
        os.makedirs(self.directory, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = os.path.join(self.directory, f"{stamp}.jsonl")
        count = 1
        while os.path.exists(path):  # 同じ秒にやり直したときは上書きしない
            count += 1
            path = os.path.join(self.directory, f"{stamp}_{count}.jsonl")
        self.file = open(path, "w", encoding="utf-8")
