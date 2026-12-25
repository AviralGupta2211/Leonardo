# Characters and creatures in films made from code

Written 2026-12-25 for the C++ film kit (`lk::rig`, `lk::anim`, `lk::check`).

**Verification status.** The shared web-fetch budget ran out, so few pages could be opened
(those are marked "read today"). Every link was confirmed to exist by search; other facts are
the sources as recalled, cross-checked by the calculations shown. *(unverified)* marks what needs
a second look. **Re-read each licence on its page before data is committed or shipped.**
Snippets are our own code, syntax-checked against `kit/core.h`.

## 1. What to do

### 1.1 Choose the route first

- Realistic human with a readable face (closer than a full shot): hybrid. Code blocks position
  and camera, a video model draws the person (1.10).
- Human under 1/4 of frame height, from behind or in silhouette: code, with a procedural gait
  (1.3) or licensed motion capture (1.5) on a simple body.
- Stylised character, robot, creature, vehicle, crowd: code, at any shot size.

**Shape, surface and motion must sit at the same level of realism, set by the weakest.** In code
the weakest is human motion, so lower shape and surface to match.

### 1.2 Skeletons and kinematics

- **Hierarchy.** Pelvis root with position and rotation; every other joint is a fixed offset in
  its parent's frame plus a rotation: `world[j] = world[parent] * translate(offset) * rotate(q)`.
  Store joints parent-first.
- **Rotations.** Unit quaternions in memory; hinges (knee, elbow, fingers, robot axes) hold one
  angle; Euler angles only at the BVH boundary and in hand-written poses. Before interpolating,
  negate one quaternion if their dot product is negative; nlerp when the dot exceeds 0.9, else
  slerp. Limits use the swing and twist split about the bone axis.
- **Proportions** as fractions of stature H (Drillis and Contini, as tabulated by Winter): hip
  joint height 0.530, knee 0.285, ankle 0.039 (thigh 0.245, shank 0.246); foot length 0.152,
  width 0.055; shoulder height 0.818; upper arm 0.186, forearm 0.146, hand 0.108; shoulder width
  0.259, hip width 0.191; eyes 0.936, chin 0.870. Leg length L = 0.53 H (0.93 m at 1.75 m).

| Problem | Default | Numbers |
|---|---|---|
| Arm or leg | Analytic two-bone IK (below) | Exact. Cap reach at 0.985 of chain length |
| Spine, neck, tail, tentacle | FABRIK: a pass back from the target, a pass forward from the root, each restoring bone lengths | At most 10 passes, stop at 1 mm; if out of reach lay the chain straight |
| Chain of hinges (robot arm, finger) | CCD, tip to root | Clamp to the limit each step, at most 15 degrees per step, 20 passes |
| Whole body | Layers: pelvis from the feet, legs, spine, arms, head look-at | General solver only if layers fail: `dq = Jᵀ(JJᵀ + k²I)⁻¹e`, k 0.1 to 0.5 |

```cpp
// Middle joint (knee, elbow) of a two-bone chain. a: root joint, t: wanted end position,
// hint: any point on the side the joint bends toward (knee: in front; elbow: behind).
inline Vec3 two_bone_mid(Vec3 a, Vec3 t, Vec3 hint, float l1, float l2, Vec3* end_out = nullptr) {
    Vec3 at = t - a;
    float d = length(at);
    Vec3 n = d > 1e-6f ? at / d : Vec3(0, -1, 0);
    d = clampf(d, std::fabs(l1 - l2) + 1e-4f, (l1 + l2) * 0.985f);   // never fully straight
    float x = (l1 * l1 - l2 * l2 + d * d) / (2.0f * d);             // law of cosines
    float h = std::sqrt(std::max(0.0f, l1 * l1 - x * x));
    Vec3 hv = hint - a;
    Vec3 u = normalize(hv - n * dot(hv, n));                        // bend direction
    if (end_out) *end_out = a + n * d;                              // where the end really lands
    return a + n * x + u * h;
}
// Soft reach for arms and swinging legs: eases into full extension. Pass chain = 0.985 (l1 + l2).
inline float soft_reach(float d, float chain, float soft = 0.08f) {
    float s = soft * chain, da = chain - s;
    return d <= da ? d : da + s * (1.0f - std::exp(-(d - da) / s));
}
```

Solve joint positions, then aim each bone along its segment. Never use soft reach on a planted
foot (it leaves its mark): lower the pelvis until the leg reaches.

**Human joint limits** in degrees, rounded from clinical tables (AAOS, CDC):

| Joint | Limits |
|---|---|
| Knee; elbow | Flexion 0 to 140; 0 to 145. Never negative. Forearm twist ±80 |
| Hip | Flexion 120, extension 20, abduction 45, adduction 25, twist ±40 |
| Shoulder | Flexion 170, extension 55, abduction 170, twist +90 / −70 |
| Ankle; wrist | Toes up 15, down 50, roll ±20; flexion 75, extension 70 |
| Neck; trunk (whole) | Nod 45 down, 55 up, turn ±75, tilt ±40; bend 80 forward, 25 back, ±30 side, twist ±40 |

