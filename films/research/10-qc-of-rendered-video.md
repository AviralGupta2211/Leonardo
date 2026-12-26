# Quality control of code-rendered film by an agent that cannot watch video

Research note 10, 25 December 2026.

**Trust.** Unmarked standards figures were read from the source today. † marks a figure quoted
from memory (the shared web-fetch quota ran out): check it before it gates a delivery. "Ours"
marks an engineering default to calibrate with seeded defects (1.11). FFmpeg option names are
from memory†: confirm with `ffmpeg -h filter=NAME`.

## 1. What to do

### 1.1 Three rules

1. **Numbers gate, pictures explain, judges rank.** A measured check decides pass or fail. A
   picture is evidence for a named defect at a named frame and region. A language-model judge
   lists defects and compares versions; its score never overrides a failed gate.
2. **Never ask a judge about detail it cannot see.** Send frames at native size and defects as
   1:1 crops. Contact sheets show continuity and composition only.
3. **One fix per round.** Worst problem first, predict the number that will move, re-render only
   what changed, compare old and new blind.

### 1.2 Add these to the per-frame record

A **32x18 thumbnail of display luminance** per frame feeds five checks: flicker, flash safety,
cuts, flash frames, black frames. Also record: a 64-bit hash of the 8-bit frame; NaN and Inf
count; noise from the two half-sample images (median and p95 of `sqrt(box7((A - B)^2 / 4))`
over `max(mean, 0.01)`, scene-linear luminance, as in note 02); firefly count; each named
object's **unclipped** projected box, anchor point (eyes or centroid) and screen velocity; camera
position, basis vectors and field of view; p95 image motion of edges outside the tracked subject,
in percent of frame width per frame; the motion-compensated residual (1.5).

### 1.3 Review procedure after every render

Stop at the first failed gate and fix it.

**A still**

1. Numeric gates: exposure, clipping, noise, fireflies, NaN (1.4).
2. View the whole frame at native size, then three 512 px crops at 1:1: the subject, the darkest
   textured area, the sharpest edge. Enlarge flagged pixels 4x, nearest-neighbour.
3. Write the defect list (frame, region, evidence) before any score.

**A shot** (preview, then final)

4. Plot luminance p1/p50/p99, subject area and camera speed against frame number. Apply the
   flicker, judder, smoothness (1.5) and staging (1.6) gates.
5. Make four pictures: a 12-frame contact sheet with frame numbers under the tiles; an overlay
   frame with boxes, thirds and safe areas drawn; a slit-scan (the subject's pixel row from every
   frame, stacked in time: flicker shows as stripes, frozen frames as repeated lines, judder as
   staircases); a difference strip (`|frame n - frame n-1|` x8: shimmer is speckle where nothing
   moves).
6. Render the busiest frame at twice the resolution, box-downsample, compare (aliasing, 1.4).

**A film**

7. Detected cuts against the shot table; shot-length statistics (1.7).
8. Each cut: axis side, 30-degree rule, size change, eye-trace (1.6), with a cut-pair picture
   (last frame out, first frame in, anchors marked).
9. Flash-safety scan of the graded film (1.5).
10. Sound gates (1.8). Give the judge a spectrogram and a loudness plot with cut marks.
11. The encoded file: tags, black, freeze and interlace detection, encode quality against
    lossless frames, stream start times (1.4, 1.9).
12. Three blind judges: retell, defects, rubric (1.11, 1.12).
13. If an earlier version exists, a paired comparison in both orders.
14. Choose one fix (1.12), log it with its prediction, loop.

### 1.4 Picture gates

Display-encoded values, 0 to 1; cv = one 8-bit code value; `D[n]` = mean absolute difference of
thumbnails n and n-1. Exposure, noise, firefly and `D` thresholds are ours.

