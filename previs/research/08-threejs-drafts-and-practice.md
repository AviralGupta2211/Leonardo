# Three.js drafts and draft-to-film practice, December 2026

Checked 25 December 2026. Labels: **documented** (official docs or source code), **measured** (published numbers with a method), **claimed** (no method), **inferred** (my reasoning). I rendered no scenes, so every render speed here is somebody else's. "File 02" and similar are the neighbouring notes.

## What to do

1. **Drop the rule "never send the draft".** Meta's own guide for Muse Video 2 explains how to send one, and two outside tests worked.
2. **Decide per shot: draft, mixed, or words only.** Drafts win where geography or camera is hard. Elsewhere words are cheaper, and one project found them livelier.
3. **With a draft on Muse, send 10 s or less and hold each shot about 3 s.** Meta reports drift and skipped cuts beyond that. For longer cut sequences HappyWan has the best evidence.
4. **Give each subject one flat colour near its real one, one name, a visible front, and no limbs by default.** On Seedance 2.5, two projects got stiff people from jointed figures and natural walking from plain ones.
5. **Compute every time, position and shot size in the prompt from the scene.** When words and draft disagree, the words usually win.
6. **Use `WebGLRenderer` and copy three.js 0.188.0 into the project.** `WebGPURenderer` is still labelled experimental, and releases keep removing old names.
7. **Set `camera.filmGauge = 36` before `setFocalLength()`.** The default is 35, so a 35 mm lens frames like a 36 mm one.
8. **Draw each frame as a pure function of time, read raw RGBA, and convert to tagged BT.709.** ffmpeg's default moved our test colours by up to 21 levels out of 255.
9. **Refuse to render when geometry checks fail, and save id and depth passes with every draft.** Checks take milliseconds, and the passes let code compare film with plan.
10. **Judge with yes or no gates, and measure cuts and camera moves with code.** In a published test, 1 to 10 scores rated a take with a missing person above the correct one.

## Should the draft go to the model?

| Model | Evidence | Default |
| --- | --- | --- |
| Muse Video 2 | **Documented:** the draft sets camera, positions and timing; images and words set the look. Listed failures are drift, skipped quick cuts and wrong facing, not copied blocks. **One take each:** a 6 s three.js capture (Murzak) and a two shot blockout (OpenArt) were followed, and blocks became scenery | Send |
| Seedance 2.5 | **Measured:** 7ohnson kept 6 of 6 cuts within 0.07 s in 16 s, but in 28 s lost 3 and gained 4. varg kept 4 of 7 camera moves and got 2 reversed. Backlot saw layout and path followed, but unwanted cuts in about half of its 6 s two person shots | Send, short |
| HappyWan | **Compared:** same prompts with and without a draft (Elrefay). With it, path, positions and 8 shots in 30 s held. Without it, the story held but the framing did not. Scenario had a 35 s film follow its draft shot for shot | Send |
| Kling 4.0 | **Documented:** takes white-model and depth videos (file 02). Benchmarks put it near Seedance 2.5 (file 03); varg cites one report that it ignored the draft. I trust the benchmarks | Send, test |
| Kling 4.5 Preview | Text or first and last frame only | Cannot |

The tutorial's fear has some basis on Seedance: 7ohnson saw two placeholder boxes return as furniture and the flat light copied, and varg got one colour draft back unchanged. I still trust Meta's guide for Muse, because it is the maker's document and outsiders reproduced it. Seedance 2.6 accepts reference video (file 02), but I found no test.

**Cost.** Reference seconds are usually billed, including by Meta's API (file 01) and HappyWan. OpenArt charged 780 instead of 390 credits for 6 s on Muse. Seedance 2.6 costs $18.30 instead of $7.65 for 30 s with a full draft (file 02).

**Meta's rules for a draft.** End each piece on a cut, and never split a continuous shot. Say what each shape becomes ("the red capsule is Maya from @Image1"). Spend words on faces, light, dialogue and sound, not the camera. Avoid the words "Blender", "render", "mannequin" and "placeholder". Input must be 24 fps, 4 to 30 s long and exactly an output size, such as 1280x720.

**Where sources disagree.**

