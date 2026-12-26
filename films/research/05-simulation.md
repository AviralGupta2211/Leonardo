# Physical simulation for film shots: from-scratch C++, 4 cores, minutes

Research note 05, 25 December 2026. Units: metres, seconds, kilograms, +Y up, g = 9.81 m/s².

Trust marks: **[V]** checked today against the linked source. **[R]** recalled from the linked
source, not re-read today (the shared web-fetch budget ran out part-way). **[E]** our own estimate,
derivation or design. Every cost figure is [E], from operation counts and not a stopwatch.

## 1. What to do

### 1.1 Rules every solver follows

1. Run once in `Film::build` with a fixed step that never depends on the frame asked for. Store
   samples at a fixed rate; look them up by time.
2. Outer step h = 1/120 s: it divides 24, 30 and 60 fps. Substeps go inside it. Solvers with a
   speed limit on the step take h / n, with the smallest whole n that meets it.
3. Simulate in `double`; store `float` or quantised integers.
4. The baked file is the truth, named by a hash of parameters, seeds and a solver version. Piles
   are chaotic, and compilers and CPUs round differently. Require identical bytes from one binary
   on one machine at 1, 2 and 4 threads; across machines, ship the file.
5. Threads: fixed index ranges, pre-sized output arrays, sums in index order, constraint solving
   on one thread, nothing ordered by pointer value.
6. Bake in layers: rigid → debris → dust; water → whitewater. A later pass reads the earlier bake.
7. Slow motion: bake at least one stored step per rendered frame.

### 1.2 Defaults at a glance

| Effect | Method | Step | Fits 4 cores | 10 s shot [E] |
|---|---|---|---|---|
| Rigid bodies | Soft step: substepped sequential impulses, soft contacts, relax | 1/120 s, 4 substeps | 1,000–10,000 bodies | 1 min per 1,000 awake bricks |
| Destruction | Voronoi cells glued into compounds; bonds break on impulse | same | 200–2,000 pieces, 10⁵ debris | plus 1–2 min |
| Shallow water | Finite volume, HLL flux, hydrostatic reconstruction | 0.25 Δx / (speed + √(g h)) | 512² to 1024² | 20 s to 6 min |
| Splashing water | APIC particles, MAC grid, pressure projection | particles cross ≤ 2 cells | 0.5–2 million particles | 3–10 min |
| Open ocean | FFT of JONSWAP/TMA spectrum, closed form in time | none | 512², 2–3 cascades | 0.1–0.5 s per frame, no bake |
| Smoke, fire | MAC grid, MacCormack, multigrid-preconditioned CG | 1–2 per frame | 96×192×96 to 128×256×128 | 2–8 min |
| Cloth, rope, soft bodies | XPBD, small steps | 1/480 to 1/960 s | 10,000–40,000 vertices | under 1 min |
| Snow, sand, mud | MLS-MPM, explicit | about 10⁻⁴ s | 100,000–200,000 particles | 15–35 min |

### 1.3 Rigid bodies

**Use soft step:** sequential impulses with warm starting, run as substeps, with soft contact
constraints and a relax pass. Box2D v3 adopted it after its author compared eight solvers [V];
Box3D (alpha, announced 30 June 2026, a 3D fork of Box2D) lists a sub-stepping solver [V].

Per outer step:

1. Broad phase, then narrow phase once: manifolds of up to four points, each with a feature id.
   Copy last step's accumulated impulses to points with the same id.
2. Four substeps of h_s = 1/480 s: integrate velocities → warm start → solve with bias (joints,
   friction rows, normal rows last) → integrate positions → solve again with bias off (relax).
   Separation is recomputed each substep from anchors fixed in the bodies, with the normal fixed.
3. Restitution pass, store impulses, update sleep timers.

```cpp
struct Soft { double bias_rate, mass_scale, impulse_scale; };
inline Soft make_soft(double hertz, double zeta, double h) {       // h: substep, s
    if (hertz <= 0) return {0, 1, 0};
    double w = 6.283185307179586 * hertz, a1 = 2 * zeta + h * w, a2 = h * w * a1, a3 = 1 / (1 + a2);
    return {w / a1, a2 * a3, a3};
}
// One normal row. sep: separation now (m, negative = overlap). vn: relative normal speed (m/s).
// lambda: accumulated impulse (N s). Returns the impulse to apply along the normal.
inline double solve_normal(double vn, double sep, double m_eff, double& lambda, const Soft& k,
                           double h, bool use_bias, double slop = 0.005, double push = 3.0) {
    double bias = 0, ms = 1, is = 0;
    if (sep > 0) bias = sep / h;                    // speculative: may close the gap, no more
    else if (use_bias) {
        bias = std::max(k.bias_rate * std::min(sep + slop, 0.0), -push);
        ms = k.mass_scale; is = k.impulse_scale;
    }
    double d = -m_eff * ms * (vn + bias) - is * lambda;
    double next = std::max(lambda + d, 0.0);
    d = next - lambda; lambda = next; return d;
}
```

