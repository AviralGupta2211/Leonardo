# 13. Cinematography, lighting, editing and titles as numbers

Taste for an agent that directs by writing C++: defaults, ranges and checks. Researched 25 December 2026.

Conventions: 24 fps, so frames = seconds × 24. Lenses assume the kit default `sensor_mm = 36` at 16:9 (a 36×20.25 mm gate); on Super 35 divide focal lengths by 1.45. Stops = log2(ratio). Screen positions are fractions of the frame, x from the left, y from the top. **†** marks our own default with no primary source: tune it by looking.

## 1. What to do

### 1.1 Shot sizes, lenses, height, coverage

|Size|Visible height V (m)|Shows (1.75 m adult)|Job|Lens (mm)|
|---|---|---|---|---|
|ELS, extreme long|≥9|figure ≤20% of frame height|place, scale, loneliness|18–35|
|LS, wide|2.5–6|whole figure, 30–70%|geography, action|24–35|
|FS, full|2.1|head to toe|body language, movement|24–50|
|MLS, cowboy|1.3|mid-thigh up|figure with hands and props|35–50|
|MS, medium|0.9|waist up|dialogue, gesture; the workhorse|35–50|
|MCU|0.55|chest up|conversation, emphasis|50–85|
|CU|0.38|shoulders up|emotion, decision|85 (50–135)|
|BCU|0.23|brow to chin|peak intensity, once or twice a film|85–135|
|ECU, insert|0.06–0.12|eye, hand, object|the detail the story needs|85–135|

Camera distance: `d = f·V/(sensor_mm/aspect)`, f in mm, V and d in metres; here `d = f·V/20.25`. CU on 85 mm is 1.60 m. The kit has it: `lk::distance_for_height(V, f, 1.0f, aspect)`. For other subjects use the same fractions of their height.

|Lens|HFOV|Max untracked pan|Space|Faces|
|---|---|---|---|---|
|18|90.0°|12.9°/s|deep, stretched; near things loom|distorted inside 1 m and at frame edges|
|24|73.7°|10.5°/s|wide but honest|slight distortion from MCU in|
|35|54.4°|7.8°/s|natural, like paying attention|fine from MS; wide for CU|
|50|39.6°|5.7°/s|neutral, calm|neutral from MCU|
|85|23.9°|3.4°/s|compressed; background grows and softens|flattering|
|135|15.2°|2.2°/s|flat stacked planes; approach looks slow|very flat; feels watched|

- Perspective comes from distance, not the lens. Keep the camera ≥1.2 m from a face. Under 0.6 m the nose grows and viewers trust the face less.
- Choose size, then the lens for the feeling, then solve distance. Never accept an engine field of view: 60° vertical is a 17.5 mm lens here.
- By feeling†: 18–24 immersion, unease, comedy; 35–50 honesty, calm; 85–135 intimacy, isolation, being watched.
- At fixed subject size the background scales with f. To make a mountain or planet loom, back off and go long.
- Aperture†: ELS to FS f/5.6–8, MS f/4, CU f/2.8 on the near eye (85 mm at 1.6 m holds 6 cm sharp). Shallow focus on a wide shot makes a miniature.

|Height and angle|Numbers|Reads as|
|---|---|---|
|Eye level|lens at the subject's eyes: 1.6 m standing, 1.2 m seated, 1.1 m child|neutral, equal|
|Slightly low†|1.1–1.4 m, tilt up 5–10°|quiet strength; protagonist default|
|Low|0.3–1 m, tilt up 15–45°|power, threat, size|
|High|tilt down 15–45°; 80–90° for a top shot|small, observed; map, fate|
|Dutch|roll 8–20°|instability. Never 1–4°: it reads as an error|

**Coverage** of a two-person scene: (1) master, LS or FS on 24–35 mm, the whole action, which fixes the line; (2) two-shot, MS on 35–50 mm; (3) paired over-the-shoulders, MCU on 50–85 mm, camera 20–35° off the eye-line†, near shoulder over 20–30% of the width†, mirrored with the same lens, height and distance; (4) matched clean singles, CU on 85 mm; (5) inserts and a reaction. Without dialogue: wide (where), medium (who), detail (what), reaction, wide (result). At least three sizes a scene; tighten as tension rises; show geography again every 5–8 shots†.

### 1.2 Composition