- *Camera words.* Meta says not to describe the move. On Seedance, the one shot in varg's test that named its move kept it, against 3 of 6 that did not. In Backlot all five samples cut where the shot size word changed inside one take; the one sample that held it did not.
- *Naming shapes.* Meta wants it. Scenario says it makes Seedance draw the shape.
- *Other pictures beside the draft.* Backlot tried storyboards, key frames, set pictures and the previous shot's last frame, and removed all four: each is a second composition and the draft lost. Send faces and one style frame. Meta also warns against grey background sheets beside a layout image, which touches our sheets.
- *Grey or colour.* Meta and genfeedai want colour. A.I.Warper and 7ohnson prefer grey, the latter admitting it is reasoning. Grey places with one colour per person is the safest reading (file 03).

**Without a draft** the tutorial's main claim holds up. Lundstrom's "Kaamos" used Muse Video 2 with 7, 9, 10 and 7 shots per 30 s generation, one or two takes each, 232 credits, prompts published. Exact times are looser: OpenArt saw 8 of 9 cuts land within 1 s. Meta suggests about 1.5 s per shot and at most 16 shots for fast cutting, and calls 10 s the best length.

## Engineering

### three.js now

| Release | Date | What touches drafts |
| --- | --- | --- |
| r183 | 20 Feb 2026 | `Clock` deprecated |
| r185 | 1 Jul | Matrices set by hand now need `matrixWorldNeedsUpdate = true` |
| r187 | 30 Oct | `setViewport()` ignores pixel ratio when a render target is bound; environment lighting looks slightly different |
| r188 | 21 Dec | WebGL passes GTAO, SAO, SSAO, TAA and SSR removed; ambient light now adds reflections to standard materials |

**Documented** in the migration guide. Deprecation warnings last ten releases, so code a model learned a year ago can fail. Give the author model `threejs.org/docs/llms.txt`, and use `MeshLambertMaterial` or `MeshBasicMaterial` so the draft's look stays put.

`WebGPURenderer` needs `await renderer.init()`, falls back to WebGL 2, and does not run `ShaderMaterial`, `onBeforeCompile` or `EffectComposer`. The manual recommends `WebGLRenderer` for pure WebGL 2 work. A draft needs nothing from TSL.

Pixels read from the canvas are sRGB. Pixels read from a render target are linear and not tone mapped. Mixing them gives dark frames. Tone mapping and antialiasing are off by default.

### Frame-exact capture

Chromium no longer promises a silent software fallback, so ask for it: `--headless=new --use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader --force-device-scale-factor=1 --force-color-profile=srgb`, with a fresh `--user-data-dir`.

Speeds on software WebGL (**claimed**): 240 frames at 854x480 in about 5 s (varg); 384 frames at 720x1280 in about 25 s, using PNG (genfeedai); tens of seconds per frame for a film-look scene (Heina). Flat materials, few pixels and at most one shadow light keep it fast (inferred).

- `draw(t)` resets every pose and integrates speed in closed form. No `Date.now`, `performance.now`, `Timer` or frame deltas.
- Load everything before frame 0, and store cut times once.
- Seed each object from its own name. With one shared stream, adding a tree moves every later object.
- Give each page a contiguous block of frames, as HyperFrames does. SwiftShader already uses several threads, so time 1, 2 and 4 pages before assuming a gain (inferred).
- Test it: draw ten frames in shuffled order and compare bytes. varg ships such a check.
- Hidden tabs are throttled to seconds per frame, so read back synchronously.

Use `gl.readPixels` rather than PNG or JPEG: no compression step and no loss. WebCodecs works (shrimbly/blockout) but may fall back to another codec, so output depends on the machine. **Tested here** on flat frames with ffmpeg 6.1: the default is BT.601 with no tags, so green (46,184,46) shows as (35,163,42) in a BT.709 player, while greys do not move. The command below is right to one level, and took flat synthetic 1280x720 frames at about 130 per second on 4 cores, so drawing, not encoding, sets the speed:

