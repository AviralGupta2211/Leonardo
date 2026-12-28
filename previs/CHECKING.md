# Checking a draft, and a film against its draft

Two programs do the checking. `cli.mjs check` reads the draft before anything is drawn.
`finish/match.py` compares a realistic picture or a generated take with its draft. Neither can judge a
story, a performance or beauty. They find what is wrong and say where to look, and a person or a model
that can see still has to look.

## The draft checker

```
node previs/cli.mjs check previs/films/signal/film.js
```

It works through every frame without drawing, in one to ten seconds. Every fault names its rule, and a
shot can allow a rule on purpose: `allow: ['headroom']`.

| Rule | Says |
|---|---|
| too short, too long | Under 1 s, or a wide shot under 2 s. One picture held for over 5 s, or a clip over the 10 s that a model follows closely |
| subject not seen, subject too small | The main subject is out of the picture, or under 5 % of its height |
| subject cut by the frame, headroom | A wide shot cuts the subject, or the head touches the top or floats low |
| view blocked | Something stands between the camera and the subject's face |
| camera in something | Something within 20 cm of the camera, or a camera inside a closed shape or under the land. The picture leaves out every surface seen from behind, so it looks as if nothing were wrong |
| stands on nothing | Feet more than 15 cm in the air or in the ground, or a seat with nothing under it |
| hand falls short | A hand reaches for something that is over 10 cm too far away |
| named but not seen | The action names a cast member that the shot does not show. A model will draw it |
| too fast to see | The background sweeps more than a third of the frame each second |
| impossible camera | Over 14 m/s |
| nothing moves | Neither camera nor subject for a whole shot over 4 s |
| stiff body | Somebody whose trunk and head stay as they are for a whole shot of 2 s or more, whatever their arms do or the thing they ride on |
| speech too fast | Over 3.5 Hindi or 3.2 English words a second, or a line that touches a cut |
| twin cut | Two shots of the same subject from almost the same place |
| crossed line | Somebody looks, or stands, on the other side of somebody else after a cut |

The last line of the report gives the average length of a shot. Feature films have been under 4 seconds
since 2000. Our two at 5.0 and 4.3 were felt to be slow, and two of the people in them, whom "stiff
body" now finds, to stand like mannequins.

"Stands on nothing" is worth its place. In Signal the man stood past the edge of the bridge deck.
It looked fine from the draft's camera, the video model copied it faithfully, and seven credits were
gone.

## The film checker

```
python previs/finish/match.py previs/output/signal takes/s3-a.mp4 --shots 3
python previs/finish/match.py previs/output/signal --takes takes/s3-a.mp4 takes/s3-b.mp4 --shots 3
```

The first writes numbers, a page of text and one picture per shot with film and draft side by side.
The second ranks several takes shot by shot and writes an `edit.json` that `splice.py` can join. Rank
each shot when its takes are there: the edit grows, and what somebody added to it by hand stays. Both
refuse a draft that changed after it was drawn.

| Check | What is compared | Passes | Warns up to |
|---|---|---|---|
| `cut.in`, `length`, `cut.extra` | Cuts, after allowing for a film that runs fast or slow as a whole | 0.2 s | 0.5 s |
| `camera.path` | Points of the film are sent through the draft's own depth and camera. The share that arrives where the draft says | 60 % of points | |
| `camera.pan`, `.tilt`, `.scale`, `.roll`, `.held` | Size and direction of each move over the shot | 0.6 to 1.6 of the drafted move | 0.3 |
| `subject.X.there`, `.centre`, `.height` | Each subject's box at the start, middle and end | 8 % of the frame; 1.25 times the size | 15 %; 1.5 times |
| `subject.X.enters`, `.leaves` | When a subject comes in or goes out | | |
| `subject.X.face` | A face can be seen where the draft shows one, turned to the drafted side | | |
| `subject.X.profile` | Somebody drafted in profile does not turn to the camera | 1 frame in 4 | always |
| `subjects.order`, `count.person` | Who stands left of whom, and how many there are | | |
| `speech.N`, `impact.N` | A voice, or a sharp sound, at the drafted moment | | |
| `picture.black`, `.flash`, `.repeats`, `.pumping` | Black frames, stray frames, frozen stretches, light that swells | 0.6 % swing | 1.2 % |
| `look.flat` | Whether the film still looks like the flat draft. In a drawn film only the grey of the scenery counts | 5 % of the frame | 20 % |

People, animals, vehicles and other everyday things are found by a detector (YOLOX-s), faces by
YuNet. Anything without an everyday name is looked for by its colour alone. That is a weak clue, so
such a finding is reported as "not measured. Judge by eye", with its numbers, and never fails a shot.

In a film whose look is `drawn: true` nobody is reported missing, uncounted or turned away on the word of a
detector alone, because it learned from photographs. That too is "not measured. Judge by eye". Whoever it does
find is still measured.

Somebody who is half inside the frame, as a rider who comes in from the side, is measured once all of
them is in. Before that the box around a hand and a helmet says nothing about their size.

### `camera.path`

