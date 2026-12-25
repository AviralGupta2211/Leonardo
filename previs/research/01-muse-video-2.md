# Muse Video 2.0 and Muse Image 2.0 as the final renderer

25 December 2026. Labels: **[doc]** Meta documents it. **[host]** Higgsfield says it, and it sells access. **[infer]** our conclusion, untested.

**Read this first.** Meta's own prompt guide and API page were read, and they carry most of this file. The shared page-reading budget then ran out, so the independent reviews listed at the end were found but not opened. This file therefore holds almost no independent test evidence. Pages were read through a summarising tool, so check any exact string against the source before hard-coding it.

## What to do

1. **Send the draft clip, prepared as previs.** Meta documents this use, so the tutorial's advice never to send it is wrong as a general rule [doc].
2. **Export drafts in pieces of 4 to 10 whole seconds, each ending on a cut.** The model follows a draft closely at first, then drifts, timing first [doc].
3. **Hold each draft shot 3 s or longer.** Quicker cuts, above all early ones, are often skipped [doc].
4. **Give each subject one flat colour and map every colour to a name in the prompt.** The model cannot know what a capsule stands for [doc].
5. **Put a visible front on every figure (nose or arrow).** Plain shapes do not show which way they face [doc].
6. **Compile two prompt forms.** With a draft attached: short, no camera or timing words, because text can override the clip [doc]. Without one: the full timed shot list.
7. **Keep Blender, render, mannequin and placeholder out of prompts, and state what is wanted.** Meta says those words give dummy-like people from layout images, and naming an unwanted thing can summon it [doc]. We extend the ban to clips [infer].
8. **Render drafts at an exact output size, 24 fps, no rotation flag.** The API accepts nothing else [doc].
9. **Repair one shot by cutting it out, redoing it alone and splicing.** An edit renders the whole clip and its sound again [doc, infer].
10. **On Higgsfield, build long films from separate generations, not from extend.** Its Extend tab takes no sheets, so identity has nothing to hold it [host, infer].
11. **Budget two to four takes per piece and let the checker choose.** Results vary between runs [doc].
12. **Finish sound in post.** A no-music instruction is sometimes ignored, and extension can lose melody and tempo [doc].

## Limits and formats

| Item | Value |
|---|---|
| Model | `muse-video-2.0`, 16 December 2026 [doc] |
| Length | 4 to 30 s, whole seconds [doc] |
| Output | 720p only, 24 fps, H.264 MP4, AAC sound [doc] |
| Sizes | 21:9 1680x720, 16:9 1280x720, 9:16 720x1280, 4:3 960x720, 3:4 720x960, 1:1 720x720 [doc] |
| References | 20 images, 5 videos, 5 audio clips [doc] |
| Input video | MP4 or MOV, an exact output size, exactly 24 fps, 4 s or more each, 30 s in total [doc] |
| Input audio | 128 MiB in total, WAV preferred [doc] |
| Prompt | 32,000 characters [host]; Meta states no maximum |
| Price | Meta API: $0.08 per second, input video seconds included [doc]. Higgsfield: 1 credit per second, a promotion that ended 22 December, so check the price again [host] |
| Time | 1 to 4 minutes per job [doc] |

21:9 is a true 2.333:1. For 2.39:1, crop to 1680x702 (H.264 needs an even height).

**Not published, as far as I could find:** a model card, a paper, architecture, speech languages, or a limitations section. The nearest hint is Meta's July post: the first Muse Video shares a pretraining base with Muse Image, and its weak points were audio sync and fast physical motion. **Watermark:** the launch post says outputs carry Content Seal, an invisible mark, and does not mention C2PA. The API page names no watermark, so API and Higgsfield output is unconfirmed.

## References

- Tags are `@Image1`, `@Video1`, `@Audio1`: case-sensitive, numbered from 1 per type in attach order [doc]. Higgsfield pages write `@Image 1`, and one template shows `<<<image_1>>>`. Take the spelling from the tool.
- Order sets the number only. Meta gives no priority by position.
- Tie a name to a tag once ("Maya from @Image1"), then use the name [doc].
- An image usually beats contradictory text, and a keyframe can beat a sheet. Fix the image, not the sentence [doc].

