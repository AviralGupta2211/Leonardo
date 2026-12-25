# 07 · Black holes and space scenes on a CPU

Researched 25 December 2026. **Units:** geometrised, G = c = 1, lengths in M ≡ GM/c² (1.4767 km and
4.9256 µs per solar mass). The kit's `blackhole.h` uses r_s = 2M = 1, so halve every length here.

**Trust tags.** [N] checked numerically by us today with an independent script. [S] read in the
cited source today. [U] recalled, not re-checked (page fetches ran out mid-session): verify before
relying on it.

## 1. What to do

### 1.1 Light paths near a non-rotating hole

| Quantity | M units | r_s units |
|---|---|---|
| Horizon / photon sphere / innermost stable orbit (ISCO) | 2 / 3 / 6 | 1 / 1.5 / 3 |
| Critical impact parameter b_c = 3√3 | 5.19615 | 2.59808 |
| Shadow angular radius for a static camera at r | asin(b_c·√(1−2/r)/r), and π minus that when r < 3 | |
| Shadow angular radius far away | 5.196·M/D rad (radius ≈ 2.6 r_s) | |

**Orbit equation.** In the ray's plane, with u = 1/r and φ the angle swept around the hole:

```text
u'' = −u + 3u²          first integral:  u'² = 1/b² − u² + 2u³
```

**Camera set-up.** For a camera at rest at r_c, with δ the angle between the view ray and the
outward radial direction *measured in the camera's own frame*:
b = r_c·sin δ / √(1 − 2/r_c) and u'(0) = −u_c·√(1 − 2u_c)·cot δ.
The ray escapes iff (b > b_c and r_c > 3) or (b < b_c and cos δ > 0). Decide capture with this
test, never with a step count.

**Integrator (default).** Classical RK4 in φ with a fixed step: Δφ = 0.02 rad for finals, 0.05 for
previews. Stop at u ≤ 0 (escaped; interpolate linearly to u = 0, where u'' ≈ 0) or u ≥ 0.5
(horizon). Measured error in total deflection for b ≥ 5.2: under 1e-6 rad at 0.02 and under 2e-5 at
0.05, in 150 to 500 steps [N]. Stepping in φ needs no step control because u(φ) stays smooth while
a ray winds round the photon sphere. Errors grow like e^φ, so doubles allow about ten half-turns;
three are enough.

```cpp
// G = c = 1, lengths in M. sin_d, cos_d: angle between the view ray and the OUTWARD radial direction
// in the camera's static frame. Take sin_d from a cross product: 1 - cos² loses the near-critical rays.
// r_hit (zero-filled by the caller) receives r at each swept angle phi_hit. False means captured.
inline bool trace_schw(double rc, double sin_d, double cos_d, const double* phi_hit, double* r_hit,
                       int n_hit, double& phi_inf, double h = 0.02) {
  double u = 1.0 / rc, phi = 0.0;
  double v = -u * std::sqrt(1.0 - 2.0 * u) * cos_d / std::max(sin_d, 1e-12);   // v = du/dphi
  auto acc = [](double x) { return -x + 3.0 * x * x; };
  for (int i = 0, k = 0; i < 200000; ++i) {
    double hs = std::min(h, 0.05 / (std::fabs(v) + 1e-12));          // near-radial rays need short steps
    double k1u = v, k1v = acc(u), k2u = v + 0.5 * hs * k1v, k2v = acc(u + 0.5 * hs * k1u);
    double k3u = v + 0.5 * hs * k2v, k3v = acc(u + 0.5 * hs * k2u), k4u = v + hs * k3v, k4v = acc(u + hs * k3u);
    double un = u + hs / 6 * (k1u + 2 * k2u + 2 * k3u + k4u), vn = v + hs / 6 * (k1v + 2 * k2v + 2 * k3v + k4v);
    for (; k < n_hit && phi_hit[k] <= phi + hs; ++k)                 // disk crossings inside this step
      r_hit[k] = 1.0 / std::max(1e-12, u + (un - u) * (phi_hit[k] - phi) / hs);
    if (un <= 0.0) { phi_inf = phi + hs * u / (u - un); return true; }
    if (un >= 0.5) return false;
    u = un; v = vn; phi += hs;
  }
  return false;
}
```

**Using the result.** With ê_r the unit vector from hole to camera and ê_t the normalised part of
the view direction perpendicular to ê_r, the ray leaves towards
d_∞ = cos φ_∞·ê_r + sin φ_∞·ê_t. A disk with unit normal N is crossed at
φ_d = atan2(−ê_r·N, ê_t·N) mod π, then every π after that. Keep the first three crossings.

