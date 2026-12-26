"""Offline checks of the #184 matcher, public projection and signed motion baseline."""

import json
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from statistics import fmean

import pytest
from PIL import Image

from experiments import phase_sampler_report as report
from experiments import phase_sampler_run as run
from experiments.duet import _bind
from experiments.halo_run import digest

HELD = ("default", "fast", "joint", "joint-fast")
FRAMES = [1, 47, 48, 49, 58, 59, 68, 69, 96]
PAIRS = [(47, 48), (48, 49), (58, 59), (68, 69)]


@pytest.fixture
def prior():
    return report.prior()


@pytest.fixture
def runs(prior):
    refs = {}
    for entry in prior["runs"]:
        r = entry["receipt"]
        refs[entry["arm"], r["scene"], r["name"], r["seed"]] = r
    rows = []
    for arm, trial in run.panel():
        anchor = arm if arm in HELD else ("fast" if arm.endswith("-fast") else "default")
        r = deepcopy(refs[anchor, trial.scene, trial.name, trial.seed])
        r.update(tag=trial.tag, schema="phase-sampler/1")
        if arm not in HELD:
            r["policy"] = arm.removesuffix("-fast")
            r["code"]["reconstruct.metal"] = sha256(r["policy"].encode()).hexdigest()
            for w in r["writes"]:
                w["sha256"] = sha256(f"{trial.tag}-{w['frame']}".encode()).hexdigest()
        rows.append({"arm": arm, "receipt": r})
    return rows


def test_pinned_archive_and_each_retained_frame(tmp_path, runs, prior):
    assert report.PIN == "0072548a293c0e8f9be0a4fdcb544a294aa0dd41a2f2f70ec297c43d66802acf"
    changed = tmp_path / "screen.json"
    changed.write_bytes(report.PRIOR.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="Changed #177"):
        _bind(report.prior, PRIOR=changed)()
    # The old jobs can have a different source rotation. Pair by identity, never by position.
    prior["runs"].reverse()
    report.verify(runs, prior)
    checked = Counter()
    for row in runs:
        if row["arm"] in HELD:
            writes = row["receipt"]["writes"]
            for i, w in enumerate(writes):
                # A genuine hash from the same shot and seed but the wrong frame.
                pin, w["sha256"] = w["sha256"], writes[i - 1]["sha256"]
                with pytest.raises(ValueError, match="PNG"):
                    report.verify(runs, prior)
                w["sha256"] = pin
                checked[row["arm"]] += 1
    assert checked == dict.fromkeys(HELD, 54)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("policy", "pixel"),
        ("schema", "strata/1"),
        ("quality", 6),
        ("variant", False),
        ("samples", 4.0),
        ("tag", "other"),
        ("frames", FRAMES[::-1]),
        ("project", "foreign"),
        ("build", "foreign"),
        ("code.relay", "foreign"),
        ("code.reconstruct.metal", "f" * 64),
        ("code.reconstruct.metal", "Z" * 64),
    ],
)
def test_only_the_new_shader_may_vary_and_must_agree_across_qualities(runs, prior, field, bad):
    r = next(row["receipt"] for row in runs if row["arm"] == "quarter-fast")
    if field.startswith("code."):
        r, field = r["code"], field[5:]
    r[field] = bad
    with pytest.raises(ValueError, match="Mismatched|phase source"):
        report.verify(runs, prior)


def test_reject_missing_reordered_and_aliased_conditions(runs, prior):
    for bad in (runs[:-1], [runs[0], *runs[:-1]], [runs[1], runs[0], *runs[2:]]):
        with pytest.raises(ValueError):
            report.verify(bad, prior)
    runs[0]["arm"] = "joint"
    with pytest.raises(ValueError, match="label"):
        report.verify(runs, prior)
    runs[0]["arm"] = "default"
    for item in runs:
        r = item["receipt"]
        if r["policy"] == "pixel":
            r["code"]["reconstruct.metal"] = sha256(b"separated").hexdigest()
    with pytest.raises(ValueError, match="aliased"):
        report.verify(runs, prior)


