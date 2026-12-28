"""Finish a selective launch into a separate package, then reopen and audit it.

Run via python -m experiments.liftoff.package. This is deliberately a
different format from a single-shoot release. Preserve the original and
its independently stored pin. Use only the two trusted local productions.
"""

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

from experiments.after_rain import compare, production, records
from experiments.after_rain.records import canonical, digest, need
from experiments.iris import delivery
from experiments.liftoff import lineage, path

RECORD = "motion.json"


def versions():
    sources = production.post_digests()
    for p in ("compare", "beats"):
        sources["after_rain/" + p + ".py"] = digest(records.HERE / (p + ".py"))
    for p in ("package", "lineage"):
        sources["liftoff/" + p + ".py"] = digest(Path(__file__).resolve().with_name(p + ".py"))
    return sources


def boundaries(before, after, cut):
    changes = compare.changes(before, after)
    need(
        changes and all(path.BEGIN <= f <= path.END for f in changes),
        "picture escaped the interval",
    )
    need(all(f in changes for f in range(180, 188)), "missing launch")
    need(cut <= 180, "launch outside shot")
    return changes


def opened(parent, release, root, seal):
    approved = production.opened(parent, release)
    records.physical(root, "directory")
    p = root / RECORD
    need(digest(p) == records.token(seal), "changed motion receipt")
    doc = records.read(p)
    need(doc["format"] == "launch-1" and doc["code"] == versions(), "unknown motion release")
    state = doc["inputs"]
    need(state["parent"] == release, "wrong parent")
    need(production.tree(root, skip=(RECORD,)) == doc["files"], "changed package")
    need(lineage.inspect(root, state, approved) == doc["ledger"], "changed ledger")
    need(doc["unchanged_outside"] == [path.BEGIN, path.END], "different edit range")
    verify_cut(approved, doc)
    need(digest(p) == seal, "motion receipt changed while reading")
    return approved, doc


def verify_cut(approved, doc):
    edit = doc["edit"]
    need(doc["delivery"]["size"] == approved["delivery"]["size"] == [1920, 1080], "delivery gate")
    need(
        edit["pcm_sha256"] == approved["edit"]["pcm_sha256"] == doc["delivery"]["pcm_sha256"],
        "mix changed",
    )
    for key in ("Audio/", "Overlays/"):
        need(
            {k: v for k, v in doc["files"].items() if k.startswith(key)}
            == {k: v for k, v in approved["files"].items() if k.startswith(key)},
            "unexpected edit",
        )
    return boundaries(
        approved["edit"]["lossless"], edit["lossless"], approved["direction"]["starts"][-1]
    )


def finish(parent, release, launch, take, receipts, destination, blender):
    production.transfer(parent, destination)
    production.transfer(launch, destination)
    code = versions()
    state = lineage.input_state(parent, release, launch, take, receipts)
    approved = production.opened(parent, release)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".flight-") as tmp:
        root = Path(tmp) / "Film"
        root.mkdir(mode=0o700)
        lineage.stage(root, parent, launch)
        ledger = lineage.inspect(root, state, approved)
        edit, exports = production._finish(
            root, Path(tmp), blender, state["direction"], 1920, check=False
        )
        need(state == lineage.input_state(parent, release, launch, take, receipts), "input changed")
        need(code == versions(), "code changed")
        doc = {
            "format": "launch-1",
            "code": code,
            "inputs": state,
            "ledger": ledger,
            "unchanged_outside": [path.BEGIN, path.END],
            "edit": edit,
            "delivery": exports,
            "files": production.tree(root),
        }
        verify_cut(approved, doc)
        records.write(root / RECORD, doc)
        stamp = digest(root / RECORD)
        opened(parent, release, root, stamp)
        delivery._publish(root, destination)
    return {"motion": stamp, "ledger": ledger}


def replay(parent, release, root, seal, blender):
    approved, doc = opened(parent, release, root, seal)
    state = doc["inputs"]
    for name, key in ((lineage.OLD, "source"), (lineage.NEW, "replacement")):
        subprocess.run(
            [
                blender,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "-P",
                records.HERE / "shoot.py",
                "--",
                "verify",
                root / name,
                state[key],
            ],
            stdin=subprocess.DEVNULL,
            check=True,
        )
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".return-") as tmp:
        edit, exports = production._finish(
            root, Path(tmp), blender, state["direction"], 1920, check=True
        )
    need(
        canonical(edit) == canonical(doc["edit"])
        and canonical(exports) == canonical(doc["delivery"]),
        "replay mismatch",
    )
    need(opened(parent, release, root, seal) == (approved, doc), "changed during replay")
    return {"motion": seal, "replayed": True}


def inspect(parent, release, root, seal, geometry, undo=None):
    import cv2
    import numpy as np

    from experiments.after_rain import beats

    approved, doc = opened(parent, release, root, seal)
    checks = json.loads(records.physical(geometry).read_bytes())
    need(
        checks["scene_sha256"] == doc["files"][(lineage.NEW / "Scene.blend").as_posix()]
        and checks["witness_sha256"] == digest(records.HERE / "droptest.py")
        and checks["headline"]["pass"] is True,
        "failed or unrelated water report",
    )
    cv2.setNumThreads(1)
    size = doc["delivery"]["size"]
    result = {
        "image": verify_cut(approved, doc),
        "films": {},
        "motion": seal,
        "water": digest(geometry),
    }
    for name in (production.MASTER, production.WATCH):
        pair = [p / "Delivery" / name for p in (parent, root)]
        rows = [compare.movie(p, size) for p in pair]
        delta = compare.changes(*rows)
        if name == production.MASTER:
            need(not set(delta) - set(result["image"]), "master escaped edit")
            boundaries(*rows, approved["direction"]["starts"][-1])
        need(np.array_equal(*[beats.decode(p) for p in pair]), "unexpected sound")
        quality = beats.study(root, name, size, checks["frames"])
        result["films"][name] = {"delta": delta, "samples_identical": True, **quality}
    result["pass"] = all(f["pass"] for f in result["films"].values())
    result["undo"] = None
    if undo is not None:
        need(not any(undo.samefile(p) for p in (parent, root)), "separate undo")
        need(production.opened(undo, release) == approved, "inexact undo")
        result["undo"] = True
    need(
        digest(geometry) == result["water"]
        and opened(parent, release, root, seal) == (approved, doc),
        "changed during inspection",
    )
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    for name in ("finish", "replay", "inspect"):
        p = modes.add_parser(name)
        p.add_argument("parent", type=Path)
        p.add_argument("release")
        if name == "finish":
            p.add_argument("launch", type=Path)
            p.add_argument("take")
            p.add_argument("receipts")
            p.add_argument("destination", type=Path)
        else:
            p.add_argument("root", type=Path)
            p.add_argument("seal")
        if name == "inspect":
            p.add_argument("geometry", type=Path)
            p.add_argument("--undo", type=Path)
        else:
            p.add_argument("--blender", required=True, type=Path)
    args = vars(cli.parse_args(argv))
    mode = args.pop("mode")
    if mode != "inspect":
        app = args["blender"]
        need(app.is_absolute() and app.is_file(), "full path to trusted Blender required")
    parameters = {k: v.absolute() if isinstance(v, Path) else v for k, v in args.items()}
    start = time.monotonic()
    result = {"finish": finish, "replay": replay, "inspect": inspect}[mode](**parameters)
    result.update(mode=mode, wall_seconds=time.monotonic() - start)
    print(json.dumps(result, allow_nan=False), flush=True)
    need(result.get("pass", True), "failed film checks")


if __name__ == "__main__":
    main()
