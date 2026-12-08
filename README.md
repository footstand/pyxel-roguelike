# Pyxel Roguelike

[Pyxel](https://github.com/kitao/pyxel) で作ったターン制のローグライクです。ランダムに生成されるダンジョンを、敵と戦いアイテムを集めながら下の階へ進みます。10階にいるボス（Dragon）を倒すとクリアです。

このゲームは、AI コーディングエージェント [Claude Code](https://claude.com/claude-code) の使い方を学ぶために作成したものです。コードの大部分は Claude Code の支援を受けて書きました。

- プレイヤーが1回行動すると、敵も1回ずつ行動します（ターン制）
- 画像ファイルは使わず、すべて `pyxel.rect` と `pyxel.text` で描画します
- 拾ったアイテムは、使う・装備する・2つを合成して強くすることができます
- 視界があり、フロアは歩いて見た所から少しずつ明らかになります

| ダンジョン | 合成 |
|---|---|
| ![ダンジョンを探索している画面](docs/screenshots/dungeon.png) | ![インベントリで Potion どうしを合成しようとしている画面](docs/screenshots/combine.png) |

## 動かし方

[uv](https://docs.astral.sh/uv/) を使います。

### uv のインストール

macOS ではターミナルで次を実行します（Homebrew を使っている場合は `brew install uv` でもインストールできます）。

```
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Windows では PowerShell で次を実行します（`winget install --id=astral-sh.uv -e` でもインストールできます）。

```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

インストール後はターミナルを開き直し、`uv --version` で確認してください。ほかのインストール方法は [uv の公式ドキュメント](https://docs.astral.sh/uv/getting-started/installation/) にあります。

### 環境構築

```
uv sync
```

Python 3.14 以上がなければ uv が自動でダウンロードし、プロジェクト内の `.venv` に `uv.lock` で指定されたバージョンの pyxel をインストールします。Python や pip を別に用意する必要はありません。

### 起動

```
uv run main.py
```

`uv run` は起動の前に `uv sync` と同じ準備を行うため、環境構築を省略して実行することもできます。

uv を使わない場合は、Python 3.14 以上の環境で次を実行してください。

```
pip install pyxel
python main.py
```

## 操作

### ダンジョン

| キー | 動作 |
|---|---|
| 矢印キー / WASD | 移動（敵のいる方向に動くと攻撃） |
| SPACE | その場で1ターン待つ |
| G | 足元のアイテムを拾う（歩いて乗ったときは自動で拾います） |
| I | インベントリを開く |
| ENTER | 階段の上で、下の階へ降りる |
| R | ゲームオーバー後・クリア後にやり直す |
| H | 操作の一覧（ヘルプ）を開く・閉じる（ESC でも閉じる） |
| ESC / Q | 終了の確認画面を出す（Y で終了、N か ESC で戻る） |

### インベントリ

| キー | 動作 |
|---|---|
| ↑↓ / W S | アイテムを選ぶ |
| ENTER / Z | 使う・装備する（装備中のものは外す） |
| X | 足元に捨てる |
| C | 合成（1つめを選んで C、2つめを選んで C） |
| I / BACKSPACE | 閉じる（合成の選択中は、選択の取り消し） |

使う・装備する・捨てる・合成すると1ターン経過します。インベントリを開くだけなら経過しません。

## 視界

プレイヤーから半径6マス以内で、壁にさえぎられていない所だけが見えます。敵とアイテムは、見えている所にいるときだけ表示されます。

一度見た地形は、見えなくなっても暗い色で表示されます。まだ見ていない所は真っ暗です。視界の広さは `config.py` の `FOV_RADIUS` で変更できます。

## アイテム

| 記号 | 名前 | 効果 |
|---|---|---|
| `!` | Potion | HP を 10 回復 |
| `!` | Hi-Potion | HP を 25 回復（合成でのみ入手） |
| `!` | Elixir | HP を全回復 |
| `%` | Power Herb | ATK がずっと +1 |
| `%` | Guard Herb | DEF がずっと +1 |
| `%` | Life Herb | 最大 HP がずっと +5（合成でのみ入手） |
| `)` | Dagger / Sword | 武器。装備中は ATK +2 / +4 |
| `[` | Leather / Chain Mail | 防具。装備中は DEF +1 / +3 |

深い階ほど強いアイテムが出るようになります。

### 合成

| 組み合わせ | 結果 |
|---|---|
| 武器 + 武器、防具 + 防具 | 先に選んだ方が、後に選んだ方の強さの半分（最低 +1）だけ強くなる（例: Dagger+2） |
| 武器 + Power Herb、防具 + Guard Herb | 装備が +1 強くなる |
| Potion + Potion | Hi-Potion |
| Hi-Potion + Hi-Potion | Elixir |
| Power Herb + Guard Herb | Life Herb |

## 敵

| 記号 | 名前 | 出てくる階 |
|---|---|---|
| `s` | Slime | 1階から |
| `b` | Bat | 1階から |
| `g` | Goblin | 2階から |
| `O` | Orc | 4階から |
| `D` | Dragon（ボス） | 10階だけ |

敵は近くにいるプレイヤーを追いかけ、隣に来ると攻撃してきます。深い階ほど少しずつ強くなります。

10階には階段がなく、開始地点から最も遠い部屋に Dragon がいます。Dragon を倒すとクリアです。

## ファイル構成

| ファイル | 役割 |
|---|---|
| `main.py` | ゲームループ（起動し、毎フレーム入力と描画を呼ぶ） |
| `config.py` | 画面の大きさ、最深階、視界の半径などの設定値 |
| `game.py` | ダンジョンの世界の状態、プレイヤーの行動、ターンの進行 |
| `ui.py` | 画面の状態（開いている画面、インベントリのカーソル、合成の選択） |
| `controls.py` | キー入力、ヘルプに表示する操作の一覧 |
| `render.py` | マップ・UI・ウィンドウの描画 |
| `text.py` | フォントの読み込み、文字の描画と折り返し |
| `dungeon.py` | ダンジョン生成、階段、視界の計算 |
| `entities.py` | プレイヤー・敵・戦闘 |
| `items.py` | アイテム・インベントリ |
| `crafting.py` | 合成（装備の強化、レシピ） |
| `AGENTS.md` | 開発ルール（AI コーディングエージェント向け） |
| `CLAUDE.md` | Claude Code に `AGENTS.md` を読み込ませるためのファイル |

画面の文字には、pyxel に同梱されているピクセルフォント PixelMplus12 を使っています。見つからない環境では pyxel 標準のフォントで表示されます。

## ライセンス

[MIT License](LICENSE) です。

PixelMplus12 フォントはこのリポジトリには含まれていません。pyxel に同梱されているものを読み込んで使っています。
