"""Learn a narrower reflection power from a failed but intact strip study."""

import argparse
import itertools
import json
import math
import time
from pathlib import Path

from leonardo.studio import glint, images
from leonardo.studio.runtime import HERE, Settings, cpu, read, sha, write

from .spiral import run
from .studio_evidence import _same, verify_movie

_DRAFTS = Path(__file__).resolve().parents[1] / "evidence/11-drafts/third.json"
_FRAMES = {f"frames/frame_{n:04}.png" for n in range(1, 97)}
_BASIS = {f"basis/strip_{n:02}.exr" for n in range(7)}
_REQUIRED = (
    _FRAMES
    | _BASIS
    | {
        "shot.blend",
        "check.json",
        "pixels.json",
        "glint.json",
        "settings.json",
        "render.json",
        "preview.mp4",
    }
)


def _require_file(path):
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Missing, linked or empty {path.name}")


def _record(path):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError(f"Duplicate field in {path.name}")
        return result

    _require_file(path)
    data = json.loads(path.read_text(), object_pairs_hook=unique)
    if not isinstance(data, dict) or not data:
        raise ValueError(f"Expected object in {path.name}")
    return data


def _artifacts(folder, row):
    manifest = folder / "checksums.json"
    hashes = _record(manifest)
    if sha(manifest) != row["manifest"]:
        raise ValueError("Changed manifest")
    if hashes.keys() != _REQUIRED:
        raise ValueError("Missing or unexpected study outputs")
    for name in ("frames", "basis"):
        directory = folder / name
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Missing or linked study directory")
    for name, digest in hashes.items():
        path = folder / name
        _require_file(path)
        if sha(path) != digest:
            raise ValueError("Changed study artifact")
    if (
        set(folder.glob("*.blend")) != {folder / "shot.blend"}
        or {p.relative_to(folder).as_posix() for p in (folder / "basis").iterdir()} != _BASIS
    ):
        raise ValueError("Unexpected study artifact")
    return hashes


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _power(value):
    return _number(value) and 0.0001 <= value <= 3


def _settings(settings):
    cfg = Settings(**{k: settings[k] for k in Settings.__dataclass_fields__})
    if not _number(cfg.ev) or not _number(cfg.framing):
        raise ValueError("Invalid exposure or framing")
    cfg.check()
    expected = set(Settings.__dataclass_fields__) | {"brief", "basis", "watts"}
    if cfg.assets == "hybrid":
        expected.add("wood_sha256")
        if settings.get("wood_sha256") != sha(HERE / "resources/wood.jpg"):
            raise ValueError("Changed wood asset")
    if (
        settings.keys() != expected
        or settings["basis"] is not True
        or cfg.frames != 96
        or cfg.width not in (640, 1280)
        or cfg.reuse
        or cfg.framing != 1
        or not _power(settings["watts"])
        or settings["brief"] != read(_DRAFTS)["p2"]
    ):
        raise ValueError("Expected a spiral basis study")
    return cfg


def _verify_render(folder, render, hashes, cfg, watts):
    basis = render["basis"]
    if not isinstance(basis, dict) or not basis:
        raise ValueError("Missing strip basis")
    expected = {
        "basis_count": 7,
        "frame_count": cfg.frames,
        "width": cfg.width,
        "height": cfg.width * 9 // 16,
        "energy": watts,
        "sigma": 0.82,
        "color_space": "Linear Rec.709",
        "source_sha256": {name: hashes[name] for name in _BASIS},
        "basis_bytes": sum((folder / name).stat().st_size for name in _BASIS),
        "frames_bytes": sum((folder / name).stat().st_size for name in _FRAMES),
    }
    times = ("basis_render_s", "basis_s", "synthesis_s", "total_s")
    device = render["device"]
    if (
        render.keys() != {"version", "device", "samples", "build_s", "render_s", "basis"}
        or not _same(basis, {**expected, **{k: basis[k] for k in times}})
        or not all(
            _number(t) and t >= 0
            for t in (render["render_s"], render["build_s"], *(basis[k] for k in times))
        )
        or basis["basis_render_s"] > basis["basis_s"]
        or not math.isclose(basis["basis_s"] + basis["synthesis_s"], basis["total_s"])
        or basis["total_s"] > render["render_s"]
        or not _same(render["samples"], cfg.samples)
        or not isinstance(render["version"], str)
        or not render["version"].strip()
        or not isinstance(device, str)
        or not device.strip()
        or (device == "CPU") != (cfg.device == "CPU")
    ):
        raise ValueError("Inconsistent render or strip basis")


def _verify_check(check):
    bounds = check["bounds"]
    centers = check["light_centroids"]
    if (
        check.keys() != {"status", "frames", "bounds", "gap_m", "light_centroids"}
        or check["status"] != "pass"
        or not _same(check["frames"], 96)
        or not isinstance(centers, list)
        or len(centers) != 96
        or not all(map(_number, centers))
        or any(a >= b for a, b in itertools.pairwise(centers))
        or not isinstance(bounds, dict)
        or bounds.keys() != {"Hero.Tin", "Hero.Soap", "Hero.Lid"}
        or any(len(axes) != 3 for axes in bounds.values())
        or any(
            not (_number(lo) and _number(hi) and lo < hi)
            for axes in bounds.values()
            for lo, hi in axes
        )
    ):
        raise ValueError("Incomplete reopen check")
    tin, soap, lid = (bounds[k] for k in ("Hero.Tin", "Hero.Soap", "Hero.Lid"))
    gap = lid[0][0] - tin[0][1]
    if (
        check["gap_m"] != gap
        or not 0.003 < gap < 0.02
        or not -0.002 < tin[2][0] < 0.002
        or not -0.002 < lid[2][0] < 0.002
        or soap[2][1] <= 0
        or any(soap[i][0] < tin[i][0] or soap[i][1] > tin[i][1] for i in (0, 1))
    ):
        raise ValueError("Inconsistent reopen bounds")