### 1.3 Procedural locomotion

Symbols: v speed (m/s), H stature (m), L leg length (m), g = 9.81 m/s², Froude number
Fr = v²/(gL), phase u in [0,1) with 0 at right heel strike.

**Human walk, 0.5 to 2.0 m/s.** Walking is an inverted pendulum: the hip vaults over the stance
foot, highest and slowest at mid-stance.

- Cadence `steps/min = 129.6 (v/H)^0.57`; stride (two steps) `= 0.926 H (v/H)^0.43`. At
  1.4 m/s and 1.75 m: 114 steps/min, stride 1.47 m, step 0.42 H.
- Preferred speed `sqrt(0.22 g L)`, 1.4 m/s for an adult. Run above Fr 0.5 (2.1 m/s); a
  stiff-legged walk cannot exceed Fr 1.
- Stance fraction `b = clamp(0.72 − 0.07 v, 0.55, 0.70)` (our fit *(unverified)*): 0.62 at
  1.4 m/s, so each double support lasts 12% of the stride.
- **Size rule:** times scale with sqrt(L). A giant with 3 m legs steps at sqrt(0.93/3) = 0.56 of
  human cadence. Quick small steps make large things look like toys.

**Feet first, body second.** Lay footprints along the path, hold each foot exactly on its print
through stance, let IK find the knees. Sliding is impossible by construction and every frame
stands alone:

```cpp
inline float step_hz(float v, float H) { return 2.16f * std::pow(v / H, 0.57f); }
inline float stance_frac(float v) { return clampf(0.72f - 0.07f * v, 0.55f, 0.70f); }

// Ground point of one foot at time t in a steady walk. foot: 0 right, 1 left.
// path(arc_metres, foot) returns the print centre, side offset and terrain height included.
template <class Path>
Vec3 planted_foot(const Path& path, float t, int foot, float v, float H, float* lift = nullptr) {
    float fs = 0.5f * step_hz(v, H), stride = v / fs, beta = stance_frac(v);
    float off = foot ? 0.5f : 0.0f;                       // left foot is half a cycle late
    float ph = t * fs - off, k = std::floor(ph), u = ph - k;
    auto print = [&](float i) { return path((i + off + 0.25f) * stride, foot); };
    if (lift) *lift = 0.0f;
    if (u < beta) return print(k);                        // stance: constant, so no sliding
    float w = (u - beta) / (1.0f - beta);                 // swing progress
    float e = w * w * (3.0f - 2.0f * w);
    if (lift) *lift = std::sin(3.14159265f * std::pow(w, 0.7f));   // early peak, w near 0.37
    Vec3 p0 = print(k), p1 = print(k + 1.0f);
    return p0 + (p1 - p0) * e;
}
```

The body sits at arc length `v t`; each print lands a quarter stride ahead of it. For changing
speed, integrate phase and distance once in `Film::build` and store the prints.

| Layer | Recipe at 1.4 m/s, H = 1.75 m (scale lengths by H/1.75) |
|---|---|
| Prints | Heel centres 8 to 10 cm apart sideways, toes out 5 to 7 degrees |
| Hip height | `y = y_stand − A (0.55 + 0.5 cos(4π(u − 0.05)))`, `A = 0.011 + 0.023 v` m: lowest in double support |
| Side sway | `(B/2) sin(2π(u − 0.05))`, positive right (over the stance foot), `B = 0.094 − 0.035 v` m |
| Pelvis yaw | 4 degrees × cos(2πu), right hip forward at right heel strike; scale with v |
| Pelvis list | 4 degrees × sin(2π(u + 0.05)), swing side drops |
| Chest | Yaw opposite the pelvis, 3 to 5 degrees |
| Right arm | Shoulder `−8 − 16 cos(2πu)` degrees, forward positive; elbow `32 − 12 cos(2π(u − 0.05))`; scale swing by v/1.4 *(constants unverified)* |
| Foot pitch, toes up positive | (u, degrees): (0, +20) (0.10, 0) (0.35, 0) (0.50, −25) (0.62, −60) (0.75, −25) (0.87, +5) (1, +20). Pivot on the heel while positive, on the ball (0.72 of foot length) while negative |
| Swing | Ankle lifts 0.10 to 0.14 m; toe clears the ground by 1 to 2 cm |
| Speed ripple | ±7%, fastest in double support |

IK should return a knee near 5 degrees at contact, 15 to 20 at u = 0.12 and 60 to 65 in swing.

**Run (Fr above 0.5).** A spring-mass bounce: flight replaces double support and the body is
*lowest* at mid-stance, the reverse of walking.

