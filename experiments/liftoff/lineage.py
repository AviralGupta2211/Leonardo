"""Assemble a mixed-origin shoot without pretending that reused plates were shot again.

Records, paths and clips are local trusted products. A SHA-256 from the same
writable location as the content does not establish trust. The caller retains
the three input pins and the two shoot receipts separately.
"""

import hashlib
import shutil
from pathlib import Path

from experiments.after_rain import production, records
from experiments.after_rain.records import digest, need
from experiments.liftoff import path, performance

OLD = Path("Owners") / "Original"
NEW = Path("Owners") / "Launch"
SPEC = ("Scene.blend", "scene.json")


def window(shot, frame):
    return shot in (3, 4) and path.BEGIN <= frame <= path.END


def expected():
    return {coord for coord in records.coordinates() if window(*coord)}


def validate(base, approved, new):
    """Use identical, approved camera settings and author versions at delivery size."""
    take = new["take"]
    need("take" not in base and base["width"] == 1920, "original full-size owner only")
    need(
        take["mode"] in path.MODES and take["author"] == performance.author(), "changed take recipe"
    )
    need(take["pilot"] is False and take["parent"] == approved, "wrong parent or pilot")
    need(take["interval"] == [path.BEGIN, path.END], "unapproved exposure range")
    need(new["scene"] != base["scene"], "unchanged owner")
    need(
        records.canonical(new) == records.canonical(dict(base, scene=new["scene"], take=take)),
        "different production settings",
    )


def paths(root, shot, frame):
    image = records.plate(root, shot, frame)
    return image, image.with_suffix(".json")


def ledger(entries):
    h = hashlib.sha256()
    for file in entries:
        h.update(bytes.fromhex(digest(file)))
    return h.hexdigest()


def input_state(parent, release, launch, seal, receipt):
    doc = production.opened(parent, release)
    origin = doc["scene_manifest"]
    base, log = production.media(parent, origin)
    need(log == doc["plates"], "changed release ledger")
    take = records.metadata(launch, seal)
    validate(base, origin, take)
    need({p.name for p in launch.iterdir()} == {*SPEC, "Plates"}, "expected launch shoot only")
    rows, report = records.inventory(launch, seal, take, hardware=log["hardware"], partial=True)
    need(set(rows) == expected(), "missing or extra launch plates")
    need(report["receipts"] == records.token(receipt), "unapproved launch receipts")
    return {
        "parent": release,
        "source": origin,
        "replacement": seal,
        "new_receipts": receipt,
        "base_receipts": log["receipts"],
        "hardware": log["hardware"],
        "direction": doc["direction"],
    }


def copy_pair(source, root, shot, frame):
    for src, dst in zip(paths(source, shot, frame), paths(root, shot, frame), strict=True):
        dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copy2(records.physical(src), records.fresh(dst))


def stage(root, parent, launch):
    for source, target in ((parent, OLD), (launch, NEW)):
        (root / target).mkdir(parents=True, mode=0o700)
        for name in SPEC:
            shutil.copy2(records.physical(source / name), records.fresh(root / target / name))
    for shot, f in records.coordinates():
        copy_pair(launch if window(shot, f) else parent, root, shot, f)


def inspect(root, state, approved):
    """Independently check all current files against the original immutable release.

    The original release is needed to validate reuse. Replaced original
    receipts remain anchored there. No receipt is rewritten for a new shot.
    """
    need(
        state["source"] == approved["scene_manifest"]
        and state["direction"] == approved["direction"]
        and state["hardware"] == approved["plates"]["hardware"]
        and state["base_receipts"] == approved["plates"]["receipts"],
        "different approved parent",
    )
    old = records.metadata(root / OLD, state["source"])
    new = records.metadata(root / NEW, state["replacement"])
    validate(old, state["source"], new)
    original = approved["files"]
    reused = []
    changed = []
    all_files = []
    made = set()
    exposures = set()
    cost = 0.0
    for shot, f in records.coordinates():
        files = paths(root, shot, f)
        made.update(files)
        use = window(shot, f)
        seal = state["replacement"] if use else state["source"]
        row = records.inspect_plate(files[0], seal, shot, f, new if use else old)
        need(row["hardware"] == state["hardware"], "different producer")
        need(row["sha256"] not in exposures, "repeated exposure across shoots")
        exposures.add(row["sha256"])
        all_files.append(files[1])
        if use:
            changed.append(files[1])
            cost += row["seconds"]
        else:
            reused.append(files[1])
            for file in files:
                need(
                    digest(file) == original[file.relative_to(root).as_posix()],
                    "reused bytes changed",
                )
    actual = {p for p in (root / "Plates").rglob("*") if not p.is_dir() or p.is_symlink()}
    need(actual == made, "unexpected plates")
    need(ledger(changed) == state["new_receipts"], "new receipt mismatch")
    need(len(changed) == len(expected()) and len(all_files) == 264, "wrong exposure count")
    return {
        "new": len(changed),
        "reused": len(reused),
        "new_seconds": round(cost, 5),
        "new_ledger": ledger(changed),
        "reuse_ledger": ledger(reused),
        "combined_ledger": ledger(all_files),
    }
