#!/bin/bash
# From repository root, with Blender 4.5, Metal, FFmpeg and Python development extras.
set -eu
P=${PYTHON:-python3}
B=${BLENDER:-blender}
mkdir "$1"
L=$(cd "$1" && pwd)
xcrun clang++ -std=c++17 -O3 -fobjc-arc -mmacosx-version-min=12.0 experiments/lathe.mm \
    -framework Foundation -framework Metal -o "$L/analytic"
"$B" -b --factory-startup --disable-autoexec --python-exit-code 1 -P experiments/lathe_lut.py -- "$L/agx.png"
build_project() {
    name=$1
    key=$2
    shift 2
    "$P" -m experiments.lathe_design "$key" "$L/$name.json" "$@"
    "$B" -b --factory-startup --disable-autoexec --python-exit-code 1 \
        -P experiments/lathe_blend.py -- build "$L/$name.json" "$L/$name.blend"
    "$B" -b --factory-startup --disable-autoexec "$L/$name.blend" --python-exit-code 1 \
        -P experiments/lathe_blend.py -- check "$L/$name.json" "$L/$name-audit.json"
}
build_project Satsuma tea
build_project Nightshift vinyl
build_project Trio tea --edit
build_project Single vinyl --edit
"$P" -m experiments.lathe_record "$L" "$L/study.json" --render "$B"
"$P" -m experiments.lathe_panels "$L" "$L/panels" 577 ref disk
"$P" -m experiments.lathe_disc >"$L/lobe.json"
