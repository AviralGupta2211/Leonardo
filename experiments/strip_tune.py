"""Learn a narrower reflection power from a failed but intact strip study."""

import argparse
import time
from pathlib import Path

from leonardo.studio import glint, images
from leonardo.studio.runtime import Settings, cpu, read, sha, write

from .spiral import run


def verify(folder):
    row = read(folder / "summary.json")
    manifest = folder / "checksums.json"
    if sha(manifest) != row["manifest"]:
        raise ValueError("Changed manifest")
    hashes = read(manifest)
    required = {
        "shot.blend",
        "check.json",
        "pixels.json",
        "glint.json",
        "settings.json",
        "render.json",
        "preview.mp4",
        *(f"frames/frame_{n:04}.png" for n in range(1, 97)),
    }
    if not required <= hashes.keys():
        raise ValueError("Missing required outputs")
    for name, digest in hashes.items():
        f = folder / name
        if not f.resolve().is_relative_to(folder) or sha(f) != digest:
            raise ValueError("Changed study artifact")
    settings = read(folder / "settings.json")
    cfg = Settings(**{k: settings[k] for k in Settings.__dataclass_fields__})
    cfg.check()
    frames = folder / "frames"
    pixels = images.observe(frames, 96, (cfg.width, cfg.width * 9 // 16), True)
    local = glint.inspect(frames)
    if (
        not settings["basis"]
        or cfg.frames != 96
        or read(folder / "check.json")["status"] != "pass"
        or pixels != read(folder / "pixels.json")
        or local != read(folder / "glint.json")
        or row["defects"] != pixels["defects"]
        or row["glint"] != local["status"]
        or row["project"] != hashes["shot.blend"]
        or row["render"] != read(folder / "render.json")
    ):
        raise ValueError("Inconsistent study")
    return row, settings, cfg, pixels, local


def propose(watts, pixels, local):
    """Reduce only the strip power if the moving highlight is overexposed."""
    if pixels["defects"] != ["bright"] or local["status"] != "pass":
        return None
    if local["measurements"]["median_highlight_luma"] < 220:
        return None
    # Reserve one stop for moving specular peaks. Allow another when a
    # material fraction of the picture clips or highlights approach white.
    hard = pixels["max_white_clip"] > 0.02 or pixels["max_p95"] >= 0.99
    reduced = watts / (4 if hard else 2)
    return reduced if reduced >= 0.0001 else None


def tune(source, out):
    start, process = time.perf_counter(), cpu()
    source, out = source.resolve(), out.resolve()
    if out.is_relative_to(source):
        raise ValueError("Use a separate repair path")
    out.mkdir(parents=True)
    report = {
        "status": "error",
        "selected": None,
        "original": sha(source / "summary.json"),
        "creative_acceptance": "incomplete",
        "human_edits_inside_loop": 0,
    }
    try:
        row, settings, cfg, pixels, local = verify(source)
        report["original_s"] = row["total_s"]
        report["original_watts"] = settings["watts"]
        power = propose(settings["watts"], pixels, local)
        if power is None:
            report["status"] = "no_proposal"
            return report
        report["proposed_watts"] = power
        repaired = run(out / "repair", cfg, watts=power, basis=True)
        other, changed, _, new_pixels, new_local = verify(out / "repair")
        if (
            changed != dict(settings, watts=power)
            or other != repaired
            or read(source / "check.json")["bounds"] != read(out / "repair/check.json")["bounds"]
        ):
            raise ValueError("Unexpected edit outside the strip settings")
        if sha(source / "summary.json") != report["original"] or verify(source)[0] != row:
            raise ValueError("Source changed")
        report["repair"] = sha(out / "repair/summary.json")
        report["status"] = "rejected"
        if (
            new_pixels["passed"]
            and new_local["status"] == "pass"
            and new_pixels["max_white_clip"] < pixels["max_white_clip"]
            and new_pixels["max_p95"] < pixels["max_p95"]
        ):
            report.update(status="technical_pass", selected="repair")
            write(
                out / "skill.json",
                {
                    "operation": "set_strip_power",
                    "watts": power,
                    "scope": "spiral",
                    "measured_assets": cfg.assets,
                    "source": report["original"],
                    "evidence": report["repair"],
                },
            )
    finally:
        report.update(total_s=time.perf_counter() - start, cpu_s=cpu() - process)
        write(out / "tuning.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    result = tune(**vars(parser.parse_args()))
    print(result)
    raise SystemExit(4 if result["status"] == "technical_pass" else 3)
