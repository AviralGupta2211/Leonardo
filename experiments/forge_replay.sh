#!/bin/bash
# Run from the repository root after the full Alloy study.
set -eu
B=${BLENDER:-blender}
Y=${PYTHON:-python3}
: "${OIDN:?Set OIDN to the path of libOpenImageDenoise.dylib}"
A=$(cd "$1" && pwd)
F=$A
mkdir -p "$(dirname "$2")"
mkdir "$2"
BASE=$(cd "$2" && pwd)
G="$BASE/hero"
"$Y" -m experiments.forge_design "$A/design" "$G" --preset hero --blender "$B" > "$BASE/hero-log.json"
cp "$A/alloy" "$A/radial.metal" "$A/paired.metal" "$G/"
"$Y" -m experiments.alloy_control "$G/design" original "$G/hdoriginal" "$B" --height 1080 --frames 1,48,96 --samples 64 --seed 37 --adaptive 0.02
"$Y" -m experiments.alloy_control "$G/design" original "$G/quickoriginal" "$B" --height 1080 --frames 1,48,96 --samples 8 --seed 37 --adaptive 0.05
"$Y" -m experiments.alloy_control "$G/design" original "$G/leanoriginal" "$B" --height 1080 --frames 1,48,96 --samples 4 --seed 37 --adaptive 0.05
"$Y" -m experiments.alloy_control "$G/design" edit "$G/hdedit" "$B" --height 1080 --frames 1,48,96 --samples 64 --seed 37 --adaptive 0.02
"$Y" -m experiments.alloy_control "$G/design" edit "$G/quickedit" "$B" --height 1080 --frames 1,48,96 --samples 8 --seed 37 --adaptive 0.05
"$Y" -m experiments.alloy_control "$G/design" edit "$G/leanedit" "$B" --height 1080 --frames 1,48,96 --samples 4 --seed 37 --adaptive 0.05
"$Y" -m experiments.alloy_run "$G" original "$G/guideoriginal" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter guided --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" original "$G/fulloriginal" "$F" "$OIDN" --height 1080 --samples 16 --mode 3 --filter guided --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" original "$G/fineoriginal" "$F" "$OIDN" --height 1080 --samples 64 --mode 3 --filter guided --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" original "$G/plateoriginal" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter color --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" original "$G/largepairoriginal" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" original "$G/edgeoriginal" "$F" "$OIDN" --height 1080 --samples 4 --mode 1 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" original "$G/preciseoriginal" "$F" "$OIDN" --height 1080 --samples 16 --mode 3 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" edit "$G/guideedit" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter guided --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" edit "$G/fulledit" "$F" "$OIDN" --height 1080 --samples 16 --mode 3 --filter guided --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" edit "$G/fineedit" "$F" "$OIDN" --height 1080 --samples 64 --mode 3 --filter guided --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" edit "$G/plateedit" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter color --frames 1,48,96 --seed 37 --shader "$G/radial.metal"
"$Y" -m experiments.alloy_run "$G" edit "$G/largepairedit" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" edit "$G/edgeedit" "$F" "$OIDN" --height 1080 --samples 4 --mode 1 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" edit "$G/preciseedit" "$F" "$OIDN" --height 1080 --samples 16 --mode 3 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_panels "$G" "$G/panels" --label Forge --frames 1,96 --seed 79129
"$Y" -m experiments.alloy_control "$G/design" original "$G/cyclesoriginal" "$B" --height 1080 --frames full --samples 8 --seed 37 --adaptive 0.05
"$Y" -m experiments.alloy_control "$G/design" edit "$G/cyclesedit" "$B" --height 1080 --frames full --samples 8 --seed 37 --adaptive 0.05
"$Y" -m experiments.alloy_run "$G" original "$G/movieoriginal" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter paired --frames full --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" original "$G/sprintoriginal" "$F" "$OIDN" --height 1080 --samples 4 --mode 1 --filter paired --frames full --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" edit "$G/movieedit" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter paired --frames full --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_run "$G" edit "$G/sprintedit" "$F" "$OIDN" --height 1080 --samples 4 --mode 1 --filter paired --frames full --seed 37 --shader "$G/paired.metal" --calibration "$A"
G="$BASE/hero"
"$Y" -m experiments.cards_movie "$G/movieoriginal" "$G/movieoriginal-lossless" --height 1080
ffmpeg -hide_banner -loglevel error -n -framerate 24 -start_number 1 -i "$G/movieoriginal/frame_%04d.png" -map_metadata -1 -c:v libx264 -preset veryfast -crf 14 -pix_fmt yuv420p -movflags +faststart "$G/movieoriginal.mp4"
ffprobe -v error -count_frames -show_entries stream=width,height,nb_read_frames,avg_frame_rate "$G/movieoriginal.mp4"
"$Y" -m experiments.cards_movie "$G/cyclesoriginal" "$G/cyclesoriginal-lossless" --height 1080
"$Y" -m experiments.cards_movie "$G/sprintoriginal" "$G/sprintoriginal-lossless" --height 1080
"$Y" -m experiments.cards_movie "$G/movieedit" "$G/movieedit-lossless" --height 1080
ffmpeg -hide_banner -loglevel error -n -framerate 24 -start_number 1 -i "$G/movieedit/frame_%04d.png" -map_metadata -1 -c:v libx264 -preset veryfast -crf 14 -pix_fmt yuv420p -movflags +faststart "$G/movieedit.mp4"
ffprobe -v error -count_frames -show_entries stream=width,height,nb_read_frames,avg_frame_rate "$G/movieedit.mp4"
"$Y" -m experiments.cards_movie "$G/cyclesedit" "$G/cyclesedit-lossless" --height 1080
"$Y" -m experiments.cards_movie "$G/sprintedit" "$G/sprintedit-lossless" --height 1080
G="$BASE/fill"
"$Y" -m experiments.forge_design "$A/design" "$G" --preset fill --blender "$B" > "$BASE/fill-log.json"
cp "$A/alloy" "$A/radial.metal" "$A/paired.metal" "$G/"
"$Y" -m experiments.alloy_control "$G/design" original "$G/hdoriginal" "$B" --height 1080 --frames 1,48,96 --samples 64 --seed 37 --adaptive 0.02
"$Y" -m experiments.alloy_run "$G" original "$G/largepairoriginal" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"
"$Y" -m experiments.alloy_control "$G/design" edit "$G/hdedit" "$B" --height 1080 --frames 1,48,96 --samples 64 --seed 37 --adaptive 0.02
"$Y" -m experiments.alloy_run "$G" edit "$G/largepairedit" "$F" "$OIDN" --height 1080 --samples 8 --mode 2 --filter paired --frames 1,48,96 --seed 37 --shader "$G/paired.metal" --calibration "$A"

G=$BASE
"$Y" -m experiments.forge_record "$G" "$A" "$F" "$OIDN" "$G/study.json"
"$Y" -m experiments.forge_light "$G" "$G-lighting" --seed 78719
