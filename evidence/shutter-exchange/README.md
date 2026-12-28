# Can a moving surface survive a camera change?

[Task #256](https://github.com/AviralGupta2211/Leonardo/issues/256) extends the
[rigid transfer](../studio-exchange). Treat the following result as a rehearsal in
Blender 4.5.18 LTS with its bundled USD 0.25.2. The native Unreal Engine round trip
is still open. The subject here is an analytic ribbon with 729 vertices and 1,280
triangles, moving under a perspective camera for a second at 24 fps.

**Decision.** For this ribbon the adaptive schedule met all sampled tolerances with
48.7% fewer stage bytes than the lightest passing tested uniform cadence. The uniform
control was more accurate. Keep the uniform control for tight errors and fall back
to the original scene on any mismatch, lost import setting or missing sample.
This is a storage result. There is no demonstrated rendering speedup.

## Repeat locally

Use a trusted existing Blender 4.5 with USD and the local Python 3.11+ film/test
environment from the repository. From the checkout, set `BLENDER` to the application
binary and `OUT` to a fresh absolute physical directory name in an existing private
scratch directory. On macOS use physical paths such as `/private/tmp`. Do not
download a USD stage or change the importer's search paths for this experiment.

```sh
python -B -m pytest -p no:cacheprovider -q tests/test_shutter_exchange*.py
"$BLENDER" --background --factory-startup --disable-autoexec --python-exit-code 1 \
  -P experiments/shutter_exchange/pipeline.py -- "$OUT"
# Record the RESULT digest from the independent terminal log as PIN.
python -B -m experiments.shutter_exchange.report "$OUT" "$PIN"
```

The default experiment needs no other production. Use the same command with
`--owner /physical/private/folder/Scene.blend "$OWNER_SHA256"` only for a separately
verified, local original AFTER RAIN scene and a different destination. This samples
one forewing on frames 177–200 including shutter guards. The private branch has no
public silhouette report. Do not supply untrusted scenes or treat a digest from
an untrusted sender as proof of safety. Keep the entire output private. A process
sharing the workspace must not write to it during a run.

1. Sample all centres, shutter boundaries and a 1/32-frame grid in the covered range.
   All 797 training instants are available for selecting keys. Begin with all centres
   and endpoints. Fit camera anchors using translation, basis and focal errors.
   Recursively split spans at the worst vertex error in projection or world space.
   The fit targets 0.35 px and 50 µm. Remove only single-precision rotation roundoff
   by polar projection during key selection. Always export and score the raw source.
2. Select the coarsest passing uniform control among 1, 2, 4, 8, 16 and 32 subdivisions
   per frame using training data alone, then directly acquire just those source
   keys to measure its cost. Freeze both selections before observing truth at
   796 disjoint jittered instants, one in each training interval. The seed and
   implementation are public. Earlier exploratory midpoint diagnostics informed
   the camera repair. This is a reproducible engineering check, outside the sealed
   unfamiliar-subject benchmark. No bound is inferred for unobserved times.
3. Check every vertex, including those offscreen, at 1920 × 1080. Require at least
   one point in view, maximum displacement ≤1 px, world error ≤65 µm, camera
   translation ≤50 µm, basis entry error ≤0.0005 and focal error ≤0.03 mm.
   Record framing crossings separately. Treat visible as inside the gate, without
   an occlusion, material or clipping guarantee.
4. Write only the process's own numeric, unreferenced ASCII stages. Use metres,
   Z-up, square pixels, a centred 36 × 20.25 mm gate and a shutter from −0.21 to
   +0.21 frames, following [the USD camera unit convention](https://openusd.org/release/api/class_usd_geom_camera.html).
   Reject non-metre scale, rolling or offset exposure, time remapping and
   mismatched clipping at the source or return. Repeat checks at every sampled
   instant, since a scene can animate the shutter. Matching a single duration
   would miss a start-aligned shutter that shifts the exposure by 0.21 frames.
   An unchanged projection can even hide a hundredfold physical scale error.
   Reopen each stage directly. Six in-memory corruption controls must fail for
   rate, stage scale, face order, shutter, aperture or an extra focal key.
   Recheck the original bytes. The text checks are internal assertions on this
   specific writer. They cannot qualify arbitrary input or a plug-in.
5. Import both competing stages into Blender, record native defaults, bind relative
   geometry caches, save, move, reopen, measure and repeat after a +2.5% change to
   every native lens key. Reject stale camera delivery. Undo by reopening the
   preserved base and require exact equality of measured points, poses and lenses.
   `Adaptive` and `Lean` each contain `Motion.usda`, `Transfer.blend` and
   `Closer.blend`. Keep each trio together. `Fixed` holds the 32-step stage.
   Only the ribbon also retains `Adaptive/Returned.npz` with measured samples.
   `Result.json` holds times, gates, raw maxima, timings and artifact identities.
   A failed gate may leave a diagnostic package. Check exit status and all gates.
6. Use the independent report on the returned points. Compare two silhouette
   integrals with the common analytic source, one from the reopened motion and
   one freezing the correct centre pose for each exposure. Weight 336 in-shutter
   probes by training interval duration. The 308,241 edge observations are
   pixel-centres with strictly fractional source coverage. Each exposure is
   normalised independently. No lighting, filtering, occlusion or rendered motion
   blur is inferred. Inspect peaks, including errors outside the reference edge.

## Ribbon measurements

| Variant | Keys | Peak px | World µm | Camera µm | Stage bytes |
|---|---:|---:|---:|---:|---:|
| Only centres, predicted | 24 | 30.480 | 4675.156 | 530.411 | — |
| Initial surface fit, predicted | 171 | 0.329 | 45.793 | 123.754 | — |
| Uniform 8, predicted | 189 | 0.536 | 77.868 | 2.052 | — |
| Uniform 16, direct USD | 377 | 0.134 | 19.374 | 0.517 | 10,973,109 |
| Uniform 32, direct USD | 751 | 0.034 | 4.890 | 0.129 | 21,839,487 |
| Adaptive, direct USD | 193 | 0.329 | 42.830 | 8.214 | 5,625,944 |

The first fit met the projected tolerance and still moved the camera too far.
Keeping extra optical anchors corrected this. The reopened adaptive stage peaked
at 0.328952 px before the lens change, 0.337169 after. The 16-step uniform
control peaked at 0.133923 and 0.137267 px respectively. Each measured
580,284 vertex-time pairs per withheld comparison plus 17,496 at centres.
Both undo checks were exact. On import the camera was inactive and the shutter
was disabled with a span of 0.5. Explicit activation and restoration were required.

| Shutter reconstruction | Edge MAE | Peak | Worst frame | Absolute coverage error, summed px |
|---|---:|---:|---:|---:|
| Accurate centres held | 0.267463 | 1.0 | 13 | 82,444.94 |
| Adaptive, actual reopen | 0.002353 | 0.5 | 18 | 759.52 |

The nonzero half-coverage error matters at thin edges. The diagnostic took
0.70 s outside Blender. Keep a rendered comparison as a separate decision.

### Cost and next production gate

One run on Apple M3 Pro, NumPy 1.26.4 inside Blender. The full pipeline took
9.48 s wall time including startup and controls, with 403,619,840 bytes maximum
resident memory. Peak memory covers the entire invocation. Individual arm times
below are sums of timed phases, in seconds. Shared scoring, search for the
conventional rate (0.406 s), diagnostics, startup, hashing outside timed phases and
package publication are outside the sums. Adaptive includes training, conditioning
and selection, uniform pays only the direct acquisition. No claim of general speed
follows from a single sequential run.

A second run while other local work was active exercised the stricter physical
and timing checks. Both schedules, both resulting stage sizes, peak errors and
edge coverage scores repeated. It used 11.24 s wall and 360,415,232 bytes
maximum resident memory. The separate exposure pass took 1.12 s. Keep timing
and memory measurements distinct from the repeatable numerical comparison.

| Arm | Acquire and fit | Write | Read USD | Import and move | Base, edit, undo | Total |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive | 0.210 | 0.057 | 0.300 | 0.244 | 1.361 | 2.172 |
| Uniform 16 | 0.003 | 0.099 | 0.555 | 0.361 | 1.587 | 2.603 |

The geometry cache, active camera and timing are the tested handoff. Preserve
the source for parametric motion, material, illumination, depth of field,
compositing and sound. The lens change lives in the edited Blender project.
A receiving [Unreal USD host](https://dev.epicgames.com/documentation/en-us/unreal-engine/universal-scene-description-in-unreal-engine)
still needs to reproduce subframe deformation, camera, shutter and time units,
render a moving silhouette, return an independent focal change and undo it.
Check the returned geometry and decoded image against the same owner before
claiming interchange or promoting a plug-in. Until then render with the owner.