|Rule|Default|Range or check|
|---|---|---|
|Eyes|near eye on the upper third, y = 0.33|0.28–0.40 from MS to CU|
|Headroom† (gap above head ÷ frame height)|FS, MS 0.07; MCU 0.06; CU 0.04; BCU crops the crown|never crop the chin; never >0.12 from MS in|
|Lead room†|subject at x = 0.38 looking right (mirror for left)|0.30–0.42; movers get 55–65% of the frame ahead; under half means trapped|
|Horizon|y = 0.33 or 0.67, roll under 0.3°|0.5 only in a symmetric frame|
|Thirds or centre|a third line when the shot holds ≥2.5 s|centre (within 0.08) for symmetry, confrontation and shots under 2 s|
|Balance†|a smaller, brighter counterweight opposite the subject|luminance centroid at x 0.4–0.6|
|Leading lines|converge on the subject|vanishing point on it or on a third|
|Depth†|foreground, subject, background in every wide and medium|foreground ≤0.3× subject distance, 10–25% of frame, 1–2 stops darker, soft; background ≥3×; layers overlap|
|Negative space†|subject ≤10–15% of the frame, the rest plain|isolation, scale|
|Symmetry|axis at x = 0.50 ± 0.01, roll 0|order, ritual, power; near-symmetry looks like a mistake|
|Frame in a frame†|opening 30–60% of the frame, surround ≥2 stops darker|focus, confinement|

Never cut a figure at a joint. The largest thing in frame is what matters most now.

|Ratio|Pixels|Suits|
|---|---|---|
|16:9|1920×1080|online default|
|1.85|1920×1038 (cinema 1998×1080)|faces, tall subjects, comedy, drama|
|2.39|1920×804 (cinema 2048×858)|landscape, space, lateral action, two-shots, emptiness; 26% fewer pixels to render. Weak for tall subjects|
|9:16|1080×1920|one subject, faces, height, falls and climbs. Weak for geography|

One ratio per film. To survive a 9:16 crop, keep the subject in the central 0.32 of a 16:9 width.

### 1.3 Camera movement

|Move|Typical speed†|Says|
|---|---|---|
|Pan, tilt|reveal 2–6°/s; follow 10–40°/s; whip ≥150°/s (90° in 6–12 frames)|look, reveal, join A to B|
|Push-in, pull-out (dolly)|rate v/d per second: creep 0.02–0.05, push 0.05–0.12, rush ≥0.25 (roughly 0.05, 0.2, 1 m/s at 2–4 m)|in: importance, realisation. Out: context, loss, ending|
|Truck, track|walk 1.3–1.5 m/s; run 3–6; slow slide 0.05–0.3|accompany; parallax|
|Crane|0.1–0.5 m/s, up to 1; ramps 1–2 s|reveal scale; open or close a film|
|Arc|5–15°/s drama, 20–45°/s energy; 30–120° a shot|examine, heroic turn|
|Handheld|0.1–0.3° RMS breathing, 0.5–1.5° run-and-gun, at 0.5–3 Hz, scaled with HFOV|presence, urgency|
|Gimbal|walking speed; drift ≤0.3°; pan lags the subject 0.2–0.4 s|glide, dream|

1. **Hold by default.** Move only to follow a subject, reveal something, mark an emotional beat or join two things; write the reason in the shot list. Budget†: at most half the shots move, one big move in four, never the same move three shots running.
2. **Motivated.** The subject moves first; the camera starts 4–8 frames later and settles 6–12 frames after it stops†.
3. **Start and end on a composition.** First and last frames each pass 1.2.
4. **Ease.** Ramp 15–25% of the move at each end†, at least 8 frames, usually 12–24, with `ease::smoother`. A move that starts and stops inside the shot holds 12–24 still frames at head and tail. A move running through both cuts gets no ease: cut in at speed.
5. **Check peak speed.** `ease::smooth` peaks at 1.5× the average and `ease::smoother` at 1.875×.
6. **Push in exponentially**: `d(t) = d0·(d1/d0)^s(t)`. A linear dolly accelerates on screen as it closes. Stay within one size step (×1.5)†.
7. **Limits at 24 fps, 180° shutter (1/48 s):**
   - Seven-second rule: anything the eye is not tracking takes ≥7 s to cross the frame. Pan limit `HFOV/7` (lens table), tilt `VFOV/7`. For trucks and arcs apply it to the nearest contrasty object at distance d: `v ≤ d·sensor_mm/(7·f)`. At 1080p: 11.4 px a frame, 0.6% of the width.
   - Three safe regimes: slow (inside the limit); tracked (the subject stays inside the limit on screen and the eye rides it while the background blurs); whip (a frame width in under 0.5 s). Between slow and whip is judder: avoid it, or open that shot's shutter to 270°.
   - Judder grows with contrast, sharp vertical edges, brightness and screen size. With no blur everything strobes: keep 180°.

