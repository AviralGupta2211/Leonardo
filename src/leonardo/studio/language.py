"""Deterministic English shot planning. Also imported directly by Blender."""

import re
import unicodedata


def _lexicon(entries: dict[str, str]) -> re.Pattern:
    """Match whole phrases in reading order, including across different synonyms."""
    alternatives = "|".join(f"(?P<{key}>{expr})" for key, expr in entries.items())
    return re.compile(rf"\b(?:{alternatives})\b")


def _extract(pattern: re.Pattern, text: str) -> tuple[list[str], str]:
    """Consume recognized spans so another rule cannot reuse part of a phrase."""
    found = []

    def take(match):
        found.append(match.lastgroup)
        return " "

    rest = pattern.sub(take, text)
    return list(dict.fromkeys(found)), rest


_SUBJECTS = {
    "tabletop": {
        "mug": r"mugs?|(?:tea|coffee|espresso)?cups?|demitasses?|tankards?",
        "bottle": (
            r"bottles?|flasks?|flacons?|vials?|decanters?|carafes?|atomi[sz]ers?|"
            r"perfumes?|parfum|colognes?|fragrances?"
        ),
        "vase": r"(?:flower |bud )?vases?|urns?|amphora(?:s|e)?",
        "bowl": (
            r"(?:(?:fruit|rice|soup|salad|cereal|mixing) )?bowls?|dish(?:es)?|basins?|ramekins?"
        ),
        "teapot": r"(?:tea|coffee)?pots?|(?:tea)?kettles?",
    },
    "landscape": {
        "forest": (
            r"forests?|forested|woods|wooded|woodlands?|groves?|copses?|trees?|treelines?|"
            r"treetops?|conifers?|evergreens?|pines?|firs?|spruces?"
        ),
        "mountain": r"mountains?|peaks?|summits?|ridges?|massifs?|hills?|highlands?|alps|crags?",
        "lake": r"lakes?|lakesides?|lakeshores?|ponds?|lochs?|tarns?|reservoirs?",
        "river": r"rivers?|riverbanks?|riversides?|streams?|brooks?|creeks?|rivulets?",
    },
    "kinetic": {
        "bounce": r"bounc(?:e[sd]?|ing|y)|rebound(?:s|ed|ing)?|(?:ball|sphere) drop",
        "domino": (
            r"domino(?:es|s)?|(?:toppling|falling|tumbling) (?:tiles|blocks)|"
            r"(?:tiles|blocks) (?:topple|tumble)"
        ),
        "pendulum": (
            r"pendulums?|pendula|newtons? cradle|"
            r"(?:swinging|oscillating) (?:bob|weight|ball|sphere)s?|"
            r"(?:bob|weight|ball|sphere)s? (?:swings?|oscillates?)"
        ),
        "roll": r"roll(?:s|ed|ing)?",
    },
}
_LIMITS = {"tabletop": 3, "landscape": 4, "kinetic": 1}
_BALL_LIMITS = {"bounce": 3, "roll": 2}
_DEFAULT_CAMERA = {"tabletop": "push", "landscape": "pan", "kinetic": "locked"}
_SUBJECT = _lexicon({key: expr for family in _SUBJECTS.values() for key, expr in family.items()})

_DOLLY = (
    r"(?:doll(?:y|ies|ying)|zoom(?:s|ing)?|(?:track|drift|creep)(?:s|ing)?|"
    r"(?:mov|glid|slid)(?:e[sd]?|ing))"
)
_LATERAL = rf"(?:{_DOLLY}|sweep(?:s|ing)?)"
_PAN_PATH = r"(?:from )?(?:left to right|right to left)"
_DIRECTED_PAN = re.compile(
    rf"\b(?:(?:pan(?:s|ning)?|{_LATERAL}) (?:{_PAN_PATH}|(?:to (?:the )?)?(?:left|right))|"
    rf"(?:left|right) pan|camera {_PAN_PATH})\b"
)
_CAMERA = _lexicon(
    {
        "locked": (
            r"locked(?: off| down)?|lock off|tripod|static|stationary|fixed|motionless|"
            r"lock (?:the )?camera|still (?:camera|frame|shot)|"
            r"camera (?:stays? |is |remains? )?still|"
            r"(?:no|without) (?:any )?(?:camera )?(?:move|movement|motion)"
        ),
        "pull": (
            rf"pull(?:s|ing)?(?:back| back| away| out)?|{_DOLLY} (?:out|back(?:ward)?s?|away)|"
            r"back(?:s|ing)? away|retreat(?:s|ing)?"
        ),
        "orbit": (
            r"orbit(?:al|s|ing)?|circl(?:e[sd]?|ing)|arc(?:s|ing)? around|camera arc|"
            r"revolv(?:e[sd]?|ing)|"
            rf"turntable|(?:{_DOLLY}|rotat(?:e[sd]?|ing)|swing(?:s|ing)?) (?:around|round)|"
            r"rotating camera|camera rotates"
        ),
        "scan": r"lens scan|sensor scan|horizontal lens shift",
        "pan": (
            rf"pan(?:s|ning)?|{_LATERAL} (?:across|over|past|sideways|laterally)|"
            r"(?:lateral|sideways) (?:dolly|slide|track|move|tracking shot)|tracking shot"
        ),
        "push": (
            rf"push(?:es|ing)?(?: in)?|{_DOLLY} (?:in|into|forwards?|towards?|closer)|"
            r"approach(?:es|ing)?|clos(?:e[sd]?|ing) in|dolly"
        ),
    }
)

