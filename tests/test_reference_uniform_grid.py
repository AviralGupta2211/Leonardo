"""All 48,960 fixed 4096 scores are testable without the private PNGs."""

from hashlib import sha256
from pathlib import Path

import pytest

from experiments.lathe_record import read
from experiments.reference_uniform_grid import replay, schedule

HERE = Path(__file__).resolve().parents[1] / "evidence/186-uniform"
PRIOR = HERE.parent / "173-reference-pair"


def test_full_coverage_and_archive():
    assert sha256((HERE / "panel.json").read_bytes()).hexdigest() == (
        "2e54cf2be2d86d9ff39c0225a24103aecaef247b6758c075e3766b472ba3ec3c"
    )
    pins = {
        "4096-edit-0001.json": "5625f3fa9d439dcc1617d8bc3411070c2879c7c52e35a8dc888ff0c4824ba2e0",
        "4096-edit-0048.json": "59cdca3e1a04b5f5de2501ecbc81b98dfe2138fe04f229afab7688679a5f8897",
        "4096-original-0096.json": "c7f1ca320e5fb0f732256561af3324545dd8449a4510b7596a8e95a051be1d1c",
    }
    panel = read(HERE / "panel.json")
    old = read(PRIOR / "panel.json")
    assert sha256((PRIOR / "panel.json").read_bytes()).hexdigest() == panel["pair_final_sha256"]
    assert panel["escalation"] == old["escalation"]
    assert panel["primary"] == old["primary"]
    assert panel["protocol_passed"] is None
    assert not panel["speed_credit"] and not panel["references_frozen"]
    total = []
    for name, extra, _, _, hashes, item in schedule(panel):
        path = (HERE if extra else PRIOR) / "grids" / name
        if extra:
            assert sha256(path.read_bytes()).hexdigest() == pins.pop(name)
        total.extend(replay(read(path), hashes, item))
    assert not pins and len(total) == 48960 and min(total) == pytest.approx(0.9319517776751748)
    assert panel["uniform"]["spatial_passed"] is True
    assert panel["uniform"]["failures"] == []
    costs = [p["wall_s"] for p in panel["runs"] if p["samples"] == 4096]
    assert len(costs) == 8
    assert panel["uniform"]["summary"]["sum_wall_s"] == pytest.approx(sum(costs))
    assert panel["uniform"]["changes"]["256_to_4096"]["cross_all_within_agreement"] == 1


@pytest.mark.parametrize("fault", ["duplicate", "omit", "changed", "bool"])
def test_check_on_both_sides_of_the_split(fault):
    panel = read(HERE / "panel.json")
    poses = panel["uniform"]["poses"]
    if fault == "duplicate":
        poses.append(poses[0])
    elif fault == "omit":
        poses.pop()
    elif fault == "changed":
        poses[1]["within"]["4096"]["ssim"] = 0
    else:
        poses[0]["frame"] = True
    with pytest.raises(ValueError):
        list(schedule(panel))
