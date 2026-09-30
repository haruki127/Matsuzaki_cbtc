#!/bin/bash
# TS-JAM-JP-01 発表用デモ：正常(J0) と 強ジャミング(J1-Strong) を続けて回し、
# 「B駅の停止位置情報が届いたか」「情報がどれだけ古くなったか」を並べて表示する。
# デーモン起動〜停止まで自動。所要 約15〜25秒。
#   使い方:  bash demo.sh
set -e
cd "$(dirname "$0")"

# --- 環境ごとの場所 ---
# 環境変数で上書きできる。未設定ならこの環境の既定値を使うので、
# 従来どおり何も設定せずに実行できる。別のPCでは自分の場所を設定する。
export OMNET="${OMNET:-/c/sim/omnetpp-5.6.2}"
export SUMO_HOME="${SUMO_HOME:-/c/Program Files (x86)/Eclipse/Sumo}"
export PATH="$OMNET/bin:$OMNET/lib:$OMNET/tools/win64/mingw64/bin:$SUMO_HOME/bin:$PATH"

# python は PATH から探す。見つからない場合は PYTHON で明示する。
PY="${PYTHON:-$(command -v python || command -v python3 || true)}"
if [ -z "$PY" ]; then
  echo "エラー: python が見つかりません。環境変数 PYTHON で場所を指定してください。"
  exit 1
fi

kill_daemon(){ local q; q=$(netstat -ano 2>/dev/null | grep ':9999' | grep -i LISTENING | awk '{print $NF}' | head -1);
  [ -n "$q" ] && taskkill //F //PID "$q" >/dev/null 2>&1 || true; }

# 1) 古いデーモンを落として1つだけ起動
kill_daemon; sleep 1
"$PY" ../../bin/veins_launchd -c sumo > /tmp/demo-daemon.log 2>&1 &
sleep 2

run(){ opp_run_release -l ../../src/veins -n "../../src/veins;../../examples/veins;." \
    --image-path=../../images -u Cmdenv -c "$1" -r 0 omnetpp.ini > /tmp/demo-$1.log 2>&1; }
val(){ grep -h "$2" "results/$1-#0.sca" 2>/dev/null | awk '{print $NF}'; }

echo "▶ ① 正常時 (妨害なし J0) を実行中 ..."
run JP-J0-D0-baseline
echo "▶ ② 強ジャミング (継続・完全遮断 J1) を実行中 ..."
run JP-O2-J1-Strong-D0

kill_daemon

# 数値を取り出す
J0G=$(val JP-J0-D0-baseline "wsu\[8\].appl generatedWOMs")
J0J=$(val JP-J0-D0-baseline "wsu\[8\].appl jammedMessages")
J0R=$(val JP-J0-D0-baseline "node\[0\].appl receivedWOMs")
J0S=$(val JP-J0-D0-baseline "node\[0\].appl maxWOMStaleness")
J1G=$(val JP-O2-J1-Strong-D0 "wsu\[8\].appl generatedWOMs")
J1J=$(val JP-O2-J1-Strong-D0 "wsu\[8\].appl jammedMessages")
J1R=$(val JP-O2-J1-Strong-D0 "node\[0\].appl receivedWOMs")
J1S=$(val JP-O2-J1-Strong-D0 "node\[0\].appl maxWOMStaleness")

printf '\n'
printf '============================================================\n'
printf '   TS-JAM-JP-01  デモ結果   正常 vs 強ジャミング\n'
printf '============================================================\n'
printf '%-34s %10s %12s\n' '' '正常(J0)' '妨害(J1強)'
printf '%-34s %10s %12s\n' '------------------------------' '--------' '----------'
printf '%-32s %8s %12s\n' 'B駅の停止情報 送信数(WOM)'        "$J0G" "$J1G"
printf '%-32s %8s %12s\n' '  └ 妨害で遮断した数'            "$J0J" "$J1J"
printf '%-32s %8s %12s\n' '列車が受信したWOM総数'            "$J0R" "$J1R"
printf '%-32s %8s %12s\n' '制御情報の古さ 最大(秒)'          "$J0S" "$J1S"
printf '============================================================\n'
printf '要点: 妨害時はB駅の停止情報を %s件すべて遮断 → 列車は最新の\n' "$J1J"
printf '      停止位置情報なしで、情報が約%s秒古くなった状態でB駅へ。\n' "${J1S%.*}"
printf '============================================================\n\n'
