# TrainSec（シミュレーション）引継ぎ書

最終更新: 2026-12-23

実機実験（SDRジャミング）の裏付けに使う **シミュレーション本体 = TrainSec** の引継ぎ書。
導入 → 起動 → **実機結果の再現** までを、引き継ぎ者がこの1本で辿れるようにまとめる。

> 実機側（Mac・ラズパイへの接続）は別紙 [接続手順_VSCode_SSH.md](接続手順_VSCode_SSH.md)。
> 全変更履歴は `<repo>\改修ログ.md`、毎回の起動要点は [起動手順メモ.md](起動手順メモ.md)。

---

## 1. TrainSec とは / どこにあるか

- **TrainSec** = OMNeT++ / Veins / SUMO で CBTC（無線式列車制御）を再現するシミュレータ。
- 本研究のシナリオは **`ts-jam-jp-02`**（地方鉄道・単線・西駅0m − 中央駅2500m − 東駅5000m、
  中央駅の地上局 `wsu[1]` を妨害対象）。
- 場所（**移動・改名しない**。NED名・XML・ビルドに深く結合していて壊れる）:
  ```
  <repo>\veins-TrainSec\cbtc-simulations\ts-jam-jp-02\
  ```
  （`<repo>` はリポジトリの置き場所。この環境では `C:\sim`。以下同様に読み替え。）

---

## 2. 最初の導入に必要なもの

**ソフトウェア（この環境では `<repo>`=`C:\sim` に導入済み。別PCに移すとき用）**

| ソフト | バージョン | 場所（この環境） |
|---|---|---|
| OMNeT++ | **5.6.2** | `<repo>\omnetpp-5.6.2` |
| SUMO | **1.9.2** | `C:\Program Files (x86)\Eclipse\Sumo`（SUMOの既定インストール先） |
| Veins | 5.1 | `<repo>\veins-veins-5.1`（TrainSecは `<repo>\veins-TrainSec`） |
| Python3（デーモン実行用） | 3.11 | PATH上の `python`（この環境は `C:\Users\haruk\...\Python311`） |

> 表の `<repo>` 系はこの環境での場所の例。別PCでは各自の配置に読み替え、
> 場所が違う分は環境変数 `OMNET` / `SUMO_HOME` / `PYTHON` で指定する（下記）。

- 導入手順の詳細は [セットアップ手順.md](セットアップ手順.md)。
- **別PCで動かす場合**、`run.sh` は環境変数 `OMNET` / `SUMO_HOME` で場所を上書きできる
  （未設定ならこの環境の既定値）。自分の場所を設定すればよい。

**初回セットアップで直した3点**（記録・通常は再実行不要／[起動手順メモ.md](起動手順メモ.md) に詳細）
1. `veins-TrainSec/bin/` が無くビルド不可 → 作成・`./configure`・`make MODE=release`。
2. `.cproject` 破損でIDE実行が落ちる → 正常版で置換（壊れた元は `.cproject.broken-backup`）。
3. SUMO起動デーモン `veins_launchd` 欠落 → コピーで補完。

---

## 3. 起動のしかた（毎回）

MinGWシェル（`<repo>\omnetpp-5.6.2\mingwenv.cmd`）を**2つ**開く。

（MinGWシェル＝`<repo>\omnetpp-5.6.2\mingwenv.cmd`。`/c/sim` は各自の `<repo>` に読み替え。）

**シェル①：SUMO起動デーモン（開いたまま）**
```bash
cd <repo>/veins-TrainSec/cbtc-simulations/ts-jam-jp-01
bash daemon.sh          # 画面で見たいなら: bash daemon.sh gui
```
`Listening on port 9999` が出れば成功。**デーモンは必ず1つだけ**（二重起動が 10053 の原因）。

**シェル②：実行**
```bash
cd <repo>/veins-TrainSec/cbtc-simulations/ts-jam-jp-02
bash run.sh Sparse-Continuous            # 連続妨害（列車が止まる）
bash run.sh Sparse-Continuous west gui   # 画面(Qtenv)で見ながら
```
`bash run.sh [条件名] [編成] [gui]`。実行後に主要数値（遮断WOM数・走行距離・情報の古さ最大・
非常停止回数・到達可否）を自動表示。

**条件名**（省略時 `Sparse-Baseline`）

| Config | 通信 | 妨害 |
|---|---|---|
| `Sparse-Baseline` | 疎（電波500m・失効120秒） | なし |
| `Sparse-Continuous` | 疎 | 連続 ←**止まる** |
| `Sparse-Periodic` / `Sparse-Random` | 疎 | 周期 / ランダム |
| `Dense-*` | 密（電波1250m・失効10秒） | 同上 |
| `Sparse-Trace` | 疎 | **実測トレース（TRACE/J4）** ← 実機再現用。4章 |

