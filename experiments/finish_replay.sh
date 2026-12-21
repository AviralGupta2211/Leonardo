#!/bin/bash
# Apple Silicon, native arm64 Python, Blender 4.5, OIDN 2.x Metal, FFmpeg.
set -eu
B=${BLENDER:-blender}
P=${PYTHON:-python3}
: "${OIDN:?Set OIDN to the path of the installed libOpenImageDenoise.dylib}"
mkdir "$1"
F=$(cd "$1" && pwd)
"$P" -c 'import platform; assert platform.machine()=="arm64"'
xcrun clang++ -std=c++17 -O3 -fobjc-arc -mmacosx-version-min=12.0 experiments/lathe.mm \
    -framework Foundation -framework Metal -o "$F/finish"
xcrun clang++ -std=c++17 -O3 -dynamiclib experiments/finish_display.cpp -o "$F/display.dylib"
for name in Satsuma Nightshift Trio Single; do
    "$P" -m experiments.finish_project "$F" "$name" --blender "$B"
done
"$B" -b --factory-startup --disable-autoexec --python-exit-code 1 \
    -P experiments/lathe_lut.py -- "$F/agx.png"
"$P" -m experiments.finish_record "$F" "$OIDN" "$F/study.json" --render "$B"
"$P" -m experiments.lathe_panels "$F" "$F/panels" 991 color reference
