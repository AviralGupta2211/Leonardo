# 06 · Procedural sound: a film soundtrack from C++ alone

Researched 25 December 2026. Marks: **[V]** read in the source today; **[R]** recalled from the named source, not re-read today because the shared web-fetch budget ran out, so unverified; **[D]** our design starting value, to be tuned by measurement; **[T]** tested today on this machine (our snippets compiled and measured; the installed ffmpeg 6.1.1 run on test tones). Unmarked formulas are standard DSP or arithmetic.

## 1. What to do

### 1.1 Engine defaults

- 48 kHz stereo; `double` state, `float` buffers. At 24 fps a frame is exactly 2,000 samples, so frame `f` starts at sample `2000*f`.
- Render the whole track once in `film.score`. Filters carry state, so audio cannot follow the "any frame alone" rule. Seed each cue with `hash(film seed, cue id)`; two runs must match bit for bit.
- Three stems (effects, atmosphere, music), two or three shared reverbs, one master chain.
- Fade every voice at least 3 ms (25 ms below 80 Hz).
- Oversample 4× only around nonlinear stages (drive, FM index above 5, hard sync).

### 1.2 Seven rules that separate cinema from a synth demo [D]

1. Start from noise and physics (filtered noise, resonators, impulse-driven modes), not bare oscillators.
2. Nothing is static: slow random modulation (noise low-passed at 0.05–2 Hz) on level, pitch (±5–15 cents) and cutoff of every sustained sound.
3. A featured sound is 3–5 layers that each own a band.
4. One shared reverb per scene, plus distance cues.
5. Tilt dark: low-pass most sources at 6–10 kHz.
6. Saturate gently (tanh, 3–9 dB drive).
7. Contrast: quiet before loud, a gap before a hit, wide against mono.

### 1.3 Synthesis methods

| Method | Best for | Recipe |
|---|---|---|
| Subtractive | pads, braams, drones, wind, engines | PolyBLEP saw/pulse or noise → SVF low-pass with an envelope on cutoff; 3–7 voices detuned ±5–25 cents |
| FM, 2 operators | bells, metal, sci-fi tones | `sin(2π·fc·t + I·sin(2π·fm·t))`. Bell: fm/fc = 1.4 or 3.5, index I falling 6→0. Brass-like: ratio 1, I rising with level to 3–5. Keep fc + fm·(I+1) under 20 kHz |
| Additive | Shepard risers, exact spectra | 16–64 sines with their own envelopes; cost is irrelevant offline |
| Wavetable | evolving pads | 2,048-sample tables, one band-limited copy per octave, crossfade 2–4 spectra over 5–30 s |
| Granular | debris, rain sheets, stretched textures | Grains 20–80 ms, Hann window, 50–400 per second, pitch scatter ±2 semitones, cut from our own rendered buffers |
| Karplus–Strong | plucks, harp, ostinato strings | Delay N = fs/f0 − 0.5 samples [T]; loop filter `0.5·(x[n]+x[n−1])` × 0.990–0.9995; excite with a noise burst low-passed by velocity; all-pass for fractional tuning |
| Waveguide, comb | pipes, exhausts, hollow bodies | Delay with feedback 0.7–0.98 and a loop low-pass; resonances at multiples of fs/N |
| Modal | impacts, bells, glass, floors, debris | Section 1.4 |

### 1.4 Modal impacts

A struck object is a bank of decaying sines, each a two-pole resonator [T]:

```cpp
// w = 2*pi*f/fs, R = exp(-1/(tau*fs)), b0 = a*sin(w): an impulse rings with peak amplitude a
y = b0*x + 2*R*std::cos(w)*y1 - R*R*y2;  y2 = y1;  y1 = y;
```

**Frequencies.** Pick a shape, take its ratios, scale by size.

| Shape | Mode ratios to the lowest |
|---|---|
| Free bar, plank, tube | 1, 2.76, 5.40, 8.93, 13.34, 18.64 |
| Bar clamped at one end | 1, 6.27, 17.55, 34.39 |
| Supported plate, sides Lx, Ly | (m/Lx)² + (n/Ly)², m, n = 1, 2, 3…; avoid a square |
| Drum membrane | 1, 1.59, 2.14, 2.30, 2.65, 2.92, 3.16, 3.50 |
| Tuned bell | 0.5, 1, 1.2, 1.5, 2, 2.5, 3, 4 |
| Wine glass, bowl [R] | 1, 2.32, 4.25, 6.63, 9.38 |
| Stone chunk [D] | 6–10 log-random ratios between 1 and 8 |

Frequencies scale as 1/length for the same shape. A free bar has f1 = 1.028·(h/L²)·c, thickness h and length L in metres, c = √(E/ρ): about 5,100 m/s for steel and aluminium, 5,300 glass, 4,000 hardwood along the grain, 3,500 concrete, 1,500 ABS [R].

**Decay.** Constant Q per material: τ = Q/(π·f), so T60 = 2.2·Q/f. This is van den Doel and Pai's rule d = π·f·tan φ with Q = 1/tan φ [R]. Decay, more than pitch, tells listeners the material [R].