| Setting | Default, as in Box2D v3 [R] |
|---|---|
| Contact stiffness | min(30 Hz, 0.25 / h_s); up to 60 Hz for a harder look |
| Contact damping ratio | 10 |
| Push-out speed cap | 3 m/s |
| Slop; speculative margin | 5 mm; 20 mm; scale with object size |
| Restitution applied above | 1 m/s approach speed |
| Sleep | under 0.05 m/s for 0.5 s |
| Mixing | friction √(μ_a μ_b), restitution max(e_a, e_b) |

**What keeps a wall of 1,000 bricks standing:**

1. Warm starting through persistent feature ids. Nothing matters more.
2. Four-point manifolds on faces: deepest point, farthest from it, then the two maximising area.
3. Substeps instead of iterations.
4. Soft contacts, relax, slop and the push-out cap together, so overlap leaves gently and
   position correction never becomes velocity.
5. Build the wall in exact contact, at rest and asleep. It wakes when hit. Never drop it in.
6. Touching bodies within a 10:1 mass ratio; pieces between 0.1 and 10 m.
7. Restitution 0, μ 0.6–0.8, courses offset by half a brick.
8. Contacts in a fixed order (sorted by body ids); bottom-to-top is worth testing [E].
9. Solve the gyroscopic term implicitly or drop it; the explicit form gains energy [R].

**Friction.** Coulomb, two tangent rows per point; clamp the length of the tangent impulse vector
to μ λ_n (a cone, not a box). One coefficient for static and kinetic. Give round debris rolling
resistance, torque limit μ_r r λ_n with μ_r 0.01–0.05 [E], or it rolls forever.

**Fast projectiles.** A body needs care when speed × h exceeds half its smallest extent.
Speculative contacts (the `sep > 0` branch) catch most cases. For a flagged bullet use conservative
advancement: t ← t + d / (|v_rel| + |ω_A| r_A + |ω_B| r_B), d the GJK distance, until d < slop;
move the bullet there and let the next step resolve the hit. For one hero impact, raise substeps
for 0.2 s instead: n = ceil(speed × h / (0.5 × wall thickness)).

**Contact generation.**

- Box–box: separating-axis test on 15 axes (3 + 3 face normals, 9 edge cross products, skipping
  near-parallel edges). Prefer faces: use an edge axis only if
  s_edge > 0.90 s_face + 0.5 slop [R, Gregorius].
- Face contact: the reference face has the least penetration; the incident face on the other body
  is the most anti-parallel; clip it against the reference face's side planes; keep points within
  the margin; reduce to four.
- Edge contact: closest points of the two edges, one point.
- Convex hulls (Voronoi pieces): the same test, pruning edge pairs with the Gauss-map test and
  starting from last step's axis. Collide small distant debris as boxes.

**Sleeping.** Union-find islands over contacts and joints; an island sleeps when every body is
under the threshold. A sleeping body costs nothing, stores nothing and cannot shimmer.

**Cost [E].** 1,000 awake bricks: 30–50 ms per outer step on one core (12,000 contact points × 3
rows × 3 passes × 4 substeps, plus narrow phase). Thread only the narrow phase.

### 1.4 Destruction

1. **Pre-fracture.** Voronoi cell of a seed: start from the container polyhedron, clip by the
   bisector plane of each neighbour, nearest first; stop when the next seed is farther than twice
   the cell's farthest vertex. Convex cells give exact mass and cheap collision. Seed densely at
   the hit. To avoid the Voronoi look: glue cells into chunks, stretch seed space 5–10× along the
   grain for wood, use ring-and-spoke seeds for glass, roughen interior faces in the render mesh
   only. In a brick wall the bricks are the pieces.
2. **Bonds.** A graph with one edge per shared face of area A. Bonded pieces form one rigid
   compound, so an intact structure has nothing to solve and cannot sag. On a contact impulse J,
   break each bond at distance d where J f(d) / A > S, f = 1 / (1 + (d / R)²). Flood-fill; every
   component with no path to an anchored piece becomes a body with
   v = v_c + ω × (c_piece − c_body). Start at S = ρ ℓ v_break, ℓ the piece size, v_break
   2–10 m/s [E]. Keep breakable joints for a few large parts only.
3. **Debris.** Each broken face emits 200–2,000 particles per m² [E] at the body's velocity plus
   0.5–3 m/s in a cone about the face normal; sizes 2–50 mm on a power law. Ballistic with drag;
   collide with ground and large pieces only.
4. **Dust.** Add smoke density at breaking faces, behind pieces moving over 2 m/s for up to 1 s,
   and at ground impacts in proportion to impulse. Near-zero buoyancy: it hangs 5–20 s.

**Staging so it reads:**

- Show the cause, then 2–6 frames of anticipation (cracks, a spit of dust) before pieces move.
- Three sizes in frame: 5–10 chunks carrying the silhouette, 50–200 mid pieces, thousands of small
  ones, then dust. Large moves slowly, small moves fast.
