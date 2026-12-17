"""Rerender the disclosed lake edit. Independently verify protected fields and color change."""

import argparse
import math
import time
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageStat

from leonardo.studio.inspect_scene import _expected_heroes
from leonardo.studio.language import _EXTENT, validate
from leonardo.studio.revision import revise
from leonardo.studio.runtime import Settings, cpu, preserve, read, run, sha, write

# Normalized coordinates from the top left. A band can miss a reflection.
# Freeze these windows before looking at the renders.
BANDS = {"sky": (0.25, 0, 0.75, 0.13), "water": (0.42, 0.60, 0.58, 0.76)}


def colors(path):
    with Image.open(path) as picture:
        result = {}
        for label, (x, y, r, b) in BANDS.items():
            w, h = picture.size
            pixels = picture.crop((int(x * w), int(y * h), int(r * w), int(b * h)))
            # Subtract exact band means before rounding. Two rounded means can
            # make a shift of exactly 0.02 look strictly greater than 0.02.
            red, _, blue = ImageStat.Stat(pixels.convert("RGB")).sum
            result[label] = Fraction(int(blue - red), 255 * pixels.width * pixels.height)
    return result


def close(a, b):
    if isinstance(a, dict):
        return (
            isinstance(b, dict)
            and a.keys() == b.keys()
            and all(close(v, b[k]) for k, v in a.items())
        )
    if isinstance(a, list):
        return (
            isinstance(b, list)
            and len(a) == len(b)
            and all(close(u, v) for u, v in zip(a, b, strict=True))
        )
    if type(a) is float and type(b) is float:
        return math.isfinite(a) and math.isclose(a, b, abs_tol=1e-5, rel_tol=1e-6)
    return type(a) is type(b) and a == b


def check_pair(source, target, count, *, plan=None):
    before = read(source / "geometry.json")
    after = read(target / "geometry.json")
    reports = (before, after)
    if (
        type(count) is not int
        or count < 1
        or any(r["passed"] is not True or len(r["frames"]) != count for r in reports)
    ):
        raise ValueError("Inconsistent observation timeline")
    settings = read(source / "settings.json")
    if settings["frames"] != count or settings != read(target / "settings.json"):
        raise ValueError("Render configuration changed")
    for field in ("family", "camera", "fps", "frame_start", "frame_end", "frame_step"):
        if before.get(field) != after.get(field):
            raise ValueError(f"Observation changed: {field}")
    if plan is not None:
        if before["family"] != plan["family"] or before["camera"] != plan["camera"]:
            raise ValueError("Observed shot disagrees with the requested composition")
        required = _expected_heroes(plan)
    protected = [
        "camera_position",
        "camera_rotation",
        "projection",
        "lens_mm",
        "world_bounds",
        "heroes",
        "sun_direction",
    ]
    if any("clip_range" in row for r in reports for row in r["frames"]):
        protected.append("clip_range")
    differences = {}
    shift = {label: [] for label in BANDS}
    for i, (a, b) in enumerate(zip(before["frames"], after["frames"], strict=True), 1):
        if not close(a["frame"], i) or not close(b["frame"], i):
            raise ValueError("Unexpected frame order")
        if plan is not None:
            for row in (a, b):
                visible = {name for name, hero in row["heroes"].items() if hero["visible"] is True}
                if not required <= visible:
                    raise ValueError(f"Missing requested composition at frame {i}")
        for field in protected:
            if a.get(field) is None or not close(a[field], b.get(field)):
                differences.setdefault(field, []).append(i)
        values = [colors(folder / "frames" / f"frame_{i:04}.png") for folder in [source, target]]
        for label, deltas in shift.items():
            deltas.append(float(values[1][label] - values[0][label]))
    return {
        "frames": count,
        "protected": protected,
        "differences": differences,
        "bands": BANDS,
        "blue_minus_red_shift": shift,
        "geometry_stable": not differences,
        "both_bands_cooler": all(
            math.isfinite(delta) and delta > 0.02 for deltas in shift.values() for delta in deltas
        ),
        "scope": "Fixed image regions are evidence of color change. Reflection identity requires visual review.",
    }


def _expected_lake_edit(plan):
    """The disclosed trial protects the low, still lake pullback at dusk."""
    validate(plan)
    art = plan.get("art", {})
    if (
        plan["family"] != "landscape"
        or set(plan["subjects"]) != {"lake", "mountain"}
        or plan["camera"] != "pull"
        or plan["speed"] > _EXTENT["slow"]
        or plan["light"] != "sunset"
        or art.get("eye") != "low"
        or art.get("still_water") is not True
        or art.get("palette", {}).get("mountain") not in {"charcoal", "black"}
        or art.get("sky") != "peach"
    ):
        raise ValueError(
            "Expected a gentle low pullback over a still lake with dark peaks and peach dusk sky"
        )
    return {**plan, "art": {**art, "sky": "lavender"}}


def apply_edit(root, out, request):
    start, process = time.perf_counter(), cpu()
    base = read(root / "report.json")
    if base["status"] != "technical_pass":
        raise ValueError("Select a verified first shot")
    original = root / base["selected"]
    (item,) = (t for t in base["takes"] if t["take"] == base["selected"])
    plan = read(original / "plan.json")
    settings = read(original / "settings.json")
    cfg = Settings(**settings)
    cfg.check()
    # preserve() rehashes listed files. Make sure every input we use is listed.
    manifest = read(original / "checksums.json")
    required = {"plan.json", "settings.json", "geometry.json", "shot.blend"}
    required.update(f"frames/frame_{i:04}.png" for i in range(1, cfg.frames + 1))
    if (
        item["technical_pass"] is not True
        or plan != base["plan"]
        or settings != item["settings"]
        or not required <= manifest.keys()
        or manifest["shot.blend"] != item["project"]
    ):
        raise ValueError("Original take disagrees with its verification record")
    preserve(original, item)
    expected = _expected_lake_edit(plan)
    proposed = revise(plan, request)
    if proposed != expected:
        raise ValueError("Only a peach to lavender sky edit is authorized for this trial")
    try:
        result = run(proposed, out, cfg, repairs=0)
        target = out / result["selected"]
        if validate(read(target / "plan.json")) != expected:
            raise ValueError("Unexpected revised plan")
        report = check_pair(original, target, cfg.frames, plan=plan)
    finally:
        preserve(original, item)
    passed = (
        result["status"] == "technical_pass"
        and report["geometry_stable"]
        and report["both_bands_cooler"]
    )
    report.update(
        request=request,
        original_sha256=item["project"],
        new_sha256=sha(target / "shot.blend"),
        render_status=result["status"],
        revision_passed=passed,
        status="technical_pass" if passed else "unresolved",
        controller_s=result["elapsed_s"],
        total_s=time.perf_counter() - start,
        cpu_s=cpu() - process,
        manual_edits=0,
        original_preserved=True,
    )
    write(out / "edit.json", report)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--requirements", type=Path, default=Path("evidence/09-study/initial/required.json")
    )
    args = p.parse_args(argv)
    try:
        result = apply_edit(args.source, args.out, read(args.requirements)["revision"]["request"])
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        p.error(str(exc))
    print(result["status"], "revision_passed", result["revision_passed"])
    return 0 if result["revision_passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
