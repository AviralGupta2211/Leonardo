"""Independent observations for the IV watch study and four planted faults."""

import json
import random

import cv2
import numpy as np

from experiments.iv_audio import detect_cue, render_audio
from experiments.iv_composite import ROI, composite, matte, read_cg, save_png
from experiments.iv_delivery import dump
from experiments.iv_track import WITNESSES, digest


def reprojection(warp, row):
    points = np.float32(WITNESSES)[row["check_ids"]]
    if len(points) < 3:
        raise ValueError("Insufficient independent check points")
    predicted = cv2.perspectiveTransform(points[None], warp)[0]
    return np.linalg.norm(predicted - np.asarray(row["check_xy"]), axis=1)


def observe(plate, picture, warp, row, shadow, cue):
    # No compositor mask is read for the foreground check. Find a stricter
    # red core in the original frame, independently of the applied alpha.
    b, g, r = cv2.split(plate[ROI].astype(np.int16))
    contrast = r - np.maximum(b, g)
    n, labels, stats, centers = cv2.connectedComponentsWithStats(np.uint8(contrast > 45))
    if n < 2:
        raise ValueError("No foreground observation")
    i = 1 + stats[1:, 4].argmax()
    core = (labels == i) & (contrast >= 75)
    if core.sum() < 1800:
        raise ValueError("Not enough visible red hand")
    changed = np.any(plate[ROI][core] != picture[ROI][core], axis=1)
    # Expected receiving-side offset is pinned to this shot's art direction.
    # This tests temporal alignment of the shadow layer, not physical lighting.
    moments = cv2.moments(shadow.astype(np.float32))
    if moments["m00"] <= 0:
        raise ValueError("No shadow layer")
    pos = np.array([moments["m10"], moments["m01"]]) / moments["m00"]
    # A single chroma contour moves with compression and defocus. Compare
    # several levels on the same connected hand, retaining the earlier score.
    one_level = np.linalg.norm(pos - centers[i] - [3.0, 6.0])
    centroids = []
    for threshold in (20, 30, 40, 50, 60):
        count, _, sizes, locations = cv2.connectedComponentsWithStats(
            np.uint8(contrast > threshold)
        )
        if count < 2:
            raise ValueError("Incomplete foreground contour")
        centroids.append(locations[1 + sizes[1:, 4].argmax()])
    shift = np.linalg.norm(pos - np.mean(centroids, axis=0) - [3.0, 6.0])
    errors = reprojection(warp, row)
    return {
        "rms": float(np.sqrt(np.mean(errors**2))),
        "peak": float(errors.max()),
        "core_changed": int(changed.sum()),
        "core_pixels": int(core.sum()),
        "shadow_error": float(shift),
        "single_contour_error": float(one_level),
        "sound_offset": int(cue - 96000),
    }


def diagnose(o):
    flagged = []
    if o["rms"] > 1.0 or o["peak"] > 2.0:
        flagged.append("drift")
    if o["core_changed"]:
        flagged.append("leak")
    if o["shadow_error"] > 4:
        flagged.append("lag")
    if abs(o["sound_offset"]) > 2000:
        flagged.append("click")
    return flagged


def inspect(root):
    cv2.setNumThreads(2)
    rows = json.loads((root / "track.json").read_text())["tracks"]
    errors = []
    observations = []
    for row in rows:
        warp = np.float64(row["homography"])
        errors.extend(reprojection(warp, row))
        i = row["frame"]
        name = f"{i:04d}.png"
        if i < 48:
            if digest(root / "plate" / name) != digest(root / "continuous" / name):
                raise ValueError("Unexpected edit before the movement")
            continue
        base = cv2.imread(str(root / "plate" / name))
        comp = cv2.imread(str(root / "continuous" / name))
        diff = np.any(base != comp, axis=2)
        diff[ROI] = False
        if diff.any():
            raise ValueError("Unintended change outside the dial window")
        shade = cv2.imread(str(root / "continuous-layers" / "shadow" / name), cv2.IMREAD_UNCHANGED)
        o = observe(base, comp, warp, row, shade / 65535, 96000)
        observations.append({"frame": i, **o, "flagged": diagnose(o)})
    return {
        "rms": float(np.sqrt(np.mean(np.square(errors)))),
        "peak": float(max(errors)),
        "checks": len(errors),
        "missing": len(rows) * len(WITNESSES) - len(errors),
        "least_checks": min(len(row["check_ids"]) for row in rows),
        "warnings": [r["frame"] for r in observations if r["flagged"]],
        "core_changes": sum(r["core_changed"] for r in observations),
        "per_frame": observations,
    }


