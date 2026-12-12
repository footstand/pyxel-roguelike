"""ゲームループ: pyxel を起動し、毎フレーム入力と描画を呼ぶ。"""
import os

import pyxel

import controls
import playlog
import render
from layout import SCREEN_H, SCREEN_W
from game import Game
from text import TextRenderer
from ui import UIState


def main():
    # ESC で即終了しないよう pyxel 標準の終了キーを無効にし、確認画面を出す
    pyxel.init(SCREEN_W, SCREEN_H, title="Pyxel Roguelike", quit_key=pyxel.KEY_NONE)
    writer = TextRenderer()
    # このフォルダの logs/ に、1プレイ1ファイルでプレイ記録を書く
    game = Game(recorder=playlog.PlayLog(os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")))
    controls.show_key_hints(game)
    ui = UIState()
    pyxel.run(lambda: controls.update(game, ui), lambda: render.draw(game, ui, writer))


if __name__ == "__main__":
    main()
