#!/usr/bin/env python3
"""
receive.py — wifi_zmq_bridge.py → ZMQ PULL → tmp_received_batch_*.csv → POST /detect

起動順序:
  1. python3 sdr/wifi_zmq_bridge.py   (ZMQ ポート 5556 を BIND)
  2. python3 sdr/receive.py           (このスクリプト)
  3. python3 sdr/transmit.py

ZMQ:
  PULL ソケット、CONNECT tcp://127.0.0.1:5556
  (wifi_zmq_bridge.py の ZMQ Message Sink が BIND; このスクリプトは CONNECT)

バッチ処理:
  デコード済みフレームを tmp_received_batch_NNN.csv に蓄積。
  --batch-size 行溜まったら POST /detect。
  SIGTERM / Ctrl+C 時は残余バッチを自動フラッシュしてから終了。

エラー処理:
  - デコード失敗フレーム: sdr/dead-letter.log に追記してスキップ
  - /detect 疎通失敗: 最大 3 回リトライ後にスキップ
"""

import argparse
import csv
import os
import signal
import sys
import time

import pmt
import requests
import zmq

sys.path.insert(0, os.path.dirname(__file__))
from packet_format import decode

# 802.11 データフレームの MAC ヘッダー長 (FC+Dur+Addr1+Addr2+Addr3+SeqCtrl)
_MAC_HEADER_LEN = 24


def _extract_json_bytes(data: bytes) -> bytes:
    """
    ZMQ で受信したバイト列から JSON バイトを取り出す。

    RF パス (wifi_zmq_bridge.py 経由):
      PMT pair (rf_metadata_dict, u8vector_psdu) → car に "loopback" キーなし → psdu[24:] = JSON bytes

    ソフトウェアループバック (test_zmq_loopback.py 経由, transmit.py 送信後):
      PMT pair (dict{"loopback":true}, u8vector_json) → car に "loopback" キーあり → psdu = JSON bytes

    フォールバック: 生 JSON bytes (後方互換)
    """
    try:
        msg = pmt.deserialize_str(data)
        if pmt.is_pair(msg):
            meta = pmt.car(msg)
            psdu = bytes(pmt.u8vector_elements(pmt.cdr(msg)))
            # transmit.py (loopback path) tags car with "loopback" → no MAC header to strip
            # RF path (decode_mac output) has RF metadata → strip 24-byte 802.11 MAC header
            if pmt.is_dict(meta) and pmt.dict_has_key(meta, pmt.intern("loopback")):
                return psdu
            return psdu[_MAC_HEADER_LEN:]
        elif pmt.is_u8vector(msg):
            return bytes(pmt.u8vector_elements(msg))
        else:
            raise ValueError(f"Unknown PMT type: {pmt.write_string(msg)}")
    except Exception:
        return data

ZMQ_RX_ADDR = "tcp://127.0.0.1:5556"
DETECT_URL = "http://localhost:8000/detect"
DEFAULT_BATCH_SIZE = 500
DEAD_LETTER_LOG = os.path.join(os.path.dirname(__file__), "dead-letter.log")

# tmp_received.csv のスキーマ (womFile.csv と同じ列名)
# WOM_FEATURES = [delay, lma_error, rssi] は rcvTime/sendTime/LMA/gtLMA/rssi から計算される。
# 送信していないフィールド (tripID, wsuPosx 等) は 0 / 空文字で埋める。
CSV_SCHEMA = [
    "tripID", "rcvTime", "sendTime", "wsuID", "wsuPosx",
    "trainID", "LMA", "gtLMA", "applyEB", "adjustSpd",
    "desiredSpd", "rssi", "attackType",
]


def _payload_to_row(payload: dict) -> dict:
    """受信ペイロード dict → CSV 1行分の dict（非送信フィールドはデフォルト値）"""
    return {
        "tripID":    0,
        "rcvTime":   payload["rcvTime"],
        "sendTime":  payload["sendTime"],
        "wsuID":     payload["wsuID"],
        "wsuPosx":   0.0,
        "trainID":   "",
        "LMA":       payload["LMA"],
        "gtLMA":     payload["gtLMA"],
        "applyEB":   0,
        "adjustSpd": 0,
        "desiredSpd": payload["desiredSpd"],
        "rssi":      payload["rssi"],
        "attackType": payload["attackType"],
    }


