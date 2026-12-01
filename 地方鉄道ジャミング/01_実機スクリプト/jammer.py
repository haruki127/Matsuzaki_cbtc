#!/usr/bin/env python3
"""
jammer.py — TS-JAM-JP-02 実機ジャミング（やり方B）の妨害送信スクリプト

  2台目の HackRF One (Great Scott Gadgets) から 2.4 GHz 帯に帯域制限ノイズを出し、
  ts-jam-jp-02 の4モデル（なし/連続/周期/ランダム）の時間パターンで ON/OFF する。
  2.4 GHz は日本の実 CBTC（無線式列車制御）が使う帯域。周波数は --freq で変更可。
  cbtc_rf_link.py（ANTSDR送信＋1台目HackRF受信）を動かしている間、横で本スクリプトを走らせる。

  * このスクリプトは cbtc_rf_link.py には一切手を加えない独立スクリプト。
  * パターンの秒数は ts-jam-jp-02/omnetpp.ini の Sparse-* に一致させてある。

安全（最優先）:
  実送信は **電波暗箱（シールドボックス）の扉を閉じた中だけ** で行う。
  2.4 GHz 帯は Wi-Fi 等が実運用される帯域。箱の外への送信は電波法に抵触し危険。
  本スクリプトは既定でドライラン（電波を出さず予定表だけ表示）。実送信には
  --transmit と、実行時の確認（扉は閉じているか）の両方が必要。

使い方:
  # 予定表だけ確認（無線機なしでOK。まずこれで4モデルの動きを見る）
  python3 jammer.py --pattern periodic --duration 60 --dry-run
  python3 jammer.py --pattern random   --duration 60 --seed 1 --dry-run

  # 実送信（電波暗箱内・2台目HackRFのシリアルを指定）
  python3 jammer.py --pattern continuous --duration 60 --transmit --device <SERIAL>
"""

import argparse
import csv
import datetime
import os
import random
import socket
import subprocess
import sys
import tempfile
import time

import numpy as np

# ── 設定 ──────────────────────────────────────────────────────────────────
FREQ = 2.412e9           # Hz  2.4GHz帯 ch1（日本CBTCの帯域）。--freq で変更可
SAMPLE_RATE = 10e6       # Sa/s 被害チャンネルの約10MHz帯域を覆うノイズ幅
TXVGA_GAIN = 20          # dB  HackRF TX VGA (0..47)。暗箱内で過大にしない既定値
AMP = 0                  # HackRF 内蔵アンプ (0=OFF)
NOISE_SECONDS = 1.0      # 生成するノイズIQの長さ（-R でループ送信するので短くてよい）

# 受信担当（1台目）HackRF のシリアル。妨害用に誤って掴まないためのガード。
RX_HACKRF_SERIAL = "57b068dc22113b63"

# 4モデルの既定パラメータ（ts-jam-jp-02/omnetpp.ini の Sparse-* と一致）
PERIODIC_ON = 5.0        # s  周期妨害の ON 長
PERIODIC_OFF = 5.0       # s  周期妨害の OFF 長
RANDOM_SLOT = 5.0        # s  ランダム妨害のスロット長
RANDOM_P_ON = 0.5        # ランダム妨害のスロットON確率


# 画面出力を実時刻つきでファイルにも残すための控え。main() で開く。
_LOGFH = None


def _ts() -> str:
    """ミリ秒まで入れたローカル実時刻。受信側(Mac)と時計を突き合わせるのに使う。"""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def log(msg: str) -> None:
    line = f"{_ts()} [jammer] {msg}"
    print(line, flush=True)
    if _LOGFH is not None:
        try:
            _LOGFH.write(line + "\n")
            _LOGFH.flush()
        except Exception:
            pass


def build_schedule(pattern: str, duration: float, rng: random.Random) -> list:
    """パターンに応じて ON 区間 [(start, end), ...] を秒で返す。

    omnetpp.ini の isJammed() と同じ考え方:
      none       : 妨害なし → 空
      continuous : 全区間 ON
      periodic   : ON/OFF の繰り返し
      random     : スロットごとに確率 p_on で ON を抽選（スロット内は保持）
    """
    if pattern == "none":
        return []
    if pattern == "continuous":
        return [(0.0, duration)]

    intervals = []
    if pattern == "periodic":
        period = PERIODIC_ON + PERIODIC_OFF
        if period <= 0:
            return [(0.0, duration)]
        t = 0.0
        while t < duration:
            on_end = min(t + PERIODIC_ON, duration)
            intervals.append((t, on_end))
            t += period
        return intervals

    if pattern == "random":
        if RANDOM_SLOT <= 0:
            return [(0.0, duration)]
        t = 0.0
        while t < duration:
            slot_end = min(t + RANDOM_SLOT, duration)
            if rng.random() < RANDOM_P_ON:
                intervals.append((t, slot_end))
            t += RANDOM_SLOT
        return intervals

    raise ValueError(f"unknown pattern: {pattern}")


