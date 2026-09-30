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

# --- 環境ごとの場所 ---
# いずれも環境変数で上書きできる。未設定ならこの環境の既定値を使うので、
# 従来どおり何も設定せずに実行できる。別のPCでは自分の場所を設定する。
#   例: export SUMO_HOME="/c/Program Files/Eclipse/Sumo"
export SUMO_HOME="${SUMO_HOME:-/c/Program Files (x86)/Eclipse/Sumo}"
export PATH="$SUMO_HOME/bin:$PATH"

# python は PATH から探す。見つからない場合は PYTHON で明示する。
#   例: export PYTHON="/c/Python311/python.exe"
PY="${PYTHON:-$(command -v python || command -v python3 || true)}"
if [ -z "$PY" ]; then
  echo "エラー: python が見つかりません。"
  echo "  環境変数 PYTHON で場所を指定してください。例:"
  echo "    export PYTHON=\"/c/Users/<ユーザー名>/AppData/Local/Programs/Python/Python311/python.exe\""
  exit 1
fi

# TrainSec の場所はこのスクリプトの位置から辿る (cbtc-simulations/ts-jam-jp-01 の2つ上)。
# これによりリポジトリをどこに置いても動く。
TRAINSEC_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

cd "$TRAINSEC_ROOT"
echo "Starting veins_launchd (-c $SUMO_BIN) on port 9999 ... (Ctrl+C で停止)"
"$PY" bin/veins_launchd -c "$SUMO_BIN"
