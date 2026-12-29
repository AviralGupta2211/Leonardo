# Glass film and blind critic (#273)

An original eight-second film of a perfume atomizer, "HELD BREATH", and a critic that gets only
the coded film. The film is a candidate until a person approves its look. **The critic misses its
target**: on an object it had never seen it named 22 of 30 planted faults (73 %, 95 % interval 56
to 86 %) and raised a false alarm on all 12 clean films. The aim was 90 % and at most 5 %.

Which part of the goal this advances: revising a film with proof. A later production can reuse the
fault trials, the map of what a change reaches through glass, and the rule that a satisfied critic
does not prove a repair.

## The film

- `film.mp4`: 192 frames, 1920 x 1080, 24 fps, 8.000 s, H.264, stereo AAC at 48 kHz.
  SHA-256 `d41923c64c62c09d304e0c105d4c36393ed608b4535c9fa46cf31ed1a421a946`.
- `master.mkv`: the same pictures in 16-bit FFV1 and 384,000 samples of PCM, equal to the mix.
  SHA-256 `8ec412d6df847964d5b49b775498ff790fe06ccf9e4d17d8c150526567cbe1ad`.
- `film/timeline.otio`: the picture and five sound stems (room, glass, cap, pump, spray) on tracks of
  their own. The two video files are too large for this repository and are not in it.
- Checked by decoding: 192 frames, none doubled, time stamps on the 1/24 s grid. The mean
  brightness moves by at most 1.7 of 255 steps from frame to frame, at the spray. At most 144 of
  2 million pixels are fully white in any frame. The loudest sample is at 0.69.
- The critic raises one alarm on the finished film, a ghost at frames 53 to 56
  (`film/critic.json`). Looking at those frames at full size shows the travelling light passing over the
  flat front of the glass. It is a false alarm, and no frame was changed for it.
- No human has listened to the sound yet. Its two hard starts lie at frames 88.1 and 115.0, where the
  cap lands and the spray begins.

- Story: a cap lifts, swings past the glass and lands. The pump goes down slowly, holds, and lets go.
- Two lighting designs were compared at full size on frames 1, 70 and 121. "dusk" was chosen.
  "dawn" stays in `lights.json`: its bright wall hides the spray.
- The 24-frame test (108 to 131) failed first. Thin glass edges shimmered because the noise seed
  changed with every frame. On a crop of the neck the second difference between frames was 5.8
  steps with a moving seed, 4.9 with twice the samples, and 3.9 with a fixed seed at no cost.
- Everything is made by the code in `experiments/glass_continuity`. No downloaded asset or music.
  The lettering uses fonts of the machine (Bitstream Charter, Inter).

![Delivered frames](film/frames.jpg)

### Against a reference

Four hard places of frame 122, `reference/reference.json`, in steps of 255. The reference has 1024
samples, 32 bounces, no clamping, two seeds. "Ordinary" is Blender's default Cycles setup with the
same sample limit.

| Place | Two reference seeds, rms | Delivered, rms | Ordinary, rms |
| --- | --- | --- | --- |
| Neck | 10.2 | 14.9 | 15.7 |
| Liquid line | 5.7 | 13.0 | 13.4 |
| Heavy base | 4.0 | 4.6 | 4.7 |
| Mist | 7.5 | 5.1 | 4.2 |

The delivery is no better than an ordinary render of the same scene, and in the neck and at the
liquid line it is about 4 steps too dark, because deep glass paths are cut. The reference itself has
not converged in the neck. Light focused by the glass on the table (caustics) is left out everywhere.

![Reference, delivered, ordinary](reference/crops.jpg)

## The critic

It reads pictures and sound of an MP4 and returns the interval, place, name, cause, doubt and a
repair for each fault. Film names are hashes, the key is in another file. Six kinds are planted in
the scene, five times each: a reflection that stays behind, a missing contact, a ghost in the glass, a
single wrong frame, sliding print, a hard sound at the wrong time. Twelve clean films are made to
mislead it: dimming lamps, fast light, a rod before the lens, a camera move, gain, clipping, grain, a sound
one frame off. A fault counts as found with the right name and both ends within two frames.

| Films | Role | Found | Clean films with an alarm |
| --- | --- | --- | --- |
| Atomizer | limits were set on it | 29 of 30 | 0 of 12 |
| Carafe, first version (`a40d4b0`) | held out, opened once | **11 of 30** | **12 of 12** |
| Tumbler, second version (`68ca13d`) | held out, opened once | **22 of 30** | **12 of 12** |

| Kind | Carafe, first version | Tumbler, second version |
| --- | --- | --- |
| Reflection | 0 of 5 | 1 of 5 |
| Contact | 5 of 5 | 3 of 5 |
| Ghost | 1 of 5 | 4 of 5 |
| Wrong frame | 3 of 5 | 5 of 5 |
| Sliding print | 0 of 5 | 5 of 5 |
| Sound | 2 of 5 | 4 of 5 |

Five films of a kind say little: 5 of 5 still allows a true rate of 57 %.

- **The false alarm on the tumbler is one event.** The lid leaves the glass at frame 24, its image in
  the glass is gone at once, and the critic calls that a ghost. The same alarm is in every clean
  film. Two clean films carry a second one (fast light, camera move).
- **Reflection and contact get mixed up.** On a rough table both take away the same shade. Four of
  the eight misses on the tumbler are right in time and place and wrong in name.
- **Changing the rules cost the atomizer something.** The second version, run again on the films it
  was set on, names 28 of 30 with an alarm on 2 of 12 clean atomizer films, and 22 of 30 with no
  alarm on the carafe (`trial/hero/score-v2.json`, `trial/second/score-v2.json`). The two alarms were
  not known at the freeze, because only part of the atomizer films had been run by then.
