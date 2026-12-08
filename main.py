"""ゲームループ: pyxel を起動し、毎フレーム入力と描画を呼ぶ."""
import pyxel

import controls
import render
from config import SCREEN_H, SCREEN_W
from game import Game
from text import TextRenderer
from ui import UIState


def main():
    # ESC で即終了しないよう pyxel 標準の終了キーを無効にし、確認画面を出す
    pyxel.init(SCREEN_W, SCREEN_H, title="Pyxel Roguelike", quit_key=pyxel.KEY_NONE)
    writer = TextRenderer()
    game = Game()
    ui = UIState()
    pyxel.run(lambda: controls.update(game, ui), lambda: render.draw(game, ui, writer))


if __name__ == "__main__":
    main()
