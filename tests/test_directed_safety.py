"""Host-only regressions for strict directions and isolated sky changes."""

import json
import sys
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from leonardo.cli import parser
from leonardo.studio import intent, language, tabletop
from leonardo.studio.revision import revise


@pytest.mark.parametrize(
    "brief",
    [
        "A red bowl and a blue vase. From left to right, the vase and the bowl.",
        "A bowl and a vase. The urn and the dish, from left to right.",
        "A bowl, a mug and a vase. Left to right: the bowl, the vase, the mug.",
        "A bowl, a mug and a vase. From left to right, the mug, the vase and then the bowl.",
        "A bowl, a mug and a vase. From left to right, the mug, the vase and last the bowl.",
        "A bowl, a mug and a vase. From left to right: the mug, the vase; then the bowl.",
        "A bowl, a mug and a vase. The vase; then the bowl and the mug, from left to right.",
        "A bowl, a mug and a vase. Left to right: the bowl, the mug and first the vase.",
        "A bowl and a vase. Left to right, the bowl and the vase first.",
        "A bowl and a vase. Last, the bowl and first the vase.",
        "A bowl, a mug and a vase. Put the mug between the bowl and the mug.",
        "A bowl and a vase. From left to right, the bowl and the bowl.",
        "A bowl from left to right.",
        "The leftmost domino falls last.",
        "The domino on the left tips last.",
        "The last domino on the left tips.",
        "The first domino falls last.",
        "Last, the leftmost domino falls.",
        "Last: the domino on the left falls.",
        "The leftmost domino falls, and then last.",
        "The last domino tips and then the first domino falls.",
        "The final tile tips first in a row of dominoes.",
    ],
)
def test_strict_rejects_unrepresentable_order_only_when_opted_in(brief):
    assert intent.parse(brief)["brief"] == brief
    with pytest.raises(ValueError, match="placement|domino direction"):
        intent.parse(brief, strict=True)


@pytest.mark.parametrize(
    "brief",
    [
        "A red bowl and a blue vase. From left to right, the bowl and the vase.",
        "A bowl and a vase. The dish and the urn, from left to right.",
        "A bowl and a vase. From left to right, place the bowl and the vase.",
        "A bowl, a mug and a vase. From left to right, the bowl, the mug and last the vase.",
        "A bowl and a vase. The bowl first and the vase last, from left to right.",
        "A bowl, a mug and a vase. Put the mug between the vase and the bowl.",
        "From left to right: a red bowl, a mug, and a tall blue vase. Pan right to left.",
        "The leftmost domino tips first. Pan from right to left.",
        "First, the leftmost domino falls.",
        "The leftmost domino tips first, and then the last tile falls.",
        "The domino on the left end tips first.",
        "Dominoes fall from left to right from first to last.",
        "The first domino on the left tips and the last tile falls.",
    ],
)
def test_strict_preserves_matching_order(brief):
    assert intent.parse(brief, strict=True) == intent.parse(brief)


@pytest.mark.parametrize("directed", [False, True])
def test_sky_override_keeps_tabletop_build(monkeypatch, capsys, directed):
    brief = "A red bowl and a blue vase on pale wood"
    options = ["--directed"] if directed else []

    def plan(*extra):
        args = parser().parse_args(["studio", brief, "--plan-only", *options, *extra])
        assert args.func(args) == 0
        return json.loads(capsys.readouterr().out)

    original, tinted = plan(), plan("--sky", "lavender")
    assert tinted == dict(original, art={**original.get("art", {}), "sky": "lavender"})
    # Capture the actual builder's choices without a Blender process.
    monkeypatch.setitem(sys.modules, "bpy", MagicMock())
    vector = MagicMock(z=0.0)
    vector.__mul__.return_value = vector.__add__.return_value = vector
    monkeypatch.setitem(sys.modules, "mathutils", SimpleNamespace(Vector=lambda xyz: vector))
    calls = Mock()
    for name in ("linen", "spoon", "turn", "tube", "mesh", "_glaze", "_glass", "vessel"):
        monkeypatch.setattr(tabletop, name, getattr(calls, name))
    calls.vessel.side_effect = lambda kind, *args: {"bowl": 0.073, "vase": 0.22}[kind]
    monkeypatch.setattr(tabletop, "material", lambda name, *args: name)
    monkeypatch.setattr(tabletop, "finish", lambda mat, *args: mat)
    monkeypatch.setattr(tabletop, "shader", MagicMock())

    def build(shot):
        calls.reset_mock()
        view = tabletop.build(SimpleNamespace(objects=[]), shot)
        assert calls.linen.called == calls.spoon.called == (not directed)
        return view, list(calls.mock_calls)

    assert build(original) == build(tinted)


@pytest.mark.parametrize(
    "request_text",
    [
        "Change the sky from peach to lavender and switch dusk to daylight",
        "Switch dusk to daylight and make the sky lavender",
        "Change the sky from peach to lavender. Set the lake lavender.",
        "Change the sky from peach to lavender and switch the sky to lavender",
        "Change the sky from peach lavender",
        "Change the daylight sky to lavender",
        "Change the sky to lavender and carry that peach into the lake reflection",
        "Change the sky to lavender and switch the reflection",
    ],
)
def test_sky_edit_consumes_the_whole_request(request_text):
    shot = intent.parse("A still lake at dusk under a peach sky.")
    original = deepcopy(shot)
    with pytest.raises(ValueError):
        revise(shot, request_text)
    assert shot == original


def test_sky_edit_with_shared_reflection_target():
    shot = language.interpret("A river at dawn")
    edited = revise(shot, "Please make the dawn sky and its river reflection lavender.")
    assert edited == dict(shot, art={"sky": "lavender"})
