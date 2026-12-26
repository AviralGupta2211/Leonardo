"""Portable block records from the verified full-depth ladder and two control pairs."""

from itertools import product
from pathlib import Path

from . import continuation_ladder as ladder
from . import continuation_quality as quality
from . import continuation_score as scoring
from .allocation_bound import rank
from .halo_run import digest
from .lathe_schema import require
from .quota_record import pinned

ARMS = ("full4", "full8", "full16")
PILOT = {37: 271, 271: 37}


def _captures(study, output):
    """Strip raw receipts and bind each selected frame to its canonical batch."""
    records, cells = ladder._index(study, output / "finish")
    receipts = {}
    for record in records:
        if record["arm"] in ARMS:
            key = record["arm"], record["run_id"]
            require(key not in receipts, "Duplicate allocation receipt")
            receipts[key] = record["sha256"]

    runs, images = [], {}
    for arm, shot, seed in product(ARMS, ladder.SHOTS, ladder.SEEDS):
        tag = f"{seed}-{shot}-full" if arm == "full4" else f"ladder-{seed}-{shot}-{arm}"
        require((arm, tag) in receipts, "Missing allocation receipt")
        runs.append({"run_id": tag, "arm": arm, "sha256": receipts.pop((arm, tag))})
        for frame in ladder.FRAMES:
            # Frame 48 is at a different offset in the original nine-frame batches.
            batch, write = cells[arm, shot, seed, frame]
            require(batch == tag and write["frame"] == frame, "Mismatched allocation frame")
            path = study / tag / f"frame_{frame:04d}.png"
            images[shot, frame, seed, arm] = path, write["sha256"]
    require(not receipts, "Unexpected allocation receipt")
    return runs, images


def _pose(images, shot, frame, seed):
    other = PILOT[seed]
    path, pin = images[shot, frame, other, "full4"]
    luma = pinned(path, pin, size=scoring.SIZE).convert("L").tobytes()
    return {
        "shot": shot,
        "frame": frame,
        "seed": seed,
        "pilot_seed": other,
        "order": list(rank(luma, *scoring.SIZE)),
        "candidate_sha256": [images[shot, frame, seed, arm][1] for arm in ARMS],
        "pilot_sha256": pin,
        "panels": {},
    }


def _panel(poses, images, shot, frame, level, pair):
    """Require a single control comparison and dispute grid across both seeds and all arms."""
    paths, pins = zip(*pair, strict=True)
    require(len(paths) == 2 and tuple(map(digest, paths)) == pins, "Changed control pair")
    expected = None
    for seed in ladder.SEEDS:
        failures = []
        for arm in ARMS:
            path, pin = images[shot, frame, seed, arm]
            comparison = quality.compare(path, *paths)
            require(digest(path) == pin, "Changed allocation candidate")
            _, failed, disputed, control = scoring._probe(frame, seed, pin, comparison)
            if expected is None:
                # Match reference_pair's hold on identical decoded high-sample controls.
                if level == "2048":
                    require(control["noise_floor"] > 0, "Identical decoded 2048 controls")
                expected = disputed, control
            require((disputed, control) == expected, "Inconsistent allocation controls")
            failures.append(sorted(failed))
        poses[shot, frame, seed]["panels"][level] = {
            "controls": list(pins),
            "disputed": sorted(disputed),
            "failures": failures,
        }
    require(tuple(map(digest, paths)) == pins, "Controls changed during scoring")


def collect(study: Path, output: Path, refs: Path) -> dict:
    """Return one row per shot, frame and seed. Within each row, levels are 4, 8 and 16 spp."""
    from . import reference_pair

    runs, images = _captures(study, output)
    # Freeze all pilot orders before looking at either reference panel or any failures.
    poses = {key: _pose(images, *key) for key in product(ladder.SHOTS, ladder.FRAMES, ladder.SEEDS)}
    verified = reference_pair._verify(refs, output)[2]
    for shot, frame in product(ladder.SHOTS, ladder.FRAMES):
        low = [(p, digest(p)) for p in quality.references(output, shot, frame)]
        high = [verified[2048, shot, frame, s] for s in reference_pair.SEEDS[2048]]
        _panel(poses, images, shot, frame, "64", low)
        _panel(poses, images, shot, frame, "2048", high)

    for run in runs:
        path = study / run["run_id"] / "result.json"
        require(digest(path) == run["sha256"], "Allocation receipt changed")
    return {"runs": runs, "poses": list(poses.values())}
