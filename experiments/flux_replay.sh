#!/bin/bash
# Apple Silicon, Python 3.11 with Pillow and NumPy, Command Line Tools and FFmpeg.
set -eu
P=${PYTHON:-python3}
mkdir "$1"
X=$(cd "$1" && pwd)
xcrun clang++ -O3 -std=c++17 -fobjc-arc -mmacosx-version-min=12.0 experiments/flux.mm \
    -framework Foundation -framework Metal -o "$X/flux"
"$P" -m experiments.flux_study "$X/scalar.json"
"$P" -m experiments.flux_material "$X/material.json"
"$P" -m experiments.flux_render "$X/dual" "$X/flux" "$X/scalar.json"
"$P" -m experiments.flux_motion "$X/Mobile" "$X/flux"
ffmpeg -loglevel error -n -framerate 24 -start_number 1 -i "$X/Mobile/images/frame_%04d.png" \
    -c:v libx264 -crf 14 -pix_fmt yuv420p -movflags +faststart "$X/Mobile.mp4"