| Speed m/s | Steps/min | Contact s | Stance fraction | Stance dip m | Flight rise m |
|---|---|---|---|---|---|
| 3 | 165 | 0.26 | 0.36 | 0.065 | 0.013 |
| 5 | 180 | 0.20 | 0.30 | 0.055 | 0.022 |
| 7 | 200 | 0.16 | 0.27 | 0.044 | 0.024 |
| 10 | 260 | 0.105 | 0.23 | 0.024 | 0.019 |

Cadence and contact are typical values *(unverified)*; dip and rise follow from the sine model:
flight `tf = T_step − tc`, peak force `F = m g (π/2)(tf/tc + 1)`,
dip `= F tc²/(m π²) − g tc²/8`, rise `= g tf²/8`. Elbows near 90 degrees, trunk leaning 5 to 10.

**Turning, starting, terrain.**
- Prints follow the path tangent. Lean into a turn by `atan(v²/(g r))`, at most 15 degrees; keep
  `v²/r` under 2 m/s².
- The head aims where the path will be 0.3 to 0.5 s ahead; eyes lead the head *(craft rule)*.
- Start: shift weight over the stance side for 0.3 to 0.5 s, reach full speed in two steps.
- Terrain: each print takes the ground height and normal (tilt capped at 20 degrees); hip height
  adds a smooth blend of the two support heights; the swing foot clears the highest ground on
  its chord by 3 cm.

**Quadrupeds** are two bipeds joined by a spine. Footfall phase as a fraction of the stride
(LH left hind, RF right fore):

| Gait | LH | LF | RH | RF | Stance fraction | When |
|---|---|---|---|---|---|---|
| Walk | 0 | 0.25 | 0.5 | 0.75 | 0.60 to 0.75 | Fr below 0.5 |
| Trot | 0 | 0.5 | 0.5 | 0 | 0.30 to 0.50 | Fr 0.5 to 2.5 |
| Pace (camel) | 0 | 0 | 0.5 | 0.5 | 0.30 to 0.50 | Fr 0.5 to 2.5 |
| Canter, right lead | 0 | 0.3 | 0.3 | 0.6 | 0.30 to 0.45 | slow gallop |
| Transverse gallop (horse) | 0 | 0.45 | 0.12 | 0.57 | 0.20 to 0.30 | Fr above 2.5 |
| Rotary gallop (dog, cheetah) | 0 | 0.6 | 0.1 | 0.5 | 0.20 to 0.30 | Fr above 2.5 |
| Bound (squirrel) | 0 | 0.5 | 0 | 0.5 | 0.20 to 0.40 | small animals |

For any legged animal with hip height h: `stride = 2.3 h (v²/(g h))^0.3` (Alexander), frequency
v/stride. Trot gives way to gallop near `1.53 M^0.24` m/s at `4.48 M^−0.14` Hz for mass M in kg
(500 kg horse: 6.8 m/s, 1.9 Hz). Gallop phases are typical values *(unverified)*. Six legs:
alternating tripods (L1 R2 L3, then R1 L2 R3), stance fraction 0.5 or more, always stable.

### 1.4 Animation principles as numbers (24 frames per second)

| Principle | Recipe | Frames |
|---|---|---|
| Timing | Frames per step: 4 sprint, 6 run, 8 jog or cartoon walk, 12 brisk walk, 16 stroll, 20 tired, 24 slow (Williams) | |
| Slow in and out | `3u² − 2u³` between poses; `1 − (1−u)³` to stop; `u³` to fall or launch. Linear only for machines and eye jumps | |
| Anticipation | Move against the action by 10 to 25% of its size | 2 to 4 head turn; 4 to 8 step, reach; 8 to 16 jump, throw |
| Follow-through, overlap | Each joint down a chain repeats its parent 2 to 4 frames late, overshoots 10 to 30%, then settles (below): 2 to 4 Hz arms and antennae, 1 to 2 Hz tails, bellies, cloth; damping 0.2 to 0.5 | settle 6 to 18 |
| Arcs | Rotate joints, or bow end-point paths 5 to 10% of the chord. Speed on a curve: `v = K × curvature^(−1/3)` | |
| Squash and stretch | Scale s along the motion, 1/sqrt(s) across (volume kept). Cartoon: 0.6 to 0.8 on impact, 1.2 to 1.5 at speed. Rigid characters: bend joints instead | impact 2 to 3 |
| Secondary action | A layer at 10 to 30% of the main amplitude: breathing 0.2 to 0.3 Hz, weight shift every 3 to 8 s, blinks, ears | |
| Holds | Never freeze: keep 1 to 3% drift and breathing | 6 to 8 minimum |
| No twins | Offset left from right by 5 to 15 degrees and 1 to 3 frames | |
| Stop-motion look | New pose every second frame, shutter 0, jitter 0.5 mm and 0.2 degrees | on twos |