| Check | Measure | Pass, and the usual fix |
|---|---|---|
| Exposure | p50 luminance; p99 - p1 | p50 0.30-0.55 (planned low-key 0.08-0.30); spread ≥ 0.45. Change light or exposure, not the grade |
| Separation | mean luminance in the subject box against a ring around it | differ by ≥ 0.10 |
| Clipping | pixels with a channel ≥ 254; pixels ≤ 1 | white < 0.5%, black < 2%, and < 2% inside the subject |
| Noise before denoise | relative standard error from half images | median ≤ 0.05, p95 ≤ 0.20 |
| Fireflies | pixel above its 8 neighbours' maximum by 0.25, in one frame only | 0 in final. Clamp indirect radiance and use note 02's firefly rule before filtering |
| Banding | CAMBI on the encoded file; else a 1:1 crop of the smoothest dark gradient, contrast x4 | CAMBI < 2; > 5 fails†. 16-bit pipe and 10-bit encode (note 03) |
| Aliasing, moire | difference from the 2x supersampled render | no region wider than 16 px differing by > 0.05. Wider pixel filter; band-limit procedural detail to a 2 px wavelength |
| Global flicker | `F = abs(Y[n] - (Y[n-1] + Y[n+1]) / 2) / max(Y[n], 0.02)`, Y = thumbnail mean | < 0.01; > 0.03 fails |
| Black frame | p99 luminance < 0.03 outside planned black | none |
| Frozen frame | equal hash on consecutive frames | none unless planned; grain makes real frames unique |
| Flash frame | `D[n]` and `D[n+1]` ≥ 0.06 while frames n-1 and n+1 differ by ≤ 0.02 | none |
| Cuts | `D[n]` ≥ 0.08 and ≥ 4x the median of the last 8 | detected = planned. Unplanned: a pop. Planned but undetected: jump-cut suspect |
| Scan, cadence | `ffprobe`, `idet` | progressive; `r_frame_rate` = `avg_frame_rate`; planned frame count |
| Colour tags | `ffprobe` | range `tv`, primaries and matrix `bt709`; transfer `iec61966-2-1` on the web master, `bt709` on uploads (note 03); test-card round trip within 2 cv |
| Legal levels | `signalstats` YMIN, YMAX, BRNG | luma 16-235. EBU R103†: luma -1 to 103%, RGB -5 to 105% (8-bit 5-246), at most 1% of pixels outside |
| Safe areas | text and logo boxes | all type in the central 90%, main titles and captions in 80%, action in 93% (note 13; SMPTE ST 2046-1†) |
| Text | cap height; contrast; hold | ≥ 2.5% of frame height (ours); 4.5:1†; 1.0 s + 0.35 s per word, at least 1.5 s (note 13) |

The matrix trap, measured in note 03: `-pix_fmt yuv420p` alone, even with all four colour tags,
gives BT.601 colour labelled BT.709. Encode with note 03's lines
(`scale=...:out_color_matrix=bt709`); here, decode a test card back to RGB and compare.

```bash
# black, frozen, cuts (duration defaults are 2 s)
ffmpeg -hide_banner -i out.mp4 -an -vf \
  "blackdetect=d=0.04:pic_th=0.98:pix_th=0.06,freezedetect=n=-60dB:d=0.08,scdet=t=10" -f null -
ffprobe -v error -f lavfi "movie=out.mp4,signalstats=stat=brng" \
  -show_entries frame_tags=lavfi.signalstats.YMIN,lavfi.signalstats.YMAX,lavfi.signalstats.BRNG -of csv
ffmpeg -hide_banner -i out.mp4 -an -vf idet -f null -
```

### 1.5 Flash safety, flicker, judder and camera smoothness

**Flash limits** (ITU-R BT.1702-3, November 2023; the Harding test implements them):

| Quantity | Limit |
|---|---|
| Harmful transition, darker state under 160 cd/m2 | change ≥ 20 cd/m2 (SDR and HDR) |
| Darker state ≥ 160 cd/m2 (HDR only) | Michelson contrast > 1/17 |
| Red | any transition to or from saturated red, whatever the luminance |
| A sequence fails when | more than three flashes (six changes) in any second **and** concurrent flash area > 25% of the screen |
| Always fine | one to three isolated flashes; leading edges ≥ 334 ms apart at 60 Hz (360 ms at 50 Hz) |
| Still risky | compliant flashing lasting over 5 s |
| Patterns (informative) | more than five light-dark stripe pairs over 40% of the screen if still, 25% if they flash, reverse or oscillate; smooth one-way drift is exempt |