| Reference | Controls | Watch |
|---|---|---|
| Character sheet: front, side, back, face close-up | Identity, clothes, art style. One sheet counts as one image | All panels must agree |
| Prop sheet: front, side, back, top, detail | Shape and graphics, which props lose first | Name each held prop and give its size |
| Place image | Setting | Say the whole scene happens there, or it can appear as a poster |
| Keyframe | First, middle, last or shot-opening frame | State its role |
| Layout image | Blocking | Call it a layout and ask for photorealism. Better: turn it into a photoreal still first |
| Video | Camera, positions, timing, motion, or the clip to edit | State which |
| Audio | A voice, or a soundtrack to copy | Bind it to a speaker and a line |

**How many:** about 10 or fewer distinct subjects when detail matters. Above about 12 people, faces and accessories change more often; around 15, people go missing or double [doc].

**Head and body split:** Meta recommends front, side and back views plus a face close-up, and has no rule for headless bodies. The tutorial's claim is unproven, not refuted. Avoid grey-background sheets beside a layout image, which weakens identity [doc].

## The draft as a video reference

Meta names three styles: an empty set (camera path only), simple shapes in one colour per subject (camera, positions and timing), and posed figures (fights, dance, prop handling). Ours is the second.

- State what `@Video1` is for, what each shape becomes, then spend the words on what the draft cannot show: faces, materials, light, dialogue, sound.
- Describe the action exactly as the draft shows it.
- Anything that must persist between pieces needs a reference image, or each piece redesigns it.
- Do not split a continuous shot. The join will jump.
- For edits from a source clip, Higgsfield advises under about 1,500 characters. Use that as the target here too [infer].
- Remove burned-in shot names and timecode [infer].

Meta gives no sentence that guarantees the flat look will not leak. For draft clips its only fix is the mapping. Repeated requests for photorealism and the word bans come from its advice on layout images; use them too [infer].

**Grouping rule for the compiler [infer]:** add shots to a piece until the next would pass 10 s. Pieces must be whole seconds and at least 4 s. Eight equal shots of 3.75 s become four pieces of two, 8 s each, trimmed. Shots of 3 to 5 s can fit three pieces of 3, 3 and 2.

## Multi-shot prompts and timing

| Source | Says |
|---|---|
| Meta guide | Prompted times are guidance. Past about 20 s, split. Quick-cut stories: about 16 shots at most, about 1.5 s each |
| Higgsfield | Within one shot, time codes hold to about half a second over 30 s. 3 to 6 shots for 15 s, up to 17 for 30 s |

Both allow many shots. On reliability I trust Meta, since it is the maker admitting a limit: longer takes drop shots, add cuts and reorder events. So eight shots in one 30 s generation is allowed, but not the reliable route.

Half a second is 12 frames, or 13% of a 3.75 s shot. The checker needs at least that tolerance for cuts made by the model.

**Frame-exact cuts come from us.** One generation per shot at the 4 s minimum costs 32 s for eight shots of 3.75 s, against 30 s for one take. That buys exact cuts and cheap repair, and loses shared light and voice between shots [infer].

**Wording**
- Write action as a short, ordered chain of verbs. Too many and the model invents or drops some [host].
- Physical facts over quality words. Higgsfield lists cinematic, film grain and 50mm lens as wording that looks plastic, yet says elsewhere that the model understands lenses. Carry the lens in the draft or a keyframe; in text, give the visible effect as well as the number [infer].
- For an unbroken take, ask for one continuous shot with no cuts, then check: clips of 20 s or more can add one [doc].
- For on-screen text, quote the exact words and name the surface [doc]. To keep text out, describe plain, unmarked surfaces rather than listing what to avoid [infer].

Higgsfield advises giving each person a fixed side of the frame. I found nothing measured on left and right or on counts, so fix both in the draft and let the checker test them.

## The three modes

| Mode | Takes | Use for |
|---|---|---|
| generate | Prompt and all reference types | New pieces, following a draft |
| video_edit | One clip of 4 s or more, plus 20 images | Recolour, restyle, swap an object or person |
| video_extend | One clip of 4 s or more | The next segment, or a new ending |

**Edit.** Length and shape come from the request, not the source. Stacking demands to preserve everything can return an unchanged copy, so state the change plainly. With a clip and an image together, say it is a restyle and not a continuation. For hard swaps, fix one frame with an image model first and attach it [doc].

**Extend** returns only the new part. Each pass encodes again, so colour and sound drift; fewer, longer extensions drift less. Meta wants sheets on every pass, which its API allows and Higgsfield's Extend tab does not [doc, host].

