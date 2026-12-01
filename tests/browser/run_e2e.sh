#!/bin/sh
# usage: tests/browser/run_e2e.sh OUT_DIR   (needs node + playwright + chromium; uses the TEST-ONLY harness)
set -e
export NODE_PATH="${NODE_PATH:-$(npm root -g)}"
OUT=${1:-/tmp/ahc-e2e}; PORT=${AHC_E2E_PORT:-18765}
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd)
D=$(mktemp -d); mkdir -p "$OUT"
AHC_TEST_FAKE_AI=1 python3 -I "$ROOT/tests/harness/run_server.py" "$D/data" $PORT "$D/token" > "$OUT/server.log" 2>&1 &
PID=$!; trap 'kill $PID 2>/dev/null; rm -rf "$D"' EXIT
for i in $(seq 1 50); do [ -s "$D/token" ] && break; sleep 0.2; done
sleep 0.5
node "$HERE/${E2E_SCRIPT:-e2e.mjs}" "http://127.0.0.1:$PORT" "$D/token" "$OUT" | tee "$OUT/e2e.log"
