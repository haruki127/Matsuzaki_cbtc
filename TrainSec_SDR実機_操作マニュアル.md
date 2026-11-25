# TrainSec SDR実機実験 操作マニュアル（共同研究者向け）

最終更新: 2026-11-25

CBTCデータを実際の電波（802.11p）で送受信し、ジャミング（妨害）の効果を評価するための
操作手順。起動から妨害実験までを、この1本で通して行える。

関連: [構成図（TS-JAM-JP-02_構成図.png）](TS-JAM-JP-02_構成図.png) /
[改修ログ.md](改修ログ.md) / [SDR実行手順_VSCode.md](SDR実行手順_VSCode.md) /
[TS-JAM-JP-02_実機ジャミング設計メモ.md](TS-JAM-JP-02_実機ジャミング設計メモ.md)

---

## 0. 全体像

### 機器の役割
| 機器 | 役割 | 備考 |
|---|---|---|
| 送受信Ubuntu (Mac) | 測定の制御。ここで直接操作。ANTSDR(送信)とHackRF(受信)を動かす | ANTSDR側 192.168.1.100 |
| ANTSDR E200 | CBTC信号の送信機（地上局役） | 192.168.1.10 |
| HackRF One #1 | CBTC信号の受信・復号（車上役）。送受信Ubuntuに接続 | Serial 57b068dc22113b63 |
| 攻撃Ubuntu (ラズパイ4) | 妨害送信（独立。他機とケーブルで繋がない） | ユーザー itl |
| HackRF One #2 | 妨害波の送信。攻撃Ubuntuに接続 | Serial …88869dc296ba21b |

### 2つのリンク方式
- **有線**: ANTSDRとHackRFをSMAケーブルで直結。手軽な確認用（`--link wired`、既定）。
- **OTA**: 電波暗箱の中でアンテナ送受信。妨害実験はこちら（`--link ota`）。

### 周波数
- **5.89GHz**（既定の実績帯。有線・OTAとも復号成功）
- **2.4GHz**（`--freq 2.412e9`。日本の実CBTC帯だが、現状OTA/有線とも復号が未成立＝調査中）
- 切替は `--freq` で行う。

### 安全（最重要）
妨害電波の送信は **電波暗箱（シールドボックス）の扉を閉じた中だけ** で行う。
5.89GHz / 2.4GHz を箱の外に出すのは電波法に抵触し、周囲の機器に影響する。厳守。

---

## 1. 起動と接続

### 1.1 電源・配線
1. ANTSDR、HackRF(受信)、送受信Ubuntu(Mac)、攻撃Ubuntu(ラズパイ4)の電源を入れる。
2. ネットワーク（LANケーブル）: 送受信Ubuntu(Mac) ⇔ ANTSDR … `192.168.1.x`
   （Mac側 192.168.1.100 / ANTSDR 192.168.1.10）
3. ANTSDRは電源投入後 30〜60秒ほどで起動する。

### 1.2 送受信Ubuntu(Mac)で操作を始める
送受信Ubuntu(Mac)を直接操作する。デスクトップでターミナルを開き、作業フォルダへ移動する。
```bash
cd ~/trainsec-sdr/veins-TrainSec/sdr
```

### 1.3 機器の確認（送受信Ubuntuのターミナルで）
```bash
cd ~/trainsec-sdr/veins-TrainSec/sdr
ping -c 2 192.168.1.10     # ANTSDR。2 received ならOK
hackrf_info                # 受信HackRF。Found HackRF ならOK
```

---

## 2. 測定の実行（妨害なし）

CBTCデータを送受信して復号できるかを確認する。送信3フレーム→受信3フレームで
`全フレーム FCS PASS` が出れば成功。

### 2.1 有線モード（SMA直結）
```bash
python3 cbtc_rf_link.py --csv ~/womFile.csv --work /tmp/cbtc --freq 5.89e9
```

### 2.2 OTAモード（電波暗箱）
1. ANTSDRとHackRFにアンテナを装着し、電波暗箱に入れて扉を閉じる（偏波＝向きを揃える）。
2. 実行:
```bash
python3 cbtc_rf_link.py --csv ~/womFile.csv --work /tmp/cbtc_ota --freq 5.89e9 --link ota
```

