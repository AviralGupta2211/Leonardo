"""Matched Fusion probes on the two development layouts. Only --capture runs Metal.

Supply the archived output root and a new run directory. Use --check before
capture. Use --score NEW.json with the same arguments for offline verification.
"""

import argparse
from hashlib import sha256
from pathlib import Path
from statistics import fmean

from . import (
    fusion_build,
    fusion_record,
    kernel3_record,
    lumen4_shader,
    quota_record,
    relay_run,
    signal_record,
    take_metrics,
    witness_math,
    witness_runs,
)
from .alloy_transfer import build
from .halo_run import write
from .lathe_record import read
from .lathe_schema import require

BUDGETS = ("rapid", "fine")
PASSES = ("beauty", "counts")


def programs(alloy, frozen):
    table = build(alloy)
    beauty = {v: lumen4_shader.source(table, v) for v in lumen4_shader.VARIANTS}
    require(beauty["identity"] == (frozen / "kernels/fusion.metal").read_bytes(), "Bad identity")
    return {
        "beauty": beauty,
        "counts": {v: lumen4_shader.instrument(data) for v, data in beauty.items()},
    }


def _image(args, write_row):
    filename = f"frame_{write_row['frame']:04d}.png"
    return quota_record.pinned(args.dest / filename, write_row["sha256"])


def _verify(args, build_info, program):
    receipt = quota_record.verify(args)
    require(receipt["code"]["relay"] == build_info["sha256"]["relay"], "Changed worker")
    require(receipt["code"][args.shader.name] == sha256(program).hexdigest(), "Changed shader")
    return receipt


def _spatial_failures(metrics):
    """Only the existing spatial checks apply to nonconsecutive frames."""
    limits = take_metrics._LIMITS
    failures = [
        name
        for name in ("luma_mae", "rgb_mae", "max_tile_mae")
        if metrics[name] > limits[name if name.startswith("max_") else "max_" + name]
    ]
    return failures + [
        name for name in ("ssim", "min_block_ssim") if metrics[name] < limits["min_ssim"]
    ]


def _score(args, counter, variant, info, shaders, controls, baseline):
    beauty = _verify(args, info, shaders["beauty"][variant])
    work = _verify(counter, info, shaders["counts"][variant])
    for field in ("device", "project", "triangles"):
        require(beauty[field] == work[field], "Mismatched diagnostic")
    code = dict(beauty["code"])
    code[args.shader.name] = work["code"][args.shader.name]
    require(code == work["code"], "Different inputs in counter pass")

    probes = []
    for i, (exposure, counted) in enumerate(zip(beauty["writes"], work["writes"], strict=True)):
        frame = exposure["frame"]
        require(counted["frame"] == frame, "Mismatched pose")
        rays = lumen4_shader.totals(
            _image(counter, counted).tobytes(), args.samples, args.mode, variant
        )
        image = _image(args, exposure)
        a, b = controls[args.name, frame]
        probe = {
            "frame": frame,
            "sha256": exposure["sha256"],
            "counts_sha256": counted["sha256"],
            "gpu_s": exposure["worker"]["gpu_s"],
            "rays": rays,
            **witness_math.measure(image, a, b),
        }
        for label, ref in (("a", a), ("b", b)):
            metrics, _ = take_metrics._measure(frame, ref, image, None)
            probe[label] = {**metrics, "spatial_failures": _spatial_failures(metrics)}
        if baseline is not None:
            identity_args, row = baseline
            ref = row["probes"][i]
            require(row["project"] == beauty["project"] and frame == ref["frame"], "Misaligned")
            for key in ("closest", "primary_hits"):
                require(ref["rays"][key] == rays[key], "Changed camera or continuation paths")
            probe["vs_identity"] = kernel3_record.paired(
                image, _image(identity_args, ref), a, b, probe["signed_mse"], ref["signed_mse"]
            )
        probes.append(probe)
    result = {
        "name": args.dest.name,
        "profile_index": args.iterations,
        "code": beauty["code"],
        "counter_shader": work["code"][args.shader.name],
        "device": beauty["device"],
        "project": beauty["project"],
        "triangles": beauty["triangles"],
        "worker_s": beauty["worker"]["wall_s"],
        "wall_s": beauty["wall_s"],
        "gpu_s": sum(p["gpu_s"] for p in probes),
        "rays": {key: sum(p["rays"][key] for p in probes) for key in probes[0]["rays"]},
        "recurrent": sum(p["failures_both_with_agreement"] for p in probes),
        "signed_mse": fmean(p["signed_mse"] for p in probes),
        "probes": probes,
    }
    print(
        result["name"],
        "shadows",
        result["rays"]["shadow"],
        "extra",
        result["rays"]["refinement_shadow"],
        "total",
        result["rays"]["total"],
        "gpu_s",
        round(result["gpu_s"], 5),
        "recurrent",
        result["recurrent"],
        "signed_mse",
        f"{result['signed_mse']:.7g}",
        flush=True,
    )
    return result


