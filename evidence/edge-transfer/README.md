# Keeping the edge of a shifted shot

[#253](https://github.com/AviralGupta2211/Leonardo/issues/253) follows the
[studio transfer](../studio-exchange/README.md). A centred overscan camera can match a
shifted camera's projection almost exactly. Its filtered pixels still fall on a different
grid. This experiment measures the actual cost of putting them back.

**Use the original shifted lens whenever possible.** If a host cannot reproduce that lens
and a centred render already exists, try `--box-opaque` for sharp, resolved opaque shapes
of nearly uniform colour under box filtering. Inspect the worst contour at the delivery
size and during playback. Use the regular bilinear crop for unknown or soft material when
a new render is impractical. Keep the wide input. Fine hatching, hair, translucency,
defocus, motion blur and compound colour boundaries warrant a direct render.

[Protocol fixed before the challenge](PROTOCOL.md) · [freeze receipt](https://github.com/AviralGupta2211/Leonardo/issues/253#issuecomment-8135176399) · [source](../../experiments/edge_transfer) · [full measurements](study.json) · [x86 comparison](secondary.json)

## What worked

Across the four development cutouts and one new, independently drawn shape, the new
method passed every predeclared requirement. This is a small, open comparison.
The collaborator designed the clover, fine grooves and glass after the kernel was frozen.
They did not write the solver. Nothing in the reconstruction sees the answer.

| 24 frames per row | Bilinear error | Line error | Bilinear temporal | Line temporal | Worst line pixel |
|---|---:|---:|---:|---:|---:|
| Quad | .008715 | .000251 | .010517 | .000333 | .347 |
| Rectangles | .016492 | .000846 | .019921 | .001131 | .347 |
| Circle | .010205 | .000021 | .011812 | .000037 | .003 |
| Notch | .024089 | .001455 | .027218 | .001799 | .386 |
| Independent clover | .015089 | .001168 | .026168 | .002000 | .084 |

Errors sum absolute alpha residuals and divide by summed reference coverage. Temporal
scores use the change in residuals between adjacent frames in screen space with the
current reference mass. Peaks are single alpha differences. The largest relative drift
on these five shapes was under 3e-9. Raw values precede all display clipping. The JSON
also records colour over black and white, total alpha removed by clipping, peaks and their
locations, and the sharper controls. At corners a major residual can remain.

**Reality check in Cycles 4.5.18 LTS.** Three partly overlapping, pierced HDR shapes
with resolving marks, a fine needle and arcs narrower than a pixel. Each pose uses a real
shifted 384 × 216 camera twice with distinct seeds and a centred 480 × 270 one with a
third seed. Filmback changes in proportion to width. Marker projection error was at most
0.000031 pixels. All 18 full-float RGBA plates used 1,024 samples, CPU, two threads,
no denoising. The wide camera costs 56.25% extra pixels. The first setup had overlapping
markers and was discarded before scoring.

| Five box-filtered poses | Alpha | Temporal | Black | White | Peak | Alpha excursion |
|---|---:|---:|---:|---:|---:|---:|
| Nearest | .043391 | .076740 | .086972 | .074233 | .637 | 0 |
| Bilinear | .032729 | .056942 | .066476 | .056412 | .552 | 0 |
| Line | .015098 | .026908 | .043050 | .037676 | .552 | 0 |
| Catmull–Rom | .028670 | .047553 | .057928 | .049057 | .481 | .106 |
| Lanczos-3 | .030855 | .048872 | .062059 | .052453 | .424 | .197 |
| Repeat shift | .000476 | .000909 | .000960 | .000810 | .014 | 0 |

Black and white are mean absolute RGB errors per pixel summed over the frame and
divided by reference alpha mass. White uses premultiplied RGB plus one minus alpha.
The two shifted renders estimate sampling disagreement. They are not exact integrals.
At pose 1, pixel (102, 113) from the upper left, both bilinear and line underestimate
alpha by 0.552. Even the improved image remains about 32 times farther from the native
shift in integrated alpha than the repeat. Clipped Lanczos gets .021260 on these poses.
On the single Blackman–Harris pose, clipped Lanczos wins at .008948 against .011519
for line. Its unclipped alpha leaves the valid interval by .054. No temporal score is
possible on this one image. Never substitute a filter on the strength of an average.

**More failures.** The line option ties bilinear on subpixel threads (.4632 error)
and a feathered boundary. It loses to Lanczos on line pairs (.2403 vs .2258),
tapered grooves (.2909 vs .1988) and patterned glass (.0937 vs .0583).
Two-colour overlap has .000882 alpha error but .008440 RGB error on black.
These stress cases stay out of the eligibility rule. A single matte cannot tell a
partly covered opaque pixel from a partly transparent full pixel.

## Why this works

The [line partition](../../experiments/edge_transfer/translate.cc) borrows from volume of fluid methods.
See [Scardovelli and Zaleski](https://www.sciencedirect.com/science/article/pii/S0021999100965677)
on locating an interface from volume and [Pilliod and Puckett](https://www.sciencedirect.com/science/article/abs/pii/S0021999104000920)
on recovering its direction from neighbouring cells. This is an independent implementation
and an application of established mathematics to fractional camera crops.

1. For a mixed source pixel, try six directions from differences of sums of adjacent rows
   and columns plus a gradient estimate. Match the measured centre area exactly.
2. After reflecting axes, a line cuts a unit square at `a*u + b*v <= d`. Its area is the
   CDF of two scaled uniforms. For `0 < a <= b` the lower tail is `d²/(2ab)`, the middle
   is `(d-a/2)/b` and the upper tail is the reflected lower tail. The axis-aligned limit
   is linear. Invert that relation to recover the offset, then take the line with the
   smallest squared disagreement on the eight neighbours.
3. Integrate the line over each of the four destination overlaps. Distribute the associated
   colour and alpha together. Normalizing by their total area preserves each source pixel's
   contribution where the entire footprint fits. Weak gradients fall back to bilinear.
   Fade back over neighbour RMS .02 to .12. This assumes the colour within each covered
   fragment is uniform. The solver does not infer separate layers.
4. The file writer only corrects alpha roundoff up to two float32 epsilons above one,
   rescaling associated RGB with it. Larger deviations fail. No correction was needed
   on the 12 exported controls. Signed filters remain measurement controls.

## Two corrections after independent review

The first study recorded zero drift for repeated renders without measuring it.
An independent synthetic control with 25% loss exposed this. The report now
omits the field for every rendered series, since those use a sampled reference.
The original Python wrapper also let NumPy array subclasses conceal out-of-range
underlying data. It now requires an ordinary array. The solver, thresholds,
challenge and protocol remain exactly as frozen. Both architectures repeated
the study after the correction. All previously measured case scores reproduced.
Use the updated timings below. The [first revision](https://github.com/AviralGupta2211/Leonardo/commit/b28dc41aca8e6303b92285cd51608f9cdc72ac2c)
is retained for audit.

## Cost

Apple M3 Pro, Apple clang 15 with `-O3`, Python 3.11. A concurrent job used the GPU.
Each median in milliseconds includes input checks, allocation and the C++ call,
one warm-up per mode, ten measured repetitions, order rotated once per round.
Input and output buffers are separate. The solver uses fixed local storage per pixel.

| Native ARM, NumPy 1.26.4 | Nearest | Bilinear | Line | Cubic | Lanczos |
|---|---:|---:|---:|---:|---:|
| 172 × 100 notch | .077 | .093 | .153 | .165 | .379 |
| 1920 × 1080 ring | 6.71 | 7.78 | 9.22 | 15.57 | 41.94 |
| 1920 × 1080 solid | 6.67 | 16.84 | 17.12 | 15.88 | 41.98 |

The HD input is 34,144,000 bytes, the output 33,177,600. Peak traced allocations
during the native line call were below 33,181,000 bytes excluding the input.
Python tracing covers the array, not process RSS, native stack or codec memory.
Build and load took 0.75 s. Rendering took 138.21 s. Reading and validating 18 EXRs
took 1.05 s and 12 in-memory file encodes with independent decode checks took 1.56 s.
The x86-64 interpreter with NumPy 2.2.6 agreed on all recorded case metrics at the
reported precision. Versions differ and these are single-machine runs. The numbers
give no evidence for faster rendering or native host parity.

## Reproduce

Use this repository's trusted checkout, Python 3.11 with NumPy, a C++17 compiler,
FFmpeg 9.1, Blender 4.5.18, pytest and OpenCV for the optional second decoder.
The study loads a local library it compiles from the checked-out source.
On a single-user Mac or Linux workstation, keep the paths local and private.

```sh
python -m experiments.edge_transfer.study > analytic.json
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
  -P experiments/edge_transfer/cards.py -- "$work/cards"
seal="$(shasum -a 256 "$work/cards/manifest.json" | cut -d ' ' -f 1)"
python -m experiments.edge_transfer.study --cycles "$work/cards" "$seal" > "$work/run.json"
LEONARDO_EDGE_CARDS="$work/cards" python -m pytest -q tests/test_edge_transfer*.py
```

Store the manifest digest separately at creation. This tool accepts trusted self-created
material only. A matching hash identifies a file and cannot make unknown EXRs safe.
The test using OpenCV requires the explicit local directory. It checks the needle's
analytic profile, seed agreement, marker centres and the physical camera relation.
Measurements may differ across machines and renderer builds.

For a single local plate, the following reproduces the first mixed-subject stress case.
Here `$wide` must be the verified wide file and `$sha` its recorded SHA-256.
Crop coordinates reference pixel corners at the top left. Omit the flag for bilinear.

```sh
python -m experiments.edge_transfer.plate "$wide" "$sha" "$work/new.exr" \
  77.37 13.42 384 216 --box-opaque
```

The input is a single full-window scanline EXR with square pixels, increasing lines,
float32 RGBA, no compression or ZIP16, at most 16,777,216 pixels. Allow three guard
pixels on each side. Provide scene-linear associated RGB between zero and 16 times alpha.
A numeric check cannot prove colour space or association. Output is new uncompressed
float32 RGBA. It preserves samples after crop and documented rounding, drops metadata
and supplies a console receipt. Preserve source colour metadata separately.
Recheck every file before conforming. Never overwrite the source or crop a crop.

## Native application exit test

Neither application was run. Keep the [original camera and colour gates](../studio-exchange/README.md).
In Unreal, calibrate the [off-centre projection](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Engine/FMinimalViewInfo?application_version=5.8)
using two asymmetric offsets of opposite signs. Check both viewport and saved Movie Render
Queue frames for true lens position, sensor, overscan, origin, pixel aspect, time and
filter. A property in the API does not prove the saved render uses it. Never shear a lit
scene to make the projection agree. Try the wide export only if the lens path fails.
Test unlit markers, followed by a lit control.

In After Effects, [verify interpretation](https://helpx.adobe.com/after-effects/desktop/work-with-footage-items/import-and-interpret-footage-items/importing-interpreting-footage-items.html)
of associated alpha and colour space. Reopen the project. Return black and white
composites in 32-bit linear light and compare with independently shifted native frames,
including the worst single pixel, temporal flicker, a four-frame roll and undo.
Reject visible fringes, missing samples, colour shifts or unsupported filters. Keep the
shifted owner and direct render for rollback. When the host or filter changes, rerun.
