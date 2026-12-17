"""Recheck local studio outputs and export portable evidence for a fresh destination."""

import argparse
import hashlib
import json
import math
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

from PIL import Image, ImageStat

from leonardo.evaluation import verify_png
from leonardo.studio.contacts import audit
from leonardo.studio.images import observe
from leonardo.studio.language import validate
from leonardo.studio.runtime import Settings, preserve, proposal, read, write
from leonardo.studio.sensor import check_projection, offsets, validate_reuse

# Pin the original reports, including their manifest digests. The same brief
# produced three balls in 04-motion and one in 05-single.
_PRE_COUNT = {
    "96e798bba82f3fc26e7e2ddea7e51d2c7b8db8431a58178ef31ad701c9b1accf": 3,  # 04-motion
    "97c63c77ce5334aca33d32a2905a1de7e50b55ff8dbb4a42b4fab03a1491da26": 1,  # 05-single
    "1b9cc0923a14f934bcf7a485eb24bc2d8e5d510122b33b6cf82bb6019677abd5": 1,  # 05-roll
}


def _validate_plan(plan, digest, allow_legacy_count):
    balls = plan["family"] == "kinetic" and plan["subjects"] in (["bounce"], ["roll"])
    if not balls or "count" in plan:
        validate(plan)
        return None
    if allow_legacy_count is not True or digest not in _PRE_COUNT:
        raise ValueError("Missing count. Only pinned pre-fix reports allow --allow-legacy-count")
    count = _PRE_COUNT[digest]
    # Validate a copy only. The saved plan and its digest remain authoritative.
    validate(dict(plan, count=count))
    return {"missing_field": "count", "observed_count": count, "source": "pre-fix geometry"}


def _same(left, right):
    # JSON booleans must not compare equal to 0 or 1.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False
    )


def _settings(saved):
    # Before lens scans, both copies omitted reuse. Keep the hashed originals intact.
    if not isinstance(saved, dict) or saved.keys() | {"reuse"} != asdict(Settings()).keys():
        raise ValueError("Incomplete or inconsistent settings")
    return {"reuse": False, **saved}


def _thumbnail_contrast(path):
    with Image.open(path) as image:
        size = min(192, image.width), min(108, image.height)
        thumb = image.convert("RGB").resize(size, Image.Resampling.BOX)
        return max(ImageStat.Stat(thumb).stddev) / 255


def _original_pixels(folder, pixels):
    recorded = read(folder / "pixels.json")
    if _same(recorded, pixels):
        return None
    # Replay the two earlier diagnostic formats. Compare every original
    # measurement and threshold, including the old thumbnail-based contrast.
    expected = dict(pixels, thresholds=pixels["thresholds"].copy())
    for key in ("min_mean_luma", "max_mean_luma"):
        del expected[key]
        del expected["thresholds"][key]
    if "max_drift" not in recorded:
        for key in ("defect_frames", "max_drift", "visual_review_required"):
            del expected[key]
        del expected["thresholds"]["min_drift"]
        expected["min_contrast"] = min(
            _thumbnail_contrast(folder / f"frames/frame_{n:04}.png")
            for n in range(1, pixels["frames"] + 1)
        )
    if not _same(recorded, expected):
        raise ValueError("Saved pixel diagnostics disagree with rendered frames")
    return recorded


def verify_movie(path, settings):
    data = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_frames",
            "-select_streams",
            "v",
            "-show_entries",
            "stream=width,height,r_frame_rate,nb_read_frames",
            "-of",
            "json",
            str(path),
        ]
    )
    [stream] = json.loads(data)["streams"]
    expected = {
        "width": settings.width,
        "height": settings.width * 9 // 16,
        "r_frame_rate": "24/1",
        "nb_read_frames": str(settings.frames),
    }
    if stream != expected:
        raise ValueError(f"Unexpected movie metadata {stream!r}")
    return stream