**編成**（省略時 `west`）：`west`（東→西・主）/ `single`（西→東）/ `pair`（同方向2本）/
`opposing`（**使用不可**・単線で正面衝突）。

> **「一瞬で終わる」のは正常**：既定 Cmdenv は画面なしで全速計算し、900秒ぶんが約2秒で終わる。
> 動きを見たいときだけ第3引数に `gui`。

---

## 4. ★ 実機結果の再現（研究の本旨＝軸B「simと実機の差」）

実機で測った妨害の効き方を sim に反映し、「シミュと実機の差」を**2層**で見る。

### 4.1 2層の考え方
- **Level 1（リンク層）**：実機の**復号率**と sim の WOM 到達を比べる。
  実機の復号率（90フレーム中）＝ none 96.7% / 連続 **14.4%（13/90）** / 周期 53.3% / ランダム 57.8%。
  → 「連続でも実機は約14%漏れる」のが肝。sim の連続は `dropProbability=1.0`＝100%遮断の理想。
- **Level 2（列車挙動）**：実機の妨害ON/OFF（または実測遮断率）を sim の列車に効かせ、
  **到達できるか・非常停止するか**で差を見る。これが TRACE(J4)。

### 4.2 実機記録 → sim入力（TRACE）への変換
攻撃側ラズパイの `jammer_*.events.csv`（妨害ON/OFFの実時刻）を、sim が読む
`start_s,end_s,drop_prob`（妨害セッション開始を0とした相対秒）へ変換する。
```bash
cd <repo>/veins-TrainSec/cbtc-simulations/ts-jam-jp-02
python make_trace.py --events <jammer_*.events.csv> --out trace.csv [--drop-prob 1.0] [--from actual]
```
- `--drop-prob` … ON区間で1メッセージが落ちる確率（既定1.0）。実測遮断率に差し替え可。
- `--from actual`（既定）… 実イベントのepoch（ジッタ込み）/ `planned` … 予定表で区間化。

**作成済みのトレース**（`ts-jam-jp-02/` 直下。再生成不要でそのまま使える）：

| ファイル | 中身 |
|---|---|
| `trace_ideal_continuous.csv` | `0,3000,1.0`（sim理想＝100%遮断） |
| `trace_real_continuous.csv` | `0,3000,0.856`（実機の実測遮断率 1−13/90） |
| `trace_real_periodic.csv` / `trace_real_random.csv` | 実機の周期/ランダムの妨害スケジュールを区間化 |
| `trace_from_real_*_{90s,raw}.csv` | 変換の素（実機events由来の生区間） |
| `trace_sweep_0.80〜1.00.csv` | 遮断率スイープ（感度解析。卒論まとめからは除外・内部保持） |

### 4.3 トレースを流して実行する
`Sparse-Trace` 構成で、トレースCSVを実行時に絶対パスで指定する（30回反復の例）：
```bash
# シェル①でデーモンを起動済みのこと（ts-jam-jp-01 で bash daemon.sh）
cd <repo>/veins-TrainSec/cbtc-simulations/ts-jam-jp-02
TRACE="$(pwd)/trace_real_continuous.csv"       # カレント=上のフォルダなので絶対パスになる
opp_run_release -l ../../src/veins -n "../../src/veins;../../examples/veins;." \
  --image-path=../../images -u Cmdenv -c Sparse-Trace \
  --*.manager.launchConfig='xmldoc("ts-jam-jp-02-single.launchd.xml")' \
  --*.wsu[1].appl.jammingTraceFile="\"$TRACE\"" \
  --result-dir=results_real_continuous --repeat=30 omnetpp.ini
```
- `jammingTraceFile` にはトレースの**絶対パス**が要る。上のように `$(pwd)` で組むと置き場所に
  依存せず絶対パスになる（opp には `"\"$TRACE\""` で二重引用符つきの文字列として渡す）。
- トレースを差し替えれば周期/ランダムも同様（`trace_real_periodic.csv` / `trace_real_random.csv`、
  `--result-dir` も `results_real_periodic` 等に変える）。
- `--result-dir` を分けないと前の結果を上書きする。既存の `results_real_continuous/` 等が
  2026-12-09の成果。
- ⚠️ `run.sh` は第4引数以降を opp に**転送しない**（$1/$2/$3のみ使用）。トレース指定を含む
  実行は上の `opp_run_release` を直接使う。画面で1回見たいときは `-u Cmdenv` を `-u Qtenv` に、
  `--repeat=30` を外す。

