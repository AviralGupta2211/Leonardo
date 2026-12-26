# Building worlds from code: procedural modelling, materials, skies and volumes

Research note 08, 25 December 2026. For `proc.h` and the sky, fog and volume types of `scene.h`.

**Trust tags.** **[V]** checked this session against the linked source, or derived here and tested by compiling our own code against `kit/core.h`. **[R]** recalled from the named source, not re-read (the shared web-fetch budget ran out): unverified until tested. **[P]** craft practice with no measured source.

## 1. What to do

### 1.1 Rules for everything

1. Every procedural takes a footprint `w`, the width of a pixel at the point in metres (`ShadeCtx::footprint`), and removes detail finer than it. Detail removed from shape or normals is added to roughness, never just dropped.
2. Evaluate patterns in rest space (`ShadeCtx::po`) so they stick to moving objects.
3. World randomness (placement, noise seeds) is fixed for the film and named per system (`hash_str("pines")`). Only sampling randomness changes per frame.
4. Bake what is static and expensive in `Film::build`: height grids, erosion, noise volumes, sky tables, meshes from fields.
5. Stay within 2 km of the origin, or compute lattice cells in `double`. At 4 km a `float` resolves 0.5 mm, so a 1 cm octave has 20 steps per cycle [V].

### 1.2 Noise

| Basis | Use for | Watch |
|---|---|---|
| Value noise | masks, colour variation, cheap sums | blocky alone; rotate between octaves |
| Gradient noise, fade `6t⁵−15t⁴+10t³` | default for height, displacement, bump | zero at every lattice point: never one bare octave |
| Simplex | 4D, time-varying patterns (5 corners, not 16) | kernel radius² 0.5 for continuity [R] |
| Worley F1, F2−F1 | cells, cracks, cloud billows (`1−F1`) | 27 cells per lookup: bake to a tiling grid |

**Fractal sum.** `fbm(p) = Σ gⁱ·n(p·f₀·Lⁱ)`, gain `g = 2^−H` [V].

- `g = 0.5` falls about 9 dB per octave: the mountain and cloud default. 0.707 is Brownian and rougher; 1.0 is pink [V].
- Lacunarity `L`: 2, detuned to 1.97–2.03, with a rotation per octave so lattices never line up [V].
- Octaves `N = ceil(log_L(λ_max / 2w))`; a shot needs 8–16.
- With `g·L = 1` every octave adds the same maximum slope, so slope bounds grow linearly with N [V].

| Look | Basis | N | g | Shaping |
|---|---|---|---|---|
| Rolling hills | gradient | 4–6 | 0.45–0.5 | none |
| Eroded mountains, cheap | gradient with derivatives | 9–15 | 0.5 | divide each octave by `1 + \|Σ∇\|²` [V] |
| Alpine ridges | ridged `(1−\|n\|)²` | 8–12 | 0.5 | weight each octave by clamp(2 × previous, 0, 1) [R] |
| Dunes, cumulus tops | billow `\|n\|` | 3–5 | 0.4–0.5 | warp along the wind |
| Wear and dirt masks | value | 4–5 | 0.5–0.65 | soft threshold at least `w` wide |

**Domain warping.** `n(p + A·v(p))`, `v` an independent vector noise. A of 0.1–0.25 wavelengths gives natural meander (terrain, wood grain); 0.5–1 gives swirls (marble, smoke) [P]. It raises the slope bound by about `1 + 4·A·f`.

**Analytic derivatives.** Value noise is `k0 + k1u + k2v + k3w + k4uv + k5vw + k6wu + k7uvw` with fade `u(t)`, so `∂n/∂x = u′(x)(k1 + k4v + k6w + k7vw)` [V: matches finite differences to 0.003]. They give normals, erosion-style damping, slope masks and flow directions for free. Measured on our `[−1, 1]` quintic value noise: slope per axis at most 3.75, mean square 0.59 [V]. Use 4 as the bound and re-measure for each basis.

**Filtering.** Fade each octave by its cycles per pixel:

```cpp
// freq0 in cycles per metre; footprint in metres. noise3 returns [-1, 1] and its gradient.
inline float fbm(Vec3 p, float freq0, int octaves, float lacunarity, float gain,
                 float footprint, Vec3* grad, uint32_t seed) {
  float sum = 0, amp = 1, f = freq0;
  Vec3 g(0);
  for (int i = 0; i < octaves; ++i) {
    float keep = 1 - smoothstep(0.2f, 0.6f, f * footprint);
    if (keep <= 0) break;                            // later octaves are finer still
    Vec3 d;
    float n = noise3(p * f + Vec3(19.1f * float(i)), d, seed + uint32_t(i));
    sum += keep * amp * n;
    g = g + d * (keep * amp * f);                    // chain rule: the factor f is easy to forget
    amp *= gain;
    f *= lacunarity;
  }
  if (grad) *grad = g;
  return sum;
}
```

- Faded bump octaves become roughness: `α² += 2·0.59·Σ(aᵢfᵢ)²` (amplitude in metres, α the microfacet width).
- Where colour is a nonlinear function of noise (steps, `sin`), widen the transition instead: `smoothstep(e − h, e + h, x)`, `h = |∇x|·w/2`.

