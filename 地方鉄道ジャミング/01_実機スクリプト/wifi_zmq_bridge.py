#!/usr/bin/env python3
"""
wifi_zmq_bridge.py — GNU Radio 3.8 + gr-ieee802-11 (maint-3.8) ZMQ Bridge
                     for CBTC SDR Testbed

TX path:  transmit.py (PUSH, BIND 5555)
            → ZMQ pull_msg_source (PULL, CONNECT 5555)
            → ieee802_11.mac → ieee802_11.mapper
            → digital.packet_headergenerator_bb + ieee802_11.chunks_to_symbols
            → blocks.tagged_stream_mux
            → digital.ofdm_carrier_allocator_cvc → fft_vcc (IFFT)
            → digital.ofdm_cyclic_prefixer → scale
            → HackRF One #0 (TX, 2.412 GHz, 10 MHz, gain 20 dB)

RX path:  HackRF One #1 (RX, 2.412 GHz, 10 MHz, gain 30 dB)
            → Schmidl&Cox preamble detector
              (delay + conjugate + multiply + moving_average + divide)
            → ieee802_11.sync_short (3 stream inputs)
            → ieee802_11.sync_long → stream_to_vector → fft_vcc
            → ieee802_11.frame_equalizer → ieee802_11.decode_mac
            → ZMQ push_msg_sink (PUSH, BIND 5556)
            → receive.py (PULL, CONNECT 5556)

2-phase capture/decode:
  --mode capture : HackRF RX → raw IQ file (no USB real-time decode constraint)
  --mode decode  : file_source + throttle → full 802.11p decode chain → ZMQ
  --mode normal  : (default) TX + RX with HackRF hardware

Hardware:
  HackRF #0 (TX) と HackRF #1 (RX) を SMA ケーブル + 30 dB インラインアッテネーターで直結。

必須パッケージ:
  sudo apt install gnuradio hackrf gr-osmosdr python3-zmq
  gr-ieee802-11 maint-3.8 ブランチ (cmake ビルド):
    cd ~/gr-ieee802-11 && git checkout maint-3.8
    mkdir build && cd build && cmake .. && make -j4 && sudo make install && sudo ldconfig

起動順序:
  1. python3 sdr/wifi_zmq_bridge.py   ← このスクリプト (最初)
  2. python3 sdr/receive.py
  3. python3 sdr/transmit.py
"""

from gnuradio import gr, blocks, fft as gr_fft, digital
from gnuradio import zeromq
from gnuradio import filter as gr_filter
import ieee802_11
import osmosdr
import sys

# ── パラメータ ───────────────────────────────────────────────────────────
FREQ       = 2.412e9   # Hz  (IEEE 2.4GHz帯 ch1（日本CBTC）)
SAMP_RATE  = 10e6     # Sa/s (802.11p: 10 MHz チャネル)

# ── SDR ハードウェア設定 ─────────────────────────────────────────────────
# ANTSDR-AD9361-With-CASE-01 (MicroPhase, AD9364, 70MHz-6GHz, 12-bit ADC)
# 接続: Ethernet LAN (enx5c857e3bb37d) → 192.168.1.10
# SoapySDR PlutoSDR ドライバ経由。1台で TX+RX 全二重。
ANTSDR_URI  = "ip:192.168.1.10"
ANTSDR_ARGS = f"soapy=0,driver=plutosdr,uri={ANTSDR_URI}"
# 後方互換のため旧 HackRF シリアルも残す (capture-rx + hackrf_transfer 構成で使用)
TX_SERIAL   = "088869dc296ba21b"   # HackRF TX (旧構成)
RX_SERIAL   = "57b068dc22113b63"   # HackRF RX (旧構成)

# ANTSDR TX ゲイン: AD9364 TX は PGA (0=最大出力, 高値=減衰)
# 直結構成 (SMAケーブル直結): TX_GAIN=0 で最大出力
# SoapySDR PlutoSDR での set_gain() は attenuation 値
TX_GAIN    = 0        # dB attenuation (0=最大出力)
# 旧 HackRF TX ゲイン (capture-rx + hackrf_transfer 使用時)
TX_RF_GAIN = 14       # dB (PA ON)
TX_IF_GAIN = 47       # dB (VGA 最大)

# ANTSDR RX ゲイン: AD9364 RX は統合 PGA (0-73 dB)
# HackRF の RF/IF/BB 3系統が1本化。直結では 50 dB 程度から調整。
RX_GAIN    = 50       # dB PGA (初期値: 要調整)
# 旧 HackRF RX ゲイン (capture-rx 使用時)
RX_RF_GAIN = 0
RX_IF_GAIN = 0
RX_BB_GAIN = 40

ZMQ_TX_BIND = "tcp://127.0.0.1:5555"   # transmit.py が CONNECT する
ZMQ_RX_BIND = "tcp://127.0.0.1:5556"   # receive.py  が CONNECT する

# ── 802.11p OFDM パラメータ (IEEE 802.11-2012 Table 18-4) ────────────────
FFT_LEN   = 64
CP_LEN    = 16       # Cyclic prefix 長 (GI = 1.6 μs)
SYNC_LEN  = 320      # sync_long 用 (= 5 × FFT_LEN = LTF 検出ウィンドウ)
ROLLOFF   = 2
WINDOW_SIZE = 48     # Schmidl&Cox 相関ウィンドウ: wifi_phy_hier.grc 正確な参照値 (window_size=48)
# 注: GRC ファイルの "window_size: 1280, 1024" は GUI 表示サイズ、変数値は 48
# STF = 160 サンプル、W=48 の時ピーク SC ≈ 48/64 = 0.75 >> 閾値 0.73 (データシンボルの偽同期を抑制)