- Hold dust back 0.2–0.5 s or blow it off-lens. Backlight dust, rim-light chunks.
- Check timing against t = √(2H / g): a 30 m fall takes 2.5 s.
- Lock the camera or push in slowly; let the collapse cross the frame; hold the aftermath.
- Direct it: seed fractures where the action is; keep hero pieces kinematic at first and release
  them with a chosen velocity and spin; delete pieces that cross the lens.

### 1.5 Water at three scales

**Shallow water** holds while wavelength exceeds about 20 depths. State per cell: h, hu, hv over
bed height b. The default scheme gives bores, dam-break fronts and run-up on dry ground, never
goes negative, and keeps a lake at rest over rough terrain.

```cpp
// x-face between cells L and R; u is the speed across the face, v along it. Outputs: mass flux,
// normal momentum flux as each side sees it, transverse momentum flux. Zero u, v where h < h_dry.
inline void swe_face(double hL, double uL, double vL, double bL, double hR, double uR, double vR,
                     double bR, double g, double& fh, double& fu_L, double& fu_R, double& fv) {
    double bs = std::max(bL, bR);
    double hl = std::max(0.0, hL + bL - bs), hr = std::max(0.0, hR + bR - bs);
    double cl = std::sqrt(g * hl), cr = std::sqrt(g * hr);
    double sl = std::min(uL - cl, uR - cr), sr = std::max(uL + cl, uR + cr), fu;
    double mL = hl * uL, mR = hr * uR;
    double pL = mL * uL + 0.5 * g * hl * hl, pR = mR * uR + 0.5 * g * hr * hr;
    if (sl >= 0)      { fh = mL; fu = pL; fv = mL * vL; }
    else if (sr <= 0) { fh = mR; fu = pR; fv = mR * vR; }
    else { double k = 1.0 / (sr - sl);
        fh = (sr * mL - sl * mR + sl * sr * (hr - hl)) * k;
        fu = (sr * pL - sl * pR + sl * sr * (mR - mL)) * k;
        fv = (sr * mL * vL - sl * mR * vR + sl * sr * (hr * vR - hl * vL)) * k; }
    fu_L = fu + 0.5 * g * (hL * hL - hl * hl);
    fu_R = fu + 0.5 * g * (hR * hR - hr * hr);
}
// cell i: U -= dt/dx * (face i+1/2 as L sees it - face i-1/2 as R sees it); same along z
```

- Δt = 0.25 Δx / max(|u| + √(g h)) in 2D. h_dry = 10⁻⁴ × typical depth.
- Bed friction, semi-implicit: hu ← hu / (1 + Δt g n² |u| / h^(4/3)); n = 0.013 concrete, 0.03
  natural bed [R].
- At least 10 cells across the narrowest channel.
- **Virtual pipes** where momentum does not matter (slow flooding, puddles, erosion): per pipe
  f ← max(0, f + Δt A g Δh / l); scale a cell's four outflows by
  K = min(1, d l_x l_y / (Σf Δt)); d += Δt (Σ in − Σ out) / (l_x l_y) [V]. Set A = face depth ×
  cell width so waves travel at √(g d); keep Δt ≤ Δx / √(2 g d_max) [E]. No bores.
- **Floating bodies.** Water on body: at each hull sample of area A_i and depth s_i, force
  ρ g s_i A_i up, plus drag −½ ρ C_d A_i |v_rel| v_rel, C_d ≈ 1. Body on water: when submerged
  depth over a cell changes, move that volume to neighbouring cells and pull the water velocity
  toward the body's [R, simplified from Chentanez and Müller].

**Particles.** Default: APIC transfers (FLIP blended 0.97 for a livelier, noisier splash), MAC
grid, 8 particles per cell, pressure by conjugate gradient with MIC(0) (τ = 0.97, σ = 0.25 [R]),
free surface p = 0 with the ghost-fluid correction, solids as normal-velocity conditions on
voxelised faces. The thinnest sheet is 1–2 cells; a human-scale splash wants Δx of 1–2 cm.

APIC/FLIP carries 0.5–2 million particles through a 10 s shot in about 10 minutes [E], at about
1/100 s per step. Position-based fluids or SPH manage 100,000–300,000 in the same time: simpler,
spongier. Weakly compressible MPM needs a sound speed ten times the top speed, so 200–400 substeps
per frame: not for water.

**Open ocean.** Nothing is stepped or baked: every wave has a closed form in time.

- Spectrum [V]: JONSWAP, S(ω) = α g² ω⁻⁵ exp(−1.25 (ω_p/ω)⁴) γ^r,
  r = exp(−(ω − ω_p)² / (2 σ² ω_p²)), α = 0.076 (U² / (F g))^0.22, ω_p = 22 (g² / (U F))^(1/3),
  γ = 3.3, σ = 0.07 below the peak, 0.09 above; U wind speed, F fetch.
