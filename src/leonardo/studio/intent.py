"""Opt-in, deterministic direction for Studio's one-shot grammar.

Keep the original brief for editing. Timing belongs to the render settings,
and the v1 subject list records mention order, including for spatial phrases.
"""

import re

if __package__:
    from . import language
    from .pigment import rgb
else:  # The studio worker imports modules directly.
    import language
    from pigment import rgb


_COLORS = language._words("""
    red blue green amber white black ivory rust cobalt charcoal peach lavender teal gold
    silver cream pink purple orange yellow brown navy gray
""")
_CHOICES = {
    "surface": language._words("pale_wood dark_wood charcoal green_felt pale dark stone"),
    "sun": language._words("left right overhead side low"),
    "eye": language._words("low side high"),
    "light_quality": language._words("soft hard"),
}


def validate_art(art: dict, family: str, subjects: list[str]) -> dict:
    """Validate editable controls without defaulting, converting or mutating them."""
    if type(family) is not str or family not in language._SUBJECTS:
        raise ValueError("Expected a Studio subject family.")
    if type(art) is not dict:
        raise ValueError("Expected an art dictionary.")
    for key, value in art.items():
        if type(key) is not str:
            raise ValueError("Expected string art keys.")
        if key == "palette":
            if type(value) is not dict:
                raise ValueError("Expected a palette dictionary.")
            for subject, color in value.items():
                if (
                    type(subject) is not str
                    or subject not in subjects
                    or subject not in language._SUBJECTS[family]
                ):
                    raise ValueError("Palette keys must name subjects in this shot.")
                if type(color) is not str:
                    raise ValueError(f"Invalid palette color for {subject}.")
                rgb(color)
        elif key == "sky":
            if type(value) is not str:
                raise ValueError("Expected a sky color.")
            rgb(value)
        elif key in ("still_water", "bare_ground"):
            if type(value) is not bool:
                raise ValueError(f"{key} must be a boolean.")
        elif key not in _CHOICES or type(value) is not str or value not in _CHOICES[key]:
            raise ValueError(f"Invalid art control {key!r}.")
    return art


def _set(controls, key, value):
    if controls.setdefault(key, value) != value:
        raise ValueError(f"Conflicting directions for {key}.")


# Mask timing before the grammar counts objects. Durations, frame rates and
# camera speed are independent, even when they precede the subject.
_NUMBER = r"(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"
_TIMING = re.compile(rf"\b{_NUMBER} *(?:seconds?|secs?|s|fps|frames? (?:per|a) second|frames?)\b")
_SINGLE_TAKE = re.compile(
    r"\b(?:one|single) (?=(?:(?:smooth|continuous|unbroken|uninterrupted|long) )*"
    r"(?:shot|take|clip|sequence)\b)"
)
_BASE = (
    r"(?:table ?top|table|counter(?:top)?|desk|floor|surface|ground|base|platform|stage|"
    r"plinth|slab|pavement|floorboards?)"
)
_SURFACE = language._lexicon(
    {
        "green_felt": r"(?:(?:deep|dark|light) )?green felt|felt",
        "dark_wood": r"(?:dark|deep|black|brown) (?:wood(?:en)?|oak|timber)|walnut|mahogany",
        "pale_wood": (
            r"(?:pale|light|blond|bleached|white) (?:wood(?:en)?|oak|birch|maple|timber)|"
            rf"(?:wood(?:en)?|oak|birch|maple|timber) {_BASE}|(?:on|onto) (?:wood|oak|timber)"
        ),
        "charcoal": rf"charcoal (?:gr[ae]y )?{_BASE}|on charcoal(?! \w+)",
        "stone": rf"(?:stone|slate|marble|granite|concrete) {_BASE}|on (?:stone|slate|granite)",
        "pale": rf"(?:white|pale|light|cream|ivory) {_BASE}",
        "dark": rf"(?:black|dark) {_BASE}",
    }
)

