"""Synthetic public block replay. No captures or archived measurements are needed."""

import json
from hashlib import sha256
from itertools import product

import pytest

from experiments import allocation_bound_report as study

SHOTS = ("original", "edit")
FRAMES = (1, 48, 96)
SEEDS = (37, 271)
LEVELS = (4, 8, 16)
ORDER = [2, 3, 5, 6, 4, 1, 0, 7]
PIXELS = (256,) * 4 + (128,) * 4


def pin(*key):
    return sha256(repr(key).encode()).hexdigest()


def blocks():
    runs = []
    for n, shot, seed in product(LEVELS, SHOTS, SEEDS):
        tag = f"{seed}-{shot}-full" if n == 4 else f"ladder-{seed}-{shot}-full{n}"
        runs.append({"run_id": tag, "arm": f"full{n}", "sha256": pin(tag)})

    poses = []
    for shot, frame, seed in product(SHOTS, FRAMES, SEEDS):
        other = 271 if seed == 37 else 37
        if seed == 37:
            low = [[0, 1, 2, 4, 6], [0, 2, 3, 6], [0, 1, 3, 5, 6]]
            high = [[0, 1, 2, 3, 4, 5], [0, 1, 2, 3, 6], [5, 6]]
        else:
            low = [[0, 4], [0, 4], [0, 4]]
            high = [[], [3], [5, 7]]
        poses.append(
            {
                "shot": shot,
                "frame": frame,
                "seed": seed,
                "pilot_seed": other,
                "order": ORDER.copy() if seed == 37 else ORDER[::-1],
                "candidate_sha256": [pin(shot, frame, seed, n) for n in LEVELS],
                "pilot_sha256": pin(shot, frame, other, 4),
                "panels": {
                    "64": {
                        "controls": [pin(shot, frame, s) for s in (101, 211)],
                        "disputed": [7],
                        "failures": low,
                    },
                    "2048": {
                        "controls": [pin(shot, frame, s) for s in (12011, 14009)],
                        "disputed": [],
                        "failures": high,
                    },
                },
            }
        )
    return {"runs": runs, "poses": poses}


@pytest.fixture
def doc(monkeypatch):
    monkeypatch.setattr(study, "SIZE", (64, 24))
    monkeypatch.setattr(study, "PIXELS", PIXELS)
    monkeypatch.setattr(study, "SHUFFLE", tuple(i for i in study.SHUFFLE if i < len(PIXELS)))
    monkeypatch.setattr(study.source, "collect", lambda *args: pytest.fail("Unexpected capture"))
    return blocks()


def test_production_grid_and_data_free_shuffle():
    assert study.SIZE == (1920, 1080) and study.SIDE == 16
    assert study.PIXELS == (256,) * (120 * 67) + (128,) * 120
    expected = sorted(range(8160), key=lambda i: sha256(f"185/{i}".encode()).digest())
    assert study.SHUFFLE == tuple(expected)


def test_canonical_capture_and_public_replay(doc, tmp_path, monkeypatch):
    captures = [tmp_path / k for k in ("study", "output", "refs")]
    first, second = tmp_path / "first", tmp_path / "second"
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode() + b"\n"

    def collect(*args):
        assert list(args) == captures
        return doc

    with monkeypatch.context() as patch:
        patch.setattr(study.source, "collect", collect)
        study.main([str(first), "--captures", *map(str, captures)])

    # Reformat and reorder the input to check canonical identity independent of storage.
    public = tmp_path / "public.json"
    public.write_text(json.dumps(doc, indent=2))
    study.main([str(second), "--blocks", str(public)])
    for name in ("blocks.json", "bound.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    assert (first / "blocks.json").read_bytes() == canonical
    result = json.loads((second / "bound.json").read_bytes())
    assert result["inputs_sha256"] == sha256(canonical).hexdigest()
    assert result["schema"] == "allocation-bound/1"
    assert result["primary_levels"] == [4, 8, 16]
    assert result["size"] == [64, 24] and result["block_side"] == 16
    assert result["blocks_per_view"] == 8 and result["pixels_per_view"] == 1536
    assert result["speed_credit"] is False and result["temporal_qualified"] is False
    assert result["protocol_passed"] is None
    assert str(tmp_path) not in json.dumps(result)


@pytest.mark.parametrize("args", [[], ["--blocks", "x", "--captures", "a", "b", "c"]])
def test_cli_requires_exactly_one_source(doc, tmp_path, args):
    dest = tmp_path / "new"
    with pytest.raises(SystemExit) as error:
        study.main([str(dest), *args])
    assert error.value.code == 2 and not dest.exists()


@pytest.mark.parametrize("kind", ["existing", "dangling"])
def test_cli_refuses_used_destinations_before_collection(doc, tmp_path, kind):
    dest = tmp_path / "taken"
    if kind == "existing":
        dest.mkdir()
        (dest / "blocks.json").write_bytes(b"keep")
    else:
        dest.symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError, match="fresh"):
        study.main([str(dest), "--captures", "a", "b", "c"])
    if kind == "existing":
        assert (dest / "blocks.json").read_bytes() == b"keep"
        assert not (dest / "bound.json").exists()
    else:
        assert dest.is_symlink() and not dest.exists()


