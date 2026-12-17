import itertools
from copy import deepcopy

import pytest

from experiments import radiance as lab
from leonardo.studio.runtime import read


def test_smooth_ramp():
    e = lab.ramp(96)
    assert len(e) == 96 and e[0] == -0.5 and e[-1] == 0.5
    assert all(x < y for x, y in itertools.pairwise(e))
    assert e[1] - e[0] < e[48] - e[47]
    assert sum(e) == pytest.approx(0, abs=1e-12)
    with pytest.raises(ValueError):
        lab.ramp(1)


def test_errors_are_charged_and_never_overwritten(tmp_path):
    source, out = tmp_path / "missing", tmp_path / "result"
    with pytest.raises(FileNotFoundError):
        lab.experiment(source, out)
    summary = read(out / "summary.json")
    assert summary["status"] == "error" and summary["total_s"] > 0
    with pytest.raises(FileExistsError):
        lab.experiment(source, out)
    assert read(out / "summary.json") == summary


def test_matching_render_context_and_curve_are_required():
    worker = dict.fromkeys(
        (
            "source_sha256",
            "width",
            "height",
            "version",
            "device_name",
            "device",
            "view_transform",
            "look",
            "gamma",
            "display_device",
            "samples",
            "engine",
        ),
        "same",
    )
    worker["frames"] = 5
    row = {"protected": True, "pixels": {"passed": True}, "worker": worker, "curve": lab.ramp(5)}
    stages = {k: deepcopy(row) for k in ("capture", "full", "replay")}
    good = {"protocol_passed": True}
    assert lab.qualify(stages, good)
    assert not lab.qualify(stages, {"protocol_passed": False})
    stages["replay"]["curve"][0] += 1
    assert not lab.qualify(stages, good)
    stages["replay"]["worker"]["look"] = "different"
    with pytest.raises(ValueError):
        lab.qualify(stages, good)
