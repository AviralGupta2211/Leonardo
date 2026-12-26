## What to do

1. **Review the cut list before using it.** On short social video the best installable detector misses 29 percent of cuts, so shots read about 27 percent too long.
2. **Count shots, not frames or faces, and store an interval with every number.** Thirteen shots, a 30 second clip, fix the mean shot length only to -40/+61 percent.
3. **Compare every number with ordinary footage.** The tutorial's 2.3 seconds a cut cannot be told from the 2.59 average of short social video.
4. **Store distributions and the order of shots, not only averages.** With six directors, the sequence of shot sizes named the right one 60 percent of the time, the shares of sizes only 27.
5. **Give light in stops of linear light.** "24 percent brighter" in pixel values is about 1.6:1, two thirds of a stop.
6. **Measure orange with faces masked out.** Every skin tone is orange in hue, so people alone raise the score.
7. **Sort shots into locked, moving and handheld before averaging speed.** One mean describes none of them.
8. **Send each number to the tool that can obey it.** Lens, distance and speed go to the 3D draft; palette and light to a still; cuts, grain, bars, black level and loudness to the edit; only words to the prompt.
9. **Give colours as names plus a picture.** Nine image models hit numeric colours 4 to 28 percent of the time and named ones 30 to 50.
10. **Track with Lucas-Kanade, not `cv2.phaseCorrelate`.** The method behind it misread slow pans by up to 90 percent here.
11. **Take grain, sharpness and halation only from high-bitrate files.** At 720p, H.264 at 3 Mb/s left two thirds of the grain and H.265 at 1.5 Mb/s a quarter to a half, so the loss cannot be undone by a fixed factor.
12. **Bundle a face detector file.** OpenCV 5.1's main wheel has no Haar files, and YuNet's file sits on hosts this machine refuses.

Tags: [doc] a maker or standard says so, [meas] a source measured it, [own] tested here on synthetic pictures, tracks or cut lists, never on film, [inf] our inference and a starting value only. The Python blocks and ffmpeg lines were run on synthetic input. The OpenCV names were checked against the 5.1 wheel but not run.

## Preparing a clip

- Work in seconds from timestamps. Drop repeated frames (mean difference under 0.5 of 255); 24 fps film in a 30 fps file repeats every fifth picture.
- Crop bars per shot: `ffmpeg -i in.mp4 -vf cropdetect=limit=24:round=2:reset=0 -f null -`. Mask captions.
- `ffprobe -show_entries stream=color_transfer`. `smpte2084` or `arib-std-b67` means HDR; convert first: `-vf zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p`.
- Untagged log looks flat: 1st percentile of luma over 40, 99th under 200, mean chroma under 0.04. Then skip colour and contrast [inf].
- Sample each shot at 25, 50 and 75 percent. For colour, `cv2.resize(f, (320, 180), interpolation=cv2.INTER_AREA)`.

## Cuts

| Detector | F1: BBC, short social, ClipShots [meas] | Weights |
|---|---|---|
| TransNetV2 | 96, 80, 78 | Inside the PyPI wheel `transnetv2-pytorch` 1.0.5, MIT. Needs torch, 547 MB plus CUDA packages |
| AutoShot | 97, 84, 79 | Baidu link only |
| PySceneDetect 0.7.4 Adaptive | 92, 74, 56 | None needed, BSD |
| PySceneDetect Content | 87, 69, 56 | None needed |

The first two allow two frames of error, PySceneDetect none.

**Route.** Export TransNetV2 to ONNX once and run it with `onnxruntime`. Input: RGB uint8 at 48 x 27 (`cv2.INTER_AREA`), windows of 100 frames every 50, first frame repeated 25 times in front. Keep outputs 25 to 75 and cut where the score rises through 0.5. PySceneDetect's `TransnetV2Detector(model_path=...)` does the same, but version 0.7.4 loses the first cut unless `min_scene_len=0` [doc], and it does not convert BGR to RGB.

**Fallback.** `AdaptiveDetector(adaptive_threshold=3.5, window_width=3, min_content_val=15, min_scene_len="0.2s")`. The first two are its authors' tuned values; the default of 15 frames deletes fast cuts. Its score is the mean absolute change of 8-bit H, S and V, divided by the average of the neighbouring frames.

