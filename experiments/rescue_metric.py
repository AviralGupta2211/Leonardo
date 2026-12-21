"""Measure failures of the existing SSIM floor at the resolution of the decision."""

from PIL import ImageChops

from . import take_metrics as study


def scores(reference, candidate):
    if reference.size != candidate.size:
        raise ValueError("Image dimensions differ")
    a, b = reference.convert("L"), candidate.convert("L")
    error = ImageChops.difference(a, b)
    means, squares = study._means, study._SQUARES
    rows = zip(
        means(a.convert("F")),
        means(b.convert("F")),
        means(a.point(squares, "F")),
        means(b.point(squares, "F")),
        means(error.point(squares, "F")),
        strict=True,
    )
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    out = []
    for x, y, xx, yy, dd in rows:
        spread = (xx - x * x) + (yy - y * y)
        diff = dd - (x - y) ** 2
        mean = (2 * x * y + c1) / (x * x + y * y + c1)
        out.append(mean * ((spread - diff + c2) / (spread + c2)))
    return out


def mask(size, rects):
    for r in rects:
        x, y, u, v = r
        if not (
            0 <= x < u <= size[0]
            and 0 <= y < v <= size[1]
            and x % 16 == y % 16 == 0
            and (u == size[0] or u % 16 == 0)
            and (v == size[1] or v % 16 == 0)
        ):
            raise ValueError("Bad aligned region")
    return [
        any(x <= i < u and y <= j < v for x, y, u, v in rects)
        for j in range(0, size[1], 16)
        for i in range(0, size[0], 16)
    ]
