"""Validate raw estimator controls, independently of OIDN, AgX and compressed media."""

import argparse
from hashlib import sha256
from pathlib import Path

from . import continuation_native, continuation_run, continuation_shader, relay_run
from .continuation_run import DEPTHS, FIXED, validate_timing
from .halo_run import digest, write
from .lathe_record import durations, read
from .lathe_run import check
from .lathe_schema import require

ARCHIVE = Path(__file__).resolve().parents[1] / "evidence"
PROBES = {
    ("hero", "original"): (360, [1, 48, 96]),
    ("fill", "edit"): (1080, [1, 48, 58, 69, 96]),
}
COIN = 3719924109

FIELDS = (
    "scene",
    "name",
    "project",
    "triangles",
    "build",
    "frames",
    "size",
    "samples",
    "mode",
    "seed",
    "profile",
)


def check_costs(r):
    """Reject impossible arithmetic. GPU timings are local observations, not attestations."""
    w = r["worker"]
    stages = [x["worker"] for x in r["writes"]]
    check(stages, r["frames"])
    require(
        stages
        and r["setup_s"] > 0
        and stages[0]["setup_s"] > 0
        and type(w["peak_rss_bytes"]) is int
        and w["peak_rss_bytes"] > 0
        and type(w["cpu_s"]) in (float, int)
        and 0 <= w["cpu_s"] < float("inf"),
        "Invalid resource record",
    )
    durations([r["setup_s"], w["wall_s"]], r["wall_s"])
    durations([stages[0]["setup_s"], *(s["wall_s"] for s in stages)], w["wall_s"])
    for frame in r["writes"]:
        s = frame["worker"]
        validate_timing(s)
        durations([s["gpu_s"], s["pose_s"]], s["wall_s"])
        # PNG workers overlap the renderer and each other.
        durations([frame["display_png_s"]], r["wall_s"])
        require(
            isinstance(s["device"], str)
            and s["setup_s"] == stages[0]["setup_s"]
            and frame["filter_s"] == 0,
            "Mismatched stage or filter",
        )


def pinned(r, compiled):
    """Witness stills are meaningful only against the corresponding unmodified Forge export."""
    name = r["name"]
    scene = r["scene"]
    archive = read(ARCHIVE / "44-forge/lighting.json")["source_sha256"][name][scene]
    standard = read(ARCHIVE / "70-lumen4/study.json")["results"][0]["code"]
    require(
        r["project"] == archive[f"design/{name}.blend"]
        and r["triangles"] == archive[f"export{name}/tri.bin"]
        and r["code"]["scene.json"] == archive[f"export{name}/scene.json"]
        and r["code"][name + "-report.json"] == archive[f"design/{name}-report.json"]
        and r["code"]["agx.png"] == standard["agx.png"]
        and compiled["sha256"]["fusion.metal"] == standard["fusion-identity.metal"],
        "Study must match the archived project, transforms, light, calibration and display",
    )


def receipt(folder: Path, build: Path, finish: Path):
    """Reconstruct the expected shader from settings and check every retained byte stream."""
    r = read(folder / "result.json")
    require(
        r["schema"] == "continuation/1" and r["build"] == digest(build / "build.json"),
        "Unexpected worker",
    )
    name, scene = r["name"], r["scene"]
    require(name in ("original", "edit") and scene in ("hero", "fill"), "Unrecognized scene")
    program = folder / "trace.metal"
    data, code = relay_run.inputs(build / scene, name, finish, program)
    require(
        code == r["code"]
        and data["project"] == r["project"]
        and data["triangles"] == r["triangles"],
        "Input binding changed",
    )
    frozen = (build / "fusion.metal").read_bytes()
    compiled = read(build / "build.json")
    pinned(r, compiled)
    native = continuation_native.worker()
    require(
        sha256(frozen).hexdigest() == compiled["sha256"]["fusion.metal"]
        and compiled["profile"] == 2
        and compiled["transfer"] == "shared"
        and (build / "continuation.mm").read_bytes() == native
        and sha256(native).hexdigest() == compiled["sha256"]["continuation.mm"]
        and all(
            digest(continuation_native.HERE / fn) == compiled["sha256"][fn]
            for fn in ("alloy_accel.h", "fusion_oidn.h")
        )
        and code["relay"] == compiled["sha256"]["relay"],
        "Changed build",
    )
    request = r["policy"]
    require(
        request in DEPTHS
        and type(r["mode"]) is int
        and r["mode"] == DEPTHS[request]
        and r["profile"] == 2
        and type(r["capture"]) is bool
        and type(r["samples"]) is int
        and 1 <= r["samples"] <= 256
        and type(r["seed"]) is int
        and 0 <= r["seed"] < 2**31,
        "Invalid trace or filter settings",
    )
    simple = request in FIXED
    require(
        not simple or (r["probability"] is None and r["coin_seed"] is None),
        "Invalid control setting",
    )
    expected = continuation_shader.source(
        frozen,
        "full" if simple else request,
        1 if simple else r["probability"],
        0 if simple else r["coin_seed"],
        stratum=r["stratum"],
    )
    require(expected == program.read_bytes(), "Unexpected shader")
    require(
        r["size"] in ([640, 360], [1920, 1080])
        and r["frames"]
        and sorted(set(r["frames"])) == r["frames"]
        and all(type(x) is int and 1 <= x <= 96 for x in r["frames"]),
        "Invalid frame selection",
    )
    w, h = r["size"]
    check_costs(r)
    for i, (frame, record) in enumerate(zip(r["frames"], r["writes"], strict=True), 1):
        require(
            record["frame"] == frame
            and record["worker"]["index"] == i
            and digest(folder / f"frame_{frame:04d}.png") == record["sha256"],
            "Changed frame",
        )
        if r["capture"]:
            raw = folder / f"probe-{i}.f32"
            require(
                raw.stat().st_size == w * h * 24 and digest(raw) == record["raw_sha256"],
                "Changed probe",
            )
        else:
            require("raw_sha256" not in record, "Unexpected raw probe")
    return r


