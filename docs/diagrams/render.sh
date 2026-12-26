#!/usr/bin/env bash
# Render docs/diagrams/*.html -> assets/*.png using headless Chrome, then
# trim the surrounding white margin.
#
# Usage: bash docs/diagrams/render.sh
# Override Chrome path with CHROME=/path/to/chrome
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"

render() {
  local name="$1" width="$2" height="$3"
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars \
    --force-device-scale-factor=1 --window-size="${width},${height}" \
    --screenshot="assets/${name}.png" "file://${ROOT}/docs/diagrams/${name}.html" 2>/dev/null
  python3 - "assets/${name}.png" <<'PY'
import sys
from PIL import Image, ImageChops
p = sys.argv[1]
im = Image.open(p).convert("RGB")
bg = Image.new("RGB", im.size, (255, 255, 255))
bbox = ImageChops.difference(im, bg).getbbox()
if bbox:
    pad = 26
    im.crop((max(0, bbox[0]-pad), max(0, bbox[1]-pad),
             min(im.width, bbox[2]+pad), min(im.height, bbox[3]+pad))).save(p)
    print(p, Image.open(p).size)
PY
}

render architecture 1600 1400
render skill-map 1400 1100
