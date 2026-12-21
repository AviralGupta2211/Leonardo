"""Portable checks for the optional signed-film collector."""

import pytest

np = pytest.importorskip("numpy")

from experiments.balance_record import FRAMES, rows, stats
from experiments.balance_run import cap_bound, files


def test_signed_errors():
    s = stats(np.array([-1.0, 2.0]), np.array([0.0, 2.0]))
    assert s == {
        "signed_mse": 0.5,
        "signed_mae": 0.5,
        "mean_offset": -0.5,
        "negative_fraction": 0.5,
        "nonnegative_mse": 0.0,
    }


def test_plan():
    all_rows = [r for h in (360, 1080) for r in rows(h)]
    assert len({r[0] for r in all_rows}) == len(all_rows) == 45
    assert files(0, 8) != files(1, 8) != files(1, 4)
    with pytest.raises(ValueError):
        files(2, 32)


def test_cap_separation():
    doc = {
        "objects": [{"poses": [[0, 0, 0, 1, 0, 0, 0]] * 96, "profile": [[0, 0], [1, 0], [0, 1]]}],
        "lights": [{"poses": [[0, 0, 3, 1, 1, 1]] * 96, "radius": 1}],
    }
    assert 0.49 < cap_bound(doc, FRAMES) < 0.51
    doc["lights"][0]["radius"] = 2
    with pytest.raises(ValueError, match="Unsupported cap"):
        cap_bound(doc, FRAMES)
