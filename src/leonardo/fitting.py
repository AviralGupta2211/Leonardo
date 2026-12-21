"""Solve a small language of mount, contact and travel constraints in millimetres.

Search in integer quarter-millimetres. Independent floating-point graph compilation
and continuous verification check the published solution in SI units.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations, product

from leonardo.assembly import AXES, HIGH, LOW, At, Part, Plan, against, compile_assembly
from leonardo.swept import collisions

FACES = {
    "left": (0, LOW),
    "right": (0, HIGH),
    "front": (1, LOW),
    "back": (1, HIGH),
    "bottom": (2, LOW),
    "top": (2, HIGH),
}
FINISHES = frozenset(["teal", "rubber", "navy", "aluminum", "brass", "ivory", "oak"])
SCALE = 4000
MAX_PARTS = 64
MAX_CHOICES = 16


@dataclass(frozen=True)
class Mount:
    line: int
    name: str
    shape: str
    dims: tuple
    finish: str
    parent: str = ""
    faces: tuple = ()
    slots: tuple = ()
    moves: tuple = ()


def _options(word):
    fields = word.split("|")
    if len(fields) > MAX_CHOICES or len(set(fields)) != len(fields):
        raise ValueError("duplicate or excessive choices")
    return tuple(fields)


def _mm(word):
    if not re.fullmatch(r"[+-]?[0-9]{1,6}", word):
        raise ValueError("expected signed integer millimetres")
    return int(word) * 4


def _parse(words, line, known):
    is_root = not known
    if (len(words), words[0]) != ((7, "ground") if is_root else (14, "fit")):
        raise ValueError("expected one ground followed by explicit fit clauses")
    _, name, shape, x, y, z, finish, *tail = words
    if name in known or not re.fullmatch("[a-z][a-z0-9_]{0,25}", name):
        raise ValueError("invalid or repeated identity")
    dims = tuple(map(_mm, (x, y, z)))
    if min(dims) <= 0 or len(set(dims)) not in {
        "box": (1, 2, 3),
        "sphere": (1,),
        "cylinder": (2,),
    }.get(shape, ()):
        raise ValueError("invalid shape or size")
    if finish not in FINISHES:
        raise ValueError("unknown finish")
    if is_root:
        return Mount(line, name, shape, dims, finish)
    onto, parent, side, u, v, du, dv = tail
    faces = _options(side)
    if onto != "onto" or parent not in known or any(face not in FACES for face in faces):
        raise ValueError("invalid attachment")
    slots = tuple(None if w == "*" else tuple(map(_mm, _options(w))) for w in (u, v))
    return Mount(line, name, shape, dims, finish, parent, faces, slots, (_mm(du), _mm(dv)))


def parse(brief):
    known = set()
    requests = []
    for line, raw in enumerate(brief.splitlines(), 1):
        words = raw.split()
        if words:
            if len(known) >= MAX_PARTS:
                raise ValueError("too many clauses")
            try:
                part = _parse(words, line, known)
            except ValueError as error:
                raise ValueError(f"line {line}: {error}") from error
            requests.append(part)
            known.add(part.name)
    if len(known) < 2:
        raise ValueError("an assembly needs ground and at least one attachment")
    return requests


@dataclass(frozen=True)
class Pose:
    part: Mount
    center: tuple
    move: tuple
    face: str = "ground"
    offset: tuple = (0, 0)


def _choices(options, gap):
    if options is not None:
        return options
    interval = max(gap // 4, 0)
    return tuple(dict.fromkeys(i * interval for i in (0, -1, 1, -2, 2)))


def _placements(spec, parent):
    for face in spec.faces:
        normal, sign = FACES[face]
        tangent = [k for k in range(3) if k != normal]
        center = list(parent.center)
        center[normal] += sign * (parent.part.dims[normal] + spec.dims[normal]) // 2
        move = list(parent.move)
        slots = []
        for k, travel, options in zip(tangent, spec.moves, spec.slots, strict=True):
            move[k] += travel
            slots.append(_choices(options, parent.part.dims[k] - spec.dims[k]))
        for offsets in product(*slots):
            for k, off in zip(tangent, offsets, strict=True):
                center[k] = parent.center[k] + off
            yield Pose(spec, tuple(center), tuple(move), face, offsets)


def _contact(p, parent):
    axes = [i for i in range(3) if i != FACES[p.face][0]]
    return all(
        2 * max(abs(u), abs(u + du)) < parent.part.dims[i] + p.part.dims[i]
        for i, u, du in zip(axes, p.offset, p.part.moves, strict=True)
    )


def interferes(a, b):
    """Find where the maximum signed separation is negative.

    Six affine separations have a convex upper envelope. A minimum is at
    an endpoint or a pairwise line intersection. Test by cross multiplication,
    without time sampling or floating-point division.
    """
    lines = []
    for i in range(3):
        radius = a.part.dims[i] + b.part.dims[i]
        d = 2 * (a.center[i] - b.center[i])
        v = 2 * (a.move[i] - b.move[i])
        for sign in (-1, 1):
            offset = sign * d - radius
            slope = sign * v
            if min(offset, offset + slope) >= 0:
                return False
            lines.append((offset, slope))
    if max(x for x, _ in lines) < 0 or max(x + v for x, v in lines) < 0:
        return True
    for (x, v), (y, w) in combinations(lines, 2):
        n, d = y - x, v - w
        if d < 0:
            n, d = -n, -d
        if 0 < n < d and all(offset * d + slope * n < 0 for offset, slope in lines):
            return True
    return False


def _reason(p, placed):
    if not _contact(p, placed[p.part.parent]):
        return "lost_contact"
    if 2 * (p.center[2] + min(0, p.move[2])) < p.part.dims[2]:
        return "below_ground"
    for name, q in placed.items():
        if interferes(p, q):
            return "collision:" + name
    return None


def _verify(placed):
    plan = Plan()
    for p in placed.values():
        m = p.part
        spec = Part(m.name, m.shape, tuple(d / SCALE for d in m.dims), m.finish)
        if not m.parent:
            plan.add(spec, x=At(), y=At(), z=At(own=LOW))
        else:
            normal, sign = FACES[p.face]
            anchors = {AXES[normal]: against(m.parent, sign)}
            axes = [axis for k, axis in enumerate(AXES) if k != normal]
            for axis, off, travel in zip(axes, p.offset, m.moves, strict=True):
                anchors[axis] = At(m.parent, offset=off / SCALE, travel=travel / SCALE)
            plan.add(spec, **anchors)
    result = compile_assembly(plan)
    for part in result["parts"]:
        p = placed[part["id"]]
        for k in range(3):
            for t, field_name in enumerate(("start", "end")):
                expected = (p.center[k] + t * p.move[k]) / SCALE
                if abs(expected - part[field_name][k]) > 1e-9:
                    raise ArithmeticError("graph and search disagree")
    if collisions(result):
        raise ArithmeticError("independent continuous verifier disagrees")
    return result


@dataclass
class _Search:
    budget: int
    attempts: int = 0
    backtracks: int = 0
    rejected: Counter = field(default_factory=Counter)
    examples: list = field(default_factory=list)
    exhausted: bool = False

    def descend(self, pending, placed):
        if not pending:
            return True
        spec = pending[0]
        for trial in _placements(spec, placed[spec.parent]):
            if self.attempts >= self.budget:
                self.exhausted = True
                break
            self.attempts += 1
            why = _reason(trial, placed)
            if why is not None:
                self.rejected[why] += 1
                if len(self.examples) < 12:
                    self.examples.append({**_decision(trial), "reason": why})
                continue
            placed[spec.name] = trial
            if self.descend(pending[1:], placed):
                return True
            self.backtracks += 1
            del placed[spec.name]
            if self.exhausted:
                break
        return False


def _decision(p):
    return {
        "id": p.part.name,
        "line": p.part.line,
        "face": p.face,
        "offset_mm": [v / 4 for v in p.offset],
    }


def solve(brief, *, budget=50000):
    """Return a complete verified assembly or explicit reason for no delivery."""
    if type(budget) is not int or budget <= 0:
        raise ValueError("positive integer search budget required")
    root, *children = parse(brief)
    placed = {root.name: Pose(root, (0, 0, root.dims[2] // 2), (0, 0, 0))}
    search = _Search(budget)
    ok = search.descend(children, placed)
    return {
        "status": "verified" if ok else ("budget" if search.exhausted else "infeasible"),
        "clause_count": 1 + len(children),
        "attempts": search.attempts,
        "backtracks": search.backtracks,
        "rejections": dict(search.rejected),
        "examples": search.examples,
        "decisions": [_decision(p) for p in placed.values()] if ok else [],
        "plan": _verify(placed) if ok else None,
    }
