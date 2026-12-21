import pytest

from experiments.alloy_transfer import SIZE, source
from experiments.relay_record import GRID, TAKES, check_times, config
from experiments.relay_shader import VARIANTS
from experiments.relay_shader import source as generate


def test_matrix_and_flags(tmp_path):
    rows = GRID + TAKES
    assert len({label for label, *_ in rows}) == len(rows) == 25
    assert set(VARIANTS) == {v[-1] for v in GRID}
    for label, spp, mode, it, v in rows:
        full = (label, spp, mode, it, v) in TAKES
        args = config(tmp_path, tmp_path, "original", (label, spp, mode, it, v), full)
        assert args[5] == tmp_path / (label + "original")
        assert args[7] == tmp_path / "kernels" / (v + ".metal")
        assert args[args.index("--frames") + 1] == ("full" if full else "1,48,96")
        for flag, n in (("--mode", mode), ("--samples", spp), ("--iterations", it)):
            assert args[args.index(flag) + 1] == str(n)


def test_shader_generators():
    data = source([0.5] * SIZE).encode()
    generated = {generate(data, v) for v in VARIANTS}
    assert len(generated) == len(VARIANTS)
    assert all(b"film[3*n+p]=" in k and k.count(b"kernel void ") == 3 for k in generated)
    with pytest.raises(ValueError):
        generate(data, "bad")
    with pytest.raises(ValueError):
        generate(b"broken", "color")


def test_parallel_costs():
    r = {
        "frames": [1, 2],
        "setup_s": 0.01,
        "worker": {"wall_s": 0.33},
        "wall_s": 0.5,
        "device": "GPU",
        "writes": [
            {
                "filter_s": 0.0,
                "display_png_s": 0.3,
                "worker": {
                    "device": "GPU",
                    "index": j,
                    "setup_s": 0.01,
                    "gpu_s": 0.09,
                    "pose_s": 0.004,
                    "wall_s": 0.15,
                },
            }
            for j in [1, 2]
        ],
    }
    check_times(r)
    r["writes"][0]["worker"]["pose_s"] = 0.2
    with pytest.raises(ValueError):
        check_times(r)
    r["writes"][0]["worker"]["pose_s"] = 0.004
    r["writes"][0]["display_png_s"] = 0.6
    with pytest.raises(ValueError):
        check_times(r)
    # Each duration fits, but only two writers can run at the same time.
    r["frames"].append(3)
    r["writes"].append(dict(r["writes"][1], worker=dict(r["writes"][1]["worker"], index=3)))
    r["worker"]["wall_s"] = 0.47
    for row in r["writes"]:
        row["display_png_s"] = 0.45
    with pytest.raises(ValueError):
        check_times(r)
    for row in r["writes"]:
        row["display_png_s"] = 0.05
    check_times(r)
