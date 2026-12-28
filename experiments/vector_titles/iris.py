"""Editable 1080p paths for the original artwork in experiments/iris/titles.py.

Keep the original tessellation in design pixels, before the rasterizer rounds to
its 4x grid. Only the two filled ellipses become new polygons (48 sides each).
"""

import math

_CENTER = 1428, 530
_FRAMES = range(277, 361)
_RADIUS = 38


def _keys(x, y, start, duration, dx=0, dy=0):
    """Sample the quintic reveal, including transparent lead-in and final hold."""
    keys = []
    for frame in _FRAMES:
        t = max(0.0, min(1.0, (frame - start) / duration))
        opacity = t * t * t * (10 + t * (-15 + 6 * t))
        position = [_CENTER[0] + x + dx * (1 - opacity), _CENTER[1] + y + dy * (1 - opacity)]
        keys.append({"frame": frame, "position": position, "opacity": opacity})
    return keys


def _layer(name, section, points, width, keys, *, letter=-1, closed=False, accent=False):
    return {
        "name": name,
        "section": section,
        "letter": letter,
        "palette": "accent" if accent else "primary",
        "color": [255, 151, 84] if accent else [245, 244, 236],
        "width": width,
        "closed": closed,
        "points": [list(point) for point in points],
        "keys": keys,
    }


def _oval(rx, ry, count=64):
    return [
        (rx * math.cos(i * math.tau / count), ry * math.sin(i * math.tau / count))
        for i in range(count)
    ]


def _curve(path, b, c, d):
    """Continue a stroke from its last vertex with the original 40 cubic samples."""
    a = path[-1]
    for i in range(1, 41):
        t = i / 40
        u = 1 - t
        path.append(
            tuple(
                a[k] * u**3 + 3 * b[k] * u * u * t + 3 * c[k] * u * t * t + d[k] * t**3
                for k in (0, 1)
            )
        )


def _blade(index, arrive):
    radius = 15.5 + 14 * (1 - arrive)
    angle = math.tau * index / 9 + 0.54 * (1 - arrive)
    start = [radius * math.cos(angle), radius * math.sin(angle)]
    # The chord through adjacent aperture vertices is perpendicular to their
    # angular bisector. Extend it in the forward direction to the outer ring.
    mid = angle + math.pi / 9
    x, y = math.cos(mid), math.sin(mid)
    offset = radius * math.cos(math.pi / 9)
    reach = math.sqrt(_RADIUS**2 - offset**2)
    return [start, [offset * x - reach * y, offset * y + reach * x]]


def _shutter():
    ring = _oval(_RADIUS, _RADIUS, 160)
    yield _layer("Ring", "shutter", ring, 3.4, _keys(0, -148, 277, 21), closed=True, accent=True)
    for i in range(9):
        keys = _keys(0, -148, 277, 21)
        for key in keys:
            key["points"] = _blade(i, key["opacity"])
        yield _layer(f"Blade {i + 1}", "shutter", keys[0]["points"], 3.2, keys, accent=True)


def _word():
    stem = [(0, -60), (0, 60)]
    bowl = [(0, 60), (0, -55), (43, -55)]
    _curve(bowl, (99, -55), (99, 14), (43, 14))
    bowl.append((0, 14))
    s = [(40, -43)]
    _curve(s, (23, -59), (-2, -65), (-25, -52))
    _curve(s, (-48, -38), (-41, -12), (-11, -5))
    _curve(s, (12, 1), (42, 4), (42, 28))
    _curve(s, (42, 67), (-20, 69), (-45, 41))

    for name, letter, path in (
        ("I Left", 0, stem),
        ("R Bowl", 1, bowl),
        ("R Slash", 1, [(44, 13), (82, 60)]),
        ("I Right", 2, stem),
        ("S", 3, s),
    ):
        x = (-211, -123, 48, 176)[letter]
        keys = _keys(x, -2, 280 + 2 * letter, 18, (letter - 1.5) * 13, 10)
        yield _layer(name, "word", path, 10, keys, letter=letter)


def _caption():
    def part(name, x, path, y=0, *, closed=False, filled=False, accent=False):
        return _layer(
            f"Caption {name}",
            "caption",
            path,
            0 if filled else 3.6,
            _keys(x, 117 + y, 292, 19, dy=5),
            closed=closed or filled,
            accent=accent,
        )

    five = [(20, -14), (3, -14), (2, 0)]
    _curve(five, (14, -6), (24, 0), (19, 10))
    _curve(five, (16, 18), (4, 18), (0, 12))
    yield part("5", -151, five)
    yield part("0", -110, _oval(10, 15.8), 1, closed=True)
    m = [(0, -6), (0, 16), (0, 3)]
    _curve(m, (0, -9), (15, -9), (15, 3))
    m.extend([(15, 16), (15, 3)])
    _curve(m, (15, -9), (30, -9), (30, 3))
    m.append((30, 16))
    yield part("m Left", -83, m)
    yield part("m Right", -42, m)
    yield part("Separator", 11, _oval(3.8, 3.8, 48), 3, filled=True, accent=True)
    f = [(4, 16), (4, -7)]
    _curve(f, (4, -17), (10, -17), (14, -15))
    yield part("f Stem", 32, f)
    yield part("f Bar", 32, [(0, -5), (14, -5)])
    yield part("Slash", 54, [(0, 20), (13, -19)])
    yield part("1", 79, [(0, -9), (8, -14), (8, 16)])
    yield part("Decimal", 106, _oval(2.65, 2.65, 48), 14, filled=True)
    yield part("8 Top", 132, _oval(8.3, 7.4), -7.5, closed=True)
    yield part("8 Bottom", 132, _oval(10.1, 8.6), 8, closed=True)


def layout():
    """Return fresh JSON data in paint order. Frame f is displayed at (f - 1) / 24."""
    return {
        "version": 1,
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "count": 360,
        "first": _FRAMES.start,
        "last": _FRAMES.stop - 1,
        "layers": [*_shutter(), *_word(), *_caption()],
    }
