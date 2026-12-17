"""Compare two intact run directories from the same controlled generator."""

import math
import time
from pathlib import Path

from leonardo.studio.images import compare, observe
from leonardo.studio.runtime import Settings, cpu, read, sha, write

from .studio_evidence import verify_movie


def audit(folder, indicator, enabled, witness, detector, moving):
    row = read(folder / "summary.json")
    for key in ("total_s", "cpu_s"):
        t = row[key]
        if (
            type(t) not in (float, int)
            or not math.isfinite(t)
            or t < 0
            or (key == "total_s" and t == 0)
        ):
            raise ValueError("Invalid recorded time")
    if row["total_s"] < row["render"].get("render_s", 0) + row["render"].get("build_s", 0):
        raise ValueError("Incomplete recorded time")
    manifest = folder / "checksums.json"
    if sha(manifest) != row["manifest"]:
        raise ValueError("Mismatched manifest")
    files = read(manifest)
    required = {
        "shot.blend",
        "preview.mp4",
        "settings.json",
        "check.json",
        "render.json",
        "pixels.json",
        witness + ".json",
        *(f"frames/frame_{n:04}.png" for n in range(1, 97)),
    }
    if not files.keys() >= required:
        raise ValueError("Missing protected file")
    for name, digest in files.items():
        p = folder / name
        if not p.resolve().is_relative_to(folder) or not p.is_file() or sha(p) != digest:
            raise ValueError(f"Changed artifact {name}")
    settings = read(folder / "settings.json")
    if settings.pop(indicator) is not enabled or settings["frames"] != 96:
        raise ValueError("Expected full reference followed by experimental candidate")
    width = settings["width"]
    movie = verify_movie(folder / "preview.mp4", Settings(width=width))
    size = (width, width * 9 // 16)
    check = read(folder / "check.json")
    local = detector(folder / "frames")
    pixels = observe(folder / "frames", 96, size, moving)
    if (
        row["render"] != read(folder / "render.json")
        or check["status"] != "pass"
        or movie != row["movie"]
        or row["project"] != files["shot.blend"]
        or row["creative_acceptance"] != "incomplete"
        or row["render"]["samples"] != settings["samples"]
        or pixels != read(folder / "pixels.json")
        or local != read(folder / (witness + ".json"))
    ):
        raise ValueError("Recomputed evidence disagrees")
    valid = row["status"] == "technical_pass" and pixels["passed"] and local["status"] == "pass"
    return row, settings, check, valid


def measure(reference, candidate, out, *, indicator, witness, detector, moving, validate):
    """No artistic acceptance. Host comparison overhead is timed separately."""
    start, clock = time.perf_counter(), cpu()
    reference, candidate, out = (Path(p).resolve() for p in (reference, candidate, out))
    if out.exists() or out.is_relative_to(reference) or out.is_relative_to(candidate):
        raise ValueError("Choose a fresh comparison path outside the original runs")
    identities = [sha(p / "summary.json") for p in (reference, candidate)]
    rows = []
    for folder, enabled in [(reference, False), (candidate, True)]:
        row, settings, observed, valid = audit(
            folder, indicator, enabled, witness, detector, moving
        )
        validate(folder, enabled, row, settings)
        rows.append((row, settings, observed, valid))
    (a, first, left, pass_a), (b, second, right, pass_b) = rows
    if (
        first != second
        or left != right
        or any(a["render"][k] != b["render"][k] for k in ("version", "device", "samples"))
    ):
        raise ValueError("Unequal settings or observed geometry")
    width = first["width"]
    metrics = compare(reference / "frames", candidate / "frames", 96, (width, width * 9 // 16))
    if identities != [sha(p / "summary.json") for p in (reference, candidate)]:
        raise ValueError("Run summary changed during comparison")
    result = {
        "metric_pass": bool(pass_a and pass_b and metrics["protocol_passed"]),
        "summary_sha256": identities,
        "matched_quality": "unverified",
        "comparison": metrics,
        "wall_s": [a["total_s"], b["total_s"]],
        "cpu_s": [a["cpu_s"], b["cpu_s"]],
        "validation_s": time.perf_counter() - start,
        "validation_cpu_s": cpu() - clock,
    }
    write(out, result)
    return result
