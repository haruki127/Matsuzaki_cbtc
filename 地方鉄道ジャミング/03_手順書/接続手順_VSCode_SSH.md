# 接続手順（引継ぎ者PC → Mac・ラズパイ）

最終更新: 2026-12-23

**引き継ぎ者の自分のPC** から、実験機2台に接続するための手順。導入（インストール）から説明する。

- **Mac（送受信Ubuntu）** … LANケーブル直結 ＋ **VS Code の Remote-SSH**（遠隔でターミナル＋ファイル編集）
- **ラズパイ5（攻撃Ubuntu）** … **Wi-Fi経由の SSH**

> 「VS Code のリモート接続」は画面まるごと映すリモートデスクトップ（VNC等）ではなく、
> **自分のPCのVS Codeから、相手のファイルとターミナルを直接いじれる**仕組みです。重い画面転送が
> ないので軽快。実際の画面を見たいとき以外はこれで十分です。
>
> 実験機側の設定（IP等）は**変更不要**。引き継ぎ者は自分のPC側だけ用意すればよい。
> 関連：[ファイル構成_MacとRaspi.md](ファイル構成_MacとRaspi.md)、[操作手順.md](操作手順.md)

---

## ★ 最初の導入に必要なもの（引き継ぎ時チェックリスト）

接続作業を始める前に、これらが揃っているか確認する。

**ハードウェア**
- [ ] 引き継ぎ者のPC（Windows想定。有線LANポート、無ければ USB-LAN アダプタ）
- [ ] LANケーブル1本（Windows ⇔ Mac 直結用）
- [ ] 実験機2台が使える状態（Mac＝MacBook Air、ラズパイ5。電源・USB-LANアダプタ等）

**ソフトウェア（引き継ぎ者PCに入れる）**
- [ ] VS Code（https://code.visualstudio.com/）
- [ ] VS Code 拡張「Remote - SSH」（Microsoft製）
- [ ] OpenSSH クライアント（Windows 10/11 は標準。`ssh -V` で確認）

**引き継ぎ時に前任者から必ずもらう情報（このファイルには書かない）**
- [ ] **Mac の `user` のパスワード**
- [ ] **ラズパイの `itl` のパスワード**
- [ ] ラズパイが繋がる Wi-Fi（SSID / パスワード）
- [ ] 電波暗箱・SDR機器（ANTSDR / HackRF×2）の保管場所と取り扱い

> パスワード類は引き継ぎ書に書かず、口頭 or パスワード管理で受け渡す（秘密情報）。
> TrainSec（シミュレーション本体）側の導入は別紙 [TrainSec引継ぎ.md](TrainSec引継ぎ.md)。

---

## 0. 接続先の一覧（実験機側。変わらない値）

| 接続先 | 方法 | アドレス / ログイン | 備考 |
|---|---|---|---|
| Mac（送受信Ubuntu） | LAN直結＋VS Code Remote-SSH | `user@192.168.100.1` | パスワードは `user` のもの |
| ラズパイ5（攻撃Ubuntu） | Wi-Fi＋SSH | `itl@<ラズパイのWi-Fi IP>` | IPは可変。4章で探す |

- Mac は ANTSDR 用に `192.168.1.100` も持っている（触らない）。
- ラズパイの IP は Wi-Fi 環境で変わる（2026-12-23時点は `172.20.10.9`）。固定ではないので毎回確認する。

---

## 1. 事前準備：VS Code と Remote-SSH 拡張の導入（引き継ぎ者PCに1回だけ）

1. **VS Code をインストール**：https://code.visualstudio.com/ からダウンロードして入れる。
2. **SSH クライアントの確認**：Windows 10/11 なら標準で `ssh` が入っている。
   PowerShell で `ssh -V` を実行し、バージョンが出ればOK（出なければ「設定 → アプリ →
   オプション機能」で「OpenSSH クライアント」を追加）。
3. **Remote-SSH 拡張を入れる**：VS Code 左の拡張アイコン（`Ctrl+Shift+X`）で
   **「Remote - SSH」**（発行元 Microsoft）を検索してインストール。
   （「Remote Development」拡張パックでも可）