```
ffmpeg -f rawvideo -pixel_format rgba -video_size WxH -framerate 24 -i - \
 -vf vflip,scale=out_color_matrix=bt709:out_range=tv -c:v libx264 -crf 14 -pix_fmt yuv420p \
 -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart out.mp4
```

### Extra passes

| Pass | How | Trap |
| --- | --- | --- |
| Object id | `MeshBasicMaterial`, no fog, no tone mapping, id split over red and green, saved as PNG | Use a render target without multisampling: the canvas bends values and smooth edges invent ids |
| Depth | `1 - log(max(d,near)/near) / log(far/near)`, 0.6 to 80 m, near is white (blockout-studio) | Save near and far; linear depth wastes levels |
| Normals | `MeshNormalMaterial` | View space, not world space |
| Motion vectors | Project each vertex with the poses at `t` and `t - 1/24` | The built-in `VelocityNode` is WebGPU only and remembers the last frame, so out of order drawing breaks it |

blockout-studio reads each subject's visible share and centre from ids at only 160x90.

### Export to Blender 4.5

- `GLTFExporter` keeps only position, rotation, scale and morph tracks. Sample `pose(t)` at every frame into `VectorKeyframeTrack` and `QuaternionKeyframeTrack`. Lens, colour and visibility tracks are dropped with a warning.
- Blender 4.5 can read an animated lens through `KHR_animation_pointer`, which three.js does not write. Add that channel, or a sidecar JSON.
- The importer uses vertical sensor fit, so our 35 mm camera is shown as 41.5 mm. The picture is right, the number is not.
- Set Blender's frame rate before import, because keys are converted then. Export with `onlyVisible: false` and hide by scaling to zero.
- Instanced meshes import, without motion per instance.

### Figures, props and effects

**People.** One body volume, a head and a dark visor or nose, 1.75 m high. Let it bob once per step and lean about 7° in a run, because Scenario saw a gliding capsule come back sliding. Add a hood, scarf or goggles to hold identity. Use limbs only when the action is the point: genfeedai's figure is leg 0.47 of height, torso 0.30, arm 0.30, with a 1.4 m walking stride and 2.2 m running. Drive the phase from distance travelled, so feet do not slide.

**Vehicles, buildings, animals, crowds.** Paint front, sides and back differently (CyberJungle). Cut real holes for openings, and put evenly spaced ribs 5 to 9 cm wide on blank walls, since a flat wall shows no motion (7ohnson). The rest is inferred: wheels turn by distance over radius; animals are a box spine, four two part legs, neck and head; crowds are instanced figures with offsets hashed from their index.

**Effects.** Water is a plane moved by summed sines of position and time. Smoke and dust are spheres whose size and opacity depend on age. Splashes follow `p + vt - gt²/2`. For collapse, run Rapier once at a fixed step, store the table, and reuse it until the physics inputs change (blockout-studio does this).

**Assets.** Quaternius, Kenney and KayKit are CC0. CMU motion capture is free for commercial use according to blockout-studio. Mixamo is free to use in films, but its raw files may not be passed on or used for training (a community expert's reading, not Adobe's), so keep it out of the toolkit. three.js ships Xbot, Michelle and Soldier without a licence file; leave those out too.

## Practice

### Published tools

| Tool | Licence | Does well | Lacks |
| --- | --- | --- | --- |
| pandazki/pneuma-skills, "Backlot" | MIT | Draft, mixed or free per shot; named checks per take; recorded failures | Checks are an agent reading frames; needs Blender |
| shrimbly/blockout | MIT | Loft and extrude library, model recipes, timeline brief | Checks on the finished film |
| juliuschun/blockout-studio | MIT | Id and depth passes, audits, correct colour tags, synced compare | Automatic comparison |
| vargHQ/skills | MIT | Published measurements, calibrated judging, camera measurement | One joined tool |
| genfeedai threejs-previs | MIT | Shortest path from JSON to clean and review clips | Tested once |
| scenario-labs/skills | MIT | Best audit thresholds and prompt rules | Needs Blender |
| 7ohnson harness | MIT | Cut checks against the scene file, brightness audit | Needs Blender; in Chinese |
| CozyClay | AGPL 3.0 | Studio with an MCP server, hidden figure export | Read it, do not copy code |
| DevMartinese/threejs-previz | MIT | 900 frames audited in 146 ms without a browser | Needs Remotion |
| BlendIt | Apache 2.0 | Shot templates, baked simulations | Simulations need Blender |

