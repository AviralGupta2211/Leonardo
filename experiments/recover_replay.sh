#!/bin/bash
# Run finish_replay.sh first. Reuse its binary, designs and reference images.
set -eu
B=${BLENDER:-blender}
P=${PYTHON:-python3}
: "${OIDN:?Set OIDN to the installed libOpenImageDenoise.dylib}"
F=$(cd "$1" && pwd)
mkdir "$2"
Q=$(cd "$2" && pwd)
for name in Satsuma Nightshift Trio Single; do
    "$B" -b --factory-startup --disable-autoexec "$F/$name.blend" --python-exit-code 1 \
        -P experiments/recover_extract.py -- "$Q/$name-extract.json"
    "$P" -m experiments.recover_scene "$Q" "$F" "$name"
    "$P" -m experiments.recover_space "$Q" "$F" "$name"
done
"$P" -m experiments.recover_record "$Q" "$F" "$OIDN" "$Q/study.json" --render