### 1.3 Signed distance modelling

Primitives and operators (union `min`, intersection `max`, subtraction `max(a, −b)`, round `d − r`, shell `|d| − t`) follow the catalogue in the reading list. Smooth union with blend width `w`: `h = max(w − |a−b|, 0)/w`, `d = min(a,b) − h²w/4`; material mix `h²/2` toward the farther shape [V].

`Implicit::sdf` must never overestimate distance. What breaks that, and the fix:

| Operation | Effect | Fix |
|---|---|---|
| `min`, `max`, subtraction | still a bound; exact only outside a union | none; do not expect exact offsets afterwards |
| Smooth union | still a bound: partial derivatives lie in [0, 1] and sum to 1 [V]; swells by up to w/4 | none |
| Scale `s` | `f(p/s)·s` | non-uniform: multiply by the smallest scale |
| Displacement `f + A·n(f₀p)` | slope up to `1 + 4·A·f₀` per octave | divide by it; N octaves at `g·L = 1`: `1 + 4·N·A·f₀` |
| Height field `y − h(x,z)` | slope `√(1+S²)`, S the steepest terrain slope | divide by it; measure S on the baked grid |
| Twist or bend, shear γ = rate × largest radius | slope `(γ + √(γ²+4))/2`; the often-quoted `√(1+γ²)` is too small [V] | divide by it |
| Repetition | wrong when cells differ or shapes cross borders | minimum over the 2×2 nearest cells, clamped to half a cell [V: no overestimate in 200,000 tests] |

Holes, rings on steep slopes and banding mean a broken bound. Fix the divisor; more steps only hide it.

```cpp
// pix = tan(vertical fov / 2) / image height: the angular radius of a pixel. Returns t or -1.
template <class F>
inline float sphere_trace(F&& sdf, Vec3 ro, Vec3 rd, float t0, float t1, float pix, int max_steps = 256) {
  float omega = 1.2f, t = t0, prev_r = 0, step = 0;
  for (int i = 0; i < max_steps && t < t1; ++i) {
    float r = std::fabs(sdf(ro + rd * t));
    if (omega > 1 && r + prev_r < step) {   // the two spheres do not touch: a surface may lie between
      t += prev_r - step;                   // back to where a plain step would have landed
      omega = 1; prev_r = step = 0;
      continue;
    }
    if (r < std::max(pix * t, 1e-5f)) return t;   // within a pixel's radius: a hit
    prev_r = r; step = omega * r; t += step;
  }
  return -1;
}
```

Speed-ups, best first: a bounding box per part; the footprint test above, which is also the correct level of detail; over-relaxation (12% fewer evaluations, identical hits, in our test [V]).

**Normals.** Four evaluations: `normalize(Σ kᵢ·f(p + h·kᵢ))`, `kᵢ` = (1,−1,−1), (−1,−1,1), (−1,1,−1), (1,1,1), `h = max(w/2, 1e−4·|p|)` [R for the stencil]. Half a footprint prefilters the normal.

**Shadows and occlusion from the field.** The path tracer already gives true penumbrae and occlusion, so use field tricks for two things only. Preview shadows: `min(k·f/t)` along the march, `k = 1/tan(light angular radius)`: 215 for the sun, 8–32 for a soft source [R]. Material masks: cavity `= 1 − c·Σᵢ(hᵢ − f(p + n·hᵢ))/2ⁱ` over five steps from 1 to 30 cm, and edge curvature `(Σ f(p ± h·eᵢ) − 6f(p))/h²`.

**Trace or mesh.** Trace terrain, repeated or unbounded fields, and shapes whose detail must follow distance. Mesh at build everything static that many rays will hit, and anything instanced. Default mesher: naive surface nets (one vertex per surface-crossing cell, at the mean of its edge crossings), two Newton steps `p −= f·∇f/|∇f|²`, normals from `∇f`. Marching cubes makes more, thinner triangles; dual contouring is only for sharp edges, which bevels (1.6) make rare. Voxel size at most `min(smallest radius/1.5, 1–2 footprints at closest approach)`. Skip blocks where `|f(centre)|` exceeds the half-diagonal, so cost follows area: 12 m² at 5 mm is 0.5 M cells, about 1 M triangles.

### 1.4 Terrain

1. Base height: fractal and ridged mix, longest wavelength λ 4–8 km, warp 0.15 λ. Relief: peak-to-valley `A ≈ 0.29 λ` for 30° mean slopes, `0.09 λ` for 10° hills (`tan θ = 2A/λ`).
2. Bake to a 1024² to 2048² grid (4–8 m cells) and erode there.
3. Derive slope, curvature and flow accumulation maps.
4. At render: bicubic grid plus pointwise detail below the cell size, faded by footprint.

| Erosion | Gives | Settings |
|---|---|---|
| Thermal | scree, softened cliff feet | move half the excess above tan(30–40°); 50–200 passes |
| Droplets | gullies and fans; best result per line of code | 1–2 drops per cell, 30 steps, inertia 0.05, capacity 4, erode 0.3, deposit 0.3, evaporate 0.01, radius 3 cells [R, community defaults] |
| Shallow-water grid | wide valleys, lakes, deltas | 500–3000 steps; heaviest |
| Stream power, `∂h/∂t = U − K·Aᵐ·Sⁿ`, m 0.4–0.5, n 1 | branching valley networks at 10–100 km: what reads as real from the air | implicit solve down the drainage tree, tens of iterations [R] |
| Pointwise erosion filter | branching gullies, no simulation, any resolution | stripes along the local gradient in jittered cells; several octaves, each using the slope left by the last [V] |

