#!/bin/bash
# From repository root. Expects a fresh directory and a Metal-capable Mac.
set -eu
B=${BLENDER:-blender}
P=${PYTHON:-python3}
mkdir "$1"
H=$(cd "$1" && pwd)
c++ -std=c++17 -O3 -pthread -Wall -Wextra -Werror experiments/halo.cpp -o "$H/renderer"
c++ -std=c++17 -O2 experiments/halo_integral_test.cpp -o "$H/quadrature"
"$H/quadrature"
"$P" -m experiments.halo_scene orbit "$H/silver.json"
"$P" -m experiments.halo_scene arc "$H/chain.json"
for name in silver chain; do
    "$B" -b --factory-startup --disable-autoexec --python-exit-code 1 \
        -P experiments/halo_blend.py -- build "$H/$name.json" "$H/$name.blend"
    "$B" -b --factory-startup --disable-autoexec "$H/$name.blend" --python-exit-code 1 \
        -P experiments/halo_blend.py -- check "$H/$name.json" "$H/$name-audit.json"
done
native() {
    "$P" -m experiments.halo_run "$H/$1.json" "$H/$2" --height "$3" --frames "${5:-1,48,96}" \
        native "$H/renderer" --grid "$4"
}
control() {
    name=$1
    label=$2
    height=$3
    shift 3
    "$P" -m experiments.halo_run "$H/$name.json" "$H/$label" --height "$height" \
        cycles "$B" "$H/$name.blend" "$H/$name-audit.json" "$@"
}
native silver sil 360 0
native chain links 360 0
control silver ref128 360 --samples 128
control silver ref512 360 --samples 512
control chain chain128 360 --samples 128
native silver base96 360 0 full
native silver grid96 360 4 full
native chain other96 360 0 full
native chain chain96 360 4 full
control silver ref512b 360 --samples 512 --seed 193
control silver denoise 360 --samples 64 --denoise --adaptive 0.03
control silver hd64 1080 --samples 64 --denoise --adaptive 0.03
control silver hd256 1080 --samples 256
control silver hd256b 1080 --samples 256 --seed 193
native silver refc4 360 4
native silver refhdc4 1080 4
native silver cpuHD 1080 0
native silver silverHQ 1080 4 full
native silver silverCheap 1080 0 full
"$P" - "$H" <<'PY'
import sys
from pathlib import Path
from experiments.halo_record import PAIRS
from experiments.halo_score import compare
from experiments.halo_run import write
root = Path(sys.argv[1])
for a,b in PAIRS:
    write(root/(a+"-"+b+".json"),compare(root/a,root/b))
PY
"$P" -m experiments.halo_record "$H" "$H/study.json"
"$P" -m experiments.cards_movie "$H/silverHQ" "$H/Silver-lossless" --height 1080
