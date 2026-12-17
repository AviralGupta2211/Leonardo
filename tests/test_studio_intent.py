"""Host-only regression and transfer tests for directed shot planning."""

import json
from pathlib import Path

import pytest

from leonardo.studio.intent import parse, validate_art
from leonardo.studio.language import interpret, validate


def test_disclosed_study_directions():
    path = Path(__file__).resolve().parents[1] / "evidence/09-study/initial/sealed.json"
    briefs = json.loads(path.read_text())
    shots = {key: parse(brief) for key, brief in briefs.items()}
    for key, shot in shots.items():
        assert shot["brief"] == briefs[key]
        assert validate(json.loads(json.dumps(shot))) == shot
        assert not shot["moving_light"]
        assert "direction" not in shot

    mug = shots["p1"]
    assert (mug["camera"], mug["light"], mug["speed"]) == ("push", "daylight", 0.6)
    assert mug["art"] == {"palette": {"mug": "cobalt"}, "surface": "pale_wood", "sun": "left"}
    pair = shots["p2"]
    assert pair["subjects"] == ["bowl", "vase"]
    assert (pair["camera"], pair["speed"]) == ("orbit", 0.6)
    assert pair["art"] == {
        "palette": {"bowl": "ivory", "vase": "rust"},
        "surface": "charcoal",
        "sun": "overhead",
        "light_quality": "soft",
    }
    woods = shots["n1"]
    assert woods["subjects"] == ["forest"]
    assert (woods["camera"], woods["light"], woods["art"]["sun"]) == ("pan", "sunset", "low")
    lake = shots["n2"]
    assert lake["subjects"] == ["lake", "mountain"]
    assert (lake["camera"], lake["light"]) == ("pull", "sunset")
    assert lake["art"] == {
        "eye": "low",
        "still_water": True,
        "sky": "peach",
        "palette": {"mountain": "charcoal"},
    }
    ball = shots["k1"]
    assert (ball["camera"], ball["count"]) == ("locked", 1)
    assert ball["art"] == {
        "palette": {"bounce": "red"},
        "eye": "side",
        "surface": "pale",
        "light_quality": "soft",
        "bare_ground": True,
    }
    row = shots["k2"]
    assert row["camera"] == "locked"
    assert row["art"] == {
        "palette": {"domino": "ivory"},
        "surface": "green_felt",
        "eye": "high",
        "sun": "side",
        "light_quality": "hard",
    }


def test_timing_is_not_speed_or_count_and_raw_text_survives():
    brief = "  One continuous 6‑second take at 30 FPS.\nPan slowly left past two teal spheres bouncing. "
    plan = parse(brief, seed=0)
    assert plan == dict(
        interpret("pan slowly left past two teal spheres bouncing", seed=0),
        brief=brief,
        art={"palette": {"bounce": "teal"}},
    )


def test_placement_direction_is_not_light_or_pan_direction():
    shot = parse(
        "Place a silver flask to the right of a tall navy blue urn and a cream teacup. "
        "On dark oak, leave space between their silhouettes. Use hard light from the left. "
        "The camera pans right."
    )
    assert shot["subjects"] == ["bottle", "vase", "mug"]
    assert shot["camera"] == "pan" and "direction" not in shot
    assert shot["art"] == {
        "palette": {"bottle": "silver", "vase": "navy", "mug": "cream"},
        "surface": "dark_wood",
        "sun": "left",
        "light_quality": "hard",
    }


def test_independent_sky_edit_preserves_scene():
    brief = (
        "At water level, dolly back over a calm pond. Distant black ridges rise behind it. "
        "The sky is lavender at twilight."
    )
    plan = parse(brief)
    assert plan["art"] == {
        "still_water": True,
        "sky": "lavender",
        "eye": "low",
        "palette": {"mountain": "black"},
    }
    assert plan["camera"] == "pull" and plan["light"] == "sunset"
    revised = brief.replace("lavender", "orange")
    assert parse(revised) == dict(plan, brief=revised, art=dict(plan["art"], sky="orange"))


