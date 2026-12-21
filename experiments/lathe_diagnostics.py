"""Read-only integrity and temporal checks for a single continuous Lathe shot.

These checks can flag intentional holds or cuts. They cannot establish that the
images depict the requested scene, or that a matching receipt is authentic.
"""

import json
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from statistics import median

from PIL import Image, ImageChops, ImageStat

_IDS = range(1, 97)
_BLACK_MAX = 2


def _document(path, errors):
    try:
        data = path.read_bytes()
        doc = json.loads(data)
        if not isinstance(doc, dict):
            raise TypeError("expected JSON object")
        return doc, sha256(data).hexdigest()
    except (OSError, TypeError, ValueError) as exc:
        errors.append(f"{path.name}: {exc}")
        return {}, None


def _source_timeline(scene, errors):
    # Check track coverage independently of the renderer and its schema loader.
    def complete(track):
        return isinstance(track, list) and len(track) == len(_IDS)

    if not complete(scene.get("camera")):
        errors.append("expected 96 cameras")
    for group in ("objects", "lights"):
        tracks = scene.get(group)
        if not isinstance(tracks, list) or not tracks:
            errors.append(f"missing {group}")
            continue
        for i, track in enumerate(tracks):
            if not isinstance(track, dict) or not complete(track.get("poses")):
                errors.append(f"expected 96 poses for {group}[{i}]")


def _timeline(values, name, errors):
    ids = [v for v in values if type(v) is int] if isinstance(values, list) else []
    if ids == list(_IDS) and ids == values:
        return set()
    errors.append(f"{name} must be ordered 1..96 exactly once")
    counts = Counter(ids)
    bad = {f for f in _IDS if counts[f] != 1}
    if not bad and len(ids) == len(_IDS):
        bad.update(f for f, v in zip(_IDS, ids) if f != v)
    return bad