def _open_batch_csv(batch_num: int, out_dir: str):
    """バッチ番号に対応する CSV ファイルを開いて (path, writer, file) を返す"""
    path = os.path.join(out_dir, f"tmp_received_batch_{batch_num:03d}.csv")
    f = open(path, "w", newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fieldnames=CSV_SCHEMA)
    writer.writeheader()
    return path, writer, f


def _post_detect(csv_path: str, n_rows: int, detect_url: str) -> None:
    """tmp_received_batch_*.csv を /detect に POST。最大 3 回リトライ。"""
    for attempt in range(1, 4):
        try:
            resp = requests.post(
                detect_url,
                json={"wom_csv": csv_path, "max_rows": n_rows},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            anomalies = data["summary"]["wom_anomalies"]
            print(
                f"[receive] /detect OK: {n_rows} rows, {anomalies} anomalies "
                f"({os.path.basename(csv_path)})",
                flush=True,
            )
            for alert in data["wom_alerts"]:
                if alert["anomaly"]:
                    print(
                        f"  [ALERT] row={alert['row_id']} {alert['attack_type_hint']} "
                        f"score={alert['anomaly_score']:.3f} | {alert['explanation']}",
                        flush=True,
                    )
            return
        except Exception as exc:
            print(f"[receive] /detect attempt {attempt}/3 failed: {exc}", flush=True)
            time.sleep(1)

    print(f"[receive] /detect failed after 3 retries. Skipping {csv_path}.", flush=True)


def main():
    parser = argparse.ArgumentParser(
        description="802.11p RX → tmp_received_batch_*.csv → POST /detect"
    )
    parser.add_argument(
        "--out-dir",
        default=os.path.dirname(__file__) or ".",
        help="tmp_received_batch_*.csv の出力ディレクトリ",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"バッチサイズ (default: {DEFAULT_BATCH_SIZE})",
    )
    parser.add_argument(
        "--detect-url",
        default=DETECT_URL,
        help=f"ml-detector の /detect URL (default: {DETECT_URL})",
    )
    args = parser.parse_args()

    # ── 状態変数 ──────────────────────────────────────────────────────────
    batch: list = []
    batch_num: int = 0
    csv_path, writer, csv_file = _open_batch_csv(batch_num, args.out_dir)

    ctx = zmq.Context()
    sock = ctx.socket(zmq.PULL)
    sock.connect(ZMQ_RX_ADDR)

    # ── SIGTERM / Ctrl+C ハンドラ: 残余バッチをフラッシュして終了 ──────────
    def _shutdown(signum, frame):
        print("\n[receive] Shutdown: flushing remaining batch...", flush=True)
        try:
            csv_file.flush()
            csv_file.close()
        except Exception:
            pass
        if batch:
            _post_detect(csv_path, len(batch), args.detect_url)
        sock.close()
        ctx.term()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    print(f"[receive] Listening on {ZMQ_RX_ADDR}")
    print(f"[receive] batch_size={args.batch_size}, out_dir={args.out_dir}")
    print(f"[receive] detect_url={args.detect_url}")

    while True:
        try:
            data = sock.recv(flags=zmq.NOBLOCK)
        except zmq.error.Again:
            time.sleep(0.001)
            continue

        try:
            payload = decode(_extract_json_bytes(data))
        except ValueError as exc:
            with open(DEAD_LETTER_LOG, "a", encoding="utf-8") as dl:
                dl.write(f"{time.time():.3f} decode_error: {exc} raw={data[:80]!r}\n")
            continue

        row = _payload_to_row(payload)
        writer.writerow(row)
        batch.append(row)

        if len(batch) >= args.batch_size:
            csv_file.flush()
            csv_file.close()
            _post_detect(csv_path, len(batch), args.detect_url)
            batch = []
            batch_num += 1
            csv_path, writer, csv_file = _open_batch_csv(batch_num, args.out_dir)


if __name__ == "__main__":
    main()