| Material | Q resting / hanging [D] | Contact time T_c [D] | Modes | Notes |
|---|---|---|---|---|
| Metal | 150–500 / 1,000–5,000 | 0.05–0.2 ms | 12–40 | add 2 beating pairs detuned 0.2–1 % |
| Glass | 100–300 / 500–1,500 | 0.05–0.2 ms | 8–20 | f1 0.8–4 kHz |
| Stone, concrete | 10–40 | 0.2–0.5 ms | 6–10 | f1 300–3,000 Hz, lower when larger |
| Wood | 15–60 / 60–120 | 0.5–1.5 ms | 6–12 | f1 80–800 Hz; hollow box: extra mode at 100–250 Hz, Q 10 |
| Plastic | 8–30 | 0.5–2 ms | 5–8 | f1 200–1,500 Hz |

**Amplitudes.** Plate struck at (x, y): `|sin(mπx/Lx)·sin(nπy/Ly)|`. Otherwise random in 0.3–1 per mode, re-drawn within ±3 dB per hit so repeats differ [D].

**Drive from a collision.** Given impulse J (N·s) from the rigid-body solver, feed all resonators the pulse `F(t) = (π·J/(2·T_c))·sin(π·t/T_c)`, 0 ≤ t ≤ T_c (area J). Its spectrum is 2 dB down at 0.5/T_c, 6 dB at 0.8/T_c and null at 1.5/T_c [T], so soft contacts cannot excite high modes. Hertz contact gives `T_c = T_ref·pow(v, -0.2)`, v in m/s: harder hits are brighter. Map level as `pow(J/J_ref, 0.7)` [D]; drop contacts under 1 % of the largest, merge those closer than 5 ms, cap at 32 voices. Sliding and rolling: feed the bank low-passed noise, level and cutoff proportional to slip speed [R]. Add to every impact a 1–3 ms noise burst above 2 kHz at −12 dB and, for heavy bodies, a 50–90 Hz sine thump of 80–150 ms.

### 1.5 Oscillators and filters

Default oscillator: polyBLEP, with phase `t` in [0,1) and `dt = f/fs`. At 1.2 kHz it measured 14–23 dB less aliasing than a naive saw [T].

```cpp
inline double poly_blep(double t, double dt) {
  if (t < dt)       { t /= dt;             return t + t - t*t - 1.0; }
  if (t > 1.0 - dt) { t = (t - 1.0) / dt;  return t*t + t + t + 1.0; }
  return 0.0;
}
// saw    = 2*t - 1 - poly_blep(t, dt)
// square = (t < 0.5 ? 1 : -1) + poly_blep(t, dt) - poly_blep(std::fmod(t + 0.5, 1.0), dt)
```

Enough below about 2 kHz fundamental. For hard sync or bright leads use minBLEP tables or, simpler offline, a naive oscillator at 8× with a Kaiser windowed-sinc decimator (stop band 80 dB). Noise: white from the seeded generator; brown `y = 0.999*y + 0.03*w`; pink = ten independent white noises, each one-pole low-passed at 20 Hz·2^k and weighted 1/√cutoff, which fell 3.1 ± 0.6 dB per octave from 125 Hz to 8 kHz [T].

Default filter: the trapezoidal state-variable filter (Simper [R]). It is −3.01 dB at cutoff for Q 0.707 and stayed bounded at Q 40 under audio-rate sweeps [T].

```cpp
struct Svf { double ic1 = 0, ic2 = 0, low = 0, band = 0, high = 0;
  void tick(double x, double fc, double Q, double fs = 48000.0) {
    const double g = std::tan(3.141592653589793 * fc / fs), k = 1.0 / Q;
    const double a1 = 1.0 / (1.0 + g * (g + k)), a2 = g * a1, a3 = g * a2;
    const double v3 = x - ic2, v1 = a1 * ic1 + a2 * v3, v2 = ic2 + a2 * ic1 + a3 * v3;
    ic1 = 2 * v1 - ic1;  ic2 = 2 * v2 - ic2;
    low = v2;  band = v1;  high = x - k * v1 - v2;      // notch = x - k*v1
  } };
```

- Biquads (RBJ cookbook) for fixed EQ. Low-pass: `w0 = 2π·f0/fs`, `α = sin(w0)/(2Q)`, `b0 = b2 = (1−cos w0)/2`, `b1 = 1−cos w0`, `a0 = 1+α`, `a1 = −2·cos w0`, `a2 = 1−α`, all divided by a0. Transposed direct form II in `double`. Stable when `|a2| < 1` and `|a1| < 1 + a2`. Never sweep biquad coefficients fast; use the SVF.
- The older Chamberlin SVF is stable only while `f·(f + 2/Q) < 4`, `f = 2·sin(π·fc/fs)`: up to fs/5.8 at Q 0.7 but 19 kHz at Q 10 [T]. The usual "fs/6" rule is the low-Q case. Avoid it.
- Ladder (four one-pole stages, feedback 0–4, tanh in the loop, 2× oversampled, Huovilainen [R]) only for growl on braams and bass. Two SVFs in series give the same 24 dB per octave.
- Clamp fc to 0.45·fs and Q to 0.5–40; smooth parameters over 5–20 ms; snap states below 1e−15 to zero (denormals stall long tails); after asymmetric shapers block DC with `y = x − x1 + 0.9995·y1`.