def _decode(data, size):
    with Image.open(BytesIO(data), formats=["PNG"]) as im:
        if im.mode != "RGB" or im.size != size or im.n_frames != 1:
            raise ValueError(f"expected one RGB PNG {size}, got {im.mode} {im.size}")
        # Decoding alone can accept a missing end marker or a bad chunk CRC.
        im.verify()
    with Image.open(BytesIO(data), formats=["PNG"]) as im:
        # Hash the full decoded raster before averaging. Recompression can
        # hide a duplicate from the file digest, and reduction can lose detail.
        pixels = sha256(im.tobytes()).hexdigest()
        factor = max(1, (im.width + 159) // 160, (im.height + 89) // 90)
        return pixels, im.reduce(factor)


def _black(im):
    peak = max(hi for _, hi in im.getextrema())
    return peak, peak <= _BLACK_MAX


def _change(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def _limits(changes, f):
    # Changes are indexed by the arriving frame. Omit both edges of a
    # potential one-frame glitch from its own local reference population.
    samples = [v for i, v in changes.items() if 1 < abs(i - f) <= 9]
    if len(samples) < 4:
        return None
    center = median(samples)
    mad = median(abs(x - center) for x in samples)
    return {
        "median": center,
        "mad": mad,
        "low": center * 0.08,
        "high": center + max(8 * mad, 2 * center, 0.25),
    }


def _classify(change, limits):
    if change == 0 or (limits and change < limits["low"]):
        return "stale"
    if limits and change > limits["high"]:
        return "jump"
    return None


def _calibrate(images, limits, corrupt):
    # One independent substitution at a time. Only the two incident edges
    # change, so the leave-out limits above are identical after substitution.
    # No receipt mismatch credit for the three visual tests.
    trials = {"stale": {}, "blank": {}, "changed": {}, "corrupt": corrupt}
    for f, im in images.items():
        if f - 1 in images:
            prev = images[f - 1]
            trials["stale"][f] = _classify(_change(prev, prev), limits[f]) == "stale"
        _, trials["blank"][f] = _black(Image.new("RGB", im.size))
        if f - 1 in images and f + 1 in images:
            shifted = im.point([v ^ 128 for v in range(256)] * 3)
            trials["changed"][f] = all(
                _classify(_change(shifted, images[n]), limits[max(f, n)]) == "jump"
                for n in (f - 1, f + 1)
            )
    return {
        kind: {
            "tested": len(results),
            "detected": sum(results.values()),
            "missed_frames": [f for f, hit in results.items() if not hit],
        }
        for kind, results in trials.items()
    }


def diagnose(folder: Path, source: Path) -> dict:
    """Return JSON-ready findings. Calibration never writes or affects the verdict."""
    errors = []
    result, result_hash = _document(folder / "result.json", errors)
    scene, scene_hash = _document(source, errors)
    if not scene_hash or result.get("scene_sha256") != scene_hash:
        errors.append("scene_sha256 mismatch")
    _source_timeline(scene, errors)
    size = result.get("size")
    if not (
        isinstance(size, list) and len(size) == 2 and all(type(x) is int and x > 0 for x in size)
    ):
        errors.append("invalid size")
        size = []

    writes = result.get("writes")
    if not isinstance(writes, list):
        writes = []
    ids = [r.get("frame") if isinstance(r, dict) else None for r in writes]
    bad_frames = _timeline(result.get("frames"), "frames", errors)
    bad_writes = _timeline(ids, "writes", errors)
    hashes = {f: r.get("sha256") for f, r in zip(ids, writes) if type(f) is int}
    extra = {p.name for p in folder.glob("*.png")} - {f"frame_{f:04d}.png" for f in _IDS}
    if extra:
        errors.append(f"unexpected PNGs: {sorted(extra)}")

    rows = {}
    images = {}
    seen = {}
    corrupt = {}
    for f in _IDS:
        issues = []
        row = rows[f] = {"frame": f, "issues": issues}
        if f in bad_frames:
            issues.append("timeline")
        if f in bad_writes:
            issues.append("receipt")
        try:
            data = (folder / f"frame_{f:04d}.png").read_bytes()
            row["sha256"] = sha256(data).hexdigest()
            if row["sha256"] != hashes.get(f):
                issues.append("sha256")
            pixels, im = _decode(data, tuple(size))
        except FileNotFoundError:
            issues.append("missing")
            continue
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            issues.append("invalid_png")
            row["detail"] = str(exc)
            continue
        images[f] = im
        row["peak_rgb"], black = _black(im)
        if black:
            issues.append("black")
        first = seen.setdefault(pixels, f)
        if first != f:
            issues.append("duplicate")
            row["duplicate_of"] = first
        # Keep only the PNG signature and IHDR of this file. Avoid a second
        # pass over the compressed image data for the corruption trial.
        try:
            _decode(data[:33], tuple(size))
        except (OSError, ValueError, SyntaxError):
            corrupt[f] = True
        else:
            corrupt[f] = False

    changes = {f: _change(images[f - 1], im) for f, im in images.items() if f - 1 in images}
    limits = {f: _limits(changes, f) for f in changes}
    jumps = set()
    for f, change in changes.items():
        flag = _classify(change, limits[f])
        rows[f].update(change=change, limits=limits[f], transition=flag)
        if flag == "stale":
            rows[f]["issues"].append(flag)
        elif flag == "jump":
            jumps.add(f)

    # Localize paired jumps to their shared image. For an isolated cut,
    # attribute the transition to the incoming frame unless leaving a known fault.
    for f in jumps:
        if f + 1 in jumps or (f - 1 not in jumps and not rows[f - 1]["issues"]):
            rows[f]["issues"].append("discontinuity")

    failed = [f for f, row in rows.items() if row["issues"]]
    return {
        "passed": not errors and not failed,
        "errors": errors,
        "failed_frames": failed,
        "scene_sha256": scene_hash,
        "result_sha256": result_hash,
        "size": size,
        "frames_checked": len(images),
        "unique_rasters": len(seen),
        "change_metric": "RGB MAE (0..255) after box reduction to at most 160x90",
        "black_peak_max": _BLACK_MAX,
        "transitions_checked": len(changes),
        "median_change": median(changes.values()) if changes else None,
        "rows": list(rows.values()),
        "calibration_method": {
            "stale": "repeat previous reduced image, test incoming change",
            "blank": "replace reduced image with black, test peak channel value",
            "changed": "flip RGB high bits after reduction, require jumps on both sides",
            "corrupt": "truncate PNG after IHDR, require decoder rejection",
        },
        "calibration": _calibrate(images, limits, corrupt),
    }