### 1.4 Lighting

**Ratio** here means (key + fill) : fill, the illuminance on the two sides of the face. Fill reaches both sides, so `fill = key/(ratio − 1)`. Many guides quote key : fill instead; say which.

|Mood|Ratio|Stops|Background vs lit side†|Rim vs key†|
|---|---|---|---|---|
|High key: comedy, product, beauty|2:1|1|0 to +1|0 to +0.5|
|Natural day|3:1–4:1|1.6–2|−1|+0.5 to +1|
|Dramatic|8:1|3|−1.5 to −2|+1|
|Low key: noir, thriller, night|16:1–32:1|4–5|−2 to −3, small pools at key level|+1 to +2|

**Three-point default** (azimuth round the subject from the camera axis; elevation above level). Key: 30–45° to the side, 30–45° up, on the side the face turns toward, so the shadow side faces camera. Fill: on the camera axis or up to 30° the other way, eye height, very soft. Rim: 135–170° round, opposite the key, 30–60° up. A small source near the lens gives each eye one highlight at 10 or 2 o'clock.

|Face pattern|Key azimuth from the nose|Elevation|Mark|Use|
|---|---|---|---|---|
|Butterfly (Paramount)|0°|45–60°|small shadow under the nose|glamour|
|Loop|30–45°|30–40°|nose shadow angles down, clear of the cheek shadow|safest flattering default|
|Rembrandt|45–60°|40–50°|lit triangle on the shadow cheek, no wider than the eye or longer than the nose|drama, 4:1–8:1|
|Split|90°|0–20°|half the face dark|duality, menace|
|Short, broad|face turned 30–45°| |short lights the far side (slim, deep); broad the near side (wide)|short by default|
|Top, under|any|above 75°, below −20°|dark eye sockets; inverted shadows|power; horror|

**Soft and hard.** Softness is the source's angular size from the subject, `θ = 2·atan(D/2d)`. Hard: θ <2° (sun 0.53°, kit `radius = 0.00465`). Soft: θ ≥25°, a source half as wide as its distance. Overcast sky: 180°. Default soft key: a 1.2 m quad at 1.2–1.5 m. Twice the distance is −2 stops: near sources give dark backgrounds, far ones evenness. Kit units: Point and Spot give `E = intensity/d²`; a Disk of radius r facing the subject gives `E = π·L·r²/(r²+d²)`; a white card shows `E/π`.

**Colour temperature** (K): candle 1,900; household tungsten 2,700–2,900; film tungsten 3,200; golden-hour sun 3,000–4,000; noon sun 5,200–5,600; overcast 6,500–7,500; open shade 8,000–12,000. Moonlight is physically near 4,100 K; blue moonlight is convention. For warm against cool keep two sources ≥100 mired apart (mired = 10⁶/K; 3,200 against 5,600 K is 134) and set the white point between them. Default: warm on the subject, cool in shadow and distance.

- **Motivated light.** Every key has a believable source: sun, window, lamp, screen, fire, engine. Fix its world direction for the scene; cheat ≤20–30° between set-ups†, never to the other side.
- **Practicals.** A lamp in frame reads 1–2.5 stops over key†; a larger unseen source from the same direction does the work.
- **Rim** at +1 to +2 stops against a darker background. **Silhouette**: background ≥3–4 stops over the subject, in profile, limbs clear of the body.
- **Depth.** Alternate dark and light planes front to back; keep the subject ≥1 stop from what is behind it; never light a wall evenly; let haze take 30–60% of far contrast†; warm near, cool far.

|Situation|Recipe|
|---|---|
|Day exterior|Sun key at 10–35° elevation; above 60° eye sockets go dark. Sky and ground bounce fill: a clear day gives about 6:1, so add bounce for 4:1 on faces. Best: sun three-quarters behind as rim, expose for the shaded face, sky 2–3 stops over it†. Overcast is a soft top light near 1.5:1: add a dark surface on one side for shape.|
|Night exterior†|Night is contrast, not darkness. Warm practical pools as key, faces 1–1.5 stops under day level; cool "moon" backlight 1.5–2.5 stops under key; cool ambient 3–4 stops under, never zero; one highlight ≥85% of display in every frame; frame mean 8–15% (day 35–50%).|
|Interior day|The window is the key: large, soft, 5,600–6,500 K, from the side or three-quarters back, never from camera. Bounce fill 2–3 stops under. A window in shot sits 2–3 stops over the face†.|
|Interior night|Warm practicals (2,700–3,000 K) motivate each key; darkness between pools; cool window spill as rim; 8:1.|
|Space|One hard white sun, no sky: unfilled shadows are black. Fill only from a nearby planet (Earth reflects about 30%, the Moon 12%), the craft or practicals: ≥5 stops under key in deep space, 3–4 beside a lit planet†. Sun three-quarters behind, so every form has a bright edge and a terminator. Exposed for a sunlit hull, real stars are about 20 stops down and vanish: omit them or cheat to ≤3% of display†. No haze: depth comes from overlap, size, parallax and cast shadows.|