@pytest.fixture
def replay(tmp_path, runs, prior, monkeypatch):
    reads = Counter()
    for entry in runs:
        r = entry["receipt"]
        folder = tmp_path / r["tag"]
        folder.mkdir()
        private = str(folder / "private")
        r["source"] = r["worker"]["log"] = private
        r["writes"][0]["raw"] = r["writes"][0]["worker"]["debug"] = private
        (folder / "result.json").write_text(json.dumps(r))

    def receipt(t, parent, finish):
        assert finish == tmp_path / "finish"
        reads[t.tag] += 1
        return json.loads((parent / t.tag / "result.json").read_bytes())

    monkeypatch.setattr(run.Trial, "receipt", receipt)
    monkeypatch.setattr(report, "stills", lambda *_: prior["spatial"])
    return reads


def test_disclosure_recheck_and_motion_against_original_high(replay, tmp_path, prior, monkeypatch):
    amplitudes = {t.tag: list(run.ARMS).index(a) for a, t in run.panel()}

    def image(parent, cell, frame):
        offset = amplitudes[cell[0]] * (-1 if frame % 2 else 1)
        return Image.new("RGB", (16, 16), (100 + frame + offset,) * 3)

    batch = _bind(report.compare_batch, _image=image)
    monkeypatch.setattr(report, "motion", _bind(report.motion, compare_batch=batch))
    doc = report.evaluate(tmp_path, tmp_path)
    assert len(replay) == 60 and set(replay.values()) == {2}
    assert str(tmp_path) not in json.dumps(doc, allow_nan=False)
    assert doc["schema"] == "phase-sampler-screen/1"
    assert doc["retained"] == {
        "matched_png": 216,
        "matched_arms": list(HELD),
        "screen_sha256": digest(report.PRIOR),
    }
    assert doc["arms"] == run.ARMS and doc["policies"] == run.POLICY
    assert doc["scope"].startswith("Original HIGH") and doc["thresholds"] == prior["thresholds"]
    assert doc["speed_credit"] is doc["temporal_qualified"] is False
    assert doc["protocol_passed"] is None and list(doc["transitions"]) == PAIRS
    for item in doc["runs"]:
        r = item["receipt"]
        assert item["sha256"] == digest(tmp_path / r["tag"] / "result.json")
        assert r["policy"] == run.POLICY[item["arm"]] and r["frames"] == FRAMES
    proxy = doc["relative_to_default"]
    assert set(proxy["results"]) == set(proxy["summary"]) == set(doc["costs"]) == set(run.ARMS)
    for offset, arm in enumerate(run.ARMS):
        group = [e["receipt"] for e in doc["runs"] if e["arm"] == arm]
        warm = [w["worker"]["trace_s"] for r in group for w in r["writes"][1:]]
        cost = doc["costs"][arm]
        assert (cost["batches"], cost["frames"], cost["post_first"]) == (6, 54, 48)
        assert cost["post_first_mean_s"]["trace_s"] == fmean(warm)
        rows = proxy["results"][arm]
        assert [r["frame"] for r in rows] == FRAMES * 6
        assert {r["run_id"] for r in rows} == {r["tag"] for r in group}
        assert proxy["summary"][arm]["transitions"] == 24
        for row in rows:
            assert row["same_png"] is (arm == "default")
            assert row["luma_mae"] == pytest.approx(offset / 255)
            expected = 2 * offset / 255 if (row["frame"] - 1, row["frame"]) in PAIRS else None
            assert row["temporal_mae"] == expected
    # Moving a temporal value over a gap keeps the count, but breaks the timeline.
    rows = proxy["results"]["quarter-fast"]
    rows[4]["temporal_mae"], rows[5]["temporal_mae"] = rows[5]["temporal_mae"], None
    with pytest.raises(ValueError, match="transition"):
        report.motion_summary(rows)