### 2.3 周波数の切替
- 5.89GHz: `--freq 5.89e9`
- 2.4GHz: `--freq 2.412e9`（※2.4GHzは現状復号できない。調査中）

### 2.4 受信レベルの調整（必要時）
受信が強すぎ/弱すぎる場合に手動調整:
```bash
python3 cbtc_rf_link.py ... --rx-lna 24 --rx-vga 32
```
目安: 受信レベル RMS -20〜-30 dBFS、クリップ率 ほぼ0%。

---

## 3. 妨害（ジャミング）実験

妨害は電波（空間）で当てるため、**測定側はOTA（アンテナ）**であること。妨害は
攻撃Ubuntu(ラズパイ4)が独立して出し、測定とはケーブルで繋がない（電波だけで効く）。

### 3.1 攻撃Ubuntu(ラズパイ4)側の準備
1. 妨害用HackRF(#2)を攻撃Ubuntu(ラズパイ4)にUSB接続（**データ通信対応ケーブル必須**。充電専用は不可）。
2. 5.9GHz帯アンテナを装着し、測定側アンテナと一緒に電波暗箱へ。偏波を揃える。
3. 認識確認:
```bash
hackrf_info                # Found HackRF ならOK
```

### 3.2 妨害モデル（4種）と予定表の確認（電波は出ない）
```bash
python3 ~/jammer.py --pattern continuous --duration 10 --freq 5.89e9 --dry-run
```
`--pattern` に none / continuous / periodic / random を指定できる。

| モデル | 妨害の出し方 |
|---|---|
| none | 出さない（基準） |
| continuous | ずっとON |
| periodic | 5秒ON / 5秒OFF |
| random | 5秒ごとにON/OFFを確率0.5で抽選 |

### 3.3 妨害実験の手順（妨害と測定を同時に動かす）
1. **攻撃Ubuntu(ラズパイ4)で妨害を開始**（扉を閉じてから。確認に `y`）:
```bash
python3 ~/jammer.py --pattern continuous --duration 90 --freq 5.89e9 --transmit --tx-gain 47
```
2. **その90秒の間に、送受信Ubuntu(Mac)で測定を実行**:
```bash
python3 cbtc_rf_link.py --csv ~/womFile.csv --work /tmp/cbtc_jam --freq 5.89e9 --link ota
```
3. 妨害なし(3/3)と比べ、復号が落ちれば妨害が効いている。

### 3.4 出力・向きの調整
- 妨害が弱い（復号が落ちない）→ `--tx-gain` を上げる（最大47）／アンテナの偏波を揃える・近づける。
- 乱数の再現性が要る（random）→ `--seed <整数>` を付ける。

---

## 4. うまくいかないとき（トラブル対処）

| 症状 | 対処 |
|---|---|
| HackRFが認識しない（No HackRF boards found / lsusbに無い） | **充電専用ケーブルが原因のことが多い**。データ対応ケーブルに交換、挿し直し、別ポート |
| ANTSDRに ping が通らない | 電源投入後30〜60秒待つ。`ip -br address` で `192.168.1.100` を確認。LANアダプタ未認識なら全部つないで `sudo reboot` |
| `Address already in use` | `pkill -f wifi_zmq_bridge` の後に再実行 |
| OTAで受信が弱い | 偏波を揃える（直交で約20dB損）。`--rx-lna` `--rx-vga` で調整 |
| 2.4GHzで復号0 | 既知の未解決課題（帯域固有）。当面は5.89GHzで実施 |

---

## 5. 現在の状況（引き継ぎメモ 2026-11-25時点）

- **5.89GHz**: 有線・OTAとも復号成功（3フレーム全FCS PASS）。
- **2.4GHz**: 復号が未成立（信号は届くが同期しない。調査中）。
- **妨害**: 連続妨害で 3/3 → 2/3 を確認（ジャミング成立）。出力を上げて0/3近くまで落とすのが
  次の作業。そのあと4モデル（なし/連続/周期/ランダム）の比較測定へ。
- 周期・ランダムの評価は、CBTC送信をON/OFF周期より長くして平均で見る（設計メモ参照）。