**Exposure anchors** (scene-linear, before the look): mid grey 0.18; light skin, key side, 0.30–0.40; dark skin 0.08–0.18; white card 0.9–1.0. Expose for the face, then set the ratio. Checks†: under 1% of pixels clipped apart from sources and speculars; `luma_p99 ≥ 0.85` and `luma_p01 ≤ 0.05` in every shot.

### 1.5 Colour

1. **Value first.** The shot reads in greyscale, subject and background ≥1 stop apart.
2. **Three colours a sequence**†: dominant about 60% of the area, secondary 30%, accent 10%. The accent belongs to the subject.
3. **Harmony**, as hue angles in a perceptual space such as OKLCH: complementary 180° (one dominates, the other ≤25% of the area); analogous within 30–60° (calm, needs value contrast); triadic 120° (one dominant, two muted).
4. **Saturation budget**†: frame mean 0.15–0.35 for naturalism, up to 0.5 stylised; ≤5% of pixels above 0.8; background chroma ≤60% of the subject's; nothing large both bright and saturated.
5. **What pulls the eye**, strongest first: motion; faces and eyes; the brightest or most contrasted spot; sharpness against blur; a saturated warm colour among cool or grey; the odd one out; converging lines; text. The subject wins at least two; nothing else wins more.
6. **Colour script.** Before building, one row per beat: dominant, secondary, accent, value key, saturation, warm or cool. One colour per idea or character, kept. Change palette at story turns, the largest jump (hue ≥90°, a warm–cool flip, or saturation ±30%†) at the main turn. Hold one colour back for the climax. After rendering, shrink one frame per shot to 16×9 pixels and lay them in a row: the script the film really has.
7. **Teal and orange.** Skin of every tone sits in a narrow orange hue band whose complement is blue-cyan, so cool shadows and backgrounds make faces the warmest, most contrasted thing in frame. It also copies nature (warm sun or lamp, cool sky or night) and adds depth. Numbers†: shadows toward hue 200–220° at saturation 0.10–0.25, highlights toward 30–40° at 0.10–0.20, skin hue within ±5°, something neutral in frame.

### 1.6 Continuity and editing

- **180° rule.** Two subjects define a line; every camera in the scene stays on one side (`line_side` below keeps its sign). Cross only by moving the camera across in-shot, by cutting through a shot on the line, or when the subjects redraw it.
- **Screen direction.** A traveller's screen-x velocity keeps its sign across cuts: exit right, enter left. Opponents face opposite ways. A head-on or tail-away shot permits a change.
- **30° rule.** Consecutive shots of one subject differ by ≥30° of camera angle and preferably ≥1.5× in size†. Under 30° and within 0.67–1.5× is a jump cut. A punch-in on one axis needs 1.5×, better 2׆.
- **Match on action.** Cut inside the movement, a third to a half through†. Our animation is a function of story time, so both cameras see the same instant: cut with no gap.
- **Eye-line match.** A look off-screen is answered by the opposite direction at the same angle; a look up by a look down.
- **Eye-trace**†. For shots under 2 s put the new point of interest within 0.15 of the frame width of the old, or the viewer spends 5–12 frames finding it.
- **Brightness.** No unplanned cut across more than 3 stops of mean luminance†. Never more than 3 flashes in any second.

**When to cut.** Murch's six criteria and weights: emotion 51%, story 23%, rhythm 10%, eye-trace 7%, the two-dimensional plane of the screen 5%, three-dimensional space 4%. Score candidate cut points 0–1 on each and take the weighted sum; in conflict, give up from the bottom.

|Average shot length|Seconds| |Our shorts†|Frames|Shots|ASL (s)|
|---|---|---|---|---|---|---|
|Hollywood 1930–1960|8–11| |15 s|360|4–7|2–3.5|
|1970s|5–8| |30 s|720|8–12|2.5–3.75|
|1980s|5–7| |60 s|1,440|15–24|2.5–4|
|around 2000|3–6, fastest near 2| |90 s|2,160|22–35|2.6–4|
|today†: action scenes; drama|2–3; 5–8| | | | | |
|trailers, music video, ads†|1.5–3| | | | | |