def print_schedule(pattern: str, duration: float, intervals: list) -> None:
    """ON 区間の予定表と、合計ON時間・デューティ比を表示する。"""
    on_total = sum(e - s for s, e in intervals)
    duty = (on_total / duration * 100.0) if duration > 0 else 0.0
    log(f"パターン: {pattern} / 全体 {duration:.1f}s / ON合計 {on_total:.1f}s "
        f"(デューティ {duty:.0f}%)")
    if not intervals:
        log("  ON 区間なし（妨害を出さない）")
        return
    for i, (s, e) in enumerate(intervals, 1):
        log(f"  ON #{i:2d}: {s:6.1f}s 〜 {e:6.1f}s  ({e - s:.1f}s)")


def make_noise_file(path: str, sample_rate: float, seconds: float,
                    rng: random.Random) -> None:
    """帯域制限ノイズの IQ を cs8（int8 I/Q 交互）で書き出す。"""
    n = int(sample_rate * seconds)
    np_rng = np.random.default_rng(rng.randint(0, 2**31 - 1))
    iq = np_rng.normal(0.0, 40.0, size=2 * n)      # std=40 → int8 範囲に収める
    iq = np.clip(np.round(iq), -127, 127).astype(np.int8)
    iq.tofile(path)


def hackrf_cmd(noise_file: str, device: str, tx_gain: int, freq: float) -> list:
    """ON 区間中に走らせる hackrf_transfer のコマンドを組む。"""
    cmd = ["hackrf_transfer", "-t", noise_file, "-f", str(int(freq)),
           "-s", str(int(SAMPLE_RATE)), "-x", str(int(tx_gain)),
           "-a", str(int(AMP)), "-R"]
    if device:
        cmd += ["-d", device]
    return cmd


def confirm_shielded(assume_yes: bool) -> bool:
    """実送信の前に、電波暗箱の扉が閉じているかを確認する。"""
    if assume_yes:
        log("--yes 指定: 電波暗箱の扉は閉じている前提で続行します")
        return True
    try:
        ans = input("[jammer] 電波暗箱の扉は閉じていますか? 送信を開始します [y/N]: ")
    except EOFError:
        return False
    return ans.strip().lower() in ("y", "yes")


