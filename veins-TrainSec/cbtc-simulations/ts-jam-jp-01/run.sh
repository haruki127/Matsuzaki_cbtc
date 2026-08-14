#!/bin/bash
# TS-JAM-JP-01: シミュレーションを実行する（別のMinGWシェルで。先に daemon.sh を起動しておく）
# 使い方: bash run.sh [Config名]
#   例:   bash run.sh JP-J0-D0-baseline
#         bash run.sh JP-O2-J1-Strong-D0
# Config名を省略すると JP-J0-D0-baseline を実行する。
set -e

CFG="${1:-JP-J0-D0-baseline}"

export OMNET=/c/sim/omnetpp-5.6.2
export SUMO_HOME="/c/Program Files (x86)/Eclipse/Sumo"
export PATH="$OMNET/bin:$OMNET/lib:$OMNET/tools/win64/mingw64/bin:$SUMO_HOME/bin:$PATH"

cd "$(dirname "$0")"
echo "=== Running config: $CFG ==="
opp_run_release -l ../../src/veins -n "../../src/veins;../../examples/veins;." \
  --image-path=../../images -u Cmdenv -c "$CFG" omnetpp.ini

echo ""
echo "=== 主要スカラ (results/$CFG-#0.sca) ==="
grep -h "node\[0\].appl \(receivedWOMs\|womUpdateCount\|maxWOMStaleness\|finalWOMStaleness\)\|wsu\[8\].appl \(generatedWOMs\|jammedMessages\)" \
  "results/$CFG-#0.sca" 2>/dev/null || echo "(結果ファイルが見つかりません)"
