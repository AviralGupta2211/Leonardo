# Reference sheets: keeping people, creatures, props and places the same

25 December 2026. **[doc]** the maker or host documents it. **[test]** someone ran it and showed results. **[claim]** a practitioner says it. **[infer]** our conclusion, untested.

**On the tutorial's claim:** a face close-up in its own image is documented and worth building. Removing heads from body images has weak evidence, all on Seedance. Crop heads off in code, so that both versions exist for free.

## What to do

1. **Give each image one job, named in the first lines of the prompt.** Otherwise a place picture can appear as a poster on a wall [doc].
2. **Make one face close-up per person.** A head gets about 19 times fewer image tokens in a full-length picture and 56 times fewer in a three-view sheet (our arithmetic).
3. **Draw bodies with heads, then crop the front head in code.** Keep the back view whole, since it shows hair length.
4. **Put one subject in each image.** Send Seedance one file per view, steadier in crowded casts. Send Muse one multi-view sheet per person, which uses one slot [doc].
5. **Keep to a budget per model and drop angles no shot shows.** Scores fall with each added reference [test].
6. **Use a flat mid-grey field with no floor, shadow, label or arrow.** Shots copy baked light [claim, two sources], and text inside a sheet is not read reliably [doc].
7. **Keep masters at 2K or more, and shrink Seedance copies to the output size.** Larger ones can cause fingerprint-like texture [doc].
8. **Name everything that appears in two shots: clothes, accessories, furniture.** What the prompt leaves out changes more often between shots [test].
9. **Compile counts, sides and scale from the 3D scene.** Write centimetres plus a body landmark that is true. Models even out heights otherwise [claim].
10. **Edit every view from the master, never from an earlier edit, and paste back only the changed area.** In a chain of three edits trousers became a skirt, because the middle picture showed no legs [test].
11. **Make one place plate per camera side and light state, and light each shot in words.**
12. **Score each attribute separately, with "not visible" as a result.** An average hides one broken attribute [doc].
13. **Use invented adults and keep a second model ready.** Seedance 2.5 refused an AI-made realistic face [test].

## What goes on a sheet

| Subject | Images | Framing |
|---|---|---|
| Face | Front, neutral. Three-quarter if the head turns, a smile with teeth if the person speaks | Whole head and hair, little neck, eyes level with the lens |
| Clothes and body | Front and back, full length | Feet visible, arms clear of the body, empty hands |
| Hands | Close shots only: backs and palms | Hands fill the frame. In a 1,536 px full-length picture one hand is 150 px |
| Creature | Whole body from the side, two head close-ups at one angle: mouth shut, mouth open [claim] | Standing level, legs and toes countable |
| Prop | Front, side, back, top, lettering close-up [doc]. Underside if it turns over | One scale |
| Building, street | One plate per camera side | Three-quarter view, empty, level horizon |
| Room | From the door, and back towards it | Every window and door placed |
| Landscape | One wide plate per direction used | Horizon height and sun side fixed |
| Time of day | One edit of the master plate per light state | Camera and geometry unchanged |

**Shape:** 16:9 for multi-view sheets, 3:4 for faces, 2:3 for bodies. **Light:** even, no direction. **Background:** production notes ask for one fixed grey (`#8a8a8a` for people), because white and black leave edge halos [claim]. Higgsfield's film guide used white across twelve characters, so grey is a preference. Meta names no colour but says grey sheets beside a layout image weaken identity [doc]. Do not send both.

## Heads apart, bodies without heads

- **ByteDance.** The Seedance 2.0 guide wants the head alone as a close-up and the body in another photo. It advises against three-view sheets, because angles can be read as different people. The 2.5 guide relaxes this: up to five subjects, either form works [doc].
- **Meta.** Front, side and back views plus a face close-up. Nothing on headless bodies [doc].
- **Creator test, 17 December.** Three invented people, two sheet types, one take each on Seedance 2.5. The one-face sheet won two narrowly and tied one [test].
- **Productions disagree.** Higgsfield's effects team cropped heads from every body panel. A public film pipeline moved to six panels with heads, because a profile alone gave only profiles [claim].

**Why it could work.** MiniMax publishes its design: one token covers 32 by 32 pixels. With a reference shrunk to 768p, a head gets about 293 tokens in a portrait, 16 in a full-length picture, 5 in a three-view sheet and 2 in a two-by-two grid. A 5-token face adds blur, not identity [infer].

**When it backfires.** In the creator test the one-face version lost long hair and back embroidery, reddened the skin and invented a bag. A crop also hides the neckline and the head-to-body ratio, so state both in words. I found no report of a video model drawing a headless person.

## How video models use the images

