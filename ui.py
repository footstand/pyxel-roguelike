"""画面の状態: どの画面を開いているか、インベントリで何を選んでいるか.

ゲームのルールには関わらない。controls.py が書き換え、render.py が読む。
"""


class UIState:
    def __init__(self):
        self.help_open = False
        self.confirm_quit = False
        self.close_inventory()

    def open_inventory(self):
        self.inventory_open = True
        self.cursor = 0
        self.combine_first = None  # 合成の1つめに選んだアイテム

    def close_inventory(self):
        self.inventory_open = False
        self.cursor = 0
        self.combine_first = None

    def move_cursor(self, step, count):
        """count 個のアイテムの中でカーソルを動かす (端まで行ったら反対側へ)."""
        self.cursor = (self.cursor + step) % count
