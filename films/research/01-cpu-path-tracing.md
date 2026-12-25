# CPU path tracing for film frames in C++17

Research note, 25 December 2026. Scope: `render.h`, a path tracer written from scratch for 4 CPU
cores, 8 to 64 samples per pixel (spp), followed by a denoiser.

Evidence tags used below:

- **[measured]**: timed today on this machine (Intel Xeon at 2.1 GHz, 4 virtual cores, AVX2 and
  AVX-512, `g++ -O3 -march=native`) with a throwaway benchmark of our own.
- **[checked]**: formula or snippet run numerically today against quadrature or an exact value.
- **[unverified]**: from memory. The shared web-fetch budget ran out early, so the source could not
  be opened this session. Check before relying on an exact constant.

Everything else was read in the linked source today.

## 1. What to do

### 1.1 Defaults at a glance

| Decision | Default | Range |
|---|---|---|
| BVH build | Binned SAH, 8 bins, all 3 axes, traversal cost 1, triangle cost 1, leaves of at most 4 | 8 to 16 bins |
| BVH layout | Build 2-wide, collapse to 8-wide for AVX2; keep the 2-wide tree as the portable fallback | 4-wide on NEON |
| Triangle test | Watertight (Woop, Benthin, Wald), double-precision fallback on a zero edge value | |
| Ray origins | Hit point from barycentrics, then an integer offset along the geometric normal | |
| Sampler | Hash-based Owen-scrambled Sobol in 2D pairs, seeded per pixel and per frame | spp a power of two |
| Direct light | One light sample and one BSDF sample per vertex, power heuristic | 1 to 4 light samples at the first hit |
| Specular | GGX, height-correlated Smith, spherical-cap visible-normal sampling, α = roughness² | α ≥ 0.001 |
| Energy compensation | Scale the lobe using a 32×32 albedo table built at start-up | |
| Path length | 6 bounces outdoors, 8 to 12 for interiors and glass | |
| Russian roulette | From bounce 3, survive with p = clamp(max component of throughput, 0.05, 1) | |
| Clamp | Indirect contributions at 10 (white = 1), direct unclamped | 3 to 30 |
| Regularisation | On: after the first non-delta bounce, α < 0.3 becomes clamp(2α, 0.1, 0.3) | |
| Fog | Closed form for uniform and height fog; delta and ratio tracking for 3D density | |
| Shutter and lens | One time and one lens point per camera path, 180° shutter | |
| Adaptive sampling | Rounds of 8, 16, 32, 64 spp; stop a pixel when half-buffer error < 0.01 | 0.005 to 0.03 |
| Pixel filter | Gaussian, σ = 0.5 px, cut at 1.5 px, by filter importance sampling | |

### 1.2 Acceleration structure

**Build.** For each node, bin triangle centroids into 8 bins per axis, grow each bin's box with
whole triangle boxes, sweep, and take the cheapest of the 21 candidate planes:

`cost = C_t + C_i · (N_L·A_L + N_R·A_R) / A_parent`, with A the box surface area and C_t = C_i = 1.

Make a leaf when N ≤ 4 and the leaf cost `C_i·N` is no worse. If all centroids coincide, split at
the median index until N ≤ 8.

**Layout.** Use a 32-byte node, `float lo[3]; uint32_t leftFirst; float hi[3]; uint32_t count;`,
with the two children adjacent, and copy triangles into leaf order so leaves index them directly.
Then collapse: replace the largest-area interior child by its two children until a node has 8.
Store 8-wide nodes as structure of arrays (six `float[8]`, `uint32_t child[8]`, a `valid` bit
mask; 256 bytes).

**Traversal.** Test all children at once, AND the result with `valid`, push hit children with
their entry distance so the nearest ends on top, and on pop skip entries whose distance is not
below the current hit. Shadow rays get their own loop that returns at the first hit and does not
sort.

**Speed on this machine [measured]**, trace only, one thread, million rays per second. The scene
is a terrain plus 64 spheres; the wide trees still test triangles one at a time.

| Rays | 2-wide scalar | 4-wide SSE | 8-wide AVX2 |
|---|---|---|---|
| Camera rays, 192k triangles | 3.65 | 3.89 | 4.53 |
| First diffuse bounce, 192k | 1.12 | 1.80 | 2.04 |
| Second bounce, 192k | 0.89 | 1.11 | 1.39 |
| Shadow rays from bounce points, 192k | 1.52 | 1.77 | 2.05 |
| First diffuse bounce, 1.11M triangles | 0.64 | 1.09 | 1.32 |
| 4 threads together, first bounce, 192k | 1.97 | 4.19 | 4.47 |
| 4 threads together, first bounce, 1.11M | 1.30 | 2.06 | 3.06 |

