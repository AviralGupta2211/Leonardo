"""Opt-in, offline Studio drafts. Never infer acceptance from a lexical match.

The plan contains only editable Studio fields. The separate review record
preserves each source clause, including words ignored by the strict planners.
Render timing is evidence for the caller, never a camera rate or object count.
"""

import re
from dataclasses import dataclass, field

from . import intent, language

# Keep decimals intact. Split coordinated instructions, but leave noun lists
# together so that e.g. colors on either side of "and" retain their targets.
_SEQUENCE = re.compile(r"\b(?:(?:and|but)\s+)?then\b\s*", re.IGNORECASE)
_BREAK = re.compile(
    rf"[,;!?\n]+|\.(?!\d)|(?P<sequence>{_SEQUENCE.pattern})|"
    r"\b(?:and |but )?and (?=(?:let|keep|make|have|show|give|set|bring|pull|push|"
    r"pan|orbit|move|hold|turn|drop|knock|come)\b)",
    re.IGNORECASE,
)
_TIME = re.compile(
    r"\b(?:\d+(?:\.\d+)?|(?:twenty|thirty|forty|fifty|sixty|ninety) "
    r"(?:one|two|three|four|five|six|seven|eight|nine)|eleven|fifteen|twenty|thirty|sixty|"
    + intent._NUMBER
    + r") *(?:fps|frames? (?:per|a) second|frames?|seconds?|secs?|s)\b"
)
_NEGATIVE = re.compile(
    r"\b(?:no|without|avoid|never|not|don['’]t|do not) "
    r"(?!(?:any )?(?:camera )?(?:move|movement|motion)\b|grass|vegetation|undergrowth|plants)"
    r".*?(?=\b(?:with|and|but|instead|except|only)\b|$)"
)


@dataclass
class _Clause:
    source: str
    text: str = field(init=False)
    timing: list[str] = field(init=False)
    cues: dict = field(default_factory=dict)

    def __post_init__(self):
        # Parse controls independently of the transition retained in source.
        text = _SEQUENCE.sub("", language._normalize(self.source), count=1)
        self.timing = _TIME.findall(text)
        text = _TIME.sub(" ", text)
        text = _NEGATIVE.sub(" ", text)
        self.text = " ".join(intent._SINGLE_TAKE.sub("", text).split())

    def report(self, selected):
        controls = {k: v for k, v in self.cues.items() if selected.get(k) == v}
        named = [s for s in self.cues.get("subjects", []) if s in selected["subjects"]]
        if named:
            controls["subjects"] = named
        # Only a small literal subset has no extra qualifiers to review.
        # In particular a successful directed parse is not evidence for pose,
        # framing, relative placement, materials, secondary actions or timing.
        rest = language._normalize(self.source)
        if "subjects" in controls:
            rest = language._SUBJECT.sub(" ", rest, count=1)
        for key, value in controls.items():
            if key.startswith("art.palette."):
                rest = re.sub(rf"\b{value}\b", " ", rest, count=1)
            if key in ("camera", "light"):
                pattern = language._CAMERA if key == "camera" else language._LIGHT
                rest = pattern.sub(
                    lambda m, v=value: " " if m.lastgroup == v else m[0], rest, count=1
                )
        rest = re.sub(r"\b(?:a|an|the|at|of|on|in|show|film|render|make|please)\b", " ", rest)
        review = bool(rest.strip() or not controls or controls != self.cues)
        row = {
            "text": self.source,
            "controls": controls,
            "status": "partial" if review else "unverified",
        }
        if self.timing:
            row["render_timing"] = self.timing
        return row


def _clauses(brief):
    """Keep temporal links on the following requirement, including across newlines."""
    start = 0
    for separator in _BREAK.finditer(brief):
        if source := brief[start : separator.start()].strip():
            yield _Clause(source)
        start = separator.start() if separator["sequence"] else separator.end()
    if source := brief[start:].strip():
        yield _Clause(source)