def controls(root, *, transfer=False):
    # Immutable controls for a local regression test. Only the observer's inputs
    # (pixels, recorded solve, shadow buffer and detected transient) are scored.
    rows = json.loads((root / "track.json").read_text())["tracks"]
    folder = root / ("transfer-controls" if transfer else "controls")
    folder.mkdir()
    render_audio(folder / "late", 102000)
    cue = detect_cue(root / "audio/mix.wav")
    late = detect_cue(folder / "late/mix.wav")
    frames = (54, 68, 80, 91) if transfer else (63, 75, 84, 95)
    cases = [(i, fault) for i in frames for fault in ("clean", "drift", "lag", "leak", "click")]
    random.Random(151).shuffle(cases)
    records = []
    for k, (i, fault) in enumerate(cases):
        name = f"{i:04d}.png"
        plate = cv2.imread(str(root / "plate" / name))
        cg = read_cg(root / "dial" / name)
        w = np.array(rows[i]["homography"])
        delay = 4 if transfer else 6
        prev = cv2.imread(str(root / "plate" / f"{i - delay:04d}.png"))
        dx, dy = (-3, 2) if transfer else (9, -5)
        altered = w if fault != "drift" else np.float64([[1, 0, dx], [0, 1, dy], [0, 0, 1]]) @ w
        result, layers = composite(
            plate,
            cg,
            altered,
            i,
            hide=fault != "leak",
            lag=matte(prev[ROI]) if fault == "lag" else None,
        )
        o = observe(
            plate, result, altered, rows[i], layers["shadow"], late if fault == "click" else cue
        )
        flagged = diagnose(o)
        save_png(folder / f"{k:02d}.png", result)
        save_png(
            folder / f"{k:02d}-shadow.png", np.rint(layers["shadow"] * 65535).astype(np.uint16)
        )
        # Apply only the repair requested by the observer, then compare to the
        # retained delivery, including pixels outside the rejected region.
        if any(label != "click" for label in flagged):
            fixed, _ = composite(
                plate,
                cg,
                w if "drift" in flagged else altered,
                i,
                hide=fault != "leak" or "leak" in flagged,
                lag=matte(prev[ROI]) if fault == "lag" and "lag" not in flagged else None,
            )
        else:
            fixed = result
        baseline = cv2.imread(str(root / "continuous" / name))
        broken_delta = int(np.count_nonzero(np.any(result != baseline, axis=2)))
        repaired_delta = int(np.count_nonzero(np.any(fixed != baseline, axis=2)))
        fixed_offset = o["sound_offset"]
        if "click" in flagged:
            corrected = folder / f"fixed-{k:02d}"
            render_audio(corrected, late - o["sound_offset"])
            fixed_offset = detect_cue(corrected / "mix.wav") - 96000
            if digest(corrected / "mix.wav") != digest(root / "audio/mix.wav"):
                raise ValueError("Repaired click differs from baseline")
        records.append(
            {
                "case": k,
                "frame": i,
                "injected": fault,
                "observed": o,
                "flags": flagged,
                "pixels_different": broken_delta,
                "after_repair": repaired_delta,
                "repaired_offset_samples": fixed_offset,
                "matched": flagged == ([] if fault == "clean" else [fault]),
            }
        )
    report = {
        "cases": records,
        "correct": sum(r["matched"] for r in records),
        "missed": sum(not r["flags"] and r["injected"] != "clean" for r in records),
        "false_positive": sum(bool(r["flags"]) and r["injected"] == "clean" for r in records),
        "failed_repair": sum(
            bool(r["after_repair"] or r["repaired_offset_samples"]) for r in records
        ),
    }
    dump(folder / "controls.json", report)
    return report


def revision(root, other, frame=75):
    from experiments.iv_composite import assemble

    name = f"{frame:04d}.png"
    assemble(root, [frame], "revision", other / "dial")
    a = cv2.imread(str(root / "continuous" / name))
    b = cv2.imread(str(root / "revision" / name))
    different = np.any(a != b, axis=2)
    changed = int(different.sum())
    alpha = cv2.imread(str(root / "continuous-layers" / "coverage" / name), cv2.IMREAD_UNCHANGED)
    damage = int(different[ROI][alpha == 0].sum())
    different[ROI] = False
    damage += int(different.sum())
    same_masks = all(
        digest(root / "continuous-layers" / m / name) == digest(root / "revision-layers" / m / name)
        for m in ("coverage", "foreground", "shadow")
    )
    if not same_masks or damage or changed == 0:
        raise ValueError("Unexpected change outside the gear revision")
    return {
        "frame": frame,
        "changed": changed,
        "protected_changes": damage,
        "same_masks": same_masks,
    }
