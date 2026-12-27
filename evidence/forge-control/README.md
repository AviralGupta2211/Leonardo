# Forge · A three-camera editorial control

[Task #230](https://github.com/AviralGupta2211/Leonardo/issues/230) · [Original mechanism](../44-forge/README.md) · [Framing solver](../47-frameguard/README.md) · [Editing experiment](../219-moving-edit/README.md)

**Keep the wide shot three frames longer.** Follow the teeth into the output bearing with an
85 mm close-up, then show the whole train in motion. Preserve the original metalwork, light,
gear phase, sound and timing of the second cut.

This four-second control uses the public Forge design. A fresh Blender project retains three
editable cameras, the original moving light, the wheel animation and the original camera track.
The resulting edit lets us test preservation on real 3D renders after the owner found the flat
editing fixture visually inadequate. [Claude's next shot](https://github.com/AviralGupta2211/Leonardo/issues/229)
has a different task. It must make a design change behind a moving inspection arm.

## Rebuild it

Use Python 3.11 with the project's film dependencies (`python3 -m pip install -e '.[film]'`), FFmpeg
with libx264rgb and ffprobe on PATH, and Blender 4.5 LTS. From the root of a clean checkout
choose a fresh destination. The three negative controls need no rendering.

```sh
python3 evidence/forge-control/negative_controls.py
mkdir -p output
bash evidence/forge-control/rebuild.sh "$PWD" output/forge-control CPU
```

Choose `METAL` in place of `CPU` for the tested Apple GPU path. Set `BLENDER` and `PYTHON` to
absolute executable paths if they are outside PATH. The replay fails if the output folder already
exists. Projects, renders, movie and audio stay local.

| File in the new folder | What to inspect |
|---|---|
| `Studio/Forge-Studio.blend` | Scrub frames 1–96. The revised cut switches to Contact at 40 and Drive at 73. |
| `Show/Forge-Contact.mp4` | 1920 × 1080, 24 fps, 48 kHz stereo, CRF 12 viewing copy |
| `Show/approved.json`, `Show/later.json`, `Show/takes/` | Original and revised plans with lossless RGB input movies |
| `Show/Bearings.wav`, `Show/Mesh.wav`, `Show/Mix.wav` | Synthesized mechanical effects and the 24-bit mix |
| `Show/checks.json` | Reuse counts, sample and frame hashes, source-order and compression checks |

## What the replay checks

The [stage](stage.py) opens an audited copy, verifies the three rotations at 96 poses, and solves
framing twice. The original dolly left excessive space above the case. A constant lens and sensor
shift per wide shot now balance the projected bounds. The camera check reprojects the vertices
after adjustment. During the visible ranges the smallest full-case margins were **9.58%**
and **3.89%**. The close-up focuses on the point where the teeth engage. The projection check
covers integer poses. It does not prove subframe visibility, mechanical tolerances or artistic quality.

[Cycles](render.py) rendered 99 distinct images, including three handles, with up to 96 samples,
adaptive threshold 0.012, a 0.19-frame shutter, AgX Medium High Contrast and OpenImageDenoise.
[The sound effects](foley.py) follow the tooth-passing frequency with an artistic phase offset.
They are an approximation of the sound of a gearbox.

| [Observed check](checks.json) | Result |
|---|---|
| PNG to RGB take | All 99 decoded input images matched the RGB originals byte for byte |
| Source order | Each of 96 approved and 96 delivered frames was uniquely closest to its intended PNG |
| Three-frame roll | Only frames 37–39 changed, three pictures made, 12 coded, no sound layers remade |
| Lossless edit | All decoded picture hashes, PCM, and decoded AAC matched a fresh conventional export |
| Undo | Original hashes restored with zero pictures made or coded |
| Viewing copy | All decoded pictures and audio matched a fresh segmented export, including playback clocks |
| Sound | 192,000 master samples per channel, −19 LUFS and −2.1 dBTP in the viewing copy |
| Compression | Lowest frame luma PSNR 47.48 dB at frame 84, median 49.54 dB against the lossless edit |

The independent order check compares 480 × 270 luma images against every source candidate.
It catches a shifted cut or a rotated sequence of handles. The exact comparisons are separate from
this order check. CRF 0 preserves the editor's encoded pixel representation. RGB source equality
is tested at the input. The PSNR values describe viewing compression only.

For a direct comparison of viewing copies, copy `Show/approved.json` to `Show/original-view.json`
and set its `crf` to 12. Export with the same `--parts` settings as the revised film. In the
[paired check](cut-comparison.json), 37–39 changed in the lossless edit. The two H.264 viewing
copies differed on frames 37–48. Predictive coding can also change decoded pixels elsewhere
in the recoded segment. Audio matched and undo restored the original. Frame labels here start at 1.

```sh
show=output/forge-control/Show
python3 previs/finish/polish.py "$show/original-view.json" --takes "$show/takes" --out "$show/earlier" --parts --jobs 3 --wav
```

## Repeatability of the source render

I rebuilt the design in a second, empty directory with the one-command Metal replay.
The camera records matched after excluding the two project file hashes. The [RGB comparison](repeat.json)
checks the decoded images of both builds, including all three handles. Of 615,859,200 channel values,
608,121,010 matched and 7,738,190 differed by one 8-bit level. No value changed by two or more.
Every frame had at least one difference. The largest mean absolute change was 0.0152 levels
on Contact frame 57. This is a measurement on one machine and backend. It is not a general
error tolerance. The zero-difference tests above always compare edits from the same source images.

To compare two independent builds, run the shell command twice with different destinations.
The [comparison](compare_renders.py) reads the projects and PNG manifests, verifies the hashes and
prints an RGB difference histogram. It does not modify either directory.

```sh
python3 evidence/forge-control/compare_renders.py output/forge-control/Studio output/second/Studio
```

## Cost and limits

[Render records](frames.json) sum to 1,038.44 seconds for the accepted frames on Blender 4.5.18
with Metal. Other tests ran concurrently. This sum excludes discarded previews, staging, startup,
finishing and verification. There is no matched rendering-speed claim. [Camera records](stage.json)
and hashes describe one run. Regenerating a project may change binary hashes. Compare results
within each fresh replay.

The [measured editor](https://github.com/AviralGupta2211/Leonardo/commit/4f862bac412256d5e9795641215f67313e2d8eb8) was checked on a Mac.
The initial run used separate staging, proof, rendering and finishing commands. I repeated finishing
on those same 99 PNGs after [protecting output files](https://github.com/AviralGupta2211/Leonardo/commit/611c9498fba618531110e1da6505615c13d7b9da).
The movie, WAV and check report matched the earlier ones byte for byte.

I then repeated the edit on the [merged editor](https://github.com/AviralGupta2211/Leonardo/commit/8036c075d09e129be303cacdd68a933c5fda5556)
using each independent set of 99 images. For each build the new MP4, WAV and `checks.json`
matched that build’s own earlier exports byte for byte. The two source renders differ slightly
as measured above.

Use a filesystem that supports hard links for new plan files.
The CPU path was checked on the original reference frame.
Both 99-frame runs used Metal. The reference includes no filmed subjects or occluding
inspection arm. No learning or production-quality qualification is claimed.

Everything here is confined to this evidence directory. Revert the evidence change to remove
the replay. The source projects and the ordinary editor remain available.
