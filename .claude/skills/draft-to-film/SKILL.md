---
name: draft-to-film
description: Make a realistic short film by staging it first as a rough 3D draft and having a video model follow that draft shot by shot. Use for a realistic AI film, ad, trailer or scene with planned cameras, to turn an animatic or 3D draft into footage, to measure the style of a clip, or to check generated takes against what was planned.
---

# From a 3D draft to a realistic film

`previs/` stages a film as grey shapes in 3D (Three.js), checks it, writes the prompts, measures
whether the generated footage did what the draft asked, and joins the takes with sound. The draft
decides framing, camera, positions and timing. The image and video models supply only the look.

If `previs/cli.mjs` is not in the working tree, this skill does not apply. Say so and stop.

Read `previs/README.md` once. Before writing a film file read `previs/WRITING.md` and start from
`previs/films/template/film.js`. `previs/films/high-pass/` and `previs/films/signal/` are finished
films with their takes, costs and faults. `previs/CHECKING.md` says what the two checkers see and what
they miss.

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
   much may be spent. Choose the rest yourself: 21:9 at 1680x720, 24 frames a second, 4 to 8 shots for
   30 seconds, one idea per shot, 3 to 7 seconds each.
2. **Write the shot list as a table before any code**: seconds, shot size, lens, camera move, what the
   viewer learns, what is heard. Change the shot size at every cut. Keep the camera on one side of the
   action. Give the camera a reason for every move.
3. **Write the film file.** `mkdir previs/films/<name>`, copy the template, build the place in metres.
   Say everything that matters twice: as a shape in one strong flat colour, and in words in `cast`,
   `places` and `action`. Then `node previs/cli.mjs check previs/films/<name>/film.js` until nothing is
   left to fix. Allow a rule only on purpose.
4. **Look at stills.** `node previs/cli.mjs still previs/films/<name>/film.js --review --at 1:0.5,1:4,2:1`,
   start, middle and end of each shot, and once more without `--review`, whose labels can hide a small
   thing. Ask of each: is it clear who this is about? Does anybody stand on nothing, inside a wall, or
   with a pole growing from the head? Is there something close and something far, so that the camera's
   move shows? A fault left here arrives in the film in perfect detail and costs money every time.
5. **Draw it.** `render`, then `pieces` (one clip per shot, with a tail when the shot is under 4 s) and
   `keys` (the draft frame of each shot that becomes a picture). After a change to shot 3 run
   `render --shots 3`, `pieces` and `keys` again: a shot that changed since it was drawn is refused.
6. **Say what it will cost and ask once.** Plan 2.5 credits for each second of film. If the person
   already named a limit, that is the answer. Keep a list of every request and its price.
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
   they differ. Then one generation per shot, one or two at first. Look at a strip of frames from each
   beside the draft, and listen, or run a speech recogniser over any line that is spoken.
10. **Check the takes.** `python previs/finish/match.py previs/output/<name> --takes a.mp4 b.mp4 --shots 3`
    says what is wrong and which is closest. Use the table of faults below, change one thing, and try
    again.
11. **Join.** Write `previs/films/<name>/edit.json`: the take of each shot, `gain_db` where the level
    jumps, `carry` where a sound should run on under the next shot, a bed of wind or a file, the label.
    `previs/FORMATS.md` has every setting. Then
    `python previs/finish/splice.py previs/films/<name>/edit.json --takes takes --draft previs/output/<name> --out film`.
    Read its notes. Check the finished film once more as a whole.
12. **Hand over** the film, the draft above the film, what it cost down to the credit, and what is still
    wrong with it. Write a README beside the film file.

## What makes the difference

Measured on two films, 47 seconds, 26 takes and 57 key pictures:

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
- **A take that passes can still be the wrong one, and the checker never says "good".** Look.

## Faults you will meet

| What you see | Cause | What to do |
|---|---|---|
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
| Takes | `muse_video_2_0`: 4 to 10 whole seconds, 1680x720 at 21:9, with sound and speech | 1 a second |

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

Submit with `generate_image_batch` and `generate_video_batch`, wait with `jobs_wait`. A prompt can be
read from a file in the hosted sandbox: `{"ref": "sandbox:~/film/prompts/shot-03.draft.txt"}`. A
picture takes one to three minutes, a take about two.

**When this machine cannot reach Higgsfield's file servers**, as in a cloud container with a closed
network, work in the hosted sandbox (`sandbox_exec`) instead: put `previs/` there, run
`npm ci --prefix previs`, set `NODE_PATH=/usr/local/lib/node_modules` so that its Playwright is found,
and draw, upload, check and join there. Its files last a day after their last use. It has one core:
drawing 30 seconds takes about 15 minutes, checking a take about half a minute. A call is cut off after
60 seconds, together with everything it started, so give longer work `background: true` and read its
log. `image_paths` shows you pictures, 512 KB at a time.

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

python previs/finish/match.py DRAFT take.mp4 --shots 3            one take or picture
python previs/finish/match.py DRAFT --takes a.mp4 b.mp4 --shots 3 rank several, and write or extend an edit
python previs/finish/splice.py edit.json --takes DIR --draft DRAFT --out DIR
python previs/finish/style.py clip.mp4 --name "Night market" --out DIR
```

Setting up on a new machine: `previs/README.md`, "Setting it up".
