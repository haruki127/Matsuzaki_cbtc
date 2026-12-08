#!/usr/bin/env python3
"""
cbtc_rf_link.py — TrainSec CBTC データを 802.11p 有線RFリンクで送受信する

  ANTSDR E200 (TX, 2.4 GHz帯) ──30dB ATT── HackRF One (RX) → 802.11p デコード

womFile.csv から NORMAL / RANDOM_WOM_DELAY / RANDOM_LMA_OFFSET の3種を選び、
802.11p (BPSK 1/2) フレームに乗せて実際の電波で送受信し、復号したペイロードから
攻撃の痕跡が読めることを確認する。

使い方:
  # 全自動（初回）
  python3 cbtc_rf_link.py

  # 2回目以降（フレーム生成と周波数校正をキャッシュから再利用して高速化）
  python3 cbtc_rf_link.py

  # フレーム数を変える（各種別あたりの数）
  python3 cbtc_rf_link.py --per-type 2

  # キャッシュを使わず作り直す
  python3 cbtc_rf_link.py --rebuild --recalibrate

事前準備（物理結線）:
  1. ANTSDR の SMA①(TX/RX) ──30dB ATT── HackRF One の ANT ポート
  2. ANTSDR に USB-C 給電し、Ethernet を接続（ホストは 192.168.1.100/24）
  3. HackRF One を USB 接続

  ** 30dB の減衰器を必ず入れること。ANTSDR TX は最大 +10 dBm で、
     直結すると HackRF の入力が飽和する。本スクリプトは過大入力を検出して中断する。**

読み取れる攻撃の痕跡:
  NORMAL             : LMA == gtLMA、desiredSpd > 0           → 正常
  RANDOM_WOM_DELAY   : desiredSpd が常に 0                    → 停止指示の偽装
  RANDOM_LMA_OFFSET  : LMA != gtLMA                           → 走行許可(MA)の偽装
"""

import argparse
import datetime
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SDR_DIR = Path(__file__).resolve().parent
BRIDGE = SDR_DIR / "wifi_zmq_bridge.py"
TRANSMIT = SDR_DIR / "transmit.py"
ANTSDR_TX = SDR_DIR / "antsdr_tx.py"
RX_CONV = SDR_DIR / "rx_cs8_to_cf32.py"
DEFAULT_CSV = SDR_DIR / "../cbtc-simulations/cbtc-sim1/womFile.csv"

# ── RF 設定 ───────────────────────────────────────────────────────────────
FREQ = 2.412e9         # Hz   2.4GHz帯 ch1（日本CBTCの帯域）。従来は5.89e9(802.11p Ch.178)
#   注: 周波数が低いぶん発振器ずれ(Hz)も小さくなる。5.89GHzでは実測+78〜84kHz(13ppm)
#   だったが、2.4GHzでは同じ13ppmでも約31kHz。下の CFO 関連コメントの数値は旧5.89GHz時の
#   実測値で、2.4GHzではこれより小さくなる（校正はより省きやすい）。CFO_SAFE_HZ は据え置き。

# ANTSDR の送出レート。実測の上限は約 6 MSPS で、律速はネットワークではなく
# libiio/iiod のソフト経路と ANTSDR 側 ARM の処理（Gigabit リンクの 1/5 しか使っていない）。
# 802.11p 本来の 10 MSPS はこの経路では出せない。4 MSPS なら余裕を持って動く。
#
# レートを上げる実利: 802.11p の CFO 自動補正範囲は ±fs/32。
#   1 MSPS → ±31 kHz   … 実測ずれ(+78〜84 kHz)が範囲外 → 周波数校正が必須
#   4 MSPS → ±125 kHz  … ずれが範囲内 → 校正なしでも復号できる
TX_RATE = 4e6          # Sa/s
RX_RATE = 8e6          # Sa/s HackRF 受信レート (TX の2倍。最低 2 / 最高 20 MSPS)

# 周波数校正は LO の差を測るだけでデータレートに依存しないため、
# 常に低レートで行う（送出ファイルが小さくて済み、所要時間も短い）。
CAL_TX_RATE = 1e6
CAL_RX_RATE = 2e6

TX_GAIN = 89           # SoapySDR TX gain (89 = 最大出力)
RX_LNA = 32            # dB  HackRF LNA (有線 30dB ATT 構成の既定値)
RX_VGA = 30            # dB  HackRF VGA
# OTA（電波暗箱内アンテナ送受信）は有線より約 5 dB 強く入るため既定を下げる。
# 前段(LNA)の圧縮を避けたいので LNA を下げて VGA で戻す配分にしている。
OTA_LNA = 24
OTA_VGA = 32
LINK_MODE = "wired"    # "wired" | "ota"
RX_AMP = 0             # HackRF 内蔵 RF アンプ (0 = OFF)
ANTSDR_IP = "192.168.1.10"
IIOD_PORT = 30431
HACKRF_SERIAL = "57b068dc22113b63"   # RX 担当の個体