**Rhythm**†. Never equal lengths: standard deviation 50–80% of the mean, longest shot 2.5–3× the average, shortest ≥12 frames; flash cuts of 4–8 frames only for an image already seen. More information needs more time: a new wide ≥2.5 s, a close-up 1.5–3 s, an insert 1–2 s. Shorten each shot 15–25% into the climax, then hold the release 2–3× the average. At most half the cuts on musical beats, the rest on action. Action starts within 4–8 frames of each cut.

**J and L cuts**†. J: the next shot's sound starts 8–24 frames (default 12) before its picture, pulling the viewer forward; use at scene changes. L: outgoing sound runs 12–48 frames under the new picture, for reactions. Use one on a third of scene changes; keep hard cuts for shocks.

|Transition|Frames|Use|
|---|---|---|
|Cut|0|the default, nearly every join|
|Match cut|0|links ideas by shape, motion or colour; shapes within 5% of the frame†|
|Smash cut|0|shock: quiet to loud, dark to bright|
|Dissolve|12–48, default 24|time passing, memory, montage|
|Fade|in 12–36, out 24–48|begin, end, chapter break|
|Whip pan|6–10 each side, same direction|energy; same time, another place|

### 1.7 Story in very short films

**One idea**: one sentence, one change, one place or journey, at most two characters, one surprise. If the summary needs "and then" twice, cut.

|Length|Beats, in seconds†|
|---|---|
|15 s|hook image 0–3; turn 3–11; payoff 11–13; title 13–15. Start in the middle.|
|30 s|hook 0–3; set-up 3–10; escalation, turn near 20; payoff image 22–27; title 27–30|
|60 s|set-up 0–15, hook by 3; rising trouble 15–45, reversal near 30; climax 45–52; final image 52–57; title 57–60.|
|90 s|set-up 0–20; three rising attempts 20–70, the third flips; climax 70–82; final image and title 82–90|

- **First shot**: place and scale within 3 s. A wide with a horizon and something of known size (person 1.75 m, door 2 m, car 4.5 m) at ≥3% of frame height†. Or open on an arresting detail and reveal the wide in shot two. Frame 0 is already a picture: no logo, no slow fade.
- **End on an image**: one simple composition answering the first shot (same framing, changed world), held 48–96 frames, still or pulling out slowly, sound resolving. Nothing new after it.

### 1.8 Titles and type on screen

**Safe areas** at 1920×1080: action safe 93% (margins 67×38 px), title safe 90% (96×54 px). Default: all type inside 90%, main titles and captions inside 80% (192×108 px). On letterboxed films measure from the active picture. Vertical 1080×1920: apps cover the edges and change yearly; keep type inside x 60–960, y 250–1,440† and check the platform's current template.

**Sizes at 1080p**† (font size, px): absolute minimum 24; captions and lower thirds 36–48; subtitles 46–54, ≤42 characters a line, ≤2 lines; card text 48–64; main title 96–220. Strokes ≥2 px, so no thin weights under 60 px. For phones the minimum is 40.

**Reading time.** Subtitles: ≤20 characters a second (17 for children), 20 frames to 7 s per event. Captions and cards†: `frames = 24·(1 + 0.35·words)`, minimum 36. Titles†: long enough to read aloud twice, `24·0.8·words`, minimum 48; a main title 72–120. At most 7 words and 3 lines a card†.

**Typeface and tracking.** Two families, three sizes at most. A grotesque or geometric sans for modern and technical, a serif in spaced capitals for classical and epic, monospace only for readouts. Capitals are always spaced: +5 to +12% of the size in text, +15 to +30% for a short cinematic title†. Never space lowercase widely. When centring tracked type, drop the space after the last letter.

**Placement**†. Main title centred at y = 0.46–0.48, or in the picture's empty area; never over a face or across a hard edge. Lower third: left edge x = 0.10, baseline y = 0.80–0.88.

**Contrast.** `(L_hi+0.05)/(L_lo+0.05)` on linear luminance `0.2126R+0.7152G+0.0722B`: at least 4.5:1, target 7:1†, against the worst 5% of pixels behind the text on every frame of the hold. If it fails, darken the picture under the text 1–1.5 stops with a soft gradient, add a soft shadow (blur 8–16 px, 50–70% black), or use black. White type at 0.90–0.95. No small saturated red or blue type: 4:2:0 video smears it.