**Fixing one shot of a finished 30 s film [infer from doc]**
1. Cut the shot out on its exact frames. Under 4 s, pad with held frames. Stop before the next cut, since one frame of the next shot can trigger an extra cut.
2. Mostly right: video_edit with one plain change. Staging wrong: generate again from its draft piece and the same sheets.
3. Make two takes, score, trim to the exact frame count, convert to BT.709 and splice.
4. Lay the film's original sound back over the join.

On Meta's API, editing the whole film bills 60 s ($4.80). A 4 s shot bills 8 s ($0.64).

**A broken ending:** keep the good opening, cut at a pause in the sound, regenerate the rest as an extension, and keep it only if clearly better [doc].

## Speech

- Quote each line once and name the speaker. People may talk unprompted unless told not to [doc].
- Voice reference: 10 to 12 s of one clean voice, bound to a speaker and an exact line. Leave out voice adjectives, which override the clip [doc].
- Reuse the same voice clip in every generation where that person speaks [doc].
- Similar voices merge. Make one speaker per clip, or swap the order of the two audio references [doc].
- Off-screen speech can land on the visible person's lips [doc].
- For sync, list lines with start and end times [doc].
- **Hindi and Hinglish:** no list of languages found. Higgsfield says the prompt's language sets the video's language. Treat both as unproven until tested.

## Other failures and fixes

| Symptom | Fix |
|---|---|
| Dark scene gains fill light | Lock the look with a photoreal keyframe [doc] |
| Fast action: faces and bodies drift | Short shots, name held props, restate the state at each shot start [doc] |
| Gap or click at a join | Fill with the last few ms reversed, 10 ms crossfade [doc] |

Higgsfield's two pages disagree on action: its guide says stress tests held up, its blog admits trouble with action and objects. Trust the admission.

## Moderation

Blocked: A-list celebrities, national politicians, iconic studio characters, sexual content with minors, sexual or humiliating content of real people, deceptive realism, instructions for harm. Prompt, references and output are judged together, so the same request can pass once and fail later. A refused image returns 400 at once; a blocked output returns `content_policy_violation`, not retryable [doc]. I found no stated rule on ordinary children, film violence or brands.

## Muse Image 2.0

1K or 2K, no 4K. One image to edit, or 2 to 10 to combine. Ratios include 16:9 and 21:9. One to four results per run [host]. $0.01 per image on Meta's API [doc]. Name the light, style and idea; short prompts look flat and ad-like [host]. Meta's Muse Image page was not read.

## Commercial use

Licence terms were not read; the rights agent should start from the three Meta links below. Facts that bear on delivery: Meta offers the model inside its own advertising tools, output may be watermarked, Meta's API keeps finished files for 30 days, and zero data retention does not cover this model [doc].

## Prompt skeletons

Built from the rules above. None has been run.

**1. A 30 s film from sheets, no draft attached**

```
Maya from @Image1. Dev from @Image2. The brass kettle from @Image3, 20 cm tall.
The whole film takes place in the kitchen in @Image4.
Live-action footage. Window light from frame left, right side of faces about two
stops darker. Muted green walls, warm skin, visible pores and loose hairs.
Eight shots, hard cuts at these times.

Shot 1, 0-4 s: wide, camera 1.2 m high, still. Maya stands frame left facing right.
She lifts the kettle, turns, sets it down. Ends: her hand on the lid.
Shot 2, 4-8 s: close on Maya, long lens, wall soft behind her. She looks up,
then smiles. Ends: eyes on Dev, off frame right.
[Shots 3 to 8: time, framing, height, move, one action chain, end state]

Speech, 9.2-11.4 s: Maya says, in Hindi, "[exact line]"
Sound: kettle hiss, spoon on steel, street outside. No music.
```

**1b. The same film as draft-led pieces (recommended)**

```
@Video1 sets the camera, positions and timing. The red capsule is Maya from
@Image1. The blue capsule is Dev from @Image2. The yellow box is the brass kettle
from @Image3. The whole scene takes place in the kitchen in @Image4.
Photorealistic live-action footage. [Light, palette, materials.]
Maya lifts the kettle, turns, sets it down. [Expressions.]
Maya says, in Hindi, "[exact line]"  Sound: [list].
```

**2. One-shot repair with video_edit**

