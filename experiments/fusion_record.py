"""Compare in-worker OIDN and the original spatial reconstruction at fixed primary counts."""

import argparse
from hashlib import sha256
from pathlib import Path

from . import fusion_build, fusion_shader, quota_record, relay_run, signal_record
from .alloy_transfer import build
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require

BUDGETS = ("rapid", "middle", "fine")
PROFILES = ("relay", "color", "guided", "albedo", "grid", "grid-clean")


def verify_build(root, base, alloy, oidn):
    info = read(root / "fusion-build.json")
    library = oidn.resolve(strict=True)
    matches(info, {"profiles": list(fusion_build.PROFILES), "oidn": str(library)})
    shader = root / "kernels/fusion.metal"
    require(shader.read_bytes() == fusion_shader.source(build(alloy)), "Wrong shader")
    for name in ("design", "exportoriginal", "exportedit"):
        require((root / name).samefile(base / name), "Wrong input link")
    here = Path(__file__).resolve().parent
    native = fusion_build.worker(info["transfer"])
    expected = {
        "relay": digest(root / "relay"),
        "fusion.metal": digest(shader),
        "generated.mm": sha256(native).hexdigest(),
        "fusion_oidn.h": digest(here / "fusion_oidn.h"),
        "alloy_accel.h": digest(here / "alloy_accel.h"),
        **{
            p.name: digest(p)
            for p in (library, *library.parent.glob("libOpenImageDenoise_*.dylib"))
        },
    }
    require(expected == info["sha256"], "Changed Fusion build")
    return {"transfer": info["transfer"], "sha256": expected}


def settings(base, finish, dest, budget, name, profile):
    require(profile in PROFILES, "Invalid profile")
    args = quota_record.arguments(base, finish, dest, budget, name, profile)
    if profile == "relay":
        args.shader = base / "kernels" / (quota_record.BUDGETS[budget][-1] + ".metal")
    else:
        args.root = dest / "build"
        args.shader = args.root / "kernels/fusion.metal"
        args.iterations = fusion_build.PROFILES.index(profile)
    return args


def study(base, alloy, finish, oidn, dest, render, transfer):
    from .relay_shader import source

    if render:
        dest.mkdir()
        fusion_build.build(alloy, dest / "build", hero=base, oidn=oidn, transfer=transfer)
    table = build(alloy)
    for mode in ("joint", "tangent"):
        require(
            (base / f"kernels/{mode}.metal").read_bytes() == source(table, mode),
            "Bad control shader",
        )
    info = verify_build(dest / "build", base, alloy, oidn)
    require(transfer in ("auto", info["transfer"]), "Wrong transfer")
    cases = list(signal_record.schedules(BUDGETS, PROFILES))
    if render:
        for case in cases:
            relay_run.run(settings(base, finish, dest, *case))
    controls, hashes = quota_record.references(base)
    rows = []
    for case in cases:
        args = settings(base, finish, dest, *case)
        row = quota_record.score(args, controls, "identity")
        # The guide-only grid adds intersections without additional lighting paths.
        extra = 4 if case[-1] in ("grid", "grid-clean") else 0
        counts = row["counts_per_frame"]
        counts["additional_guide_rays"] = extra * 1920 * 1080
        for key in ("total_rays_min", "total_rays_max"):
            counts[key] += counts["additional_guide_rays"]
        row["profile_index"] = args.iterations
        print(
            row["name"],
            row["recurrent"],
            round(row["signed_mse"] * 1e6, 2),
            round(row["gpu_s"], 4),
            flush=True,
        )
        rows.append(row)
    require(len({r["device"] for r in rows}) == 1, "Mixed devices")
    require(info == verify_build(dest / "build", base, alloy, oidn), "Changed build")
    return {
        "build": info,
        "settings": {b: quota_record.BUDGETS[b] for b in BUDGETS},
        "reference_sha256": hashes,
        "results": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "alloy", "finish", "oidn", "dest", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--render", action="store_true")
    p.add_argument("--transfer", choices=("shared", "copy", "auto"), default="auto")
    options = vars(p.parse_args())
    output = options.pop("output")
    write(output, study(**options))