**Quick look.** ffmpeg `scdet`: mafd is the mean absolute difference in percent, `score = min(mafd, abs(mafd - previous mafd))`, default line 10 [doc]. I found no published accuracy.

| Trouble | Content score, cut = 65, line = 27 [own] | Handling |
|---|---|---|
| Flash | 49, a false cut | Drop it if the frames 3 before and 3 after correlate over 0.9 [inf] |
| Dissolve of 24 frames | 5 per step, missed. Adaptive finds 14 percent of gradual changes [meas] | TransNetV2; one boundary at the middle |
| Caption box | 19 at 17 percent of the picture, 28 at 25 | Mask it first |
| Cut inside the middle third only | 22, missed | Crop to the part that changes |
| Whip pan, shake | Not tested; a known cause of false cuts [meas] | Drop it if tracked points survive across it |

## Shot length and rhythm

- Complete edit: `mean = T / (cuts + 1)`. Excerpt of a longer film: `T / cuts`, which is unbiased [own].
- Store mean, median, `sigma = std(ln length)`, 10th and 90th percentiles, shares under 1 s and over 5 s. Lengths are roughly log-normal with sigma near 0.8 [meas, note 05].
- Order: correlation of neighbouring `ln length`, and a 3 x 3 count of size changes between close, medium and wide.
- For a draft: draw `exp(N(ln median, sigma))`, clamp at 0.5 s, scale to the running time.

Published means in seconds [meas]: films of the 1930s and 1940s about 10, after 2000 under 4, extremes 2.2 (Rocky IV) and 26.2 (The Seven Year Itch). Action 4.0, adventure 5.1, science fiction 6.2, horror 8.4, drama 14.8 (note 05). BBC nature series 6.6, short social video 2.59. I opened no table by director; Cinemetrics holds one.

## Colour

```python
M1 = np.array([[.4122214708,.5363325363,.0514459929],[.2119034982,.6806995451,.1073969566],[.0883024619,.2817188376,.6299787005]])
M2 = np.array([[.2104542553,.7936177850,-.0040720468],[1.9779984951,-2.4285922050,.4505937099],[.0259040371,.7827717662,-.8086757660]])
def oklab(bgr):                                   # uint8 BGR -> rows of L, a, b
    v = bgr[..., ::-1].reshape(-1, 3) / 255.
    return np.cbrt(np.where(v <= .04045, v/12.92, ((v + .055)/1.055)**2.4) @ M1.T) @ M2.T
```

- `C = hypot(a, b)`, `hue = degrees(atan2(b, a)) % 360`. Neutral share is `mean(C < 0.03)`; one code value of chroma error already makes 0.006 [own].
- Hue families, weighted by C: red 10 to 40, orange 40 to 90, yellow to 115, green to 165, teal to 225, blue to 285, purple to 325, pink to 10. Skin runs 44 to 85, tungsten 57, wood 62, foliage 135, clear sky 247 [own].
- Palette: 20,000 pixels weighted by shot length, `cv2.kmeans(x, 5, None, (3, 50, 1e-4), 5, cv2.KMEANS_PP_CENTERS)` on float32 Lab. Merge centres closer than 0.05. A hue gap of 150 to 180 degrees between the two heaviest is complementary contrast.
- Warm and cool split: mean b of the brightest third minus that of the darkest. Over 0.02 reads as warm highlights over cool shadows [inf].
- Colourfulness (Hasler and Süsstrunk): `rg = R - G`, `yb = (R + G)/2 - B`, `M = hypot(std rg, std yb) + 0.3 hypot(mean rg, mean yb)`.
- Black and white points: 1st and 99th percentile of luma. Contrast: `log2((Y95 + .001)/(Y5 + .001))`, Y linear.

## Light on faces