| Model | Hard limit | Useful number | Tag |
|---|---|---|---|
| Muse Video 2.0 | 20 images | About 10 distinct subjects [doc] | `@Image1` |
| Seedance 2.6 | 30 images | 1 to 8 subjects, 9 to 12 less stable [doc for 2.5] | Number follows list order |
| Kling 4.0 | 10 images, 7 elements, 15 files in all [doc] | Per element: one front, 1 to 3 angles, same light [doc for its image model] | `@Image1` |
| Gemini Omni Flash 1.2 | 10 to 14, by host | 5 or 6 images, 2 people [doc] | Plain words |
| MiniMax H3 | 9 images, 12 files in all [doc] | Several images may share one subject | `<Subject 1>`. `<Picture 1>` only for literal frames |

- **Weight.** None documents a number for it. Seedance wants the most exact asset first (2.0) and assets in order of appearance (2.5), and reordering fixed swapped characters [doc]. Meta states no priority by position.
- **Conflicts.** On Muse, images beat text, and a keyframe can beat a sheet. Correct the image, not the sentence [doc].
- **Too many.** In MultiBanana, a CVPR 2026 test of image models scored out of 10, Nano Banana fell from 9.45 with one reference to 6.91 with three objects, 5.87 with five and 5.28 with eight. GPT Image 1 went 9.51, 6.72, 5.83, 5.55 [test]. I found no such curve for video models.
- **Every clip.** Attach the sheets to each generation and extension. For a returning character, Meta adds one sharp frame from the earlier clip beside the sheet [doc].

## Writing the reference lock

Order: role, place, light, count, clothes, side, scale.

- **Role.** One line per image. If the picture shows it, do not describe it again.
- **Studio background.** Makers differ. Kling's guide uses plain bans, such as never inheriting a picture's people or layout. Meta and Black Forest Labs say naming an unwanted thing can summon it [doc]. So for Muse and FLUX write "the only setting is the kitchen in @Image4", not "no grey studio".
- **Count.** "Exactly two people, each once per frame. One boat." Kling and ByteDance both use such lines [doc].
- **Clothes.** Colour, fabric, closure, length to a body point. A change of clothes is a new sheet.
- **Side.** Give both: "scar on his own left cheek, frame right when he faces us". I found no measurement of side errors.
- **Scale.** Compile from standard height fractions: eyes 0.94, mouth 0.90, chin 0.87, shoulder 0.82, elbow 0.63, hip 0.53, knee 0.29. A 165 cm woman beside a 183 cm man gives "the top of her head reaches his mouth".

## Making the sheets

| Image model | References | Edit control | Try first for [claim, older versions] |
|---|---|---|---|
| Nano Banana 3 | 14: up to 10 objects, 4 people | White mask. 1K draft, then upscale to 8K keeps framing [doc] | Same face, new angles |
| GPT Image 2.6 | 16 | Marks drawn on image 1 | Clothes, curly hair |
| Seedream 5.5 | Not stated (5.0 Pro: 10) | Text | Creatures, costume texture |
| FLUX 3.1 | 10, or 9 with a mask | Mask, 32 placement boxes | Fixed layouts |
| Muse Image 2.0 | 10 | Text, `@Image1` | Casting looks |

1. Write the face master from words only. It is the one long description in the set.
2. For each further view, say what changes, then what stays. Paste the edited area over the untouched original.
3. **Plastic skin:** ask for matte skin, pores, fine hairs, uneven tone and a stated age. Leave out beauty words. Sources disagree on film grain, so leave it out until tested.
4. **Creatures:** count legs, toes and horns, ask for dry, wrinkled, worn surfaces, and give a size. Avoid "toy", "plush" and "small" [doc].

## From 3D draft to sheet

I found no published test of this step. This method joins documented parts [infer].

1. Give the draft a jointed figure with the right head-to-body ratio. One Seedance production saw block arms copied.
2. Render it alone on the sheet's grey, front and back, with an orthographic camera or from 8 m. At 1 m a nose is drawn 14% too large against the ears, at 3 m 4%.
3. Send the render as image 1, "layout: pose, proportions and camera only", and the face master as image 2. Leave out the words Blender, render and mannequin, which give dummy-like people [doc].
4. Mask the result and compare it with the draft's outline: height, shoulder width, head share.
5. For extreme size pairs, render both on one ground line as a size picture, "relative size only".

## What drifts, and how to measure it

- **UEC-Bench** (200 episodes, 8 open models, out of 100): consistency was 87 to 99 within a shot and 71 to 96 between shots. Unnamed items changed mostly in clothing, accessories and background objects [test].
- **EntityBench** (2,491 shots): consistency drops sharply as the gap between two appearances grows. One stored reference per entity helped most [test].
- **RefVid** (13 clips, one run, one judge): 4 held, 6 held with a flaw, 2 drifted, 1 was refused. Flaws: longer fringe, denser freckles, fuller face, redder fabric, unreadable small lettering [test].
- **Production notes** put place layout first, then relative height, then faces [claim].

