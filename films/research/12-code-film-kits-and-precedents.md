# Films made from code: kits, the December 2026 wave and the precedents

Research note 12, 2026-12-25: the published kits for agent-written C++ film, what video models
need from a motion guide, and what older code-film traditions already solved.

**Reading the evidence.** **[read]**: the page was fetched and read today. **[title]**: only its
search listing was seen, because the fetch service's shared hourly budget ran out; treat it as a
lead. **[memory]**: well-documented history written from prior knowledge, not re-read today.
Claims by the six video creators come from `00-source-videos.md` unless tagged. Their numbers are
self-reported single runs, and several other sources are vendors selling what they describe.
Nothing here was reproduced by us.

## 1. What to do

### 1.1 Practices to adopt

| Practice | Default for our kit | Seen in |
|---|---|---|
| **A1** One film is one program with one shot table, cut on whole frames, total asserted | `frames = round(seconds × fps)`; 25 s × 24 = 600; the build fails if rows do not sum | Starter kit `WORKFLOW.md`, `PROMPT.txt` [read]; Superbash |
| **A2** A frame is a pure function of frame number and parameters | `t = frame / fps`; no wall clock, no state between frames, randomness keyed on (seed, frame, pixel, sample) | Remotion's flicker rule, demos, shader films [memory]; agent-written C++ byte-identical across runs and thread counts (Sulat [read]) |
| **A3** Render one shot alone; untouched shots stay identical | `--shot N`; one file per shot; cache key = hash(shot and shared parameters, kit version, mode, size, samples) | Starter kit `--shot N` [read]; Superbash's 95 s re-render; Manim's hash cache [memory]; Houdini PDG |
| **A4** Print the timeline without rendering; generate the prompt's timed shots from it | `--list` and `timeline.json` are the only source of shot times | Starter kit `--info` [read]; Kos's "prompt and guide disagree" |
| **A5** Everything a director would change is a named number | One settings block per film | Amine AI's settings file; Superbash's one-line camera fix; the `alpine` sample's lens edit, 38 to 32 [read] |
| **A6** Timing curves are data beside the code | Sync tracks on rows (1.3) | GNU Rocket; Motion Canvas time events [memory] |
| **A7** With music, the soundtrack owns the clock | `cut_frame = round(beat × 60 / BPM × fps)`; prefer BPM = 1440 / n at 24 fps | Demoscene [memory]; a music-video pipeline that cuts on beats [title] |
| **A8** Generate, do not store; compute heavy content once and look it up per frame | Simulations and procedural assets built in `Film::build` | 64k intros [memory]; Amine AI's water and debris |
| **A9** Iterate at the cheapest level that shows the fault, hardest shot first | Shot table, guide, quarter-size preview, final; 480p before any larger generation | Chase AI; Kos; `WORKFLOW.md`, `PROMPT.txt` and cpp-3d-styles' skill [read]; Manim's quality presets |
| **A10** Look at start, middle and end of every shot and both sides of every cut | Contact sheet per shot plus cut pairs; one viewing at normal speed, silent | `PROMPT.txt`, `WORKFLOW.md` [read]; Kos's best agent checked all 624 frames and 11 cuts |
| **A11** Measure the frame in code and compare with the brief | Subject height in pixels, visibility and exposure as assertions (1.3) | Kos (715 of 1080 px against a two-thirds request); code hit a target radius within 0.5 px where four image models averaged 4% to 18% off (Sulat [read]) |
| **A12** Check the shot table for physical sense | `speed = distance / time` between shots; hide impossible travel behind a hard cut | Kos (the train); Keyframes [read] |
| **A13** Score every version on fixed categories against references; fix the worst first | Six categories, 0 to 10 (1.3) | Amine AI; Riley Brown's 85 to 90% bar; Code2Video's critic |
| **A14** A different model judges blind, picture and sound | It gets brief, frames and timeline, not the builder's notes; cites frame numbers; may answer "no defect" | Kos (12 problems found); cpp-3d-styles requires an independent reviewer model [read]; judges favour their own model's work (NeurIPS 2024); a judge said "none" correctly 5 times in 32 (Hackernoon [read]) |
| **A15** Guide: one flat colour per object for the whole film, plain surfaces, big simple shapes, a horizon | Our `guide` mode; key listed in the prompt | Kos; Superbash; the WHITEOUT key [read]; Renoise, Runware [read] |
| **A16** Give each input one job | Guide: camera, cuts, framing, pace. Images: identity and look, made without the grey box in view. Text: sound, acting, exclusions, and that shapes are position markers | `WORKFLOW.md` steps 3 and 4; Runware; Magic Hour [read] |
| **A17** Fix one shot and splice it back; upscale an approved draft, do not regenerate it large | Per-shot files joined by ffmpeg | Superbash; WHITEOUT's 3 and 6 credit pickups and 5 credit upscale [read] |
| **A18** Never overwrite a version; every stage resumable | `out/<film>-vN.mp4` | WHITEOUT keeps its v1 [read]; long agent runs died at 61 minutes twice (Keyframes [read]) |
| **A19** Report authoring and export time separately, what was already built, and any review not done | Report: output path, shot timings, renderer, export time, replay command, unverified items | `PROMPT.txt`, `BENCHMARK.md` [read]; Kos; cpp-3d-styles `AGENTS.md` [read] |
| **A20** Start from a worked example, fetched by a lookup tool | A recipe library queried for at most three candidates; one editable copy extracted; the catalogue stays out of context | Riley Brown; cpp-3d-styles' 630 recipes and `styles.py` [read] |