**Animation**†. In over 8–16 frames (default 12) easing out; out over 6–12 (default 8) easing in. Stagger lines 2–4 frames, the whole reveal within 24. Reading time starts when the text is fully in. No text in the first or last 8 frames of a shot unless it cuts with the shot; none during fast camera moves. Static text sits on whole pixels; crawls move whole pixels per frame (3 px is 72 px/s, 15 s per screen height).

**Credits.** A feature opens with companies, lead cast, title, then key crew ending writer, producer, director: the director is last before the film and first after it. A short: title within 10 s or as the final beat, the rest at the end, one to three cards of 2–3 s, end card ≥72 frames†.

### 1.9 Showcase and demo reels†

- 60–90 s, never over 120. Twelve to twenty clips of 3–8 s; a middle montage may use 1.5–2.5 s clips.
- Strongest shot first, second strongest last, nothing weak: a reel is judged by its worst shot. Neighbours differ in scale, colour and tempo.
- Open on the best image at frame 0, moving within 12 frames. Name card ≤3 s, after or over the first shot.
- Middle: group by capability (light, simulation, camera, type, sound), 8–12 s each. One or two breakdowns (guide, preview, final; 4–6 s) prove it is real. Label clips bottom-left at 36–40 px.
- Close by escalating (2 s, 1 s, 0.75 s clips), hold the hero shot 3–4 s, end card ≥3 s.

### 1.10 Shot list template and pre-render checklist

|Field|Unit or values|
|---|---|
|id, beat| |
|purpose|one sentence: what the viewer learns or feels; unique|
|duration|frames (seconds)|
|transition in|cut, dissolve n, fade n; J or L offset in frames|
|size|ELS to ECU; subject height as a fraction of the frame ± tolerance|
|subject position|x, y of the eyes; facing or travel|
|lens|mm, f-stop, focus target|
|camera|height m, tilt °, roll °, distance m, side of the line|
|movement|type, start to end, cruise and peak speed, ramp frames, reason|
|key|source, azimuth and elevation, angular size, K, level on the face|
|fill, rim, background|ratio in stops; rim over key; background against the lit side|
|colour|dominant, secondary, accent; saturation; value key|
|depth|foreground element; haze|
|sound|sync effects, ambience, music cue|
|text|string, position, in and out frames|
|continuity|what must match the neighbours|
|checks|expectations for `check.h`|

Example movement: push 4.2 to 3.4 m at 0.06 per s, 18-frame ramps, for the realisation.

**Before any render**

1. The idea fits one sentence; every shot's purpose is unique.
2. Durations sum to the target; shot count and spread in range; no three neighbours within ±10% of one length.
3. At least three sizes; every cut changes angle ≥30° or size ≥1.5×.
4. One side of the line per scene; screen direction consistent.
5. At most half the shots move; each move has a reason, ramps, composed first and last frames, and a peak speed that is slow, tracked or a whip.
6. The first shot shows place and scale; the last holds ≥48 frames.
7. Every cut has a sound decision.

**On guide or preview frames, measured**

8. Subject height in tolerance; eyes at y 0.28–0.40; headroom above zero; lead room on the looking side; no cuts at joints; horizon level.
9. A foreground in a third of shots; three layers in every wide.
10. Face level and ratio as planned; clip limits met; subject ≥1 stop from its background.
11. At each cut: no jump cut, point of interest matched on fast cuts, no unplanned brightness jump, ≤3 flashes a second.
12. Type inside title safe, contrast ≥4.5:1 on every frame, size and hold met.
13. Watch at speed three times: silent, sound only, together. Then a contact sheet of each shot's first, middle and last frame.

### 1.11 Common mistakes and fixes

|Mistake|Fix|
|---|---|
|Floating camera: weightless drift on every shot, linear in and out|Lock off by default. Give the camera a rig (tripod at 1.2–1.6 m, dolly, crane, drone); obey its speeds and ramps; write a reason|
|Constant motion|At most half the shots move; still shots between moves|
|Everything centred, mid-distance, one size, eye height or higher|Thirds and lead room; three or more sizes, wide to close as tension rises; lens at the subject's eyes; centre only for symmetry or speed|
|Flat light: key at the camera, fill equal to key, even ambient|Key 30–45° off or three-quarters back; ratio ≥2 stops; ambient ≤1/8 of key; a rim; background 1–2 stops under|
|All shots one length, often a generator's clip length|Varied lengths; accelerate, then hold|
|No foreground|Shoot past something dark and soft in a third of shots|
|Wide lens for everything|Size first, then lens; close-ups on 85 mm|
|Linear starts and stops, or an ease inside every shot|Ease only what starts or stops on screen; otherwise cut at speed|
|Scale unreadable; giants look like toys|A known-size reference, a low camera, slow motion on screen (≥7–10 s to cross), deep focus, haze|
|Slow open, no ending, several ideas|A picture at frame 0; a final image held ≥2 s; one sentence|

