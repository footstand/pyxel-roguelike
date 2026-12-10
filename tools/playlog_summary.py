"""プレイ記録 (JSON Lines) を集計して表示する。

使い方 (リポジトリのルートで):
    uv run tools/playlog_summary.py logs/20261210-153000.jsonl   # 1回のプレイ
    uv run tools/playlog_summary.py logs/*.jsonl                  # 人のプレイをまとめて
    uv run tools/playlog_summary.py logs/bot.jsonl                # ボットの記録 (tools/bot.py --log)

記録の1行は1つの出来事で、turn / floor / event と、その時点のプレイヤーの状態
(hp, max_hp, atk, def, lv) を持つ。人のプレイの記録は、プレイ開始からの経過秒数 (elapsed) も持つ。
"start" の行から次の "start" の行までが1回のプレイ。
人のプレイとボットのプレイ ("start" の行の source) は分けて集計する。
"""
import argparse
import json
from collections import Counter, defaultdict

SHOW_EACH_RUN = 10  # プレイがこれ以下なら1回ずつ表示する


def load_runs(paths):
    """ファイルを読み、プレイごとの出来事のリストを返す。"""
    runs = []
    for path in paths:
        with open(path, encoding="utf-8") as file:
            for line in file:
                entry = json.loads(line)
                if entry["event"] == "start" or not runs:
                    runs.append([])
                runs[-1].append(entry)
    return runs


def summarize(run):
    """1回のプレイを集計した dict を返す。"""
    last = run[-1]
    # 結果を決める出来事 (クリアや死亡の後に、終了の "quit" が続くこともある)
    end = next((e for e in reversed(run) if e["event"] in ("victory", "death")), last)
    lowest = {}  # 階 -> その階で一番減ったときの HP の割合
    arrival = {}  # 階 -> 着いたときの状態
    taken = Counter()  # 敵の名前 -> 受けたダメージの合計
    hits, dodges, heals = 0, 0, 0
    for e in run:
        floor = e["floor"]
        ratio = e["hp"] / e["max_hp"]
        lowest[floor] = min(ratio, lowest.get(floor, ratio))
        if e["event"] == "floor":
            arrival[floor] = e
        elif e["event"] == "hit_by":
            hits += 1
            dodges += e["damage"] == 0
            taken[e["enemy"]] += e["damage"]
        elif e["event"] == "use" and e.get("kind") == "heal":
            heals += 1
    if end["event"] == "victory":
        result = "clear"
    elif end["event"] == "death":
        result = f"died on floor {end['floor']} ({end['killed_by']})"
    else:
        result = f"stopped on floor {end['floor']}"
    return {
        "source": run[0].get("source", "unknown"),
        # プレイ時間 (秒)。クリアや死亡の時点までで、その後の画面を見ていた時間は含めない。
        # 経過秒数が無い記録 (ボットや古い記録) では None
        "result": result, "turns": end["turn"], "seconds": end.get("elapsed"), "end": end, "lowest": lowest,
        "arrival": arrival, "taken": taken, "hits": hits, "dodges": dodges, "heals": heals,
    }


def play_time(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes}:{seconds:02}"


def status(e):
    return f"LV {e['lv']}  HP {e['hp']}/{e['max_hp']}  ATK {e['atk']}  DEF {e['def']}"


def gear(e):
    parts = []
    for slot in ("weapon", "armor"):
        item = e.get(slot)
        if item:
            traits = " ".join(item["traits"])
            parts.append(f"{item['name']} [{traits}]" if traits else item["name"])
    return ", ".join(parts) or "-"


def print_run(s):
    time = f"  time {play_time(s['seconds'])}" if s["seconds"] is not None else ""
    print(f"{s['result']}  turns {s['turns']}{time}  heals used {s['heals']}")
    print(f"  end: {status(s['end'])}")
    print(f"  gear: {gear(s['end'])}")
    for floor in sorted(s["arrival"]):
        e = s["arrival"][floor]
        print(f"  floor {floor:2}: arrive {status(e)}  lowest HP {s['lowest'][floor]:.0%}")
    if s["hits"]:
        top = ", ".join(f"{name} {damage}" for name, damage in s["taken"].most_common())
        print(f"  damage taken: {top}  (dodged {s['dodges']}/{s['hits']})")


def print_total(summaries):
    n = len(summaries)
    results = Counter("clear" if s["result"] == "clear" else s["result"].split(" (")[0] for s in summaries)
    print(f"{n} runs: " + ", ".join(f"{k} {v}" for k, v in results.most_common()))
    timed = [s["seconds"] for s in summaries if s["seconds"] is not None]
    time = f"  time {play_time(sum(timed) / len(timed))} ({len(timed)} of {n} runs timed)" if timed else ""
    print(f"  turns {sum(s['turns'] for s in summaries) / n:.0f}{time}  "
          f"heals used {sum(s['heals'] for s in summaries) / n:.1f}")
    by_floor = defaultdict(list)
    for s in summaries:
        for floor, e in s["arrival"].items():
            by_floor[floor].append((e, s["lowest"][floor]))
    for floor in sorted(by_floor):
        rows = by_floor[floor]
        avg = {k: sum(e[k] for e, _ in rows) / len(rows) for k in ("lv", "max_hp", "atk", "def")}
        low = sum(r for _, r in rows) / len(rows)
        print(f"  floor {floor:2} ({len(rows)} runs): arrive LV {avg['lv']:.1f}  max HP {avg['max_hp']:.0f}  "
              f"ATK {avg['atk']:.1f}  DEF {avg['def']:.1f}  lowest HP {low:.0%}")
    taken = sum((s["taken"] for s in summaries), Counter())
    hits = sum(s["hits"] for s in summaries)
    dodges = sum(s["dodges"] for s in summaries)
    if hits:
        top = ", ".join(f"{name} {damage / n:.0f}" for name, damage in taken.most_common())
        print(f"  damage taken per run: {top}  (dodged {dodges / hits:.0%})")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", help="プレイ記録のファイル")
    args = parser.parse_args()
    groups = defaultdict(list)  # source -> そのプレイの集計
    for run in load_runs(args.paths):
        s = summarize(run)
        groups[s["source"]].append(s)
    if not groups:
        print("no records")
        return
    for source, summaries in groups.items():
        if len(groups) > 1:
            print(f"== {source} ==")
        if len(summaries) <= SHOW_EACH_RUN:
            for s in summaries:
                print_run(s)
        if len(summaries) > 1:
            print_total(summaries)


if __name__ == "__main__":
    main()
