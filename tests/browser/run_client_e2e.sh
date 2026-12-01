#!/bin/sh
# usage: tests/browser/run_client_e2e.sh OUT_DIR  (needs node + playwright + chromium >= 137 for Ed25519 Web Crypto)
set -e
export NODE_PATH="${NODE_PATH:-$(npm root -g)}"
OUT=${1:-/tmp/ahc-e2e-client}; PORT=${AHC_E2E_CLIENT_PORT:-18767}
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd)
D=$(mktemp -d); mkdir -p "$OUT"
python3 -I "$ROOT/tests/harness/run_client_server.py" "$D/data" $PORT "$D/state.json" > "$OUT/server.log" 2>&1 &
PID=$!; trap 'kill $PID 2>/dev/null; rm -rf "$D"' EXIT
for i in $(seq 1 60); do [ -s "$D/state.json" ] && break; sleep 0.25; done
node "$HERE/e2e_client.mjs" "https://127.0.0.1:$PORT" "$D/state.json" "$D/data" "$ROOT" | tee "$OUT/e2e_client.log"