def run_transmit(intervals: list, duration: float, device: str,
                 tx_gain: int, freq: float, rng: random.Random,
                 events_path: str = "") -> None:
    """予定表に従い、ON 区間だけ hackrf_transfer を起動/停止して妨害波を出す。

    events_path を渡すと、各 ON の実送信 開始/停止 を「実時刻つき」で CSV に残す。
    この CSV が、受信側(Mac)の記録と突き合わせる妨害トレースになる。
    """
    if device and device == RX_HACKRF_SERIAL:
        log(f"ERROR: 指定シリアル {device} は受信担当(1台目)です。妨害用(2台目)を指定してください")
        sys.exit(1)

    # 実時刻つきイベント CSV の準備（受信側とのレベル2突き合わせ素材）。
    ev_fh = ev_writer = None
    if events_path:
        try:
            ev_fh = open(events_path, "w", newline="", encoding="utf-8")
            ev_writer = csv.writer(ev_fh)
            ev_writer.writerow(["wallclock_iso", "epoch_s", "monotonic_s",
                                "event", "interval_index",
                                "planned_rel_start_s", "planned_rel_end_s"])
        except Exception as e:
            log(f"WARN: イベントCSVを開けませんでした: {e}")
            ev_fh = ev_writer = None

    def ev(event, idx="", rs="", re_="", mono0=None):
        if ev_writer is None:
            return
        mono = time.monotonic() - mono0 if mono0 is not None else ""
        ev_writer.writerow([_ts(), f"{time.time():.3f}",
                            f"{mono:.3f}" if mono != "" else "",
                            event, idx, rs, re_])
        ev_fh.flush()

    tmpdir = tempfile.mkdtemp(prefix="jammer_")
    noise_file = os.path.join(tmpdir, "noise.cs8")
    make_noise_file(noise_file, SAMPLE_RATE, NOISE_SECONDS, rng)
    log(f"ノイズIQ生成: {noise_file} ({NOISE_SECONDS:.1f}s @ {SAMPLE_RATE/1e6:.0f} MSPS)")
    log(f"妨害周波数: {freq/1e9:.3f} GHz")

    t0 = time.monotonic()
    log(f"妨害シーケンス開始（実時刻 {_ts()}）")
    ev("SESSION_START", mono0=t0)
    for i, (s, e) in enumerate(intervals, 1):
        now = time.monotonic() - t0
        if s > now:
            time.sleep(s - now)
        log(f"ON #{i}: 送信開始 (t={s:.1f}s, {e - s:.1f}s間)")
        ev("ON", i, f"{s:.1f}", f"{e:.1f}", mono0=t0)
        proc = subprocess.Popen(hackrf_cmd(noise_file, device, tx_gain, freq),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(e - s)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        log(f"ON #{i}: 送信停止")
        ev("OFF", i, f"{s:.1f}", f"{e:.1f}", mono0=t0)

    remain = duration - (time.monotonic() - t0)
    if remain > 0:
        time.sleep(remain)
    ev("SESSION_END", mono0=t0)
    log("妨害シーケンス終了")
    if ev_fh is not None:
        ev_fh.close()
        log(f"妨害イベントCSV: {events_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description="TS-JAM-JP-02 実機ジャミング 妨害送信")
    ap.add_argument("--pattern", required=True,
                    choices=["none", "continuous", "periodic", "random"],
                    help="妨害モデル（ts-jam-jp-02 Sparse-* に対応）")
    ap.add_argument("--duration", type=float, required=True,
                    help="妨害窓の長さ(秒)。CBTC送信時間に合わせる")
    ap.add_argument("--device", default="",
                    help="妨害用(2台目)HackRF のシリアル。省略時は hackrf_transfer の既定個体")
    ap.add_argument("--tx-gain", type=int, default=TXVGA_GAIN,
                    help=f"HackRF TX VGA ゲイン dB 0..47 (既定 {TXVGA_GAIN})")
    ap.add_argument("--freq", type=float, default=FREQ,
                    help=f"妨害周波数 Hz (既定 {FREQ:.3e}=2.4GHz帯ch1)。CBTC送信と同じ値にする")
    ap.add_argument("--seed", type=int, default=0,
                    help="乱数シード（random の再現性。研究計画15.2）")
    ap.add_argument("--dry-run", action="store_true",
                    help="電波を出さず、ON/OFF の予定表だけ表示する")
    ap.add_argument("--transmit", action="store_true",
                    help="実際に送信する（電波暗箱内のみ）。指定しなければドライラン")
    ap.add_argument("--yes", action="store_true",
                    help="電波暗箱の確認をスキップ（自動実行用）")
    ap.add_argument("--outdir", default=".",
                    help="ログと妨害イベントCSVの出力先フォルダ (既定: カレント)")
    args = ap.parse_args()

    # --- 実時刻つきの記録先を用意する。run_tag は実時刻。
    #     画面出力を jammer_<時刻>_<pattern>.log に、ON/OFF を同名 .events.csv に残す。
    global _LOGFH
    run_tag = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    try:
        os.makedirs(args.outdir, exist_ok=True)
    except Exception:
        pass
    base = os.path.join(args.outdir, f"jammer_{run_tag}_{args.pattern}")
    log_path = base + ".log"
    events_path = base + ".events.csv"
    try:
        _LOGFH = open(log_path, "w", encoding="utf-8")
    except Exception:
        _LOGFH = None

    log(f"===== 妨害スクリプト起動 {_ts()} / host={socket.gethostname()} =====")
    log(f"pattern={args.pattern} / duration={args.duration}s / freq={args.freq/1e9:.3f} GHz "
        f"/ tx-gain={args.tx_gain} / seed={args.seed} / transmit={args.transmit}")
    log(f"ログ: {log_path}")

    rng = random.Random(args.seed)
    intervals = build_schedule(args.pattern, args.duration, rng)
    print_schedule(args.pattern, args.duration, intervals)

    if not args.transmit or args.dry_run:
        log("ドライラン（送信なし）。実送信は --transmit を付け、電波暗箱内で実行してください")
        log("※ ドライランでは妨害イベントCSVは作られません（実送信時のみ）")
        return

    if not confirm_shielded(args.yes):
        log("中止しました（電波暗箱の確認が取れませんでした）")
        return

    run_transmit(intervals, args.duration, args.device, args.tx_gain, args.freq, rng,
                 events_path=events_path)


if __name__ == "__main__":
    main()
