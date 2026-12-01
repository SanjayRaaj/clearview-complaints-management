#!/usr/bin/env sh
# POSIX wrapper: scripts/run.sh <target>
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ -x "$ROOT/.venv/bin/python" ]; then PY="$ROOT/.venv/bin/python"; else PY="python3"; fi
exec "$PY" "$ROOT/scripts/run.py" "$@"