**3D form, for volumes and objects near the hole.** ẍ = −3h²·x/r⁵ with h = |x × ẋ| fixed per ray,
RK4 with Δλ = 0.02 to 0.05 × r/|ẋ| [N]. Before use, multiply the radial component of the
camera-frame direction by √(1 − 2/r_c). Skipping this puts the shadow edge 5.8° out at r_c = 6M and
2.7° out at 10M [N].

**Closed forms.** Weak field: α = 4M/b + (15π/4)(M/b)², in SI 4GM/(c²b). At b = 100M the first
term is 3% low, both together 0.1% low [N]. Near capture:
α ≈ −ln(b/b_c − 1) − 0.40023, good to 0.04% at b = 5.2M and 1.3% at 5.3M [N].

**Making it fast.** Symmetry reduces every ray to two numbers, so tabulate. The published real-time
method stores two tables valid for every camera position: deflection D(e,u), 512×512, and inverse
radius along the ray U(e,φ), 64×32, with e² = 1/b², both warped with logarithm and square-root
terms to pile samples near the critical value and the photon sphere, accurate to 1e-3 and built in
11 s with Euler steps of 1e-5. Ray marching needed up to 1,000 steps to match it [S]. With one
camera radius per frame, a per-frame table over (δ, φ) is simpler. Keep the direct integrator as
the test oracle and use it within |b/b_c − 1| < 1e-4.

### 1.2 Rotating (Kerr) holes

**What changes** (spin a in units of M, equatorial viewer far away) [N]:

| a | Horizon | ISCO pro / retro | Shadow left, right edge | Width / height |
|---|---|---|---|---|
| 0 | 2.000 | 6.000 / 6.000 | −5.196, +5.196 | 1.000 |
| 0.6 | 1.800 | 3.829 / 7.851 | −3.839, +6.316 | 0.977 |
| 0.9 | 1.436 | 2.321 / 8.717 | −2.844, +6.832 | 0.931 |
| 0.999 | 1.045 | 1.182 / 8.997 | −2.078, +6.998 | 0.873 |

The shadow keeps its height (2·3√3 M) and slides towards the side where the hole turns away from
the viewer. The side turning towards the viewer flattens into a D, but only above a ≈ 0.9. Frame
dragging swirls the star field and adds a second family of star images hugging the flat edge. A
prograde disk reaches further in, so it is hotter and brighter (efficiency 5.7% at a = 0, 9.1% at
0.6, 32% at 0.998). ISCO formula: Z₁ = 1 + (1−a²)^⅓[(1+a)^⅓ + (1−a)^⅓], Z₂ = √(3a² + Z₁²),
r = 3 + Z₂ ∓ √((3−Z₁)(3+Z₁+2Z₂)).

**Equations for a ray tracer.** Boyer-Lindquist coordinates, p_t = −1, constants b = p_φ and
Carter's q. This is the published film renderer's Hamiltonian set with the step variable rescaled
by ρ² = r² + a²cos²θ (Mino time), which separates r from θ [N]:

```cpp
// y = {r, theta, phi, p_r, p_theta};  M = 1;  a, b, q constant along the ray.
inline void kerr_rhs(const double y[5], double a, double b, double q, double d[5]) {
  double r = y[0], s = std::sin(y[1]), c = std::cos(y[1]);
  double D = r * r - 2 * r + a * a, P = r * r + a * a - a * b, K = (b - a) * (b - a) + q;
  double R = P * P - D * K, dR = 4 * r * P - 2 * (r - 1) * K;
  d[0] = D * y[3];                                                   // dr
  d[1] = y[4];                                                       // dtheta
  d[2] = a * P / D - a + b / (s * s);                                // dphi
  d[3] = -(r - 1) * y[3] * y[3] + (dR * D - 2 * (r - 1) * R) / (2 * D * D);
  d[4] = c * (b * b / (s * s * s) - a * a * s);
}
// Start at a camera at rest in the locally non-rotating frame. n = photon travel direction
// (minus the view direction) along increasing r, theta, phi. Then integrate with NEGATIVE steps.
inline void kerr_init(double a, double r, double th, const double n[3], double y[5], double& b, double& q) {
  double s = std::sin(th), c = std::cos(th), D = r * r - 2 * r + a * a;
  double rho = std::sqrt(r * r + a * a * c * c), Sg = std::sqrt((r * r + a * a) * (r * r + a * a) - a * a * D * s * s);
  double alpha = rho * std::sqrt(D) / Sg, omega = 2 * a * r / (Sg * Sg), varpi = Sg * s / rho;
  double E = 1.0 / (alpha + omega * varpi * n[2]);
  y[0] = r; y[1] = th; y[2] = 0; y[3] = E * rho * n[0] / std::sqrt(D); y[4] = E * rho * n[1];
  b = E * varpi * n[2];  q = y[4] * y[4] + c * c * (b * b / (s * s) - a * a);
}
```

