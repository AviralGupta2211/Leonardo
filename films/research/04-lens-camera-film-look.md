# Making rendered frames look photographed: lens, camera and film emulation

Researched 25 December 2026. The shared web-fetch allowance ran out part-way, so **(unverified)**
marks numbers from memory and **(derived)** marks our own arithmetic. The rest was read at source
today.

All pixel sizes are for a 1920-pixel-wide frame. **Multiply every pixel radius by `W / 1920`**, or
preview renders at quarter size will look nothing like the final.

## 1. What to do

### 1.1 Order of operations

One rule explains the whole table: **the lens acts on unclipped scene light, the sensor or film
clips and adds noise afterwards, the colour response comes last.**

| # | Step | Where | Domain |
|---|---|---|---|
| R1 | Projection: format, focal length, breathing, distortion | renderer, ray generation | geometry |
| R2 | Depth of field: thin lens, blades, barrel clip, anamorphic squeeze | renderer, lens sampling | per sample |
| R3 | Motion blur and rolling shutter | renderer, time sampling | per sample |
| R4 | Pixel filter: Gaussian, σ 0.5 px, radius 1.5 px | renderer | per sample |
| P0 | Firefly clamp, denoise, exposure scale | post | scene-linear |
| P1 | One resampling pass: distortion (if not R1), lateral chromatic aberration, gate weave | post | scene-linear, bicubic |
| P2 | Lens glare: softness, bloom, veil, ghosts, starburst, streak | post | scene-linear, **unclipped, no threshold** |
| P3 | Vignette (if not already produced by R2) | post | multiply |
| P4 | Film: halation. Digital: clip each channel at sensor white | post | scene-linear |
| P5 | Film: grain in log exposure. Digital: shot and read noise | post | before the tone curve |
| P6 | Tone curve, colour crosstalk, split tone | post | scene to display |
| P7 | Display encoding, dither to 8 bits, encode | post | display |

R1 to R3 belong in the renderer because they need depth, time and occlusion; post versions fail at
object edges. Do all geometric resampling in one lookup so the image is interpolated once, and
before grain so grain stays crisp.

### 1.2 Camera geometry

`hfov = 2·atan(w / 2f)`, `vfov = 2·atan(h / 2f)`, entrance pupil diameter `A = f / N`.

| Format | Width × height (mm) | Focal length for 39.6° (a 50 mm on full frame) |
|---|---|---|
| Super 16 film | 12.52 × 7.41 (unverified) | 17.4 mm |
| Super 35 film, full aperture | 24.89 × 18.66 (unverified) | 34.6 mm |
| ARRI AMIRA 16:9 | 26.40 × 14.85 | 36.7 mm |
| ARRI ALEXA 35 open gate | 27.99 × 19.22 | 38.9 mm |
| Full frame (stills, most "FF" cine cameras ≈ 36 × 24) | 36.00 × 24.00 | 50.0 mm |
| ARRI ALEXA Mini LF open gate | 36.70 × 25.54 | 51.0 mm |
| RED V-RAPTOR 8K VV | 40.96 × 21.60 (unverified) | 56.9 mm |
| ARRI ALEXA 65 | 54.12 × 25.58 (unverified) | 75.2 mm |
| IMAX 15-perf 70 mm film | 70.41 × 52.63 (unverified) | 97.8 mm |

- **Default: Super 35**, `sensor_mm = 24.89`. Horizontal field of view: 18 mm 69°, 25 mm 53°,
  35 mm 39°, 50 mm 28°, 85 mm 17°, 135 mm 10.5°. Use 18 to 25 for wides, 32 to 50 for most
  coverage, 50 to 100 for close-ups.
- **Format does not change perspective.** Perspective comes from camera position only. At the same
  field of view, the blur of a point at distance `D` when focused at `s`, as a fraction of frame
  width, is `A·|D − s| / (2·tan(hfov/2)·s·D)` (derived, for `s` much larger than `f`). It depends
  on the pupil diameter `A`, not on the sensor. So "the large format look" is the same framing with
  a bigger pupil: full frame 50 mm at T2.8 is matched by Super 35 34.6 mm at T1.9, or Super 16
  17.4 mm at T1.0.
- **Anamorphic** in our `Camera`: `focal_mm` is the marked focal length, `sensor_mm` is gate width
  × squeeze (2× on a 21.95 mm gate gives 43.9), `squeeze = 2`. Common squeezes: 2, 1.8, 1.5, 1.33
  (unverified).