```
Edit @Video1, do not continue it. Replace the blue mug in Maya's right hand with
the brass tumbler from @Image2: brushed brass, 12 cm tall, lit from frame left.
Maya is the woman from @Image1.
Keep @Video1's original audio unchanged.
```

The last line is one of eight fixed audio-copy sentences in Meta's guide. It must stand alone at the end.

**3. Face sheet for Muse Image, 16:9, 2K**

```
Casting photographs of one person on one sheet, plain off-white wall.
Top row, five head-and-shoulders views at the same distance, eyes level with the
lens: front, three-quarter left, left profile, three-quarter right, back of head.
Bottom row, three close-ups: neutral, smiling, mouth open mid-word.
[Age, skin tone, face shape, brows, nose, lips, hair, marks.] Plain crew neck.
One large soft window from camera left, neutral white balance. Long portrait lens,
whole head sharp. Real skin: pores, uneven tone, stray hairs.
```

## Not settled

| Question | Cheapest test |
|---|---|
| Do draft colours leak? | One 5 s draft, sheets, two takes with the mapping and two without. Count frames holding flat draft colours |
| One 30 s take, three pieces, or eight single shots? | Same spec three ways. Measure cut times, dropped shots, colour shift at joins |
| Do lens numbers work in text? | Same 4 s shot at 24 mm, at 85 mm, and by effect only. Measure face size against background |
| Hindi and Hinglish | Three 5 s clips: Devanagari, Roman, mixed. A Hindi speaker scores them |
| Headless bodies and separate heads? | One 5 s shot with each sheet type, compared with face matching |
| How much does an edit change elsewhere? | One edit on a 10 s clip. Compare areas that should not move |
| Higgsfield's tag spelling, draft size rules, billing of input seconds, sheets in extend | Read the tool schema and cost estimate. Free |

## Sources

Read:
- Video generation prompting: best practices, Meta. https://dev.meta.ai/docs/skills/muse-video-2-guide.md. Previs, sheets, cuts, edit, extend, voices.
- Video generation with Muse Video 2, Meta. https://dev.meta.ai/docs/muse-video. Limits, sizes, errors, moderation, retention.
- Introducing Muse Video 2 and Muse Image 2, Meta research, 16 December 2026. https://research.meta.ai/blog/muse-video2-and-image2. Prices, 3D render to film as a shown use.
- Launch post, Meta newsroom, 16 December 2026. https://about.fb.com/news/2026/12/introducing-muse-image-2-muse-video-2-new-ai-features/. Content Seal, ad tools.
- Introducing Muse Image and Muse Video, Meta, 7 July 2026. https://ai.meta.com/blog/introducing-muse-image-muse-video-msl/. Shared base, early weak points.
- Muse 2 on Higgsfield. https://higgsfield.ai/blog/muse-2-0-on-higgsfield. Shot counts, half-second claim, wording, weaknesses, promotion.
- How do I use Muse, Higgsfield help. https://higgsfield.ai/help-center/ai-models/how-do-i-use-muse. Tabs and inputs.
- Muse Video 2 guide, Higgsfield. https://higgsfield.ai/guides/muse-video-2. Example prompts, host's own comparison.
- The Muse Video 2 prompt guide, community post, 18 December 2026. https://higgsfield.ai/@kentdhani/blogs/the-muse-video-2-prompt-guide. About 10 s works best.

Found but not opened, in reading order:
- https://github.com/zenkovski/blockout-to-film (grey Blender scenes to finished shots)
- https://ai-game.dev/blog/meta-muse-video-2-previs-to-cutscene
- https://higgsfield.ai/@okihiro/blogs/muse-video-2-on-higgsfield-strong-image-quality-and-speed-weak-layout-control-tested-with-tv-show-parodies (its title reports weak layout control)
- https://www.bottlerocketcontent.com/joey-muse-video-2-test-realism-native-audio-continuity-limits/
- https://imagera.ai/blog/muse-video-2-review-2026
- https://runware.ai/docs/models/meta-muse-video-2/guides/editing-video
- https://runware.ai/docs/models/meta-muse-image-2/guides/prompting
- https://dev.meta.ai/docs/muse-image
- Rights: https://dev.meta.ai/legal/terms-of-service, https://dev.meta.ai/help/policies-and-privacy/output-copyright, https://dev.meta.ai/legal/geographic-use-policy
