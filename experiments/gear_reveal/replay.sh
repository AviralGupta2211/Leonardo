#!/usr/bin/env bash
# Make and judge both cuts from public source. Needs Python 3.11 with bpy 4.5, NumPy,
# this package and FFmpeg. Finished frames are kept, so a second call goes on from there.
#
#   bash experiments/gear_reveal/replay.sh OUT          both cuts, about nine hours on 4 cores
#   bash experiments/gear_reveal/replay.sh OUT small    the edit tools and faults only, 320 x 180
#   bash experiments/gear_reveal/replay.sh OUT speed    the speed trials, once both cuts are done.
#                                                       Let nothing else run beside them
set -euo pipefail
out=${1:?Name a folder for the results}
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD:$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
gear() {
  local step=$1
  shift
  "${PYTHON:-python3}" -m "experiments.gear_reveal.$step" "$@"
}
here=experiments/gear_reveal

if [ "${2:-}" = speed ]; then
  gear speed "$out/approved" "$out/revision" "$out/speed/profile" --frames 64 --profile
  gear speed "$out/approved" "$out/revision" "$out/speed/trials" --frames 64,77,90,102 \
    --fewer 45 --crop lettering:90:300:420 --crop bearing:77:1150:700
  gear speed "$out/approved" "$out/revision" "$out/speed/kept" --frames 57-108 --kept
  exit
fi

gear proof "$out/small"
[ "${2:-}" = small ] && exit

gear take $here/shot.json "$out/approved" --store "$out/store"
gear judge "$out/approved" "$out/approved-judge.json" --exact 4
gear take $here/revision.json "$out/revision" --store "$out/store"
gear judge "$out/revision" "$out/revision-judge.json" --against "$out/approved" --exact 4
gear changes "$out/approved" "$out/revision" "$out/changes"
gear boards "$out/approved" "$out/revision" "$out/boards" --changes "$out/changes"
gear reference "$out/approved" "$out/reference" --crop teeth:94-96:300:420 \
  --crop hub:66-67:1160:400 --crop bearing:85-86:1100:800 --crop "fast teeth:42-43:400:500"