- An ordinary check, the largest block difference between frames, finds 0 of 30 on both held-out
  objects at limits that keep the clean atomizer films quiet (`trial/*/plain.json`).
- Corrections to the test, all before the films concerned were seen: held copies were moved clear of
  the real part, and a light in two clean films faded in instead of jumping on (the critic had
  named the jump, and was right). The print finder had been tried on clean carafe frames before the first freeze.
- Films are 480 x 270 with 24 samples. Nothing here says how the critic does on real footage.

![The three objects](trial/three-objects.jpg)

## Repairs

One fault of each kind on the atomizer, repaired from the critic's own interval and box
(`repair/repairs.json`). Worst error is the largest difference to the film that never had the fault.

| Fault | Critic's box only | Light map | Whole frames | Untouched |
| --- | --- | --- | --- | --- |
| Ghost | 99, 17 s | 29, 91 s, critic objects | 0, 137 s | 190 |
| Contact | 34, 10 s | 32, 136 s | 0, 173 s | 149 |
| Reflection | 139, 25 s | 25, 154 s | 0, 155 s | 139 |
| Wrong frame | 69, 4 s, critic objects | 0, 33 s | 0, 38 s | 69 |
| Sliding print | 64, 23 s | 29, 152 s | 0, 180 s | 136 |

- **The critic was satisfied with patches that were still wrong by up to 139 of 255 steps.** So a quiet
  critic does not accept a repair. Whole frames of the named interval are the repair to use, 3 to
  22 of 192 frames. They bring back the exact picture.
- A picture blended from the two neighbours of the wrong frame also silenced the critic and was
  further from the truth (75) than the fault (69).
- Patches differ because the denoiser sees only a part of the picture. The light map saves too little
  time to be worth that.
- Late sound: moving one stem by the measured delay silences the critic and leaves it 1 frame off,
  because the critic sees the start of the spray one frame late. Moving the whole mix also silences
  the critic, and puts every other sound 4 frames off.
- Untouched frames, the faulty versions and the clean ones stay in separate folders. Rollback is to
  use the earlier folder.

## What a change reaches

`reach/reach.json`: pixels that change by more than 2 steps in a 96-sample render, against two cheap
guesses. "Twins" compares 2-sample renders before and after with the same random numbers. "Beacon"
lets only the changed part shine.

| Change | Outline of the part | Twins | Beacon | Both | Picture covered |
| --- | --- | --- | --- | --- | --- |
| Cap moved | 56 % | 96 % | 93 % | 99.6 % | 16 % |
| Flying cap one frame late | 71 % | 99 % | 89 % | 99.6 % | 15 % |
| Tube in the liquid removed | 0 % | 81 % | 96 % | 96.5 % | 8 % |
| White card outside the frame | 0 % | 71 % | 95 % | 96.5 % | 14 % |
| Label moved | 62 % | 94 % | 99 % | 99.5 % | 13 % |
| All lamps and the wall | not measured | 100 % | not measured | whole frame | 100 % |

The outline that the lens sees misses everything that glass and metal show. Both guesses together
still miss up to 3.5 %, so they plan a render and do not prove one.

## Late note, a rehearsal

No independent note was available, so this one is self-made and called a rehearsal: a redder, darker
metal, timing fixed, label protected. On 16 small frames (97 to 112) the motion stayed the same, the
label changed by 0.03 steps on average (99th percentile 0.2), the metal by up to 116.
See `note/note.json`.

![Before and after](note/before-after.jpg)

Restoring: from a new clone in another folder, at `21759bc`, the spray was simulated again and frames
20 and 118 rendered again. Both are identical to the delivered frames in all 16 bits.

## Time

Wall clock from claim to finished film: 10 hours on one machine with 4 CPU cores and no GPU, 2026-12-28
20:20 IST to 2026-12-29 06:15 IST. Manual work and rendering overlapped.

- Delivered frames: 7.1 hours of frame time, 56 s for the fastest frame, 104 s median, 425 s for the slowest.
  The first 60 frames shared the machine with the trials, so these are not clean render times. Without
  other work a frame takes about 60 s, and up to two minutes in thick mist.
- Thrown away: 24 full-size frames with the moving noise seed, one small trial of the atomizer with an earlier
  camera, six full-size lighting frames, one spray simulation with a gap at the nozzle.
- Reference crops: about 1 hour. Trials: 126 films from about 1,700 small frames.
- The master and the MP4 take 2 minutes. No speed gain is claimed.

## Run it

Python 3.11 with `bpy==4.5.18`, numpy, opencv-python-headless and ffmpeg. `G` is
`python -m experiments.glass_continuity`.

```sh
G.spray experiments/glass_continuity/shot.json MIST
G.scene experiments/glass_continuity/shot.json TAKE.blend --spray MIST
G.render TAKE.blend FRAMES --frames 1-192
G.sound experiments/glass_continuity/shot.json SOUND
G.film FRAMES experiments/glass_continuity/shot.json SOUND OUT
G.trial third TRIAL && G.critic TRIAL/films/*.mp4 > V.json && G.score TRIAL V.json
G.repair hero TRIAL OUT --mist MIST --cases 26 10 7 2 18 21
G.deps REACH.json --boards BOARDS
python -m pytest tests/test_glass_continuity.py
```

Limits: 4 CPU cores and 15 GB of memory. Rollback: the work touches only
`experiments/glass_continuity`, `tests/test_glass_continuity.py` and this folder. Remove them.

## Next question

Can the critic tell a part that leaves, and takes its image in the glass along, from an image that
goes missing? It has to follow the part itself. That needs a fourth object to test on, because all
three are known now.
