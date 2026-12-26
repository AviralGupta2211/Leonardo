# Signal, made again

Forty seconds, 23 cuts of 18 takes, one shouted word: "Roko!" A signalman finds the bridge gone and
hears the night train. The lever of his signal breaks in his hands and leaves it at green, so he runs
towards the engine with his red lamp. It stops with one wheel at the edge. Through the window of the
first carriage a boy is asleep. The keeper lowers the lamp.

![The draft on the left, the film on the right](draft-and-film.jpg)

The [first Signal](../signal/README.md) was judged stiff in its movement, slow in its cutting and bare in
its finish. This is the same story with an answer to each of the three.

| | First | Now |
|---|---|---|
| Length | 30 s | 40.75 s with the title |
| Pictures | 6 | 23, from 17 shots of the draft and one close view that was added |
| Seconds a picture | 5.0 | 1.7, every cut on a beat of the music |
| How people move | an animated figure in the draft | recorded walks, runs, pulls and waves in the draft, or a key picture in the pose and a text timed in seconds |
| Models | Muse Video 2 | Kling 4.0 for people in motion, Muse Video 2 for the rest |
| Finish | plain joins | light matched, a camera that is held and shakes, lens, rain near the lens, grain |
| Sound | the takes and a bed of wind | 51 layers: takes, effects, two pieces of music |

`film.js` is the draft. `polish.json` is the cut, finish and sound. The original four-core
run was reported at three and a half minutes. The [later run with additional checks](https://github.com/AviralGupta2211/Leonardo/pull/206)
was reported at five and a half minutes. Both timings start from existing takes and assets.
Use a separate output directory for [silent previews](../../FORMATS.md#polishjson).

    python previs/finish/polish.py previs/films/signal-2/polish.json --takes takes --out film

It looks for the music, the effects and the title's font in folders beside it. They are not in the
repository, and neither are the takes: the effects come from a licensed library whose files may not be
passed on, one download for one film.

## Takes

| Take | Shot | By eye |
|---|---|---|
| m01a | The bridge ends in the air | **Used** twice. The model cut to a closer view by itself, and it was a good cut |
| m02a | From above, the lamp over the gap | **Used** |
| m03a | He hears the whistle and turns | Rejected: he turned only his eyes, and the lamp hung in the air |
| m03b | The same, the lamp hangs from the hand in the draft as well | **Used** |
| m04a | The train's light comes round the bend | **Used** |
| k05a | The lever | Rejected: with the draft clip and three sheets Kling staged a shot of its own |
| k05c | The lever, from a picture in the pose and a timed text, without the clip | **Used** twice: the pull, and the fall when it breaks |
| m06a | The lever breaks, close | **Used** |
| m07a | The signal stays green | **Used** |
| krun | He runs | **Used**. Filmed the day before, for the test of recorded movement |
| k09a | Boots | **Used** |
| m10a | The train passes the camera | **Used** |
| k11a | Towards the train, and the train goes by | **Used** twice |
| k12a | He waves and shouts | **Used** twice. A speech recogniser hears the word |
| k13a | The driver | Rejected: he does not react |
| k13c | The driver sees the red light and dives for the brake | **Used** twice, around a scream that was too much |
| m14a | Locked wheels | **Used** |
| m15a | On to the bridge | **Used** |
| m16a | The engine stops at the edge | **Used** |
| m16c | The wheel and the edge, close | **Used** |
| k17a | The boy asleep | **Used** |

## What it cost

| | Made | Used | Higgsfield credits |
|---|---|---|---|
| Takes, Kling 4.0 at 720p | 8 | 6 | 94.50 |
| Takes, Muse Video 2 | 12 | 11 | 48.00 |
| Enlarging the chosen takes to 1080 lines | 18 | 18 | 14.87 |
| Key pictures and two sheets, Nano Banana 3 | 27 | 19 | 13.50 |
| Music, ElevenLabs | 2 | 2 | 10.48 |
| Sound effects | 26 | 16 | 0 |
| All | | | **181.35** |

The run and four of the sheets were paid for earlier.

## What the cutting taught

- A take of four seconds has one good second in it, sometimes two. Buy takes for that second.
- Cut away before a reaction becomes too much, and come back. The driver's scream was embarrassing.
  Driver, keeper, driver tells the same thing and is stronger.
- Look at every frame or every second one before calling a run slow. Every sixth frame of a step that
  comes every seventh looks like slow motion, and it is not.
- Keep the sound that comes with a take. It is on time to the frame. Let it run over the cut.
- Nobody here could listen, so a program did (`finish/hear.py`). It took the first whistle for a siren
  and a groan of iron for a drum. Both were changed. It also showed that the music buried the train.

## What is still wrong

- Nobody has listened to it. Programs hear rain, a train, squealing wheels and the shout.
- The engine is not quite the same from shot to shot: its wheels have yellow rims in some and none in
  others.
- The keeper pulls the lever for two and a half seconds without giving way much. A recorded pull on
  something really heavy would help.
- The place, the railway and the way its signal works are invented.
