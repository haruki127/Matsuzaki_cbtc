#!/bin/bash
# =============================================================================
# TS-JAM-JP-02: シミュレーションを実行する
#
# 先に別のMinGWシェルでデーモンを起動しておくこと:
#   cd ../ts-jam-jp-01 && bash daemon.sh gui
#
# 使い方: bash run.sh [条件名] [編成] [gui]
#
#   bash run.sh                             既定 (Sparse-Baseline, west, 画面なし)
#   bash run.sh Sparse-Continuous           連続妨害。列車が止まる
#   bash run.sh Sparse-Continuous west gui  ↑を画面で見ながら動かす
#   bash run.sh Dense-Continuous single     編成を西→東に変える
#
# 条件名 (省略時 Sparse-Baseline):
#   Sparse-Baseline / Sparse-Continuous / Sparse-Periodic / Sparse-Random
#   Dense-Baseline  / Dense-Continuous  / Dense-Periodic  / Dense-Random
#     Sparse = 電波500m  駅付近のみ通信可 (地方鉄道)   失効判定120秒
#     Dense  = 電波1250m 全線カバー (国交省 理想形)    失効判定10秒
#
# 編成 (省略時 west):
#   west     単独1本 東→西   ← 現在の主シナリオ
#   single   単独1本 西→東
#   pair     同方向2本 (先行 + 120秒後発の後続)
#   opposing 対向2本         ※使用不可。単線で正面衝突する (t=215秒)
#
# 第3引数に gui を付けると OMNeT++ の画面 (Qtenv) で動かす。
# 画面なし (既定) は900秒ぶんを約2秒で計算し終えるため、目で追えない。
# =============================================================================
set -e

CFG="${1:-Sparse-Baseline}"
FORMATION="${2:-west}"
UIMODE="${3:-}"

cd "$(dirname "$0")"

# ---- 編成名を launchd ファイルへ ----
case "$FORMATION" in
    west)     LAUNCH="ts-jam-jp-02-west.launchd.xml" ;;
    single)   LAUNCH="ts-jam-jp-02-single.launchd.xml" ;;
    pair)     LAUNCH="ts-jam-jp-02-pair.launchd.xml" ;;
    opposing) LAUNCH="ts-jam-jp-02.launchd.xml" ;;
    *)
        echo "エラー: 編成名'$FORMATION'は使えません。west / single / pair / opposing のどれかです。"
        exit 1
        ;;
esac

# ---- 画面ありなしを決める ----
if [ "$UIMODE" = "gui" ]; then
    RUNMODE="Qtenv"
else
    RUNMODE="Cmdenv"
fi

# ---- デーモンが動いているか確認 ----
if ! netstat -ano 2>/dev/null | grep ':9999' | grep -qi LISTENING; then
    echo "エラー: SUMO起動デーモンが動いていません。"
    echo "別のMinGWシェルで先に起動してください:"
    echo "  cd $(cd "$(dirname "$0")/../ts-jam-jp-01" && pwd) && bash daemon.sh gui"
    exit 1
fi

# --- 環境ごとの場所 ---
# 環境変数で上書きできる。未設定ならこの環境の既定値を使うので、
# 従来どおり何も設定せずに実行できる。別のPCでは自分の場所を設定する。
export OMNET="${OMNET:-/c/sim/omnetpp-5.6.2}"
export SUMO_HOME="${SUMO_HOME:-/c/Program Files (x86)/Eclipse/Sumo}"
export PATH="$OMNET/bin:$OMNET/lib:$OMNET/tools/win64/mingw64/bin:$SUMO_HOME/bin:$PATH"

echo "============================================================"
echo " 条件: $CFG"
echo " 編成: $FORMATION ($LAUNCH)"
echo " 画面: $RUNMODE"
echo "============================================================"

opp_run_release -l ../../src/veins -n "../../src/veins;../../examples/veins;." \
  --image-path=../../images -u "$RUNMODE" -c "$CFG" \
  --*.manager.launchConfig="xmldoc(\"$LAUNCH\")" \
  omnetpp.ini

# ---- 主要な数値を表示 ----
SCA="results/${CFG}-#0.sca"
if [ ! -f "$SCA" ]; then
    echo ""
    echo "(結果ファイル $SCA が見つかりません)"
    exit 0
fi

# 妨害対象は中央駅の地上局 wsu[1]
JAMMED=$(grep "wsu\[1\]\.appl jammedMessages" "$SCA" | awk '{print $4}')

echo ""
echo "============================================================"
echo " 結果: $CFG"
echo "============================================================"
printf ' %-28s %s\n' "中央駅の地上局が遮断したWOM" "${JAMMED:-0} 件"
echo ""

# 列車ごとに走行結果を出す (編成によって1〜2本)
for N in 0 1; do
    DIST=$(grep "node\[$N\]\.veinsmobility totalDistance" "$SCA" 2>/dev/null | awk '{print $4}')
    [ -z "$DIST" ] && continue

    TIME=$(grep "node\[$N\]\.veinsmobility totalTime" "$SCA" | awk '{print $4}')
    STALE=$(grep "node\[$N\]\.appl maxWOMStaleness" "$SCA" | awk '{print $4}')
    TIMEOUT=$(grep "node\[$N\]\.appl womTimeoutEvents" "$SCA" | awk '{print $4}')

    echo " 列車 node[$N]"
    printf '   %-26s %.0f m\n' "走行距離" "$DIST"
    printf '   %-26s %.0f 秒\n' "所要時間" "$TIME"
    printf '   %-26s %.1f 秒\n' "情報の古さ 最悪値" "$STALE"
    printf '   %-26s %.0f 回\n' "通信途絶による非常停止" "$TIMEOUT"

    # 全線 約4998m。大きく足りなければ目的地へ到達していない
    # (bc はMinGWに無いので awk で判定する)
    if awk -v d="$DIST" 'BEGIN { exit !(d < 4900) }'; then
        printf '   → 目的地に到達できていない (全線 約4998m のうち %.0f m で停止)\n' "$DIST"
    else
        echo "   → 完走"
    fi
    echo ""
done

echo "============================================================"
