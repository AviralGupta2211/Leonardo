from copy import deepcopy

import pytest

from experiments.frameguard_record import compare_poses, framing, solve_again


def projection(z):
    return {
        "objects": [],
        "triangles": "t",
        "sky": [0] * 3,
        "frames": [
            {
                "frame": i,
                "lights": [],
                "transforms": [],
                "camera": [0, 0, z, 0.5, 0, 0, -1, 0, 1, 0, 0, 0, 0, 1, 0, 0],
            }
            for i in range(1, 97)
        ],
    }


def test_accept_only_dolly():
    before = projection(2)
    after = projection(2.5)
    compare_poses(before, after, 0.5)
    for field in ("camera", "transforms", "lights"):
        bad = deepcopy(after)
        bad["frames"][44][field].append(51)
        with pytest.raises(ValueError):
            compare_poses(before, bad, 0.5)
    with pytest.raises(ValueError):
        compare_poses(before, after, 0.51)


def test_margin_audit():
    rows = [{"frame": j, "bounds": [0.05, 0.05, 0.95, 0.95]} for j in range(1, 97)]
    rows[17]["bounds"][0] = -0.02
    rows[19]["bounds"][1] = 0.01
    report = {"wheels": {"part": {"screen_bounds": rows}}}
    t = framing(report)["part"]
    assert (t["outside"], t["short"], t["frame"]) == (1, 2, 18)
    rows.pop()
    with pytest.raises(ValueError):
        framing(report)


def test_exported_support(tmp_path):
    np = pytest.importorskip("numpy")
    scene = projection(2)
    for f in scene["frames"]:
        f["transforms"] = [[1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]]
    scene["objects"] = [{"name": "driver", "offset": 0, "count": 1}]
    triangles = np.zeros((8, 4), np.float32)
    triangles[0, 0] = 1.5
    triangles[1, 1] = 0.5
    path = tmp_path / "tri.bin"
    triangles.tofile(path)
    d = solve_again(scene, path, ["driver"])
    assert d["support"] == pytest.approx(1.5 / (0.5 * 0.93) - 2)
    with pytest.raises(ValueError):
        solve_again(scene, path, ["missing"])
