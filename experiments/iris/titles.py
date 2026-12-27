"""Original IRIS vector wordmark. Rasterize its own straight-alpha title layer at 24 fps."""

import math
from pathlib import Path

from PIL import Image, ImageDraw

CREAM = (245, 244, 236)
COPPER = (255, 151, 84)


def ease(t):
    t = max(0, min(1, t))
    return t * t * t * (10 + t * (-15 + 6 * t))


def arc(a, b, c, d):
    """Tessellate a cubic in design space. No external typeface or logo."""
    result = []
    for i in range(1, 41):
        t = i / 40
        u = 1 - t
        result.append(
            tuple(
                a[k] * u**3 + 3 * b[k] * u * u * t + 3 * c[k] * u * t * t + d[k] * t**3
                for k in (0, 1)
            )
        )
    return result


def title(frame, width=1920, *, center=1428, accent=COPPER):
    if not 277 <= frame <= 360 or width < 320 or width % 32:
        raise ValueError("expected a 16:9 end card on frames 277..360")
    # Local design crop reduces the cost of a 4x coverage mask.
    ss = 4
    unit = width / 1920
    k = unit * ss
    w, h = round(640 * unit), round(468 * unit)
    canvas = Image.new("RGBA", (w * ss, h * ss))
    draw = ImageDraw.Draw(canvas)

    def line(points, weight, amount=1, color=CREAM):
        if amount <= 0:
            return
        coords = [(round((x + 320) * k), round((y + 234) * k)) for x, y in points]
        draw.line(
            coords,
            fill=(*color, round(255 * amount)),
            width=max(1, round(weight * k)),
            joint="curve",
        )

    def dot(x, y, r, amount=1, color=CREAM):
        x = (x + 320) * k
        y = (y + 234) * k
        r *= k
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(*color, round(255 * amount)))

    def oval(x, y, a, b, weight, amount):
        line(
            [
                (x + a * math.cos(i * math.tau / 64), y + b * math.sin(i * math.tau / 64))
                for i in range(65)
            ],
            weight,
            amount,
        )

    t = frame - 277
    # Nine blades, continuous between outer and inner tangencies.
    arrive = ease(t / 21)
    outer = 38
    rad = 15.5 + 14 * (1 - arrive)
    line(
        [
            (outer * math.cos(j * math.tau / 160), outer * math.sin(j * math.tau / 160) - 148)
            for j in range(161)
        ],
        3.4,
        arrive,
        accent,
    )
    for i in range(9):
        a = math.tau * i / 9 + 0.54 * (1 - arrive)
        b = a + math.tau / 9
        p = (rad * math.cos(a), rad * math.sin(a) - 148)
        q = (rad * math.cos(b), rad * math.sin(b) - 148)
        # Extend one side of the aperture until it meets the circular perimeter.
        x, y = (q[0] - p[0]) / math.dist(p, q), (q[1] - p[1]) / math.dist(p, q)
        d = q[0] * x + (q[1] + 148) * y
        length = math.sqrt(outer**2 - rad**2 + d * d) - d
        line([p, (q[0] + length * x, q[1] + length * y)], 3.2, arrive, accent)

    # Baselines at -60, +57. Each letter settles on its own clock.
    for i, anchor in enumerate((-211, -123, 48, 176)):
        reveal = ease((t - 3 - 2 * i) / 18)
        dx = anchor + (i - 1.5) * (13 - 13 * reveal)
        dy = 10 * (1 - reveal) - 2

        def glyph(points, dx=dx, dy=dy, reveal=reveal):
            line([(x + dx, y + dy) for x, y in points], 10, reveal)

        if i in (0, 2):
            glyph([(0, -60), (0, 60)])
        elif i == 1:
            bowl = [(0, 60), (0, -55), (43, -55)]
            bowl += arc(bowl[-1], (99, -55), (99, 14), (43, 14))
            glyph([*bowl, (0, 14)])
            glyph([(44, 13), (82, 60)])
        else:
            s = [(40, -43)]
            for v1, v2, p in (
                ((23, -59), (-2, -65), (-25, -52)),
                ((-48, -38), (-41, -12), (-11, -5)),
                ((12, 1), (42, 4), (42, 28)),
                ((42, 67), (-20, 69), (-45, 41)),
            ):
                s += arc(s[-1], v1, v2, p)
            glyph(s)

    # Optical specification in a second original stroke alphabet.
    reveal = ease((t - 15) / 19)
    y = 117 + 5 * (1 - reveal)

    def caption(x, points):
        line([(x + u, y + v) for u, v in points], 3.6, reveal)

    five = [(20, -14), (3, -14), (2, 0)]
    five += arc(five[-1], (14, -6), (24, 0), (19, 10))
    five += arc(five[-1], (16, 18), (4, 18), (0, 12))
    caption(-151, five)
    oval(-110, y + 1, 10, 15.8, 3.6, reveal)
    for x in (-83, -42):
        m = [(0, -6), (0, 16), (0, 3)]
        m += arc(m[-1], (0, -9), (15, -9), (15, 3))
        m += [(15, 16), (15, 3)]
        m += arc(m[-1], (15, -9), (30, -9), (30, 3))
        caption(x, [*m, (30, 16)])
    dot(11, y + 3, 3.8, reveal, accent)
    caption(32, [(4, 16), (4, -7), *arc((4, -7), (4, -17), (10, -17), (14, -15))])
    caption(32, [(0, -5), (14, -5)])
    caption(54, [(0, 20), (13, -19)])
    caption(79, [(0, -9), (8, -14), (8, 16)])
    dot(106, y + 14, 2.65, reveal)
    oval(132, y - 7.5, 8.3, 7.4, 3.6, reveal)
    oval(132, y + 8, 10.1, 8.6, 3.6, reveal)
    layer = Image.new("RGBA", (width, width * 9 // 16))
    layer.paste(
        canvas.resize((w, h), Image.Resampling.LANCZOS),
        (round(center * unit) - w // 2, round(530 * unit) - h // 2),
    )
    return layer


def make_titles(folder: Path, width=1920):
    folder.mkdir(mode=0o700)
    for frame in range(277, 361):
        with (folder / f"{frame:04}.png").open("xb") as f:
            title(frame, width).save(f, format="PNG", compress_level=2)