def verify(folder):
    """Replay the host checks on a complete local spiral --basis run."""
    try:
        return _verify(folder)
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("Malformed spiral study") from exc


def _verify(folder):
    row = _record(folder / "summary.json")
    hashes = _artifacts(folder, row)
    settings = _record(folder / "settings.json")
    cfg = _settings(settings)
    render = _record(folder / "render.json")
    _verify_render(folder, render, hashes, cfg, settings["watts"])
    _verify_check(_record(folder / "check.json"))
    frames = folder / "frames"
    pixels = images.observe(frames, 96, (cfg.width, cfg.width * 9 // 16), True)
    local = glint.inspect(frames)
    passed = pixels["passed"] and local["status"] == "pass"
    expected = {
        "status": "technical_pass" if passed else "unresolved",
        "creative_acceptance": "incomplete",
        "human_edits_inside_loop": 0,
        "manifest": row["manifest"],
        "project": hashes["shot.blend"],
        "defects": pixels["defects"],
        "glint": local["status"],
        "render": render,
        "movie": verify_movie(folder / "preview.mp4", cfg),
        "total_s": row["total_s"],
        "cpu_s": row["cpu_s"],
    }
    if (
        pixels["passed"] is not (not pixels["defects"])
        or not _same(pixels, _record(folder / "pixels.json"))
        or not _same(local, _record(folder / "glint.json"))
        or not all(_number(t) and t >= 0 for t in (row["total_s"], row["cpu_s"]))
        or not _same(row, expected)
    ):
        raise ValueError("Inconsistent study")
    return row, settings, cfg, pixels, local


def propose(watts, pixels, local):
    """Reduce only the strip power if the moving highlight is overexposed."""
    if not _power(watts) or pixels.get("defects") != ["bright"] or local.get("status") != "pass":
        return None
    luma = local.get("measurements", {}).get("median_highlight_luma")
    clip, peak = pixels.get("max_white_clip"), pixels.get("max_p95")
    if (
        pixels.get("passed", False) is not False
        or local.get("reasons")
        or not _number(luma)
        or not 220 <= luma <= 255
        or not all(_number(x) and 0 <= x <= 1 for x in (clip, peak))
    ):
        return None
    # Reserve one stop for moving specular peaks. Allow another when a
    # material fraction of the picture clips or highlights approach white.
    hard = clip > 0.02 or peak >= 0.99
    reduced = watts / (4 if hard else 2)
    return reduced if reduced >= 0.0001 else None


def _summary_digest(folder):
    path = folder / "summary.json"
    _require_file(path)
    return sha(path)


def tune(source, out):
    start, process = time.perf_counter(), cpu()
    source, out = source.resolve(), out.resolve()
    if out.is_relative_to(source):
        raise ValueError("Use a separate repair path")
    out.mkdir(parents=True)
    report = {
        "status": "error",
        "selected": None,
        "creative_acceptance": "incomplete",
        "human_edits_inside_loop": 0,
    }
    try:
        report["original"] = _summary_digest(source)
        row, settings, cfg, pixels, local = verify(source)
        report["original_s"] = row["total_s"]
        report["original_watts"] = settings["watts"]
        power = propose(settings["watts"], pixels, local)
        if power is None:
            report["status"] = "no_proposal"
            return report
        report["proposed_watts"] = power
        repair = out / "repair"
        repaired = run(repair, cfg, watts=power, basis=True)
        report["repair"] = _summary_digest(repair)
        other, changed, _, new_pixels, new_local = verify(repair)
        if (
            not _same(changed, dict(settings, watts=power))
            or not _same(other, repaired)
            or other["project"] == row["project"]
            or other["render"]["version"] != row["render"]["version"]
            or other["render"]["device"] != row["render"]["device"]
            or not _same(_record(source / "check.json"), _record(repair / "check.json"))
        ):
            raise ValueError("Unexpected edit outside the strip settings")
        if not _same(verify(source)[0], row) or _summary_digest(source) != report["original"]:
            raise ValueError("Source changed")
        if (
            other["status"] == "technical_pass"
            and new_pixels["passed"] is True
            and new_local["status"] == "pass"
            and new_pixels["max_white_clip"] < pixels["max_white_clip"]
            and new_pixels["max_p95"] < pixels["max_p95"]
        ):
            # The other run may have changed while we replayed the frame checks.
            _artifacts(source, row)
            _artifacts(repair, other)
            if (
                _summary_digest(source) != report["original"]
                or _summary_digest(repair) != report["repair"]
            ):
                raise ValueError("Study changed during verification")
            report.update(status="technical_pass", selected="repair")
        else:
            report["status"] = "rejected"
    finally:
        report.update(total_s=time.perf_counter() - start, cpu_s=cpu() - process)
        write(out / "tuning.json", report)
    if report["selected"]:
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
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    result = tune(**vars(parser.parse_args()))
    print(result)
    raise SystemExit(4 if result["status"] == "technical_pass" else 3)