### 1.3 Depth of field and bokeh

All lengths in millimetres, `f` focal length, `N` f-number, `s` focus distance, `D` object distance:

```text
blur disc diameter   c    = f² / (N·(s − f)) · |D − s| / D        c_px = c · W_px / w
hyperfocal           H    = f² / (N·c0) + f
near, far limits     near = s·(H − f) / (H + s − 2f)    far = s·(H − f) / (H − s)   (∞ when s ≥ H)
```

- Circle of confusion `c0`: 0.025 mm for 35 mm cinema and 0.015 mm for 16 mm (the long-standing
  cine convention, unverified today); in general sensor diagonal / 1500. For our output the pixel
  number matters more: under 1 px is sharp, over 2 px is visibly soft, over 1% of frame width
  (19 px) reads as bokeh.
- Worked values on Super 35: 50 mm T2.8 focused at 3 m blurs infinity by 23 px; 85 mm T2 at 1.5 m
  blurs it by 197 px.
- **Default stop: T2.8.** Night and low light T1.4 to T2, interiors T2 to T4, day exteriors T4 to
  T8, deliberate deep focus T8 to T11, anamorphic seldom wider than T2.8. Above T11 looks like
  small-sensor video. These are crew conventions, not survey data. Depth of field uses the f-stop;
  exposure uses the T-stop, which is `N / sqrt(transmission)`. Treat them as equal.
- **Blades:** wide open the highlight is a disc. The polygon appears only from about one stop down.
  Current cine primes have roughly 8 to 11 blades (unverified).
- **Cat's-eye:** off axis the lens barrel cuts the pupil, so discs become lens shapes toward the
  corners and the corners darken. One mechanism gives both. Model the barrel as a second circle
  shifted by `k·h`:

```cpp
// lens: sample in the unit disc at the current stop. h: sensor position from the centre in
// half-diagonals (length 1 at the corner). open = N_wide_open / N. Returns false when the
// barrel blocks the ray: count that sample as black, never redraw it.
inline bool passes_barrel(Vec2 lens, Vec2 h, float open, float k = 0.5f) {
  Vec2 q = lens * open + h * k;  // in units of the wide-open pupil radius
  return q.x * q.x + q.y * q.y <= 1.0f;
}
```

  With `k = 0.5` the corner loses 0.55 stop wide open (overlap of two unit circles 0.5 apart is
  68.5%) and nothing two stops down (derived). Range 0 to 0.8.
- **Rim and rings:** a flat disc is the neutral default. A rim 20 to 40% brighter imitates
  over-corrected spherical aberration. Onion rings come from moulded aspherical elements; multiply
  the disc by `1 + 0.1·cos(2π·n·ρ)` with n = 6 to 12. Both off by default.
- **Anamorphic bokeh:** the pupil is an ellipse narrower horizontally by the squeeze, giving tall
  ovals of aspect squeeze : 1. `Camera::ray` already divides `lens.x` by `squeeze`.

### 1.4 Motion blur and rolling shutter

`t = θ / (360·fps)`. Streak length in pixels = motion per frame × θ / 360.

| Shutter | At 24 fps | Use |
|---|---|---|
| 180° | 1/48 s | **Default.** Each streak covers half the move, the gap equals the streak |
| 172.8°, 144° | 1/50, 1/60 s | Flicker-free under 50 or 60 Hz lights; looks like 180° |
| 90°, 45° | 1/96, 1/192 s | Staccato, crisp debris and rain; combat (*Saving Private Ryan* used both, unverified today) |
| 270° to 360° | 1/32 to 1/24 s | Smeared, dreamlike, low light; also high frame rates |

- Sample time uniformly across the open interval. At least 16 time samples per pixel where things
  move fast. Blending two or three sub-frames makes ghost copies, which is a tell.
- The kit interpolates each transform linearly between shutter open and close. That is right for
  translation; anything rotating more than about 30° per exposure (wheels, rotors) needs sub-steps.
- **Rolling shutter:** row `y` is exposed at `t0 + (y/H − ½)·t_read`. Default `t_read = 0`.
  Measured: ALEXA 35 5.7 ms in 16:9 and 7.9 ms open gate; phones and mirrorless cameras 15 to
  30 ms (unverified). Skew in pixels = horizontal speed in px/s × `t_read`. Use it only for a
  deliberate handheld digital look.