Default: droplets, then 50 thermal passes (stream power when we have it), and the filter for detail under the grid.

**Rivers.** Fill pits and accumulate flow A by steepest descent. A river is where A passes a threshold (start at 1–5 km²). Width ∝ A^0.5, depth ∝ A^0.4, meander wavelength 10–14 widths [R]. Carve a U channel; water is flat across it. Filled pits are lakes.

**Cliffs and strata.** Hardness is a 1D noise of `y + tilt·x + warp` (beds 0.3–5 m, tilt 0–20°). Terrace hard beds where slope exceeds 35°: `h′ = Δ(floor(t) + smoothstep(0.5−s, 0.5+s, fract(t)))`, `t = h/Δ`. Overhangs need a 3D noise term.

**Texturing.** Grass and soil below 30–35°; scree 30–40°; rock above 40°; snow above a noisy snowline and below 45–50°; sand on flats by water; greener where A is high. Blend over 3–8° with noise; triplanar on steep faces. Linear albedo: soil 0.13, grass 0.21, sand 0.36, snow 0.81 [V].

**Reading as large.**

1. Aerial perspective is the strongest cue. Contrast left is `exp(−3.912·d/V)`: visibility V of 20 km leaves 38% at 5 km; 50 km leaves 68% [V].
2. No octave gap between kilometres and what the lens resolves.
3. Things of known size: trees 10–30 m, houses 6–10 m, people 1.7 m.
4. Honest slopes: mean under 35°, cliffs the exception.
5. The horizon is `3.57 km·√(eye height in m)` away [V].
6. Haze layers and cloud shadows for depth planes; deep focus (shallow focus reads as a miniature).

### 1.5 Vegetation and rocks

**Trees.** Space colonisation by default [V]: 400–12,000 attraction points in a crown envelope; node spacing D; influence radius 8 D (trees) or 17 D (shrubs); kill distance 2 D (dense) to 20 D (sparse); radii from the tips down by `rⁿ = Σ r_childⁿ`, n 2–3; an optional bias vector for tropism. L-systems for regular plants: branch angle 20–45°, length ratio 0.6–0.9 per order, divergence 137.5° [R].

**Leaves and grass.** Leaves: thin two-sided cards (`thin = true`) of 3–8 cm, base about (0.20, 0.22, 0.08) [V], roughness 0.3–0.5. Grass: a quadratic Bézier ribbon 0.1–0.6 m tall, 3–8 mm wide, tapering to a point, 5–7 segments near and 2–3 far; blades share height, lean and colour within clumps [P].

**Rocks.** Intersect 12–30 random half-spaces around an ellipsoid, round the edges by 2–5% of size, displace by fractal noise of 3–8% of size with ridged cracks. Each halving of size brings 4–6 times as many [P].

**Scattering.** Bridson's Poisson disk: grid cell `r/√2`, 30 tries per active point in the ring `[r, 2r]` [R]; at most `0.70·area/r²` points [R: disk jamming density 0.547]. For varying density, `r(x) = r₀/√density(x)`. Largest species first; each claims a radius. Density is a product of masks: slope, altitude, moisture (flow accumulation), light under canopy, and a clumping noise at 5–20 spacings. Add 5–10% rule-breakers: loners, gaps, the dead and fallen [P].

**Instancing.** Two-level BVH, 5–10 models per species. Per instance: any yaw, lean up to 5°, scale 0.7–1.3, tint ±10%, with 60–70% of the variation shared through a low-frequency noise [P].

### 1.6 Built structures

**Buildings.** A split grammar: footprint → extrude → faces → vertical split (ground floor 4–6 m | floors of 2.7–3.5 m residential or 3.5–4.5 m commercial, repeated | parapet) → horizontal split into bays of 2.5–4 m → bay = wall + window inset 0.1–0.25 m + sill + frame. Repeats fit a whole number: `n = round(length/target)` [P].

**Cities.** Main roads follow a field (grid, radial, contours); blocks of 60–200 m subdivide into lots of 10–30 m; height is a density field times log-normal noise; streets are 10–15 m wall to wall [P].

**Wave function collapse** suits local pattern: facade tiles, pipes, deck plating. Collapse the lowest-entropy cell by weight with the seeded generator, propagate, and restart with the next seed on a contradiction. It has no global plan: the grammar places the big shapes [R].

**Greebles and panel lines.** Three sizes: hull forms, panels at 1/5 to 1/10 of the hull, greebles at 1/50 to 1/100. Panels from recursive splits at 0.3–0.7; gaps 5–15 mm, as deep as wide; per panel roughness ±0.05 and value ±3–5%. Keep 60–70% of the surface calm and cluster detail where function suggests: engines, hatches, edges. The smallest detail sets the scale, so make it human-sized: a hatch, a ladder, a handrail [P].

