# Checking a draft, and a film against its draft

Two programs do the checking. `cli.mjs check` reads the draft before anything is drawn.
`finish/match.py` compares a realistic picture or a generated take with its draft. Neither can judge a
story, a performance or beauty. They find what is wrong and say where to look, and a person or a model
that can see still has to look.

## The draft checker

```
node previs/cli.mjs check films/signal/film.js
```

It works through every frame without drawing, in one to ten seconds. Every fault names its rule, and a
shot can allow a rule on purpose: `allow: ['headroom']`.

| Rule | Says |
|---|---|
| too short, too long | Under 1 s, a wide shot under 2 s, or over the 10 s a clip can hold |
| subject not seen, subject too small | The main subject is out of the picture, or under 5 % of its height |
| subject cut by the frame, headroom | A wide shot cuts the subject, or the head touches the top or floats low |
| view blocked | Something stands between the camera and the subject's face |
| camera in something | Scenery or a figure within 20 cm of the camera |
| stands on nothing | Feet in the air or in the ground, or a seat with nothing under it |
| hand falls short | A hand reaches for something that is over 10 cm too far away |
| named but not seen | The action names a cast member that the shot does not show. A model will draw it |
| too fast to see | The background sweeps more than a third of the frame each second |
| impossible camera | Over 14 m/s |
| nothing moves | Neither camera nor subject for a whole shot over 4 s |
| speech too fast | Over 3.5 Hindi or 3.2 English words a second, or a line that touches a cut |
| twin cut | Two shots of the same subject from almost the same place |
| crossed line | Somebody looks, or stands, on the other side of somebody else after a cut |

"Stands on nothing" is worth its place. In Signal the man stood past the edge of the bridge deck.
It looked fine from the draft's camera, the video model copied it faithfully, and seven credits were
gone.

## The film checker

```
python previs/finish/match.py output/signal takes/s3-a.mp4 --shots 3
python previs/finish/match.py output/signal --takes takes/s3-a.mp4 takes/s3-b.mp4 --shots 3
```

The first writes numbers, a page of text and one picture per shot with film and draft side by side.
The second ranks several takes shot by shot and writes an `edit.json` that `splice.py` can join.

| Check | What is compared | Passes | Warns up to |
|---|---|---|---|
| `cut.in`, `length`, `cut.extra` | Cuts, after allowing for a film that runs fast or slow as a whole | 0.2 s | 0.5 s |
| `camera.path` | Points of the film are sent through the draft's own depth and camera. The share that arrives where the draft says | 60 % of points | |
| `camera.pan`, `.tilt`, `.scale`, `.roll`, `.held` | Size and direction of each move over the shot | 0.6 to 1.6 of the drafted move | 0.3 |
| `subject.X.there`, `.centre`, `.height` | Each subject's box at the start, middle and end | 8 % of the frame; 1.25 times the size | 15 %; 1.5 times |
| `subject.X.enters`, `.leaves` | When a subject comes in or goes out | | |
| `subject.X.face` | A face can be seen where the draft shows one, turned to the drafted side | | |
| `subjects.order`, `count.person` | Who stands left of whom, and how many there are | | |
| `speech.N`, `impact.N` | A voice, or a sharp sound, at the drafted moment | | |
| `picture.black`, `.flash`, `.repeats`, `.pumping` | Black frames, stray frames, frozen stretches, light that swells | 0.6 % swing | 1.2 % |
| `look.flat` | Whether the film still looks like the flat draft | | |

People, animals, vehicles and other everyday things are found by a detector (YOLOX-s), faces by
YuNet. Anything without an everyday name is looked for by its colour alone. That is a weak clue, so
such a finding is reported as "not measured. Judge by eye", with its numbers, and never fails a shot.

### `camera.path`

This is the number that says most about a model that was given a draft clip. For every point that
can be followed in the film, the draft knows how far away the scenery there is and how its camera
moves, so it knows where the point should go. The share of points that go there, in Signal:

| Shot 1 | Points that move as drafted |
|---|---|
| Two takes with the draft clip | 87 % and 94 % |
| One take with words only, from the same picture and sheets | 12 % |

Near and far points are counted apart, because a model can get the depth wrong while following the
camera. In shot 6 nearly all points on the bridge obey and hardly any on the hillside behind it,
which slides past about 1.6 times too far. A single number for the camera would have blamed the move.

### What it catches

Faults were planted one at a time in made-up films whose truth is known, three films for each fault:
textures, other colours, grain, coding noise and small harmless errors on top.

| In all three films | Faults |
|---|---|
| The shot fails | A cut 1 s late, a missing shot, an extra cut, a mirrored shot (moving or locked), a person 20 % of the frame off, 1.6 times too large, missing, one too many or 1.2 s late, a pan the other way, a still camera instead of a push, a drift of 3 % a second, 5 frozen frames, light that swells by 2 %, a black frame, a stray frame, a shot that is still the flat draft |
| It warns | A cut 0.4 s late, a person 10 % of the frame off, a whole film that runs 3 % slow |
| It asks for a look | A figure that no detector knows, 10 or 20 % off or 1.6 times too large. If that figure is missing it asked in two films and missed it in one |
| Missed in two films of three | Light that swells by 1 % |

Twelve films without a fault went through 660 checks with no false alarm.

Run it again with `python previs/tests/test_match.py --seeds 1 2 3` and `--clean 12`.

### On real takes

Eleven takes were made for Signal and judged by eye first.

| Take | By eye | Checker |
|---|---|---|
| s1-draft-a, shot 1 | Used. The man grows too large at the end | fail: 1.5 times too large at the end |
| p1-draft-a, shots 1 and 2 | Used for shot 2 | warn: the man too large, the light swells by 0.6 % |
| p1-words-a, shots 1 and 2, no clip | For comparison only | fail: place, size, camera and cut |
| p2-draft-a, shots 3 and 4 | Rejected: the cut comes a second early | fail: 1.00 s early |
| s3-draft-a, shot 3 | Rejected: a headlight shines behind a wall | warn, for something else |
| s3-draft-b, shot 3 | Used | pass |
| s4-draft-a, shot 4 | Rejected: the man turns away | warn: a face is missing |
| s4-draft-b, shot 4 | Used | warn: 11 % too far left, 1.5 times too large |
| s4-draft-c, shot 4 | Rejected: turns the wrong way | fail: wrong side, too large, face turned wrong |
| p3-draft-a, shots 5 and 6 | Used for shot 5. In shot 6 the man stands past the deck | shot 5 pass, shot 6 fail: the engine too large |
| s6-draft-a, shot 6 | Used | warn: sizes, background depth |

It never passed a take that was rejected. It also never says "this is the good one" by itself: a used
take can carry warnings, and a take can be wrong in a way that no check looks for.

### What it cannot see

- Anything that nobody asked it about: a light behind a wall, a lantern in the wrong hand, a sixth
  finger, a rail that ends in a bush. Look at the sheets.
- Whether a face is the same person from shot to shot.
- Small things under about 3 % of the frame's height, and people who are mostly hidden.
- The camera, when the picture has too little to follow: night sky, fog, steam, a train that fills
  the frame. It then says "not measured".
- Whether a voice says the right words. Use a speech recogniser for that.
