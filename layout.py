"""画面レイアウトと表示の設定値。"""
from rules import MAP_H, MAP_W

TILE = 12
SCREEN_W = MAP_W * TILE  # 384
SCREEN_H = 288
UI_Y = MAP_H * TILE  # 228px 分をマップ、残り 60px を UI に使う
LOG_LINES = 3  # 画面に出すログの行数
LINE_H = 14  # フォント 1行分の高さ

FONT_SIZE = 12
FONT_TOP = 1  # このフォントは描いた y の 1px 下から字が始まる

# UI の色 (pyxel のパレット番号)。マップのタイルの色は render.draw_map、記号の色は glyphs.py にある
BACKGROUND = 0  # 背景・ウィンドウの中 (黒)
TEXT = 7  # ふつうの文字・ウィンドウの枠 (白)
TEXT_DIM = 13  # 補足やキーの案内、古いログ (灰色)
TEXT_HIDDEN = 5  # 図鑑のまだ見つけていない行 (暗い青)
HIGHLIGHT = 10  # 見出し・選んでいるもの・EXP バー (黄)
GOOD = 11  # うまくいった・HP バー (緑)
WARNING = 9  # できなかった・失敗するかもしれない (オレンジ)
DANGER = 8  # HP が少ない・ゲームオーバー (赤)
TRAIT = 6  # 特性やアイテムの説明 (水色)
DIVIDER = 5  # ウィンドウの中の区切り線 (暗い青)
SELECTED_ROW = 1  # カーソルの行の背景 (紺)
BAR_EMPTY = 1  # HP バーと EXP バーの空いている部分 (紺)