### 1.6 Recipes for the sounds films need [D]

Starting patches; decompositions after Farnell [R] and game practice.

| Sound | Recipe |
|---|---|
| Impact, boom | Click: 2 ms noise above 2 kHz. Punch: sine 150→50 Hz in 60 ms, decay 120 ms. Sub: 40–50 Hz sine, T60 1.5–3 s. Body: noise, low-pass closing 800→100 Hz in 0.5 s, tanh drive 6–12 dB. Tail: reverb, RT60 3–6 s |
| Sub drop | Sine `f0·pow(f1/f0, t/T)`, 90→28 Hz over 1.5–4 s, phase integrated; tanh for a second harmonic at −12 dB so small speakers show it; mono |
| Whoosh, pass-by | Pink noise → band-pass (Q 1–3) sweeping 300→3,000→300 Hz; gain ∝ 1/r, `r(t) = sqrt(b² + v²(t−tc)²)`; Doppler by reading a delay line at `t − r(t)/343` with cubic interpolation; pan follows the angle; closest point on the cut |
| Riser | 2–6 s: noise band-pass rising 200 Hz→8 kHz; saws gliding up 1–2 octaves as `f0·pow(2, oct·pow(t/T, 2))`; tremolo 4→16 Hz; gain ∝ (t/T)^2.5; stop 2–6 frames before the hit |
| Drone | 3–7 saws ±3–12 cents on D1–A1 (37–55 Hz) plus fifth and octave; low-pass 200–800 Hz on a 0.03–0.1 Hz random walk; level drifting ±2 dB; airy layer (noise-excited metal modes, 2–6 kHz, −24 dB); RT60 6–10 s |
| Braam | 5–7 saws ±10–25 cents on D1–F1 plus octave; low-pass opens 200→2,000 Hz in 100 ms, falls to 600 Hz over 1.5 s; attack 30–80 ms, hold 1–2.5 s; tanh drive 12–18 dB at 4×; sub sine an octave down at −6 dB; hall RT60 4–8 s, 30–50 % wet; duck the rest 4–6 dB |
| Wind | Noise → band-pass (Q 2–6) at 200–800 Hz; one gust signal (noise low-passed at 0.1–0.5 Hz) drives level and centre frequency together; whistles: Q 20–60 at `f = 0.2·v/d` (wind speed v, obstacle width d); leaves: noise above 3 kHz × gust²; two decorrelated copies |
| Rain | Wash: pink noise, 400 Hz–9 kHz. Drops: 50–500 Poisson events/s, each a 1–3 ms burst band-passed at 2–6 kHz, exponential level distribution; drops on a roof or window excite that surface's modes |
| Water, waves | Bubbles: `f0 = 3.26/r` kHz, r in mm [V]; decay rate `d = 0.043·f + 0.0014·f^1.5` per second, pitch rising as `f0·(1 + 0.1·d·t)` [R]; 20–2,000 per second, r 0.5–5 mm, small ones commonest. Surf: noise whose low-pass and level follow a 6–12 s wave (2 s rise to 6 kHz, 4 s hiss falling to 800 Hz) plus a 60–120 Hz thump; overlap 2–3 trains |
| Fire | Roar: brown noise under 200 Hz, modulated by 5–15 Hz noise, soft-clipped. Hiss: noise above 1 kHz × (1 Hz noise)⁴, −12 dB. Crackle: 2–30 Poisson events/s, 5–30 ms bursts, random band-pass 1.5–15 kHz |
| Thunder | Crack: 3–8 noise bursts of 10–40 ms within 50–300 ms. Roll: noise under 300 Hz shaped by 20–60 random bumps thinning over 3–10 s. Boom: noise under 80 Hz, 100–300 ms later. Sparse echoes at 0.3–2 s. Delay after the flash 2.9 s per km; beyond 3 km no crack |
| Rubble, debris | Poisson cascade of stone hits, rate `R0·exp(−t/τ)`, R0 50–300/s, τ 0.4–1.5 s; big low pieces first, small high ones trailing; gravel hiss (2–6 kHz noise following the rate); rumble under 100 Hz. Bounces: interval and level shrink ×0.5–0.8 each. Prefer solver contacts |
| Engine | Firing rate = rpm/60 × cylinders/2 (four-stroke). One narrow pulse per cylinder, fixed ±10 % level differences, 1–3 % jitter → 2–3 exhaust combs (2–6 ms, feedback 0.3–0.6) → body band-passes at 150–400 and 600–1,200 Hz; cutoff 800→4,000 Hz with load; noise at 1–4 kHz gated by the pulses, −18 dB |
| Footsteps | Heel thump (10–30 ms, through floor modes), toe 80–200 ms later, softer and brighter. Concrete: 5–10 ms click at 1–3 kHz. Gravel, snow: 200–1,000 grains/s for 100–250 ms. Walk 1.7–2 steps/s, ±3 % timing, ±2 dB. Onset on the foot-plant frame |
| Machinery | A 1–20 Hz phasor triggers metal clanks (Q 100–500); hiss bursts (noise above 2 kHz, 100–400 ms); servo whine (filtered pulse, 200–900 Hz, pitch ∝ speed); jitter at most 1 %: regularity is the cue |
| Electrical hum | Sines at twice mains (100 or 120 Hz) and multiples, amplitudes 1/k^1.2, mains fundamental at −12 dB; buzz: 100/120 Hz pulse train band-passed 2–5 kHz, −20 dB; arcs: noise gated at 100/120 Hz with random dropouts |
| Spacecraft interior | Air: pink noise under 800 Hz. Rumble: brown noise under 80 Hz plus two sines at 40–55 Hz beating at 0.3–1 Hz. Hum: 2–4 tones (110, 165, 220 Hz) at −30 dB, drifting. Narrow noise at 6–9 kHz, −40 dB. Sparse relay clicks, metal creaks. Bright small room, RT60 0.5–1 s |

