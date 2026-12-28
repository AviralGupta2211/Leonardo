"""Check the evidence even when a CI job has no NumPy or renderer."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evidence" / "edge-transfer"
SRC = ROOT / "experiments" / "edge_transfer"


def test_study_and_secondary_pin_source():
    primary, secondary = (
        json.loads((DATA / f"{name}.json").read_bytes()) for name in ("study", "secondary")
    )
    assert primary["source"] == secondary["source"]
    assert secondary["all_rounded_case_metrics_identical"] is True
    assert (
        primary["source"]["translate.cc"]
        == "2356e48c0873afa297fadc089b82859c2642e64a91e04f2bb8083b5dad4f4042"
    )
    assert (
        primary["source"]["crop.py"]
        == "c051b8a161a10ec1dd4fe45f11ed571b6704108240c0fb70491c79070f15e223"
    )
    assert (
        hashlib.sha256((DATA / "PROTOCOL.md").read_bytes()).hexdigest()
        == "a028d1263a190ac739f33ccade7fe2b505f3e5903574ea7ff7a846fbc3e4238e"
    )
    for name, checksum in primary["source"].items():
        assert (
            Path(name).name == name
            and hashlib.sha256((SRC / name).read_bytes()).hexdigest() == checksum
        )
    for group, n in [("development", 8), ("independent", 3)]:
        section = primary[group]
        assert section["resolved"]["pass"] is True and len(section["cases"]) == n
        for case in section["cases"].values():
            assert all(v["frames"] == 24 for v in case.values())
    controls = primary["cycles"]
    assert controls["exposures"] == 18 and controls["samples"] == 1024
    for group in controls["cases"].values():
        for case in group.values():
            assert "mass_drift" not in case
    box = controls["cases"]["BOX"]
    assert box["sharp"]["peak"] == box["continuous"]["peak"] > 0.55
    assert box["seed_difference"]["alpha"] < box["sharp"]["alpha"] < box["continuous"]["alpha"]
    assert box["sharp"]["alpha_excursion"] == 0
    assert "temporal" not in controls["cases"]["BLACKMAN_HARRIS"]["continuous"]