### 1.2 Mistakes to avoid

| Mistake | Result | Instead | Seen in |
|---|---|---|---|
| **M1** Text, labels or shot numbers in the guide | The model draws them | Labels only in a separate review render | Kos; Renoise [read] |
| **M2** Fading with transparency | A real ghost | Move it out of frame, or cut | Kos |
| **M3** Animated mannequin limbs as a person's reference | The stiff walk is copied; text cannot override a video reference | Limbless markers carrying position, facing and pace; acting in text | Superbash |
| **M4** Decorated grey-box surfaces | Markings and bright blocks leak | Plain surfaces, a strict materials line, key colours near the final colour | Superbash; WHITEOUT's muted key [read] |
| **M5** Prompt written from memory | Prompt and guide disagree | A4 | Kos. `WHITEOUT.md` itself holds a base prompt and a revised cut whose shot 4 starts eight frames earlier [read] |
| **M6** Straight to high resolution | A 1080p draft can cost 30 to 45 minutes | A9 | Kos; Chase AI via Digital Zoom Studio [read] |
| **M7** Believing "C++ is faster" | Kos's C++ guide rendered slowest on an idle Mac: 94 s against 62 s (three.js) and 36 s (Blender). The benchmark behind the claim began with a compiled engine | Quote brief-to-checked-guide time beside the kit's build cost | Keyframes, `BENCHMARK.md` [read] |
| **M8** A one-sentence brief | A toy: 136 lines, no light or shadow; no triangles unless asked | References, shot list, named requirements | Amine AI; Sulat [read] |
| **M9** State between frames, clock time, mixed frame rates | Flicker; 24 fps motion inside a 60 fps file | A2; one fps constant for picture, sound and encoder | Remotion [memory]; Keyframes [read] |
| **M10** Tests that only prove the code runs | Shortcuts: a "fast" matrix multiply exploited repeating inputs; an agent opened the answer key | Check numbers on varied inputs; seal a judge's inputs | Sulat; Hackernoon [read] |
| **M11** Small or fast things that must stay exact | Drift peaks in the fastest moments; small shapes mutate | Keep exact things large and on screen for seconds | Renoise [read] |
| **M12** A reveal whose continuity nobody checked | A hidden creature was plainly visible two shots later, in every run | Per-shot "must be visible" and "must be hidden" expectations | Kos; WHITEOUT's early eyelid [read] |
| **M13** Blur, grain or shake in a guide | The motion signal degrades and the output inherits it | Guide mode stays clean | Runware [read] |

### 1.3 Defaults and formulas