### 1.7 Reverb

Decision: an 8-line feedback delay network (FDN) as the general reverb, Dattorro's plate for sheen on short musical sounds, Freeverb as a cheap cross-check.

- **Schroeder**: 4 parallel combs (30–45 ms, mutually prime, gain `pow(10, −3·delay_s/RT60)`) and 2 series all-passes (5 and 1.7 ms, gain 0.7). Metallic on transients.
- **Freeverb** (public domain): 8 low-pass feedback combs of 1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617 samples, then 4 all-passes of 556, 441, 341, 225 (gain 0.5); right channel +23 samples [V structure and spread; R values]. Tuned for 44.1 kHz: multiply by 1.0884. Feedback = 0.7 + 0.28·room, damping = 0.4·damp, input gain 0.015. Room 0.5 gives RT60 of 1.2 s, room 1.0 gives 10.7 s [T].
- **FDN**: 8 mutually prime delays of 20–100 ms, total at least 0.15·RT60·fs samples [R]. Mix with a Householder matrix (`y[i] = x[i] − 0.25·sum(x)`) or Hadamard. Per-line gain `pow(10, −3·M/(fs·RT60))`, which measured 2.98 s for a 3 s target [T]; a one-pole low-pass per line so RT60 at 8 kHz is 0.3–0.6 of mid; modulate 2–4 lines ±8 samples at 0.1–1 Hz; four diffusion stages before the loop; 6–12 early taps at 5–80 ms.
- **Dattorro plate** (reference rate 29,761 Hz: multiply lengths by 1.613): input low-pass 0.9995; input all-passes 142, 107 (0.75) and 379, 277 (0.625); tank half A: modulated all-pass 672 (0.7, ±16 samples near 1 Hz), delay 4453, damping 0.0005, all-pass 1800 (0.5), delay 3720; half B: 908, 4217, 2656, 3163; decay 0.5; seven output taps per side [V lengths and taps; R coefficients]. If each half applies decay twice, as recalled, RT60 ≈ −0.54/log10(decay) s: 1.8 s at 0.5, 7.7 s at 0.85 [R]. Above 0.9 it rings, so not for giant tails.

| Space | RT60 mid | Pre-delay | RT60 at 8 kHz / mid | Return vs dry |
|---|---|---|---|---|
| Room | 0.3–0.6 s | 0–10 ms | 0.7 | −18 to −12 dB |
| Hall | 1.8–2.2 s | 20–40 ms | 0.5 | −14 to −10 dB |
| Cathedral | 5–10 s | 40–80 ms | 0.35 | −10 to −6 dB |
| Trailer tail [D] | 6–15 s | 30–60 ms | 0.5 | −6 to 0 dB, hits only |

For trailer tails send only the hit, band-limit the return to 200 Hz–8 kHz, and duck it 6–10 dB while the dry hit sounds.

### 1.8 Dynamics, loudness, mastering

- **Compressor** (feed-forward, in dB): level → soft-knee curve → one-pole attack/release on the gain, `α = exp(−1/(τ·fs))`. With threshold T, ratio R, knee W: inside the knee `y = x + (1/R − 1)·(x − T + W/2)²/(2W)`, above it `y = T + (x − T)/R`. Bus glue: 2:1, 1–3 dB reduction, attack 30 ms, release 200 ms, knee 6 dB, detector max(|L|,|R|).
- **Ducking**: offline, compute it from the cue list, not a detector. Music under a hit: −3 to −6 dB, starting 2–4 frames early, release 300–600 ms.
- **Limiter**: look-ahead 2–5 ms; gain `min(1, ceiling/|x|)`, sliding minimum over the look-ahead, exponential release of 50–200 ms, then a moving average of the look-ahead length. Sample peaks then never pass the ceiling [T]. More than 3 dB of reduction means the mix is wrong.
- **True peak**: 4× oversampling with a 48-tap FIR (12 per phase) can under-read by about 0.6 dB near Nyquist, 8× by under 0.2 dB [V]. Offline use 8× with a Kaiser-windowed sinc (β 8, 32 taps per phase), which read within 0.1 dB on full-scale sines up to 0.45·fs [T]. Ceiling −1 dBTP, and feed the limiter's detector the oversampled peak: a sample-peak limiter at −1 dBFS left −0.1 dBTP on hard-driven noise, a clipper +2.8 dBTP [T].
- **Order**: voice: source → envelope → EQ → drive → pan → sends. Master: high-pass 20 Hz → mono bass → glue compressor → gain to target → limiter → measure → repeat the gain step once.

