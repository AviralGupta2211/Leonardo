import copy
import json
from pathlib import Path

import pytest

from experiments.halo_record import MATRIX, enforce, verify_comparison

STUDY = json.loads(
    (Path(__file__).resolve().parents[1] / "evidence/35-halo/study.json").read_text()
)


def test_frozen_matrix():
    rows = STUDY["runs"]
    assert rows.keys() == MATRIX.keys()
    for name, row in rows.items():
        source = rows["sil" if MATRIX[name].scene == "silver" else "links"]["scene_sha256"]
        enforce(row, MATRIX[name], source, rows["sil"]["binary_sha256"])


@pytest.mark.parametrize(
    "label,field,value",
    [
        ("hd256b", "seed", 37),
        ("hd256", "samples", 128),
        ("hd64", "denoise", False),
        ("hd64", "adaptive", 0.0),
        ("ref128", "frames", [1, 48, 95]),
        ("silverCheap", "size", [640, 360]),
        ("silverCheap", "frames", [48]),
        ("silverCheap", "grid", 4),
        ("silverHQ", "binary_sha256", "unregistered"),
        ("silverHQ", "scene_sha256", "wrong"),
        ("silverHQ", "threads", 4),
        ("silverHQ", "backend", "cycles"),
    ],
)
def test_reject_wrong_configuration(label, field, value):
    row = STUDY["runs"][label]
    with pytest.raises(ValueError, match="configuration"):
        enforce(
            {**row, field: value},
            MATRIX[label],
            row["scene_sha256"],
            STUDY["runs"]["sil"]["binary_sha256"],
        )


def test_replayed_comparison_excludes_only_time():
    measured = {
        "wall_s": 1.0,
        "min_block_ssim": 0.21,
        "summary": {"passed": False, "frames": 96},
        "rows": [{"frame": f, "min_block_ssim": 0.21} for f in range(1, 97)],
    }
    verify_comparison({**measured, "wall_s": 0.9}, measured)
    compromised = copy.deepcopy(measured)
    compromised["summary"]["passed"] = True
    with pytest.raises(ValueError, match="pixel replay"):
        verify_comparison(compromised, measured)
    for bad in (
        [],
        measured["rows"][:-1],
        [{**r, "min_block_ssim": 1.0} for r in measured["rows"]],
    ):
        with pytest.raises(ValueError, match="pixel replay"):
            verify_comparison({**measured, "rows": bad}, measured)