- Depth d under half the peak wavelength: multiply by the TMA factor, ω_h = ω √(d/g): ½ ω_h² up
  to 1, then 1 − ½ (2 − ω_h)² up to 2, then 1 [V].
- Spreading [V]: D(θ) = Q(s) |cos(θ/2)|^(2s), Q normalising the integral to 1;
  s = s_p (ω/ω_p)⁵ below the peak, s_p (ω/ω_p)^(−2.5) above, s_p = 11.5 (ω_p U / g)^(−2.5).
- Amplitude of one FFT bin (skip k = 0) [V]: a = N(0,1) √(2 S_k Δk²), Δk = 2π / L,
  S_k = S(ω) D(ω, θ) (dω/dk) / k, with dω/dk = g / (2ω) in deep water. With a uniform random
  phase φ: c(t) = a e^(i(φ − ω t)); height = Re ifft(c); horizontal shift = Re ifft(i (k/|k|) c).
  The amplitude can be negative, so never pass it to `std::polar`.
- ω² = (g k + (σ/ρ) k³) tanh(k d), σ = 0.074 N/m [V]; the k³ term matters below 5 cm.
- Position = x + λ × shift. λ = 1 is physical (a sum of Gerstner waves); use 0.8–1.3.
- Folding: J = (1 + λ ∂D_x/∂x)(1 + λ ∂D_z/∂z) − (λ ∂D_x/∂z)². One wave gives J_min = 1 − λ k a.
- Foam where J < J₀, with J₀ set so the covered fraction equals the whitecap fraction
  W = 3.84×10⁻⁶ U^3.41: 1% at 10 m/s, 4% at 15, 10% at 20 [R]. Persistence without state:
  foam(t) = max over j = 0…15 of cover(t − 0.2 j) e^(−0.2 j / τ), τ 1–3 s [E].
- Patch side ≥ 6 peak wavelengths, N = 512. Add cascades with non-overlapping wavenumber bands and
  unrelated sides (500, 67, 9.1 m) to hide tiling.
- Anchor: U = 10 m/s, F = 100 km: peak period 6.2 s, wavelength 61 m, significant height
  1.6–2.1 m [E].
- Phillips is for quick looks: its constant A is arbitrary, so height changes with N and L.
- Gerstner sums: under 100 waves, or point queries. Loops form when Σ k_i a_i > 1.

### 1.6 Turning water into a surface

- **Height field, ocean:** mesh the grid; normals from analytic slopes (ifft of i k c). Near
  triangles 1–2 pixels. Drop wavelengths under two pixel footprints and add their slope variance
  to roughness. Where h < h_dry, push the surface just under the terrain for a clean shoreline.
- **Particles:** field grid at half the particle spacing, then:
  1. Hero water, anisotropic kernels [R]: smoothed centres
     x̄_i = (1 − λ) x_i + λ Σ w_ij x_j / Σ w_ij, λ 0.9–1; weighted covariance within radius 2h;
     eigen-decompose; σ̃_k = max(σ_k, σ_1 / k_r); Σ̃ = k_s diag(σ̃), or k_n I with fewer than N_ε
     neighbours; kernel matrix G = R Σ̃⁻¹ Rᵀ / h. k_r = 4, k_s = 1400, k_n = 0.5, N_ε = 25.
  2. Fast path: minimum of sphere distances, then dilate, 2–4 Gaussian passes, erode.
  3. Mesh with surface nets: one vertex per cell with a sign change, at the mean of its edge
     crossings; one quad per sign-changing edge. No 256-case table to mistype. Marching cubes
     only with a generated, tested table.
- **Whitewater** from particles [R, Ihmsen]: trapped air Σ |v_ij| (1 − v̂_ij·x̂_ij) W; wave crest
  Σ (1 − n̂_i·n̂_j) W where the surface is convex and v̂_i·n̂_i ≥ 0.6; kinetic energy ½ m v².
  Clamp each with Φ(I) = (min(I, τ_max) − min(I, τ_min)) / (τ_max − τ_min); emit
  n = Φ_k (k_ta Φ_ta + k_wc Φ_wc) Δt. Under 6 fluid neighbours is spray (ballistic); 6–20 foam
  (rides the surface, lives 2–5 s); more is bubbles (fluid velocity, buoyancy, drag). Starting
  clamps 5–20, 2–8, 5–50.
- On height fields: foam where |u| / √(g h) > 1, at steep fronts, or where J < J₀.
- Render whitewater as a bright density volume; bake it as density grids.

### 1.7 Smoke, fire and explosions

Each step: sources → forces → advect → project.

- **Grid:** MAC staggered, sides multiples of 16, open top and sides (p = 0), solid floor, in a
  box that follows the smoke.
