"""Apply identical motion expectations to execution and replay."""

from . import contacts, spatial
from .images import observe


def audit(plan, geometry):
    if plan["family"] != "kinetic":
        return None
    fx = plan.get("effects", {})
    return (spatial if fx.get("hook") or fx.get("settle") else contacts).audit(plan, geometry)


def _rest_start(frames):
    # Only a contiguous, measured static tail under stationary illumination
    # and a locked camera can explain repeated renders.
    def signature(row):
        return (
            row["camera_position"],
            row["camera_rotation"],
            row["projection"],
            row["lens_mm"],
            row["sun_direction"],
            row["world_bounds"],
            {key: body["world_bounds"] for key, body in row["heroes"].items()},
        )

    if not frames or not frames[-1].get("heroes"):
        return None
    last = signature(frames[-1])
    start = len(frames)
    while start > 1 and signature(frames[start - 2]) == last:
        start -= 1
    return start if start > 1 and len(frames) - start + 1 >= 4 else None


def inspect_pixels(folder, cfg, plan, geometry, physics=None):
    effects = plan.get("effects", {})
    locked = plan["camera"] == "locked" and not plan["moving_light"]
    waves = (
        plan["family"] == "landscape"
        and bool({"lake", "river"}.intersection(plan.get("subjects", [])))
        and not plan.get("art", {}).get("still_water")
    )
    animated = bool(effects.get("steam") or effects.get("waterfall") or waves)
    moving = not locked or animated or plan["family"] == "kinetic"
    pixels = observe(folder, cfg.frames, (cfg.width, cfg.width * 9 // 16), moving)
    if not (
        locked
        and not animated
        and effects.get("settle")
        and plan["family"] == "kinetic"
        and geometry["passed"]
        and len(geometry["frames"]) == cfg.frames
        and "frozen" in pixels["defects"]
        and pixels["repeated_frames"]
        and pixels["max_drift"] >= pixels["thresholds"]["min_drift"]
    ):
        return pixels
    if physics is None:
        physics = audit(plan, geometry)
    if physics["status"] != "pass":
        return pixels
    start = _rest_start(geometry["frames"])
    if start is None or min(pixels["repeated_frames"]) <= start:
        return pixels
    # Retain raw diagnostics and all unrelated failures.
    pixels["verified_rest_start"] = start
    pixels["raw_freeze_frame"] = pixels["defect_frames"].pop("frozen")
    pixels["defects"].remove("frozen")
    pixels["passed"] = not pixels["defects"]
    if pixels["defects"]:
        pixels["worst_frame"] = pixels["defect_frames"][pixels["defects"][0]]
    return pixels