Use these as targets: about 1 million incoherent rays per second per thread for a scalar tracer
and about 2 for a SIMD one. A tracer at half of this has a bug: unordered traversal, an index
indirection in leaves, or no distance check on pop.

The four-thread rows are a lower bound. Other jobs were running on the machine (load average
above 1), and four threads gave only 1.8 to 2.3 times one thread. A repeat under heavy load
(load average 7 to 9) fell to 0.5 to 1.3 in total. Scaling on an idle machine was not measured.
Plan with an all-thread figure timed on the day, never with four times one core.

Other build facts [measured]: 8, 16 and 32 bins gave SAH costs of 39.84, 39.45 and 39.18 and the
same trace speed within noise, while one-thread build speed fell from 1.88 to 1.40 million
triangles per second. 192k triangles build in 0.10 s and 1.11M in 0.73 s, so rebuild a changed
mesh rather than writing a refit path.

**Instancing and motion.** Two levels: one tree per mesh, rebuilt only when `Mesh::version`
changes, and a top tree over objects rebuilt every frame. Each ray carries a time. At an object,
interpolate its transform between shutter open and close (translation and scale linearly, rotation
by slerp), move the ray into object space, and do not renormalise the direction, so `t` stays
valid. Bound a moving object by the union of its transformed box at open, close and steps of at
most 15° of rotation, padded by 1% of its radius. For a deforming mesh keep both vertex sets, let
every box bound both, and interpolate vertices at the ray's time.

**What the reference projects do.**

| Project | Build | Tree |
|---|---|---|
| Embree 4 | Binned SAH, spatial splits at high quality, Morton codes for fast builds | 4-wide (SSE, NEON) and 8-wide (AVX2), triangles in packets of 4 inside leaves; a "robust" mode uses the Woop test |
| PBRT-v4 | SAH with 12 buckets, traversal cost half a primitive test, up to 4 primitives per leaf [unverified] | 2-wide, 32-byte nodes in depth-first order; near child picked from the ray sign on the split axis; separate any-hit query |
| Cycles | Embree on CPU by default, its own 2-wide tree otherwise [unverified] | Watertight triangle test |
| tinybvh 1.9.0 | Binned SAH (plain, AVX, NEON), spatial splits, reinsertion optimiser | 32-byte 2-wide; `BVH4_CPU`, which its README calls the fastest on CPU; `BVH8_CPU` kept "for reference"; compressed 8-wide for GPU |

### 1.3 Robustness

**Watertight triangles.** Precompute a shear per ray, then test in 2D with edge functions. In our
benchmark this cost the same as Möller–Trumbore within noise [measured].

```cpp
struct RayShear { int kx, ky, kz; float sx, sy, sz; };            // once per ray
inline RayShear shear_of(Vec3 d) {
    float c[3] = {d.x, d.y, d.z}, a[3] = {std::fabs(d.x), std::fabs(d.y), std::fabs(d.z)};
    int kz = a[0] > a[1] ? (a[0] > a[2] ? 0 : 2) : (a[1] > a[2] ? 1 : 2);
    int kx = (kz + 1) % 3, ky = (kx + 1) % 3;
    if (c[kz] < 0) std::swap(kx, ky);                              // keeps the winding
    return {kx, ky, kz, c[kx] / c[kz], c[ky] / c[kz], 1.0f / c[kz]};
}
// a, b, c: the vertices minus the ray origin. Returns t, or -1 for a miss.
inline float hit_tri(const RayShear& r, const float* a, const float* b, const float* c,
                     float tmax, float& u, float& v, float& w) {
    float ax = a[r.kx] - r.sx * a[r.kz], ay = a[r.ky] - r.sy * a[r.kz];
    float bx = b[r.kx] - r.sx * b[r.kz], by = b[r.ky] - r.sy * b[r.kz];
    float cx = c[r.kx] - r.sx * c[r.kz], cy = c[r.ky] - r.sy * c[r.kz];
    u = cx * by - cy * bx; v = ax * cy - ay * cx; w = bx * ay - by * ax;
    if (u == 0 || v == 0 || w == 0) {                              // on an edge: redo in double
        u = float(double(cx) * by - double(cy) * bx);
        v = float(double(ax) * cy - double(ay) * cx);
        w = float(double(bx) * ay - double(by) * ax);
    }
    if ((u < 0 || v < 0 || w < 0) && (u > 0 || v > 0 || w > 0)) return -1;
    float det = u + v + w;
    if (det == 0) return -1;
    float t = (u * a[r.kz] + v * b[r.kz] + w * c[r.kz]) * r.sz / det;
    if (!(t > 0 && t < tmax)) return -1;
    u /= det; v /= det; w /= det;                                  // hit = u*A + v*B + w*C
    return t;
}
```

