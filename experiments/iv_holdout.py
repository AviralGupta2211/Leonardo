"""Opt-in strike study. Run python -m experiments.iv_holdout SOURCE REPORT_DIR.

Jeffrey Beach, Vertical Match Strike in Super Slow Motion, CC BY 3.0.
https://commons.wikimedia.org/wiki/Special:Redirect/page/71095357
240 fps capture conformed to 24000/1001. Indices refer to decoded frames.
Only the virtual camera's samples enter prediction or the uncertainty rule.
"""

import argparse
import hashlib
import json
from pathlib import Path

try:
    import cv2 as cv
    import numpy as np
except ImportError:
    cv = np = None

SOURCE = "812a075a3d6d34aa4e9190725e9fef26b17644c581c0a4705ee2beeae728b230"
KEYS = tuple(range(0, 241, 8))
TARGETS = tuple(i for i in range(0, 241, 2) if i % 8)
# Fixed from retained frames 0,16,...,240. Half-open xyxy, not segmentation.
BOXES = {
    "full": (0, 0, 1280, 720),
    "hand": (0, 0, 416, 512),
    "contact": (416, 352, 800, 608),
    "ignition": (416, 0, 800, 352),
}
RULE = {"roundtrip_px": 2, "residual_codes": 12, "motion_px": 32}
FAIL = 32  # Exploratory local MAE threshold, not a perceptual certification.


def decode(path, indices):
    cap = cv.VideoCapture(str(path), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 1])
    try:
        if not cap.isOpened() or abs(cap.get(cv.CAP_PROP_FPS) - 24000 / 1001) > 0.001:
            raise ValueError("Unexpected stream or playback cadence")
        for i in range(indices[-1] + 1):
            if not cap.grab():
                raise ValueError(f"Missing frame {i}")
            if i in indices:
                ok, frame = cap.retrieve()
                if not ok or frame.shape != (720, 1280, 3) or frame.dtype != np.uint8:
                    raise ValueError(f"Bad frame {i}")
                yield i, frame
    finally:
        cap.release()


def grid(h, w):
    return np.indices((h, w), dtype=np.float32)[::-1].transpose(1, 2, 0).copy()


def warp(image, coords):
    return cv.remap(image, coords, None, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)