4. 入れると、左下に緑色の「**><**」マークが出る。これが接続ボタン。

---

## 2. Mac への接続 ― ① 配線と自分のPCのIP設定

### 2.1 配線
- 引き継ぎ者PC と Mac を **LANケーブルで直結**（Mac側はUSB-LANアダプタ経由）。
- Mac の電源を入れる（スリープさせない）。

### 2.2 自分のPCの有線IPを `192.168.100.x` に設定（Windowsの例）
Mac が `192.168.100.1` なので、自分のPCは**同じ `192.168.100` 帯の別番号**にする（例 `192.168.100.2`）。

**設定アプリで：**
1. 「設定 → ネットワークとインターネット → イーサネット」を開く。
2. 「IP 割り当て」→「編集」→「手動」→ IPv4 を**オン**。
3. 次を入力して保存：
   - IP アドレス：`192.168.100.2`
   - サブネットマスク：`255.255.255.0`（またはプレフィックス長 `24`）
   - ゲートウェイ・DNS：**空欄でよい**（直結でネット不要のため）

**PowerShellでやる場合（アダプタ名は自分の環境に合わせる）：**
```powershell
Get-NetAdapter                       # まず有線アダプタの名前を確認
New-NetIPAddress -InterfaceAlias "イーサネット" -IPAddress 192.168.100.2 -PrefixLength 24
```

> 注意：有線アダプタに**別ネットワークのIPを一緒に振らない**。複数IPが同居すると
> 違う口から送って `Destination Host Unreachable` になることがある（過去に発生）。

---

## 3. Mac への接続 ― ② 疎通確認と VS Code 接続

### 3.1 リンクと疎通を確認
```powershell
Get-NetAdapter -Name "イーサネット" | Format-Table Name,Status,LinkSpeed   # Status が Up ならリンクOK
ping -n 2 192.168.100.1                                                      # Reply が返ればOK
```
- `Disconnected` → ケーブル/電源を見直す（これが直らないと先へ進めない＝土台）。
- `Request timed out` → リンク・IP設定（2.2）・Mac起動を確認。

### 3.2 VS Code で接続
1. 左下の緑「**><**」→「**Connect to Host...**」（または `F1` →「Remote-SSH: Connect to Host...」）。
2. 接続先に **`user@192.168.100.1`** と入力。
   - ⚠️ **`user@` を必ず付ける**。`192.168.100.1` だけだと自分PCのユーザー名でログインしようとして
     `Permission denied` になる。
3. 初回はプラットフォーム選択（**Linux**）とフィンガープリント確認（`Continue`）。
4. **パスワード**を聞かれたら `user` のパスワードを入力。
5. つながると新しいVS Codeウィンドウが開き、ターミナルとファイルツリーが Mac 側になる。
   - 作業フォルダ：`~/trainsec-sdr/veins-TrainSec/sdr/`（→[ファイル構成_MacとRaspi.md](ファイル構成_MacとRaspi.md)）。
   - 「フォルダを開く」→ 上記パスを開くとファイルを直接編集できる。

### 3.3 ファイルだけ送るなら scp（VS Code接続とは別でも可）
```powershell
scp "送りたいファイル" user@192.168.100.1:/home/user/trainsec-sdr/veins-TrainSec/sdr/
```

---

## 4. ラズパイ への接続 ― Wi-Fi経由の SSH

ラズパイは Mac と直結していない。**自分のPCとラズパイを同じ Wi-Fi につなぎ**、SSH で入る。

### 4.1 同じ Wi-Fi につなぐ
- ラズパイが接続している Wi-Fi（ゼミのテザリング等）に、自分のPCも接続する。

### 4.2 ラズパイの IP を見つける
IP は可変なので毎回探す。自分のPCで（同じWi-Fiに繋いだ状態で）：

```powershell
arp -a
```
出てきた一覧から、**MACアドレスの先頭が Raspberry Pi** の行を探す：
`2C:CF:67` / `DC:A6:32` / `B8:27:EB` / `E4:5F:01` など（2026-12-23は `2C-CF-67-0E-44-73` → `172.20.10.9`）。

