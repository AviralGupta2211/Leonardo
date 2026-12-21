# Paired take metrics

Run from the repository root. Supply the two frame directories in reference, candidate order. The comparator uses Pillow and the Python standard library. It runs offline on the CPU and writes the report to stdout.

```sh
python -m experiments.take_metrics REFERENCE_DIR CANDIDATE_DIR
python -m experiments.take_metrics REFERENCE_DIR CANDIDATE_DIR --size 1280x720
python -m pytest -q tests/test_take_metrics.py tests/test_take_sizes.py
```

```python
from pathlib import Path
from experiments.take_metrics import compare

report = compare(Path("reference"), Path("candidate"), size=(1920, 1080))
print(report["passed"], report["defects"], report["min_block_frame"], report["min_block_xyxy"])
```

Exit 0 means all pixel limits passed. Exit 1 means a complete pair failed at least one limit. Both produce the full JSON report. Invalid takes raise `InvalidTake` (a `ValueError`) in Python. The CLI returns 2 and writes an error object to stderr for invalid takes. Argument errors use argparse diagnostics.

## Input guards

Omitting `--size` or the keyword-only Python argument `size=(width, height)` requires 640 × 360 throughout both directories. For larger frames, select the exact size explicitly. The comparator never infers dimensions. The report records `size` as `[width, height]`. All sizes use the same limits.

| CLI `--size` | Python `size` | Block grid | Bottom block size | Blocks per frame |
| --- | --- | --- | --- | --- |
| `640x360` (default) | `(640, 360)` | 40 × 23 | 16 × 8 | 920 |
| `1280x720` | `(1280, 720)` | 80 × 45 | 16 × 16 | 3,600 |
| `1920x1080` | `(1920, 1080)` | 120 × 68 | 16 × 8 | 8,160 |

Each folder must have exactly `frame_0001.png` through `frame_0096.png`. Extra PNGs, missing files, frame symlinks, non-files, wrong dimensions, animation and transparency are rejected. Other file extensions are ignored. Each frame must be an opaque 8-bit RGB PNG at the selected size. The reader checks IHDR, verifies chunk checksums with Pillow, checks the final IEND including its CRC and fully decodes the frame. It refuses Pillow's permissive truncated-image mode. Use stable local directories throughout the run. The reader does no resizing, alignment, repair, color conversion by profile or retries.

## Decision and inspection

The limits come from gate 2 in Leonardo's `evidence/09-study/PROTOCOL.md`. The display-pixel conventions follow `src/leonardo/studio/images.py`. Use pairs with matching camera, frame times and display transforms. All limits are inclusive.

| Report field | Limit | Computation |
| --- | --- | --- |
| `max_luma_mae` | ≤ 0.025 | Worst frame mean absolute difference in Pillow L |
| `max_rgb_mae` | ≤ 0.035 | Worst frame mean across all pixels and RGB channels |
| `max_tile_mae` | ≤ 0.15 | Largest single-channel block MAE, rounded to a whole code by Pillow RGB reduce |
| `max_temporal_mae` | ≤ 0.020 | Worst mean absolute difference between signed luma changes |
| `min_ssim` | ≥ 0.92 | Lowest frame mean of the block scores |
| `min_block_ssim` | ≥ 0.92 | Lowest individual block score anywhere in either sequence's matched pairs |

MAEs divide code differences by 255. Frame and temporal means use all width × height pixels. RGB MAE also averages over three channels. Temporal MAE uses the pixelwise change of the signed candidate-minus-reference residual, with range 0 to 2. Frame 1 has `temporal_mae` set to null. The other 95 transitions belong to their ending frames. The temporal mean uses only those 95 values.

Tile MAE and SSIM use disjoint 16 × 16 blocks. Partial bottom blocks use only the pixels inside the image. Luma SSIM uses population variance and covariance, with constants (0.01 × 255)² and (0.03 × 255)². Each block gets equal weight in the frame mean. A single block below the SSIM floor vetoes the pair. Both `passed` and `protocol_passed` include this veto. The two SSIM checks share `thresholds.min_ssim`.

`frame_metrics` holds 96 one-based records. `worst_frames` identifies each extremum. Ties select the earliest frame, then the first block in row order and first channel in RGB order. `min_block_xyxy` and `worst_tile_xyxy` are zero-based pixel bounds with exclusive right and bottom edges. `min_block_xy` is the upper left corner. `worst_frame` prioritizes spatial failures over adjacent temporal errors. Luma p95 uses the one-based rank ⌈0.95 × width × height⌉ in each frame. The report gives the median of the frame values for each take. These values are diagnostic only.

This checks pixel agreement. Plan fidelity, exposure, freezes, physics, motion audit and independent full-sequence reviews remain separate requirements. Matching a poor reference can still pass these metrics.

## Local cost

`timings.wall_s` and `timings.cpu_s` cover the comparison call, including directory checks and all 192 PNG reads. `verify_decode_s` is the wall-time subset spent reading, checking and decoding. Process startup, test data creation and JSON printing are excluded. The loop retains one pair and residual history with a compact record per frame. There is no render, model, network access or paid service.

At 640 × 360 on arm64 CPython 3.11.14 and Pillow 12.2.0, two consecutive local runs took 1.177 and 1.121 seconds wall time, 1.117 and 1.081 CPU seconds. Verification and decoding took 0.682 and 0.649 seconds. OS caches could be warm. The synthetic fixture used 96 distinct random RGB references (Python seed 32, PNG compression level 1). Candidates added RGB offsets of (frame modulo 7, 2, 1) with saturation. Frame 83 also replaced the bottom-right block with RGB (50, 112, 114). Both this comparator and the checkout checker located the worst block and tile at [624, 352, 640, 360] on frame 83. Numeric extrema agreed within 1e-15. The comparator also lists the block failure in `defects`.

Fixture creation took 1.915 seconds and the checkout comparison took 1.156 seconds. The validation run including both comparator calls took 5.370 seconds overall. The separate ten-test suite took 4.454 seconds. These measurements characterize synthetic inputs only.