# ── 動作パラメータ ────────────────────────────────────────────────────────
# フレーム間の無音。デコード器の制約はサンプル数ベースなので秒ではなくサンプル数で持つ
# （秒で持つとレートを上げたときにファイルが無駄に巨大化する）。
GAP_SAMPLES = 2_000_000
TX_LEAD_SEC = 2.0      # 受信開始から送信開始までの待ち。TX活性化直後の過渡出力をここに逃がす
RX_MARGIN_SEC = 3.0    # 送信終了後も受信を続ける余裕
PEAK_NORM = 0.95       # 送信IQのピーク振幅 (1.0 超はDACでクリップ)
CLIP_ABORT_PCT = 0.5   # 受信のクリップ率がこれを超えたら減衰不足と判断して中断
MIN_PEAK_INT8 = 3      # 受信ピークがこれ未満なら信号なしと判断
CALIB_MAX_AGE_H = 24   # 周波数校正値の有効時間
# CFO 自動補正範囲 ±fs/32 がこの値以上なら校正を省ける。
# 実測の周波数ずれ +78〜84 kHz に余裕を見た値。
CFO_SAFE_HZ = 120e3


# ══ 補助 ══════════════════════════════════════════════════════════════════

# 画面に出す全出力を実時刻つきでファイルにも残すための控え。
# main() の冒頭で run.log へ向けて開く（別PC・別時計での突き合わせ用に実時刻を刻む）。
_LOGFH = None


def _ts() -> str:
    """ミリ秒まで入れたローカル実時刻。2台のUbuntuで時計を突き合わせるのに使う。"""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


class _Tee:
    """print() の出力を、元の画面とログファイルの両方へ流す。"""

    def __init__(self, stream, fh):
        self._stream = stream
        self._fh = fh

    def write(self, data):
        self._stream.write(data)
        try:
            self._fh.write(data)
        except Exception:
            pass
        return len(data)

    def flush(self):
        self._stream.flush()
        try:
            self._fh.flush()
        except Exception:
            pass


def log(msg: str) -> None:
    print(f"{_ts()} [cbtc_rf] {msg}", flush=True)


def die(msg: str, hint: str = "") -> None:
    print(f"{_ts()} [cbtc_rf] ERROR: {msg}", file=sys.stderr, flush=True)
    if hint:
        print(f"{_ts()} [cbtc_rf]        → {hint}", file=sys.stderr, flush=True)
    sys.exit(1)


def kill_stale_bridges() -> list:
    """wifi_zmq_bridge.py の残留プロセスを止める。

    decode モードは ZMQ ポート 5556 を掴んだまま終了しないことがあり、
    次回起動が "Address already in use" で失敗する。
    `pkill -f wifi_zmq_bridge` は実行中のシェルのコマンドラインにも一致して
    セッションごと巻き込むため使わず、/proc を直接見る。
    """
    me = os.getpid()
    killed = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == me:
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "wifi_zmq_bridge.py" in cmd:
            try:
                os.kill(pid, signal.SIGKILL)
                killed.append(pid)
            except OSError:
                pass
    if killed:
        time.sleep(2)
    return killed


# ══ Phase 0: 事前確認 ═════════════════════════════════════════════════════

def preflight() -> None:
    log("--- Phase 0: 事前確認 ---")

    stale = kill_stale_bridges()
    if stale:
        log(f"残留していた bridge プロセスを停止: {stale}")

    # ANTSDR: ping → iiod
    r = subprocess.run(["ping", "-c", "1", "-W", "2", ANTSDR_IP],
                       capture_output=True)
    if r.returncode != 0:
        die(f"ANTSDR ({ANTSDR_IP}) に ping が通りません",
            "USB-C 給電と Ethernet 接続を確認。ホスト側IPは "
            "`ip -br addr` で 192.168.1.100/24 が付いているか確認")
    sock = socket.socket()
    sock.settimeout(3)
    try:
        sock.connect((ANTSDR_IP, IIOD_PORT))
    except OSError as e:
        die(f"ANTSDR の iiod (port {IIOD_PORT}) が応答しません: {e}",
            "ANTSDR の起動完了を待つ（通電から30〜60秒）")
    finally:
        sock.close()
    log(f"ANTSDR {ANTSDR_IP}: ping OK / iiod OK")

    # HackRF
    r = subprocess.run(["hackrf_info"], capture_output=True, text=True)
    if HACKRF_SERIAL not in r.stdout:
        die(f"HackRF (serial {HACKRF_SERIAL}) が見つかりません",
            "USB 接続を確認。`hackrf_info` で認識されるか確認")
    log(f"HackRF {HACKRF_SERIAL}: OK")
    if LINK_MODE == "ota":
        log("OTA モード: 両機にアンテナを装着し、電波暗箱の扉を閉じてください")
        log("  アンテナの偏波（向き）を揃えること。直交すると約20 dB 失います")
    else:
        log("有線モード: 30dB 減衰器が ANTSDR と HackRF の間に入っていることを確認してください")


# ══ Phase 1: 送信データの選択 ═════════════════════════════════════════════