### 1.5 Lens faults

**Distortion.** Radial model with `r` in half-diagonals: `r_d = r_u·(1 + k1·r_u² + k2·r_u⁴)`.
Barrel is `k1 < 0`. Corner shift is `k1 + k2`.

| Lens | k1 | k2 |
|---|---|---|
| Spherical prime (**default**) | −0.010 | 0 |
| Wide zoom | −0.04 | 0 |
| Anamorphic | −0.03 to −0.06 | 0 |
| Moustache (wide retrofocus) | −0.04 | +0.03 |

These magnitudes (1 to 5% at the corner) are typical of lens tests but unverified today. Ray
generation starts from the output pixel, so it needs the inverse:

```cpp
// Output (distorted) point -> ideal pinhole point; both from the frame centre in half-diagonals.
inline Vec2 undistort(Vec2 pd, float k1, float k2) {
  Vec2 pu = pd;
  for (int i = 0; i < 5; ++i) {
    float r2 = pu.x * pu.x + pu.y * pu.y;
    pu = pd / (1.0f + k1 * r2 + k2 * r2 * r2);
  }
  return pu;
}
```

Do this in ray generation: it is free and loses no sharpness. In post, render `|k1 + k2| + 1%`
overscan. Coefficients from other tools use other units: for OpenCV,
`k1_ours = k1_cv · (half_diagonal_px / focal_px)²`.

**Lateral chromatic aberration.** Scale red by `1 + a` and blue by `1 − a` about the centre.
Imatest rates the spread, as a percentage of distance from the centre, under 0.04 insignificant,
0.08 to 0.15 moderate, over 0.15 strong. The 1080p corner is 1,101 px from the centre, so those are
0.44, 0.88 to 1.65 and over 1.65 px. **Default `2a = 0.06%` (0.66 px at the corner), maximum
0.15%.** Use Catmull-Rom, not bilinear. Splits of several pixels are a tell of their own.

**Axial chromatic aberration.** Wide open only, across the whole frame: magenta fringes in front of
focus, green behind, gone about two stops down. To model it, focus red and blue farther than green
by `Δ(1/s) = δ / f²` with δ = 0.02 to 0.05 mm (derived, unverified). Off by default.

**Vignetting.** Natural falloff is `cos⁴θ = 1 / (1 + (r/f)²)²`, `r` in millimetres on the sensor.
At the Super 35 16:9 corner: 18 mm −1.4 stops, 25 mm −0.8, 35 mm −0.44, 50 mm −0.23, 85 mm −0.08.
Real wide lenses beat cos⁴, so cap it at −1 stop. Mechanical falloff comes from `passes_barrel`.
**Default total: −0.5 stop at the corner**, range 0 to −1.5, multiplied in scene-linear.

**Softness.** No real image is sharp to the pixel. The R4 filter gives 50% contrast at 0.37 cycles
per pixel (σ 0.6 gives 0.31), close to a good camera. A 1.5 px Blackman-Harris filter, a common
renderer default (unverified), has σ 0.21 px and holds 50% contrast to 0.89 cycles per pixel
(computed): sharper than any camera. For a fast lens wide open add a veil of spherical aberration:
`(1 − g)·image + g·Gaussian(σ = 3 px)` with g = 0.05 to 0.15, zero from T4.

**Field curvature.** `1/s(h) = 1/s0 + κ·h²`, κ = 0 to 0.05 per metre (derived estimate). Off by
default.

**Breathing.** A thin lens focused at `s` sits `f·(1 + m)` from the sensor, `m = f / (s − f)`, so
the view narrows as focus comes closer: a 50 mm narrows 2.6% at 2 m and 5.3% at 1 m. Use
`focal_eff = f·(1 + breath·m)`, **breath = 0.3** (cine lenses suppress it), range 0 to 1. A focus
pull with no size change at all looks synthetic.

### 1.6 Glare

All of it happens in scene-linear on unclipped values, with no threshold. A linear convolution
makes only very bright things visibly glow, which is exactly what a lens does.

**Bloom.** `out = (1 − w)·I + w·(G ⊗ I)`, with `G = Σ a_k·Gauss(σ_k)`, `σ_k = 2 px · 2^k`,
k = 0 to 6, `a_k ∝ 0.7^k` normalised to sum 1. Equal weights give a `1/r²` tail and weights that
halve give `1/r³` (derived); 0.7 sits between, as the measured eye response does (section 2).
**Default `w = 0.04`.** Clean modern lens 0.01 to 0.08; diffusion filter or old glass 0.10 to 0.35.
Build `G ⊗ I` as a downsample and upsample pyramid; the whole stack costs about 1.3 small blurs.

