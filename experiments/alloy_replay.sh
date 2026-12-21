#!/bin/bash
# Run from a clean checkout. Blender 4.5, Metal, OIDN, ARM64 Python and FFmpeg.
set -eu
B=${BLENDER:-blender}
P=${PYTHON:-python3}
: "${OIDN:?Set OIDN to the path of libOpenImageDenoise.dylib}"
mkdir -p "$(dirname "$1")"
mkdir "$1"
A=$(cd "$1" && pwd)
"$P" -c 'import platform,numpy,PIL; assert platform.machine()=="arm64"'
xcrun clang++ -O3 -std=c++17 -fobjc-arc -mmacosx-version-min=13.0 experiments/alloy.mm -framework Metal -framework Foundation -o "$A/alloy"
xcrun clang++ -std=c++17 -O3 -dynamiclib experiments/finish_display.cpp -o "$A/display.dylib"
"$B" -b --factory-startup --disable-autoexec --python-exit-code 1 \
    -P experiments/lathe_lut.py -- "$A/agx.png"
"$P" -m experiments.gear_trial "$A/design" --blender "$B"
for name in original edit; do
    "$B" -b --factory-startup --disable-autoexec "$A/design/$name.blend" \
        --python-exit-code 1 -P experiments/alloy_extract.py -- "$A/export$name"
done
"$B" -b --factory-startup --disable-autoexec "$A/design/original.blend" \
    --python-exit-code 1 -P experiments/alloy_polish.py -- "$A/polish"
"$P" -m experiments.alloy_transfer "$A"
"$P" -m experiments.alloy_relief "$A"
"$P" -m experiments.alloy_recheck "$A" "$B"
"$P" -m experiments.alloy_record "$A" "$A" "$OIDN" "$A/study.json" --render "$B"
"$P" -m experiments.alloy_panels "$A" "$A/panels" --label Alloy --frames 1,48 --seed 77037
for name in original edit; do
    ffmpeg -hide_banner -loglevel error -n -framerate 24 -start_number 1 \
        -i "$A/movie$name/frame_%04d.png" -map_metadata -1 -c:v libx264 \
        -preset veryfast -crf 14 -pix_fmt yuv420p -movflags +faststart "$A/movie$name.mp4"
done