def select_rows(csv_path: Path, per_type: int) -> pd.DataFrame:
    """攻撃の痕跡が対比として見える行を種別ごとに選ぶ。

    NORMAL は desiredSpd が最大の行を選ぶ。NORMAL にも desiredSpd=0 の行が
    多数あるため、0 のものを選ぶと RANDOM_WOM_DELAY と区別がつかなくなる。
    RANDOM_LMA_OFFSET は |LMA - gtLMA| が大きい行を選び、偽装量を明確にする。
    """
    log("--- Phase 1: 送信データの選択 ---")
    df = pd.read_csv(csv_path)
    picks = []

    normal = df[(df.attackType == "NORMAL") & (df.desiredSpd > 0)]
    if len(normal) < per_type:
        die("NORMAL かつ desiredSpd>0 の行が足りません")
    picks.append(normal.nlargest(per_type * 4, "desiredSpd").head(per_type))

    wom = df[df.attackType == "RANDOM_WOM_DELAY"]
    if len(wom) >= per_type:
        picks.append(wom.head(per_type))

    lma = df[df.attackType == "RANDOM_LMA_OFFSET"].copy()
    if len(lma) >= per_type:
        lma["_err"] = (lma.LMA - lma.gtLMA).abs()
        # rcvTime 重複（同一条件の別trip）を除いてから偽装量で選ぶ
        lma = lma.drop_duplicates(subset=["rcvTime", "LMA", "gtLMA"])
        picks.append(lma.nlargest(per_type, "_err").drop(columns=["_err"]))

    sel = pd.concat(picks).reset_index(drop=True)
    log(f"{len(sel)} フレームを選択:")
    for i, row in sel.iterrows():
        log(f"  frame{i+1}: {row.attackType:<18} "
            f"LMA={row.LMA:<8.2f} gtLMA={row.gtLMA:<8.2f} "
            f"desiredSpd={row.desiredSpd}")
    return sel


# ══ Phase 2: OFDM フレーム生成 ════════════════════════════════════════════

