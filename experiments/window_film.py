"""Recover the full RGB8 film from a natively denoised Interval render border."""

import struct

from PIL import Image, ImageChops, ImageFile

from . import take_metrics
from .interval_plan import dimensions
from .lathe_schema import require

# Modal AgX sky in the original native 360p probes (1, 48, 96). A constant
# across the take avoids quantization pumping from estimating each frame.
SKY = (46, 60, 77)
TRIM = 8
INNER = 4
CORNER = 2
MAX_CORNER = 24
MAX_EDGE = 4
MAX_INNER = 3


def read_crop(path, rect):
    """Validate before consuming. Never allow a silent 16-to-8 bit conversion."""
    size = dimensions(rect)
    require(not ImageFile.LOAD_TRUNCATED_IMAGES, "Unsafe image decoder configuration")
    if path.suffix == ".png":
        return take_metrics._read(path, size)
    require(path.suffix == ".tga" and path.is_file() and not path.is_symlink(), "Expected TGA")
    with path.open("rb") as source:
        header = source.read(18)
        require(
            len(header) == 18
            and header[1:3] == b"\x00\x02"
            and struct.unpack_from("<HH", header, 12) == size
            and header[16] == 24
            and header[17] in (0, 32),
            "Expected raw, unmapped, true-color 24-bit TGA",
        )
        source.seek(0)
        with Image.open(source, formats=["TGA"]) as image:
            require(image.size == size and image.mode == "RGB", "Unexpected TGA")
            image.load()
            return image.copy()


def _peak(delta):
    return max(high for _, high in delta.getextrema())


def _guard(band, name):
    """Horizontal band with row zero at the artificial edge."""
    w, h = band.size
    diff = ImageChops.difference(band, Image.new("RGB", band.size, SKY))
    # Native OIDN perturbs a few corner codes much more than the straight
    # edges. Test every pixel, relaxing only the two 2x2 ends of the outer rim.
    peak = _peak(diff)
    edge = max(
        _peak(diff.crop((CORNER, 0, w - CORNER, CORNER))),
        _peak(diff.crop((0, CORNER, w, h))),
    )
    inner = _peak(diff.crop((0, TRIM, w, h)))
    require(
        peak <= MAX_CORNER and edge <= MAX_EDGE and inner <= MAX_INNER,
        f"Contaminated {name} guard (max {peak}, edge {edge}, retained {inner})",
    )
    return {"max": peak, "edge": edge, "retained": inner}


def assemble(crop, rect, size, bound):
    """Return the full frame and a witness per cut. No resizing or blending."""
    w, h = size
    x, y, right, bottom = rect
    require(
        crop.mode == "RGB"
        and 0 <= x < right <= w
        and 0 <= y < bottom <= h
        and crop.size == dimensions(rect),
        "Wrong crop or film bounds",
    )
    if tuple(rect) == (0, 0, w, h):
        return crop, {}
    depth = TRIM + INNER
    a, b, c, d = bound
    require(
        x + (depth if x else 0) <= a < c <= right - (depth if right < w else 0)
        and y + (depth if y else 0) <= b < d <= bottom - (depth if bottom < h else 0)
        and min(crop.size) > 2 * CORNER,
        "Insufficient clearance around projected support",
    )
    cw, ch = crop.size
    guards = {}
    if x:
        band = crop.crop((0, 0, depth, ch)).transpose(Image.Transpose.TRANSPOSE)
        guards["left"] = _guard(band, "left")
    if right < w:
        band = crop.crop((cw - depth, 0, cw, ch)).transpose(Image.Transpose.ROTATE_90)
        guards["right"] = _guard(band, "right")
    if y:
        guards["top"] = _guard(crop.crop((0, 0, cw, depth)), "top")
    if bottom < h:
        band = crop.crop((0, ch - depth, cw, ch)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        guards["bottom"] = _guard(band, "bottom")
    left = TRIM if x else 0
    top = TRIM if y else 0
    core = crop.crop((left, top, cw - TRIM * (right < w), ch - TRIM * (bottom < h)))
    require(any(hi - lo > 16 for lo, hi in core.getextrema()), "No product contrast")
    film = Image.new("RGB", (w, h), SKY)
    film.paste(core, (x + left, y + top))
    return film, guards