def test_reject_duplicate_json_keys_before_writing(doc, tmp_path):
    src, dest = tmp_path / "public.json", tmp_path / "result"
    src.write_text('{"runs":[],' + json.dumps(doc)[1:])
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        study.main([str(dest), "--blocks", str(src)])
    assert not dest.exists()


def test_every_schedule_identity_and_charge_for_both_panels(doc):
    # The forward order buys two full cells. Reversing it buys 7 and 0, skips 1
    # and buys 4. Cell 7 is disputed at cap 64 but still costs its 128 pixels.
    forward = (4, 4, 16, 16, 4, 4, 4, 4)
    reverse = (16, 4, 4, 4, 16, 4, 4, 16)
    random = (4, 4, 4, 16, 16, 16, 4, 4)
    base = (4,) * 8
    results = study.report(doc)
    assert set(results["poses"]) == {"64", "2048"}
    for level, poses in results["poses"].items():
        expected = product(SHOTS, FRAMES, SEEDS)
        for pose, (shot, frame, seed) in zip(poses, expected, strict=True):
            assert (pose["shot"], pose["frame"], pose["seed"]) == (shot, frame, seed)
            assert pose["pilot_seed"] == (271 if seed == 37 else 37)
            plans = {
                "uniform4": base,
                "uniform8": (8,) * 8,
                "uniform16": (16,) * 8,
                "oracle4": base,
                "oracle8": base,
                "oracle16": base,
                "detail": forward if seed == 37 else reverse,
                "inverted": reverse if seed == 37 else forward,
                "random": random,
            }
            if seed == 37 and level == "64":
                plans["oracle8"] = plans["oracle16"] = (4, 8, 16, 4, 8, 4, 4, 4)
            if seed == 37 and level == "2048":
                # Two cheap 8 spp fixes leave room for just one of four equal 16 spp fixes.
                plans["oracle8"] = (16, 4, 4, 4, 8, 8, 4, 4)
                plans["oracle16"] = (16, 16, 16, 16, 8, 8, 4, 4)
            scores = pose["scores"]
            assert scores.keys() == plans.keys()
            for name, plan in plans.items():
                row = scores[name]
                primaries = 256 * sum(plan[:4]) + 128 * sum(plan[4:])
                pilot = 6144 if name in ("detail", "inverted") else 0
                assert row["schedule_sha256"] == sha256(bytes(plan)).hexdigest()
                assert row["blocks"] == [plan.count(n) for n in LEVELS]
                assert row["primaries"] == primaries and row["pilot"] == pilot
                assert row["total"] == primaries + pilot


