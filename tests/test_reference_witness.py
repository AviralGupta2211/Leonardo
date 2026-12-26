"""Verify public Cycles agreement from six integers per tile and the archived receipts."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from PIL import Image

from experiments import reference_iv as study
from experiments import reference_witness as witness
from experiments.lathe_record import read

ROOT = Path(__file__).resolve().parents[1] / "evidence" / "169-reference"


def test_independent_disputed_strip():
    doc, report = read(ROOT / "moments.json"), read(ROOT / "paired.json")
    values = witness.validate(doc, report)
    assert len(values) == 8160
    assert [i for i, x in enumerate(values) if x < 0.92] == [4124, 4244, 4364]
    assert values[4244] == pytest.approx(0.8541830183538119, abs=1e-12)
    assert [row[0] for row in doc["moments"]] == [256] * 8040 + [128] * 120
    for key in ("sha256", "moments"):
        bad = deepcopy(doc)
        bad[key].reverse()
        with pytest.raises(ValueError):
            witness.validate(bad, report)


def test_public_panel():
    report = read(ROOT / "paired.json")
    assert report["thresholds"] == study.LIMITS
    assert not report["speed_credit"] and report["protocol_passed"] is None
    assert not report["references_frozen"]
    assert len(report["runs"]) == 12
    poses, runs = report["poses"], report["runs"]
    assert [(p["shot"], p["frame"]) for p in poses] == [
        (s, f) for s in study.SHOTS for f in study.FRAMES[64]
    ]
    for k, n, failed in ((64, 921, 6), (256, 175, 6), (1024, 3, 1)):
        rows = [p["within"][str(k)] for p in poses if str(k) in p["within"]]
        assert sum(len(r["disagreement_indices"]) for r in rows) == n
        assert sum(not r["spatial_passed"] for r in rows) == failed
        assert all(r["temporal_mae"] is None for r in rows)
        assert study._summarize(k, poses, runs) == report["summary"][str(k)]
    for k in ("64_to_256", "64_to_1024", "256_to_1024"):
        assert study._changes(k, poses) == report["changes"][k]
    for run in runs:
        assert run["seed"] in study.SEEDS[run["samples"]]
        assert [w["frame"] for w in run["writes"]] == list(study.FRAMES[run["samples"]])
        assert len(bytes.fromhex(run["receipt_sha256"])) == hashlib.sha256().digest_size
    assert "/Users/" not in json.dumps(report)


def test_population_covariance_and_clipped_edge():
    a = Image.new("L", (17, 17), 20)
    b = a.copy()
    b.putpixel((16, 16), 200)
    rows = list(witness.moments(a, b))
    assert [row[0] for row in rows] == [256, 16, 16, 1]
    assert list(map(witness.score, rows[:3])) == [1, 1, 1]
    assert witness.score(rows[3]) == pytest.approx((8000 + 2.55**2) / (40400 + 2.55**2))
    with pytest.raises(ValueError):
        list(witness.moments(a, Image.new("L", (16, 17))))


@pytest.mark.parametrize(
    "bad", [[1, 0, 0, 0, 0, 1], [True, 0, 0, 0, 0, 0], [0] * 6, [256, 256, 256, 1, 1, 1]]
)
def test_corrupt_moments(bad):
    with pytest.raises(ValueError):
        witness.score(bad)
