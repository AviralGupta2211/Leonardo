#!/bin/bash
# Follow the Forge replay first. Use the same native python3 and OIDN paths.
set -eu
Y=${PYTHON:-python3}
: "${OIDN:?Set OIDN to the path of libOpenImageDenoise.dylib}"
A=$(cd "$1" && pwd)
BASE=$(cd "$2" && pwd)
G="$BASE/hero"
test ! -e "$G/relay"
xcrun clang++ -O3 -std=c++17 -fobjc-arc -mmacosx-version-min=13.0 experiments/relay.mm -framework Metal -framework Foundation -o "$G/relay"
"$Y" -m experiments.relay_shader "$A" "$G/kernels"
"$Y" -m experiments.relay_record "$BASE" "$A" "$A" "$OIDN" "$BASE/relay.json" --render
for label in rapid quality; do
    for shot in original edit; do
        ffmpeg -hide_banner -loglevel error -n -framerate 24 -start_number 1 \
            -i "$G/$label$shot/frame_%04d.png" -map_metadata -1 -c:v libx264 \
            -preset veryfast -crf 14 -pix_fmt yuv420p -movflags +faststart "$G/$label$shot.mp4"
    done
done