見つからない / 判別しづらいときは、SSH(22番ポート)が開いている相手を探す（`<自分のWi-Fi帯>` は
`ipconfig` で自分のWi-Fi IPを見て、その先頭3つに合わせる。テザリングは通常 `/28` で `.1〜.14`）：
```powershell
1..14 | ForEach-Object { $ip="172.20.10.$_"; if((Test-NetConnection $ip -Port 22 -WarningAction SilentlyContinue).TcpTestSucceeded){ "$ip SSH開" } }
```

### 4.3 SSH で入る
```powershell
ssh itl@<ラズパイのIP>        # 例: ssh itl@172.20.10.9
```
パスワードを聞かれたら `itl` のものを入力。中身の確認なら：
```powershell
ssh itl@172.20.10.9 "ls -la ~/jammer.py; ls ~/ゼミ記録/"
```

> VS Code でラズパイを開きたいときも、同じ要領で「Connect to Host...」に
> `itl@<ラズパイのIP>` を入れればよい（手順は3.2と同じ）。

---

## 5. うまくいかないとき（Q&A）

**Q. `ping 192.168.100.1` が `Request timed out` になる。**
A. まず有線リンクを疑う。`Get-NetAdapter` の Status が `Disconnected / 0 bps` なら
物理リンクが無い＝ケーブルが挿さっていない/Macが起動していない。ケーブルを挿し直し、
Macの電源とスリープを確認する。これが直らない限り ping も VS Code も通らない（土台）。

**Q. 自分のPCのIP（192.168.100.2）が「Tentative」のままになる。**
A. 有線リンクが無いとIPが有効化されない。上と同じくリンクを復活させれば解消する。

**Q. VS Code / ssh で `Permission denied` と出る。**
A. 接続先にユーザー名を付け忘れている。必ず **`user@192.168.100.1`**（Mac）/
**`itl@<IP>`**（ラズパイ）と**ユーザー名付き**で入力する。番号だけだと自分PCのユーザー名で
ログインしようとして弾かれる。

**Q. `Destination Host Unreachable` と出る。**
A. 自分PCの有線アダプタに `192.168.100.x` 系のIPが複数、または別アダプタにも振られている。
Mac直結用のIPは**1つの口に1つだけ**にする（2.2）。

**Q. ping は通るのに VS Code の接続が進まない/固まる。**
A. 初回接続は Mac 側へ VS Code Server を転送するため時間がかかる。1〜2分待つ。
それでも進まなければ一度ウィンドウを閉じて再接続。

**Q. ラズパイが見つからない。**
A. 自分PCがラズパイと同じ Wi-Fi に繋がっているか確認。ラズパイの電源・Wi-Fi接続も確認。
その上で `arp -a`（Pi系MAC `2C:CF:67` 等）か、22番ポートのスキャン（4.2）で探す。

**Q. ラズパイ/Mac から自分PCへの ping が通らない。問題？**
A. 問題ない。相手→自分PCのpingは**自分PCのファイアウォール**で止まるだけで、
**SSH・scp には影響しない**（仕様）。

**Q.（Mac側で）ANTSDR `192.168.1.10` に ping が通らない。**
A. 電源投入後30〜60秒待つ。Macの `192.168.1.100` が消えていないか確認（ANTSDR用なので残す）。
LANアダプタ未認識なら全部つないで Mac を `sudo reboot`。

---

## 6. （任意）パスワード入力を省く＝鍵認証

毎回のパスワード入力を無くしたい場合。引き継ぎ者PCで鍵を作り、相手に登録する。

```powershell
# 自分のPCで鍵を作る（未作成なら。パスフレーズは任意）
ssh-keygen -t ed25519

# 公開鍵を Mac に登録
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh user@192.168.100.1 "mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys"

# 公開鍵を ラズパイ に登録
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh itl@<ラズパイのIP> "mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys"
```
以後、VS Code 接続・scp がパスワード無しになる。（登録時のパスワード入力は本人が行う）
