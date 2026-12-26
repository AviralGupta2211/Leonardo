# Signal 2 · A bridge in the rain

The keeper hears the train before the camera finds it. The lever strikes at
10.50 s. The locomotive brakes and stops at the broken edge at 28 s. A cut at 29 s
moves the listener inside the carriage. The last four seconds leave room for
a small sound against the glass.

This optional [mix and camera plan](plan.json) keeps the 17 takes, 792 frames
and all their cuts. Seven editable 48 kHz stereo layers use original procedural
effects. No score, voice, third-party samples or rendered assets are bundled.
The weather, lens treatment, grain, framing and gain curves can be edited
independently. Disable the pass by using the original clean movie.

## Reproduce

Use a fresh directory for every run. Keep take, stem and delivery directories
separate. This is an optional draft for #155. For ordinary use, run the
following from `previs` in the draft checkout with its film dependencies,
Node 22, Chromium, Python 3.11, NumPy, OpenCV, FFmpeg and FFprobe. Review
any changes to the film before reusing the timed cues.

```sh
D=$(mktemp -d)
node cli.mjs render films/signal-2/film.js --no-review --no-passes --pages 1 --out "$D/takes"
node finish/footfalls.mjs > "$D/contacts.json"
python - "$D/contacts.json" <<'PY'
import json, pathlib, sys
def read(path):
    return json.loads(pathlib.Path(path).read_bytes())
assert read(sys.argv[1]) == read("films/signal-2/foley/steps.json")
PY
python finish/signal_mix.py "$D/sound"
python finish/polish.py "$D/sound/plan.json" --takes "$D/takes/shots" --out "$D/export" --jobs 2
python finish/signal_check.py "$D/takes/shots" "$D/sound" "$D/export" "$D/evidence.json"
node --test tests/footfalls.test.mjs
python -m pytest -q tests/test_rail_foley.py tests/test_signal_mix.py
```

For the measured version, the picture sources came from a separate disposable
checkout. To reproduce that stage, run this from a clean repository root with
the following public commits available, then run only the render command in
that checkout's `previs` directory after installing the film dependencies.
Use the same absolute `D` for the remaining commands back in the mix checkout.
The three diffs describe the exact earlier picture input. Do not use this
historical assembly for new finishing work.

```sh
T=$(mktemp -d)
BASE=c3ef6a141a7bd8db4335feff77fd860f58727721
git worktree add --detach "$T/picture" "$BASE"
for tip in ed1e0380faf38f518745dd5c65066c6ecf5528c2 \
           58a6fcbc7242bbbbeeb6fbed757ecc66df7001b0 \
           1190f282cded08881f4f50f079a0e981b17014d5
do
  git diff --binary "$(git merge-base "$BASE" "$tip")" "$tip" -- previs/ | git -C "$T/picture" apply
done
```

For byte comparison, use the original mix commit `d153c6211bb269cf22cf8f7018cd88dbc58192dc`. The updated checker also accepts the second picture cache version in `62585aa`. That revision improves near-black values and can change decoded picture fingerprints.

The measured finishing command uses the standalone join in
`c0e9d88f45860e9c9cf2d797d834664ee99c4489`, the original base of this draft. Film
inputs stayed unchanged from the picture revision to this base. The earlier
#161 join is deliberately absent from finishing owing to frame reorder issues.
The 20 [foot contacts](steps.json) are low sustained boot positions relative
to the keeper's path. A 25 mm walking tolerance and zero sprint tolerance
approximate stance. The run and boots shots share one stride. This heuristic estimates timing and does not simulate collisions.

## Measured delivery

See [the local run receipt](evidence.json) for source, stem and export
fingerprints. The 1680×720, 24 fps H.264 export has 792 distinct decoded
pictures at exact presentation timestamps. All decoded pictures match the
silent export in order. AAC decoded to 1,584,000 samples per channel.
Correlation against the master near 10.50, 22.50 and 29.23 s found zero
sample offset at all three points. Loudness measured −18.1 LUFS and true
peak −1.9 dBTP. The checker decodes all 17 pieces in plan order, reconstructs the mix, checks both channels in every second and tests stereo placement. This also works when #197 removes the scratch movie and WAV. It records hashes for comparison across runs. It
cannot establish authorship or prove that a different set of takes depicts
the intended action.

On a local M3 Pro the picture stage reported 245 s. Two identical stem runs
produced matching files, one taking 2.93 s. The picture finishing pass took
119.65 s and the separate mix and mux with precomputed pieces took 5.55 s.
These are single observations from separate commands under shared load.
The recipe above performs finishing and sound together. Byte identity depends
on the numerical libraries, browser and codecs. The measured environment
used Node 22.23.5, NumPy 2.2.6, OpenCV 4.11 and FFmpeg 9.1.

The source inspection reported seven warnings including a 22 cm lever-frame
overlap, an unsupported driver and framing concerns. The mix was auditioned
and six stills inspected. No photorealism, release quality, rights clearance
or rendering speed qualification is inferred.