# Prefer the specific pigment in compound names. Preserve time expressions
# whose first word is also a color.
_COLOR = re.compile(
    r"\b(?!(?:blue|golden) hour\b)(?:"
    r"(?:navy|cobalt) blue|rust red|charcoal gr[ae]y|forest green|midnight blue|"
    + "|".join(sorted(_COLORS))
    + r"|grey|dark|violet|"
    + language._HUE.pattern
    + r")\b"
)
_TARGET = re.compile(
    rf"(?!forest green\b){language._SUBJECT.pattern}|\b(?P<sky>sky|skies)\b|"
    r"\b(?P<prop>balls?|spheres?|marbles?|tiles?|blocks?|weights?|bobs?)\b"
)
_MODIFIERS = re.compile(
    r"(?: (?:small|large|big|little|tall|short|low|round|wide|narrow|slim|glossy|matte|"
    r"shiny|smooth|glazed|ceramic|porcelain|clay|stoneware|metal|metallic|glass|rubber|"
    r"wooden|polished|painted|colored|coloured|distant|rocky|snowy|still|calm|dusk|dawn|evening|"
    r"sunrise|sunset|morning|night|cloudless|clear|row of|line of))* "
)
_PREDICATE = re.compile(
    r" (?:is |are |in |looks? |should be |painted |colored |coloured |glows? |turns? |"
    r"a |an |deep |light |pale |bright |dark |soft )*"
)


def _colors(text, art):
    """Attach colors to local noun phrases, including 'the vase is red'."""
    palette = {}
    targets = iter(_TARGET.finditer(text))
    before, after = None, next(targets, None)
    for match in _COLOR.finditer(text):
        while after and after.end() <= match.start():
            before, after = after, next(targets, None)
        if after and _MODIFIERS.fullmatch(text[match.end() : after.start()]):
            target = after.lastgroup
        elif (
            match[0] != "dark"
            and before
            and _PREDICATE.fullmatch(text[before.end() : match.start()])
        ):
            target = before.lastgroup
        else:
            continue
        name = match[0].split()[0].replace("grey", "gray")
        name = {"dark": "charcoal", "violet": "purple"}.get(name, name)
        color = name if name in _COLORS else language._HUE.fullmatch(match[0]).lastgroup
        if target == "sky":
            _set(art, "sky", color)
        else:
            _set(palette, target, color)
    return palette, _COLOR.sub(" ", text)


_SOURCE = (
    r"(?:sun(?:light|shine|beams?|rays?)?|daylight|moonlight|light(?:s|ing)?|lit|key|"
    r"softbox|spotlight|rays?|beams?)"
)
_DIRECTION = r"(?:left|right|side|above|overhead|low)"
_FROM = re.compile(rf"\b{_SOURCE} (?:\w+ ){{0,4}}?(?:from|on|at) (?:the |camera )*({_DIRECTION})\b")
_BEFORE = re.compile(
    rf"\b({_DIRECTION})(?: hand| side)? (?:soft |hard |morning |evening |key )*{_SOURCE}\b"
)
_QUALITY = language._lexicon(
    {
        "soft": r"soft|even|diffuse[sd]?|gentle|softly",
        "hard": r"hard|sharp|crisp|harsh|distinct|strong|defined",
    }
)
_EYE = language._lexicon(
    {
        "side": r"side (?:on|view|angle|profile|shot)|(?:from|at) (?:the )?side|in profile|sideways view",
        "high": (
            r"(?:high|overhead|aerial|top down|bird eye) (?:camera|angle|view|shot|perspective)|"
            r"(?:look|looking|looks|aim|point)(?: diagonally| slightly)? down|from above|top down"
        ),
        "low": (
            r"low (?:angle|view|shot|camera|perspective|viewpoint)|(?:water|ground|floor) level|"
            r"(?:camera|lens|start|begin|stay) (?:is |starts? |down |very )?low|"
            r"(?:close to|near|just above|just over|skimming) (?:the )?(?:surface|water|lake|ground)"
        ),
    }
)


