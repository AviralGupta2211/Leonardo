import json
import math

import pytest

from leonardo.studio.language import interpret, validate


def test_showcase_shot():
    brief = (
        "A slow push in on a glazed ceramic mug, brushed metal spoon and linen "
        "under moving daylight"
    )
    shot = interpret(brief)
    assert shot == {
        "version": 1,
        "brief": brief,
        "family": "tabletop",
        "subjects": ["mug"],
        "camera": "push",
        "light": "daylight",
        "moving_light": True,
        "hue": "default",
        "speed": 0.6,
        "seed": 41,
    }
    assert validate(json.loads(json.dumps(shot, allow_nan=False))) == shot
    assert interpret(brief) == shot


def test_tabletop_props_do_not_add_centerpieces():
    materials = "glazed ceramics, brushed metal and fabric"
    assert interpret(materials)["subjects"] == ["mug"]
    assert interpret(f"{materials}, a vase")["subjects"] == ["vase"]
    shot = interpret("kettle, bowl, cup, brushed teaspoon and folded linen napkin")
    assert shot["subjects"] == ["teapot", "bowl", "mug"]
    with pytest.raises(ValueError):
        interpret("a spoon and a napkin")


@pytest.mark.parametrize(
    ("phrase", "family", "subjects"),
    [
        ("PERFUME flask, tea cups, pots and bottles", "tabletop", ["bottle", "mug", "teapot"]),
        ("perfume", "tabletop", ["bottle"]),
        ("flasks", "tabletop", ["bottle"]),
        ("teapot, teacup, dish and kettle", "tabletop", ["teapot", "mug", "bowl"]),
        ("urn, vase, flacon, demitasse", "tabletop", ["vase", "bottle", "mug"]),
        ("pond, woods, creek, peaks, trees", "landscape", ["lake", "forest", "river", "mountain"]),
        ("rolling hills and pine groves", "landscape", ["mountain", "forest"]),
        ("rebounding sphere", "kinetic", ["bounce"]),
        ("a ball that bounces", "kinetic", ["bounce"]),
        ("toppling tiles", "kinetic", ["domino"]),
        ("falling dominoes", "kinetic", ["domino"]),
        ("swinging weight", "kinetic", ["pendulum"]),
        ("Newton’s cradle", "kinetic", ["pendulum"]),
        ("a marble rolling down a ramp", "kinetic", ["roll"]),
    ],
)
def test_subject_aliases_preserve_first_mention(phrase, family, subjects):
    shot = interpret(phrase)
    assert (shot["family"], shot["subjects"]) == (family, subjects)


@pytest.mark.parametrize(
    ("phrase", "camera", "light", "hue"),
    [
        ("Dolly‑in past the jade cup at noon", "push", "daylight", "green"),
        ("Zoom out from an ivory urn at golden hour", "pull", "sunset", "white"),
        ("Circle the midnight blue vase", "orbit", "daylight", "blue"),
        ("Slide past an amber flask on a cloudy day", "pan", "overcast", "amber"),
        ("Tripod shot of a ruby ball bouncing at night", "locked", "moonlight", "red"),
        ("No camera movement, black teacup in sunlight", "locked", "daylight", "black"),
        ("Still life, forest green mug, pull back at dusk", "pull", "sunset", "green"),
        ("Pan over a lake at blue hour", "pan", "moonlight", "default"),
        ("Locked off, ball rolls left to right", "locked", "daylight", "default"),
    ],
)
def test_camera_light_and_hue_are_independent(phrase, camera, light, hue):
    shot = interpret(phrase)
    assert (shot["camera"], shot["light"], shot["hue"]) == (camera, light, hue)


@pytest.mark.parametrize(
    ("cue", "moving"),
    [
        ("sunlight sweeps across the table", True),
        ("light moves from left to right", True),
        ("shifting shadows", True),
        ("a slowly orbiting light", True),
        ("the sun moves", True),
        ("fixed lighting", False),
        ("no moving shadows", False),
    ],
)
def test_light_motion_does_not_drive_camera(cue, moving):
    shot = interpret(f"A quick pullback from a bottle, {cue}")
    assert shot["moving_light"] is moving
    assert shot["camera"] == "pull"
    assert shot["speed"] > 1.0


def test_speed_only_changes_camera_extent_and_accepts_bounds():
    slow = interpret("slow orbit around a bottle")
    base = interpret("orbit around a bottle")
    assert slow["speed"] < base["speed"]
    assert slow == dict(base, brief=slow["brief"], speed=slow["speed"])
    assert interpret("orbit a bottle at 0.2x", seed=0)["speed"] == 0.2
    assert interpret("orbit a bottle at 2×", seed=1_000_000)["speed"] == 2.0
    assert interpret("orbit a bottle, speed 1.25")["speed"] == 1.25
    assert interpret("camera moves slowly away from the vase")["camera"] == "pull"


@pytest.mark.parametrize(
    ("brief", "count"),
    [
        ("orbit at 1.5x around two bright blue rubber bouncing balls", 2),
        ("bouncing spheres", 3),
        ("3 small red rubber balls bounce", 3),
        ("a rolling marble", 1),
        ("a pair of rolling marbles", 2),
        ("rolling balls at speed 1", 2),
    ],
)
def test_ball_count_is_part_of_the_plan(brief, count):
    shot = interpret(brief)
    assert type(shot["count"]) is int and shot["count"] == count
    assert validate(json.loads(json.dumps(shot))) == shot


def test_speed_before_subject_is_not_a_count():
    shot = interpret("orbit at speed 2 around one bouncing ball")
    assert (shot["camera"], shot["speed"], shot["count"]) == ("orbit", 2.0, 1)


