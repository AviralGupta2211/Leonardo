## What to do

1. **Match cuts first, in seconds, and run every other check inside matched shots.** A half-second slip would otherwise fail everything after it.
2. **Search again near each expected cut that was not found.** Models drop cuts inside one place most often, and detectors miss the same ones.
3. **Measure draft and film with the same ruler.** Push the draft's camera and depth through the same fit as the film, because a sideways move reads as a pan.
4. **Mask the subject and sample points on a grid.** Once a moving subject holds half the points, the fit follows the subject.
5. **Compare framing by centre, height and left-to-right order, never by overlap or label.** A gorilla does not have a box's outline, and COCO has no gorilla class.
6. **Code judges geometry and time, a vision model judges meaning, a person judges performance.** Vision models answer camera questions near chance.
7. **Ask one yes or no question per frame pair, in both orders. A flip means "unsure".**
8. **Use two unlike judges, then a person.** Nine models gave about two votes' worth of evidence.
9. **Plant known faults and measure the catch rate before trusting a check.** One production's automated review caught 14 of the director's 37 notes.
10. **Pick takes shot by shot and join them.** If a shot passes 60 percent of the time, a take of eight passes whole 2 percent of the time.
11. **Repair by splicing, prove by hashing.** Our splice left every other frame bit-identical.
12. **Score re-encoded frames by their worst block.** A moved prop scored 39 dB over the frame and 16 dB in its block.
13. **Report "not measured" as its own result.** It never counts as a pass.

Tags: [doc] the maker says so, [meas] a source measured it, [own] a small test run for this note on 25 December 2026, [inf] our inference. Every threshold is a starting value until rule 9 has been done on real takes.

## Cuts

Work in seconds from the file's timestamps, never frame numbers, so a 24 fps draft and a 30 fps film still agree.

| Detector | Hard-cut F1: BBC, short video, ClipShots | Get it |
|---|---|---|
| TransNetV2 | 96, 80, 78 (within 2 frames) [meas] | MIT, weights in PyPI wheel `transnetv2-pytorch`, needs PyTorch |
| PySceneDetect Adaptive | 92, 74, 56 (exact frame) [meas] | BSD, PyPI `scenedetect` 0.7.4 |

Two traps. The Python class ignores any cut within 15 frames of the last one, so set `min_scene_len` to half the shortest drafted shot [doc]. And jump cuts defeat everything: the best F1 found is 0.17 [meas].

**Match** with an ordered alignment. A pair costs `abs(dt) / 0.5 s`, a missing or extra cut costs 1, so nothing further than 1 s apart is ever paired:

```python
D = np.zeros((n+1, m+1)); D[:, 0] = np.arange(n+1); D[0] = np.arange(m+1)
for i in range(1, n+1):
    for j in range(1, m+1):
        D[i, j] = min(D[i-1, j] + 1, D[i, j-1] + 1, D[i-1, j-1] + abs(draft[i-1] - film[j-1]) / 0.5)
# walk back from D[n, m]: diagonal = pair, up = missing cut, left = extra cut
```

On 1,500 random cut lists per case (seven cuts in 30 s, drift of 0.2 s) it paired every cut correctly in 100 percent with none or one missing, 92 with one extra, 86 with one of each [own]. Then fit stretch and offset (median of pairwise slopes). If stretch differs from 1 by over 1 percent, report one clock fault, not eight late cuts.

**Look again.** For each unmatched draft cut, scan 0.5 s either side and accept a peak at half the normal threshold, or a frame pair where fewer than 30 percent of tracked points survive [inf].

What to expect: cuts hold to about 0.5 s on Muse (note 01). MSBench counts a hard cut as right within 0.2 s, and scores timing 82 of 100 for Kling 3.0, 70 for Seedance 2.0, 60 for MiniMax H3 [meas].

## Camera

| Quantity | Survives a complete change of content? |
|---|---|
| Pan, tilt, roll: direction and rate | Yes |
| Scale rate | Yes, but zoom and dolly share it |
| Near points against far points | Sign only. Separates dolly from zoom and truck from pan |
| Metres travelled, camera height in metres, path shape | No |
| Lens | Only wide, normal or long |

**Method.** Mask subjects, grown by 10 percent. Take up to four corners per cell of a 12 by 7 grid (`cv2.goodFeaturesToTrack`), follow them for 6 frames (`cv2.calcOpticalFlowPyrLK`), drop any whose backward track misses the start by over 1 px. Fit pan, tilt, roll and log scale:

```python
def fit4(p, d, f):            # points from frame centre, their moves, focal length, all in pixels
    x, y = p.T; n = len(x); w = np.ones(2*n)
    A = np.r_[np.c_[-(f + x*x/f), x*y/f, y, x], np.c_[-x*y/f, f + y*y/f, -x, y]]
    b = np.r_[d[:, 0], d[:, 1]]
    for _ in range(12):
        s = np.sqrt(w); q = np.linalg.lstsq(A*s[:, None], b*s, rcond=None)[0]
        e = np.hypot(*(b - A@q).reshape(2, n)); k = 3.7*np.median(e) + 1e-6
        t = np.where(e < k, (1 - (e/k)**2)**2, 0); w = np.r_[t, t] + 1e-9
    return q, (b - A@q).reshape(2, n).T      # pan right, tilt up, roll, scale; leftovers
```

For the draft, compute where the same grid points would move from its depth pass and camera matrices, then call the same function. Report percent of frame width per second, as in note 05. The parallax gap is the median sideways leftover of the nearest quarter of points minus that of the furthest quarter.

Simulated tracks, 35 mm, 1280 px wide [own]:

| Case | Result |
|---|---|
| 0.7 px noise, 1 px of slow warping, 25 percent stray points | Error 0.01 to 0.06 degrees per second, 0.1 percent per second in scale |
| 2 px noise, 3 px warping | 0.06 percent of width per second, 0.3 in scale |
| Truck at 0.5 m/s with no pan at all | Reads as a pan of 4.6 degrees per second in a room, 1.2 in a street, 0.1 before a far view |
| Background 0.6 to 1.6 times as far as drafted | Truck and dolly numbers change by up to 1.6 times. Pan and zoom do not change |
| Parallax gap at 0.5 m/s | 4 to 5 percent of width per second, against 0.05 for a pure pan. Sign right in every trial |
| Subject holds 40, then 50 percent of points | No error, then the fit follows the subject |

Real generated footage will be worse. These figures say where error comes from: content and method, not pixel noise.

**Full pose estimators are not worth it here.** On CameraBench, average precision was 50 for MegaSaM, 27 for COLMAP, 36 for GPT-4o and 63 for a specially tuned Qwen, with chance at 12. Pose methods failed on turning or still cameras and on moving scenes [meas]. The essential matrix has the same weakness.

## Framing

The draft's object-id pass gives each subject's box. In the film, take every candidate box from the detector and the saliency mask, and keep the one nearest the drafted box. Compare at the start, middle and end of the matched shot. For people, compare head height with face height, since bodies are cropped.

| Job | Model | Weights | Licence | Time here [own] |
|---|---|---|---|---|
| 80 everyday classes | YOLOX-s, 640 px | 36 MB, GitHub release | Apache 2.0 | 122 ms |
| Same, fast | NanoDet-Plus-m, 416 px | 4.8 MB, GitHub release | Apache 2.0 | 30 ms |
| Whatever stands out | U2-Netp, 320 px | 4.6 MB, `rembg` release | Apache 2.0 | 230 ms |
| Faces | SCRFD 2.5g | 3.3 MB, GitHub release | check | 40 ms |
| Near and far | Depth Anything V2 small, 518 px | 99 MB, `Depth-Anything-ONNX` release | Apache 2.0 | 690 ms |
| Near and far, fast | MiDaS small, 256 px | 67 MB, GitHub release | MIT | 47 ms |
| Horizon, tilt, lens | GeoCalib | 116 MB, GitHub release | code Apache 2.0, weights CC BY 4.0 | not timed |

Release files download here. Files stored inside other repositories answered 403, and that includes YuNet in `opencv_zoo`. MediaPipe 1.5 no longer ships models; the 0.10.21 wheel still holds face, hand and pose files.

**Names.** LVIS lists a gorilla, Objects365 and Open Images only a monkey. Open-vocabulary detectors carry costs: GroundingDINO is 694 MB and fetches its text encoder from Hugging Face, YOLOE is AGPL. Let the vision model name the crop and let code measure it.

**Horizon.** From the top of the frame, `y = H/2 + f tan(pitch up)`. At 35 mm one degree moves it 3 percent of the height. GeoCalib is good at roll and fair at pitch, weak at lens: on phone images its scores within 5 degrees were 93, 77 and 42 [meas].

**Depth order.** Compare the median inverse depth inside each subject's mask. Judge only pairs the draft separates by 1.3 times or more.

## Counting

