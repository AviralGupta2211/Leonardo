"""Offline, post-hoc completion of the #173 Hero stills at fixed 4096 spp.

python -m experiments.reference_uniform PARENT COMPLEMENT OUTPUT PAIR_FINAL_JSON FRESH_DEST

PARENT and OUTPUT are unchanged from reference_pair --escalation. COMPLEMENT holds
4096-SEED-SHOT batches for seeds 16001 and 18013, original frame 96 and edit frames 1,48.
The earlier selective panel stays separate. No rendering or reference selection.
"""

import argparse
import json
from hashlib import sha256
from itertools import islice
from pathlib import Path

from . import reference_iv as iv
from . import reference_pair as pair
from .duet import _bind
from .lathe_schema import require, unique

PRIOR = {"original": [1, 48], "edit": [96]}
COMPLEMENT = {"original": [96], "edit": [1, 48]}


def _inventory(root, batches):
    # Allow ordinary report and log files, but never ignore a malformed batch name.
    found = {
        p
        for p in root.iterdir()
        if p.is_dir()
        or p.is_symlink()
        or p.suffix.lower() == ".png"
        or (p.name[0].isdigit() and not p.suffix)
    }
    require(found == {case.folder for case in batches}, "Unexpected or missing batch directory")
    for case, frames in batches.items():
        require(case.folder.is_dir() and not case.folder.is_symlink(), "Invalid control directory")
        expected = {f"frame_{f:04d}.png" for f in frames}
        names = {p.name for p in case.folder.iterdir() if p.name.lower().startswith("frame")}
        require(names == expected, "Unexpected or missing frame name")


def _plan(parent, complement):
    for root in (parent, complement):
        require(root.is_dir() and not root.is_symlink(), "Invalid capture directory")
    require(not parent.samefile(complement), "Expected separate capture directories")
    retained = pair._batches(parent, PRIOR)
    extra = _bind(pair._batches, SEEDS={4096: pair.SEEDS[4096]})(complement, COMPLEMENT)
    _inventory(parent, retained)
    _inventory(complement, extra)
    return retained | extra, len(retained)