**Self-intersection at every scale.** Compute the hit point from barycentrics, never from
`o + t·d`. Flip the geometric normal to the side the new ray leaves on, then offset each coordinate
by a number of float steps (the Wächter–Binder method). Use `tmin = 0`. Constants are from memory
and matched only by a quoted-string search today [unverified].

```cpp
inline float nudge(float p, float n) {
    if (std::fabs(p) < 1.0f / 32.0f) return p + n * (1.0f / 65536.0f);   // near the origin
    int32_t i; std::memcpy(&i, &p, 4);
    i += (p < 0 ? -1 : 1) * int32_t(256.0f * n);                          // move by float steps
    std::memcpy(&p, &i, 4); return p;
}
inline Vec3 offset_origin(Vec3 p, Vec3 ng) { return {nudge(p.x, ng.x), nudge(p.y, ng.y), nudge(p.z, ng.z)}; }
```

**NaN and infinity guards.**

- Before adding a sample to the film: if any channel is not finite or is negative, drop the sample
  and count it. Report the count per frame; the target is zero.
- End a path when a pdf is not finite or is below 1e-8. Never divide first and test afterwards.
- Do not compile with `-ffast-math`; it removes `std::isfinite`.
- Write the slab test as `tn = max(tn, min(t1, t2)); tf = min(tf, max(t1, t2))` so a NaN from
  `0·∞` drops out.
- Drop zero-area triangles at load.
- Empty slots in a wide node need the `valid` mask. An inverted box does not miss under the
  min/max slab test; ours recursed until it crashed [measured].

### 1.4 Sampler

Use Owen-scrambled Sobol points generated by hashing. It needs no tables, about 25 lines, and gave
5.7 times lower error than random numbers at 16 samples and 13.4 times lower at 64 on a smooth 2D
test [checked]. Skip PMJ02: it needs generated tables and is no better. Treat blue-noise
distribution of error across the screen as a later upgrade (section 4).

```cpp
inline uint32_t rev32(uint32_t x) {
    x = (x >> 16) | (x << 16);
    x = ((x & 0x00ff00ffu) << 8) | ((x & 0xff00ff00u) >> 8);
    x = ((x & 0x0f0f0f0fu) << 4) | ((x & 0xf0f0f0f0u) >> 4);
    x = ((x & 0x33333333u) << 2) | ((x & 0xccccccccu) >> 2);
    return ((x & 0x55555555u) << 1) | ((x & 0xaaaaaaaau) >> 1);
}
inline uint32_t lk_hash(uint32_t x, uint32_t seed) {               // Laine-Karras permutation
    x += seed; x ^= x * 0x6c50b47cu; x ^= x * 0xb82f1e52u;
    x ^= x * 0xc7afe638u; x ^= x * 0x8d22f6e6u; return x;
}
inline uint32_t owen(uint32_t x, uint32_t seed) { return rev32(lk_hash(rev32(x), seed)); }
inline uint32_t sobol_dim1(uint32_t i) {                            // second Sobol dimension
    uint32_t r = 0;
    for (uint32_t v = 0x80000000u; i; i >>= 1, v ^= v >> 1) if (i & 1) r ^= v;
    return r;
}
// index: sample number in the pixel. dim: which 2D decision. seed: hash4(film, frame, pixel).
inline Vec2 sample2d(uint32_t index, uint32_t dim, uint32_t seed) {
    uint32_t s = hash4(seed, dim);
    uint32_t i = owen(index, s);                                    // reorder per decision
    uint32_t x = owen(rev32(i), hash4(s, 1));                       // first Sobol dimension
    uint32_t y = owen(sobol_dim1(i), hash4(s, 2));
    return {(x >> 8) * 0x1p-24f, (y >> 8) * 0x1p-24f};              // in [0, 1), never 1
}
```

Rules:

- Give each decision a fixed `dim`: 0 pixel filter, 1 lens, 2 time, then four per bounce (lobe
  choice and roulette, BSDF direction, light choice, light position).
- Use 8, 16, 32 or 64 samples. The first 2^m points of every pair are a complete stratified set
  only at powers of two [checked].
- Change the seed every frame. A fixed pattern reads as dirt on the lens.
- Free-flight steps in a volume need an unbounded count of numbers: use the plain `Rng` there.

### 1.5 Light sampling

At every non-delta vertex cast one shadow ray to a sampled light and continue with one BSDF
sample. Weight both by the power heuristic on solid-angle pdfs:

`w_light = p_l² / (p_l² + p_b²)` and `w_bsdf = p_b² / (p_b² + p_l²)`.

`p_l` includes the probability of choosing that light. A BSDF ray that reaches an emitter or the
sky adds its emission times `w_bsdf`. After a delta bounce, and for the camera ray, the weight is
1. An area pdf converts with `p_ω = p_A · d² / |cos θ_light|`.