_LIGHT = _lexicon(
    {
        "sunset": (
            r"sun ?set|sundown|dusk|sun ?rise|dawn|golden hour|twilight|evening|late afternoon|"
            r"first light|low sun"
        ),
        "overcast": r"overcast|cloudy|cloud cover|diffus(?:e|ed) light|stormy|gr[ae]y sk(?:y|ies)",
        "moonlight": (
            r"moon(?: ?light|lit)?|night(?: ?time|fall)?|midnight(?! blue\b)|"
            r"nocturnal|blue hour|starlit"
        ),
        "daylight": r"day(?:light|time)?|sun(?:ny|shine|lit|light)?|midday|noon|morning|afternoon",
    }
)
_HUE = _lexicon(
    {
        "amber": r"amber|honey|orange|copper|gold(?:en)?|ochre",
        "blue": r"(?:midnight )?blue|navy|cobalt|azure|sapphire|indigo|cyan|turquoise|teal",
        "green": r"(?:forest )?green|emerald|jade|olive|mint|sage",
        "red": r"red|scarlet|ruby|crimson|burgundy|vermilion|maroon",
        "white": r"white|ivory|cream|alabaster",
        "black": r"black|charcoal|ebony|obsidian|onyx",
    }
)

# Consume motion attributed to a light before looking for camera motion or speed.
_SOURCE = r"(?:(?:sun|day|moon|spot|key|sky|back)?lights?|lighting|sun|sunbeams?|shadows?|softbox)"
_CHANGE = (
    r"(?:(?:mov|slid|chang|rotat)(?:e[sd]?|ing)|(?:sweep|drift|shift|swing)(?:s|ing)?|"
    r"(?:orbit|track)(?:s|ing)|(?:cross|pass)(?:es|ing)|travel(?:s|ling|ing)|pans|panning|"
    r"dynamic|animated)"
)
_ADVERB = r"(?:(?:slowly|gently|gradually|quickly|rapidly|smoothly) )?"
_FIXED_LIGHT = re.compile(
    rf"\b(?:(?:fixed|static|stationary|locked|(?:no|without) {_CHANGE}) {_SOURCE}"
    rf"|{_SOURCE} (?:is |stays? |remains? )?(?:fixed|static|stationary|still))\b"
)
_MOVING_LIGHT = re.compile(
    rf"\b(?:{_ADVERB}{_CHANGE} (?:the |shaft of |beam of |patch of |soft |warm |key |window )?"
    rf"{_SOURCE}|"
    rf"{_SOURCE} (?:that |is |are )?{_ADVERB}{_CHANGE}|(?:sweep|shift) of {_SOURCE})"
    r"(?: (?:from )?(?:left to right|right to left))?\b"
)
_SPEED = _lexicon(
    {
        "very_slow": r"(?:very|extremely|ultra) slow(?:ly)?",
        "slow": (
            r"slow(?:ly|er)?|gentl[ey]|subtl[ey]|gradual(?:ly)?|leisurely|half speed|deliberate"
        ),
        "fast": r"fast(?:er)?|quick(?:ly)?|brisk(?:ly)?|rapid(?:ly)?|swift(?:ly)?",
        "very_fast": r"very fast|double speed|twice as fast",
    }
)
_EXTENT = {"very_slow": 0.3, "slow": 0.6, "fast": 1.5, "very_fast": 2.0}
_NUMBER = r"[+-]?(?:[0-9]*\.)?[0-9]+"
_MULTIPLIER = re.compile(
    rf"(?<![\w.])(?:speed\s*[:=]?\s*({_NUMBER})\s*[x×]?|({_NUMBER})\s*[x×])(?!\w)"
)
_COUNTS = {"single": 1, "one": 1, "two": 2, "pair": 2, "three": 3, "trio": 3, "four": 4, "five": 5}
_QUANTITY = re.compile(rf"(?<![\w.])(?:{_NUMBER}|{'|'.join(_COUNTS)})\b")


