# Speech, effects and ambience in films made with video models

25 December 2026. Tags: [doc] the maker or a host documents it. [test] somebody measured it. [own] measured for this note. [calc] arithmetic. [claim] no proof given. [infer] our reasoning. Notes 01 and 07 cover Muse and the checker.

## What to do

1. **Give every sound layer one owner.** Speech and contact sounds may come from the take. Music and room tone are laid afterwards, because each take invents its own and they will not match at a join.
2. **End every prompt with a closed list:** what is heard, then "No music. No subtitles. No narration. No other voices." The model fills any layer you leave out.
3. **Write each line once, in double quotes, beside a visible feature of the speaker.** Age, pace and tone stay outside, because words inside the quotes are spoken.
4. **Reject lines that do not fit their slot.** The limit is 3.2 words per second in English and 3.5 in Hindi. Longer lines get rushed or cut, and very short ones gain invented words.
5. **Count cue times from the shot's own cut, not from the start of the film.** Muse moved cuts by up to 1 s in two short clips and 2.5 s in a 30 s one.
6. **Never join two takes inside a spoken line,** because voice, room and level all change there.
7. **Lay one room-tone bed under every join, even a model's own extension.** The quiet level moved 0.8 to 2.4 dB at three such joins.
8. **Hold a voice with a stored voice or the same clean sample,** never with a description, because each generation is independent.
9. **For Hindi, start with Kling 4.0,** the only model here whose maker lists it. Write Hindi words in Devanagari and English ones in Latin letters until a test says otherwise.
10. **Cut a radio play with the 3D draft:** speech made on the CPU, key effects, one bed. It proves the timing before credits are spent and gives the checker its reference.
11. **Check every take on the CPU** for speech in its slot, right words, stray music, impact frame, lip offset and voice, because clear prompts still fail on these.
12. **Repair from cheapest to dearest:** move an effect, change the voice, lip-sync, redo the sound, then generate again, which also changes the picture. Keep the stems, because a mix does not split back cleanly.

## How each model takes sound

|Model|Speech languages documented|Sound off|Audio references|Known trap|
|---|---|---|---|---|
|Muse Video 2|None|No|5 clips, 128 MiB together; 10 to 12 s per voice|Repeats the sample's words if no line is given; people may talk unasked|
|Seedance 2.6|None for 2.6; eight named for 2.5, not Hindi|Yes|10 clips, 1.8 to 30 s each, 30 s together|Can cut the last word before a language change; 2.5 can add captions|
|Kling 4.0|Chinese, English, Japanese, Korean, Spanish, Portuguese, German, French, Hindi|No|3 stored voices, each from 5 to 30 s; no music or effects; no cloning in Flash|Adds music and subtitles by default; pads short lines|
|Kling 4.5 Preview|Name it in the prompt|Not stated|Not stated|"can" came out as "could" in the host's example|
|MAGI-2|Name it in the prompt|Yes|5 clips, 30 s together|Write the target words; it translates less readily than before|
|Wan 3.0|Prompts in English and Chinese|Yes|5 clips; 15 s each or together, sources differ|Rewrites the prompt by default|
|Gemini Omni Flash 1.2|English evaluated, others untested|No|None; sound in a reference video is ignored|Fills any layer left out|

All rows [doc].

**The files differ too** [own, example clips as saved by ComfyUI]. Seedance 2.6 gives 32 kHz sound, Kling and MAGI-2 44.1, Muse and Omni 48. MAGI-2 runs at 25 fps and gave 5.2 s for 5. Kling and Seedance add one frame. Sound ended anywhere from 72 ms before the picture to 39 ms after. Convert every take to 48 kHz and an exact frame count before joining.

## Wording rules

- **Speaker:** position or clothing first, "the woman in the red shawl, left of frame". One voice at a time; the others listen, mouths closed [doc].
- **Seconds:** `[0.5-3.2s]` for Seedance and Omni, "0.5-3.2 s" elsewhere. Kling also takes a prompt and length per shot [doc].
- **Pause:** an action between two quoted parts, as in the template below. Kling 4.5 performs directions placed between lines [doc]; elsewhere this is [infer].
- **Breath, whisper, accent:** before the quote, as delivery. A Kling 4.0 review got a whisper at full voice [test], so make whispers separately if they matter.
- **Off-screen voice:** introduce it, quote it, say nobody on screen speaks [doc, Omni]. Muse may still move a visible mouth; Meta advises asking for a closed mouth and laying the voice back afterwards [doc].
- **Language:** name it, with its accent, in the sentence before the line [doc].
- **Effect:** name the action that makes it, and put an off-screen sound before the reaction to it [doc].

