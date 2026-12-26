# Video models and how exactly a 3D draft can steer them

Checked 25 December 2026. Labels: **D** documented by the maker or a host, **M** measured, **C** claimed by a practitioner, **I** my inference. Numbers such as 01 or 03 point to the sibling files in this folder.

## What to do

1. **Export a second "reference cut" of every draft**: plain shapes, grey places, one flat colour per subject close to its real colour, a face block on each head, no labels, grids, path lines or camera cones. ByteDance, Kling and Meta all document such clips, and ByteDance says overlays interfere (D).
2. **For moving shots, send that clip with photoreal stills, sheets and timed text.** It is the only set-up I found measured for placement, camera and timing together (M).
3. **Open the prompt with roles**: the clip sets position, size, facing, camera and timing, never appearance; images set looks; text sets action and speech. The benchmark below and the makers' guides both work this way (M, D).
4. **Print a colour key** such as "red figure = Image 1", because models swap people: 12 of 62 multi-person scenes in one audit (M).
5. **Compile each request for one mode, pinned stills or references**, because Seedance 2.6, Kling 4.0, Wan 3.0, MiniMax H3 and Gemini Omni Flash 1.2 refuse both together (D).
6. **Keep the draft crude.** Boxes and untextured 3D scored alike in a small test (M), and jointed limbs gave stiff people (C, 08).
7. **Use first and last stills for locked-off shots and slow pushes.** Two stills define that path, and no draft seconds are billed (I).
8. **Overlay every still at 50% on its draft frame before animating it.** The video model animates a wrong still faithfully (C).
9. **Generate by scene, at most 30 seconds, at least 3 seconds a shot.** Identity and sound carry, and a failure costs one scene (I; the 3 seconds is Meta's figure, 01).
10. **Set checker limits from published results.** The best systems overlap the draft's subject boxes by 0.44 to 0.52, so a limit of 0.8 would fail everything (M).
11. **Count draft seconds in the budget.** A clip as long as the shot makes Seedance 2.6 cost 2.4 times as much (D).

## Which model follows a draft best

No public arena ranks this. Artificial Analysis has boards for text, image and editing only. The one measurement I found is PROWBench (October 2026): 40 clips of 5 seconds, each steered by a first still, a crude 3D clip and timed text.

| System | Box overlap | Centre error | Timing and logic | Camera error |
|---|---|---|---|---|
| LynnReal-Omni, research model, best | 0.518 | 0.036 | 0.832 | 0.100 |
| MiniMax H3 | 0.494 | 0.038 | 0.738 | 0.133 |
| Cosmos-Transfer2.5, depth and segmentation | 0.451 | 0.061 | 0.560 | 0.177 |
| Seedance 2.5 | 0.436 | 0.043 | 0.817 | 0.148 |
| Four models told only the camera | 0.303-0.351 | 0.055-0.073 | 0.569-0.794 | 0.133-0.356 |

The camera estimator itself errs by 1.1 to 2.7 degrees on clean renders, so our checker should ignore rotation differences under about 3 degrees (I).

My order for our use:

1. **Seedance 2.6.** Widest inputs. The clay method is documented for 2.5, and 2.5 clearly beat Kling 4.0 at following a 30-second, 14-cut Blender render (C). I found no measurement of 2.6 itself.
2. **MiniMax H3.** Placed subjects tighter than Seedance 2.5. A 10-second shot with a 10-second draft costs about $2.10 at 768p, against $6.10 on Seedance 2.6 at 720p (host prices). Limits: 15 seconds, and it is the model that swapped people.
3. **Muse Video 2.0.** Meta's guide supports a previs clip: one flat colour per subject, each mapped to a name, pieces up to 10 seconds (D, 01). Cheapest for first passes.
4. **Kling 4.0.** Best for stills pinned to exact times. It documents white-model and depth clips, yet one tester found it "doesn't seem to read the Blender sequence" as well (C). That is one test, so retest.
5. **Wan 3.0 and MAGI-2.** Both take video references, but I found no advice on drafts. Wan's 30 seconds cover clip and film together, so a 15-second draft leaves 15 seconds of film (D).
6. **FLUX 3, Grok 1.5, Luma Ray3.2, Kling 4.5 Preview.** Stills only, as far as I could read.

## Model table

Elo is Artificial Analysis, with audio, read 24 and 25 December 2026. Margins are 8 to 15 points, and a 50-point gap means about 57 wins in 100. Price is their list price per minute, at 1080p where offered (Muse 720p, H3 768p).

| Model | Stills pinned in time | References: images, videos, audio | Draft clip | Length, size, rate | Elo: text, image, edit | $ per min |
|---|---|---|---|---|---|---|
| Seedance 2.6 | first, last | 30, 10 (30.2 s in all), 10 | clay, per 2.5 guide | 4-30 s, 720p-4K, 24 fps | 1238, 1217, 1218 | 37.32 |
| Seedance 2.6 Flash | first, last | yes, limits not read | not read | 4-30 s, to 4K | not listed | not read |
| Seedance 2.5 | first, last | 30, 10, 10 (Flash 10, 5, 5) | clay, coarse or fine | to 30 s, 480p-1080p seen | 1152, 1158, 1168 | 34.12 |
| Kling 4.0 | 10, any time | 10, 5 (30 s in all), 3 voices | white model, depth | 3-30 s, 720p-4K | 1143, 1134, none | 12.60 |
| Kling 4.5 Preview | first, last | not documented | not documented | 3-45 s, 480p draft or 1080p | 1269, 1246, none | 14.76 |
| Muse Video 2.0 | see 01 | 20, 5, 5 | previs clip, to 10 s | 4-30 s, 720p | 1262, 1185, 1256 | 4.80 |
| MAGI-2 | first, last | 10, 5, 5 | not documented | to 30 s, 1080p, 25 fps | 1149, 1156, none | 4.80 |
| Wan 3.0 | first, last | 10, 5, 5 | not documented | 2-30 s, 480p-1080p, 30 fps | 1168, 1107, 1218 | 12.00 |
| FLUX 3 Video | 10, any time | none, but continues a clip | no | 5-20 s, 720p upsampled to 4K | 1135, 1068, none | 14.40 |
| Gemini Omni Flash 1.2 | first, last | 10, 3, none | 1.1 capped clips at 3 s | 3-15 s, 10 s with references, 360p-4K | 1149, 1082, 1178 | 6.26 |
| MiniMax H3 | first, last | 9, 3, 3 (15 s in all) | measured, see above | 4-15 s, 768p or 1440p | 1162, 1131, 1155 | 4.80 |
| Grok Video 1.5 | first, last | 14, none, 3 preset voices | no | 1-15 s, 1080p, 720p with references | 1049, 1041, none | 15.00 |
| Runway Aleph 2.0 | one edited frame | edits one clip, cuts included | not mentioned | to 30 s, 1080p | none, none, 1015 | 16.80 |
| Luma Ray3.2 | 16 | none mentioned | not mentioned | to 20 s, 1080p, HDR | not listed | not read |
| Veo 3.1 | not checked | not checked | not checked | not checked | 962, 948, none | 24.00 |

- No page I read offers a numeric camera path or a motion brush. The camera comes from words, stills or a clip.
- All make sound with the picture, except that the Runway and Luma pages do not say.
- Grok 1.5 is the only one I read that mixes pinned stills and image references.
- Wan 3.0's weights are not public. A check dated 16 December found no official files, although its repository carries an Apache 2.0 licence. Wan 2.1 and 2.2 are open.
- Only the smaller MAGI-2 Preview is open: Apache 2.0, text or one still in, 10 seconds, eight NVIDIA Hopper GPUs in its guide.
- Veo 3.1 ranks 36th of 45 for text, and one tracker's title says its preview was retired on 22 October 2026, so I did not check its inputs.
- Runway's site lists Gen-4.5 as its generator. I read only the Aleph page.

## Is "never send the draft" true?

Not as a general rule. Three makers document it, and it has been measured. The warning still has a real cause:

| What goes wrong | Evidence | Fix |
|---|---|---|
| Boxes, outlines or flat colours stay visible | Seen "sometimes", no rate (M). A draft colour that contradicts the prompt survived in 27 to 42% of checks (03) | Colours near the real ones, finished surfaces described in full, stills attached |
| Stiff limbs | Block arms were copied until deleted (C) | No limbs, action in the text |
| Swapped people | 12 of 62 scenes on H3 (M) | Colour key, one sheet per person |
| Wrong facing | Seen when no look reference was given (M) | Face block, explained in the prompt |
| Set edges improvised | Five-shot café scene on Seedance 2.5 (C) | One empty plate per camera direction |
| Key gesture 0.5 to 1 s late | Same scene (C) | Leave room after it and retime in the edit (I) |

In that scene the cut times held, geography held once it was written out, and the camera came back close but not exact (C).

## Writing the prompt

```text
Video 1 sets camera path, positions, sizes, facing and cut times. It never sets appearance.
Key: red figure = Image 1, the courier. Blue figure = Image 2, the driver. The face block shows where each looks.
Look: Images 3 to 5 are the finished shots in order. Every surface is real material.
0-4 s: framing, lens, action, end state, sound. Hard cut.
4-8 s: ...
Sound: room tone and action only, no music.
```

Text must agree with the clip (D). Compile both from the same scene so they cannot differ.

What the makers ask for (D):

- **ByteDance:** a numbered job for every asset, then whole-second ranges with no gaps. Describe the finished picture in full even with a clay clip.
- **Kling:** asset roles, overall look, timed events, then audio. Avoid abstract words and negatives. "Edit" and "Reference" before a clip start different tasks.
- **Google (1.1 guide):** ask for one continuous shot or it may cut. Use timecodes in brackets.
- **Black Forest Labs:** name the style, label each shot, mark hard cuts, put speech in quotes.
- **Alibaba:** switch prompt rewriting off when you need repeatable runs.
- **Sand AI:** long structured captions for the open version, timed shots for the hosted one.

## Four routes from draft to shot

| Route | What it fixes | What stays open | Use when |
|---|---|---|---|
| A. Text spec and sheets | Cut times, lens, action, speech | Composition and path are guessed | Faces matter more than staging |
| B. Draft as video reference | Placement, camera and timing at once | Overlap is about half, fine motion is invented, draft seconds are billed | Camera or staging moves |
| C. Photoreal first and last stills | Exact composition at those moments | The path between them, and sheets on most models | The camera travels little |
| D. Depth, pose or edges on an open model | Shape in every frame (I) | Set-up work, shorter clips, lower-ranked picture | The film must match closely, as in plates, or volume is high |

**B and C combine.** Seedance refuses pinned stills beside a clip, but accepts the same stills as image references, with the line "Use Images 1 to 7 in order as keyframes." ByteDance's coarse-clay example pairs one clay clip with keyframe images (D). fal's published pipeline does the same with one still per shot: over 200 candidates, 33 kept, 132 clips (C).

**Making the stills.** Crop style references to the film's ratio, because 16:9 ones overrode a 2.39:1 frame. Make each shot's first frame show every key element (C).

**D is not automatically tighter.** Cosmos-Transfer2.5 on depth scored below MiniMax H3 reading a crude clip (M). For D, start with H3's open weights and its ControlNet in ComfyUI: edges, lines, depth and pose, 5 to 15 seconds at 24 fps (D). Our scenes can render exact depth, so no estimator is needed (I). Read the licence first: one note's title says the US and EU are excluded. GPU memory is not stated on the pages I read. LTX 2.3 with a render-to-real add-on is the lighter choice, and fal hosts it, so no GPU rental is needed.

## Which route for which shot

This is my judgement from the evidence above, not a published test (I).

| Shot | First choice | Reason | Fallback |
|---|---|---|---|
| Locked-off | C, first still only, on Kling 4.5 Preview or Seedance 2.6 | The still is the shot, and these two lead the image board | A |
| Slow push | C, first and last still, same models | Two stills define a straight move | B |
| Fast move | B with stills, on Seedance 2.6, then H3 | Two stills cannot describe a whip or an orbit | D |
| Crowd or destruction | B for camera and main masses only, up to 10 s | Detailed debris would be copied, and people get swapped | C with timed stills on Kling 4.0 |
| Dialogue close-up | A with head sheet and voice clip | A box head carries no expression | C with a first still |
| Continuous long take | B in one pass up to 30 s, a still every 4 to 5 s | Chained clips lose the look | Kling 4.0 with timed stills; it handled seven over 30 s (C) |

## Joining shots

**Default:** one multi-shot generation per scene (same place, light and cast), separate generations between scenes and for problem shots, hard cuts at the draft's times.

- One pass is realistic. ByteDance's example runs nine timed segments in 30 seconds (D), and the café scene kept five shots in 26 seconds (C). A 14-cut, 30-second test had errors on both models (C). So the tutorial's eight shots in 30 seconds is plausible, near the upper end.
- One pass is costly to fix. The café scene took 33 full-length drafts (C), because one flaw re-rolls every shot.
- Make a shot separately when it needs another route, carries the story, or runs under 4 seconds, Seedance's shortest take. Add a second of handles and trim (C).
- Before re-rolling a good scene, edit the bad shot or cut in a replacement (I).

What to carry across a join:

- **Identity:** the same sheets, order and names in every request, never the last frame alone (I). When extending, Seedance sees only the last 30.2 seconds (D), so attach the sheets again.
- **Light:** one plate per camera direction, and sheets lit like the scene, because flat grey sheets made faces drift (C). Seedance can copy light direction from the draft (D), so light the draft. Match the grade with the style file.
- **Sound:** keep generated speech and action sound, ask for no music, reuse one voice clip. Then lay one room tone and one score across the cuts. fal also adds effects and music after cutting (C).
- **Format:** one model per scene. Output rates differ: Seedance 24, MAGI-2 25, Wan 30 fps (D). Convert to 24 before cutting.

## Not settled

Costs are Higgsfield credits as quoted in our project notes on 25 December.

1. Does a draft clip beat text alone on our scenes? One 10-second shot both ways on Muse Video 2.0 and Seedance 2.6 Flash: 50 credits.
2. Grey, coloured or depth draft? Two more Flash runs: 30.
3. Does Kling 4.0 read depth better than a white model? Two 10-second runs: 75.
4. Eight shots in one pass, or eight separate 4-second shots? Muse Video 2.0: 62.
5. Does Higgsfield bill draft seconds? Ask for a quote with a clip attached, free. If so, tests 1 to 4 rise from 217 to as much as 347 credits, above the 300 approved.
6. Does Higgsfield allow pinned stills with references, and does Kling 4.5 Preview take references there? Read the input lists, free.
7. How does H3 do on our scenes? I have no Higgsfield price. Get a quote, then one 10-second run.
8. Does following hold past 5 seconds? Score the 30-second pass from test 4 in 5-second windows, free.
9. arena.ai refused the page reader, and a search showed no VBench-2.0 table for these models, so neither is used here.

## Sources

- PROWBench, https://arxiv.org/html/2610.02205v1: measured draft following, leaks, swaps (Oct 2026)
- Seedance 2.5 prompt guide, https://docs.byteplus.com/docs/en/modelark/seedance-2-5-prompt-guide.md: clay clips, timing, keyframes
- Seedance 2.6, https://runware.ai/docs/models/bytedance-seedance-2-6: inputs, mode rule, prices
- Seedance 2.6 on fal, https://fal.ai/models/bytedance/seedance-2.6/reference-to-video/llms.txt: clip limits, extension
- Kling 4.0 user guide, https://kling.ai/quickstart/kling-4-model-user-guide?lang=en: keyframes, reference limits, prompt order
- Inside Kling 4.0, https://kling.ai/blog/kling-4-ai-video-model?tab=product-features: white-model and depth clips
- Kling 4.5 Preview, https://kling.ai/blog/kling45preview-is-now-live-subscribers-get-early-access: 45 s, draft mode (Dec 2026)
- CometAPI on Kling 4.5, https://www.cometapi.com/what-is-kling-4-5-preview/: first and last frame
- MiniMax H3, https://runware.ai/docs/models/minimax-h3: inputs, prices
- H3 ControlNet, https://docs.comfy.org/tutorials/video/minimax/minimax-h3-fun-controlnet.md: control types
- H3 licence note, https://rits.shanghai.nyu.edu/ai/minimax-ships-h3-weights-with-the-us-and-eu-excluded/: title only, page not read
- Wan 3.0, https://runware.ai/docs/models/alibaba-wan3-0: inputs, shared 30 s, prices
- Wan 3.0 weights, https://wavespeed.ai/blog/video-model-access/is-wan-3-0-open-source/: not public (checked 16 Dec 2026)
- Gemini Omni Flash 1.2, https://runware.ai/docs/models/google-gemini-omni-flash-1-2: inputs, lengths
- Google Omni guide (1.1), https://ai.google.dev/gemini-api/docs/omni.md.txt: prompt advice, 3 s clips
- Veo 3.1 retirement, https://aiengineerguide.com/tools/model-retirements/veo-3-1-generate-preview/: title only
- Grok Video 1.5, https://runware.ai/docs/models/xai-grok-imagine-video-1-5: inputs
- FLUX 3 Video, https://docs.bfl.ai/flux_3/flux3_video: timed keyframes, prompt advice
- MAGI-2, https://www.domoai.app/blog/what-is-magi-2: hosted and open versions (hosted 24 Nov 2026)
- MAGI-2 Preview, https://huggingface.co/sand-ai/MAGI-2-preview: licence, hardware
- Runway Aleph 2.0, https://runway.com/news/introducing-aleph-2-and-edit-studio: editing inputs (21 May 2026)
- Luma Ray3.2, https://lumalabs.ai/news/introducing-ray-3-2: 16 keyframes, 20 s (9 Jun 2026)
- Artificial Analysis, https://artificialanalysis.ai/video/leaderboard/text-to-video, https://artificialanalysis.ai/video/leaderboard/image-to-video, https://artificialanalysis.ai/video/leaderboard/video-editing: Elo, prices
- Blender-first scene, https://higgsfield.ai/@baltao/blogs/block-it-in-blender-first-direct-a-seedance-2-5-scene-from-a-previz: the café scene, 33 drafts
- Kling 4.0 against Seedance 2.5, https://higgsfield.ai/@thomas_lundstrom/blogs/kling-4-0-vs-seedance-2-5-3-tests-every-prompt: 14-cut and seven-still tests (23 Oct 2026)
- fal clay pipeline, https://fal.ai/blog/from-clay-3d-render-to-a-real-action-short-a-3d-to-ai-pipeline-with-total-control: stills, overlay check (Jul 2026)
- Sibling files 01 (Muse Video 2.0), 03 (guiding with 3D) and 08 (drafts in practice)