def validate_arrays(full, samples):
    """Every quartet must recover raw color per channel. Compare in double precision."""
    import numpy as np

    require(
        len(samples) == 4 and full.shape[0] == 2 and all(s.shape == full.shape for s in samples),
        "Incomplete quartet",
    )
    require(np.isfinite(full).all(), "Nonfinite reference")
    total = np.zeros_like(full[0], dtype=np.float64)
    changes = []
    for run in samples:
        require(
            np.isfinite(run).all() and np.array_equal(run[1], full[1]),
            "Nonfinite or different signed detail",
        )
        total += run[0]
        changes.append(int(np.count_nonzero(run[0] != full[0])))
    error = np.abs(total * 0.25 - full[0])
    scaled = error / (1.0 + np.abs(full[0].astype(np.float64)))
    # Unit-plus-relative tolerance, 16 float32 epsilons, handles dark and HDR samples.
    peak = float(scaled.max())
    require(peak <= 16 * 2**-23, "Quartet mean diverged from the deep control")
    return {
        "changed_values": changes,
        "channels": int(full[0].size),
        "max_abs": float(error.max()),
        "mean_abs": float(error.mean()),
        "max_scaled": peak,
        "signed_detail_identical": True,
    }


def capture(parent: Path, finish: Path):
    """Use different runs from the timing experiment. Do not resume a partial diagnostic."""
    cases = {
        "full": {"policy": "full"},
        "one": {"policy": "adaptive", "probability": 1},
        **{f"q{i}": {"policy": "tiered", "probability": 0.25, "stratum": i} for i in range(4)},
    }
    for s, n in PROBES:
        for case in cases:
            dest = parent / f"probe-{s}-{n}-{case}"
            require(not dest.exists() and not dest.is_symlink(), "Choose a clean probe folder")
    for (scene, name), (height, frames) in PROBES.items():
        for tag, settings in cases.items():
            continuation_run.run(
                build=parent / "build",
                finish=finish,
                dest=parent / f"probe-{scene}-{name}-{tag}",
                scene=scene,
                name=name,
                height=height,
                selected=",".join(map(str, frames)),
                samples=4,
                seed=37,
                coin_seed=COIN,
                capture=True,
                **settings,
            )


def verify(parent: Path, finish: Path, scene: str, name: str):
    import numpy as np

    tags = ["full", "one", "q0", "q1", "q2", "q3"]
    dirs = [parent / f"probe-{scene}-{name}-{tag}" for tag in tags]
    records = [receipt(d, parent / "build", finish) for d in dirs]
    full, one, *parts = records
    height, frames = PROBES[scene, name]
    require(
        full["scene"] == scene
        and full["name"] == name
        and full["frames"] == frames
        and full["size"] == [height * 16 // 9, height]
        and full["seed"] == 37
        and full["samples"] == 4
        and full["policy"] == "full"
        and one["policy"] == "adaptive"
        and one["coin_seed"] == COIN
        and one["probability"] == 1,
        "Wrong controls",
    )
    require(
        all(r["capture"] is True and all(r[k] == full[k] for k in FIELDS) for r in records),
        "Nonmatching camera samples",
    )
    require(
        all(
            r["policy"] == "tiered"
            and r["probability"] == 0.25
            and r["coin_seed"] == COIN
            and r["stratum"] == i
            for i, r in enumerate(parts)
        ),
        "Invalid quartet strata",
    )
    rows = []
    for i, (a, b) in enumerate(zip(full["writes"], one["writes"], strict=True), 1):
        require(
            a["raw_sha256"] == b["raw_sha256"] and a["sha256"] == b["sha256"],
            "Full-probability output changed",
        )

        def open_raw(d, index=i):
            return np.memmap(d / f"probe-{index}.f32", dtype="<f4", mode="r").reshape(2, -1)

        measured = validate_arrays(open_raw(dirs[0]), [open_raw(d) for d in dirs[2:]])
        require(all(measured["changed_values"]), "No active differences in a validation arm")
        rows.append({"frame": a["frame"], **measured})
    return {
        **{k: full[k] for k in FIELDS},
        "coin_seed": parts[0]["coin_seed"],
        "control_pixel_exact": True,
        "rows": rows,
        "receipt_sha256": {
            tag: digest(d / "result.json") for tag, d in zip(tags, dirs, strict=True)
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("finish", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    require(not args.out.exists() and not args.out.is_symlink(), "Choose a new report name")
    if args.capture:
        capture(args.parent, args.finish)
    result = [verify(args.parent, args.finish, s, n) for s, n in PROBES]
    write(args.out, result)
    for group in result:
        print(
            group["scene"],
            len(group["rows"]),
            {k: max(r[k] for r in group["rows"]) for k in ("max_abs", "max_scaled")},
        )
