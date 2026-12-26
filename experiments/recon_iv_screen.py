"""Measure a native screen. Temporal deltas against default are proxy diagnostics only."""

import argparse
import json
from itertools import product
from pathlib import Path
from statistics import fmean

from PIL import ImageFile

from . import continuation_quality as quality
from . import continuation_score as score
from . import take_metrics
from .halo_run import digest
from .lathe_schema import require
from .recon_iv_plan import ARMS, FRAMES, PAIRS, SEEDS, SOURCES, panel

STAGES = (
    "pose_s",
    "trace_s",
    "reduce_s",
    "resolve_s",
    "reconstruction_span_s",
    "display_s",
    "gpu_s",
    "wall_s",
    "setup_s",
)
PUBLIC = (
    "build",
    "scene",
    "name",
    "code",
    "project",
    "triangles",
    "seed",
    "samples",
    "frames",
    "size",
    "mode",
    "profile",
    "quality",
    "variant",
    "setup_s",
    "wall_s",
    "tag",
)


def public(r):
    """Keep only the measured fields. The full receipt and all files stay in the run folder."""
    result = {k: r[k] for k in PUBLIC}
    result["worker"] = {k: r["worker"][k] for k in ("wall_s", "cpu_s", "peak_rss_bytes")}
    result["writes"] = []
    for w in r["writes"]:
        record = {k: w[k] for k in ("frame", "sha256", "filter_s", "display_png_s")}
        record["worker"] = {
            k: w["worker"][k] for k in (*STAGES, "index", "quality", "variant", "device")
        }
        result["writes"].append(record)
    return result


def collect(parent, finish):
    runs = []
    cells = {}
    workers = set()
    for arm, trial in panel():
        path = parent / trial.tag / "result.json"
        pin = digest(path)
        r = trial.receipt(parent, finish)
        require(digest(path) == pin, "Changed receipt")
        item = public(r)
        runs.append({"arm": arm, "sha256": pin, "receipt": item})
        for w in item["writes"]:
            key = arm, r["scene"], r["name"], r["seed"], w["frame"]
            require(key not in cells, "Repeated frame")
            cells[key] = r["tag"], w["sha256"]
            workers.add((r["build"], r["code"]["agx.png"], w["worker"]["device"]))
    require(
        len(workers) == 1
        and set(cells)
        == {(a, s, n, i, f) for a, (s, n), i, f in product(ARMS, SOURCES, SEEDS, FRAMES)},
        "Missing or mismatched trial",
    )
    return runs, cells


def costs(runs):
    expected = [(arm, t.tag, t.scene, t.name, t.seed, t.quality, t.variant) for arm, t in panel()]
    observed = [
        (
            run["arm"],
            *(
                run["receipt"][field]
                for field in ("tag", "scene", "name", "seed", "quality", "variant")
            ),
        )
        for run in runs
    ]
    require(
        observed == expected
        and all([w["frame"] for w in run["receipt"]["writes"]] == list(FRAMES) for run in runs),
        "Incomplete timing arm or wrong run order",
    )
    out = {}
    for arm in ARMS:
        group = [i["receipt"] for i in runs if i["arm"] == arm]
        require(len(group) == len(SOURCES) * len(SEEDS), "Incomplete timing arm")
        all_rows = [w["worker"] for r in group for w in r["writes"]]
        warm = [w["worker"] for r in group for w in r["writes"][1:]]
        out[arm] = {
            "batches": len(group),
            "frames": len(all_rows),
            "post_first": len(warm),
            "batch_wall_per_frame_s": sum(r["wall_s"] for r in group) / len(all_rows),
            "all_mean_s": {k: fmean(w[k] for w in all_rows) for k in STAGES},
            "post_first_mean_s": {k: fmean(w[k] for w in warm) for k in STAGES},
            "peak_worker_bytes": max(r["worker"]["peak_rss_bytes"] for r in group),
        }
    return out


def stills(parent, output, cells):
    results = {a: [] for a in ARMS}
    controls = []
    for name, f in product(score.SHOTS, score.PROBES):
        paths = quality.references(output, name, f)
        hashes = [digest(p) for p in paths]
        prior = None
        cache = {}
        for arm in ARMS:
            probes = []
            for seed in SEEDS:
                tag, pin = cells[arm, "hero", name, seed, f]
                path = parent / tag / f"frame_{f:04d}.png"
                if pin not in cache:
                    cache[pin] = quality.compare(path, *paths)
                record, failed, disputed, control = score._probe(f, seed, pin, cache[pin])
                require(digest(path) == pin, "Changed candidate")
                record["run_id"] = tag
                probes.append((record, failed, disputed, control))
            rows, grids, masks, refs = zip(*probes, strict=True)
            if prior is None:
                prior = rows, grids, masks[0], refs[0]
                controls.append(
                    {
                        "shot": name,
                        "frame": f,
                        "sha256": hashes,
                        "disagreement": len(prior[2]),
                        **prior[3],
                    }
                )
            require(
                all(m == prior[2] for m in masks) and all(r == prior[3] for r in refs),
                "Different controls",
            )
            results[arm].append(score._pose(name, f, list(rows), grids, masks, prior[0], prior[1]))
        require(hashes == [digest(p) for p in paths], "Changed reference")
        print(name, f, "spatial", flush=True)
    summary = {}
    for arm, poses in results.items():
        summary[arm] = score._pool(poses, summary.get("default"))
    return {"controls": controls, "results": results, "summary": summary}