### 4.4 集計
30回ぶんの `.sca` をまとめる：
```bash
python summarize_ts_jam_jp_02.py     # results_*/ を集計（未到達率・非常停止率・情報の古さ等）
```

### 4.5 再現できるはずの数値（2026-12-09の結果＝答え合わせ用）

| パターン | sim native（モデル妨害） 未到達/非常停止/古さ最大 | 実測トレース 未到達/非常停止/古さ最大 |
|---|---|---|
| 連続 | 100% / 100% /（停止・2957s） | **0% / 6.7% / 128.2s** |
| 周期 | 0% / 0% / 105.8s | 0% / 0% / 105.8s（**完全一致**） |
| ランダム | 3.3% / 16.7% / 2771s | 0% / 0% / 101.9s |

連続のみ理想(drop=1.0)と実測(0.856)で結果が**正反対**（理想は中央駅手前2418mで永久停止＝未到達、
実測は漏れたWOMが120秒失効の直前で古さをリセットし続けてほぼ完走）。
→ **結論：simは連続妨害の効果を過大評価するが、間欠（周期・ランダム）では実機とよく合う。**
詳細は [04_記録/実機トレースsim列車影響_Level2_20261209.md](../04_記録/実機トレースsim列車影響_Level2_20261209.md)、
まとめは [04_記録/実験まとめ_地方鉄道CBTCジャミング_20261215.md](../04_記録/実験まとめ_地方鉄道CBTCジャミング_20261215.md)
（図つきHTML版も同フォルダ）。

---

## 5. うまくいかないとき（Q&A）

**Q. `run.sh` が「SUMO起動デーモンが動いていません」で止まる。**
A. シェル①のデーモンが落ちている。`ts-jam-jp-01` で `bash daemon.sh` を起動し直す。
`Listening on port 9999` を確認してから実行する。

**Q. OMNeT++側が「接続喪失(10053)」になる。**
A. **デーモンの二重起動**が最有力。古いデーモン（前セッションの残骸）が 9999 を掴んだまま
新しいのを起動すると競合する。古いのを落としてから1つだけ起動する：
```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*veins_launchd*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
```
GUI(`sumo-gui`)は起動が遅くタイムアウトしやすいので、バッチは `daemon.sh`（ヘッドレス）で。

**Q. IDEのRunで NullPointerException / ライブラリ不足エラー。**
A. `.cproject` 問題は補完済み（起動手順メモ参照）。ライブラリ不足は Release ビルドを使う設定に。
C++（`src`以下）を触った後は先に再ビルド：`cd <repo>/veins-TrainSec && make MODE=release`。

**Q. 実行は通るが結果が全部同じ/変化しない。**
A. 条件名（`-c`）とトレース指定（`jammingTraceFile`）が効いているか確認。TRACE は
**絶対パス**で渡す。`--result-dir` を変え忘れると前の結果を上書きする。

**Q. 「一瞬で終わって何も見えない」。**
A. 正常（3章）。画面で追うなら `gui` を付けて Qtenv の速度スライダーで遅くする。

**Q. 別PCに移したらパスで失敗する。**
A. `run.sh` 冒頭の `OMNET` / `SUMO_HOME` を自分の環境の場所に設定する（環境変数で上書き可）。

---

## 6. 関連ファイルの地図

| 目的 | ファイル |
|---|---|
| sim本体の場所・移動不可の理由 | [../99_シミュレーションの場所.md](../99_シミュレーションの場所.md) |
| 毎回の起動・10053切り分け・攻撃タイプ一覧 | [起動手順メモ.md](起動手順メモ.md) |
| 環境構築（OMNeT++/SUMO/Veins導入） | [セットアップ手順.md](セットアップ手順.md) |
| Level 1（リンク層）実機4パターン | [../04_記録/実機リンク層_4パターン_20261209.md](../04_記録/実機リンク層_4パターン_20261209.md) |
| Level 2（列車挙動）実機トレース | [../04_記録/実機トレースsim列車影響_Level2_20261209.md](../04_記録/実機トレースsim列車影響_Level2_20261209.md) |
| 実験まとめ（卒論素材・図つきHTML同梱） | [../04_記録/実験まとめ_地方鉄道CBTCジャミング_20261215.md](../04_記録/実験まとめ_地方鉄道CBTCジャミング_20261215.md) |
| 実機⇔sim 入力変換スクリプト | `ts-jam-jp-02/make_trace.py` |
| 30回集計スクリプト | `ts-jam-jp-02/summarize_ts_jam_jp_02.py` |
