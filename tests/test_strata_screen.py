"""Replay the #177 panel offline with #170 receipts and small synthetic images."""

import json
from collections import Counter
from copy import deepcopy
from functools import partial
from hashlib import sha256
from statistics import fmean
from types import SimpleNamespace

import pytest
from PIL import Image

from experiments import recon_iv_screen as recon
from experiments import strata_run as run
from experiments import strata_screen as screen
from experiments.duet import _bind
from experiments.halo_run import digest


@pytest.fixture
def runs():
    templates = {}
    for entry in screen._prior()["runs"]:
        r = entry["receipt"]
        if entry["arm"] in ("high", "fast"):
            templates[r["quality"], r["scene"], r["name"], r["seed"]] = r
    rows = []
    for arm, trial in run.panel():
        r = deepcopy(templates[trial.quality, trial.scene, trial.name, trial.seed])
        r.update(schema="strata/1", tag=trial.tag, policy=trial.policy)
        if trial.policy != "original":
            r["code"]["reconstruct.metal"] = sha256(trial.policy.encode()).hexdigest()
            for w in r["writes"]:
                w["sha256"] = sha256(f"{trial.tag}-{w['frame']}".encode()).hexdigest()
        rows.append({"arm": arm, "receipt": r})
    return rows


def test_every_original_png_is_bound_to_its_own_cell(runs):
    prior = screen._prior()
    screen.check_reconstruction(runs, prior)
    checked = 0
    for item in runs:
        if item["arm"] not in ("default", "fast"):
            continue
        for w in item["receipt"]["writes"]:
            pin, w["sha256"] = w["sha256"], "0" * 64
            message = f"#170 PNG for {item['receipt']['tag']} at frame {w['frame']}$"
            with pytest.raises(ValueError, match=message):
                screen.check_reconstruction(runs, prior)
            w["sha256"] = pin
            checked += 1
    assert checked == 108


@pytest.mark.parametrize(
    "key,value",
    [
        ("policy", "camera"),
        ("schema", "recon-iv/1"),
        ("project", "changed"),
        ("build", "changed"),
        ("seed", 37.0),
        ("quality", 6),
        ("variant", False),
        ("code.relay", "foreign"),
        ("code.scene.json", "different"),
        ("code.reconstruct.metal", "f" * 64),
    ],
)
def test_candidate_cannot_change_shared_inputs_or_switch_program(runs, key, value):
    r = next(row["receipt"] for row in runs if row["arm"] == "joint-fast")
    if key.startswith("code."):
        r, key = r["code"], key[5:]
    assert type(r[key]) is not type(value) or r[key] != value
    r[key] = value
    with pytest.raises(ValueError, match="Mismatched|sampling program"):
        screen.check_reconstruction(runs, screen._prior())


def test_relabelled_policies_and_changed_archive(tmp_path, runs):
    prior = screen._prior()
    for entry in runs:
        r = entry["receipt"]
        if r["policy"] == "joint":
            r["code"]["reconstruct.metal"] = sha256(b"light").hexdigest()
    with pytest.raises(ValueError, match="distinct"):
        screen.check_reconstruction(runs, prior)
    changed = tmp_path / "prior"
    changed.write_bytes(screen.PRIOR.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="Changed #170"):
        _bind(screen._prior, PRIOR=changed)()


def test_runner_and_receipts_cannot_agree_on_swapped_arm_labels(runs):
    swapped = {"camera": "light", "light": "camera"}
    policies = {arm: swapped.get(p, p) for arm, p in run.POLICY.items()}
    for entry in runs:
        r = entry["receipt"]
        if r["policy"] in swapped:
            r["policy"] = swapped[r["policy"]]
            r["code"]["reconstruct.metal"] = sha256(r["policy"].encode()).hexdigest()
    panel = _bind(run.panel, POLICY=policies)
    check = _bind(screen.check_reconstruction, panel=panel, POLICY=policies)
    with pytest.raises(ValueError, match="policy"):
        check(runs, screen._prior())


@pytest.fixture
def replay(tmp_path, runs):
    reads = Counter()
    jobs = []

    def receipt(tag, parent, finish):
        assert finish == tmp_path / "finish"
        reads[tag] += 1
        return json.loads((parent / tag / "result.json").read_bytes())

    for row in runs:
        r = row["receipt"]
        tag = r["tag"]
        (tmp_path / tag).mkdir()
        (tmp_path / tag / "result.json").write_text(json.dumps({**r, "private": str(tmp_path)}))
        jobs.append((row["arm"], SimpleNamespace(tag=tag, receipt=partial(receipt, tag))))
    raw = _bind(screen._collect, panel=lambda: jobs)
    collect = _bind(screen.collect, _collect=raw)

    def image(parent, cell, frame):
        shift = 10 * (frame % 2) if cell[0].endswith("-joint-fast") else 0
        return Image.new("RGB", (16, 16), (100 + frame + shift,) * 3)

    batch = _bind(screen.compare_batch, _image=image)
    motion = _bind(screen.motion, compare_batch=batch)
    return _bind(screen.evaluate, collect=collect, motion=motion), reads