_BALL = re.compile(r"\b(?:ball|sphere|marble)s?\b")
# Contexts where a subject alias is a material, camera direction or adjective.
_INCIDENTAL = re.compile(
    r"\b(?:forest green|rolling (?=hills?\b)|bounce (?=light|fill)|b roll|"
    r"roll (?:the )?camera|camera roll|(?:pine|fir|spruce) (?=wood|table|floor|desk|plank)|"
    r"(?:coffee|tea) cup (?=sleeve)|(?:bottle|mug|vase) (?=opener|factory|painting))\b"
)
# Check the noun before a predicate as well as before a setting or prop.
# Otherwise a contextual verb can hide the actor in "a fox stands by a lake".
_BOUNDARY = re.compile(
    rf"\b(?:{language._ADVERB}(?:is|are|was|were|sit(?:s|ting)?|stand(?:s|ing)?|"
    r"rest(?:s|ing)?|stays?|remains?|faces?|facing|holds?|held|placed|positioned|located|"
    r"looks? at|looks|looking|watches|watching|falls|rises|lands|drops|comes|moves)|"
    r"by|near|beside|behind|alongside|past|over|through|under|between|along|"
    r"with|holding|carrying|passing|crossing|reflected|against|across|above|below|"
    r"in|at|on|of|from|into|"
    r"next to|in front of|towards?|among|around|inside|outside|beyond|down|up)\b"
)
_CONTEXT_HEADS = (
    language._CONTEXT
    | intent._STAGING
    | language._words("""
    cgi seconds fps lamplight rightwards leftwards scenery portrait photo image reflections
    chain line trail path curve hook bend cascade water waterfall steam mist fog smoke spray rain
    snow landscape establishing time lapse follow track zoom tightly action stop fall drop glide
    fly sweep travel rest world animated tilt forward backwards capture cut finish handle rim cap
    lid deck slab table tabletop felt wood slate stone glass stream curl lamp rises rising curls
    drifting misty backlight tracking swing drops dropping lands tiles blocks dominoes flowing
    rush following easing tumbling
""")
)
_FOCUS = re.compile(
    r"\b(?:focus (?:on|upon)|follow|track|feature|starring|hero is|center on|centre on|"
    r"subject is|close up of|portrait of|zoom in on|push in on|orbit around|"
    r"show|animate|film|place|put|close on|photograph|depict) "
)
_SETTING = re.compile(r"^(?:in|by|beside|behind|against|near|among|under|with) ")
_NOUN_PHRASE = re.compile(r"^(?:an?|the|one) ")


def _unknown_head(phrase):
    words = re.findall(r"[a-z]+", language._MULTIPLIER.sub("", phrase))
    if not words:
        return False
    head = words[-1]
    return (
        head not in _CONTEXT_HEADS
        and not language._CAMERA.search(head)
        and not language._LIGHT.search(head)
        and not language._SPEED.search(head)
        and not _BALL.search(head)
    )


