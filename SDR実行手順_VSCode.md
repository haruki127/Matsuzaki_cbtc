# SDR 実行手順（VS Code Remote - SSH）

Windows PC の VS Code から、LAN ケーブルで直結した Ubuntu PC（MacBook Air）を操作して、
TrainSec の `womFile.csv` を SDR（ANTSDR → HackRF）で送受信するまでの手順。

関連: `README_rf_link.pdf`（研究室配布の SDR 手順書。C:\sim には置いていない）、[改修ログ.md](改修ログ.md)

---

## 全体の構成

```
 Windows PC                    Ubuntu PC (MacBook Air)              SDR 機器
 192.168.100.2   ── LAN ──    192.168.100.1
 (VS Code で操作)              enx00e04c0254e7 [to-windows]
                               192.168.1.100   ── LAN ──           ANTSDR E200 (192.168.1.10)
                               enx5c857e3bb37d [Wired connection 1]
                               USB             ──────────          HackRF One
```

- 操作は **Windows** の画面で行うが、プログラムは **Ubuntu 上で動く**（SDR 機器が Ubuntu につながっているため）
- `192.168.100.x` はケーブル直結の中だけで使う番号。**家など外部からは接続できない**

| 項目 | 値 |
|---|---|
| Ubuntu のユーザー名 | `user` |
| SDR プログラムの場所（Ubuntu） | `~/trainsec-sdr/veins-TrainSec/sdr/cbtc_rf_link.py` |
| 送る CSV の元（Windows） | `C:\sim\veins-TrainSec\cbtc-simulations\<シナリオ名>\womFile.csv` |

---

## A. 初回だけ行う設定

### A-1. Windows の IP アドレス

`Windowsキー + R` → `ncpa.cpl` → 「イーサネット」を右クリック → プロパティ →
「インターネット プロトコル バージョン 4 (TCP/IPv4)」→ 次の IP アドレスを使う

| 項目 | 値 |
|---|---|
| IP アドレス | `192.168.100.2` |
| サブネットマスク | `255.255.255.0` |
| デフォルトゲートウェイ / DNS | 空のまま |

### A-2. Ubuntu の IP アドレス（設定済み）

Windows につながる口 `enx00e04c0254e7` 専用の設定 `to-windows` を作成済み。再起動しても残る。

```bash
sudo nmcli connection add type ethernet ifname enx00e04c0254e7 con-name to-windows ipv4.method manual ipv4.addresses 192.168.100.1/24
```

**注意**: `192.168.100.1` は `to-windows` 以外の設定（Wired connection 1 / 2）に入れないこと。
複数の口に同じ番号があると、違う口から送ってしまい通信できなくなる。
`Wired connection 1` の `192.168.1.100` は ANTSDR 用なので**消さない**。

### A-3. VS Code の準備（Windows）

1. 拡張機能（左の四角4つのアイコン）で **Microsoft 製「Remote - SSH」** をインストール
2. `Ctrl + ,` で設定を開き、次の2つを設定する

| 設定名 | 値 | 理由 |
|---|---|---|
| `remote.SSH.localServerDownload` | `always` | Ubuntu はインターネットにつながっていないため、部品を Windows 側で取得して送る |
| `remote.SSH.remotePlatform` | 項目 `192.168.100.1` / 値 `linux` | 接続のたびに OS を聞かれないようにする |

---

## B. 毎回の手順

### B-1. 接続を確認する（Windows の PowerShell）

```powershell
ping 192.168.100.1
```

`192.168.100.1 からの応答` が出れば OK。

### B-2. VS Code で Ubuntu に接続する

1. `F1` → `Remote-SSH: Connect to Host` → **`user@192.168.100.1` と入力**して Enter
   - 候補に出る `192.168.100.1`（`user@` なし）は**選ばない**。Windows のユーザー名（`haruk`）で
     ログインしようとして、正しいパスワードでも `Permission denied` になる
2. 画面**上部**の入力欄に Ubuntu のパスワードを入力して Enter（接続・フォルダを開く時など 2〜3 回聞かれるのは正常）
   - 入力欄以外をクリックするとキャンセルされる（`Connecting was canceled`）。その場合は Retry
3. 左下に `SSH: 192.168.100.1` と出れば接続完了
4. 「フォルダーを開く」→ `/home/user/trainsec-sdr/veins-TrainSec/sdr`
5. 「Do you trust the authors...」→ **Trust Folder & Continue**

### B-3. CSV を Ubuntu に送る

VS Code 左のファイル一覧に、Windows のエクスプローラーから `womFile.csv` をドラッグ＆ドロップする。
どのシナリオか分かるよう、送った後に名前を変えておく（例: `womFile_ts-jam-jp-02.csv`）。