**Integrator.** Dormand-Prince RK5(4) with error control, tolerance 1e-6 (relative on r, absolute
on the rest). Stop at r < 1.02·r₊ (black), at each sign change of θ − π/2 (disk test), or at
r > 200M moving away. At escape the sky direction is minus the photon's travel direction
(ṙ, rθ̇, r sin θ·φ̇), not the position (θ, φ), which is out by b/r. Guard the axis:
clamp sin θ ≥ 1e-6 and expect small steps there. Check H = ½(Δp_r² + p_θ² − R/Δ − Θ) ≈ 0, where
Θ = q − cos²θ(b²/sin²θ − a²).

**Cost.** About 70 steps a ray, rejects included, at tolerance 1e-6 from 30M [N]: roughly 430
right-hand sides against a few table lookups. Expect about 100 times the Schwarzschild cost, tens of
seconds per 1080p frame at 4 samples on 4 cores (estimate, not measured).

**Decision.** Default to Schwarzschild. At the film's own spin, 0.6, the shadow is 2.3% narrower
and shifted 1.24M, which nobody reads as rotation. Use Kerr for a hero shot that needs the D shape
(a ≥ 0.9) or frame dragging.

**What the 2014 film's renderer did** [S]. It traced a ray *bundle* per pixel: the central ray
with the Hamiltonian equations plus the geodesic deviation equation, which carries a circular beam
to an ellipse on the sky. Stars are points; a star lights a pixel when it falls inside the beam,
weighted by a truncated Gaussian sized so brightness changes at most 2% with sub-pixel position,
and scaled by how much the beam's solid angle shrank. Motion blur was analytic: the beam sweeps the
sky during the 1/48 s exposure, doubling the cost. A custom adaptive Runge-Kutta-Fehlberg scheme was
used; the beam cost three times the central ray alone. It was 40,000 lines of C++, and a
23-megapixel IMAX frame took 30 minutes to several hours on 10 cores.

**What the film makers toned down** [S]. Spin 0.6, not the near-maximal value the story's time
dilation needs. No Doppler or gravitational frequency shift and no brightness change from either. A
cool, uniform 4,500 K disk, called anemic so the crew would survive it. Simulated lens flare added
on top. The stated reason: the honest image is extremely lopsided with the shadow barely
discernible, and the flattened edge and extra images would confuse a general audience.

### 1.3 Accretion disks

**Temperature.** T(r) = T★·[(r_in/r)³·(1 − √(r_in/r))]^¼ with T★ = [3GMṁ/(8πσr_in³)]^¼ in SI. It
is zero at the inner edge, peaks at r = (49/36)·r_in (8.17M for r_in = 6M) at 0.488·T★, then falls
as r^(−¾) [N]. The relativistic version peaks further out, at 9.55M for a = 0 [N]; the simple form
is fine for pictures.

**Real temperatures** (this formula at 10% of the Eddington rate) [N]:

| Hole | Peak T | Where it falls to 4,500 K |
|---|---|---|
| 10 M☉ | 4.9 million K (X-rays) | far beyond any frame |
| 10⁸ M☉ | 86,000 K (far ultraviolet) | about 800 M |
| 6.5×10⁹ M☉ | 30,000 K | about 200 M |

**What colour that is.** Black-body colour in linear Rec.709, normalised to the largest channel [N]:

| T (K) | 2,000 | 3,000 | 4,500 | 5,772 | 6,504 | 10,000 | 30,000 | ≥ 10⁶ |
|---|---|---|---|---|---|---|---|---|
| R | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.61 | 0.36 | 0.30 |
| G | 0.27 | 0.48 | 0.73 | 0.88 | 0.95 | 0.70 | 0.50 | 0.44 |
| B | 0.01 | 0.16 | 0.50 | 0.82 | 0.99 | 1.00 | 1.00 | 1.00 |

A real disk is blue-white everywhere a camera could frame it. Orange is the film's choice of
4,500 K. Offer both: `film` (uniform 4,500 K) and `physical-ish` (the T(r) profile with the peak set
to 10,000 to 15,000 K so the gradient shows).

Compute the colour as Planck's law times the CIE matching functions (the analytic fit of Wyman, Sloan
and Shirley is enough: it gave every number above) times the XYZ to Rec.709 matrix, baked into a table
over log T from 1,000 to 100,000 K. Clamp the negative blue below 1,500 K. Test against the table above.

**Orbital speed.** Ω = r^(−3/2) per unit coordinate time (Kerr prograde: 1/(r^(3/2) + a)). A static
observer measures v = 1/√(r − 2): 0.5c at the ISCO, 0.24c at 20M. The ISCO period is 92.3M: 12.6
hours for 10⁸ M☉, 4.5 ms for 10 M☉ [N]. At true scale a giant hole's disk does not visibly move in
a shot. For film, scale time so the inner edge takes 60 to 200 s per orbit.