Detect on eight frames per shot and take the most common count; call it unsure if under 70 percent of frames agree. Confirm a mismatch with the vision model, because reflections and posters count as people. The first VBench-2.0 code did much the same: YOLO-World at score 0.28 on every frame, scored by the share of frames with the exact number [doc].

## Faults of generated video

| Fault | Measure | Trust |
|---|---|---|
| Frozen or repeated frame | Mean difference under 0.5 of 255 and 99th percentile 20 px block under 2. After CRF 23, repeats measured at most 0.4 and 1.3; moving frames at least 0.8 and 7 [own] | High |
| Light pumping | `abs(m[t+1] - 2m[t] + m[t-1])` on a 4 by 4 grid of mean levels, median over time. 57 clean renders: 0.05, 90th percentile 0.14. With 1 percent pumping: 2.3 [own] | High |
| Identity jump | Face embedding against the sheet and the first good frame. VBench-2.0 calls under 0.4 a different person [doc] | Medium |
| Morphing | Share of points that die in 6 frames without leaving the picture, against the shot's own median | Medium |
| Texture crawl | Leftover difference in still, textured blocks after alignment. Rank takes with it, do not gate | Medium |
| Extra limbs, impossible physics | Vision model on crops of hands and feet, then a person | Low |

**What the benchmarks do** [doc, read in the released code]. VBench: DINO similarity to the first and previous frame for subjects, mean frame difference for flicker (still scenes only), RAFT flow for amount of motion. Its camera test compares four edge points in the first and last frame, with a threshold of 0.5 percent of the short side, so it cannot tell a truck from a pan. VBench-2.0 adds body, hand and face fault detectors, but they need CUDA code, YOLO-World and weights from Google Drive. Only the arithmetic parts suit a CPU.

## Sound

- **Speech present or absent:** Silero VAD 6.3, MIT, ONNX file inside the wheel. Compare with the lines in the spec; flag speech where none was written.
- **Right words:** `sherpa-onnx` with models from its GitHub releases (Whisper base.en, 209 MB). Note 10 covers it.
- **Impacts:** log spectral flux, 32 ms window, 5 ms step, peak over 6 median deviations. On synthetic thuds 0 to 20 dB over the bed it found all, 90 percent within 9 ms [own]. The 42 ms film frame is the limit, not the sound.
- **Sync:** viewers notice sound 45 ms early or 125 ms late (ITU-R BT.1359). EBU R37 asks for 40 and 60. Compare the sound with the contact seen in the film, and that contact with the draft, as two separate checks.

## Vision models as judges

- Camera direction: 52 to 59 percent right on yes or no questions, chance 50 [meas]. Shot size: about 70 percent, 94 to 97 within one step (note 05).
- Scores from 1 to 10 once ranked a take with a missing person above the correct one (note 08). Use gates and pairs.
- A model asked to review film shots invented speech in 6 of 31 [meas].
- Panels share mistakes. Nine models from seven families were worth about two independent votes, and the best single judge matched the panel [meas].

**Ask** what one pair of frames can answer: is it there, how many up to three, which colour, is the hand on the door, does this text read X. **Do not ask** about direction, speed, timing, small flicker, or "is anything wrong".

**Sheet.** Claude 4.7 and later take up to 2576 px and 4,784 tokens of 28 px squares per image [doc]. Two rows of draft beside film at 1280x720 make 2560x1440, which is exactly 92 by 52 squares. So send two pairs per sheet at full size; a third row shrinks everything.

**Blind pairs of takes.** Same size and length, neutral names, shuffled, no cost or model shown, both orders. Count only answers that survive the swap.

## Choosing takes

Drop any shot with a fail. Rank the rest by number of warnings, then blind pairs. At a 60 percent pass rate per shot, all eight shots are covered by two takes 25 percent of the time, three 59, four 81 [own arithmetic, assumes independence]. At each join, check colour, face against the sheet, light side and room sound.

**A person must decide** on performance, story logic, how long to hold, likeness in the warning band, any judge flip, and the final cut. The 23 notes that automated review missed were mostly these [meas]. If every take fails the same check, change the spec, not the seed.

## Proving nothing else changed

```
ffmpeg -i take.mp4 -c:v libx264 -crf 14 -force_key_frames 2,4 -x264-params open-gop=0 master.mp4
ffmpeg -i master.mp4 -c copy -f segment -segment_times 2,4 -reset_timestamps 1 s%d.mp4
ffmpeg -f concat -safe 0 -i list.txt -c copy joined.mp4
ffmpeg -i joined.mp4 -map 0:v -f framehash -hash md5 joined.md5
```

