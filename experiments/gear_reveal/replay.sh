#!/usr/bin/env bash
# Make and judge both cuts from public source. Needs Python 3.11 with bpy 4.5, NumPy,
# this package and FFmpeg. Finished frames are kept, so a second call goes on from there.
#
#   bash experiments/gear_reveal/replay.sh OUT          everything, about eight hours on 4 cores
#   bash experiments/gear_reveal/replay.sh OUT small    the edit tools and faults only, 320 x 180
set -euo pipefail
out=${1:?Name a folder for the results}
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD:$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
gear() {
  local step=$1
  shift
  "${PYTHON:-python3}" -m "experiments.gear_reveal.$step" "$@"
}

gear proof "$out/small"
[ "${2:-}" = small ] && exit

here=experiments/gear_reveal
gear take $here/shot.json "$out/approved" --store "$out/store"
gear judge "$out/approved" "$out/approved-judge.json" --exact 4
gear take $here/revision.json "$out/revision" --store "$out/store"
gear judge "$out/revision" "$out/revision-judge.json" --against "$out/approved"
gear boards "$out/approved" "$out/revision" "$out/boards"
gear changes "$out/approved" "$out/revision" "$out/changes"
gear reference "$out/approved" "$out/reference" --crop teeth:96:300:420 --crop hub:66:1160:400 \
  --crop bearing:96:1100:800
