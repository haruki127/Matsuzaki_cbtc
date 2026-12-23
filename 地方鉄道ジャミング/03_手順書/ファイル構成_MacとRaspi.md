# Mac・ラズパイ内のファイル構成（引継ぎ用）

最終更新: 2026-12-23

実機2台（**送受信Ubuntu＝Mac** と **攻撃Ubuntu＝ラズパイ5**）の中に、どのファイルが
どこにあるかをまとめたもの。引継ぎ・トラブル時の「どこを見ればいいか」の地図。

> **照合状況：Mac・ラズパイとも実機照合済み（2026-12-23）** — 両機の `ls` 出力と
> 突き合わせ、実在ファイルを反映済み。
>
> 関連：[接続手順_VSCode_SSH.md](接続手順_VSCode_SSH.md)、[操作手順.md](操作手順.md)、[記録手順_ゼミ.md](記録手順_ゼミ.md)、
> [_スクリプト補完メモ.md](../01_実機スクリプト/_スクリプト補完メモ.md)、
> 改修ログ `2026-10-14 SDR実行手順（VS Code Remote - SSH）`

---

## 0. 2台の位置づけ

| 機器 | 役割 | ユーザー名 | ホーム | IP |
|---|---|---|---|---|
| 送受信Ubuntu（Mac / MacBook Air上のUbuntu） | 測定の制御。ANTSDR送信＋HackRF受信を動かす | `user` | `/home/user` | `192.168.100.1`（Windows直結）/ `192.168.1.100`（ANTSDR側） |
| 攻撃Ubuntu（ラズパイ5） | 妨害送信（独立。他機とケーブルで繋がない） | `itl` | `/home/itl` | `172.20.10.9`（2026-12-23時点、Wi-Fiテザリング下。固定ではない） |

---

## 1. Mac（送受信Ubuntu, `user`）

### 1.1 スクリプト置き場
```
/home/user/trainsec-sdr/veins-TrainSec/sdr/
```
ここに `.py` が **9本**（照合済み：すべて実在を確認）。各スクリプトは自分の場所を
自動で見つけるので、置き場所自体は自由（この一式が標準の置き場）。

| ファイル | 役割 |
|---|---|
| `cbtc_rf_link.py` | **メイン**。送受信の制御（周波数・リンク・フレーム数・CSV/PCAP出力・窓分割）。最新 12/9更新 |
| `transmit.py` | 送信処理 |
| `antsdr_tx.py` | ANTSDR からの IQ 送出 |
| `antsdr_loopback.py` | ANTSDR ループバック |
| `rx_cs8_to_cf32.py` | 受信 IQ 変換（cs8 → cf32） |
| `packet_format.py` | パケット整形 |
| `wifi_zmq_bridge.py` | 802.11p / ZMQ ブリッジ |
| `receive.py` | 受信 → CSV → `/detect` POST |
| `jammer.py` | 妨害送信（※ラズパイ側にも必要。Mac側にあるのは参照用） |

同じフォルダにある**その他のファイル**（照合で判明。本体動作には上記9本で足りる）：

| ファイル/フォルダ | 種別 | 備考 |
|---|---|---|
| `cbtc_rf_link.py.bak` | バックアップ | 旧版（12/2）。消さずに残してある |
| `cfo_sweep.sh` / `cfo_fine_sweep.sh` | シェル | CFO（周波数オフセット）掃引の補助スクリプト |
| `README_rf_link.md` / `README_rf_link.pdf` | ドキュメント | RFリンクの説明 |
| `README_sdr.md` / `requirements_sdr.txt` | ドキュメント | SDR環境の説明と依存パッケージ |
| `tests/` | フォルダ | テスト一式 |
| `sdr_all/` | フォルダ | （中身未確認） |
| `__pycache__/` | フォルダ | Python キャッシュ（自動生成） |
| `0` / `tmp_received_batch_000.csv` | 一時・残骸 | 空ファイルと一時CSV。無視してよい |

> このリポジトリの [`01_実機スクリプト/`](../01_実機スクリプト/) に入っているのは
> **手元にあった5本**（`cbtc_rf_link.py` / `wifi_zmq_bridge.py` / `antsdr_tx.py` /
> `receive.py` / `jammer.py`）。残り4本（`transmit.py` / `rx_cs8_to_cf32.py` /
> `packet_format.py` / `antsdr_loopback.py`）は Mac 側が原本。詳細は
> [_スクリプト補完メモ.md](../01_実機スクリプト/_スクリプト補完メモ.md)。

### 1.2 入力データ
| パス | 中身 |
|---|---|
| `/home/user/womFile.csv` | 送信する CBTC（WOM）データ。約21MB（照合済み）。`cbtc_rf_link.py --csv` で指定 |
| （既定）`cbtc-sim1/womFile.csv` | `--csv` 未指定時に読む既定ファイル |

