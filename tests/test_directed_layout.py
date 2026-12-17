"""Host checks for explicit object directions in strict directed briefs."""

import json
from pathlib import Path

import pytest

from leonardo.studio import intent, language, tabletop


@pytest.mark.parametrize(
    "brief",
    [
        "Dominoes topple from right to left.",
        "A right‑to‑left domino cascade.",
        "A row of green tiles toppling from the right to the left on a dark surface.",
        "Blocks fall leftwards.",
        "The rightmost domino tips first.",
        "A row of dominoes moving from right to left.",
        "Dominoes fall from back to front.",
        "Pan right as the dominoes topple to the left. Light from the left.",
    ],
)
def test_strict_domino_motion_must_match_cascade(brief):
    with pytest.raises(ValueError, match="domino.*left to right"):
        intent.parse(brief, strict=True)


@pytest.mark.parametrize(
    "brief",
    [
        "Dominoes topple from left to right. Pan slowly from right to left.",
        "Pan left over a row of tiles falling rightwards. Light from the right.",
        "A row of dominoes. The camera moves right to left.",
        "Dominoes topple as sunlight moves from right to left.",
        "Pull back from the row of dominoes. The first tile on the left tips.",
    ],
)
def test_strict_domino_direction_is_independent_of_camera_and_light(brief):
    shot = intent.parse(brief, strict=True)
    assert shot == intent.parse(brief)
    assert shot["subjects"] == ["domino"]
    assert shot.get("direction") == (-1 if shot["camera"] == "pan" else None)


def test_strict_reverse_placement_reports_required_v1_order():
    brief = "A red bowl right of a blue vase"
    with pytest.raises(ValueError, match="placement.*vase.*bowl"):
        intent.parse(brief, strict=True)
    legacy = intent.parse(brief)
    assert legacy["subjects"] == ["bowl", "vase"]
    with pytest.raises(ValueError, match="first mention"):
        language.validate(dict(legacy, subjects=["vase", "bowl"]))


@pytest.mark.parametrize(
    "brief",
    [
        "A blue vase left of a red bowl.",
        "A blue urn on the left and a red dish on the right.",
        "A blue vase and a red bowl. Place the bowl to the right of the vase.",
        "Pan left past a blue vase and a red bowl. Hard light from the right.",
    ],
)
def test_strict_layout_matches_actual_vessel_centers(brief):
    shot = intent.parse(brief, seed=9, strict=True)
    assert shot["brief"] == brief and shot["seed"] == 9
    assert language.validate(json.loads(json.dumps(shot))) == shot
    centers, _ = tabletop._layout(shot["subjects"])
    positions = dict(zip(shot["subjects"], centers, strict=True))
    assert positions["vase"][0] < positions["bowl"][0]
    assert shot["art"]["palette"] == {"bowl": "red", "vase": "blue"}


def test_strict_three_vessels_use_the_middle_slot():
    brief = "A blue vase, red bowl and a mug. Place the bowl between the vase and the mug."
    shot = intent.parse(brief, strict=True)
    assert shot["subjects"] == ["vase", "bowl", "mug"]
    assert shot["art"]["palette"] == {"vase": "blue", "bowl": "red"}


@pytest.mark.parametrize(
    "brief",
    [
        "Set a red bowl to the right of a tall blue urn.",
        "A mug on the right and a vase on the left.",
        "A bowl and a mug. The mug is left of the bowl.",
        "A bowl behind a vase.",
        "A bowl above a tall vase.",
        "A vase between a mug and a bowl.",
        "A bowl and a vase. Place the bowl to the right of the vase.",
        "Put the mug in front of the teapot.",
        "A vase on the left.",
        "A mug with its handle pointing left.",
    ],
)
def test_strict_refuses_unsupported_placement(brief):
    with pytest.raises(ValueError, match="placement"):
        intent.parse(brief, strict=True)


def test_strict_preserves_disclosed_shots_and_default_remains_compatible():
    path = Path(__file__).resolve().parents[1] / "evidence/09-study/initial/sealed.json"
    for brief in json.loads(path.read_text()).values():
        assert intent.parse(brief, strict=True) == intent.parse(brief)
    brief = "A row of green tiles toppling from right to left on a dark surface."
    assert intent.parse(brief)["subjects"] == ["domino"]
    assert language.interpret("Dominoes fall right to left")["subjects"] == ["domino"]