def _image(parent, cell, f):
    tag, pin = cell
    path = parent / tag / f"frame_{f:04d}.png"
    image = take_metrics._read(path, score.SIZE)
    require(digest(path) == pin, "Image changed during comparison")
    return image


def compare_batch(parent, cells, scene, name, seed):
    previous = {}
    out = {a: [] for a in ARMS}
    last = None
    for f in FRAMES:
        refcell = cells["default", scene, name, seed, f]
        ref = _image(parent, refcell, f)
        for arm in ARMS:
            cell = cells[arm, scene, name, seed, f]
            img = ref if refcell[1] == cell[1] else _image(parent, cell, f)
            prior = previous.get(arm) if (last, f) in PAIRS else None
            row, residual = take_metrics._measure(f, ref, img, prior)
            previous[arm] = residual
            out[arm].append({"run_id": cell[0], "same_png": cell[1] == refcell[1], **row})
        last = f
    return out


def motion_summary(rows):
    pairs = {b for _, b in PAIRS}
    seen = {(row["run_id"], row["frame"]) for row in rows}
    require(
        any(seen == {(t.tag, f) for a, t in panel() if a == arm for f in FRAMES} for arm in ARMS)
        and all(
            type(row["frame"]) is int
            and type(row["same_png"]) is bool
            and (row["temporal_mae"] is not None) == (row["frame"] in pairs)
            for row in rows
        ),
        "Incomplete comparisons or transition across gap",
    )
    result = {
        "frames": len(rows),
        "same_png": sum(r["same_png"] for r in rows),
        "transitions": sum(r["temporal_mae"] is not None for r in rows),
    }
    require(
        result["frames"] == len(FRAMES) * len(SEEDS) * len(SOURCES)
        and result["transitions"] == len(PAIRS) * len(SEEDS) * len(SOURCES),
        "Incomplete comparisons",
    )
    worst = {}
    for key, field in score.FIELDS.items():
        pool = [r for r in rows if r[field] is not None]
        low = key.startswith("min_")
        w = (min if low else max)(pool, key=lambda r: r[field])
        tests = [
            r[field] >= score.LIMITS[key] if low else r[field] <= score.LIMITS[key] for r in pool
        ]
        worst[key] = {
            "value": w[field],
            "failures": tests.count(False),
            "count": len(pool),
            "run_id": w["run_id"],
            "frame": w["frame"],
            "mean": fmean(r[field] for r in pool),
        }
    return {**result, "worst": worst}


def motion(parent, cells):
    rows = {a: [] for a in ARMS}
    for (scene, name), seed in product(SOURCES, SEEDS):
        batch = compare_batch(parent, cells, scene, name, seed)
        for a, v in batch.items():
            rows[a].extend(v)
        print(scene, name, seed, "proxy", flush=True)
    return {"results": rows, "summary": {k: motion_summary(v) for k, v in rows.items()}}


def evaluate(parent, output):
    require(not ImageFile.LOAD_TRUNCATED_IMAGES, "Require complete PNGs")
    runs, cells = collect(parent, output / "finish")
    spatial = stills(parent, output, cells)
    relative = motion(parent, cells)
    require(collect(parent, output / "finish") == (runs, cells), "Changed screen")
    return {
        "schema": "reconstruction-screen/1",
        "speed_credit": False,
        "protocol_passed": None,
        "temporal_qualified": False,
        "thresholds": score.LIMITS,
        "scope": "Hero versus paired Cycles stills. Hero and Fill versus noisy default on adjacent frames only. No delivery.",
        "transitions": PAIRS,
        "arms": ARMS,
        "runs": runs,
        "costs": costs(runs),
        "spatial": spatial,
        "relative_to_default": relative,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "output", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    require(not args.report.exists() and not args.report.is_symlink(), "Choose a new report")
    doc = evaluate(args.parent, args.output)
    with args.report.open("x") as f:
        json.dump(doc, f, sort_keys=True, separators=(",", ":"), allow_nan=False)
        f.write("\n")