**Redshift, Doppler and beaming.** With g = ν_observed/ν_emitted, for a static camera at r_c and
matter orbiting at r:

```text
g = √(1 − 3/r) / [ √(1 − 2/r_c) · (1 − Ω·b_z) ]
```

b_z is the photon's angular momentum about the disk axis per unit energy, positive when it turns the
same way as the disk. For a backward-traced ray b_z = −b·(ê_r × ê_t)·N. Kerr, prograde disk:
g = E·√(r³ − 3r² + 2a·r^(3/2)) / [(r^(3/2) + a)·(1 − Ω·b)], with E the photon energy from `kerr_init`.

**The exponent.** I_ν/ν³ is invariant. So intensity per unit frequency scales as g³, per unit
wavelength as g⁵, and summed over frequency, which is what an RGB renderer carries, as **g⁴**. For a
black body set T_obs = g·T and evaluate the Planck colour and σT⁴ brightness at T_obs; the g⁴ is
then already included, so do not apply it twice. For painted textures multiply RGB by g⁴.

| r | Face-on g | Edge-on g, approaching / receding | Brightness ratio g⁴ |
|---|---|---|---|
| 6 | 0.707 | 1.414 / 0.471 | 81 |
| 10 | 0.837 | 1.294 / 0.618 | 19 |
| 20 | 0.922 | 1.206 / 0.746 | 6.8 |

All [N]. Give films a blend, g_film = 1 + k(g − 1): k = 1 is physics, k = 0 the 2014 film,
k = 0.3 to 0.6 keeps the asymmetry without losing one side.

**Thickness.** Render an infinitely thin emitting sheet plus a soft Gaussian haze of scale height
H = 0.02 to 0.05·r. Thin-disk theory gives H/r of order 0.01 to 0.1 [U].

**Turbulent structure that animates without shimmering.**

1. Work in (ln r, φ) so features keep their proportions; stretch noise 8 to 20 times along φ; 4 to
   5 octaves, gain 0.5.
2. Never evaluate noise at φ − Ω(r)·t for unbounded t: differential rotation winds it into ever
   finer spirals that alias. Either (a) build the pattern from many short streaks, each riding its
   own orbit rigidly at its own Ω, as the real-time work does [S], which is a pure function of time
   and fits our any-frame rule, or (b) blend two copies of the wound noise with ages
   τ_k = fract(t/T + k/2)·T, weights 1 − |2τ_k/T − 1|, a new seed at each reset, and divide by
   √(w₀² + w₁²) to hold contrast.
3. Band-limit by the pixel footprint in (ln r, φ): fade each octave to its mean once its
   wavelength falls below two footprints. The far side and every higher-order image are squeezed
   hard, so for orders 1 and 2 use the smooth mean emission only.
4. Sample time across the shutter per sample; the kit's motion blur then covers the disk.

### 1.4 Order and brightness of the images

Seen from a few degrees above the disk plane:

| Order | Shows | Where it sits | Apparent radius of rings at r = 6, 10, 20 (face-on) [N] |
|---|---|---|---|
| 0, direct | top face | near half: a band across the front of the shadow; far half: lifted into an arch over it | 6.93, 10.96, ≈ r + 1 |
| 1 | underside | far underside: a thinner arc *below* the shadow; near underside: a thin line inside the arch | 5.48, 5.67, 5.87 |
| 2, photon ring | top face again | hairline at the shadow's edge | 5.208, 5.214, 5.220 |
| 3 and up | alternating | within 0.002M of b_c | each 1/23 (e^−π) the width of the last |

For a disk filling the plane, order 1 occupies b = 5.02 to 6.17 and order 2 occupies 5.19 to 5.23
[N][S]. The horizon's own direct image is at b = 2.85, so a thin disk reaching the horizon shows a
dark centre smaller than the shadow [N].

**Brightness.** Radiance along a ray is conserved apart from g⁴, so a higher-order image is as
bright *per pixel* as the surface it shows. It carries little light only because it is thin: order
1 holds about 5% of the flux and order 2 a few percent of that [S]. Do not dim rings by hand. For a
glowing transparent disk each extra pass adds, so rings come out 2 to 3 times brighter than the
direct image [S].

**Resolution rule.** Order 2 is 0.4% of the shadow's diameter wide: 4 pixels when the shadow spans
1,000. Trace three crossings by default and take at least 16 samples per pixel within 0.3M of b_c.

### 1.5 Star fields

**Brightness.** Flux ∝ 10^(−0.4·m). One lux is magnitude −14.2, so magnitude 0 is about 2×10⁻⁶ lux;
the Sun is −26.83 [S].

**How many** (whole sky, brighter than m) [S]:

| m | 1 | 2 | 3 | 4 | 5 | 6 | 6.5 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| N | 15 | 48 | 171 | 513 | 1,602 | 4,800 | 9,100 | 14,000 | 42,000 | 121,000 | 340,000 |