def _snapshot(output, batches):
    """Keep the single verification valid while #173 selects poses and both panels score."""
    design = output / "forge/hero/design"
    paths = [
        design / (shot + suffix)
        for shot in iv.SHOTS
        for suffix in (".blend", ".json", "-report.json", "-report.measured.json")
    ]
    for case, frames in batches.items():
        paths.append(case.folder)
        paths.extend(case.folder / name for name in ("job.json", "worker.json", "result.json"))
        paths.extend(case.folder / f"frame_{f:04d}.png" for f in frames)
    try:
        return [
            (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            for s in map(Path.stat, paths)
        ]
    except OSError:
        raise ValueError("Missing or unreadable audit input") from None


def _verify(parent, output, batches):
    """Share one verifier's inode and worker identity sets across both directories."""
    keys = [
        (case.level, case.shot, frame, case.seed)
        for case, frames in batches.items()
        for frame in frames
    ]
    require(len(keys) == len(set(keys)), "Duplicate scheduled frame")
    verify = _bind(pair._verify, _batches=lambda *_: batches)
    sources, runs, images = verify(parent, output, PRIOR)
    require(list(images) == keys and len(runs) == len(batches), "Wrong frame inventory or order")
    for case, run in zip(batches, runs, strict=True):
        require(
            (run["samples"], run["shot"], run["seed"]) == case[:3]
            and [w["frame"] for w in run["writes"]] == list(batches[case]),
            "Wrong batch order or frame sequence",
        )
    return sources, runs, images


def _replay(parent, output, sources, runs, images):
    """Run #173's complete selection and scoring logic on the verified retained batches."""

    def retained(_parent, _output, required=None):
        if required is None:
            subset = [run for run in runs if run["samples"] != 4096]
        else:
            require(required == PRIOR, "Different #173 escalation selection")
            subset = runs
        # _verify checked that the image dictionary follows batch and frame order.
        count = sum(len(r["writes"]) for r in subset)
        return sources, subset, dict(islice(images.items(), count))

    replay = _bind(pair.audit, _verify=retained)
    prior = replay(parent, output, escalation=True)
    require(prior["escalation"]["spatial_passed"] is True, "Expected passing #173 subset")
    return prior


def _complete(images, runs, prior, complement):
    """Pool the exact six scored poses in shot/frame order without re-scoring the old three."""
    poses = {(p["shot"], p["frame"]): p for panel in (prior, complement) for p in panel["poses"]}
    full = {shot: list(pair.FRAMES[2048]) for shot in iv.SHOTS}
    require(poses.keys() == {(s, f) for s, frames in full.items() for f in frames}, "Wrong poses")

    def scored(_images, shot, frame, _level):
        return poses[shot, frame]

    # In Python 3.11 _pose is a name in the comprehension, outside _bind's co_names check.
    # Set it only in the fresh function's private namespace.
    panel = _bind(pair._panel)
    panel.__globals__["_pose"] = scored
    return panel(images, runs, 4096, full)


def _check_frames(images):
    """Different inodes and PNG metadata can disguise a substituted render."""
    seen = set()
    for (level, _, _, _), (path, pin) in images.items():
        with iv.pinned(path, pin, size=iv.SIZE) as image:
            digest = sha256(image.tobytes()).digest()
        require(level != 4096 or digest not in seen, "Reused decoded 4096 frame")
        seen.add(digest)


def audit(parent: Path, complement: Path, output: Path, pair_final: Path) -> dict:
    require(not iv.ImageFile.LOAD_TRUNCATED_IMAGES, "Disable truncated image loading")
    require(pair_final.is_file() and not pair_final.is_symlink(), "Invalid #173 report")
    raw = pair_final.read_bytes()
    expected = json.loads(raw, object_pairs_hook=unique)
    batches, split = _plan(parent, complement)
    snapshot = _snapshot(output, batches)
    sources, runs, images = _verify(parent, output, batches)
    prior = _replay(parent, output, sources, runs[:split], images)
    iv.witness_runs._match(expected, prior, "#173 final report")
    coverage = {shot: list(frames) for shot, frames in COMPLEMENT.items()}
    added = pair._panel(images, runs[split:], 4096, coverage)
    uniform = _complete(images, runs, prior["escalation"], added)
    _check_frames(images)
    require(_plan(parent, complement) == (batches, split), "Changed batch inventory")
    require(_snapshot(output, batches) == snapshot, "Changed inputs during scoring")
    require(pair_final.read_bytes() == raw, "Changed #173 report")
    return {
        **prior,
        "schema": "reference-uniform/1",
        "scope": "Post-hoc completion of six Hero stills at 4096 spp. No delivery verdict.",
        "pair_final_sha256": sha256(raw).hexdigest(),
        "runs": runs,
        "complement": added,
        "uniform": uniform,
        "limits": [
            *prior["limits"],
            "Escalation is the unchanged #173 subset. Complement covers the other three views.",
            "Uniform includes both sets of 4096 batches once. Their summed times may overlap.",
            "This post-hoc panel cannot qualify references, temporal behavior or speed.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for name in ("parent", "complement", "output", "pair_final_json", "fresh_dest"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(argv)
    dest = args.fresh_dest
    require(not dest.exists() and not dest.is_symlink(), "Choose a fresh report name")
    report = audit(args.parent, args.complement, args.output, args.pair_final_json)
    data = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    with dest.open("x", encoding="utf-8") as stream:
        stream.write(data + "\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        # Filesystem exceptions and the inherited timing check can include private paths.
        message = str(exc) if isinstance(exc, ValueError) else ""
        if not message or "/" in message or "\\" in message:
            message = "Check the capture files, receipts and destination"
        raise SystemExit(f"Reference audit failed. {message}") from None