def _lighting(text, art):
    # Resolve light direction *before* interpreting "from above/the side" as a view.
    for pattern in (_FROM, _BEFORE):
        for match in pattern.finditer(text):
            direction = match[1]
            # A low sun already sets the time preset, leaving its azimuth editable.
            if direction == "low":
                art.setdefault("sun", direction)
            else:
                _set(art, "sun", "overhead" if direction == "above" else direction)
    for match in _QUALITY.finditer(text):
        if re.match(
            rf"(?:,? (?:bright|warm|cool|low|side|overhead|morning|evening|studio|natural|"
            rf"left|right|directional|key|sunrise|sunset))* (?:{_SOURCE}|shadows?)\b",
            text[match.end() :],
        ):
            _set(art, "light_quality", match.lastgroup)
    if re.search(r"\bshadows? (?:stand out|pop|are distinct|are sharp)\b", text):
        art.setdefault("light_quality", "hard")
    view = _FROM.sub(" ", text)
    eyes, _ = language._extract(_EYE, view)
    if eyes:
        art["eye"] = language._one(eyes, None, "camera viewpoint")
    return text


_WATER = r"(?:water(?:s| surface)?|lakes?|ponds?|rivers?|lochs?|tarns?|reservoirs?)"
_STILL = r"(?:still|calm|glassy|mirror like|mirror smooth|placid|motionless|smooth|undisturbed)"
_STILL_WATER = re.compile(
    rf"\b(?:{_STILL} (?:\w+ )?{_WATER}|{_WATER} (?:is |remains? |stays? )?"
    rf"(?:perfectly |completely )?{_STILL})\b"
)
_GROUND = re.compile(
    r"\b(?:(?:bare|exposed|clear|open|visible|uncovered) (?:earth|soil|ground|floor)|"
    r"forest floor|(?:no|without) (?:grass|vegetation|undergrowth|plants))\b"
)


def _art(text):
    art = {}
    if _STILL_WATER.search(text):
        art["still_water"] = True
        text = text.replace("motionless", "still")
    if _GROUND.search(text):
        art["bare_ground"] = True
        text = re.sub(r"\b(?:no|without) (?:grass|vegetation|undergrowth|plants)\b", "", text)
    surfaces, text = language._extract(_SURFACE, text)
    if surfaces:
        art["surface"] = language._one(surfaces, None, "surface")
    palette, text = _colors(text, art)
    return art, palette, _lighting(" ".join(text.split()), art)


# Extra staging and composition words. Leave unknown nouns for the existing
# grammar to reject, even when another part of the brief names a valid subject.
_STAGING = language._words("""
    use using us we our them those these there here both same more much than until during throughout
    so but or also always full whole entire enough visible separated separate space
    spacing gap apart outlines outline silhouettes silhouette edges overlap touching
    uninterrupted unbroken lasting lasts duration begin begins beginning start starts
    starting open opens opening final last let ensure keeping leave leaving bring brings
    reveal reveals revealing turn turns point points pointing face faces angled sit stand
    holds held holding stay remain watch see looking looks diagonally directly overhead
    profile viewpoint perspective nearer skimming higher lower hand
    even direct directional crisp sharp distinct defined shine shines comes come pours pour
    picks pick catch catches stretch bands streaks shorter darker fills reflection reflect
    carry perfectly completely cloudless narrow slim painted located positioned arranged
    aligned arrangement plenty neatly should would every rightmost leftmost middle
    distance further farther fall washes wash spilling spill spills strikes strike
    illuminating grazing enters entering radiates brightens brighten sunray sunrays
    reflected reflects reflecting paint frame framing shadows edge side angle
    placement adjacent opposite either touch pop
""")
_SCENE = {
    "landscape": language._words("""
        trunks trunk branches branch needles bark foliage roots leaves path paths cut filters filter
        undergrowth grass vegetation meadow earth soil dirt exposed uncovered bare
        oak birch maple cedar redwood treetops hillside slopes slope shoreline waterline
        glassy placid undisturbed
        stripes reflection reflections ripple ripples motionless frame framed rises rise
    """),
    "kinetic": language._words("""
        dropping lands land rise rises contact contacts touches touch pavement slab floorboards
        tile block piece tip tips tipped toppled tipping tilts successive bare
        plain flat uncovered empty base platform stage pad pads impact
    """),
    "tabletop": language._words("""
        pieces piece vessels vessel handles size heights height shape separated
        rim lip edge curved curve base platform stage faces points facing stands
    """),
}

