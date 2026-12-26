"""Counterexamples for the Metal diagnostic bench. All portable except optional NumPy."""

from copy import deepcopy
from itertools import product
from math import inf, nan

import pytest

from experiments import (
    alloy_transfer,
    fusion_shader,
)
from experiments import continuation_bench as bench
from experiments import continuation_native as native
from experiments import continuation_run as run
from experiments import continuation_shader as shader
from experiments import continuation_verify as verify


def test_fixed_screen_balanced_by_seed_and_shot():
    jobs = list(bench.plan())
    assert len(jobs) == 24
    assert set(dict(jobs)) == {
        f"{s}-{k}-{a}" for s, k, a in product(bench.SEEDS, bench.SHOTS, bench.ARMS)
    }
    for (name, s), (second, b) in zip(jobs[:12], jobs[:11:-1], strict=True):
        assert name[2:] == second[3:]
        assert s["seed"] != b["seed"] and s["coin_seed"] != b["coin_seed"]
        assert {**s, "seed": b["seed"], "coin_seed": b["coin_seed"]} == b
        assert (s["samples"] == 6) == name.endswith("-extra")
        assert not s["capture"] and s["selected"] == "1,47,48,49,58,59,68,69,96"
        assert s["height"] == 1080
        mock = {**s, "size": [1920, 1080], "frames": bench.frames(s["selected"])}
        if s["policy"] in ("full", "shallow"):
            mock.update(coin_seed=None, probability=None)
        bench.settings_valid(mock, s)
        for key, changed in [
            ("frames", [1, 48, 96]),
            ("size", [640, 360]),
            ("capture", True),
            ("capture", 0),
            ("samples", 8),
            ("coin_seed", 255),
            ("probability", 0.125),
            ("seed", b["seed"]),
        ]:
            with pytest.raises(ValueError, match="experimental condition"):
                bench.settings_valid({**mock, key: changed}, s)


def mock_receipt():
    def row(index):
        return {
            "filter_s": 0,
            "display_png_s": 3,
            "worker": {
                "index": index,
                "device": "GPU",
                "wall_s": 2,
                "pose_s": 0.1,
                "gpu_s": 1.5,
                "setup_s": 0.25,
                "trace_s": 1,
                "reconstruction_span_s": 0.4,
                "display_s": 0.1,
            },
        }

    return {
        "frames": [1, 2],
        "wall_s": 5,
        "setup_s": 0.3,
        "worker": {"wall_s": 4.5, "cpu_s": 8, "peak_rss_bytes": 1},
        "writes": [row(1), row(2)],
    }


def test_overlapping_png_times_and_parallel_cpu_use_are_not_additive():
    r = mock_receipt()
    verify.check_costs(r)
    c = bench.costs(r)
    assert c["all_frames"]["gpu_s"] == 3
    assert c["post_first_median"]["gpu_s"] == 1.5
    assert c["batch_wall_s"] == 5


@pytest.mark.parametrize(
    ("where", "value"),
    [
        ("trace_s", 0),
        ("trace_s", True),
        ("reconstruction_span_s", -1),
        ("display_s", nan),
        ("device", "another GPU"),
        ("gpu_s", 1.6),
        ("pose_s", 0.6),
        ("wall_s", 2.5),
        ("setup_s", 0.252),
    ],
)
def test_bad_timings(where, value):
    r = mock_receipt()
    r["writes"][1]["worker"][where] = value
    with pytest.raises(ValueError):
        verify.check_costs(r)


@pytest.mark.parametrize("key", ["wall_s", "cpu_s", "peak_rss_bytes"])
def test_bad_worker_cost(key):
    for bad in (-1, inf, True):
        r = mock_receipt()
        r["worker"][key] = bad
        with pytest.raises(ValueError):
            verify.check_costs(r)


def test_no_reuse_of_partial_batch(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(run, "run", lambda **params: calls.append(params))
    (tmp_path / list(bench.plan())[-1][0]).mkdir()
    with pytest.raises(ValueError, match="fresh"):
        bench.run(tmp_path, tmp_path)
    assert not calls


def test_only_fixed_worker_supports_the_capture_splice(monkeypatch):
    generated = native.worker()
    assert b"traceTime" in generated and b"raw" in generated
    assert b"fwrite(film.contents, planeBytes, 2, file)" in generated
    assert b"report(device.name" in generated
    monkeypatch.setattr(native.fusion_build, "worker", lambda _: b"unknown")
    with pytest.raises(ValueError, match="Unexpected Fusion worker"):
        native.worker()


def test_individual_gates_change_energy_but_the_quartet_restores_it():
    np = pytest.importorskip("numpy")
    reference = np.array([[0.5, 0.5, 0.5, 0.5], [-1, 0, 1, 0]], dtype=np.float32)
    variants = []
    for j in range(4):
        x = reference.copy()
        x[0] = [0.5 * 4 / (i + 1) if j <= i else 0 for i in range(4)]
        variants.append(x)
    result = verify.validate_arrays(reference, variants)
    assert result["signed_detail_identical"] and max(result["changed_values"]) == 3
    assert result["max_abs"] < 1e-6
    with pytest.raises(ValueError, match="Incomplete"):
        verify.validate_arrays(reference, variants[:-1])
    for k, value in [(0, inf), (0, 0.0), (1, 0)]:
        broken = deepcopy(variants)
        broken[0][k][0] = value
        with pytest.raises(ValueError):
            verify.validate_arrays(reference, broken)


def test_strata_span_coin_quarters_and_count_tickets_exactly():
    lut = alloy_transfer.source([0.3] * alloy_transfer.SIZE).encode()
    fusion = fusion_shader.source(lut)
    programs = [shader.source(fusion, "tiered", 0.25, 37, stratum=s) for s in range(4)]
    assert len(set(programs)) == 4
    assert shader.source(fusion, "tiered", 1, stratum=3) is fusion
    for p in programs:
        assert b"tickets" in p and b"16384" in p and b"65536.0f/float(tickets)" in p
    for i in range(65536):
        assert sorted((i ^ (j << 14)) >> 14 for j in range(4)) == [0, 1, 2, 3]
    with pytest.raises(ValueError):
        shader.source(fusion, "adaptive", stratum=1)
    with pytest.raises(ValueError):
        shader.source(fusion, "tiered", stratum=4)
