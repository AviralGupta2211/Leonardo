"""Host-only checks for requirements that cannot be expressed by a single shot."""

import pytest

from leonardo.studio.draft import compile_brief
from leonardo.studio.language import validate


@pytest.mark.parametrize("link", ["then", "and then", "but THEN", "Then\n", "and\tthen"])
def test_sequence_survives_between_fully_recognized_clauses(link):
    transition = f"{link} show a vase"
    brief = f"Show a mug {transition}"
    result = compile_brief(brief)
    plan = validate(result["plan"])
    assert plan["brief"] == brief
    assert plan["subjects"] == ["mug", "vase"]
    first, second = result["requirements"]
    assert first["controls"] == {"subjects": ["mug"]}
    assert second["controls"] == {"subjects": ["vase"]}
    assert second["text"] == transition
    assert second["status"] == result["coverage"] == "partial"
    assert any(second["text"] in issue for issue in result["unresolved"])


def test_each_transition_is_reviewable_without_changing_controls_or_timing():
    result = compile_brief("Show a blue mug, then orbit. Then pan left for 2.5 seconds")
    assert result["plan"]["camera"] == "orbit"
    assert result["plan"]["art"]["palette"] == {"mug": "blue"}
    _, orbit, pan = result["requirements"]
    assert orbit["controls"] == {"camera": "orbit"}
    assert pan["render_timing"] == ["2.5 seconds"]
    for row in (orbit, pan):
        assert row["status"] == "partial"
        assert row["text"].lower().startswith("then ")
        assert any(row["text"] in issue for issue in result["unresolved"])


def test_coordination_does_not_imply_a_sequence():
    result = compile_brief("Show a mug and show a vase")
    assert result["coverage"] == "unverified"
    assert result["unresolved"] == []


@pytest.mark.parametrize(
    "brief",
    [
        "A cat sits by a lake",
        "Show a spotted dog standing near a vase",
        "A fox is resting beneath a tree",
        "A sailor looking across a river",
        "A child slowly sits next to a cup",
        "A skier falls into a lake",
        "A robot holds a cup",
        "In a forest, a deer stands still",
        "A tiger is sitting, beside a pond",
    ],
)
def test_predicate_cannot_hide_an_unsupported_actor(brief):
    with pytest.raises(ValueError, match="Unsupported primary subject"):
        compile_brief(brief)


@pytest.mark.parametrize(
    ("brief", "subjects"),
    [
        ("A cup rests by a vase", ["mug", "vase"]),
        ("Soft light falls on a teapot", ["teapot"]),
        ("The camera is still above a lake", ["lake"]),
        ("In a forest, a red mug sits on a table", ["mug"]),
    ],
)
def test_supported_actors_and_context_remain_useful(brief, subjects):
    assert compile_brief(brief)["plan"]["subjects"] == subjects


def test_secondary_actor_stays_in_review_when_a_supported_subject_exists():
    result = compile_brief("Show a vase. A cat sits by a lake.")
    assert result["plan"]["subjects"] == ["vase"]
    assert any("A cat sits by a lake" in issue for issue in result["unresolved"])