**Why unwanted sound appears** [doc]: a layer nobody named (Omni, Wan), a default (Kling 4.0), automatic prompt rewriting (Wan), a line much shorter than its clip (Kling 4.0), people not told to stay silent (Muse). The closed list is the documented cure. It can fail: Meta says so for Muse, and a reviewer got music on effects-only Kling prompts [test].

## How exact the timing is

|Clip|Asked|Got|
|---|---|---|
|Kling 4.0 and 4.5, three clips, eight cuts [own]|1.5 to 8 s|each 1 or 2 frames late; one extra cut|
|Muse Video 2, two short clips [test]|4, 8, 12 and 3, 6, 11 s|4, 7.5, 11 and 3, 7, 10.6 s|
|Muse Video 2, seven shots in 30 s [test]|not given|some cuts 2.5 s late|
|Seedance 2.6 Flash, a sneeze [own]|3.5 s|body and sound at about 3.65 s|
|Seedance 2.6, a lid and a lamp [test]|sound with picture|sound 0.07 and 0.12 s late|
|Kling 4.5, two sword hits [own]; a Kling 4.0 review [test]|sound with picture|about 2 frames early; some a few frames early|
|Kling 4.5 glow, MAGI-2 hand landing [own]|sound with picture|within a frame or two|

The [own] rows use ComfyUI's public example clips: chosen takes, so the best case. A fourth Kling clip was too dark to read. No published test compares planned and actual speech times. Effect sync and lip sync are separate skills: in AVGen-Bench (April 2026, older versions) Seedance 2.0 led on the first (0.15, lower is better) but scored 4.14 on lips against Kling 2.6's 2.30 [test].

So allow 0.4 s on when something happens after its cut, and 1 frame early to 3 late on whether its sound fits its picture.

## Indian and other languages

- **Kling 4.0** lists Hindi speech and an Indian English accent. Hindi letters use 2.4 times more of its prompt budget, so describe the scene in English and quote only the line in Hindi [doc].
- **Kling 3.0** turns speech outside Chinese and English into English [doc]. Never use it for Hindi.
- **Muse, Seedance, MAGI-2, Wan, Omni:** no statement on Hindi found. Nor was any published Hindi test, even of Kling.
- **Script:** the evidence comes from speech tools. Sarvam accepts mixed text and asks for Indian words in their own script [doc]. So write "रुको, train छूट जाएगी" [infer], with a Roman copy as the second try.
- **Hinglish:** Seedance 2.5's host advises one language per time window [doc]. Hinglish breaks that, so test it first.
- **Listen for** [infer]: English-sounding ट and ड, an extra final "a", numbers in English, verb endings of the wrong gender. Only a Hindi speaker can judge these.
- **Dubbing instead:** Seed Audio 1.5 dubs Chinese or English speech into Hindi, VEED covers eleven Indian languages, Sarvam twelve [doc].

## Words per second

From captions of 10,446 YouTube videos, long pauses removed [test]. Natural is the median, limit the 75th percentile, and relaxed 70 percent of the median: 2.0 for English, the pace Kling 4.5's host calls relaxed [calc].

|Language|Relaxed|Natural|Limit|
|---|---|---|---|
|English|2.0|2.8|3.2|
|Hindi (use for Hinglish too, by assumption)|2.1|3.0|3.5|
|Bengali|1.7|2.4|2.8|
|French|1.9|2.8|3.4|
|Portuguese|1.7|2.5|2.8|
|Spanish|1.6|2.3|2.7|
|Russian|1.6|2.3|2.6|
|Hebrew|1.6|2.3|2.6|
|German|1.5|2.2|2.8|
|Indonesian|1.5|2.2|2.4|
|Polish|1.5|2.1|2.3|
|Arabic|1.4|2.1|2.4|
|Ukrainian|1.4|2.0|2.3|
|Korean|1.3|1.9|2.1|

No figures were found for Tamil, Telugu, Marathi, Italian, Turkish, Japanese or Chinese. Count syllables there: 4.5 per second is natural [calc, from English and Hindi above], and the limit is 6.6, the mean of 17 languages read aloud with pauses cut out [test].

