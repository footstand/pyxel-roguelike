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
        self.cancel_trait_choice()

    def close_inventory(self):
        self.inventory_open = False
        self.cursor = 0
        self.combine_first = None
        self.cancel_trait_choice()

    def start_trait_choice(self, first, second, traits):
        """合成で特性があふれたとき、捨てる特性を選ぶ画面を開く."""
        self.trait_choice = (first, second, traits)
        self.trait_cursor = 0

    def cancel_trait_choice(self):
        self.trait_choice = None  # (1つめ, 2つめ, 合わせた特性のリスト)
        self.trait_cursor = 0

    def move_cursor(self, step, count):
        """count 個のアイテムの中でカーソルを動かす (端まで行ったら反対側へ)."""
        self.cursor = (self.cursor + step) % count
