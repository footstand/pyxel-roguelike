# AGENTS.md — 開発ルール

## エンジン・画面
- Python のゲームエンジン pyxel (3.x系) を使用し、解像度は 384x288 とする（マップは 1マス 12px）。

## ファイル構成（役割ごとに分割）
- `main.py`: ゲームループ（起動し、毎フレーム入力と描画を呼ぶ）
- `config.py`: 画面レイアウトと設定値
- `game.py`: ダンジョンの世界の状態・プレイヤーの行動・ターン進行（画面の状態・入力・描画は持たない）
- `ui.py`: 画面の状態（開いている画面、インベントリのカーソル、合成の選択）
- `controls.py`: キー入力と操作一覧
- `render.py`: 画面の描画
- `text.py`: フォントと文字描画
- `dungeon.py`: ダンジョン生成と階段
- `entities.py`: プレイヤー・敵・戦闘
- `items.py`: アイテム・インベントリ
- `crafting.py`: 合成
- `playlog.py`: プレイ記録（JSON Lines）をファイルに書く
- `tools/bot.py`: 自動で遊んで難易度を測るボット（ゲーム本体からは使わない）
- `tools/playlog_summary.py`: プレイ記録を集計して表示する（ゲーム本体からは使わない）
- `tools/playlog_view.py`: プレイ記録を読み、プレイの経過を画面でたどる（ゲーム本体からは使わない）

## 描画・実行
- 外部画像ファイルは使わず、`pyxel.rect` や `pyxel.text` で描画する。
- `uv run main.py` ですぐ動くようにする。

## UI
- UIの文字とマップ上の記号は、pyxel 同梱のピクセルフォント PixelMplus12（`pyxel/examples/assets/PixelMplus12-Regular.ttf`、12px）で描く。
- UIのテキストは英語のみとする（PixelMplus12 が見つからない環境では標準フォントに切り替わり、標準フォントは ASCII しか表示できないため）。

## ゲームルール
- ターン制（プレイヤーが1回行動したら敵も1回行動する）を守る。