def _verify_geometry(geometry, plan, render, cfg, count):
    expected = {
        "passed": True,
        "errors": [],
        "version": render["version"],
        "object_count": render["objects"],
        "family": plan["family"],
        "camera": plan["camera"],
        "resolution": [cfg.width, cfg.width * 9 // 16],
        "resolution_percentage": 100,
        "frame_start": 1,
        "frame_end": cfg.frames,
        "frame_step": 1,
    }
    rows = geometry["frames"]
    # The first observer omitted engine, samples and the depth-clipping summary.
    # Even then, render.json must independently agree with the settings.
    if (
        "engine" in geometry
        or "render_samples" in geometry
        or "epsilon" in geometry.get("motion", {})
        or "depth_clipped_frames" in geometry["framing"]
    ):
        expected.update(engine=render["engine"], render_samples=cfg.samples)
    if (
        not _same({key: geometry.get(key) for key in expected}, expected)
        or geometry["fps"] != 24
        or not _same([r["frame"] for r in rows], list(range(1, cfg.frames + 1)))
        or any("error" in r or r["visible_hero_count"] < 1 for r in rows)
    ):
        raise ValueError("Saved geometry disagrees with render")
    if count is not None and (
        not _same(geometry["hero_count"], count) or any(len(r["heroes"]) != count for r in rows)
    ):
        raise ValueError("Ball count disagrees with saved geometry")
    margin = min(min(x, y, 1 - r, 1 - t) for x, y, r, t in (v["bbox"] for v in rows))
    if margin != geometry["framing"]["min_margin"]:
        raise ValueError("Inconsistent framing measurement")
    return margin


def _vector(values, size):
    return (
        isinstance(values, list)
        and len(values) == size
        and all(type(x) in (int, float) and math.isfinite(x) for x in values)
    )


def _verify_scan(geometry, cfg, shifts, border, error):
    # The worker does not save its overscan matrix. Reconstruct the centred
    # projection from the tabletop lens and 36 mm horizontal sensor, and check
    # the reopened camera at every frame against the same subpixel tolerance.
    width, height = cfg.width, cfg.width * 9 // 16
    lens = 58 / cfg.framing
    scale = 2 * lens * width / 36
    atlas = [[scale / (width + 2 * border), 0, 0], [0, scale / height, 0]]
    rows = geometry["frames"]
    fixed = {"camera_position": 3, "camera_rotation": 4, "world_bounds": 6, "clip_range": 2}
    if any("sun_direction" in row for row in rows):
        fixed["sun_direction"] = 3
    motion = geometry.get("motion", {})
    if (
        motion.get("camera_moved") is not False
        or motion.get("hero_motion") != 0
        or any(not _vector(rows[0].get(k), n) for k, n in fixed.items())
    ):
        raise ValueError("Sensor reuse requires a static scene")
    for row, shift in zip(rows, shifts, strict=True):
        if (
            any(not _same(row.get(key), rows[0][key]) for key in fixed)
            or row.get("hero_motion") != 0
            or not row.get("heroes")
            or row["heroes"].keys() != rows[0]["heroes"].keys()
            or any(hero.get("relative_motion") != 0 for hero in row["heroes"].values())
            or type(row.get("lens_mm")) not in (int, float)
            or not math.isclose(row["lens_mm"], lens, abs_tol=1e-4)
        ):
            raise ValueError("Unexpected motion or lens for sensor reuse")
        view = row.get("projection")
        if (
            not isinstance(view, list)
            or len(view) != 4
            or any(not _vector(axis, 4) for axis in view)
            or view[0][0] <= 0
            or view[1][1] <= 0
            or any((view[0][1], view[0][3], view[1][0], view[1][3]))
            or view[3] != [0, 0, -1, 0]
        ):
            raise ValueError("Invalid scan projection")
        check_projection(view, atlas, width, border, shift)
        # The optical axis maps to the plate centre regardless of its focal
        # scale. Its discrepancy cannot exceed the worker's maximum error.
        if max(abs(view[0][2] * width / 2 - shift), abs(view[1][2] * height / 2)) > error + 1e-9:
            raise ValueError("Reported projection error understates the camera shift error")


def _verify_reuse(folder, plan, cfg, sensor, geometry):
    path = folder / "plate.png"
    if not cfg.reuse:
        if sensor is not None or path.exists():
            raise ValueError("Unexpected sensor reuse evidence")
        return
    validate_reuse(plan)
    width, height = cfg.width, cfg.width * 9 // 16
    shifts = offsets(width, cfg.frames, plan["speed"])
    border = max(map(abs, shifts))
    large = width + 2 * border
    left = [border + shift for shift in shifts]
    error = sensor.get("projection_error_px") if isinstance(sensor, dict) else None
    if type(error) not in (int, float) or not 0 <= error < 0.002:
        raise ValueError("Missing or invalid sensor projection error")
    expected = {
        "width": large,
        "left": left,
        "projection_error_px": error,
        "traced_pixels": large * height,
        "output_pixels": cfg.frames * width * height,
    }
    if not _same(sensor, expected):
        raise ValueError("Sensor record disagrees with the optimal scan or pixel counts")
    _verify_scan(geometry, cfg, shifts, border, error)
    with Image.open(path, formats=["PNG"]) as image:
        if image.mode != "RGB" or image.is_animated:
            raise ValueError("Expected a single RGB plate")
    size, pixels = verify_png(path, (large, height))
    plate = Image.frombytes("RGB", size, pixels)
    for number, x in enumerate(left, 1):
        with Image.open(folder / f"frames/frame_{number:04}.png", formats=["PNG"]) as frame:
            if (
                frame.size != (width, height)
                or frame.mode != "RGB"
                or frame.is_animated
                or frame.tobytes() != plate.crop((x, 0, x + width, height)).tobytes()
            ):
                raise ValueError(f"Frame {number} differs from the expected plate crop")


def collect(root, *, allow_legacy_count=False):
    raw = (root / "report.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    report = json.loads(raw)
    plan = report["plan"]
    legacy = _validate_plan(plan, digest, allow_legacy_count)
    takes = report["takes"]
    if (
        not isinstance(takes, list)
        or not 1 <= len(takes) <= 5
        or "error" in report
        or not _same(report["human_edits_inside_loop"], 0)
        or {p.name for p in root.glob("take-*")} != {f"take-{i:02}" for i in range(len(takes))}
    ):
        raise ValueError("Incomplete run")
    # Runtime records no repair budget. A run can end at any legal prefix,
    # but only an accepted, repairable failure can have another take.
    incumbent = None
    selected = None
    status = None
    next_cfg = None
    checks = []
    for i, item in enumerate(takes):
        if item["take"] != f"take-{i:02}":
            raise ValueError("Timeline of takes is inconsistent")
        folder = root / item["take"]
        settings = _settings(read(folder / "settings.json"))
        if not _same(settings, _settings(item["settings"])):
            raise ValueError("Incomplete or inconsistent settings")
        cfg = Settings(**settings)
        cfg.check()
        if i and (next_cfg is None or not _same(settings, asdict(next_cfg))):
            raise ValueError("Unexpected take after stop or incorrect repair settings")
        hashes = read(folder / "checksums.json")
        expected = {
            "shot.blend",
            "plan.json",
            "settings.json",
            "preview.mp4",
            "geometry.json",
            "pixels.json",
            "render.json",
        }
        if cfg.reuse:
            expected.add("plate.png")
        expected.update(f"frames/frame_{n:04}.png" for n in range(1, cfg.frames + 1))
        if set(hashes) != expected or item["project"] != hashes["shot.blend"]:
            raise ValueError("Incomplete manifest")
        preserve(folder, item)
        render = read(folder / "render.json")
        geometry = read(folder / "geometry.json")
        if (
            not _same(read(folder / "plan.json"), plan)
            or not _same(render, item["render"])
            or render["plan_sha256"] != hashes["plan.json"]
            or not _same(render["samples"], cfg.samples)
            or render["engine"] != "CYCLES"
            or not render["device"]
            or (render["device"] == "CPU") != (cfg.device == "CPU")
            or bool(render["assets"]) != (cfg.assets == "hybrid")
            or not (folder / "shot.blend").stat().st_size
        ):
            raise ValueError("Disagreement between run record and local artifacts")
        count = legacy["observed_count"] if legacy else plan.get("count")
        margin = _verify_geometry(geometry, plan, render, cfg, count)
        _verify_reuse(folder, plan, cfg, render.get("sensor"), geometry)
        physics = audit(plan, geometry) if plan["family"] == "kinetic" else None
        del geometry["frames"]
        moving = plan["camera"] != "locked" or plan["moving_light"] or plan["family"] == "kinetic"
        pixels = observe(folder / "frames", cfg.frames, (cfg.width, cfg.width * 9 // 16), moving)
        defects = list(pixels["defects"])
        if plan["family"] != "landscape" and margin < 0.015:
            defects.append("framing")
        original = _original_pixels(folder, pixels)
        passed = pixels["passed"] and not defects
        accepted = incumbent is None or (set(defects) < incumbent and (passed or bool(defects)))
        if (
            defects != item["defects"]
            or not _same(pixels["p95"], item["p95"])
            or not _same(margin, item["margin"])
            or passed is not item["technical_pass"]
            or accepted is not item["accepted"]
        ):
            raise ValueError("Recomputed checks or acceptance disagree")
        next_cfg = None
        if accepted:
            incumbent = set(defects)
            selected = folder.name
            status = "technical_pass" if passed else "unresolved"
            if not passed:
                repair = proposal(cfg, dict(pixels, defects=defects, margin=margin))
                if repair != cfg:
                    next_cfg = repair
        checks.append(
            {
                "movie": verify_movie(folder / "preview.mp4", cfg),
                "geometry": geometry,
                "physics": physics,
                "pixels": pixels,
                "original_pixels": original,
                "manifest": hashes,
            }
        )
    if report["selected"] != selected or report["status"] != status:
        raise ValueError("Invalid selection or status")
    result = {"run": report, "checks": checks, "report_sha256": digest}
    if legacy:
        result["legacy_count"] = legacy
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--publish-movie", action="append", default=[])
    parser.add_argument(
        "--allow-legacy-count",
        action="store_true",
        help="Allow and annotate missing count in the original 04-motion, 05-single and 05-roll",
    )
    args = parser.parse_args()
    dest = args.destination
    dest.mkdir(parents=True)
    for root in args.runs:
        record = collect(root, allow_legacy_count=args.allow_legacy_count)
        write(dest / (root.name + ".json"), record)
        report = record["run"]
        if root.name in args.publish_movie:
            selected = root / report["selected"]
            for filename, suffix in (("preview.mp4", ".mp4"), ("frames/frame_0001.png", ".png")):
                shutil.copyfile(selected / filename, dest / (root.name + suffix))
        print(root.name, report["status"], report["selected"], round(report["elapsed_s"], 2))


if __name__ == "__main__":
    main()
