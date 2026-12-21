"""Check the detail pass against the original mechanical constraints."""

import json
from itertools import pairwise
from math import atan2, hypot, radians

import pytest

from experiments import lathe_ceramic, lathe_vinyl
from experiments.lathe_refine import refine
from experiments.lathe_schema import validate
from tests import test_lathe_ceramic as ceramic
from tests import test_lathe_vinyl as vinyl


def revision(original):
    snapshot = json.dumps(original)
    scene = validate(refine(original))
    assert json.dumps(original) == snapshot
    assert scene == json.loads(json.dumps(scene, allow_nan=False))
    assert scene["camera"] == original["camera"] and scene["lights"] == original["lights"]
    assert scene["camera"][0] is not original["camera"][0]
    assert scene["materials"].keys() == original["materials"].keys()
    parts = {p["id"]: p for p in scene["objects"]}
    for old in original["objects"]:
        new = parts[old["id"]]
        assert new["poses"] == old["poses"] and new["material"] == old["material"]
        assert new["poses"][0] is not old["poses"][0]
    return scene, parts


@pytest.mark.parametrize("single", [False, True])
def test_pressing_and_touchdown(single):
    scene, parts = revision(lathe_vinyl.build(single))
    shot = single, scene, parts
    vinyl.test_rigid_arm_and_clean_touchdown(shot)
    vinyl.test_cue_pad_follows_taper_then_releases(shot)
    vinyl.test_stack_and_adapter_fit(shot)
    assert vinyl.radii(parts["Stylus"])[1] < 0.007
    assert vinyl.radii(parts["Cantilever"])[1] < 0.009
    # The original arm check locates the end cap at 0.042 up the shank.
    # Check that the entire cap still fits inside the narrowed shank.
    _, cap = max((z, r) for r, z in parts["Cantilever"]["profile"])
    shank = parts["Stylus"]["profile"]
    assert max(z for _, z in shank) > 0.042 + cap
    for (r, z), (s, h) in pairwise(shank):
        if z <= 0.042 + cap and h >= 0.042 - cap:
            assert min(r, s) > cap
    assert scene["materials"][parts["Label"]["material"]]["rough"] > 0.65
    assert min(z for _, z in parts["Mat"]["profile"][5:]) > -0.03

    # Track bases sit entirely on the recessed face, clear of the whole cue path.
    record = parts["Record"]
    tracks = [p for name, p in parts.items() if name.startswith("Track")]
    assert len(tracks) == (3 if single else 7)
    limit = min(hypot(*pose[:2]) for pose in parts["Stylus"]["poses"])
    for track in tracks:
        assert track["poses"] == record["poses"] and track["material"] == record["material"]
        (outer, floor), *surface, (inner, bottom) = track["profile"]
        assert outer < limit and -0.0003 < bottom == floor < 0
        assert any(
            z == h == floor and a >= outer > inner >= b
            for (a, z), (b, h) in pairwise(record["profile"])
        )
        for (r, z), (s, h) in pairwise(surface):
            assert 0 < r - s < 0.004 and floor < z <= 0 and z != h
        limit = inner


@pytest.mark.parametrize("trio", [False, True])
def test_smooth_linings_and_low_relief(trio):
    original = lathe_ceramic.build(trio)
    scene, parts = revision(original)
    ceramic.test_cup_seating_and_spacing(scene)
    ceramic.test_applique_tangent_and_separate(scene)
    for old in original["objects"]:
        name = old["id"]
        profile = parts[name]["profile"]
        if name.endswith("Glaze"):
            assert profile[:11] == old["profile"][:11] and profile[-1] == old["profile"][-1]
            angles = [atan2(z - h, r - s) for (r, z), (s, h) in pairwise(profile[10:])]
            assert max(abs(a - b) for a, b in pairwise(angles)) < radians(2)
        elif name.startswith(("Plum", "Heart", "Dew")):
            assert max(z for _, z in profile) < 0.5 * max(z for _, z in old["profile"])
        else:
            assert profile == old["profile"]
    assert len({max(r for r, _ in parts[f"Plum0_{i}"]["profile"]) for i in range(5)}) > 1
