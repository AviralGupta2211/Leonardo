#!/bin/sh
# Recreate the development pilot on a Metal Mac. Run from the repository root.
set -eu
: "${B:?Set B to a Blender 4.5 executable}"
: "${PY:?Set PY to a Python 3.11+ executable with Pillow and Leonardo installed}"
: "${R:?Set R to a new absolute directory}"
case "$R" in /*) ;; *) echo "Use an absolute output path" >&2; exit 2;; esac
mkdir "$R"
export PYTHONPATH="$PWD/src"
create() {
    project=$1
    shift
    "$B" -b --factory-startup --disable-autoexec --python-exit-code 1 \
        --python experiments/meridian.py -- "$R/$project" --build "$@"
}
render() {
    shot=$1
    dest=$2
    shift 2
    "$PY" -m experiments.meridian_run "$R/$shot/shot.blend" "$R/$dest" --blender "$B" "$@"
}
create dolly --moving
create still
render dolly dolly-12 --samples 12
render dolly dolly-4 --samples 4
for name in case other; do
    "$PY" -m experiments.assembly_pilot "$name" > "$R/$name.json"
    "$PY" -m experiments.assembly_pilot "$name" --extended > "$R/$name-edit.json"
done
for name in case case-edit other other-edit; do
    create "$name" --moving --assembly "$R/$name.json"
    "$B" -b --factory-startup --disable-autoexec "$R/$name/shot.blend" --python-exit-code 1 \
        --python experiments/assembly_audit.py -- "$R/$name.json" "$R/$name-audit.json"
done
render dolly alt-12 --samples 12 --seed 193
render dolly gpu-12 --samples 12 --gpu-denoise
render still fixed-probe --samples 12 --probe
for name in case case-edit other other-edit; do
    render "$name" "$name-probe" --samples 8 --probe
done
"$PY" -m experiments.meridian_report "$R" > "$R/report.json"
for pair in "case-edit:case" "other-edit:cabinet"; do
    ffmpeg -nostdin -loglevel error -i "$R/${pair%:*}-probe/frame_0096.png" \
        -vf sidedata=mode=delete -map_metadata -1 -frames:v 1 "$R/${pair#*:}.png"
done
ffmpeg -nostdin -loglevel error -framerate 24 -start_number 1 -i "$R/dolly-12/frame_%04d.png" \
    -an -map_metadata -1 -pix_fmt yuv420p -c:v libx264 -crf 16 -movflags +faststart "$R/meridian.mp4"