# Placement on a support means contact with that surface. A floor simply
# visible behind an action does not say what the object should strike.
_CONTACT = re.compile(
    r"\b(?:on|onto|off|against|to|hits?|strikes?|touches?|contacts?|lands? on) "
    r"(?:the |a |an )?(?:(?:bare|plain|flat|hard|smooth|polished|matte|solid|pale|light|"
    r"dark|wooden|wood|stone|marble|concrete|charcoal|white|black|gray|grey|studio) )*"
    r"(?:floor|ground|surface|pavement|floorboards?|slab)\b"
)

_CAMERA_WORDS = (
    (r"daybreak|break of day", "dawn"),
    (r"after dark", "night"),
    (r"unhurried(?:ly)?", "slow"),
    (r"eas(?:e[sd]?|ing)", "glide"),
    (r"(?:draw(?:s|ing)?|glide) (?:near|nearer)", "push in"),
    (r"(?:sweep(?:s|ing)?|arc(?:s|ing)?) (?:round|around)|encircl(?:e[sd]?|ing)", "orbit"),
    (r"(?:camera|lens) (?:holds? still|stays? put|does not move)|(?:locked|fixed) off", "locked"),
    (r"(?:camera|lens) (?:pans?|sweeps?)", "pan"),
    (r"(?:left|right)ward(?:s)?", lambda m: m[0].split("ward")[0]),
)


def _direct(text):
    text = " ".join(_TIMING.sub(" ", text).split())
    text = _SINGLE_TAKE.sub("", text)
    if re.search(r"\beas(?:e[sd]?|ing)\b", text) and not language._SPEED.search(text):
        text = "slow " + text
    for phrase, replacement in _CAMERA_WORDS:
        text = re.sub(rf"\b(?:{phrase})\b", replacement, text)
    # A drop can describe the action without also naming the rebound.
    actions = {m.lastgroup for m in language._SUBJECT.finditer(text)} & language._SUBJECTS[
        "kinetic"
    ].keys()
    if (
        re.search(r"\b(?:balls?|spheres?|marbles?)\b", text)
        and re.search(r"\b(?:drop(?:s|ped|ping)?|falls?|falling)\b", text)
        and not actions
    ):
        actions.add("bounce")
        text += " bounce"
    if re.search(r"\b(?:tiles|blocks)\b", text) and re.search(
        r"\b(?:tips?|fall(?:s|ing)?|toppl(?:es?|ing)|tumbl(?:es?|ing))\b", text
    ):
        actions.add("domino")
        text += " dominoes"
    # A moving object casts moving shadows even under a fixed lamp.
    if actions:
        text = re.sub(r"\b(?:moving shadows?|shadows? moves?)\b", "shadows", text)
    return text


def _references(text):
    """Resolve definite references while leaving new objects for quantity checks."""
    seen = set()

    def refer(match):
        name = match.lastgroup
        if name in seen and text.endswith("the ", 0, match.start()):
            return "it"
        seen.add(name)
        return match[0]

    return language._SUBJECT.sub(refer, text)


def _object_directions(text):
    """Mask independent camera and illumination directions."""
    text = language._MOVING_LIGHT.sub(" ", text)
    text = _BEFORE.sub(" ", _FROM.sub(lambda m: m[0] if _TARGET.search(m[0]) else " ", text))
    text = " ".join(language._SPEED.sub(" ", text).split())

    def pan(match):
        # "The dominoes move right to left" also fits the camera grammar.
        if re.search(r"\b(?:camera|pan(?:s|ning)?)\b", match[0]):
            return " "
        prefix = text[: match.start()].rstrip()
        if not prefix or prefix[-1] in ".!?," or prefix.endswith(("camera", "cam", "lens")):
            return " "
        return match[0]

    return language._CAMERA.sub(" ", language._DIRECTED_PAN.sub(pan, text))