`room = out - in - pauses`. Reject above the limit, warn above natural, and warn under 1 word per second unless the silence is written down [infer]. Spell numbers out before counting. Better still, speak the line: Supertonic 3 covers 31 languages with Hindi and runs on a CPU [doc]. Its length is the best estimate and its voice is the scratch track.

## Voices and audio references

- A reference can carry a voice (Muse, MAGI-2, Kling's stored voices), a rhythm (Seedance, Wan), or a whole soundtrack that the lips follow (Muse with a copy sentence, Wan) [doc].
- No published figure shows how far a voice drifts between generations. Makers only say to reuse the sample. On Muse similar voices blend, so make one speaker per take [doc].
- On Higgsfield a cloned voice in MiniMax Speech 2.8 HD costs 40 credits and is reused by name. Changing model, speed or volume can break the match [doc].
- Cut a supplied track to the clip's exact length. Given a one-minute song for 15 s, Muse followed it for 8 s, then jumped ahead [test].

## Sound plan from the shot spec

|Layer|Time comes from|Owner|
|---|---|---|
|Speech|its slot in the shot|take|
|Impact|contact marker in the 3D scene|take, checked, else post|
|Foley: steps, cloth, hands|foot and hand contacts|take, only what is seen|
|Room tone|the place, not the shot|post, one bed per place|
|Silence|a named gap with its reason|post, bed only|
|Music|the edit|post|

Animation editors first cut a radio play: recorded lines, a few key effects and music, timed gaps for action. They keep four frames clear at each end of a shot with dialogue and leave L cuts to post, because the extra frames may not exist [claim, one working editor]. For us [infer]: straight cuts in the draft and 0.3 s clear at each end of a line. Make J cuts (next sound early) and L cuts (this sound runs on) later, from the bed or from takes ordered half a second longer.

## Joining takes

1. Keep one exchange of dialogue in one take where length allows: 30 s on Muse and Seedance, 45 s on Kling 4.5 [doc].
2. Cut at a breath, a gap between sentences or a quiet moment [doc, Meta], or under an impact [infer].
3. Lay the bed about 6 dB above the louder take's own room tone. A 6 dB step becomes 0.7 dB; a bed at equal level leaves 2 dB [calc].
4. Crossfade different recordings with equal power (`qsin`) and one recording with itself with `tri`, ffmpeg's default. The wrong one dips or swells 3 dB in the middle [calc].
5. A crossfade shortens the sound by its own length, so order takes that much longer. Otherwise fade 10 ms, only against clicks [doc, Meta].
6. Treat an extension as a join. The quiet level moved +1.4 dB on Seedance 2.6, +0.8 on Muse 2 and -2.4 on Omni 1.2; single bands moved up to 4 dB [own, one clip each]. If the last speaker leaks into the next line on Muse, strip the sound from the clip you extend [doc].

```
ffmpeg -i a.wav -i b.wav -i bed.wav -filter_complex "[0][1]acrossfade=d=0.25:c1=qsin:c2=qsin[v];[v][2]amix=inputs=2:duration=first:normalize=0" -ar 48000 scene.wav
```

## When only one half is right

|Fault|Fix|Tool and limits|
|---|---|---|
|One effect wrong or early|Move or mute it, lay a new one on the frame, restore the bed|CPU; if it sits over speech, split first|
|Speech, music and effects must be split|BandIt Plus: 15.6, 9.2 and 9.7 dB separation [test by its publisher]|Weights on GitHub releases, code in PyPI `msst`; licence not stated, CPU speed unknown|
|Stray music, no speech under it|Drop the take's sound, lay bed and effects|CPU|
|Wrong word, good picture|New line in the same voice, then lip-sync that segment|sync-3 (`syncsdk`): 100 segments, rest left untouched [doc]|
|Voice differs between takes|One voice change on every take, not only the odd one|Higgsfield `voice_change` keeps timing and picture [doc]|
|Whole track poor|New sound for the finished picture|LTX 2.3 `replace_audio` over a time span; Mirelo SFX 2.0, 1 to 600 s, but it re-renders speech [doc]|
|Good sound, wrong picture|Keep the sound file, generate against it, lay the original back|Muse copy sentence, or Wan reference audio|

Higgsfield's `separate_stems`, `demucs` and `audio-separator` split songs into vocals and instruments, not films into dialogue, music and effects [doc].

## Automatic checks

|Check|Tool and weights|Pass|
|---|---|---|
|Speech in its slot, none elsewhere|`silero-vad`, in the wheel|starts within 0.4 s; no stray speech over 0.3 s|
|Right words|`sherpa-onnx` with Qwen3-ASR 0.6B (879 MB, 30 languages with Hindi) or Omnilingual 300M (293 MB)|names right, one other word off at most|
|Mouth|`syncnet-python`, weights from its GitHub|offset within 2 frames|
|Same voice|`resemblyzer`, in the wheel, best on English|as close to the sample as a second clip of that speaker|
|No stray music|`sherpa-onnx` audio tagging (301 MB) on gaps between lines|set on ten takes marked by ear|
|Impact|onset detector, note 07|1 frame early to 3 late against picture|
|Seam|level 250 ms before and after|step under 1 dB with the bed in|

Thresholds are starting values [infer]. The `sherpa-onnx` weights are on GitHub releases, not Hugging Face; the links answer from this machine, but nothing was downloaded or run [own]. Recognisers place words to about 0.1 s (WhisperX 133 ms off on average; Qwen's aligner 43 ms, without Hindi) [test by Qwen], so do not demand tighter speech timing. No Hindi error rate was confirmed, so a Hindi mismatch means listen, not fail.

## Cue sheet

Times inside a shot count from its own cut. The compiler adds the shot's start for the prompt; the checker adds the cut it found in the film. `event` names a marker in the 3D scene, and the compiler writes `at` from it.

```json
{"cue_sheet": 1, "fps": 24,
 "owner": {"speech": "take", "effects": "take_then_post", "room_tone": "post", "music": "post"},
 "voices": {"asha": {"look": "the woman in the red shawl, left of frame", "sound": "low, dry, unhurried",
   "accent": "Delhi Hindi", "sample": "voices/asha_12s.wav", "stored_voice_id": null}},
 "beds": {"ridge": {"text": "thin steady wind over bare stone", "file": null, "over_take_db": 6}},
 "shots": [{"id": "s03", "take": "t1", "film_in": 6.0, "film_out": 11.0, "bed": "ridge",
   "speech": [{"id": "s03_l1", "voice": "asha", "lang": "hi-IN",
     "text": "रुको। यहाँ से आगे मत जाना।", "roman": "ruko. yahan se aage mat jaana.",
     "meaning": "Stop. Do not go past this point.", "in": 0.5, "out": 3.2,
     "pauses": [{"after": "रुको।", "seconds": 0.4}],
     "delivery": "quiet and firm, one breath in first", "mouth_visible": true}],
   "effects": [{"id": "s03_fx1", "layer": "impact", "event": "gate.closed", "at": 3.75,
     "text": "one heavy wooden thud as the gate meets its frame", "early_frames": 1, "late_frames": 3}],
   "silence": [{"in": 3.2, "out": 3.75, "why": "hold before the gate"}],
   "join_out": {"kind": "L", "frames": 10, "carries": "ridge"},
   "forbid": ["music", "narration", "subtitles", "other voices"]}]}
```

This line has 6 words in 2.3 s of room, 2.6 per second: accepted. Refuse the sheet if a line breaks its limit, starts or ends within 0.3 s of a cut, overlaps another line in the same take, or crosses a take boundary; if an effect has no event; or if a voice used in two takes has no sample or ID.

## Prompt templates

None has been run. Shared skeleton:

```
[Place, light, who stands where.]
0-0.5 s: The woman in the red shawl, left of frame, breathes in once.
0.5-3.2 s: In Hindi with a Delhi accent, quiet and firm, she says: "रुको।" She waits half a
second. "यहाँ से आगे मत जाना।" The guard on the right listens, mouth closed.
3.75 s: the gate swings into its frame with one heavy wooden thud.
Heard: thin wind on stone, her voice, the thud. Nothing else.
No music. No subtitles. No narration. No other voices.
```

|Model|Change [doc]|
|---|---|
|Muse Video 2|With a sample: `She speaks with the voice of @Audio1 and says, "..."`, without tone words. For a finished recording, a last line alone: `Copy the audio from @Audio1 exactly without any changes.`|
|Seedance 2.6|Bracketed times, one language per window|
|Kling 4.0|One prompt and length per shot; stored voices by tag (`@Voice1` on fal)|
|Kling 4.5|Put the line last, after the reaction. Close with one `Audio:` sentence holding the closed list|
|MAGI-2|Turns in blocks of about 4 s, cut to the speaker; ask for live sound only|
|Wan 3.0|One sentence per layer, most important first. Turn prompt expansion off when words must be exact; fal warns quality may drop|
|Omni Flash 1.2|Ranges back to back, ending at the full length|

## Not settled

- **Hindi on Muse, Seedance and MAGI-2:** one 5 s line each in Devanagari, Roman and mixed, Kling 4.0 as control, scored blind by a Hindi speaker.
- **Is an event late by a constant?** One 8 s clip per model with claps at 2, 4 and 6 s.
- **Does the closed list work?** Four 4 s clips with it, four without, through the tagger.
- **Does a sampled voice drift?** Same sample and line, three generations, `resemblyzer`.
- **BandIt Plus:** time one 30 s file on four cores and find the licence. Free.
- **Hindi recognition:** transcribe 20 known lines. Free.
- **Kling's stored voices on Higgsfield:** read the tool schema. Free.
- **Not opened:** Veo's guide, Wan's official guide, the units of AVGen-Bench's scores.

## Sources

- Muse Video 2 best practices, Meta: https://dev.meta.ai/docs/skills/muse-video-2-guide.md. Voices, copy sentences, joins.
- Kling 4.0 usage guide, Kling: https://kling.ai/document-api/api/usage-guide/kling-4-0.md. Languages, defaults, voices, prompt budget.
- Gemini Omni, Google, 3 November 2026: https://ai.google.dev/gemini-api/docs/omni. English only evaluated, no audio input.
- Runware guides, December 2026, under https://runware.ai/docs/models/: `meta-muse-video-2/guides/prompting` and `/audio-references`; `bytedance-seedance-2-6/guides/dialogue-and-sound` (lid and lamp) and `/multimodal-references`; `bytedance-seedance-2-5/guides/multilingual`; `klingai-video-4-0/guides/dialogue-and-on-screen-text`; `klingai-video-4-5-preview/guides/dialogue-and-performance`; `sandai-magi-2/guides/dialogue-and-sound`; `alibaba-wan3-0/guides/prompting` and `/video-and-audio-references`; `google-gemini-omni-flash-1-2/guides/prompting`.
- fal request schemas, 14 November 2026: https://www.npmjs.com/package/@fal-ai/client. Kling 3.0 translation, Wan limits, LTX retake.
- ComfyUI node docs, machine-written, checked against fal and Runware where they overlap: https://pypi.org/project/comfyui-embedded-docs/. Seed Audio, Mirelo, VEED, MAGI-2.
- ComfyUI example prompts and clips, December 2026: https://github.com/Comfy-Org/workflow_templates. All [own] clip measurements.
- Muse Video 2 review, getimg.ai, December 2026: https://getimg.ai/blog/muse-video-2-review. Cut times, song test.
- Kling 4.0 review, Kittl: https://www.kittl.com/blogs/kittl-review-kling-4-0/. Stray music, early impacts, whisper.
- AVGen-Bench, April 2026: https://arxiv.org/pdf/2604.08540 and https://microsoft.github.io/AVGen-Bench/. Lip and sync scores.
- Speaking rate by language, Sozai, 31 October 2026: https://sozai.app/speaking-rate-by-language/index.md. The table.
- Coupé and others, 2019: https://pmc.ncbi.nlm.nih.gov/articles/PMC6984970. 6.63 syllables per second across 17 languages.
- Animation editing, Frame.io, 15 July 2019: https://blog.frame.io/2019/07/15/animation-editing/. Radio play, four-frame rule.
- Consistent voice, Higgsfield: https://higgsfield.ai/blog/consistent-ai-voice-across-videos. Cloning price, what breaks a match.
- Sarvam SDK, 21 December 2026: https://pypi.org/project/sarvamai/. Native script, code-mixed speech, dubbing.
- BandIt Plus scores and weights: https://github.com/ZFTurbo/Music-Source-Separation-Training/blob/main/docs/pretrained_models.md.
- Qwen3-ASR README: https://pypi.org/project/qwen-asr/. Languages, word-time errors.
- Tools on https://pypi.org/project/, versions seen today: `sherpa-onnx` 2.0.4, `silero-vad` 6.3, `syncnet-python` 0.2.3, `resemblyzer` 0.1.4, `msst` 0.1.0, `demucs` 4.1.0, `audio-separator` 0.49.2, `syncsdk` 0.5.0, `supertonic` 1.3.1.