SDR reference white is 200 cd/m2, so on a display-linear 0 to 1 scale the step is 0.10 and the
dark limit 0.80. For red use the WCAG working definition†: a state with linear
`R / (R + G + B)` ≥ 0.8 and a chromaticity change > 0.2 in CIE 1976 u'v'. House rule (ours):
warn at five transitions a second over 10% of the screen (`limit = 5`, area > 0.10).

```cpp
#include <algorithm>
#include <vector>

// Flash-risk scan after ITU-R BT.1702-3 Annex 1, SDR. Our code; it screens, it does not certify.
// lum[f][c]: display-linear relative luminance (0..1) of cell c in frame f, from a
// box-downsample of the graded frame to about 32x18.
struct FlashRisk { int frame = -1; double area = 0; int transitions = 0; };

inline FlashRisk flash_scan(const std::vector<std::vector<float>>& lum, double fps, int limit = 7) {
    const float step = 0.10f;                 // 20 cd/m2 of a 200 cd/m2 peak
    const float dark = 0.80f;                 // darker state below 160 cd/m2
    const int F = int(lum.size()), C = F ? int(lum[0].size()) : 0, win = int(fps + 0.5);
    std::vector<int> dir(C, 0);               // direction of the last counted transition
    std::vector<float> lo(C), hi(C);          // extremes since that transition
    std::vector<std::vector<int>> at(C);      // frames where a transition completed
    FlashRisk worst;
    for (int f = 0; f < F; ++f) {
        int flashing = 0, most = 0;
        for (int c = 0; c < C; ++c) {
            const float v = lum[f][c];
            if (f == 0) { lo[c] = hi[c] = v; continue; }
            lo[c] = std::min(lo[c], v);
            hi[c] = std::max(hi[c], v);
            const bool up = dir[c] <= 0 && v - lo[c] >= step && lo[c] < dark;
            const bool dn = !up && dir[c] >= 0 && hi[c] - v >= step && v < dark;
            if (up || dn) { dir[c] = up ? 1 : -1; lo[c] = hi[c] = v; at[c].push_back(f); }
            int n = 0;
            for (auto it = at[c].rbegin(); it != at[c].rend() && *it > f - win; ++it) ++n;
            most = std::max(most, n);
            if (n >= limit) ++flashing;       // 7 changes: a fourth flash has begun
        }
        const double area = C ? double(flashing) / C : 0.0;
        worst.transitions = std::max(worst.transitions, most);
        if (area > worst.area) { worst.area = area; worst.frame = f; }
    }
    return worst;                             // fail when worst.area > 0.25
}
```

**Local flicker and shimmer.** Warp frame n-1 onto frame n with the renderer's own motion
vectors; keep pixels whose object id matches and whose depth agrees within 2%; take the mean
absolute residual with grain off. Pass < 1.5 cv, fail > 3 cv (ours). Calibrate on a still camera
and scene, where the residual is noise alone.

**Judder at 24 fps, 180-degree shutter.** `u` = image motion of background edges, percent of
frame width per frame.

