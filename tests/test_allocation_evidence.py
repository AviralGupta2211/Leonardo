"""Replay the complete allocation result from the two unchanged control grids."""

from hashlib import sha256
from pathlib import Path

from experiments import allocation_bound_report as allocation
from experiments.lathe_record import read

ROOT = Path(__file__).resolve().parents[1] / "evidence"
DIR = ROOT / "185-allocation"


def test_archive_and_accounting():
    inputs = DIR / "blocks.json"
    output = DIR / "bound.json"
    assert sha256(inputs.read_bytes()).hexdigest() == (
        "8d7e9d2a443f9d504dda9bc0f06996fbfb837a6d2cd04016465a617faefd2047"
    )
    assert sha256(output.read_bytes()).hexdigest() == (
        "1f93cbfcd5ab493b9acbbd4d1a65ac06f5aaa667e5db6dc3f95c6b658dccdd97"
    )
    records = read(inputs)
    result = allocation.report(records)
    assert allocation._encoded(result).encode() == output.read_bytes()
    primary = read(ROOT / "173-reference-pair/panel.json")
    pins = {
        (r["shot"], w["frame"], r["seed"]): w["sha256"]
        for r in primary["runs"]
        if r["samples"] == 2048
        for w in r["writes"]
    }
    disputes = {
        (p["shot"], p["frame"]): p["within"]["2048"]["disagreement_indices"]
        for p in primary["primary"]["poses"]
    }
    for row in records["poses"]:
        view = (row["shot"], row["frame"])
        panel = row["panels"]["2048"]
        assert [pins[*view, seed] for seed in (12011, 14009)] == panel["controls"]
        assert disputes[view] == panel["disputed"]

    for level, low, mid, high, floor, shared in (
        ("64", 5681, 3160, 2003, 1822, 685),
        ("2048", 5811, 2804, 1690, 1525, 541),
    ):
        totals = result["summary"][level]
        assert totals["persistent_both"] == shared
        scores = totals["scores"]
        assert scores["uniform4"]["recurrent"] == low
        assert scores["uniform8"]["recurrent"] == mid
        assert scores["uniform16"]["recurrent"] == high
        assert scores["oracle8"]["recurrent"] == floor
        assert scores["detail"]["recurrent"] > mid
        assert scores["detail"]["charged_spp"] == 12
        for source, pose in zip(records["poses"], result["poses"][level], strict=True):
            failures = list(map(set, source["panels"][level]["failures"]))
            chosen = pose["scores"]
            assert chosen["oracle8"] == chosen["oracle16"]
            assert set.intersection(*failures) == set(pose["persistent"])
            actual = 4 * 1920 * 1080
            for i in failures[0] - set(pose["persistent"]):
                pixels = 128 if i >= 8040 else 256
                actual += (4 if i not in failures[1] else 12) * pixels
            assert actual == chosen["oracle8"]["primaries"]
            assert chosen["random"]["pilot"] == 0
            assert chosen["detail"]["pilot"] == 4 * 1920 * 1080
