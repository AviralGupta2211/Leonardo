"""Require a moving box to close a positive gap onto another box at full travel."""

from dataclasses import dataclass

from leonardo import fitting as f


@dataclass(frozen=True)
class Close:
    moving: str
    target: str
    face: str  # face of the target

    def check(self, a, b, unit):
        """Accept exact contact in grid units, within a nanometre after SI conversion."""
        k, sign = f.FACES[self.face]
        start, end, size = a
        base, stop, other = b
        half = (size[k] + other[k]) / 2
        before = sign * (start[k] - base[k]) - half
        after = sign * (end[k] - stop[k]) - half
        tolerance = 1e-9 * unit
        overlap = min(
            min(size[j], other[j], (size[j] + other[j]) / 2 - abs(end[j] - stop[j]))
            for j in range(3) if j != k
        )
        return {
            "passed": bool(before > tolerance and abs(after) <= tolerance and overlap > tolerance),
            "moving": self.moving,
            "target": self.target,
            "face": self.face,
            "start_gap_m": before / unit,
            "end_gap_m": after / unit,
            "end_overlap_m": overlap / unit,
        }


def _validate(parts, goals):
    if not goals:
        raise ValueError("missing event")
    for goal in goals:
        if (
            not isinstance(goal, Close)
            or goal.moving == goal.target
            or goal.face not in f.FACES
            or parts.get(goal.moving) != "box"
            or parts.get(goal.target) != "box"
        ):
            raise ValueError("closing event needs two distinct named boxes and a target face")


def inspect(plan, goals):
    goals = tuple(goals)
    index = {p["id"]: p for p in plan["parts"]}
    _validate({k: p["shape"] for k, p in index.items()}, goals)

    def row(name):
        p = index[name]
        return p["start"], p["end"], p["size"]

    return [g.check(row(g.moving), row(g.target), 1) for g in goals]


def _grid(p):
    return p.center, tuple(c + d for c, d in zip(p.center, p.move, strict=True)), p.part.dims


class _ClosureSearch(f._Search):
    def __init__(self, budget, goals):
        super().__init__(budget)
        self.goals = goals

    def descend(self, pending, placed):
        for g in self.goals:
            if g.moving in placed and g.target in placed:
                r = g.check(_grid(placed[g.moving]), _grid(placed[g.target]), f.SCALE)
                if not r["passed"]:
                    self.rejected["missed_closure:" + g.moving] += 1
                    return False
        return super().descend(pending, placed)


def solve(brief, goals, *, budget=50000):
    if type(budget) is not int or budget < 1:
        raise ValueError("positive search budget required")
    root, *children = f.parse(brief)
    goals = tuple(goals)
    _validate({m.name: m.shape for m in [root, *children]}, goals)
    placed = {root.name: f.Pose(root, (0, 0, root.dims[2] // 2), (0, 0, 0))}
    search = _ClosureSearch(budget, goals)
    ok = search.descend(children, placed)
    plan = f._verify(placed) if ok else None
    events = inspect(plan, goals) if ok else []
    if ok and not all(e["passed"] for e in events):
        raise ArithmeticError("grid and compiled contact event disagree")
    return {
        "status": "verified" if ok else ("budget" if search.exhausted else "infeasible"),
        "attempts": search.attempts,
        "rejections": dict(search.rejected),
        "plan": plan,
        "decisions": [f._decision(p) for p in placed.values()] if ok else [],
        "events": events,
    }
