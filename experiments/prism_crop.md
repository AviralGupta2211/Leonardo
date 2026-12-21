# Prism crop · Issue 106

**Try two allocations, a 24 px minimum extra margin and a 40 px target.** This design was selected on CPU before the Blender runs. See [the measured results](../evidence/61-prism/README.md) for the subsequent pilot and full films. The CLI is `experiments.prism_crop`. The older Metal experiment called `experiments.prism_run` is independent.

## What the controls say

Wall seconds from existing 1080p, TGA, 8 spp receipts in `output/delivery/window1` and `window2`, starting from the corresponding `interval3/{original,edit}/stage`. Pilots write PNGs at 1, 48 and 96. Full runs deliver a verified lossless RGB movie.

| Shot / scope | Native | Fixed | Moving | Window interval | Tight |
|---|---:|---:|---:|---:|---:|
| Original pilot | 4.689 | 3.377 | 2.715 | 3.344 | 2.832 |
| Edit pilot | 4.239 | 2.866 | 2.376 | 3.506 | 3.063 |
| Original full | 85.878 | 56.501 | 44.970 | 43.699 | 51.332 |
| Edit full | 99.276 | 56.629 | 44.833 | 39.202 | 51.346 |

The four-run Window interval arm is the fastest measured full control here. The three-frame ranking differs. The following fractions count submitted film pixels across all 96 poses.

| Shot | Window moving | Window interval | Boxes at 24 px / two runs | Prism at 24 px / two runs, estimated |
|---|---:|---:|---:|---:|
| Original | 37.91% | 33.44% | 33.73% | 30.59–30.66% |
| Edit | 37.07% | 31.05% | 31.01% | 27.58–28.64% |

The CPU study verifies the saved-stage hash and receipts, then uses the matching Forge hero export with all transforms, replacing the former tabletop with Interval's three finite slabs. It reconstructs the shifted perspective camera from the build function. All 768 edges of the baseline boxes match the recorded projections exactly. The two estimates use corners of the flat faces and corners of the unbeveled stock. They illustrate sensitivity to bevels and alignment. An independent projection of every exported triangle corner plus the stock corners matched the reduced hull on all six pilot poses. Blender will use the evaluated bevel vertices. The offline estimates never feed the renderer.

As a fill-only diagnostic, assemble crops cut from each of six native pilot PNGs using both estimated layouts. All guards passed. Maximum absolute RGB code change was 16 across the film and 1 after excluding the outer eight rows and columns. A native crop taken after denoising cannot predict how rendering with a border changes OIDN inside the image.

### Allocation tradeoff

The model pairs native and fixed exposure times at each frame after startup and takes the median difference per extra megapixel. It estimates the resize penalty by contrasting tight against interval on poses where interval kept its size. Subtract the area effect and compare median residuals with and without a tight size change. These noisy estimates are 0.322 and 0.401 s/MP and 0.362 and 0.367 s/resize for original and edit respectively.

Against four-run Window interval, the default plan saves an estimated **2.50–2.55 s original and 2.66–3.50 s edit** before additional planning, synchronization and timing variation. Three runs model within 0.03 s of two on the original, and save another 0.24–0.41 s on the edit. The 16 px floor models a further 0.32 s on the original at two runs. Keep 24 for the initial trial to preserve context. These are gross differences from a linear model. Only the timed take can establish a gain. A smaller sky crop alone looks insufficient for the tenfold goal.

## Why the geometry is conservative

* Recheck the Interval contract and its evaluated outer boxes on every pose. This includes the entire finite receiver, every blocker and every other mesh. The area lights must be camera-invisible. With opaque film, constant world, no volumes, no depth of field or motion blur, a ray missing all surfaces sees only the world. Moving lights, reflections, soft shadows, contact and indirect bounce changes can affect any surface. Render them all from the intact scene on every exposure. No interframe pixels are reused.
* For each distinct local Z value keep the planar convex hull of the evaluated vertices. Integer orientation tests on a common dyadic lattice avoid pruning a nearly collinear extreme. The union of these rings has exactly the same convex hull as all vertices. Cache only when the full local coordinate buffer matches. Apply the current evaluated world transform, including parented rotating parts, then the camera matrix with both shifts and the real pixel aspect.
* For positive clip depths, projection reweights convex coefficients by depth and renormalizes. Thus every projected triangle lies within the projected vertex hull. Inspect projected local boxes in decreasing area order. A box already enclosed by the current answer cannot extend any of the four support edges. Only those meshes can skip hull refinement. Round outward and retain Interval's 8 px safety pad. Fall back to full film for uncertain depth, edge contact or inconsistent enclosure. Reject unsupported scenes. This assumes the audited Blender preview/render modifier parity and normal Interval numerical scale.
* Run Window's aligned area optimizer at the minimum margin. For each frame and axis, increase symmetric context as far as the allocated dimension allows up to the target. Replan the larger bounds. The first partition remains feasible because both dimensions still fit. Larger bounds cannot lower the minimum area. Check unchanged area and size-run count. Origins can change more often. At least 333 of 384 sides per modeled layout had 32 px or more beyond the safety pad.
* Keep the 32 px grid on removed margins, native high-quality guided OIDN, eight-pixel trim, 12 px guard and Window's calibrated sky. The renderer writes the raw padded geometry to `worker.json` and the expanded support to `plan.json`. The host replays both planning steps. Geometry coverage does not certify pixel equality, denoiser context or visual acceptance.

## Reproduce on CPU

Run from the repository root. Set Y to the test Python with Pillow, pytest and Ruff and N to an arm64 Python with NumPy and Pillow. For Blender runs below use that arm64 Python as Y. This reads existing development receipts, exports and pilot stills. It does not decode movies or launch Blender.

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
"$Y" -m pytest -q -p no:cacheprovider tests/test_prism_crop.py
"$Y" -m ruff check --no-cache experiments/prism_{crop,cycles,study,support}.py tests/test_prism_crop.py
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 "$N" -m experiments.prism_study
```

## Blender measurement

Use a fresh destination per attempt. Run one job at a time. Both pilot and full plan every pose. The default seed is 37, adaptive threshold .05 and the trim is fixed at 8. The comparison command reads the actual settings and timeline from the receipts. It never renders.

```sh
export BLENDER="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
D=output/delivery
S=original
A="$D/interval3/$S/stage"
P="$D/prism1/$S"
"$Y" -m experiments.prism_crop "$A" "$P-pilot" --frames pilot --transport tga --samples 8 --height 1080
"$Y" -m experiments.prism_crop "$A" "$P-pilot" --check-against "$D/window1/$S-native"
```

Check the seam, worst block, highlights and moving gear edges. Repeat with `S=edit` and recompute A and P. If both pilots look sound, time full deliveries separately and compare each to its own native take.

```sh
"$Y" -m experiments.prism_crop "$A" "$P-full" --frames full
"$Y" -m experiments.prism_crop "$A" "$P-full" --check-against "$D/window2/$S-native"
```

Use `wall_s` including projection, scratch handling, encoding and movie verification. Record system load, memory, swap, failures and retries. Compare against the fastest acceptable matched arm. The separate comparison reads and verifies all RGB hashes and poses and reports the Window pixel protocol, temporal residuals and border changes. Inspect the 95 transitions, especially size changes, and obtain blind playback review before acceptance. If context is suspect, retry in a fresh directory with `--margin 32 --context 48`. If clean and worth measuring, try `--runs 3` on the edit. Keep failed evidence and return to Window or native for any regression. These clocks exclude construction, editorial review and upstream delivery work.