### 1.3 計測結果の保存先
```
/home/user/ゼミ記録/{none, continuous, periodic, random}/
```
各パターンのフォルダに、1回の計測で以下が残る（持ち帰りデータの実例＝ローカル
`C:\sim\zemi_20261209\mac\<pattern>\` と同じ構成）：

| ファイル | 中身 |
|---|---|
| `run_<時刻>.log` | 計測の全ログ（実時刻入り） |
| `run_<時刻>_meta.json` | 計測条件・開始終了時刻 |
| `capture.pcap` / `capture_<時刻>.pcap` | 受信パケット（時刻つき。時間軸として重要） |
| `received.csv` / `received_<時刻>.csv` | 復号できた中身 |
| `decode.log` | 復号ログ |
| `frame*.cf32` | 受信 IQ 波形（フレーム単位。none フォルダに多数） |
| `rx.cs8` / `rx_decim.cf32` | 受信した生IQ（cs8）とデシメート後（cf32） |
| `tx_frames.cf32` / `tx_frames.json` | 送信フレームのIQとメタ |
| `row1.csv` | 送信元データの一部（抜き出し） |
| `clock_mac.txt` | Mac 側の時計記録（2台の時刻ズレ合わせ用） |
| `windows_<時刻>/win_NNN.log` / `win_NNN.pcap` | 窓分割（2秒窓）ごとの復号ログ・パケット（win_000〜024 の25窓） |
| `windows_<時刻>.csv` | 窓ごとの復号数サマリ（上のフォルダの集計） |

> ※ 各パターンのフォルダに全部が揃うとは限らない（計測条件で生成物が変わる）。
> 上は continuous/none で実在を確認した顔ぶれ。

---

## 2. ラズパイ5（攻撃Ubuntu, `itl`）

### 2.1 スクリプト置き場
```
/home/itl/jammer.py
```
妨害送信スクリプト1本（なし/連続/周期/ランダム）。照合済み（13237バイト・12/9更新）。

> Mac 側にも `jammer.py` はあるが 9902バイト・10/17 と**別物（古い）**。実験で実際に
> 使われた最新版は**このラズパイ側**。配布・引継ぎ時はラズパイの `jammer.py` が原本。

### 2.2 計測結果の保存先
```
/home/itl/ゼミ記録/{continuous, periodic, random, test}/
```
（持ち帰りデータ `C:\sim\zemi_20261209\raspi\<pattern>\` に対応）：

| ファイル | 中身 |
|---|---|
| `jammer_<時刻>_<pattern>.log` | 妨害の全ログ（実時刻入り） |
| `jammer_<時刻>_<pattern>.events.csv` | 妨害 ON/OFF の実時刻トレース（レベル2解析の素材） |
| `clock_raspi.txt` | ラズパイ側の時計記録（2台の時刻ズレ合わせ用） |

> - **`none` フォルダは無い**（妨害なし＝jammer を動かさないため、ラズパイ側には記録が出ない）。
>   Mac 側には `none` があるので非対称。
> - `test/` はゼミ前のドライラン（`jammer_20261209_145226_periodic.log` のみ）。本計測ではない。
> - 各パターンに複数の `jammer_*` があるのは、12/2 と 12/9 の複数回ぶん。本番は 12/9 の回。

---

## 3. ANTSDR / HackRF×2

単体のファイル・ログは持たない。動作はすべて上の2台のホスト側ログと `capture.pcap`
に記録される。

| 機器 | 接続先 | 識別 |
|---|---|---|
| ANTSDR E200（送信・地上局役） | Mac（`192.168.1.10`） | — |
| HackRF One #1（受信・車上役） | Mac（USB） | Serial `57b068dc22113b63` |
| HackRF One #2（妨害送信） | ラズパイ5（USB） | Serial `…88869dc296ba21b` |

---

## 4. 2台間・Windowsとのつながり（配線とIP）

```
Windows PC ──LAN直結── Mac(送受信Ubuntu)
  192.168.100.2            192.168.100.1   ←VS Code Remote-SSH: user@192.168.100.1
                           192.168.1.100 ──LAN── ANTSDR E200 (192.168.1.10)
                                   └─USB─ HackRF #1（受信）

ラズパイ5(攻撃Ubuntu) ──USB── HackRF #2（妨害送信）   ※測定側とはケーブルで繋がない（電波だけ）
```

- Windows から Mac へは **VS Code の Remote-SSH** で `user@192.168.100.1`（`user@` 必須）。
  → つなぎ方の詳細は [接続手順_VSCode_SSH.md](接続手順_VSCode_SSH.md)。
- scp 例：`scp <file> user@192.168.100.1:/home/user/trainsec-sdr/veins-TrainSec/sdr/`
- ケーブル直結のため、研究室外（自宅など）からは接続不可。

---

## 5. 持ち帰り済みデータ（ローカルの対応）

| 実機 | ローカル |
|---|---|
| Mac `~/ゼミ記録/<pattern>/` | `C:\sim\zemi_20261209\mac\<pattern>\` |
| ラズパイ `~/ゼミ記録/<pattern>/` | `C:\sim\zemi_20261209\raspi\<pattern>\` |

---

## 6. 実機で照合するコマンド

Mac に繋がっているとき、VS Code の SSH ターミナル（または Mac のターミナル）で下を実行し、
結果をこのファイルに反映すると「記録ベース」から「照合済み」に格上げできる。

Mac（送受信Ubuntu）側：
```bash
# スクリプト一式
ls -la ~/trainsec-sdr/veins-TrainSec/sdr/
# 入力CSVと記録フォルダ
ls -la ~/womFile.csv
ls -R ~/ゼミ記録/ | head -100
```

ラズパイ（攻撃Ubuntu）側 — WindowsのWi-Fiから直接SSHで届く（2026-12-23実績）：
```powershell
ssh itl@172.20.10.9 "ls -la ~/jammer.py; echo ---; ls -R ~/ゼミ記録/ | head -80"
```
> ラズパイのIPは固定ではない（この日はWi-Fiテザリング下で `172.20.10.9`）。見つからない
> ときは、このPCで同じWi-Fiに繋いで `arp -a`、または `Test-NetConnection <候補> -Port 22`。
> Pi系のMAC OUIは `2C:CF:67` / `DC:A6:32` / `B8:27:EB` など（この日は `2C:CF:67:0E:44:73`）。

> 照合して実機と違う点があれば本文を直し、冒頭の照合日付を更新する。
