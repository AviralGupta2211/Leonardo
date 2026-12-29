"""Shapes of the three clear objects, as rings of points, and the parts that go with them."""

import numpy as np

SIDES = 224


class Surface:
    """A closed or open skin made of rings. Each ring has half width, half depth and squareness."""

    def __init__(self, rows, sides=SIDES):
        # z, a, b, p. The exponent p is 2 for an ellipse and grows towards a rectangle.
        self.rows = np.array(rows, float)
        self.sides = sides
        body = self.rows[np.argmax(self.rows[:, 1])]
        fine = np.linspace(0, 2 * np.pi, 20001)
        x, y = self._ring(body, fine)
        way = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
        even = np.interp(np.linspace(0, way[-1], sides, endpoint=False), way, fine)
        flat = np.linspace(0, 2 * np.pi, sides, endpoint=False)
        self.angles = 0.7 * even + 0.3 * flat

    @staticmethod
    def _ring(row, t):
        _, a, b, p = row
        c, s = np.cos(t), np.sin(t)
        return (
            a * np.sign(c) * np.abs(c) ** (2 / p),
            b * np.sign(s) * np.abs(s) ** (2 / p),
        )

    def mesh(self, name, materials, pick=None, close=(True, True), flip=False):
        import bpy

        verts, faces, slots = [], [], []
        n = self.sides
        for row in self.rows:
            x, y = self._ring(row, self.angles)
            verts += [(u, v, row[0]) for u, v in zip(x, y)]
        for r in range(len(self.rows) - 1):
            for i in range(n):
                j = (i + 1) % n
                faces.append((r * n + i, r * n + j, (r + 1) * n + j, (r + 1) * n + i))
                slots.append(pick(r) if pick else 0)
        for end, on in ((0, close[0]), (len(self.rows) - 1, close[1])):
            if not on:
                continue
            verts.append((0, 0, self.rows[end][0]))
            hub = len(verts) - 1
            for i in range(n):
                j = (i + 1) % n
                a, b = end * n + i, end * n + j
                faces.append((hub, b, a) if end == 0 else (hub, a, b))
                slots.append(pick(-1 if end == 0 else -2) if pick else 0)
        if flip:
            faces = [f[::-1] for f in faces]
        data = bpy.data.meshes.new(name)
        data.from_pydata(verts, [], faces)
        for m in materials:
            data.materials.append(m)
        data.polygons.foreach_set("material_index", slots)
        data.polygons.foreach_set("use_smooth", [True] * len(faces))
        data.update()
        return data

    def front(self, x, z):
        """Distance of the outer skin in front of the middle plane, at this place."""
        a, b, p = (np.interp(z, self.rows[:, 0], self.rows[:, i]) for i in (1, 2, 3))
        return b * np.maximum(1 - np.abs(np.clip(x / a, -1, 1)) ** p, 0) ** (1 / p)


def bend(start, end, across, n=10):
    """Points of a quarter turn from (z, inset) start to end. Across tells which moves first."""
    t = np.linspace(0, np.pi / 2, n)
    first, second = np.sin(t), 1 - np.cos(t)
    dz, dr = end[0] - start[0], end[1] - start[1]
    if across:
        return [(start[0] + dz * v, start[1] + dr * u) for u, v in zip(first, second)]
    return [(start[0] + dz * u, start[1] + dr * v) for u, v in zip(first, second)]


def rows(outline, a, b, p, neck):
    """Outline points (z, inset) become rings. Towards the neck the ring turns into a circle."""
    out = []
    for z, inset in outline:
        t = np.clip(inset / (a - neck), 0, 1)
        w = a - inset
        d = max(b - inset * (b - 0.02) / (a - 0.02), 0) if inset < 0.05 else None
        early = b - 0.05 * (b - 0.02) / (a - 0.02)
        if d is None:
            k = np.clip((inset - 0.05) / (a - neck - 0.05), 0, 1)
            d = min(early * (1 - k) + neck * k, w) if neck < early else early
        s = t * t * (3 - 2 * t)
        out.append((z, w, d, p * (1 - s) + 2 * s))
    return out


