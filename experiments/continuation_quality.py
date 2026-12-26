"""Offline, native-resolution Forge stills. No transition, delivery or speed inference."""

import json
import re
from pathlib import Path

from PIL import ImageChops, ImageFile

from . import priority_score, reforge, rescue_metric, take_metrics, witness_math, witness_runs
from .halo_run import digest
from .priority_shader import COUNT
from .quota_record import SIZE

_STUDY = Path(__file__).resolve().parents[1] / "evidence/77-priority/priority-6-2.json"
_LIMITS = {**take_metrics._LIMITS, "min_block_ssim": take_metrics._LIMITS["min_ssim"]}


def references(root: Path, shot: str, frame: int) -> tuple[Path, Path]:
    """Return Witness cap-64 paths in seed order. Leave absent files for compare to report."""
    if shot not in witness_runs.SHOTS or type(frame) is not int or frame not in witness_runs.FRAMES:
        raise ValueError("Expected original or edit at development frame 1, 48 or 96")
    base = root / "forge/hero"
    name = f"frame_{frame:04d}.png"
    paths = base / f"seed101{shot}" / name, base / f"seed211{shot}" / name
    pins = json.loads(_STUDY.read_bytes())["reference_sha256"][f"{shot}-{frame}"]
    for path, expected in zip(paths, pins, strict=True):
        if path.is_symlink() or (
            path.exists() and (not path.is_file() or digest(path) != expected)
        ):
            raise ValueError(f"Changed Witness control: {path}")
    return paths


def _gates(row):
    failed = reforge.defects(row)
    row["defects"] = failed
    row["spatial_passed"] = not failed
    row["gates"] = {
        gate: None if gate == "max_temporal_mae" else gate not in failed for gate in _LIMITS
    }


def _single(frame, reference, image):
    row, _ = take_metrics._measure(frame, reference, image, None)
    row["peak_rgb8"] = max(hi for _, hi in ImageChops.difference(reference, image).getextrema())
    return row


def compare(candidate: Path, first: Path, second: Path) -> dict:
    """Score X against A and B, and A against B. Use references() for pinned controls.

    For arbitrary paths the caller establishes alignment and independent seeds.
    Missing controls leave paired counts and locations unknown, never zero.
    references_qualified means spatial agreement only. A still cannot qualify a take.
    Boxes are half-open pixel coordinates in raster order, including the clipped last row.
    """
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise ValueError("Disable truncated image loading")
    frames = {
        int(m[1])
        for path in (candidate, first, second)
        if path is not None and (m := re.fullmatch(r"frame_(\d{4})\.png", path.name))
    }
    if len(frames) > 1:
        raise ValueError("Mismatched frame numbers")
    frame = next(iter(frames), None)
    image = take_metrics._read(candidate, SIZE)
    paths = {"a": first, "b": second}
    missing = [k for k, p in paths.items() if p is None or not p.exists()]
    if not missing and first.samefile(second):
        raise ValueError("Expected two independent controls")
    refs = {k: take_metrics._read(p, SIZE) for k, p in paths.items() if k not in missing}
    report = {
        "thresholds": dict(_LIMITS),
        "missing_references": missing,
        "references_qualified": False,
        "protocol_passed": None,
        "speed_credit": False,
    }
    if missing:
        report.update(
            blocks=COUNT,
            a=None,
            b=None,
            ab=None,
            signed_mse=None,
            noise_floor=None,
            mse_xa=None,
            mse_xb=None,
            failures_xa=None,
            failures_xb=None,
            failures_ab=None,
            failures_both=None,
            failures_both_with_agreement=None,
            worst_persistent_xyxy=None,
            worst_persistent_ssim=None,
            min_block_ssim=None,
            max_tile_mae=None,
            peak_rgb8=None,
            recurrent=None,
            recurrent_xyxy=None,
            disagreement_xyxy=None,
            worst_recurrent_xyxy=None,
            worst_recurrent_ssim=None,
        )
        for key, ref in refs.items():
            report[key] = _single(frame, ref, image)
            _gates(report[key])
            scale = image.width * image.height * 3 * 255**2
            report[f"mse_x{key}"] = witness_math._squared_error(image, ref) / scale
            scores = rescue_metric.scores(image, ref)
            report[f"failures_x{key}"] = sum(s < _LIMITS["min_ssim"] for s in scores)
        return report

    a, b = refs["a"], refs["b"]
    paired, failed = priority_score.measure(frame, image, a, b)
    report.update(paired)
    report["ab"] = _single(frame, a, b)
    for key in ("a", "b", "ab"):
        _gates(report[key])
    report["references_qualified"] = report["ab"]["spatial_passed"]
    report["recurrent_xyxy"] = [take_metrics._box(i, SIZE) for i in sorted(failed)]
    report["disagreement_xyxy"] = [
        take_metrics._box(i, SIZE)
        for i, score in enumerate(rescue_metric.scores(a, b))
        if score < _LIMITS["min_ssim"]
    ]
    return report
