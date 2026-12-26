# Denoising path-traced animation on a CPU

Research note 02, written 25 December 2026, for the denoiser in `post.h` and the final-mode frame loop.

**How far to trust each claim.** The web-fetch budget shared by all agents ran out early in this
session, so only three source pages were read today. Every claim carries one of these tags:

- **[checked]** read on the source page today: the SVGF preprint, and the Open Image Denoise
  changelog and release list (stored copies dated October and November 2026).
- **[recalled]** from the primary source as I know it, not re-read today. Re-check before relying
  on an exact constant.
- **[derived]** our own design or arithmetic. It needs the measurements in section 1.11.

## 1. What to do

### 1.1 Decisions

| Question | Default | Range | Why in one line |
|---|---|---|---|
| Spatial denoiser | Cross-filtered, feature-guided non-local means on demodulated colour, 3 scales | search radius 3 to 7 | Patch statistics keep shadows, reflections and glass that first-hit features cannot describe |
| Variance | `(A-B)^2/4` per channel, 7x7 box smoothed | box radius 2 to 5 | The only noise measurement we have; raw it is useless (141 % error) |
| Demodulation | Divide by `max(albedo, 0.02)`, multiply back at the very end | floor 0.01 to 0.1 | Texture leaves the signal, so the filter can average across it |
| Fireflies | 5x5 percentile rule before filtering, plus `clamp_indirect` in the renderer | see 1.5 | A filter spreads a firefly into a blob |
| Temporal | 5-frame motion-compensated robust average of the denoised frames | 3 to 7 frames | Cuts low-frequency flicker about 2.2x for 0.25 s |
| Neural option | Open Image Denoise 2.5.1 run as an external program, then our temporal filter | | Better at low sample counts, still per-frame |
| Samples | 64 per pixel in final; 32 for sunlit exteriors; 128 to 256 for bounce-lit interiors | never under 16 | Denoiser gain shrinks as samples rise; flicker sets the floor |
| Grain | After grading, 1.5 % RMS at mid grey | 0.8 to 3 % | Hides fine residue only, never blotches |
| Measurement | relMSE, SMAPE, FLIP, and flicker across seeds | | Flicker is variance across seeds; blur is bias |

### 1.2 Order of operations

```text
render            colour C, halves A and B, albedo, normal, depth, id, motion
1 sanitise        non-finite -> 0, negative -> 0, in A and B; C = (A+B)/2
2 demodulate      A, B /= max(albedo, 0.02)
3 firefly clamp   5x5 percentile rule on luminance
4 variance        V = box7((A-B)^2 / 2)
5 spatial filter  cross-filtered feature-guided NL-means, 3 scales
  cache           irradiance I, residual variance Rv, albedo, normal, depth, id, motion
6 temporal merge  frames t-2 .. t+2 of the same shot
7 remodulate      colour = I * max(albedo, 0.02)
look              bloom -> tone curve -> grain -> dither -> encode
```

Denoise scene-linear data before any bloom, tone curve or resampling. Steps 1 to 5 need one frame;
step 6 needs the cached neighbours, so final mode becomes two passes over a shot.

### 1.3 Variance from two half buffers

`A` and `B` are means of independent halves of the samples and `C = (A+B)/2`. Per channel:

```text
Var[A] = Var[B] ~ (A-B)^2 / 2        variance of one half
Var[C]          ~ (A-B)^2 / 4        variance of the full mean
```

One pixel gives one degree of freedom, so the raw estimate has a relative error of sqrt(2) = 141 %.
Pool it: a 7x7 box gives 49 degrees of freedom and about sqrt(2/49) = 20 % error **[derived]**.
Compute it after demodulation and after the firefly clamp.

```cpp
// Variance of ONE half buffer from a pixel's two halves. Var of the full mean is half of this.
// One degree of freedom: always box-filter (radius 3) before use.
inline float half_var(float a, float b) { float d = a - b; return 0.5f * d * d; }
```

Use it five ways:

1. Normalise colour distances in the filter (1.6), so "different" means different beyond noise.
2. Tell fireflies from real highlights (1.5): a highlight is bright in both halves.
3. Estimate what the denoiser left behind: `Rv = ((FA-FB)/2)^2`, from the two cross-filtered halves.
4. Weight and gate the temporal merge (1.7) with `Rv`.
5. Decide sample counts (1.9) and drive adaptive sampling from `Rv`, not from raw noise.

### 1.4 Albedo demodulation and misleading features

Demodulate: `I = C / max(albedo, 0.02)` per channel, filter `I`, multiply back with the same
divisor. For a diffuse surface `C = albedo x irradiance`, so `I` is smooth even where the texture
is busy. Do not also use albedo as an edge-stopping weight: that would undo the benefit.

Where the first hit misleads, fix the feature at the source. What the renderer should write:

| First hit | Albedo | Normal and depth |
|---|---|---|
| Diffuse, plastic, rough metal | Base colour | First hit |
| Mirror, clear glass, still water | Follow the specular chain (up to 8 bounces) to the first rough hit: its base colour times the tint collected on the way; 1 if nothing is hit | Normal of that hit; depth = total path length |
| Emitters, sky | Emitted colour (the kit already writes sky colour) | Sky: normal 0, depth INF |
| Fog, smoke in front of a surface | Blend toward 1 by the fraction scattered in the volume | First surface |

Rules that apply to every feature:

- Average features over the same samples and pixel filter as colour. A pixel-centre feature under
  an antialiased, defocused or motion-blurred colour leaves noisy outlines.
- If the renderer cannot follow specular chains, give glass and mirror objects a smaller colour
  sensitivity (`K_C x 0.75`) through a per-id table. Their features are smooth, so only the colour
  term protects reflected detail.
- A textured dark albedo under a strong highlight is the known failure: the highlight is divided
  by the texture. The floor of 0.02 and the patch test limit the damage; raising the floor to 0.1
  trades it for more residual texture in the signal.

### 1.5 Firefly removal before filtering

First line of defence is in the renderer: keep `clamp_indirect` (12 today) and prefer fixing the
light path. Then, on demodulated luminance `L = 0.2126 R + 0.7152 G + 0.0722 B`:

```text
ref(p)   = 2 * (75th percentile of L(C) over the 5x5 window around p)
sigma(p) = |L(A(p)) - L(B(p))| / 2
firefly  = L(C(p)) > ref(p)  AND  L(C(p)) - 3*sigma(p) < ref(p)
fix      : scale A(p) and B(p) by ref(p) / L(C(p))
```

The second test spares real highlights: they are bright in both halves, so `sigma` is small. The
scaled pixel keeps a large `(A-B)^2`, so the filter treats it as unreliable and replaces it from
its neighbours. Log the flagged fraction and the energy removed. More than 0.1 % of pixels or
0.5 % of frame energy means an unresolved light path, not a denoiser problem **[derived]**. The
rule follows the outlier pre-filter of the old Cycles denoiser **[recalled]**.

### 1.6 The spatial filter