def _words(source: str) -> frozenset[str]:
    return frozenset(source.split())


# This is a controlled vocabulary. Unconsumed nouns might be additional requested
# subjects, even when a supported one was found earlier in the sentence.
_CONTEXT = _words("""
    a an the this that some my its it your their one two three four five single pair trio group
    and with plus alongside beside next to near by together between among around across along behind
    against over above below under beneath through past towards toward into onto of on in out off
    at from for up down away back as while then after is are be being was has have can you please me
    i another each other all only just series which where beyond underneath set row
    show showing make create generate render animate film frame give want like need place put
    featuring feature include including scene shot take composition view look video animation
    short clip sequence study demo test cinematic photorealistic realistic stylized natural simple
    minimal minimalist abstract clean beautiful elegant moody dramatic soft hard warm cool bright
    dark light lights lit lighting shadow shadows contrast highlights reflections reflective
    backlit rim key fill studio sky window sunbeam sunbeams softbox rays beam beams glowing glow
    shaft shafts patch patches dappled spotlight strong harsh ambient diffused diffuse
    background backdrop foreground ground floor surface smooth rough textured glossy matte polished
    shiny clear pale deep rich vivid vibrant colored coloured color colour hue tone tones
    large small tall tiny little big round wide close closeup macro detail detailed
    camera cam lens angle low high eye level aerial moving move motion movement smoothly focus
    left right side front center centre centered centred speed still hold keep stays remains
    straight slightly softly very long continuous steady horizontal vertical shallow depth field
    sitting sits resting rests standing stands top first end lighted coming falls falling casting
    cast casts placed facing illuminates illuminated
""")
_BALLS = _words("ball balls sphere spheres marble marbles rubber")
_DETAILS = {
    "tabletop": _words("""
        tabletop table desk counter countertop plinth pedestal life product hero packshot
        commercial luxury ceramic ceramics glazed glaze porcelain pottery clay earthenware stoneware
        stone marble wooden wood oak walnut grain brushed metal metallic steel stainless brass
        glass frosted crystal transparent translucent fabric linen cloth cotton silk draped folds
        silver spoon spoons teaspoon teaspoons napkin napkins folded cutlery
        tea coffee espresso drinking water wine milk scent rosemary sprig
        empty handmade handcrafted ribbed fluted handle spout lid curved stripes speckled finish
    """),
    "landscape": _words("""
        landscape nature outdoor outdoors vista scenery scenic valley range alpine distant far
        horizon layered layers snowy snow capped snowcapped rocky jagged lush dense covered
        winding winds meandering meanders flowing flows cutting cuts running runs water waters
        shore bank banks edge line canopy calm quiet serene tranquil mirror mirrored reflects
        reflected reflecting mist misty fog foggy clouds cloud hazy haze shrouded rising
        silhouettes silhouette surrounded surrounding framed flanked lined nestled towering
    """),
    "kinetic": _words("""
        kinetic physical physics action mechanical tabletop table glass metal steel brass wood
        wooden solid heavy line hit hits impact collisions collision repeatedly once twice times
    """),
}
_ACTION_DETAILS = {
    "bounce": _BALLS | _words("drop drops dropped fall different heights height arc arcs"),
    "domino": _words("""
        chain reaction cascade cascading fall toppling topple topples tumbling tumble tumbles
        rows run tiles blocks pieces knocking knocks knock
    """),
    "pendulum": _BALLS
    | _words("""
        swings swing swinging oscillates oscillating swaying sways bob bobs weight weights hanging
        suspended string strings rope rod forth arc arcs
    """),
    "roll": _BALLS
    | _words("ramp slope sloped incline inclined plane track tracks downhill curved forth"),
}


def _normalize(brief: str) -> str:
    if type(brief) is not str or not brief.strip() or "\0" in brief:
        raise ValueError("Expected a non-empty text brief without NUL characters.")
    text = unicodedata.normalize("NFKC", brief).casefold()
    text = re.sub(r"['’]s\b", "", text)
    # Keep the sign on numeric speeds, but accept hyphenated phrases.
    return re.sub(r"(?:[\s‐‑–—_]|-(?![.0-9]))+", " ", text)


def _one(values: list, default, name: str):
    if len(values) > 1:
        raise ValueError(f"Specify just one {name} for the shot.")
    return values[0] if values else default