def test_fast_candidates_are_paired_against_original_high(tmp_path, monkeypatch):
    score, quality = report.base.score, report.base.quality
    size = (16, 16)
    monkeypatch.setattr(score, "SHOTS", ("edit",))
    monkeypatch.setattr(score, "PROBES", (48,))
    monkeypatch.setattr(score, "SIZE", size)
    monkeypatch.setattr(score, "COUNT", 1)
    monkeypatch.setattr(quality, "SIZE", size)

    def picture(tag, value):
        path = tmp_path / tag / "frame_0048.png"
        path.parent.mkdir()
        Image.new("RGB", size, (value,) * 3).save(path)
        return path

    refs = picture("a", 10), picture("b", 12)
    monkeypatch.setattr(quality, "references", lambda *_: refs)
    cells = {}
    for arm in run.ARMS:
        for seed in (37, 271):
            tag = f"{arm}-{seed}"
            fail = arm == "default" or (arm == "quarter-fast" and seed == 37)
            cells[arm, "hero", "edit", seed, 48] = tag, digest(picture(tag, 6 if fail else 11))
    summary = report.stills(tmp_path, tmp_path, cells)["summary"]
    assert set(summary) == set(run.ARMS)
    assert summary["default"]["recurrent"] == 2 and summary["fast"]["recurrent"] == 0
    for arm in ("joint-fast", "pixel-fast", "separated-fast", "quarter-fast"):
        assert summary[arm]["vs_full"]["wins"] == (1 if arm == "quarter-fast" else 2)
        assert summary[arm]["gates"]["max_temporal_mae"] is None


def test_receipt_changed_after_first_read_is_rejected(tmp_path, replay, monkeypatch):
    def change(parent, cells):
        path = parent / next(iter(cells.values()))[0] / "result.json"
        path.write_bytes(path.read_bytes() + b"\n")

    monkeypatch.setattr(report, "motion", change)
    with pytest.raises(ValueError, match="Changed screen"):
        report.evaluate(tmp_path, tmp_path)


@pytest.mark.parametrize(
    "key", ["references", "recurrent", "recurrent_intersection", "worst_recurrent"]
)
def test_reference_or_retained_analysis_drift(tmp_path, prior, runs, monkeypatch, key):
    spatial = prior["spatial"]
    if key == "references":
        spatial["controls"][-1]["sha256"].reverse()
    else:
        spatial["summary"]["joint-fast"][key] = None
    monkeypatch.setattr(report, "collect", lambda *_: (runs, {}))
    monkeypatch.setattr(report, "stills", lambda *_: spatial)
    monkeypatch.setattr(report, "motion", lambda *_: {})
    with pytest.raises(ValueError, match="Changed references|Control analysis drift"):
        report.evaluate(tmp_path, tmp_path)


@pytest.mark.parametrize("dimension", ["quality", "policy", "device"])
def test_matching_runner_and_receipt_swaps_are_rejected(monkeypatch, prior, runs, dimension):
    # An untrusted worker can repeat a private identifier consistently on every frame.
    if dimension == "device":
        for entry in runs:
            for w in entry["receipt"]["writes"]:
                w["worker"]["device"] = "/private/disclosure"
    else:
        a, b = "pixel", ("separated" if dimension == "policy" else "pixel-fast")
        table = run.POLICY if dimension == "policy" else run.ARMS
        left, right = table[a], table[b]
        monkeypatch.setitem(table, a, right)
        monkeypatch.setitem(table, b, left)
        for (arm, trial), entry in zip(run.panel(), runs, strict=True):
            r = entry["receipt"]
            r.update(policy=trial.policy, quality=trial.quality)
            for w in r["writes"]:
                w["worker"]["quality"] = trial.quality
            if dimension == "policy" and arm in (a, b):
                r["code"]["reconstruct.metal"] = sha256(trial.policy.encode()).hexdigest()
    with pytest.raises(ValueError, match="Mismatched"):
        report.verify(runs, prior)
