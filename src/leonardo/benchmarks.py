"""Reproducible challenges. No defect labels enter the observers or the policy."""

from dataclasses import replace

from .planner import BriefPlanner
from .schemas import ScenePlan


def translate(plan: ScenePlan, dz: float) -> ScenePlan:
    # ScenePlan v1 locations are world rest positions, even for children.
    return replace(
        plan,
        components=tuple(
            replace(c, location=(*c.location[:2], c.location[2] + dz)) for c in plan.components
        ),
    )


def challenge(case: str, width: int, frames: int, samples: int) -> ScenePlan:
    plan = BriefPlanner().plan(
        "First light", width=width, height=width * 9 // 16, duration=frames / 24, samples=samples
    )
    if case == "original":
        return plan
    if case == "train":
        return translate(replace(plan, lens_mm=68.0, exposure_ev=-2.75, studio_sweep=True), 0.22)
    if case == "studio":
        return translate(replace(plan, lens_mm=68.0, exposure_ev=-2.75), 0.22)
    if case == "reverse":
        return translate(
            replace(plan, lens_mm=62.0, exposure_ev=2.3, camera_location=(3.5, -14.4, 5.7)), -0.095
        )
    if case == "transfer":
        return translate(
            replace(plan, lens_mm=72.0, exposure_ev=-2.25, camera_location=(6.2, -14.0, 4.8)), 0.12
        )
    if case == "uneven":
        # Out of scope for a uniform translation. Must preserve the existing take.
        return replace(
            plan,
            components=tuple(
                replace(c, location=(*c.location[:2], c.location[2] + 0.12))
                if c.name in {"foot_L", "toe_L"}
                else c
                for c in plan.components
            ),
        )
    raise ValueError(f"Unknown challenge {case}")