Run `cv2.FaceDetectorYN.create("yunet.onnx", "", (w, h), 0.8)` on a copy 640 px wide, since YuNet sees faces of about 10 to 300 px [doc]. Rows hold x, y, w, h, right eye, left eye, nose, mouth corners, score. Keep faces over 80 px tall whose nose lies within 0.15 eye distances of the line from eye midpoint to mouth midpoint [inf]. Without the YuNet file, `cv2.CascadeClassifier` in `opencv-contrib-python-headless` 5.1 works from PyPI and fires mostly on frontal faces. InsightFace models (SCRFD) are for non-commercial research only [doc].

```python
def face_stops(bgr, x, y, w, h):                  # near-frontal face box
    p = bgr[y:y+h, x:x+w].astype(float) / 255
    Y = (p[..., ::-1] ** 2.4) @ np.array([.2126, .7152, .0722])
    v, u = np.mgrid[-1:1:h*1j, -1:1:w*1j]
    face = (u*u + v*v < .92) & (p.max(-1) < .98)
    l, r = np.median(Y[face & (u < -.1)]), np.median(Y[face & (u > .1)])
    return abs(np.log2(l / r)), "left" if l > r else "right"
```

| Key plus fill to fill, key 45 degrees to the side [own] | 1.5:1 | 2:1 | 3:1 | 4:1 | 8:1 | 16:1 |
|---|---|---|---|---|---|---|
| Half-face reading, linear | 1.42 | 1.79 | 2.41 | 2.91 | 4.14 | 5.22 |
| Same in pixel values | +16% | +28% | +44% | +56% | +81% | +99% |

So the tutorial's 24 percent is a gentle 1.8:1. With the key only 20 degrees off the lens the reading never passes 1.7: report "frontal, ratio unknown". In Three.js set `key = (ratio - 1) x fill`, both measured at the face.

- Direction: solve `Y = k0 + k . n` with `np.linalg.lstsq`, n from an ellipsoid (half width 0.75, height 1, depth 0.85); azimuth `atan2(kx, kz)`. Within 10 degrees up to 90, then stuck near 100 [own].
- Backlight: `log2(Y ring / Y face)`, ring from 1.2 to 1.8 box sizes. Over +1 backlit, under -2 dark background [inf].
- Picture key: `log2(Y50 / Y99)`. Over -2 high-key, under -5 low-key [inf].

## Camera

Take `cv2.goodFeaturesToTrack` points per grid cell off the subject, follow them six frames with `cv2.calcOpticalFlowPyrLK`, check backwards, and fit with `fit4` from note 07.

| Call | Rule |
|---|---|
| Locked | Travel under 1 percent of width and speed under 0.5 percent per second [inf] |
| Moving | The rest. Store type (note 05) and median speed, percent of width per second |
| Handheld | Roll rate over 0.1 degrees per second RMS (note 05). Right in 97 percent of 1 s shots, 86 at half a second. Noise is 0.012 with frames six apart, 0.078 with neighbours [own] |
| Turning or zooming, against travelling | `cv2.findHomography(p, q, 0)`, leftover RMS over motion RMS. Pan, tilt, roll, zoom 0.01 to 0.04; dolly and truck 0.36 with depths of 2 to 10 m, 0.05 before a flat wall. Over 0.15 the camera travels; under it write "zoom or dolly, unclear" [own] |

Pose software does no better: average precision 80 on pans, 10 on zooms, 22 on still cameras [meas].

For the draft, with W sensor width, f lens, d distance: pan `v/100 x 57.3 x W/f` degrees per second, truck `v/100 x d x W/f`, dolly `growth per second x d`. Five percent per second at 35 mm full frame is a 3 degree pan, or 0.15 m/s sideways at 3 m.

## Framing

- One face per shot, the largest. `q = box height / picture height`. Head height is `1.16 q` (box hairline to chin 0.19 m, head 0.22 m [inf]); then use the size names of note 05. The tutorial's 34 percent is a 39 percent head: medium close-up.
- Distance `d = 0.19 f / (q H)`: 0.97 m at 35 mm, 1.38 m at 50 mm, 16:9 full frame. Calibrate 0.19 once per detector. Bodies: person boxes from note 07.
- Place: centre x from 0 to 1. Within 0.05 of 1/3 or 2/3 is thirds, of 1/2 centred. Headroom: `(box top - 0.16 box height) / picture height`.
- Symmetry: `cv2.matchTemplate(g, g[:, ::-1].copy(), cv2.TM_CCOEFF_NORMED)[0, 0]` on a blurred 64 x 36 grey frame; over 0.8 [inf].
- Empty space: share of 16 px blocks, at 640 px wide, with standard deviation under 4 [inf].
- Horizon: on level ground it crosses standing people at camera height, so `height = 1.7 (feet - horizon) / (feet - crown)`. Finding it is the weak part: long level lines from `cv2.createLineSegmentDetector()`, else ask.