**Veiling glare.** Add `v·mean(I)` to every pixel, **v = 0.004**. Measured stills lenses at f/8
range from 0.29% to 0.63%. This is why real blacks are never zero next to a bright window.

**Starburst.** Only when the iris is stopped down and its blades are straight. `n` blades give `n`
spikes if `n` is even and `2n` if odd. The kernel is the squared magnitude of the Fourier
transform of the aperture mask; scale it with wavelength (red longest) and with `N`, normalise to
sum 1, and splat it only on pixels above 30× white with an energy share of 0.005 to 0.02.
Diffraction softening itself does not matter at 1080p before f/16 (Airy radius `1.22·λ·N` is
10.7 µm there against a 13 µm pixel).

**Ghosts.** A lens with `n` air-glass surfaces has `n(n − 1)/2` two-bounce ghosts. Each carries the
product of two reflectances: 4% per uncoated surface gives 1.6 × 10⁻³, and coated surfaces near
0.5% (unverified) give 2.5 × 10⁻⁵, spread over a large out-of-focus image of the pupil. So ghosts
show only for sources at least a thousand times brighter than white: the sun, bare lamps. Use the
light's projected position from the scene, which also covers lights just outside the frame, and
fade by a visibility ray. Put 4 to 8 ghosts at `p_k = c + s_k·(p_src − c)` for `s_k` in
{−1.6, −0.9, −0.4, 0.3, 0.6, 1.4}, each the iris shape, radius 1 to 8% of frame width, tinted
green, magenta or amber, total energy 10⁻⁴ to 10⁻³ of the source.

**Anamorphic streak.** Horizontal kernel `1 / (1 + (x/x0)²)`, `x0` = 3% of width, vertical σ
1.5 px, tint (0.25, 0.5, 1.0), 0.5 to 2% of the energy of sources above 30× white. Artistic
defaults, unverified.

### 1.7 Halation

Light passes through the emulsion, reflects at the back of the film base and exposes the emulsion
again from behind. The red-sensitive layer is deepest, so the halo is red, turning orange where the
reflection is strong enough to reach the green layer. Camera negative carries a black backing that
absorbs most of it.

- **Radius:** light beyond the critical angle returns at `r_h ≈ 2·t·tan(asin(1/n))`, about 0.23 mm
  for a 0.13 mm base with n = 1.5 (derived). It is fixed in millimetres, so it is **18 px on Super
  35, 36 px on Super 16 and 8 px on 65 mm**.
- **Recipe**, on linear exposure after P3 and before any clip: `S = 0.7·R + 0.3·G`;
  `Hh = S ⊗ (0.6·Gauss(0.4·r_h) + 0.4·Gauss(r_h))`; add `a·(1.0, 0.3, 0.04)·Hh`.
  **Default a = 0.03**, range 0.01 to 0.06; 0.15 to 0.30 imitates stock with no backing.
- No threshold. Keep bloom `w` plus halation `a` under 0.10 or highlights turn to fog.
- A digital camera look has none.

### 1.8 Grain

1. **A new pattern every frame.** Each frame is a different piece of film. Seed with the frame
   number. Never scroll or loop a texture; a fixed pattern reads as a dirty window.
2. **Fixed to the frame**, not to objects.
3. **Add it in log exposure, before the tone curve.** The curve then shapes it for free: strongest
   in the mid-tones, where the curve is steepest, weak in highlights and deep blacks.
4. **Channels are separate layers.** Blue is grainiest. Use R : G : B = 1.2 : 1.0 : 1.6 with half of
   the variance shared between channels (unverified ratios).
5. **Size is fixed on the film**, so Super 16 grain is twice as large and twice as strong as 35 mm.

| Look | σ in stops of exposure | σ at mid grey, display code | Blur σ |
|---|---|---|---|
| Clean digital | 0.03 | 0.005 | 0.5 px |
| 35 mm slow stock | 0.06 | 0.011 | 0.7 px |
| 35 mm fast stock (**default for a film look**) | 0.12 | 0.021 | 0.8 px |
| Super 16 fast stock | 0.24 | 0.043 | 1.5 px |

