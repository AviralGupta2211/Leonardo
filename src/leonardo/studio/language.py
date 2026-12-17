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
_DEFAULT_CAMERA = {"tabletop": "push", "landscape": "pan", "kinetic": "locked"}
_SUBJECT = _lexicon({key: expr for family in _SUBJECTS.values() for key, expr in family.items()})

_DOLLY = (
    r"(?:doll(?:y|ies|ying)|zoom(?:s|ing)?|(?:track|drift|creep)(?:s|ing)?|"
    r"(?:mov|glid|slid)(?:e[sd]?|ing))"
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
        "pan": (
            r"pan(?:s|ning)?|camera (?:left to right|right to left)|"
            rf"(?:{_DOLLY}|sweep(?:s|ing)?) (?:across|over|past|left|right|sideways|laterally)|"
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
    cues = [light for light in lights if light != "daylight"]
    light = _one(cues, "daylight", "light")
    return light, bool(moving), _LIGHT.sub(" ", text)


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
    cameras, text = _extract(_CAMERA, " ".join(text.split()))
    family, subjects = _subjects(text)

    return validate(
        {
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
    )


_ENUMS = {
    "family": _SUBJECTS.keys(),
    "camera": _CAMERA.groupindex.keys(),
    "light": _LIGHT.groupindex.keys(),
    "hue": ("default", *_HUE.groupindex),
}
_FIELDS = {"version", "brief", "subjects", "moving_light", "speed", "seed", *_ENUMS}


def validate(plan: dict) -> dict:
    """Check the closed v1 JSON format without coercing or overwriting edits."""
    if type(plan) is not dict or plan.keys() != _FIELDS or any(type(k) is not str for k in plan):
        raise ValueError(f"Expected exactly the shot fields {', '.join(sorted(_FIELDS))}.")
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
    if family == "kinetic" and subjects[0] in {"bounce", "roll"}:
        if __package__:
            from .kinetic import ball_count
        else:
            from kinetic import ball_count
        ball_count(plan["brief"], subjects[0])
    return plan
