"""Mock captures only. Exercise the actual ladder index, gate and block validators."""

import json
from hashlib import sha256
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments import allocation_inputs as inputs
from experiments import reference_pair

STUDY, OUTPUT, REFS = (Path(f"private-{name}") for name in ("study", "output", "refs"))
SHOTS = ("original", "edit")
FRAMES = (1, 48, 96)
SEEDS = (37, 271)
ARMS = ("full4", "full8", "full16")
VIEWS = list(product(SHOTS, FRAMES, SEEDS))


def pin(path):
    return sha256(str(path).encode()).hexdigest()


def batch(arm, shot, seed):
    return f"{seed}-{shot}-full" if arm == "full4" else f"ladder-{seed}-{shot}-{arm}"


def frame_path(arm, shot, frame, seed):
    return STUDY / batch(arm, shot, seed) / f"frame_{frame:04d}.png"


def controls(level, shot, frame):
    root, seeds = (OUTPUT, (101, 211)) if level == 64 else (REFS, (12011, 14009))
    return tuple(root / f"{level}-{s}-{shot}" / f"frame_{frame:04d}.png" for s in seeds)


def spatial(frame, bad):
    row = {
        "frame": frame,
        "luma_mae": 0.01,
        "rgb_mae": 0.02,
        "max_tile_mae": 0.03,
        "temporal_mae": None,
        "ssim": 0.98,
        "min_block_ssim": 0.8 if bad else 0.95,
        "peak_rgb8": 42,
        "metadata": "private-detail",
    }
    inputs.quality._gates(row)
    return row


def report(frame, level, arm, index):
    # Only the low panel has disputed cells. One also fails both comparisons and must
    # stay out of the repair grid. The last cell in the first arm is just 16x8.
    disputed = [[32, 16, 48, 32], [0, 0, 16, 16]] if level == 64 else []
    x = (index + (20 if level == 64 else 40)) * 16
    failed = {
        "full4": [[1904, 1072, 1920, 1080], [x, 0, x + 16, 16]],
        "full8": [],
        "full16": [[x + 16, 0, x + 32, 16]],
    }[arm]
    both = len(failed) + int(bool(disputed))
    return {
        "a": spatial(frame, True),
        "b": spatial(frame, bool(both)),
        "ab": spatial(frame, bool(disputed)),
        "references_qualified": not disputed,
        "protocol_passed": None,
        "speed_credit": False,
        "missing_references": [],
        "thresholds": dict(inputs.scoring.LIMITS),
        "blocks": 8160,
        "failures_xa": both + 1,
        "failures_xb": both,
        "failures_ab": len(disputed),
        "failures_both": both,
        "failures_both_with_agreement": len(failed),
        "recurrent": len(failed),
        "recurrent_xyxy": failed,
        "disagreement_xyxy": disputed,
        "worst_recurrent_xyxy": failed[0] if failed else None,
        "worst_recurrent_ssim": 0.8 if failed else None,
        "noise_floor": 0.0001,
        "signed_mse": 0.0009,
        "mse_xa": 0.001,
        "mse_xb": 0.001,
        "raw": "private-comparison",
    }


@pytest.fixture
def frozen(monkeypatch):
    calls, pilots, files, changed = [], [], {}, set()

    def receipts(study, finish):
        assert (study, finish) == (STUDY, OUTPUT / "finish")
        # The returned order must not follow capture order or include deep arms.
        for arm, shot, seed in reversed(list(product(inputs.ladder.CONDITIONS, SHOTS, SEEDS))):
            policy, samples = inputs.ladder.CONDITIONS[arm]
            frames = inputs.scoring.FRAMES if arm == "full4" else FRAMES
            writes = []
            for frame in frames:
                path = frame_path(arm, shot, frame, seed)
                files[path] = (arm, shot, frame, seed)
                writes.append(
                    {"frame": frame, "sha256": pin(path), "worker": {"device": "private"}}
                )
            yield (
                arm,
                batch(arm, shot, seed),
                {
                    "policy": policy,
                    "name": shot,
                    "seed": seed,
                    "samples": samples,
                    "mode": 2 if policy == "full" else 3,
                    "capture": False,
                    "profile": 2,
                    "frames": frames,
                    "writes": writes,
                    "log": "private-log",
                },
            )

    def pinned(path, expected, size):
        arm, *view = files[path]
        assert arm == "full4" and size == (1920, 1080) and pin(path) == expected

        def convert(mode):
            assert mode == "L"
            return SimpleNamespace(tobytes=lambda: bytes([VIEWS.index(tuple(view))]))

        return SimpleNamespace(convert=convert)

    def rank(luma, width, height):
        assert type(luma) is bytes and (width, height) == (1920, 1080)
        assert not calls
        pilots.append(luma[0])
        return tuple(range(luma[0], 8160)) + tuple(range(luma[0]))

    high = {
        (2048, shot, frame, seed): (path, pin(path))
        for shot, frame in product(SHOTS, FRAMES)
        for seed, path in zip((12011, 14009), controls(2048, shot, frame), strict=True)
    }

    def verify(refs, output):
        assert (refs, output) == (REFS, OUTPUT) and len(pilots) == 12
        return "private-design", "private-runs", high

    def references(output, shot, frame):
        assert output == OUTPUT and len(pilots) == 12
        return controls(64, shot, frame)

    def compare(path, a, b):
        arm, shot, frame, seed = files[path]
        level = 64 if a.parent.parent == OUTPUT else 2048
        assert (a, b) == controls(level, shot, frame)
        calls.append((shot, frame, level, seed, arm))
        return report(frame, level, arm, VIEWS.index((shot, frame, seed)))

    monkeypatch.setattr(inputs.ladder, "_receipts", receipts)
    monkeypatch.setattr(inputs.ladder, "digest", pin)
    monkeypatch.setattr(inputs, "digest", lambda p: "0" * 64 if p in changed else pin(p))
    monkeypatch.setattr(inputs, "pinned", pinned)
    monkeypatch.setattr(inputs, "rank", rank)
    monkeypatch.setattr(reference_pair, "_verify", verify)
    monkeypatch.setattr(inputs.quality, "references", references)
    monkeypatch.setattr(inputs.quality, "compare", compare)
    return SimpleNamespace(calls=calls, pilots=pilots, high=high, changed=changed)


