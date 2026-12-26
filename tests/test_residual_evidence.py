"""Recheck group membership, energy accounting and both projection directions."""

import json
from hashlib import sha256
from math import hypot
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from experiments import allocation_residual_report as audit

FILE = Path(__file__).resolve().parents[1] / "evidence/189-residual/results.json"


def test_fixed_archive_and_masks():
    raw = FILE.read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "d34a7274772e33eb5783a7cdef64ae62f574aea2dc2d749e3346674b48038513"
    )
    study = json.loads(raw)
    assert study["speed_credit"] is False and study["protocol_passed"] is None
    assert study["summary"] == audit.summarize(study["poses"])
    rows = audit.load()["poses"]
    assert len(study["poses"]) == 6
    for i, p in enumerate(study["poses"]):
        a, b = rows[2 * i : 2 * i + 2]
        assert (a["shot"], a["frame"]) == (p["shot"], p["frame"])
        eligible, hard = audit._mask([a, b])
        for row in p["results"].values():
            for key, mask in (("all", eligible), ("persistent", hard), ("other", eligible - hard)):
                group = row[key]
                assert group["blocks"] == len(mask)
                assert group["n"] == sum(128 if j >= 8040 else 256 for j in mask)
                for field, v in group["total"].items():
                    assert v == pytest.approx(group["ac"][field] + group["dc"][field], abs=1e-6)
                    assert row["all"]["total"][field] == pytest.approx(
                        row["other"]["total"][field] + row["persistent"]["total"][field]
                    )
                for train, fit in enumerate(group["fits"]):
                    assert fit["train"] == train and fit["test"] == 1 - train
                    assert hypot(*fit["shift"]["coef"]) <= 0.5 + 1e-12
                    for k in audit.MODELS:
                        assert sum(fit[k][j] for j in ("wins", "losses", "ties")) == len(mask)
                for k in audit.MODELS:
                    assert [f[k]["coef"] for f in group["fits"]] == [
                        f[k]["coef"] for f in row["all"]["fits"]
                    ]


def test_no_global_fix_for_the_persistent_group():
    panel = json.loads(FILE.read_bytes())["summary"]
    for level in ("4", "8", "16"):
        group = panel[level]["persistent"]
        assert group["blocks"] == 541 and group["n"] == 138240
        assert group["ac"]["mean_shift"] > group["dc"]["mean_shift"]
        assert panel[level]["all"]["projected"]["offset"]["better_directions"] == 12
        assert group["projected"]["shift"]["delta"] > 0
    assert all(v["delta"] > 0 for v in panel["16"]["persistent"]["projected"].values())