```text
PARAMETERS, final mode [preview]
  EPS_ALB 0.02   VAR_R 3      R 5 [3]     F 3 [1]     K_C 0.45   ALPHA 1   EPS 1e-10
  K_N 64         SIG_Z 1      EPS_Z 0.005 SCALES 3 [2]           CLAMP_SIG 3

denoise_level(A, B, nrm, z):               # demodulated, firefly-clamped RGB halves
  V  = box(VAR_R, (A-B)^2 / 2)             # per channel
  gz = per axis, the smaller in magnitude of the forward and backward difference of z;
       0 if their signs differ or any depth involved is not finite
  FA = FB = 0;  WA = WB = 0
  for each offset d in [-R, R]^2, with q = p + d inside the image:
    for X in {A, B}:
      e_X(p) = sum over c in RGB of
               ((X_c(p)-X_c(q))^2 - ALPHA*(V_c(p) + min(V_c(p), V_c(q))))
               / (EPS + K_C^2 * (V_c(p) + V_c(q)))
      D_X(p) = max(0, box(F, e_X)(p) / 3)  # mean over the (2F+1)^2 patch and 3 channels
    dn = K_N * |nrm(p) - nrm(q)|^2
    dz = |z(p)-z(q)| / (SIG_Z*|gz(p) . d| + EPS_Z*z(p))   # both sky: 0; one sky: 8
    wA = kern(D_A + dn + dz);   wB = kern(D_B + dn + dz)
    FB(p) += wA * B(q);  WA(p) += wA       # weights from A filter B
    FA(p) += wB * A(q);  WB(p) += wB       # weights from B filter A
  FA /= WB;  FB /= WA
  I  = (FA + FB) / 2
  Rv = box(2, mean over RGB of ((FA-FB)/2)^2)
  return I, Rv

denoise_frame:
  level 0 = full size; level s+1 = 2x2 box average of A, B, nrm; z averages its finite values
  (I_s, Rv_s) = denoise_level(level s)     for s = 0 .. SCALES-1
  for s = SCALES-1 down to 1:
    corr     = up2(I_s - down2(I_{s-1}))   # down2 = 2x2 box, up2 = bilinear
    lim      = CLAMP_SIG * sqrt(Rv_{s-1})
    I_{s-1} += clamp(corr, -lim, +lim)
    Rv_{s-1} = min(Rv_{s-1}, up2(Rv_s))
  return I_0, Rv_0
```

```cpp
// Stand-in for exp(-x): (1 - x/8)^8. Exactly 0 from x >= 8, no branch, so the loop vectorises.
inline float kern(float x) { float t = std::max(0.0f, 1.0f - 0.125f * x); t *= t; t *= t; return t * t; }
```

What each parameter does:

- `K_C` is the only artistic knob. 0.35 is sharper and noisier, 0.7 smoother. 0.45 with a 7x7
  patch is the published setting **[recalled]**.
- `R` sets cost: work is proportional to `(2R+1)^2 - 1` (120 neighbours at 5).
- `F`: use 2 when the input is 128 samples or more; small patches keep more detail.
- `K_N 64` equals SVGF's `(n.n)^128` for unit normals, without a `pow` **[derived from checked]**.
- `SIG_Z 1` is SVGF's value **[checked]**. `EPS_Z` is ours: 0.5 % of distance, because our depth
  is ray distance in metres.
- The coarse levels remove blotches wider than the fine window. The clamp lets them move the fine
  result only within its own estimated error **[derived]**.

Cost **[derived, not measured]**: 1920x1080 on 4 cores for 2 s is 3.9 microseconds per pixel. One
offset pass is about 110 arithmetic operations per pixel; three scales cost 1.31 full passes, so
about 158 offset passes. At 6 to 18 ns per pixel per pass that is 0.5 to 1.5 s, plus about
0.15 s for steps 1 to 4. If a measurement says otherwise, cut in this order: `R` 4 (minus 33 %),
`F` 2, `SCALES` 2.

Implementation rules:

- Loop offsets outermost and pixels innermost, over bands of about 48 rows per thread so the data
  stays in cache. Sum each pixel's neighbours in a fixed order: the result must not depend on
  thread count.
- Box filters use running sums (cost independent of `F`). Clamp windows at the border.
- Keep the inner loop free of branches and calls so `-O3` vectorises it. No intrinsics needed.

### 1.7 Temporal filter for cached frames

The kit's `motion` is displacement over the shutter interval (open minus close), not over one
frame. Scale it:

```cpp
// Position one frame earlier of the surface seen at p. shutter_deg == 0 means the renderer wrote
// no usable vectors: skip the temporal merge for that shot.
inline Vec2 prev_pos(Vec2 p, Vec2 motion, float shutter_deg) {
  float s = 360.0f / shutter_deg;                 // frame time / shutter time
  return {p.x + s * motion.x, p.y + s * motion.y};
}
```

