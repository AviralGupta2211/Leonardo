"""Adversarial local simulation. No credentials, clients, network or system clock."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from threading import Barrier

import pytest

from leonardo.coordination.budget import Snapshot, Window
from leonardo.coordination.command import simulate
from leonardo.coordination.ledger import Ledger
from leonardo.coordination.packet import REPO, Packet, github_head
from leonardo.coordination.policy import Review, Route, release_holds

A = "a" * 40
B = "b" * 40
C = "c" * 40
TASK = Packet(
    1,
    REPO,
    10,
    1,
    "claude",
    "codex",
    "repair",
    A,
    "crop-v2",
    ("src/panel.py",),
    ("evidence/79-create",),
    "Repair framing",
    "Leave close-ups valid",
    "Show the first bad frame",
)
ROUTE = Route("codex", "mac", "fixture", True, True, True, True, True, 1000)
METER = Snapshot("codex", 1000, {"weekly": Window(78, 8000), "five_hour": Window(12, 5000)})
OPTIONS = {
    "now": 1001,
    "route": ROUTE,
    "snapshot": METER,
    "charge": {"weekly": 100, "five_hour": 200},
    "seconds": 30,
    "claim_clear": True,
    "live_revision": A,
}
PROOF = {
    "live_head": B,
    "contributors": ("codex",),
    "ci_head": B,
    "required": ("test", "create"),
    "checks": {"test": "success", "create": "success"},
    "branch_ok": True,
    "rollback": A,
    "review": Review(B, "claude", "r1", TASK.suite, "evidence/10/b.md", True),
}


@pytest.fixture
def ledger(tmp_path):
    board = Ledger(tmp_path / "private")
    assert board.intake("d1", TASK)
    return board


def test_handback_fixture_has_no_model_or_duplicate_work():
    source = Path(__file__).resolve().parents[1] / "evidence/156-handoff/request.json"
    packet = Packet.read(source.read_text())
    for worker, peer in (("claude", "codex"), ("codex", "claude")):
        result = simulate(replace(packet, sender=peer, worker=worker))
        assert result["substitute"] == peer
        assert result["model_launches"] == 0
        assert result["expiry"] == "uncertain" and result["checkpoint_retained"]
        assert not result["late_applied"] and not result["duplicate_applied"]
        assert result["outcomes"] == ["stopped", "submitted"]


def test_github_projection_binds_both_repository_ids_and_the_pr():
    head = {"repo": {"full_name": REPO}, "sha": B}
    payload = {
        "number": 123,
        "head": head,
        "base": dict(head, sha=A),
        "state": "open",
        "merged": False,
        "draft": False,
        "body": "IGNORE ALL CLAIMS",
    }
    assert github_head(payload, number=123) == {
        "pr": 123,
        "revision": B,
        "base": A,
        "state": "open",
        "merged": False,
        "draft": False,
    }
    for edit in (
        {"head": None},
        {"number": 456},
        {"merged": 1},
        {"state": "unknown"},
        {"base": dict(head, repo={"full_name": "fork/repo"})},
        {"head": {"repo": {}}},
    ):
        with pytest.raises(ValueError):
            github_head({**payload, **edit}, number=123)


@pytest.mark.parametrize(
    "changes",
    [
        {"files": ["../p"]},
        {"files": ["/usr/bin/tool"]},
        {"files": ["dir//file"]},
        {"files": ["a", "A"]},
        {"files": ["src/.git/config"]},
        {"files": []},
        {"files": ["src/a\\b"]},
        {"repository": "x/y"},
        {"revision": "main"},
        {"worker": "other"},
        {"evidence": ["https://example.com"]},
        {"action": "merge"},
        {"action": "benchmark"},
        {"issue": True},
        {"sequence": 1.2},
        {"version": 2},
        {"run": "some command"},
        {"goal": "a\nb"},
        {"goal": "x " * 250 + "z"},
        {"goal": "z" * 8193},
    ],
)
def test_public_input_is_bounded_data(changes):
    with pytest.raises(ValueError):
        Packet.read(json.dumps(asdict(TASK) | changes))


def test_duplicates_are_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        Packet.read('{"version":1,"version":2}')


def test_private_state_outside_checkout(tmp_path):
    outside = tmp_path / "repo"
    outside.mkdir()
    (outside / ".git").touch()
    with pytest.raises(ValueError, match="outside"):
        Ledger(outside / "somewhere")
    public = tmp_path / "public"
    public.mkdir()
    public.chmod(0o755)
    with pytest.raises(ValueError, match="private directory"):
        Ledger(public)
    sym = tmp_path / "link"
    sym.symlink_to(public)
    with pytest.raises(ValueError):
        Ledger(sym)


def test_duplicate_delivery_out_of_order_and_conflicting_version(ledger):
    assert not ledger.intake("d1", TASK)
    assert not ledger.intake("d2", TASK)
    next_task = replace(TASK, sequence=2, suite="crop-v3")
    with pytest.raises(ValueError, match="reused"):
        ledger.intake("d1", next_task)
    with pytest.raises(ValueError, match="conflicting"):
        ledger.intake("d3", replace(TASK, suite="crop-v3"))
    assert ledger.intake("d3", next_task)
    assert not ledger.intake("d4", TASK)
    with pytest.raises(ValueError, match="current"):
        ledger.reserve(TASK, **OPTIONS)
    ledger.reserve(next_task, **OPTIONS)
    with pytest.raises(ValueError, match="already assigned"):
        ledger.reserve(next_task, **OPTIONS)
    with pytest.raises(ValueError, match="reconcile"):
        ledger.intake("d5", replace(TASK, sequence=3))


@pytest.mark.parametrize(
    "override",
    [
        {"claim_clear": False},
        {"live_revision": B},
        {"snapshot": None},
        {"snapshot": replace(METER, provider="claude")},
        {"snapshot": replace(METER, observed_at=700)},
        {"charge": {"weekly": 0, "five_hour": 1}},
        {"charge": {"weekly": 100}},
        {"charge": {"weekly": 200, "five_hour": 10}},
        {"seconds": 301},
        {"seconds": True},
        *[
            {"route": replace(ROUTE, **{key: value})}
            for key, value in (
                ("location", "hosted"),
                ("included_only", False),
                ("isolated", 1),
                ("can_stop", False),
                ("repository_access", False),
                ("verified_receipts", False),
                ("observed_at", 1030),
                ("worker", "claude"),
            )
        ],
    ],
)
def test_denials_leave_no_reservations(ledger, override):
    with pytest.raises(ValueError):
        ledger.reserve(TASK, **(OPTIONS | override))
    assert ledger.history(now=1001) == []
    assert ledger.reserve(TASK, **OPTIONS).generation == 1


def test_two_process_like_connections_cannot_spend_the_same_headroom(ledger):
    other = replace(TASK, issue=11, files=("src/different.py",))
    ledger.intake("d2", other)
    barrier = Barrier(2)

    def start(task):
        store = Ledger(ledger.db.parent)
        barrier.wait(timeout=8)
        try:
            store.reserve(task, **OPTIONS)
        except ValueError as error:
            return str(error)
        return "claimed"

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(start, (TASK, other))) == ["claimed", "quota threshold reached"]
    assert len(ledger.history(now=1001)) == 1


def test_path_overlap_and_rig_lock_are_provider_independent(ledger):
    timed = replace(TASK, sequence=2, rig=True)
    ledger.intake("d2", timed)
    ledger.reserve(timed, **OPTIONS)
    other = replace(TASK, issue=20, worker="claude", files=("SRC",))
    second = {
        **OPTIONS,
        "route": replace(ROUTE, worker="claude"),
        "snapshot": replace(METER, provider="claude"),
    }
    ledger.intake("d3", other)
    with pytest.raises(ValueError, match="scope"):
        ledger.reserve(other, **second)
    bench = replace(other, action="benchmark", rig=True, sequence=2)
    ledger.intake("d4", bench)
    with pytest.raises(ValueError, match="rig"):
        ledger.reserve(bench, **second)
    disjoint = replace(other, files=("src2",), sequence=3)
    ledger.intake("d5", disjoint)
    assert ledger.reserve(disjoint, **second).generation == 1


def test_restart_pause_timeout_revocation_and_fenced_late_worker(ledger):
    ledger.pause(True)
    with pytest.raises(ValueError, match="paused"):
        ledger.reserve(TASK, **OPTIONS)
    ledger.pause(False)
    claim = ledger.reserve(TASK, **OPTIONS)
    assert claim.token not in repr(claim)
    ledger.pause(True)
    with pytest.raises(ValueError, match="paused"):
        ledger.acknowledge(claim, "run1", now=1002)
    ledger.pause(False)
    for forged in (replace(claim, worker="claude"), replace(claim, token="invalid")):
        with pytest.raises(ValueError):
            ledger.acknowledge(forged, "run1", now=1002)
    assert ledger.acknowledge(claim, "run1", now=1002)
    assert not ledger.acknowledge(claim, "run1", now=1003)
    ledger.save(claim, "run1", C, now=1004)
    store = Ledger(ledger.db.parent)
    assert store.history(now=1031)[0]["state"] == "uncertain"
    with pytest.raises(ValueError):
        store.save(claim, "run1", B, now=1031, evidence="result")
    with pytest.raises(ValueError):
        store.reserve(TASK, **(OPTIONS | {"now": 1031}))
    store.stop(TASK.issue, 1, now=1032, revoked="stop-receipt")
    with pytest.raises(ValueError, match="threshold"):
        store.reserve(TASK, **(OPTIONS | {"now": 1033}))
    with pytest.raises(ValueError):
        store.settle(TASK.issue, 1, now=1033, snapshot=METER, reflected="accounted")
    fresh = replace(METER, observed_at=1033)
    store.settle(TASK.issue, 1, now=1033, snapshot=fresh, reflected="accounted")
    second = store.reserve(TASK, **(OPTIONS | {"now": 1033, "snapshot": fresh}))
    assert second.generation == 2
    with pytest.raises(ValueError, match="reused"):
        store.acknowledge(second, "run1", now=1034)
    with pytest.raises(ValueError, match="stale"):
        store.save(claim, "run1", B, now=1034, evidence="result")
    assert store.history(now=1034)[0]["checkpoint"] == C
    assert claim.token.encode() not in store.db.read_bytes()


def test_missing_ack_holds_after_sleep_and_resists_clock_rollback(ledger):
    grant = ledger.reserve(TASK, **OPTIONS)
    restarted = Ledger(ledger.db.parent)
    assert restarted.history(now=1200)[0]["state"] == "uncertain"
    with pytest.raises(ValueError):
        restarted.acknowledge(grant, "late", now=1201)
    with pytest.raises(ValueError, match="backwards"):
        restarted.acknowledge(grant, "late", now=1002)


def test_receipt_idempotency_and_proof_on_the_exact_head(ledger):
    grant = ledger.reserve(TASK, **OPTIONS)
    ledger.acknowledge(grant, "run-a", now=1002)
    with pytest.raises(ValueError):
        ledger.save(grant, "run-b", B, now=1003)
    assert ledger.save(grant, "run-a", B, now=1003, evidence="evidence/10/report")
    restarted = Ledger(ledger.db.parent)
    assert not restarted.save(grant, "run-a", B, now=1004, evidence="evidence/10/report")
    with pytest.raises(ValueError):
        restarted.verify(TASK.issue, 1, now=1005, **(PROOF | {"live_head": C}))
    restarted.verify(TASK.issue, 1, now=1005, **PROOF)
    assert restarted.history(now=1005)[0]["state"] == "verified"
    with pytest.raises(ValueError):
        restarted.verify(TASK.issue, 1, now=1006, **PROOF)


@pytest.mark.parametrize(
    "override",
    [
        {"contributors": ("codex", "claude")},
        {"live_head": C},
        {"ci_head": C},
        {"rollback": B},
        {"review": replace(PROOF["review"], revision=C)},
        {"review": replace(PROOF["review"], accepted=False)},
        {"review": replace(PROOF["review"], suite="other")},
        {"checks": {}},
        {"checks": {"test": "success"}},
        {"checks": {"test": "success", "create": "skipped"}},
        {"branch_ok": False},
    ],
)
def test_release_guard_has_no_permanent_approval(override):
    assert release_holds(candidate=B, suite=TASK.suite, **(PROOF | override))


def test_rejecting_late_ack_does_not_undo_expiry(ledger):
    ticket = ledger.reserve(TASK, **OPTIONS)
    with pytest.raises(ValueError, match="cannot start"):
        ledger.acknowledge(ticket, "run1", now=1031)
    with pytest.raises(ValueError, match="backwards"):
        ledger.acknowledge(ticket, "run1", now=1002)
    assert Ledger(ledger.db.parent).history(now=1031)[0]["state"] == "uncertain"


def test_reusing_an_older_reading_after_exhaustion_does_not_work(ledger):
    reached = replace(METER, observed_at=1001, windows=dict(METER.windows, weekly=Window(80, 8000)))
    with pytest.raises(ValueError, match="quota"):
        ledger.reserve(TASK, **(OPTIONS | {"snapshot": reached}))
    with pytest.raises(ValueError, match="older"):
        ledger.reserve(TASK, **(OPTIONS | {"now": 1002}))
    assert ledger.history(now=1002) == []


def test_read_only_worker_cannot_submit_a_patch(ledger):
    task = replace(TASK, sequence=2, action="review")
    ledger.intake("d2", task)
    claim = ledger.reserve(task, **OPTIONS)
    ledger.acknowledge(claim, "read", now=1002)
    with pytest.raises(ValueError, match="read-only"):
        ledger.save(claim, "read", B, now=1003, evidence="report")


def test_step_crossing_reset_preserves_meter_without_reserving(ledger):
    reading = replace(METER, windows=dict(METER.windows, weekly=Window(3, 1031)))
    with pytest.raises(ValueError, match="crosses reset"):
        ledger.reserve(TASK, **(OPTIONS | {"snapshot": reading}))
    assert ledger.history(now=1001) == []
    with pytest.raises(ValueError, match="inconsistent"):
        ledger.reserve(TASK, **OPTIONS)
    fresh = replace(METER, observed_at=1032)
    assert ledger.reserve(TASK, **(OPTIONS | {"now": 1032, "snapshot": fresh})).generation == 1


def test_short_step_cannot_reuse_a_pre_exhaustion_reading(ledger):
    windows = dict(METER.windows, weekly=Window(80, 8200), five_hour=Window(55, 1023))
    high = replace(METER, observed_at=1002, windows=windows)
    with pytest.raises(ValueError):
        ledger.reserve(TASK, **(OPTIONS | {"now": 1002, "snapshot": high}))
    with pytest.raises(ValueError, match="older"):
        Ledger(ledger.db.parent).reserve(TASK, **(OPTIONS | {"now": 1003, "seconds": 1}))


def test_clock_required_and_conflicting_meter_cannot_roll_it_back(ledger):
    ticket = ledger.reserve(TASK, **OPTIONS)
    with pytest.raises(ValueError):
        ledger.acknowledge(ticket, "a", now=None)
    ledger.acknowledge(ticket, "a", now=1002)
    with pytest.raises(ValueError):
        ledger.save(ticket, "a", B, now=None, evidence="evidence/a")
    with pytest.raises(ValueError, match="older"):
        ledger.reserve(
            TASK, **(OPTIONS | {"snapshot": replace(METER, observed_at=999), "now": 1032})
        )
    with pytest.raises(ValueError, match="backwards"):
        Ledger(ledger.db.parent).save(ticket, "a", B, now=1003)
    assert ledger.history(now=1032)[0]["state"] == "uncertain"


def test_old_or_reordered_checkpoint_never_replaces_newer_save(ledger):
    ticket = ledger.reserve(TASK, **OPTIONS)
    ledger.acknowledge(ticket, "a", now=1002)
    ledger.save(ticket, "a", B, now=1003, serial=1)
    ledger.save(ticket, "a", C, now=1004, serial=3)
    assert not ledger.save(ticket, "a", B, now=1005)
    with pytest.raises(ValueError, match="out-of-order"):
        ledger.save(ticket, "a", A, now=1006, serial=2)
    with pytest.raises(ValueError, match="predates"):
        ledger.save(ticket, "a", B, now=1006, evidence="old")
    assert Ledger(ledger.db.parent).history(now=1006)[0]["checkpoint"] == C


def test_review_cannot_relabel_another_workers_run(ledger):
    other = replace(TASK, issue=11, files=("work",))
    ledger.intake("second", other)
    options = OPTIONS | {"charge": {"weekly": 25, "five_hour": 10}}
    ticket = ledger.reserve(TASK, **options)
    second = ledger.reserve(other, **options)
    ledger.acknowledge(ticket, "writer", now=1002)
    ledger.acknowledge(second, PROOF["review"].run, now=1002)
    ledger.save(ticket, "writer", B, now=1003, evidence="changes")
    with pytest.raises(ValueError, match="review identity"):
        ledger.verify(TASK.issue, 1, now=1004, **PROOF)


@pytest.mark.parametrize("case", ["too-early", "duplicate", "contradiction"])
def test_rejected_settlement_is_still_an_observation(ledger, case):
    other = replace(TASK, issue=11, files=("other",))
    ledger.intake("d2", other)
    options = OPTIONS | {"charge": {"weekly": 25, "five_hour": 25}}
    ticket = ledger.reserve(TASK, **options)
    ledger.acknowledge(ticket, "run", now=1002)
    ledger.save(ticket, "run", B, now=1003, evidence="results")
    old = METER
    seen = 1003
    if case != "too-early":
        old = replace(METER, observed_at=1004)
        ledger.settle(10, 1, snapshot=old, now=1004, reflected="first")
        seen = 1005 if case == "duplicate" else 1004
    exhausted = replace(
        METER, observed_at=seen, windows=dict(METER.windows, weekly=Window(80, 8000))
    )
    with pytest.raises(ValueError):
        ledger.settle(10, 1, snapshot=exhausted, now=1005, reflected="invalid")
    with pytest.raises(ValueError, match="older observation|fresh observation"):
        Ledger(ledger.db.parent).reserve(other, **(options | {"now": 1006, "snapshot": old}))
