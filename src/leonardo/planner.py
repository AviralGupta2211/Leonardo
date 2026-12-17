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

        def add(
            name,
            kind,
            loc,
            dim,
            mat="titanium",
            parent="root",
            bevel=0.04,
            rotation=(0.0, 0.0, 0.0),
        ):
            c.append(ComponentSpec(name, kind, parent, dim, loc, rotation, mat, bevel))

        c.append(ComponentSpec("root", "empty"))
        add("pelvis", "cube", (0, 0, 2.1), (1.1, 0.64, 0.58), "gunmetal")
        add("torso", "cube", (0, 0, 2.95), (1.48, 0.74, 1.15), bevel=0.1)
        add(
            "chest_core",
            "sphere",
            (0, -0.492, 3.03),
            (0.32, 0.16, 0.32),
            "energy",
            "torso",
            0,
        )
        add("neck", "cylinder", (0, 0, 3.66), (0.34, 0.34, 0.32), "brass", "torso")
        add("head", "cube", (0, -0.01, 4.02), (0.7, 0.62, 0.6), "gunmetal", bevel=0.08)
        add("visor_mount", "cube", (0, -0.34, 4.06), (0.60, 0.085, 0.30), "gunmetal", "head", 0.032)
        add("visor", "cube", (0, -0.385, 4.08), (0.45, 0.036, 0.076), "energy", "head", 0.016)
        front = (1.5707963268, 0.0, 0.0)
        across = (0.0, 1.5707963268, 0.0)
        for i, (size, depth, metal) in enumerate(
            [
                (0.65, -0.395, "gunmetal"),
                (0.55, -0.42, "brass"),
                (0.46, -0.44, "chrome"),
                (0.385, -0.46, "gunmetal"),
            ]
        ):
            add(
                f"bezel_{i}",
                "cylinder",
                (0, depth, 3.03),
                (size, size, 0.06),
                metal,
                "torso",
                0.008,
                front,
            )
        for i in range(4):
            add(
                f"waist_band_{i}",
                "cube",
                (0, -0.33, 1.92 + i * 0.115),
                (0.93, 0.08, 0.063),
                "titanium",
                "pelvis",
                0.014,
            )
        for i in range(2):
            add(
                f"collar_{i}",
                "cylinder",
                (0, 0, 3.58 + i * 0.13),
                (0.48, 0.48, 0.052),
                "gunmetal",
                "neck",
                0.01,
            )

        for side, x in (("L", -1.0), ("R", 1.0)):
            shoulder = f"shoulder_{side}"
            arm = f"upper_arm_{side}"
            elbow = f"elbow_{side}"
            add(shoulder, "sphere", (x * 0.93, 0, 3.42), (0.55, 0.55, 0.55), "brass", bevel=0)
            add(
                f"ear_{side}",
                "cylinder",
                (x * 0.37, 0, 4.03),
                (0.35, 0.35, 0.145),
                "gunmetal",
                "head",
                0.02,
                across,
            )
            add(
                f"earcap_{side}",
                "cylinder",
                (x * 0.445, 0, 4.03),
                (0.22, 0.22, 0.04),
                "brass",
                "head",
                0.008,
                across,
            )
            for j in range(5):
                add(
                    f"grille_{side}_{j}",
                    "cube",
                    (x * 0.526, -0.387, 2.75 + j * 0.116),
                    (0.19, 0.034, 0.059),
                    "gunmetal",
                    "torso",
                    0.012,
                )
            for label, z, parent, size in (
                ("drive", 3.42, shoulder, 0.46),
                ("pivot", 2.4, elbow, 0.32),
            ):
                xx = 0.93 if label == "drive" else 1.12
                for k, metal in enumerate(("gunmetal", "brass", "chrome")):
                    d = size * (1 - 0.28 * k)
                    add(
                        f"{label}_{side}_{k}",
                        "cylinder",
                        (x * xx, -0.21 - k * 0.04, z),
                        (d, d, 0.11),
                        metal,
                        parent,
                        0.013,
                        front,
                    )
            for label, obj, z in (("arm", arm, 2.9), ("wrist", f"forearm_{side}", 1.96)):
                add(
                    f"{label}_insert_{side}",
                    "cube",
                    (1.12 * x, -0.276, z),
                    (0.24, 0.038, 0.52),
                    "gunmetal" if label == "arm" else "titanium",
                    obj,
                    0.016,
                )
                for j in range(3):
                    add(
                        f"{label}_latch_{side}_{j}",
                        "cube",
                        (1.12 * x, -0.30, z - 0.12 + 0.081 * j),
                        (0.16, 0.024, 0.037),
                        "brass",
                        obj,
                        0.007,
                    )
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
            add(
                f"knee_disc_{side}",
                "cylinder",
                (x, -0.25, 0.9),
                (0.40, 0.40, 0.16),
                "gunmetal",
                knee,
                0.02,
                front,
            )
            add(
                f"knee_pin_{side}",
                "cylinder",
                (x, -0.34, 0.9),
                (0.25, 0.25, 0.049),
                "brass",
                knee,
                0.01,
                front,
            )
            add(
                f"greave_{side}",
                "cube",
                (x, -0.253, 0.52),
                (0.285, 0.095, 0.47),
                "gunmetal",
                f"shin_{side}",
                0.04,
            )
            add(
                f"greave_trim_{side}",
                "cube",
                (x, -0.304, 0.52),
                (0.09, 0.019, 0.38),
                "brass",
                f"shin_{side}",
                0.007,
            )
            add(
                f"toe_{side}",
                "cube",
                (x, -0.596, 0.204),
                (0.50, 0.28, 0.19),
                "titanium",
                f"foot_{side}",
                0.043,
            )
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
                    (x * 0.78, -0.385, z),
                    (0.055, 0.055, 0.055),
                    "chrome",
                    "torso",
                    0,
                    front,
                )

        plan = ScenePlan(
            slug,
            brief.strip(),
            components=tuple(c),
            camera_location=(4.95, -13.55, 5.16),
            camera_target=(0, 0, 2.18),
            render=RenderSettings(width, height, fps, duration, samples),
        )
        plan.validate()
        return plan