| Light | Sampling | pdf (per steradian unless noted) |
|---|---|---|
| Sun | Uniform cone, half-angle 0.00465 rad (0.267°): cos θ = 1 − ξ₁(1 − cos θ_max) | 1 / (2π(1 − cos θ_max)) |
| Sphere | The cone it subtends, sin² θ_max = r²/d² | same form |
| Rectangle, disk | Uniform on the area; solid-angle sampling when the light is large and near | 1/A per m² |
| Emissive triangle | P = (1 − √ξ₁)A + √ξ₁(1 − ξ₂)B + √ξ₁ξ₂C | 1/A per m² |
| Sky or environment map | 2D table of luminance × sin θ: one CDF over rows, one per row | p(u,v) / (2π² sin θ) |
| Point, spot | No sampling; cannot be hit by a BSDF ray | weight 1 |

- **Sun radiance** is `L = E / (π sin² θ_max)` for irradiance E; the solid angle is 6.79e-5 sr
  [checked]. With cone sampling the estimate reduces to `f · E · cos θ`. Widen the angle up to
  0.05 rad for softer shadows. If the sky table also contains the sun, remove one of the two.
- **Sky.** Bake a procedural sky to 256×128 once per shot and sample the table. A flat sky needs no
  light sampling; BSDF sampling finds it.
