"""フォントの読み込みと文字の描画。"""
import os

import pyxel

from config import FONT_SIZE, FONT_TOP, SCREEN_W, TILE

# マップの記号も UI の文字も、pyxel に同梱されている 12px のピクセルフォントで描く
# (見つからなければ pyxel 標準の 4x6 フォントにする)
FONT_PATH = os.path.join(
    os.path.dirname(pyxel.__file__), "examples", "assets", "PixelMplus12-Regular.ttf"
)


class TextRenderer:
    def __init__(self):
        # pyxel.init() の後に作ること
        self.font = pyxel.Font(FONT_PATH, FONT_SIZE) if os.path.exists(FONT_PATH) else None  # None なら pyxel 標準フォント

    def width(self, text):
        return self.font.text_width(text) if self.font else len(text) * 4

    def draw(self, x, y, text, color):
        """フォントで描き、描いた文字列の右端の x を返す。"""
        pyxel.text(x, y, text, color, self.font)
        return x + self.width(text)

    def center(self, y, text, color):
        self.draw((SCREEN_W - self.width(text)) // 2, y, text, color)

    def glyph(self, tx, ty, char, color, clear=False):
        """マップのマス (tx, ty) の中央に1文字描く。clear なら先にマスを黒く塗る。"""
        px, py = tx * TILE, ty * TILE
        if clear:
            pyxel.rect(px, py, TILE, TILE, 0)
        glyph_h = FONT_SIZE if self.font else 6
        top = FONT_TOP if self.font else 0
        pyxel.text(
            px + (TILE - self.width(char)) // 2,
            py + (TILE - glyph_h) // 2 - top,
            char,
            color,
            self.font,
        )

    def wrap(self, text, max_w):
        """幅 max_w に収まるよう、単語の区切りで折り返した行のリストを返す。"""
        lines = []
        line = ""
        for word in text.split(" "):
            candidate = f"{line} {word}" if line else word
            if line and self.width(candidate) > max_w:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
        return lines