Fit: N ≈ 6.3 × 3.0^m. To draw a magnitude: m = m_lim + log₁₀(ξ)/0.48 with ξ uniform in (0, 1].

**At film exposure.** With exposure set for a sunlit white surface, a magnitude 0 star landing in
one 1080p pixel of a 40° lens reads about 0.0005, eleven stops under white; magnitude 6 is
nineteen under [N, from the lux figure]. Honest frames with a sunlit ship or a bright disk have no
stars. Stars are a grading decision: default limit magnitude 7 (about 600 stars in a 35 mm frame),
up to 9 for a rich sky, with one star gain in the settings. Set it so magnitude 2 integrates to
1.0 in a 1080p pixel, and scale by 1/pixel solid angle.

**Colour.** T = 4600·[1/(0.92·(B−V) + 1.7) + 1/(0.92·(B−V) + 0.62)] K gives 5,778 K at 0.65 and
10,100 K at 0 [N on those anchors]. For made-up stars draw B−V from 40% N(0.0, 0.15), 25%
N(0.5, 0.15), 35% N(1.1, 0.25), clamped to −0.3..2.0 (our approximation of a bright-star sample
[U]), then use the black-body table.

**Points without flicker.** Never sample a star with a pixel-sized box. Unlensed: splat each star
at its sub-pixel position with a Gaussian of σ = 0.6 px normalised to its flux; the grid sum then
varies under 0.4% as the star moves (σ = 0.5 gives 1.4% per axis) [N, Poisson sum]. Lensed: trace
backwards, find the footprint of the pixel on the source sky, gather catalogue stars inside it from
a spatial grid, and weight with the same Gaussian. Take the footprint over the shutter interval for
motion blur.

**Magnification.** In Schwarzschild the lens map keeps the azimuth about the camera-hole axis, so

```text
μ = | sin δ / ( sin φ_∞ · dφ_∞/dδ ) |          image flux = catalogue flux × μ × g⁴
```

Here g = 1/√(1 − 2/r_c) for a static camera, times D from section 1.8 if it moves. μ diverges on the
Einstein ring, φ_∞ = π: clamp it to 50 (range 20 to 100). Weak-field check: a
star at angle β from the axis makes two images with μ± = ½ ± (y² + 2)/(2y√(y² + 4)), y = β/θ_E,
θ_E = √(4M·D_LS/(D_L·D_S)). The images slide round the ring in opposite directions as the camera
moves; that motion is the signature of real lensing.

**Galactic band.** Stars fainter than the limit merge into a glow. Add a diffuse band: brightness
∝ sech²(lat/8°)·(1 + 2.5·exp(−(lon/25°)² − (lat/12°)²)), with dust as a dark fBm mask inside
|lat| < 5°. Level: about one magnitude 3 to 4 star per square degree in the band, 5 to 10 times
less at the poles [U]. Put a third of the discrete stars in the band too.

**Catalogue or procedural.** Default procedural: hash a star index to magnitude, colour and
position, with no file and full determinism. The film adapted Tycho-2, 2.5 million stars; the
real-time work used Gaia DR2 with Tycho-2, 3.6 million [S].

### 1.6 Wormholes in brief

Metric used for the film [S]: ds² = −dt² + dℓ² + r(ℓ)²(dθ² + sin²θ dφ²), with r = ρ for |ℓ| ≤ a
and outside r = ρ + m[x·atan x − ½ln(1 + x²)], x = 2(|ℓ| − a)/(πm). Three knobs: throat radius ρ,
length 2a, lensing width W = 1.42953·m. The film used ρ = 1 km, 2a = 0.01ρ, W = 0.05ρ: short so
there is one clean image of the far side, and weakly lensing so it does not read as a black hole.

Ray equations, p_t = −1: dℓ/dt = p_ℓ, dθ/dt = p_θ/r², dφ/dt = b/(r² sin²θ),
dp_ℓ/dt = B²(dr/dℓ)/r³, dp_θ/dt = b² cos θ/(r² sin³θ), with b = p_φ and B² = p_θ² + b²/sin²θ
constant, and dr/dℓ = (2/π)·atan(x)·sign(ℓ) outside the throat. The sign of ℓ at the end selects
which sky to sample.

**Look.** A sphere showing a fisheye view of the other side. A thin second image sits near the
rim. An Einstein ring lies just outside the rim, with star images sliding in opposite directions on
either side of it. Longer throats show nested repeated images and read as a tunnel [S].

### 1.7 Other space staples

**Planet atmospheres.** Default: the 2020 production sky method, on the CPU. Precompute a
transmittance table (256×64, 40 steps) and a multiple-scattering table (32×32, 20 steps, 64
directions) once per atmosphere, then ray-march single scattering per pixel with 32 to 64 jittered
steps and add Ψ_ms = L_second-order/(1 − f_ms), an isotropic infinite-bounce term [S]. The 2008
precomputed method stores all orders in a 4D table: exact but slow to rebuild and fixed per
atmosphere.

