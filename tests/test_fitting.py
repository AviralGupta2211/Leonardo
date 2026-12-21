import random
from pathlib import Path

import pytest

from leonardo.fitting import Mount, Pose, interferes, solve
from leonardo.swept import collisions

ROOT = "ground bed box 350 300 10 oak\n"
CROSS = (
    ROOT
    + """fit rail box 10 10 10 navy onto bed top 0 0 0 0
fit cursor box 10 10 10 brass onto bed top -100 0|20 200 0"""
)
BACK = (
    ROOT
    + """fit x box 40 40 40 teal onto bed top 0|80 0 0 0
fit y box 40 40 40 navy onto bed top 0 0 0 0"""
)


def test_crossing_and_controls():
    assert solve(CROSS.replace("0|20", "0"))["status"] == "infeasible"
    r = solve(CROSS)
    assert r["rejections"] == {"collision:rail": 1}
    assert r["decisions"][-1]["offset_mm"] == [-100, 20]
    assert len(r["decisions"]) == r["clause_count"]
    assert solve(CROSS.replace("0|20", "10"))["status"] == "verified"
    assert solve(CROSS.replace("200 0", "800 0"))["status"] == "infeasible"


def test_backtracking_and_budget():
    r = solve(BACK)
    assert r["backtracks"] == 1
    assert r["status"] == "verified"
    assert r["decisions"][1]["offset_mm"] == [80, 0]
    assert r == solve(BACK)
    r = solve(BACK, budget=2)
    assert r["status"] == "budget" and r["plan"] is None and not r["decisions"]


@pytest.mark.parametrize(
    "field,invalid",
    [
        ("cursor", "rail"),
        ("cursor", "Bad"),
        ("brass", "grey"),
        ("bed top", "unknown top"),
        (" 10 brass", " 0 brass"),
        (" -100", " 3.5"),
        ("0|20", "0|"),
        ("fit", "add"),
        ("top", "above"),
    ],
)
def test_no_silent_clause_drops(field, invalid):
    with pytest.raises(ValueError, match="line"):
        solve(CROSS.replace(field, invalid))


def test_free_slots_and_face():
    r = solve(ROOT + "fit ear box 50 50 10 teal onto bed bottom|left * * 0 0")
    assert r["status"] == "verified"
    assert r["decisions"][-1]["face"] == "left"
    assert "below_ground" in r["rejections"]


def test_grid_envelope_against_independent_verifier():
    rng = random.Random(472)

    def xyz(lo, hi):
        return tuple(rng.randint(lo, hi) for _ in range(3))

    for _ in range(500):
        poses = []
        rows = []
        for label in "ab":
            size = xyz(2, 50)
            center = xyz(-55, 55)
            move = xyz(-125, 125)
            poses.append(Pose(Mount(1, label, "box", size, "oak"), center, move))
            rows.append(
                {
                    "id": label,
                    "size": [n / 4000 for n in size],
                    "shape": "box",
                    "start": [n / 4000 for n in center],
                    "end": [(n + d) / 4000 for n, d in zip(center, move, strict=True)],
                }
            )
        assert interferes(*poses) == bool(collisions({"parts": rows}))


def test_revision_additive_and_stable():
    path = Path(__file__).parents[1] / "experiments/mounts"
    s = (path / "scanner.fit").read_text()
    a = solve(s)
    b = solve(s + "\n" + (path / "add.fit").read_text())
    assert a["status"] == b["status"] == "verified"
    assert a["rejections"] and len(a["decisions"]) == 16
    assert all(p in b["plan"]["parts"] for p in a["plan"]["parts"])
    assert len(b["decisions"]) == 18
