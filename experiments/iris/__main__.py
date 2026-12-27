"""Build the first IRIS cut on one trusted, stationary machine.
Save the Scene.blend SHA256 to resume rendering and the production.json SHA256 to verify.
"""

import argparse
import json
import os
import re
from pathlib import Path
from subprocess import SubprocessError

from . import direct, edit, finish
from .finish import require, sha

FAILURES = (LookupError, TypeError, ValueError, OSError, RuntimeError, ImportError, SubprocessError)
CHECKOUT = finish.HERE.parents[1]
SOURCES = ("scene.py", "diaphragm.py", "barrel.py", "closeup.csv")
SETTINGS = {"width": 1920, "samples": 144, "gain": 0.012}
METAL = re.compile(r"Apple M[1-9]\d*(?: [^,\r\n]+)?")


def directory(path):
    require(".." not in path.parts, "use direct paths without '..'")
    for part in (*reversed(path.parents), path):
        require(not part.is_symlink() and part.is_dir(), f"missing or linked directory {part}")


def location(root, building):
    require(all(p.casefold() not in (".git", "..") for p in root.parts), "avoid .git or '..'")
    base = root.parent if building else root
    if building and base == CHECKOUT / "output" and not os.path.lexists(base):
        base.mkdir(mode=0o700)
    directory(base)
    for parent in (base, *base.parents):
        if parent.samefile(CHECKOUT):
            require(parent / "output" in root.parents, "use output/ or a root outside the checkout")


def names(path):
    if not os.path.lexists(path):
        return set()
    directory(path)
    return {p.name for p in path.iterdir()}


def read(path):
    edit.regular(path)
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"invalid JSON in {path}") from exc
    require(isinstance(data, dict), f"expected a record in {path}")
    return data


def scene_identity(root, pin):
    identity = sha(root / "Scene.blend")
    require(pin is None or identity == pin, "wrong Scene.blend SHA256")
    spec = read(root / "scene.json")
    require(spec["sha256"] == identity, "scene differs from scene.json")
    require(spec.keys() == {*SETTINGS, "sha256", "sources", "objects", "blender"}, "wrong scene")
    for key, value in SETTINGS.items():
        require(type(spec[key]) is type(value) and spec[key] == value, f"expected {key}={value}")
    require(spec["blender"] in ("4.5.18", "4.5.18 LTS"), "expected Blender 4.5.18 LTS")
    require(type(spec["objects"]) is int and spec["objects"] > 0, "invalid object count")
    require(spec["sources"] == {n: sha(finish.HERE / n) for n in SOURCES}, "scene source drift")
    return identity


def pairs(root):
    shots = names(root / "Plates")
    for shot, (folder, _, first, stop, _, _) in enumerate(edit.layout(61), 1):
        if folder == edit.TITLE:
            continue
        path = root / folder
        shots.discard(path.name)
        files = names(path)
        for frame in range(first, stop):
            pair = {f"{frame:04}.png", f"{frame:04}.json"}
            if pair <= files:
                files -= pair
                yield shot, frame, path / f"{frame:04}.json"
        require(not files, f"incomplete or unexpected plates in {path}")
    require(not shots, "unexpected shot folder in Plates")


def check_plates(root, device, *, scene=None, previous=None):
    """Check old pairs before rendering and one exact hardware name before finishing."""
    seen = set()
    for shot, frame, receipt in pairs(root):
        row = read(receipt)
        hardware = row["hardware"]
        require(isinstance(hardware, str) and hardware, f"missing hardware in {receipt}")
        compatible = hardware == "CPU" if device == "cpu" else METAL.fullmatch(hardware)
        require(compatible and previous in (None, hardware), f"incompatible hardware in {receipt}")
        previous = hardware
        if scene is None:  # finish.plates checks all 392 image hashes immediately after render.
            continue
        seconds = row["seconds"]
        digest = sha(receipt.with_suffix(".png"))
        require(
            type(row["shot"]) is type(row["frame"]) is int
            and (row["shot"], row["frame"], row["scene"], row["sha256"])
            == (shot, frame, scene, digest)
            and digest not in seen
            and type(seconds) in (int, float)
            and 0 < seconds < 86400,
            f"stale or invalid plate {receipt}",
        )
        seen.add(digest)
    return previous


def expose(root, binary, device, pin):
    if pin is None:
        require(not os.path.lexists(root), "build needs a fresh root")
        options = [arg for key, value in SETTINGS.items() for arg in (f"--{key}", str(value))]
        finish.blender(binary, "scene.py", "make", root, *options)
        directory(root)
    require(not os.path.lexists(root / "Screen"), "Screen occupied, use verify or a fresh root")
    identity = scene_identity(root, pin)
    print("Scene.blend SHA256", identity, flush=True)
    # A scene pin cannot authenticate timelines left by an interrupted finish.
    for name, _ in finish.TAKES:
        path = root / f"{name}.blend"
        require(not os.path.lexists(path), f"unverified {path.name}, start fresh")
    for folder in (root / "Audio", root / edit.TITLE):
        for name in names(folder):
            edit.regular(folder / name)
    prior = check_plates(root, device, scene=identity)
    finish.blender(binary, "scene.py", "render", root, "--device", device)
    check_plates(root, device, previous=prior)


def run(args):
    root, binary = args.root.absolute(), args.blender
    require(binary.is_absolute(), "supply an absolute --blender path")
    directory(binary.parent)
    edit.regular(binary)
    require(os.access(binary, os.X_OK), "Blender must be executable")
    location(root, args.action == "build")
    receipt = root / "Screen/production.json"
    check = args.action == "verify"
    if check:
        directory(receipt.parent)
        require(sha(receipt) == args.pin, "wrong Screen/production.json SHA256")
        record = read(receipt)
        direct.originals(root, record)
        scene_identity(root, record["exposures"]["scene"])
    else:
        expose(root, binary, args.device, args.pin)
    finish.finish(root, binary, check=check)
    directory(receipt.parent)
    release = sha(receipt)
    require(not check or release == args.pin, "release changed during verification")
    print("Screen/production.json SHA256", release, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m experiments.iris", description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("build", "resume", "verify"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        hint = "fresh path in output/ or outside checkout" if action == "build" else "job directory"
        cmd.add_argument("root", type=Path, help=hint)
        binary = "absolute path to trusted Blender 4.5.18 LTS"
        cmd.add_argument("--blender", type=Path, required=True, help=binary)
        if action != "verify":
            cmd.add_argument("--device", choices=("metal", "cpu"), default="metal")
        if action != "build":
            target = "Scene.blend" if action == "resume" else "Screen/production.json"
            cmd.add_argument("pin", type=str.lower, help=f"approved SHA256 of {target}")
    parser.set_defaults(pin=None)
    args = parser.parse_args(argv)
    if args.pin is not None and not re.fullmatch("[0-9a-f]{64}", args.pin):
        parser.error("expected 64 hexadecimal SHA256 digits")
    try:
        run(args)
    except FAILURES as exc:
        reason = f"missing field {exc}" if isinstance(exc, KeyError) else str(exc)
        message = reason.partition("\n")[0] or type(exc).__name__
        parser.exit(1, f"iris {args.action}: {message}\n")


if __name__ == "__main__":
    main()
