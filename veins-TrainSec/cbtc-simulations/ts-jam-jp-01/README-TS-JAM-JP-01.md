# TS-JAM-JP-01 シナリオ（フェーズA：アプリ層ジャミング効果モデル）

研究計画書「TrainSecにおける地方鉄道向けジャミング実験シナリオ」の
**第1段階（影響連鎖の確立）**を実装したもの。ジャミングを新しい攻撃タイプ
`"JAMMING"` として TrainSec に追加し、B駅地上局の停止位置情報が妨害窓の間
届かない様子を再現する。

## 何を追加したか（コード改修）

`src/veins/modules/application/cbtcSim/base80211p/CBTCBaseApplLayer.*` に
ジャミングを実装。**WSU11p / Train11p は無改修**（全送信が基底の
`sendDown()` / `sendDelayedDown()` を通るため、そこ1箇所でガード）。

| ファイル | 変更 |
|---|---|
| `CBTCBaseApplLayer.ned` | `jammingPattern` 他6パラメータを追加（`default()`付きで既存シナリオは無影響）|
| `CBTCBaseApplLayer.h` | 上記メンバ＋`jammedMessages`カウンタ＋`isJammed()`宣言 |
| `CBTCBaseApplLayer.cc` | パラメータ読込、`isJammed(t)`実装、`sendDown/sendDelayedDown`にガード、scalar記録 |

改修後は再ビルドが必要:
```bash
cd /c/sim/veins-TrainSec && make MODE=release
```

## 攻撃モデルの考え方

- 攻撃対象ノードに `attackType = "JAMMING"` を設定（本シナリオでは
  B駅地上局 `wsu[8]`）。
- 妨害窓（`jammingStartTime`〜`jammingEndTime`）の間、そのノードの送信
  （＝停止位置/LMAを載せた WOM）が**届かない**＝「停止位置情報を受信できない」
  （計画書10.2）。
- これは「妨害の“効果”」をアプリ層で表すもの。**SNR/BER は出力しない**。
  SDR実測と較正するには フェーズB（PHY層に干渉源を置き SNR↓→BER↑→欠落を
  物理的に発生）へ置換する。`isJammed(t)` の時間窓ロジックはそのまま
  フェーズBの干渉源スケジュールに流用できる設計。

## パラメータ

| パラメータ | 意味 | 既定 |
|---|---|---|
| `attackType` | `"JAMMING"` で有効化 | (必須) |
| `jammingPattern` | `NONE` / `CONTINUOUS`(J1) / `PERIODIC`(J2) / `RANDOM`(J3) | `NONE` |
| `jammingStartTime` | 妨害窓の開始 | `0s` |
| `jammingEndTime` | 妨害窓の終了（`<0`で終了なし） | `-1s` |
| `jammingOnDuration` | PERIODIC: ON相の長さ | `1s` |
| `jammingOffDuration` | PERIODIC: OFF相の長さ | `1s` |
| `jammingDropProbability` | 強度＝妨害中に1通が失われる確率（弱<中<強） | `1.0` |

乱数は OMNeT++ の `dblrand()` を使用 → `seed-set` で**再現可能**
（計画書15.2「全シード保存」に対応。J3のON/OFF列も再現される）。

## [Config] 一覧（`omnetpp.ini`）

- `JP-J0-D0-baseline` … 妨害なし基準
- `JP-O2-J1-Strong-D0` … 連続・完全遮断（drop=1.0）
- `JP-O2-J1-Mid-D0` … 連続・部分（drop=0.5）
- `JP-O2-J1-Weak-D0` … 連続・弱（drop=0.2）
- `JP-O2-J2-Strong-D0` … 周期断続（5s ON / 5s OFF）
- `JP-O2-J3-Mid-D0` … ランダム断続（per-send 0.5）

攻撃位置 JP-O1〜O4 は `jammingStartTime/EndTime` の時間窓で表現する
（ini末尾にコメント例あり。窓を絞るには J0 実行ログから列車がB駅圏に
入る時刻を確認して較正）。

## 検証結果（2026-07-16, cmdenv, r=0, 6500s）

新attackTypeが意図通り動作することを確認済み:

| 設定 | wsu[8] generated | jammed | 抑止率 | 期待 |
|---|---|---|---|---|
| J0 baseline | 59 | 0 | 0% | 妨害なし ✓ |
| J1-Strong (連続/1.0) | 53 | 53 | 100% | 完全遮断 ✓ |
| J2-Strong (5s/5s) | 54 | 25 | ~46% | デューティ50% ✓ |
| J3-Mid (rand 0.5) | 60 | 31 | ~52% | 確率0.5 ✓ |

J1-Strong では列車の `receivedWOMs` が 973→914（≈B駅分の59減）＝
B駅進入時に停止位置情報が届かない状態を再現。

## 実行方法

`起動手順メモ.md` 参照。デーモンは**1つだけ**起動（二重起動が10053の原因）。
IDEを使わないコマンドライン実行例:
```bash
export OMNET=/c/sim/omnetpp-5.6.2
export SUMO_HOME="/c/Program Files (x86)/Eclipse/Sumo"
export PATH="$OMNET/bin:$OMNET/lib:$OMNET/tools/win64/mingw64/bin:$SUMO_HOME/bin:$PATH"
cd /c/sim/veins-TrainSec/cbtc-simulations/ts-jam-jp-01
opp_run_release -l ../../src/veins -n "../../src/veins;../../examples/veins;." \
  --image-path=../../images -u Cmdenv -c JP-O2-J1-Strong-D0 omnetpp.ini
```
（別シェルで先に `veins_launchd -c sumo` を起動しておく）

## 評価指標（計画書12章）

Train側(`node[0].appl`)に以下を記録済み（改修ログ #3）:
- `maxWOMStaleness`/`finalWOMStaleness`、`womStaleness`(vector) … 情報鮮度
- `womInterval`(vector) … 受信間隔
- `womUpdateCount` … 停止情報の受信成功回数
- `lmaUpdateCount` … 停止パターン更新回数
- `dangerousLmaUpdates` … 危険側更新回数

検証例（6500s, r=0）: maxWOMStaleness が J0=1.48s → J1-Strong=52.8s。

## 次のステップ

1. **安全・可用性指標** … 許可走行限界超過・停止位置誤差・不要停止・到着遅延・
   運転再開時間（12章 安全/可用性）を追加。
2. **攻撃位置窓の較正** … J0でB駅到達時刻を確認し JP-O1〜O4 を時間窓化。
3. **防御 D1〜D3** … 最終制御情報の保持／干渉検知／通信冗長化を実装。
4. **フェーズB（PHY層ジャミング）** … 干渉源ノードでSNR/BERを物理的に劣化させ、
   フェーズC（SDR閉鎖RF実測）と較正できる量を出す。

改修の全履歴は [../../../改修ログ.md](../../../改修ログ.md) を参照。
