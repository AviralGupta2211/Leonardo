import math
import struct

import pytest

from experiments.halo_record import enforce
from experiments.halo_scene import pose
from experiments.prism_record import MATRIX, PAIRS
from experiments.prism_run import check, pack


def test_shape_boundaries_and_double_precision():
    for i in (1, 45, 96):
        for name in ("orbit", "arc"):
            p = pose(i, name)
            raw = pack(p)
            assert len(raw) == 192 * 8
            values = struct.unpack("<192d", raw)
            assert values[:3] == tuple(p["eye"])
            assert values[13:15] == (len(p["objects"]), len(p["lights"]))
            assert values[15:18] == tuple(p["objects"][0]["center"])
            n = 15 + 10 * len(p["objects"]) + 7 * len(p["lights"])
            assert not any(values[n:])


def test_cost_integrity():
    row = {
        "device": "unit",
        "frame": 1,
        "gpu_s": 0.04,
        "wall_s": 0.12,
        "primary": 128,
        "repair_s": 0.018,
        "repaired": 0,
    }
    check(row, 1, 128, 0)
    check(row, 1, 128, 9)
    check({**row, "primary": 128 * 16}, 1, 128, 4)
    check({**row, "primary": 128 + 16 * 3, "repaired": 1}, 1, 128, 12)
    for bad in [
        {"frame": 0},
        {"device": ""},
        {"primary": 127},
        {"primary": 129},
        {"gpu_s": math.inf},
        {"repaired": 1},
        {"repair_s": math.nan},
        {"repaired": 129},
    ]:
        with pytest.raises(ValueError):
            check({**row, **bad}, 1, 128, 11)
    with pytest.raises(ValueError):
        check({**row, "repaired": 1, "primary": 144}, 1, 128, 9)
    for mode in (11, 12):
        with pytest.raises(ValueError, match="adaptive ray count"):
            check({**row, "repaired": 1, "primary": 144}, 1, 128, mode)
        check({**row, "repaired": 1, "primary": 160}, 1, 128, mode)


def test_vertical_after_float_conversion():
    p = pose(1, "orbit")
    x, y, z = p["eye"]
    p["target"] = [x + 1e-9, y, z - 1]
    with pytest.raises(ValueError):
        pack(p)


def test_consistent_runs_and_transfer_contract():
    assert {i for pair in PAIRS for i in pair} == MATRIX.keys()
    for ref, trial in PAIRS:
        a, b = MATRIX[ref], MATRIX[trial]
        assert a.backend == "native" and a.budget == 4 and b.backend == "METAL"
        assert a.full and b.full and a.scene == b.scene and a.height == b.height
    spec = MATRIX["orbitTransfer"]
    assert spec.height == 1080 and spec.budget == 12 and spec.scene == "chain"
    row = {
        "scene_sha256": "abc",
        "size": [1920, 1080],
        "frames": list(range(1, 97)),
        "backend": "METAL",
        "grid": 12,
        "code": {"binary": "def"},
        "wall_s": 1.0,
    }
    enforce(row, spec, "abc", row["code"])
    with pytest.raises(ValueError):
        enforce(row, spec, "abc", {"binary": "other"})