## Texture

- Grain strength: standard deviation of `r = luma - cv2.GaussianBlur(luma, (0, 0), 2)` on the flattest fifth of 16 px blocks. Grain of 4 read 3.9 when fine, 3.4 at 0.7 px, 2.9 at 1 px. The common 3 x 3 noise mask fell to 1.1 and 0.3 [own].
- Grain size: rho is the correlation of neighbouring pixels of r. Radius `1.3 x sqrt(-1 / (4 ln rho))` px, right within 6 percent from 0.5 to 1.5 px [own]. Rho under 0.1 means finer than that.
- Compression at 720p [own]: fine grain fell from 3.9 to 3.2 at 6 Mb/s, 2.6 at 3 Mb/s and 1.1 with H.265 at 1.5 Mb/s; grain of 0.7 px from 3.4 to 2.4, 2.4 and 1.6.
- Sharpness: `cv2.Laplacian(g, cv2.CV_32F).var() / g.var()` at one fixed size. Depth of field: face box over the ring around it; over 4 is shallow [inf].
- Vignette: corner against centre in stops, averaged over 30 or more shots, since subjects sit in the middle.
- Halation: mean a in the ring 0.5 to 2 percent of picture height outside pixels over 240, minus the ring at 4 to 6 percent; over 0.01 [inf].

## Sound and movement

- `ffmpeg -i in.mp4 -af ebur128=peak=true -f null -` gives loudness, range and true peak. Range (LRA) spans the 10th to 95th percentile of 3 s windows, and EBU warns that very short programmes can read misleadingly high [doc].
- Speech share: Silero VAD 6.3, using the ONNX file inside its wheel. Silence: `silencedetect=noise=-50dB:d=0.3`. Music share: I found no light model to trust; ask a person.
- Cut to beat: with beat period P, `R = |mean(exp(2 pi i t / P))|` over cut times, chance `exp(-n R^2)`. Eight cuts prove it 98 percent of the time, five only 20 [own]. By luck alone 28 percent of cuts fall within 70 ms of a beat at 120 BPM.
- Pace: `1 - median corr(frame, frame 83 ms later)`, skipping cuts. Films average 0.05, from 0.008 (Barry Lyndon) to 0.122 (Toy Story 3) [meas].
- Subject speed: `cv2.DISOpticalFlow.create(1)` at 320 px minus the camera fit, median inside the person box.

## Sample size and confidence

| Shots | 8 | 13 | 26 | 60 | 183 |
|---|---|---|---|---|---|
| Error on the mean length, percent [own] | -48/+80 | -40/+61 | -31/+42 | -21/+27 | -13/+14 |
| A 50 percent share could be | 22 to 78 | 26 to 74 | 32 to 68 | 38 to 62 | 43 to 57 |

Faces repeat within a shot, so the tutorial's 468 faces are worth about 200. For a director or a brand the clip is the sample: redraw clips, then shots, 2,000 times and take the 2.5th and 97.5th percentiles. Three clips are low confidence whatever the shot count.

On 20 to 60 seconds of social video:

- **Good:** hue families, chroma, black point, shape, face size, locked against moving. At 0.4 to 2.3 Mb/s hue shares moved 3.4 points at most, the white point 4 codes [own].
- **Rough:** shot length, light ratio, speed, handheld share.
- **Not usable:** shot order, grain, sharpness, halation, vignette, loudness range.

## Getting a video model to obey

I found no test that gives one 2026 video model the same shot in numbers and in words. The nearest evidence:

