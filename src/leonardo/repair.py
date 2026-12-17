"""Small reversible actions for the First Light robot. All lengths are world units."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from statistics import median

from .benchmarks import translate
from .schemas import ScenePlan

GAP = 0.002
EDGE = 0.075
TARGET_EDGE = 0.095
MIN_HEIGHT = 0.64
LUMA = (0.60, 0.78)
MAX_WHITE = 0.015
MAX_SEAM = 5.0
CONTRACT = "first-light-v3"
CATEGORIES = {
    "contact": "geometry",
    "exposure": "lighting",
    "motion": "motion",
    "framing": "composition",
    "horizon": "composition",
    "continuity": "continuity",
    "artifact_integrity": "artifact_integrity",
}


@dataclass(frozen=True)
class Reading:
    gap: float
    spread: float
    worst_gap: float
    supported: bool
    margin: float
    height: float
    p95: float
    white: float
    margin_frame: int
    white_frame: int
    seam: float = 0.0
    seam_frame: int = 1
    jump: float = 0.0
    jump_frame: int = 0
    jump_confirmed: bool = False
    frozen_at: int = 0

    def errors(self) -> dict[str, float]:
        return {
            "motion": float(bool(self.frozen_at)),
            "contact": max(0.0, self.worst_gap - GAP, float(not self.supported)),
            "continuity": abs(self.jump),
            "framing": max(0.0, EDGE - self.margin, MIN_HEIGHT - self.height),
            "horizon": self.seam if self.seam >= MAX_SEAM else 0.0,
            "exposure": max(0.0, LUMA[0] - self.p95, self.p95 - LUMA[1], self.white - MAX_WHITE),
        }

    def defects(self):
        return [key for key, value in self.errors().items() if value > 0]


def summarize(frames, photos):
    if not frames or [r["frame"] for r in frames] != [p["frame"] for p in photos]:
        raise ValueError("No matching per-frame evidence")
    gaps = [r["gaps"][foot] for r in frames for foot in ("foot_L", "foot_R")]
    margins = []
    heights = []
    for row in frames:
        x, y, u, v = row["bbox"]
        if not all(map(math.isfinite, (x, y, u, v))) or x >= u or y >= v:
            raise ValueError("Invalid projection")
        margins.append(min(x, y, 1 - u, 1 - v))
        heights.append(v - y)
    if not all(map(math.isfinite, gaps)) or not all(
        0 <= p[key] <= 1 for p in photos for key in ("p95", "clip_fraction")
    ):
        raise ValueError("Invalid measurement")
    stripe = max(photos, key=lambda p: p.get("seam", 0))
    worst = max(photos, key=lambda row: row["clip_fraction"])
    return Reading(
        median(gaps),
        max(gaps) - min(gaps),
        max(map(abs, gaps)),
        all(row["supported"] is True for row in frames),
        min(margins),
        min(heights),
        median(p["p95"] for p in photos),
        worst["clip_fraction"],
        frames[margins.index(min(margins))]["frame"],
        worst["frame"],
        stripe.get("seam", 0),
        stripe["frame"],
    )


@dataclass(frozen=True)
class Action:
    skill: str
    parameter: float
    change: float
    source: str
    frame: int = 0

    def apply(self, plan: ScenePlan) -> ScenePlan:
        if not math.isfinite(self.change):
            raise ValueError("Nonfinite edit")
        if self.skill == "contact" and abs(self.change) <= 0.50:
            return translate(plan, self.change)
        if self.skill == "framing" and abs(self.change) <= 35:
            return replace(plan, lens_mm=plan.lens_mm + self.change)
        if (
            self.skill == "continuity"
            and 1 < self.frame < len(plan.shift_x)
            and abs(self.change) <= 0.25
        ):
            track = list(plan.shift_x)
            track[self.frame - 1] += self.change
            return replace(plan, shift_x=tuple(track))
        if self.skill == "horizon" and self.change == 1:
            return replace(plan, studio_sweep=True)
        if self.skill == "exposure" and abs(self.change) <= 4:
            return replace(plan, exposure_ev=plan.exposure_ev + self.change)
        raise ValueError("Edit outside allowed range")


def propose(
    plan: ScenePlan, read: Reading, skill: str, recalled: float | None = None, damping: float = 1.0
) -> Action | None:
    """Infer the correction from observations. Abstain when one control cannot work."""
    if skill == "motion" or skill not in read.defects():
        return None
    source = "memory" if recalled is not None else "analytic"
    if skill == "contact":
        if read.spread > 2 * GAP or not read.supported or abs(read.gap) > 0.50:
            return None
        gain = 1.0 if recalled is None else min(1.0, max(0.9, recalled))
        delta = -gain * read.gap
    elif skill == "continuity":
        if not read.jump_confirmed or not 1 < read.jump_frame < len(plan.shift_x):
            return None
        i = read.jump_frame - 1
        predicted = (plan.shift_x[i - 1] + plan.shift_x[i + 1]) / 2
        movement = predicted - plan.shift_x[i]
        # The editable key must explain the independently observed displacement.
        if abs(movement - read.jump) > 0.02 or abs(movement) > 0.25:
            return None
        return Action(skill, 1.0, movement, source, read.jump_frame)
    elif skill == "framing":
        # A centered perspective projection scales linearly with focal length.
        gain = TARGET_EDGE if recalled is None else min(0.12, max(0.08, recalled))
        radius = 0.5 - read.margin
        if radius <= 0 or (0.5 - EDGE) / radius * read.height < MIN_HEIGHT:
            return None
        scale = max(MIN_HEIGHT / read.height, (0.5 - gain) / radius)
        delta = plan.lens_mm * (scale - 1)
        if abs(delta) > 35 or not 10 <= plan.lens_mm + delta <= 200:
            return None
    elif skill == "horizon":
        if plan.studio_sweep:
            return None
        gain, delta = 1.0, 1.0
        damping = 1.0
    elif skill == "exposure":
        # Observe response in display space. AgX is nonlinear, so always remeasure.
        gain = 0.19 if recalled is None else min(0.40, max(0.06, recalled))
        delta = (sum(LUMA) / 2 - read.p95) / gain
        if read.white > MAX_WHITE:
            delta = min(delta, -0.5)
        delta = max(-4.0, min(4.0, delta))
        if abs(plan.exposure_ev + delta) > 8:
            return None
    else:
        raise ValueError("Unknown control")
    return Action(skill, gain, delta * damping, source)


def decision(before: Reading, after: Reading, action: Action) -> tuple[bool, str]:
    prior, now = before.errors(), after.errors()

    # Independent gates prevent one metric hiding a regression in another.
    def residuals(r):
        return {
            "contact_gap": (max(0.0, r.worst_gap - GAP), 1e-5),
            "support": (float(not r.supported), 0.0),
            "edge": (max(0.0, EDGE - r.margin), 0.005),
            "size": (max(0.0, MIN_HEIGHT - r.height), 0.005),
            "underexposed": (max(0.0, LUMA[0] - r.p95), 0.025),
            "overexposed": (max(0.0, r.p95 - LUMA[1]), 0.025),
            "clipping": (max(0.0, r.white - MAX_WHITE), 0.002),
            "horizon": (r.errors()["horizon"], 2.0),
        }

    if now[action.skill] >= prior[action.skill] - 1e-7:
        return False, "target did not improve"
    for key in prior:
        if key == action.skill:
            continue
        if not prior[key] and now[key]:
            return False, f"new {key} defect"
        if key == "contact" and now[key] > prior[key] + 1e-6:
            return False, "worse support"
    earlier = residuals(before)
    for key, (error, tolerance) in residuals(after).items():
        previous = earlier[key][0]
        if error > previous + (tolerance if previous else 0.0):
            return False, f"regressed {key}"
    return True, "target improved with passing checks preserved"


def calibration(before: Reading, after: Reading, action: Action) -> float:
    if action.skill == "exposure" and abs(action.change) > 1e-6:
        return (after.p95 - before.p95) / action.change
    if action.skill == "framing":
        return after.margin
    if action.skill in {"horizon", "continuity"}:
        return 1.0
    return -action.change / before.gap if before.gap else 1.0


def bundle(plan: ScenePlan, read: Reading, recall) -> tuple[ScenePlan, list[Action]]:
    """Speculate only with demonstrated controls. Verify the entire shot afterwards."""
    edits = []
    for skill in read.defects():
        gain = recall(skill)
        if gain is None:
            return plan, []
        action = propose(plan, read, skill, gain)
        if action is None:
            return plan, []
        edits.append(action)
    if len(edits) < 2:
        return plan, []
    updated = plan
    for action in edits:
        updated = action.apply(updated)
    # A wider lens may expose the back edge of the set even when it was
    # invisible before. Only try the accompanying remedy if separately proven.
    if not updated.studio_sweep and updated.lens_mm < plan.lens_mm and recall("horizon") == 1.0:
        edit = Action("horizon", 1.0, 1.0, "memory")
        edits.append(edit)
        updated = edit.apply(updated)
    return updated, edits