These are our estimates (Selwyn's law from a 48 µm measuring aperture to a 13 µm pixel, then
judgement), unverified against scans. The display column assumes the section 1.9 curve, where one
stop at mid grey is 0.178 of display code.

```cpp
// Unit-variance white noise, different for every frame, pixel and channel.
inline float grain_white(uint32_t seed, int frame, int x, int y, int ch) {
  uint32_t k = uint32_t(y) * 65536u + uint32_t(x);
  float u1 = std::max(hash01(seed, uint32_t(frame), k, uint32_t(ch)), 1e-7f);
  float u2 = hash01(seed ^ 0x9e3779b9u, uint32_t(frame), k, uint32_t(ch));
  return std::sqrt(-2.0f * std::log(u1)) * std::cos(6.2831853f * u2);
}
```

Blur that field with a small Gaussian, divide by `sqrt(Σ w_i²)` of the kernel to restore unit
variance, then `log2E += σ_stops · grain`. Filtered white noise is the right first-order model:
real grain is low-pass, not band-pass.

Published models: Newson, Delon and Galerne (2017) place random discs with density
`λ = ln(1/(1 − u)) / (π(μ² + σ²))` for image value `u`, each channel on its own, filter with a
Gaussian of about 0.8 px and average 100 to 800 Monte Carlo samples. Exact, but seconds per frame
on a GPU. AV1 film grain synthesis is the fast production model:
Gaussian noise through an autoregressive filter (lag up to 3, 24 luma coefficients), a 64 × 64
template read in 32 × 32 blocks at pseudo-random offsets, scaled by a piecewise-linear function of
intensity, `Y' = Y + f(Y)·G`.

Grain needs bitrate. Encode at a low quantiser with the encoder's grain tuning (`-tune grain` for
x264, unverified) or the encoder will erase it and waste the work.

### 1.9 Film colour response

- **Contrast.** A print viewed in a dark room has an end-to-end contrast near 1.5 to 1.7, from a
  negative near 0.6 and a print near 2.5 to 3 (unverified classic figures). ACES for cinema maps
  0.18 to 10% of display white and spans 0.18 × 2^±6.5, thirteen stops (unverified): a good target.
- **Default curve**, per channel, scene-linear in and display-linear out:

```cpp
inline float film_curve(float E, float c = 1.5f) {  // maps 0.18 to 0.18; c is contrast, 1.2 to 1.8
  float g = 0.18f * std::pow(4.5556f, 1.0f / c);
  float a = std::pow(std::max(E, 0.0f), c);
  return a / (a + std::pow(g, c));
}
```

  It reaches 0.995 at 6.5 stops over grey. Add a black floor of 0.001 to 0.003 display-linear:
  prints never reach zero.
- **Path to white.** Before the curve, mix channels a little: `M` with `1 − 2d` on the diagonal
  and `d` elsewhere, d = 0.05 to 0.10. Bright saturated lights then bleach toward white as on
  film, in place of clipping to a pure primary. Restore saturation by 1.1 to 1.2 afterwards.
- **Dye-like saturation.** `C' = Y·(C/Y)^s`, s = 1.15: saturated colours get deeper and darker,
  not brighter (our approximation of subtractive dyes).
- **Split tone.** Shadows cool, highlights warm. In display code `V`: add
  `(−0.010, 0, +0.010)·(1 − V)²` and `(+0.010, +0.003, −0.010)·V²` (judgement).
- **What the known tools do:** model the negative, then the print, in that order, with halation
  and grain at the negative stage. Spektrafilm simulates both stages spectrally from data sheets,
  with couplers, halation and grain. Dehancer and Filmbox add print profiles, halation, bloom,
  grain and gate weave; FilmConvert pairs per-camera colour profiles with scanned grain (product
  summaries unverified today).
- **Gate weave** for a film look: 0.3 to 1 px of smooth drift at 1 to 3 Hz (unverified), in P1.

### 1.10 Sensor behaviour

- A sensor is linear up to a hard clip. **Highlight roll-off is the tone curve, not the sensor.**
  Clip each channel at 6 stops over grey (11.5), range 5 to 7.5, after glare and before noise.
- **Noise:** variance `σ²(x) = a·x + b`, photon noise plus read noise. Defaults in kit units:
  `a = 7.2e-5`, `b = 4.9e-7`, which is 2% noise at mid grey and a floor 14 stops under clip
  (derived). Each stop of ISO push doubles `a` and quadruples `b`. Blur by σ 0.5 px.