| Number | What happened | Do |
|---|---|---|
| Cut times | Muse Video 2 put 8 of 9 within 1 s, 15 clips [meas] | Write seconds, trim in the edit |
| Fast cutting | Meta: about 10 s per request, 1.5 s a shot at the fastest, 3 s with a draft [doc] | Generate long, cut short |
| Lens, degrees | Correlation 0.20 to 0.26 from text, 0.97 as a real input; 20 and 30 degrees looked alike [meas, note 03] | 3D draft, plus the visible effect in words |
| Camera state | Static 74 percent met, eye level 76, tracking 27, tilted 14 [meas] | One move per shot |
| Hex, RGB | 4 to 28 percent right, names 30 to 50 [meas] | Names and a swatch |
| Light | Muse adds fill to dark looks [doc]; light position is the weak spot [meas] | Attach a lit still |
| Grain | Words did nothing; film stock names moved colour. Seedance 2.5, about one take each [meas] | Add it in the edit |
| Dissolves | 46 percent became hard cuts [meas] | Make them in the edit |

Words from numbers [inf]: light under 0.5 stop "flat, even light", to 1 "one side slightly darker", to 2 "clear shadow side", above "half the face in shadow". Chroma under 0.04 "muted", over 0.08 "strong colour". Black point over 30 "lifted, milky blacks". Camera words are in note 05.

## Style or copying

Copyright protects a particular expression, not a manner: US law leaves out ideas, procedures and methods (17 USC 102(b), cited from memory). Cut rate, palette, light ratio and lens habits are manner. Risk starts when a film rebuilds something particular, such as a recognisable shot, character, set, costume, line or tune, or uses a living person's face, voice or name. So measure several works and never one, keep numbers and not frames, upload no clip we do not own or license, name no film, artist or character in a prompt, compare finished shots with the references before release, and be open about whose work was studied. Making the copy to measure is a separate question: ripping can break a platform's terms, and exceptions for analysis differ by country. This is not legal advice, and I could not reach the US Copyright Office's pages on style. Note 09 covers release.

## Films we may measure and show

| Film | Rights | Where | Watch for |
|---|---|---|---|
| Tears of Steel (2012), live action with effects | CC BY 3.0 | mango.blender.org | Credit the Blender Foundation |
| Singularity (2026) | CC BY 4.0, credit "(CC) Blender Foundation" and studio.blender.org [doc] | studio.blender.org | Logos are excluded |
| Sintel, Cosmos Laundromat, Spring, Sprite Fright, Charge, Wing It! | CC BY in general [doc]; read the version on each film's page | studio.blender.org/films | Animation: no real light or grain |
| Nosferatu (1922) | Public domain worldwide since 2019 | Internet Archive | Restorations, tints and scores carry new rights |
| A Trip to the Moon (1902), Méliès | US public domain by age; he died in 1938, so life plus 70 has passed | Internet Archive | The 2011 colour restoration and its score by Air are new work |
| Safety Last! (1923), Harold Lloyd | US public domain since January 2019 | Search results show a Wikimedia Commons copy; its page did not open for me | Other countries count from the makers' deaths; Lloyd died in 1971 |
| US films of 1930 or earlier | US public domain; 1931 (Dracula, Frankenstein) joins on 1 January 2027 | Internet Archive | US only |

Death years are from memory, and I have not tested these hosts from this machine. Silent films serve cutting, framing and light, not colour or sound.

## Proposed style.json

Top level: `name`, `measured_on`, `clips` (seconds, source, rights), `shots`, then the groups below. Every field is an object:
`{"value", "unit", "n", "ci95", "usual", "confidence", "goes_to"}`. `n` counts shots. `usual` is the 10th to 90th percentile of ordinary footage; a value inside it is not style and is not passed on.
Confidence is low under 20 shots or 3 clips, medium up to 60 shots, high above that if the interval is within 25 percent.

