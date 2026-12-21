import math

import pytest

from experiments.lathe_blend import lathe
from experiments.recover_extract import permute_mesh
from experiments.recover_scene import assemble, classify, compose, reject_tests, rotate


def test_pose_composition_and_center():
    k = math.sqrt(0.5)
    form = {"center": [0.1, 0.2, 0.3], "q": [k, k, 0, 0]}
    result = compose([1, 2, 3, k, 0, 0, k], form)
    assert result[:3] == pytest.approx([0.8, 2.1, 3.3])
    assert rotate([0, 0, 1], result[3:]) == pytest.approx([1, 0, 0])


def test_no_fallback_to_source_profile():
    verts, faces, _ = lathe([(0, -0.1), (0.6, -0.1), (0.6, 0.22), (0.5, 0.3), (0, 0.3)])
    meshes = [permute_mesh(verts, faces)]
    proposals = classify(meshes)
    assert proposals[0]["accepted"]
    assert not any(v["accepted"] for v in reject_tests(meshes).values())
    look = {
        "version": 1,
        "name": "test",
        "materials": {"m": {"base": [1, 1, 1], "rough": 0.3, "finish": 0, "metal": 0}},
        "objects": [
            {"id": "a", "material": "m", "profile": None, "poses": [[0, 0, 0, -1, 0, 0, 0]] * 96}
        ],
        "lights": [{"id": "bulb", "radius": 0.8, "poses": [[5, 5, 5, 1, 1, 1]] * 96}],
        "camera": [[1, -6, 3, 0, 0, 0, 33]] * 96,
    }
    src = [{"id": "a", "mesh": 0, "poses": [[0, 0, 0, 1, 0, 0, 0]] * 96}]
    built = assemble(look, proposals, src, ["bulb"])
    assert max(r for r, _ in built["objects"][0]["profile"]) == pytest.approx(0.6)
    assert look["objects"][0]["profile"] is None
    with pytest.raises(ValueError, match="assignments"):
        assemble(look, proposals, [{**src[0], "mesh": -1}], ["bulb"])
    with pytest.raises(ValueError, match="Partial"):
        assemble(look, [{"accepted": False}], src, ["bulb"])
    src[0]["poses"][56] = [0.001, 0, 0, 1, 0, 0, 0]
    with pytest.raises(ValueError, match="motion differs"):
        assemble(look, proposals, src, ["bulb"])
    src[0]["poses"][56] = [0, 0, 0, 0, 0, 1, 0]
    with pytest.raises(ValueError, match="motion differs"):
        assemble(look, proposals, src, ["bulb"])


def test_prism_stays_polygonal(monkeypatch):
    from experiments import lathe_blend

    monkeypatch.setattr("experiments.lathe_blend.SEGMENTS", 3)
    monkeypatch.setattr(lathe_blend, "CIRCLE", lathe_blend.circle(0))
    monkeypatch.setattr(lathe_blend, "MIDPOINTS", lathe_blend.circle(0.5))
    verts, faces, _ = lathe([(0, 0), (2, 0), (2, 1), (0, 1)])
    result = classify([permute_mesh(verts, faces)])[0]
    assert not result["accepted"] and "tessellation" in result["reason"]
