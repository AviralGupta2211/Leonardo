"""Frozen Window movie cost model and opt-in planner. No renderer or training I/O.

From the repository root with PYTHONPATH=src, extract just .bounds from a
non-native Window plan.json (top-down, half-open, already padded by Interval).
Keep the forecast before measuring. Use a fresh forecast after any scene edit.

    python -m experiments.autofilm profile
    python -m experiments.autofilm predict bounds.json --validated-window > forecast.json
    python -m experiments.autofilm report forecast.json native_dir interval_dir
    python -m experiments.autofilm report forecast.json film.json --shot original
    python -m experiments.autofilm calibration

--validated-window attests to the exact profile AND a freshly validated
Interval studio as in window.md. This requires evaluated all-mesh support
including receivers, opaque uniform calibrated world, camera-invisible area
lights, perspective, no DOF, motion blur, volumes, instances or post effects.
Bounds cannot establish this. For integration, call checked_schedule with
fresh bounds and the actual configured Window job and settings before use.
Keep Window's project checks, projection, rim
guards, movie verification, matched native comparison and independent review.
On any failure stop and return to a verified native control. Charge failed work.

Target is result.wall_s from saved-scene verification through decoded movie.
No addition of overlapping timers. Charge any separate projection, selection,
construction, review or retries separately in a campaign. The intercept absorbs
shared work including first allocation. Each additional size run must save
about 0.84 MP over the take to pay for itself. Runs proxy potential allocation
cost, without profiling attribution. Origin changes are correlated with size
changes and have no separately fitted coefficient. Bounds measure support,
not shading complexity. Both native predictions coincide even though the two
native observations differ by 13.4 s. Ten single timings on two related layouts
give no uncertainty guarantee, transfer evidence, acceptance or speedup claim.
"""

import argparse
import hashlib
import json
from pathlib import Path

from . import window_plan
from .interval_plan import area
from .lathe_schema import require, unique

TRAINING_SHA256 = "4c45df8237d00be7b691832236a23c4295cd084921b9165f0360b779b9eb8034"
# Pooled OLS on 10 whole-take clocks, rounded to nine decimals. See calibration.
BASE_S = 15.171994576
PER_MP_S = 0.385311314
PER_CHANGE_S = 0.324143873
MODES = ("native", "fixed", "moving", "interval", "tight")
JOB = {
    "size": [1920, 1080],
    "frames": list(range(1, 97)),
    "samples": 8,
    "adaptive": 0.05,
    "seed": 37,
    "grid": 32,
    "margin": 32,
    "runs": 4,
    "transport": "tga",
    "movie": True,
    "save_png": False,
}
SETTINGS = {
    "blender": "4.5.18 LTS",
    "devices": ["Apple M3 Pro (GPU - 18 cores)"],
    "device": "GPU",
    "compute_device_type": "METAL",
    "samples": 8,
    "seed": 37,
    "use_animated_seed": False,
    "use_adaptive_sampling": True,
    "threshold": 0.05000000074505806,
    "sampling_pattern": "AUTOMATIC",
    "denoise": True,
    "denoiser": "OPENIMAGEDENOISE",
    "denoising_use_gpu": True,
    "prefilter": "ACCURATE",
    "quality": "HIGH",
    "guides": "RGB_ALBEDO_NORMAL",
    "layer_denoise": True,
    "pixel_filter_type": "BOX",
    "dither_intensity": 0.0,
    "use_persistent_data": True,
    "bounces": {"max_bounces": 3, "diffuse_bounces": 1, "glossy_bounces": 2},
    "view": "AgX",
    "look": "AgX - Medium High Contrast",
    "camera": "Track",
    "format": "TARGA_RAW",
}
PROFILE = {"job": JOB, "settings": SETTINGS, "fps": 24, "sky_rgb": [46, 60, 77], "trim": 8}


def canonical(value):
    """Compare JSON types strictly, in particular true versus 1."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


PROFILE_SHA256 = digest(PROFILE)


def validate_profile(job, settings):
    """Fail closed on any change to Window's render recipe. Identity can vary."""
    require(digest(PROFILE) == PROFILE_SHA256, "Changed Window profile")
    identity = {"shot", "project", "parent", "scene_sha256", "build_sha256", "mode"}
    recipe = {k: v for k, v in job.items() if k not in identity}
    render = dict(settings)
    meshes = render.pop("meshes", None)
    require(
        canonical(recipe) == canonical(JOB)
        and job.get("mode") in MODES
        and type(meshes) is int
        and meshes > 0
        and canonical(render) == canonical(SETTINGS),
        "Unsupported Window job or renderer settings",
    )


def wall_s(pixels, size_changes):
    """96-frame prediction in seconds. One initial film is always required."""
    require(type(pixels) is int and 0 < pixels <= 96 * 1920 * 1080, "Invalid pixel count")
    require(type(size_changes) is int and 0 <= size_changes < 96, "Invalid size changes")
    return BASE_S + PER_MP_S * (pixels / 1e6) + PER_CHANGE_S * size_changes


