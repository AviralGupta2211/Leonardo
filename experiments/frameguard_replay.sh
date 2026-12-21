#!/bin/bash
# First run the Alloy and Forge replays.
set -eu
Y=${PYTHON:-python3}
B=${BLENDER:-blender}
: "${OIDN:?Set OIDN to the path of libOpenImageDenoise.dylib}"
A=$(cd "$1" && pwd)
G=$(cd "$2" && pwd)
F=$A
replay_frameguard() {
    local destination=$1
    shift
    mkdir -p "$(dirname "$destination")"
    mkdir "$destination"
    D=$(cd "$destination" && pwd)
    mkdir "$D/design"
    cp "$A/alloy" "$A/paired.metal" "$D/"
    cp "$G/hero/design/original.json" "$D/design/"
    "$B" -b --factory-startup --disable-autoexec "$G/hero/design/original.blend" --python-exit-code 1 -P experiments/frameguard_camera.py -- "$D/design/original.json" "$D/design/original.blend" "$D/design/original-camera.json" "$@"
    "$B" -b --factory-startup --disable-autoexec "$D/design/original.blend" --python-exit-code 1 -P experiments/forge_audit.py -- "$D/design/original.json" "$D/design/original-report.json"
    "$B" -b --factory-startup --disable-autoexec "$D/design/original.blend" --python-exit-code 1 -P experiments/alloy_extract.py -- "$D/exportoriginal"
    cp "$G/hero/design/edit.json" "$D/design/"
    "$B" -b --factory-startup --disable-autoexec "$G/hero/design/edit.blend" --python-exit-code 1 -P experiments/frameguard_camera.py -- "$D/design/edit.json" "$D/design/edit.blend" "$D/design/edit-camera.json" "$@"
    "$B" -b --factory-startup --disable-autoexec "$D/design/edit.blend" --python-exit-code 1 -P experiments/forge_audit.py -- "$D/design/edit.json" "$D/design/edit-report.json"
    "$B" -b --factory-startup --disable-autoexec "$D/design/edit.blend" --python-exit-code 1 -P experiments/alloy_extract.py -- "$D/exportedit"
    "$Y" -m experiments.frameguard_record "$G/hero" "$D" "$A" "$F" "$OIDN" "$D/check.json" --geometry-only "$@"
    "$Y" -m experiments.alloy_run "${D}" original "${D}/movieoriginal" "$F" "$OIDN" --height 1080 --samples 16 --mode 3 --filter paired --frames full --seed 37 --shader "${D}/paired.metal" --calibration "$A"
    "$Y" -m experiments.alloy_run "${D}" edit "${D}/movieedit" "$F" "$OIDN" --height 1080 --samples 16 --mode 3 --filter paired --frames full --seed 37 --shader "${D}/paired.metal" --calibration "$A"
    "$Y" -m experiments.cards_movie "$D/movieoriginal" "$D/movieoriginal-lossless" --height 1080
    ffmpeg -hide_banner -loglevel error -n -framerate 24 -start_number 1 -i "$D/movieoriginal/frame_%04d.png" -map_metadata -1 -c:v libx264 -preset veryfast -crf 14 -pix_fmt yuv420p -movflags +faststart "$D/movieoriginal.mp4"
    ffprobe -v error -count_frames -show_entries stream=width,height,nb_read_frames,avg_frame_rate "$D/movieoriginal.mp4"
    "$Y" -m experiments.cards_movie "$D/movieedit" "$D/movieedit-lossless" --height 1080
    ffmpeg -hide_banner -loglevel error -n -framerate 24 -start_number 1 -i "$D/movieedit/frame_%04d.png" -map_metadata -1 -c:v libx264 -preset veryfast -crf 14 -pix_fmt yuv420p -movflags +faststart "$D/movieedit.mp4"
    ffprobe -v error -count_frames -show_entries stream=width,height,nb_read_frames,avg_frame_rate "$D/movieedit.mp4"
    "$Y" -m experiments.frameguard_record "$G/hero" "$D" "$A" "$F" "$OIDN" "$D/study.json" "$@"
}
replay_frameguard "$3"
replay_frameguard "$3-overview" --assembly