# 使用サブキャリア: ±21,±7 はパイロット; DC=0 と ±27〜±32 はガード
OCCUPIED_CARRIERS = (
    list(range(-26, -21)) + list(range(-20, -7)) +
    list(range(-6, 0)) +
    list(range(1, 7)) + list(range(8, 21)) +
    list(range(22, 27)),
)
PILOT_CARRIERS = ((-21, -7, 7, 21),)

# IEEE 802.11 パイロット極性スクランブラ列 127 シンボル (Table 17-11 / base.cc POLARITY)
# パイロットシンボル[k] = (p[k], p[k], p[k], -p[k])  (サブキャリア -21,-7,7,21 の順)
_POLARITY = (
    1,  1,  1,  1,  -1, -1, -1, 1,  -1, -1, -1, -1, 1,  1,  -1, 1,
    -1, -1, 1,  1,  -1, 1,  1,  -1, 1,  1,  1,  1,  1,  1,  -1, 1,
    1,  1,  -1, 1,  1,  -1, -1, 1,  1,  1,  -1, 1,  -1, -1, -1, 1,
    -1, 1,  -1, -1, 1,  -1, -1, 1,  1,  1,  1,  1,  -1, -1, 1,  1,
    -1, -1, 1,  -1, 1,  -1, 1,  1,  -1, -1, -1, 1,  1,  -1, -1, -1,
    -1, 1,  -1, -1, 1,  -1, 1,  1,  1,  1,  -1, 1,  -1, 1,  -1, 1,
    -1, -1, -1, -1, -1, 1,  -1, 1,  1,  -1, 1,  -1, 1,  1,  1,  -1,
    -1, 1,  -1, -1, -1, 1,  1,  1,  -1, -1, -1, -1, -1, -1, -1,
)
PILOT_SYMBOLS = tuple((p, p, p, -p) for p in _POLARITY)

# ── 802.11p 標準プリアンブル (周波数領域 64 点 FFT、FFT-shifted 形式) ────
# wifi_phy_hier.grc (gr-ieee802-11 maint-3.8) の sync_words と一致。
# 0 番・1 番: Short Training Field (STF) × 2
# 2 番: Long Training Field (LTF) — 複素版
# 3 番: Long Training Field (LTF) — 実数版 (base.cc LONG 配列と一致)
_A = 1.4719601443879746
SYNC_WORDS = (
    # STF 1
    (0j, 0j, 0j, 0j, 0j, 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (-_A-_A*1j), 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (-_A-_A*1j), 0j, 0j, 0j,
     (-_A-_A*1j), 0j, 0j, 0j, (_A+_A*1j), 0j, 0j, 0j,
     0j, 0j, 0j, 0j,
     (-_A-_A*1j), 0j, 0j, 0j, (-_A-_A*1j), 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (_A+_A*1j), 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (_A+_A*1j), 0j, 0j, 0j,
     0j, 0j, 0j, 0j),
    # STF 2 (STF 1 と同じ)
    (0j, 0j, 0j, 0j, 0j, 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (-_A-_A*1j), 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (-_A-_A*1j), 0j, 0j, 0j,
     (-_A-_A*1j), 0j, 0j, 0j, (_A+_A*1j), 0j, 0j, 0j,
     0j, 0j, 0j, 0j,
     (-_A-_A*1j), 0j, 0j, 0j, (-_A-_A*1j), 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (_A+_A*1j), 0j, 0j, 0j,
     (_A+_A*1j), 0j, 0j, 0j, (_A+_A*1j), 0j, 0j, 0j,
     0j, 0j, 0j, 0j),
    # LTF 1 (複素版)
    (0j, 0j, 0j, 0j, 0j, 0j,
     (-1+0j), 1j, (-1+0j), 1j, (-1+0j), 1j, (-1+0j), (-0-1j),
     (1+0j), 1j, (1+0j), (-0-1j), (-1+0j), 1j, (1+0j), 1j,
     (1+0j), 1j, (1+0j), 1j, (-1+0j), -1j, (1+0j), (-0-1j),
     (-1+0j), 1j, 0j, (-0-1j), (1+0j), -1j, (1+0j), (-0-1j),
     (1+0j), 1j, (-1+0j), (-0-1j), (1+0j), -1j, (-1+0j), 1j,
     (1+0j), 1j, (1+0j), 1j, (1+0j), 1j, (-1+0j), (-0-1j),
     (1+0j), 1j, (1+0j), (-0-1j), (-1+0j), 0j, 0j, 0j, 0j, 0j),
    # LTF 2 (実数版, base.cc LONG 配列と一致)
    (0j, 0j, 0j, 0j, 0j, 0j,
     (1+0j), (1+0j), (-1+0j), (-1+0j), (1+0j), (1+0j), (-1+0j), (1+0j),
     (-1+0j), (1+0j), (1+0j), (1+0j), (1+0j), (1+0j), (1+0j), (-1+0j),
     (-1+0j), (1+0j), (1+0j), (-1+0j), (1+0j), (-1+0j), (1+0j), (1+0j),
     (1+0j), (1+0j), 0j,
     (1+0j), (-1+0j), (-1+0j), (1+0j), (1+0j), (-1+0j), (1+0j), (-1+0j),
     (1+0j), (-1+0j), (-1+0j), (-1+0j), (-1+0j), (-1+0j), (1+0j), (1+0j),
     (-1+0j), (-1+0j), (1+0j), (-1+0j), (1+0j), (-1+0j), (1+0j), (1+0j),
     (1+0j), (1+0j), 0j, 0j, 0j, 0j, 0j),
)


