#!/bin/bash
# Standalone matched precision study. Requires Apple Silicon and Metal.
set -eu
B=${BLENDER:-blender}
P=${PYTHON:-python3}
mkdir "$1"
H=$(cd "$1" && pwd)
c++ -std=c++17 -O3 -pthread -Wall -Wextra -Werror experiments/halo.cpp -o "$H/renderer"
xcrun clang++ -std=c++17 -O3 -fobjc-arc -mmacosx-version-min=12.0 experiments/prism.mm \
  -framework Foundation -framework Metal -o "$H/prism"
"$P" -m experiments.halo_scene orbit "$H/silver.json"
"$P" -m experiments.halo_scene arc "$H/chain.json"
for name in silver chain; do
    "$B" -b --factory-startup --disable-autoexec --python-exit-code 1 \
        -P experiments/halo_blend.py -- build "$H/$name.json" "$H/$name.blend"
    "$B" -b --factory-startup --disable-autoexec "$H/$name.blend" --python-exit-code 1 \
        -P experiments/halo_blend.py -- check "$H/$name.json" "$H/$name-audit.json"
done
"$P" - "$H" <<'PY'
from pathlib import Path
import subprocess
import sys
from experiments.prism_record import MATRIX, PAIRS
from experiments.halo_score import compare
from experiments.halo_run import write
root=Path(sys.argv[1])
for label,spec in MATRIX.items():
    paths=[root/(spec.scene+".json"),root/label]
    size=["--height",str(spec.height),"--frames","full"]
    grid=["--grid",str(spec.budget)]
    if spec.backend=="METAL":
        args=["experiments.prism_run",*paths,root/"prism",*size,*grid]
    else:
        args=["experiments.halo_run",*paths,*size,"native",root/"renderer",*grid]
    subprocess.run([sys.executable,"-m",*args],check=True)
for ref,candidate in PAIRS:
    write(root/(ref+"-"+candidate+".json"),compare(root/ref,root/candidate))
PY
"$P" -m experiments.prism_record "$H" "$H/study.json"
"$P" -m experiments.cards_movie "$H/tightHD" "$H/Silver-mixed" --height 1080
"$P" -m experiments.cards_movie "$H/orbitTransfer" "$H/Chain-mixed" --height 1080
