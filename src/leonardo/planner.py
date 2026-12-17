"""Deterministic planner baseline; later LLM planners implement the same contract."""
from __future__ import annotations

import re

from .schemas import ComponentSpec, RenderSettings, ScenePlan


class BriefPlanner:
    def plan(
        self,
        brief: str,
        *,
        width: int = 960,
        height: int = 540,
        fps: int = 24,
        duration: float = 4.0,
        samples: int = 24,
    ) -> ScenePlan:
        if not brief or not brief.strip():
            raise ValueError("Please provide a non-empty creative brief.")
        slug = re.sub(r"[^a-z0-9]+", "-", brief.lower()).strip("-")[:48] or "leonardo-scene"
        c = []

        def add(name, kind, loc, dim, mat="titanium", parent="root", bevel=0.04):
            c.append(ComponentSpec(name, kind, parent, dim, loc, material=mat, bevel=bevel))

        c.append(ComponentSpec("root", "empty"))
        add("pelvis", "cube", (0, 0, 2.1), (1.1, 0.64, 0.58), "gunmetal")
        add("torso", "cube", (0, 0, 2.95), (1.48, 0.74, 1.15), bevel=0.1)
        add(
            "chest_core",
            "sphere",
            (0, -0.405, 3.03),
            (0.42, 0.16, 0.42),
            "energy",
            "torso",
            0,
        )
        add("neck", "cylinder", (0, 0, 3.66), (0.34, 0.34, 0.32), "brass", "torso")
        add("head", "cube", (0, -0.01, 4.02), (0.7, 0.62, 0.6), "gunmetal", bevel=0.08)
        add("visor", "cube", (0, -0.34, 4.08), (0.48, 0.055, 0.16), "energy", "head", 0.025)

        for side, x in (("L", -1.0), ("R", 1.0)):
            shoulder = f"shoulder_{side}"
            arm = f"upper_arm_{side}"
            elbow = f"elbow_{side}"
            add(shoulder, "sphere", (x, 0, 3.42), (0.48, 0.48, 0.48), "brass", bevel=0)
            add(
                arm,
                "cube",
                (x * 1.12, 0, 2.91),
                (0.48, 0.54, 0.91),
                parent=shoulder,
                bevel=0.07,
            )
            add(elbow, "cylinder", (x * 1.12, 0, 2.4), (0.27, 0.27, 0.27), "brass", arm)
            add(
                f"forearm_{side}",
                "cube",
                (x * 1.12, -0.015, 1.99),
                (0.43, 0.52, 0.7),
                "gunmetal",
                elbow,
                0.06,
            )
            add(
                f"hand_{side}",
                "cube",
                (x * 1.12, -0.02, 1.56),
                (0.42, 0.42, 0.35),
                parent=elbow,
                bevel=0.05,
            )
            add(
                f"piston_{side}",
                "cylinder",
                (x * 0.82, 0.37, 2.72),
                (0.12, 0.12, 0.86),
                "chrome",
                shoulder,
                0.015,
            )

        for side, x in (("L", -0.38), ("R", 0.38)):
            hip = f"hip_{side}"
            knee = f"knee_{side}"
            add(hip, "sphere", (x, 0, 1.91), (0.4, 0.43, 0.4), "brass", bevel=0)
            add(
                f"thigh_{side}",
                "cube",
                (x, 0, 1.38),
                (0.48, 0.57, 0.91),
                parent=hip,
                bevel=0.07,
            )
            add(knee, "cylinder", (x, -0.01, 0.9), (0.3, 0.3, 0.3), "gunmetal", hip)
            add(
                f"shin_{side}",
                "cube",
                (x, 0.015, 0.48),
                (0.44, 0.53, 0.75),
                parent=knee,
                bevel=0.06,
            )
            add(
                f"foot_{side}",
                "cube",
                (x, -0.24, 0.15),
                (0.56, 0.9, 0.28),
                "gunmetal",
                knee,
                0.06,
            )

        for side, x in (("L", -0.48), ("R", 0.48)):
            for i, z in enumerate((2.62, 2.88, 3.14, 3.4)):
                add(
                    f"torso_fastener_{side}_{i}",
                    "cylinder",
                    (x, -0.385, z),
                    (0.055, 0.055, 0.055),
                    "chrome",
                    "torso",
                    0,
                )

        plan = ScenePlan(
            slug,
            brief.strip(),
            components=tuple(c),
            render=RenderSettings(width, height, fps, duration, samples),
        )
        plan.validate()
        return plan
