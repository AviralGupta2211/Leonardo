#!/bin/bash
# Use the completed Finish output and a fresh directory.
set -eu
B=${BLENDER:-blender}
P=${PYTHON:-python3}
: "${OIDN:?Set OIDN to the installed libOpenImageDenoise.dylib}"
F=$(cd "$1" && pwd)
mkdir "$2"
Z=$(cd "$2" && pwd)
"$P" -m experiments.rescue_predict "$Z" "$F"
"$P" -m experiments.rescue_repair "$Z" "$F" "$B"
"$P" -m experiments.rescue_predict "$Z/one" "$F" --single "$Z/model.json"
"$P" -m experiments.rescue_repair "$Z/one" "$F" "$B"
"$P" -m experiments.rescue_controls "$Z" "$F" "$OIDN" "$B"
"$P" -m experiments.rescue_record "$Z" "$F" "$OIDN" "$Z/study.json"
