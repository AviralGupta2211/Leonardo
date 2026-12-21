"""Compile axis-aligned assemblies with linear translation in metres, Z up.

Each equation relates two bounding-box anchors on one axis. Solve the three
graphs independently, so a support can determine height while the supported
part determines lateral placement. Redundant paths must agree at both poses.
"""

from collections import defaultdict, deque
from dataclasses import dataclass, field
from math import isfinite
from sys import float_info

LOW, CENTER, HIGH = -1, 0, 1
AXES = "xyz"
EPS = 1e-9


@dataclass(frozen=True)
class Part:
    id: str
    shape: str
    size: tuple[float, float, float]
    finish: str


@dataclass(frozen=True)
class At:
    """Place own anchor at reference side + offset + t * travel, 0 <= t <= 1.

    A missing reference denotes the world origin. LOW and HIGH select the
    negative and positive faces. The default anchor on either part is CENTER.
    """

    reference: str | None = None
    side: int = CENTER
    own: int = CENTER
    offset: float = 0
    travel: float = 0
    contact: bool = False


def against(reference: str, side: int) -> At:
    """Abut a face and require positive overlap along both other axes."""
    return At(reference, side, -side, contact=True)


@dataclass
class Plan:
    parts: list[Part] = field(default_factory=list)
    constraints: list[tuple[str, str, At]] = field(default_factory=list)

    # Pairs of nested bounding boxes that must stay engaged during travel.
    overlaps: list[tuple[str, str]] = field(default_factory=list)

    def add(self, part: Part, *, x: At, y: At, z: At) -> None:
        self.parts.append(part)
        self.constraints.extend((part.id, axis, at) for axis, at in zip(AXES, (x, y, z)))


def _finite(value):
    return type(value) in (int, float) and -float_info.max <= value <= float_info.max


def _index(parts):
    result = {}
    for part in parts:
        if not isinstance(part.id, str) or not part.id or part.id in result:
            raise ValueError(f"Invalid or duplicate part id: {part.id!r}")
        if not isinstance(part.finish, str) or not part.finish:
            raise ValueError(f"Missing finish for {part.id}")
        if len(part.size) != 3 or any(not _finite(v) or v <= 0 for v in part.size):
            raise ValueError(f"Invalid size for {part.id}")
        # Exactly one equal pair identifies the cylinder diameter unambiguously.
        distinct = {"box": (1, 2, 3), "sphere": (1,), "cylinder": (2,)}
        if len(set(part.size)) not in distinct.get(part.shape, ()):
            raise ValueError(f"Invalid shape or dimensions for {part.id}")
        result[part.id] = part
    if not result:
        raise ValueError("Empty assembly")
    return result


def _solve(axis, edges, parts):
    # Each edge carries a signed difference in centres at t=0 and t=1.
    poses = {None: (0.0, 0.0)}
    queue = deque([None])
    while queue:
        source = queue.popleft()
        for target, start, end in edges[source]:
            candidate = (poses[source][0] + start, poses[source][1] + end)
            if not all(map(isfinite, candidate)):
                raise ValueError(f"Non-finite position on {axis}")
            if target not in poses:
                poses[target] = candidate
                queue.append(target)
            elif any(abs(a - b) > EPS for a, b in zip(poses[target], candidate)):
                raise ValueError(f"Conflicting {axis} constraints between {source} and {target}")
    missing = parts.keys() - poses.keys()
    if missing:
        raise ValueError(f"Unanchored {axis} for {sorted(missing)}")
    return poses


def compile_assembly(plan: Plan) -> dict:
    """Return world bounding dimensions and endpoint centres for linear interpolation."""
    parts = _index(plan.parts)
    graphs = {axis: defaultdict(list) for axis in AXES}
    for name, axis, at in plan.constraints:
        ref = at.reference
        if name not in parts or (ref is not None and ref not in parts):
            raise ValueError(f"Unknown part in constraint: {name}, {ref}")
        if axis not in graphs or at.side not in (-1, 0, 1) or at.own not in (-1, 0, 1):
            raise ValueError(f"Invalid axis or anchor for {name}")
        if not _finite(at.offset) or not _finite(at.travel):
            raise ValueError(f"Invalid offset or travel for {name}")
        if at.contact and (
            ref is None or not at.side or at.own != -at.side or at.offset or at.travel
        ):
            raise ValueError(f"Invalid contact for {name}")
        i = AXES.index(axis)
        base = 0 if ref is None else at.side * parts[ref].size[i] / 2
        delta = base - at.own * parts[name].size[i] / 2 + at.offset
        graphs[axis][ref].append((name, delta, delta + at.travel))
        graphs[axis][name].append((ref, -delta, -delta - at.travel))

    poses = {axis: _solve(axis, edges, parts) for axis, edges in graphs.items()}
    # Relative motion is affine, so endpoint overlap implies overlap throughout.
    checks = [(a, b, None) for a, b in plan.overlaps]
    checks.extend((name, at.reference, axis) for name, axis, at in plan.constraints if at.contact)
    for name, ref, normal in checks:
        if name not in parts or ref not in parts:
            raise ValueError(f"Unknown part in overlap: {name}, {ref}")
        for i, axis in enumerate(AXES):
            if axis == normal:
                continue
            limit = (parts[name].size[i] + parts[ref].size[i]) / 2
            for a, b in zip(poses[axis][name], poses[axis][ref]):
                if abs(a - b) >= limit - EPS:
                    raise ValueError(f"Lost contact between {name} and {ref} along {axis}")

    output = []
    for name, part in sorted(parts.items()):
        if min(poses["z"][name]) < part.size[2] / 2 - EPS:
            raise ValueError(f"{name} goes below floor")
        start, end = zip(*(poses[axis][name] for axis in AXES))
        output.append(
            {
                "id": name,
                "shape": part.shape,
                "finish": part.finish,
                "size": list(part.size),
                "start": list(start),
                "end": list(end),
            }
        )
    return {"parts": output}