- **Dynamic range:** ALEXA 35 is specified at 17 stops and lab-measured at 15.1 (signal-to-noise
  2) and 16.3 (signal-to-noise 1); earlier ALEXA models are specified at 14+. A standard display
  shows about 8. Compressing 14 into 8 is the job of P6.

### 1.11 Exposure in real units

```text
EV100          = log2(N² / t) − log2(ISO / 100)
metered L      = 2^(EV100 − 3) cd/m²        (reflected-light constant K = 12.5)
illuminance E  = 2.5 · 2^EV100 lux          (incident-light constant C = 250)
clip L_max     = 1.2 · 2^EV100 cd/m²        (saturation-based speed; exposure = 1 / L_max)
sunny 16       : full sun, f/16, t = 1/ISO  →  EV100 ≈ 15
point lamp     : I = lumens / 4π cd,  E = I / d² lux
```

| Scene | EV100 | Illuminance `2.5·2^EV` (lux) |
|---|---|---|
| Full or slightly hazy sun | 15 | 82,000 |
| Hazy sun, soft shadows | 14 | 41,000 |
| Cloudy bright | 13 | 20,000 |
| Heavy overcast; open shade under a clear sky | 12 | 10,000 |
| Just after sunset | 9 to 11 | 1,300 to 5,000 |
| Bright street at night | 8 | 640 |
| Offices and work areas | 7 to 8 | 320 to 640 |
| Home interiors | 5 to 7 | 80 to 320 |
| Floodlit buildings | 3 to 5 | 20 to 80 |
| Distant lit buildings at night | 2 | 10 |
| Landscape under a full moon | −3 to −2 | 0.3 to 0.6 |

Luminances in cd/m²: sun disc 1.6 × 10⁹, clear sky 2,000 to 8,000, full moon 2,500, monitor white
100 to 300, cinema white 48 (unverified); a white card in full sun is about 23,500 (`0.9·E/π`).

The kit wants white under the key near 1.0. Keep that and keep real ratios:

```cpp
inline float ev100(float N, float t, float iso) { return std::log2(N * N / t * 100.0f / iso); }
inline float lux_to_kit(float lux, float key_lux) { return lux * 3.14159265f / key_lux; }      // irradiance
inline float nits_to_kit(float cd_m2, float key_lux) { return cd_m2 * 3.14159265f / key_lux; } // radiance
```

The key light then has irradiance π, the kit convention. Ratios worth keeping: sun to sky fill 5:1
to 8:1 (unverified), so shadows sit 2.5 to 3 stops down; a home interior is 250 to 1,000 times
dimmer than sunlight, so a sunlit window is 8 to 10 stops over; an 800 lumen bulb gives 16 lux at
2 m; a full moon is sunlight divided by about 200,000, with the same hard shadows.

### 1.12 Common tells and fixes

| Tell | Fix |
|---|---|
| Sharp to the pixel everywhere | R4 filter, real stop, focus on the subject |
| Pure black next to bright light | Veil 0.4% of frame mean, physical fill ratio |
| Highlights clip as flat saturated colour | Unclipped linear, path to white, shoulder |
| Glow from a threshold, or none | Energy-conserving bloom, w = 0.04, no threshold |
| No motion blur, or ghost copies | 180°, 16 or more time samples |
| Plastic gradients, banding | Grain before the curve, dither last |
| Static or looping grain | Seed with the frame number |
| Even brightness to the corners | −0.5 stop vignette |
| Identical flat bokeh discs | Barrel clip toward corners, polygon when stopped down |
| Rainbow edges several pixels wide | Lateral aberration under 0.15% |
| Window and interior both exposed | Real lux ratios, let one clip |
| Focus pull with frozen framing | Breathing 0.3 |

## 2. Why

