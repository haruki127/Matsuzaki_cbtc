#!/usr/bin/env python3
"""
antsdr_tx.py — CF32 IQ ファイルを ANTSDR TX から送出する

使い方:
  python3 antsdr_tx.py <iq_file.cf32> [--repeat N] [--gain dB]

wifi_zmq_bridge.py --mode tx-save で生成した CF32 ファイルを
SoapySDR PlutoSDR ドライバ経由で ANTSDR TX1A から送出する。

bridge capture-rx と同時に使用する想定:
  # ターミナル 1: ANTSDR RX キャプチャ
  python3 wifi_zmq_bridge.py --mode capture-rx --rx-file /tmp/cap.cf32
  # ターミナル 2: ANTSDR TX 送出
  python3 antsdr_tx.py /tmp/ofdm_frames.cf32 --repeat 1
"""

import argparse
import sys
import time
import numpy as np

try:
    import SoapySDR
    from SoapySDR import SOAPY_SDR_TX, SOAPY_SDR_CF32
except ImportError:
    print("[antsdr_tx] ERROR: SoapySDR not installed. Run: pip install SoapySDR")
    sys.exit(1)

# ── デフォルト設定 (wifi_zmq_bridge.py と共通) ─────────────────────────────
ANTSDR_URI  = "ip:192.168.1.10"
FREQ        = 2.412e9     # Hz
SAMP_RATE   = 10e6       # Sa/s
TX_GAIN     = 89         # SoapySDR TX gain (89=max output, 0=min output)
MTU         = 65536      # samples per SoapySDR write (大きいほどUSB-Ethernet RTTの影響を受けにくい)

def tx_cf32_file(iq_path: str, repeat: int, gain_db: float, uri: str, samp_rate: float = SAMP_RATE, freq: float = FREQ) -> None:
    print(f"[antsdr_tx] Loading: {iq_path}")
    data = np.fromfile(iq_path, dtype=np.complex64)
    if len(data) == 0:
        print("[antsdr_tx] ERROR: empty file")
        sys.exit(1)

    duration_s = len(data) / samp_rate
    print(f"[antsdr_tx] Samples: {len(data):,}  Duration: {duration_s:.3f}s  "
          f"Repeat: {repeat}x")
    print(f"[antsdr_tx] Opening ANTSDR: uri={uri}, freq={freq/1e9:.3f} GHz, "
          f"rate={samp_rate/1e6:.3f} MSPS, gain={gain_db} dB")

    sdr = SoapySDR.Device({"driver": "plutosdr", "uri": uri})
    sdr.setSampleRate(SOAPY_SDR_TX, 0, samp_rate)
    sdr.setFrequency(SOAPY_SDR_TX, 0, freq)
    sdr.setGain(SOAPY_SDR_TX, 0, gain_db)
    sdr.setBandwidth(SOAPY_SDR_TX, 0, samp_rate)

    tx_stream = sdr.setupStream(SOAPY_SDR_TX, SOAPY_SDR_CF32)
    sdr.activateStream(tx_stream)

    print("[antsdr_tx] TX stream active. Sending...", flush=True)
    t_start = time.time()

    for rep in range(repeat):
        offset = 0
        while offset < len(data):
            chunk = data[offset: offset + MTU]
            sr = sdr.writeStream(tx_stream, [chunk], len(chunk), timeoutUs=1_000_000)
            if sr.ret < 0:
                print(f"[antsdr_tx] writeStream error: {sr.ret}", flush=True)
            elif sr.ret < len(chunk):
                print(f"[antsdr_tx] WARN: partial write {sr.ret}/{len(chunk)}", flush=True)
            offset += sr.ret if sr.ret > 0 else len(chunk)

        elapsed = time.time() - t_start
        print(f"[antsdr_tx] rep {rep+1}/{repeat} done  ({elapsed:.2f}s elapsed)", flush=True)

    sdr.deactivateStream(tx_stream)
    sdr.closeStream(tx_stream)
    del sdr
    print(f"[antsdr_tx] Done. Total time: {time.time() - t_start:.2f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(
        description="CF32 IQ ファイルを ANTSDR TX1A から送出"
    )
    parser.add_argument("iq_file", help="CF32 IQ ファイルパス (wifi_zmq_bridge --mode tx-save の出力)")
    parser.add_argument("--repeat", type=int, default=1,
                        help="送出回数 (default: 1)")
    parser.add_argument("--gain", type=float, default=TX_GAIN,
                        help=f"SoapySDR TX gain (0=min/muted, 89=max output, default: {TX_GAIN})")
    parser.add_argument("--uri", default=ANTSDR_URI,
                        help=f"ANTSDR URI (default: {ANTSDR_URI})")
    parser.add_argument("--samp-rate", type=float, default=SAMP_RATE,
                        help=f"Sample rate Hz (default: {SAMP_RATE:.0f}). Use 1e6 to avoid TX underrun over USB-Ethernet.")
    parser.add_argument("--freq", type=float, default=FREQ,
                        help=f"搬送波周波数 Hz (default: {FREQ:.3e})")
    args = parser.parse_args()

    tx_cf32_file(args.iq_file, args.repeat, args.gain, args.uri, args.samp_rate, args.freq)


if __name__ == "__main__":
    main()
