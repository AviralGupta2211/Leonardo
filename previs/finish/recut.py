"""Change the cut of a plan and leave the rest of it alone.

    python previs/finish/recut.py convert polish.json shots.json      once, before the first trim
    python previs/finish/recut.py roll shots.json 3 +3 --out new.json      cut 3 comes three frames later
    python previs/finish/recut.py longer shots.json 3 3 --out new.json     piece 3 stays three frames longer
    python previs/finish/recut.py split shots.json 3 24 --out new.json     two pieces with one camera
    python previs/finish/recut.py again shots.json 5 "closer" --out new.json   a camera of its own for piece 5

`convert` turns a previs-polish/1 plan into previs-polish/2. The film stays the same to the bit, and from
then on its cameras belong to its shots: see camera.py. Rolling a cut keeps the length of the film. It
gives frames to one shot and takes them from the other. Every change is undone by its opposite, and
--out must be new unless it names the input plan itself. Conversion always needs a new file.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import stat
import sys
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import camera
import media
import polish


def _name(number: int, piece: polish.Piece) -> str:
    return f"{number:02d} {Path(piece.take).stem}"


def convert(path: Path) -> dict:
    """The same film with a camera for each shot, frozen as it is now."""
    plan, pieces = polish.read_plan(path)
    if plan["format"] != "previs-polish/1":
        raise media.ToolError(f"{path} has cameras of its own already")
    fps = float(polish._rate(plan.get("fps", 24)))
    new = copy.deepcopy(plan)
    new["format"] = "previs-polish/2"
    jolts = [{"id": f"j{k}", **{key: j[key] for key in ("at", "size", "hz", "fade", "note") if key in j},
              "reach": camera.REACH} for k, j in enumerate(plan.get("jolts", []), 1)]
    names = {id(old): new_["id"] for old, new_ in zip(plan.get("jolts", []), jolts, strict=True)}
    sides, cameras = {}, {}
    for number, (piece, line) in enumerate(zip(pieces, new["pieces"], strict=True), 1):
        for key in ("view", "hand", "rumble"):
            line.pop(key, None)
        if not piece.take:
            continue
        # Which way a jolt throws the camera used to depend on its place among the jolts of the piece.
        thrown = {names[id(j)]: 1 if k % 2 else -1 for k, j in enumerate(polish.near(piece, plan.get("jolts", []), fps))}
        for name, side in thrown.items():
            sides.setdefault(name, side)
        one = {"from": piece.first, "frames": piece.frames, "view": [list(k) for k in piece.view]}
        one |= {"speed": piece.speed} if piece.speed != 1 else {}
        one |= {"hand": piece.hand, "seed": 100 + piece.start} if piece.hand else {}
        one |= {"rumble": piece.rumble} if piece.rumble else {}
        one |= {"count": piece.start} if piece.start else {}
        one |= {"jolts": thrown} if thrown else {}
        line["camera"] = _name(number, piece)
        cameras[line["camera"]] = one
    for jolt in jolts:
        jolt["side"] = sides.get(jolt["id"], 1)
    if jolts:
        new["jolts"] = jolts
    ordered = {}
    for key, value in new.items():  # the cameras stand in front of the pieces that name them
        ordered |= {"cameras": cameras} if key == "pieces" else {}
        ordered[key] = value
    return ordered


def _piece(plan: dict, number: int) -> dict:
    if type(number) is not int or not 1 <= number <= len(plan["pieces"]):
        raise media.ToolError(f"choose a piece from 1 to {len(plan['pieces'])}")
    return plan["pieces"][number - 1]


def _step(piece: dict, frames: int) -> int:
    """How many frames of the take pass in some frames of the film."""
    steps = frames * Fraction(str(piece.get("speed", 1)))
    if steps.denominator != 1:
        raise media.ToolError(f"at speed {piece['speed']} this cut falls between two frames of {piece['take']}. "
                              f"Move it by a multiple of {Fraction(str(piece['speed'])).denominator}")
    return int(steps)


def _length(piece: dict, count: int) -> None:
    if count < 1:
        raise media.ToolError("nothing would be left of the piece")
    if count < piece["frames"] and max(piece.get("fade", [0, 0])) > count:
        raise media.ToolError("the cut would fall into a fade")
    piece["frames"] = count


def _shift(piece: dict, frames: int) -> None:
    """Begin a piece later, or earlier for a negative number, with the rest of it where it was."""
    _length(piece, piece["frames"] - frames)
    if piece.get("take"):
        first = piece.get("from", 0) + _step(piece, frames)
        if first < 0:
            raise media.ToolError(f"{piece['take']} has no {-first} frames before its beginning")
        piece["from"] = first


def roll(plan: dict, cut: int, frames: int) -> dict:
    """Move the cut after piece `cut`. The film stays as long as it is, and all else where it is."""
    new = copy.deepcopy(plan)
    left, right = _piece(new, cut), _piece(new, cut + 1)
    _length(left, left["frames"] + frames)
    _shift(right, frames)
    return new


def longer(plan: dict, number: int, frames: int) -> dict:
    """Make a piece longer or shorter at its end. The film changes by as much, and all after it moves."""
    new = copy.deepcopy(plan)
    piece = _piece(new, number)
    _length(piece, piece["frames"] + frames)
    return new


def split(plan: dict, number: int, at: int) -> dict:
    """Cut a piece in two after `at` frames. Both keep its camera, and the film stays the same."""
    new = copy.deepcopy(plan)
    first = _piece(new, number)
    if not first.get("take") or not 0 < at < first["frames"]:
        raise media.ToolError("split a take, somewhere between its first and its last frame")
    if new["format"] != "previs-polish/2":
        raise media.ToolError("convert the plan first, or both halves get a camera of their own")
    mine = new["cameras"][first["camera"]]
    if mine.get("beyond") == "fit" and len(mine.get("view", [])) > 1:
        raise media.ToolError('each half would make the whole move: give the camera another "beyond" first')
    second = copy.deepcopy(first)
    rise, fall = first.get("fade", [0, 0])
    if rise > at or fall > first["frames"] - at:
        raise media.ToolError("the cut would fall into a fade")
    if rise or fall:
        first["fade"], second["fade"] = [rise, 0], [0, fall]
    _shift(second, at)
    first["frames"] = at
    if second.get("own") is not None:
        # Mix once across the entire take, even when this internal cut moves again.
        second["own"] = {"continue": True}
    new["pieces"].insert(number, second)
    return new


def again(plan: dict, number: int, name: str) -> dict:
    """Give one use of a take a camera of its own, the same as now, to be directed apart from the others."""
    new = copy.deepcopy(plan)
    piece = _piece(new, number)
    if new["format"] != "previs-polish/2" or "camera" not in piece:
        raise media.ToolError("only a take in a previs-polish/2 plan has a camera")
    if not name or name in new["cameras"]:
        raise media.ToolError(f'there is a camera "{name}" already')
    old = piece["camera"]
    # A new name would draw another path for the hand where none was written down.
    seed = camera.read_camera(old, new["cameras"][old]).seed
    new["cameras"][name] = {**copy.deepcopy(new["cameras"][old]), "seed": seed}
    overrides = new["cameras"][name].get("jolts", {})
    used = {j["id"] for j in new.get("jolts", [])}
    jolts = []
    for one in new.get("jolts", []):
        jolts.append(one)
        if one.get("camera") != old:
            continue
        label = f"{one['id']} {name}"
        identity, number = label, 2
        while identity in used:
            identity, number = f"{label} {number}", number + 1
        used.add(identity)
        # Preserve the order in which overlapping impulses are summed.
        jolts.append({**one, "id": identity, "camera": name})
        if one["id"] in overrides:
            overrides[identity] = overrides.pop(one["id"])
    if jolts:
        new["jolts"] = jolts
    piece["camera"] = name
    return new


def _relocated(plan: dict, source: Path, path: Path) -> dict:
    """Only fonts and file-based sound are relative to the plan. Takes have their own root."""
    here, there = source.parent.resolve(), path.parent.resolve()
    if here == there:
        return plan
    moved = copy.deepcopy(plan)
    attached = [p["own"] for p in moved["pieces"] if isinstance(p.get("own"), dict)]
    # Repeated shots may share their sound mapping, even after deepcopy.
    rebased = set()
    for rows, key in ((moved["pieces"], "font"), (moved.get("sound", []), "file"), (attached, "file")):
        if not isinstance(rows, list):
            raise media.ToolError("expected a list of pieces or sounds")
        for row in rows:
            if not isinstance(row, dict) or (key in row and not isinstance(row[key], str)):
                raise media.ToolError(f"expected a filename for {key}")
            if (id(row), key) not in rebased and row.get(key) and not Path(row[key]).is_absolute():
                asset = here / row[key]
                # Resolve parent links before '..', and preserve the filename itself, even a link.
                row[key] = os.path.relpath(asset.parent.resolve() / asset.name, there)
                rebased.add((id(row), key))
    return moved


def write(plan: dict, path: Path, *, fresh: bool = False, source: Path | None = None) -> None:
    """One line for each camera, piece, jolt and sound, as people write these files. Written whole or not at all."""
    if source is not None:
        plan = _relocated(plan, source, path)
    parts = []
    for key, value in plan.items():
        if key in ("pieces", "jolts", "sound") and value:
            lines = ",\n  ".join(json.dumps(one, ensure_ascii=False) for one in value)
            parts.append(f'"{key}": [\n  {lines}]')
        elif key == "cameras" and value:
            lines = ",\n  ".join(f"{json.dumps(name, ensure_ascii=False)}: {json.dumps(one, ensure_ascii=False)}"
                                 for name, one in value.items())
            parts.append(f'"{key}": {{\n  {lines}}}')
        else:
            parts.append(f"{json.dumps(key)}: {json.dumps(value, ensure_ascii=False)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent, prefix=".recut-") as folder:
        part = Path(folder) / path.name
        part.write_text("{" + ",\n ".join(parts) + "}\n", encoding="utf-8")
        polish.read_plan(part)  # a plan that cannot be read back is never handed out
        # A destination might itself be the only copy of a take, even when it ends in .json.
        # Library callers can revise an existing plan. Only an explicit in-place edit can do so on the CLI.
        try:
            prior = path.lstat()
        except FileNotFoundError:
            try:
                path.hardlink_to(part)  # Atomic publication without replacing a new arrival or a dangling link.
            except FileExistsError as error:
                raise media.ToolError(f"{path} exists: choose a new name") from error
        else:
            if fresh or not stat.S_ISREG(prior.st_mode) or prior.st_nlink != 1:
                raise media.ToolError(f"{path} exists: choose a new name")
            polish.read_plan(path)
            part.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    does = parser.add_subparsers(dest="what", required=True)
    one = does.add_parser("convert", help="give every shot a camera of its own, before the first trim")
    one.add_argument("plan", type=Path)
    one.add_argument("out", type=Path)
    for name, words, last in (("roll", "move the cut after a piece", int), ("longer", "make a piece longer", int),
                              ("split", "cut a piece in two", int), ("again", "a second camera", str)):
        one = does.add_parser(name, help=words)
        one.add_argument("plan", type=Path)
        one.add_argument("number", type=int, help="the piece, counted from 1")
        one.add_argument("value", type=last, help="frames, or the name of the new camera")
        one.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.what == "convert":
            write(convert(args.plan), args.out, fresh=True, source=args.plan)
        else:
            plan, _ = polish.read_plan(args.plan)
            change = {"roll": roll, "longer": longer, "split": split, "again": again}[args.what]
            write(change(plan, args.number, args.value), args.out, fresh=args.out.absolute() != args.plan.absolute(),
                  source=args.plan)
    except (OSError, media.ToolError) as error:
        print(f"recut: {error}", file=sys.stderr)
        return media.EXIT_ERROR
    print(args.out)
    return media.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