```text
PARAMETERS   radius 2 (5 frames)   C_T = {1, 0.9, 0.6} for |k| = 0, 1, 2
             Z_TOL 0.10   N_TOL 0.9   FLOOR 0.02   patch 3x3

positions of pixel p in the neighbours (never cross a cut):
  t-1:  p1 = p + s*mot_t(p)                 t-2:  p2 = p1 + s*mot_{t-1}(p1)
  t+1:  q = p - s*mot_t(p); twice: q = p - s*mot_{t+1}(q)        t+2: the same again from q

for each neighbour k at position pk:
  valid = pk inside the image
          and id_k(nearest pk) == id_t(p)
          and |z_k(pk) - z_t(p)| <= Z_TOL * z_t(p)      (or both sky)
          and nrm_k(pk) . nrm_t(p) >= N_TOL             (skipped for sky)
  J  = I_k at pk, Catmull-Rom, clamped to the min and max of the 4 nearest texels
  D  = mean over the 3x3 patch and RGB of (I_t(p+n) - I_k(pk+n))^2
       / (Rv_t(p) + Rv_k(pk) + (FLOOR*L(I_t(p)) + 1e-3)^2)
  w_k = valid ? C_T[|k|] * kern(max(0, D - 1) / 2) : 0          (w_0 = 1)
I_out(p) = sum(w_k * J_k) / sum(w_k);   colour = I_out * max(albedo_t, 0.02)
```

With every neighbour valid the effective frame count is `(sum c)^2 / sum c^2 = 4.8`, so residual
flicker falls by sqrt(4.8) = 2.2x **[derived]**. Real changes (moving shadows, sliding
highlights, reflections) merge fully below 2 %, fade out by 6 %, and above that the centre frame
is kept. Work on irradiance
so the current frame's albedo keeps texture sharp. Estimated cost 0.25 s. The merge is
denoiser-agnostic: run it after Open Image Denoise too, with a constant `Rv` of
`(0.02 * L)^2`.

Before trusting the vectors, measure registration on the noise-free albedo: mean
`|albedo_t(p) - albedo_{t-1}(prev_pos(p))|` over valid pixels should match a 0.1 pixel shift.

### 1.8 Open Image Denoise as an optional path

| Item | State in late 2026 |
|---|---|
| Version | 2.5.1, 18 August; 2.5.0 on 2 June; 2.4.0 on 9 January **[checked]** on a release-list copy of 27 October 2026 (years inferred from release order) |
| Temporal | None in any 2.x release **[checked]**. Version 3 with temporal denoising was announced in January 2026 (headline only; article unreadable today) and had not shipped by that copy |
| Licence | Apache 2.0 **[recalled]** |
| Devices | CPU on x86-64 (SSE4.1 or newer **[recalled]**) and ARM64 **[checked]**; Intel, NVIDIA, AMD and Apple GPUs **[checked]** |
| Quality modes | high, balanced, fast **[checked]**. On the CPU side, 2.4 and 2.5 sped up only AMX-FP16 processors **[checked]** |
| Build | CMake, a C++11 compiler, ISPC, oneTBB, Python at build time, weights fetched with git-lfs **[recalled]**. Official binaries exist and bundle oneTBB **[checked]** |
| CPU speed, 1080p | Roughly 1 to 4 s on 4 AVX2 cores at high quality, about half in balanced **[derived from public 4K benchmarks, unverified]**. Measure it |

It breaks the kit's no-dependency rule, so treat it like `ffmpeg`: an optional external program,
never linked. Write PFM files and run the bundled `oidnDenoise` tool **[recalled; confirm flags
with `--help`]**:

```cpp
// PFM: header "PF\n<w> <h>\n-1.0\n", then float32 RGB rows, BOTTOM row first. Negative scale
// means little-endian. Our images are top-down, so write rows in reverse.
inline bool write_pfm(const std::string& path, const float* rgb, int w, int h) {
  FILE* f = std::fopen(path.c_str(), "wb");
  if (!f) return false;
  std::fprintf(f, "PF\n%d %d\n-1.0\n", w, h);
  for (int y = h - 1; y >= 0; --y) std::fwrite(rgb + size_t(y) * w * 3, sizeof(float), size_t(w) * 3, f);
  return std::fclose(f) == 0;
}
```

```bash
oidnDenoise --hdr color.pfm --alb albedo.pfm --nrm normal.pfm -o out.pfm
```