### 1.12 Helpers

Our own code, written for this note.

```cpp
#include <cmath>
namespace cinenum {
// Seven-second rule. Compare with PEAK speed: average x 1.5 (ease::smooth), x 1.875 (ease::smoother).
inline float max_pan_deg_s(float focal_mm, float sensor_mm = 36, float cross_s = 7) {
  return 2 * std::atan(sensor_mm / (2 * focal_mm)) * 57.29578f / cross_s; }
// Push-in at a constant rate on screen; s is eased progress, 0 to 1.
inline float dolly_distance(float d0, float d1, float s) { return d0 * std::pow(d1 / d0, s); }
// 180-degree rule: the sign must not change within a scene. a and b are the subjects.
inline float line_side(lk::Vec3 a, lk::Vec3 b, lk::Vec3 cam) {
  return lk::dot(lk::cross(b - a, cam - a), lk::Vec3(0, 1, 0)); }
}
```

## 2. Why

**How far to trust this.** The team's shared web-fetch allowance ran out, so only RED's panning guide and EBU R 95 were opened. For the rest, searches confirmed each linked source exists, but the figures come from prior knowledge of those sources, not re-read today. Grades: **S** stated by the linked source, as recalled; **D** derived here; **†** a working default.

- **Faces and distance (S).** [Bryan and Perona 2012](https://pmc.ncbi.nlm.nih.gov/articles/PMC3448657): faces photographed from 45 cm were rated less trustworthy, competent and attractive than from 135 cm. [Ward and others 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC5876805): at 30 cm the nose renders about 30% wider than at 1.5 m.
- **Camera angle (S).** [Kraft 1987](https://www.doi.org/10.3758/BF03197032): low angles made characters read as stronger and bolder, high angles weaker.
- **Thirds against centre (S).** [Amirshahi and others 2014](https://uniklinikum-jena.de/anatomie1_media/Inhalte/AmirshahiARTP2014-font-1.pdf) found the rule of thirds plays at most a minor part in well-rated photographs and paintings. Gaze on film gathers at the centre, on faces and on movement: [Dorr and others 2010](https://research.uni-luebeck.de/en/publications/variability-of-eye-movements-when-viewing-dynamic-natural-scenes/), [Mital and others 2011](https://eprints.bbk.ac.uk/6672/). Mad Max: Fury Road [kept the point of interest centred](https://nofilmschool.com/2015/05/how-framing-mad-max-fury-road-keep-viewer-oriented-world-gone-mad) so its fast cuts stay readable.
- **Panning (read today).** [RED's panning guide](https://www.reddigitalcinema.com/red-101/camera-panning-speed) gives the seven-second rule in frame widths at 24 fps and 180°, exempts swish pans and brief pass-bys, and says a 270° shutter smooths judder while contrast and near objects worsen it; degrees and pixels are derived. [Daly and others 2015](https://journal.smpte.org/periodicals/SMPTE%20Motion%20Imaging%20Journal/124/7/21/) (S) measured judder rising with speed, contrast and luminance.
- **Light (S).** Ratios and stops: [Lighting ratio](https://en.wikipedia.org/wiki/Lighting_ratio). Softness as apparent size: [Hard and soft light](https://en.wikipedia.org/wiki/Hard_and_soft_light). [Daylight](https://en.wikipedia.org/wiki/Daylight): direct sun near 100,000 lux, clear-sky shade near 20,000, hence about 6:1. Sunlit subjects sit near exposure value 15 ([Sunny 16](https://www.wikipedia.org/wiki/Sunny_16)), star fields near −6, hence 20 stops (D). [Colour temperature](https://en.wikipedia.org/wiki/Color_temperature).
- **Shot lengths (S).** Era figures: Bordwell, "Intensified continuity", Film Quarterly 55(3), 2002. [Cutting and others 2011](https://pmc.ncbi.nlm.nih.gov/articles/PMC3485803): from 1935 to 2010 shots shortened, motion rose, films darkened. [Redfern](https://research.leedstrinity.ac.uk/en/publications/the-log-normal-distribution-is-not-an-appropriate-parametric-mode/): shot lengths are skewed and only roughly lognormal. Trailer pace: [Follows](https://stephenfollows.com/p/have-movie-trailers-always-been-this-long).
- **Cutting (S).** Criteria and weights: Murch, In the Blink of an Eye ([summary](https://cloud.wikis.utexas.edu/wiki/spaces/rtf318/pages/80022510/Murch+s+Rule+of+Six)). [Smith and Henderson 2008](https://bop.unibe.ch/JEMR/article/view/2264): viewers miss many cuts, about a third of matches on action. [Smith 2012](https://ualresearchonline.arts.ac.uk/id/eprint/21187/): continuity works by carrying attention across the cut with motion, gaze and sound, the case for matched action, eye-lines and J-cuts. Flash limit: [ITU-R BT.1702](https://www.itu.int/rec/R-REC-BT.1702).
- **Type (S).** Safe areas: [EBU R 95](https://tech.ebu.ch/docs/r/r095.pdf) (read today: 3.5% and 5% margins), [SMPTE ST 2046-1](https://pub.smpte.org/doc/st2046-1/20091123-pub/st2046-1-2009.pdf). Subtitle limits: [Netflix timed text guide](https://backlothelp.netflix.com/hc/en-us/articles/215758617); 0.35 s a word follows the BBC's 160–180 words a minute ([BBC study](https://ibc.org/the-impact-of-subtitle-display-rate-on-enjoyment-under-normal-television-viewing-conditions/1031.article)). Contrast: [WCAG 1.4.3](https://www.w3.org/WAI/WCAG21/Understanding/contrast-minimum). Spaced capitals: [Bringhurst 2.1.6](https://webtypography.net.clagnut.com/2.1.6), [Butterick](https://practicaltypography.com/letterspacing.html). The 24 px floor is derived: at a 30° viewing angle 1080p gives 64 px per degree and fluent reading needs an x-height near 0.2°.
- **Short form, colour, reels.** Hook-first openings: [Google's ABCDs](https://support.google.com/google-ads/answer/14783551), [TikTok](https://ads.tiktok.com/help/article/creative-best-practices); beat timings are ours. Colour scripts: [Pixar in a Box](https://pixar.com/pixar-in-a-box), [Blender Studio](https://studio.blender.org/blog/color-scripting/). Reels: recruiters agree on short, best first, nothing weak ([CG Channel](https://www.cgchannel.com/2024/05/10-essential-tips-for-crafting-a-successful-demo-reel)).

## 3. Reference implementations and reading

- [The Virtual Cinematographer](https://doi.org/10.1145/3596711.3596786) (He, Cohen, Salesin, 1996): film idioms as state machines choosing set-ups.
- [Toric space](https://hal.archives-ouvertes.fr/hal-01142876) (Lino and Christie, 2015): solves a camera pose from two subjects' screen positions, the over-the-shoulder problem. Paper; code licence not checked.
- [Cinemachine composer](https://docs.unity3d.com/Packages/com.unity.cinemachine@3.1/manual/CinemachineRotationComposer.html): dead zone, soft zone and damping, a model for a following camera. Documentation only; the code is under Unity's licence.
- [PySceneDetect](https://scenedetect.com/copyright) (BSD 3-Clause): cut detection, for measuring films we admire.
- [Blender Studio open films](https://studio.blender.org/films/sprite-fright/): production files for study, Creative Commons Attribution ([terms](https://studio.blender.org/remixing/)).
- Books: Murch, In the Blink of an Eye; Block, The Visual Story; Brown, Cinematography: Theory and Practice; the American Cinematographer Manual.

## 4. Open questions and traps

- **Almost nothing here was re-read today.** Confirm a figure before it becomes a hard check: first subtitle limits and Bordwell's shot lengths.
- **Two meanings of lighting ratio.** "2:1" as key : fill is 3:1 on the face. Store stops.
- **Average and peak speed differ** by up to 1.875×: a pan that passes on average can judder mid-move.
- **The seven-second rule covers what the eye is not following.** Bright displays judder sooner. Render vertical bars panning at 0.5×, 1× and 2× the limit and look.
- **Thirds is habit, not evidence.** Run centre against thirds past a blind judge.
- **Feature shot lengths do not transfer to a 30 s film.** Measure a dozen admired shorts with cut detection and replace our table.
- **Small-screen sizes drift.** Test type on a frame shrunk to 360 px wide.
- **Every † number** needs calibrating against films we like.
