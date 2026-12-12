"""画面の状態: どの画面を開いているか、インベントリで何を選んでいるか。

ゲームのルールには関わらない。controls.py が書き換え、render.py が読む。
"""


class UIState:
    def __init__(self):
        self.help_open = False
        self.book_open = False  # レシピ図鑑
        self.confirm_quit = False
        self.close_inventory()

    def open_inventory(self):
        self.inventory_open = True
        self.cursor = 0
        self.combine_first = None  # 合成の1つめに選んだアイテム
        self.notice = None  # 下の欄に出すメッセージ: (行のリスト, うまくいったか)。次にキーを押すと消える
        self.cancel_trait_choice()

    def close_inventory(self):
        self.inventory_open = False
        self.cursor = 0
        self.combine_first = None
        self.notice = None
        self.cancel_trait_choice()

    def show_notice(self, messages, went_well):
        """ログがインベントリに隠れるので、合成の結果や失敗の理由を下の欄に出す (色は render.py が決める)。"""
        self.notice = (list(messages), went_well)

    def start_trait_choice(self, first, second, traits):
        """合成で特性があふれたとき、捨てる特性を選ぶ画面を開く。"""
        self.trait_choice = (first, second, traits)
        self.trait_cursor = 0

    def cancel_trait_choice(self):
        self.trait_choice = None  # (1つめ, 2つめ, 合わせた特性のリスト)
        self.trait_cursor = 0

    def move_cursor(self, step, count):
        """count 個のアイテムの中でカーソルを動かす (端まで行ったら反対側へ)。"""
        self.cursor = (self.cursor + step) % count
