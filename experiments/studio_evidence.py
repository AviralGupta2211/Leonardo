"""Recheck local studio outputs and export portable evidence for a fresh destination."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from leonardo.studio.images import observe
from leonardo.studio.language import validate
from leonardo.studio.runtime import Settings, preserve, read, sha, write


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


def collect(root):
    report = read(root / "report.json")
    plan = validate(report["plan"])
    if report["status"] not in {"technical_pass", "unresolved"} or not report["takes"]:
        raise ValueError("Incomplete run")
    incumbent = None
    checks = []
    for i, item in enumerate(report["takes"]):
        if item["take"] != f"take-{i:02}":
            raise ValueError("Timeline of takes is inconsistent")
        folder = root / item["take"]
        preserve(folder, item)
        cfg = Settings(**item["settings"])
        cfg.check()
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
        expected.update(f"frames/frame_{n:04}.png" for n in range(1, cfg.frames + 1))
        if not expected <= set(hashes) or item["project"] != hashes["shot.blend"]:
            raise ValueError("Incomplete manifest")
        geometry = read(folder / "geometry.json")
        rows = geometry.pop("frames")
        if (
            not geometry["passed"]
            or geometry["errors"]
            or [r["frame"] for r in rows] != list(range(1, cfg.frames + 1))
            or read(folder / "plan.json") != plan
            or read(folder / "settings.json") != item["settings"]
            or read(folder / "render.json") != item["render"]
            or item["render"]["plan_sha256"] != hashes["plan.json"]
        ):
            raise ValueError("Disagreement between run record and local artifacts")
        moving = plan["camera"] != "locked" or plan["moving_light"] or plan["family"] == "kinetic"
        pixels = observe(folder / "frames", cfg.frames, (cfg.width, cfg.width * 9 // 16), moving)
        defects = list(pixels["defects"])
        margin = min(min(x, y, 1 - r, 1 - t) for x, y, r, t in (v["bbox"] for v in rows))
        if plan["family"] != "landscape" and margin < 0.015:
            defects.append("framing")
        recorded = read(folder / "pixels.json")
        if (
            recorded["passed"] != pixels["passed"]
            or recorded["defects"] != pixels["defects"]
            or recorded["frames"] != cfg.frames
            or defects != item["defects"]
            or margin != item["margin"]
            or (pixels["passed"] and not defects) != item["technical_pass"]
        ):
            raise ValueError("Recomputed checks disagree")
        if item["accepted"]:
            if incumbent and not set(defects) < set(incumbent["defects"]):
                raise ValueError("Unjustified selection")
            incumbent = item
        checks.append(
            {
                "movie": verify_movie(folder / "preview.mp4", cfg),
                "geometry": geometry,
                "pixels": pixels,
                "original_pixels": recorded if pixels != recorded else None,
                "manifest": hashes,
            }
        )
    if (
        not incumbent
        or incumbent["take"] != report["selected"]
        or ((report["status"] == "technical_pass") != incumbent["technical_pass"])
    ):
        raise ValueError("Invalid status")
    return {"run": report, "checks": checks, "report_sha256": sha(root / "report.json")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--publish-movie", action="append", default=[])
    args = parser.parse_args()
    dest = args.destination
    dest.mkdir(parents=True)
    for root in args.runs:
        record = collect(root)
        write(dest / (root.name + ".json"), record)
        report = record["run"]
        if root.name in args.publish_movie:
            selected = root / report["selected"]
            for filename, suffix in (("preview.mp4", ".mp4"), ("frames/frame_0001.png", ".png")):
                shutil.copyfile(selected / filename, dest / (root.name + suffix))
        print(root.name, report["status"], report["selected"], round(report["elapsed_s"], 2))


if __name__ == "__main__":
    main()
