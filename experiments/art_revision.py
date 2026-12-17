"""Rerender the disclosed lake edit. Independently verify protected fields and color change."""

import argparse
import math
import time
from pathlib import Path

from PIL import Image, ImageStat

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
            red, _, blue = ImageStat.Stat(pixels.convert("RGB")).mean
            result[label] = (blue - red) / 255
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
        return math.isclose(a, b, abs_tol=1e-5, rel_tol=1e-6)
    return type(a) is type(b) and a == b


def check_pair(source, target, count):
    before = read(source / "geometry.json")
    after = read(target / "geometry.json")
    if (
        not before["passed"]
        or not after["passed"]
        or any(len(report["frames"]) != count for report in (before, after))
    ):
        raise ValueError("Inconsistent observation timeline")
    if read(source / "settings.json") != read(target / "settings.json"):
        raise ValueError("Render configuration changed")
    protected = [
        "camera_position",
        "camera_rotation",
        "projection",
        "lens_mm",
        "world_bounds",
        "heroes",
        "sun_direction",
    ]
    differences = {}
    shift = {label: [] for label in BANDS}
    for i, (a, b) in enumerate(zip(before["frames"], after["frames"], strict=True), 1):
        if a["frame"] != i or b["frame"] != i:
            raise ValueError("Unexpected frame order")
        for field in protected:
            if not close(a[field], b[field]):
                differences.setdefault(field, []).append(i)
        values = [colors(folder / "frames" / f"frame_{i:04}.png") for folder in [source, target]]
        for label, deltas in shift.items():
            deltas.append(values[1][label] - values[0][label])
    return {
        "frames": count,
        "protected": protected,
        "differences": differences,
        "bands": BANDS,
        "blue_minus_red_shift": shift,
        "geometry_stable": not differences,
        "both_bands_cooler": all(min(deltas) > 0.02 for deltas in shift.values()),
        "scope": "Fixed image regions are evidence of color change. Reflection identity requires visual review.",
    }


def apply_edit(root, out, request):
    start, process = time.perf_counter(), cpu()
    base = read(root / "report.json")
    if base["status"] != "technical_pass":
        raise ValueError("Select a verified first shot")
    original = root / base["selected"]
    item = next(t for t in base["takes"] if t["take"] == original.name)
    preserve(original, item)
    plan = read(original / "plan.json")
    proposed = revise(plan, request)
    expected = {**plan, "art": {**plan["art"], "sky": "lavender"}}
    if plan["art"]["sky"] != "peach" or proposed != expected:
        raise ValueError("Only a peach to lavender sky edit is authorized for this trial")
    cfg = Settings(**read(original / "settings.json"))
    result = run(proposed, out, cfg, repairs=0)
    target = out / result["selected"]
    if read(target / "plan.json") != expected:
        raise ValueError("Unexpected revised plan")
    report = check_pair(original, target, cfg.frames)
    preserve(original, item)
    report.update(
        request=request,
        original_sha256=item["project"],
        new_sha256=sha(target / "shot.blend"),
        status=result["status"],
        controller_s=result["elapsed_s"],
        total_s=time.perf_counter() - start,
        cpu_s=cpu() - process,
        manual_edits=0,
        original_preserved=True,
    )
    write(out / "edit.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--requirements", type=Path, default=Path("evidence/09-study/initial/required.json")
    )
    args = p.parse_args()
    result = apply_edit(args.source, args.out, read(args.requirements)["revision"]["request"])
    print(result["status"], result["geometry_stable"], result["both_bands_cooler"])


if __name__ == "__main__":
    main()
