import json
from math import remainder, tau
from pathlib import Path

import pytest

from experiments import phase_alias, phase_delivery
from experiments.phase_batch import sha
from experiments.phase_offsets import OFFSETS

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "evidence/33-phase"


@pytest.mark.parametrize("amount", [0, 1, -2, 3, 7, 10, -9, 0.17, -2.23])
def test_coarse_ambiguity(amount):
    fine = remainder(amount, 1.0)
    coarse = remainder(amount, 7.0) + 0.02
    assert phase_alias.lift(fine, coarse) == pytest.approx(remainder(amount, 7.0))


def test_reused_angle_predicts_next_pose():
    spec = {"wheels": [{"id": "x", "teeth": 24, "omega": tau}]}
    row = {
        "wheel": "x",
        "measured": -0.1,
        "nominal": 0.9,
        "decision": "aligned",
        "error": 0,
        "amplitude": 0.3,
    }
    a, b = phase_delivery.classify([row], spec, 1)
    assert a[0]["result"] == b[0]["result"] == "correct"
    assert b[0]["error"] == pytest.approx(-24 / 95)
    assert b[0]["decision"] == "slip"
    assert phase_delivery.classify([row], spec, 96)[1] == []
    row["decision"] = "unknown"
    assert phase_delivery.classify([row], spec, 1)[1][0]["result"] == "abstain"


def test_unchanged_observer_and_independent_shift_sweep():
    def load(name):
        return json.loads((FOLDER / f"{name}.json").read_text())

    scores, delivery, alias = map(load, ("scores", "delivery", "alias"))
    assert (
        scores["observer_sha256"]
        == delivery["observer_sha256"]
        == alias["observer_sha256"]
        == sha(ROOT / "experiments/phase_observer.py")
    )
    assert scores["calibrations"]["repair"] == delivery["camera_sha256"] == alias["camera_sha256"]
    assert (
        delivery["movie_sha256"]
        == json.loads((ROOT / "evidence/32-transmission/media.json").read_text())["movie_sha256"]
    )
    assert [c["offset"] for c in alias["cases"]] == list(OFFSETS)
    for c in alias["cases"]:
        assert len(c["frames"]) == 3
        if c["offset"] in (1, -2, 3, 7):
            for row in c["frames"]:
                assert row["fine_verdict"] == "aligned"
                assert row["combined_verdict"] == ("aligned" if c["offset"] == 7 else "slip")
    for r in delivery["results"]:
        assert r["clean"]["checks"] == 288 and r["late"]["checks"] == 285
        for group in ("clean", "late"):
            info = r[group]
            assert (
                sum(info[k] for k in ("correct", "abstain", "miss", "false_alarm"))
                == info["checks"]
            )