def test_portable_capture_grid_and_cross_seed_pilots(frozen):
    data = inputs.collect(STUDY, OUTPUT, REFS)
    assert frozen.pilots == [i ^ 1 for i in range(12)]
    assert frozen.calls == list(product(SHOTS, FRAMES, (64, 2048), SEEDS, ARMS))
    assert set(data) == {"runs", "poses"}
    assert data["runs"] == [
        {"arm": arm, "run_id": tag, "sha256": pin(STUDY / tag / "result.json")}
        for arm, shot, seed in product(ARMS, SHOTS, SEEDS)
        for tag in [batch(arm, shot, seed)]
    ]
    assert "private" not in json.dumps(data, allow_nan=False)
    for i, (row, (shot, frame, seed)) in enumerate(zip(data["poses"], VIEWS, strict=True)):
        other = 271 if seed == 37 else 37
        assert row == {
            "shot": shot,
            "frame": frame,
            "seed": seed,
            "pilot_seed": other,
            "candidate_sha256": [pin(frame_path(a, shot, frame, seed)) for a in ARMS],
            "pilot_sha256": pin(frame_path("full4", shot, frame, other)),
            "order": list(range(i ^ 1, 8160)) + list(range(i ^ 1)),
            "panels": {
                str(level): {
                    "controls": list(map(pin, controls(level, shot, frame))),
                    "disputed": [0, 122] if level == 64 else [],
                    "failures": [[i + offset, 8159], [], [i + offset + 1]],
                }
                for level, offset in ((64, 20), (2048, 40))
            },
        }


@pytest.mark.parametrize(
    "fault,message",
    [
        ("threshold", "Invalid diagnostic"),
        ("missing", "Invalid diagnostic"),
        ("gate", "Mismatched gate"),
        ("off_grid", "Off-grid"),
        ("overlap", "Inconsistent recurrent"),
        ("mask", "Inconsistent allocation controls"),
        ("metrics", "Inconsistent allocation controls"),
        ("identical", "Identical decoded 2048"),
    ],
)
def test_reject_mixed_or_invalid_comparisons(frozen, monkeypatch, fault, message):
    compare = inputs.quality.compare

    def corrupt(*paths):
        row = compare(*paths)
        # Change the second seed while keeping the first seed's controls valid.
        if frozen.calls[-1] == ("original", 1, 64, 271, "full4"):
            if fault == "threshold":
                row["thresholds"]["min_block_ssim"] = 0.9
            if fault == "missing":
                row["missing_references"] = ["a"]
            if fault == "gate":
                row["a"]["gates"]["min_block_ssim"] = True
            if fault == "off_grid":
                row["recurrent_xyxy"][0][-1] = 1088
            if fault == "overlap":
                row["recurrent_xyxy"][1] = row["disagreement_xyxy"][0]
            if fault == "mask":
                row["disagreement_xyxy"][0] = [16, 0, 32, 16]
            if fault == "metrics":
                row["ab"]["ssim"] = 0.99
        if fault == "identical" and frozen.calls[-1][2] == 2048:
            row["noise_floor"] = 0
        return row

    monkeypatch.setattr(inputs.quality, "compare", corrupt)
    with pytest.raises(ValueError, match=message):
        inputs.collect(STUDY, OUTPUT, REFS)


@pytest.mark.parametrize(
    "asset,message",
    [
        ("candidate", "Changed allocation candidate"),
        ("control", "Controls changed"),
        ("receipt", "Allocation receipt changed"),
    ],
)
def test_recheck_pins_after_use(frozen, monkeypatch, asset, message):
    compare = inputs.quality.compare

    def changed(path, a, b):
        row = compare(path, a, b)
        frozen.changed.add(
            {"candidate": path, "control": b, "receipt": path.parent / "result.json"}[asset]
        )
        return row

    monkeypatch.setattr(inputs.quality, "compare", changed)
    with pytest.raises(ValueError, match=message):
        inputs.collect(STUDY, OUTPUT, REFS)


def test_2048_uses_the_verified_digest(frozen):
    key = (2048, "original", 1, 14009)
    frozen.high[key] = (frozen.high[key][0], "0" * 64)
    with pytest.raises(ValueError, match="Changed control pair"):
        inputs.collect(STUDY, OUTPUT, REFS)
    assert all(level == 64 for _, _, level, *_ in frozen.calls)


def test_reject_misbound_batches_before_reading_pilots(frozen, monkeypatch):
    index = inputs.ladder._index

    def misbound(*args):
        runs, cells = index(*args)
        key = ("full4", "original", 37, 48)
        cells[key] = ("private-wrong-path", cells[key][1])
        return runs, cells

    monkeypatch.setattr(inputs.ladder, "_index", misbound)
    with pytest.raises(ValueError, match="Mismatched allocation frame"):
        inputs.collect(STUDY, OUTPUT, REFS)
    assert not frozen.pilots and not frozen.calls
