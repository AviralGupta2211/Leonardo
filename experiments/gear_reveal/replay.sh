#!/usr/bin/env bash
# Make and judge both cuts from public source. Needs Python 3.11 with bpy 4.5, NumPy,
# this package and FFmpeg. Finished frames are kept, so a second call goes on from there.
#
#   bash experiments/gear_reveal/replay.sh OUT          both cuts, about twelve hours on 4 cores
#   bash experiments/gear_reveal/replay.sh OUT small    the edit tools and faults only, 320 x 180
#   bash experiments/gear_reveal/replay.sh OUT speed    the speed trials, about five hours. Both cuts
#                                                       come first. Let nothing else run beside them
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
  gear speed "$out/approved" "$out/revision" "$out/speed/trials" --frames 64,77,90 \
    --fewer 45 --crop lettering:90:300:420 --crop bearing:77:1150:700
  gear speed "$out/approved" "$out/revision" "$out/speed/kept" --frames 57-108 --kept
  gear speed "$out/approved" "$out/revision" "$out/speed/made" --frames 58-64 --made
  gear speed "$out/revision" "$out/approved" "$out/speed/undone" --frames 62-64 --made
  # Another machine, light and camera, fixed before anything here was tuned.
  for name in second second-revision; do
    mkdir -p "$out/speed/$name"
    gear stage $here/$name.json "$out/speed/$name/take.blend"
  done
  gear speed "$out/speed/second" "$out/speed/second-revision" "$out/speed/second-trials" \
    --frames 52,70,84 --arms usual,paths
  # A small note on the first film: the rack of pins leaves the bench.
  mkdir -p "$out/speed/small-note"
  gear stage $here/small-note.json "$out/speed/small-note/take.blend"
  gear speed "$out/approved" "$out/speed/small-note" "$out/speed/small-note-trials" \
    --frames 10,40,90 --arms usual,paths
  exit
fi

gear proof "$out/small"
[ "${2:-}" = small ] && exit

gear take $here/shot.json "$out/approved" --store "$out/store"
gear judge "$out/approved" "$out/approved-judge.json" --exact 5
gear take $here/revision.json "$out/revision" --store "$out/store"
gear judge "$out/revision" "$out/revision-judge.json" --against "$out/approved" --exact 7
# A checksum for the pixels of every frame. The files also hold the time of the render.
for cut in approved revision; do
  ffmpeg -v error -y -framerate 24 -start_number 1 -i "$out/$cut/frames/%04d.png" \
    -f framehash "$out/$cut-pixels.txt"
done
gear changes "$out/approved" "$out/revision" "$out/changes"
gear boards "$out/approved" "$out/revision" "$out/boards" --changes "$out/changes"
gear reference "$out/approved" "$out/reference" --crop teeth:94-96:300:420 \
  --crop hub:66-67:1160:400 --crop bearing:85-86:1100:800 --crop "fast teeth:42-43:400:500"
# The new wheel as the arm leaves it, and its spokes mirrored in the balls of the bearing.
gear reference "$out/revision" "$out/reference-revised" --crop reveal:59-60:700:230 \
  --crop mirror:62-63:560:680

# What two small notes cost at full size: a softer knock, and the way back.
gear take $here/revision.json "$out/softer" --store "$out/store" --set sound.click=0.7
gear take $here/shot.json "$out/undo" --store "$out/store"

# Another machine, light and camera, as a small film with the same tools. It was fixed before the
# tuning and stays as it is. The judge refuses it, because its strip light burns out on the brass.
small=(--store "$out/second/store" --set "size=[480,270]" --set render.samples=16)
gear take $here/second.json "$out/second/approved" "${small[@]}"
gear judge "$out/second/approved" "$out/second/approved-judge.json" --exact 2 || true
gear take $here/second-revision.json "$out/second/revision" "${small[@]}"
gear judge "$out/second/revision" "$out/second/revision-judge.json" \
  --against "$out/second/approved" --exact 2 || true
# A weaker strip light is one note, and with it the film passes.
gear take $here/second-light.json "$out/second/light" "${small[@]}"
gear judge "$out/second/light" "$out/second/light-judge.json" \
  --against "$out/second/approved" --exact 2