| u | What the viewer sees |
|---|---|
| ≤ 0.6 | smooth: an object takes ≥ 7 s to cross the frame (cinematographers' rule†) |
| 0.6 to 8 | judder zone: allowed only while the camera tracks a subject that stays sharp |
| > 8 | a whip pan (a frame width in under 0.5 s, note 13): reads as blur |

Blur length is `u * shutter / 360`; under 90 degrees motion strobes. Higher frame rates, dimmer
images and lower contrast reduce judder.

**Camera path.** With positions `p[i]` and `dt = 1 / fps`: velocity `(p[i+1] - p[i]) / dt`
(m/s), acceleration `(p[i+1] - 2 p[i] + p[i-1]) / dt^2` (m/s2), jerk
`(p[i+2] - 2 p[i+1] + 2 p[i-1] - p[i-2]) / (2 dt^3)` (m/s3). Treat pan and tilt angles the same
way.

- Rest-to-rest moves use the quintic `s = 10 t^3 - 15 t^4 + 6 t^5`: zero velocity and
  acceleration at both ends, peak speed `1.875 L / T`, peak acceleration `5.77 L / T^2`. It is
  the minimum-jerk profile; its dimensionless jerk `T^5 / L^2 * integral(jerk^2 dt)` is 720, the
  floor. Compare eases with that number but do not gate on it: sampled per frame it grows without
  bound for any ease with an acceleration step (cubic smoothstep, cosine).
- Gate (ours): the largest frame-to-frame change of the velocity **vector** is ≤ 13% of the
  move's peak speed, with one speed peak per planned move. A quintic of 24 frames or more
  passes; a linear start or stop scores 100%. Differencing speeds instead of vectors lets a
  reversal at constant speed through.
- A move that runs through both cuts needs no ease.

### 1.6 Composition and staging from boxes and cameras

Every shot declares its subject. `s` = unclipped projected subject height / frame height, which
is the subject's height over note 13's visible height V. Centres are 1.75 m / V; bins are ours.

| Shot type (bottom frame line) | s: centre (bin) |
|---|---|
| Extreme long (figure small in a place) | 0.15 (< 0.25) |
| Long (whole figure with space) | 0.5 (0.25-0.75) |
| Full (feet) | 0.83 (0.75-1.1) |
| Medium long (mid-thigh) | 1.35 (1.1-1.6) |
| Medium (waist) | 1.9 (1.6-2.5) |
| Medium close-up (chest) | 3.2 (2.5-3.8) |
| Close-up (shoulders) | 4.6 (3.8-6) |
| Big close-up (brow to chin) | 7.6 (6-11) |
| Extreme close-up (eye, hand) | 15+ (> 11) |

| Measure | Formula and default (ours unless noted) |
|---|---|
| Headroom | gap above the head / frame height: medium 6-12%, medium close-up 4-8%, close-up 0-5%; eyes 28-40% from the top |
| Lead room | anchor 0.30-0.42 of the width from the trailing edge; movers get 55-65% of the frame ahead (note 13) |
| Thirds | anchor to nearest thirds point / frame diagonal < 0.08, or centred within 3% of the width; in between reads as careless |
| Edge contact | gap between subject box and frame edge must not lie between -3% and +1.5% of frame size: clear the edge or crop decisively |
| Horizon | `roll = asin(right.y)`: level under 0.3 degrees; a deliberate tilt is 8-20, and 1-4 reads as an error (note 13); horizon line at 1/3 or 2/3 |
| Readable size | anything the story needs is ≥ 5% of frame height |
| Screen direction | sign of `(B.z - A.z) * (C.x - A.x) - (B.x - A.x) * (C.z - A.z)` for subjects A, B and camera C (+Y up) stays the same across a cut; so does the sign of a mover's screen velocity, unless a head-on shot (travel within 20 degrees of the lens axis) sits between |
| 30-degree rule | angle between the two camera-to-subject directions ≥ 30 degrees, or `s` changes by ≥ 1.5x. Under 30 degrees with an `s` ratio of 0.67-1.5 is a jump cut; under 5 degrees with ≥ 2x is a clean axial cut |
| Eye-trace | anchor before the cut to anchor after / frame width: < 0.15 when either shot is under 2 s (note 13); < 0.30 otherwise; > 0.40 needs ≥ 8 frames before the new action starts |

Rules are gates with planned exceptions: a shot that breaks one says so in the shot table.

### 1.7 Editing

| Material | Average shot length |
|---|---|
| Hollywood, 1930s and 1940s | about 10 s |
| Hollywood after 2000 | under 4 s |
| Trailers, music videos, adverts | 1.5 to 3 s† |
| Our short films (note 13) | 2 to 4 s |

- Report the median: shot lengths are right-skewed.
- Shortest shot 12 frames unless a planned flash cut; under 3 frames is a fault.
- Pacing curve: moving median over five shots. It should fall into the climax (≤ 0.7 of the film
  median) and rise after. Avoid a metronome: standard deviation 50 to 80% of the mean (note 13).
- Cut on action: at the cut the subject's screen speed is ≥ 30% of its peak in both shots, in the
  same screen direction (ours).
- Cut to sound: picture cut within one frame of the beat or hit.

### 1.8 Audio

| Check | Default and notes |
|---|---|
| Integrated loudness | -14 LUFS within 1 LU for online video; -16 for quiet, dynamic films (note 06). Broadcast: EBU R128 -23.0 LUFS (0.2 LU measuring tolerance, 1.0 LU live); ATSC A/85 -24 LKFS†; Netflix -27 LKFS dialogue-gated, within 2 LU† |
| True peak | ≤ -1.0 dBTP on the master with an 8x meter (note 06); re-measure the decoded AAC. EBU limit -1 dBTP; Netflix and ATSC -2 dBTP† |
| Loudness range | 5 to 12 LU (note 06). EBU: not meaningful under one minute |
| Silence | no digital silence over 0.5 s inside the film. Netflix: 4 s of black and silence mid-programme blocks delivery; its files carry 1 s at head and tail |
| Clicks | every cue starts and ends under 0.001 or with a fade ≥ 2 ms. In the mix, flag `abs(x[n] - x[n-1])` > 0.1 and > 10x its RMS over the surrounding 20 ms (ours) |
| Clipping, DC | no sample ≥ 0.999; mean < 0.001 |
| Sync | sound onset 0 to 1 frame after its picture event, never before. Netflix flags effects at 2 frames, dialogue at 1; viewers detect sound 45 ms early or 125 ms late† |
| Streams | audio and video `start_time` within half a frame, durations within one frame (AAC priming is the usual culprit) |
| Spectrum (ours) | nothing under 30 Hz; the 60-250 Hz, 250-2k and 2k-8k Hz bands within 20 dB of each other; key sounds keep energy above 200 Hz for phone speakers; left-right correlation not persistently negative |

```bash
ffmpeg -hide_banner -nostats -i out.mp4 -af ebur128=peak=true -f null -      # I, LRA, true peak
ffmpeg -hide_banner -i out.mp4 -af "silencedetect=noise=-60dB:d=0.5,astats" -f null -
ffmpeg -i out.mp4 -lavfi "showspectrumpic=s=1600x800:legend=1" spectrum.png  # for the judge
```

### 1.9 Difference and quality metrics

| Question | Use | Pass (ours) |
|---|---|---|
| Did the encoder damage the frames? | VMAF against a lossless encode of the same frames; else SSIM and PSNR | VMAF mean ≥ 95, worst 1% of frames ≥ 88; PSNR-Y ≥ 42 dB |
| Is the renderer unchanged? | frame hash | identical |
| Did a sampling change shift the image? | tile z-test (1.10), then FLIP | mean FLIP < 0.02 |
| Is this denoiser better? | relMSE and SMAPE, scene-linear, against a reference with 64x the samples; FLIP after the look; warp residual | lower on all, over five varied frames |
| Is it converging? | relMSE against sample count | log-log slope -1; a plateau means bias |

- `relMSE = mean((x - r)^2 / (r^2 + 0.01))`, `SMAPE = mean(abs(x - r) / (abs(x) + abs(r) + 0.01))`.
  Drop the top 0.1% of pixels so reference fireflies do not decide.
- Split a denoiser's error: denoise each half-sample image alone. Half their mean squared
  difference is the noise left in one of them; the rest of its error against the reference is
  blur and bias.
- FLIP (version 1.7, one C++ header, BSD-3-Clause) models flipping between two images and
  returns an error map from 0 to 1; HDR-FLIP takes scene-linear input. ColorVideoVDP (2024) adds
  time but needs Python.
- VMAF was trained on compressed natural video: never judge noise, denoisers or style with it.
- No-reference metrics (BRISQUE, NIQE, MUSIQ, CLIP-IQA, Q-Align, DOVER) are trained on
  photographs and user video and are not in `ffmpeg`. Do not gate on them.

```bash
# distorted first, reference second; needs an ffmpeg built with libvmaf
ffmpeg -i out.mp4 -i lossless.mkv -lavfi "[0:v][1:v]libvmaf=log_fmt=json:log_path=vmaf.json:n_threads=4:feature=name=psnr|name=cambi" -f null -
ffmpeg -i out.mp4 -i lossless.mkv -lavfi "[0:v][1:v]ssim=stats_file=ssim.log" -f null -   # or psnr
```

### 1.10 Golden-image regression tests

| Tier | When | Tolerance |
|---|---|---|
| Exact | same compiler, flags and architecture | equal 64-bit hash of the float buffer |
| Close | another compiler or architecture, deterministic stages (2D, post, tone curve) | 1 cv display, or 0.002 relative in linear, on 99.9% of pixels (ours). Blender fails a pixel at 0.016 and a test at 1% of pixels† |
| Statistical | path-traced images after any change that reorders samples | per 8x8 tile, `z = (meanA - meanB) / sqrt(seA^2 + seB^2)`, errors from half images; pass when < 1% of tiles exceed 3 and mean z is within `4 / sqrt(tiles)` |

Why platforms differ, and the fix:

- Fused multiply-add: GCC contracts `a * b + c` by default in C++; ARM always has the
  instruction, x86-64 only with `-march=native`. Build tests with `-ffp-contract=off`, without
  `-ffast-math` and without `-march=native`.
- `sin`, `exp`, `pow` differ in the last bit between C libraries. Only `sqrt`, `fma` and the four
  basic operations are exact.
- `<random>` distributions and `std::shuffle` are implementation-defined; only the engines are
  portable. Keep the kit's hash-based generator.
- `f(rng(), rng())` has unspecified argument order. Draw into named variables first.
- Converting NaN or out-of-range floats to integers is undefined and differs between x86 and ARM.
  Clamp first.
- `std::sort` is unstable: give comparators a tie-break.

Keep it fast: images of 160x90 or less, ≤ 16 samples, one feature per scene, each module under
ten seconds. Prefer analytic answers: a white furnace returns 1.0; a white diffuse plane under a
sun of irradiance 3 returns `3 / pi = 0.955`. Compare hashes first; on a mismatch write a test,
golden and 8x-difference triptych. Update goldens only with an explicit `--bless` flag.

### 1.11 Using vision-language judges

What a judge sees (Claude models, vendor documentation): images are resized to fit a 2,576 px
long edge and 4,784 visual tokens on models from version 4.7 on, 1,568 px and 1,568 tokens on
others, at `ceil(w / 28) * ceil(h / 28)` tokens. A 1920x1080 frame costs 2,691 tokens and arrives
intact on the high tier; on the other it becomes 1456x819. A 4x3 sheet of 1080p frames shrinks
each frame threefold: a firefly or a 4 px banding step no longer exists.

1. **Blind.** A fresh judge with no author notes, script or earlier reviews; ideally a different
   model from the author.
2. **Retell first.** Ask what happens and what the viewer should feel. Mismatches with the plan
   are staging faults.
3. **Defects before scores.** Each defect names frame, region and evidence. A defect without a
   crop or number is a hypothesis to test.
4. **Crops and zooms** for anything smaller than about 1% of the frame.
5. **Do not ask it to count, measure or judge left and right.** Compute those and draw them on
   the overlay frame.
6. **Pairs for decisions.** Show old and new in both orders to three judges: six votes. Accept
   "better" at five; otherwise report no reliable difference.
7. **Absolute scores:** three independent judges, median per dimension. A spread of two points
   marks the dimension unreliable: gather evidence instead of averaging.
8. **Calibrate with seeded defects.** Keep clips with a planted firefly, banding, flash frame,
   jump cut and two-frame sync slip. A class a judge misses stays with the numeric gates.

### 1.12 Rubric and choosing the next fix

Score 1 to 5; 2 and 4 lie between the anchors. A failed gate caps *clean* at 1.

| Dimension | 1 | 3 | 5 |
|---|---|---|---|
| Clean | a gate fails, or noise, banding or flicker shows at normal size | clean at normal size; faults only in 1:1 crops of one or two shots | clean in crops and difference strips; gates pass with twofold margin |
| Light and colour | subject wrongly exposed or clipped; flat, directionless light; shots mismatch | subject well exposed; some flat shots or drifting palette | clear key direction; subject separated by tone or colour in every shot; detail at both ends |
| Composition | subject tiny, cut off or lost; no target for the eye | subject clear, framing conventional, some dead space or edge contact | one clear subject at an intended size, depth layers, balanced lead room |
| Camera | jerky starts, judder, unmotivated moves | smooth but generic or floaty | every move has a reason; eases, speeds and moving cuts hold |
| Motion and physics | pops, interpenetration, weightless or linear motion | plausible but stiff, even timing | weight, anticipation and follow-through read; simulations stable |
| Editing | jump cuts, accidental line crossings, shots too short to read or dragging | continuity holds, rhythm even | cuts land on action or sound; pace follows the story; eye-trace holds |
| Sound | gaps, clicks, clipping, sync or loudness off | clean and in sync but thin or generic | every visible event sounds; balanced mix on target |
| Clarity and effect | a blind viewer cannot say what happened | retells events but not the point | retells story and intent unprompted, names a memorable image |

1. Failed gates first: flash safety, then broken delivery (black, frozen or flash frames, sync,
   clipping, loudness), then visible artefacts.
2. Otherwise the lowest median dimension; break ties upstream first (clarity, composition, light,
   editing, camera, motion, sound, clean), since polish on a shot that will be restaged is wasted.
3. Rank that dimension's defects by `severity (1-3) x share of running time x judges agreeing /
   re-render cost` and take the top one.
4. Write a prediction a number can refute: "p95 noise in shot 3 falls from 0.31 to under 0.20".
5. Change one thing; re-render affected shots; rerun all gates, the judges on those shots and a
   pair comparison.
6. Keep the change only if the prediction held and no dimension fell by a point.
7. Stop when all gates pass, no median is under 4, and two rounds running fail to win five of six
   votes.

## 2. Why

**Flash limits.** Section 1.5 follows the text of
[ITU-R BT.1702-3](https://www.itu.int/dms_pubrec/itu-r/rec/bt/R-REC-BT.1702-3-202311-I!!PDF-E.pdf),
whose Annex 3 says saturated red still lacks an explicit definition, hence the
[WCAG 2.3.1](https://www.w3.org/WAI/WCAG22/Understanding/three-flashes-or-below-threshold.html)
one. Ofcom's [guidance](https://www.ofcom.org.uk/__data/assets/pdf_file/0021/16248/gn_flash.pdf)
carries the same limits† and UK broadcasters require a Harding pass†.
[Netflix](https://backlothelp.netflix.com/hc/en-us/articles/360057622133-Photosensitive-Epilepsy-Guidelines-What-Can-I-Do-If-My-Content-Fails)
tests only its branded animation, only in Rec.709 SDR, with listed analysers; its fixes keep
changes under 20 nits, under three a second, or small in area.

**What services reject.** The [Netflix QC glossary](https://backlothelp.netflix.com/hc/en-us/articles/360050414074-Netflix-Branded-Content-QC-Error-Code-Glossary)
lists the faults of 1.4 as error codes: aliasing and moire, banding (cure: re-render at 10 bits
or more), black, dropped and freeze frames, luminance flicker, clipped whites, crushed blacks,
clicks, pops, dropouts, sync at one or two frames.
[EBU R128 version 5](https://tech-qual.ebu.ch/files/live/sites/tech/files/shared/r/r128v5_0.pdf)
(November 2023) sets -23.0 LUFS and -1 dBTP. [YouTube](https://support.google.com/youtube/answer/1722171)
asks for progressive H.264, 4:2:0, BT.709, closed GOPs of half the frame rate, two B-frames and
48 kHz AAC†.

**Judges.** [MLLM-as-a-Judge](https://arxiv.org/abs/2402.04788) found multimodal judges close to
people in pair comparison but not in scoring or batch ranking†.
[Seeing isn't believing](https://arxiv.org/abs/2604.21523) (2026) planted over 4,000 errors of 40
types: four evaluator models missed more than half in some categories, worst on fine-grained
compositional and spatial errors; pairwise judging was more reliable but still failed. A
[December 2025 study](https://arxiv.org/abs/2512.09573) found such models poor at naming blur,
noise and compression (14.92% accuracy before the vision encoder was retrained) and
inconsistent between runs. [Vision language models are blind](https://arxiv.org/abs/2407.06581)
reports about 58% average accuracy on trivial counting and overlap tasks†.
[VLM judges can rank but cannot score](https://arxiv.org/abs/2604.25235) (2026) points the same
way; I saw only its title today. From text judging: evidence before the score and swapped pair order improve agreement
([Wang et al.](https://arxiv.org/abs/2305.17926)†), and models favour their own output
([Panickssery et al.](https://arxiv.org/abs/2404.13076)†).

**Editing and attention.** Shot lengths are from
[Cutting et al. 2011](https://pmc.ncbi.nlm.nih.gov/articles/PMC3485803) (160 films, 1935 to
2010; extremes 2.2 s and 26.2 s), who also found shorter shots carrying more motion. Murch's
weights are in note 13.
[Smith and Henderson](https://doi.org/10.16910/jemr.2.2.6) showed viewers miss many cuts made on
action†. A saccade costs about 0.25 s†, the basis of the eye-trace limits.

**Motion.** The seven-second rule is in [RED's panning guide](https://red.com/red-101/camera-panning-speed)†.
[Daly et al.](https://journal.smpte.org/periodicals/SMPTE%20Motion%20Imaging%20Journal/124/7/21/)
and [Chapiro et al.](https://achapiro.github.io/Cha19a/cha19a.pdf) show judder rising with speed,
luminance and contrast†. Flicker sensitivity peaks near 10 to 15 Hz at about 1% modulation†, and
24 fps alternation is 12 Hz: hence the 1% gate. The 720 floor is derived here from the quintic,
using the measure of [Hogan and Sternad](https://pmc.ncbi.nlm.nih.gov/articles/PMC3470860).

**Determinism and colour.** See the GCC thread on its
[contraction default](https://gcc.gnu.org/pipermail/gcc/2023-September/242487.html) and the
[FFmpeg colourspace notes](https://trac.ffmpeg.org/wiki/colorspace).

## 3. Reference implementations and reading

- [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html): every filter used above. LGPL or GPL
  by build. Its `photosensitivity` filter softens flashes; it is not a compliance test.
- [libvmaf](https://github.com/Netflix/vmaf) with CAMBI. BSD-2-Clause-Patent†.
- [FLIP](https://github.com/NVlabs/flip), `FLIP.h`. BSD-3-Clause.
- [ColorVideoVDP](https://arxiv.org/abs/2401.11485). Check the licence.
- [IRIS](https://github.com/electronicarts/IRIS), an open flash and pattern analyser in C++.
  BSD-3-Clause†. Read it before extending `flash_scan`.
- [OpenImageIO idiff](https://openimageio.readthedocs.io/en/main/idiff.html): fail threshold,
  fail percentage and hard-fail options. Apache-2.0†.
- [Blender's render test harness](https://projects.blender.org/archive/blender-archive/raw/branch/main/tests/python/modules/render_report.py):
  reference images, report, update switch. Apache-2.0.
- libebur128 (MIT†), to check our loudness meter.
- Standards: [SMPTE ST 2046-1](https://pub.smpte.org/doc/st2046-1/), [EBU R95](https://tech.ebu.ch/docs/r/r095.pdf)
  (safe areas), [EBU R103](https://tech-qual.ebu.ch/publications/r103) (levels),
  [ITU-R BT.1359](https://www.itu.int/dms_pubrec/itu-r/rec/bt/R-REC-BT.1359-1-199811-I!!PDF-E.pdf) (sync).

## 4. Open questions and traps

- Every "ours" threshold is a first guess. Calibrate on seeded defects and on films that look
  right.
- `flash_scan` ignores red, patterns and HDR, and coarse cells can miss scattered flashes.
- A one-frame offset between files collapses VMAF, SSIM and PSNR. Check frame counts first.
- -14 LUFS is a level platforms normalise towards, not a delivery specification. Broadcasters
  and streaming services want -23, -24 or -27.
- One model family writing and judging shares blind spots; seeded defects are the only real
  check on a judge.
- Composition rules catch accidents, not taste; evidence that the rule of thirds predicts
  preference is weak†.
- No solid published norms exist for shot lengths in short online films or for judder on phone
  screens.
- Note 03 found that per-frame dither of one code does not survive x264 at CRF 18: judge banding
  on the encoded file, never on the frames.
- Note 06 quotes an EBU tolerance of 0.5 LU, which is the 2014 edition†; version 5 gives 0.2 LU
  for measurement and 1.0 LU for live programmes.
- Not checked today: current delivery documents of the BBC, Amazon, Apple and Disney, and
  whether ITU-R BT.1702 or EBU R128 were revised after November 2023.
