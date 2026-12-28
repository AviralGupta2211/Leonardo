---
name: draft-to-film
description: Make a realistic short film by staging it first as a rough 3D draft and having a video model follow that draft shot by shot. Use for a realistic AI film, ad, trailer or scene with planned cameras, to turn an animatic or 3D draft into footage, to measure the style of a clip, or to check generated takes against what was planned.
---

# From a 3D draft to a realistic film

`previs/` stages a film as grey shapes in 3D (Three.js), checks it, writes the prompts, measures
whether the generated footage did what the draft asked, and cuts, finishes and scores the film. The
draft decides framing, camera, positions and timing. The image and video models supply only the look.

If `previs/cli.mjs` is not in the working tree, this skill does not apply. Say so and stop.

Read `previs/README.md` once. Before writing a film file read `previs/WRITING.md` and start from
`previs/films/template/film.js`. `previs/films/signal-2/` is the best film made this way: its draft, its
cut, its finish and its sound are all there, with takes, costs and faults. `previs/films/signal/` is the
same story before it was judged stiff, slow and unfinished. `previs/CHECKING.md` says what the two
checkers see and what they miss.

## Which job is it?

| Asked for | Do |
|---|---|
| A finished realistic film | The whole loop below |
| A draft, an animatic, a shot plan | Steps 1 to 5. Nothing is paid for |
| "Make it look like this clip" | `finish/style.py` on clips the person may use, then the loop with its numbers |
| "Did the model follow the plan?" | Step 10 alone, with the draft and the take |
| A film made entirely by code, with no video model | Not this skill. See `cpp-film` if it is there |

## The loop

Each step costs far less than the one after it, so find faults early. Look at the pictures after
steps 4, 7, 8, 9 and 10. The programs find what is measurably wrong, not what is ugly, dead or silly.

1. **Settle what only the person can say**: length, story, language, where it will be shown, and how
   much may be spent. Choose the rest yourself: 21:9 at 1680x720, or 720x1280 when it is for a phone, 24 frames
   a second, 12 to 15 shots for 30 seconds, one idea per shot, 1 to 4 seconds each. For an upright or an
   illustrated film start from `previs/films/vertical/film.js`. Only a shot that something carries, a run or a
   long camera move, may last longer.
2. **Write the shot list as a table before any code**: seconds, shot size, lens, camera move, what the
   viewer learns, what is heard, and which movement the cut falls on. Change the shot size at every cut.
   Keep the camera on one side of the action. Give the camera a reason for every move. Between the wide
   shots put close views of what the story turns on: a hand on a lever, a boot in water, a wheel. If
   there is music, know its bars first and let the strongest moment of a shot fall on one.
3. **Write the film file.** `mkdir previs/films/<name>`, copy the template, build the place in metres.
   Say everything that matters twice: as a shape in one strong flat colour, and in words in `cast`,
   `places` and `action`. Everybody who walks or runs moves by a recording (`captured: true`, `follow`,
   see WRITING.md), and nobody stands like a post: a weight that shifts, a head that turns. The action is
   already running when a shot begins. Then `node previs/cli.mjs check previs/films/<name>/film.js`
   until nothing is left to fix. Allow a rule only on purpose.
4. **Look at stills.** `node previs/cli.mjs still previs/films/<name>/film.js --review --at 1:0.5,1:4,2:1`,
   start, middle and end of each shot, and once more without `--review`, whose labels can hide a small
   thing. Ask of each: is it clear who this is about? Does anybody stand on nothing, inside a wall, or
   with a pole growing from the head? Is there something close and something far, so that the camera's
   move shows? A fault left here arrives in the film in perfect detail and costs money every time.
5. **Draw it.** `render`, then `pieces` (one clip per shot, with a tail when the shot is under 4 s) and
   `keys` (the draft frame of each shot that becomes a picture). After a change to shot 3 run
   `render --shots 3`, `pieces` and `keys` again: a shot that changed since it was drawn is refused.
6. **Say what it will cost and ask once.** Plan 2.5 credits for each second of film when all shots go to
   Muse Video 2 and last 4 seconds or more, and 4 to 6 with short shots and with people in motion on
   Kling 4.0: every take is paid from its first 4 or 3 seconds, however little of it is used. The new
   Signal came to 4.5, with music and enlarging. If the person already named a limit, that is the
   answer. Keep a list of every request and its price.