Frame counts are studio conventions, not measurements.

```cpp
// Settle after a change at time 0, no state: start x0, goal x1, start speed v0, f in Hz, damping z < 1.
inline float settle(float x0, float x1, float v0, float f, float z, float t) {
    float w = 6.2831853f * f, wd = w * std::sqrt(1.0f - z * z);
    float a = x0 - x1, b = (v0 + z * w * a) / wd;
    return x1 + std::exp(-z * w * t) * (a * std::cos(wd * t) + b * std::sin(wd * t));
}
```

For continuous input, overlap without state is `child(t) = parent(t − delay)`.

### 1.5 Motion capture as data

**BVH.** Plain text. `HIERARCHY` nests `ROOT` and `JOINT` blocks, each with `OFFSET x y z` from
the parent and a `CHANNELS` list (root: three positions and three rotations; others: three
rotations), ending in `End Site`. `MOTION` gives `Frames: N`, `Frame Time: seconds`, then N
lines of numbers in hierarchy order. Angles are degrees. The local rotation is the product of
the channel rotations **in the order listed**, for column vectors: `Zrotation Xrotation
Yrotation` means R = Rz·Rx·Ry. No units, no skin, and the zero pose is the author's choice.
Convert each triple to a quaternion at load, rescale to the stature you want, and resample to
24 fps by interpolating quaternions.

