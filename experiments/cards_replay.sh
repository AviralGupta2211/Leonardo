#!/bin/sh
# Run from repository root on an Apple Silicon Mac with Blender 4.5 LTS.
set -eu
C=${1:?choose a new working directory}
PY=${PYTHON:-python3}
B=${BLENDER:-blender}
mkdir "$C"
export PYTHONPATH="$PWD/src"
for engine in paper cards; do
    binary=series
    if [ "$engine" = cards ]; then binary=coverage; fi
    c++ -O3 -std=c++17 "experiments/$engine.cpp" -o "$C/$binary"
done
for scene in transit ticket; do
    input="experiments/cards/$scene.json"
    "$PY" -m experiments.cards_prepare "$input" "$C/$scene" --blender "$B" --legacy-fill
    "$PY" -m experiments.cards_prepare "$input" "$C/only-$scene" --blender "$B"
done
for pass in transit only-transit; do
    for n in 8 32 128 512; do
        "$PY" -m experiments.meridian_run "$C/$pass/shot.blend" "$C/$pass-$n" \
            --probe --samples "$n" --blender "$B"
    done
done
"$PY" -m experiments.cards_series experiments/cards/transit.json "$C/series" "$C/t-probe" --probe
"$PY" -m experiments.cards_series experiments/cards/transit.json "$C/coverage" "$C/linear-probe" --probe
for seed in 37 193; do
  d="$C/control-128-$seed"
  "$PY" -m experiments.meridian_run "$C/only-transit/shot.blend" "$d" --seed "$seed" --samples 128 --blender "$B" > "$d.stats" 2>&1 || { tail -15 "$d.stats"; exit 1; }
done
"$PY" -m experiments.cards_metrics "$C/control-128-37" "$C/control-128-193" "$C/seeds128.json" --frames full
"$PY" -m experiments.cards_series experiments/cards/transit.json "$C/coverage" "$C/linear-360"
for s in 37 193; do
 "$PY" -m experiments.cards_metrics "$C/control-128-$s" "$C/linear-360" "$C/match-128-$s.json" --frames full
done
for seed in 37 193; do
  d="$C/transit-360-256-$seed"
  "$PY" -m experiments.meridian_run "$C/only-transit/shot.blend" "$d" --seed "$seed" --samples 256 --height 360 --blender "$B" > "$d.stats" 2>&1 || { tail -15 "$d.stats"; exit 1; }
done
"$PY" -m experiments.cards_metrics "$C/transit-360-256-37" "$C/transit-360-256-193" "$C/seeds-transit-360-256.json" --height 360 --frames full
for spec in transit.720 transit.1080 ticket.360; do
  scene=${spec%.*}
  height=${spec#*.}
  "$PY" -m experiments.cards_series "experiments/cards/$scene.json" "$C/coverage" "$C/$spec" --height "$height"
  "$PY" -m experiments.paper_witness "experiments/cards/$scene.json" "$C/$spec/linear-display.rgb" --width $((height*16/9)) --height "$height" --out "$C/$spec/witness.json"
done
"$PY" -m experiments.paper_witness experiments/cards/transit.json "$C/linear-360/linear-display.rgb" --width 640 --height 360 --out "$C/linear-360/witness.json"
for s in 37 193; do
 "$PY" -m experiments.cards_metrics "$C/transit-360-256-$s" "$C/linear-360" "$C/match-256-$s.json" --frames full
done
"$PY" -m experiments.meridian_run "$C/only-transit/shot.blend" "$C/mid-probe" --probe --height 720 --samples 256 --blender "$B" > "$C/mid-probe.stats" 2>&1
"$PY" -m experiments.cards_metrics "$C/mid-probe" "$C/transit.720" "$C/mid-check.json" --height 720 --frames 1,48,96
"$PY" - "$C/mid-check.json" <<'PY'
import sys,json
r=json.load(open(sys.argv[1]))
print('720p',r['min_block_ssim'],r['max_rgb_mae'])
if r['min_block_ssim'] < .92: raise ValueError('check the 720p reference')
PY
for seed in 37 193; do
  d="$C/transit-1080-256-$seed"
  "$PY" -m experiments.meridian_run "$C/only-transit/shot.blend" "$d" --seed "$seed" --samples 256 --height 1080 --blender "$B" > "$d.stats" 2>&1 || { tail -15 "$d.stats"; exit 1; }
done
"$PY" -m experiments.cards_metrics "$C/transit-1080-256-37" "$C/transit-1080-256-193" "$C/seeds-transit-1080-256.json" --height 1080 --frames full
for s in 37 193; do
 "$PY" -m experiments.cards_metrics "$C/transit-1080-256-$s" "$C/transit.1080" "$C/match-1080-256-$s.json" --height 1080 --frames full
done
"$PY" -m experiments.meridian_run "$C/only-ticket/shot.blend" "$C/edit-probe" --probe --samples 256 --blender "$B" > "$C/edit-probe.stats"
"$PY" -m experiments.cards_metrics "$C/edit-probe" "$C/ticket.360" "$C/edit-check.json" --frames 1,48,96
for h in 360 1080; do
    candidate=linear-360
    if [ "$h" = 1080 ]; then candidate=transit.1080; fi
    for arm in "$candidate" "transit-$h-256-37" "transit-$h-256-193"; do
        "$PY" -m experiments.cards_movie "$C/$arm" "$C/movie-$arm" --height "$h"
    done
done
"$PY" -m experiments.cards_study "$C" "$C/study.json"