def test_oracle_bounds_and_introduced_failures(doc):
    result = study.report(doc)
    for poses in result["poses"].values():
        for pose in poses:
            scores = pose["scores"]
            assert scores["uniform4"] == scores["oracle4"]
            for n in LEVELS:
                best = scores[f"oracle{n}"]
                assert best["primaries"] <= n * 1536
                assert best["recurrent"] <= scores[f"uniform{n}"]["recurrent"]
                assert best["introduced"] == 0
            assert scores["oracle16"]["recurrent"] == len(pose["persistent"])
            for name in ("detail", "random", "inverted"):
                assert scores["oracle8"]["recurrent"] <= scores[name]["recurrent"]
    low, high = (result["poses"][key][0] for key in ("64", "2048"))
    assert low["persistent"] == [0, 6] and low["excluded"] == 1
    assert high["persistent"] == [] and high["excluded"] == 0
    assert low["regressions_8_to_16"] == 2 and low["cleared_8_to_16"] == 1
    assert high["scores"]["oracle8"]["recurrent"] == 3
    assert high["scores"]["oracle16"]["recurrent"] == 0
    # Detail achieves the same count as 4 spp, but trades one repair for a new failure.
    fields = ("recurrent", "repaired", "introduced")
    assert {k: tuple(r[f] for f in fields) for k, r in low["scores"].items()} == {
        "uniform4": (5, 0, 0),
        "uniform8": (4, 2, 1),
        "uniform16": (5, 2, 2),
        "oracle4": (5, 0, 0),
        "oracle8": (2, 3, 0),
        "oracle16": (2, 3, 0),
        "detail": (5, 1, 1),
        "inverted": (4, 1, 0),
        "random": (6, 1, 2),
    }


def test_summary_counts_paired_locations_once_and_pilots_per_target(doc):
    summary = study.report(doc)["summary"]
    low, high = summary["64"], summary["2048"]
    assert low["pose_intersections"] == [
        {"shot": shot, "frame": frame, "both_seeds": 1} for shot, frame in product(SHOTS, FRAMES)
    ]
    assert low["persistent_both"] == low["excluded_per_pose"] == 6
    assert high["persistent_both"] == high["excluded_per_pose"] == 0
    assert low["regressions_8_to_16"] == 12 and low["cleared_8_to_16"] == 6
    assert high["regressions_8_to_16"] == 18 and high["cleared_8_to_16"] == 30
    assert low["scores"]["oracle8"] == {
        "recurrent": 24,
        "repaired": 18,
        "introduced": 0,
        "primaries": 101376,
        "pilot": 0,
        "total": 101376,
        "blocks": [78, 12, 6],
        "effective_spp": 5.5,
        "charged_spp": 5.5,
        "beats_uniform8": 6,
    }
    for panel in (low, high):
        for name in ("detail", "inverted", "random"):
            row = panel["scores"][name]
            assert row["effective_spp"] == 8
            assert row["charged_spp"] == (8 if name == "random" else 12)
            assert row["pilot"] == (0 if name == "random" else 12 * 6144)


def test_blind_schedules_follow_only_the_order_for_the_target(doc):
    before = study.report(doc)
    doc["poses"][2]["panels"]["64"]["failures"] = [[], [], []]
    changed = study.report(doc)
    assert changed["inputs_sha256"] != before["inputs_sha256"]
    assert changed["poses"]["2048"] == before["poses"]["2048"]
    assert changed["summary"]["64"]["persistent_both"] == 5
    assert changed["summary"]["64"]["pose_intersections"][1]["both_seeds"] == 0
    old, new = (r["poses"]["64"][2]["scores"] for r in (before, changed))
    assert old["oracle8"]["schedule_sha256"] != new["oracle8"]["schedule_sha256"]
    for name in ("detail", "inverted", "random"):
        assert old[name]["schedule_sha256"] == new[name]["schedule_sha256"]

    doc["poses"][2]["order"].reverse()
    flipped = study.report(doc)
    for level in ("64", "2048"):
        for i, pose in enumerate(flipped["poses"][level]):
            original = changed["poses"][level][i]
            if i != 2:
                assert pose == original
                continue
            expected = original["scores"].copy()
            expected["detail"], expected["inverted"] = expected["inverted"], expected["detail"]
            assert pose["scores"] == expected


