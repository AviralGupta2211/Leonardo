#!/bin/bash
# Run against the reviewed Leonardo checkout. The destination must be new.
set -eu
if [[ $# -lt 2 || $# -gt 3 ]]; then
    echo "Usage: bash rebuild.sh REPO NEW_OUTPUT [CPU|METAL]" >&2
    exit 2
fi
unset PYTHONOPTIMIZE
root=$(cd "$1" && pwd)
kit=$(cd "$(dirname "$0")" && pwd)
B=${BLENDER:-blender}
P=${PYTHON:-python3}
device=${3:-CPU}
case "$device" in METAL|CPU) ;; *) echo "Use METAL or CPU" >&2; exit 2;; esac
mkdir "$2"
dest=$(cd "$2" && pwd)
export PYTHONPATH="$root/src:$root"
export PYTHONDONTWRITEBYTECODE=1
(
  cd "$dest"
  "$P" -P - <<'PY'
import json
from pathlib import Path
from experiments.gear_trial import REQUESTS, design, save
p = Path("plans")
p.mkdir()
for name in ("original", "edit"):
    save(p / (name + ".json"), design(json.loads(REQUESTS.read_text())[name]))
PY
)
"$P" -P -m experiments.forge_design "$dest/plans" "$dest/build" --preset hero --blender "$B" > "$dest/design.log"
"$B" --background --factory-startup --disable-autoexec "$dest/build/design/original.blend" \
  --python-exit-code 1 -P "$kit/stage.py" -- "$root" "$dest/Studio" > "$dest/stage.log"
"$B" --background --factory-startup --disable-autoexec "$dest/Studio/Forge-Studio.blend" \
  --python-exit-code 1 -P "$kit/render.py" -- full "$device" > "$dest/render.log"
"$P" "$kit/finish.py" "$root" "$dest/Studio" "$dest/plans/original.json" "$dest/Show"
