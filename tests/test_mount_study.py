"""Replay the held development inputs and check that evidence is bound to the plans."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from experiments import fit_panel, fit_refine
from leonardo import closure, fitting
from leonardo.mount_repair import suggest

BASE = Path(__file__).resolve().parents[1]
EVIDENCE = BASE / "evidence/28-mounts"
FIT = BASE / "experiments/transfer"
GOALS = (closure.Close("pad_a", "blank", "left"), closure.Close("pad_b", "blank", "right"))


def read(path):
    return json.loads(path.read_text())


def test_transfer_and_receipt_replay(tmp_path):
    src, dst = tmp_path / "fits", tmp_path / "refined"
    records = fit_panel.panel(src)
    fit_panel.alternatives(src)
    assert [r["status"] for r in records.values()] == [
        "verified",
        "verified",
        "infeasible",
        "verified",
        "verified",
    ]
    recomputed = read(src / "decisions.json")
    published = read(EVIDENCE / "fits/decisions.json")
    for name, row in recomputed["runs"].items():
        row.pop("wall_s")
        published["runs"][name].pop("wall_s")
    assert recomputed == published
    for obj in (src, EVIDENCE / "fits"):
        trial = read(obj / "alternatives.json")["transfer1"]
        assert trial["checks"] == 88 and trial["status"] == "proposal"
        assert len(trial["options"]) == 1 and trial["options"][0]["change_mm"] == 2
        assert (
            sha256((src / "transfer1-proposed.json").read_bytes()).hexdigest()
            == trial["plan_sha256"]
        )
    fit_refine.refine(src, dst)
    actual = read(dst / "repair.json")
    published = read(EVIDENCE / "refined/repair.json")
    for scene in ("vise", "clock"):
        assert actual[scene] == published[scene]
    for folder in (src, dst):
        root = EVIDENCE / folder.name
        study = read(root / "study.json")
        required = (
            {"vise", "clock"}
            if folder == dst
            else {"scanner", "merged", "transfer1-proposed", "transfer2", "transfer3"}
        )
        assert set(study["audits"]) == set(study["renders"]) == required
        for name, audit in study["audits"].items():
            plan = folder / ("expected.json" if name == "merged" else f"{name}.json")
            assert sha256(plan.read_bytes()).hexdigest() == audit["plan_sha256"]
            assert audit["passed"] and audit["frames_checked"] == 96
            render = study["renders"][name]
            assert render["frame_count"] == 3
            assert audit["project_sha256"] == study["projects"][name] == render["project_sha256"]
            still = (root / f"{name}.png").read_bytes()
            assert not any(k in still for k in (b"/Users/", b"tEXt", b"iTXt", b"zTXt", b"eXIf"))
            assert sha256(still).hexdigest() == render["still_sha256"]
    ops = read(EVIDENCE / "fits/study.json")["operations"]
    assert ops["competing"]["receipt"] == {"status": "conflict", "reason": "competing finishes"}
    assert ops["inspect"]["receipt"]["finishes"]["bridge"] == "ivory"
    assert set(ops["merged"]["receipt"]["added"]) == {"hood", "indicator"}


def test_original_vise_opens_and_fixed_contacts_close():
    text = (FIT / "02.fit").read_text()
    original = fitting.solve(text)
    before = closure.inspect(original["plan"], GOALS)
    assert closure.inspect(original["plan"], iter(GOALS)) == before
    with pytest.raises(ValueError):
        closure.inspect(original["plan"], iter(()))
    # Both original pads are on the opposite side of the target and moving away.
    assert all(r["end_gap_m"] < r["start_gap_m"] < 0 and not r["passed"] for r in before)
    result = closure.solve(text, GOALS)
    assert result["status"] == "verified"
    assert all(r["passed"] for r in result["events"])
    assert closure.solve(text, GOALS, budget=1)["status"] == "budget"
    assert closure.solve(text, [closure.Close("pad_a", "blank", "top")])["status"] == "infeasible"
    for invalid in (
        [],
        [closure.Close("hub_a", "blank", "left")],
        [closure.Close("pad_a", "blank", "west")],
    ):
        with pytest.raises(ValueError):
            closure.solve(text, invalid)


def test_offset_policy_refuses_partial_search():
    brief = (FIT / "01.fit").read_text()
    assert suggest(brief, radius=1)["status"] == "no_single_edit"
    assert suggest(brief, trials=1)["status"] == "budget"
    assert suggest(brief, per_trial=1)["status"] == "budget"
    assert suggest((FIT / "03.fit").read_text())["status"] == "verified"
    with pytest.raises(ValueError):
        suggest(brief, radius=-1)


def test_exact_dispute_and_domain(tmp_path):
    from experiments.fit_blender import validate_conflict
    from leonardo import curved_mount, face_audit

    receipt = {"status": "conflict", "reason": "competing finishes"}
    dest = tmp_path / "test.blend"
    validate_conflict(receipt, dest)
    with pytest.raises(ValueError):
        validate_conflict({"status": "conflict", "reason": "cannot read"}, dest)
    dest.touch()
    with pytest.raises(ValueError):
        validate_conflict(receipt, dest)
    brief = (FIT / "02.fit").read_text()
    invalid = fitting.solve(brief.replace("top * 0 36", "top 41 0 36"))
    assert invalid["status"] == "verified"
    assert not face_audit.inspect(brief, invalid)["passed"]
    assert curved_mount.repair(brief, invalid)["status"] == "unsupported"


def test_contact_overlap_is_actual_intersection():
    event = closure.Close("pad", "target", "right")
    pad = ((4, 0, 0), (2, 0, 0), (2, 2, 2))
    target = ((0, 0, 0), (0, 0, 0), (2, 10, 10))
    assert event.check(pad, target, 1000)["end_overlap_m"] == pytest.approx(0.002)