コマンドで送る場合（Windows の PowerShell）:

```powershell
scp "C:\sim\veins-TrainSec\cbtc-simulations\ts-jam-jp-02\womFile.csv" user@192.168.100.1:~/womFile_ts-jam-jp-02.csv
```

`scp` はコピーなので、Windows 側の元ファイルは消えない。

### B-4. SDR 機器を確認する（VS Code のターミナル = Ubuntu）

メニュー「ターミナル」→「新しいターミナル」で開く。

```bash
cd ~/trainsec-sdr/veins-TrainSec/sdr
ping -c 2 192.168.1.10
hackrf_info
```

| 確認 | OK の表示 |
|---|---|
| ANTSDR | `2 received`（電源投入後 30〜60 秒待つ） |
| HackRF | `Found HackRF` |
| 配線（有線モード） | ANTSDR ─ SMA ─ **30dB 減衰器** ─ SMA ─ HackRF |

### B-5. 実行する

```bash
python3 cbtc_rf_link.py --csv ~/womFile_ts-jam-jp-02.csv --work /tmp/cbtc_rf_jp02
```

| オプション | 意味 |
|---|---|
| `--csv` | 読む CSV。指定しないと `../cbtc-simulations/cbtc-sim1/womFile.csv`（元から入っているもの）を読む |
| `--work` | 作業フォルダ（既定 `/tmp/cbtc_rf`）。シナリオごとに分けると、前回のデータの使い回しや上書きを防げる |
| `--link ota` | 電波暗箱内のアンテナで送受信する場合に付ける（既定は有線 `wired`） |
| `--per-type N` | 攻撃種別ごとの送信フレーム数（既定 3 → 計 9 フレーム） |
| `--rebuild` / `--recalibrate` | フレームの作り直し / 周波数校正のやり直し |

全オプションは `python3 cbtc_rf_link.py --help` で確認できる。

入力ミスを防ぐコツ: ファイル名は途中まで打って **Tab キー**で補完する。

### B-6. 結果を保存・共有する

- ターミナルの文字を選択して `Ctrl + C` → そのまま貼り付けられる
- 画面表示と同時にファイルにも残す場合（**送受信をもう一度行う**ことに注意）:

```bash
python3 cbtc_rf_link.py --csv ~/womFile_ts-jam-jp-02.csv --work /tmp/cbtc_rf_jp02 2>&1 | tee ~/result_jp02.txt
```

- Ubuntu のファイルを Windows に持ってくる: VS Code 左のファイルを右クリック →「ダウンロード」

---

## C. うまくいかないとき

| 症状 | 原因と対処 |
|---|---|
| VS Code が `Could not establish connection` | B-1 の ping を確認。通らなければケーブルと A-1 / A-2 の IP 設定を確認 |
| パスワードを何度も聞かれて `Could not establish connection` | ユーザー名が違う。`192.168.100.1` ではなく `user@192.168.100.1` で接続する |
| ANTSDR に `Network is unreachable` | 2.5G アダプタ未認識。`lsusb \| grep -i ethernet` が 1 行なら全部つないで `sudo reboot` |
| `ping: invalid argument` | `-c` の後ろの回数が抜けている。`ping -c 2 192.168.1.10` |
| Ubuntu → Windows の ping だけ通らない | Windows のファイアウォールが ping を止めているだけ。SSH・scp は使えるので対処不要 |
| ping で `Destination Host Unreachable` | `192.168.100.1` が複数の口に入っている。`ip route get 192.168.100.2` の `dev` が `enx00e04c0254e7` か確認 |
| `CSV が見つかりません` | ファイル名・パスの打ち間違い（例: `womFilr`）。Tab 補完を使う |
| 作業フォルダを作れない | `/temp` ではなく `/tmp` |
| ANTSDR に ping が通らない | 電源投入後 30〜60 秒待つ。`ip -br address` で `192.168.1.100` が残っているか確認 |
| Ubuntu に「There are upgrades...」の通知 | 実験中は閉じる。更新するとライブラリが変わり実験環境が変わるおそれがある（管理者に確認） |
| `Address already in use` | 前回のプロセスが残っている。`pkill -f wifi_zmq_bridge` の後に再実行 |
| 受信 0 件・周波数ずれ | 配線と減衰器を確認。`--recalibrate` を付けて再実行 |

---

## D. 元に戻す

```bash
sudo nmcli connection delete to-windows
```

Windows: 設定 → ネットワークとインターネット → イーサネット → IP 割り当ての「編集」→「自動 (DHCP)」