This is the number that says most about a model that was given a draft clip. For every point that
can be followed in the film, the draft knows how far away the scenery there is and how its camera
moves, so it knows where the point should go. This is the share of points that go there:

| Takes | Points that move as drafted |
|---|---|
| Signal, 13 of the 15 takes of a single shot with its clip | 74 % to 100 % |
| The other two, both of shot 6 | 29 % and 13 % |
| High pass, the first take of shots 1 and 4, whose cameras move | 77 % and 99 % |
| Signal, shot 1 with words only, from the same picture and sheets | 12 % |

Near and far points are counted apart, because a model can get the depth wrong while following the
camera. In the take of shot 6 with 29 %, nearly all points on the bridge obeyed and hardly any on the
hillside behind it, which slid past about 1.6 times too far. A single number for the camera would
have blamed the move. A take from a better key picture reached 85 %.

### Key pictures

The same program checks a key picture before any take is paid for. It is worth it: every take in
which the man was too large came from a picture in which he already was.

In shots 1, 4 and 6 of Signal, where the man is far away or has to shout to the left:

| Model and request | Pictures | His size, 1 is as drafted | Pass every check |
|---|---|---|---|
| GPT Image 2.6, no sizes in the words | 9 | 1.0 to 2.0 | 0 |
| GPT Image 2.6, sizes in the words | 13 | 0.9 to 1.4 | 3 |
| Nano Banana 3, sizes in the words | 16 | 1.0 to 1.25 | 16 |

In shot 4 he looked the wrong way in 6 of 8 pictures by GPT Image and in none of 4 by Nano Banana.
All 8 that Nano Banana made for High pass pass as well.

It does not see what was added or changed. A second broken bridge came from the sheet of the place, a
train from the word "whistle", and a square bag stood where the draft has a round roll. Look at every
picture. One thing can be put right by an edit that says "keep the image exactly as it is, change
only the bag": four edits of four changed nothing else.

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

All 26 takes of the two films, judged by eye first.

| Signal | By eye | Checker |
|---|---|---|
| s1-draft-a, shot 1 | Used at first. The man grows too large at the end | fail: 1.5 times too large at the end |
| s1-draft-b | **Used** | pass |
| s1-draft-c | Rejected: starts too close, a broken railing | fail: his head is cut off at the start |
| p1-draft-a, shots 1 and 2 | **Used for shot 2** | warn: the man too large, the light swells by 0.6 % |
| p1-words-a, shots 1 and 2, no clip | For comparison only | fail: place, size, camera and cut |
| p2-draft-a, shots 3 and 4 | Rejected: the cut comes a second early | fail: 1.00 s early |
| s3-draft-a, shot 3 | Rejected: a headlight shines behind a wall | warn, for something else |
| s3-draft-b | **Used** | pass |
| s4-draft-a, shot 4 | Rejected: the man turns away | warn: his face is missing, and he is 1.4 times too large |
| s4-draft-b | Used at first | warn: 11 % too far left, 1.5 times too large |
| s4-draft-c | Rejected: turns the wrong way | fail: wrong side, too large, face turned wrong |
| s4-draft-d | Rejected: shouts a word that means nothing | pass |
| s4-draft-e | Good, with odd red lights on the track | pass |
| s4-draft-f | Rejected: a light burns at his head | warn: the line comes 0.4 s early |
| s4-draft-g | **Used** | pass |
| p3-draft-a, shots 5 and 6 | **Used for shot 5** | shot 5 pass, shot 6 fail: the engine too large |
| s6-draft-a, shot 6 | Used at first | warn: sizes, background depth |
| s6-draft-b | **Used** | warn: the man 1.3 times too large at the start |
| s6-draft-c | Rejected: starts far too close | fail: sizes, background depth |

| High pass | By eye | Checker |
|---|---|---|
| s1-a, shot 1 | **Used** | pass |
| s2-a, shot 2 | Rejected: the glass is full before she pours | pass |
| s2-b | **Used** | pass |
| s3-a, shot 3 | Rejected: the man looks at the camera while she speaks to him | warn: turns to the camera |
| s3-b | Rejected: the camera tilts up for two seconds | warn: it should hold still |
| s3-c | **Used** | pass |
| s4-a, shot 4 | **Used** | pass |

Two rejected takes passed: a word that means nothing, and a glass that is full too soon. Two rules
exist because of these takes: `subject.X.profile` after s3-a, and leaving out somebody who is half
inside the frame after s3-c, which the checker first refused. The checker never says "this is the good
one" by itself. A take can be wrong in a way that no rule looks for.

### What it cannot see

- Anything that nobody asked it about: a light behind a wall, a lantern in the wrong hand, a sixth
  finger, a rail that ends in a bush. Look at the sheets.
- Whether a face is the same person from shot to shot.
- Small things under about 3 % of the frame's height, and people who are mostly hidden.
- The camera, when the picture has too little to follow: night sky, fog, steam, a train that fills
  the frame. It then says "not measured".
- Whether a voice says the right words. Use a speech recogniser for that.
