#!/bin/sh
# Linux/macOS launcher. Usage: sh development/start.sh run
D=$(cd "$(dirname "$0")/.." && pwd)
exec "${PYTHON:-python3}" "$D/development/run.py" "$@"
