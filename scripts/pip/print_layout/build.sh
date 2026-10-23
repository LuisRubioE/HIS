#!/usr/bin/env bash
# Rebuild the PIP board (print layout) from the geographic board.
#   bash scripts/pip/print_layout/build.sh ETOPO.nc NATURAL_EARTH_DIR
# Needs numpy, scipy, Pillow and opencv (pip_sea_areas.py). See README.md.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
ETOPO="$1"; NE="$2"
PY="${PYTHON:-python3}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
STATIC="$ROOT/frontend/castle/static"

"$PY" "$HERE/fit_warp.py" "$HERE/layout.json" "$HERE/board-geo.json" "$TMP"
cp "$TMP/warp.json" "$HERE/warp.json"
cp "$HERE/board-geo.json" "$TMP/board.json"
"$PY" "$HERE/warp_board.py" pre "$TMP/board.json" "$TMP/warp.json" "$TMP/positions.json"
"$PY" "$ROOT/scripts/pip_bake_board.py" --etopo "$ETOPO" --ne "$NE" --board "$TMP/board.json" \
    --out "$STATIC/img/pip-board.webp" --warp "$TMP/warp.json" --write-regions
"$PY" "$HERE/warp_board.py" post "$TMP/board.json" "$TMP/warp.json" -
"$PY" "$ROOT/scripts/pip/pip_sea_areas.py" "$STATIC/img/pip-board.webp" "$TMP/board.json"
"$PY" "$HERE/finish.py" "$HERE/layout.json" "$TMP/board.json" "$STATIC/data/pip-board.json"