def tile_peak(data, side):
    h, w = data.shape
    return float(data.reshape(h // side, side, w // side, side).mean(axis=(1, 3)).max())


def prepare(a, b):
    """Quarter-scale bidirectional Farneback. Risk uses endpoint evidence only."""
    h, w = a.shape[:2]
    small = (w // 4, h // 4)
    x, y = (
        cv.cvtColor(cv.resize(f, small, interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
        for f in (a, b)
    )

    def flow(u, v):
        return cv.calcOpticalFlowFarneback(u, v, None, 0.5, 4, 21, 3, 5, 1.2, 0)

    f, g = flow(x, y), flow(y, x)
    base = grid(*x.shape)
    risk = dict.fromkeys(RULE, 0.0)
    for u, v, forward, back in ((x, y, f, g), (y, x, g, f)):
        mapped = base + forward
        cycle = forward + warp(back, mapped)
        fields = {
            "roundtrip_px": 4 * cv.magnitude(*cv.split(cycle)),
            "residual_codes": cv.absdiff(u, warp(v, mapped)),
            "motion_px": 4 * cv.magnitude(*cv.split(forward)),
        }
        for name, field in fields.items():
            for roi, (left, top, right, bottom) in BOXES.items():
                if roi != "full":
                    peak = tile_peak(field[top // 4 : bottom // 4, left // 4 : right // 4], 8)
                    risk[name] = max(risk[name], peak)
    return risk, cv.resize(f, (w, h)) * 4, cv.resize(g, (w, h)) * 4


def predict(a, b, f, g, xy, t):
    # First-order inverse warps evaluated on the target grid. No inpainting.
    left, right = warp(a, xy - t * f), warp(b, xy - (1 - t) * g)
    return {
        "hold": a,
        "linear": cv.addWeighted(a, 1 - t, b, t, 0),
        "flow": cv.addWeighted(left, 1 - t, right, t, 0),
    }


def score(pred, truth):
    error = cv.absdiff(pred, truth)
    out = {}
    for name, (left, top, right, bottom) in BOXES.items():
        patch = error[top:bottom, left:right]
        out[name] = {"mae": sum(cv.mean(patch)[:3]) / 3}
        if name != "full":
            out[name]["peak"] = tile_peak(patch.mean(axis=2, dtype=np.float32), 32)
    return out


def summarize(rows):
    if tuple(row["index"] for row in rows) != TARGETS:
        raise ValueError("Incomplete or unordered holdout")
    summary = {}
    for method in ("hold", "linear", "flow"):
        summary[method] = {}
        for region in BOXES:
            series = [row[method][region] for row in rows]
            worst = max(range(len(rows)), key=lambda i: series[i]["mae"])
            stats = {
                "mean": sum(s["mae"] for s in series) / len(rows),
                "worst": series[worst]["mae"],
                "index": TARGETS[worst],
            }
            if region != "full":
                stats["peak_tile"] = max(s["peak"] for s in series)
                stats["failures"] = sum(s["peak"] > FAIL for s in series)
            summary[method][region] = stats
    for row in rows:
        row["flow_failure"] = any(s.get("peak", 0) > FAIL for s in row["flow"].values())
    return summary, {
        "flagged": sum(r["preserve"] for r in rows),
        "flow_failures": sum(r["flow_failure"] for r in rows),
        "missed": sum(r["flow_failure"] and not r["preserve"] for r in rows),
        "flow_worse_than_linear_hand": sum(
            r["flow"]["hand"]["mae"] > r["linear"]["hand"]["mae"] for r in rows
        ),
    }


def run(source, dest):
    if cv is None:
        raise RuntimeError("Install optional OpenCV and NumPy to run the study")
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE:
        raise ValueError("Unexpected source SHA-256")
    dest.mkdir(parents=True, exist_ok=True)
    report = dest / "study.json"
    if report.exists():
        raise FileExistsError(report)
    cv.setNumThreads(1)
    cv.ocl.setUseOpenCL(False)
    anchors = dict(decode(source, KEYS))
    withheld = decode(source, TARGETS)
    xy = grid(720, 1280)
    rows, intervals = [], []
    for start in KEYS[:-1]:
        a, b = anchors[start], anchors[start + 8]
        risk, f, g = prepare(a, b)
        preserve = any(risk[k] > limit for k, limit in RULE.items())
        intervals.append(dict(start=start, preserve=preserve, **risk))
        for offset in (2, 4, 6):
            guesses = predict(a, b, f, g, xy, offset / 8)
            index, truth = next(withheld)
            if index != start + offset:
                raise ValueError("Frame mismatch")
            row = {"index": index, "preserve": preserve}
            row.update({k: score(v, truth) for k, v in guesses.items()})
            rows.append(row)
    withheld.close()
    summary, guard = summarize(rows)
    data = {
        "source_sha256": SOURCE,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "cv": cv.__version__,
        "numpy": np.__version__,
        "credit": __doc__,
        "anchors": KEYS,
        "boxes": BOXES,
        "rule": RULE,
        "tile_mae_limit": FAIL,
        "summary": summary,
        "guard": guard,
        "intervals": intervals,
        "rows": rows,
    }
    with report.open("x") as out:
        json.dump(data, out, indent=2, allow_nan=False)
    print("source", SOURCE, "anchors", len(KEYS), "withheld", len(rows))
    print("RGB MAE (0-255): method region mean worst@index peak32 failures")
    for method, regions in summary.items():
        for name, s in regions.items():
            tail = f"{s['peak_tile']:.2f} {s['failures']}" if name != "full" else "-"
            print(method, name, f"{s['mean']:.3f} {s['worst']:.3f}@{s['index']}", tail)
    print(guard)
    print(
        "Preserve native timing in intervals starting at",
        [r["start"] for r in intervals if r["preserve"]],
    )
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    run(args.source, args.dest)