Copying can only cut on keyframes, hence the master. With one of three shots replaced, 48 of 48 frames matched in each untouched shot [own]. Hash the sound separately. A model's own edit re-renders the whole clip, so never accept its untouched shots; splice.

If a file was re-encoded, hashes cannot match. Worst values against the source [own, three rendered shots]:

| x264 quality | Worst frame | Worst 60 px block |
|---|---|---|
| CRF 14 | 46 dB | 38 dB |
| CRF 18 | 42 dB | 34 dB |
| CRF 23 | 39 dB | 31 dB |
| CRF 28 | 36 dB | 27 dB |
| Prop moved 6 px, no re-encode | 39 dB | 16 dB |
| Slipped by one frame | 19 to 33 dB | 5 to 14 dB |

## Report

```json
{"shot": "S03", "film_s": [8.04, 11.50], "verdict": "fail", "action": "redo",
 "why": "The camera should push in. It holds still.",
 "checks": [{"name": "camera.scale", "draft": 14.2, "film": 0.6, "unit": "% over shot",
             "limit": "0.6 to 1.6 of draft", "result": "fail", "trust": "high", "look_at_s": [8.1, 9.8, 11.4]}]}
```

`result` is pass, warn, fail or not measured. `action` is keep, trim, redo, respec or look. Add one sheet per shot and one line per shot for people.

| Check | Pass | Warn | Fail | Reason |
|---|---|---|---|---|
| Cut time | 0.2 s | 0.5 s | over, missing, extra | MSBench limit; Muse's stated slack. Trim if the shot is long enough, else redo |
| Move over 5 percent of frame | 0.6 to 1.6 of draft | right way, outside that | under 0.3, or reversed | Background distance alone shifts it 1.6 times |
| Locked camera, percent of width per second | 0.5 | 2 | over 2 | Eight times the noise floor; 2 is a visible drift |
| Subject centre, percent of frame | 8 | 15 | over 15 | A third of a frame is a new composition |
| Subject height against draft | 0.8 to 1.25 | 0.67 to 1.5 | outside | 1.5 is about one shot-size step |
| Left-to-right order, count | same | unsure | different | Changes the story |
| Horizon, percent of height | 8 | 15 | over 15 | 8 is under 3 degrees at 35 mm |
| Repeated frames | none | 1 or 2 | 3 in a row while the draft moves | 125 ms is a visible stall |
| Light pumping | 0.3 | 1.2 | over 1.2 | Between clean renders and 1 percent pumping |
| Face match | 0.5 | 0.4 | under 0.4 | VBench-2.0 line plus a margin |
| Sound against contact | 45 ms early to 125 late | twice that | over | ITU detection limits |
| Untouched frames | equal hash | block over 30 dB | block under 25 dB | Table above |

## Checks by value for effort

Effort is code size, since there is no basis yet for hours.

| Order | Check | Size | Catches |
|---|---|---|---|
| 1 | Cut match and clock | Small | Dropped, extra and late shots |
| 2 | Side-by-side sheet per shot | Small | Everything, by eye |
| 3 | Repeats, black frames, pumping | Small | Broken files |
| 4 | Frame hashes and block error | Small | Silent damage from repairs |
| 5 | Subject centre, height, order, count | Medium | Wrong staging |
| 6 | Four-number camera fit | Medium | Moves that stop or reverse |
| 7 | Yes or no questions, two orders | Medium | Wrong subject, clothes, end state |
| 8 | Speech present, words right | Medium | Invented or missing lines |
| 9 | Face match | Medium | Identity drift |
| 10 | Impact timing | Medium | Late effects |
| 11 | Parallax gap, depth order | Large | Zoom used for a dolly |
| 12 | Horizon and lens | Large | Wrong camera height or tilt |
| 13 | Morphing and crawl ranking | Large | Soft faults, for ranking only |

## Not settled

| Question | Cheapest test |
|---|---|
| Do these thresholds fit real takes? | Hand-label the shots of the first three films, then move each line to the best split |
| How often does each check miss? | Plant ten faults in a good take (dropped cut, mirror, 10 percent shift, frozen frames, late sound) and count catches |
| Does tracking survive generated texture? | Run the fit on ten shots whose move is obvious to the eye |
| Does saliency find the subject beside a brighter prop? | Compare its box with a hand-drawn one on 20 frames |
| Is one judge enough? | 40 frame pairs with known answers, both orders, two models |

## Sources

(being completed)