def atomizer():
    """A heavy rounded slab with a thick foot. Outer skin and inner skin."""
    a, b, p, neck = 0.29, 0.175, 4.6, 0.088
    e = a - neck
    outer = [(0.0, 0.09), (0.0, 0.05), *bend((0.0, 0.05), (0.045, 0.0), True, 9)]
    outer += [(z, 0.0) for z in np.linspace(0.08, 0.60, 16)]
    outer += bend((0.62, 0.0), (0.735, 0.15), False, 16)[0:]
    outer += bend((0.735, 0.15), (0.79, e), True, 9)[1:] + [(0.80, e), (0.86, e)]
    out = rows(outer, a, b, p, neck)
    ai, bi, ni = a - 0.042, b - 0.036, 0.055
    inner = [(0.135, 0.10), (0.135, 0.06), *bend((0.135, 0.06), (0.185, 0.0), True, 9)]
    inner += [(z, 0.0) for z in np.linspace(0.21, 0.585, 14)]
    inner += bend((0.60, 0.0), (0.70, 0.13), False, 14)
    inner += [(0.735, ai - ni), (0.86, ai - ni)]
    return Surface(out), Surface(rows(inner, ai, bi, p - 0.4, ni))


def carafe():
    """The second object: round, narrow at the top, with a wide foot."""
    def smooth(points, n):
        z = [q[0] for q in points]
        way = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(np.array(points), axis=0).T))])
        t = np.linspace(0, way[-1], n)
        zz, rr = np.interp(t, way, z), np.interp(t, way, [q[1] for q in points])
        for _ in range(12):
            zz[1:-1] = (zz[:-2] + 2 * zz[1:-1] + zz[2:]) / 4
            rr[1:-1] = (rr[:-2] + 2 * rr[1:-1] + rr[2:]) / 4
        return [(z, r, r, 2.0) for z, r in zip(zz, rr)]

    outer = [(0, 0.20), (0, 0.33), (0.04, 0.385), (0.16, 0.40), (0.34, 0.33), (0.52, 0.17)]
    outer += [(0.64, 0.105), (0.80, 0.105), (0.86, 0.14)]
    inner = [(0.075, 0.12), (0.075, 0.27), (0.11, 0.345), (0.18, 0.355), (0.34, 0.285)]
    inner += [(0.52, 0.13), (0.64, 0.072), (0.80, 0.072), (0.86, 0.11)]
    return Surface(smooth(outer, 70)), Surface(smooth(inner, 64))


def tumbler():
    """The third object: a low, open, nearly square glass with a very thick foot."""
    a, b, p = 0.33, 0.33, 5.0
    outer = [(0.0, 0.10), (0.0, 0.05), *bend((0.0, 0.05), (0.05, 0.0), True, 9)]
    outer += [(z, 0.0) for z in np.linspace(0.08, 0.62, 18)]
    outer += bend((0.625, 0.0), (0.637, 0.012), False, 6)
    ai, inner = a - 0.034, [(0.15, 0.12), (0.15, 0.07), *bend((0.15, 0.07), (0.21, 0.0), True, 9)]
    inner += [(z, 0.0) for z in np.linspace(0.24, 0.62, 14)]
    inner += [(0.637, -0.010)]
    return (Surface([(z, a - i, b - i, p) for z, i in outer]),
            Surface([(z, ai - i, ai - i, p) for z, i in inner]))


def cut(skin, level):
    """Rings below and above a level, both with a ring exactly on it."""
    r = skin.rows
    ring = [level, *(np.interp(level, r[:, 0], r[:, i]) for i in (1, 2, 3))]
    low, high = Surface.__new__(Surface), Surface.__new__(Surface)
    for part, keep in ((low, [*r[r[:, 0] < level], ring]), (high, [ring, *r[r[:, 0] > level]])):
        part.rows, part.sides, part.angles = np.array(keep), skin.sides, skin.angles
    return low, high


def lathe(points, sides=128):
    return Surface([(z, r, r, 2.0) for z, r in points], sides)


def ring_wall(z0, z1, inner, outer, soft=0.006):
    """Outline of a tube with softened edges, closed by the caller's own caps."""
    s = soft
    return [
        (z1 - s, inner), (z1, inner + s), (z1, outer - s), (z1 - s, outer),
        (z0 + s, outer), (z0, outer - s), (z0, inner + s), (z0 + s, inner),
    ]
