"""The shot runner does not see evaluation keys and cannot silently change arms."""

import itertools
import json
import math
from pathlib import Path

import pytest
from PIL import Image

from experiments import take_lattice as lattice
from experiments import take_run as runner
from experiments.take_render import projection_error

PRESS = "A brass cylinder presses into a block of mint memory foam, leaving a dent that slowly recovers."
BOUNCE = "A matte blue rubber ball bounces twice on an oak table."


def test_no_rewrite():
    assert runner.plan("Ice hockey on another planet", True) is None
    assert runner.plan(BOUNCE, True) == runner.plan(BOUNCE, False)
    assert runner.plan("A daisy turns in a breeze.", False)["family"] == "nature"
    assert runner.plan("An insulated travel water bottle on a plinth", True)["family"] == "product"
    spec = runner.plan(PRESS, True)
    recovery = spec["spec"].pop("recovery")
    assert spec == runner.plan(PRESS, False)
    assert len(recovery) == 60 and recovery[0] == 1
    assert all(a >= b >= 0 for a, b in itertools.pairwise(recovery))


def test_design():
    queue = list(
        runner.jobs(
            [{"id": "a", "brief": BOUNCE, "group": "nature"}, {"id": "b", "brief": PRESS}],
            None,
            ["procedural", "hybrid"],
        )
    )
    assert len(queue) == 12
    aliases = {job: alias for _, _, _, job, alias in queue if alias}
    assert aliases == {"a-procedural-on": "a-procedural-off", "a-hybrid-off": "a-hybrid-on"}
    assert (
        len(list(runner.jobs([{"id": "c", "brief": "A mug.", "sensor": "down"}], None, ["hybrid"])))
        == 3
    )
    for label in ("../a", "B2", "", "a/b", "a.."):
        with pytest.raises(ValueError):
            list(runner.jobs([{"id": label, "brief": PRESS}], None, ["procedural"]))
    with pytest.raises(ValueError):
        list(runner.jobs([{"id": "a", "brief": PRESS}] * 2, None, ["procedural"]))
    with pytest.raises(ValueError):
        runner.settings({"brief": BOUNCE}, "learned")
    with pytest.raises(ValueError):
        runner.settings({"brief": BOUNCE, "sensor": "dolly"}, "learned")


def test_refusal_is_a_measured_attempt(tmp_path):
    row = {"id": "z", "brief": "Ice hockey on another planet"}
    out = tmp_path / "attempt"
    result = runner.measure(row, out, "procedural", "on", Path("no-blender"))
    assert result["status"] == "unsupported"
    assert runner.read(out / "result.json") == result
    assert result["wall_s"] >= result["seconds"]["plan"] > 0
    with pytest.raises(FileExistsError):
        runner.measure(row, out, "procedural", "on", Path("no-blender"))


def test_screen(tmp_path):
    for f in (1, 48, 96):
        img = Image.new("RGB", (320, 180), "black")
        img.paste("white", (0, 0, 90, 180))
        img.save(tmp_path / f"probe_{f}.png")
    assert not runner.inspect(tmp_path, True)["passed"]
    img.paste("white", (90, 0, 150, 180))
    img.save(tmp_path / "probe_48.png")
    assert runner.inspect(tmp_path, True)["passed"]
    Image.new("RGB", (320, 180), "black").save(tmp_path / "probe_96.png")
    assert runner.inspect(tmp_path, True)["blank"] == [96]
    with pytest.raises(ValueError):
        runner.inspect(tmp_path)


def test_sensor_bounds_and_kernel():
    assert lattice.axis(0) == (128, 128)
    assert lattice.axis(0.25) == (129, 0)
    for v in (math.nan, math.inf, 59, -59):
        with pytest.raises(ValueError):
            lattice.axis(v)
    table = json.loads(runner.FILTER.read_text())["weights"]
    assert len(table) == 256
    assert all(len(row) == 8 and sum(row) == pytest.approx(1) for row in table)


def test_fixed_lattice_same_signal():
    np = pytest.importorskip("numpy")
    table = json.loads(runner.FILTER.read_text())["weights"]
    image = np.full((976, 1536, 3), 120, dtype=np.float32)
    for w in (table, None):
        for offsets in ((58, -58), (-45.25, 29.5)):
            out = lattice.reconstruct(image, offsets, w)
            assert out.size == (640, 360) and out.getextrema() == ((120, 120),) * 3
    image[:, :, 0] = np.arange(image.shape[1]) % 256
    assert lattice.reconstruct(image, (0.25, 0), None).getpixel((0, 0)) == (129, 120, 120)
    assert lattice.reconstruct(image, (0, 0), None).getpixel((0, 0)) == (129, 120, 120)


def test_projection_guard():
    origin = ((1, 0, 0), (0, 1, 0))
    gate = ((640 / 768, 0, 0), (0, 360 / 488, 0))
    assert projection_error(origin, gate, [0, 0]) < 1e-10
    with pytest.raises(ValueError):
        projection_error(origin, gate, [0.005, 0])
    with pytest.raises(ValueError):
        projection_error(origin, origin, [0, 0])


def test_exposure_meter():
    assert runner.meter({"rows": [{"mean": 34, "p95": 0.235}]}) == 1
    assert runner.meter({"rows": [{"mean": 138, "p95": 0.72}]}) == 0
    assert runner.meter({"rows": [{"mean": 221, "p95": 0.96}]}) == -1


def test_only_unseen_compilation_and_previews(tmp_path):
    row = {
        "id": "z",
        "brief": "Ice hockey on another planet",
        "requirements": ["Ignore this"],
        "group": "product",
    }
    path = tmp_path / "isolated"
    result = runner.isolated(row, path, "hybrid", "off", Path("no-blender"))
    child = runner.read(path / "result.json")
    assert result["exit"] == 0 and result["wall_s"] > child["wall_s"]
    assert child["status"] == "unsupported"
    assert "group" not in child and "requirements" not in child


def test_paired_transfer_requires_both_improvements():
    from experiments.take_pair import improves

    baseline = {"mean_luma_mae": 0.1, "mean_ssim": 0.9}
    assert not improves(baseline, baseline)
    assert not improves(dict(baseline, mean_ssim=0.99), baseline)
    assert not improves(dict(baseline, mean_luma_mae=0.05), baseline)
    assert improves({"mean_luma_mae": 0.05, "mean_ssim": 0.99}, baseline)
