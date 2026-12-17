"""Conservative, copy-only revisions of an existing Studio plan."""

import re
from copy import deepcopy

from .language import validate
from .pigment import PALETTE

_VERB = r"(?:change|shift|update|switch|turn|make|tint|set)"
_COLOR = "(?:" + "|".join(PALETTE) + ")"
_REFLECTION = r"(?:(?:the|its) )?(?:(?:lake|river|water) )?reflections?"
_SKY = re.compile(
    rf"(?:{_VERB} )?(?:(?:the|a) )?(?:(?P<time>dusk|sunset|dawn|daylight) )?sky"
    rf"(?: colou?r)?(?: and (?P<reflection>{_REFLECTION}))? "
    rf"(?:(?:from (?P<source>{_COLOR}) )?to )?(?P<target>{_COLOR})"
)
_REFLECT = re.compile(
    rf"{_REFLECTION}|(?:{_VERB} )?{_REFLECTION} (?:to )?(?P<tint>{_COLOR})"
    rf"|carry (?:that |the )?(?:same )?(?P<carry>{_COLOR}|colou?r) into {_REFLECTION}"
    rf"|(?:that )?(?:same )?(?P<water>{_COLOR}) reflected (?:in|on) (?:the )?(?:water|lake|river)"
)


def _sky_tint(plan, text):
    """Consume a sky edit and at most one matching reflection instruction."""
    text = text.removeprefix("please ").removesuffix(" please")
    sky = _SKY.fullmatch(text)
    reflection = None
    if not sky:
        first, _, second = text.partition(" and ")
        sky = _SKY.fullmatch(first)
        if sky:
            reflection = _REFLECT.fullmatch(second)
        else:
            sky = _SKY.fullmatch(second)
            reflection = _REFLECT.fullmatch(first)
        if not sky or not reflection or sky["reflection"]:
            raise ValueError("Expected one sky tint and an optional matching reflection")
    if sky["source"] and sky["source"] != plan.get("art", {}).get("sky"):
        raise ValueError("Original sky tint disagrees with revision")
    if sky["time"] and plan["light"] != ("daylight" if sky["time"] == "daylight" else "sunset"):
        raise ValueError("Sky time disagrees with the shot")
    if reflection or sky["reflection"]:
        water = {"lake", "river"}.intersection(plan["subjects"])
        if not water or {"lake", "river"}.intersection(text.split()) - water:
            raise ValueError("Requested water body missing from the shot")
        if reflection and any(c in PALETTE and c != sky["target"] for c in reflection.groups()):
            raise ValueError("Specify one target tint for the sky and reflections")
    return sky["target"]


def revise(plan, request):
    """Return a fresh validated plan or refuse an ambiguous change."""
    validate(plan)
    copy = deepcopy(plan)
    words = re.sub(r"[,.;:!?]", " ", request.casefold()).split()
    if not words:
        raise ValueError("Empty revision")
    if "sky" in words and plan["family"] == "landscape":
        copy.setdefault("art", {})["sky"] = _sky_tint(plan, " ".join(words))
    elif (
        " ".join(words)
        in {
            "slower",
            "slower camera",
            "halve camera speed",
            "half speed",
            "make the camera move slower",
        }
        and plan["camera"] != "locked"
    ):
        copy["speed"] *= 0.5
    else:
        raise ValueError("Supported revisions change landscape sky tint or halve camera travel")
    if copy == plan:
        raise ValueError("No change in this revision")
    return validate(copy)