def _summary(rows):
    summary = {}
    for variant, pair in rows.items():
        item = {
            key: sum(r[key] for r in pair) for key in ("gpu_s", "worker_s", "wall_s", "recurrent")
        }
        item["signed_mse"] = fmean(r["signed_mse"] for r in pair)
        item["rays"] = {key: sum(r["rays"][key] for r in pair) for key in pair[0]["rays"]}
        probes = [p for r in pair for p in r["probes"]]
        item["spatial_failed_frames"] = {
            k: sum(bool(p[k]["spatial_failures"]) for p in probes) for k in ("a", "b")
        }
        item["worst_block_ssim"] = min(p[k]["min_block_ssim"] for p in probes for k in ("a", "b"))
        if variant != "identity":
            base = summary["identity"]
            item["delta_vs_identity"] = {
                key: item[key] - base[key] for key in ("gpu_s", "wall_s", "recurrent", "signed_mse")
            }
            changes = item["delta_vs_identity"]
            changes["rays"] = item["rays"]["total"] - base["rays"]["total"]
            item["increases_vs_identity"] = [k for k, delta in changes.items() if delta > 0]
        summary[variant] = item
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="archived output root")
    parser.add_argument("dest", type=Path, help="new run directory for capture")
    parser.add_argument("--budget", choices=(*BUDGETS, "both"), default="both")
    parser.add_argument("--oidn", type=Path, default=fusion_build.OIDN)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--capture", action="store_true")
    action.add_argument("--score", type=Path, metavar="NEW.json")
    opt = parser.parse_args(argv)
    root, dest = opt.root, opt.dest
    base, alloy, finish = root / "forge/hero", root / "alloy", root / "finish"
    frozen = root / "delivery/fusion1/build"
    budgets = BUDGETS if opt.budget == "both" else (opt.budget,)
    variants = lumen4_shader.VARIANTS
    for path in (dest, opt.score):
        if path is not None:
            for src in (base, alloy, finish, root / "delivery"):
                require(not path.resolve().is_relative_to(src.resolve()), "Inside input archive")
    if opt.score:
        require(not opt.score.resolve().is_relative_to(dest.resolve()), "Output inside capture")
        require(not opt.score.exists() and not opt.score.is_symlink(), "Expected fresh output")
    else:
        require(not dest.exists() and not dest.is_symlink(), "Expected fresh destination")
    require(kernel3_record.GUIDED == 2, "Unexpected Fusion profile")
    info = fusion_record.verify_build(frozen, base, alloy, opt.oidn)
    shaders = programs(alloy, frozen)
    schedule = list(signal_record.schedules(budgets, variants))
    plan = {}
    for stage in PASSES:
        for case in schedule:
            args = kernel3_record.settings(base, finish, frozen, dest / stage, *case)
            if stage == "counts":
                args.iterations = 0
            plan[stage, *case] = args
    for shot in witness_runs.SHOTS:
        scene, code = relay_run.inputs(frozen, shot, finish, frozen / "kernels/fusion.metal")
        quota_record.aligned(plan["beauty", budgets[0], shot, "identity"], scene, code)
    manifest = {
        "build": info,
        "settings": {b: list(quota_record.BUDGETS[b][:2]) for b in budgets},
        "seed": 37,
        "frames": quota_record.FRAMES,
        "size": list(quota_record.SIZE),
        "order_each_pass": [list(case) for case in schedule],
    }
    if opt.check:
        witness_runs.verify(base)
        print(f"CPU preflight OK. {len(schedule)} beauty runs and {len(schedule)} counter runs.")
        return
    receipt = dest / "lumen4.json"
    if opt.capture:
        dest.mkdir(parents=True)
        write(receipt, manifest)
        for stage in PASSES:
            (dest / stage).mkdir()
            for variant, program in shaders[stage].items():
                with (dest / stage / f"fusion-{variant}.metal").open("xb") as stream:
                    stream.write(program)
            print(stage, "case wall_s gpu_s", flush=True)
            for case in schedule:
                try:
                    relay_run.run(plan[stage, *case])
                except Exception:
                    print("Failed", stage, *case, flush=True)
                    raise
        print("Capture complete. Use --score for control comparisons.", flush=True)
        return
    require(read(receipt) == manifest, "Changed build or schedule")
    controls, hashes = quota_record.references(base)
    results, summary = [], {}
    for budget in budgets:
        rows = {v: [] for v in variants}
        for shot in witness_runs.SHOTS:
            baseline = None
            for variant in variants:
                args = plan["beauty", budget, shot, variant]
                counter = plan["counts", budget, shot, variant]
                row = _score(args, counter, variant, info, shaders, controls, baseline)
                if variant == "identity":
                    baseline = args, row
                rows[variant].append(row)
                results.append(row)
        summary[budget] = _summary(rows)
        for variant, item in summary[budget].items():
            print(
                budget,
                variant,
                "spatial failures",
                item["spatial_failed_frames"],
                "increases vs identity",
                item.get("increases_vs_identity", []),
                flush=True,
            )
    require(len({r["device"] for r in results}) == 1, "Mixed devices")
    require(fusion_record.verify_build(frozen, base, alloy, opt.oidn) == info, "Changed build")
    write(
        opt.score,
        {
            **manifest,
            "reference_sha256": hashes,
            "summary": summary,
            "results": results,
            "reference_seeds": [101, 211],
            "thresholds": dict(take_metrics._LIMITS),
            "scope": "Development probes only. No temporal or delivery qualification.",
        },
    )


if __name__ == "__main__":
    main()