| Field | Unit | How measured | Trust on one 60 s social clip | Goes to |
|---|---|---|---|---|
| `cuts.mean`, `median`, `p10`, `p90` | s | Reviewed cut list | Low | Edit |
| `cuts.sigma_ln`, `neighbour_corr` | none | Spread and lag 1 correlation of ln length | None | Edit |
| `cuts.size_moves` | 3 x 3 counts | Sizes either side of each cut | None | Draft |
| `cuts.gradual`, `beat_R` | share, 0 to 1 | Boundaries over 3 frames; phase test | Medium | Edit |
| `colour.families`, `orange_no_faces`, `neutral` | share | OKLab hue weighted by chroma | Medium | Still, words |
| `colour.palette` | 5 of name, hex, share | `cv2.kmeans` | Medium | Still |
| `colour.chroma`, `split_b`, `hue_gap` | OKLab, OKLab, degrees | Mean, thirds, two heaviest | Medium | Still, grade |
| `colour.black`, `white`, `contrast` | code, code, stops | Percentiles 1, 99, 5 to 95 | High | Grade |
| `light.face`, `set_ratio` | stops, x:1 | `face_stops`, then the table | Low | Draft, still |
| `light.left_share`, `azimuth` | share, degrees | Brighter half, normal fit | Low | Draft, still |
| `light.background`, `picture_key` | stops | Ring over face, Y50 over Y99 | Medium | Draft, still |
| `camera.locked`, `moving`, `handheld` | share of shots | Camera table | Low | Draft |
| `camera.speed`, `roll_rate` | % width/s, deg/s | `fit4`, moving shots only | Low | Draft |
| `camera.moves` | count by type | Note 05 names | Low | Draft, words |
| `framing.face_height` | share, p10, p50, p90 | Largest face per shot | Medium | Draft |
| `framing.sizes`, `thirds`, `centred`, `headroom` | share | Framing rules | Low | Draft |
| `framing.symmetry`, `empty`, `camera_height` | 0 to 1, share, m | Mirror match, flat blocks, horizon | Low | Draft |
| `texture.grain`, `grain_px`, `sharpness`, `focus`, `vignette`, `halation` | code, px, ratio, ratio, stops, OKLab a | Texture rules | None | Edit |
| `texture.shape` | ratio | `cropdetect` | High | Edit |
| `sound.loudness`, `true_peak`, `range` | LUFS, dBTP, LU | `ebur128` | High, high, none | Edit |
| `sound.speech`, `silence`, `music` | share of time | Silero, `silencedetect`, a person | Medium | Edit |
| `motion.activity`, `subject_speed` | 1 - r, % width/s | Frame pairs, DIS flow | Medium, low | Draft |

## Proposed style.md

```markdown
# Style: [name]                         (example values, not measured)
From 3 clips, 183 shots, measured [date]. Numbers only. No clip was uploaded.
Listed here: only what differs from ordinary footage.

## Edit
- Shots: median 1.7 s, mean 2.3 (2.0 to 2.6). Close shots short, wide shots long. Hard cuts only.
- Black point 14, white point 250. Shape 2.39:1. -14 LUFS, peak -1 dBTP.
- Grain: house default, 3 codes at 0.7 px. The sources were too compressed to measure it.

## 3D draft
- 40% locked, 45% moving, 15% handheld. Moves run at 5% of width per second:
  at 35 mm a 3 degree per second pan, or 0.15 m/s sideways at 3 m.
- Face 34% of picture height (22 to 48), so 0.97 m away at 35 mm. Off centre in 6 shots of 10.
- Key from the left, 45 degrees round, 30 up, 1.8:1. Background 1 stop under the face.

## Still for light and colour
- Near-black 30%, petrol blue 25%, tungsten orange 20%, skin, one red accent.
- Attach palette.png and one lit frame of our own.

## Prompt words
- Soft light from the left, one side of the face slightly darker. Warm highlights, cool shadows.
- The camera moves sideways with small amplitude at slow speed.

## Limits
- Low confidence: [fields]. Not measured: [fields].
- Never name the source films, their people or makers. Never rebuild one of their shots.
```

## Not settled