**Bevels.** A perfectly sharp edge has no area, so no pixel ever sees a normal between its two faces. A bevel sweeps through every normal between them, so some strip of it mirrors the key light or the sky into the lens. That thin bright line separates planes of equal tone and tells the eye the object was made. Real radii: machined metal 0.2–0.5 mm, moulded plastic and furniture 1–3 mm, concrete, stone and folded sheet 5–20 mm [P]. In a field: `box(p, b − r) − r`. On a mesh: a 2–3 segment chamfer. Use `max(real radius, 0.75 footprints at shot distance)` so the highlight survives sampling.

### 1.7 Procedural materials

Limits [V]: non-metal base colour within 0.02–0.87 linear (sRGB 40–240). Charcoal is 0.02, fresh snow 0.81; the stricter common rule is sRGB 50–240. Metals: base 0.4–1.0 (sRGB 170–255), `metallic` exactly 1. Rust, paint and dirt on metal are non-metals. Dielectric reflectance is 2–5% (`specular` 0.25–0.6; water 0.25, skin 0.35).

| Material | Base colour, linear | Roughness | Recipe |
|---|---|---|---|
| Raw wood | (0.24, 0.11, 0.045) ±30% [V] | 0.5–0.8 | rings every 2–8 mm of radius, warped, one sharp dark edge each; fibres stretched 20–50:1; varnish is `clearcoat` 1 |
| Rock | 0.15–0.45; brick (0.30, 0.21, 0.18) [V] | 0.7–0.95 | value ±15% at three scales; cracks darker and rougher |
| Polished marble | 0.6–0.8, veins 0.2–0.4 | 0.05–0.2 | `sin` plus turbulence |
| Concrete | (0.53, 0.52, 0.50) [V] | 0.6–0.9 | cloudy ±8% at 0.5–2 m; pores 1–5 mm; form lines; streaks below edges |
| Metal | iron (0.56, 0.57, 0.58), aluminium (0.91, 0.92, 0.92), copper (0.95, 0.64, 0.54), gold (1.0, 0.77, 0.34) [V] | polished 0.05–0.15; cast 0.5–0.7 | plain |
| Brushed, scratched | as metal | 0.25–0.45; +0.1–0.2 in scratches | noise stretched 100:1 along the brush; scratches are thinner than a pixel, so roughness only |
| Rust, patina | rust (0.25, 0.08, 0.03); copper patina (0.2, 0.45, 0.38); both non-metal | 0.7–0.95 | grows from edges, cavities, fasteners; streaks downward |
| Plastic | any hue, 0.03–0.8 | gloss 0.05–0.25; matte 0.4–0.6 | scuffs whiten and roughen |
| Car paint | flake coat: `metallic` 0.5–1, roughness 0.3–0.5 | coat 0.03–0.08 | `clearcoat` 1; flakes are 20–100 µm, so sparkle only in close-up |
| Fabric | 0.03–0.7 | 0.7–1.0, `sheen` 0.3–1 | threads at 0.2–1 mm; below a pixel, sheen only |
| Glass | white, `transmission` 1 | 0–0.03; smudges 0.15–0.35 | dirt changes roughness, not colour |
| Wet surface | porous base × 0.5–0.7, more saturated | 0.05–0.1 where water stands | puddles in low places; 2% reflectance [R] |
| Skin, approximate | (0.7, 0.5, 0.4) to (0.2, 0.1, 0.07) | 0.35–0.55 | no subsurface in the kit: keep people small in frame |

Untagged rows are [P].

**Layering, bottom to top.** (1) Base material. (2) Manufacturing pattern: grain, brushing, weave. (3) Damage: dents, chips, scratches, exposing what is beneath. (4) Ageing: rust, patina, bleaching. (5) Deposits: dust, dirt, water. (6) Contact: fingerprints, wipes, scuffs, which remove dust.

Masks come from geometry, never noise alone. Edge wear is convex curvature times noise. Dirt is cavity plus height above ground under 0.5 m. Dust is up-facing (`n.y > 0.3`) and sheltered: (0.35, 0.31, 0.26), roughness 0.85. Streaks run down from ledges. Fingerprints change roughness only (+0.1–0.25): ridges 0.45 mm apart in 15–20 mm ovals where hands go [P].

### 1.8 Skies

**Decision.** Implement the precomputed physical atmosphere in Hillaire's form behind `Sky::Custom`. Keep the analytic `turbidity` model as a midday placeholder.

Constants [V]: ground radius 6360 km, top 6460 km, ground albedo 0.3. Sea level, 10⁻⁶ m⁻¹ for (R, G, B):

| Component | Coefficients | Density at height h |
|---|---|---|
| Rayleigh scattering | 5.802, 13.558, 33.1 | `exp(−h/8 km)` |
| Mie scattering 3.996, absorption 4.40 | same for R, G, B | `exp(−h/1.2 km)`, phase g = 0.8 |
| Ozone absorption | 0.650, 1.881, 0.085 | `max(0, 1 − \|h − 25 km\|/15 km)` |

Scale heights are the standard assignment [R]; the summary I read had them swapped.