def _subjects(clauses):
    """Prefer actors over establishing scenery and constrain the result to one rig."""
    texts = [_INCIDENTAL.sub(" ", c.text) for c in clauses]
    whole = " ".join(texts)
    ball = _BALL.search(whole)
    drop = ball and not re.search(r"\b(?:roll\w*|swing\w*|pendulum\w*)\b", whole)
    tiles = re.search(r"\b(?:tips?|fall(?:s|ing)?|toppl(?:es?|ing)|tumbl(?:es?|ing))\b", whole)
    river = any(m.lastgroup == "river" for m in language._SUBJECT.finditer(whole))
    names = []
    foreground = []
    for i, (clause, text) in enumerate(zip(clauses, texts)):
        hits = [
            m
            for m in language._SUBJECT.finditer(text)
            if m.lastgroup not in language._BALL_LIMITS or ball or text == m[0]
        ]
        local = [m.lastgroup for m in hits]
        if drop and re.search(r"\b(?:drop(?:s|ped|ping)?|falls?|falling)\b", text):
            local.insert(0, "bounce")
        if tiles and re.search(r"\b(?:tiles|blocks)\b", text):
            local.append("domino")
        if not river and re.search(r"\bwaterfalls?\b", text):
            local.append("river")
        if not local and re.search(r"\b(?:ceramics|pottery)\b", text):
            local.append("mug")

        prefix = text[: hits[0].start()] if hits else text
        if local and local[0] in language._BALL_LIMITS:
            prefix = _BALL.split(prefix, maxsplit=1)[0]
        focus = _FOCUS.search(prefix)
        # A separate introductory fragment may describe mood or technique.
        # Only treat a bare noun phrase as a missing actor if the known
        # subject is introduced as its setting, or a setting came first.
        setting_next = i + 1 < len(texts) and _SETTING.match(texts[i + 1])
        possible_actor = _NOUN_PHRASE.match(text) and (names or setting_next)
        if not foreground and (focus or local or possible_actor):
            lead = prefix[focus.end() :] if focus else prefix
            phrases = _BOUNDARY.split(lead)
            if any(_unknown_head(p) for p in phrases[:-1]) or (
                not local and _unknown_head(phrases[-1])
            ):
                raise ValueError("Unsupported primary subject before a setting or prop.")
        if not local:
            continue
        clause.cues["subjects"] = list(dict.fromkeys(local))
        names.extend(local)
        if not _SETTING.match(text) and not re.search(r"\bin (?:the )?background\b", text):
            foreground.extend(local)
        else:
            foreground.extend(hit.lastgroup for hit in hits if _FOCUS.search(text, 0, hit.start()))

    if not names:
        raise ValueError("Unsupported subject. Specify a vessel, landscape or kinetic action.")
    primary = (foreground or names)[0]
    family = next(f for f, choices in language._SUBJECTS.items() if primary in choices)
    choices = language._SUBJECTS[family]
    if family == "kinetic":
        return [primary]
    return list(dict.fromkeys(n for n in names if n in choices))[: language._LIMITS[family]]


def _base(brief, seed, subjects):
    for method, planner in (("directed", intent.parse), ("strict", language.interpret)):
        try:
            plan = planner(brief, seed=seed)
        except ValueError:
            continue
        if plan["subjects"] == subjects:
            return plan, method
    # Obtain defaults and seed checks from the same grammar as ordinary shots.
    plan = language.interpret(" ".join(subjects), seed=seed)
    plan["brief"] = brief
    return plan, "compositional"


_EFFECTS = {
    "steam": ("mug", r"steam(?:s|ing|y)?|vapou?r"),
    "waterfall": ("river", r"waterfalls?|cascades?"),
    "hook": ("domino", r"hooks?|hooked|j shaped|hairpin|around (?:a |the )?bend"),
    "settle": (
        "bounce",
        (
            r"settl(?:e[sd]?|ing)|(?:comes?|coming|bring it) to (?:a )?(?:complete )?"
            r"(?:rest|stop|standstill)|stops? bouncing|(?:finally|eventually) stops?|"
            r"rest(?:s|ing)? on (?:the )?(?:ground|floor)"
        ),
    ),
    "overlap": (
        "bottle",
        (
            r"overlap(?:s|ping|ped)?|occlud(?:e[sd]?|ing)|"
            r"obscur(?:e[sd]?|ing)|cover(?:s|ing)?|in front of|partly hide[sd]?"
        ),
    ),
}
_TOP = re.compile(
    r"\b(?:directly (?:overhead|above)|from (?:straight )?overhead|top down|"
    r"overhead (?:camera|shot|view|angle|perspective)|straight down|bird eye view)\b"
)
_END_TILE = r"(?:last|final|end|terminal|lone|single|closing)"
_TILE = r"(?:domino|tile|block|piece)"
_CAP = r"(?:cap(?:ped)?|stopper|lid)"
_LINK = r"(?:is |in |to |should be |painted |colored |coloured |a |an )*"