def _lighting(text: str) -> tuple[str, bool, str]:
    # Time-of-day cues can also be the subject of a motion verb ("moonlight moves").
    lights, _ = _extract(_LIGHT, text)
    text = _FIXED_LIGHT.sub(" ", text)
    text, moving = _MOVING_LIGHT.subn(" ", text)
    # Keep "track in daylight" from leaving a spurious "track in" camera cue.
    text = re.sub(rf"\b(tracks?) in (?=(?:soft |bright |warm )?{_LIGHT.pattern})", r"\1 ", text)
    cues = [light for light in lights if light != "daylight"]
    light = _one(cues, "daylight", "light")
    return light, bool(moving), _LIGHT.sub(" ", text)


def _quantity(text: str) -> int | None:
    word = _one(_QUANTITY.findall(text), None, "quantity")
    if word is None:
        return None
    if "." in word:
        raise ValueError("Expected a whole number of objects.")
    return _COUNTS[word] if word in _COUNTS else int(word)


def _ball_count(text: str, mode: str) -> int:
    # Look up to the noun, regardless of how many modifiers precede it.
    noun = re.search(r"\b(?:ball|sphere|marble)s?\b", text)
    count = _quantity(text[: noun.start()] if noun else text)
    if count is not None:
        return count
    return 1 if noun and not noun[0].endswith("s") else _BALL_LIMITS[mode]


def _check_ball_count(count: int | None, mode: str) -> None:
    limit = _BALL_LIMITS[mode]
    if type(count) is not int or not 1 <= count <= limit:
        raise ValueError(f"Expected count to be an integer from 1 to {limit} for {mode}.")


def ball_count(brief: str, mode: str) -> int:
    """Support standalone count requests without treating speed as a quantity."""
    count = _ball_count(_MULTIPLIER.sub(" ", _normalize(brief)), mode)
    _check_ball_count(count, mode)
    return count


def _check_tabletop_counts(text: str) -> None:
    # Bare aliases can describe the same vessel (e.g. "perfume flask").
    seen = {}
    end = 0
    for match in _SUBJECT.finditer(text):
        prefix = text[end : match.start()]
        count = _quantity(prefix)
        previous = seen.get(match.lastgroup)
        if (
            count not in (None, 1)
            or previous == match[0]
            or (previous and (count or re.search(r"\b(?:a|an|another)\b", prefix)))
        ):
            raise ValueError("Only one of each tabletop subject is supported.")
        seen[match.lastgroup] = match[0]
        end = match.end()


def _subjects(text: str) -> tuple[str, list[str]]:
    text = re.sub(r"\brolling (?=hills?\b)|\bbounce (?=light|fill)|\bb roll\b", "", text)
    if re.search(r"\b(?:roll (?:the )?camera|camera roll)\b", text):
        raise ValueError("Unsupported camera roll.")
    subjects, rest = _extract(_SUBJECT, text)
    if not subjects and re.search(r"\b(?:ceramics|pottery)\b", rest):
        subjects = ["mug"]
    if not subjects:
        raise ValueError(
            "Unsupported subject. Specify a tabletop object, landscape or kinetic action."
        )
    family = next(name for name, choices in _SUBJECTS.items() if subjects[0] in choices)
    if family == "tabletop":
        _check_tabletop_counts(text)
    details = _DETAILS[family]
    if family == "kinetic":
        details |= _ACTION_DETAILS[subjects[0]]
    for word in re.findall(r"\w+", rest):
        if word not in _CONTEXT and word not in details and not word.isdecimal():
            raise ValueError(f"Unsupported subject or description {word!r} for {family}.")
    return family, subjects


def interpret(brief: str, seed: int = 41) -> dict:
    """Combine independent subject, light, camera and palette cues into one shot."""
    text = _normalize(brief)
    rates = [float(a or b) for a, b in _MULTIPLIER.findall(text)]
    text = _MULTIPLIER.sub(" ", text)
    light, moving, text = _lighting(text)
    hues, text = _extract(_HUE, text)
    speeds, text = _extract(_SPEED, text)
    text = " ".join(text.split())
    # Only attach a direction to the camera phrase itself, never a light or ball.
    pan = _one(_DIRECTED_PAN.findall(text), "", "pan direction")
    cameras, text = _extract(_CAMERA, _DIRECTED_PAN.sub("pan", text))
    family, subjects = _subjects(text)

    plan = {
        "version": 1,
        "brief": brief,
        "family": family,
        "subjects": subjects,
        "camera": _one(cameras, _DEFAULT_CAMERA[family], "camera move"),
        "light": light,
        "moving_light": moving,
        "hue": hues[0] if hues else "default",
        "speed": _one(rates or [_EXTENT[s] for s in speeds], 1.0, "camera speed"),
        "seed": seed,
    }
    if subjects[0] in _BALL_LIMITS:
        plan["count"] = _ball_count(text, subjects[0])
    if pan.endswith("left") or pan == "left pan":
        plan["direction"] = -1
    return validate(plan)