def build_one_frame(row: pd.Series, work: Path, idx: int, header: str) -> np.ndarray:
    """1行分の CSV を作り、bridge --mode tx-save で OFDM IQ を1フレーム生成する。

    5フレームまとめて生成するとフレーム間に無音が入らず密着するため、
    後から境界を正確に割り出せない（エネルギーでも STF 自己相関でも不正確）。
    1フレームずつ生成するのが確実。
    """
    csv1 = work / f"row{idx}.csv"
    out = work / f"frame{idx}.cf32"
    csv1.write_text(header + row.to_frame().T.to_csv(index=False, header=False))
    if out.exists():
        out.unlink()

    bridge = subprocess.Popen(
        [sys.executable, str(BRIDGE), "--mode", "tx-save", "--rx-file", str(out)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        subprocess.run([sys.executable, str(TRANSMIT), str(csv1), "--max-rows", "1"],
                       capture_output=True, timeout=60)
        time.sleep(2)
    finally:
        bridge.terminate()
        try:
            bridge.wait(timeout=10)
        except subprocess.TimeoutExpired:
            bridge.kill()

    if not out.exists() or out.stat().st_size == 0:
        die(f"frame{idx} の生成に失敗しました", "bridge / GNU Radio の環境を確認")
    return np.fromfile(out, dtype=np.complex64)


def build_tx_file(sel: pd.DataFrame, work: Path, csv_path: Path,
                  gap_samples: int, rebuild: bool) -> Path:
    tx_file = work / "tx_frames.cf32"
    meta_file = work / "tx_frames.json"
    want = {"n": len(sel), "gap": gap_samples, "rate": TX_RATE,
            "rows": sel.rcvTime.round(5).tolist(),
            "types": sel.attackType.tolist()}

    if tx_file.exists() and meta_file.exists() and not rebuild:
        try:
            if json.loads(meta_file.read_text()) == want:
                log("--- Phase 2: OFDM フレーム生成（キャッシュを再利用） ---")
                return tx_file
        except (OSError, json.JSONDecodeError):
            pass

    log("--- Phase 2: OFDM フレーム生成 ---")
    header = ",".join(pd.read_csv(csv_path, nrows=0).columns) + "\n"
    frames = []
    for i, (_, row) in enumerate(sel.iterrows(), start=1):
        f = build_one_frame(row, work, i, header)
        log(f"  frame{i}/{len(sel)}: {len(f):,} samples ({row.attackType})")
        frames.append(f)

    # 個別フレームを連結するとピークが 1.0 を超えることがあるため正規化してから並べる
    peak = max(float(np.abs(f).max()) for f in frames)
    k = np.float32(PEAK_NORM / peak)
    silence = np.zeros(int(gap_samples), dtype=np.complex64)
    parts = [silence]
    for f in frames:
        parts.append((f * k).astype(np.complex64))
        parts.append(silence)
    out = np.concatenate(parts)
    out.tofile(tx_file)
    meta_file.write_text(json.dumps(want))
    log(f"送信ファイル: {len(out):,} samples = {len(out)/TX_RATE:.2f}s "
        f"@{TX_RATE/1e6:.0f} MSPS (peak {np.abs(out).max():.3f}, "
        f"正規化 x{float(k):.4f})")
    return tx_file


# ══ Phase 3: 周波数校正 ═══════════════════════════════════════════════════

def rf_capture_and_tx(tx_path: Path, rx_path: Path, rx_seconds: float,
                      rx_freq: float) -> None:
    """HackRF で受信を開始し、TX_LEAD_SEC 後に ANTSDR から送信する。"""
    n = int(rx_seconds * RX_RATE)
    rx = subprocess.Popen(
        ["hackrf_transfer", "-r", str(rx_path), "-f", str(int(rx_freq)),
         "-s", str(int(RX_RATE)), "-a", str(RX_AMP), "-l", str(RX_LNA),
         "-g", str(RX_VGA), "-n", str(n), "-d", HACKRF_SERIAL],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(TX_LEAD_SEC)
        tx = subprocess.run(
            [sys.executable, str(ANTSDR_TX), str(tx_path),
             "--samp-rate", str(TX_RATE), "--gain", str(TX_GAIN),
             "--freq", str(int(FREQ))],
            capture_output=True, text=True, timeout=600)
        if "Done" not in tx.stdout:
            log("WARN: 送信が正常終了していない可能性があります")
    finally:
        try:
            rx.wait(timeout=rx_seconds + 60)
        except subprocess.TimeoutExpired:
            rx.kill()


def load_cs8(path: Path) -> np.ndarray:
    raw = np.fromfile(path, dtype=np.int8).astype(np.float32)
    if len(raw) % 2:
        raw = raw[:-1]
    return (raw[0::2] + 1j * raw[1::2]) / 128.0


def calibrate(work: Path, recalibrate: bool) -> float:
    """CW トーンを送って送受のLO周波数差を測り、HackRF の同調周波数を決める。

    ANTSDR と HackRF の基準発振器はそれぞれ誤差を持ち、実測で約 +78 kHz
    (13 ppm) ずれていた。低レート動作では 802.11p の CFO 補正範囲が
    ±fs/32 ≈ ±31 kHz しかないため、この差を HackRF の同調で消さないと復号できない。
    個体差と温度で変わるので毎回測り、結果をキャッシュする。
    """
    cache = work / "calib.json"
    if cache.exists() and not recalibrate:
        try:
            c = json.loads(cache.read_text())
            age_h = (time.time() - c["ts"]) / 3600
            if age_h < CALIB_MAX_AGE_H:
                log(f"--- Phase 3: 周波数校正（キャッシュ: offset "
                    f"{c['offset_hz']/1e3:+.2f} kHz, {age_h:.1f}時間前） ---")
                return float(c["rx_freq"])
        except (OSError, json.JSONDecodeError, KeyError):
            pass

    log("--- Phase 3: 周波数校正 ---")
    tone_hz = 100e3
    cw = work / "calib_cw.cf32"
    t = np.arange(int(6.0 * CAL_TX_RATE)) / CAL_TX_RATE
    (0.5 * np.exp(2j * np.pi * tone_hz * t)).astype(np.complex64).tofile(cw)

    # 校正では送信を先に started させ、過渡出力が収まってから受信する。
    # 受信を先に開始すると TX との重なりが短く、トーンが平均で薄まって
    # DC(LOリーク)に負ける。
    rx = work / "calib_rx.cs8"
    tx = subprocess.Popen(
        [sys.executable, str(ANTSDR_TX), str(cw),
         "--samp-rate", str(TX_RATE), "--gain", str(TX_GAIN),
         "--freq", str(int(FREQ))],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(2.0)
        subprocess.run(
            ["hackrf_transfer", "-r", str(rx), "-f", str(int(FREQ)),
             "-s", str(int(CAL_RX_RATE)), "-a", str(RX_AMP), "-l", str(RX_LNA),
             "-g", str(RX_VGA), "-n", str(int(2.0 * CAL_RX_RATE)),
             "-d", HACKRF_SERIAL],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    finally:
        try:
            tx.wait(timeout=120)
        except subprocess.TimeoutExpired:
            tx.kill()

    x = load_cs8(rx)
    x = x[int(0.2 * CAL_RX_RATE):]
    if np.abs(x).max() < MIN_PEAK_INT8 / 128.0:
        die("校正トーンを受信できません",
            "SMAケーブルと30dB減衰器の結線、ANTSDR の TX ゲインを確認")

    N = 65536
    seg = x[:N * (len(x) // N)].reshape(-1, N)
    w = np.hanning(N)
    P = np.mean(np.abs(np.fft.fftshift(np.fft.fft(seg * w, axis=1), axes=1)) ** 2, axis=0)
    f = np.fft.fftshift(np.fft.fftfreq(N, 1 / CAL_RX_RATE))

    # HackRF は DC に強い LO リークを出すので中心付近を除外し、
    # 送信位置の近傍だけを探す。これをやらないと DC をトーンと誤認する。
    mask = (np.abs(f) > 20e3) & (np.abs(f - tone_hz) < 400e3)
    P_db = 10 * np.log10(P + 1e-30)
    idx = int(np.argmax(np.where(mask, P_db, -np.inf)))
    observed = float(f[idx])
    prominence = float(P_db[idx] - np.median(P_db[mask]))
    if prominence < 10.0:
        die(f"校正トーンを判別できません (突出 {prominence:.1f} dB)",
            "結線・減衰器・TXゲインを確認。--recalibrate で再試行")
    log(f"トーン突出 {prominence:.1f} dB")

    offset = observed - tone_hz          # 送信した位置からのずれ
    rx_freq = FREQ + offset

    log(f"トーン送信位置 {tone_hz/1e3:+.1f} kHz → 受信位置 {observed/1e3:+.2f} kHz")
    log(f"周波数ずれ {offset/1e3:+.2f} kHz ({offset/FREQ*1e6:+.1f} ppm) "
        f"→ HackRF 同調 {rx_freq/1e6:.4f} MHz")
    if abs(offset) > 400e3:
        die(f"周波数ずれが大きすぎます ({offset/1e3:+.1f} kHz)",
            "トーン以外の信号を拾っている可能性。結線と減衰器を確認")

    cache.write_text(json.dumps({"ts": time.time(), "offset_hz": offset,
                                 "rx_freq": rx_freq}))
    return rx_freq


# ══ Phase 4: RF 送受信とレベル確認 ════════════════════════════════════════

def check_level(rx_path: Path) -> None:
    raw = np.fromfile(rx_path, dtype=np.int8)
    peak = int(np.abs(raw.astype(np.int16)).max())
    clip_pct = float(np.mean(np.abs(raw.astype(np.int16)) >= 127) * 100)
    x = load_cs8(rx_path)
    rms = 10 * np.log10(np.mean(np.abs(x) ** 2) + 1e-20)
    log(f"受信レベル: RMS {rms:.1f} dBFS  int8ピーク {peak}/127  クリップ {clip_pct:.3f}%")

    if peak < MIN_PEAK_INT8:
        die("信号が検出できません",
            "SMAケーブルの結線を確認。ANTSDR TX ゲインが 0 になっていないか確認")
    if clip_pct > CLIP_ABORT_PCT:
        hint = ("アンテナの距離を離すか --rx-lna / --rx-vga を下げてください"
                if LINK_MODE == "ota" else
                "30dB 減衰器が入っていない可能性があります。結線を確認してください")
        die(f"受信が飽和しています（クリップ {clip_pct:.2f}%）",
            f"HackRF を保護するため中断しました。{hint}")


# ══ Phase 5: 復号と結果表示 ═══════════════════════════════════════════════

def _bridge_decode(cf32: Path, pcap: Path, logf: Path, budget_floor: float = 90.0) -> bool:
    """cf32 ファイルを 1 回ぶんデコードし pcap とログを書く。完了したら True。

    bridge の decode モードは終了しきらないことがある:
      - 1 フレームも復号できないとアイドル終了の判定 (rx_n>0 前提) に入らない
      - 入ったとしても tb.stop()/tb.wait() でハングし ZMQ ポートを掴んだまま残る
    どちらの場合もプロセスの終了は待たず、ログの完了マーカーを見て切り上げる。
    """
    kill_stale_bridges()
    budget = max(budget_floor, os.path.getsize(cf32) / 8 / TX_RATE * 4 + 45)
    done_re = re.compile(r"scheduler stalled|DONE\. RX_decoded=")
    fh = open(logf, "w")
    proc = subprocess.Popen([sys.executable, str(BRIDGE), "--mode", "decode",
                             "--rx-file", str(cf32), "--samp-rate", str(TX_RATE),
                             "--pcap", str(pcap)],
                            stdout=fh, stderr=subprocess.STDOUT)
    t_start = time.time()
    finished = False
    try:
        while time.time() - t_start < budget:
            if proc.poll() is not None:
                finished = True
                break
            try:
                if done_re.search(logf.read_text(errors="replace")):
                    finished = True
                    break
            except OSError:
                pass
            time.sleep(1.0)
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
        fh.close()
    kill_stale_bridges()
    return finished


def decode(rx_path: Path, work: Path, skip_sec: float, run_tag: str = "",
           window_sec: float = 0.0) -> list:
    log("--- Phase 5: 復号 ---")
    cf32 = work / "rx_decim.cf32"
    r = subprocess.run(
        [sys.executable, str(RX_CONV), str(rx_path), str(cf32),
         "--in-rate", str(RX_RATE), "--out-rate", str(TX_RATE),
         "--skip-sec", str(skip_sec)],
        capture_output=True, text=True)
    if r.returncode != 0:
        die(f"IQ 変換に失敗しました:\n{r.stdout}\n{r.stderr}")
    for line in r.stdout.splitlines():
        log("  " + line.replace("[rx_conv] ", ""))

    # 窓分割デコード（間欠/ランダム妨害の部分的な効きを見えるようにする）。
    if window_sec and window_sec > 0:
        return decode_windowed(cf32, work, skip_sec, run_tag, window_sec)

    # 従来どおりの一括デコード。
    logf = work / "decode.log"
    # 同じ作業フォルダで計測を繰り返しても上書きしないよう、時刻タグを付ける。
    pcap = work / (f"capture_{run_tag}.pcap" if run_tag else "capture.pcap")
    finished = _bridge_decode(cf32, pcap, logf)
    if not finished:
        log("WARN: 復号が制限時間内に完了マーカーを出しませんでした")
    if pcap.exists() and pcap.stat().st_size > 0:
        log(f"  PCAP 出力: {pcap}")
    return parse_decoded(logf)


def decode_windowed(cf32: Path, work: Path, skip_sec: float, run_tag: str,
                    window_sec: float) -> list:
    """cf32 を時間窓に区切り、窓ごとに独立したデコーダで復号する。

    一括デコードでは、途中に強い妨害が1回入るとデコーダ(GNU Radio の
    802.11p 受信)の同期・AGC が崩れ、その後の妨害していない区間のフレームまで
    巻き添えで復号失敗する（前回 periodic/random が 0/90 になった主因）。
    窓ごとにプロセスを立て直せば同期崩れは窓内に閉じ込められ、妨害していない
    窓のフレームは残る。窓ごとの復号数を windows_<時刻>.csv に出力し、
    「妨害スロットに受信が落ち込む」部分的な効きを可視化する素材にする。

    注意: 窓境界をまたぐフレームは取りこぼし得る（窓を妨害スロット5秒より
    十分大きく取るか、細かく見たいときは逆に小さくして窓数で補う）。窓の絶対
    時刻は skip_sec=0 を受信開始とする相対秒。攻撃側 jammer events.csv(epoch秒)
    との突き合わせは meta.json の start_epoch を基準にする。
    """
    import csv as _csv
    tag = run_tag or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    BYTES_PER_SAMPLE = 8  # complex64 (float32 × 2)
    total_samples = os.path.getsize(cf32) // BYTES_PER_SAMPLE
    win_samples = max(1, int(round(window_sec * TX_RATE)))
    n_win = (total_samples + win_samples - 1) // win_samples
    log(f"--- 窓分割デコード: 窓長 {window_sec:.2f}s × {n_win} 窓 "
        f"(全{total_samples/TX_RATE:.1f}s) ---")

    wdir = work / f"windows_{tag}"
    wdir.mkdir(exist_ok=True)
    all_frames: list = []
    rows: list = []
    with open(cf32, "rb") as src:
        for i in range(n_win):
            src.seek(i * win_samples * BYTES_PER_SAMPLE)
            chunk = src.read(win_samples * BYTES_PER_SAMPLE)
            if not chunk:
                break
            cpath = wdir / f"win_{i:03d}.cf32"
            lpath = wdir / f"win_{i:03d}.log"
            ppath = wdir / f"win_{i:03d}.pcap"
            cpath.write_bytes(chunk)
            _bridge_decode(cpath, ppath, lpath, budget_floor=30.0)
            frames = parse_decoded(lpath)
            t0 = skip_sec + i * window_sec
            t1 = t0 + window_sec
            for fr in frames:
                fr = dict(fr)
                fr["decodeWindow"] = i
                fr["winStartSec"] = round(t0, 3)
                all_frames.append(fr)
            rows.append((i, round(t0, 3), round(t1, 3), len(frames)))
            log(f"  窓 {i:03d}  {t0:6.1f}-{t1:6.1f}s : 復号 {len(frames)} 件")
            # IQ スライスは大きいので消す（ログと pcap は残す）。
            try:
                cpath.unlink()
            except OSError:
                pass

    wcsv = work / f"windows_{tag}.csv"
    with open(wcsv, "w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["window_index", "t_start_s", "t_end_s", "n_decoded"])
        w.writerows(rows)
    log(f"窓ごとの復号数を保存: {wcsv}（{len(rows)} 窓, 合計 {len(all_frames)} 件）")
    return all_frames


def parse_decoded(logf: Path) -> list:
    """復号ログから FCS を通ったフレームのペイロードだけを取り出す。

    デコーダは同一フレームを二重に同期することがあり、その場合 2 回目は
    FCS で落ちる。ペイロードの表示自体は FCS 失敗時にも行われるため、
    "received complete frame" ごとのブロックに分け、そのブロックに
    decode_mac の成功ログがあるものだけを数える。
    """
    text = logf.read_text(errors="replace")
    blocks = text.split("received complete frame")[1:]
    out = []
    for b in blocks:
        if "decode_mac :info" not in b.split("received complete frame")[0]:
            continue
        m = re.search(r'\{"wsuID".*?\}', b)
        if not m:
            continue
        try:
            out.append(json.loads(m.group(0)))
        except json.JSONDecodeError:
            continue
    return out


def save_received_csv(got: list, work, run_tag: str = "") -> "object":
    """復号で得た受信フレーム(辞書リスト)を CSV に保存する。"""
    # 同じ作業フォルダで計測を繰り返しても上書きしないよう、時刻タグを付ける。
    path = work / (f"received_{run_tag}.csv" if run_tag else "received.csv")
    if got:
        pd.DataFrame(got).to_csv(path, index=False, encoding="utf-8")
    else:
        path.write_text("", encoding="utf-8")
    return path


def report(sel: pd.DataFrame, got: list) -> int:
    n_tx, n_rx = len(sel), len(got)
    if LINK_MODE == "ota":
        title = "CBTC 802.11p RFリンク（電波暗箱 OTA）"
        path = "ANTSDR E200 → アンテナ 〜空間〜 アンテナ → HackRF One"
    else:
        title = "CBTC 802.11p RFリンク（有線）"
        path = "ANTSDR E200 → 30dB ATT → HackRF One"
    print()
    print("=" * 74)
    print(f"  {title}")
    print(f"  {path}")
    print(f"  {FREQ/1e9:.3f} GHz / BPSK 1/2 / {TX_RATE/1e6:.0f} MSPS "
          f"/ HackRF LNA={RX_LNA} VGA={RX_VGA}")
    print("=" * 74)
    print(f"  送信 {n_tx} フレーム → 受信復号 {n_rx} フレーム "
          f"({'全フレーム FCS PASS' if n_rx >= n_tx else 'FCS PASS 不足'})")
    print()
    print(f"  {'#':<3} {'attackType':<18} {'LMA':>9} {'gtLMA':>9} {'spd':>4}  判定")
    print("  " + "-" * 70)

    for i, row in enumerate(got, start=1):
        atk = str(row.get("attackType", "?"))
        lma = float(row.get("LMA", 0))
        gt = float(row.get("gtLMA", 0))
        spd = float(row.get("desiredSpd", 0))
        marks = []
        if abs(lma - gt) > 1e-6:
            marks.append(f"LMA偽装 {lma-gt:+.1f}m")
        if spd == 0:
            marks.append("速度指示0")
        verdict = " / ".join(marks) if marks else "正常"
        print(f"  {i:<3} {atk:<18} {lma:>9.2f} {gt:>9.2f} {spd:>4.0f}  {verdict}")

    print()
    if n_rx >= n_tx:
        print("  読み取れること:")
        print("   - RANDOM_LMA_OFFSET は LMA != gtLMA → 走行許可(MA)が偽装されている")
        print("   - RANDOM_WOM_DELAY は desiredSpd=0 固定 → 停止指示の偽装")
        print("   - NORMAL は LMA == gtLMA かつ desiredSpd>0 → 正常")
        print()
        print(f"  ** すべて実際の {FREQ/1e9:.3f} GHz 電波を経由して復号した結果です **")
    print("=" * 74)
    return 0 if n_rx >= n_tx else 1


# ══ main ══════════════════════════════════════════════════════════════════

def main() -> None:
    global LINK_MODE, RX_LNA, RX_VGA, TX_RATE, RX_RATE, FREQ
    ap = argparse.ArgumentParser(
        description="TrainSec CBTC データを 802.11p RFリンクで送受信する",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="womFile.csv のパス")
    ap.add_argument("--per-type", type=int, default=3,
                    help="攻撃種別ごとの送信フレーム数 (default: 3 → 計9フレーム)")
    ap.add_argument("--work", type=Path, default=Path("/tmp/cbtc_rf"),
                    help="作業ディレクトリ (default: /tmp/cbtc_rf)")
    ap.add_argument("--gap-samples", type=int, default=GAP_SAMPLES,
                    help=f"フレーム間の無音サンプル数 (default: {GAP_SAMPLES})")
    ap.add_argument("--tx-rate", type=float, default=TX_RATE,
                    help=f"ANTSDR 送出レート Hz (default: {TX_RATE:.0f}). "
                         "実測上限は約 6e6。4e6 以下を推奨")
    ap.add_argument("--freq", type=float, default=FREQ,
                    help=f"搬送波周波数 Hz (既定 {FREQ:.3e}=2.4GHz帯 / 従来の5.89GHzは 5.89e9)")
    ap.add_argument("--calibrate", choices=["auto", "always", "never"], default="auto",
                    help="周波数校正。auto=CFO補正範囲が足りていれば省く(既定) / "
                         "always=常に行う / never=行わない")
    ap.add_argument("--link", choices=["wired", "ota"], default="wired",
                    help="wired=SMA直結+30dB ATT / ota=電波暗箱内アンテナ送受信 "
                         "(default: wired)")
    ap.add_argument("--rx-lna", type=int, default=None,
                    help=f"HackRF LNA ゲイン dB (既定: 有線 {RX_LNA} / OTA {OTA_LNA})")
    ap.add_argument("--rx-vga", type=int, default=None,
                    help=f"HackRF VGA ゲイン dB (既定: 有線 {RX_VGA} / OTA {OTA_VGA})")
    ap.add_argument("--rebuild", action="store_true", help="OFDM フレームを作り直す")
    ap.add_argument("--recalibrate", action="store_true", help="周波数校正をやり直す")
    ap.add_argument("--decode-window", type=float, default=0.0,
                    help="0より大きいと受信を指定秒の窓に区切って窓ごとに独立復号する。"
                         "途中の強い妨害でデコーダ同期が崩れても窓内に閉じ込め、"
                         "妨害していない窓のフレームが巻き添えで落ちるのを防ぐ"
                         "（間欠/ランダム妨害の『部分的な効き』を見えるようにする）。"
                         "妨害スロット5秒に合わせるなら 5、細かく見るなら 1〜2 を推奨。"
                         "0（既定）は従来どおり一括復号。")
    args = ap.parse_args()

    FREQ = args.freq
    LINK_MODE = args.link
    if LINK_MODE == "ota":
        RX_LNA, RX_VGA = OTA_LNA, OTA_VGA
    if args.rx_lna is not None:
        RX_LNA = args.rx_lna
    if args.rx_vga is not None:
        RX_VGA = args.rx_vga

    # HackRF は TX の2倍で受けて整数間引きする。HackRF の許容は 2〜20 MSPS。
    TX_RATE = args.tx_rate
    RX_RATE = TX_RATE * 2
    if not 2e6 <= RX_RATE <= 20e6:
        die(f"--tx-rate {TX_RATE/1e6:.2f} MSPS は扱えません "
            f"(HackRF 受信が {RX_RATE/1e6:.2f} MSPS になる)",
            "1e6 〜 10e6 の範囲で指定してください（送出の実測上限は約 6e6）")
    if TX_RATE > 6e6:
        log(f"WARN: --tx-rate {TX_RATE/1e6:.1f} MSPS は実測上限(約6 MSPS)を超えています。"
            "underrun で復号できない可能性があります")

    # 802.11p の CFO 自動補正範囲 ±fs/32 が実測の周波数ずれ(+78〜84 kHz)を
    # 十分上回っていれば、校正を省いても復号できる（4 MSPS で実証済み）。
    cfo_range = TX_RATE / 32
    cfo_ok = cfo_range >= CFO_SAFE_HZ
    log(f"送出 {TX_RATE/1e6:.2f} MSPS / 受信 {RX_RATE/1e6:.2f} MSPS / "
        f"CFO 自動補正範囲 ±{cfo_range/1e3:.0f} kHz"
        f"{'（校正不要）' if cfo_ok else '（校正が必要）'}")
    if args.calibrate == "never" and not cfo_ok:
        die(f"--calibrate never はこのレートでは危険です "
            f"(補正範囲 ±{cfo_range/1e3:.0f} kHz)",
            f"実測の周波数ずれは +78〜84 kHz。"
            f"--tx-rate {CFO_SAFE_HZ*32/1e6:.1f}e6 以上で使ってください")
    do_calib = args.calibrate == "always" or (args.calibrate == "auto" and not cfo_ok)

    csv_path = args.csv.resolve()
    if not csv_path.exists():
        die(f"CSV が見つかりません: {csv_path}")
    args.work.mkdir(parents=True, exist_ok=True)

    # --- 計測1回ぶんの記録をまとめる。run_tag は実時刻。別PCと突き合わせやすいよう
    #     画面に出る全文を run_<時刻>.log に残し、条件と開始/終了時刻を meta.json に残す。
    global _LOGFH
    run_tag = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = args.work / f"run_{run_tag}.log"
    meta_path = args.work / f"run_{run_tag}_meta.json"
    try:
        _LOGFH = open(log_path, "w", encoding="utf-8")
        sys.stdout = _Tee(sys.__stdout__, _LOGFH)
        sys.stderr = _Tee(sys.__stderr__, _LOGFH)
    except Exception:
        _LOGFH = None

    t0 = time.time()
    start_iso = _ts()
    log(f"===== 計測開始 {start_iso} / host={socket.gethostname()} =====")
    log(f"周波数 {FREQ/1e9:.4f} GHz / link={LINK_MODE} / LNA={RX_LNA} VGA={RX_VGA} "
        f"/ per-type={args.per_type} / tx-rate={TX_RATE/1e6:.2f} MSPS")
    log(f"ログ: {log_path}")
    preflight()
    sel = select_rows(csv_path, args.per_type)
    tx_file = build_tx_file(sel, args.work, csv_path, args.gap_samples, args.rebuild)
    if do_calib:
        rx_freq = calibrate(args.work, args.recalibrate)
    else:
        log("--- Phase 3: 周波数校正（省略。802.11p の CFO 自動補正に任せる） ---")
        rx_freq = FREQ

    log("--- Phase 4: RF 送受信 ---")
    tx_sec = os.path.getsize(tx_file) / 8 / TX_RATE
    rx_sec = TX_LEAD_SEC + tx_sec + RX_MARGIN_SEC
    log(f"送信 {tx_sec:.2f}s / 受信 {rx_sec:.2f}s "
        f"(HackRF {rx_freq/1e6:.4f} MHz, LNA={RX_LNA} VGA={RX_VGA})")
    rx_file = args.work / "rx.cs8"
    rf_capture_and_tx(tx_file, rx_file, rx_sec, rx_freq)
    check_level(rx_file)

    # TX 活性化直後の過渡出力（データより約9 dB 強い）を含む先頭を捨てる。
    # 先頭の無音ギャップの途中までで切れば、1フレーム目は必ず残る。
    skip = TX_LEAD_SEC + (args.gap_samples / TX_RATE) * 0.5
    got = decode(rx_file, args.work, skip, run_tag, args.decode_window)

    rx_csv = save_received_csv(got, args.work, run_tag)
    log(f"受信フレームをCSV保存: {rx_csv} ({len(got)} 行)")

    rc = report(sel, got)
    log(f"所要時間 {time.time()-t0:.1f}s / 作業ディレクトリ {args.work}")

    # 計測1回ぶんの条件と結果を meta.json に残す（開始/終了の実時刻・エポック秒も入れる。
    # 攻撃側 jammer_events.csv とこのエポック秒で時刻を突き合わせる）。
    meta = {
        "host": socket.gethostname(),
        "start_iso": start_iso,
        "end_iso": _ts(),
        "start_epoch": t0,
        "end_epoch": time.time(),
        "freq_hz": FREQ,
        "link_mode": LINK_MODE,
        "rx_lna": RX_LNA,
        "rx_vga": RX_VGA,
        "tx_rate_hz": TX_RATE,
        "rx_rate_hz": RX_RATE,
        "per_type": args.per_type,
        "n_tx": len(sel),
        "n_rx": len(got),
        "csv": str(csv_path),
        "work": str(args.work),
        "decode_window_sec": args.decode_window,
        "pcap": (str(args.work / f"windows_{run_tag}")
                 if args.decode_window and args.decode_window > 0
                 else str(args.work / f"capture_{run_tag}.pcap")),
        "windows_csv": (str(args.work / f"windows_{run_tag}.csv")
                        if args.decode_window and args.decode_window > 0 else ""),
        "received_csv": str(rx_csv),
        "log": str(log_path),
    }
    try:
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        log(f"条件メモ: {meta_path}")
    except Exception as e:
        log(f"WARN: meta.json を書けませんでした: {e}")
    if _LOGFH is not None:
        _LOGFH.flush()
    sys.exit(rc)


if __name__ == "__main__":
    main()
