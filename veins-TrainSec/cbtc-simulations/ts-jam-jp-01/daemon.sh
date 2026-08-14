#!/bin/bash
# TS-JAM-JP-01: SUMO起動デーモンを立ち上げる（このシェルは開いたままにする）
# 使い方: MinGWシェルで  bash daemon.sh        （ヘッドレス・速い）
#         見ながら回すなら bash daemon.sh gui   （sumo-gui）
set -e

MODE="${1:-headless}"
if [ "$MODE" = "gui" ]; then SUMO_BIN="sumo-gui"; else SUMO_BIN="sumo"; fi

# 二重起動が 10053 の原因になるので、port 9999 を掴んでいる古いプロセスを落とす
OLD_PID=$(netstat -ano 2>/dev/null | grep ':9999' | grep -i LISTENING | awk '{print $NF}' | head -1)
if [ -n "$OLD_PID" ]; then
  echo "既存デーモン(PID $OLD_PID)を停止します"
  taskkill //F //PID "$OLD_PID" >/dev/null 2>&1 || true
  sleep 1
fi

export SUMO_HOME="/c/Program Files (x86)/Eclipse/Sumo"
export PATH="$SUMO_HOME/bin:$PATH"
PY="/c/Users/haruk/AppData/Local/Programs/Python/Python311/python.exe"

cd /c/sim/veins-TrainSec
echo "Starting veins_launchd (-c $SUMO_BIN) on port 9999 ... (Ctrl+C で停止)"
"$PY" bin/veins_launchd -c "$SUMO_BIN"
