from copy import deepcopy

import pytest

from leonardo.studio.language import interpret, validate
from leonardo.studio.sensor import validate_reuse


@pytest.mark.parametrize(
    "subject,action",
    [
        ("mug", {"steam": True}),
        ("bottle and vase", {"cap": "black", "overlap": True}),
        ("river through a forest", {"waterfall": True}),
        ("a bouncing ball", {"settle": True}),
        ("falling dominoes", {"terminal": "orange", "overhead": True, "hook": True}),
    ],
)
def test_compatible_effects(subject, action):
    p = dict(interpret(subject), effects=action)
    expected = deepcopy(p)
    assert validate(p) == expected


@pytest.mark.parametrize(
    "subject,action",
    [
        ("mug", {"steam": "true"}),
        ("bottle", {"overlap": True}),
        ("lake", {"waterfall": True}),
        ("dominoes", {"settle": True}),
        ("falling dominoes", {"terminal": "invisible"}),
        ("mug", {"melt": False}),
        ("mug", []),
    ],
)
def test_invalid_effects(subject, action):
    with pytest.raises(ValueError):
        validate(dict(interpret(subject), effects=action))


def test_ineligible_motion():
    plan = dict(interpret("a lens scan across a mug"), effects={"steam": True})
    with pytest.raises(ValueError):
        validate_reuse(plan)