7. **Reference sheets.** Each `prompts/sheet-*.txt` into an image model. Make two of every person and
   keep the more natural one. Then hold every sheet against the draft: a bag that is square in the
   sheet and round in the draft comes out one way in one shot and the other way in the next. Change the
   draft, the words or the sheet until they agree. Refuse a sheet with a sign or a brand name in it.
8. **Key pictures**, one per shot. Shot 1 first. Every other shot also gets the finished picture of
   shot 1, for its light. Two of each, then check size, place and eyes:
   `python previs/finish/match.py previs/output/<name> --takes a.png b.png --shots 3`. Then look for
   things that the draft does not have: a second bridge, a train nobody asked for. If one thing is
   wrong in a good picture, edit it: "Keep Image 1 exactly as it is. Change only the bag: …", with the
   sheet as the second picture.
9. **Takes.** Read each request against its picture once more, because the model follows the words when
   they differ. It tells the model to copy a recorded figure step by step and not to copy a stiff one.
   Send people in motion to Kling 4.0 and every other shot to Muse Video 2. One generation per shot, one
   or two at first. For acting on the spot, a pull, a shock, a tender look, leave the draft clip out:
   give Kling a key picture that already shows the pose and a text timed in seconds ("0 to 1 s: …"). With
   the clip and three sheets it staged shots of its own there. Look at a strip of frames from each take
   beside the draft, and listen, or run a speech recogniser over any line that is spoken.
10. **Check the takes.** `python previs/finish/match.py previs/output/<name> --takes a.mp4 b.mp4 --shots 3`
    says what is wrong and which is closest. Use the table of faults below, change one thing, and try
    again.
11. **A first look at the whole.** Write `previs/films/<name>/edit.json`, the take of each shot
    (`previs/FORMATS.md` has every setting), and
    `python previs/finish/splice.py previs/films/<name>/edit.json --takes takes --draft previs/output/<name> --out film`.
    Watch it once for the story. A film of plain joins looks like takes in a row, so it is not the end.
12. **Cut and finish.** Enlarge the chosen takes, then write `previs/films/<name>/polish.json`, starting
    from the one of `signal-2`:
    `python previs/finish/polish.py polish.json --takes takes --out film`. In this order:
    - *The cut.* A take has one or two good seconds. Find them frame by frame, use only those, and use a
      good take twice. 1.5 to 2.5 seconds a picture. Every cut on a beat: at 120 beats a minute that is
      every 12 frames. Cut while something moves. See both sides of every cut as pictures.
    - *Light.* `--still 2.5,13.6,20 --columns 3` puts finished frames side by side in seconds. Match
      neighbours with `ev`, `warm` and `black`, then leave the look alone.
    - *The camera.* `hand` where somebody could hold it, `rumble` on a machine, a `jolt` at the frame in
      which something heavy hits. A slow `view` instead of a dead one.
    - *The lens.* `bloom`, `halation`, `rain` and `grain` are small on purpose. An effect that nothing in
      the picture causes looks pasted on: leave it out.
    - *Sound, in layers.* The takes bring their own, in time to the frame: keep it (`own`), and let it run
      over a cut with `lead` and `carry`. Then one sound for every visible action, the air of the place,
      and music, about 4 dB lower where something else must be heard. Silence after the loudest moment.
      You cannot listen, so ask `python previs/finish/hear.py` about each effect alone and about the
      finished mix. It took a far whistle for a siren, and an audience would have too.
13. **Hand over** the film, the draft above the film, what it cost down to the credit, and what is still
    wrong with it. Write a README beside the film file.

## What makes the difference

Measured on three films, 88 seconds, 46 takes and 82 key pictures, and on two shots made four ways each:

- **Send the draft clip to the video model.** With it, 74 to 100 of 100 points in the picture moved the
  way the draft's camera and depth say, in 13 of 15 takes of one shot. With the draft described in
  words, 12 did.
- **The key picture decides size, place and look. The clip decides movement.** Every take in which the
  man was too large had a key picture in which he was already too large. Fix the picture first.
- **State sizes in the picture request.** `keys` writes them. Without them people far away came out 1.4
  to 2 times too large.
- **Never name what is out of the picture.** "The train is coming" puts a train in the shot. Use
  `unseen` and `glow`: say where its light comes from. Put noises in `sound`, not in `does`: a whistle in
  the action drew a train into three pictures of four.
- **What changes during a shot belongs in `does`, not in `cast`.** A cup described as "full of tea" is
  full before anybody pours.