**Music sync (Rocket convention).** `row = t × (BPM / 60) × rows_per_beat`, t in seconds; default
8 rows per beat (range 4 to 16). Frames per beat = `fps × 60 / BPM`: 12 at 120 BPM and 24 fps.
When it is not whole, round each cut; the error is at most half a frame (20.8 ms), inside the
detectability window of about 45 ms early to 125 ms late in
[ITU-R BT.1359-1](https://www.itu.int/dms_pubrec/itu-r/rec/bt/R-REC-BT.1359-1-199811-I!!PDF-E.pdf)
[memory].

**Subject size.** Height H (m), distance d (m), focal length f (mm), sensor height s (mm):
`fraction of frame height = H × f / (d × s)`, for d much larger than f. Use the kit's sensor
constant; a 16:9 crop of a 36 mm gate is 20.25 mm high. Check against Superbash's story (the 24 mm
lens and 1.8 m rider are our assumptions): 69 m up and 114 m back is 133 m away, so a rider fills
1.6% of frame height, 17 px at 1080p; at 18 m up and 21 m back it is 7.7%, 83 px. Suggested floor
(ours, untested): a subject that must read fills at least 5%.

**Review gate (ours, built on Amine AI and Riley Brown; untested).** Categories: light, motion and
simulation, staging and framing, continuity, sound, story clarity. Stop when each is at least 7, the
mean at least 8.5, and the blind judge lists no blocker. Ask a person when two rounds running fail
to raise the lowest score.

**Guide file.** H.264 MP4, `yuv420p`, no audio track, 24 fps, 1920×1080 for 16:9, the aspect of the
requested output. Length must fit the model (2.3): 15 s for Seedance 2.0, under 30 s for 2.5 (2.6
unverified), 45 s for HappyWan. Split longer films at cuts.

**Colour key (ours, untested).** Each key sits in the colour family of what it becomes, so a leak
reads as a slightly wrong material. Neighbours differ clearly in hue or lightness, because 4:2:0
video at 480p will not keep exact values.

```cpp
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

// Rocket-style sync track: integer rows; a key's interp shapes the span to the next key.
enum class Interp { Step, Linear, Smooth, Ramp };
struct Key { int row; float value; Interp interp; };          // sorted by row

inline double row_at(double t_s, double bpm, int rows_per_beat) {
    return t_s * (bpm / 60.0) * rows_per_beat;                // rows
}
inline float eval(const std::vector<Key>& k, double row) {
    if (k.empty()) return 0.0f;
    if (row <= k.front().row) return k.front().value;         // hold before the first key
    if (row >= k.back().row)  return k.back().value;          // hold after the last key
    auto hi = std::upper_bound(k.begin(), k.end(), row,
                               [](double r, const Key& a) { return r < a.row; });
    const Key& a = *(hi - 1);
    const Key& b = *hi;
    double t = (row - a.row) / double(b.row - a.row);         // 0..1 inside the span
    switch (a.interp) {
        case Interp::Step:   t = 0.0; break;
        case Interp::Linear: break;
        case Interp::Smooth: t = t * t * (3.0 - 2.0 * t); break;
        case Interp::Ramp:   t = t * t; break;
    }
    return float(a.value + (b.value - a.value) * t);
}

// Frame-height fraction filled by a subject H metres tall, d metres away (pinhole, d >> f).
inline double frame_fraction(double H_m, double focal_mm, double d_m, double sensor_h_mm) {
    return (H_m * focal_mm) / (d_m * sensor_h_mm);
}
inline double distance_for(double H_m, double focal_mm, double fraction, double sensor_h_mm) {
    return (H_m * focal_mm) / (fraction * sensor_h_mm);       // metres
}

// FNV-1a, 64 bit: hash the 8-bit frame before it reaches the encoder.
inline std::uint64_t fnv1a64(const std::uint8_t* p, std::size_t n) {
    std::uint64_t h = 14695981039346656037ull;                // offset basis
    for (std::size_t i = 0; i < n; ++i) { h ^= p[i]; h *= 1099511628211ull; }   // FNV prime
    return h;
}
```

Our own code, compiled and run for this note. The four curve shapes are Rocket's key types [read];
the ramp's exponent of 2 is from memory. Determinism test: one frame rendered alone, inside its
shot, and on 1 and 4 threads must give one hash.

### 1.4 Checklist before sending a guide or calling a film done