| Library | Content | Licence (recalled unless marked) | Commercial film |
|---|---|---|---|
| [CMU Graphics Lab](https://mocap.cs.cmu.edu/) | 2,605 trials; ASF/AMC, with BVH conversions | Read today: "free for all uses"; may be included in products that are sold; may not be resold directly, even converted; credit line requested | Yes |
| [100STYLE](https://ianxmason.github.io/100style) ([Zenodo](https://zenodo.org/record/8127870)) | 100 locomotion styles, over 4 million frames, BVH | CC BY 4.0 (read today) | Yes, with credit |
| Quaternius Universal Animation Library [1](https://quaternius.com/packs/universalanimationlibrary.html), [2](https://quaternius.com/packs/universalanimationlibrary2.html) | About 120 and 130 game clips, one rig, glTF and FBX | CC0 | Yes |
| [Mixamo](https://helpx.adobe.com/au/creative-cloud/faq/mixamo-faq.html) | About 2,500 clips, FBX, account needed | Adobe terms: royalty-free in your projects, no redistribution of files, machine-learning use restricted *(unverified)* | Rendered frames yes; never commit the files |
| [LAFAN1](https://github.com/ubisoft/ubisoft-laforge-animation-dataset) | 496,672 frames, 30 fps, 5 subjects, BVH | CC BY-NC-ND 4.0 (read today) | No |
| [Bandai Namco Research](https://github.com/BandaiNamcoResearchInc/Bandai-Namco-Research-Motiondataset) | 36,673 + 384,931 frames, BVH | CC BY-NC 4.0 for both sets (read today from a copy stored 2026-12-18) | No |
| [AMASS](https://amass.is.tue.mpg.de/license.html) | Many sets as SMPL parameters | Research only | No |
| [Rokoko free pack](https://www.rokoko.com/mocap/free-mocap-assets); [BONES-SEED](https://huggingface.co/datasets/bones-studio/seed) (March 2026) | | Not read | Treat as no |

Default: CMU for breadth, 100STYLE for locomotion with character, Quaternius for clean loops.

**Retargeting.**
1. Map joints by name, with both skeletons in the same rest pose (T-pose). Copy **world-space**
   rotations, never local Euler values: `Qtgt(t) = Qsrc(t) · Qsrc_rest⁻¹ · Qtgt_rest`, then
   `q_local = Qparent⁻¹ · Qworld`.
2. Scale root translation by the ratio of leg lengths.
3. Call a foot planted when under 3 cm high and slower than 0.2 m/s for 3 frames or more
   *(starting thresholds)*. Pin it at its mean position, solve the leg with two-bone IK, blend in
   and out over 4 to 6 frames, lower the pelvis when the leg cannot reach.

**Blending and looping.** Time-warp so foot contacts coincide before blending two gaits. Blend
quaternions on one hemisphere and root motion as velocity in the character's frame. Cross-fade 5
to 10 frames between gaits, 12 to 24 between idles. To loop: cut at matching contacts, pick the
frame pair with the smallest joint-position and velocity difference, spread the leftover
difference linearly over the clip.

### 1.6 Bodies and faces

**Surface, in order of preference.**
1. Rigid parts on bones (robots, toys, puppets, armour): no skinning, never wrong.
2. Distance-field capsules and ellipsoids on bones joined by a smooth minimum of radius 2 to
   10 cm: organic joints with no weights.
3. Imported mesh with linear blend skinning, `v' = Σ w_i M_i B_i⁻¹ v`, at most 4 weights summing
   to 1; spread forearm and upper-arm twist over two bones.
4. Dual quaternion blending where twist passes 90 degrees: it removes the pinched "candy
   wrapper" and bulges slightly on bends. Negate any dual quaternion whose real part opposes the
   first.

Blend shapes are `v = v0 + Σ w_k d_k` with weights 0 to 1. Faces built in code have no sculpted
shapes, so move separate parts instead.

| Body model | Licence (recalled unless marked) | Commercial film |
|---|---|---|
| [SMPL](https://smpl.is.tue.mpg.de/license.html) (6,890 vertices, 24 joints), [SMPL-X](https://smpl-x.is.tue.mpg.de/modellicense.html), STAR | Full model: non-commercial research, commercial through [Meshcapade](https://meshcapade.com/assets/body-models) (recalled); patented. Read today: one exported "SMPL-Body" (mesh, rig, pose shapes, no shape space) is CC BY 4.0 | Model no; a single exported body yes, with credit |
| [MakeHuman, MPFB](https://static.makehumancommunity.org/about/license.html) | Program AGPL or GPL; base mesh, morphs and exports CC0 | Yes |
| [Anny](https://arxiv.org/abs/2511.03589v2) (Naver Labs Europe, November 2025) | Apache 2.0 (read today), built on MakeHuman's community assets, infant to elder | Yes |
| [MHR](https://facebookresearch.github.io/MHR) (Meta, November 2025) | Apache 2.0 | Yes |
| [SOMA](https://arxiv.org/abs/2603.16858) (NVIDIA, March 2026) | Not read | Check |

Export mesh, joints and weights offline and skin them ourselves. A realistic body still suits
only wide shots, because the motion will not match it.

**Minimal believable face: 12 parameters**, each moving a simple separate shape:

| Part | Parameters | FACS units |
|---|---|---|
| Brows | Height left, right; inner-end angle | 1, 2 raise; 4 lower |
| Upper lids | Openness left, right | 5 widen; 43 close |
| Lower lids, cheeks | Squint | 6, 7 |
| Eyes | Yaw, pitch, vergence | |
| Mouth | Corners up or down; open; width | 12, 15; 26; 20 |

Prototypes: joy 6+12; sadness 1+4+15; surprise 1+2+5+26; fear 1+2+4+5+20+26; anger 4+5+7+23;
disgust 9+15 (needs a nose wrinkle). A smile without unit 6 reads as false. Expressions come on
in 4 to 12 frames and leave in 12 to 24, with 5 to 15% left-right difference. Eyes and lids
alone carry attention and mood: build them first.

| Eye behaviour | Numbers |
|---|---|
| Saccade | Duration ms = 2.2 × degrees + 21: 10 degrees in 1 frame, 30 in 2. No easing, never 4 frames |
| Small darts | 2 to 5 degrees every 0.5 to 2 s, between the other face's eyes and mouth |
| Head joins | Shifts over 15 to 20 degrees: eyes first, head starts 2 to 4 frames later and takes 6 to 12, eyes counter-turn to hold the target |
| Blink | 17 per minute at rest, 26 talking, 4 to 5 reading. 7 frames: 2 closing, 1.5 shut, 3.5 opening. Also on head turns and gaze shifts over 30 degrees |
| Conversation | Listener looks at the speaker about 75% of the time, speaker about 40%; mutual looks last 1 to 3 s |
| Vergence | Each eye turns in by atan(0.0315/distance): 3.6 degrees at 0.5 m, 1.8 at 1 m |
| Lids | Upper lid follows gaze pitch and covers the top 1 to 2 mm of a 12 mm iris; white above the iris reads as fear |
| Catchlight | One small bright highlight per eye, or the eyes read as dead |

```cpp
// Lid openness 0..1. One blink per slot at a hashed offset, so any frame stands alone.
inline float lid_open(float t, uint32_t seed, float period = 3.5f) {
    float slot = std::floor(t / period);
    float t0 = (slot + 0.15f + 0.7f * hash01(seed, uint32_t(int(slot) + 4096))) * period;
    float u = (t - t0) * 24.0f;                              // frames since the blink began
    return u < 0 ? 1.0f : u < 2 ? 1.0f - u / 2 : u < 3.5f ? 0.0f : u < 7 ? (u - 3.5f) / 3.5f : 1.0f;
}
```

### 1.7 Cheap cloth and hair

- **Hair:** a solid sculpted shape. Next step: 5 to 30 clumps as tapered tubes on chains of 3 to
  6 links.
- **Tail, scarf, ponytail, ears:** one chain using the delay and `settle` recipes, bend capped
  at 30 to 45 degrees per joint, plus 2 to 6 Hz flutter scaled by speed².
- **Cape, skirt, flag:** a particle grid of 10×16 to 20×30 with distance constraints
  (neighbours, diagonals, two-apart for bending), Verlet steps, 4 to 8 substeps per frame with 1
  to 2 passes, 1 to 3% damping, push-out from body capsules, top row pinned. Run once in
  `Film::build` and store.
- **Fur:** noise on the normals with a stretched highlight. No strands on a CPU.

### 1.8 What code does well instead of realistic humans

- **Robots and machines.** Rigid parts, visible joints, speed-limited moves: stiffness is in
  character. Wheels, tracks and hovering remove gait altogether. Wheel spin = distance / radius.
- **Creatures from simple shapes.** Lamps, balls with eyes, fish, birds, insects. Swimmers and
  flyers beat at `f = St × speed / amplitude`, St 0.2 to 0.4; above 6 Hz add motion blur.
- **Distant figures and silhouettes.** Under 5% of frame height a capsule figure with correct
  cadence and hip bob reads as a person. Backlight hides faces and hands.
- **Crowds as particles.** Desired speed 1.34 ± 0.26 m/s, steering time 0.5 s, body radius 0.25
  to 0.3 m; instanced figures with cadence from 1.3, random phase, stature spread ±4%.
- **Puppets and stop-motion.** Poses on twos, no blur, replacement mouths: the style explains
  the limited motion.
- **Framing that implies a person.** Over the shoulder (head and shoulder filling 20 to 33% of
  frame width), feet only, gloved hands, helmets and visors, frosted glass, vehicle windows,
  point-of-view shots (bob 2 to 4 cm at step rate).
- **Light and shadow.** A long shadow through a doorway, a torch beam, windows lighting in turn.

**Designing simple characters.**
- Proportion: 2 to 3 heads tall reads cute, 4 to 5 cartoon adult. Avoid 6 to 7.5 heads.
- Eyes: each 20 to 35% of head width, one eye-width apart, at or below mid-head, pupil 60 to 80%
  of the eye, one highlight.
- Silhouette: one shape language (round friendly, square sturdy, pointed dangerous) plus one
  feature that breaks the outline. Test as a flat mask 64 pixels tall.
- Colour: one dominant, one accent near the eyes, fixed for the whole film.
- Materials: plastic, painted wood, ceramic, felt, metal. Not skin.

### 1.9 Staging and acting

- **Silhouette poses.** Hands outside the torso outline, action in profile or three-quarter
  view, one clear line through the body; change at least two of head tilt, spine curve, weight
  leg and arm height between poses.
- **Eye lines.** The gaze ray passes within 2 degrees of its target. In shot and reverse shot
  the look lands 5 to 15 degrees off the lens on the partner's side; nearer the lens is more
  intimate. A height difference tilts each look by atan(Δheight/distance).
- **180-degree rule.** For characters A, B and camera C, `cross(B − A, C − A).y` keeps one sign
  for every camera in the scene. Cross only with a visible move, a shot on the line, or a cutaway.
- **30-degree rule.** Consecutive shots of one subject differ by 30 degrees or a clear size step
  (×1.5 or more).
- **Room.** More space on the side the character faces; eyes near the upper third.
- **Order of a look.** Eyes dart (1 to 2 frames); blink and head start 2 to 4 frames later (6 to
  12 frames, dipping 5 to 10% of head height mid-turn); shoulders 3 to 6 frames after; feet last.
- **Reactions.** Never sooner than 5 to 6 frames after the cause; a considered one waits 12 to
  24. A take: sink 4 to 6 frames, pop 2 to 4, settle 8 to 12. Hold a look 24 to 36 frames before
  cutting to what is seen, then hold that 36 to 48.
- **No face?** Lean toward interest 5 to 15 degrees, tilt 10 to 20 for curiosity, drop the head
  20 to 30 with a curved spine for sadness, raise tempo and bounce for joy.

### 1.10 The hybrid route, briefly

A guide **must show** position (a marker standing on the ground), scale (marker height equals
character height), heading (a nose or notch on the front), timing (entrances, stops, beats,
cuts) and a colour key (one flat colour per character, fixed). It **must not show** limb motion
or walk cycles (the video model copies them frame for frame), faces, fingers, text, transparency
fades or textures. Slide the marker at a speed that fits the gait (walk 1.2 to 1.5 m/s, jog 2.5
to 3.5, sprint 6 to 8); a 4 m/s "walk" forces the model to slide or run.

### 1.11 Capability ladder and failure checks

| Budget | Deliver | Do not attempt |
|---|---|---|
| One hour | Rigid robot, vehicle or eyed blob; guide markers; a feet-first walk seen small or in silhouette; blinks and darts; a capsule crowd | Faces, hands, cloth, skinned meshes |
| One day | Biped and quadruped gaits on paths and terrain; BVH loader, retarget, foot pinning, loops; the 12-parameter face; chains for tails and hair; smooth-blended bodies; all checks below | Realistic humans, spoken close-ups |
| One week | A stylised short: designed cast, pose and reaction library, licensed capture with look-at and reach layered on, baked cloth, 6 to 9 mouth shapes, a puppet finish | Realistic human close-ups: go hybrid |

| Failure | Test on every frame | Pass |
|---|---|---|
| Foot sliding | Movement of a planted foot's contact point | 0 procedural; under 5 mm/frame and 0.5 pixel after capture cleanup |
| Floating, sinking | Lowest point of a planted foot against the ground | Within ±5 mm; swing foot never below; contact shadow present |
| Interpenetration | Distance between capsules of non-neighbour parts | At least the sum of radii |
| Popping | Joint speed and its frame-to-frame change | Under 20 rad/s; speed changes by less than half (plus 0.5 rad/s) between frames; leg within 0.985 reach |
| Joint limits | Table in 1.2 | All inside |
| Gait arithmetic | Stride × stride frequency against speed; Fr against gait | Within 2%; walk only below Fr 0.5 |
| Balance | Centre of mass over the support polygon in held poses | Inside by 2 cm |
| Dead eyes | Blinks, gaze target, vergence, catchlight in medium and close shots | A blink every 6 s or less; a target on every frame; no stare over 3 s without a dart; highlight visible |
| Twins, freezes | Left against mirrored right; pose change per frame | Over 5 degrees apart in holds; no zero change beyond 12 frames |
| Scale, direction | Height in pixels from the id buffer; the 180-degree test | As planned across cuts |

## 2. Why

- **Gait formulas.** The cadence law has the power-law form of
  [Grieve and Gear 1966](https://pubmed.ncbi.nlm.nih.gov/5976536); constants are recalled, not
  re-read. Cross-checks: stride grows as v^0.43 against the v^0.42 in
  [Kuo 2001](https://scilit.com/publications/4dc1ae311f649400e398f9f4edb6186c), and the law
  reproduces Perry's adult norms (1.37 m/s, 113 steps/min, 1.41 m stride). Phases and the 60/40
  split: [gait conventions](https://ouhsc.edu/bserdac/dthompso/web/gait/terms.htm),
  [AAPM&R](https://now.aapmr.org/biomechanics-normal-gait/). Hip rise and sway are fitted to
  Orendurff et al. 2004 as recalled (2.7 to 4.8 cm up and down, 7.0 to 3.9 cm sideways from 0.7
  to 1.6 m/s). Pelvis yaw and list: Saunders, Inman and Eberhart 1953.
- **Foot roll is not optional.** With a 0.735 m step and a level rigid foot, hip-to-ankle
  distance at double support is 0.93 m against a 0.86 m leg. Heel-strike pitch, heel rise,
  pelvis yaw and a 4 to 5 cm hip drop close the gap (our calculation). Skip them and legs snap
  straight or the walk crouches.
- **Froude scaling and quadrupeds.**
  [Alexander and Jayes 1983](https://scilit.com/publications/dc3ca3a8889beee2adc0bfd2c6593882):
  animals of different size move alike at equal Froude number, changing gait near 0.5 and 2 to 3.
  The stride law is Alexander 1976, *Estimates of speeds of dinosaurs* (recalled).
  Footfall notation: [Hildebrand 1989](https://scilit.com/publications/1164169d5643d62331d026e4406b7d82).
  Mass laws: [Heglund, Taylor and McMahon 1974](https://www.scilit.net/publications/f00aff40fd63ae95b7306dcfa2bf45a2).
  Running as a spring: Blickhan 1989,
  [Farley and González 1996](https://pubmed.ncbi.nlm.nih.gov/8849811/); the sine model is Morin
  et al. 2005 (recalled).
- **IK.** [FABRIK](https://andreasaristidou.com/FABRIK) works on positions, needs no matrices,
  and its authors report fewer, cheaper passes than CCD. Damped least squares:
  [Buss](https://mathweb.ucsd.edu/~sbuss/ResearchWeb/ikmethods/iksurvey.pdf). Survey:
  [Aristidou et al. 2018](https://www.andreasaristidou.com/InverseKinematics). Limits:
  [CDC range-of-motion study](https://archive.cdc.gov/www_cdc_gov/ncbddd/jointrom/index.html).
- **Principles.** [Lasseter 1987](https://education.siggraph.org/static/HyperGraph/animation/character_animation/principles/prin_trad_anim.htm)
  restates the Disney principles for 3D; step timings are from Williams. The curvature law is
  Lacquaniti, Terzuolo and Viviani 1983. Closed-form springs:
  [Holden](https://www.theorangeduck.com/page/spring-roll-call).
- **Capture.** Format: [BVH notes](https://research.cs.wisc.edu/graphics/Courses/cs-838-1999/Jeff/BVH.html),
  [Meredith and Maddock](https://staffwww.dcs.shef.ac.uk/people/S.Maddock/publications/MeredithMaddock2001_CS0111.pdf).
  Foot pinning: [Kovar, Schreiner and Gleicher 2002](https://research.cs.wisc.edu/graphics/Gallery/kovar.vol/Cleanup).
  Retargeting: [Gleicher 1998](https://graphics.cs.wisc.edu/Papers/1998/Gle98/).
- **Skinning.** [Kavan et al.](https://users.cs.utah.edu/~ladislav/dq/): linear blending loses
  volume under twist, dual quaternions do not.
- **Eyes.** Saccade timing is Carpenter's fit to the main sequence (Bahill, Clark and Stark
  1975). Blink rates: [Bentivoglio et al. 1997](https://pubmed.ncbi.nlm.nih.gov/9399231/). Gaze
  shares: Argyle and Ingham 1972 (recalled). A statistical model:
  [Eyes Alive](https://www.cis.upenn.edu/~badler/papers/EyesAlive.pdf).
- **Why near-human looks wrong.** [Mori](https://spectrum.ieee.org/the-uncanny-valley) drew the
  dip in affinity just short of human and noted that movement deepens it. The best-supported
  cause is mismatch between features of unequal realism:
  [Kätsyri et al. 2015](https://www.frontiersin.org/articles/10.3389/fpsyg.2015.00390/full),
  [MacDorman and Chattopadhyay 2016](https://scholarworks.indianapolis.iu.edu/items/d82b9253-19d7-49a4-87f6-88ea71f80c08).
  Hence the rule in 1.1.
- **Why simple works.** Viewers read intent into moving triangles
  ([Heider and Simmel 1944](https://www.cs.uky.edu/~sgware/reading/papers/heider1944experimental.pdf))
  and see a walker in a dozen moving dots
  ([Johansson 1973](https://link.springer.com/article/10.3758/BF03212378)): timing carries
  character, not detail. Big low-set eyes and round heads invite care
  ([Glocker et al. 2009](https://pmc.ncbi.nlm.nih.gov/articles/PMC3260535)). Crowd constants:
  [Helbing and Molnár 1995](https://arxiv.org/abs/cond-mat/9805244). Strouhal range: Taylor,
  Nudds and Thomas 2003.
- **Cloth and hair.** [Jakobsen](https://gamedeveloper.com/programming/advanced-character-physics)
  (Verlet with constraint passes);
  [Macklin et al. 2019](https://diglib.eg.org/handle/10.1145/3309486-3340247) (substeps beat
  passes); [Müller et al. 2012](https://matthias-research.github.io/pages/publications/FTLHairFur.pdf)
  (cheap inextensible strands).

## 3. Reference implementations and reading

| Item | Use | Licence |
|---|---|---|
| [ozz-animation](https://github.com/guillaumeblanc/ozz-animation) (not opened today) | C++ sampling, blending, two-bone and aim IK, skinning | MIT |
| [Kavan's dual quaternion page](https://users.cs.utah.edu/~ladislav/dq/) | Paper and small reference code | Code terms not read |
| [Holden: springs](https://www.theorangeduck.com/page/spring-roll-call), [joint limits](https://theorangeduck.com/page/joint-limits) | Exact damped springs; swing and twist limits | Code terms not read |
| [ARKit blend shapes](https://developer.apple.com/documentation/arkit/arfaceanchor/blendshapelocation) | A 52-shape vocabulary for a fuller face | Documentation |
| [Animation dataset list](https://github.com/Shimingyi/awesome-animation-datasets/blob/main/docs/categories/human-body.md) | Index of capture sets and licences | List |
| Thomas and Johnston, *The Illusion of Life*; Williams, *The Animator's Survival Kit*; Perry and Burnfield, *Gait Analysis*; Winter, *Biomechanics and Motor Control of Human Movement* | Craft and measurement | Books |

## 4. Open questions and traps

- **Not verified today:** licence lines not marked "read today"; the cadence constants; the
  stance-fraction fit; arm-swing constants; running and gallop tables; Mixamo's
  machine-learning clause; SOMA and BONES-SEED terms.
- **Stateless rule against simulation.** Gaits, blinks, settles and delays here are pure
  functions of time. Cloth, variable-speed footprints and capture cleanup are not: bake them in
  `Film::build`.
- **One-piece feet dig their toes in** during heel rise. Add a toe joint or round the front.
- **BVH surprises:** rotation order differs per file and per joint; units and rest poses differ.
- **Blending unaligned gaits** averages a left step with a right step and the legs go soft.
- **Mirrored cycles** look robotic: offset the sides and vary stride 2 to 3% with smooth noise.
- **A guide marker that bobs** may come back as hopping. Test glide against bob on a cheap draft.
- **Worth measuring:** the frame height at which our procedural walk stops passing a blind
  judge; the cost of distance-field bodies on four cores; whether the 12-parameter face survives
  a close-up.
