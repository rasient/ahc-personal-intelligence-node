#!/bin/sh
# usage: tests/browser/run_sync_e2e.sh OUT_DIR   (needs node + playwright + chromium; TEST-ONLY harness, real create_app)
set -e
export NODE_PATH="${NODE_PATH:-$(npm root -g)}"
OUT=${1:-/tmp/ahc-e2e-sync}; PORT=${AHC_E2E_SYNC_PORT:-18769}
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd)
D=$(mktemp -d); mkdir -p "$OUT"
python3 -I "$ROOT/tests/harness/run_sync_server.py" "$D" $PORT > "$OUT/server.log" 2>&1 &
PID=$!; trap 'kill $PID 2>/dev/null; rm -rf "$D"' EXIT
for i in $(seq 1 80); do [ -s "$D/state.json" ] && break; sleep 0.25; done
sleep 0.7
node "$HERE/e2e_sync.mjs" "http://127.0.0.1:$PORT" "$D" "$ROOT" "$OUT" | tee "$OUT/e2e_sync.log"
