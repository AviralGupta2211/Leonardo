# Inspect two 1080p moving mechanisms

[Direct full-frame baseline](../66-direct/README.md) · [Single animation call](../68-sustain/README.md) · [Selective lighting film](../74-fluxfilm/README.md) · [Selector study and video sources](https://github.com/AviralGupta2211/Leonardo/pull/147)

**The 10× goal remains open.** On these two four-second development films the selective renderer missed local fidelity on all 192 frames. The single animation call stayed within one code per channel of Direct but was slower. The strongest same-setting timing controls are 116.069 and 116.806 seconds, putting the 10× development budgets at 11.607 and 11.681 seconds. Same-seed agreement has not established convergence or creative approval. These are two layouts of one known subject.

## Rebuild the local viewer

[Assembler](../../experiments/fieldbook.py) · [Viewer](../../experiments/fieldbook.html) · [Player](../../experiments/fieldbook.js) · [Offline tests](../../tests/test_fieldbook.py)

Supply the archived delivery root D containing direct3, and the experimental root F containing sustain and fluxfilm1. The viewer requires the actual six movie and editable project hashes pinned in the three published studies. Raw master files and Blender binaries remain local. The studies and source are enough for the contract tests. Rebuilding from a newly rendered set requires new measurements and trusted pins. Paths assume the original campaign numbering, including the failed edit attempt.

Use Python with Pillow, FFmpeg with libx264 and ffprobe, a new output directory outside both input trees and around 1.2 GB of disk.

```sh
export PYTHONPATH=src
python -m pytest -q tests/test_fieldbook.py
python -m experiments.fieldbook "$D" "$F" output/inspection
```

Open the resulting index.html in a browser supporting H.264 video and Canvas. The viewer works offline. Each comparison runs on a single 3840 × 1080 side-by-side stream. Each half is shown at the same point on the 24 fps timeline. Move the divider, scrub all 96 frames, or select a point in the local similarity plot. A second layout and a second candidate are selectable. The ratio divides historical Direct by the charged candidate time, including unsuccessful renders. The selected frame readouts are drawn from the original recorded measurements. The larger viewing files are for inspection and never enter a score.

The two-take viewing cut contains the two successful Sustain renders, with the original first. The assembler verifies all six project and master hashes, six exact display RGB stills and all viewing stream dimensions, nominal rates and frame counts. The two close-ups use lossless RGB crops at fixed coordinates from Net's worst frame for that layout. These remain fixed while the video plays. A viewing copy may show encoding differences. Keep the original RGB masters for analysis. Presentation work and human or model review time are excluded from the delivery clocks.

## Independent visual check

Two AI reviewers with separate contexts received only four pairs of full-resolution RGB PNGs and a request to judge photographic plausibility and visible defects on the machinery. They were asked for a tie when differences were inconclusive, told that duplicates were possible, and instructed to avoid metadata, code or other inputs. The labels were 1A through 4B. The second reviewer received the reverse order inside every pair. Neither received the method names or scores. Recreate the pairs from the files in media using the corresponding method and layout names. The preserved RGB hashes are in the original studies.

| Pair | First reviewer A / B | GPT-6.3 Astra | GPT-6.1 Terra, reversed | Observation |
|---|---|---|---|---|
| 1 | Direct / Net, original 58 | A | B | More coherent machining and less noise on the left gear in Direct |
| 2 | Sustain / Direct, edit 69 | Tie | Tie | Reflections around the large gear looked equivalent |
| 3 | Net / Direct, edit 69 | B | A | Cleaner face and more coherent metal detail in Direct |
| 4 | Net / Net, original 58 | Tie | Tie | Duplicate control |

Both reviewers preferred Direct on the two intentionally difficult frames. These are correlated AI opinions about selected stills. Their agreement on a duplicate helps detect forced choices. It cannot validate motion, human preference or generalization. Repeating a model review can change opinions. It has no role in relaxing the numerical acceptance criteria.

All functionality is additive. Roll back by continuing to use Direct and the original project files without the viewer. No cloud rendering, external footage or hosted video generation is needed.
