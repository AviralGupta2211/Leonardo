# Duet · Parallel movie verification

[Complete take clocks and decoded hashes](takes.json) · [Original AB](original-ab.json) and [BA](original-ba.json) · [Edit AB](edit-ab.json) and [BA](edit-ba.json)

**Median time saved per verifier pair was 29.4%. The complete exported-scene workflow saved 2.6–6.2% across four pairs.** Each of the 768 newly rendered 1080p frames matched the corresponding decoded RGB from the previous [Dispatch](../50-dispatch/README.md) preview. The MP4 hashes also matched on this installation. The preview still fails the local visual criteria. Duet changes archive handling only.

Run the FFprobe presentation check and FFmpeg RGB readback concurrently with hashing the MP4. A pair of buffers bounds the number of decoded frames held by the reader. Both child processes must finish successfully within the verifier deadline. Every frame hash, presentation timestamp, duration, frame count and movie identity must match. The unchanged Stream encoder runs alongside rendering and publishes only after a successful check. The optional wrapper uses a private copy of the existing function bindings for each call. It depends on the pinned implementation of Stream. Reverting to the original Stream entry point drops the experiment.

## Complete runs

The parent times a fresh Relay worker, preparation from an audited export, render, display conversion, concurrent libx264rgb encoding, verification and receipt generation. All entries use the same two primary samples, lights, seed, camera and geometry. Reversing the order on both layouts gives a small check on order effects. The study also runs the previous verifier again on all eight files outside those clocks. There was no post-selection by speed.

| Layout and order | Stream seconds | Duet seconds | Stream verification | Duet verification |
|---|---:|---:|---:|---:|
| Original, Stream first | 8.143 | 7.743 | 1.290 | .895 |
| Original, Duet first | 7.955 | 7.747 | 1.201 | .893 |
| Edit, Duet first | 8.434 | 7.909 | 1.359 | .982 |
| Edit, Stream first | 8.098 | 7.837 | 1.246 | .989 |

The separate verifier benchmark reopens the two archived Rapid movies from Dispatch with warm inputs. Both orders comprise four alternating pairs each per layout, 16 pairs in total. Median Stream times ranged from 1.318 to 1.411 seconds per group. Duet ranged from .885 to .954 seconds. Each observation includes launch of both video tools. A first attempted launch stopped at the swap query before any timed sample. The four reports replace absolute paths with paths relative to the delivery directory.

The independent offline quality check of the Studio runs overlapped part of the complete take study. Background load, swap and thermal behavior were uncontrolled. Duet consumed slightly more CPU in three of the four take comparisons. Two orders per shot cannot establish statistical confidence. Scene building, setup, creative acceptance and quality review are outside these clocks. No speedup from this experiment may be multiplied into a separately measured end-to-end result.

The first implementation saved 2.8–4.5% on complete takes. Review found an unbounded wait if a hashing task stalled and mutable serialization of the default thread settings. The table and reports above use a fresh run with both fixes. One shared deadline covers pipe, process and hash waits. OS calls such as process launch, termination or file stat can take additional time. Stuck daemon work may survive until process exit. Use the dedicated verifier process on local regular files.

## Replay

Use the prior Forge, Alloy, Rapid and AgX inputs, a fresh destination and the same Apple Silicon Python environment. The paired verifier reads existing artifacts and creates no movie. The take study creates fresh renders. Omit `--run` on the last command to recheck all eight movies in place with a new report path.

```sh
export PYTHONPATH=src
D=output/delivery
for shot in original edit
do
  V="$D/fresh/rapid-$shot/movie"
  "$Y" -m experiments.duet_bench "$V/movie.mp4" "$V/result.json" --repeats 4 \
    --output "$D/$shot-ab.json"
  "$Y" -m experiments.duet_bench "$V/movie.mp4" "$V/result.json" --repeats 4 \
    --reverse --output "$D/$shot-ba.json"
done
"$Y" -m experiments.duet_record output/forge/hero output/alloy output/finish \
  "$D/dual2" "$D/dual2.json" --run
python -m pytest -q tests/test_duet*.py
```