def _check_cascade(text):
    # The first hinge is at the left end and all hinges rotate towards +X.
    # A pan's direction field cannot change that animation.
    error = "Unsupported domino direction. The row only topples left to right."
    # Commas and conjunctions can separate an ordinal from its subject.
    # Only allow a second endpoint after a completed starting action.
    for sentence in re.split(r"[.!?]", text):
        sentence = re.sub(r"\bfirst to last\b", " ", sentence)
        start = re.search(
            r"\b(?:leftmost|(?:on|at|from) (?:the )?left|first|starts?|begins?)\b", sentence
        )
        if not start:
            continue
        action = r"(?:tips?|falls?|topples?|tumbles?)"
        sentence = re.sub(
            rf"\b({action}(?: first)?),? (?:and |then |until )+(?:the )?"
            rf"(?:last|final) (?:tile|block|domino|piece) {action}(?: last)?$",
            r"\1",
            sentence.strip(),
        )
        if re.search(r"\b(?:last|final|end (?:on|at)|after (?:the )?\w+)\b", sentence):
            raise ValueError(error)
    text = re.sub(
        r"\b(?:(?:from )?(?:the )?left (?:side )?to (?:the )?right|"
        r"(?:from|on|at) (?:the )?left|(?:to|towards?) (?:the )?right|"
        r"(?:fall(?:s|ing)?|toppl(?:es?|ing)|tips?|tumbles?) right|leftmost)\b",
        " ",
        text,
    )
    if re.search(r"\b(?:left|right|rightmost|front|back|diagonally|vertical)\b", text):
        raise ValueError(error)


_VESSEL = rf"(?: (?:a|an|the))?{_MODIFIERS.pattern}{language._SUBJECT.pattern}"
# Match a local list on either side of the order cue, including definite
# references. Use the same aliases as the v1 grammar, without named groups.
_VESSEL_NAMES = "|".join(language._SUBJECTS["tabletop"].values())
_ITEM = rf"(?: (?:a|an|the))?{_MODIFIERS.pattern}(?:{_VESSEL_NAMES})\b"
_LIST = rf"{_ITEM}(?:,?(?: and)?(?: then)?{_ITEM})+"
_ORDER = re.compile(r"\b(?:from )?left to right\b")
_PREFIX_LIST = re.compile(rf"[,:]?(?: place| put| set| show)?{_LIST}")
_SUFFIX_LIST = re.compile(rf"{_LIST}(?:,?(?: both)? (?:arranged|placed|positioned))?,? $")
_ORDINAL = re.compile(r"\b(first(?! light\b)|last|final)\b")


def _check_order(sentence, subjects):
    """Account for every reference in the instruction, including suffix lists."""
    cues = list(_ORDER.finditer(sentence))
    if not cues and not _ORDINAL.search(sentence):
        return
    mentions = list(language._SUBJECT.finditer(sentence))
    if not cues and not mentions:
        return
    error = "Unsupported tabletop placement. Name vessels from left to right."
    # Bind explicit ordinals locally before reading the list. Do not let a
    # comma detach 'last, the bowl' or let 'the vase first' qualify a neighbor.
    for ordinal in _ORDINAL.finditer(sentence):
        following = [m for m in mentions if m.start() >= ordinal.end()]
        preceding = [m for m in mentions if m.end() <= ordinal.start()]
        if preceding and sentence[preceding[-1].end() : ordinal.start()] in (" ", " is "):
            vessel = preceding[-1]
        elif following and re.fullmatch(
            rf"[,:]?(?: (?:the|a|an))?{_MODIFIERS.pattern}",
            sentence[ordinal.end() : following[0].start()],
        ):
            vessel = following[0]
        else:
            raise ValueError(error)
        if vessel.lastgroup != subjects[0 if ordinal[0] == "first" else -1]:
            raise ValueError(error)
    if not cues:
        return
    sentence = re.sub(r" +([,:])", r"\1", " ".join(_ORDINAL.sub("", sentence).split()))
    cue = _ORDER.search(sentence)
    vessels = _PREFIX_LIST.match(sentence, cue.end()) or _SUFFIX_LIST.search(
        " " + sentence[: cue.start()]
    )
    # A regex match alone can be a proper prefix or suffix of the request.
    if len(cues) != 1 or not vessels or len(language._SUBJECT.findall(vessels[0])) != len(mentions):
        raise ValueError(error)
    slots = [subjects.index(m.lastgroup) for m in mentions]
    if slots != sorted(set(slots)):
        raise ValueError(error)


# "Between their outlines" describes spacing, not a middle vessel.
_SIDE = re.compile(
    r"\b(?:(left|right)(?:most|(?: hand)?(?: side)?( of)?)|middle|center|centre|"
    rf"between(?={_VESSEL}))\b"
)
_POSITION = re.compile(
    r" (?:is |sits? |stands? |rests? |placed |positioned |located |slightly |"
    r"directly |in |on |at |to |the )*"
)


