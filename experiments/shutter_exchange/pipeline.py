"""Generate our own stage and replay it locally with bundled OpenUSD and Blender.

Use Blender factory startup and --disable-autoexec. Pass a fresh output directory
after --. --owner takes the absolute file and independently frozen SHA-256 of the
local film this team just built. Never run on a third party stage or project.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.iris.delivery import _publish
from experiments.shutter_exchange import exchange, host, owner, samples
from experiments.shutter_exchange.samples import CENTRES, need, passes, score, take


def control(stage_path, seal, times, faces):
    """Perturb only an in-memory layer on our generated synthetic stage."""
    from pxr import Usd, UsdGeom

    need(owner.digest(stage_path) == seal, "test stage drift")
    stage = Usd.Stage.Open(str(stage_path), load=Usd.Stage.LoadNone)
    exchange.clock(stage, times, faces)
    stage.SetEditTarget(stage.GetSessionLayer())
    cloth = UsdGeom.Mesh.Get(stage, "/Cloth")
    view = UsdGeom.Camera.Get(stage, "/Optic")
    faults = [
        ("stage clock", lambda: stage.SetTimeCodesPerSecond(30)),
        ("stage units", lambda: UsdGeom.SetStageMetersPerUnit(stage, 0.01)),
        (
            "stage faces",
            lambda: cloth.GetFaceVertexIndicesAttr().Set(faces[:, ::-1].ravel().tolist()),
        ),
        ("optical model", lambda: view.GetShutterCloseAttr().Set(0.5)),
        ("optical model", lambda: view.GetHorizontalApertureAttr().Set(0.72)),
        ("stage keys", lambda: view.GetFocalLengthAttr().Set(0.345, Usd.TimeCode(2.016))),
    ]
    for reason, change in faults:
        change()
        try:
            exchange.clock(stage, times, faces)
        except ValueError as exc:
            need(str(exc) == reason, "wrong rejection")
        else:
            raise ValueError("accepted fault " + reason)
        stage.GetSessionLayer().Clear()
        exchange.clock(stage, times, faces)
    need(owner.digest(stage_path) == seal, "fault persisted")
    return len(faults)


def export(folder, times, keys, training, faces, test, truth, *, public=False):
    primary = folder / "In"
    primary.mkdir(mode=0o700)
    path = primary / host.STAGE
    table = times[keys]
    proof = exchange.write(path, table, take(training, keys), faces)
    if public:
        proof["rejected_faults"] = control(path, proof["digest"], table, faces)
    centre = take(training, np.searchsorted(times, CENTRES))
    n = training[0].shape[1]
    actual, time_s = exchange.load(path, proof, table, faces, test, n)
    row = score(test, truth, actual)
    del actual
    centres, time_c = exchange.load(path, proof, table, faces, CENTRES, n)
    mid = score(CENTRES, centre, centres)
    proof.update(read_s=time_s + time_c, withheld=row, centres=mid)
    proof["pass"] = passes(row) and passes(mid)
    return proof


def run(folder, project, pin):
    import bpy
    from pxr import Usd

    total = perf_counter()
    native = folder / "Adaptive"
    native.mkdir()
    baseline = folder / "Fixed"
    baseline.mkdir()
    lean = folder / "Lean"
    lean.mkdir()
    public = project is None
    info = {
        "case": "ribbon" if public else "membrane",
        "usd": list(Usd.GetVersion()),
        "blender": bpy.app.version_string,
        "numpy": np.__version__,
        "frames": 24,
        "shutter": [-0.21, 0.21],
        "source": pin,
    }
    timers = {}
    times, test = samples.grid()
    need(not np.intersect1d(times, test).size, "holdout overlap")
    t = perf_counter()
    faces, training = owner.produce(times, project, pin)
    timers["training_s"] = perf_counter() - t
    info.update(
        vertices=training[0].shape[1],
        faces=len(faces),
        training=len(times),
        withheld=len(test),
        exposed=int(samples.inside_exposure(test).sum()),
    )
    t = perf_counter()
    trial = samples.rigid_trial(training)
    info["selection_basis_roundoff"] = float(np.max(np.abs(trial[1] - training[1])))
    timers["conditioning_s"] = perf_counter() - t
    t = perf_counter()
    previous = samples.selection(times, trial, optics=False)
    timers["original_s"] = perf_counter() - t
    t = perf_counter()
    keys = samples.selection(times, trial)
    timers["selection_s"] = perf_counter() - t
    info["training_residual"] = score(
        times, training, samples.at(times[keys], take(training, keys), times)
    )
    # Freeze the sparse schedule before observing any held samples. The uniform
    # transport control uses a predeclared 32 steps per frame plus two guards.
    dense = samples.fixed(times, 32)
    # Additional, deliberately favourable conventional baseline. Select the
    # coarsest passing dyadic schedule on training data. Do not charge search
    # or dense training to this control when counting its acquisition cost.
    t = perf_counter()
    for rate in (1, 2, 4, 8, 16, 32):
        short = samples.fixed(times, rate)
        trial_result = score(
            times, training, samples.at(times[short], take(training, short), times)
        )
        if passes(trial_result):
            break
    need(passes(trial_result), "no conventional training control")
    timers["cadence_search_s"] = perf_counter() - t
    info["lean_rate"] = rate
    t = perf_counter()
    simple, raw = owner.produce(times[short], project, pin)
    timers["lean_acquisition_s"] = perf_counter() - t
    need(
        np.array_equal(faces, simple)
        and all(np.array_equal(a, b) for a, b in zip(take(training, short), raw, strict=True)),
        "source not reproducible at uniform cadence",
    )
    del raw
    t = perf_counter()
    more, truth = owner.produce(test, project, pin)
    need(np.array_equal(faces, more), "different surface")
    timers["withheld_s"] = perf_counter() - t
    t = perf_counter()
    info["controls"] = samples.controls(times, training, keys, test, truth, previous)
    timers["control_s"] = perf_counter() - t
    print("SAMPLES", info["case"], len(times), len(test), len(keys), flush=True)
    info["adaptive"] = export(native, times, keys, training, faces, test, truth, public=public)
    info["fixed"] = export(baseline, times, dense, training, faces, test, truth)
    info["lean"] = export(lean, times, short, training, faces, test, truth)
    # Leave the control in place. Move the actual working package when saving.
    info["host"] = host.session(
        bpy,
        native / "In",
        native / "Edit",
        info["adaptive"],
        faces,
        test,
        truth,
        CENTRES,
        take(training, np.searchsorted(times, CENTRES)),
        record=public,
    )
    info["uniform_host"] = host.session(
        bpy,
        lean / "In",
        lean / "Edit",
        info["lean"],
        faces,
        test,
        truth,
        CENTRES,
        take(training, np.searchsorted(times, CENTRES)),
    )
    info["gates"] = {
        "adaptive": info["adaptive"]["pass"],
        "lean": info["lean"]["pass"]
        and all(info["uniform_host"][p]["pass"] for p in ("base", "edit", "undo"))
        and info["uniform_host"]["undo_exact"],
        "fixed": info["fixed"]["pass"],
        "native_blender": all(info["host"][p]["pass"] for p in ("base", "edit", "undo")),
        "exact_undo": info["host"]["undo_exact"],
        "stale_camera_rejected": not passes(score(test, samples.direction(truth, True), truth)),
    }
    timers["replay_s"] = perf_counter() - total
    info["timers"] = timers
    info["sample_times"] = times[keys].tolist()
    print("GATES", json.dumps(info["gates"]), flush=True)
    return info


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--owner", nargs=2, metavar=("SCENE", "PIN"))
    args = parser.parse_args(argv)
    parent = args.destination.absolute().parent
    dest = args.destination.absolute()
    need(
        parent == parent.resolve(strict=True) and not dest.exists() and not dest.is_symlink(),
        "fresh absolute local destination",
    )
    project, pin = (None, None) if not args.owner else (Path(args.owner[0]), args.owner[1])
    if project:
        need(
            project.is_absolute() and not dest.is_relative_to(project.parent),
            "outside the production",
        )
    with tempfile.TemporaryDirectory(dir=parent, prefix=".shutter-") as tmp:
        folder = Path(tmp) / "Trial"
        folder.mkdir(mode=0o700)
        info = run(folder, project, pin)
        # Workspace.blend holds an absolute temporary path. Publish only the
        # self-contained pair and its relative media, plus the dense control.
        release = Path(tmp) / "Package"
        release.mkdir(mode=0o700)
        (folder / "Adaptive/Edit").rename(release / "Adaptive")
        (folder / "Fixed/In").rename(release / "Fixed")
        (folder / "Lean/Edit").rename(release / "Lean")
        report = release / "Result.json"
        with report.open("x") as out:
            json.dump(info, out, allow_nan=False, indent=2)
            out.write("\n")
        identity = owner.digest(report)
        _publish(release, dest)
    print("RESULT", identity, flush=True)
    need(all(info["gates"].values()), "read diagnostic report before using the transfer")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
