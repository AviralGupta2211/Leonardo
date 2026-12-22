"""Offline validation, paired local errors and separate charge ledgers."""

from statistics import fmean

from PIL import ImageChops

from . import priority_shader as shader
from . import quota_record, rescue_metric, take_metrics, witness_math
from .lathe_record import matches, read
from .lathe_schema import require
from .priority import ORDER, PREVIOUS, STAGES, settings
from .quota_record import FRAMES
from .witness_runs import SHOTS


def measure(frame, image, a, b):
    report = witness_math.measure(image, a, b)
    floor = take_metrics._LIMITS["min_ssim"]
    scores = zip(
        rescue_metric.scores(image, a),
        rescue_metric.scores(image, b),
        rescue_metric.scores(a, b),
        strict=True,
    )
    failed = {i: max(x, y) for i, (x, y, ab) in enumerate(scores) if max(x, y) < floor <= ab}
    require(len(failed) == report["failures_both_with_agreement"], "Recurrent grid mismatch")
    worst = min(failed, key=failed.get, default=None)
    report.update(
        recurrent=len(failed),
        worst_recurrent_ssim=failed.get(worst),
        worst_recurrent_xyxy=None if worst is None else take_metrics._box(worst, image.size),
    )
    for name, ref in (("a", a), ("b", b)):
        metrics, _ = take_metrics._measure(frame, ref, image, None)
        metrics["peak_rgb8"] = max(hi for _, hi in ImageChops.difference(image, ref).getextrema())
        report[name] = metrics
    for metric, reduction in (("min_block_ssim", min), ("max_tile_mae", max), ("peak_rgb8", max)):
        report[metric] = reduction(report["a"][metric], report["b"][metric])
    return report, set(failed)


def verify(root, dest, manifest):
    cases = {}
    devices = set()
    for stage in STAGES:
        for shot, arm in ORDER:
            args = settings(root, dest, stage, shot, arm)
            receipt = quota_record.verify(args)
            matches(
                receipt["code"],
                {
                    "relay": manifest["build"]["sha256"]["relay"],
                    args.shader.name: manifest["shaders"][f"{stage}-{arm}"],
                },
            )
            devices.add(receipt["device"])
            cases[stage, shot, arm] = args, receipt
    require(len(devices) == 1, "Mixed devices")
    return cases


def costs(receipt):
    return {
        "wall_s": receipt["wall_s"],
        "driver_setup_s": receipt["setup_s"],
        "worker_s": receipt["worker"]["wall_s"],
        "worker_setup_s": receipt["writes"][0]["worker"]["setup_s"],
        "gpu_s": sum(w["worker"]["gpu_s"] for w in receipt["writes"]),
    }


def summarize(rows):
    probes = [p for r in rows for p in r["probes"]]
    result = {
        "signed_mse": fmean(p["signed_mse"] for p in probes),
        "min_block_ssim": min(p["min_block_ssim"] for p in probes),
        "max_tile_mae": max(p["max_tile_mae"] for p in probes),
        "peak_rgb8": max(p["peak_rgb8"] for p in probes),
        "worst_recurrent_ssim": min(
            (p["worst_recurrent_ssim"] for p in probes if p["recurrent"]), default=None
        ),
    }
    for k in ("recurrent", "resolved", "introduced", "retained"):
        result[k] = sum(p[k] for p in probes)
    for stage in STAGES:
        result[stage] = {k: sum(r[stage][k] for r in rows) for k in rows[0][stage]}
    result["rays"] = {k: sum(p["rays"][k] for p in probes) for k in probes[0]["rays"]}
    return result


def change(row, base):
    delta = {
        k: row[k] - base[k]
        for k in ("recurrent", "signed_mse", "min_block_ssim", "max_tile_mae", "peak_rgb8")
    }
    delta["rays"] = {k: v - base["rays"][k] for k, v in row["rays"].items()}
    return delta


def score(root, dest, manifest, planning, masks):
    cases = verify(root, dest, manifest)
    controls, hashes = quota_record.references(root / "forge/hero")
    require(hashes == read(PREVIOUS)["reference_sha256"], "Changed controls")
    rows, summary = {}, {}
    baseline = {}
    for arm in shader.ARMS:
        rows[arm] = []
        for shot in SHOTS:
            beauty, beauty_receipt = cases["beauty", shot, arm]
            counter, counter_receipt = cases["counts", shot, arm]
            probes = []
            for i, frame in enumerate(FRAMES):
                key = f"{shot}-{frame}"
                path = f"frame_{frame:04d}.png"
                bw, cw = beauty_receipt["writes"][i], counter_receipt["writes"][i]
                counters = quota_record.pinned(counter.dest / path, cw["sha256"])
                rays = shader.totals(counters, masks[key][arm])
                image = quota_record.pinned(beauty.dest / path, bw["sha256"])
                probe, failed = measure(frame, image, *controls[shot, frame])
                probe.update(
                    frame=frame,
                    sha256=bw["sha256"],
                    counts_sha256=cw["sha256"],
                    rays=rays,
                    gpu_s=bw["worker"]["gpu_s"],
                )
                if arm == "uniform":
                    baseline[key] = probe, failed
                base, prior = baseline[key]
                probe.update(
                    resolved=len(prior - failed),
                    introduced=len(failed - prior),
                    retained=len(failed & prior),
                    delta_vs_uniform=change(probe, base),
                )
                probes.append(probe)
            rows[arm].append(
                {
                    "shot": shot,
                    "device": beauty_receipt["device"],
                    "project": beauty_receipt["project"],
                    "triangles": beauty_receipt["triangles"],
                    "code": beauty_receipt["code"],
                    "beauty": costs(beauty_receipt),
                    "counts": costs(counter_receipt),
                    "probes": probes,
                }
            )
        item = summary[arm] = summarize(rows[arm])
        item["delta_vs_uniform"] = change(item, summary["uniform"])
        print(
            arm,
            "rays",
            item["rays"]["total"],
            "recurrent",
            item["recurrent"],
            "min SSIM",
            item["min_block_ssim"],
            flush=True,
        )
    summary["priority"]["delta_vs_inverted"] = change(summary["priority"], summary["inverted"])
    return {
        "scope": "Six development probes only. No delivery, temporal or speed conclusion.",
        "inputs": manifest,
        "planning": planning,
        "settings": {
            "size": list(quota_record.SIZE),
            "frames": FRAMES,
            "seed": 37,
            "mode": 1,
            "guided_profile": 2,
            "mean_spp": 4,
            "weighted_spp": list(shader.SPLITS[manifest.get("split", "10/2")]),
            "reference_seeds": [101, 211],
            "cycles_sample_cap": 64,
            "cycles_adaptive": 0.02,
            "ssim_floor": take_metrics._LIMITS["min_ssim"],
        },
        "reference_sha256": hashes,
        "summary": summary,
        "results": rows,
    }