| Earth constant [S] | Value |
|---|---|
| Ground / top radius | 6,360 km / 6,460 km |
| Rayleigh scattering (R, G, B) | 5.802, 13.558, 33.1 ×10⁻⁶ m⁻¹, scale height 8 km |
| Mie scattering / absorption | 3.996 / 4.40 ×10⁻⁶ m⁻¹, scale height 1.2 km, g = 0.8 |
| Ozone absorption | 0.650, 1.881, 0.085 ×10⁻⁶ m⁻¹, tent 30 km wide centred at 25 km |
| Ground albedo | 0.3 |

Phases: Rayleigh 3(1 + μ²)/(16π); Mie (Cornette-Shanks)
3(1 − g²)(1 + μ²)/[8π(2 + g²)(1 + g² − 2gμ)^1.5]. The atmosphere is 1.6% of the radius, 8 pixels
on a planet 1,000 pixels across: supersample the limb 16 times.

**Rings.** A flat annulus with a 1D optical-depth profile τ(r) from layered band-limited noise.
Single scattering with μ, μ₀ the cosines of view and sun to the ring normal and ϖ the particle
albedo: lit side L = E_sun·ϖ·P/(4π)·μ₀/(μ + μ₀)·(1 − e^(−τ(1/μ + 1/μ₀))); unlit side
L = E_sun·ϖ·P/(4π)·μ₀/(μ − μ₀)·(e^(−τ/μ) − e^(−τ/μ₀)). Background shows through by e^(−τ/μ). Add
the planet's shadow on the rings and the rings' shadow on the planet, e^(−τ/μ₀). Saturn for
scale ([U], check the [ring table](https://pds-rings.seti.org:443/saturn/saturn_rings_table.html)): C ring 74,700 to 92,000 km (τ ≈ 0.1), B to 117,600 (τ 0.5 to 2.5), Cassini gap to
122,200 (τ ≈ 0.1), A to 136,800 (τ ≈ 0.5); planet radius 60,300 km.

**Nebula volumes.** Emission and absorption only: L = ∫ j·e^(−∫σ) dt, 64 to 128 jittered steps
through domain-warped fBm. Colour by line: hydrogen-alpha 656 nm deep red, pink with
hydrogen-beta 486 nm; oxygen 501 nm teal; reflected starlight blue; dust lanes brown-black. Real
nebulae are far below film exposure: like stars, a gain you choose.

**The sun.** One hard directional key, kit irradiance about 3 so lit white is near 1. It is a disk
0.53° across at 1 AU, shrinking as 1/distance, so penumbra width is 0.0093 × distance from the
occluder. No sky and no fill: unlit sides are black. Honest fill only comes from a nearby body: a
surface facing Earth from 400 km gets about 0.27 of the sun's irradiance, blue-white (albedo 0.3 ×
view factor 0.885) [N]. In deep space cheat with at most 1 to 2% fill.

**Exposure.** Sunlit surfaces follow sunny-16 at 1 AU (about EV 15 at ISO 100) and drop with
1/d²: 4.8 stops at Jupiter, 6.5 at Saturn. Expose for the key and let shadows go black.

**Scale cues.** (1) Slowness: a big object takes at least 5 to 10 s to move its own length.
(2) A known-size object at 1 to 3% of frame height. (3) Detail at every octave down to a pixel.
(4) A hairline atmosphere and a soft terminator. (5) Hard shadows of one body on another.
(6) Framing that cuts the object off. (7) A long lens (85 mm and up) with almost no parallax, or a
very wide lens skimming a surface. (8) No haze in vacuum: use overlap and occlusion for depth.

### 1.8 A moving camera

Camera velocity β (units of c, relative to the static frame), unit view direction n′ in the
camera's frame, n′∥ = n′·β̂. Static-frame direction: n∥ = (n′∥ − β)/(1 − βn′∥),
n⊥ = n′⊥/(γ(1 − βn′∥)). Frequencies scale by D = 1/(γ(1 − βn′∥)), radiance by D⁴, black-body
temperature by D; the sky bunches towards the direction of travel. Apply this *before* the
gravitational set-up and multiply g by D.

```cpp
inline Vec3 aberrate(Vec3 n_cam, Vec3 beta, float& doppler) {   // returns the static-frame direction
  float b2 = dot(beta, beta);
  if (b2 < 1e-12f) { doppler = 1.0f; return n_cam; }
  float inv_gamma = std::sqrt(1.0f - b2), nb = dot(n_cam, beta);
  doppler = inv_gamma / (1.0f - nb);
  return normalize(n_cam * inv_gamma + beta * ((1.0f - inv_gamma) * nb / b2 - 1.0f));
}
```

### 1.9 Numeric tests a black hole renderer must pass

All values [N], M = 1.

| Test | Expected |
|---|---|
| Deflection at b = 5.2, 5.3, 6, 10, 20, 100 | 6.8104, 3.5579, 1.7194, 0.59040, 0.23614, 0.041223 rad |
| b that gives deflection π/2, π, 3π/2 | 6.1676, 5.3570, 5.2279 |
| Shadow angular radius at r = 3, 6, 10, 30 | 90°, 45°, 27.695°, 9.633° |
| Face-on image radius of the r = 6 ring, orders 0, 1, 2 | 6.932, 5.479, 5.2080 |
| g at r = 6: face-on, edge-on extremes | 0.7071, 1.4142, 0.4714 |
| Disk temperature peak | r = 1.3611·r_in, 0.4879·T★ |
| Kerr a = 0.6: equatorial critical b, pro and retro | +3.8385, −6.3156 |
| Kerr code with a → 0 | reproduces row 1; H stays within 1e-4·r² at tolerance 1e-6 |
| Aberration, β = 0.5 | a star at 90° appears at 60°, D = 1.1547; dead ahead D = 1.7321, radiance ×9 |
| Black body 6,504 K | xy = 0.3134, 0.3237 |
| M → 0 | image identical to the flat-space render |
| Doppler off, uniform emission | every lensed disk pixel equals the emitted radiance |
| Rotate the camera about the hole's axis | image unchanged (Schwarzschild, round disk) |

### 1.10 Cinematography of the film images

Sourced facts [S]: flare was computed for a 65 mm IMAX lens so renders match photographed footage;
frames were 23 megapixels; exposure 1/48 s; streaked stars near the wormhole are 0.02 s of motion
blur; the wormhole interior mixed renders with photographed aerial landscapes and lens effects.
Hard-mounted exterior cameras and sets lit by projected imagery are widely reported [U].

| Choice | Default | Range | Why |
|---|---|---|---|
| Lens (36 mm-wide gate) | 35 mm establishing, 50 to 85 mm portrait | 24 to 200 mm | long lenses flatten and enlarge the hole behind a ship |
| Camera radius | 60M | 15 to 200M | shadow diameter is 2·asin(5.196√(1−2/r)/r): 10° at 60M |
| Height above disk plane | 5° | 2 to 12° | gives the thin front band, the arch and the under-arc together |
| Disk | r = 6 to 20M, 4,500 K, k = 0 to 0.3 | r_out 12 to 30M | the film look |
| Move | slow radial push or orbital drift, under 1% of frame width per second | | slowness is the scale cue |
| Disk exposure | core 4 to 6 stops over mid grey, clipping to warm white | | the glow needs headroom |
| Glow and flare | Gaussians of σ = 1, 4, 16, 64 px (1080p), weights 0.5, 0.25, 0.15, 0.10, before the tone curve; faint veiling flare, no hard ghosts | mix 10 to 25% | a wide soft halo beside a razor-sharp ring |
| Shadow interior | exactly zero | | any lift kills it |

What makes the frames beautiful is restraint: near-symmetry, one warm hue against true black, a
hairline ring beside soft glow, long holds, few or no stars, and a tiny hard-lit craft for scale.

## 2. Why

- **Binet form, fixed Δφ.** [Bruneton 2020](https://arxiv.org/abs/2010.08735) uses this
  formulation (r_s units, critical value 4/27) and shows tables beating ray marching. The RK4 error
  figures and every row of the test table are our own runs.
- **Ring positions and brightness.** Our integration gives band edges 5.02, 5.19, 5.23 and 6.17,
  matching [Gralla, Holz and Wald 2019](https://arxiv.org/abs/1906.00873), who also give the e^−π
  narrowing, the 5% flux of the first ring and the 2 to 3 times brightening for transparent
  emission. [Johnson et al. 2020](https://arxiv.org/abs/1907.04329) treat the subrings.
- **Kerr.** Definitions and the Hamiltonian system are from Appendix A of
  [James et al. 2015](https://arxiv.org/abs/1502.03808). Our rescaled form holds the null
  condition to 1e-15 at start-up, reproduces 0.5904 rad at b = 10 as a → 0, and flips between
  capture and escape at Bardeen's critical impact parameters. The ISCO formula
  ([summary](https://en.wikipedia.org/wiki/Innermost_stable_circular_orbit)) returns 6, 1 and 9 at
  the limits.
- **Film choices.** The same paper, Section 4 and Appendix A.
- **g⁴.** Both papers rest on the invariance of I_ν/ν³; the real-time paper states the λ⁻⁵ form
  and T → gT for black bodies.
- **Disk colour.** The thin-disk law is standard
  ([Review: Accretion Disk Theory](https://arxiv.org/abs/1203.6851)); the real-time paper uses the
  same T⁴ ∝ u³(1 − √(3u)). Temperatures and colours are our evaluation with the fit of
  [Wyman et al. 2013](https://research.nvidia.com/publication/2013-07_simple-analytic-approximations-cie-xyz-color-matching-functions),
  checked against two standard white points. [NASA's 2019 visualisation](https://svs.gsfc.nasa.gov/13326/)
  and [Luminet 1979](https://ui.adsabs.harvard.edu/abs/1979A&A....75..228L/abstract) show the
  lopsided look with beaming on [U].
- **Stars.** The real-time paper filters one-star-per-texel cube maps by the pixel footprint and
  still lists occasional flicker and no motion blur as limits. The film renderer's Gaussian beam
  avoids both, so we copy that.
- **Star counts and photometry.** The [apparent magnitude tables](https://en.wikipedia.org/wiki/Apparent_magnitude);
  the exposure arithmetic is ours.
- **Wormhole.** [James et al. 2015b](https://arxiv.org/abs/1502.03809).
- **Atmosphere.** Constants, table sizes and step counts are from
  [Hillaire 2020](https://diglib.eg.org/handle/10.1111/cgf14050), which also reports about 250 ms
  to rebuild the 2008 method's tables on a GPU.

## 3. Reference implementations and reading

| Item | Use it for | Licence |
|---|---|---|
| [Bruneton, black_hole_shader](https://ebruneton.github.io/black_hole_shader/paper.pdf), [documented shader](https://ebruneton.github.io/black_hole_shader/black_hole/functions.glsl.html) | table layout, disk crossing logic, star filtering | BSD 3-clause [U]: read, do not copy |
| [James et al. 2015, CQG 32 065001](https://arxiv.org/abs/1502.03808) | Kerr equations, ray bundles, film decisions | paper; write our own code |
| [James et al. 2015, Am. J. Phys. 83 486](https://arxiv.org/abs/1502.03809) | wormhole | paper |
| [Gralla, Holz and Wald 2019](https://arxiv.org/abs/1906.00873) | image orders and brightness | paper |
| [Interactive visualization of a thin disc around a Schwarzschild black hole, 2012](https://arxiv.org/abs/1206.4259) | disk image geometry | paper |
| [Bruneton and Neyret, precomputed atmospheric scattering](https://ebruneton.github.io/precomputed_atmospheric_scattering) | reference atmosphere with tests | BSD 3-clause [U] |
| [Hillaire 2020](https://diglib.eg.org/handle/10.1111/cgf14050), [course slides](https://blog.selfshadow.com/publications/s2020-shading-course/hillaire/s2020_pbs_hillaire_slides.pdf) | our default atmosphere | paper |
| [starless](https://github.com/brandturner/starless) (fork of the original by rantonels) | the 3D force-law formulation in Python | check before reuse [U] |
| Recent, titles only, not read: [learned null geodesics, ICCV 2025](https://arxiv.org/abs/2507.15775); [TARTARUS, Sept 2026](https://arxiv.org/abs/2609.08989); [parallel Schwarzschild tracing, July 2025](https://arxiv.org/abs/2507.16165) | watch list | n/a |

Named without links (not fetched): Bardeen 1973 (Kerr shadow); Bardeen, Press and Teukolsky 1972
(ISCO); Page and Thorne 1974 (relativistic disk); Synge 1966 (shadow size); Bozza 2002 (strong
deflection limit); Ballesteros 2012 (B−V to temperature); Dormand and Prince 1980.

## 4. Open questions and traps

- **Camera frame against coordinates.** The commonest error: feeding the camera's local direction
  straight into coordinate equations. Test: shadow radius 45° at r = 6M.
- **Precision.** Derive sin δ from a cross product, and store near-critical rays against
  ln|b/b_c − 1|, not b.
- **Double beaming.** Shifting the black-body temperature and also multiplying by g⁴.
- **Sign of b_z when tracing backwards.** The side of the disk moving towards the camera must be
  the bright one.
- **Dimming the rings.** Wrong for an opaque disk: they are thin, not dark.
- **Winding noise.** Fine for a few seconds, shimmering by the end of a long shot.
- **Stars at honest exposure.** None beside a lit subject. Decide per shot.
- **Kerr near the axis and horizon.** Step counts spike and p_r diverges at the horizon: stop early.
- **Lensed scene objects.** A ship near the hole should itself be lensed. Composite it in flat
  space only beyond about 50M and away from the line through the hole.
- **Unverified here** (the page-fetch budget ran out): Saturn's ring figures, the B−V mixture, the
  galactic band constants, code licences, on-set film practices.
- **Untested by us:** Kerr timing in C++, the two-phase noise blend, the magnification clamp, bloom
  weights.
- **Out of scope:** views from inside the horizon, thick disks, jets.