_ENUMS = {
    "family": _SUBJECTS.keys(),
    "camera": _CAMERA.groupindex.keys(),
    "light": _LIGHT.groupindex.keys(),
    "hue": ("default", *_HUE.groupindex),
}
_FIELDS = {"version", "brief", "subjects", "moving_light", "speed", "seed", *_ENUMS}


def validate_effects(plan):
    if __package__:
        from .pigment import PALETTE
    else:
        from pigment import PALETTE

    effects = plan["effects"]
    if type(effects) is not dict:
        raise ValueError("Expected an effects dictionary")
    needs = {
        "steam": "mug",
        "waterfall": "river",
        "hook": "domino",
        "settle": "bounce",
        "terminal": "domino",
        "cap": "bottle",
        "overhead": "domino",
        "overlap": "bottle",
    }
    for name, value in effects.items():
        if type(name) is not str or name not in needs or needs[name] not in plan["subjects"]:
            raise ValueError(f"Effect is incompatible with this shot: {name}")
        if name in ("terminal", "cap"):
            if type(value) is not str or value not in PALETTE:
                raise ValueError(f"Unknown effect pigment for {name}")
        elif type(value) is not bool:
            raise ValueError(f"Expected a boolean effect for {name}")
    if effects.get("overlap") and "vase" not in plan["subjects"]:
        raise ValueError("The overlap study needs a bottle and vase")


def validate(plan: dict) -> dict:
    """Check the closed v1 JSON format without coercing or overwriting edits."""
    if (
        type(plan) is not dict
        or not _FIELDS <= plan.keys() <= _FIELDS | {"count", "direction", "art", "effects"}
        or any(type(k) is not str for k in plan)
    ):
        raise ValueError(f"Expected shot fields {', '.join(sorted(_FIELDS))}.")
    if type(plan["version"]) is not int or plan["version"] != 1:
        raise ValueError("Expected shot version 1.")
    text = _normalize(plan["brief"])
    for key, choices in _ENUMS.items():
        if type(plan[key]) is not str or plan[key] not in choices:
            raise ValueError(f"Invalid {key}. Choose from {', '.join(choices)}.")

    family, subjects = plan["family"], plan["subjects"]
    if type(subjects) is not list or not 1 <= len(subjects) <= _LIMITS[family]:
        raise ValueError(f"Expected a list of 1 to {_LIMITS[family]} subjects for {family}.")
    if any(type(s) is not str or s not in _SUBJECTS[family] for s in subjects):
        raise ValueError(f"Unsupported or mixed subjects for {family}.")
    if len(set(subjects)) != len(subjects):
        raise ValueError("Subjects must be unique.")
    if len(subjects) > 1:
        # A plan can be edited. Preserve the relative order of named subjects
        # without inferring camera or lighting settings again from the brief.
        mentions, _ = _extract(_SUBJECT, _HUE.sub(" ", text))
        indices = [subjects.index(s) for s in mentions if s in subjects]
        if indices != sorted(indices):
            raise ValueError("Subjects must follow their first mention in the brief.")
    if type(plan["moving_light"]) is not bool:
        raise ValueError("moving_light must be a boolean.")
    if type(plan["speed"]) is not float or not 0.2 <= plan["speed"] <= 2.0:
        raise ValueError("Camera speed must be a float between 0.2 and 2.0.")
    if type(plan["seed"]) is not int or not 0 <= plan["seed"] <= 1_000_000:
        raise ValueError("Seed must be an integer between 0 and 1000000.")
    if subjects[0] in _BALL_LIMITS:
        _check_ball_count(plan.get("count"), subjects[0])
    elif "count" in plan:
        raise ValueError("Only bounce and roll shots take a count.")
    if "direction" in plan and (
        plan["camera"] != "pan" or type(plan["direction"]) is not int or plan["direction"] != -1
    ):
        raise ValueError("Only a left pan takes direction -1.")
    if "effects" in plan:
        validate_effects(plan)
    if "art" in plan:
        if __package__:
            from .intent import validate_art
        else:
            from intent import validate_art
        validate_art(plan["art"], family, subjects)
    return plan