- **One generation per shot.** Two shots in one clip cut up to a second early.
- **The body moves as the draft moves it.** One running shot, four ways: an animated figure gave the same
  stride over and over, words about weight, breath and cloth gave it breath and a coat that lags, a
  recorded run gave it real strides. Kling 4.0 with that draft was clearly the best: every step kept,
  legs that blur, water that jumps under each boot.
- **Say what the body does.** "Each foot lands hard, the knee gives, the wet coat follows a moment later"
  is something a model can film. "He runs desperately" is not.
- **Code directs, the model paints, code finishes.** Sparks, dust or water made by code and laid over a
  take are dots of light on time. Sent as a finished-looking guide they are copied as they are. Sent as a
  diagram, plain dots on flat grey shapes, with two pictures for the look and the words "is only a diagram
  of movement", they came back as the richest version, within 0.2 seconds of the times asked for.
- **A take that passes can still be the wrong one, and the checker never says "good".** Look.

## Faults you will meet

| What you see | Cause | What to do |
|---|---|---|
| Somebody moves like a mannequin, every stride like the last | The draft moves them so | A recording in the draft, words about weight and breath, Kling 4.0 |
| Somebody only stands there | Nothing in the draft or the words moves them | Shift their weight, turn the head, say what the hands do. Or cut sooner |
| An effect looks pasted on | Nothing in the picture causes it | Leave it out, or let the model paint it from plain dots |
| A reaction is too much | The model overacts what the text asks | Cut to the other person before it peaks, and come back after it |
| A run looks like slow motion in the strip | You look at every sixth frame, and a step comes every seventh | Look at every frame or every second one before you change its speed |
| A lamp or a bag stands up or floats | It does so in the draft | Let it hang from the hand in the draft |
| There is a cut inside a take | The model staged one. `finish/cuts.py` finds it | Use it if it is good, or use each side as a piece |
| A person or thing is too large from the first frame | The key picture | New key pictures. Check them before paying for a take |
| The person looks or turns the wrong way | The key picture, or no eye line in the draft | Turn the figure in the draft, draw that shot and its `keys` again |
| Somebody turns to the camera in the middle of a talk | The words name no one to look at | Say in `does` whom they do not take their eyes off |
| A camera that should stand still drifts | A still clip shows nothing about the camera | The compiler says "on a tripod". Another take |
| Something appears that nobody staged | It was named in `does`, or it is in the place sheet | Move it to `sound` or `unseen`. Describe the place without it |
| A thing looks different from shot to shot | Its sheet and the draft disagree | Make them agree, then edit the pictures that are wrong |
| The far background slides too fast or not at all | The model guessed another depth | Another take. Put something at middle distance in the draft |
| The cut comes early, or there is an extra one | Several shots in one clip | One clip per shot |
| A light burns inside a wall or a head | Chance | Another take, same request |
| A spoken word is not the word | Chance | Two more takes. Recognise the speech before choosing |
| The checker says "not measured" | Night, steam, or an object with no everyday name | Judge by eye. It is not a pass |

Others report skin like wax and a clean 3D look. Neither came up in our takes. If they do, name pores,
wear and dull cloth in `look.texture`, and start from a more photographic key picture.

Do not answer a fault with more words in the request. Shapes, pictures and the choice of take are
stronger than adjectives.

## With the Higgsfield tools

Prices in credits on a Plus plan in December 2026. Ask `models_explore` and `estimate_video_cost`
again before a large batch.

| For | Model | Price |
|---|---|---|
| Sheets | `muse_image_2_0` | 0.25 |
| Key pictures, and edits of them | `nano_banana_3`: kept drafted sizes in 24 pictures of 24 | 0.5 |
| Key pictures, second choice | `gpt_image_2_6` at `1k`, `medium`: richer light, enlarges people | 1.0 |
| Takes | `muse_video_2_0`: 4 to 30 whole seconds, up to 10 follow a draft well, 1680x720 at 21:9, with sound and speech | 1 a second |
| Takes of people in motion | `kling4_0` at `720p`: 3 to 30 whole seconds, comes as 1460x624 at 21:9, with sound | 3 a second with the draft clip, 2.5 without |
| Enlarging a take to 1080 lines | `upscale_video`, ByteDance, `aigc` | 0.2 a second |
| Music | `elevenlabs_music_v2_5`: keeps a tempo exactly. Ask for the climax and the stop by the second | 0.15 a second |
| Sound effects | `search_sound_effects`, then `download_sound_effect` | 0, one download for one track in one film |

