"""Inspect lossless on-screen footage against independent source-only observations.

Do not credit an unscheduled frame as a tested output. For every annotation
report which original and which cut exposure support that statement. Lossy
export verification and perceptual review are separate tests.
"""

import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from . import attach, matte, occlusion, plate, stock, weave
from .plate import digest, need, read, write


def expanded(field, default=0.0):
    result = np.full(plate.SHAPE[:2], default, np.float32)
    result[attach.BOX] = field
    return result


def protection(i, original, samples):
    mask = matte.foreground(original)
    # A fully opaque paint card isolates visibility from the footprint.
    coverage = expanded(1 - mask)
    return occlusion.audit_frame(i, original, original, samples, visibility=coverage)


def summary_visibility(rows):
    result = {}
    for key in ("foreground", "exposed"):
        panels = [r["labels"][key] for r in rows if key in r["labels"]]
        count = sum(p["pixels"] for p in panels)
        need(count > 0, "missing hand or reveal annotations")
        result[key] = {
            "pixels": count,
            "wrong_side": sum(p["visibility_miss_pixels"] for p in panels),
            "mean_error": sum(p["pixels"] * p["visibility_mae"] for p in panels) / count,
        }
    return result


def score(paths, measured, source, samples, i, f):
    """Read saved effects and comparison directly, before any video encode."""
    original = source.astype("uint16") * 257
    replaced = weave.load(weave.tile(paths / "Live", f), plate.SHAPE[:2], 3)
    changed = np.any(original != replaced, axis=2)
    need(
        int(changed.sum()) == int(changed[attach.BOX].sum()),
        "unauthorized changes outside the bracket",
    )
    need(
        measured["input_rgb"] == hashlib.sha256(source).hexdigest()
        and measured["source"] == i
        and measured["frame"] == f,
        "source mapping",
    )
    need(int(changed.sum()) == measured["tracked"]["changed"], "change ledger")

    def layer(name):
        return weave.load(weave.tile(paths / name, f), (416, 640), 1).astype("f") / 65535

    protected = layer("Foreground")
    coverage = layer("Coverage")
    used = layer("Visible")
    dark = layer("Shadow")
    visibility = 1 - protected
    need(np.max(abs(coverage * visibility - used)) < 3 / 65535, "inconsistent layer coverage")
    need(not np.any(changed[attach.BOX] & (protected == 1)), "leak through stored foreground")
    # Coverage and shadow are stored to 16 bits. A sub-half-code weight
    # can change a few codes after display encoding, especially near black.
    unsupported = (coverage == 0) & (dark == 0) & changed[attach.BOX]
    if np.any(unsupported):
        delta = np.abs(
            replaced[attach.BOX][unsupported].astype(np.int32) - original[attach.BOX][unsupported]
        )
        need(np.max(delta) <= 20, "large change without saved support")
    baseline = original.copy()
    baseline[attach.BOX] = weave.load(weave.tile(paths / "Fixed", f), (416, 640), 3)
    need(
        int(np.any(original[attach.BOX] != baseline[attach.BOX], axis=2).sum())
        == measured["fixed"]["changed"],
        "fixed ledger",
    )
    if not samples:
        return None
    fixed = occlusion.audit_frame(i, original, baseline, samples)
    data = occlusion.audit_frame(
        i,
        original,
        replaced,
        samples,
        support=expanded(coverage),
        visibility=expanded(visibility),
        alpha=expanded(used),
        shadow=expanded(dark * visibility * (1 - coverage)),
    )
    return {"fixed": fixed, "tracked": data}


def run(source, root, seal, marks, key):
    cv2.setNumThreads(1)
    need(digest(marks) == key, "unexpected observations")
    witnesses = json.loads(marks.read_bytes())
    need(witnesses["rights"]["sha256"] == plate.SOURCE, "different footage")
    samples = witnesses["samples"]
    annotated = sorted({s["frame"] for s in samples})
    need(
        annotated and all(type(i) is int and 0 <= i < plate.COUNT for i in annotated),
        "unknown frame",
    )
    roll = weave.audit(root, seal)
    need(roll["source"] == plate.SOURCE, "original")
    table = plate.conform(plate.probe(source))
    shown = {r["source"]: r["frame"] for r in table}
    overlap = sorted(set(annotated) & set(shown))
    need(overlap, "no overlapping witnesses")
    measures = read(root / "measurements.json")["frames"]
    need(len(measures) == len(shown) == 142, "wrong duration")
    raw = []
    audits = {"fixed": [], "tracked": []}
    for i, rgb in plate.frames(source):
        subset = [s for s in samples if s["frame"] == i]
        if subset:
            raw.append(protection(i, rgb, subset))
        if i not in shown:
            continue
        f = shown[i]
        pair = score(root, measures[f - 1], rgb, subset, i, f)
        if pair:
            for name, item in pair.items():
                audits[name].append(item)
    need(weave.audit(root, seal) == roll and digest(marks) == key, "input changed")
    scores = {k: occlusion.summarize(v, expected_frames=overlap) for k, v in audits.items()}
    visible = scores["tracked"]
    need(
        visible["foreground_pixels"] > 0 and visible["exposed_pixels"] > 0,
        "missing hand or reveal in cut",
    )
    enough = (
        not visible["missing_frames"]
        and visible["foreground_overlap_pixels"] > 0
        and visible["exposed_overlap_pixels"] > 0
    )
    return {
        "observed_pairs": [{"source": i, "frame": shown[i]} for i in visible["frames"]],
        "witness_coverage": enough,
        "source": plate.SOURCE,
        "assembly": seal,
        "observations": key,
        "native_frames": annotated,
        "included": overlap,
        "not_displayed": sorted(set(annotated) - set(shown)),
        "native_visibility": summary_visibility(raw),
        "visibility": raw,
        "edits": scores,
        "evidence": audits,
    }


def save(source, root, seal, marks, pin, output):
    stock.target(output, root)
    report = run(source, root, seal, marks, pin)
    write(output, report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("seal")
    p.add_argument("marks", type=Path)
    p.add_argument("pin")
    p.add_argument("output", type=Path)
    a = p.parse_args()
    report = save(
        a.source.absolute(),
        a.root.absolute(),
        a.seal,
        a.marks.absolute(),
        a.pin,
        a.output.absolute(),
    )
    print("VISIBILITY", report["native_visibility"])
    print("MEASURED", report["edits"])