@pytest.mark.parametrize(("brief", "too_many"), [("one bouncing ball", 4), ("one rolling ball", 3)])
def test_ball_count_is_required_and_editable(brief, too_many):
    plan = interpret(brief)
    plan.pop("count")
    with pytest.raises(ValueError, match="count"):
        validate(plan)
    for value in (0, -1, True, 1.0, "2", None, too_many):
        with pytest.raises(ValueError, match="count"):
            validate(dict(plan, count=value))
    edited = dict(plan, count=2, brief="four bright blue rubber bouncing balls")
    assert validate(edited) is edited


@pytest.mark.parametrize("brief", ["a mug", "lake", "dominoes", "pendulum"])
def test_other_subjects_forbid_count(brief):
    shot = interpret(brief)
    assert "count" not in shot
    with pytest.raises(ValueError, match="count"):
        validate(dict(shot, count=1))


def test_track_is_a_noun_on_the_race():
    shot = interpret("A green ball rolling along a track in daylight")
    assert (shot["camera"], shot["light"], shot["count"]) == ("locked", "daylight", 1)
    assert interpret("a ball rolling on a wooden track in soft daylight")["camera"] == "locked"
    assert interpret("track in on a rolling ball")["camera"] == "push"


@pytest.mark.parametrize(
    "brief",
    [
        "pan left across a lake",
        "a left pan over the lake",
        "camera right to left over a lake",
        "slowly slide left past a mug",
        "pan from right to left across two bouncing balls",
    ],
)
def test_explicit_left_pan(brief):
    shot = interpret(brief)
    assert shot["camera"] == "pan"
    assert shot["direction"] == -1


@pytest.mark.parametrize(
    "brief",
    [
        "pan right over a lake",
        "pan left to right past a mug",
        "forest",
        "a ball rolls right to left",
        "a lake, light moves from right to left",
        "a mug on the left",
    ],
)
def test_default_direction_is_implicit(brief):
    assert "direction" not in interpret(brief)


def test_validate_direction_only_allows_left_pan():
    shot = interpret("pan over a lake")
    for value in (1, True, 0, -2, -1.0, "-1", None):
        with pytest.raises(ValueError, match="direction"):
            validate(dict(shot, direction=value))
    with pytest.raises(ValueError, match="direction"):
        validate(dict(shot, camera="push", direction=-1))


@pytest.mark.parametrize(
    "brief",
    [
        None,
        10,
        "",
        "   ",
        "cup\0",
        "a cinematic pan",
        "cupboard",
        "forestalled",
        "rolling pin",
        "camera roll",
        "a bicycle",
        "a mug and a bicycle",
        "a fox in a forest",
        "glazed ceramic shoes",
        "glazed ceramics and a toy",
        "a lake and a vase",
        "a bottle beside dominoes",
        "a pendulum and a rolling ball",
        "four bright blue rubber bouncing balls",
        "0 small rubber balls bounce",
        "1.5 rolling balls",
        "orbit at speed 2 around 3 shiny blue glass rolling spheres",
        "two mugs",
        "3 bright blue ceramic cups",
        "a pair of vases",
        "a mug and another cup",
        "mug and mug",
        "dominoes and a ball",
        "mug, vase, bowl and kettle",
        "no mug",
        "pan then orbit the cup",
        "orbit a cup at 2.1x",
        "push in on a cup at -1x",
    ],
)
def test_unsupported_and_ambiguous_briefs_raise(brief):
    with pytest.raises(ValueError):
        interpret(brief)


def test_validate_preserves_explicit_edits():
    shot = interpret("orbit a mug in daylight", seed=123)
    assert shot["seed"] == 123
    shot.update(camera="pull", light="moonlight", hue="black", moving_light=True, speed=2.0)
    expected = json.loads(json.dumps(shot))
    assert validate(shot) == expected
    assert shot == expected


def test_validate_checks_first_alias_order():
    shot = interpret("cup, flask, kettle, bottle, mug")
    with pytest.raises(ValueError, match="first mention"):
        validate({**shot, "subjects": ["bottle", "mug", "teapot"]})


def test_validate_enforces_counts_on_edited_plans():
    with pytest.raises(ValueError):
        validate({**interpret("bottle"), "subjects": ["bottle", "teapot", "vase", "mug"]})
    with pytest.raises(ValueError):
        validate({**interpret("pendulum"), "subjects": ["pendulum", "bounce"]})


def test_closed_json_fields():
    shot = interpret("cup")
    for bad in [None, [], "{}", {**shot, "frames": 96}, {**shot, 1: True}]:
        with pytest.raises(ValueError):
            validate(bad)
    for missing in shot:
        with pytest.raises(ValueError):
            validate({k: v for k, v in shot.items() if k != missing})


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("version", (True, 1.0, 2, "1")),
        ("brief", (False, "", "  ")),
        ("family", ("product", "landscape", None, {})),
        (
            "subjects",
            ([], "mug", ("mug",), ["mug", "mug"], [[]], ["cup"], ["lamp"], ["mug", "lake"]),
        ),
        ("camera", ("zoom", [], None)),
        ("light", ("dawn", {}, False)),
        ("moving_light", (0, 1, "yes", None)),
        ("hue", ("pink", ["red"], None)),
        ("speed", (True, 1, "1.0", 0.19, 2.01, math.inf, -math.inf, math.nan)),
        ("seed", (True, -1, 1_000_001, 41.0, "41")),
    ],
)
def test_validate_rejects_invalid_types_values_and_ranges(field, invalid):
    shot = interpret("mug")
    for value in invalid:
        with pytest.raises(ValueError):
            validate({**shot, field: value})
        if field == "seed":
            with pytest.raises(ValueError):
                interpret("mug", seed=value)