class WifiZmqBridge(gr.top_block):
    """
    802.11p フルトランシーバー (gr-ieee802-11 maint-3.8 API)。
    ZMQ でアプリ層と接続する。

    mode="normal"  : TX+RX with HackRF hardware (default)
    mode="capture" : HackRF RX → raw IQ file only (no 802.11p processing)
    mode="decode"  : file_source + throttle → full 802.11p decode → ZMQ

    ブロック接続図:
    ┌─────────────────────────────────────────────────────────────────────┐
    │ TX                                                                  │
    │  zmq_source [msg] ──→ mac [app in]                                 │
    │  mac [phy out] ──msg──→ mapper [in]                                │
    │  mapper [stream] ──→ headergenerator ──→ header_mod ──→ mux[0]    │
    │  mapper [stream] ──→ payload_mod ──────────────────→ mux[1]        │
    │  mux ──→ carrier_alloc ──→ ifft ──→ cp ──→ scale ──→ hackrf_tx    │
    ├─────────────────────────────────────────────────────────────────────┤
    │ RX (Schmidl & Cox)                                                  │
    │  hackrf_rx ──┬──→ delay16 ──→ conj ──→ mult ──→ movavg_c ──→ c2m │
    │              │                     ↑          └──→ sync_short[1]   │
    │              └──→ mult[0]          │                               │
    │              └──→ c2ms ──→ movavg_f ──→ div[1]                    │
    │  c2m ──→ div[0]; div ──→ sync_short[2]                            │
    │  delay16 ──→ sync_short[0]                                         │
    │  sync_short[0] ──→ sync_long[0]                                    │
    │  sync_short[0] ──→ delay320 ──→ sync_long[1]                       │
    │  sync_long ──→ s2v ──→ fft_rx ──→ equalizer ──→ decode ──→ zmq   │
    └─────────────────────────────────────────────────────────────────────┘
    """

    def __init__(self, mode="normal", rx_file="/tmp/rf_capture.iq", sc_threshold=None, rx_cfo_offset_hz=0,
                 rx_args=None, samp_rate=None, pcap_file=None):
        gr.top_block.__init__(self, "CBTC 802.11p ZMQ Bridge")

        _samp_rate    = samp_rate if samp_rate is not None else SAMP_RATE
        _rx_src_args  = rx_args   if rx_args   is not None else ANTSDR_ARGS

        if mode == "capture":
            self._init_capture(rx_file)
            return

        if mode == "capture-rx":
            self._init_capture_rx(rx_file)
            return

        if mode == "tx-save":
            self._init_tx_save(rx_file)
            return

        # decode mode keeps LO-leakage DC (no dc_block) → same threshold works
        if sc_threshold is None:
            sc_threshold = 0.73

        # ── ZMQ (GRC 側が BIND; Python クライアントが CONNECT) ───────────
        # GR 3.8: zeromq.pull_msg_source(address, timeout_ms)
        if mode != "decode":
            self.zmq_source = zeromq.pull_msg_source(ZMQ_TX_BIND, 100)
        # GR 3.8: zeromq.push_msg_sink(address, timeout_ms)
        self.zmq_sink = zeromq.push_msg_sink(ZMQ_RX_BIND, 100)

        if mode != "decode":
            # ── MAC layer ────────────────────────────────────────────────────
            # mac(src_mac, dst_mac, bss_mac): 802.11 MAC フレームの生成と解析
            self.mac = ieee802_11.mac(
                [0x42, 0x42, 0x42, 0x42, 0x42, 0x42],  # src
                [0x23, 0x23, 0x23, 0x23, 0x23, 0x23],  # dst
                [0xff, 0xff, 0xff, 0xff, 0xff, 0xff],   # bssid (broadcast)
            )

            # ── TX PHY ───────────────────────────────────────────────────────
            # mapper: MAC PDU → coded byte stream (length tag "packet_len")
            # ieee802_11.BPSK_1_2 = 0 (最も堅牢な MCS)
            self.mapper = ieee802_11.mapper(ieee802_11.BPSK_1_2, False)

            # SIGNAL フィールド生成: headergenerator → BPSK 変調 (digital.chunks_to_symbols_bc)
            self.header_gen = digital.packet_headergenerator_bb(
                ieee802_11.signal_field().formatter(), "packet_len"
            )
            self.header_mod = digital.chunks_to_symbols_bc([-1, 1])

            # ペイロードの変調 (ieee802_11.chunks_to_symbols: MCS に応じた変調)
            self.payload_mod = ieee802_11.chunks_to_symbols()

            # SIGNAL + データ を 1 ストリームに多重化
            self.mux = blocks.tagged_stream_mux(
                gr.sizeof_gr_complex * 1, "packet_len", 0
            )

            # OFDM サブキャリア配置 (pilot + sync_words 挿入)
            self.carrier_alloc = digital.ofdm_carrier_allocator_cvc(
                FFT_LEN,
                OCCUPIED_CARRIERS,
                PILOT_CARRIERS,
                PILOT_SYMBOLS,
                SYNC_WORDS,
                "packet_len",
                True,  # output_is_shifted
            )

            self.ifft = gr_fft.fft_vcc(FFT_LEN, False, [], True, 1)

            # Cyclic prefix 付加 (input_size, output_size, rolloff, tagname)
            self.cp = digital.ofdm_cyclic_prefixer(
                FFT_LEN, FFT_LEN + CP_LEN, ROLLOFF, "packet_len"
            )

            self.scale = blocks.multiply_const_cc(0.044)  # IFFT raw peak=22.0 → 0.968 float → int8=124 (no osmosdr wrap-around)

            # TX バッファ最小サイズを拡大 (tagged-stream OFDM チェーンの "Buffer too small" 警告を抑制)
            # 最悪ケース 802.11 MPDU (4095 B, BPSK 1/2): ~1370 OFDM symbols × 80 samples = 109600 items
            self.carrier_alloc.set_min_output_buffer(32768)   # vector(64) items; 32768 × 512 B = 16 MB
            self.ifft.set_min_output_buffer(32768)             # vector(64) items
            self.cp.set_min_output_buffer(131072)              # gr_complex items; 131072 × 8 B = 1 MB
            self.scale.set_min_output_buffer(131072)           # gr_complex items

            # ── ANTSDR TX ────────────────────────────────────────────────────
            self.hackrf_tx = osmosdr.sink(args=f"numchan=1 {ANTSDR_ARGS}")
            self.hackrf_tx.set_sample_rate(SAMP_RATE)
            self.hackrf_tx.set_center_freq(FREQ, 0)
            self.hackrf_tx.set_gain(TX_GAIN, 0)             # attenuation: 0=最大出力
            self.hackrf_tx.set_bandwidth(SAMP_RATE, 0)

        # ── RX PHY (Schmidl & Cox 短プリアンブル検出) ───────────────────
        # delay16: 16 サンプル遅延 (自己相関の遅延版を作成)
        self.delay16 = blocks.delay(gr.sizeof_gr_complex, 16)

        # 複素自己相関: x[n] × conj(x[n-16]) → 移動平均 → |.| → 正規化
        self.conj      = blocks.conjugate_cc()
        self.mult      = blocks.multiply_cc()
        self.movavg_c  = blocks.moving_average_cc(WINDOW_SIZE, 1, 65536)
        self.c2m       = blocks.complex_to_mag()       # |相関|
        self.c2ms      = blocks.complex_to_mag_squared()  # エネルギー |x|^2
        self.movavg_f  = blocks.moving_average_ff(
            WINDOW_SIZE + 16, 1, 65536                 # window = WINDOW_SIZE + 16
        )
        self.div       = blocks.divide_ff()            # 正規化相関係数

        # sync_short: 3 ストリーム入力 (delay16, movavg_c, div)
        # threshold: 0.73 (suppresses data-symbol false syncs; STF peak ≈ 0.75); min_plateau=2
        self.sync_short = ieee802_11.sync_short(sc_threshold, 2, True, False)

        # delay320: sync_long への遅延付き入力 (= sync_length = 320)
        self.delay320 = blocks.delay(gr.sizeof_gr_complex, SYNC_LEN)

        # sync_long: 2 ストリーム入力 (sync_short 直接 / delay320 経由)
        # debug=True: LTF 検出/失敗時にログ出力
        self.sync_long = ieee802_11.sync_long(SYNC_LEN, True, False)

        # s2v: ストリーム → 64 点ベクトル (FFT 入力)
        self.s2v = blocks.stream_to_vector(gr.sizeof_gr_complex, FFT_LEN)

        self.fft_rx = gr_fft.fft_vcc(FFT_LEN, True, [], True, 1)

        # frame_equalizer: LS アルゴリズム (Least Squares, SISO ケーブルテスト用)
        # STA=3 は複数アンテナ多様性合成用; 1アンテナ直結環境では LS=0 が正しい
        self.equalizer = ieee802_11.frame_equalizer(
            ieee802_11.LS, FREQ, _samp_rate, True, False  # log=True, debug=False
        )

        # decode_mac: Viterbi 復号 + MAC フレーム解析 → msg "out"
        self.decode = ieee802_11.decode_mac(True, True)  # log=True, debug=True

        # DC ブロッカー: TX HackRF の LO リークを除去 (normal モードのみ)
        # decode モードは LO leakage DC を保持 → SC 相関係数は通常より高い (0.73 閾値で問題なし)
        # (802.11p OCCUPIED_CARRIERS は DC サブキャリア 0 を除外するのでイコライザに影響なし)
        if mode != "decode":
            self.dc_block = gr_filter.dc_blocker_cc(32, True)

        # ── RX source ────────────────────────────────────────────────────
        if mode == "decode":
            # ファイル再生: HackRF なし、USB 制約なし、リアルタイム不要
            self.file_source = blocks.file_source(gr.sizeof_gr_complex, rx_file, False)
            self.throttle = blocks.throttle(gr.sizeof_gr_complex, _samp_rate)
        else:
            # ── RX source (ANTSDR or HackRF via --rx-args) ───────────────
            self.hackrf_rx = osmosdr.source(args=f"numchan=1 {_rx_src_args}")
            self.hackrf_rx.set_sample_rate(_samp_rate)
            self.hackrf_rx.set_center_freq(FREQ + rx_cfo_offset_hz, 0)
            if "hackrf" in _rx_src_args.lower():
                self.hackrf_rx.set_gain(24, 0)        # HackRF LNA=24 dB (= hackrf_transfer -l 24)
                self.hackrf_rx.set_if_gain(16, 0)     # HackRF VGA=16 dB (= hackrf_transfer -g 16)
            else:
                self.hackrf_rx.set_gain(RX_GAIN, 0)  # ANTSDR PGA
            self.hackrf_rx.set_bandwidth(_samp_rate, 0)

        if mode != "decode":
            # ── TX 接続 ───────────────────────────────────────────────────────
            # ZMQ (msg) → MAC (msg) → mapper (msg→stream)
            self.msg_connect(self.zmq_source, "out", self.mac, "app in")
            self.msg_connect(self.mac, "phy out", self.mapper, "in")

            # mapper stream → header_gen + payload_mod (ファンアウト)
            self.connect(self.mapper, self.header_gen, self.header_mod)
            self.connect(self.mapper, self.payload_mod)

            # mux[0]=header, mux[1]=payload → OFDM 変調チェーン
            self.connect(self.header_mod, (self.mux, 0))
            self.connect(self.payload_mod, (self.mux, 1))
            self.connect(self.mux, self.carrier_alloc, self.ifft,
                         self.cp, self.scale, self.hackrf_tx)

        # ── RX 接続 ───────────────────────────────────────────────────────
        # decode モード: file_source → throttle (dc_block をスキップ、LO leakage DC 保持)
        # normal モード: hackrf_rx → dc_block
        if mode == "decode":
            self.connect(self.file_source, self.throttle)
            _rx_head = self.throttle
        else:
            self.connect(self.hackrf_rx, self.dc_block)
            _rx_head = self.dc_block

        # _rx_head → delay16 → conj → mult(入力1) → movavg_c
        self.connect(_rx_head, self.delay16, self.conj, (self.mult, 1))
        # _rx_head → mult(入力0)
        self.connect(_rx_head, (self.mult, 0))
        # mult → movavg_c → c2m → div(入力0, 分子)
        self.connect(self.mult, self.movavg_c)
        self.connect(self.movavg_c, self.c2m, (self.div, 0))
        # movavg_c → sync_short(入力1, 複素相関)
        self.connect(self.movavg_c, (self.sync_short, 1))
        # _rx_head → c2ms → movavg_f → div(入力1, 分母)
        self.connect(_rx_head, self.c2ms, self.movavg_f, (self.div, 1))
        # div → sync_short(入力2, 正規化相関)
        self.connect(self.div, (self.sync_short, 2))
        # delay16 → sync_short(入力0, 遅延サンプル)
        self.connect(self.delay16, (self.sync_short, 0))

        # sync_short[0] → sync_long[0]  AND  delay320 → sync_long[1]
        self.connect((self.sync_short, 0), self.sync_long)
        self.connect((self.sync_short, 0), self.delay320, (self.sync_long, 1))

        # sync_long → s2v → FFT → equalizer → decode (stream)
        self.connect(self.sync_long, self.s2v, self.fft_rx, self.equalizer,
                     self.decode)

        # decode (msg "out") → zmq_sink (msg "in")
        self.msg_connect(self.decode, "out", self.zmq_sink, "in")

        # decode (msg "out") → Wireshark Connector → PCAP ファイル
        #   任意機能。gr-foo(foo) が無い環境では PCAP を出さず、復号はそのまま継続する。
        if pcap_file:
            try:
                import foo
                self.wireshark = foo.wireshark_connector(127, False)
                self.pcap_sink = blocks.file_sink(gr.sizeof_char, pcap_file, False)
                self.pcap_sink.set_unbuffered(True)
                self.msg_connect(self.decode, "out", self.wireshark, "in")
                self.connect(self.wireshark, self.pcap_sink)
                print(f"[bridge] PCAP 出力: {pcap_file}", flush=True)
            except Exception as _e:
                print(f"[bridge] PCAP 出力なし (gr-foo 未導入か接続失敗): {_e}", flush=True)

        # debug: count decoded packets
        self.rx_debug = blocks.message_debug()
        self.msg_connect(self.decode, "out", self.rx_debug, "store")

        if mode != "decode":
            # TX debug: count mac outputs
            self.tx_debug = blocks.message_debug()
            self.msg_connect(self.mac, "phy out", self.tx_debug, "store")

        # RX power probe: tap _rx_head output
        self.rx_probe = blocks.probe_signal_c()
        self.connect(_rx_head, self.rx_probe)

        # Schmidl-Cox metric probe: monitor the normalized correlation value going into sync_short[2]
        self.metric_probe = blocks.probe_signal_f()
        self.connect(self.div, self.metric_probe)

    def _init_capture(self, rx_file):
        """Full TX chain (ZMQ → HackRF TX) + HackRF RX → raw IQ file.
        transmit.py pushes frames normally; RX is saved without 802.11p decode.
        Use --mode decode afterwards to replay the file without USB real-time constraint."""

        # ── ZMQ + MAC + TX PHY (identical to normal mode) ────────────────
        self.zmq_source = zeromq.pull_msg_source(ZMQ_TX_BIND, 100)
        self.mac = ieee802_11.mac(
            [0x42, 0x42, 0x42, 0x42, 0x42, 0x42],
            [0x23, 0x23, 0x23, 0x23, 0x23, 0x23],
            [0xff, 0xff, 0xff, 0xff, 0xff, 0xff],
        )
        self.mapper = ieee802_11.mapper(ieee802_11.BPSK_1_2, False)
        self.header_gen = digital.packet_headergenerator_bb(
            ieee802_11.signal_field().formatter(), "packet_len"
        )
        self.header_mod = digital.chunks_to_symbols_bc([-1, 1])
        self.payload_mod = ieee802_11.chunks_to_symbols()
        self.mux = blocks.tagged_stream_mux(gr.sizeof_gr_complex * 1, "packet_len", 0)
        self.carrier_alloc = digital.ofdm_carrier_allocator_cvc(
            FFT_LEN, OCCUPIED_CARRIERS, PILOT_CARRIERS, PILOT_SYMBOLS,
            SYNC_WORDS, "packet_len", True,
        )
        self.ifft = gr_fft.fft_vcc(FFT_LEN, False, [], True, 1)
        self.cp = digital.ofdm_cyclic_prefixer(FFT_LEN, FFT_LEN + CP_LEN, ROLLOFF, "packet_len")
        self.scale = blocks.multiply_const_cc(0.044)  # IFFT raw peak=22.0 → 22.0×0.044×128=124 int8 (no osmosdr wrap-around); RMS int8≈41; SNR≈13.6dB@BB=40
        self.carrier_alloc.set_min_output_buffer(32768)
        self.ifft.set_min_output_buffer(32768)
        self.cp.set_min_output_buffer(131072)
        self.scale.set_min_output_buffer(131072)
        self.hackrf_tx = osmosdr.sink(args=f"numchan=1 {ANTSDR_ARGS}")
        self.hackrf_tx.set_sample_rate(SAMP_RATE)
        self.hackrf_tx.set_center_freq(FREQ, 0)
        self.hackrf_tx.set_gain(TX_GAIN, 0)             # attenuation: 0=最大出力
        self.hackrf_tx.set_bandwidth(SAMP_RATE, 0)

        # ── TX connections ─────────────────────────────────────────────────
        self.msg_connect(self.zmq_source, "out", self.mac, "app in")
        self.msg_connect(self.mac, "phy out", self.mapper, "in")
        self.connect(self.mapper, self.header_gen, self.header_mod)
        self.connect(self.mapper, self.payload_mod)
        self.connect(self.header_mod, (self.mux, 0))
        self.connect(self.payload_mod, (self.mux, 1))
        self.connect(self.mux, self.carrier_alloc, self.ifft, self.cp, self.scale, self.hackrf_tx)

        # ── RX capture: raw IQ → file (no 802.11p processing) ─────────────
        self.hackrf_rx = osmosdr.source(args=f"numchan=1 {ANTSDR_ARGS}")
        self.hackrf_rx.set_sample_rate(SAMP_RATE)
        self.hackrf_rx.set_center_freq(FREQ, 0)
        self.hackrf_rx.set_gain(RX_GAIN, 0)             # PGA: 0-73 dB
        self.hackrf_rx.set_bandwidth(SAMP_RATE, 0)
        self.file_sink = blocks.file_sink(gr.sizeof_gr_complex, rx_file, False)
        self.connect(self.hackrf_rx, self.file_sink)

        # TX debug counter (for status reports)
        self.tx_debug = blocks.message_debug()
        self.msg_connect(self.mac, "phy out", self.tx_debug, "store")

        print(f"[bridge] CAPTURE mode: writing gr_complex IQ to {rx_file}", flush=True)
        print(f"[bridge]   format: interleaved float32 I/Q, {SAMP_RATE/1e6:.0f} MSPS, {FREQ/1e9:.3f} GHz", flush=True)

    def _init_capture_rx(self, rx_file):
        """RX-only raw IQ capture: HackRF osmosdr.source → file_sink.
        ANTSDR TX1 → 30dB ATT → HackRF SMA 構成で使用。
        TX は antsdr_tx.py で別途実行する。"""
        hackrf_args = f"hackrf={RX_SERIAL}"
        self.hackrf_rx = osmosdr.source(args=f"numchan=1 {hackrf_args}")
        self.hackrf_rx.set_sample_rate(SAMP_RATE)
        self.hackrf_rx.set_center_freq(FREQ, 0)
        self.hackrf_rx.set_gain(0, 0)            # RF gain (HackRF: 0 or 14 dB)
        self.hackrf_rx.set_if_gain(RX_BB_GAIN, 0)  # IF gain (HackRF: 0-40 dB)
        self.hackrf_rx.set_bb_gain(RX_BB_GAIN, 0)  # BB gain (HackRF: 0-62 dB)
        self.file_sink = blocks.file_sink(gr.sizeof_gr_complex, rx_file, False)
        self.connect(self.hackrf_rx, self.file_sink)
        print(f"[bridge] CAPTURE-RX mode: HackRF({RX_SERIAL}) → {rx_file}", flush=True)
        print(f"[bridge]   RX: {FREQ/1e9:.3f} GHz, IF={RX_BB_GAIN}dB BB={RX_BB_GAIN}dB", flush=True)
        print(f"[bridge]   TX not opened — run: python3 antsdr_tx.py <iq_file.cf32>", flush=True)

    def _init_tx_save(self, tx_file):
        """TX-only software loopback: ZMQ → MAC → OFDM → file_sink (no HackRF).
        Saves the raw OFDM IQ to file so it can be decoded with --mode decode.
        No RF hardware required. Used to verify the decode chain end-to-end."""

        self.zmq_source = zeromq.pull_msg_source(ZMQ_TX_BIND, 100)
        self.mac = ieee802_11.mac(
            [0x42, 0x42, 0x42, 0x42, 0x42, 0x42],
            [0x23, 0x23, 0x23, 0x23, 0x23, 0x23],
            [0xff, 0xff, 0xff, 0xff, 0xff, 0xff],
        )
        self.mapper = ieee802_11.mapper(ieee802_11.BPSK_1_2, False)
        self.header_gen = digital.packet_headergenerator_bb(
            ieee802_11.signal_field().formatter(), "packet_len"
        )
        self.header_mod = digital.chunks_to_symbols_bc([-1, 1])
        self.payload_mod = ieee802_11.chunks_to_symbols()
        self.mux = blocks.tagged_stream_mux(gr.sizeof_gr_complex * 1, "packet_len", 0)
        self.carrier_alloc = digital.ofdm_carrier_allocator_cvc(
            FFT_LEN, OCCUPIED_CARRIERS, PILOT_CARRIERS, PILOT_SYMBOLS,
            SYNC_WORDS, "packet_len", True,
        )
        self.ifft = gr_fft.fft_vcc(FFT_LEN, False, [], True, 1)
        self.cp = digital.ofdm_cyclic_prefixer(FFT_LEN, FFT_LEN + CP_LEN, ROLLOFF, "packet_len")
        self.scale = blocks.multiply_const_cc(0.044)  # IFFT raw peak=22.0 → 0.968 float (no osmosdr wrap); matches capture mode
        self.carrier_alloc.set_min_output_buffer(32768)
        self.ifft.set_min_output_buffer(32768)
        self.cp.set_min_output_buffer(131072)
        self.scale.set_min_output_buffer(131072)

        # Save OFDM output to file instead of sending to HackRF
        self.file_sink = blocks.file_sink(gr.sizeof_gr_complex, tx_file, False)

        self.msg_connect(self.zmq_source, "out", self.mac, "app in")
        self.msg_connect(self.mac, "phy out", self.mapper, "in")
        self.connect(self.mapper, self.header_gen, self.header_mod)
        self.connect(self.mapper, self.payload_mod)
        self.connect(self.header_mod, (self.mux, 0))
        self.connect(self.payload_mod, (self.mux, 1))
        self.connect(self.mux, self.carrier_alloc, self.ifft, self.cp, self.scale, self.file_sink)

        self.tx_debug = blocks.message_debug()
        self.msg_connect(self.mac, "phy out", self.tx_debug, "store")

        print(f"[bridge] TX-SAVE mode: writing TX OFDM IQ to {tx_file}", flush=True)
        print(f"[bridge]   No HackRF needed. Decode with --mode decode --rx-file {tx_file}", flush=True)


