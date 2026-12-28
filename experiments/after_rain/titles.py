"""Original drawn capitals over the last 32 pictures. Coordinates in 1080p pixels.

The letter outlines are our own. The cut holds a transparent, straight-alpha
image strip. Make another take to change the placement, typography or fade.
"""

from dataclasses import dataclass, fields

from .records import fresh, need
from .vse import END, TITLE

ADVANCE = {"A": 92, "F": 69, "T": 82, "E": 71, "R": 84, "I": 31, "N": 94, " ": 43}
PAIRS = {"AF": -4, "FT": -3, "TE": -2, "RA": -5, "AI": -1, "IN": 0}
INK = {"pearl": (246, 240, 217), "mist": (214, 240, 243), "sun": (250, 213, 143)}


@dataclass(frozen=True)
class Art:
    x: int = 550
    y: int = 587
    height: int = 69
    tracking: int = 34
    start: int = 209
    fade: int = 8
    color: str = "pearl"
    design: str = "line"

    def __post_init__(self):
        for field in fields(self):
            if field.name not in ("color", "design"):
                need(type(getattr(self, field.name)) is int, "integer title parameters")
        need(
            isinstance(self.color, str)
            and self.color in INK
            and self.design in ("line", "stack", "off"),
            "title treatment",
        )
        need(55 <= self.height <= 114 and 8 <= self.tracking <= 55, "letter metrics")
        need(TITLE <= self.start and 1 <= self.fade <= 16 and self.start + self.fade <= 229, "fade")
        for text, x, y, cap in self.rows():
            side = (self.length(text) + 4) * cap / 200
            need(
                96 <= x - side and x + side <= 1824 and 54 <= y - 3 and y + cap + 3 <= 1026,
                "outside title safe area",
            )

    def length(self, text):
        return sum(a for _, a in self.advances(text)) - self.tracking

    def advances(self, text):
        for i, glyph in enumerate(text):
            yield glyph, ADVANCE[glyph] + self.tracking + PAIRS.get(text[i : i + 2], 0)

    def rows(self):
        h = self.height
        if self.design == "off":
            return
        if self.design == "stack":
            yield "AFTER", self.x, self.y - 1.04 * h, h * 0.69
            yield "RAIN", self.x, self.y + 0.04 * h, h
        else:
            yield "AFTER RAIN", self.x, self.y - h / 2, h

    def opacity(self, frame):
        t = min(1, max(0, (frame - self.start + 1) / self.fade))
        return 0 if self.design == "off" else t * t * (3 - 2 * t)