- **Order.** Unity's HDRP runs depth of field, motion blur, bloom pyramid, lens distortion,
  chromatic aberration, bloom apply, vignette, colour grading, film grain, dithering, in that
  order ([execution order](https://docs.unity3d.com/Packages/com.unity.render-pipelines.high-definition@17.0/manual/rendering-execution-order.html)).
  We differ in one place on purpose: grain goes before the tone curve, because film emulators that
  model negative then print put it at the negative ([spektrafilm](https://github.com/andreavolpato/spektrafilm)).
- **Formats.** ARRI's comparison sheet gives 27.99 × 19.22 mm (4608 × 3164) for ALEXA 35,
  36.70 × 25.54 mm for Mini LF and LF, 26.40 × 14.85 mm for AMIRA
  ([ARRI](https://www.arri.com/resource/blob/306128/f0001d4219d29c423c93a20e7da70f46/1-0-0-camera-product-comparison-arri-camera-models-part-i-data.pdf)).
  Other rows are from memory; check [RED's specifications](https://docs.red.com/955-0199/955-0199_V1.2_Rev_A_RED_PS_V-RAPTOR_Operation_Guide/Content/C_TechSpecs/Specs_V-RAPTOR.htm).
- **Depth of field.** Formulas and the d/1500 rule: [circle of confusion](https://en.wikipedia.org/wiki/Circle_of_confusion);
  cine values: [DOFMaster](https://dofmaster.com/cinematography.html) (not re-read). Stops in use:
  [Wolfcrow](https://wolfcrow.com/what-is-the-best-aperture-for-filmmaking/) (not re-read).
- **Shutter.** The 45° and 90° shutters are described in American Cinematographer's
  [Saving Private Ryan article](https://theasc.com/articles/saving-private-ryan-the-last-great-war)
  (not re-read). Readout times and dynamic range: [CineD camera database, ALEXA 35](https://www.cined.com/camera-database/?camera=ALEXA-35).
- **Chromatic aberration scale.** [Imatest](https://www.imatest.com/docs/sfr_chromatic) defines the
  percentage and the bands; the pixel conversion is ours.
- **Veiling glare.** [Imatest](https://docs.imatest.com/docs/veilingglare) lists 0.29 to 0.63% for
  six lenses and notes about 4% reflection per uncoated surface. It also notes glare, not the
  sensor, limits practical dynamic range.
- **Glare shape.** Spencer et al. fit the eye's response with a narrow Gaussian plus `1/θ³` and
  `1/θ²` terms weighted 0.384, 0.478 and 0.138 in daylight
  ([paper](https://w1.graphics.cornell.edu/pubs/1995/SSZG95.pdf)): an eye, not a lens, but the
  standard evidence that glare tails are power laws. Talvala et al. measure cameras
  ([paper page](https://graphics.stanford.edu/papers/glare_removal/), not re-read). The 4% mix
  follows the [tutorial form](https://learnopengl.com/Guest-Articles/2022/Phys.-Based-Bloom) of
  [Jimenez's bloom](https://www.iryoku.com/?p=1707) (value unverified).
- **Ghosts and starbursts.** Hullin et al. give the `n(n − 1)/2` count, treat the starburst as the
  Fourier power spectrum of the aperture scaled by wavelength, and note that higher-order ghosts
  are orders of magnitude weaker ([paper](https://resources.mpi-inf.mpg.de/lensflareRendering/pdf/flare.pdf)).
  Spike counts: [diffraction spike](https://en.wikipedia.org/wiki/Diffraction_spike) (not re-read).
- **Halation.** Mechanism, colour and the larger halo on smaller formats:
  [Dehancer](https://blog.dehancer.com/articles/halation/). Kodak's data sheet confirms the
  backing on 5219 and 7219 ([Kodak](https://www.kodak.com/content/products-brochures/Film/VISION3-500T-Color-Negative-Film-7219-TECHNICAL-DATA.pdf)).
  The radius is our geometry. Spektrafilm models halation and scattering as per-channel Gaussians
  with a percentage strength, which supports the recipe's shape.
- **Grain.** Kodak measures granularity through a 48 µm aperture (same data sheet). The disc
  model, its density formula, the per-channel treatment and the sample counts are from
  [Newson et al.](https://core.ac.uk/download/52190797.pdf). The AV1 details are from
  [Norkin and Birkbeck](https://norkin.org/pdf/DCC_2018_AV1_film_grain.pdf). The darktable
  spektrafilm module blurs grain on a reference radius of 0.89 px, close to our 0.8.
- **Sensor noise.** The `a·x + b` variance model is Foi et al., 2008
  ([record](https://dblp.org/rec/journals/tip/FoiTKE08)). ARRI states 17 stops and about eight on a
  standard monitor ([ARRI](https://www.arri.com/en/camera-systems/cameras/alexa-35-xtreme/alexa-35-and-alexa-35-xtreme-high-dynamic-range)).
- **Exposure.** The constants K = 12.5 and C = 250, EV 15 = 4,096 cd/m² = 81,920 lux, and the
  scene table are from [exposure value](https://en.wikipedia.org/wiki/Exposure_value). The
  `1.2·2^EV100` clip form is from the Frostbite course
  ([slides](https://blog.selfshadow.com/publications/s2014-shading-course/frostbite/s2014_pbs_frostbite_slides.pdf),
  which confirm the saturation-based method and the sunny 16 check; the constant is from the notes,
  unverified today).
- **The look is in the processing, not the capture.** Steve Yedlin's
  [display prep demo](https://yedlin.net/NerdyFilmTechStuff/OriginalVoiceover_DispPrepDemo.html)
  argues this with matched film and digital footage (not re-read).

## 3. Reference implementations and reading

| What | Licence | Use it for |
|---|---|---|
| [pbrt, realistic cameras](https://pbr-book.org/3ed-2018/Camera_Models/Realistic_Cameras) | Book free to read; code BSD-2 (v3), Apache-2.0 (v4) (unverified) | Lens tracing, exit pupil, vignetting |
| [Kolb, Mitchell, Hanrahan 1995](https://graphics.stanford.edu/papers/camera/) | Paper | The original realistic camera model |
| [spektrafilm](https://github.com/andreavolpato/spektrafilm) | GPLv3; profiles CC BY-SA 4.0 | Stage order of a full film simulation. Read, do not copy. Now a [darktable 5.8 module](https://docs.darktable.org/usermanual/5.8/en/module-reference/processing-modules/spektrafilm/) |
| [Newson et al., film grain](https://www.ipol.im/pub/art/2017/192/article.pdf) | Paper with code; licence unverified | Ground truth for testing our grain |
| [Zhang et al. 2023](https://history.siggraph.org/?p=132288) | Paper (not read) | Faster film grain rendering |
| [AV1 film grain](https://norkin.org/pdf/DCC_2018_AV1_film_grain.pdf) | Paper; libaom is BSD-2 (unverified) | Fast grain, intensity scaling |
| [Hullin et al. 2011](https://resources.mpi-inf.mpg.de/lensflareRendering/pdf/flare.pdf) | Paper | Ghosts and starbursts from a lens prescription |
| [Spencer et al. 1995](https://w1.graphics.cornell.edu/pubs/1995/SSZG95.pdf) | Paper | Glare point-spread functions |
| [AgX](https://github.com/EaryChow/AgX), [Blender 4.0 notes](https://wiki.blender.org/release_notes/4.0/color_management/) | Licence unverified | A tone curve with a path to white |
| [Filmbox halation guide](https://videovillage.com/learn/filmbox/full-guide/negative/halation), [Dehancer](https://blog.dehancer.com/articles/halation/) | Commercial documentation | Parameter vocabulary |

## 4. Open questions and traps

- **Unverified numbers to test first:** grain amplitudes and channel ratios, halation radius and
  strength, coated-surface reflectance, distortion coefficients, split-tone offsets. They are
  starting points, not measurements. Compare against real scans.
- **Bloom on clipped values.** If lights are clamped to 1.0 before P2, nothing glows correctly and
  someone will add a threshold to compensate. Lights need real ratios (section 1.11).
- **Distortion sign and units.** The same lens has opposite-signed `k1` depending on mapping
  direction, and different magnitudes depending on what `r = 1` means. Test with a grid.
- **Vignette twice.** If the renderer weights by cos⁴ or uses `passes_barrel`, do not add P3.
- **Glow three times.** Bloom, halation and softness all brighten around highlights. Keep their
  summed energy under 10% unless the shot calls for a filter look.
- **Per-channel tone curves shift hue.** Check a ramp of saturated primaries from −6 to +6 stops.
- **Grain and the cache.** Frames are cached before the grade, so grain must come only from
  `(seed, frame, x, y)`. Judge it in motion, after encoding, at full size; stills overstate it.
- **Firefly clamp against glare.** Clamp indirect bounces only. Directly visible lights and their
  mirror reflections must keep full value, or P2 has nothing to spread.
- **Tests worth writing:** a point 10⁴ times white on black (energy before and after P2 within
  0.1%, spike count, halo radius within 10%); a grey ramp (grain σ per level, correlation between
  consecutive frames near zero); a white window on black (black level equals `v·mean`).
