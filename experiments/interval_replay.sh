#!/bin/bash
# Run from the repository root following the Forge replay.
set -eu
: "${OIDN:?Set the path to libOpenImageDenoise.dylib}"
: "${BLENDER:?Set the path to Blender 4.5}"
Y=${PYTHON:-python3}
design=$1
out=$2
mkdir "$out"
for shot in original edit; do
    d="$out/$shot"
    mkdir "$d"
    "$Y" -m experiments.interval_run build "$design" "$shot" "$d/stage"
    for label in native full fixed track slide interval repeat uniform uniform-track; do
        mode=$label
        threshold=0.05
        case "$label" in
            repeat) mode=full ;;
            uniform) mode=full; threshold=0 ;;
            uniform-track) mode=track; threshold=0 ;;
        esac
        echo "$shot $label"
        "$Y" -m experiments.interval_run render "$d/stage" "$d/$label" "$mode" \
            --height 1080 --samples 8 --adaptive "$threshold" --frames 1,48,96
    done
done
"$Y" -m experiments.interval_record "$design" "$out" "$OIDN" "$out/study.json"