Embeddings raise alarms; they do not decide. On UEC-Bench, VBench scores ran against human ratings (rank correlation -0.25), while a vision model that listed entities and verified each issue reached 0.75.

| Attribute | Alarm on the CPU | Starting limit |
|---|---|---|
| Face | AuraFace cosine to the master, median and worst tenth | 0.30 is its same-person line. Aim for 0.50 (guess) |
| Hair, clothes, creature, prop, place | DreamSim distance on masked crops, same view | Set from accepted takes |
| Colour | Median CIELAB, against the first shot in the same light | Delta E 5 (guess) |
| Height | Box ratio at equal depth, against the draft | 5% (guess) |
| Twins | Two faces in one frame matching one master | None |
| Side | Crop against the sheet, then the mirrored sheet | Mirrored must lose |

Face models want 112 px. At 720p a figure filling 90% of the frame has a head of 86 px, and at 40%, 38 px. Log faces under 60 px as not visible (guess).

| Weights on GitHub | Licence | Size | Notes |
|---|---|---|---|
| AuraFace R100 | Apache 2.0 | 261 MB | 99.65% on LFW, onnxruntime only |
| HyperFace IR-50 | MIT | 174 MB | Trained on synthetic faces, 98.27% |
| MediaPipe BlazeFace, Face Mesh | Apache 2.0 | 3 MB | BlazeFace's six points do not fit AuraFace. Take the five from Face Mesh |
| dlib encoder | CC0 | 22 MB | Its 68-point file bars commercial use |
| DreamSim with DINOv2 | MIT, Apache 2.0 | 323 MB | Needs torch. Holds the DINOv2 weights |
| OpenCLIP ViT-B/32 | MIT | 605 MB | Needs torch |

InsightFace buffalo_l and AdaFace weights are for research use only.

## Keeping the grey light out

- Write each shot's light as side, contrast and colour, and name the place plate as its source.
- Muse adds fill to dark scenes. Lock those with a realistic keyframe of the person already lit in the place [doc].
- For a swap, first relight the reference to the shot's light, sharpness and distance with an image model [doc].
- Check: share of frame pixels within Delta E 5 of the sheet's grey, and left against right cheek brightness [infer].

## People, likeness and refusals

- Build every face from features and age. No names, no "looks like", no photo of a real person without written consent (see note 09).
- Muse blocks A-list celebrities, national politicians and iconic characters. Google blocks some recognisable people, and minors in Europe [doc].
- Invented faces can still be refused. Across 2,963 user jobs, reference jobs were refused at 52% on Wan 3.0, 20% on MiniMax H3 and 0.8% on Kling 4 [test, uncontrolled].
- Reject any version that lightens, slims or makes the person younger.

## Prompt templates

Built from the rules above. None has been run.

```
FIELD = Flat uniform grey #8a8a8a edge to edge. Even light from all sides. The subject touches nothing.
SKIN  = Matte natural skin: pores, fine hairs, uneven tone. Real fabric weave.

FACE      Front portrait of one invented adult: [age, skin tone, face shape, brows, eyes, nose, lips],
          hair [colour, length, parting], [marks with side]. Whole head and hair, eyes level with
          the lens, mouth closed. {SKIN} {FIELD}
VIEW      Image 1 is the master. Same person, [three-quarter to their own left | smiling with teeth].
          Change only the head. Keep [three features], age, hairline, skin texture. {FIELD}
BODY      Image 1 is the person. Image 2 is a layout: pose, proportions, camera only. Full length,
          [front | back], [height] cm, head one [7.5]th of height, empty hands, feet visible.
          Wearing [garment: colour, fabric, closure, length]. [Watch on own left wrist.] {SKIN} {FIELD}
HANDS     The same person's hands, backs then palms. [Nails, rings, scars with side.] {SKIN} {FIELD}
CREATURE  One [animal], [age], [height] cm at the shoulder, [n] legs, [n] toes per foot, [horns, tail,
          markings with side]. Side view, standing. Dry, matte, worn [hide]. {FIELD}
          Then edits: head close-up, mouth closed; same angle, mouth open.
PROP      One [object], [H x W x D] cm, [materials, wear], lettering "[exact text]" on the [face].
          Front, side, back, top at one scale, close-up of [detail]. {FIELD}
PLACE     Deserted [room | street | building | landscape] from [point], camera [height] m, three-quarter
          view. [Materials, sizes, wear. Windows and doors by wall.] Sun from [side], [height].
REVERSE   Image 1 is the master plate. Same place and hour, looking back. In view: [list].
HOUR      Image 1 is the master plate. Change only the light: [hour, sun side, sky, lamps].
SIZE      Images 1 and 2 on one ground line: [A] [h] cm, [B] [h] cm. [A]'s [part] is level with
          [B]'s [part]. {FIELD}
LOCK      Maya is the woman in @Image1: face, hair, skin. Her clothes and build are in @Image2.
          Dev is the man in @Image3. The brass kettle is @Image4, 20 cm tall.
          The whole film takes place in the kitchen in @Image5. Light and colour come from there
          and from the shot text. Exactly two people, each once per frame. One kettle.
          Maya wears the green kurta in every shot, watch on her own left wrist, frame right when she
          faces us. Maya 165 cm, Dev 183 cm: the top of her head reaches his mouth.
```

