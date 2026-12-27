"""Closed counterclockwise outlines for webs and plates. Pure Python."""

from math import cos, hypot, pi, sin, tau


def circle(radius, count, center=(0, 0), start=0.0):
    x, y = center
    return [
        (x + radius * cos(start + tau * i / count), y + radius * sin(start + tau * i / count))
        for i in range(count)
    ]


def _trim(side, cut, reverse=False):
    """Drop a length from one end of a polyline."""
    line = side[::-1] if reverse else list(side)
    left = cut
    while len(line) > 2:
        step = hypot(line[1][0] - line[0][0], line[1][1] - line[0][1])
        if step > left:
            break
        left -= step
        line.pop(0)
    (ax, ay), (bx, by) = line[:2]
    k = min(left / hypot(bx - ax, by - ay), 0.9)
    line[0] = (ax + k * (bx - ax), ay + k * (by - ay))
    return line[::-1] if reverse else line


def fillet(sides, cut, steps=9):
    """Join polylines end to end, easing every corner over the given length."""
    trimmed = [_trim(_trim(s, cut), cut, True) for s in sides]
    out = []
    for i, side in enumerate(trimmed):
        out.extend(side)
        (ax, ay), (cx, cy) = side[-1], trimmed[(i + 1) % len(sides)][0]
        bx, by = sides[i][-1]
        for j in range(1, steps):
            t = j / steps
            # A rational curve with this weight is close to a circular corner.
            a, b, c = (1 - t) ** 2, 1.42 * t * (1 - t), t * t
            w = a + b + c
            out.append(((a * ax + b * bx + c * cx) / w, (a * ay + b * by + c * cy) / w))
    return out


def ports(design, inner, outer):
    """Openings that leave the requested spokes between two radii."""
    kind = design["kind"]
    if kind == "bores":
        n, r = design["count"], (inner + outer) / 2
        size = design["fill"] * min((outer - inner) / 2, r * sin(pi / n))
        return [circle(size, 72, (r * cos(tau * i / n), r * sin(tau * i / n))) for i in range(n)]
    if kind != "spokes":
        raise ValueError("Unknown web design")
    n, sweep = design["count"], design["sweep"]
    foot, tip = design["width"]
    span = outer - inner

    def edge(sign, r):
        u = (r - inner) / span
        half = (foot + (tip - foot) * u) / 2
        return sweep * (u - 0.5) + sweep * 0.35 * (u - u * u) + sign * half / r

    out = []
    for i in range(n):
        a, b = tau * i / n, tau * (i + 1) / n
        radii = [inner + span * j / 28 for j in range(29)]

        def at(r, angle):
            return r * cos(angle), r * sin(angle)

        rise = [at(r, b + edge(-1, r)) for r in radii]
        fall = [at(r, a + edge(1, r)) for r in reversed(radii)]
        start, stop = b + edge(-1, outer), a + edge(1, outer)
        over = [at(outer, start + (stop - start) * j / 28) for j in range(29)]
        start, stop = a + edge(1, inner), b + edge(-1, inner)
        under = [at(inner, start + (stop - start) * j / 14) for j in range(15)]
        out.append(fillet([under, rise, over, fall], design["corner"])[::-1])
    return out


def offset(loop, distance):
    """Move a counterclockwise outline outwards along its vertex normals."""
    n, out = len(loop), []
    for i, (x, y) in enumerate(loop):
        (ax, ay), (bx, by) = loop[i - 1], loop[(i + 1) % n]
        p, q = hypot(x - ax, y - ay), hypot(bx - x, by - y)
        ux, uy = (y - ay) / p, (ax - x) / p
        vx, vy = (by - y) / q, (x - bx) / q
        k = distance / max(1 + ux * vx + uy * vy, 0.3)
        out.append((x + k * (ux + vx), y + k * (uy + vy)))
    return out


def inside(point, loop):
    x, y = point
    hit = False
    for (ax, ay), (bx, by) in zip(loop, loop[1:] + loop[:1]):
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            hit = not hit
    return hit