def test_paired_screen_warm_costs_transitions_and_isolation(tmp_path, replay):
    evaluate, reads = replay
    controls = screen._prior()["spatial"]["controls"]
    evaluate = _bind(evaluate, stills=lambda *_: {"controls": controls})
    write = _bind(screen.write, evaluate=evaluate)
    path = tmp_path / "report.json"
    write(tmp_path, tmp_path, path)
    doc = json.loads(path.read_bytes())
    assert doc["schema"] == "strata-screen/1"
    assert doc["reconstruction"] == {
        "screen_sha256": digest(screen.PRIOR),
        "matched_png": 108,
        "arms": {"default": "high", "fast": "fast"},
    }
    assert doc["speed_credit"] is doc["temporal_qualified"] is False
    assert doc["protocol_passed"] is None and str(tmp_path) not in path.read_text()
    assert len(doc["runs"]) == len(reads) == 48 and set(reads.values()) == {2}
    assert doc["policies"] == run.POLICY and set(doc["costs"]) == set(run.ARMS)
    for arm, cost in doc["costs"].items():
        group = [row["receipt"] for row in doc["runs"] if row["arm"] == arm]
        assert {r["policy"] for r in group} == {run.POLICY[arm]}
        warm = [w["worker"] for r in group for w in r["writes"][1:]]
        assert (cost["batches"], cost["frames"], cost["post_first"]) == (6, 54, 48)
        for key in ("trace_s", "reconstruction_span_s"):
            assert cost["post_first_mean_s"][key] == fmean(w[key] for w in warm)
        proxy = doc["relative_to_default"]
        assert proxy["summary"][arm]["transitions"] == 24
        for row in proxy["results"][arm]:
            expected = 10 / 255 if arm == "joint-fast" else 0
            if row["frame"] not in (48, 49, 59, 69):
                expected = None
            assert row["temporal_mae"] == expected
    assert set(recon.ARMS).isdisjoint({"camera", "light", "joint"})
    assert "policy" not in recon.PUBLIC and recon.panel is not run.panel
    with pytest.raises(ValueError, match="new report"):
        write(tmp_path, tmp_path, path)
    assert set(reads.values()) == {2}


@pytest.mark.parametrize("change", ["receipt", "witness"])
def test_late_change_prevents_report(tmp_path, replay, change):
    evaluate, _ = replay

    def stills(parent, output, cells):
        controls = screen._prior()["spatial"]["controls"]
        if change == "receipt":
            path = parent / next(iter(cells.values()))[0] / "result.json"
            path.write_bytes(path.read_bytes() + b" ")
        else:
            controls[-1]["sha256"].reverse()
        return {"controls": controls}

    evaluate = _bind(evaluate, stills=stills, motion=lambda *_: {})
    path = tmp_path / "report.json"
    with pytest.raises(ValueError, match="Changed screen|Witness"):
        _bind(screen.write, evaluate=evaluate)(tmp_path, tmp_path, path)
    assert not path.exists()


def test_spatial_pairs_both_seeds_against_original_high(tmp_path):
    size = (16, 16)

    def png(tag, level):
        path = tmp_path / tag / "frame_0001.png"
        path.parent.mkdir()
        Image.new("RGB", size, (level,) * 3).save(path)
        return path

    refs = png("a", 10), png("b", 12)
    cells = {}
    for arm in run.ARMS:
        for seed in run.SEEDS:
            tag = f"{arm}-{seed}"
            level = 6 if arm == "default" or (arm == "camera" and seed == 271) else 11
            cells[arm, "hero", "original", seed, 1] = tag, digest(png(tag, level))
    quality = SimpleNamespace(
        references=lambda *_: refs, compare=_bind(recon.quality.compare, SIZE=size)
    )
    boxes = _bind(recon.score._cells, SIZE=size, COUNT=1)
    score = SimpleNamespace(
        SHOTS=("original",),
        PROBES=(1,),
        _probe=_bind(recon.score._probe, COUNT=1, _cells=boxes),
        _pose=recon.score._pose,
        _pool=_bind(recon.score._pool, COUNT=1),
    )
    stills = _bind(screen.stills, score=score, quality=quality)
    summary = stills(tmp_path, tmp_path, cells)["summary"]
    assert set(summary) == set(run.ARMS)
    assert summary["default"]["recurrent"] == 2 and summary["fast"]["recurrent"] == 0
    assert summary["camera"]["vs_full"]["wins"] == 1
    assert summary["joint-fast"]["vs_full"]["wins"] == 2
    assert summary["joint-fast"]["signed_mse"] == pytest.approx(-1 / 255**2)
