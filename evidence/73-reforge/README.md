# Reforge · Live Forge crop probes

## Measured on Apple M3 Pro

[Complete plans, measurements and failed attempts](study.json)

**The six crops corrected every failing block inside their cores. All six composites still failed, and all six full-frame recoveries passed.** The code needed Direct as a reference to make this decision. It tests repair execution and rejection accounting, leaving production detection open.

| Layout | Preview failures | Fixed | Remaining | Worst block after crop | Worst block after recovery | Crop s | Full s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 5,806 | 673 | 5,133 | −.102907 | .999008 | 3.180 | 5.860 |
| Edit | 7,002 | 705 | 6,297 | −.347351 | .999206 | 3.255 | 5.612 |

Each crop replaced 4.74% of the frame and submitted 6.91% with context. This fixed 10.76% of failed blocks in aggregate. The worst local similarity stayed at the preview value on both takes. Color inside the accepted core differed from the independent Direct reference by up to 27 and 21 codes per channel. The maximum two-pixel inner rim mean absolute error was .002101 and .001613. Even a corrected block need not be identical.

The 26.676-second experiment included two Blender sessions with alternating crop attempts and full retries, planning, input checks and scoring. Of 17.907 seconds spent rendering, 6.435 were discarded crop work. The first crop in each session was cold and the retry warm. Other offline CPU work overlapped. Timings exclude creating either input sequence. No production acceleration can be inferred. Keep full-frame Direct available and avoid speculative repairs when the initial preview has widespread errors.

## Replay

Run from the repository root with native Python 3.11 and Pillow in `Y`, Blender 4.5.18 LTS in `B`, FFmpeg on PATH and the existing delivery root in `D`. Use a new output directory each time. The live run includes input verification.

```sh
export PYTHONPATH=src
"$Y" -m experiments.reforge_run "$D" output/reforge-live --blender "$B"
```

For a CPU input check alone use `"$Y" -m experiments.reforge_run "$D" output/reforge-check --check-inputs`. Run the synthetic tests with `python -m pytest -q tests/test_reforge.py` in the test environment.

## Protocol

Both Forge hero shots use frames 47–49 at 1920×1080. The runner verifies pinned [Dispatch](../50-dispatch/README.md) Rapid movies, receipts, probe RGB and audited projects. It writes both plans before opening [Direct](../66-direct/README.md). Each plan maximizes summed 16-pixel block means of clipped absolute luma motion plus absolute deviation from a radius-two box blur. Frame 47 uses 48 as its neighbor. Later frames use the preceding preview. The first maximum in scan order wins. A 24 by 16 block core gets 32 pixels of padding, clipped to the film.

One Blender session per shot opens the Rapid source project read-only. It applies the Direct Cycles8 configuration, checks settings and pose, renders a real border and pastes only its core into the preview. Independent Direct RGB drives a **benchmark oracle**. A failure on any existing gate triggers a fresh full render of that pose with both border flags disabled. The retry is scored even if it fails. Motion error uses the previous selected frame and begins at 48. The separate Rapid and crop-only sequences each retain their own history. Invalid inputs or worker errors abort the run.

## Reading the evidence

`output/reforge-live/study.json` contains both shots. Keep the scratch folder for raw TGAs, logs, requests and receipts. Only the combined report is intended for publication. Check `quality.selected.passed` for each shot. Process completion alone says nothing about image quality.

- `plans` records core and padded areas. `attempts` records active gates, decisions, local SSIM failure coverage, repaired blocks and RGB errors including the two-pixel inner rim.
- `costs` separates render time, discarded work, oracle scoring and diagnostics. Discarded times are subsets. Render seconds cover frame setup through the still write. Round trips include polling. Session wall includes startup, scoring waits and exit. All clocks measure elapsed time.
- `oracle_input_s` covers control verification and extraction. Historical 96-frame archive clocks are context only. The run wall excludes generating both source movies. The oracle needs a separately rendered reference, so this experiment cannot establish a production speedup or qualify a delivery. Visual review and full-sequence checks remain open.