@pytest.mark.parametrize(
    "field,bad",
    [
        ("shot", "edit"),
        ("frame", 48),
        ("seed", 271),
        ("pilot_seed", 37),
        ("pilot_sha256", pin("original", 1, 37, 4)),
        ("candidate_sha256", [pin("original", 1, 37, 4), pin(2), pin(2)]),
        ("candidate_sha256", [pin("original", 1, 37, 4), pin(2), "x" * 64]),
        ("order", [0, 1, 2, 3, 4, 5, 6, 6]),
        ("order", [False, 1, 2, 3, 4, 5, 6, 7]),
        ("panels", {}),
    ],
)
def test_public_replay_rejects_corrupt_targets_before_publication(doc, tmp_path, field, bad):
    doc["poses"][0][field] = bad
    path, dest = tmp_path / "corrupt.json", tmp_path / "result"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        study.main([str(dest), "--blocks", str(path)])
    assert not dest.exists()


@pytest.mark.parametrize("ids", [[-1], [8], [True], [0.0], [2, 1], [2, 2], [7]])
def test_reject_invalid_or_disputed_raster_ids(doc, ids):
    doc["poses"][0]["panels"]["64"]["failures"][2] = ids
    with pytest.raises(ValueError, match="block"):
        study.report(doc)


@pytest.mark.parametrize("fault", ["reused", "candidate", "swapped", "mask", "missing"])
def test_control_pairs_are_independent_and_matched_between_seeds(doc, fault):
    first, second = (p["panels"] for p in doc["poses"][:2])
    if fault == "reused":
        for panels in (first, second):
            panels["64"]["controls"][1] = panels["2048"]["controls"][0]
    elif fault == "candidate":
        for panels in (first, second):
            panels["64"]["controls"][1] = doc["poses"][1]["candidate_sha256"][2]
    elif fault == "swapped":
        second["64"]["controls"].reverse()
    elif fault == "mask":
        second["64"]["disputed"] = []
    else:
        first["2048"]["failures"].pop()
    with pytest.raises(ValueError):
        study.report(doc)


@pytest.mark.parametrize("fault", ["extra", "duplicate", "wrong_arm", "absent", "short"])
def test_closed_inventory(doc, fault):
    if fault == "extra":
        doc["private"] = "unexpected"
    elif fault == "duplicate":
        doc["runs"][1]["sha256"] = doc["runs"][0]["sha256"]
    elif fault == "wrong_arm":
        doc["runs"][1]["arm"] = "deep4"
    elif fault == "absent":
        doc["runs"].pop()
    else:
        doc["poses"].pop()
    with pytest.raises(ValueError):
        study.report(doc)


@pytest.mark.parametrize(
    "fault,message",
    [
        ("dominated", "Oracle dominated"),
        ("expensive", "Invalid allocation"),
        ("persistent", "Inconsistent lower bound"),
    ],
)
def test_reject_broken_schedules_before_publication(doc, monkeypatch, fault, message):
    oracle = study.bound.oracle

    def broken(rows, pixels, budget):
        if fault == "dominated":
            return (4,) * len(pixels)
        if budget == 16 * sum(pixels):
            # Matching uniform16 is affordable but misses the tighter persistent-cell bound.
            return (16,) * len(pixels)
        return oracle(rows, pixels, budget)

    if fault == "expensive":
        monkeypatch.setattr(study.bound, "ranked", lambda *args: (16,) * len(PIXELS))
    else:
        monkeypatch.setattr(study.bound, "oracle", broken)
    with pytest.raises(ValueError, match=message):
        study.report(doc)


@pytest.mark.parametrize(
    "target", ["receipt", "pose", "panel", "frame", "seed", "pilot", "global", "alias"]
)
def test_closed_public_record_and_distinct_views(doc, target):
    a = doc["poses"][0]
    if target in ("receipt", "pose", "panel"):
        fields = {"receipt": doc["runs"][0], "pose": a, "panel": a["panels"]["64"]}
        fields[target]["source"] = "should-never-be-exported"
    elif target == "frame":
        a["frame"] = True
    elif target == "seed":
        a["seed"] = 37.0
    elif target == "pilot":
        a["pilot_seed"] = 271.0
    elif target == "global":
        a["candidate_sha256"][1] = doc["poses"][2]["candidate_sha256"][1]
    else:
        for pose in doc["poses"][:2]:
            pose["panels"]["64"]["controls"] = doc["poses"][2]["panels"]["64"]["controls"]
    with pytest.raises(ValueError):
        study.report(doc)
