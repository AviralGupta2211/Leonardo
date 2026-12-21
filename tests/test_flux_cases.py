import json
from math import hypot, sqrt

import pytest

from experiments.flux_cases import cases, score
from experiments.flux_reference import integrate


def test_open_groups():
    ids = set()
    inputs = set()
    for group in ("tune", "transfer"):
        batch = list(cases(group))
        assert len(batch) == 120
        assert batch == list(cases(group))
        glints = []
        for case in batch:
            assert set(case) == {"id", "v", "axis", "radius", "rough"}
            assert isinstance(case["id"], str) and case["id"] not in ids
            ids.add(case["id"])
            v, axis, r, rough = (case[k] for k in ("v", "axis", "radius", "rough"))
            assert (v, axis, r, rough) not in inputs
            inputs.add((v, axis, r, rough))
            for vec in (v, axis):
                assert isinstance(vec, tuple) and len(vec) == 3
                assert hypot(*vec) == pytest.approx(1, abs=1e-12)
            assert v[2] > 0 and 0 < r < 1 and 0.1 <= rough <= 1
            if "-glint-" in case["id"]:
                assert r < 0.1 and rough < 0.2
                mirror_dot = v[2] * axis[2] - v[0] * axis[0] - v[1] * axis[1]
                glints.append(mirror_dot - sqrt(1 - r * r))
        assert min(glints) < -1e-6 and max(glints) > 1e-6
        assert sum(c["v"][2] < 0.05 for c in batch) >= 10
        assert sum(abs(c["axis"][2]) < c["radius"] for c in batch) >= 30
        # Exercise the reference call signature on its zero-cost hidden-cap path.
        hidden = next(c for c in batch if c["axis"][2] <= -c["radius"])
        assert integrate(**{k: v for k, v in hidden.items() if k != "id"}) == 0

    with pytest.raises(ValueError):
        cases("unknown")


def test_score_floor_strict_threshold_and_worst_index():
    stats = score([0.0, 0.5, 1.0], [0.01, 0.25, 1.0])
    assert json.loads(json.dumps(stats, allow_nan=False)) == stats
    assert stats["n"] == 3
    assert stats["mae"] == pytest.approx(0.26 / 3)
    assert stats["rmse"] == pytest.approx(sqrt((0.01**2 + 0.25**2) / 3))
    assert stats["max_abs"] == 0.25
    assert stats["count_abs_gt_0_01"] == 1
    assert stats["relative_floor"] == 0.01
    assert stats["mean_rel"] == 0.5
    assert stats["max_rel"] == 1
    assert stats["worst"] == {
        "index": 1,
        "reference": 0.5,
        "estimated": 0.25,
        "abs_error": 0.25,
        "rel_error": 0.5,
    }


@pytest.mark.parametrize("ref, est", [([], []), ([1], []), ([0], [float("nan")])])
def test_score_invalid_inputs(ref, est):
    with pytest.raises(ValueError):
        score(ref, est)
