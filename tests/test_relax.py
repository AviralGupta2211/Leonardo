"""No untrusted program runs in portable CI. Native tests exercise the worker."""

import json
import math
from pathlib import Path

import pytest

from experiments import relax
from experiments.relaxation_check import audit_path, calibration


def test_fit_and_deficiency():
    assert relax.solve([[1, 1], [0, 1]], [2, 3]) == pytest.approx([2, 1])
    assert relax.solve([[1, 2], [2, 4]], [2, 2]) is None


def test_search_is_bounded_and_diverse():
    xs, ys = calibration()
    programs, trial_count = relax.propose(xs, ys)
    assert trial_count >= len(programs) == 192
    assert len(set(map(relax.fingerprint, programs))) == 192
    assert all(
        len(p) <= 63 and {v for v in p if isinstance(v, str)} <= set("x+*/") for p in programs
    )
    assert all(all(math.isfinite(v) for v in p if type(v) is float) for p in programs)
    assert relax.propose(xs, ys, "C")[0] == programs
    assert relax.propose(xs, ys, "A")[0] != programs
    assert relax.propose(xs, ys, weight="A")[0] != programs
    assert len(relax.propose(xs, ys, budget=7)[0]) == 7
    with pytest.raises(ValueError):
        relax.propose(xs, ys, guide="custom")


def test_release():
    with pytest.raises(ValueError):
        relax.path([])
    v = relax.path([0.5] * 60)
    assert len(v) == 96 and v[11] == 0 and 0 < v[12] < 0.02 and all(x == 1 for x in v[27:36])
    assert not audit_path(v)["passed"]


def test_protected_selection(tmp_path):
    (tmp_path / "selected.json").write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        relax.validate(tmp_path, "incorrect")


def test_published_search():
    root = Path(__file__).resolve().parents[1] / "evidence" / "19-press"
    selected = json.loads((root / "selected.json").read_text())
    validation = json.loads((root / "validation.json").read_text())
    assert relax.fingerprint(selected) == validation["commitment"]
    for name, arm in selected["arms"].items():
        programs, _ = relax.propose(*calibration(), guide=arm["basis"], weight=arm["weight"])
        # Allow floating point variation across libm builds. Verify support and coefficients.
        idx = next(i for i, row in enumerate(arm["trace"]) if row[0] == arm["sha256"])
        assert len(arm["trace"]) == len(programs) == 192
        assert relax.fingerprint(arm["selection"]) == arm["sha256"]
        for a, b in zip(programs[idx], arm["selection"], strict=True):
            if type(b) is float:
                assert a == pytest.approx(b, abs=1e-9)
            else:
                assert a == b
        assert validation["results"][name]["accepted"]
        assert audit_path(validation["results"][name]["depths"])["passed"]
    assert not validation["results"]["instant"]["accepted"]
    assert not validation["results"]["single"]["accepted"]
