#!/bin/bash
# Run from the repository root. Use Bash, Blender 4.5 Metal, dev Python and ffmpeg.
set -eu
B=${BLENDER:-blender}
P=${PYTHON:-python3}
mkdir "$1"
R=$(cd "$1" && pwd)
build() {
    "$B" -b --factory-startup --disable-autoexec --python-exit-code 1 \
        -P experiments/lumen_stage.py -- build "$R/$1.blend" "$2"
    "$B" -b --factory-startup --disable-autoexec "$R/$1.blend" --python-exit-code 1 \
        -P experiments/lumen_reopen.py -- "$R/$1-reopen.json"
}
run() {
    shot=$1
    label=$2
    shift 2
    "$P" -m experiments.lumen_run "$B" "$R/$shot.blend" "$R/$label" "$@"
}
score() {
    "$P" -m experiments.lumen_score "$R/$1" "$R/$2" "$R/$1-$2.json"
}

build mark1 pilot
run mark1 preview dynamic 12
run mark1 full12 full 12
run mark1 fixed12 fixed 12
run mark1 full4 full 4
run mark1 full32 full 32
run mark1 target full 96 --seed 193
run mark1 seed96 full 96
run mark1 hd_dyn dynamic 24 --height 1080
run mark1 hd_fix fixed 24 --height 1080
run mark1 hd_full full 24 --height 1080
run mark1 hd_seed full 24 --height 1080 --seed 193
run mark1 hd_grid aligned 24 --height 1080
run mark1 grid12 aligned 12
run mark1 fulladapt full 24 --height 1080 --adaptive 0.03
run mark1 gridadapt aligned 24 --height 1080 --adaptive 0.03
run mark1 fixadapt fixed 24 --height 1080 --adaptive 0.03
for test in fixed12 preview grid12; do score full12 "$test"; done
for test in full4 full12 full32 seed96; do score target "$test"; done
for test in hd_dyn hd_fix hd_seed hd_grid fulladapt; do score hd_full "$test"; done
for test in gridadapt fixadapt; do score fulladapt "$test"; done

for method in aligned full fixed locked; do
    run mark1 "take-$method" "$method" 24 --frames full --height 1080
    "$P" -m experiments.lumen_delivery "$R/take-$method"
done
score take-full take-aligned
score take-full take-fixed
score take-full take-locked
build brass brass
run brass brass-full full 24 --height 1080 --frames 9,41,83
run brass brass-grid aligned 24 --height 1080 --frames 9,41,83
score brass-full brass-grid
"$P" -m experiments.lumen_study "$R" "$R/study.json"
build pilot3 pilot
run pilot3 pilot3-check aligned 24 --height 1080
"$P" -m experiments.lumen_replica "$R" "$R/replica.json"