def _part_colors(text, subjects, cues):
    """Remove only a part's pigment so it cannot recolor the entire assembly."""

    def take(match):
        before, after = text[: match.start()], text[match.end() :]
        key = None
        if "bottle" in subjects and (
            re.match(rf" (?:metal |plastic |glossy |matte )*{_CAP}\b", after)
            or re.search(rf"\b{_CAP} {_LINK}$", before)
        ):
            key = "cap"
        if "domino" in subjects and (
            re.match(rf" {_END_TILE} {_TILE}\b", after)
            or re.search(rf"\b{_END_TILE} (?:{_TILE} |one )?{_LINK}$", before)
            or re.match(rf" {_TILE} (?:at (?:the )?(?:far )?end|falls? last)\b", after)
        ):
            key = "terminal"
        if not key:
            return match[0]
        # Resolve compound color names and synonyms exactly as the art parser.
        subject = "bottle" if key == "cap" else "domino"
        palette, _ = intent._colors(f"{match[0]} {subject}", {})
        cues.setdefault("effects." + key, palette[subject])
        return " "

    return intent._COLOR.sub(take, text)


def _art(text, subjects, cues):
    for name, (target, pattern) in _EFFECTS.items():
        if (
            target in subjects
            and (name != "overlap" or "vase" in subjects)
            and re.search(rf"\b(?:{pattern})\b", text)
        ):
            cues["effects." + name] = True
    # Approximate pigments and finishes still leave the source clause open.
    text = re.sub(r"\bcoral\b", "peach", text)
    text = re.sub(r"\b(?:tea|coffee|espresso) (?=cups?\b)", "", text)
    text = re.sub(r"\b(?:tinted|steaming|handmade|chipped|speckled) ", "", text)
    text = re.sub(r"\b(?:lacquer(?:ed)?|varnished|polished) ", "", text)
    text = _part_colors(text, subjects, cues)
    text = re.sub(r"\b(?:backdrop|background)\b", "sky", text)
    if "lake" in subjects or "river" in subjects:
        text = re.sub(r"\breflections?\b", "sky", text)
    if "bounce" in subjects and intent._CONTACT.search(text.replace("slate ", "stone ")):
        cues["art.bare_ground"] = True
    try:
        art, palette, _ = intent._art(text)
    except ValueError:
        # A conflicting clause remains in review. Other clauses are independent.
        art, palette = {}, {}
    for name, value in art.items():
        cues["art." + name] = value
    for name, color in palette.items():
        if name == "prop" and subjects[0] in language._SUBJECTS["kinetic"]:
            name = subjects[0]
        if name in subjects:
            cues["art.palette." + name] = color
    view = intent._FROM.sub(" ", text)
    if _TOP.search(view):
        cues["art.eye"] = "high"
        if "domino" in subjects:
            cues["effects.overhead"] = True
    if re.search(r"\blow side (?:view|angle|shot)\b", view):
        cues["art.eye"] = "low"


def _motion(text, cues):
    """Read speeds adjacent to moves, independently of current, prop or light speed."""
    for match in language._LIGHT.finditer(text):
        if match.lastgroup != "daylight" or "light" not in cues:
            cues["light"] = match.lastgroup
    text = language._FIXED_LIGHT.sub(" ", text)
    text, moving = language._MOVING_LIGHT.subn(" ", text)
    if moving:
        cues["moving_light"] = True
    for a, b in language._MULTIPLIER.findall(text):
        rate = float(a or b)
        if 0.2 <= rate <= 2:
            cues.setdefault("speed", rate)
    text = language._MULTIPLIER.sub(" ", text)
    text = re.sub(
        r"\b(?:camera|lens) (?:is |stays? |remains? )?(?:perfectly |absolutely )?still\b",
        "locked",
        text,
    )
    text = re.sub(r"\b(?:hold|keep) (?:the )?(?:camera |shot )?(?:steady|still)\b", "locked", text)
    text = re.sub(r"\b(?:calm|motionless|still) (?:lake|water|pond)\b", "", text)
    text = re.sub(
        r"\btrack in (?=(?:soft |bright |warm )?" + language._LIGHT.pattern + ")", "track ", text
    )
    speeds = list(language._SPEED.finditer(text))
    plain = " ".join(language._SPEED.sub(" ", text).split())
    pan = language._DIRECTED_PAN.search(plain)
    motion = language._CAMERA.search(language._DIRECTED_PAN.sub("pan", plain))
    if not motion:
        return
    cues["camera"] = motion.lastgroup
    if motion.lastgroup == "pan" and pan and (pan[0].endswith("left") or pan[0] == "left pan"):
        cues["direction"] = -1
    for speed in speeds:
        before, after = text[: speed.start()].strip(), text[speed.end() :].strip()
        after = after.removeprefix("camera ")
        if (
            language._CAMERA.match(after)
            or language._DIRECTED_PAN.match(after)
            or any(
                m.end() == len(before)
                for p in (language._CAMERA, language._DIRECTED_PAN)
                for m in p.finditer(before)
            )
            or re.search(r"\b(?:camera|lens|dolly|move[sd]?|glide[sd]?|slide[sd]?)$", before)
        ):
            cues.setdefault("speed", language._EXTENT[speed.lastgroup])


