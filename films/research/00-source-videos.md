# Source videos: the December 2026 "C++ film" workflow

Six videos were given as the starting point for this work. These are working notes in our own words,
taken from the full transcripts and descriptions on 2026-12-25. Numbers are the creators' own claims
unless marked otherwise. Nothing here has been reproduced by us yet.

| # | Video | Channel | Published | Length |
|---|---|---|---|---|
| 1 | [GPT-6.3 Astra + C++ = Film-Quality Interstellar Black Hole Recreation](https://www.youtube.com/watch?v=UPf-pxXVcIQ) | Aidan Stanik | 2026-12-20 | 9:47 |
| 2 | [GPT-6.3 Astra FINALLY Solved Video Editing...](https://www.youtube.com/watch?v=uKhoC9S5zMs) | Riley Brown | 2026-12-17 | 32:39 |
| 3 | [GPT-6.3 Astra Directs Seedance 2.6 With C++ (Code Is the New Camera)](https://www.youtube.com/watch?v=9Lj5gbksHIw) | Superbash (BoxminingAI) | 2026-12-20 | 19:57 |
| 4 | [GPT 6.3 Astra + C++ = Disgustingly Good AI Videos](https://www.youtube.com/watch?v=ezoixH2YtUQ) | Chase AI | 2026-12-13 | 14:07 |
| 5 | [GPT-6.3 Astra Just Killed Blender? (FREE SKILL)](https://www.youtube.com/watch?v=RjhQz5gQsMU) | Amine AI | 2026-12-19 | 7:46 |
| 6 | [I Tested GPT-6.3 Astra + C++ (It's Not What You Think)](https://www.youtube.com/watch?v=Zvqm764sk3Y) | Erik Kos | 2026-12-19 | 15:49 |

## The two workflows

**A. Code as the storyboard ("grey box" or "motion guide").** A coding agent writes a small C++ 3D
renderer and a `film.cpp` that plays the whole shot list as flat-coloured blocks: every camera move,
cut and beat, at 24 fps, exported as a silent MP4. That clip is then handed to a reference-to-video
model (Seedance 2.6 or HappyWan through the Higgsfield MCP, or fal.ai) together with character and
location reference images and a structured prompt. The video model copies camera, cuts and timing
from the guide and paints the real look on top. Videos 3, 4 and 6 are this workflow. Video 1 uses it
for the human close-ups only.

**B. Code as the film.** No video model at all. The agent writes the renderer (ray tracing on the
Mac's graphics chip through Metal), the simulation (water that finds its own way through a valley,
houses that come apart block by block and float), and the sound (every sound synthesised in code).
Video 5 ("THE DAM") is this workflow. Video 1 does this for the black hole, Earth and spacecraft
exteriors.

Video 2 is the edit suite around both: an agent that cuts, captions, scores and reviews finished
footage.

## What each video adds

### 1. Aidan Stanik: black hole and spacecraft in C++ and Metal
- Four problems named: a consistent, realistic black hole; believable 3D models (the ship); light
  that is neither flat nor strange; realistic humans.
- The first black hole looked "AI generated". The fixes were prompt-level and physical: more
  realistic lighting, a mist around the horizon, gravitational lensing, a visible glowing disk.
- A "CTLT" brief for every asset: **C**amera (which angles: wing-mounted wide, follow, far, close),
  **L**ighting (reflections on glass), **T**exture (the metal looked flat until imperfections were
  asked for), **T**one (dramatic). Small details were requested by name: engine bursts, camera
  shake.
- Humans made in C++ did not look real, so close-ups and dialogue went to Seedance 2.6. The C++
  low-poly version of each cockpit shot was the previsualisation: previs clip + prompt + character
  sheet per generation.
- Music and effects came from free online libraries.
- Self-assessment: perspective is off in places, the story is thin, and this "has not replaced any
  CGI or VFX artists".

### 2. Riley Brown: an agent as the editor
- Keep the stack simple. One coding agent and a folder of footage is enough to start.
- **Past videos are templates.** "Make it like that one, but change X." One good example is worth
  more than a long prompt.
- **Make the agent watch its own edit.** Render a version, watch it back, judge use of space and
  whether anything is off the edge of the frame, then make the next version and say what changed.
  He also asks for one picture that shows the before and after frames with labels. He mentions
  scoring a cut and only stopping above 85 to 90 percent.
- Record in sections so a bad take is re-done, not cut around.
- **Give the agent media**: a human-made music and effects library (Epidemic Sound MCP), a way to
  fetch reference footage, and generative image, video and audio models.
- **Reference videos teach a style.** The agent analyses frames from two creators and blends them.
- For real 3D he still uses Blender with Cycles on rented GPUs (RunPod), because a laptop would take
  about 20 hours.
- Several models at once: one for visual understanding, one for overlays, one for cuts.

### 3. Superbash: "Code Is the New Camera"
The most complete write-up of workflow A, with a credit receipt.
- **Step 1, shot list.** A table at 24 fps: shot number, start and end frame, camera position,
  lens, camera move, action. Eleven shots, 600 frames. One follow-up line, "give every shot a strong
  camera move", produced a 24 mm plunging dive, a 120 degree orbit, a 90 degree aerial spiral, an
  FPV chase and a 180 degree whip pan. Fix story and pacing here because it is free.
- **Step 2, grey box.** A tiny C++ 3D renderer in `films/salt-run/film.cpp`. Every object in its own
  solid flat colour. Scale and screen direction locked across cuts. A `--shot` flag renders one shot
  alone. Preview the hardest shot first. Check every cut. Export a silent 1080p 24 fps MP4. The
  build and self-check took about 11 minutes.
- **Why code wins:** the first render of shot 1 started 69 m up and 114 m behind, so the riders were
  specks. The fix was one line (height 18, distance 21, look-ahead 6). Shot 1 re-rendered alone in
  about 95 seconds and shots 2 to 11 stayed byte-for-byte identical.
- **Step 3, reference images.** Character sheets, one clean establishing image, close-ups of props.
  Original designs, no text.
- **Step 4, shoot.** The prompt has sections: map each flat colour to a reference sheet, say when a
  character first appears, give second-accurate timestamps, describe the sound, and tell the model
  to follow the guide for camera and cuts without copying the stiff block motion. Draft on the cheap
  "Flash" model first.
- **Measured result (their claim):** with the guide every cut in the final landed within one frame
  of the C++ timeline. The same idea as text only drifted by up to 13 frames.
- **Step 5, fix weak shots.** Because shots are modular, one shot is re-rendered and re-generated
  and spliced back with FFmpeg. "You pay for seconds, not a whole new film."
- **Hard lessons from the second film:**
  - Feeding animated C++ mannequins as the video reference made the model copy the stiff walk
    frame for frame. A text line cannot override a video reference. Use C++ references for cameras,
    vehicles and blocking, not for human limbs.
  - Grey-box surfaces leaked into drafts (deck markings, orange blocks). A strict materials rule in
    the prompt fixed it.
  - Acting improved with explicit acting notes (motive, goal, tactic, subtext), open faces and
    close-ups held long enough to read.
- Credits: 706 for the 29 second 1080p film, about 2,400 for the 105 second film with remakes.
  Seedance 2.6 was 16 credits per second at 1080p, 7 at 720p, 3 or 1.5 on Flash.

### 4. Chase AI: C++ against Three.js and Blender
- The pitch: a purpose-built "Three.js for C++" that does only what a motion guide needs.
- His timing for the same 12-shot brief and one round of edits: C++ 10m16s, Three.js 14m27s,
  Blender 16m30s. **The C++ renderer was already built when the clock started.**
- Starter kit: <https://github.com/cth9191/cpp-motion-guide> (MIT). Films live in
  `films/<name>/film.cpp`. It renders through Metal on a Mac with a CPU fallback, and Direct3D 11 on
  Windows. Flags include `--shot`, `--info`, `--new` and a wireframe pass.
- Workflow advice: iterate at the cheapest level. Text table first, grey box second, 480p draft
  third. Tell the video model that the guide is a rough draft: copy framing, cuts, scale and timing,
  do not skin the janky movement. Sound is not in the guide, so describe it in the prompt.
- Fix one scene and stitch it back with FFmpeg. Add grain and a grade at the end.

### 5. Amine AI: the whole film is C++ ("THE DAM")
- One sentence on default settings produced a toy: 136 lines, 45 seconds of 1080p with sound in
  about two and a half minutes. Water was blue pillars. No lighting, no shadows, nobody in the
  village.
- **Three changes made it a film:**
  1. **Show it what you want.** Four reference pictures, a rigged 3D child and dog, and an
     eight-shot list in place of one sentence. One rule: every pixel and every sound comes from C++.
  2. **Give it time.** A long-running mode with a usage cap, working for hours.
  3. **Make it watch its own film.** After every version it watches the whole film next to the
     reference pictures, scores light, water, destruction, characters, camera and sound out of ten,
     fixes the worst thing first, and repeats.
- What it built: a ray tracer on the GPU so water reflects the sky and shadows are soft, a water
  simulation, block-by-block destruction with floating debris, and synthesised sound (roar, breaking
  wood, a bell).
- **One settings file** holds every camera, the time of day and the amount of water. Changing
  sunset to night re-rendered the same film for no credits. His line: a video model gives you a
  photo of a cake, code gives you the recipe.
- The limit: people moving. The child is visibly stiff.

### 6. Erik Kos: the independent re-test
- Same 12-shot film on C++, Three.js and Blender, with two different coding models, **and the
  renderer build was timed.**
- Building a C++ renderer from nothing: 27 minutes for the fast model, far longer for the other.
- Full guide plus notes: about 40 minutes in C++, 34 in Three.js, 38 in Blender. **C++ was not the
  fastest**, and it was slowest once the renderer build is counted. It was also the slowest to
  render on an idle Mac. The speed in the viral claim came from the model, not from the language.
- A blind judge scored almost every guide 5 out of 10. Quality was a tie. No guide was usable
  without a fix round. Every run made the same two mistakes: a creature hidden in one shot and
  sharply visible two shots later, and one hard staging that nobody got.
- What the best agent did well, and what we should copy: it found a physical impossibility in the
  brief (a train could not cover the distance between two shots at its stated speed) and used a hard
  cut to skip it. It **measured the frame** (the giant was 715 of 1080 pixels, 66.2%, against a
  two-thirds request). It checked all 624 frames and all 11 cuts before saying it was done.
- **Five mistakes that waste money:**
  1. Labels or shot numbers burned into the guide. The video model draws text.
  2. Prompt and guide disagree. Write the prompt from the guide, not from memory.
  3. Going straight to high resolution. Draft at 480p first.
  4. Fading with transparency. The model makes a real ghost. Move things out of frame instead.
  5. No judge. A second model comparing prompt and guide frame by frame found 12 problems for free.
- Prompt structure that worked: goal in two sentences, references and colour key, every shot with
  its seconds, look, sound, and a "never" list. Fixed colours per character through the whole guide.
  The key sentence: the flat shapes are only position markers, replace them with the real things and
  do not copy the plain shapes or stiff motion.
- Division of labour he recommends: one model builds, a different one judges.
- The finished 26 second film cost $3.90 of video generation.

## What this means for our kit

1. **One film is one program.** `films/<name>/film.cpp`, with a shot table that mirrors the written
   shot list, a `--shot` flag, and byte-identical output for shots that did not change.
2. **Two outputs from the same scene code.** A clean flat-colour guide with a fixed colour key and
   no text, and a finished render with light, simulation and sound.
3. **Everything that matters lives in a few named numbers**, so "sunset to night" or "camera 18 m
   up" is a one-line edit.
4. **The program measures its own frames.** Subject size in frame, cut positions, exposure, what is
   visible. The agent that measured its frame did best in the independent test.
5. **A review loop is part of the method**: watch every version, score fixed categories, fix the
   worst first, and use a separate blind judge before paying for anything or calling it done.
6. **People are the weak point of pure code.** Plan for a hybrid: code for camera, vehicles,
   physics, light and timing, a video model for faces and bodies, and never a mannequin walk as the
   motion reference for a human.
7. **Speed claims need the renderer build on the clock.** Our kit is the pre-built renderer, so the
   honest comparison for us is brief to checked guide with the kit already present, reported next to
   the kit's own build cost.