Upload what the models must see: `media_upload`, the `curl` PUT that it returns, `media_confirm`. A
finished picture can be passed on by its job id. The order of `medias` is the order in which the text
counts them: the `.json` beside every prompt lists it.

```json
{"model": "nano_banana_3", "aspect_ratio": "21:9", "use_case": "film_story", "prompt": "<key-03.txt>",
 "medias": [{"role": "image", "value": "<draft frame>"}, {"role": "image", "value": "<sheet>"},
            {"role": "image", "value": "<finished picture of shot 1>"}]}

{"model": "muse_video_2_0", "mode": "generate", "duration": 6, "aspect_ratio": "21:9",
 "prompt": "<shot-03.draft.txt>",
 "medias": [{"role": "video_references", "value": "<pieces/shot-03.mp4>"},
            {"role": "image_references", "value": "<key picture>"},
            {"role": "image_references", "value": "<sheet>"}]}
```

Kling 4.0 takes the same `medias` and the same text with `"model": "kling4_0"`, `"mode":
"reference-to-video"` and `"resolution": "720p"`. Without the resolution it charges for 1080p.

Submit with `generate_image_batch` and `generate_video_batch`, wait with `jobs_wait`. A prompt can be
read from a file in the hosted sandbox: `{"ref": "sandbox:~/film/prompts/shot-03.draft.txt"}`. A
picture takes one to three minutes, a take about two.

**When this machine cannot reach Higgsfield's file servers**, as in a cloud container with a closed
network, work in the hosted sandbox (`sandbox_exec`) instead: put `previs/` there, run
`npm ci --prefix previs`, set `NODE_PATH=/usr/local/lib/node_modules` so that its Playwright is found,
and draw, upload, check and join there. Its files last a day after their last use. It has one core:
drawing 30 seconds takes about 15 minutes, checking a take about half a minute. A call is cut off after
60 seconds, together with everything it started, so give longer work `background: true` and read its
log. `size: "xl"` has four cores and is right for `polish.py`: 40 seconds of film take five and a half
minutes there. `image_paths` shows you pictures, 512 KB at a time.

## Money, rights, honesty

- Spend only what the person approved. Count every request, also the failed and rejected ones.
- Only invented people. No real person, brand, film or studio in any request, and no name in a prompt
  that belongs to somebody.
- `label` in the edit burns "AI-generated video" into every frame. Leave it in unless the person says
  otherwise and knows the platform's rule. `previs/research/09-rights-and-release.md` has the rules.
- Keep the takes as they arrived and a log of model, request, inputs and date for each.
- Do not put job ids, result links or account names in a public repository. The links carry a user id.
- Say what you could not judge. You cannot hear a performance: say so, and say what the speech
  recogniser heard.

## Commands

```text
node previs/cli.mjs check   film.js                    faults, in seconds
                    still   film.js --review --at 1:0.5,2:1
                    render  film.js [--shots 2,4-6] [--no-review] [--out DIR]
                    pieces  film.js                    the clip of each shot for a video model
                    keys    film.js                    the draft frame and request of each key picture
                    sheets  film.js                    requests for the reference sheets
                    plan    film.js                    data and prompts without drawing
                    move    run.bvh --loop --out moves/run.js --credit "whose"   a recording for a figure

python previs/finish/match.py DRAFT take.mp4 --shots 3            one take or picture
python previs/finish/match.py DRAFT --takes a.mp4 b.mp4 --shots 3 rank several, and write or extend an edit
python previs/finish/splice.py edit.json --takes DIR --draft DRAFT --out DIR
python previs/finish/polish.py polish.json --takes DIR --out MASTER                  cut, finish and sound
python previs/finish/recut.py convert polish.json shots.json                         once, before the first trim: cameras stay with their shots
python previs/finish/recut.py roll shots.json 3 3 --out shots.json                   cut 3 comes three frames later
python previs/finish/polish.py shots.json --takes DIR --out MASTER --parts           an edit in seconds: makes only what is near it
python previs/finish/polish.py polish.json --takes DIR --out PREVIEW --only 3,4     silent, replaces the film and report in PREVIEW
python previs/finish/polish.py polish.json --takes DIR --out DIR --still 2.5,13.6    a few finished frames
python previs/finish/hear.py film.mp4 [--from 22 --to 28] [--every 0.5]              what a program hears in it
python previs/finish/style.py clip.mp4 --name "Night market" --out DIR
```

Setting up on a new machine: `previs/README.md`, "Setting it up".
