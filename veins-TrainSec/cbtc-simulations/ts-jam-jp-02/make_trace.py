#!/usr/bin/env python3
"""make_trace.py — 実機の妨害記録を TrainSec sim の TRACE(J4) 入力に変換する

攻撃側 jammer スクリプトの events.csv（妨害ON/OFFの実時刻）を読み、
sim の `jammingPattern="TRACE"` が読む CSV
    start_s,end_s,drop_prob
に変換する。start_s/end_s は妨害セッション開始(SESSION_START)を 0 とした相対秒。

これにより「実機で実際に出した妨害の時間パターン」をそのまま sim の列車に効かせられる。
sim 側のモデル妨害(PERIODIC/RANDOM)での列車影響と、この実測トレースでの列車影響を
比べることで『シミュと実機の差』を列車挙動のレベルで見る（研究の本旨＝軸B・Level 2）。

使い方:
  python make_trace.py --events <jammer_*.events.csv> --out trace.csv
  python make_trace.py --events ... --out ... --drop-prob 1.0 --from actual

引数:
  --events     攻撃側 events.csv（必須）
  --out        出力トレースCSV（必須）
  --drop-prob  ON区間で1メッセージが落ちる確率(既定1.0=全ロス)。実機で窓ごとの
               復号率が出たら、将来その測定値に置き換える拡張余地あり(下記 NOTE)。
  --from       区間の取り方: actual=ON/OFFイベントの実epoch(ジッタ込み・既定) /
               planned=予定表 planned_rel_start/end を使う

NOTE(将来拡張): B案(窓分割復号)の windows_*.csv と meta.json の start_epoch、
  および両機の時計オフセットを渡せば、ON区間ごとに「実際にどれだけ通ったか」から
  drop_prob を窓単位で与えられる。本v1は --drop-prob 一定（妨害スケジュール再生）。
"""
import argparse
import csv
import sys


def read_events(path):
    """events.csv を読み、SESSION_START epoch と ON/OFF 行を返す。"""
    rows = []
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def build_intervals(rows, source):
    """ON区間 [(start_s, end_s)] を SESSION_START 基準の相対秒で返す。"""
    # セッション開始 epoch（相対秒の基準）
    t0 = None
    for r in rows:
        if r.get("event") == "SESSION_START":
            t0 = float(r["epoch_s"])
            break
    if t0 is None:
        # SESSION_START が無ければ最初の行の epoch を基準にする
        for r in rows:
            try:
                t0 = float(r["epoch_s"])
                break
            except (KeyError, ValueError):
                pass
    if t0 is None:
        raise SystemExit("events.csv に epoch_s を持つ行がありません")

    intervals = []
    if source == "planned":
        # 予定表の planned_rel_start/end を ON イベントから拾う（重複は後で除去）
        seen = set()
        for r in rows:
            if r.get("event") != "ON":
                continue
            try:
                s = float(r["planned_rel_start_s"])
                e = float(r["planned_rel_end_s"])
            except (KeyError, ValueError):
                continue
            key = (round(s, 3), round(e, 3))
            if key not in seen and e > s:
                seen.add(key)
                intervals.append((s, e))
        return sorted(intervals)

    # source == "actual": ON の実epoch を start、同じ interval_index の OFF を end に
    open_on = {}  # interval_index -> start_rel
    for r in rows:
        ev = r.get("event")
        idx = r.get("interval_index", "")
        try:
            rel = float(r["epoch_s"]) - t0
        except (KeyError, ValueError):
            continue
        if ev == "ON":
            open_on[idx] = rel
        elif ev == "OFF" and idx in open_on:
            s = open_on.pop(idx)
            if rel > s:
                intervals.append((s, rel))
    # OFF が来なかった ON は planned_rel_end で閉じる（取りこぼし対策）
    if open_on:
        for r in rows:
            if r.get("event") == "ON" and r.get("interval_index") in open_on:
                idx = r["interval_index"]
                try:
                    e_planned = float(r["planned_rel_end_s"])
                    s = open_on.pop(idx)
                    if e_planned > s:
                        intervals.append((s, e_planned))
                except (KeyError, ValueError):
                    pass
    return sorted(intervals)


def main():
    ap = argparse.ArgumentParser(description="実機 events.csv → sim TRACE CSV")
    ap.add_argument("--events", required=True, help="攻撃側 jammer_*.events.csv")
    ap.add_argument("--out", required=True, help="出力トレースCSV (start_s,end_s,drop_prob)")
    ap.add_argument("--drop-prob", type=float, default=1.0,
                    help="ON区間でメッセージが落ちる確率 (既定1.0)")
    ap.add_argument("--from", dest="source", choices=["actual", "planned"],
                    default="actual", help="区間の取り方 (既定 actual=実epoch)")
    args = ap.parse_args()

    if not (0.0 <= args.drop_prob <= 1.0):
        raise SystemExit("--drop-prob は 0..1 の範囲で指定してください")

    rows = read_events(args.events)
    intervals = build_intervals(rows, args.source)
    if not intervals:
        raise SystemExit("ON区間が得られませんでした（events.csv を確認してください）")

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["start_s", "end_s", "drop_prob"])
        for s, e in intervals:
            w.writerow(["{:.3f}".format(s), "{:.3f}".format(e),
                        "{:.3f}".format(args.drop_prob)])

    total_on = sum(e - s for s, e in intervals)
    span = max(e for _, e in intervals)
    print("[make_trace] {} 区間 / ON合計 {:.1f}s / 全体 {:.1f}s / drop_prob={} / from={}"
          .format(len(intervals), total_on, span, args.drop_prob, args.source),
          file=sys.stderr)
    print("[make_trace] 出力: {}".format(args.out), file=sys.stderr)


if __name__ == "__main__":
    main()
