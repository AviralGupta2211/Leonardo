"""Texture frame recovery must also certify the underlying topology."""

import pytest

from experiments.lathe_blend import lathe
from experiments.recover_extract import permute_mesh
from experiments.recover_fit import fit
from experiments.recover_space import align
from experiments.recover_verify import verify

PROFILE = [[0, 0], [1, 0], [2, 1], [1, 4], [0, 4]]


def example():
    v, f = lathe(PROFILE)[:2]
    mesh = permute_mesh(v, f)
    form = fit(mesh["vertices"], mesh["faces"])
    checked = verify(mesh["vertices"], mesh["faces"], form)
    return mesh, form, checked["scale"]


def test_recenter_and_recheck():
    mesh, form, scale = example()
    local, ack = align(mesh, form, scale)
    assert ack["passed"] and local["profile"] == PROFILE
    assert local["center"] == [0, 0, 0] and local["q"] == [1, 0, 0, 0]
    assert form["center"][2] > 1  # input unchanged
    mesh["faces"][0].reverse()
    with pytest.raises(ValueError):
        align(mesh, form, scale)


def test_ambiguous_frames():
    mesh, form, scale = example()
    with pytest.raises(ValueError, match="Tilted"):
        align(mesh, {**form, "center": [4, 0, 0]}, scale)
    mesh["vertices"].append([4, 0, 0])
    with pytest.raises(ValueError, match="meridian"):
        align(mesh, form, scale)
    mesh["vertices"].pop()
    mesh["vertices"][mesh["vertices"].index([2, 0, 1])][0] += 0.001
    with pytest.raises(ValueError, match="differs"):
        align(mesh, form, scale)
