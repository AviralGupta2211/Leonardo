"""Make an edit decision first. Package a new sequence only on request."""

import argparse
import hashlib
import json
import re
import stat
import time
from bisect import bisect_right
from itertools import pairwise
from pathlib import Path

from . import inputs, pictures, review, solve


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _hash(p):
    info = p.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected a single regular file")
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _read(path, expected=None):
    def unique(items):
        values = dict(items)
        _require(len(values) == len(items), "Duplicate JSON key")
        return values

    limit = 128_000_000 if expected is not None else 8_000_000
    _require(
        not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
        "Expected a short local JSON document",
    )
    data = path.read_bytes()
    if expected is not None:
        _require(hashlib.sha256(data).hexdigest() == expected, "Edit receipt changed")
    value = json.loads(data, object_pairs_hook=unique)
    _require(isinstance(value, dict), "Expected a JSON object")
    return value


def _ranges(plan, before, after):
    """Return inclusive spans. Split at every boundary in either edit."""
    frames = sorted({*before, *after, plan["frames"] + 1})
    return [
        [start, end - 1, left, right]
        for start, end in pairwise(frames)
        if (left := bisect_right(before, start)) != (right := bisect_right(after, start))
    ]


def _open_receipt(path, expected, sha, plan):
    obj = _read(path, expected)
    _require(
        obj.get("schema") == "leonardo-recut/1"
        and obj.get("source") == sha
        and obj.get("approved") == plan["cuts"],
        "Edit belongs to a different project",
    )
    starts = obj.get("starts")
    _require(
        isinstance(starts, list)
        and len(starts) == len(plan["shots"])
        and all(type(s) is int for s in starts)
        and starts[0] == 1,
        "Invalid prior edit",
    )
    for shot, a, b in zip(plan["shots"], starts, [*starts[1:], plan["frames"] + 1], strict=True):
        _require(shot["first"] <= a < b <= shot["last"] + 1, "Invalid prior handles")
    return obj


def _choose(root, plan, sha, hashes, args):
    if args.undo:
        _require(
            not (args.repair or args.allow or args.direction),
            "Undo uses the approved timeline. Remove other direction.",
        )
        path, key = args.undo
        previous = _open_receipt(Path(path), key, sha, plan)
        _require(previous.get("undo_of") is None, "Choose a revision to undo")
        prior = previous["starts"]
        return prior, plan["cuts"], {"undo_of": key}
    command = _read(args.direction) if args.direction else {}
    _require(not args.allow or args.repair, "--allow requires --repair")
    for i, a, b in args.allow:
        _require(
            1 <= i <= len(plan["shots"])
            and plan["shots"][i - 1]["first"] <= a <= b <= plan["shots"][i - 1]["last"],
            "Intentional hold outside handles",
        )
    findings = pictures.suspect(root, plan, expected=hashes) if args.repair else []
    banned = []
    for finding in findings:
        shot, frame = finding["shot"], finding["frame"]
        if not any(shot == i and a <= frame <= b for i, a, b in args.allow):
            banned.append([shot, frame, frame])
    starts = solve.solve(plan, command, banned)
    direction = {
        "direction": command,
        "repair": args.repair,
        "findings": findings,
        "allow": args.allow,
        "cue_offsets_samples": [
            [shot, (starts[shot - 1] - 1) * 2000 - sample]
            for shot, sample in command.get("cue", [])
        ],
    }
    return plan["cuts"], starts, direction


def _files(plan, root, hashes, record, *, saved=False):
    """Check the output inventory, immutable source spans and original PCM bytes."""
    expected = {"Pictures", "Mix.wav"}
    if record["review"] is not None:
        expected.add("Review.mp4")
    if saved:
        expected.add("Recut.json")
    _require({p.name for p in root.iterdir()} == expected, "Edit inventory changed")
    proof = record["pictures"]
    names = {f"{f:04}.png" for f in range(1, plan["frames"] + 1)}
    folder = root / "Pictures"
    _require(
        not folder.is_symlink() and set(proof) == names == {p.name for p in folder.iterdir()},
        "Picture inventory changed",
    )
    overlay = plan["title"]
    untouched = 0
    for f in range(1, plan["frames"] + 1):
        name = f"{f:04}.png"
        h = _hash(folder / name)
        _require(h == proof[name], "Picture changed")
        if not overlay or not overlay["first"] <= f <= overlay["last"]:
            i = bisect_right(record["starts"], f) - 1
            _require(h == hashes[plan["shots"][i]["folder"] + "/" + name], "Wrong source picture")
            untouched += 1
    _require(_hash(root / "Mix.wav") == hashes["Sound/Mix.wav"] == record["mix"], "Mix changed")
    if record["review"] is not None:
        _require(_hash(root / "Review.mp4") == record["review"], "Review changed")
        review.check(root / "Review.mp4", plan)
    return untouched