Higgsfield's 3D Jutsu builds an editable scene by chat and exports MP4, stills or GLB, says a competitor's review. Its connector also lists scene tools that run Python and return `.blend` and GLB (not called). Of skills named "animatic", varg's `threejs-animatic` is the relevant one. None of these covers Muse Video 2's draft rules yet.

Common order: script, sheets, draft, approval, cheap take, check, one named fix, final take, sound, cut.

### How known filmmakers work

- **Gossip Goblin** (interview, May): about four months for 20 minutes. Every shot starts as a Midjourney image with fixed style codes, with about 90% of the grade in it. Clips are animated one by one, mostly in Kling, without multi-shot. Human voice actors for every line, composers, layered effects. No 3D mentioned.
- **Lundstrom**, "Kaamos": face close-up, headless front and full back on one sheet; the same look and rules text in every prompt.
- **Elrefay**, 80 s advert: Blender drafts, 8 to 14 shots per 25 to 30 s generation. A coffee pot stayed on its mark only with the draft; the billboard shot came out better without it.
- **PJ Ace** claims $4,722 saved on one episode by rendering scenes with no characters and letting Seedance add the actors (headline only).
- **Mendiboure**, "Catacombs": 3,229 image and video generations, 242 hours, one person. Calm dialogue was harder than fights, and models kept crossing the line of action. Lundstrom and Elrefay report one or two takes per scene.
- **Matsumaru**: draft a composition you must hit, storyboard a loose idea, use words for the rest.

### Complaints

Posed figures give stiff people. High detail is copied too literally. Captions get spoken. Motion blur in the draft carries over, which helps fast props. Agents model objects badly. Writing a scene takes about 10 minutes against 90 s of rendering, and one user says remaking drafts used up their Claude credits. Most of this comes from posts quoted by varg, which I did not open.

### What a strong draft looks like

A **clean copy** without text, outlines or hard shadows. A **review copy** with shot number, seconds, lens, names, a colour legend and a small top view. A **board** with first, middle and last frame per shot. A **plan** showing each camera's start and end cone; varg says a third of first cameras need fixing. Check brightness separation in the clean copy, since outlines hide merged greys in the other. Afterwards, film and draft side by side and overlaid.

Thresholds worth copying: subject hidden in over 30% of samples, camera within 0.5 m of a person, rotation above 160° per second, shot under 0.4 s (blockout-studio); feet within 2 cm of the ground, overlap under 2.5 cm (Scenario); subject under 3% of the frame (BlendIt).

## Ideas worth taking

- Six named checks per take (motion, body, camera, order, joins, integrity), and one named fix per retake (Backlot).
- One hard thing per shot: a big camera move or a fine action, not both (Backlot).
- Check the film against the scene file, never against the prompt (7ohnson).
- Hide the figure, keep the move: one lightly pixelated frame in four, moving blur between (CozyClay).
- For a mapping test only, draft colours unlike the real object (genfeedai). In real takes such colours often survive (file 03).
- Seed defects and see whether the judge finds them (varg).

## Gaps nobody fills

- No tool measures each subject's place and size in the film against the draft, though PROWBench does in research (file 02). The pieces exist apart: cut times (7ohnson), camera moves (varg), an agent reading frames (Backlot). Models can also return a slightly wrong length, so stretch to fit before measuring.
- Nobody compiles draft and words-only versions of one scene for several models. Backlot does both for Seedance only.
- No repeated test of grey against colour, and none of any kind on Muse Video 2.
- Animals are nearly absent. Of the draft tools I read, only blockout-studio tags colour.

## What would make ours clearly better

One scene file that yields the clean draft, review copy, id and depth passes, and prompt text per model. Then a report per shot: cut error in frames, subject centre and height error in percent of frame, camera move kept, reversed or stopped, and the one thing to change.

## Not settled