## Accept or reject a sheet

Reject on any "no". Numbers are starting guesses.

- One subject, right count of fingers, legs, wheels, buttons?
- Same person as the master (cosine 0.50 front, 0.35 three-quarter)?
- Marks on the correct side in every view?
- Height within 3% of the draft's outline, head share within 5%?
- Grey within Delta E 2 at all edges, no shadow or gradient?
- Matte skin with pores at full size, same age as the master?
- Front and back clothes agree, lettering exact, no labels or watermark?
- Face at least 512 px tall in the master?
- Place empty, horizon level, sun on the draft's side?
- Adult, and not recognisable as anyone?
- Did a cheap 4 second trial on the target model pass and hold the face?

## Not settled

- **Heads on or off, on Muse:** one medium and one wide shot, both crops, four takes each, scored blind and by AuraFace.
- **One sheet or separate files, on Muse:** same pixels, two packings.
- **Where Muse loses detail:** 2, 6, 12 and 20 images, one fixed shot.
- **Grey or white:** one master on both. Count leaked pixels and edge halos.
- **Side wording:** a watch and a scar, three wordings, mirror test.
- **Our real limits:** 50 same-person and 50 different pairs from our own sheets.

## Sources

Read, unless marked.

- Meta, Muse Video 2 prompt guide, https://dev.meta.ai/docs/skills/muse-video-2-guide.md: sheets, roles, relighting. API page, https://dev.meta.ai/docs/muse-video.md: limits, tags, blocks.
- ByteDance, Seedance prompt guides, https://docs.byteplus.com/docs/en/modelark/seedance-2-0-prompt-guide.md and https://docs.byteplus.com/docs/en/modelark/seedance-2-5-prompt-guide.md: close-ups, order, subject counts, texture fault.
- Runware, Seedance 2.6, https://runware.ai/docs/models/bytedance-seedance-2-6/guides/multimodal-references.md, and Kling elements, https://runware.ai/docs/models/klingai-image-4-0/guides/elements.md.
- ComfyUI node docs (machine-written), https://github.com/Comfy-Org/docs: limits for Kling 4.0, GPT Image 2.6, Seedream, FLUX 3.1.
- Google cookbook, 24 Dec 2026, https://github.com/google-gemini/cookbook: Omni and Nano Banana 3.
- MiniMax H3, Oct 2026, https://github.com/MiniMax-AI/MiniMax-H3: token size, labels, limits.
- Black Forest Labs skills, Aug 2026, https://github.com/black-forest-labs/skills: wording.
- One face or three, 17 Dec 2026, https://higgsfield.ai/@ricardopujol/blogs/one-face-or-three-i-tested-two-character-sheets-on-the-same-red-carpet.
- Higgsfield film guide, 16 Dec 2026, https://higgsfield.ai/guides/muse-video-film: white casting cards.
- Production notes, Nov 2026, https://github.com/OSideMedia/higgsfield-ai-prompt-skill: grey field, drift order, scale, creatures.
- Six-panel pipeline, June 2026, https://github.com/Gregory-Esman/ai-film-pipeline.
- MultiBanana, CVPR 2026, https://github.com/matsuolab/multibanana: scores by reference count.
- UEC-Bench, Nov 2026, https://arxiv.org/pdf/2611.39393. EntityBench, https://github.com/Catherine-R-He/EntityBench.
- RefVid, 17 and 24 Dec 2026, https://refvid.com/research/ai-video-model-benchmark and https://refvid.com/research/ai-video-generation-failed.
- OpenAI image evaluation, https://github.com/openai/openai-cookbook: limits per metric.
- Weights: https://github.com/yakhyo/auraface-onnx, https://github.com/yakhyo/hyperface-onnx, https://github.com/yakhyo/uniface, https://github.com/ageitgey/face_recognition_models, https://github.com/ssundaram21/dreamsim, https://github.com/mlfoundations/open_clip.