- Tables [V]: transmittance 256×64, 40 steps, built once. Multiple scattering 32×32, 20 steps over 64 directions, `ψ = L₂/(1 − f_ms)`, built once. Sky view 200×100, 30 steps, per frame, latitude mapped as `v = 0.5 + 0.5·sign(l)·√(|l|/(π/2))` to pack texels at the horizon.
- Aerial perspective: 16–32 steps along each camera ray with the same tables.
- Sun disc: angular radius 0.267°, solid angle 6.8×10⁻⁵ sr [V]. Draw it separately, times transmittance; light the scene with a directional light of that size and colour.
- Haze: scale both Mie values by m. Visibility is `3.912/(8.4×10⁻⁶·m + 13.6×10⁻⁶)` metres: m = 1 is 180 km, 8 is 50 km, 22 is 20 km [V].
- A clear sky supplies 10–20% of the horizontal light [P].

**Sunset and twilight.** Sun colour is `exp(−τ·airmass)`, Rayleigh zenith τ = (0.046, 0.108, 0.265). Airmass 5.6 at 10° gives (0.77, 0.55, 0.23); 38 at the horizon gives (0.17, 0.016, 0.00004) before haze and ozone [V]. Ozone keeps the twilight zenith blue [R]. With the sun below the horizon a spherical model with the planet's shadow still lights the upper air and makes the dark and pink bands opposite the sun. Civil twilight ends at −6°, astronomical at −18°.

**Night.** Moonlight is sunlight about 400,000 times weaker: drive the same model from the moon. Stars are hashed points, each magnitude 2.512 times fainter and about three times more numerous, some 9,000 down to magnitude 6.5. Real moonlight is not blue; expose two to three stops under and cool the grade [all R].

### 1.9 Clouds, fog and smoke

**Density.** Layer 1500–4000 m. A low-frequency 2D weather map carries coverage and type (0 stratus, 0.5 stratocumulus, 1 cumulus). Base shape: a tiling 128³ grid of Perlin–Worley noise, `remap(perlin, 1 − worley, 1, 0, 1)`, with three Worley octaves. Detail: a 32³ grid of three Worley octaves [V]. Tile the base every 4–8 km, the detail at an eighth of that [P]. Bake both.

```cpp
// base, detail: baked noises in [0, 1]. h: 0 at the bottom of the layer, 1 at the top.
inline float cloud_density(float base, float detail, float h, float coverage, float type) {
  float bottom = remap_clamped(h, 0.0f, 0.1f, 0.0f, 1.0f);
  float top = remap_clamped(h, lerp(0.2f, 0.6f, type), lerp(0.3f, 1.0f, type), 1.0f, 0.0f);
  float d = remap_clamped(base * bottom * top, 1 - coverage, 1.0f, 0.0f, 1.0f) * coverage;
  float erode = 0.2f * lerp(detail, 1 - detail, saturate(h * 10));   // wisps below, billows above
  return remap_clamped(d, erode, 1.0f, 0.0f, 1.0f);                  // times 0.03 to 0.1 per metre
}
```

Stratus profile [V]; cumulus profile and erosion constants [R, P]. We remap from `1 − coverage` so that more coverage means more cloud.

**Light.**

- Real extinction is `3·LWC/(2ρ·r)`: 0.02–0.15 m⁻¹ (0.045 for 0.3 g/m³ of 10 µm droplets), albedo above 0.99 [V]. One kilometre of cloud has optical depth 45, so nearly all of a cloud's brightness is multiple scattering.
- March 64 steps looking up, 128 toward the horizon [V]. Jitter the start per sample. Integrate each step as `S(1 − e^(−σΔ))/σ`. Stop below transmittance 0.01.
- Sun shadowing: 6 samples in a widening cone plus one far sample [V]; on a CPU, better to bake optical depth toward the sun into a grid once per frame.
- Multiple scattering: `L = Σᵢ bⁱ·σ_s·L_sun·p(θ, cⁱg)·exp(−aⁱτ)`, a = b = c = 0.5; published default 8 octaves [V], 3–4 usually suffice [P]. One-line fallback: `max(e^(−τ), 0.7·e^(−0.25τ))` [V].
- Phase: Henyey–Greenstein g = 0.6 at midday, `max(HG(g), s·HG(0.99 − spread))` for a silver lining [V]. Better, the fitted droplet function `(1 − w)·HG(g₁) + w·Draine(g₂, α)`, with `Draine = HG(g)·(1 + α cos²θ)/(1 + α(1 + 2g²)/3)` and, for diameter d of 5–50 µm [V]:
  `g₁ = exp(−0.0990567/(d − 1.67154))`, `g₂ = exp(−2.20679/(d + 3.91029) − 0.428934)`, `α = exp(3.62489 − 8.29288/(d + 5.52825))`, `w = exp(−0.599085/(d − 0.641583) − 0.665888)`.
  Cloud, d = 20: 0.9946, 0.594, 27.1, 0.498. Fog, d = 10: 0.9882, 0.556, 22.0, 0.482.
- Hero `Volume` objects: delta tracking against `density_max`, ratio tracking for shadow rays. Cost follows `σ_max × length`, so keep local maxima on a 16³–32³ grid.