def main():
    import argparse as _argparse
    parser = _argparse.ArgumentParser(
        description="CBTC 802.11p ZMQ Bridge (GR 3.8 + gr-ieee802-11 maint-3.8)"
    )
    parser.add_argument(
        "--mode",
        choices=["normal", "capture", "capture-rx", "decode", "tx-save"],
        default="normal",
        help=(
            "normal=full TX+RX with HackRF (default); "
            "capture=HackRF TX+RX→IQ file; "
            "capture-rx=RX only IQ capture (TX HackRF not opened, use hackrf_transfer for TX); "
            "decode=IQ file→802.11p decode→ZMQ (no HackRF); "
            "tx-save=TX OFDM→file only (software loopback, no HackRF)"
        ),
    )
    parser.add_argument(
        "--rx-file",
        default="/tmp/rf_capture.iq",
        help="Raw IQ file path (gr_complex, 10 MSPS). Written in capture mode, read in decode mode.",
    )
    parser.add_argument(
        "--pcap",
        default=None,
        help="decode モードで復号フレームを PCAP 出力するパス (gr-foo 必須; 未導入なら無視)",
    )
    parser.add_argument(
        "--sc-threshold",
        type=float,
        default=None,
        help=(
            "Schmidl-Cox detection threshold. "
            "Default: 0.73 (suppresses OFDM data-symbol false syncs while reliably detecting STF). "
            "Genuine STF peak ≈ 0.75; data-symbol false syncs peak ≤ 0.71."
        ),
    )
    parser.add_argument(
        "--rx-cfo-offset-hz",
        type=float,
        default=0.0,
        help=(
            "RX center frequency offset in Hz to pre-compensate HackRF oscillator offset. "
            "Positive value tunes RX higher; negative tunes lower. "
            "Sweep ±2000 Hz in 500 Hz steps to find the value that maximises FCS pass rate. "
            "Default: 0 (no correction)."
        ),
    )
    parser.add_argument(
        "--rx-args",
        default=None,
        help=(
            "osmosdr RX source args string (normal mode only). "
            "Default: ANTSDR (soapy plutosdr). "
            "Example: 'hackrf=0' for HackRF One RX."
        ),
    )
    parser.add_argument(
        "--samp-rate",
        type=float,
        default=None,
        help=(
            f"RX (and decode-throttle) sample rate Hz. Default: {SAMP_RATE:.0f} (10 MSPS). "
            "Use 1e6 with --rx-args hackrf=0 for HackRF RX at 1 MSPS."
        ),
    )
    args = parser.parse_args()

    print("=" * 60)
    print("CBTC 802.11p ZMQ Bridge  (GR 3.8 + gr-ieee802-11 maint-3.8)")
    if args.mode == "capture":
        print(f"  MODE        : CAPTURE  →  {args.rx_file}")
        print(f"  ANTSDR RX   : {FREQ/1e9:.3f} GHz, PGA={RX_GAIN} dB  [{ANTSDR_URI}]")
        print("  Hardware    : SMA cable (ANTSDR TX→RX, optional attenuator)")
        print("  NOTE        : Run transmit.py while this is recording.")
    elif args.mode == "capture-rx":
        print(f"  MODE        : CAPTURE-RX  →  {args.rx_file}")
        print(f"  ANTSDR RX   : {FREQ/1e9:.3f} GHz, PGA={RX_GAIN} dB  [{ANTSDR_URI}]")
        print(f"  TX          : NOT opened — run: python3 antsdr_tx.py <iq.cf32>")
        print("  NOTE        : Start antsdr_tx.py after this bridge is initialized.")
    elif args.mode == "decode":
        print(f"  MODE        : DECODE   ←  {args.rx_file}")
        print(f"  RX ZMQ bind : {ZMQ_RX_BIND}  (receive.py → CONNECT)")
        print("  NOTE        : Start receive.py before running this.")
    elif args.mode == "tx-save":
        print(f"  MODE        : TX-SAVE  →  {args.rx_file}")
        print(f"  TX ZMQ bind : {ZMQ_TX_BIND}  (transmit.py → CONNECT)")
        print("  NOTE        : No HackRF needed. Run transmit.py to send frames.")
        print("  NOTE        : Then decode with --mode decode --rx-file", args.rx_file)
    else:
        print(f"  TX ZMQ bind : {ZMQ_TX_BIND}  (transmit.py → CONNECT)")
        print(f"  RX ZMQ bind : {ZMQ_RX_BIND}  (receive.py  → CONNECT)")
        print(f"  ANTSDR TX   : {FREQ/1e9:.3f} GHz, attn={TX_GAIN} dB  [{ANTSDR_URI}]")
        print(f"  ANTSDR RX   : {FREQ/1e9:.3f} GHz, PGA={RX_GAIN} dB  [{ANTSDR_URI}]")
        print("  Hardware    : ANTSDR full-duplex (TX1A→RX1A, optional attenuator)")
    print("=" * 60)
    print("Press Ctrl+C to stop.")

    import signal as _signal
    import time as _time

    tb = WifiZmqBridge(mode=args.mode, rx_file=args.rx_file, sc_threshold=args.sc_threshold,
                       rx_cfo_offset_hz=args.rx_cfo_offset_hz,
                       rx_args=args.rx_args, samp_rate=args.samp_rate, pcap_file=args.pcap)

    if args.mode == "decode":
        # ZMQ BIND happens during construction; give receive.py time to reconnect
        # before the file starts playing so PDUs are not dropped.
        print("[bridge] Waiting 3s for receive.py ZMQ connect before starting flow...", flush=True)
        _time.sleep(3.0)

    tb.start()
    _running = [True]

    def _shutdown(signum, frame):
        _running[0] = False

    def _status(signum, frame):
        import math
        tx_n = tb.tx_debug.num_messages() if hasattr(tb, 'tx_debug') else 0
        if not hasattr(tb, 'rx_debug'):
            # capture mode: show TX count and IQ file size
            iq_size = 0
            if hasattr(tb, 'file_sink'):
                import os
                try:
                    iq_size = os.path.getsize(args.rx_file)
                except Exception:
                    pass
            print(
                f"[bridge] STATUS: TX_mac_out={tx_n}"
                f"  IQ_bytes={iq_size}  ({iq_size/8:.0f} samples, {iq_size/80e6:.1f}s)",
                flush=True,
            )
            return
        rx_n = tb.rx_debug.num_messages()
        rx_pwr = tb.rx_probe.level()
        pwr_mag = abs(rx_pwr)
        pwr_dbfs = 20 * math.log10(pwr_mag) if pwr_mag > 0 else float("-inf")
        metric = tb.metric_probe.level()
        print(
            f"[bridge] STATUS: TX_mac_out={tx_n}  RX_decoded={rx_n}"
            f"  RX_pwr={pwr_dbfs:.1f} dBFS (|{pwr_mag:.4f}|)"
            f"  SC_metric={metric:.4f} (thr={args.sc_threshold or 0.73:.2f})",
            flush=True,
        )

    _signal.signal(_signal.SIGTERM, _shutdown)
    _signal.signal(_signal.SIGINT,  _shutdown)
    _signal.signal(_signal.SIGUSR1, _status)

    if args.mode == "decode":
        # In decode mode, wait for the file_source to exhaust and GR to drain.
        # tb.wait() blocks until the GR scheduler exits naturally (file EOF → drain).
        # Add SIGTERM/INT handling so Ctrl+C still works.
        import threading as _threading
        _done = _threading.Event()

        def _shutdown_decode(signum, frame):
            _done.set()

        _signal.signal(_signal.SIGTERM, _shutdown_decode)
        _signal.signal(_signal.SIGINT,  _shutdown_decode)

        def _wait_gr():
            tb.wait()
            _done.set()

        _t = _threading.Thread(target=_wait_gr, daemon=True)
        _t.start()

        # Poll until GR finishes or user interrupts; print status every 5s.
        # Idle-exit: if rx_debug count hasn't changed for 5s after first decode,
        # the scheduler is stuck on EOF — stop manually.
        _waited = 0
        _last_rx_n = 0
        _idle_ticks = 0
        while not _done.is_set():
            _time.sleep(1.0)
            _waited += 1
            rx_n = tb.rx_debug.num_messages() if hasattr(tb, 'rx_debug') else 0
            if _waited % 5 == 0:
                print(f"[bridge] decode: {_waited}s elapsed, RX_decoded={rx_n}", flush=True)
            if rx_n > 0:
                if rx_n == _last_rx_n:
                    _idle_ticks += 1
                    if _idle_ticks >= 5:  # 5s idle after last decode → scheduler stalled
                        print(f"[bridge] decode: scheduler stalled after {rx_n} frames — stopping", flush=True)
                        _done.set()
                else:
                    _idle_ticks = 0
            _last_rx_n = rx_n

        tb.stop()
        tb.wait()
        rx_n = tb.rx_debug.num_messages() if hasattr(tb, 'rx_debug') else 0
        print(f"[bridge] DONE. RX_decoded={rx_n}", flush=True)
    else:
        try:
            _tick = 0
            while _running[0]:
                _time.sleep(0.5)
                _tick += 1
                if _tick % 10 == 0:  # every 5 seconds
                    import math as _math
                    _tx_n = tb.tx_debug.num_messages() if hasattr(tb, 'tx_debug') else 0
                    _rx_n = tb.rx_debug.num_messages() if hasattr(tb, 'rx_debug') else 0
                    _pwr = abs(tb.rx_probe.level()) if hasattr(tb, 'rx_probe') else 0
                    _pdbfs = 20 * _math.log10(_pwr) if _pwr > 0 else float('-inf')
                    _sc = tb.metric_probe.level() if hasattr(tb, 'metric_probe') else 0
                    print(
                        f"[bridge] STATUS: TX_mac_out={_tx_n}  RX_decoded={_rx_n}"
                        f"  RX_pwr={_pdbfs:.1f} dBFS (|{_pwr:.4f}|)"
                        f"  SC_metric={_sc:.4f} (thr={args.sc_threshold or 0.73:.2f})",
                        flush=True,
                    )
        except Exception:
            pass
        finally:
            tb.stop()
            tb.wait()

    print("[wifi_zmq_bridge] Stopped.")


if __name__ == "__main__":
    main()
