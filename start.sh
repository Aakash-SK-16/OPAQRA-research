#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo 'Missing project virtual environment; provision dependencies first.' >&2
    exit 1
fi
exec .venv/bin/python deployment/launch/launch.py start "$@"
