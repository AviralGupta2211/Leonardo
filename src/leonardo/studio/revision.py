"""Conservative, copy-only revisions of an existing Studio plan."""

import re
from copy import deepcopy

from .language import _words, validate
from .pigment import PALETTE


def revise(plan, request):
    """Return a fresh validated plan or refuse an ambiguous change."""
    validate(plan)
    copy = deepcopy(plan)
    words = re.sub(r"[,.;:!?]", " ", request.casefold()).split()
    if not words:
        raise ValueError("Empty revision")
    if "sky" in words and plan["family"] == "landscape":
        # Deliberately narrow. Reject extra instructions such as camera moves
        # or a second colour for the reflection.
        allowed = _words(
            """
        change shift update switch turn make tint set the a sky from to and its
        reflection reflections lake river carry that same into in water on dusk
        sunset dawn daylight color colour reflected show with please
        """
        )
        extra = set(words) - allowed - PALETTE.keys()
        if extra:
            raise ValueError("Unsupported sky revision terms: " + ", ".join(sorted(extra)))
        color_words = [v for v in words if v in PALETTE]
        if "from" in words:
            if "to" not in words or words.index("to") <= words.index("from"):
                raise ValueError("Expected a source and destination sky tint")
            before = words[words.index("from") + 1 : words.index("to")]
            if before != [plan.get("art", {}).get("sky")]:
                raise ValueError("Original sky tint disagrees with revision")
            color_words = [v for v in words[words.index("to") + 1 :] if v in PALETTE]
        if len(set(color_words)) != 1:
            raise ValueError("Specify one target tint for the sky and reflections")
        copy.setdefault("art", {})["sky"] = color_words[0]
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