@pytest.mark.parametrize(
    "contact",
    [
        "onto the dark ground",
        "on a stone floor",
        "against the bare surface",
        "off a smooth white floor",
        "to the ground",
        "onto a concrete slab",
    ],
)
def test_bounce_supports(contact):
    shot = parse(f"Drop an orange rubber sphere {contact}. Film from above.")
    assert shot["subjects"] == ["bounce"] and shot["count"] == 1
    assert shot["art"]["bare_ground"] is True
    assert shot["art"]["palette"] == {"bounce": "orange"}
    assert shot["art"]["eye"] == "high"


def test_view_and_illumination_have_separate_targets():
    plan = parse("Side view of a gold pendulum. Soft light comes from above.")
    assert plan["art"] == {
        "palette": {"pendulum": "gold"},
        "eye": "side",
        "sun": "overhead",
        "light_quality": "soft",
    }
    assert not parse("A rubber ball bounces above a dark floor.")["art"].get("bare_ground")
    assert parse("A slow orbit around a vase. Sunlight sweeps across the table.")["moving_light"]


def test_unadorned_shot_and_editable_controls():
    old = interpret("a lake and mountains")
    assert parse(old["brief"]) == old and "art" not in old
    art = {"still_water": False, "bare_ground": False, "palette": {"lake": "teal"}}
    assert validate_art(art, "landscape", old["subjects"]) is art
    assert validate(dict(old, art=art))["art"] == art
    assert validate(dict(old, art={}))["art"] == {}


@pytest.mark.parametrize(
    "art",
    [
        None,
        [],
        "red",
        {1: "red"},
        {"frames": 96},
        {"palette": []},
        {"palette": {"cup": "red"}},
        {"palette": {"bowl": "red"}},
        {"palette": {"mug": []}},
        {"palette": {"mug": "golden"}},
        {"sky": "mist"},
        {"sky": None},
        {"surface": "oak"},
        {"eye": "overhead"},
        {"sun": "high"},
        {"light_quality": []},
        {"bare_ground": 1},
        {"still_water": "false"},
    ],
)
def test_closed_art_schema(art):
    with pytest.raises(ValueError):
        validate(dict(interpret("a mug"), art=art))


@pytest.mark.parametrize(
    "brief",
    [
        None,
        "",
        " ",
        "a cup\0",
        "a passing train",
        "a red car by a lake",
        "a mug and a cat",
        "a silver robot bouncing",
        "a lake and a bottle",
        "a ball and dominoes",
        "two tea cups",
        "four rolling balls",
        "pan then orbit a lake",
        "a vase at 3x",
        "a red cup on dark wood and a pale tabletop",
        "a vase under soft light and hard light",
    ],
)
def test_reject_unrepresentable_shots(brief):
    with pytest.raises(ValueError):
        parse(brief)


def test_later_color_references_are_not_new_objects():
    plan = parse("A flask next to a teapot on stone. Paint the flask gold and the teapot navy.")
    assert plan["subjects"] == ["bottle", "teapot"]
    assert plan["art"] == {"palette": {"bottle": "gold", "teapot": "navy"}, "surface": "stone"}
    with pytest.raises(ValueError):
        parse("A flask and another gold flask.")


def test_woodland_detail_and_light_do_not_change_pan_direction():
    plan = parse(
        "Pan left through an evergreen grove at dawn. "
        "Sunbeams from the right cut between branches and trunks."
    )
    assert plan["subjects"] == ["forest"]
    assert (plan["light"], plan["art"]["sun"], plan["direction"]) == ("sunset", "right", -1)


def test_kinetic_shadows_are_not_a_moving_lamp():
    plan = parse(
        "A row of green tiles toppling from right to left on a dark surface. "
        "The first block tips. Long shadows move across the ground."
    )
    assert plan["subjects"] == ["domino"]
    assert plan["art"] == {"palette": {"domino": "green"}, "surface": "dark"}
    assert not plan["moving_light"] and "direction" not in plan
