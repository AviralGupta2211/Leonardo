"""One pass over each RGB pair, with private residual history per sequence.

The original validation, take summary and rejection criteria remain authoritative.
Use the compiler only with the local checked-in source and a trusted toolchain.
"""

import ctypes as ct
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import accumulate
from pathlib import Path
from statistics import fmean
from threading import Lock
from time import perf_counter

from . import take_metrics as tm
from .alloy_cycles import digest
from .lathe_schema import require

CPP = Path(__file__).with_suffix(".cpp")
FLAGS = ("-std=c++17", "-O3", "-ffp-contract=off", "-fno-fast-math", "-shared", "-fPIC")


@contextmanager
def compile_kernel():
    """Build in a new private directory, no installed binary or persistent cache."""
    with tempfile.TemporaryDirectory(prefix="assay-") as work:
        binary = Path(work, "assay.so")
        source = digest(CPP)
        start = perf_counter()
        subprocess.run(["c++", *FLAGS, CPP, "-o", binary], check=True, timeout=90)
        require(digest(CPP) == source, "Comparator source changed during build")
        fn = ct.CDLL(str(binary)).assay_band
        fn.argtypes = [
            ct.c_char_p,
            ct.c_char_p,
            *([ct.c_int] * 4),
            ct.POINTER(ct.c_int16),
            ct.POINTER(ct.c_double),
            ct.POINTER(ct.c_uint64),
        ]
        fn.restype = ct.c_int
        yield (
            fn,
            {
                "build_s": perf_counter() - start,
                "cpp": source,
                "binary": digest(binary),
                "flags": list(FLAGS),
                "compiler": subprocess.check_output(
                    ["c++", "--version"], text=True, timeout=15
                ).splitlines()[0],
            },
        )


def _quantile(stats, offset, pixels):
    counts = map(sum, zip(*(band[offset : offset + 256] for band in stats), strict=True))
    rank = (95 * pixels + 99) // 100
    return next(i for i, n in enumerate(accumulate(counts)) if n >= rank) / 255


@contextmanager
def sequence(fn, size, workers=4):
    """Yield a serial per-take measurement function for exact RGB24 bytes."""
    require(
        type(size) is tuple and all(type(x) is int for x in size) and size in tm._SIZES.values(),
        "Expected a supported size",
    )
    require(type(workers) is int and 1 <= workers <= 16, "Invalid thread count")
    w, h = size
    pixels = w * h
    rows = (h + 15) // 16
    history = (ct.c_int16 * pixels)()
    scores = (ct.c_double * (w // 16 * rows))()
    bands = [(ct.c_uint64 * 517)() for _ in range(workers)]
    lock = Lock()
    next_frame = 1
    with ThreadPoolExecutor(max_workers=workers) as pool:

        def _compute(frame, a, b):
            nonlocal next_frame
            require(type(frame) is int and 1 <= frame == next_frame <= tm._COUNT, "Frame order")
            require(all(type(x) is bytes and len(x) == pixels * 3 for x in (a, b)), "RGB24 size")
            next_frame = -1  # A partial or failed read poisons the rest of this sequence.
            futures = [
                pool.submit(
                    fn,
                    a,
                    b,
                    w,
                    h,
                    i * rows // workers,
                    (i + 1) * rows // workers,
                    history,
                    scores,
                    band,
                )
                for i, band in enumerate(bands)
            ]
            require(all(f.result() == 0 for f in futures), "Invalid measurement band")
            peak = max(bands, key=lambda r: r[3])
            tile, channel = divmod(peak[4], 3)
            rgb, luma, dt = (sum(b[j] for b in bands) for j in range(3))
            values = scores[:]
            low = min(values)
            return {
                "frame": frame,
                "luma_mae": luma / (pixels * 255),
                "rgb_mae": rgb / (pixels * 3 * 255),
                "max_tile_mae": peak[3] / 255,
                "worst_tile_xyxy": tm._box(tile, size),
                "worst_tile_channel": "RGB"[channel],
                "ssim": fmean(values),
                "min_block_ssim": low,
                "min_block_xyxy": tm._box(values.index(low), size),
                "temporal_mae": dt / (pixels * 255) if frame > 1 else None,
                "reference_p95": _quantile(bands, 5, pixels),
                "p95": _quantile(bands, 261, pixels),
            }

        def measure(frame, a, b):
            nonlocal next_frame
            with lock:
                row = _compute(frame, a, b)
                next_frame = frame + 1
                return row

        yield measure