- **Choosing among lights.** For up to 32 lights, at each vertex give light i the weight
  `Φ_i / max(d_i², r_i²)` (power over squared distance, floored by the light's radius) and pick
  from that list. For emissive meshes pick the object this way, then a triangle in proportion to
  area × emission from a table built once. A light tree is only worth writing beyond a few
  hundred lights.
- **Splitting.** Extra light samples at the first hit are cheap, because shadow rays are the
  fastest incoherent rays [measured]. Use 2 to 4 when direct light dominates the noise.

### 1.6 Materials

**The specular lobe.** With α = roughness², `c = n·v` and m the half vector:

- `D(m) = α² / (π ((n·m)²(α² − 1) + 1)²)`
- `Λ(v) = (−1 + sqrt(1 + α²(1 − c²)/c²)) / 2`, `G1(v) = 1/(1 + Λ(v))`
- `G2 = 1/(1 + Λ(wo) + Λ(wi))`
- `f = F · D · G2 / (4 |n·wi| |n·wo|)`

Sample visible normals with the spherical-cap method, then reflect:

```cpp
// wo in the local frame (z = normal). Returns the microfacet normal.
inline Vec3 sample_vndf(Vec3 wo, float ax, float ay, float u1, float u2) {
    Vec3 v = normalize(Vec3{ax * wo.x, ay * wo.y, wo.z});          // stretch
    float phi = 6.2831853f * u1;
    float z = (1.0f - u2) * (1.0f + v.z) - v.z;                     // uniform on the cap
    float s = std::sqrt(std::max(0.0f, 1.0f - z * z));
    Vec3 h{s * std::cos(phi) + v.x, s * std::sin(phi) + v.y, z + v.z};
    return normalize(Vec3{ax * h.x, ay * h.y, std::max(0.0f, h.z)}); // unstretch
}
```

The pdf of the reflected direction is `G1(wo)·D(m) / (4 |n·wo|)`, so the path weight is
`F · G2/G1(wo)`, which never exceeds 1. If the reflected direction falls below the surface the
weight is 0; do not resample. Estimates from this sampler matched quadrature to 3 digits [checked].
Treat α < 0.001 as a mirror.

**Energy compensation.** A single-scattering lobe loses energy as roughness rises [checked]:

| Roughness | 0.25 | 0.5 | 0.75 | 1.0 |
|---|---|---|---|---|
| Energy lost, white metal, averaged over directions | 1% | 12% | 34% | 59% |

At start-up, build a 32×32 table over (cos θ, roughness) with the sampler above (1024 samples per
cell). Per sample add `(1 − Fc)·G2/G1` to table A and `Fc·G2/G1` to table B, with
`Fc = (1 − wo·m)⁵`. Then `E = A + B` is the albedo with Fresnel 1, and `F0·A + B` is the albedo of
a Schlick lobe. Multiply the lobe by `1 + F0·(1 − E)/E` (Turquin [unverified]); with F0 = 1 this
restores an albedo of exactly 1. The second number is what layering needs.

**Layering**, as OpenPBR 1.1.2 defines it:

- fuzz over coat over base;
- base = mix(dielectric, metal, metalness);
- dielectric = mix(opaque, transmissive, transmission weight);
- opaque = a specular lobe layered over diffuse (or subsurface).

"A layered over B" means `f = f_A + (1 − E_A(wo)) · f_B`. A coat with absorption multiplies the
second term by its tint. Pick one lobe per bounce with probability proportional to its albedo
estimate, and use the sum of all lobe values over the weighted sum of all lobe pdfs.

| Feature | Recipe | Priority for the eye |
|---|---|---|
| Fresnel specular over diffuse with albedo scaling | As above; F0 = ((η − 1)/(η + 1))², 0.04 for η = 1.5 | 1 |
| Roughness variation across a surface | Vary roughness with procedural detail | 2 |
| Metal | Coloured F0, Schlick (OpenPBR adds the F82 tint), with compensation | 3 |
| Smooth and rough glass | Sample m as above; reflect with probability F(wo·m), else refract through m; weight G2/G1, times (η_from/η_to)² on refraction | 4 |
| Thin glass | No bending: R' = 2R/(1 + R) [checked], T' = 1 − R' | 4 |
| Clearcoat | Second lobe, η = 1.5, roughness 0.03 to 0.1 | 5 |
| Sheen | Charlie distribution with a simple visibility term, cosine sampled; or the Zeltner fit | 6 |

Rough glass also needs a three-dimensional albedo table for compensation; build it only when a
film uses glass rougher than about 0.3.

### 1.7 Path control

- **Russian roulette.** From bounce 3, with β the path throughput: `p = clamp(max(β.r, β.g, β.b),
  0.05, 1)`, stop with probability 1 − p, else divide β by p. Leave the refraction η² factors out
  of β for this test, or paths inside glass die early.
- **Clamp.** For contributions found at bounce 2 or later, scale the colour so its largest channel
  is at most 10. Leave direct light alone so highlights keep their energy for bloom.
- **Regularise.** Once a path has made one non-delta bounce, widen later lobes: α < 0.3 becomes
  clamp(2α, 0.1, 0.3), and a mirror becomes α = 0.1. This removes the diffuse-to-specular-to-light
  paths behind most fireflies, at the cost of blurred caustics.
- **Glass.** Let shadow rays pass straight through glass, multiplied by tint × (1 − F) per
  surface, and drop emission reached by a diffuse-then-refraction chain so light is not counted
  twice. Glass then casts clean tinted shadows. Offer true caustics as a per-shot switch with
  high spp.
- **Other firefly sources:** a small bright emitter found only by BSDF rays (give it light
  sampling), a sun texel in an environment map (extract it as a sun), a point light in fog
  (equiangular sampling).

### 1.8 Volumes and fog

- **Units.** σ_t in 1/m. Visibility in metres ≈ 3.912/σ_t: haze 0.0004 to 0.004, fog 0.02 to 0.2.
- **Uniform fog.** Distance `t = −ln(1 − ξ)/σ_t`; beyond the surface means no scatter; otherwise
  scatter with weight albedo σ_s/σ_t. Shadow rays multiply by `exp(−σ_t·d)`.
- **3D density.** Keep a coarse grid (16³ to 32³) of the maximum density σ̄. Delta tracking: step
  `t += −ln(1 − ξ)/σ̄`, accept a real collision with probability σ_t(x)/σ̄. For shadow rays use
  ratio tracking: multiply transmittance by `1 − σ_t(x)/σ̄` at each step.
- **Light beams from a lamp.** Sample the distance by equal angle as seen from the light. In our
  test this cut the relative deviation from 1.36 to 0.25 against uniform sampling [checked].
  Combine it with distance sampling by the power heuristic in thick fog.

```cpp
// Ray o + t*d (d unit), t in [t0, t1]; light at c. Returns t; pdf is per metre.
inline float sample_equiangular(Vec3 o, Vec3 d, Vec3 c, float t0, float t1, float u, float& pdf) {
    float tc = dot(c - o, d);                                       // closest approach
    float D = std::max(1e-6f, length(c - (o + d * tc)));
    float a = std::atan((t0 - tc) / D), b = std::atan((t1 - tc) / D);
    float t = D * std::tan(a + (b - a) * u);
    pdf = D / ((b - a) * (D * D + t * t));
    return tc + t;
}
```

- **Phase function.** Henyey–Greenstein: `p = (1 − g²) / (4π (1 + g² − 2g·cos θ)^1.5)`, with cos θ
  = 1 for straight on. Sample `cos θ = (1 + g² − ((1 − g²)/(1 − g + 2gξ))²)/(2g)`, or `1 − 2ξ` when
  |g| < 0.001 [checked]. Use g = 0.6 to 0.8 for haze and smoke.
- **Real fog and cloud** scatter far more sharply forward. Jendersie and d'Eon blend
  Henyey–Greenstein with the Draine function,
  `p_D = p_HG(g) · (1 + α cos² θ) / (1 + α(1 + 2g²)/3)` [checked]. For droplet diameter d in µm,
  5 < d < 50: `g_HG = exp(−0.0990567/(d − 1.67154))`,
  `g_D = exp(−2.20679/(d + 3.91029) − 0.428934)`, `α = exp(3.62489 − 8.29288/(d + 5.52825))`,
  `w_D = exp(−0.599085/(d − 0.641583) − 0.665888)`. At d = 10 these are 0.988, 0.556, 22.0 and
  0.482. Sample Henyey–Greenstein with g_HG (probability 1 − w_D) or g_D, and weight by the blend
  over that mixture's pdf; the weight stays below 2.

### 1.9 Motion blur and depth of field

- **Time.** `t = t_open + ξ · (shutter° / 360) / fps`; 180° at 24 fps is 1/48 s. One time per
  camera path, shared by every ray on it.
- **Lens.** Aperture radius `r = f / (2N)` in metres for focal length f and f-number N. Sample a
  disk of that radius, start the ray there, and aim at the point where the pinhole ray crosses the
  focus plane.
- **Check value.** Blur circle on the sensor for an object at z when focused at s:
  `c = f² |z − s| / (N · z · (s − f))`.
- **Field of view.** `2·atan(sensor width / (2f))`, with 36 mm for full frame.

### 1.10 Adaptive sampling

Keep two buffers per pixel: A for even sample indices, B for odd. The image is their mean. The
error follows Cycles:

```cpp
// a, b: the pixel's mean over even and over odd samples.
inline float pixel_error(Vec3 a, Vec3 b) {
    float diff = 0.5f * (std::fabs(a.x - b.x) + std::fabs(a.y - b.y) + std::fabs(a.z - b.z));
    float sum = 0.5f * (a.x + b.x + a.y + b.y + a.z + b.z);         // r + g + b of the mean
    float norm = sum < 1.0f ? std::sqrt(sum) : sum;                 // second branch [unverified]
    return diff / (1e-4f + norm);
}
```

Render 8 samples everywhere. Average the error over 3×3 pixels, mark pixels above 0.01, grow the
mark by one pixel, and give only those pixels the next round (to 16, then 32, then 64). Pass the
per-pixel sample count to the denoiser.

### 1.11 Pixel filter and shader anti-aliasing

- **Filter importance sampling.** Offset each camera ray from the pixel centre by
  `r = σ·sqrt(−2·ln(1 − ξ₁·0.98889))`, `φ = 2πξ₂`, with σ = 0.5 px. The constant is
  `1 − exp(−R²/(2σ²))` for R = 1.5 px [checked]. Every sample goes to its own pixel with weight 1.
  No splatting, so A and B stay independent and noise is uncorrelated between pixels.
- **Footprint.** One pixel subtends `γ = 2·tan(fov_y/2) / height` radians. At path distance t the
  footprint is about `w = γ·t / sqrt(spp)`, divided by |cos θ| on the surface. PBRT-v4 scales its
  footprints the same way, floored at 1/8 [unverified].
- **Use it** to fade noise octaves whose wavelength is below 2w, to pick the mip level of an image
  texture, and to raise roughness where normal detail is finer than w.

### 1.12 Budget

`seconds per frame = W · H · spp · R / (T · 10⁶)`, plus tree build and denoise.

- **R**, rays per sample, is about twice the average number of path vertices: 4 for an open
  exterior, 6 for a typical scene, 10 for an interior or glass.
- **T**, million rays per second across all four threads including shading. Planning values:
  2.5 for a scalar tracer and 4 for an 8-wide one, at about 200k triangles. Multiply by 0.65 at one
  million triangles. These are derived, not measured: the per-thread speeds in 1.2, an assumed
  0.25 µs of shading per vertex, and the 2.2× thread scaling seen on a shared machine. An idle
  machine may reach up to 1.8 times these values; a busy one will fall below them. Replace them
  with the kit's own timing of a first frame.

| Frame | spp | Million rays (R = 4 / 6 / 10) | Seconds at T = 2.5 | Seconds at T = 4 |
|---|---|---|---|---|
| 1280×720 | 8 | 29 / 44 / 74 | 12 / 18 / 29 | 7 / 11 / 18 |
| 1280×720 | 16 | 59 / 88 / 147 | 24 / 35 / 59 | 15 / 22 / 37 |
| 1280×720 | 32 | 118 / 177 / 295 | 47 / 71 / 118 | 29 / 44 / 74 |
| 1280×720 | 64 | 236 / 354 / 590 | 94 / 142 / 236 | 59 / 88 / 147 |
| 1920×1080 | 8 | 66 / 100 / 166 | 27 / 40 / 66 | 17 / 25 / 41 |
| 1920×1080 | 16 | 133 / 199 / 332 | 53 / 80 / 133 | 33 / 50 / 83 |
| 1920×1080 | 32 | 265 / 398 / 664 | 106 / 159 / 265 | 66 / 100 / 166 |
| 1920×1080 | 64 | 531 / 796 / 1327 | 212 / 319 / 531 | 133 / 199 / 332 |

A 60-second film at 24 fps is 1,440 frames: every 10 s per frame costs 4 hours. At 1080p, 16 spp
and R = 6 that film takes 20 hours on the 8-wide tracer and 32 on the scalar one. A 320×180
preview at 4 spp takes about half a second per frame.

### 1.13 Test plan

| Test | Pass condition | Catches |
|---|---|---|
| Tree against brute force, 10,000 random rays | Same t and triangle for every ray | Traversal and ordering bugs |
| Rays from inside a closed sphere aimed at its vertices and edges | None escape | Leaks |
| White furnace: sky radiance 1, white diffuse object | Every pixel 1 ± noise | Missing cosine, wrong pdf, energy gain |
| Furnace on white GGX metal | 1 with compensation; without it, the losses in 1.6 | Wrong D, G or sampling |
| Sampler against quadrature of f·cos | Agree to 1% | Sampling and pdf mismatch |
| Reciprocity of each lobe, 1,000 random pairs | f(a,b) = f(b,a) | Asymmetric terms (albedo-scaled layers are exempt by design) |
| Diffuse plane under sky L | Radiance = albedo · L | Environment sampling |
| Point light of intensity I | E = I·cos θ/d² | Falloff and units |
| Disk light of radius R at height h, point below centre | E = πL·R²/(R² + h²) [checked] | Area-light pdf conversion |
| Light sampling only, BSDF sampling only, both | Three equal means | MIS weights |
| Roulette on and off; clamp and regularisation off | Equal means | Biased roulette |
| Fog slab | Transmittance = exp(−σd); albedo-1 fog inside a furnace gives 1 | Tracking, phase normalisation |
| Error against a 4,096-spp reference at 8, 32, 128 spp | Error halves per 4× samples, or better | Hidden bias (a flat tail) |
| First 16 points of every sample pair | One point in each cell of the 16×1, 8×2, 4×4, 2×8 and 1×16 grids | Sampler bugs |
| 1 thread against 4 | Identical bytes | Order-dependent randomness |
| Planes at 1 mm and at 10 km, grazing light | No speckle | Offset bugs |
| Dropped-sample counter | Zero | NaN sources |

## 2. Why

**Tree width.** Incoherent rays on this server are bound by memory latency. The 8-wide tree
visits a third as many nodes as the 2-wide (10.5 against 32.0 per bounce ray) and was 1.6 to 2.1
times faster on the rows in 1.2; 4-wide sat between. tinybvh ranks its 4-wide layout above its
8-wide ([README](https://github.com/jbikker/tinybvh)); our figures show the opposite here, so
measure before copying a ranking. Embree's paper reports 9 to 20 million rays per second for
complete path tracing on a 4-core 3.5 GHz desktop chip, about 2 to 5 per core
([Wald et al. 2014](https://www.sci.utah.edu/~wald/Publications/2014/embree/embree.pdf)). Scaled
to 2 GHz that is 1.3 to 2.9, in line with our 8-wide numbers given that Embree also packs
triangles. Early exit for shadow rays gained only 4% in our open scene; enclosed scenes gain
more.

**Bins.** Wald's binned builder is the standard reference
([2007](https://www.sci.utah.edu/~wald/Publications/2007/ParallelBVHBuild/fastbuild.pdf)). Our
runs showed no trace-speed gain beyond 8 bins.

**Watertightness and offsets.** The Woop test
([paper](https://jcgt.org/published/0002/01/05/paper.pdf)) is what Embree's robust mode and Cycles
use, and it cost nothing measurable here. The integer offset
([Wächter and Binder](https://link.springer.com/content/pdf/10.1007/978-1-4842-4427-2_6.pdf))
scales with the float spacing at the hit point, which is why one setting works at 1 mm and at
10 km.

**Sampler.** Burley showed that hashing in reversed bit order gives a true Owen scramble, and
that padding low-dimensional Sobol sets with separately shuffled copies keeps each pair
stratified ([paper](https://jcgt.org/published/0009/04/01/paper.pdf); hash constants read there
today). His plots show error falling near N^-1.5 for smooth integrands at powers of two.
Progressive multi-jittered points reach similar quality with more machinery. PBRT-v4's default
sampler is a Sobol variant indexed along a Morton curve, which spreads error as blue noise
[unverified]; Cycles added a blue-noise option in Blender 4.2
([pull request](https://projects.blender.org/blender/blender/pulls/118479)).

**Spherical caps.** Dupuy and Benyoub replace the earlier frame-building visible-normal sampler
with a uniform sample on a spherical cap ([paper](https://arxiv.org/abs/2306.05044),
[listing](https://gist.github.com/jdupuy/4c6e782b62c92b9cb3d13fbb0a5bd7a0)). It is shorter, and
our numerical check matched quadrature.

**Layering.** [OpenPBR 1.1.2](https://academysoftwarefoundation.github.io/OpenPBR), dated 28
October 2026, defines the layer stack and albedo scaling quoted in 1.6. It names three routes to
multiple-scattering compensation and notes that Turquin's gives up reciprocity. A December 2025
paper covers implementation details ([arXiv 2512.23696](https://arxiv.org/abs/2512.23696v1); not
read).

**Adaptive sampling.** The error formula is from the Cycles kernel
([source](https://projects.blender.org/archive/blender-archive/raw/commit/5f632f9f6ed901baccf4d44fe0a2d846ccc266af/intern/cycles/kernel/kernel_adaptive_sampling.h)),
which follows Dammertz and others (2010) and grows the unconverged region by one pixel in x and y.

**Fog.** Fit constants were read in the
[paper](https://research.nvidia.com/labs/rtr/approximate-mie/publications/approximate-mie.pdf).
Equiangular sampling is from Kulla and Fajardo
([2012](https://fpsunflower.github.io/ckulla/data/egsr_2012_volume_paper.pdf)).

**Path control.** PBRT-v4's path tracer uses throughput-based roulette and the roughening rule
quoted in 1.1 ([chapter](https://pbr-book.org/4ed/Light_Transport_I_Surface_Reflection/A_Better_Path_Tracer))
[unverified]. Cycles ships with an indirect clamp of 10, glossy filtering of 1.0, 12 total
bounces with 4 diffuse and 4 glossy, a noise threshold of 0.01 and a 1.5 px Blackman–Harris
filter [unverified].

## 3. Reference implementations and reading

| Source | Use it for | Licence |
|---|---|---|
| [tinybvh](https://github.com/jbikker/tinybvh) 1.9.0 | Single-header builders and wide layouts | MIT |
| Embree 4 | The fastest CPU kernels; robust mode; motion blur | Apache-2.0 |
| PBRT-v4 and the [book](https://pbr-book.org/4ed/Primitives_and_Intersection_Acceleration/Bounding_Volume_Hierarchies) | Clear, complete code for every topic here | Code Apache-2.0; text CC BY-NC-ND [unverified] |
| Cycles | Production defaults; adaptive sampling; light tree | Apache-2.0 |
| [Watertight ray/triangle intersection](https://jcgt.org/published/0002/01/05/paper.pdf), 2013 | Triangle test | Journal article |
| [Ray Tracing Gems, chapter 6](https://link.springer.com/content/pdf/10.1007/978-1-4842-4427-2_6.pdf), 2019 | Origin offsets | Open-access book |
| [Practical hash-based Owen scrambling](https://jcgt.org/published/0009/04/01/paper.pdf), 2020 | Sampler | Journal article |
| [Sampling visible GGX normals with spherical caps](https://arxiv.org/abs/2306.05044), 2023 | Specular sampling | Listing has no stated licence; ours is rewritten |
| [OpenPBR Surface](https://academysoftwarefoundation.github.io/OpenPBR) 1.1.2 | Layering, parameter names | Apache-2.0 [unverified] |
| [Approximate Mie scattering](https://research.nvidia.com/labs/rtr/approximate-mie/), 2023 | Fog phase function, with shader code | Paper |
| Turquin, "Practical multiple scattering compensation for microfacet models", 2019; Kulla and Conty, 2017 course notes | Energy compensation | Not opened today |

## 4. Open questions and traps

- **Thread scaling.** Four threads gave about twice one thread, on a machine other jobs were
  using. The idle figure is unknown, and the virtual cores may be hyperthreads. Time a real frame
  before quoting a render time, and do not run two renders at once.
- **Blue-noise error distribution.** Indexing the Sobol points along a Morton curve should improve
  8 to 16 spp frames, but we have not tested it against our denoiser, and it does not combine
  with per-pixel seeds. Test before adopting.
- **Triangle packets.** Testing 4 or 8 triangles at once in leaves is the next speed step; the
  gain here is unmeasured.
- **Shadow terminator.** Smooth normals on coarse meshes show a faceted shadow edge. Offsets do
  not fix it; published shading-normal corrections do. Not covered here.
- **Adaptive bias.** Stopping on a noisy estimate darkens slightly. Averaging the error over 3×3
  and never stopping below 8 samples keeps it small; measure it against a reference.
- **Clamp and regularisation are bias.** Turn both off for every test in 1.13.
- **Glass shadows** as specified are not physical: no caustics, no refracted shadow shape.
- **Sign conventions.** Check that g > 0 scatters forward in the phase function, and that the
  refraction index ratio flips when a ray leaves a solid.
- **Albedo scaling by wo only** breaks reciprocity by design. Do not "fix" it.
- **Sample counts that are not powers of two** lose the stratification guarantee.
- **Unverified constants.** The offset constants, the second branch of the error normalisation,
  and the PBRT and Cycles defaults should be checked against source before they become fixed.
