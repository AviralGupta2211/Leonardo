"""Compare Veto shadow policies with fixed guided HDR Fusion on both Forge layouts.

Use --check for a read-only CPU preflight. Use --render once in a fresh directory,
or omit both flags to verify and rescore a completed run into a new JSON file.
The private Fusion build is always an input. No worker rebuild or counter passes.

The three probes cannot establish temporal quality or full delivery speed.
Visibility correction in linear light does not guarantee unbiased OIDN or AgX.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from PIL import ImageChops

from . import (
    fusion_build,
    fusion_record,
    kernel3_shader,
    quota_record,
    relay_run,
    signal_record,
)
from .alloy_transfer import build
from .halo_run import write
from .lathe_record import read
from .lathe_schema import require

BUDGETS = ("rapid", "fine")
VARIANTS = kernel3_shader.VARIANTS
GUIDED = fusion_build.PROFILES.index("guided")


def settings(base, finish, frozen, dest, budget, shot, variant):
    args = quota_record.arguments(base, finish, dest, budget, shot, variant)
    args.root = frozen
    args.shader = dest / f"fusion-{variant}.metal"
    args.iterations = GUIDED
    return args


def _energy(image):
    return sum((i % 256) ** 2 * count for i, count in enumerate(image.histogram()))


def paired(x, identity, a, b, signed_mse, identity_mse):
    """Tight displayed MSE change interval for targets between a and b per channel.

    For target t, the difference (x-t)^2 - (identity-t)^2 is affine in t.
    At (a+b)/2 its average equals the difference of Witness signed MSEs
    because their reference noise term cancels. The radius is the mean of
    |x-identity|*|a-b|. Compute this dot product with RGB8 histograms without
    overflowing byte multiplication. Recover integer sums before subtraction.

    This is a sensitivity check. Two draws need not bracket the true mean.
    """
    require(
        all(im.mode == "RGB" and im.size == x.size for im in (x, identity, a, b))
        and min(x.size) > 0,
        "Expected aligned RGB images",
    )
    delta = ImageChops.difference(x, identity)
    spread = ImageChops.difference(a, b)
    energy = _energy(delta)
    twice_radius = energy + _energy(spread) - _energy(ImageChops.difference(delta, spread))
    scale = x.width * x.height * 3 * 255**2
    center = round(signed_mse * (2 * scale)) - round(identity_mse * (2 * scale))
    return {
        "mse_to_identity": energy / scale,
        "peak_abs_rgb8": max(high for _, high in delta.getextrema()),
        "signed_mse_delta": center / (2 * scale),
        "reference_box_delta_min": (center - twice_radius) / (2 * scale),
        "reference_box_delta_max": (center + twice_radius) / (2 * scale),
    }


def _frame(dest, row, index, frame):
    path = dest / row["name"] / f"frame_{frame:04d}.png"
    return quota_record.pinned(path, row["sha256"][index])


def _compare(dest, rows, controls):
    # In half the groups identity renders last. Pair only after all receipts pass.
    for (budget, shot, variant), baseline in rows.items():
        if variant != "identity":
            continue
        for i, control in enumerate(baseline["probes"]):
            frame = control["frame"]
            identity = _frame(dest, baseline, i, frame)
            for treatment in VARIANTS:
                if treatment == "identity":
                    continue
                row = rows[budget, shot, treatment]
                probe = row["probes"][i]
                require(row["project"] == baseline["project"], "Mixed projects")
                require(frame == probe["frame"], "Unaligned identity")
                probe["vs_identity"] = paired(
                    _frame(dest, row, i, frame),
                    identity,
                    *controls[shot, frame],
                    probe["signed_mse"],
                    control["signed_mse"],
                )


def study(base, alloy, finish, oidn, frozen, dest, render=False, check=False):
    require(GUIDED == 2, "Unexpected Fusion profile index")
    require(not dest.resolve().is_relative_to(frozen.resolve()), "Destination inside build")
    if render or check:
        require(not dest.exists() and not dest.is_symlink(), "Expected a fresh destination")
    info = fusion_record.verify_build(frozen, base, alloy, oidn)
    table = build(alloy)
    shaders = {v: kernel3_shader.source(table, v) for v in VARIANTS}
    original = frozen / "kernels/fusion.metal"
    require(shaders["identity"] == original.read_bytes(), "Wrong identity shader")
    cases = {
        case: settings(base, finish, frozen, dest, *case)
        for case in signal_record.schedules(BUDGETS, VARIANTS)
    }
    if check or render:
        for shot in ("original", "edit"):
            scene, code = relay_run.inputs(frozen, shot, finish, original)
            quota_record.aligned(cases["rapid", shot, "identity"], scene, code)
    if check:
        print(f"Verified {len(shaders)} shaders and inputs for {len(cases)} cases (CPU only)")
        return

    # Relay receipts identify the executable but omit the linked OIDN libraries.
    manifest = dest / "kernel3-build.json"
    if render:
        dest.mkdir()
        write(manifest, info)
        for variant, data in shaders.items():
            with (dest / f"fusion-{variant}.metal").open("xb") as stream:
                stream.write(data)
        for args in cases.values():
            relay_run.run(args)
    require(read(manifest) == info, "Changed Fusion build since capture")
    for variant, data in shaders.items():
        require((dest / f"fusion-{variant}.metal").read_bytes() == data, "Changed shader")
    controls, hashes = quota_record.references(base)
    rows = {}
    for case, args in cases.items():
        # Veto changes shadow queries only. Quota's nonidentity labels would
        # incorrectly describe variable primary counts. Shadow counts are bounds.
        row = quota_record.score(args, controls, "identity")
        require(row["code"]["relay"] == info["sha256"]["relay"], "Wrong Fusion worker")
        require(
            row["code"][args.shader.name] == sha256(shaders[case[-1]]).hexdigest(),
            "Wrong shader in receipt",
        )
        row["counts_per_frame"]["additional_guide_rays"] = 0
        row["profile_index"] = args.iterations
        rows[case] = row
        print(row["name"], row["recurrent"], row["signed_mse"], row["gpu_s"], flush=True)
    require(len({r["device"] for r in rows.values()}) == 1, "Mixed devices")
    _compare(dest, rows, controls)
    require(info == fusion_record.verify_build(frozen, base, alloy, oidn), "Changed build")
    return {
        "build": info,
        "settings": {b: (*quota_record.BUDGETS[b][:2], GUIDED, "fusion-guided") for b in BUDGETS},
        "reference_sha256": hashes,
        "results": list(rows.values()),
    }


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("base", type=Path, help="Forge hero with audited controls")
    p.add_argument("alloy", type=Path, help="calibrated Alloy root")
    p.add_argument("finish", type=Path, help="directory containing agx.png")
    p.add_argument("oidn", type=Path, help="libOpenImageDenoise.dylib used by the worker")
    p.add_argument("frozen", type=Path, help="read-only Fusion build directory")
    p.add_argument("dest", type=Path, help="run directory, fresh for --render or --check")
    p.add_argument("output", type=Path, help="new JSON file outside the run and build directories")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--render", action="store_true", help="run all 24 cases and score")
    mode.add_argument("--check", action="store_true", help="verify inputs only, no writes or GPU")
    options = vars(p.parse_args(argv))
    output = options.pop("output")
    require(not output.exists() and not output.is_symlink(), "Expected a fresh output")
    require(output.parent.is_dir(), "Missing output directory")
    require(not output.resolve().is_relative_to(options["frozen"].resolve()), "Output inside build")
    require(not output.resolve().is_relative_to(options["dest"].resolve()), "Use separate output")
    result = study(**options)
    if result is not None:
        write(output, result)


if __name__ == "__main__":
    main()