def _check_tabletop(text, subjects):
    """Check the actual left-to-right slots using the original noun references."""
    # The mug and teapot handles extend along +X. A handle is not a vessel.
    text = re.sub(
        r"\bhandle (?:is |should be |pointing |points |facing |faces |on |to |the )*right\b",
        " ",
        text,
    )
    for sentence in re.split(r"[.!?]", text):
        _check_order(sentence, subjects)
    text = _ORDER.sub(" ", text)
    if re.search(
        rf"\b(?:behind|in front of|underneath|on top of|under|above|below){_VESSEL}|"
        r"\bin (?:the )?(?:foreground|background)\b",
        text,
    ):
        raise ValueError("Unsupported tabletop placement. Vessels stand side by side.")
    mentions = iter(language._SUBJECT.finditer(text))
    before, after = None, next(mentions, None)
    for side in _SIDE.finditer(text):
        while after and after.end() <= side.start():
            before, after = after, next(mentions, None)
        if not before or not _POSITION.fullmatch(text[before.end() : side.start()]):
            raise ValueError("Unsupported tabletop placement. Name the vessel before its side.")
        subject = before.lastgroup
        if not side[1]:
            if len(subjects) == 1 and side[0] != "between":
                continue
            if len(subjects) != 3 or subject != subjects[1]:
                raise ValueError("Unsupported tabletop placement. Name the middle vessel second.")
            if side[0] == "between":
                pair = re.match(_LIST, text[side.end() :])
                ends = [m.lastgroup for m in language._SUBJECT.finditer(pair[0])] if pair else []
                if len(ends) != 2 or set(ends) != {subjects[0], subjects[2]}:
                    raise ValueError("Unsupported tabletop placement. Name both outer vessels.")
        elif side[2]:
            if not after or re.search(r"[.,;!?]", text[side.end() : after.start()]):
                raise ValueError("Unsupported tabletop placement. Name both vessels.")
            left, right = subject, after.lastgroup
            if side[1] == "right":
                left, right = right, left
            # The v1 validator requires first-mention order, and both tabletop
            # builders use exactly that order. Keep the original brief intact.
            if left == right:
                raise ValueError("Unsupported tabletop placement. Name two distinct vessels.")
            if subjects.index(left) > subjects.index(right):
                raise ValueError(
                    f"Unsupported tabletop placement. Name {left} before {right} for v1."
                )
        elif len(subjects) < 2 or subject != subjects[0 if side[1] == "left" else -1]:
            raise ValueError("Unsupported tabletop placement. Name vessels from left to right.")


def parse(brief: str, seed: int = 41, *, strict: bool = False) -> dict:
    """Read an editable v1 plan, keeping the original brief and first-mention order.

    With strict=True, refuse vessel placements or domino directions that the
    fixed layouts cannot reproduce. Existing callers retain the original grammar.
    """
    normalized = language._normalize(brief)
    art, palette, text = _art(_direct(normalized))
    directions = text
    mention = language._SUBJECT.search(text)
    family = next(
        (f for f, names in language._SUBJECTS.items() if mention and mention.lastgroup in names),
        "tabletop",
    )
    if family == "tabletop":
        text = _references(" ".join(text.split()))
    extras = (_STAGING | _SCENE[family]) - language._CONTEXT
    text = re.sub(r"\b\w+\b", lambda m: " " if m[0] in extras else m[0], text)
    plan = language.interpret(" ".join(text.split()), seed=seed)
    plan["brief"] = brief
    if strict:
        if plan["subjects"] == ["domino"]:
            _check_cascade(_object_directions(directions))
        elif plan["family"] == "tabletop":
            _check_tabletop(_object_directions(directions), plan["subjects"])
    if plan["subjects"] == ["bounce"] and _CONTACT.search(normalized):
        art["bare_ground"] = True
    if "prop" in palette:
        _set(palette, plan["subjects"][0], palette.pop("prop"))
    if palette:
        art["palette"] = palette
        if len(plan["subjects"]) == 1:
            hue = language._HUE.fullmatch(next(iter(palette.values())))
            if hue:
                plan["hue"] = hue.lastgroup
    if art:
        plan["art"] = art
    return language.validate(plan)