- **Advection:** MacCormack (forward, backward, correct, clamp to the forward stencil's range).
- **Step:** u_max Δt / Δx ≤ 4: 1–2 per frame for smoke, 4–10 for an explosion.
- **Pressure:** conjugate gradient. MIC(0) up to about 96³ (iterations grow with the grid side).
  Above that a multigrid V-cycle preconditioner: damped Jacobi ω = 2/3, 2 sweeps down and up,
  coarsen to 8³; 10–20 iterations at any size [R]. Stop at 10⁻⁴ of the initial max residual.
- **Buoyancy:** a_y = g (T − T_amb) / T_amb − g κ s, s the soot or dust load. Gas at 600 K in
  300 K air accelerates upward at 1 g.
- **Vorticity confinement:** f = ε Δx (N × ω), N = ∇|ω| / |∇|ω||, ε in 1/s; keep ε Δt in
  0.05–0.3 [E]. It sharpens vortices that exist; it does not make turbulence.
- **Detail, in order:** MacCormack; resolution; an up-res pass advecting density alone on a 2–3×
  grid with interpolated velocity plus curl noise, each octave 0.56 (2^(−5/6)) of the last [R],
  scaled by local speed; advection–reflection if still soft.
- **Combustion:** fuel f, temperature T, soot s. While T > T_ign burn b = min(f, r Δt): f −= b,
  T += c_T b, s += c_s b, and add divergence c_div b / Δt to the pressure right-hand side (burnt
  gas takes 5–8 times the volume). Cool by dT/dt = −c ((T − T_amb) / (T_max − T_amb))⁴ [R].
  Emit by Planck above about 1,000 K.
- **Explosion:** a fuel sphere at T_max with a divergence pulse over 2–4 frames, then a buoyant
  fireball. No shock is simulated; fake the ring.

| Grid | Reads as | Step on 4 cores [E] |
|---|---|---|
| 64×128×64 | blocking only | 0.1 s |
| 96×192×96 plus 2× up-res | mid shots | 0.4 s |
| 128×256×128 plus 2× up-res | hero | 1 s |

### 1.8 Cloth, rope and soft bodies

XPBD with small steps: n substeps, one pass over the constraints in each. Distance constraint
with inverse masses w, compliance α in m/N (0 is rigid) and unit direction n from point 0 to 1:
Δλ = −(length − rest) / (w₀ + w₁ + α / h²), then x₀ −= w₀ Δλ n and x₁ += w₁ Δλ n. The h² under α,
and λ restarting at zero each substep, are where implementations go wrong.

- 20–40 substeps per frame; then v = (x − x_prev) / h, damped by v ×= 1 − c h.
- Stretch compliance 0. Bending as a distance across each shared edge, compliance 0.001–1 m/N by
  look. A mass m on compliance α stretches m g α.
- Wind per triangle: ½ ρ_air C_d A (v_rel·n) |v_rel·n| along n.
- Collide against the baked rigid transforms (one-way). Self-collision: vertex spheres on a hash
  grid, speed capped so no vertex crosses a fifth of the thickness per substep [R].
- Rope: particles, distance constraints, a bend constraint between i and i + 2, ordered from the
  anchor outward; 40 or more substeps under a heavy load.
- Soft bodies: tetrahedra with edge distance constraints (compliance sets softness) and a volume
  constraint C = 6 (V − V₀) at compliance 0; skin the render mesh to the tetrahedra.

### 1.9 Sand, snow and mud

MLS-MPM with APIC transfers, explicit, Δt ≤ 0.3 Δx / √((λ + 2μ) / ρ). Snow constants [R]:
E = 1.4×10⁵ Pa, ν = 0.2, ρ = 400 kg/m³, critical compression 0.025, critical stretch 0.0075,
hardening 10. Wave speed is 20 m/s loose and about 50 m/s packed [E], so 2 cm cells need about
350 substeps per frame.

Within reach at 100,000–200,000 particles: a snowball hit, a footprint, a mud splat. Out of reach:
an avalanche, a beach. There, deform a height field (move material downhill wherever slope exceeds
tan 30–35°) and throw ballistic particles. MPM shares particle-grid transfers with APIC water and
needs a 3×3 SVD.

### 1.10 Coupling rigid bodies and fluids

| Shot | Coupling | How |
|---|---|---|
| Object falls into water | solid drives fluid | bake the body with extra drag under water; voxelise it each substep; set face normal velocities |
| Crates on a flood, boat on a lake | weak two-way | buoyancy and drag on the body; displacement and velocity on the water; alternate |
| Ship on open ocean | fluid drives solid | buoyancy at 50–200 hull points from the closed-form ocean; add a foam wake |
| Rubble and dust | solid drives smoke | pieces set grid velocity and emit density |
| Light object in violent water | strong coupling | avoid, or stabilise with m_eff = m + 0.5 ρ V_submerged [E] |

Order: step bodies with fluid forces from the previous step, then the fluid around the new bodies.

### 1.11 Baking

| Data | Record | Reading between steps |
|---|---|---|
| Rigid transform | position 3 × float32; rotation as smallest-three quaternion in 64 bits; 20 bytes; skip sleeping spans | lerp position; normalised lerp of quaternions, flipping sign if the dot is negative; never cubic |
| Height field | uint16 per cell over the shot's range, wet bounding box, 48 Hz | linear, or Hermite with stored ∂h/∂t |
| Particles | 3 × uint16 in the frame's box plus 3 × int8 velocity; 9 bytes | x + v δ from the nearest step; no ids |
| Surface mesh | one per frame with per-vertex velocity | vertex + v δ; never blend two meshes |
| Density grid | 8³ blocks, empty ones skipped, uint8 of √density; velocity at half resolution | advected: ρ(x, t + δ) = ρ(x − u δ, t) |
| Ocean | seed and parameters | exact at any time |

1,000 bodies for 10 s at 120 Hz is 24 MB. A million particles at 24 Hz for 10 s is over 2 GB:
bake the mesh or the density grid instead. One file per pass: header (magic, version, key hash,
dt, counts, ranges), offset table, records; memory-map it. Lookup: s = clamp((t − t₀) / dt, 0,
n − 1), i = min(floor(s), n − 2), blend s − i.

### 1.12 Scale and believability

Gravity sets the clock: times scale as √(L / g).

| Size L | Fall from L | Deep-water wave of length L |
|---|---|---|
| 0.1 m | 0.14 s | 0.25 s period |
| 1 m | 0.45 s | 0.8 s |
| 10 m | 1.4 s | 2.5 s |
| 100 m | 4.5 s | 8 s |

Miniatures are shot at 24 × √(scale) frames per second: 1:16 at 96. A simulation looks small when:

1. **Time is too fast.** Dominant waves with a 1 s period are a pool, not a sea.
2. **Surface tension did not scale.** Capillary length √(σ / (ρ g)) is 2.7 mm; falling drops top
   out near 6 mm; spray breaks up when ρ_air v² d / σ passes about 12 (7 mm at 10 m/s, under 1 mm
   at 30 m/s). Blobs the size of a head mean a miniature.
3. **Viscosity did not scale.** Large flows are turbulent, finely detailed and white. Coarse grids
   add numerical viscosity, so low-resolution smoke and water read small and syrupy.
4. **Strength did not scale.** Self-weight stress grows with L: large things crumble into many
   pieces and dust.

Rules for large: metres and real g; never change gravity (slow the camera instead); smallest
visible feature under 1/100 of the event [E]; mist and whitewater on fast water; dust that lingers;
slow big pieces among fast small ones; deep focus, haze, a camera at believable speed.

### 1.13 Tests with analytic answers

| Solver | Test | Expected |
|---|---|---|
| Rigid | free fall, symplectic Euler | y_n = y₀ − ½ g t_n (t_n + h), exact |
| Rigid | box on a slope | rests if tan θ ≤ μ, else a = g (sin θ − μ cos θ) |
| Rigid | sphere rolling down a slope | a = (5/7) g sin θ |
| Rigid | resting stack of 10 | ground impulse per step = M g h within 1%; no drift from 2 s to 10 s |
| Rigid | spin about the middle axis | angular momentum constant; the flip appears |
| Rigid | 300 m/s sphere at a 1 cm wall | it hits |
| Rigid | same run at 1, 2, 4 threads | identical hash |
| Fracture | cells of a box | volumes sum to the box; inertia m (b² + c²) / 12; splitting conserves momentum |
| Shallow water | lake at rest over bumps | speed under 10⁻⁸ m/s; volume constant |
| Shallow water | dam break, dry bed | h = (2 √(g h₀) − x/t)² / (9 g); u = ⅔ (x/t + √(g h₀)); depth at the dam 4h₀/9 |
| Shallow water | plane surface in bowl h₀ (x/a)² | oscillates at ω = √(2 g h₀) / a |
| Ocean | one wave | crest speed √(g / k); J_min = 1 − λ k a |
| Ocean | full spectrum | 4 × standard deviation of height = 4 √(Σ S_k Δk²) within a few % |
| Particles | tank at rest | stays at rest; p = ρ g depth; volume within 2% |
| Particles | first sloshing mode, tank L × H | ω² = g k tanh(k H), k = π / L (1 m × 0.5 m: 1.18 s) |
| Smoke | uniform warm air, closed box | no motion |
| Smoke | Poisson solve of cos πx cos πy cos πz | error falls 4× when N doubles |
| XPBD | mass on a compliant link | stretch m g α |
| MPM | particle–grid round trip | linear and angular momentum to 10⁻⁶ |
| Coupling | floating box of draft d | heave period 2π √(d / g) |

## 2. Why

- **Soft step.** Catto's comparison ends with the substepped soft solver chosen for Box2D v3; he
  reports trouble getting friction to work with XPBD, and bodies floating far from the origin
  until he reformulated it [V] ([Solver2D](https://box2d.org/posts/2024/02/solver2d/)). The soft
  formulas and the relax pass are from that post [V]. The XPBD rigid-body paper runs 20 substeps
  of one iteration, and its authors list tall stacks and piles as future work [V]
  ([Müller et al. 2020](https://matthias-research.github.io/pages/publications/PBDBodies.pdf)).
  Substeps beat iterations: [Small steps](https://diglib.eg.org/handle/10.1145/3309486-3340247)
  [R]. Defaults: Box2D v3 source and [manual](https://box2d.org/documentation/md_simulation.html)
  [R].
- **Recent.** [Box2D 3.1](https://box2d.org/posts/2025/04/box2d-3.1) (April 2025): rolling
  resistance, continuous collision about twice as fast, cross-platform determinism [V].
  [Box3D](https://box2d.org/posts/2026/06/announcing-box3d/): sub-stepping, continuous collision,
  graph colouring, double-precision positions, determinism, replay; alpha [V].
  [Augmented vertex block descent](https://graphics.cs.utah.edu/research/projects/avbd/)
  (SIGGRAPH 2025) claims hard constraints, stacking with friction and high stiffness ratios [V];
  younger and heavier to write, and its demo licence is not stated on the page. Watch it.
- **Contacts.** Gregorius
  ([contact creation](https://media.steampowered.com/apps/valve/2015/DirkGregorius_Contacts.pdf),
  [separating axes](https://gdcvault.com/play/1017646/contactUs)); Catto on
  [continuous collision](https://box2d.org/files/ErinCatto_ContinuousCollision_GDC2013.pdf),
  [gyroscopic terms](https://box2d.org/files/ErinCatto_NumericalMethods_GDC2015.pdf) and
  [determinism](https://box2d.org/posts/2024/08/determinism/). All [R].
- **Destruction.** Film tools pre-fracture, glue with a constraint network and layer debris and
  dust as later passes ([Houdini overview](https://www.sidefx.com/docs/houdini/destruction/overview.html),
  [constraints](https://sidefx.com/docs/houdini/destruction/constraints.html),
  [debris dust](https://www.sidefx.com/docs/houdini/shelf/spyro_debrisdust.html)); compounds of
  convex cells are from [Müller, Chentanez and Kim 2013](https://history.siggraph.org/?p=108389).
  All [R].
- **Shallow water.** Pipes: [Mei, Decaudin and Hu 2007](https://core.ac.uk/download/52631892.pdf)
  [V]; it keeps pipe area constant, and tying area to depth is our change. Hydrostatic
  reconstruction: [Audusse et al. 2004](https://dblp1.uni-trier.de/rec/journals/siamsc/AudusseBBKP04.html);
  second-order alternative: [Kurganov and Petrova 2007](https://www.doi.org/10.4310/CMS.2007.V5.N1.A6);
  tests: [SWASHES](https://arxiv.org/pdf/1110.0288); bodies:
  [Chentanez and Müller 2010](https://matthias-research.github.io/pages/publications/hfFluid.pdf).
  All [R].
- **Particles.** [FLIP](https://www.cs.ubc.ca/~rbridson/docs/zhu-siggraph05-sandfluid.pdf) and
  [APIC](https://www.math.ucla.edu/~cffjiang/research/apic/paper.pdf) solve pressure once per step
  and are limited by particle speed; a weakly compressible solver is limited by a sound speed ten
  times higher [E].
- **Ocean.** Spectra and the amplitude rule:
  [Horvath 2015](https://cdn.shopify.com/s/files/1/0134/1131/9867/files/EmpiricalDirectionalWaveSpectra_DigiPro2015_Jun20_2015_Optimized.pdf)
  [V], which finds the older spectrum a poor fit that needs damping at high wavenumber. Choppy
  shift and Jacobian:
  [Tessendorf 2004](https://jtessen.people.clemson.edu/reports/papers_files/coursenotes2004.pdf)
  [R]. Whitecaps:
  [Monahan and O'Muircheartaigh 1980](https://researchrepository.universityofgalway.ie/entities/publication/955c2fc7-e4f6-4a44-ab15-7e7073732378)
  [R] and Tessendorf's
  [whitecap note](https://jtessen.people.clemson.edu/reports/papers_files/whitecap_fraction.pdf).
- **Surfacing.** [Yu and Turk](https://faculty.cc.gatech.edu/~turk/my_papers/sph_surfaces.pdf);
  [surface nets](https://0fps.net/2012/07/12/smooth-voxel-terrain-part-2/) after
  [Gibson](https://www.merl.com/publications/docs/TR99-24.pdf);
  [Ihmsen et al. 2012](https://cg.informatik.uni-freiburg.de/publications/2012_CGI_sprayFoamBubbles.pdf),
  clamps from [SPlisHSPlasH](https://splishsplash.readthedocs.io/en/latest/FoamGenerator.html).
  All [R].
- **Smoke.** [Fedkiw, Stam and Jensen 2001](https://www.graphics.stanford.edu/papers/smoke/);
  [Bridson's notes](https://www.cs.ubc.ca/~rbridson/fluidsimulation/2006/fluids_notes.pdf);
  [multigrid](https://pages.cs.wisc.edu/~sifakis/project_pages/mgpcg.html);
  [wavelet turbulence](https://www.cs.cornell.edu/~tedkim/WTURB);
  [curl noise](https://history.siggraph.org/?p=115355);
  [advection–reflection](https://history.siggraph.org/?p=100744);
  [fire](https://graphics.stanford.edu/papers/fire-sg02/);
  [explosions](https://history.siggraph.org/?p=115923). All [R].
- **Deformables, MPM, coupling.**
  [XPBD](https://matthias-research.github.io/pages/publications/XPBD.pdf);
  [snow](https://www.math.ucdavis.edu/~jteran/papers/SSCTS13.pdf);
  [sand](https://www.math.ucla.edu/~cffjiang/research/sand/paper.pdf);
  [MLS-MPM](https://www.math.ucla.edu/~cffjiang/research/mlsmpm/hu2018mlsmpm.pdf);
  [strong coupling](https://cs.uwaterloo.ca/~c2batty/papers/Batty07.pdf);
  [SPH boundary particles](https://history.siggraph.org/?p=110541). All [R].
- **Baking.** [Smallest three](https://www.gafferongames.com/post/snapshot_compression/) [R].
  Linear reads at 120 Hz misplace a ballistic arc by at most ½ g (1/240)² = 0.09 mm; a cubic
  through a bounce overshoots into the floor [E].
- **Scale.** The √scale rule is the Froude number v / √(g L) held fixed [E]; the crew's version:
  [cinematography.net](https://cinematography.net/edited-pages/MiniatureFormula.htm) (not re-read).

## 3. Reference implementations and reading

Read for structure; write our own code.

| Source | Use it for | Licence |
|---|---|---|
| [Box2D v3](https://github.com/erincatto/box2d) | soft step, islands, sleeping, continuous collision; small readable C | MIT |
| [Box3D](https://github.com/erincatto/box3d) | the same solver in 3D with hulls and meshes; alpha | not named in the announcement; check the repository |
| [Jolt Physics](https://cdn.jsdelivr.net/gh/jrouwe/joltphysics@master/README.md) | 3D manifolds, hull collision, deterministic threading | MIT [R] |
| Catto's talks: [impulses](https://box2d.org/files/ErinCatto_SequentialImpulses_GDC2006.pdf), [soft constraints](https://box2d.org/files/ErinCatto_SoftConstraints_GDC2011.pdf), [constraints](https://box2d.org/files/ErinCatto_UnderstandingConstraints_GDC2014.pdf) | deriving every row | slides |
| [Ten Minute Physics](https://matthias-research.github.io/pages/tenMinutePhysics/index.html) | XPBD cloth, soft bodies, self-collision, FLIP, one file each | MIT [R] |
| [Position-based dynamics course notes](https://animation.rwth-aachen.de/media/papers/2017-EG-CourseNotes.pdf), [neo-Hookean constraints](https://matthias-research.github.io/pages/publications/neohookean.pdf) | constraint catalogue | papers |
| [SPlisHSPlasH](https://splishsplash.readthedocs.io/en/latest/FoamGenerator.html) | SPH solvers, foam generator | MIT [R] |
| [Bridson, Fluid simulation for computer graphics](https://cs.ubc.ca/~rbridson/fluidsimulation) | the grid fluid text: MAC, level sets, MIC(0), FLIP | book |
| [Wavelet turbulence source](https://www.cs.cornell.edu/~tedkim/WTURB/source.html) | up-res reference | GPL [R]: read only |

## 4. Open questions and traps

**Uncertain: test before relying on it**

- All costs in 1.2. First job: time each solver at the listed sizes on the 4-core machine.
- Every [R] constant, above all the Box2D defaults, the anisotropic-kernel constants and the
  whitewater clamps.
- Whether 4 substeps hold a 1,000-brick wall through a hero impact, or 8 are needed.
- Whether the multigrid preconditioner keeps its iteration count with obstacles in the grid.
- The two JONSWAP fits disagree on wave height by about 30%. Log 4 √m₀ and judge by eye.

**Commonly done wrong**

- Cubic interpolation of baked rigid motion: it overshoots at contacts.
- Cross-fading two density grids or meshes for slow motion: it ghosts. Advect instead.
- `v = Δx / h` in XPBD with `float` and small h: rounding becomes velocity noise.
- The wrong sign on the choppy shift: rounded crests, sharp troughs. Check J_min = 1 − λ k a.
- Pressure solved to 10⁻⁸ for smoke: 10⁻⁴ looks the same.
- A scene in arbitrary units with g = 9.81: it is a miniature.
- Fused multiply-add: GCC forms it by default where the CPU has it, and clang by different rules,
  so builds disagree. `-ffp-contract=off` where it matters; never `-ffast-math` in a solver.
- Unordered containers iterated in a solver; parallel sums in thread order.
- Weak coupling with bodies much lighter than water: it oscillates and blows up.
- Shallow water for ripples on deep water: every wavelength travels at one speed. Use the FFT.
