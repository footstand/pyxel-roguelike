"""画面レイアウトと表示の設定値。"""
from rules import MAP_H, MAP_W, MESSAGE_HISTORY

TILE = 12
SCREEN_W = MAP_W * TILE  # 384
SCREEN_H = 288
UI_Y = MAP_H * TILE  # 228px 分をマップ、残り 60px を UI に使う
LOG_LINES = MESSAGE_HISTORY  # 画面に出すログの行数 (覚えているメッセージより多くは出せない)
LINE_H = 14  # フォント 1行分の高さ

FONT_SIZE = 12
FONT_TOP = 1  # このフォントは描いた y の 1px 下から字が始まる