**Fog.** `σ = 3.912/V` [V]: haze of 20 km is 2×10⁻⁴ m⁻¹, mist of 1 km 0.004, fog of 200 m 0.02, dense fog of 50 m 0.08. Scale height H: 10–100 m for ground fog (`Fog::height_falloff = 1/H`), 1.2 km for haze. Optical depth along a ray from height `o_y` with vertical direction `d_y` is exact: `τ = σ₀·e^(−(o_y − y₀)/H)·t·(1 − e^(−a))/a`, `a = d_y·t/H`; use `1 − a/2` when |a| is tiny [V]. Albedo near 1.

**Smoke.** Albedo 0.2–0.4 for soot, 0.7–0.9 for steam; g 0.3–0.6 [P]. A plume widens about 0.12 m per metre of rise [R]. Density from `fluid.h` or advected noise. Evolve by moving the lookup, never by re-seeding.

### 1.10 Water surfaces without simulation

For wave i with unit direction `Dᵢ`, `kᵢ = 2π/λᵢ` and steepness `sᵢ = kᵢ × amplitude` [V: normal matches finite differences]:

```text
θᵢ = kᵢ (Dᵢ · x₀) − ωᵢ t + φᵢ          ωᵢ = √(g kᵢ tanh(kᵢ depth))   (deep water: √(g kᵢ))
x  = x₀ − Σ (sᵢ/kᵢ) Dᵢ sin θᵢ          y  = Σ (sᵢ/kᵢ) cos θᵢ
cxx = Σ sᵢ Dx² cos θᵢ   czz = Σ sᵢ Dz² cos θᵢ   cxz = Σ sᵢ Dx Dz cos θᵢ
sx  = Σ sᵢ Dx sin θᵢ    sz  = Σ sᵢ Dz sin θᵢ
J = (1 − cxx)(1 − czz) − cxz²          normal ∝ (sx(1 − czz) + sz·cxz,  J,  sz(1 − cxx) + sx·cxz)
```

- Keep `Σ sᵢ ≤ 0.8`; above 1 the surface can loop through itself. Calm 0.2–0.4, choppy 0.6–0.8.
- 8–12 waves, wavelengths in a geometric series of ratio 1.6–1.9, equal steepness, random phases; directions within ±30° of the wind for long waves, ±60–90° for short.
- Open sea under wind U: significant height about `0.21·U²/g`, dominant wavelength about `8.2·U²/g`; 10 m/s gives 2.1 m and 83 m [R]. A lake has a tenth.
- Speed is fixed by wavelength: 10 m waves have a 2.5 s period and travel at 3.95 m/s; 60 m waves 6.2 s and 9.7 m/s [V]. A wrong speed is the commonest giveaway.

**Capillary detail.** Waves shorter than two footprints go into the normal (12–20 more waves or 4D noise), with `ω² = gk + 7.4×10⁻⁵k³` below 1.7 cm [V]. What the normal cannot resolve goes into roughness: `α² += ½Σsᵢ²` [V]. Far ocean tends to `α² ≈ 0.003 + 0.00512·U` [R]: α 0.17 at 5 m/s, 0.23 at 10.

**Material.** IOR 1.33 (`specular` 0.25); `transmission_color` (0.71, 0.945, 0.99) per metre for pure water [R], greener and murkier near coasts.

**Foam.** Mask where J < 0.4–0.6, the pinched crests. For lingering foam take the maximum of the mask at `t − 0.7k` seconds, k = 0..4, with falling weight: no state. Coverage is about 1% at 10 m/s and 4% at 15 [R]. Foam is diffuse 0.7–0.9, broken up by Worley cells.

**Shore.** With depth d from the terrain, speed falls to `√(g·d)`, so wavelength shortens while the period holds. Crests turn parallel to the beach: drive phase from distance to shore. Height grows as `d^(−1/4)`; the wave breaks near `0.78·d` [R]. Add foam bands over the last 0.5 m of depth and a darker, glossier wet-sand strip.

### 1.11 Level of detail and anti-aliasing in animation

1. Band-limit first, then sample. Extra samples turn frequencies above the pixel rate into noise that changes every frame; a denoiser cannot tell that from detail.
2. Patterns: octave fade, widened thresholds, analytic box filters for stripes and checks.
3. Normals: half-footprint stencil; lost slope variance σ² becomes roughness, `α² += 2σ²`.
4. Fields: the cone test; drop detail octaves whose amplitude is under half the pixel radius.
5. Thin things (wires, blades, panel gaps): never thinner than a footprint. Widen, and scale opacity or contrast by true width over drawn width.
6. Crowds: stochastic pruning. Keep an instance while its fixed hash is below λ(distance), scale survivors' area by 1/λ, pull contrast toward the mean, ramp λ smoothly [R].
7. Secondary rays: grow the footprint with distance and bounce roughness.
8. Sampling seeds differ per frame (`rng_for(seed, frame, pixel, sample)`); world seeds never do.
9. Test with a 48-frame push-in. Watch distant terrain, water glitter and bevel highlights for sizzle.

### 1.12 Composition: keeping a generated scene from looking generated

All craft rules [P].

