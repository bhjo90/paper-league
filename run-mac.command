#!/bin/bash
# Start Paper League. The first run builds the app's own Python environment in the home folder,
# outside any synced folder, and installs what requirements.txt lists. On Linux: bash run-mac.command
cd -- "$(dirname -- "$0")" || exit 1
VENV="${PAPER_LEAGUE_VENV:-$HOME/.paper-league/venv}"
if ! cmp -s requirements.txt "$VENV/requirements.txt"; then
  echo "Paper League: preparing its Python environment. This happens once."
  { [ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"; } &&
    "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r requirements.txt &&
    cp requirements.txt "$VENV/requirements.txt" ||
    echo "Paper League: could not install the packages. PDF analysis stays off until a later start succeeds."
fi
[ -x "$VENV/bin/python" ] && exec "$VENV/bin/python" -B arena.py "$@"
exec python3 -B arena.py "$@"