Feeding it **[recalled]**:

- Colour: scene-linear, not demodulated, not tone mapped, with `hdr` on. Run our firefly clamp
  first.
- Albedo: 3 channels in [0, 1] (clamp our sky colour). Normal: world space in [-1, 1], zero for
  sky, need not be unit length. Normal cannot be given without albedo.
- Same pixel filter for all three images. Follow specular chains as in 1.4.
- If features are noisy (depth of field, motion blur), denoise albedo and normal first with their
  own filters, then set the clean-features flag (`--clean_aux`). Blender calls this the accurate
  prefilter. `-q` selects high, balanced or fast.

Its temporal weakness: each frame is denoised alone, so low sample counts give slow blotchy
flicker. Mitigate with more samples and our temporal merge.

What production renderers ship **[recalled, not re-read today]**:

| Renderer | Denoisers | Temporal |
|---|---|---|
| Cycles | Open Image Denoise (CPU, and GPU since Blender 4.1) and OptiX. Its own non-local-means denoiser was removed in 3.0 | Only OptiX, through a scripted animation pass |
| RenderMan | A machine-learning denoiser from Disney Research since version 25; before that a classical filter from Disney's Hyperion | Cross-frame mode over neighbouring frames, needs motion vectors and variance outputs |
| Arnold | `noice`, a classical variance-driven non-local-means tool; OptiX and Open Image Denoise as imagers | `noice` takes neighbouring frames (2 each side is typical) |

Unreal Engine's offline path tracer also ships an NFOR denoiser (documentation page seen today;
its use of neighbouring frames is recalled), so classical regression is still in production use.

### 1.9 More samples or more denoising

Denoising costs about 2 s, the price of one or two samples per pixel, so in final mode always
denoise. The real question is how many samples to feed it.

```text
eta    = median over pixels of sqrt(box7(Var[C])) / (box7(L(C)) + 0.01)     input noise
resid  ~ eta / sqrt(G_s * G_t)             G_s = (sum w)^2 / sum w^2, log its median
target : resid <= 0.5 %   =>   eta <= 0.005 * sqrt(G_s * G_t)
N      >= (sigma_1 / eta)^2                sigma_1 = eta * sqrt(N) from any test render
```

With `G_s` = 150 and `G_t` = 4.8 the input may carry `eta` up to 13 %. That needs 14 to 56
samples when one sample has 50 to 100 % noise (sunlit exteriors) and 220 to 890 when it has 200
to 400 % (interiors lit by bounce) **[derived]**. Hence the defaults in 1.1. Rules:

- Never go below 16 samples in final: two 8-sample halves give unstable variance, and thin
  shadows, small highlights and caustics are simply missing.
- Above about 512 samples a classical denoiser returns less than 2x. Lower `K_C` to 0.3 or skip.
- With adaptive sampling, relax `noise_target` from 0.02 to about 0.10 when denoising **[derived]**.
- Given a time budget `T` per frame: `N = floor((T - 2 s) / seconds per sample)`. If `N < 16`,
  lower resolution or path depth instead.

### 1.10 Film grain after denoising

Add grain last, in display space, after the tone curve and before dither:

```text
y' = y + a * g * sqrt(4*y*(1-y))      a = 0.015 (0.008 to 0.03), about 4 code values of 255
g  = unit-variance noise, new every frame from hash(frame, pixel), blurred with a
     Gaussian of 0.7 px (0.5 to 1.2) and rescaled to unit variance
```

Does it hide residual artefacts? Partly **[derived from recalled vision research]**:

- Fine residue and the over-smooth "plastic" look: yes. Grain at 1.5 % raises the visibility
  threshold for artefacts of similar grain size by roughly 2 to 3x.
- Blotches and boiling wider than about 4x the grain size: no. Masking only works between
  patterns of similar scale.
- Fireflies: no. Never use grain as a fix.
- Grain costs bitrate. Measure the denoiser before grain is added.

### 1.11 How to measure a denoiser

Metrics, on scene-linear colour unless stated:

```cpp
// x = test, r = reference. Average over pixels and channels; also report with the worst 0.1 % dropped.
inline double rel_se(double x, double r) { double d = x - r; return d * d / (r * r + 0.01); }
inline double smape(double x, double r)  { return std::fabs(x - r) / (std::fabs(x) + std::fabs(r) + 0.01); }
```

- **relMSE** (mean of `rel_se`) and **SMAPE**: error against the reference.
- **Sample gain** `G = relMSE_raw(N) / relMSE_denoised(N)`: how many times more samples a raw
  render would need. Require `G >= 4` at the chosen `N`.
- **FLIP** on graded output, mean and 95th percentile, at
  `ppd = distance * (pixels / width) * pi / 180` (67 for a 3840-pixel, 0.7 m screen at 0.7 m;
  33.5 for 1920) **[recalled]**. Use HDR-FLIP on scene-linear frames.
- **Flicker across seeds**: render one frame with 8 seeds, denoise each, blur each with a 3 px
  Gaussian, take the per-pixel standard deviation over the mean (+0.01). Report median and 95th
  percentile. Gate: median 0.5 %, p95 1.5 % **[derived]**.
- **Sequence flicker**: `E_t = x_t - r_t`; RMS over valid pixels of
  `blur(E_t) - warp(blur(E_{t-1}))`, divided by `blur(r_t) + 0.01`. A constant bias scores zero.
- **Warping error** when there is no reference: mean `|x_t - warp(x_{t-1})|` over valid pixels.
  Only compare denoisers on the same shot.

Protocol an agent can run:

1. Pick three shots: sunlit exterior, bounce-lit interior, glass or glossy close-up. One frame
   each, plus 12 consecutive frames of one with camera motion.
2. Reference: 4,096 samples, or 16 renders of 256 with different seeds averaged, **with the same
   `clamp_indirect`** as the test.
3. For N in 8, 16, 32, 64, 128, 256: render 8 seeds, denoise, record relMSE, SMAPE, FLIP, `G`,
   flicker across seeds, render seconds and denoise seconds.
4. Check variance calibration: mean `(A-B)^2/4` over the variance of `C` across seeds must be
   0.9 to 1.1.
5. On the 12 frames at the chosen N: sequence flicker and warping error with and without the
   temporal merge, and the largest error inside disoccluded regions (ghosting).
6. Feed a 4,096-sample frame through the denoiser: output must stay within relMSE 1e-4 of input.
7. Write one JSON line per run; fail the build when a gate regresses by more than 10 %.

## 2. Why

**Choice of filter.** Budget arithmetic rules out two candidates **[derived]**:

| Method | Est. time, 1080p, 4 cores | Strength | Weakness | Verdict |
|---|---|---|---|---|
| Edge-avoiding a-trous ([Dammertz 2010](https://www.uni-ulm.de/fileadmin/website_uni_ulm/iui.inst.100/institut/Papers/atrousGIfilter.pdf)) | 0.2 to 0.5 s | 125 taps reach far | Colour edge-stop on noisy colour is unreliable | No |
| SVGF spatial part ([Schied 2017](https://cg.ivd.kit.edu/publications/2017/svgf/svgf_preprint.pdf)) | 0.3 to 0.6 s | Variance-guided, simple | Built for 1 sample plus history; point comparisons blur shadows and reflections | Fallback |
| Feature-guided NL-means ([Rousselle 2012](https://boris.unibe.ch/17263), [2013](https://www.cs.umd.edu/~zwicker/publications/RDFC-CGF13.pdf)) | 0.7 to 1.6 s | Patch tests with noise cancellation; identity as noise goes to zero | Residual noise beside rare edges | **Default** |
| First-order regression, NFOR ([Bitterli 2016](https://cs.dartmouth.edu/wjarosz/publications/bitterli16nonlinearly.html)) | 15 to 30 s | Best classical quality in published comparisons; keeps gradients | A weighted least-squares solve per pixel, several passes; wants feature variances | Later, as a slow mode |
| Bayesian collaborative ([Boughida 2017](https://hal-imt.archives-ouvertes.fr/hal-01580738)) | Minutes | Needs no features, so glass and blur are fine | Needs per-pixel sample histograms and covariances we do not store; weak at low counts | No |

SVGF's constants are 5 passes of a 5x5 kernel with taps 1/16, 1/4, 3/8, 1/4, 1/16, depth 1, normal
128, luminance 4 standard deviations, history blend 0.2, and about 10 ms at 1080p on a 2017 GPU
**[checked]**. It compares single pixels, so at 32 samples its luminance test passes almost
everything. A patch test pools about 147 differences and detects changes well below one standard
deviation. NFOR's regression needs about 70 products per neighbour to build each pixel's normal
equations; over 441 neighbours and 4 passes that is roughly 250 billion operations a frame.

**Cross-filtering.** Weights computed from the data being averaged favour neighbours that agree by
chance, which keeps noise. Weights from one half applied to the other are independent of its
noise, and the two outputs give a residual estimate for free. Rousselle's papers and NFOR do this
**[recalled]**.

**Multiple scales.** An 11x11 window cannot remove error slower than itself; that leftover is the
blotch that boils in motion. Replacing low frequencies with a denoised coarse level is the fix
used by ray histogram fusion and by Disney's kernel-predicting networks **[recalled]**.

**Demodulation** is what SVGF does for directly visible surfaces **[checked]**. Regression methods
use albedo as a feature instead; that stops averaging across texture edges, which wastes samples.

**Why per-frame denoising flickers.** The output error is bias plus filtered noise. Filtered noise
is smooth over the filter footprint and independent from frame to frame, so at 24 frames a second
it lands at low spatial and mid temporal frequencies, where contrast sensitivity peaks and about
0.5 to 1 % is visible (Kelly 1979 **[recalled]**). Raw per-pixel noise of the same energy is far
less visible. Freezing the seed is worse: the pattern sticks to the screen while the scene moves.
Averaging the same surface point over neighbouring frames attacks exactly this term. SVGF
reprojects with depth, normal and mesh-id tests **[checked]**; offline tools use a symmetric
window, which has no lag.

**Samples.** Raw error falls as 1/N. Kernel smoothing in two dimensions falls only as about
N^(-2/3) (a textbook rate **[recalled]**), so denoiser gain shrinks roughly as N^(-1/3): eight
times the samples halve it. Halving denoised RMS error takes about 8x the samples, not 4x.

**Grain.** Contrast masking is tuned to spatial frequency: a mask raises thresholds within about
an octave of its own scale, following a power law with exponent near 0.6 to 0.7 (Legge and Foley
1980 **[recalled]**). Codecs such as AV1 remove grain before coding and synthesise it afterwards
(Norkin and Birkbeck 2018 **[recalled]**), the same order we use.

**Open Image Denoise.** The [changelog](https://github.com/RenderKit/oidn/blob/master/CHANGELOG.md)
and [release list](https://github.com/OpenImageDenoise/oidn/releases) show no temporal feature
through 2.5.1 **[checked]**.
[CG Channel](https://www.cgchannel.com/2026/01/open-image-denoise-3-will-support-temporal-denoising/)
reported on 30 January 2026 that version 3 will add it.

## 3. Reference implementations and reading

| Source | Use | Licence |
|---|---|---|
| [SVGF preprint](https://cg.ivd.kit.edu/publications/2017/svgf/svgf_preprint.pdf) | Edge-stopping functions, variance propagation, reprojection tests | Paper |
| [Rousselle 2012](https://visualcomp.ucsd.edu/classes/cse274/fa21/papers/a195-rousselle.pdf), [2013](https://www.cs.umd.edu/~zwicker/publications/RDFC-CGF13.pdf) | Variance-cancelling distance, two-buffer variance, cross-filtering | Papers |
| [NFOR](https://cs.dartmouth.edu/wjarosz/publications/bitterli16nonlinearly.html) | Slow-mode design. The first author's Tungsten renderer includes a denoiser | Paper; Tungsten is zlib-style **[recalled, check]** |
| [Survey, Zwicker 2015](https://cs.dartmouth.edu/~wjarosz/publications/zwicker15star.html) | Map of the classical methods | Paper |
| [Bayesian collaborative denoising](https://www.telecom-paris.fr/en/research/laboratories/information-processing-and-communication-laboratory-ltci/open-software-and-innovation/bayesian-collaborative-denoising) | What histogram-based denoising needs | Code is open; check licence |
| [Firefly re-weighting, Zirr 2018](https://cg.ivd.kit.edu/publications/2018/rwmc/reweighting-fireflies-preprint.pdf) | Principled fix in the renderer if clamping loses too much | Paper |
| [Open Image Denoise](https://github.com/RenderKit/oidn), [build notes](https://github.com/OpenImageDenoise/oidn/blob/master/doc/compilation.md) | Optional neural path | Apache 2.0 |
| [Kernel prediction, Vogels 2018](https://graphics.pixar.com/library/MLDenoising2018) | Temporal and multi-scale design in production | Paper |
| [Blender](https://www.blender.org/manual/en/render/cycles/render_settings/sampling.html), [Arnold](https://help.autodesk.com/cloudhelp/ENU/AR-Core/files/arnold_user_guide_ac_denoising_html.html), [RenderMan 20](https://renderman.pixar.com/resources/RenderMan_20/risDenoise.html), [Unreal NFOR](https://dev.epicgames.com/documentation/en-us/unreal-engine/nfor-denoiser-in-unreal-engine) | What shipping renderers expose | Manuals |
| [FLIP](https://github.com/NVlabs/flip) | Perceptual difference, LDR and HDR; C++ and a Python package | BSD 3-clause **[recalled]** |
| [Warping error, Lai 2018](https://arxiv.org/pdf/1808.00449), [FovVideoVDP](https://www.cl.cam.ac.uk/research/rainbow/projects/fovvideovdp/) | Temporal consistency without a reference; a video metric that models flicker | Papers; check code licences |

All code in this note is ours. Nothing was copied from these sources.

## 4. Open questions and traps

- **Motion vectors cover the shutter, not the frame.** `Frame::motion` is open minus close, and is
  zero when motion blur is off. The scale by `360 / shutter_deg` assumes constant screen velocity.
  Better: have the renderer write motion over one frame interval regardless of shutter.
- **The cache holds colour only today.** `film.h` writes `frame.color` to `.lkf`. The temporal
  merge needs irradiance, `Rv`, albedo, normal, depth, id and motion for each frame: 14 channels,
  about 58 MB per 1080p frame as half floats. Keep a sliding window and delete per shot.
- **A still rendered alone** must also render and denoise its four neighbours, or it will not
  match the same frame in the film.
- **Are the halves independent?** Even and odd samples of one stratified or low-discrepancy
  sequence are complementary, so `(A-B)^2` would overestimate noise and the filter over-blur.
  Independent random numbers per sample are safe. Protocol step 4 detects this **[derived]**.
- **Adaptive sampling** can give the halves unequal counts; keep them within one sample.
- **Pixel filters wider than one pixel** correlate neighbouring pixels' noise. The filter then
  sees structure and keeps it. Accumulate with a box filter for denoising **[derived]**.
- **Reference with a different clamp** counts clamping bias as denoiser error.
- **Constants not re-read today:** `K_C` 0.45, patch 7x7, the published window of 21x21, the
  Cycles outlier rule, FLIP's default of 67 pixels per degree, every Open Image Denoise build and
  feature-preparation detail, and the renderer table in 1.8.
- **All timings are estimates.** Nothing here was run. Measure on the 4-core target first.
- **Untested design choices:** the scale-merge clamp, `EPS_Z`, the temporal thresholds, the grain
  amplitude and the flicker gates. Tune them with the protocol, one at a time.
- **Volumes, hair and particles** defeat first-hit features. Expect leftover noise at silhouettes
  seen through fog; more samples is the honest fix.
- **Shot edges** have fewer temporal neighbours and flicker more. Render two handle frames if a
  shot opens on a held image.
- **Open Image Denoise 3** may have shipped after 27 October 2026. Check the release list before
  building the optional path around per-frame denoising.