1. **Three sizes of form**: by area about 60–70% large, 20–30% medium, 5–10% small. Judge at thumbnail size.
2. **Uneven density.** Multiply every scatter by a low-frequency mask that reaches zero over a third of the area. The eye needs rest.
3. **Neither uniform random nor grid.** Poisson spacing for the minimum distance, clumping noise for grouping.
4. **Heavy-tailed sizes.** Many small, few large.
5. **Correlated variation.** Neighbours share most of their colour, height and lean.
6. **Every mask has a cause.** Moss on the wet side, dust on top, wear where hands and feet go, rust below fasteners, debris under cliffs, paths between places people would go.
7. **No visible period.** Five or more variants per instanced class.
8. **Imperfection budget.** Position jitter 2–5% of spacing, rotation 1–3°, value ±5–10%, roughness ±0.05–0.1, and one deliberate exception per shot: something broken, missing or leaning.
9. **Author the large, generate the small.** Write by hand the three to five things the shot is about; let procedures fill in under masks.
10. **Shop for seeds.** Render a contact sheet of 8–16 and choose.

## 2. Why

- **Gain and lacunarity.** Quilez derives `g = 2^−H`, relates H = 1 to the roughly −9 dB per octave of mountain profiles, and recommends detuning and rotation ([fBm](https://iquilezles.org/articles/fbm)). The derivative-damped sum and the value-noise derivative are in his [derivatives article](https://iquilezles.org/articles/morenoise).
- **Footprint filtering.** Gradient noise is not band-limited, which forces a choice between aliasing and lost detail ([wavelet noise](https://graphics.pixar.com/library/WaveletNoise/paper.pdf)); fading octaves is the standard cheap answer ([survey](https://diglib.eg.org/handle/10.2312/CGF.v29i8pp2579-2600), [band-limiting](https://iquilezles.org/articles/bandlimiting/)). Variance to roughness follows [Toksvig](https://developer.download.nvidia.com/whitepapers/2006/Mipmapping_Normal_Maps.pdf) and [Kaplanyan et al.](https://research.nvidia.com/sites/default/files/pubs/2016-06_Filtering-Distributions-of/NDFFiltering.pdf); secondary-ray footprints follow [ray cones](https://media.contentapi.ea.com/content/dam/ea/seed/presentations/2019-ray-tracing-gems-chapter-20-akenine-moller-et-al.pdf).
- **Field bounds.** Over-relaxation with a fallback and pixel-radius termination come from [enhanced sphere tracing](https://www.lgdv.tf.fau.de/publications/enhanced-sphere-tracing/) [R]. The polynomial smooth minimum never exceeds `min` ([smooth minimum](https://iquilezles.org/articles/smin)); repetition needs neighbour checks ([repetition](https://iquilezles.org/articles/sdfrepetition)).
- **Erosion.** The 2026 [erosion filter](https://blog.runevision.com/2026/03/) builds on Clay John (2018) and Fewes (2023). It evaluates each point independently, which suits a kit where any frame is computed alone. Stream power gives large-scale drainage ([Cordonnier 2016](https://www.cs.purdue.edu/homes/bbenes/papers/Cordonier16CGF.pdf), [Schott 2023](https://h-schott.github.io/publications/uplift/publi_uplift.html), [multi-scale 2024](https://h-schott.github.io/publications/mserosion/publi_mserosion.html)); survey in [Galin 2019](https://www.cs.purdue.edu/homes/bbenes/papers/Galin19CGF.pdf).
- **Trees.** [Runions et al.](https://www.algorithmicbotany.org/papers/colonization.egwnp2007.pdf).
- **Material ranges.** Measured tables from [Unreal](https://dev.epicgames.com/documentation/en-us/unreal-engine/physically-based-materials-in-unreal-engine) and [Filament](https://google.github.io/filament/notes/material_properties.html). Wet darkening: [Jensen et al.](https://groups.csail.mit.edu/graphics/pubs/wet_materials_egwr99.pdf).
- **Sky.** Against measured sky radiance, [Bruneton's evaluation](https://www.arxiv.org/pdf/1612.04336) reports relative errors of 9–11% for precomputed physical models, 40–43% for Hosek–Wilkie and 83–92% for Preetham, which overestimates about twofold. Sunrise and sunset were not measured. [Hillaire 2020](https://diglib.eg.org/handle/10.1111/cgf14050) keeps the physics with small tables and no data file; its stated limits are isotropic scattering beyond second order and no cloud or mountain shadows in the tables. The [Prague model](https://cgg.mff.cuni.cz/publications/skymodel-2021/) covers post-sunset skies and altitude but needs a fitted data file.
- **Clouds.** Shape, profiles, step counts and the cheap energy term: Schneider [2015](https://www.advances.realtimerendering.com/s2015/The%20Real-time%20Volumetric%20Cloudscapes%20of%20Horizon%20-%20Zero%20Dawn%20-%20ARTR.pdf) and [2017](https://advances.realtimerendering.com/s2017/Nubis%20-%20Authoring%20Realtime%20Volumetric%20Cloudscapes%20with%20the%20Decima%20Engine%20-%20Final%20.pdf). Octave approximation: [Oz](https://fpsunflower.github.io/ckulla/data/oz_volumes.pdf). Droplet phase: [Jendersie and d'Eon](https://research.nvidia.com/labs/rtr/approximate-mie/). Tracking: [Novák et al.](https://cs.dartmouth.edu/wjarosz/publications/novak18monte.html).
- **Water.** [Tessendorf](https://jtessen.people.clemson.edu/reports/papers_files/coursenotes2004.pdf) and [GPU Gems](https://developer.nvidia.com/gpugems/gpugems/part-i-natural-effects/chapter-1-effective-water-simulation-physical-models) for trochoidal sums and fold-based foam [R]; [Bruneton et al.](https://hal.archives-ouvertes.fr/inria-00443630v3) for geometry-to-roughness; [Cox–Munk](https://oceanopticsbook.info/view/surfaces/cox-munk-sea-surface-slope-statistics) for slopes.
- **Pruning.** [Stochastic simplification](https://graphics.pixar.com/library/StochasticSimplification/paper.pdf).

## 3. Reference implementations and reading

| Source | Use | Licence |
|---|---|---|
| [Quilez articles](https://iquilezles.org/articles/), [distance functions](https://iquilezles.org/articles/distfunctions), [warping](https://iquilezles.org/articles/warp) | primitives, operators, shadows, normals | not checked: rewrite, do not copy |
| [Perlin's reference noise](https://cs.nyu.edu/~perlin/noise/), [Gustavson on simplex](https://cgvr.cs.uni-bremen.de/teaching/cg_literatur/simplexnoise.pdf), [Musgrave on terrain](https://klasses.cs.uchicago.edu/archive/2015/fall/23700-1/final-project/MusgraveTerrain00.pdf) | noise bases, ridged multifractals | not checked |
| [Erosion filter](https://blog.runevision.com/2026/03/) | pointwise erosion | MPL-2.0 [V]: do not paste into the kit |
| [Stream power erosion code](https://github.com/H-Schott/StreamPowerErosion), [dual contouring](https://www.cs.wustl.edu/~taoju/research/dualContour.pdf) | large-scale erosion; sharp-feature meshing | not checked; paper |
| [Algorithmic Beauty of Plants](https://algorithmicbotany.org/papers/abop/abop.pdf), [Weber and Penn](https://courses.cs.duke.edu/fall02/cps124/resources/p119-weber.pdf) | L-systems, parametric trees | book, paper |
| [Bridson](https://www.cs.ubc.ca/~rbridson/docs/bridson-siggraph07-poissondisk.pdf), [plant ecosystems](https://graphics.stanford.edu/papers/ecosys/), [procedural placement](https://www.guerrilla-games.com/read/gpu-based-procedural-placement-in-horizon-zero-dawn) | scattering | papers, talk |
| [Modeling of buildings](https://history.siggraph.org/?p=113547), [street modeling](https://www.sci.utah.edu/~chengu/street_sig08/street_project.htm), [WaveFunctionCollapse](https://github.com/mxgmn/WaveFunctionCollapse) | structures | papers; MIT [R] |
| [OpenPBR](https://academysoftwarefoundation.github.io/OpenPBR), [2025 notes](https://arxiv.org/pdf/2512.23696) | layer order for coat, fuzz, base | Apache-2.0 [R] |
| [Precomputed atmospheric scattering](https://ebruneton.github.io/precomputed_atmospheric_scattering), [Hosek–Wilkie](https://cgg.mff.cuni.cz/projects/SkylightModelling/), [night sky](https://graphics.ucsd.edu/~henrik/papers/nightsky/) | sky references | BSD-3 [R]; paper |
| [Nubis evolved](https://www.guerrilla-games.com/read/nubis-evolved), [Nubis cubed](https://www.guerrilla-games.com/read/nubis-cubed), [Frostbite clouds](https://media.contentapi.ea.com/content/dam/eacom/frostbite/files/s2016_pbs_frostbite_sky_clouds.pdf) | later cloud work | talks, not read |

## 4. Open questions and traps

- **Unverified numbers.** Everything tagged [R]: droplet defaults, stream-power exponents, ridged constants, Cox–Munk, whitecap coverage, wave heights, night-sky figures. Test each before it becomes a default. The Prague model's data size and licence were not confirmed.
- **Octave fade range.** 0.2–0.6 cycles per pixel is a starting point. Tune on a push-in: lower if it sizzles, higher if it blurs early.
- **Slope divisors are worst-case** and cost steps. A measured bound per terrain tile is the cheap win; segment tracing with local bounds ([Galin 2020](https://diglib.eg.org/handle/10.1111/cgf13951)) and [Lipschitz pruning](https://diglib.eg.org/handle/10.1111/cgf70057) (2025, not read) are the published routes.
- **Cloud energy.** The octave sum does not conserve energy: its weights sum toward 2. Compare one frame with a brute-force path trace of the same density before fixing the look.
- **Twilight.** No source here validates any model with the sun below the horizon. Judge against photographs.
- **Erosion filter** gullies do not join into rivers. Rivers come from the grid.
- **Common mistakes.** Metallic rust. Unbevelled boxes. Uniform random scatter. Wave speeds that ignore wavelength. Fixing aliasing with more samples. World-space noise on moving objects. Displacement without the slope divisor.
- **Not covered.** Subsurface scattering, spectral skies, breaking waves.
