#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ ! -x "$root/.venv/bin/python" ]; then
    echo 'Run python3 desktop.py setup from the repository first.' >&2
    exit 1
fi
exec "$root/.venv/bin/python" "$root/desktop.py" start "$@"
