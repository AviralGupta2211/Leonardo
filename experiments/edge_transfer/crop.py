"""Fractional crop of a guarded transparent render. CPU C++17, NumPy and stdlib.

Use associated linear RGBA. Declare sharp only for resolved coverage of
opaque, nearly uniform subjects with a box filter. Prefer an original camera
with the correct optical centre to any reconstruction of a filtered image.
"""

import ctypes
import math
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np

METHODS = ("nearest", "continuous", "sharp", "cubic", "lanczos")
MAX_PIXELS = 1 << 24
SOURCE = Path(__file__).resolve().with_name("translate.cc")


def check_size(w, h):
    if type(w) is not int or type(h) is not int or min(w, h) < 1 or w * h > MAX_PIXELS:
        raise ValueError("invalid crop dimensions")


def validate(arr):
    if not (
        # Only native arrays. Subclasses can hide samples from reductions
        # while passing the underlying, unmasked storage to C++.
        type(arr) is np.ndarray
        and arr.ndim == 3
        and arr.shape[2] == 4
        and arr.dtype == np.float32
        and arr.flags.c_contiguous
        and arr.flags.aligned
    ):
        raise ValueError("expected contiguous native float32 RGBA")
    check_size(arr.shape[1], arr.shape[0])
    # The stated support excludes additive emissions at zero opacity,
    # signed plates and unbounded superwhites. Association is upstream.
    for top in range(0, len(arr), 128):
        rows = arr[top : top + 128]
        a = rows[:, :, 3]
        if not np.isfinite(rows).all() or rows.min() < 0 or a.max() > 1:
            raise ValueError("nonfinite or out-of-range samples")
        if any((rows[:, :, i] > 16 * a).any() for i in range(3)):
            raise ValueError("expected associated colour within 16 times coverage")
    return arr


class Kernel:
    def __init__(self, executable):
        self._handle = ctypes.CDLL(str(executable))
        f = self._handle.translate_rgba
        array = np.ctypeslib.ndpointer(dtype=np.float32, ndim=3, flags=("ALIGNED", "C_CONTIGUOUS"))
        out = np.ctypeslib.ndpointer(
            dtype=np.float32, ndim=3, flags=("ALIGNED", "C_CONTIGUOUS", "WRITEABLE")
        )
        i, d = ctypes.c_int, ctypes.c_double
        f.argtypes = [array, i, i, d, d, i, i, i, out]
        f.restype = i
        self._run = f

    def crop(self, source, left, top, width, height, method="continuous"):
        """Pixel (0,0) of the result covers [left,left+1] × [top,top+1].

        'continuous' is bilinear. 'sharp' estimates a local line for a hard
        matte. The two signed controls can return negative alpha and ringing.
        Keep three pixels of guard outside the crop on each side. The integer
        case always returns an exact copy without a guard requirement.
        """
        check_size(width, height)
        validate(source)
        if not all(
            type(v) in (int, float) and 0 <= v <= MAX_PIXELS and math.isfinite(v)
            for v in (left, top)
        ):
            raise ValueError("invalid origin")
        if method not in METHODS:
            raise ValueError("unknown method")
        h, w = source.shape[:2]
        target = np.empty((height, width, 4), np.float32)
        code = self._run(source, w, h, left, top, width, height, METHODS.index(method), target)
        if code:
            raise ValueError("outside source" if code == 1 else "insufficient filter guard")
        return target


@contextmanager
def compiler():
    """Build the checked-out implementation in a private temporary directory."""
    with tempfile.TemporaryDirectory(prefix="leonardo-crop-") as temp:
        library = Path(temp).resolve() / "local.so"
        subprocess.run(
            [
                "c++",
                "-std=c++17",
                "-O3",
                "-fPIC",
                "-shared",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-pedantic",
                SOURCE,
                "-o",
                library,
            ],
            check=True,
            stdin=subprocess.DEVNULL,
        )
        yield Kernel(library)