| Question | Cheapest test |
| --- | --- |
| Does Higgsfield bill reference seconds, and what is Muse's price now? | Price estimate only, free |
| Does a draft beat words on Muse Video 2? | One 10 s, three shot scene, both ways, two takes each: about 40 credits at 1 per second, more if drafts are billed |
| Grey or colour, limbs or none? | varg's four ready 5 s variants: about 20 credits |
| How exact are eight cuts in 30 s? | One take and a cut detector: 30 credits |
| Best page count on 4 cores | Time 100 frames at 1280x720 with 1, 2 and 4 pages, free |

## Sources

Official documents and source code

- Meta, video prompting guide, no date: https://dev.meta.ai/docs/skills/muse-video-2-guide.md (draft rules)
- three.js r188 source, 21 Dec 2026: https://github.com/mrdoob/three.js (defaults, exporter, film gauge)
- three.js migration guide: https://github.com/mrdoob/three.js/wiki/Migration-Guide (release changes)
- Chromium, SwiftShader notes: https://github.com/chromium/chromium/blob/main/docs/gpu/swiftshader.md (flags)
- Khronos glTF importer, Blender 4.5 branch: https://github.com/KhronosGroup/glTF-Blender-IO (camera, lens, instancing)
- HyperFrames, determinism: https://github.com/heygen-com/hyperframes (frame rules)
- Adobe, Mixamo questions: https://helpx.adobe.com/ca/creative-cloud/faq/mixamo-faq.html (free in films)

Tests and accounts

- Murzak, 17 Dec: https://ai-game.dev/blog/meta-muse-video-2-previs-to-cutscene (three.js draft to Muse Video 2)
- OpenArt, 18 Dec: https://openart.ai/blog/muse-video-2-prompt-guide/ (blockout, cut times, cost)
- Lundstrom, 17 Dec: https://higgsfield.ai/@thomas_lundstrom/blogs/muse-video-2-first-look-my-short-film-kaamos-every-prompt (no draft)
- Elrefay, 23 Dec: https://higgsfield.ai/@khaledelrefay/blogs/delivery-ad-blender-vs-prompt (with and without a draft)
- PJ Ace on Gossip Goblin, 13 May: https://pjace.beehiiv.com/p/gossip-goblin-s-crazy-workflow-for-building-original-worlds-200m-views (time, images first, voices)
- PJ Ace, headline only: https://x.com/PJaccetturo/status/2131033699370360918 (empty scenes)
- Creative Bloq on Mendiboure, 9 June: https://www.creativebloq.com/ai/how-a-filmmaker-turned-a-10-year-old-unmakeable-movie-idea-into-reality-with-ai (take count)
- CyberJungle method, 7 Dec: https://www.stork.ai/blog/claude-builds-ai-video-previz-without-blender (heading colours)
- Imaginode, 15 Sep, a competitor: https://imaginode.ai/en/blog/higgsfield-3d-jutsu-alternative (3D Jutsu)
- Adobe community, 18 Nov: https://community.adobe.com/questions-696/commercial-use-of-mixamo-characters-in-ai-generated-videos-grok-imagine-1656292 (raw files, training)

Repositories read (last commit)

- https://github.com/pandazki/pneuma-skills (18 Dec; `docs/proposals/2026-09-20-previz-experiments.md`)
- https://github.com/vargHQ/skills (20 Dec; `code-to-video-previz`, `threejs-animatic`; judge tests, quoted creators)
- https://github.com/scenario-labs/skills (20 Dec; blockout and HappyWan notes)
- https://github.com/7ohnson/VLM-Generation-Harness (11 Aug; cut table, failures)
- https://github.com/shrimbly/blockout (15 Dec; model recipes)
- https://github.com/juliuschun/blockout-studio (25 Dec; passes, audits, colour tags, collapse)
- https://github.com/genfeedai/skills (24 Dec; colour code, speed)
- https://github.com/NomaDamas/CozyClay (23 Dec; hidden figure export)
- https://github.com/DevMartinese/threejs-previz (1 Sep; audits without a browser)
- https://github.com/theastraway/blendit (11 Dec; simulations, size check)
- https://github.com/michaelheina/threejs-cinematic-skill-for-agents (10 Dec; speed, throttled tabs)