- **Do numbers beat words on 2026 models?** One shot written three ways (numbers, words, both), three takes of 4 seconds each: 36 seconds of generation.
- **What is ordinary?** Run the tool over the films above and 30 varied clips of our own to fill `usual`. CPU time only.
- **Does the half-face table hold on real faces?** Twenty stills of one person with a metered key and fill.
- **How well does the ONNX cut detector do on our clips?** Mark 100 cuts by hand and score it against Adaptive.
- **Are the [inf] lines right?** Sort 100 frames by eye and move the lines.
- **Can we use OmniShotCut?** It scored 88 against TransNetV2's 81 on its own test [meas]. Read its licence and look for weights.

## Sources

Opened:
- PySceneDetect, https://www.scenedetect.com/benchmarks/ and https://www.scenedetect.com/changelog : scores, tuned settings, first-cut bug (0.7.4, 5 December 2026)
- TransNetV2, https://arxiv.org/pdf/2008.04838 : method, F1 (2020)
- PyPI wheels, contents listed but not installed: https://pypi.org/project/transnetv2-pytorch/ (weights inside), opencv-python-headless and opencv-contrib-python-headless 5.1.0.95 (Haar files only in contrib), silero-vad 6.3, https://pypi.org/project/insightface/ (non-commercial models)
- AutoShot, https://arxiv.org/pdf/2304.06116 : short-video shot length, recall, precision (2023)
- OmniShotCut, https://arxiv.org/pdf/2604.24762 : newer detector (May 2026)
- PERSIST, https://arxiv.org/pdf/2608.29287 : causes of false cuts (August 2026)
- ffmpeg scdet source, https://ffmpeg.org/doxygen/8.0/vf__scdet_8c_source.html : score formula
- Cutting et al., https://pmc.ncbi.nlm.nih.gov/articles/PMC3485803 : shot length since 1935, activity index (2011)
- Svanera et al., https://arxiv.org/pdf/1807.09560 : six-director test (2018)
- YuNet card, https://huggingface.co/opencv/face_detection_yunet/blob/main/README.md : face size range, MIT
- CameraBench, https://arxiv.org/pdf/2504.15376 : camera recognition scores (2025)
- EBU Tech 3342, https://tech.ebu.ch/docs/tech/tech3342.pdf : loudness range
- GenColorBench, https://arxiv.org/pdf/2510.20586 : numeric against named colour (CVPR 2026)
- MSBench, https://arxiv.org/pdf/2611.29417 : camera states, dissolves (November 2026)
- Stable Cinemetrics, https://arxiv.org/html/2509.26555v1 : light position (2025)
- Meta Muse Video 2 guide, https://dev.meta.ai/docs/skills/muse-video-2-guide.md : request length, fill light
- OpenArt guide, https://openart.ai/blog/muse-video-2-prompt-guide/ : 8 of 9 cuts within 1 s (18 December 2026)
- Seedance 2.5 film looks, https://higgsfield.ai/@mattozstudio/blogs/one-shot-25-film-looks-what-camera-words-actually-do-in-seedance-2-5 : stock, lens and grain words
- Blender Studio, https://studio.blender.org/projects/singularity/pages/licensing/ and https://studio.blender.org/remixing/ : licences
- Tears of Steel, https://nofilmschool.com/2012/09/tears-of-steel-completely-open-source-film : links CC BY 3.0 (2012)
- Nosferatu, https://en.wikipedia.org/wiki/Nosferatu ; A Trip to the Moon, https://en.wikipedia.org/wiki/A_Trip_to_the_Moon : rights, restorations, hosts
- Safety Last!, https://www.openculture.com/2019/01/safety-last-the-1923-movie-featuring-the-most-iconic-scene-from-silent-film-era-just-went-into-the-public-domain.html : public domain (3 January 2019)
- Notes 03, 05 and 07 in this folder : lens and degree tests, size and move names, handheld line, genre lengths, `fit4`

Seen in search results but not opened:
- Hasler and Süsstrunk 2003, https://infoscience.epfl.ch/record/33994 : colourfulness, formula from memory
- ITU-R BT.2408-9, https://www.itu.int/dms_pub/itu-r/opb/rep/R-REP-BT.2408-9-2026-PDF-E.pdf : HDR reference white of 203, from memory
- 1931 films in 2027, https://abc7.com/story/dracula-frankenstein-movies-will-enter-public-domain-2027/20157986/
