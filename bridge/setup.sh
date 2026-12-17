#!/bin/sh
# Prepares the Mac service in its own Python environment, bridge/.venv. Needs Python 3.11 or newer.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd -P)
PY=${PYTHON:-python3}
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is needed. Try: brew install python, or set PYTHON=/path/to/python3"; exit 1; }
[ -x "$HERE/.venv/bin/python" ] || "$PY" -m venv "$HERE/.venv"
"$HERE/.venv/bin/python" -m pip install -q -r "$HERE/requirements.txt"
echo "Ready. Next: $HERE/pocketctl serve"