def schedule(mode, bounds):
    return window_plan.schedule({**JOB, "mode": mode}, None if mode == "native" else bounds)


def _select(arms, validated, edge):
    """Upgrade in order of complexity only on a material win over the incumbent."""
    if not validated:
        return "native", "Window contract unconfirmed"
    if edge:
        return "native", "edge contact or uncertain projection"
    chosen = "native"
    for mode in MODES[1:]:
        row = arms[mode]
        # Avoid extrapolating change frequency beyond both training maxima.
        if row["size_changes"] > 40 or row["rect_changes"] > 43:
            continue
        current = arms[chosen]["predicted_wall_s"]
        # Native spread is large. The 10 s floor covers the largest fitted
        # native-vs-crop gap error. Crop upgrades have a smaller engineering
        # deadband. Neither rule is a statistical confidence interval.
        margin = max(10.0, 0.10 * current) if chosen == "native" else max(2.0, 0.05 * current)
        if current - row["predicted_wall_s"] > margin:
            chosen = mode
    reason = "material predicted savings" if chosen != "native" else "no safe material savings"
    return chosen, reason


def predict(bounds, *, validated_window=False):
    """Only the ordered 96-box array enters prediction. Opt-in affects selection only."""
    require(digest(PROFILE) == PROFILE_SHA256, "Changed Window profile")
    require(type(validated_window) is bool, "Expected explicit boolean opt-in")
    require(isinstance(bounds, (list, tuple)) and len(bounds) == 96, "Need 96 projected bounds")
    require(
        all(isinstance(b, (list, tuple)) and len(b) == 4 for b in bounds),
        "Expected four coordinates per bound",
    )
    bounds = [list(b) for b in bounds]
    plans = {mode: schedule(mode, bounds) for mode in MODES}  # checks types and containment
    edge = any(x == 0 or y == 0 or r == 1920 or b == 1080 for x, y, r, b in bounds)
    minimum = sum(map(area, plans["tight"]["rects"]))
    arms = {}
    for mode, plan in plans.items():
        pixels = sum(map(area, plan["rects"]))
        changes = plan["size_runs"] - 1
        arms[mode] = {
            "rects_sha256": digest(plan["rects"]),
            "submitted_pixels": pixels,
            "extra_over_tight_pixels": pixels - minimum,
            "size_changes": changes,
            "rect_changes": plan["rect_runs"] - 1,
            "pixel_s": round(PER_MP_S * pixels / 1e6, 6),
            "change_s": round(PER_CHANGE_S * changes, 6),
            "predicted_wall_s": round(wall_s(pixels, changes), 6),
        }
    choice, reason = _select(arms, validated_window, edge)
    return {
        "model": "autofilm-v1",
        "training_sha256": TRAINING_SHA256,
        "profile_sha256": PROFILE_SHA256,
        "base_s": BASE_S,
        "per_mp_s": PER_MP_S,
        "per_change_s": PER_CHANGE_S,
        "bounds": bounds,
        "bounds_sha256": digest(bounds),
        "support_pixels": sum(map(area, bounds)),
        "validated_window": validated_window,
        "arms": arms,
        "selected": choice,
        "reason": reason,
        "predicted_saving_s": round(
            arms["native"]["predicted_wall_s"] - arms[choice]["predicted_wall_s"], 6
        ),
    }


def replay(forecast, bounds):
    current = predict(bounds, validated_window=forecast["validated_window"])
    require(canonical(current) == canonical(forecast), "Stale or changed forecast")
    return current


def checked_schedule(forecast, bounds, job, settings):
    """Recheck the recommendation against a fresh projection before rendering.

    Caller must still validate the actual scene and project binding each time.
    Two scenes with identical bounds cannot be distinguished by the forecast.
    """
    validate_profile(job, settings)
    current = replay(forecast, bounds)
    require(job["mode"] == current["selected"], "Different mode from recommendation")
    return schedule(current["selected"], current["bounds"])


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("profile", help="show the only supported render recipe")
    commands.add_parser("calibration", help="replay the pinned ten training observations")
    p = commands.add_parser("predict", allow_abbrev=False)
    p.add_argument("bounds", type=Path, help="standalone JSON list of 96 Interval boxes")
    p.add_argument(
        "--validated-window",
        action="store_true",
        help="attest to exact profile and full Interval/Window safety checks (see module help)",
    )
    r = commands.add_parser("report", help="compare a frozen forecast with Window receipts")
    r.add_argument("forecast", type=Path)
    r.add_argument("sources", type=Path, nargs="+", help="arm directories or one film.json")
    r.add_argument("--shot", help="required key when using a film.json")
    args = parser.parse_args(argv)
    try:
        if args.command == "profile":
            result = PROFILE
        elif args.command == "predict":
            result = predict(read(args.bounds), validated_window=args.validated_window)
        else:
            from . import autofilm_report

            if args.command == "calibration":
                result = autofilm_report.calibration()
            else:
                result = autofilm_report.report(read(args.forecast), args.sources, args.shot)
        print(canonical(result))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
