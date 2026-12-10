"""画面レイアウトとゲーム全体の設定値。"""
SCREEN_W = 384
SCREEN_H = 288
TILE = 12
MAP_W = SCREEN_W // TILE  # 32
MAP_H = 19  # 228px 分をマップ、残り 60px を UI に使う
UI_Y = MAP_H * TILE
LOG_LINES = 3
LINE_H = 14  # フォント 1行分の高さ

FONT_SIZE = 12
FONT_TOP = 1  # このフォントは描いた y の 1px 下から字が始まる

ITEMS_PER_FLOOR = (2, 4)  # 1フロアに置くアイテム数の範囲
LAST_FLOOR = 10  # ボスがいる最深階
FOV_RADIUS = 3  # プレイヤーの視界の半径 (マス)