def _guarded(directory):
    _require(
        directory.is_dir() and not any(p.is_symlink() for p in (directory, *directory.parents)),
        "Expected a physical directory without links",
    )
    return directory.resolve(strict=True)


def _run(args):
    start = time.monotonic()
    root = _guarded(args.package.absolute())
    sha = args.sha256
    _require(re.fullmatch("[a-f0-9]{64}", sha), "Provide a trusted lowercase manifest SHA-256")
    plan, hashes = inputs.load(root, sha)
    stats = {"frames": plan["frames"], "samples_per_channel": plan["frames"] * 2000}
    if args.verify:
        _require(
            not (
                args.direction or args.repair or args.allow or args.out or args.review or args.undo
            ),
            "Verify takes no edit or export options",
        )
        output = _guarded(Path(args.verify[0]).absolute())
        key = args.verify[1]
        record = _open_receipt(output / "Recut.json", key, sha, plan)
        _require(
            record["changed"] == _ranges(plan, record["before"], record["starts"]),
            "Incorrect change map",
        )
        stats["plate_copies"] = _files(plan, output, hashes, record, saved=True)
        return stats | {"verified": key, "starts": record["starts"]}
    before, starts, info = _choose(root, plan, sha, hashes, args)
    changes = _ranges(plan, before, starts)
    record = {
        "schema": "leonardo-recut/1",
        "source": sha,
        "approved": plan["cuts"],
        "before": before,
        "starts": starts,
        "changed": changes,
        **info,
    }
    stats.update(
        starts=starts,
        changed=changes,
        changed_frames=sum(b - a + 1 for a, b, *_ in changes),
        finding_count=len(info.get("findings", [])),
        findings=info.get("findings", [])[:50],
        cue_offsets_samples=info.get("cue_offsets_samples", []),
    )
    if not args.out:
        _require(not args.review, "Specify --out to save a review movie")
        return stats | {"dry_run": True}
    output = args.out.absolute()
    parent = _guarded(output.parent)
    # Compare identities, including differently capitalized names on a Mac.
    for ancestor in (parent, *parent.parents):
        _require(not ancestor.samefile(root), "Write outside the source package")
        _require(
            not (
                (ancestor / "Recut.json").is_file()
                and (ancestor / "Pictures").is_dir()
                and (ancestor / "Mix.wav").is_file()
            ),
            "Write outside saved edits",
        )
    output = parent / output.name
    output.mkdir(mode=0o700)
    record["pictures"] = pictures.render(root, plan, starts, output / "Pictures", expected=hashes)
    sound = output / "Mix.wav"
    with sound.open("xb") as f:
        f.write(inputs.payload(root, "Sound/Mix.wav", hashes))
    record["mix"] = _hash(sound)
    record["review"] = _hash(review.encode(output, plan)) if args.review else None
    stats["plate_copies"] = _files(plan, output, hashes, record)
    _require(inputs.load(root, sha) == (plan, hashes), "Source changed during export")
    # A directory without this receipt is incomplete. Never replace an earlier export.
    receipt = output / "Recut.json"
    with receipt.open("x", encoding="utf8") as f:
        json.dump(record, f, separators=(",", ":"), sort_keys=True, allow_nan=False)
        f.write("\n")
    return stats | {"receipt": _hash(receipt), "seconds": round(time.monotonic() - start, 3)}


def run(args):
    try:
        result = _run(args)
    except (OSError, ImportError, RecursionError) as exc:
        raise ValueError(f"Edit failed. {exc}") from exc
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


class _Once(argparse.Action):
    """A second value could silently override direction or the expected receipt."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"{self.option_strings[0]} may be supplied only once")
        setattr(namespace, self.dest, values)


def add_command(commands):
    p = commands.add_parser(
        "recut", allow_abbrev=False, help="Find a legal edit across overlapping 24 fps shots"
    )
    p.add_argument("package", type=Path)
    p.add_argument("--sha256", action=_Once, required=True, help="Trusted SHA-256 of Manifest.json")
    p.add_argument(
        "--direction", action=_Once, type=Path, help="Timing constraints in a JSON document"
    )
    p.add_argument("--repair", action="store_true", help="Exclude black and exact repeated plates")
    p.add_argument(
        "--allow",
        nargs=3,
        type=int,
        action="append",
        default=[],
        metavar=("SHOT", "FIRST", "LAST"),
        help="Allow intentional black or held plates",
    )
    p.add_argument(
        "--out",
        action=_Once,
        type=Path,
        help="New directory for the edit. Omit to preview decisions",
    )
    p.add_argument("--review", action="store_true", help="Also export a 24 fps viewing copy")
    p.add_argument(
        "--undo",
        action=_Once,
        nargs=2,
        metavar=("RECEIPT", "SHA256"),
        help="Restore the approved cut",
    )
    p.add_argument(
        "--verify",
        action=_Once,
        nargs=2,
        metavar=("DIRECTORY", "SHA256"),
        help="Reopen a saved edit",
    )
    p.set_defaults(func=run)