BS.1770-5 integrated loudness [V]: K-weighting biquads (valid at 48 kHz only), 400 ms blocks every 100 ms, gates at −70 LKFS and 10 LU under the mean of the rest, energies averaged rather than decibels. Channel weights are 1 for left, right, centre and 1.41 for surrounds.

```cpp
struct Biquad { double b0, b1, b2, a1, a2, z1 = 0, z2 = 0;
  double tick(double x) { double y = b0*x + z1; z1 = b1*x - a1*y + z2; z2 = b2*x - a2*y; return y; } };

inline double lufs_integrated(const float* x, size_t frames) {   // interleaved stereo, 48 kHz
  Biquad f[2][2];
  for (auto& c : f) {
    c[0] = {1.53512485958697, -2.69169618940638, 1.19839281085285, -1.69065929318241, 0.73248077421585};
    c[1] = {1.0, -2.0, 1.0, -1.99004745483398, 0.99007225036621};
  }
  const size_t H = 4800;                                          // 100 ms hop
  std::vector<double> q(frames / H, 0.0), z;                      // energy per hop, both channels
  for (size_t n = 0; n < q.size() * H; ++n)
    for (int c = 0; c < 2; ++c) { double y = f[c][1].tick(f[c][0].tick(x[2*n + c])); q[n / H] += y * y; }
  for (size_t j = 0; j + 4 <= q.size(); ++j) z.push_back((q[j] + q[j+1] + q[j+2] + q[j+3]) / (4.0 * H));
  auto lk = [](double ms) { return -0.691 + 10.0 * std::log10(ms); };
  auto gated = [&](double thr) { double s = 0; size_t k = 0;
    for (double v : z) if (lk(v) > thr) { s += v; ++k; }
    return k ? s / k : 0.0; };
  const double m = gated(-70.0);
  return m > 0 ? lk(gated(std::max(-70.0, lk(m) - 10.0))) : -HUGE_VAL;
}
```