def draw(g, polygon):
    """Optical serifs, fine horizontals and slightly splayed downstrokes."""

    def stem(x):
        for y, d in ((0, 1), (100, -1)):
            polygon(
                (x - 10, y),
                (x + 21, y),
                (x + 21, y + 2.2 * d),
                (x + 13, y + 3.4 * d),
                (x + 11, y + 9 * d),
                (x, y + 9 * d),
                (x - 2, y + 3.4 * d),
                (x - 10, y + 2.2 * d),
            )
        polygon((x, 3), (x + 11, 3), (x + 11, 97), (x, 97))

    if g == "A":
        polygon(
            (5, 98), (45, -1), (50, -1), (13, 93), (14, 96), (23, 98), (23, 100), (0, 100), (0, 98)
        )
        polygon(
            (45, 2),
            (50, -1),
            (88, 97),
            (92, 98),
            (92, 100),
            (61, 100),
            (61, 98),
            (70, 96),
            (70, 92),
            (42, 15),
        )
        polygon((24, 62), (68, 62), (69, 66), (22, 66))
    elif g == "T":
        stem(35.5)
        polygon(
            (1, 0), (81, 0), (82, 19), (80, 19), (75, 7), (67, 4), (15, 4), (7, 7), (2, 19), (0, 19)
        )
    elif g in "EF":
        stem(10)
        polygon((15, 0), (66, 0), (68, 18), (66, 18), (59, 6), (51, 4), (15, 4))
        polygon(
            (15, 46),
            (48, 46),
            (53, 43),
            (55, 35),
            (57, 35),
            (57, 61),
            (55, 61),
            (53, 53),
            (48, 50),
            (15, 50),
        )
        if g == "E":
            polygon((15, 96), (53, 96), (61, 93), (69, 80), (71, 80), (67, 100), (15, 100))
    elif g == "I":
        stem(10)
    elif g == "N":
        polygon(
            (10, 1),
            (14, 1),
            (14, 92),
            (17, 96),
            (26, 98),
            (26, 100),
            (0, 100),
            (0, 98),
            (8, 96),
            (10, 92),
        )
        polygon((0, 0), (22, 0), (81, 80), (81, 101), (78, 101), (9, 7), (5, 3), (0, 2))
        polygon(
            (68, 0),
            (94, 0),
            (94, 2),
            (86, 4),
            (84, 9),
            (84, 101),
            (79, 101),
            (79, 8),
            (77, 4),
            (68, 2),
        )
    elif g == "R":
        stem(10)

        def curve(p, b, c, q):
            for i in range(33):
                u = i / 32
                v = 1 - u
                yield tuple(
                    v**3 * p[j] + 3 * v * v * u * b[j] + 3 * v * u * u * c[j] + u**3 * q[j]
                    for j in range(2)
                )

        polygon(
            (18, 0),
            *curve((35, 0), (62, 0), (70, 11), (70, 24)),
            *curve((70, 24), (70, 46), (51, 54), (31, 54)),
            (18, 54),
            (18, 50),
            *curve((30, 50), (49, 50), (57, 42), (57, 26)),
            *curve((57, 26), (57, 10), (49, 4), (32, 4)),
            (18, 4),
        )
        polygon(
            (33, 51),
            (46, 50),
            *curve((46, 50), (57, 57), (73, 99), (84, 98)),
            (84, 100),
            *curve((84, 100), (61, 105), (60, 95), (44, 69)),
        )


def matte(art, width=1920):
    from math import ceil, floor

    from PIL import Image, ImageDraw

    need(width in (320, 1920), "supported conform sizes are 320 or 1920")
    mask = Image.new("L", (width, width * 9 // 16))
    k = width / 1920
    scale = 8 if width == 1920 else 24
    for text, center, top, cap in art.rows():
        pen = center - art.length(text) * cap / 200
        left = floor(k * pen) - 4
        y = floor(k * top) - 4
        w = ceil(k * art.length(text) * cap / 100) + 8
        h = ceil(k * cap) + 8
        sheet = Image.new("L", (scale * w, scale * h))
        brush = ImageDraw.Draw(sheet)

        def shape(*points, pos=pen, offset=top, letter=cap / 100, x0=left, y0=y, out=brush):
            out.polygon(
                [
                    (
                        round(scale * (k * (pos + letter * u) - x0)),
                        round(scale * (k * (offset + letter * v) - y0)),
                    )
                    for u, v in points
                ],
                fill=255,
            )

        for glyph, advance in art.advances(text):
            if glyph != " ":
                draw(glyph, lambda *points, x=pen: shape(*points, pos=x))
            pen += cap * advance / 100
        mask.paste(sheet.resize((w, h), Image.Resampling.LANCZOS), (left, y))
    return mask


def overlay(art, mask, f):
    from PIL import Image

    layer = Image.new("RGBA", mask.size, INK[art.color] + (0,))
    gain = art.opacity(f)
    layer.putalpha(mask.point([round(v * gain) for v in range(256)]))
    return layer


def produce(path, art, width):
    """Produce a sequence inside the staging directory of the cut."""
    fresh(path).mkdir(mode=0o700)
    mask = matte(art, width)
    for f in range(TITLE, END):
        with (path / f"{f:04}.png").open("xb") as out:
            overlay(art, mask, f).save(out, "PNG", compress_level=3)