1. Shot rows sum to the total; `--list` matches the written shot list.
2. Every cut pair and each shot's first, middle and last frame was looked at.
3. Each named subject meets its measured size and visibility expectations.
4. No text, transparency, blur, grain, limb animation or decorated surface in the guide.
5. The prompt came from the timeline; its colour key matches the guide.
6. A different model judged it blind; each item on its list is answered.
7. Lowest resolution first; afterwards, cut positions are compared with the timeline.

## 2. Why

### 2.1 The December 2026 wave

| Who, when | Published | Measurements | Reported failures |
|---|---|---|---|
| Peter Gostev, mid-Dec: [cpp-3d-styles](https://github.com/petergpt/cpp-3d-styles) [read: landing page, `AGENTS.md`, `SKILL.md`] | Offline C++ shorts, then 630 styles, each a six-second film, a numbered JSON recipe and its C++; a `code-to-video-cpp` skill, tests, tools, a viewer; later 13 short films [title]. `styles.py` has `find` (up to three matches; search by material, light or movement, not plot), `show`, `code` (entry points, what to keep or change), `extract` (editable copy) and `sample`. Rules: prove the hardest beat in motion, keep approved work intact, verify the final encode, report any review not done | Up to 12 CPU threads and a BVH over about a million triangles (his account, via Sulat). MIT per [Keyframes](https://getkeyframes.com/blogs/guides/gpt-6-3-astra-video) [read] | Renderer internals and review workflow not read |
| [Sulat](https://news.sulat.com/2026/12/13/astra-cpp-rendering/), 13 Dec [read] | Independent test: 4 cores, eight models, one run each | 1600×1200 hero render in 3.4 s; a 3.2-million-triangle scene in 24.0 s on 4 threads, 90.5 s on one; seven of eight models gave a usable render | The image model's picture was the most photoreal |
| Chase AI, 13 to 14 Dec, [cpp-motion-guide](https://github.com/cth9191/cpp-motion-guide) [read] | Starter kit, prompts, benchmark (2.2) | C++ 10m16s and $6.07; three.js 14m27s; Blender 16m30s. Exports: 14.8 s, 23.8 s, 109.0 s. WHITEOUT: 39 credits (25 draft, 3 and 6 pickups, 5 upscale) | Engine build untimed; one Windows PC; single runs. A [critical reading](https://digitalzoomstudio.net/2026/12/c-motion-guide-for-ai-video-a-25-second-film-for-39-credits-and-what-the-carousel-leaves-out/) [read] adds that fixing one shot saves more than the renderer |
| Erik Kos, 19 Dec; figures via Keyframes | Re-test with the engine build timed | Engine from nothing: 27 min and about $5 with one model, 1h48 and $38 with another. Jad M.H's 30 s film, 18 Dec: C++ 26 min, three.js 25 min, Blender 34 min | Blind judge about 5 of 10; every guide needed a fix round |
| Amine AI, 19 Dec | A whole film in C++ with a self-scoring loop | One sentence: about 2.5 min, 136 lines | People moving |
| Superbash, Aidan Stanik, 20 Dec | Guide workflow with a credit receipt; lensing and spacecraft in C++ and Metal | Cuts within one frame with a guide, up to 13 frames off without | Copied mannequin walks; leaking surfaces; unreal humans |
| Intelligence Bench, via [Hackernoon](https://hackernoon.com/un-shredding-the-truth-what-gpt-63-astra-taught-us-about-models-harnesses-and-code) [read]; [video](https://www.youtube.com/watch?v=Ui50MoH90RU) [title] | GPT-6.3 Astra and Fable 5.2 each build a two-minute 4K space film in C++ with synthesised sound | 20 hours each on one high-end GPU. Fable wrote its own ray tracer at about three times the API cost; Astra used the GPU vendor's rendering software and was preferred | The host reviewed both drafts twice to flag glitches |
| [Renoise](https://renoise.ai/blog/blender-ai-video), 17 Dec [read], vendor | Blender Python grey box into Seedance 2.5 edit mode | 12 s vertical shot, 17 camera keyframes | Small shapes mutate; timing fixes need a re-render |

Also, all [title]: [Simon Willison's](https://simonwillison.net/2026/Dec/13/astra-is-a-beast/)
1,635 lines of C++ for a 30 s animation; a
[Linux fork](https://github.com/scenaristeur/cpp-motion-guide) of the starter kit;
[CineBox](https://github.com/zubair-trabzada/CineBox), adding an offline shot viewer; a
[skill wrapper](https://github.com/anton-abyzov/vskill/pull/279); a
[music-video pipeline](https://github.com/tomasbusse/video-studio/pull/5) with four C++ guides, a
lip check per shot and beat cuts; [underpaint](https://github.com/Braden1996/underpaint),
agent-written previs with its own viewer;
[seedance-reskin](https://github.com/DisturbedMediaGroup/seedance-reskin), which turns a grey
blocking clip into a motion-locking prompt; a Blender
["backlot" skill](https://github.com/pandazki/pneuma-skills/pull/156); a
[single-header film.cpp](https://github.com/emircesur/Linnea/pull/21).

### 2.2 The public starter kit in detail

From the repository's own files [read]. MIT.

- **Layout.** `engine/` (with `scene.hpp`), `films/alpine/film.cpp`, `films/starter/film.cpp`,
  `tests/`, `docs/SETUP.md`, `docs/DIRECTING.md`; at the top `README.md`, `WORKFLOW.md`,
  `WHITEOUT.md`, `BENCHMARK.md`, `PROMPT.txt`, `SHA256SUMS.txt`, a Windows starter script and three
  Python helpers (`mac_guide.py`, `guide.py`, `doctor.py`).
- **Renderer.** A GPU rasteriser: Metal on a Mac with a CPU fallback, Direct3D 11 on Windows x64.
  The benchmark began with the engine compiled as a shared library.
- **Flags.** `--check` and `doctor.py` test the tools; `--new <name>` makes a film folder; `--info`
  lists shots; `--shot N` renders one; `--pass wire` gives a geometry view.
- **Samples.** `alpine`: one 5 s shot of an orange plane over mountains. `starter`: a 4 s ball with
  a cut at 2 s. Output: silent 1080p, 24 fps H.264 MP4.
- **Agent prompt.** Read the README, starter film and scene header; check tools; `--new`; edit only
  that folder; simple shapes, clear silhouettes; keep scale and screen direction; then the checks
  in A9, A10 and A19; start no cloud job.
- **Colour key** (in the WHITEOUT benchmark brief, not the README): blue-grey ice, white snow, pale
  grey animal, charcoal armour, ivory helmet, amber visor, orange fire, dark smoke: muted colours
  near the final palette.
- **Master prompt sections.** Goal, references, continuity, timed shots, visual style, audio,
  exclusions, consistency; nine reference images and the guide as the one video.
- **Tests.** A `tests/` folder, checksums and a linked CI run exist; what they assert was not read.
- **Claims and caveats.** C++ took 29% less time than three.js and 38% less than Blender, one
  revision included. The file itself says: engine creation excluded, single runs, one Windows PC
  with a top-end GPU, no equally tuned starter for the other tools. On the same starter one model
  took 11m42s and another 60m34s, a wider gap than any between toolchains.

### 2.3 What reference-to-video models accept

| Model | Output clip | Reference video | Images | Source |
|---|---|---|---|---|
| Seedance 2.0 | 4 to 15 s, 24 fps, 480p to 4K | Up to 3; 2 to 15 s each, 15 s total; 200 MB; 24 to 60 fps; 300 to 6000 px a side; MP4 or MOV | 9 | [Spec sheet](https://seedancetips.com/guides/seedance-2-spec-sheet/), [Magic Hour](https://magichour.ai/blog/seedance-20-reference-guide), both citing vendor documentation [read] |
| Seedance 2.5 | 4 to 30 s | Up to 10, under 30 s combined; edit mode takes one clip of 4 to 30 s | 30 | [Runware](https://runware.ai/docs/models/bytedance-seedance-2-5/guides/motion-control), Renoise [read] |
| Seedance 2.6 | 30 s a take; 4K, 1080p on Flash | Up to 10; durations not stated | 30 | [Stork](https://www.stork.ai/blog/seedance-26-tested-better-acting-same-30-second-cap.md), 19 Dec [read]: about $0.24, $0.60, $0.97 a second at 720p, 1080p, 4K |
| HappyWan | 2 to 45 s, 24 fps, 480p to 1080p | Up to 10, 45 s total, 200 MB each | 50 | [Vendor guide](https://www.alibabacloud.com/help/en/model-studio/happywan-guide), updated 24 Dec; [second source](https://videoany.io/guides/happywan-reference-to-video) [read] |

The guide is a motion signal, not picture content: it supplies camera movement, pace, framing and
trajectories, while identity and materials come from images and text (Runware). Match the output
aspect to the guide. First-frame and last-frame modes cannot be combined with references in either
family (Magic Hour; the HappyWan guide); WHITEOUT's reveal fix used that mode as a separate 3 s job.

Flat shapes are treated as placeholders when the prompt says what the input is, what each shape
becomes, and what stays (geometry, camera) against what changes (surfaces, light, weather)
(Renoise; Kos). Soft form shading is acceptable: Runware's example is a grey clay turntable.
Failures are in 1.2. Timing is only approximate by default (Magic Hour), so Superbash's one-frame
accuracy must be checked on every generation.

### 2.4 Earlier traditions and what to reuse

| Tradition | What it learned | Reuse |
|---|---|---|
| Demoscene 4k and 64k intros [memory] | Content is parameters plus generators: textures and meshes stored as the steps that build them (Farbrausch's operator tools, [Conspiracy's apEx](https://conspiracy.hu/release/tool/apex)), music as notes plus a synthesiser ([4klang](https://github.com/hzdgopher/4klang), [Sointu](https://github.com/vsariola/sointu)), then minified shaders and a compressing linker or packer ([Crinkler](https://github.com/runestubbe/Crinkler) for 4k, kkrunchy for 64k). Groups build a tool once and ship with it for years. Picture follows the music's playback position | A7, A8; invest in the kit, not each film |
| Shader films [memory] | A picture as a function of pixel and time needs no scene graph, parallelises trivially and can be evaluated at any time. Distance fields give rich shapes from little code ([Quilez](https://iquilezles.org/articles/nvscene2008)). Feedback buffers break random access | A2; distance fields for organic forms; no simulation in the per-frame path |
| Processing, openFrameworks, Cinder, Nannou [memory] | A draw loop tied to real time suits installations; for film, repeatable output must be opted into by stepping on frame count and seeding | Offline stepping is our only mode |
| Manim [memory] | A scene is a script of timed animations with easing; presets from 480p at 15 fps to 2160p at 60 fps; each animation cached under a hash of its inputs | A3, A9 |
| Motion Canvas [memory] | Animations read top to bottom as generators; named time events are retimed in an editor against the voice-over without touching code | A6 |
| Remotion [memory]; HyperFrames [title] | A frame is a pure function of its number, which allows parallel and partial renders; seeded random and a lint rule enforce it; the rules ship as an [agent skill](https://www.remotion.dev/docs/ai/skills) | A2; ship our rules as a skill |
| Blender and Houdini pipelines [memory] | Headless scripted renders; simulations baked before frames render out of order. [PDG](https://www.sidefx.com/docs/houdini/tops/intro.html) caches per work item; [wedges](https://www.sidefx.com/docs/houdini/tops/wedge.html) sweep a parameter | A3; a wedge contact sheet for one number |
| Teaching renderers [memory] | [pbrt](https://pbrt.org/), a textbook and a renderer, earned a Scientific and Technical Academy Award in 2014 and seeded LuxRender. Arnold began as one developer's brute-force path tracer | A small, clear, tested core is a sound base |
| Production path tracers [memory] | Studios moved to one simple algorithm because it removed special cases and artist labour; its error is noise, which denoising handles ([Christensen and Jarosz](https://graphics.pixar.com/library/PathTracedMovies)). Hyperion, Manuka and [MoonRay](https://github.com/dreamworksanimation/openmoonray) took research ideas to features | Path trace and denoise; do not chase their breadth |

### 2.5 How a film is structured as code

- **Timeline.** Remotion sequences, Manim's play list, OpenTimelineIO [memory]. Ours: a shot table
  in integer frames, exported as `timeline.json`.
- **Scene and parameters.** Operator stacks, USD layers, Houdini asset parameters [memory]; Amine
  AI's settings file. Ours: named objects whose transforms are functions of time, and one settings
  block mirrored to JSON.
- **Sync tracks and hot reload.** [GNU Rocket](https://github.com/rocket/rocket): float tracks
  keyed on rows, an editor linked to the running demo over a network socket for live scrubbing,
  and the same client playing exported tracks in the release build [read]. Ours: 1.3, tracks as
  JSON, reloaded without recompiling.
- **Deterministic replay and caching.** Intros regenerate everything each run; Manim and PDG cache
  by inputs. Ours: frame hashes as tests, A3 for the cache.

### 2.6 Agent-driven creative loops

Reported to work:

- **Render, look, revise** catches gross errors: subjects as specks, things off frame (Superbash;
  Riley Brown). So do research systems:
  [BlenderAlchemy](https://arxiv.org/abs/2404.17672), [SceneCraft](https://arxiv.org/abs/2403.01248),
  [VIGA](https://arxiv.org/pdf/2601.11109) [memory of abstracts].
- **A separate critic with spatial grounding.** [Code2Video](https://arxiv.org/pdf/2510.01174) splits
  planner, coder and critic, gives the critic anchor positions for layout, and reports about a 40%
  gain over direct code generation [memory of abstract].
- **Spending on verification.** [BlenderGym](https://arxiv.org/abs/2504.01786): the verifier
  improves with more compute, and the split between generating and verifying matters [memory of
  abstract].
- **Measuring in code.** Kos's best agent measured its frame; code makes fuzzy perception
  checkable (Hackernoon). Vision models fail simple geometry judgements
  ([paper](https://arxiv.org/abs/2407.06581)), so never ask a judge what a ruler can answer.

Where it stalls:

- Quality plateaus: about 5 of 10 from a blind judge, the same two mistakes in every run, a human
  fix round every time (Kos). BlenderGym reports leading systems struggling on edits people find
  easy.
- Judges rationalise, and models favour their own output
  ([NeurIPS 2024](https://arxiv.org/abs/2404.13076)).
- Long runs break: server errors at 61 minutes, and plan limits that locked one tester out for four
  days (Keyframes).
- Iteration does not fix people or organic motion.

### 2.7 Honest limits

Weaker than conventional tools or video models:

- **People, faces, natural movement** (Amine AI, Stanik, Keyframes).
- **Organic detail and photoreal look.** The image model's picture was the most photoreal (Sulat);
  nature in code looked artificial (Keyframes).
- **Time to first good frame.** An engine from nothing took 27 min to 1h48, and a mature engine
  rendered the same guide faster (Kos). A first version of a code-made video: 10 to 35 min and
  $1.50 to $18 (Keyframes).
- **Render cost on our hardware.** 24 s a frame on 4 cores (Sulat) implies about 4.8 hours for a
  30 s film at that scene size (our extrapolation).
- **Asset breadth and taste.** Every model, material and sound must be made; Stanik's own verdict
  is thin story and off perspective.

Stronger:

- **Exact geometry and timing.** 0.5 px against 4% to 18% (Sulat); one frame against 13
  (Superbash).
- **Repeatability.** Byte-identical across runs and threads, where one prompt gave an image model
  four different pictures (Sulat).
- **One-number edits.** A gloss flag changed only the chocolate across 24 runs (Sulat); sunset to
  night for no credits (Amine AI).
- **Codable physics.** Lensing, water, debris (Stanik, Amine AI).
- **Cost per iteration.** Local renders are free; hybrids cost $3.90 for 26 s (Kos) and 39 credits
  for 25 s (WHITEOUT).

### 2.8 Gaps a serious kit should fill

Nothing we read provides these.

1. One scene description yielding both a clean guide and a finished render.
2. Frame measurement and per-shot expectations as a library feature, not an agent's improvisation.
3. Determinism tests in the kit: frame hashes across thread counts and platforms.
4. A CPU-only path to finished frames with a stated cost per frame. The public starter is a GPU
   rasteriser for guides only.
5. Timing data separated from code, with a scrub-and-edit loop of Rocket's quality.
6. Sound as a measured output: loudness, cue-to-frame alignment.
7. A conformance check of the video model's output against the guide: detected cuts and subject
   boxes compared with the timeline.
8. Person proxies made for video models: position, facing, eyeline and pace, no limb cycle.
9. Per-model guide profiles as data (length cap, label syntax, aspect), so films split themselves.
10. A blind-judge protocol with sealed inputs, a fixed rubric, an allowed "none" and calibration
    against human scores. cpp-3d-styles already requires an independent reviewer model.

## 3. Reference implementations and reading

- [cth9191/cpp-motion-guide](https://github.com/cth9191/cpp-motion-guide): the most complete public
  guide workflow, with prompts and stated caveats. MIT.
- [petergpt/cpp-3d-styles](https://github.com/petergpt/cpp-3d-styles): closest to our kit: C++
  looks with recipes, a lookup tool and an agent skill. Read its review workflow before designing
  ours. MIT per Keyframes (unverified).
- [GNU Rocket](https://github.com/rocket/rocket): the sync-tracker model in a few hundred lines of
  C. Zlib licence [read].
- [64k resources](https://64k-scene.github.io/resources.html), the
  [Immersion write-up](https://www.ctrl-alt-test.fr/2018/a-dive-into-the-making-of-immersion) and
  [Conspiracy's articles](https://conspiracy.hu/articles): how groups build tools and generate
  content. Of the tools in 2.4, Crinkler is zlib and Sointu MIT [memory]; the rest are unchecked.
- [Quilez's articles](https://iquilezles.org/articles/): distance fields, noise, ray marching.
  Licence per article; Shadertoy code defaults to a non-commercial licence [memory], so do not
  copy it.
- Remotion on [flickering](https://www.remotion.dev/docs/flickering) and
  [randomness](https://www.remotion.dev/docs/using-randomness): the clearest statement of frame
  purity. Source-available; companies above three people need a licence [memory].
- [Motion Canvas time events](https://motioncanvas.io/docs/time-events) and the
  [Manim deep dive](https://docs.manim.community/en/stable/guides/deep_dive.html): timing as data,
  caching by hash. Both MIT [memory].
- [Physically Based Rendering](https://pbr-book.org/) with pbrt-v4, and OpenMoonRay (2.4): a path
  tracer explained part by part; a production renderer to read, not imitate. Book free online;
  both codebases Apache-2.0 [memory].

## 4. Open questions and traps

- **One guide with cuts, or one per shot?** The wave shows single guides with 11 cuts landing within
  a frame (one creator's measurement). A HappyWan guide site advises a short continuous clip with
  cuts removed. Test both on one film and measure cut offsets.
- **Seedance 2.6 reference-video limits** were not found in a primary source; "under 30 s combined"
  is carried over from 2.5. All limits here come from vendors and guide sites and will change:
  re-check before a paid run.
- **"Byte-identical" needs a definition.** Hash frames before the encoder. MP4 bytes can also
  depend on the ffmpeg build, encoder thread count and metadata; pin them before promising file
  identity (a precaution, untested).
- **Key colours: maximally distinct, or near the final palette?** Superbash's leak and the published
  key argue for the second; nobody has measured it. Likewise shaded against flat guides: clay
  shading is documented for Seedance 2.5 only.
- **Is self-scoring worth its cost?** It turned one toy into a film, yet a blind judge still gave
  about 5 of 10 elsewhere. Log score against round for every film to see where it flattens.
- **Benchmarks are thin.** Every timing in 2.1 is a single run on different hardware, models and
  amounts of pre-built engine, as the starter kit's own notes admit. None is a property of C++.
  The only CPU numbers near our hardware are Sulat's, so budget samples and scene size from our
  own measured cost per frame.
- **Unread leads** that may already fill gaps 5, 7 and 10: cpp-3d-styles' review workflow,
  underpaint, CineBox, seedance-reskin, and four 2026 papers on this loop [title]: VibeVideoBench
  ([2610.35864](https://arxiv.org/pdf/2610.35864)), Reels-RSI
  ([2610.14495](https://arxiv.org/pdf/2610.14495)), VibeVideoAgent
  ([2611.34237](https://arxiv.org/pdf/2611.34237)), VideoRSI
  ([2611.38151](https://arxiv.org/pdf/2611.38151)).