def _compose(plan, clauses):
    subjects = plan["subjects"]
    selected = {"subjects": subjects}
    for clause in clauses:
        text = intent._direct(clause.text)
        _art(text, subjects, clause.cues)
        if plan["family"] == "kinetic":
            text = re.sub(r"\b(?:moving shadows?|shadows? moves?)\b", "shadows", text)
        _motion(text, clause.cues)
        if subjects[0] in language._BALL_LIMITS and _BALL.search(text):
            try:
                clause.cues["count"] = language.ball_count(text, subjects[0])
            except ValueError:
                pass  # retain rig defaults and the raw quantity for review
        prior_move = "camera" in selected
        for path, value in clause.cues.items():
            if prior_move and "camera" in clause.cues and path in ("speed", "direction"):
                continue
            if path == "light" and selected.get(path) == "daylight":
                selected[path] = value
            selected.setdefault(path, value)

    # A strict parser can otherwise attribute the speed of water or a prop to
    # the camera. Never attach a second move's direction to the first move.
    plan["speed"] = selected.get("speed", 1.0)
    plan.pop("direction", None)
    # A directed parse may have assigned an end tile's color to the full row.
    if "effects.terminal" in selected and "art.palette.domino" not in selected:
        plan["hue"] = "default"
        if "art" in plan:
            plan["art"].pop("palette", None)
            if not plan["art"]:
                del plan["art"]
    if selected.get("camera") != "pan":
        selected.pop("direction", None)
    for path, value in selected.items():
        parent = plan
        *keys, leaf = path.split(".")
        for key in keys:
            parent = parent.setdefault(key, {})
        parent[leaf] = value
    palette = plan.get("art", {}).get("palette", {})
    if len(subjects) == 1 and palette:
        hue = language._HUE.fullmatch(palette[subjects[0]])
        plan["hue"] = hue.lastgroup if hue else "default"
    return selected


def compile_brief(brief: str, seed: int = 41) -> dict:
    """Compile one reviewable shot, preferring the first compatible move.

    The method names the base planner. Each requirement records a source
    fragment and its selected controls using dotted paths into the final plan.
    Unresolved entries retain the full context of approximate or dropped cues.
    """
    language._normalize(brief)
    clauses = list(_clauses(brief))
    subjects = _subjects(clauses)
    plan, method = _base(brief, seed, subjects)
    selected = _compose(plan, clauses)
    requirements = [c.report(selected) for c in clauses]
    unresolved = []
    for row in requirements:
        if row["status"] == "partial":
            if _SEQUENCE.match(row["text"]):
                reason = "Review sequence"
                if "render_timing" in row:
                    reason += " and render settings"
            else:
                reason = "Check render settings and details" if "render_timing" in row else "Review"
            unresolved.append(f"{reason} — {row['text']}")
    return {
        "plan": language.validate(plan),
        "coverage": "partial" if unresolved else "unverified",
        "requirements": requirements,
        "unresolved": unresolved,
        "method": method,
    }