Self-test: a 997 Hz sine at 0 dBFS in the left channel alone reads −3.01 LKFS [V]; at −23 dBFS in both channels it reads −23.0. The code above returns −3.010 and −23.000 [T]. Momentary is the 400 ms value, short-term a 3 s window. Loudness range (EBU Tech 3342 [R]; ffmpeg's report shows the same gates [T]): 3 s windows, gates at −70 LUFS and 20 LU under the mean, 95th minus 10th percentile.

| Destination, late 2026 | Integrated | True peak | Note |
|---|---|---|---|
| YouTube, general web | −14 LUFS | −1 dBTP | unpublished; louder uploads are turned down, quiet ones not raised [R] |
| Spotify | −14 LUFS | −1 dBTP, −2 if louder | [V] |
| Apple Music, Podcasts | −16 LUFS | −1 dBTP | survey [V] |
| TikTok, Instagram, Facebook | unpublished, about −14 seen | −1 dBTP | survey [V] |
| EBU R128 broadcast | −23 LUFS ±0.5 | −1 dBTP | survey [V] |
| ATSC A/85, US television | −24 LKFS | −2 dBTP | survey [V] |
| Netflix | −27 LKFS ±2, dialogue-gated | −2 dBTP | survey [V] |
| Cinema | none | — | calibrated room: −20 dBFS pink noise = 85 dB(C) per screen channel; trailers at most 85 Leq(m), adverts 82 [R] |

Default: −14 LUFS and −1 dBTP for dense, trailer-like films; −16 LUFS for quiet, dynamic films rather than limiting harder. Loudness range 5–12 LU for phones [D].

### 1.9 Mixing

Short-term loudness per stem, relative to the integrated target T [D]: dialogue or narration, if any, T ± 1; featured music T − 2 to T + 3; music under dialogue T − 18 to T − 12; spot effects and foley T − 12 to T − 6; hero hits (momentary) T + 3 to T + 8; atmosphere T − 26 to T − 18, never under T − 30.

- **Slots**: 25–60 Hz for one element at a time; 60–200 Hz bass and hit bodies; cut 2–4 dB at 200–500 Hz on pads and reverb returns; 1–4 kHz belongs to whatever leads, so dip music 2–4 dB there (Q 0.7–1) under a featured effect. High-pass every non-bass source at 80–150 Hz.
- **Width**: mid = (L+R)/2, side = (L−R)/2. High-pass the side at 120 Hz so bass is mono. Sub, hit bodies and bass centred; atmospheres wide (two noise seeds); pan with `L = cos θ, R = sin θ, θ = (pan+1)·π/4`. Correlation above 0.2 overall, above 0.9 under 120 Hz.
- **Headroom**: stems peak at −12 to −6 dBFS, the sum under −3 dBFS before mastering.
- **Small speakers** reproduce little under 250 Hz: every hit needs energy at 150–400 Hz and harmonics on its sub.

### 1.10 Music from code

- Pitch: `f = 440·pow(2, (note − 69)/12)`. Roots D, E♭, E, F put the low octave at 37–44 Hz.
- **Scales** (semitones) and mood: Lydian 0 2 4 6 7 9 11, wonder; Ionian 0 2 4 5 7 9 11, bright; Mixolydian 0 2 4 5 7 9 10, heroic; Dorian 0 2 3 5 7 9 10, hopeful minor; Aeolian 0 2 3 5 7 8 10, serious, epic; Phrygian 0 1 3 5 7 8 10, threat; harmonic minor 0 2 3 5 7 8 11, drama; octatonic 0 1 3 4 6 7 9 10, menace; whole tone 0 2 4 6 8 10, weightless; minor pentatonic 0 3 5 7 10, safe for generated melody.
- **Progressions**: i–VI–III–VII (epic loop); i–VII–VI–VII (drive); i–iv–VI–V (dark, major V to resolve); ♭VI–♭VII–I (triumphant end); I–II over a tonic pedal (wonder); i–♭II (threat); major triads a major third apart for awe, minor triads a major third apart for the uncanny (Lehman [R]). One chord per 2 or 4 bars; change chord on the cut.
- **Voice leading**: bass takes the root or a pedal. For three upper voices try every inversion and octave in MIDI 55–79 and keep the one with the smallest total movement; hold common tones; no thirds below about 130 Hz.
- **Ostinato**: a one-bar figure on chord tones (1–5–8–5 in sixteenths at 60–90 BPM, accents 1.0, 0.6, 0.8, 0.6), notes 80–150 ms. Keep it while the harmony moves; add a layer or octave every 4–8 bars.
- **Pedal, tension, release**: hold the tonic in the bass while chords change above; raise register, note density and level (+6 to +12 dB over 8 bars); hold ♭VII or V for the last bar; cut to a 2–8 frame gap; land on a low tonic with the hit.
- **Tempo at 24 fps**: frames per beat = 1440/BPM. Use 60 (24 frames), 72 (20), 80 (18), 90 (16), 96 (15), 120 (12), 144 (10), or 128 (45 per bar). Beat b falls at sample `b·2880000/BPM` in integers; never accumulate a floating step.
- **Humanising**: timing deviation of 5–15 ms standard deviation, correlated over time (sum of slow random walks) rather than white, which listeners prefer (Hennig et al. [R]). Notes on cuts stay exact. Velocity by metric position (1.0, 0.7, 0.85, 0.7) ±8 %; amplitude ∝ velocity², cutoff rising with velocity. Sections: 3–8 voices, ±5–10 cents, onsets spread 10–25 ms, vibrato 5–6 Hz after 300 ms.
- **Generating without sounding random**: one seeded 3–5 note motif, then repeat it, transpose it to each chord, invert it, vary every fourth bar (AABA); chord tones on strong beats; steps 55 %, repeats 15 %, thirds 20 %, leaps 10 % followed by a step back; phrase peak two-thirds through; Euclidean rhythms (onset i of k in n steps at `floor(i·n/k)`, such as 3-in-8, 5-in-16).

### 1.11 Sound design principles

- **Sync**: a hard-sync sound starts on the first sample of its frame or up to one frame late, never early: viewers detect sound leading picture at about 45 ms but lagging only at about 125 ms [R]. For slow attacks align the peak or the end.
- **Anticipation**: bring in the next scene's atmosphere 4–12 frames before the cut; overlap the old one 6–24 frames; end risers on the cut, with a 2–6 frame gap before a hit. Editors place cuts 1–2 frames ahead of the beat (lore, unverified).
- **Silence**: never absolute zero unless stylised; keep a bed near T − 35 LU. Strip to the bed for 0.5–2 s before the biggest moment and leave only the tail for 1–2 s after. At most two foreground elements at once (Murch [R]).
- **Distance d in metres**: gain `d_ref/max(d, d_ref)` (−6 dB per doubling); delay d/343 s, one frame per 14.3 m; low-pass at `clamp(500000/d, 300, 20000)` Hz, fitted to ISO 9613 air absorption of about 5, 9, 23, 77 dB/km at 1, 2, 4, 8 kHz [R]; reverb send +6 dB per doubling; pre-delay and early-reflection gap shrink toward zero; far sounds narrower with softer attacks. Across cuts change perspective by 6 dB at most.
- **Layering a hit** (band, length, start, level):
  - suck-back (reversed tail): 300 Hz–6 kHz, 0.3–1 s, ends 2–4 frames early, −12 dB
  - transient: 2–8 kHz, 5–20 ms, t0, −6 dB
  - body: 80–250 Hz, 80–200 ms, t0, 0 dB
  - sub: 30–60 Hz, 0.5–2.5 s, t0, −3 dB
  - character (metal ring, debris): 300 Hz–5 kHz, 0.3–2 s, t0 + 0–30 ms, −9 dB
  - tail: 200 Hz–8 kHz, 2–8 s, t0 + pre-delay, −10 dB

  Filter each layer to its band, check that low layers add rather than cancel, and never repeat a hit identically (±1 semitone, ±2 dB, new seed).

### 1.12 Sync in the container

AAC codes 1,024-sample packets and prepends priming samples: 1,024 for ffmpeg's native encoder (its first packet has timestamp −1024 [T]), 2,112 for Apple's [V]; 21 ms is half a frame. MP4 records this in an edit list so players skip it; ffmpeg writes the list itself, and Safari, Chrome and Firefox honour the start trim [V, Firefox bug thread]. Measured with ffmpeg 6.1.1: a burst at sample 48,000 decoded at sample 48,000; with the edit list ignored it came 1,024 samples late; 256 samples of padding stayed on the end [T].

1. Write a WAV of exactly `frames × 2000` samples.
2. Encode straight from WAV into the final MP4: `ffmpeg -i video.mp4 -i mix.wav -c:v copy -c:a aac -b:a 256k -movflags +faststart out.mp4`. Never pass through a raw `.aac` file (it cannot carry the delay), never add a manual offset, never disable edit lists. Do not write fragmented MP4: with `-movflags frag_keyframe+empty_moov` the audio decoded 1,024 samples late and the picture, which has B-frames, started two frames late, so sound led picture by 62 ms [T].
3. Prove it: put a one-frame flash and a 2,000-sample 1 kHz burst at a known frame of a test film, decode `out.mp4` to PCM with ffmpeg, cross-correlate with the master over ±4,800 samples. The lag must be 0, and `ffprobe` should show `start_time` 0 for both streams.
4. Re-measure true peak on the decoded AAC. At 256 kb/s, sensibly limited noise did not overshoot (−0.9 became −1.2 dBTP), but hard-clipped noise rose from +2.8 to +8.1 dBTP [T]: crushed masters overshoot, clean ones barely.

### 1.13 Verification without ears

| Check | How, and what passes |
|---|---|
| Loudness | own meter and `ffmpeg -i mix.wav -af ebur128=peak=true -f null -`: within 0.5 LU of target, meters within 0.1 LU of each other |
| True peak | 8× meter: at most −1.0 dBTP; at most 0 on decoded AAC |
| Loudness range | Tech 3342: 5–12 LU; flag under 3 or over 15 |
| Onsets | 5 ms energy envelope above 1 kHz, first crossing of 10 % of the cue's peak: within 5 ms of the cue |
| Crest factor | peak/RMS of the mix 12–18 dB; under 8 is crushed [D]. `astats` prints it as a ratio: take 20·log10 |
| Spectral balance | third-octave long-term spectrum flat to −3 dB per octave from 60 Hz to 4 kHz (pink noise is flat here), falling above 8 kHz; no band 6 dB above both neighbours [D] |
| Clicks | no sample-to-sample jump above 8× the local median jump and 0.1 full scale; check voice starts, ends, cuts |
| DC | mean per channel per second under 1e−4 |
| Clipping, bad numbers | zero samples at 0.999 or more, zero runs of equal peaks (`astats` flat factor), zero NaN or Inf (own check before writing the WAV) |
| Stereo | correlation above 0.2; mono sum within 3 LU of stereo |
| Phone test | high-pass 250 Hz, mono: every hero cue still has an onset; loudness drop under 6 LU |
| Dead air | `silencedetect=noise=-60dB:d=0.5` finds nothing unintended; last 100 ms under −60 dBFS |
| Reverb | RT60 by backward integration of the impulse response: within 10 % of intent |
| Picture of the sound | `showspectrumpic=s=1600x800:legend=1:scale=log`: no mirrored sweeps (aliasing), vertical lines (clicks) or line at 0 Hz |

## 2. Why

- **Loudness maths**: coefficients, gates, weights, the −0.691 constant, the −3.01 LKFS check and the true-peak filter were read today in [ITU-R BS.1770-5](https://www.itu.int/dms_pubrec/itu-r/rec/bs/R-REC-BS.1770-5-202311-I!!PDF-E.pdf) (November 2023). Meter tests and loudness range: [EBU Tech 3341](https://tech.ebu.ch/docs/tech/tech3341.pdf), [Tech 3342](https://tech.ebu.ch/docs/tech/tech3342.pdf).
- **Targets**: [Spotify](https://support.spotify.com/us/artists/article/loudness-normalization/) states −14 LUFS and −1/−2 dBTP. Other rows are from a [2026 survey](https://www.forasoft.com/learn/audio-for-video/articles-audio/lufs-targets-per-platform-2026) (rechecked November 2026) citing EBU R128 v5, ATSC A/85 and [Netflix](https://backlothelp.netflix.com/hc/en-us/articles/360001794307-Netflix-Sound-Mix-Specifications-Best-Practices-v1-5); it says YouTube, TikTok and Meta publish no number. Not read today: [AES77-2023](https://www.aes.org/standards/blog/2023/7/aes77-2023), [EBU R128 s2](https://knowledgehub.ebu.ch/files/live/sites/tech/files/shared/r/r128s2.pdf), [YouTube's volume page](https://support.google.com/youtube/answer/14106294), [SMPTE RP 200](https://pub.smpte.org/doc/rp200/20021107-pub/rp200-2002.pdf).
- **Modal impacts**: [van den Doel and Pai](https://www.cs.ubc.ca/tr/1996/tr-96-03) for damped-sine banks and friction-based decay; [Klatzky, Pai and Krotkov](https://www.cs.ubc.ca/labs/lci/papers/docs2000/pai-KlaPai00.pdf) for decay as the material cue; [Ren et al.](https://gamma.cs.unc.edu/gpdsynth/data/gpdsynth.pdf) for frequency-dependent damping. Bar and membrane ratios were recomputed today from beam and Bessel roots.
- **Water**: bubble frequency in [Cornell's bubble paper](https://research.cs.cornell.edu/Sound/bubbles/bubbles.pdf); damping and chirp from van den Doel's [liquid model](https://repository.gatech.edu/entities/publication/dcc121b6-5fdb-42db-b758-971522f01c70), coded in [Faust's bubble example](https://sources.debian.org/src/faust/2.14.4~repack2-1/examples/gameaudio/bubble.dsp).
- **Environmental recipes**: Farnell, *Designing Sound* (MIT Press, 2010; [patch pages](https://mitp-content-server.mit.edu/books/content/sectbyfn/books_pres_0/8375/designing_sound.zip/practical15.html)); our numbers are starting points, not quotations.
- **Oscillators, filters**: [Välimäki, Pekonen and Nam](https://mac.kaist.ac.kr/pubs/ValimakiPeknenNam-jasa2012.pdf) on polynomial band-limited steps; the [Audio EQ Cookbook](https://www.w3.org/TR/audio-eq-cookbook); Simper's trapezoidal SVF (Cytomic technical papers); the [Chamberlin form](https://musicdsp.readthedocs.io/en/latest/Filters/92-state-variable-filter-double-sampled-stable.html).
- **Reverb**: [Freeverb in Smith's book](https://ccrma.stanford.edu/~jos/pasp/Freeverb.html), constants in [tuning.h](https://dosbox-x.com/doxygen/html/tuning_8h_source.html); Dattorro, "Effect design, part 1", J. Audio Eng. Soc. 45(9), 1997, cross-read in a [student implementation](https://kaseypocius.github.io/MUMT618-DREV/how) that forgets to rescale the lengths; FDN practice in ["Let's write a reverb"](https://signalsmith-audio.co.uk/writing/2021/lets-write-a-reverb); Doppler by a moving delay tap in [Smith](https://ccrma.stanford.edu/%7Ejos/pasp/Doppler_Simulation.html).
- **Sync**: [Apple's priming appendix](https://developer.apple.com/documentation/quicktime-file-format/appendix_g_audio_priming_handling_encoder_delay_in_aac.md); the [Firefox edit-list bug](https://bugzilla.mozilla.org/show_bug.cgi?id=1703812) (start trim worked in Firefox, Chrome and Safari; end padding was the fault); an [ffmpeg ticket](https://ffmpeg.org/pipermail/ffmpeg-trac/2023-July/066547.html) on fragmented MP4; our round trip with ffmpeg 6.1.1 gave zero lag for plain MP4 and 62 ms for fragmented. Lip-sync thresholds: [ITU-R BT.1359](https://www.itu.int/dms_pubrec/itu-r/rec/bt/R-REC-BT.1359-1-199811-I!!PDF-E.pdf).
- **Music**: correlated timing drift preferred to white jitter ([Hennig et al., 2011](https://pmc.ncbi.nlm.nih.gov/articles/PMC3202537)); Euclidean rhythms (Toussaint, 2005); film harmony (Lehman, *Hollywood Harmony*, 2018); voice leading (Tymoczko, *A Geometry of Music*, 2011); mix spectra ([Pestana et al., 2013](https://www.aes.org/e-lib/browse.cfm?elib=17010)).

## 3. Reference implementations and reading

- [libebur128](https://github.com/jiixyj/libebur128), MIT: reference meter to compare against.
- ffmpeg `ebur128`, `loudnorm`, `astats`, `showspectrumpic`, `silencedetect` ([source](https://ffmpeg.org/doxygen/trunk/f__ebur128_8c_source.html)), LGPL/GPL, run as a program.
- Faust [reverbs.lib](https://sources.debian.org/src/faust/2.79.3%2Bds-2/libraries/reverbs.lib), licence varies per function [R]: readable Dattorro, FDN, Freeverb.
- Mutable Instruments Rings, Elements, Plaits (pichenettes/eurorack), MIT [R]: modal and string code.
- Synthesis ToolKit (Cook, Scavone), permissive [R]: waveguides, modal bars.
- Smith, *Physical Audio Signal Processing*, free online: strings, waveguides, FDN theory.
- Zavalishin, *The Art of VA Filter Design*, free PDF: SVF and ladder.
- Giannoulis, Massberg, Reiss, "Digital dynamic range compressor design", JAES 60(6), 2012.

## 4. Open questions and traps

- **Unverified today**: every [R]; above all Hennig's numbers, AES77, cinema levels, the Dattorro and Freeverb coefficients and YouTube's behaviour (one upload test settles that). The sync results hold for ffmpeg 6.1.1 as decoded by ffmpeg: re-run the round trip after any change of encoder, container or flags, and check one browser.
- **Playback processing**: YouTube's "stable volume" compresses dynamics on many devices [R], so a 15 LU film may be flattened; and forcing a sparse film up to −14 LUFS destroys its contrast. Platforms do not raise quiet uploads.
- **Decorrelated atmospheres lose 3 dB in mono** against centred sounds; balance on the mono sum too.
- **Aliasing** hides in FM, drive and fast risers; inspect every riser's spectrogram.
- **Our Q, contact-time, level and distance tables are judgement.** An agent cannot hear them: get a human listening pass before trusting a new recipe.
- **Tails across cuts**: decide per cut whether a reverb tail overlaps or fades in 1–2 frames; an abrupt stop reads as a fault.
