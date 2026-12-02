#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -n "${OPAQRA_PYTHON:-}" ]; then
    exec "$OPAQRA_PYTHON" deployment/setup/setup.py "$@"
fi
if command -v python3.14 >/dev/null 2>&1; then
    exec python3.14 deployment/setup/setup.py "$@"
fi
exec python3 deployment/setup/setup.py "$@"
