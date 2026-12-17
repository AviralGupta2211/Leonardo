"""Small-scale interaction cinematography. All lengths in metres, all times in seconds."""

import math
import os
import re
from itertools import pairwise
from math import cos, exp, pi, sin, sqrt, tau

FPS = 24
END = 95 / FPS
COLORS = {
    "off white": "f2efe4",
    "navy blue": "172c48",
    "sky blue": "78bce8",
    "royal blue": "234dbe",
    "forest green": "234c38",
    "lime green": "aac840",
    "seafoam": "82c8ae",
    "aubergine": "552542",
    "mauve": "af8098",
    "taupe": "928476",
    "ocher": "cd8421",
    "pearl": "e7e3db",
    "gunmetal": "444b56",
    "ash": "aaa8a1",
    "pine": "dea967",
    "beech": "d6a16b",
    "lemon": "e8ed36",
    "chartreuse": "c6e534",
    "neon": "ddf733",
    "maroon": "711b2c",
    "ruby": "ad1238",
    "vermilion": "d4432b",
    "rust": "ad4725",
    "terracotta": "b75738",
    "sand": "dfbd89",
    "honey": "d79637",
    "mahogany": "693326",
    "slate": "485463",
    "graphite": "393c40",
    "sky": "78bce8",
    "azure": "328ad0",
    "sapphire": "1948a3",
    "jade": "219271",
    "forest": "234c38",
    "sage": "96ad80",
    "mustard": "daa126",
    "rose": "d95f77",
    "plum": "713458",
    "red": "b62417",
    "crimson": "981624",
    "scarlet": "d62c1a",
    "burgundy": "692238",
    "blue": "1a579c",
    "navy": "172c48",
    "cobalt": "154ab6",
    "teal": "147875",
    "turquoise": "20b8b0",
    "cyan": "31afc0",
    "aqua": "5bbfbd",
    "mint": "93cabb",
    "yellow": "ffc337",
    "amber": "cb6815",
    "orange": "e95715",
    "ochre": "cd8421",
    "cream": "f1dfba",
    "beige": "d2b790",
    "ivory": "f9f2d7",
    "white": "f3f2e9",
    "black": "17191c",
    "charcoal": "33353a",
    "gray": "858685",
    "grey": "858685",
    "green": "247756",
    "lime": "aac840",
    "olive": "797740",
    "emerald": "0c805c",
    "brown": "754525",
    "tan": "ba9169",
    "pink": "ee92a4",
    "salmon": "df8379",
    "peach": "efa082",
    "coral": "ed6754",
    "purple": "7444a3",
    "violet": "7440af",
    "lavender": "a98dd0",
    "lilac": "b195cc",
    "magenta": "b32169",
    "indigo": "423792",
    "golden": "e5ad44",
    "gold": "f4b953",
    "silver": "c7ced4",
    "copper": "d98655",
    "brass": "d6a452",
    "bronze": "ae7341",
    "steel": "b2bbc5",
    "chrome": "dbe0e4",
    "walnut": "714124",
    "oak": "bb8754",
    "maple": "dead74",
    "birch": "e2bb83",
}
FINISH = {
    "paper": r"paper|cardstock|parchment|cardboard|stationery|envelope",
    "leather": r"leather|hide",
    "fabric": r"canvas|linen|cloth|denim|fabric|cotton",
    "cork": r"cork",
    "metal": r"metals?|metallic|stainless|steel|iron|gunmetal|chrome|chromed|alumini?um|brass|bronze|copper|gold|silver|titanium",
    "wood": r"wood(?:en)?|timber|oak|walnut|maple|birch|pine|beech|bamboo|hardwood|parquet|butcher block",
    "glass": r"glass|crystal|transparent|translucent|clear",
    "stone": r"granite|concrete|slate|stone|cement|rock|basalt|terrazzo|asphalt|limestone",
    "rubber": r"rubber(?:y|ized)?|silicone|latex|elastic",
    "felt": r"felt|baize|velvet|suede",
    "ceramic": r"ceramic|porcelain|china|enamel|glazed|tile[ds]?",
    "plastic": r"plastic|resin|acrylic",
}
SHAPE = {
    "sphere": r"basketballs?|baseballs?|volleyballs?|softballs?|footballs?|handballs?|cannonballs?|bobs?|ball bearings?|balls?|spheres?|bearings?|marbles?|orbs?|beads?|billiards?",
    "cube": r"cubes?|blocks?|boxes|box|bricks?|cuboids?|dice|die|weights?",
    "roller": r"rollers?|rolling pins?",
    "cylinder": r"cylinders?|rods?|pistons?|plungers?|stamps?|seals?|mallets?|dowels?|tampers?|pucks?|dis[ck]s?|penn(?:y|ies)|coins?|washers?",
    "pebble": r"pebbles?|stones?|rocks?",
    "drop": r"droplets?|raindrops?|drops?",
}
SOFT = r"wax|plasticine|mud|snow|kinetic sand|(?:memory |viscoelastic |soft )?foam|sponge[s]?|cushions?|pillows?|mattress|putty|dough|clay|sand|gel(?:atin)?|rubber (?:pad|mat|sheet)|silicone (?:pad|mat|sheet)|soft (?:pad|mat|surface|slab)"
WET = r"water|pond|puddle|liquid|pool|lake|ripple\w*|rain(?:drop)?s?"
ACT = r"(?:drag|skid|ricochet|imprint|emboss|stamp(?:s|ed|ing)|withdraw|remov|retract|rise|risen|oscillat|accelerat|coast|roll|slid|glid|bounc|drop|fall|land|rais|lift|descend|mov|push|pull|releas|indent|dent|press|squash|squeez|sink|sank|compress|deform|recover|rebound|resil|restor|settle|collid|knock|impact|contact|hit|tap|strik|struck|smash|crash|bang|slam|smack|transfer|swing|wobbl|spin|spun|toppl|tip|tumb|rocking|ripple|splash|drip|skip|skim|bump|depress|run|flatten|displac|bounc|oscillat|leav|spring|dimpl|plung|dip|return|toss|throw|launch)\w*"
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()  # noqa: SIM905 - Keep the ordered vocabulary intact.
NUMBER = r"(?:\d*\.?\d+|" + "|".join(NUMBERS) + r"|half(?: a)?|a half)"
UNIT = r"(?:seconds?|secs?|s|frames?)"


def has(p, s):
    return re.search(r"\b(?:" + p + r")\b", s)


def number(n):
    if n.startswith("half") or n == "a half":
        return 0.5
    return float(NUMBERS.index(n)) if n in NUMBERS else float(n)


def clamp(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))


def timing(s, kind):
    """Attach time cues to actions. A shot length is separate from an action duration."""
    guided = kind in ("magnet", "thread")
    defaults = {
        "pad": 0.68,
        "water": 0.94,
        "cradle": 0.45,
        "domino": 0.54,
        "collision": 1.4,
        "bounce": 0.85,
    }
    s = re.sub(r"\b(?:over|during|for) (?:the )?first second\b", "over one second", s)
    s = re.sub(r"\b(?:over|during|for) (?:the )?(?:last|final) second\b", "last one second", s)
    s = re.sub(
        r"\b(?:over|during) (?:the )?(second|third|fourth) second\b",
        lambda m: "at " + str({"second": 1, "third": 2, "fourth": 3}[m[1]]) + " seconds",
        s,
    )
    t = {"start": 0.0, "end": END}
    # Record fixed endpoints before retiming. Frame indices are one based.
    if kind == "domino":
        s = re.sub(r"\b(?:toppl\w*|tip(?:s|ping|ped)?|cascade\w*|knock\w*)\b", "fall", s)
        s = re.sub(r"\b(?:last|final) (?:\w+ ){0,3}falls?\b", "finish", s)
    cues = {
        "release": r"lift|withdraw|retract|rais|remov|pull|ris(?:e|ing)|releas",
        "end": r"stop|halt|finish|end|settl|comes? to (?:a )?rest|at rest|resting",
        "recover": r"recover|regain|restor|return",
        "hold": r"hold|stay|remain|wait|paus|linger|rest|still",
        "start": r"begin|start|roll|slid|glid|drop|fall|swing|move",
        "hit": r"hit|land|impact|contact|collid|strik|struck|compress|press|touch|meet|descend|lower|sink|bounc",
    }
    if guided:
        cues["start"] += r"|attract|accelerat|approach|draw|descend"
        cues["hit"] += r"|stick|attach|snap|latch|catch|reach|seat"
        # Descent starts the flight. Contact is with the support below the guide.
        cues["hit"] = cues["hit"].replace("|descend", "")
    verbs = re.compile(
        r"\b(?:" + "|".join(f"(?P<{key}>{v})" for key, v in cues.items()) + r")\w*\b"
    )
    for m in re.finditer(
        rf"\b(?:(at|by|after|for|over|from|until|to|during|last|final|first)\s+(?:about |the |exactly |roughly )?)?(?:frame\s+({NUMBER})|({NUMBER}|a|an)\s*({UNIT}))\b",
        s,
    ):
        op, frame, n, unit = m.groups()
        if n in ("a", "an") and unit == "s":
            continue
        val = 1 if n in ("a", "an") else number(frame or n)
        before, after = s[: m.start()], s[m.end() :]
        if (
            not frame
            and unit.startswith("second")
            and (n in ("a", "the") and re.match(r" (?!later|before|then|after|and)\w+", after))
        ):
            continue
        duration = op in ("for", "over", "during", "first", "final", "last") or (
            not op and not frame
        )
        if frame or unit.startswith("frame"):
            val = (val - int(not duration)) / FPS
        if duration and (
            val >= END
            or re.match(
                r" (?:shot|long|clip|video|scene|take|sequence|animation|view|close up|duration)\b",
                after,
            )
        ):
            continue
        clause = re.split(r"(?<!\d)\.|\.(?!\d)|[!,;]|\bthen\b", before)[-1]
        prev = list(verbs.finditer(clause))
        nxt = verbs.search(after.split(".")[0][:62])
        verb = prev[-1].lastgroup if prev else nxt.lastgroup if nxt else None
        if (
            not duration
            and verb in ("start", "hold")
            and prev
            and kind in ("collision", "domino", "water", "bounce", "cradle")
            and (has(r"into|onto|against", clause) or any(v.lastgroup == "hit" for v in prev))
        ):
            verb = "hit"
        if kind == "water" and has(r"enter\w*|pierc\w*|breaks? the surface|splash\w*", clause):
            verb = "hit"
        if op == "after" and nxt and (not prev or prev[-1].lastgroup == "hold"):
            verb = nxt.lastgroup
        if op in ("at", "by", "after") and not prev and nxt and re.match(r"^\s*[,;:]\s*", after):
            verb = nxt.lastgroup
        if duration:
            if (
                op == "first"
                and verb == "hold"
                or verb == "hold"
                and (
                    "hit" not in t
                    and not has(ACT, before)
                    or has(r"initial\w*|at first|starts?|begins?|wait\w*", before[-45:])
                )
            ):
                t["start"] = val
            elif op in ("last", "final") or verb == "hold" and kind != "pad":
                t["end"] = END - val
            elif verb == "hold":
                t["hold"] = val
            elif verb == "recover":
                t["recover"] = val
            elif verb == "release" and kind == "pad":
                t["lift_duration"] = val
            elif verb == "hit" and kind == "pad":
                t["hit"] = t["start"] + val
            elif (
                verb == "start"
                and kind in ("travel", "spin", "domino")
                or verb == "hit"
                and kind == "bounce"
                and op
            ):
                t["end"] = t["start"] + val
            elif (
                guided
                and verb in ("start", "release", "hit", "end")
                and op
                or verb == "start"
                and kind in ("bounce", "water")
                and op
            ):
                t["hit"] = t["start"] + val
                if guided:
                    t["start_explicit"] = True
            continue
        if verb == "start" and kind == "domino" and op == "by":
            verb = "end"
        if guided and op in ("to", "until") and verb != "hold":
            verb = "end"
        elif op == "from" or (verb == "release" and kind != "pad"):
            verb = "start"
        elif op in ("to", "until") or verb == "hold":
            verb = (
                "release"
                if kind == "pad"
                else "end"
                if op in ("by", "to") or op == "until" and verb != "hold"
                else "start"
            )
        elif verb == "recover" or (kind in ("travel", "spin") and op == "by"):
            verb = "end"
        if guided and verb == "start" and op == "by":
            verb = "hit"
        if (
            (guided or kind in ("bounce", "water", "domino", "collision"))
            and verb == "hit"
            and "hit" in t
        ):
            if has(r"final|last|settles?|rest", before[-36:]):
                verb = "end"
            else:
                t["multiple_hits"] = True
                continue
        if verb == "start":
            t["start_explicit"] = True
        if verb == "end" and op == "at":
            t["exact_end"] = True
        t[verb or "hit"] = val
    t["start_explicit"] = (
        t.get("start_explicit", False)
        or t["start"] != 0
        or bool(
            has(
                r"(?:start\w*|drop\w*|fall\w*|releas\w*) (?:at |on |from )?(?:frame (?:1|one)|(?:0|zero) ?s(?:econds?)?)|from (?:the )?(?:first frame|beginning|start)|immediately",
                s,
            )
        )
    )
    t["end_explicit"] = t["end"] != END or bool(
        has(r"(?:by|at|until|to) (?:frame 96|(?:4|four) ?s(?:econds?)?)", s)
    )
    bounds = (t["start"], t.get("hit"), t["end"])
    start = t["start"] = clamp(t["start"], 0, END - 0.35)
    end = t["end"] = clamp(t["end"], start + 0.3, END)
    t["hit_explicit"] = "hit" in t
    t["hit"] = clamp(
        t.get("hit", start + defaults.get(kind, 0)), start + 0.08, end if guided else end - 0.1
    )
    if (
        start != bounds[0]
        or bounds[1] is not None
        and bounds[1] != t["hit"]
        or abs(end - bounds[2]) > 1 / FPS + 1e-8
    ):
        t["conflicting_times"] = True
    t["release_explicit"] = "release" in t
    t.setdefault("release", t["hit"] + t.get("hold", 0.65 if kind == "pad" else 0))
    return t


def label(table, s, default):
    matches = [
        (m.start(), k) for k, v in table.items() for m in re.finditer(r"\b(?:" + v + r")\b", s)
    ]
    return max(matches)[1] if matches else default


def color(s, default):
    # Prefer explicit pigments to a subsequent material name such as steel or oak.
    matches = list(re.finditer(r"\b(?:" + "|".join(COLORS) + r")\b", s))
    if not matches:
        return default
    pigments = [
        m for m in matches if not has(FINISH["metal"] + "|" + FINISH["wood"] + "|slate", m[0])
    ]
    m = (pigments or matches)[-1]
    tone = re.search(
        r"\b(deep|dark|pale|light|pastel|bright|neon|fluorescent) (?:\w+ )?$", s[: m.start()]
    )
    if tone and m[0] not in ("white", "black"):
        code = COLORS[m[0]]
        weight = {"deep": -0.22, "dark": -0.42, "pale": 0.49, "light": 0.30, "pastel": 0.4}.get(
            tone[1], 0.12
        )

        def tint(v):
            return round(v * (1 - abs(weight)) + 255 * max(0, weight))

        return "".join(f"{tint(int(code[i : i + 2], 16)):02x}" for i in (0, 2, 4))
    return m[0]


def modifiers(s, at):
    before = re.split(
        r"[.,!?]|\b(?:under|beside|in|to|out|on|and|with|by|a|an|the|then|from|of|as|onto|against|across|along|over|down|behind|into|past|"
        + ACT
        + r")\b",
        s[:at],
    )[-1]
    return " ".join(before.split()[-6:])


def finish(description):
    """A surface treatment belongs to a particular body, independently of its substrate."""
    return label(
        {
            "matte": r"matte|matt|flat finish|dull|non reflective|unglazed|frosted",
            "satin": r"satin|semi gloss|brushed|honed",
            "glossy": r"gloss(?:y)?|shiny|polished|reflective|lacquered|glazed|varnished",
            "mirror": r"mirror(?:ed)?|mirror polished",
            "rough": r"coarse|rough|unfinished|porous|textured",
        },
        re.sub(
            r"\bnon reflective\b",
            "dull",
            description.replace("semi gloss", "satin").replace("mirror polished", "mirror"),
        ),
        "",
    )


def surface_description(s, match):
    """Read both sides of 'floor of oak' without consuming the next action or camera cue."""
    prefix = modifiers(s, match.start())
    tail = re.match(
        r" (?:made of|of|in|is|painted|finished in|with (?:an? )?)\s*((?:\w+ ?){1,5})",
        s[match.end() :],
    )
    extra = ""
    if tail:
        extra = re.split(
            r"\b(?:on|and|under|beside|against|from|with|a|an|the|at|then|" + ACT + r")\b", tail[1]
        )[0]
        if has(r"balls?|spheres?|blocks?|domino\w*|backdrop|background|camera|view", extra):
            extra = ""
    return " ".join((prefix, match[0], extra)).strip()


def description(s, prop):
    i, j, _, _ = prop
    prefix = modifiers(s, i)
    tail = s[j:]
    treatment = re.match(r" with (?:an? )?((?:\w+ ){1,3})(?:finish|coating|sheen|glaze)\b", tail)
    if treatment:
        prefix += " " + treatment[1].strip()
    extra = re.match(r" (?:made of|painted|in|is|of|colored|coloured) ((?:\w+ ?){1,4})", tail)
    if extra:
        suffix = re.split(r"\b(?:with|on|and|the|a|an|above|" + ACT + r")\b", extra[1])[0]
        if not has(r"court|floor|wall|table|pad|room|backdrop|background|scene", suffix):
            prefix += " " + suffix
    return prefix


def tile_description(s, dom):
    """Collect tile attributes without inheriting the worktop or backdrop."""
    attrs = description(s, (dom.start(), dom.end(), "tile", dom[0]))
    # Recover comma-separated adjectives without crossing a clause boundary.
    adjectives = r"plain|blank|unmarked|pipless|dotless|matte?|glossy|satin|" + "|".join(COLORS)
    listed = re.search(r"\b((?:(?:" + adjectives + r"), )+)(?:\w+ ){0,4}$", s[: dom.start()])
    if listed:
        attrs = listed[1] + attrs
    tail = s[dom.end() :]
    predicate = re.match(r" (?:tiles? )?(?:are|look|finished in) (?:all )?([^.,!?]+)", tail)
    if predicate:
        attrs += (
            " "
            + re.split(
                r"\b(?:on|over|across|against|with|and|under|in|beside|then|" + ACT + r")\b",
                predicate[1],
            )[0]
        )
    return attrs.strip()


def unmarked_tiles(s, attrs):
    """Plain applies to the tiles or their faces, not to other scene elements."""
    blank = r"plain|blank|unmarked|undecorated|pipless|dotless|unnumbered|solid colou?r(?:ed)?"
    if has(
        r"(?:no|without|free of) (?:any )?(?:(?:visible|painted|white|black|colored|coloured) )?(?:dots?|pips?|markings?|numbers?|spots?)|(?:dot|pip|marking) free",
        s,
    ):
        return True
    if has(r"with (?:\w+ ){0,2}(?:dots|pips)", s):
        return False
    return bool(
        has(blank, attrs)
        or has(r"solid (?:" + "|".join(COLORS) + r")", attrs)
        or has(r"(?:" + blank + r") (?:faces?|sides?)|faces? (?:are |is )?(?:" + blank + r")", s)
    )


def markings(s, prop, col, misses):
    i, j, shape, _noun = prop
    region = s[max(0, i - 48) : j]
    sport = has(
        r"basketball|baseball|tennis|billiard|pool|ping pong|soccer|volleyball|football|golf|bowling|softball",
        region,
    )
    sport = sport[0] if sport else ""
    mark = has(
        r"seams?|stitch(?:es|ing)?|strip(?:e[ds]?|ing)|bands?|rings?|grooves?|channels?|thin lines?",
        s,
    )
    if shape != "sphere":
        if mark and has("stripe|stripes|striped|seam", s):
            misses.append("markings on a non-spherical body")
        return {}
    if sport in ("soccer", "football", "volleyball", "golf", "bowling"):
        misses.append("specialized ball panels, dimples or holes")
    style = {
        "tennis": "wave",
        "basketball": "channels",
        "baseball": "stitches",
        "softball": "stitches",
    }.get(sport)
    if mark and not re.search(r"\b(?:no|without) $", s[: mark.start()]):
        m = mark[0]
        style = (
            "wave"
            if has("curved|wavy|curving|sinuous", s[max(0, mark.start() - 23) : mark.start()])
            else "stripe"
            if m.startswith(("strip", "band", "ring"))
            else style or "line"
        )
    if not style:
        return {}
    shade = {"channels": "black", "stitches": "red"}.get(
        style, "white" if col != "white" else "black"
    )
    quantity = 1
    if mark:
        desc = modifiers(s, mark.start())
        number_match = has(NUMBER, desc)
        if number_match:
            quantity = int(number(number_match[0]))
        elif mark[0] in ("stripes", "bands", "rings"):
            quantity = 3
        shade = color(desc, shade)
        if mark.start() < i and shade == col:
            shade = "white" if col != "white" else "black"
    if quantity > 6:
        misses.append("more than six markings")
    return {
        "style": style,
        "color": shade,
        "count": max(1, min(6, quantity)),
        "vertical": bool(has(r"vertical (?:\w+ )?(?:band|stripe|line|seam)\w*", s)),
        "width": 0.035
        if has("thin|narrow|fine", s)
        else 0.25
        if has("broad|wide|thick", s)
        else 0.135
        if style == "stripe"
        else 0.055,
    }


def motif_spec(s, misses):
    shape = has(
        r"star|heart|diamond|triangle|circle|ring|hexagon|square|cross|flower|crescent|circle|spiral|sun|pentagon|oval|moon|leaf|crown|snowflake",
        s,
    )
    if (
        shape
        and shape[0] in ("square", "oval")
        and re.match(r" (?:\w+ ){0,2}(?:stamp|pad|block|seal|sheet|base)", s[shape.end() :])
    ):
        shape = None
    if not shape:
        shape = has("star|heart|diamond|hexagon|triangle|flower|cross|ring|pentagon", s)
    if not shape:
        if has(r"emblem|relief|symbol|design|monogram|pattern|crest|motif|insignia", s):
            misses.append("unspecified relief design")
        return {}
    if shape[0] in ("spiral", "crescent", "moon", "leaf", "crown", "snowflake"):
        misses.append("unsupported relief outline")
        return {}
    n = has(r"(" + NUMBER + r") (?:point\w*|petals?|tips?|rays?|sides?)", s)
    tips = int(number(n[1])) if n else 5
    if tips < 3 or tips > 12:
        misses.append("relief point count outside three to twelve")
    return {
        "shape": shape[0],
        "tips": int(clamp(tips, 3, 12)),
        "raised": not bool(
            has(r"incised|recessed|deboss\w*|engraved|inset|sunken|indented|carved|intaglio", s)
        ),
    }


def rebound_count(s, misses):
    s = re.sub(r"\b(?:with |and )?no (?:further|more) (?:bounc|rebound)\w*", "", s)
    if has(
        r"(?:no|zero|without|never|does not|doesn.t)(?: a| any| further| more)? (?:bounc|rebound)\w*|sticks? (?:the landing|on impact)",
        s,
    ):
        return 0
    landings = has(
        r"(?:hits?|touches?|contacts?) (?:the )?(?:ground|floor|surface|table|court) (once|twice|thrice|"
        + NUMBER
        + r")|("
        + NUMBER
        + r") (?:ground |floor |surface )?(?:contacts|impacts|landings)",
        s,
    )
    multiplicity = {"single": 1, "a single": 1, "once": 1, "twice": 2, "thrice": 3}
    count = has(
        r"(?:bounc\w*|rebound\w*|hops?) (?:(?:exactly|just|only|back|up|visibly|clearly|gently|briefly|lightly|vertically|in place) ){0,3}(once|twice|thrice|"
        + NUMBER
        + r")\b(?!\s*(?:seconds?|secs?|frames?|s)\b)|("
        + NUMBER
        + r"|a single|single) (?:(?:full|distinct|visible|progressively|clear|small|big|little|high|low|smaller|lower|diminishing|complete|separate|quick|successive|heavily|lightly|strongly|damped|slow|soft|elastic|decreasing|gentle|short|tiny|consecutive|more) ){0,4}(?:bounces?|rebounds?|hops?)|("
        + NUMBER
        + r") times",
        s,
    )
    if not count:
        count = has(r"(?:bounc\w*|rebound\w*|hops?) (?:\w+ ){1,6}(once|twice|thrice)", s)
    if landings and (
        not count or count.start() >= landings.start() and count.end() <= landings.end() + 6
    ):
        token = landings[1] or landings[2]
        contacts = multiplicity[token] if token in multiplicity else int(number(token))
        if not 1 <= contacts <= 7:
            misses.append("impact count outside one to seven")
        return int(clamp(contacts - 1, 0, 6))
    if count:
        token = next(x for x in count.groups() if x)
        amount = multiplicity[token] if token in multiplicity else int(number(token))
        if amount > 6:
            misses.append("more than six rebounds")
        return min(amount, 6)
    if has(r"(?:a|one) (?:\w+ )?(?:bounce|rebound|hop)|bounces? (?:back )?up (?:and|then)", s):
        return 1
    return 3 if has(r"bounc\w*|rebound\w*|hops?|spring\w* back up", s) else 0


def rebound_loss(s):
    """Convert per-bounce height retention to normal velocity restitution."""
    explicit = has(r"(?:coefficient of restitution|restitution|cor) (?:of |is |= )?(\d*\.?\d+)", s)
    if explicit:
        return float(explicit[1])
    ratio = has(
        r"(?:reaches?|to|retains?|keeps?|loses?|losing|by|at) (?:about |roughly )?(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:of )?(?:the |its |each |previous |prior |bounce )*(?:height|energy|lower|less)",
        s,
    )
    if ratio:
        fraction = float(ratio[1]) / 100
        if has("loses?|losing|by|less|lower", ratio[0]):
            fraction = 1 - fraction
        return sqrt(max(0, fraction))
    if has(
        r"half (?:as high|(?:of )?(?:the |its |previous |prior |original |bounce )*height)|halv\w* (?:\w+ ){0,4}height|height (?:is )?halv\w*",
        s,
    ):
        return sqrt(0.5)
    return None


def motion_direction(s, kind):
    s = re.sub(
        r"\b(?:lighting|light|shadow\w*|reflection|lens|highlight)\b(?: (?:falls?|from|at|to|on|casts?|the|upper|bottom|lower|frame|camera|towards?)){0,5} (?:left|right)\b",
        "",
        s,
    )
    d = has(
        r"(left|right) (?:side )?to (?:the )?(?:left|right)|from (?:the )?(?:far )?(left|right)|(?:starts?|begins?|released|pulled|held|raised|drawn|placed|displaced) (?:\w+ ){0,3}(left|right)",
        s,
    )
    if d:
        return "right" in d.groups()
    d = has(
        r"(?:towards?|to|go\w*|roll\w*|mov\w*|slid\w*|travell?\w*|bounc\w*|swing\w*|fac\w*|fall\w*|glid\w*|down|heads?|accelerat\w*) (?:the )?(left|right)|(left|right)wards?|(?:on|at) (?:the )?(left|right)",
        s,
    )
    if d:
        if d[3]:
            return d[3] == "right"
        return "left" in d.groups()
    return kind == "cradle" and bool(has(r"right(?:most)? (?:end|bob|ball|sphere)", s))


ORDINALS = [
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
    "thirteenth",
    "fourteenth",
    "fifteenth",
    "sixteenth",
    "seventeenth",
    "eighteenth",
    "nineteenth",
    "twentieth",
]
ORDINAL = r"(?:" + "|".join(ORDINALS) + r"|\d+(?:st|nd|rd|th)|last|final|middle|center|centre)"
TILES = r"(?:domino(?:es|s)?|tiles?|blocks?|slabs?|pieces?)"


def ordinal_index(word, count):
    if word in ("last", "final"):
        return count - 1
    if word in ("middle", "center", "centre"):
        return count // 2 if count % 2 else -1
    if word in ORDINALS:
        return ORDINALS.index(word)
    return int(word[:-2]) - 1


def indexed_descriptions(s):
    """Separate explicit attributes of individual members from the shared palette."""
    changes = []
    nouns = (
        TILES
        if has(r"domino\w*|(?:row|line|chain) of (?:\w+ ){0,5}(?:blocks|tiles|slabs)", s)
        else r"(?:balls?|bobs?|spheres?|marbles?|pucks?|cubes?|blocks?|bearings?)"
    )
    if not has(nouns, s):
        return s, changes
    attr = (
        "|".join(COLORS)
        + "|"
        + "|".join(FINISH.values()).replace("|tile[ds]?", "")
        + (
            r"|matte?|glossy?|shiny|satin|brushed|polished|rough|lacquered|mirror|dull|frosted|dark|light|pale|bright"
        )
    )
    pattern = re.compile(
        rf"\b({ORDINAL})(?: and (?:the )?({ORDINAL}))?(?: ({nouns}|one))? "
        rf"(?:(?:is|are|in|painted|made of|should be|finished in) )?"
        rf"((?:(?:{attr})\b ?){{1,6}})"
    )

    def collect(m):
        tail = s[m.end() :]
        if not m[3] and re.match(rf"(?:{nouns}|floor|table|surface|base|wall|shot)\b", tail):
            return m[0]
        if not m[3] and not has(nouns, s[: m.start()]):
            return m[0]
        for word in m.group(1, 2):
            if word:
                changes.append((word, m[4]))
        return m[0][: m.start(4) - m.start()]

    return re.sub(r" +", " ", pattern.sub(collect, s)), changes


def member_style(s, index, material, shade, role):
    for change in s.get("member_styles", ()):
        if change["index"] == index:
            material = change["material"] or material
            shade = change["color"] or shade
            if change["finish"]:
                role = f"member_{index}"
    return material, shade, role


def tile_cues(s, count, misses):
    """A named tile starts falling when its predecessor reaches it."""
    cues = []
    instant = rf"(?:frame {NUMBER}|{NUMBER} ?(?:s|secs?|seconds?))"
    event = (
        rf"(?:the )?({ORDINAL}) (?:{TILES} )?(?:(?:begins?|starts?) (?:to )?|is )?"
        r"(?:tipp\w*|tips?|fall\w*|toppl\w*|hit|struck|knocked over)"
    )

    def capture(m):
        when, name = (m[1], m[2]) if m[1] else (m[4], m[3])
        if name in ("first", "last", "final") and not has(r"hit|struck|begins?|starts?", m[0]):
            return m[0]
        i = ordinal_index(name, count)
        if not 0 <= i < count:
            misses.append("tile timing index outside the row or ambiguous")
        else:
            time = (
                (number(when[6:]) - 1) / FPS
                if when.startswith("frame ")
                else number(re.match(NUMBER, when)[0])
            )
            cues.append([i, time])
        return " "

    return re.sub(rf"\bat ({instant}),? {event}\b|\b{event} at ({instant})\b", capture, s), cues


def guided_pair(s, motion):
    """Resolve the free body first, independent of active/passive word order."""
    magnet = has(r"magnets?|electromagnets?", s)
    clip = has(r"(?:paper ?|wire )clips?", s) or has(r"clips?(?! (?:of|showing|featuring))", s)
    ring = has(r"rings?|washers?|hoops?|annul(?:us|i)|collars?|torus|tori|donuts?|doughnuts?", s)
    peg = has(r"pegs?|dowels?|posts?|spindles?|pins?|rods?|poles?|shafts?", s)
    if magnet and has(
        r"attract\w*|pull\w*|draw\w*|slid\w*|snaps?|snapping|stick\w*|cling\w*|attach\w*|glid\w*|accelerat\w*|latch\w*|mov\w*|approach\w*",
        motion,
    ):
        mover = (
            clip
            or ring
            or has(r"ball bearings?|bearings?|balls?|spheres?|cubes?|blocks?|pucks?|dis[ck]s?", s)
        )
        if mover:
            shape = "clip" if clip else "ring" if ring else label(SHAPE, mover[0], "cube")
            return "magnet", mover, shape, magnet
    if (
        ring
        and peg
        and has(
            r"drop\w*|fall\w*|descend\w*|slid\w*|slip\w*|glid\w*|thread\w*|land\w*|settle\w*|lower\w*|releas\w*|plummet\w*|sink\w*",
            motion,
        )
    ):
        return "thread", ring, "ring", peg
    return None


def component_description(s, match):
    """Isolate the local finish, including post-nominal paint and material cues."""
    before = re.split(
        r"\b(?:above|below|around|towards?|beneath|attract\w*|draw\w*|near|supporting|facing|holding)\b",
        modifiers(s, match.start()),
    )[-1]
    after = re.match(
        r" (?:made (?:of|from)|painted|is|of|colou?red|finished in|with (?:an? )?)([^,.;]+)",
        s[match.end() :],
    )
    if after and not re.match(
        r" with (?:\w+ ){0,5}(?:poles?|tips?|ends?|prongs?|base|peg|clips?|rings?)\b",
        s[match.end() :],
    ):
        extra = re.split(
            r"\b(?:above|below|over|around|on|at|from|and|with|to|the|a|an|into|towards?|near|attract\w*|"
            + ACT
            + r")\b",
            after[1],
        )[0]
        if not has(
            r"poles?|tips?|ends?|prongs?|base|peg|clips?|rings?|desk|table|background", extra
        ):
            before += " " + extra
            if after[0].startswith(" painted "):
                before += " painted"
    return before.strip()


def plan(text: str):
    """Recognise coupled motions with at least one identifiable participant."""
    s = re.sub(r"\s+", " ", re.sub(r"[-_/\u2010-\u2014]", " ", text.lower())).strip()
    s = re.sub(r"\btable tennis\b", "ping pong", s)
    if not s or has(
        r"stack|stacked|tower|juggle|juggling|orbiting planets|still life|balloon|crystal ball on|person|people|man|woman|child|dog|cat|car|vehicle|robot|character|planet|explosion|ocean|pour\w*|faucet|syrup|milk|coffee|lava|shatter\w*|breaks|melts?|fire|smoke|snowball|city|ping pong game|pool table game|bouncing castle|dance\w*",
        s,
    ):
        return None
    s, descriptions_by_member = (
        indexed_descriptions(s)
        if has(ORDINAL, s)
        and has(
            r"domino\w*|cradle|row|line|chain|collid\w*|hit\w*|strik\w*|knock\w*|into|against|each other",
            s,
        )
        else (s, [])
    )
    s_motion = re.sub(
        r"\b(?:camera|lens|viewpoint|light|shadow|highlight|scene) (?:(?:slowly|steadily|smoothly|only|gently|is|then|briefly|quickly|gradually) ){0,3}(?:roll|glid|slid|mov|fall|drop|swing|track|follow|push|pull|pan|lift)\w*",
        " ",
        s,
    )
    s_motion = re.sub(
        r"\b(?:rolling pin|ball bearing|roller|still life|rolling shutter|drop shadow)\b",
        " ",
        s_motion,
    )
    pad = has(
        SOFT,
        re.sub(
            r"\b(?:clay court|foam (?:ball|cube|sphere)|wax (?:ball|block))\b",
            lambda m: " " * len(m[0]),
            s,
        ),
    )
    wet = has(
        WET,
        re.sub(
            r"\bpool (?:of (?!water|liquid)\w+|balls?|table|cue|game)\b|\bwater (?:bottle|glass)\b",
            "",
            s,
        ),
    )
    cradle = has(r"newton(?:'s|\u2019s|s)? cradle|cradle|pendulums?", s)
    dom = has(r"domino(?:es|s)?", s)
    plain_tiles = False
    if (
        not dom
        and has(
            r"(?:row|line|chain|series) of|(?:tiles|blocks|slabs) (?:stand\w* |placed |arranged )?in (?:a |one )?(?:straight )?(?:row|line|chain|series)",
            s,
        )
        and has(
            r"toppl\w*|chain reaction|knock\w* (?:\w+ ){0,3}over|fall\w* (?:\w+ ){0,3}(?:sequence|one by one|after another)",
            s,
        )
    ):
        dom = has(r"tiles|blocks|slabs", s)
        plain_tiles = bool(dom)
    action = has(ACT, s_motion)
    guided = guided_pair(s, s_motion)
    if (
        not action
        and not guided
        and not ((cradle and "newton" in s) or (dom and has("cascade|chain reaction", s)))
    ):
        return None
    props = []
    for k, pat in SHAPE.items():
        for m in re.finditer(r"\b(?:" + pat + r")\b", s):
            tail = s[m.end() :]
            # A later reference to a member of the row is not a starter.
            if (
                plain_tiles
                and m[0].rstrip("s") == dom[0].rstrip("s")
                and (
                    m.start() == dom.start()
                    or (
                        m.start() > dom.start()
                        and re.search(
                            r"\b(?:left|right|middle|first|last|next|second|third|end|all|all (?:\w+)|the) $",
                            s[: m.start()],
                        )
                    )
                )
            ):
                continue
            if (
                m[0] in ("stone", "rock", "marble")
                and re.search(
                    r"\b(?:on|over|across|onto|along|off|down) (?:(?!an? |the )\w+ ){0,4}$",
                    s[: m.start()],
                )
                and not re.match(r" (?:roll|slid|hit|bounc|fall|mov)\w*", tail)
            ):
                continue
            if m[0] in ("seal", "seals", "stamp", "stamps") and (
                re.match(r" (?:of |in )?(?:wax|clay|foam|paper)\b", tail)
                and has(r"stamp|tamper|press", s[: m.start()])
                or props
                and m[0] in ("seal", "seals")
                and pad
            ):
                continue
            if (
                k == "sphere"
                and m[0] in ("ball", "balls")
                and re.match(r" (?:court|field|track|game|pit)\b", tail)
            ):
                continue
            if re.search(
                r"\b(?:background|backdrop|beside|behind|past|next to|in front of|shadow of|reflection of|shaped like) (?:\w+ ){0,4}$",
                s[: m.start()].rstrip() + " ",
            ) and not has(r"roll\w*|slid\w*|fall\w*|bounc\w*|press\w*", tail[:28]):
                continue
            if k == "drop" and (
                not wet
                or (
                    re.match(r" (?:a |the |down|onto|into|from|on |to )", tail)
                    and not has("water|rain", s[max(0, m.start() - 8) : m.start()])
                )
            ):
                continue
            if m[0] in ("rock", "stone", "marble") and re.match(
                r" (?:surface|slab|counter\w*|top|floor|table\w*|tile|pad|base|platform|plate|plane|block|ball|sphere|cube|wall|ramp|plinth)",
                tail,
            ):
                continue
            if k == "cube" and pad and 0 <= m.start() - pad.end() <= 2:
                continue
            if m[0] == "bearings" and s[: m.start()].endswith("ball "):
                continue
            if m[0] in ("ball", "sphere", "billiard", "metal", "marble") and re.match(
                r" (?:ball|sphere|bearing)s?\b", tail
            ):
                continue
            if m[0] == "block" and pad and re.match(r" of (?:\w+ ){0,3}(?:" + SOFT + r")", tail):
                continue
            props.append((m.start(), m.end(), k, m[0]))
    props.sort()
    if len(props) > 1 and props[0][2] == "drop" and props[0][3] in ("drop", "drops"):
        props.pop(0)
    # Definite references need not introduce another body.
    distinct = []
    for prop in props:
        attrs = description(s, prop)
        if has(ORDINAL, attrs) and (
            dom
            and prop[3] in ("block", "blocks")
            or distinct
            and distinct[0][3].endswith("s")
            and prop[2] == distinct[0][2]
            or cradle
            and distinct
            and prop[2] == "sphere"
            and not has("hit|struck|strikes", s[: prop[0]])
        ):
            continue
        if len(distinct) >= 2 and attrs in (
            "first",
            "second",
            "other",
            "original",
            "moving",
            "stationary",
        ):
            continue
        if (
            re.search(r"\b(?:the|this|that|same) (?:\w+ ){0,3}$", s[: prop[0]])
            and not has(r"second|other|next|another|stationary|opposing|resting", attrs)
            and any(
                p[2] == prop[2]
                and (
                    not attrs
                    or attrs == description(s, p)
                    or (
                        len(distinct) >= 2
                        and color(attrs, "")
                        and color(attrs, "") == color(description(s, p), "")
                        and label(FINISH, attrs, "") in ("", label(FINISH, description(s, p), ""))
                    )
                )
                for p in distinct
            )
        ):
            continue
        distinct.append(prop)
    props = distinct
    # A passive target can be mentioned before its moving partner.
    passive = has(r"(?:hit|struck|pushed|knocked|tapped|bumped|impacted) (?:\w+ )?by", s)
    if len(props) > 1 and (
        passive
        or (
            has(r"still|stationary|rest|wait\w*|motionless", s[: props[1][0]])
            and not has(r"hit\w*|roll\w*|strik\w*|knock\w*|collid\w*", s[props[0][1] : props[1][0]])
            and has(r"roll\w*|com\w*|slid\w*|approach\w*|hit\w*|strik\w*", s[props[1][1] :])
        )
    ):
        props[0], props[1] = props[1], props[0]
    swing_strike = r"hit\w*|strik\w*|knock\w*|collid\w*|taps?|bump\w*|smack\w*|swings? (?:\w+ ){0,2}(?:into|against)"
    if guided:
        kind, free, form, anchor = guided
        props = [
            (free.start(), free.end(), form, free[0]),
            (anchor.start(), anchor.end(), kind if kind == "magnet" else "peg", anchor[0]),
        ]
    elif cradle and ("newton" in s or (not pad and not wet and not dom)):
        kind = "cradle"
    elif dom:
        kind = "domino"
    elif pad and props and (pad[0] != "foam" or not wet):
        kind = "pad"
    elif wet and (props or has(r"rippl\w*|raindrop\w*|drip\w*", s)):
        kind = "water"
    elif not props or wet or pad:
        return None
    elif has(
        r"rebound\w* off|bounc\w* off|meets?|taps?|struck|push\w*|contact\w*|collid\w*|collision\w*|knock\w*|hit\w*|strik\w*|bump\w*|crash\w*|smash\w*|transfer\w*|into|against|ricochet\w*",
        s,
    ) and (
        len(props) > 1
        or has(
            r"another|each other|wall|barrier|bumper|pair|together|line of|row of|(?:two|2|second) (?:\w+ ){0,3}(?:balls?|spheres?|blocks?|marbles?|pucks?|cubes?)",
            s,
        )
    ):
        kind = "collision"
    elif has(r"spin\w*|wobbl\w*|topples?|spun", s) and props[0][3] in (
        "coin",
        "penny",
        "disc",
        "disk",
        "washer",
    ):
        kind = "spin"
    elif has(r"bounc\w*|fall\w*|drop\w*|land\w*|rebound\w*|thrown|toss\w*|jump\w*|hops?", s_motion):
        kind = "bounce"
    elif has(r"roll\w*|slid\w*|glid\w*|skid\w*|coast\w*|mov\w*|accelerat\w*", s_motion):
        kind = "travel"
    else:
        return None
    misses = []
    if has(r"finger\w*|thumb|hands?|fist|palm|foot|feet|boot\w*|shoe\w*|human|handheld", s):
        if "handheld" not in s and not props:
            return None
        misses.append("human anatomy or handheld operation")
    if has(
        "stairs|steps|loop|(?:curved|circular|spiral|zigzag) (?:path|course|track|ramp)|in (?:an? )?(?:circle|arc|curve)|pathway|leaves the edge|off the edge",
        s,
    ):
        misses.append("complex path or edge transition")
    if has(
        r"text|logo|letter\w*|numbered|printed|patterned|checker\w*|label\w*|numerals?|monogram|digits?|eight ball",
        s,
    ):
        misses.append("specific markings")
    if has("dice|die", s) and not pad:
        misses.append("die markings and tumbling")
    if has(
        r"debris|crumb\w*|cracks?|dust|fragment\w*|grains|particles|spray|bubbles|mist|splatter|drips|wet trail",
        s,
    ):
        misses.append("fine particle or fluid detail")
    if kind != "cradle" and (
        has(r"strings?|ropes?|cords?", s) or kind != "thread" and has(r"suspend\w*|hang\w*", s)
    ):
        misses.append("suspension or tether")
    if has("slow motion|slowmo|slowly|slow", s):
        speed = 0.7
    elif has("quickly|rapidly|fast|quick", s):
        speed = 1.22
    else:
        speed = 1.0
    if kind == "water" and not props:
        props = [(0, 0, "drop", "droplet")]
    if not props:
        props = [(0, 0, "sphere", "ball")]
    _i, j, shape, noun = props[0]
    if kind == "cradle":
        shape = "sphere"
    if kind == "pad" and noun in ("stamp", "seal", "die", "tamper"):
        shape = "cube" if has(r"square|cuboid", modifiers(s, _i)) else "cylinder"
    if kind == "domino" and not j:
        shape = "tile"
    coin = noun in ("coin", "penny", "disc", "disk", "puck", "washer")
    if shape == "cylinder" and not coin and has(r"roll\w*", s):
        shape = "roller"
    if shape == "cube" and has(r"roll\w*|tumb\w*", s) and not has("slide|sliding|slides", s):
        return None
    basic = {
        "clip": "metal",
        "ring": "metal" if kind == "magnet" or noun.startswith("washer") else "wood",
        "sphere": "rubber",
        "tile": "ceramic",
        "roller": "wood",
        "pebble": "stone",
        "cube": "wood",
        "drop": "water",
        "cylinder": "metal",
    }
    mat = basic[shape]
    if (
        noun in ("bearing", "bearings", "ball bearing", "ball bearings", "weight", "weights")
        or kind == "cradle"
        or (kind == "pad" and noun == "sphere")
    ):
        mat = "metal"
    if noun in ("marble", "marbles"):
        mat = "glass"
    if noun == "puck":
        mat = "rubber"
    if "cue ball" in s or "billiard" in s or "pool ball" in s:
        mat = "plastic"
    if has("tennis", modifiers(s, _i)):
        mat = "felt"
    if has("ping pong|golf", modifiers(s, _i)):
        mat = "plastic"
    if noun in ("marble", "marbles") and has("opaque", s):
        mat = "stone"
    if noun == "brick":
        mat = "stone"
    if noun.startswith(("baseball", "softball", "volleyball", "football")):
        mat = "leather"
    tile_attrs = tile_description(s, dom) if dom else ""
    prefix = component_description(s, free) if guided else description(s, props[0])
    if kind == "cradle" and (not j or len(props) == 1 and has(swing_strike, s[:_i])):
        prefix = modifiers(s, cradle.start())
    if shape == "tile":
        prefix = tile_attrs
    mat = label(FINISH, prefix, mat) if shape != "drop" else "water"
    defaults = {
        "clay": "terracotta",
        "cork": "tan",
        "fabric": "cream",
        "paper": "ivory",
        "leather": "brown",
        "metal": "steel",
        "rubber": "red",
        "glass": "aqua",
        "wood": "oak",
        "stone": "gray",
        "ceramic": "ivory",
        "water": "aqua",
        "felt": "green",
        "plastic": "ivory",
    }
    default = defaults[mat]
    if noun == "puck":
        default = "black"
    if noun.startswith("basketball"):
        default = "orange"
    if noun.startswith(("baseball", "softball", "volleyball")) or has("cue|ping pong|golf", prefix):
        default = "white"
    elif has("tennis", prefix):
        default = "lemon"
    if kind == "cradle" and mat == "metal":
        default = "chrome"
    col = color(prefix, default)
    base_pat = r"worktop|workbench|table top|track|path|asphalt|conveyor belt|turf|grass|table(?:top|s)?|counter\w*|bench|floor|ground|surface|desk|board|shelf|ramp|incline|slope|plane|platform|plinth|slab|base|stage|court|paper|parchment|envelope|cardstock|pavement|lane|runway|mat|road|deck|ice|tiles?|platform"
    surfaces = [
        m
        for m in re.finditer(r"\b(?:" + base_pat + r")\b", s)
        if not (cradle and m[0] in ("plinth", "base"))
        and not (m[0] == "paper" and re.match(r" clips?\b", s[m.end() :]))
        and not (kind == "thread" and m[0] in ("plinth", "base", "platform", "board"))
        and not (guided and free.start() <= m.start() < free.end())
        and not (pad and 0 <= m.start() - pad.start() < len(pad[0]) + 2)
        and not (wet and m[0] == "surface" and has(WET, modifiers(s, m.start())))
        and not (
            dom
            and m[0] in ("tiles", "tile", "slab")
            and (
                m.start() == dom.start()
                or "domino" in modifiers(s, m.start())
                or has(ORDINAL, modifiers(s, m.start()))
            )
        )
        and not re.match(r" (?:level|height|view|angle|camera|shot)\b", s[m.end() :])
        and not (
            m[0] == "track"
            and (
                re.match(r" (?:the|it|a)\b", s[m.end() :]) or has("camera", modifiers(s, m.start()))
            )
        )
    ]
    base = ""
    if surfaces:
        # A later mention of "the floor" should not erase its earlier description.
        descriptions = [
            component_description(s, b) + " " + b[0] if guided else surface_description(s, b)
            for b in surfaces
        ]
        base = next(
            (
                d
                for d in reversed(descriptions)
                if color(d, "")
                or finish(d)
                or has("|".join(FINISH.values()) + "|marble|ice|turf|grass|clay", d)
            ),
            descriptions[-1],
        )
        if any(m[0] in ("ramp", "slope", "incline") for m in surfaces) and surfaces[-1][0] not in (
            "ramp",
            "slope",
            "incline",
        ):
            base = descriptions[-1]
    elif not guided:
        for m in re.finditer(r"\b(?:on|across|onto|over|along|down|off) (?:a |the )?([^.,]+)", s):
            desc = re.split(r"\b(?:and|with|from|against|under|then|at|for|" + ACT + r")\b", m[1])[
                0
            ]
            if has("|".join(FINISH.values()) + "|marble", desc) and not has(SOFT, desc):
                base = desc
    table = label(
        FINISH, base, "stone" if has("marble|court|pavement|road|ground", base) else "wood"
    )
    if has("pool table|billiard table", s):
        table = "felt"
    if has("clay court", base):
        table = "clay"
    if has("grass|turf", base):
        table = "felt"
    if has("ice", base):
        table = "plastic"
    if table == "wood" and not has(FINISH["wood"], base) and (finish(base) or color(base, "")):
        table = "plastic"
    table_color = color(
        base,
        "charcoal"
        if has("dark", base)
        else "cream"
        if has("pale|light", base)
        else {
            "wood": "walnut",
            "stone": "ivory" if has("marble", base) else "charcoal",
            "felt": "green",
            "clay": "terracotta",
            "plastic": "aqua" if has("ice", base) else "gray",
        }.get(table, defaults[table]),
    )
    context = tile_attrs if dom else modifiers(s, pad.start()) if pad else ""
    back = has("background|backdrop|studio sweep", s)
    backdrop = color(surface_description(s, back), "charcoal") if back else ""
    substrate = pad[0] if pad else ""
    soft = "foam"
    if has("pillow|mattress|cushion|pillows|cushions", substrate):
        soft = "fabric"
    elif has("wax", substrate):
        soft = "wax"
    elif has("sand|clay|putty|dough|plasticine|snow|mud", substrate):
        soft = "clay"
    elif has("rubber|silicone|gel|gelatin", substrate):
        soft = "rubber"
    padcolor = color(
        context,
        {
            "wax": "crimson",
            "clay": "white" if substrate == "snow" else "tan",
            "fabric": "cream",
            "rubber": "teal",
            "foam": "yellow" if "sponge" in substrate else "peach",
        }[soft],
    )
    pair = props[1] if len(props) > 1 else props[0]
    more = description(s, pair) if len(props) > 1 else ""
    target = pair[2] if len(props) > 1 else shape
    wall = has(r"wall|barrier|bumper", s)
    if wall and kind == "collision":
        target = "wall"
        more = surface_description(s, wall)
    othermat = label(FINISH, more, mat if target == shape else basic.get(target, "stone"))
    othercolor = color(more, col if target == shape else defaults[othermat])
    if guided:
        more = component_description(s, anchor)
        if kind == "magnet":
            othermat = "metal"
            othercolor = color(more, "red")
        else:
            othermat = label(FINISH, more, "wood")
            othercolor = color(more, "maple" if othermat == "wood" else defaults[othermat])
    if kind == "collision" and len(props) == 1 and not wall:
        colors = re.findall(
            r"\b(?:" + "|".join(COLORS) + r")\b",
            re.split(r"[.,]|\b(?:on|from|under|over|against)\b", s[:j])[-1],
        )
        if len(colors) < 2:
            colors = re.findall(r"\b(?:" + "|".join(COLORS) + r")\b", s[j:].split(" on ")[0])
        if len(colors) >= 2:
            col, othercolor = colors[:2]
        elif len(colors) == 1 and has(r"another|second|one", s[j:]):
            othercolor = colors[0]
    count = {"domino": 10, "cradle": 5, "collision": 2}.get(kind, 1)
    plural = (
        r"(?:domino(?:es|s)|tiles|pieces|blocks|slabs)"
        if dom
        else r"(?:balls|marbles|spheres|bearings|blocks|pendulums|beads|orbs|cubes)"
    )
    counts = re.sub(r"\b" + NUMBER + r"\s*(?:seconds?|secs?|frames?|s|fps)\b", " ", s)
    counts = re.sub(r"\bframe\s+" + NUMBER + r"\b", " ", counts)
    many = has("(" + NUMBER + r")\s+(?:[a-z]+ ){0,5}" + plural, counts)
    if many:
        count = int(number(many[1]))
    elif kind == "domino" and has(r"short (?:straight )?(?:row|line|chain|series)", s):
        count = 6
    if kind == "cradle" and "pendulum" in s and not many and not has("newton|cradle", s):
        count = 1
    if kind == "cradle" and has("cradle", s):
        numbered = has(
            r"(" + NUMBER + r") (?:\w+ ){0,2}(?:ball|bob|sphere) (?:newton.s )?cradle", counts
        )
        if numbered:
            count = int(number(numbered[1]))
    if kind == "collision" and many and has("row of|line of|chain of", s[j:]):
        count += 1
    if kind == "collision" and not many and has("row of|line of|chain of", s):
        count = 5
    if count > 1 and kind not in ("cradle", "domino", "collision"):
        misses.append("additional moving objects")
        count = 1
    if count > 20 or (kind == "collision" and target == "wall"):
        count = 2 if target == "wall" else 20
        if target != "wall":
            misses.append("count above twenty")
    count = max(count, 2 if kind in ("collision", "domino") else 1)
    motion = (
        s_motion
        if len(props) < 2
        else re.split(r"\b(?:into|collid\w*|strik\w*|hits?|knocks?|bump\w*)\b", s_motion)[0]
    )
    if passive:
        motion = s[j:]
    motion = re.sub(r"\b(?:no|without|never) (?:any )?(?:slid|skid|slip)\w*\b", "", motion)
    slip = has(r"(?:slid|skid|slip|glid)\w*", motion)
    roll = has(r"roll(?:s|ing|ed)?", motion)
    transition = bool(
        slip
        and roll
        and slip.start() < roll.start()
        and not has(r"no roll\w*|without roll\w*|does not roll", motion)
    )
    if transition and (
        kind not in ("travel", "collision")
        or has(r"ramp|incline\w*|slope\w*|tilted", s)
        or shape not in ("sphere", "roller")
        or kind == "collision"
        and has("from rest|starts? at rest", motion)
    ):
        misses.append("slip to roll outside level travel")
        transition = False
    if slip and roll and roll.start() < slip.start():
        misses.append("rolling to sliding transition")
    rolling = (
        transition
        or shape in ("roller", "sphere")
        and not has(
            r"slid\w*|glid\w*|skid\w*|without (?:rolling|rotation|spinning)|no (?:spin|rotation|rolling)",
            motion,
        )
    )
    if shape == "pebble" and has(r"roll\w*", motion):
        misses.append("irregular rolling contact")
    transit = kind == "pad" and bool(
        has(r"rolls?|rolling|slid\w*|glid\w*|drag\w*|travels? across|moves? across", s_motion)
    )
    if transit and "rolling pin" in s and not has(r"across|rolls?|moves|back and forth", s):
        transit = False
    stay = bool(
        has(
            r"remains?|stays?|rests?|comes to rest|settles?|sits?|no rebound|does not bounce|without bouncing",
            s,
        )
        and not has(r"lift\w*|remov\w*|releas\w*|withdraw\w*|pull\w*|bounc\w* back|recov\w*", s)
    )
    timing_text, tile_times = tile_cues(s, count, misses) if dom else (s, [])
    slip_span = None
    ground_span = None
    if kind == "bounce":
        duration = has(
            r"(?:roll|slid|glid)\w* (?:\w+ ){0,3}for (" + NUMBER + r"|a) ?(" + UNIT + r")", s
        )
        if duration and has(r"bounc\w*|land\w*|rebound\w*|fall\w*|drop\w*", s[: duration.start()]):
            ground_span = (1 if duration[1] == "a" else number(duration[1])) / (
                FPS if duration[2].startswith("frame") else 1
            )
            timing_text = s[: duration.start()] + "rolls" + s[duration.end() :]
    if transition:
        duration = has(r"(?:slid|skid|glid)\w* (?:for )?(" + NUMBER + r")\s*(" + UNIT + r")", s)
        if duration:
            slip_span = number(duration[1]) / (FPS if duration[2].startswith("frame") else 1)
            timing_text = s[: duration.start()] + "slides" + s[duration.end() :]
    t = timing(timing_text, kind)
    slip_end = t["hit"] if kind == "collision" else t["end"]
    if slip_span is not None and not 0 < slip_span < slip_end - t["start"]:
        misses.append("sliding duration exceeds available motion")
    if t.get("conflicting_times"):
        misses.append("event times outside the available shot or out of order")
    if t.get("multiple_hits"):
        misses.append("multiple explicitly timed impacts")
    if (
        kind == "pad"
        and has(r"(?:drops?|dropped|falls?|lands?) (?:on|onto|into)", s)
        and not has(
            r"lift\w*|remov\w*|releas\w*|recover\w*|bounce\w*|withdraw\w*|rais\w*|pull\w*", s
        )
    ):
        stay = True
    permanent = bool(
        (soft in ("clay", "wax") and not has(r"recover\w*|return\w*|viscoelastic|springs? back", s))
        or has("no recovery|permanent dent|permanent impression|stays indented", s)
    )
    die = noun in ("stamp", "die", "seal", "tamper", "plunger", "piston", "mallet") or has(
        r"stamp\w*|emboss\w*|relief|imprint\w*", s
    )
    impression = bool(
        kind == "pad"
        and not transit
        and (soft == "wax" or die)
        and shape in ("cylinder", "cube")
        and permanent
    )
    motif = motif_spec(s, misses) if impression else {}
    if (
        kind == "pad"
        and die
        and not impression
        and has(r"relief|design|pattern|star|heart|emblem", s)
    ):
        misses.append("relief on a moving or recovering surface")
    lift = has(
        r"lift\w*|withdraw\w*|retract\w*|raises?|raising|remov\w*|pull\w* (?:it )?(?:up|away|back)|ris(?:e|es|ing)",
        s_motion,
    )
    preloaded = bool(
        kind == "pad"
        and not transit
        and (
            has(
                r"(?:already|initially|starts?|begins?) (?:\w+ ){0,3}(?:press\w*|embed\w*|sunk|seated|rest\w*|imprint\w*|compress\w*)",
                s,
            )
            or (
                lift
                and not has(
                    r"press(?:es|ing)?|push\w*|lower\w*|drops?|fall\w*|descend\w*|lands?|sink\w*|compress(?:es|ing)?|stamps|stamp down",
                    s[: lift.start()],
                )
            )
        )
    )
    if preloaded:
        t["hit"] = 0.0
        if not t["release_explicit"]:
            t["release"] = max(t["start"], t.get("hold", 0.36))
    if kind == "pad" and lift:
        stay = False
    if (
        kind == "pad"
        and not transit
        and not lift
        and has(r"stay\w*|remain\w*|hold\w* (?:it )?(?:there|down)|rest\w*", s_motion)
        and not has("then release|then recover", s)
    ):
        stay = True
    soft_bounce = bool(
        kind == "pad"
        and not permanent
        and not transit
        and not lift
        and shape == "sphere"
        and has(r"bounc\w*|rebound\w*", s)
        and not has(
            r"bounc\w* back|pad rebounds|foam rebounds|without bouncing|does not bounce|no rebound",
            s,
        )
    )
    nb = rebound_count(counts, misses) if kind == "bounce" or soft_bounce else 0
    if soft_bounce and (preloaded or not nb or has(r"across|horizontal\w*|diagonal\w*", s)):
        soft_bounce = False
    rest = bool(
        has(
            r"to (?:a )?rest|ends? at rest|settl\w*|stops?|halts?|stationary at the end|comes? to (?:a )?standstill|ends? (?:up )?still|slows? (?:down )?to",
            s,
        )
    )
    if (
        rest
        and t["end"] == END
        and not t["end_explicit"]
        and not has(
            r"by (?:the )?end|(?:over|throughout|for) (?:the )?(?:whole |full |entire )?(?:four|4) (?:seconds?|s)|full (?:duration|shot)|by frame 96",
            s,
        )
    ):
        t["end"] = END - 0.4
    if rest and t["hit"] > t["end"] - 0.1 and not preloaded and not guided:
        t["end"] = END
    after_roll = kind == "bounce" and bool(
        has(r"(?:then|before|and|finally|starts? to) (?:\w+ ){0,2}(?:roll|slid)\w*", s_motion)
    )
    squeeze = bool(has(r"squash\w*|flatten\w*|compress\w*|deform\w*|squeez\w*|bulg\w*", s))
    squash = 0.27 if squeeze else 0.155 if mat == "rubber" else 0.095 if mat == "felt" else 0.0
    if has("slight|slightly|little|subtle", s):
        squash *= 0.55
    if has(
        r"no (?:squash|deformation|compression)|without (?:deform\w*|squash\w*|flatten\w*)|rigid", s
    ):
        squash = 0.0
    if shape == "roller" and squash:
        squash = 0.0
        if squeeze and kind == "bounce":
            misses.append("roller deformation")
    extent = has(r"ramp|incline\w*|slope\w*|tilted", s)
    slope = bool(extent and kind in ("travel", "collision"))
    flat = bool(
        slope
        and has(
            r"(?:onto|then|to|on|across|along|becomes|reaches) (?:\w+ ){0,4}(?:flat|level|table(?:top)?|surface|floor|ground|horizontal|runout)|bottom of (?:the )?ramp",
            s[extent.end() :],
        )
    )
    incline = surface_description(s, extent) if extent else ""
    uphill = bool(slope and has(r"up(?:hill)? (?:\w+ ){0,4}(?:ramp|incline|slope)|uphill", s))
    if uphill and flat:
        misses.append("uphill transition")
    if extent and not slope:
        misses.append("inclined support")
    view = (
        "overhead"
        if has(
            r"overhead|bird.s eye|top down|(?:view|seen|camera|shot|looking) (?:directly )?from above|look\w* straight down",
            s,
        )
        else (
            "low"
            if has(
                r"low (?:angle|view|camera|shot|tracking|side|perspective|close)|(?:camera|view|shot) (?:is |stays? |remains? )?low|(?:floor|table|surface|ground|desk|ball|eye|tabletop|water) (?:level|height)|side view|from the side|side on|profile",
                s,
            )
            else "three-quarter"
        )
    )
    move = "locked"
    for k, p in (
        ("in", r"dolly in|push\w* in|moves? closer|zoom\w* in|dollies in|push in"),
        ("out", r"pull\w* back|zoom\w* out|dolly out"),
        ("orbit", r"orbit\w*|arc\w* around|circles? around"),
        (
            "follow",
            r"tracking|follow (?:cam|shot|camera)|camera (?:\w+ ){0,3}(?:tracks?|follows?|pans?|following|tracking|moves? with)|(?:track|follow) (?:the|it|a|an|one|this|that|alongside|along|beside|behind|with|its)|panning",
        ),
    ):
        if has(p, s):
            move = k
    if has(
        "static|fixed (?:view|camera|shot|side|angle|low|overhead|framing|position)|locked|stationary camera|steady (?:camera|shot|view)|camera (?:stays |remains |is )?(?:fixed|still|stationary)",
        s,
    ):
        move = "locked"
    reverse = motion_direction(s, kind)
    two_moving = False
    if kind == "collision" and len(props) >= 2 and props[1][0] > j and not passive:
        left, right = s[j : props[1][0]], s[props[1][1] :]
        travel_verb = r"roll\w*|slid\w*|glid\w*|mov\w*|approach\w*|travell?\w*|com\w*"
        two_moving = bool(
            has(travel_verb, left)
            and has(travel_verb, re.split(r"\b(?:then|after|once|which|and then)\b|[.,]", right)[0])
            and not has(r"stationary|motionless|waiting|hits?|strikes?|into", left)
        )
        if two_moving and has(r"left|right", left):
            reverse = motion_direction(left, kind)
        if two_moving and has(r"same direction|overtak\w*|catch\w* up", s):
            misses.append("overtaking contact")
    if impression and view == "overhead":
        misses.append("a vertical lift occludes the overhead reveal")
    if kind == "collision" and target == "wall":
        approach = s[: wall.start()]
        if has(r"left|right", approach):
            reverse = motion_direction(approach, kind)
        elif has(r"left|right", s[wall.end() :]):
            reverse = not motion_direction(s[wall.end() :], kind)
    if kind == "cradle" and count > 1 and not has(r"newton\w*|cradle", s):
        misses.append("independent pendulums")
    swing_target = bool(kind == "cradle" and count == 1 and has(swing_strike, s))
    if swing_target:
        target = props[-1][2]
        if len(props) == 1 and has(swing_strike, s[:_i]):
            target_desc = description(s, props[0])
            more = target_desc
            othermat = label(FINISH, target_desc, basic.get(target, "wood"))
            othercolor = color(target_desc, defaults[othermat])
        elif len(props) < 2:
            misses.append("unidentified pendulum target")
            swing_target = False
        if wall or target not in ("sphere", "cube", "cylinder"):
            misses.append("unsupported pendulum target")
            swing_target = False
    swings = has(
        r"("
        + NUMBER
        + r") (?:full |complete )?(?:cycles?|oscillations?|swings?|periods?)|(?:oscillates?|swings?) (?:back and forth )?(once|twice|thrice)",
        counts,
    )
    cycles = (
        int(number(swings[1]))
        if swings and swings[1]
        else ["", "once", "twice", "thrice"].index(swings[2])
        if swings
        else 0
    )
    if cycles > 6:
        misses.append("more than six oscillations")
        cycles = 6
    decal = (
        markings(s, props[0], col, misses)
        if kind in ("travel", "collision", "bounce", "pad")
        else {}
    )
    if decal and decal["style"] == "stripe":
        combo = has(r"(" + "|".join(COLORS) + r") and (" + "|".join(COLORS) + r")", s[:j])
        if combo:
            col, decal["color"] = combo[1], combo[2]
    if kind == "collision" and len(props) > 2 and not has("row|line|chain", s):
        misses.append("multiple distinct collision partners")
    if kind == "collision" and has("jumps|leaps|falls onto|drops onto|lands on", s):
        misses.append("vertical transfer")
    if has(r"mallet|hammer", s):
        misses.append("articulated striking tool")
    if kind == "travel" and has(r"off the|leaps?|falls?|bounces?", s):
        misses.append("transition into flight")
    if kind == "travel" and has(r"revers\w*|comes? back|rolls? back|returns? to (?:the )?start", s):
        misses.append("return trip")
    if kind == "bounce" and not after_roll and has(r"rolls?|rolling|slid\w*", s_motion):
        misses.append("separate rolling or sliding phase")
    if kind == "water" and has(r"skip\w*|skim\w*|float\w*|bounc\w*", s):
        misses.append("water skips or buoyancy")
    if (
        kind == "pad"
        and not soft_bounce
        and has(r"bounces?|bouncing|rebound\w*", s)
        and not has(
            r"bounc\w* back|foam rebounds|pad rebounds|no rebound|without bouncing|does not bounce",
            s,
        )
    ):
        misses.append("ballistic rebound after compression")
    if kind == "pad" and has(r"tears?|splits?|squirt\w*|extrud\w*", s):
        misses.append("tearing or extrusion")
    if kind == "collision" and has(
        "scatter|scatters|angles|perpendicular|right angle|deflects|sideways", s
    ):
        misses.append("off-axis scattering")
    if kind == "pad" and not preloaded and t["release_explicit"] and t["release"] < t["hit"]:
        misses.append("release precedes peak compression")
    if kind == "pad" and not transit and t["release"] >= END:
        stay = True
    if has("centimeters?|millimeters?|metres?|cm|mm|inches|kilograms?|kg", s):
        misses.append("exact physical dimensions or mass")
    if guided:
        subject = "magnetic capture" if kind == "magnet" else "guided ring drop"
        req = [f"{col} {mat} {noun}", f"{othercolor} {othermat} {anchor[0]}", f"{table} support"]
        if kind == "magnet":
            req.extend(["accelerating approach", "sustained pole contact"])
        else:
            req.extend(["clear bore passes over guide", "seated on base"])
    elif kind == "pad":
        subject = shape + " on " + substrate
        req = [
            col + " " + mat + " " + shape,
            padcolor + " " + substrate,
            "moving depression" if transit else "compression beneath load",
        ]
        if soft_bounce:
            req.append("rebound")
        elif not stay and not transit:
            req.append("load lifts")
        if not permanent and (transit or not stay):
            req.append("surface recovery")
    elif kind == "water":
        subject = "water ripples"
        req = ["water surface", "expanding waves"]
        if j:
            req.append(shape + " impact")
        if has(r"multiple|several|rain|raindrops|water drops|droplets|second wave|repeated", s):
            misses.append("multiple wave sources")
        if has("cup|glass of water|bottle|river|stream|lake|pond|fountain|sink basin", s):
            misses.append("specific body of water or container")
    elif kind == "domino":
        subject = "domino cascade"
        req = [str(count) + " dominoes", "successive toppling"]
        if shape != "tile":
            req.append(shape + " strikes first tile")
    elif kind == "cradle":
        subject = "pendulum" if count == 1 else "Newton's cradle"
        req = [
            str(count) + (" suspended spheres" if count > 1 else " suspended sphere"),
            "pendulum swing",
        ]
        if count > 1:
            req.append("alternating end impacts")
        pack = has(
            r"(?:release\w*|pull\w*|rais\w*|lift\w*|draw\w*|swing\w*) (?:back |up |the |both |outer |left |right ){0,4}("
            + NUMBER
            + r") (?:\w+ ){0,3}(?:balls|bobs|spheres)",
            counts,
        )
        if not pack:
            pack = has(
                r"("
                + NUMBER
                + r") (?:leftmost |rightmost |outer |end |adjacent ){1,3}(?:balls|bobs|spheres) (?:\w+ ){0,2}(?:pulled|lifted|released|raised)",
                counts,
            )
        released = int(number(pack[1])) if pack and has("cradle|newton", s) else 1
        if released < 1 or released > 1 and 2 * released > count:
            misses.append("release requires two disjoint end groups")
            released = 1
        if released > 1:
            req.append(f"{released} bobs released together")
            if has("rightmost|right end|on the right|from the right", pack[0]):
                reverse = True
        elif "two balls" in s and "end" in s:
            misses.append("simultaneous release of two bobs")
    else:
        subject = shape + " " + kind
        req = [
            col + " " + mat + " " + shape,
            table + " support",
            {
                "travel": "rolling" if rolling else "sliding",
                "bounce": "fall to surface",
                "collision": "impact with " + target,
                "spin": "wobbling spin",
            }[kind],
        ]
        if transition:
            req.append("initial sliding before rolling")
        if kind == "bounce" and nb:
            req.append("rebound")
        if after_roll:
            req.append("ground travel after landing")
        if slope:
            req.append("incline")
    if motif:
        req.append(("raised " if motif["raised"] else "recessed ") + motif["shape"])
    if swing_target:
        req.append("pendulum strikes " + target)
    if decal:
        req.append(decal["color"] + " " + decal["style"])
    if (
        kind not in ("pad", "bounce", "collision")
        and squeeze
        or kind != "pad"
        and has(r"dent\w*|indent\w*", s)
    ):
        misses.append("substrate deformation")
    if kind == "collision" and "pebble" in (shape, target):
        misses.append("irregular collision surface")
    if (
        kind == "collision"
        and squeeze
        and (coin or pair[3] in ("coin", "puck", "disc", "disk", "penny", "washer"))
    ):
        misses.append("deformation against a thin edge")
    if kind == "collision" and slope and count > 8:
        misses.append("chain exceeds inclined rail length")
    if flat and (count > 2 or has("opposite directions|head on", s)):
        misses.append("multiple moving contacts on the runout")
    if kind == "collision" and squeeze and (count > 2 or slope or shape != "sphere"):
        misses.append("deformation during complex collision")
    if has("back and forth|looping|repeats", s) and kind != "cradle":
        misses.append("repeated motion")
    if has(r"lens shift|shift (?:the )?lens|rack focus", s):
        misses.append("specialized lens control")
    if kind == "bounce" and has(r"spin\w*|rotat\w*", s) and shape != "sphere":
        misses.append("airborne spin of a non-spherical body")
    if kind == "bounce" and has(r"toss\w*|throw\w*|launch\w*", s):
        misses.append("initial launch arc")
    if len(props) > 1 and kind in ("travel", "bounce", "pad") and props[1][3] != noun and not dom:
        misses.append("secondary prop")
    generic = (
        noun in ("ball", "balls", "cube", "block", "sphere")
        and not has("|".join(FINISH.values()), s)
        and not has("|".join(COLORS), s)
    )
    score = 50 if (generic and kind in ("travel", "bounce")) or (kind == "water" and not j) else 83
    basin = has("bowl|dish|basin|tray", s)
    basin_desc = modifiers(s, basin.start()) if basin else ""
    water_desc = next(
        (
            modifiers(s, m.start())
            for m in reversed(
                list(
                    re.finditer(r"\b(?:water|liquid|pool|puddle)\b(?! (?:drop\w*|bottle|glass))", s)
                )
            )
            if color(modifiers(s, m.start()), "")
        ),
        "",
    )
    gentle = bool(
        has(
            r"gentl\w*|subtle|faint|delicate|tiny|soft\w* ripples?|(?:without|no) (?:a |any )?splash\w*|only ripples?",
            s,
        )
    )
    splash = bool(has(r"splash\w*|crown|jet|spray|plung\w*", s))
    if kind == "water" and has(r"skip\w*|skim\w*|float\w*", s):
        gentle = True
    tile_mat = label(FINISH, context, "ceramic")
    tile_colors = []
    if dom and has("alternat(?:e|es|ing)|every other", s):
        alternating = has(
            r"(" + "|".join(COLORS) + r")(?:,? and|,| or| with| ) ?(" + "|".join(COLORS) + r")", s
        )
        if alternating:
            tile_colors = list(alternating.groups())
        else:
            misses.append("unspecified alternating tile colors")
    spec = {
        "tile_pitch": 0.034
        if has(r"closely spaced|close together|tight(?:ly)? (?:packed|spaced)|small gaps?", s)
        else 0.061
        if has(r"widely spaced|far apart|wide gaps?", s)
        else 0.046,
        "plain_tiles": plain_tiles or bool(dom and unmarked_tiles(s, context)),
        "tile_colors": tile_colors,
        "finishes": {
            "mover": finish(prefix),
            "receiver": finish(more),
            "table": finish(base),
            "ramp": finish(incline),
            "tile": finish(context),
            "bed": finish(context),
            "basin": finish(basin_desc),
        },
        "basin_mat": label(FINISH, basin_desc, "ceramic"),
        "water_color": color(water_desc, "aqua"),
        "wave_strength": 0.48 if gentle else 1.22 if splash else 0.83,
        "splash": splash and not gentle,
        "subject": subject,
        "backdrop": backdrop,
        "marking": decal,
        "motif": motif,
        "impression": impression,
        "soft_bounce": soft_bounce,
        "deform": squeeze,
        "preloaded": preloaded,
        "squash": squash,
        "after_roll": after_roll,
        "ground_span": ground_span,
        "vertical_drop": bool(
            has(r"vertically|vertical drop|straight down|straight up|in place", s_motion)
        ),
        "rest": rest,
        "runout": flat,
        "uphill": uphill,
        "ramp_mat": label(FINISH, incline, table),
        "ramp_color": color(incline, table_color),
        "swing_target": swing_target,
        "cycles": cycles,
        "stop_mover": bool(
            has(
                r"(?:first|striker|striking|incoming|cue|moving|original|roll\w*) (?:\w+ ){0,2}(?:stops?|halts?|remains? still)|stops? (?:dead|on impact|at contact|immediately)|comes? to (?:a )?stop",
                s,
            )
        ),
        "air_spin": bool(
            shape == "sphere"
            and has(r"spin\w*|rotat\w*", s_motion)
            and not has(r"no spin|no rotation|without (?:spin\w*|rotat\w*)", s_motion)
        ),
        "side": bool(has(r"side view|side on|profile|from the side", s)),
        "stretch": bool(has(r"stretch\w*|elongat\w*", s)),
        "constant": bool(
            has(r"constant speed|uniform speed|steady speed|steadily|constant velocity", s)
        ),
        "from_rest": bool(
            has(r"from rest|starts? (?:at rest|still)|released from|initially (?:at rest|still)", s)
        ),
        "target_coin": pair[3] in ("puck", "coin", "disc", "disk", "washer", "penny"),
        "basin_color": color(modifiers(s, has("bowl|dish|basin|tray", s).start()), "teal")
        if has("bowl|dish|basin|tray", s)
        else "teal",
        "score": max(35, score - 5 * len(misses)),
        "requirements": req,
        "unhandled": misses,
        "kind": kind,
        "shape": shape,
        "noun": noun,
        "coin": coin,
        "mat": mat,
        "color": col,
        "table": table,
        "table_color": table_color,
        "target": target,
        "othermat": othermat,
        "othercolor": othercolor,
        "count": count,
        "speed": speed,
        "t": t,
        "rolling": rolling,
        "slip_to_roll": transition,
        "slip_span": slip_span,
        "reverse": reverse,
        "move": move,
        "view": view,
        "full_frame": bool(
            has(
                r"(?:whole|entire|full) (?:row|chain|line|setup|apparatus|ramp|track|cascade|scene|path|group)|(?:keep |show )?(?:both|all) (?:\w+ ){0,4}(?:visible|in (?:the )?(?:frame|shot|view))|nothing (?:is )?cropped|wide shot",
                s,
            )
        ),
        "slope": slope,
        "transit": transit,
        "stay": stay,
        "soft": soft,
        "padcolor": padcolor,
        "tilecolor": color(context, defaults[tile_mat]),
        "tilemat": tile_mat,
        "bounces": nb,
        "headon": two_moving
        or bool(
            has(
                "towards? (?:one another|each other)|opposite (?:sides|ends|directions)|head on|meet in the middle|approach each other",
                s,
            )
            and not has("stationary|motionless|at rest|waiting", s)
        ),
        "oblique": bool(
            has(
                r"across|forward|diagonal\w*|travels?|(?:from|to|towards?) (?:the )?(?:left|right)|leftwards?|rightwards?|roll\w*",
                s_motion,
            )
            and not has(r"straight (?:up|down)|in place|vertical\w*", s_motion)
        ),
        "free_wave": kind == "water" and not j,
        "bowl": bool(has("bowl|dish|basin|tray", s)),
        "firm": bool(has(r"hard|rigid|solid|stiff", s)),
        "large_dent": bool(has(r"deep\w*|heavy|squash\w*|strong\w*", s)),
        "dark": bool(
            has(
                "black background|dark (?:room|scene|lighting|studio|backdrop|background)|moody|dramatic|black backdrop|low key",
                s,
            )
        ),
        "warm": bool(has(r"warm|golden hour|sun\w*|amber light", s)),
        "cool": bool(has("cool|cold|blue light", s)),
        "glossy": finish(prefix) in ("glossy", "mirror"),
        "matte": finish(prefix) == "matte",
        "focus": bool(has("macro|shallow|depth of field|bokeh|close up", s)),
        "permanent": permanent,
    }
    if guided:
        configure_guided(spec, s, free, anchor, prefix, more, defaults)
    if kind == "collision":
        requested = rebound_loss(s)
        if requested is None and has(
            r"(?:perfectly|fully) (?:elastic|inelastic)|stick(?:s|ing)? together", s
        ):
            requested = float(bool(has(r"(?:perfectly|fully) elastic", s)))
        if requested is not None:
            if not 0 <= requested <= 1 or count > 2 or spec["stop_mover"]:
                misses.append("restitution incompatible with the collision")
            else:
                spec["collision_restitution"] = requested
        if transition and spec["headon"]:
            misses.append("asymmetric skid during head-on contact")
            spec["slip_to_roll"] = False
    if descriptions_by_member and kind in ("domino", "cradle", "collision"):
        spec["member_styles"] = []
        for word, attrs in descriptions_by_member:
            i = ordinal_index(word, count)
            if not 0 <= i < count:
                misses.append("appearance index outside the group or ambiguous")
                continue
            style = {
                "index": i,
                "material": label(FINISH, attrs, ""),
                "color": color(attrs, ""),
                "finish": finish(attrs),
            }
            spec["member_styles"].append(style)
            if style["finish"]:
                spec["finishes"][f"member_{i}"] = style["finish"]
        if kind == "collision":
            for i, mk, ck, role in (
                (0, "mat", "color", "mover"),
                (1, "othermat", "othercolor", "receiver"),
            ):
                if i and count > 2:
                    continue
                spec[mk], spec[ck], surface = member_style(spec, i, spec[mk], spec[ck], role)
                spec["finishes"][role] = spec["finishes"][surface]
            req[0] = f"{spec['color']} {spec['mat']} {shape}"
        spec["score"] = max(35, score - 5 * len(misses))
    if kind == "domino":
        if tile_times:
            spec["tile_times"] = tile_times
        if has(
            r"(?:curved|s shape\w*|zig ?zag|circular|spiral|branch\w*) (?:row|line|domino\w*|layout|sequence|chain|path)|(?:in|forms?) (?:an? )?(?:curve|arc|spiral|circle|zig ?zag)",
            s,
        ):
            misses.append("nonlinear tile layout")
        if not tile_colors and has(
            r"(?:"
            + "|".join(COLORS)
            + r") and (?:"
            + "|".join(COLORS)
            + r") (?:\w+ ){0,2}domino\w*",
            s,
        ):
            misses.append("unspecified tile color order")
        cascade = cascade_schedule(spec)
        if tile_times and shape != "tile" and not t["hit_explicit"]:
            t["hit"] = t["release"] = cascade["times"][0]
        if cascade.get("conflict"):
            misses.append("ordinal tile times incompatible with cascade timing")
        if t.get("exact_end") and abs(cascade["settled"] - t["end"]) > 1 / FPS:
            misses.append("exact cascade duration incompatible with first contact")
        if min(b - a for a, b in pairwise(cascade["times"])) * FPS < 1:
            misses.append("insufficient time to resolve each falling tile")
        if shape != "tile" and len(props) > 1:
            misses.append("multiple cascade starters")
        if shape == "tile" and t["hit_explicit"] and cascade["times"][0] < t["start"] - 1e-7:
            misses.append("first tile contact precedes available fall")
        spec["score"] = max(35, score - 5 * len(misses))
    if kind == "cradle" and not t["hit_explicit"]:
        half_period = (
            (t["end"] - t["start"]) / (2 * cycles) if cycles and not swing_target else 0.94 / speed
        )
        t["hit"] = min(t["end"] - 0.12, t["start"] + half_period / 2)
    if kind == "cradle":
        t["release"] = t["start"]
        spec["released"] = released
        for role, pattern, default_mat, default_color in (
            ("plinth", r"plinth|base|pedestal", "wood", "walnut"),
            (
                "arch",
                r"frame(?! (?:\d+|" + "|".join(NUMBERS) + r")\b)|arch|stand",
                "metal",
                "chrome",
            ),
        ):
            support = has(pattern, s)
            desc = surface_description(s, support) if support else ""
            material = label(FINISH, desc, "stone" if has("marble", desc) else default_mat)
            spec[role] = [
                material,
                color(desc, default_color if material == default_mat else defaults[material]),
            ]
            spec["finishes"][role] = finish(desc)
        if cycles and (
            swing_target
            or t["hit_explicit"]
            and abs(t["hit"] - t["start"] - (t["end"] - t["start"]) / (4 * cycles)) > 1 / FPS
        ):
            misses.append("swing count incompatible with impact timing")
    if soft_bounce:
        spec["oblique"] = spec["after_roll"] = False
    if kind == "bounce" or soft_bounce:
        spec["requested_restitution"] = rebound_loss(s)
        spec["damping"] = (
            "strong"
            if has(
                r"heavily damped|strong(?:ly)? damp\w*|rapid(?:ly)? (?:decay\w*|diminish\w*|damp\w*)|los\w* height quickly|dead bounce|low bounce\w*",
                s,
            )
            else "light"
            if has(
                r"lightly damped|highly elastic|high bounce\w*|bouncy|slow(?:ly)? (?:decay\w*|diminish\w*|damp\w*)",
                s,
            )
            else "natural"
        )
        model = rebound_schedule(spec)
        if t["hit_explicit"] and not t["start_explicit"]:
            t["start"] = model["start"]
        if (
            after_roll
            and ground_span is not None
            and abs(t["end"] - model["events"][-1]["leave"] - ground_span) > 1 / FPS
        ):
            misses.append("ground travel duration incompatible with the flight")
        if model["unresolved"]:
            misses.append("insufficient time or height to resolve each rebound")
        if (
            t.get("exact_end")
            and not after_roll
            and abs(model["events"][-1]["leave"] - t["end"]) > 1 / FPS
        ):
            misses.append("exact settling time incompatible with impact timing")
        requested = spec["requested_restitution"]
        if requested is not None and not math.isclose(
            requested, model["restitution"], abs_tol=1e-6
        ):
            misses.append("requested restitution incompatible with the shot")
        spec["score"] = max(35, score - 5 * len(misses))
        t["hit"] = model["events"][0]["begin"]
        t["release"] = model["events"][0]["leave"]
    spec["score"] = max(35, score - 5 * len(misses))
    return spec


def configure_guided(spec, s, free, anchor, prefix, more, defaults):
    """Bind each surface and solve the release/impact constraints in shot time."""
    magnet = spec["kind"] == "magnet"
    misses = spec["unhandled"]
    t = spec["t"]
    spec["stay"] = spec["rest"] = True
    spec["vertical_drop"] = not magnet
    spec["elevation"] = (
        19 if has(r"slightly (?:elevated|above|high)|just above|slight elevation", s) else 32
    )
    if has(
        r"from directly above|straight overhead|viewed from above|bird(?:s|.s)? eye|top view", s
    ):
        spec["view"] = "overhead"
    if has(r"rings|hoops|washers|magnets|pegs|dowels|posts|spindles|clips|several|multiple", s):
        misses.append("multiple guided bodies")
    if has(
        r"spin(?:s|ning)?|wobbl\w*|off cent\w*|tilt\w*|rotat\w*|toss\w*|throw\w*|repel\w*|repulsion|ricochet\w*",
        s,
    ):
        misses.append("motion outside axial capture")
    if magnet:
        spec["magnet_form"] = "bar" if has(r"bar|rectangular|straight|block", more) else "horseshoe"
        tips = has(r"tips?|poles?|ends?|prongs?", s)
        tip_desc = component_description(s, tips) if tips else ""
        spec["pole_color"] = color(tip_desc, "steel")
        spec["finishes"]["pole"] = finish(tip_desc) or "satin"
        spec["requirements"].append(spec["magnet_form"] + " magnet with exposed poles")
        spec["gap_m"] = 0.043 if has("nearby|short distance|small gap|close by", s) else 0.092
        # Reverse means that the moving part starts on screen right.
        if not has(r"(?:from|to|towards?) (?:the )?(?:left|right)|(?:left|right)wards?", s):
            for part, fixed in ((free, False), (anchor, True)):
                placement = has(r"left|right", modifiers(s, part.start())) or re.match(
                    r" (?:sits |rests |is |lies )?(?:on|at) (?:the )?(left|right)\b",
                    s[part.end() :],
                )
                if placement:
                    spec["reverse"] = ("right" in placement[0]) != fixed
                    break
        spec["rolling"] = spec["shape"] == "sphere" and not has(r"slid\w*|glid\w*", s)
        if spec["rolling"]:
            spec["requirements"][3] = "accelerating roll"
        if has(
            r"lift\w*|levitat\w*|jump\w*|bounc\w*|detach\w*|separat\w*|both (?:move|slide)|magnet (?:moves|slides|approaches)",
            s,
        ):
            misses.append("motion beyond fixed-pole attraction")
        if spec["mat"] != "metal" or has("brass|copper|alumini?um|gold", prefix):
            misses.append("magnetic response requires a ferromagnetic core")
    else:
        foot = has(r"base|plinth|pedestal|platform|board|stand", s)
        desc = component_description(s, foot) if foot else ""
        substrate = label(FINISH, desc, "wood")
        spec["base"] = [
            substrate,
            color(desc, "beech" if substrate == "wood" else defaults[substrate]),
        ]
        spec["finishes"]["base"] = finish(desc)
        spec["square_base"] = bool(has("square|rectangular", desc))
        spec["requirements"].append(" ".join(reversed(spec["base"])) + " base")
        spec["thickness_m"] = (
            0.026
            if has("thick|chunky|wide", prefix)
            else 0.006
            if has("thin|slim", prefix) or free[0].startswith("washer")
            else 0.018
        )
        spec["painted"] = bool(has(r"paint\w*|lacquer\w*", prefix))
        if spec["painted"] and not color(prefix, ""):
            spec["color"] = "teal"
            spec["requirements"][0] = f"teal {spec['mat']} {free[0]}"
        spec["peg_height_m"] = (
            0.123 if has("tall|long", more) else 0.06 if has("short|stubby", more) else 0.088
        )
        spec["bounces"] = rebound_count(s, misses) if has(r"bounc\w*|rebound\w*|hops?", s) else 0
        if spec["bounces"] and not has(
            r"once|twice|thrice|times|(?:\d+|one|two|three|four|five|six) (?:\w+ )?(?:bounces|rebounds)",
            s,
        ):
            spec["bounces"] = 1
        if has(r"jams?|wedges?|stuck|misses|snag(?:s|ged)|hangs? up|roll\w*", s):
            misses.append("interrupted guide passage")

    start = t["start"] if t["start_explicit"] else min(0.38, t["end"] * 0.15)
    duration = (1.68 if magnet else 1.15) / spec["speed"]
    restitution = 0.22
    # Each ballistic rebound consumes twice the approach time times e**i.
    ratio = 1 + 2 * sum(restitution**i for i in range(1, spec["bounces"] + 1))
    if t["hit_explicit"]:
        hit = t["hit"]
        if not t["start_explicit"]:
            start = max(0, min(start, hit - duration))
    else:
        span = t["end"] - start
        hit = start + (span if t["end_explicit"] else min(duration * ratio, span)) / ratio
    t["release"] = t["start"] = start
    t["hit"] = hit
    spec["restitution"] = restitution
    settled = start + (hit - start) * ratio
    if settled > t["end"] + 1e-7:
        misses.append("insufficient time for requested rebounds")
    if t.get("exact_end") and abs(settled - t["end"]) > 1 / FPS:
        misses.append("settling time conflicts with first contact")
    if hit - start < 2 / FPS or (
        spec["bounces"] and 2 * (hit - start) * restitution ** spec["bounces"] < 2 / FPS
    ):
        misses.append("insufficient frames for contact motion")


def capture_state(time, start, hit, distance, softness=0.42):
    """Remaining gap and closing speed for a short-range, attractive force.

    The shifted separation q obeys q'' = -k / q**3, starting at rest.
    A finite pole offset regularizes the force. At impact a perfectly
    inelastic constraint takes over, with no penetration or reverse drift.
    """
    if not (start < hit and distance > 0 and 0 < softness < 1):
        raise ValueError("invalid attraction interval, distance or pole offset")
    if time <= start:
        return distance, 0.0
    if time >= hit:
        return 0.0, 0.0
    u = max(0, (time - start) / (hit - start))
    q = sqrt(1 - (1 - softness**2) * u**2)
    return distance * (1 + softness) * (1 - u**2) / (q + softness), distance * (
        1 + softness
    ) * u / ((hit - start) * q)


def thread_schedule(spec):
    """Resolve the two guide crossings, clearance, normal impacts and rest."""
    t = spec["t"]
    start, hit = t["start"], t["hit"]
    height, thickness = spec["peg_height_m"], spec["thickness_m"]
    peg, bore, outer = 0.011, 0.018, 0.046
    base, seat = 0.062, 0.016
    drop = height + 0.034
    # The faceted bore and seat have smaller inradii than circumradii.
    clearance = bore * cos(pi / 128) - peg
    support = (base - 0.005) * cos(pi / 128) - outer
    if min(clearance, support, height - thickness, outer - bore, thickness, hit - start) <= 0:
        raise ValueError("ring cannot clear the guide and seat on its support")
    gravity = 2 * drop / (hit - start) ** 2
    impacts = [hit]
    for i in range(1, spec["bounces"] + 1):
        impacts.append(impacts[-1] + 2 * (hit - start) * spec["restitution"] ** i)
    return {
        "start": start,
        "impacts": impacts,
        "gravity": gravity,
        "drop": drop,
        "enter": start + sqrt(2 * (drop - height) / gravity),
        "through": start + sqrt(2 * (drop - height + thickness) / gravity),
        "clearance": clearance,
        "support": support,
        "seat": seat,
        "base": base,
        "outer": outer,
        "bore": bore,
        "peg": peg,
        "height": height,
        "thickness": thickness,
    }


def thread_gap(model, time):
    """Signed-normal distance above the seat, including optional free rebounds."""
    impacts = model["impacts"]
    g = model["gravity"]
    if time < impacts[0]:
        return max(0, model["drop"] - 0.5 * g * max(0, time - model["start"]) ** 2)
    for begin, end in pairwise(impacts):
        if time < end:
            return 0.5 * g * (time - begin) * (end - time)
    return 0.0


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def rgb(name):
    h = COLORS.get(name, name)
    return (*tuple(((int(h[i : i + 2], 16) / 255 + 0.055) / 1.055) ** 2.4 for i in (0, 2, 4)), 1.0)


def keys(obj, path, frame, group="Motion"):
    obj.keyframe_insert(data_path=path, frame=frame, group=group)


def linear(data):
    anim = data.animation_data
    if anim and anim.action:
        for fc in anim.action.fcurves:
            for pt in fc.keyframe_points:
                pt.interpolation = "LINEAR"


def recovery_function(spec):
    samples = spec.get("recovery")
    if spec.get("soft_bounce") or spec["permanent"] or (spec["stay"] and not spec["transit"]):
        return "none", lambda t: 1.0
    if spec["soft"] == "rubber":
        return "exponential", lambda t: exp(-max(0.0, t) / 0.072)
    if (
        isinstance(samples, list)
        and len(samples) == 60
        and all(isinstance(x, (float, int)) and math.isfinite(x) for x in samples)
    ):

        def interpolate(t):
            a = clamp(t / 2.5) * 59
            i = min(58, int(a))
            return clamp(samples[i] * (i + 1 - a) + samples[i + 1] * (a - i))

        return "solver", interpolate
    decay = spec["t"].get("recover", 2.15) / 4
    return "exponential", lambda t: exp(-max(0.0, t) / max(0.01, decay))


def fit_distance(bounds, center, yaw, pitch, lens=59.0, margin=0.075):
    """Minimum dolly distance for axis-aligned boxes in a horizontal 16:9 gate.

    Each of the four perspective frustum planes gives a linear lower bound.
    Take the support point of each box in its plane normal, including depth.
    """
    right = (cos(yaw), sin(yaw), 0)
    up = (-sin(yaw) * sin(pitch), cos(yaw) * sin(pitch), cos(pitch))
    back = (sin(yaw) * cos(pitch), -cos(yaw) * cos(pitch), sin(pitch))
    required = 0.0
    for axis, aspect in ((right, 1), (up, 16 / 9)):
        factor = aspect * lens / (18 * (1 - 2 * margin))
        for sign in (-1, 1):
            normal = [back[i] + sign * factor * axis[i] for i in range(3)]
            for point, extent in bounds:
                required = max(
                    required,
                    sum(
                        normal[i] * (point[i] - center[i]) + abs(normal[i]) * extent[i]
                        for i in range(3)
                    ),
                )
    return required


def camera_path(spec, width, center, yaw_deg, elevation, follow, envelopes):
    """Preflight the whole take. A single scale avoids reactive zoom at contacts."""
    pitch = math.radians({"overhead": 89.95, "low": 6.5}.get(spec["view"], elevation))
    move = spec["move"]
    tracking = move == "follow" and follow is not None

    # Smooth the target, not the animated object. Include lead-in/out samples
    # so camera velocity stays bounded when the subject hits a hard stop.
    def target(time):
        point = follow(clamp(time, 0, END))
        return point if isinstance(point, tuple) else (point, center[2])

    shots = []
    scale = 1.0
    for frame in range(96):
        time = frame / FPS
        u = smooth(time / END)
        yaw = math.radians(yaw_deg + ((u - 0.5) * 39 if move == "orbit" else 0))
        aim = list(center)
        size = width
        if tracking:
            points = [target(time + i / FPS) for i in range(-4, 5)]
            x, z = (sum(p[i] * (5 - abs(j - 4)) for j, p in enumerate(points)) / 25 for i in (0, 1))
            weight = 0.83
            if spec["kind"] == "domino":
                # The cascade already provides a composed aim and a sliding
                # envelope. Let the perspective fit set the width above a
                # small minimum for very short chains.
                weight = 1.0
                size = 3.25 * TILE_HEIGHT
            elif spec["kind"] in ("magnet", "thread"):
                # Follow the free part while retaining its fixed counterpart.
                weight = 0.32
                size *= 0.85
            elif spec["kind"] == "collision":
                weight = 0.48
                size *= 0.78
            elif spec["kind"] == "cradle":
                weight = 0.3
            else:
                size *= 0.72
            aim[0] += weight * (x - center[0])
            aim[2] += (0.24 if spec["kind"] == "thread" else 0.54) * (z - center[2])
        factor = {"in": 1.19 - 0.24 * u, "out": 0.96 + 0.23 * u}.get(move, 1.0)
        distance = size * 59 / 36 * factor
        boxes = [box(time) for box in envelopes]
        if boxes:
            if tracking and spec["kind"] == "domino":
                # The nearer end projects larger. Offset toward it by the
                # half-window's depth difference times the half-gate slope,
                # converted from camera right back to the line of travel.
                half_span = boxes[0][1][0]
                aim[0] += half_span * math.tan(yaw) * cos(pitch) * 18 / 59
            scale = max(scale, fit_distance(boxes, aim, yaw, pitch) / distance)
        shots.append((aim, yaw, pitch, distance))
    return [(point, yaw, pitch, distance * scale) for point, yaw, pitch, distance in shots]


class Stage:
    def __init__(self, bpy, spec, asset, resources):
        self.b = bpy
        self.scene = bpy.context.scene
        self.s = spec
        self.hybrid = asset == "hybrid"
        self.resources = resources
        self.images = {}
        self.surfaces = {}
        self.facts = {
            "hero": [],
            "phases": [],
            "contacts": [],
            "unhandled": list(spec["unhandled"]),
            "animated": [],
            "external": [],
            "family": spec["kind"],
            "units": "m",
            "recovery_source": "none",
        }
        self.scene.frame_start = 1
        self.scene.frame_end = 96
        self.scene.render.fps = FPS
        self.scene.render.fps_base = 1
        self.scene.unit_settings.system = "METRIC"
        self.scene.unit_settings.scale_length = 1.0
        self.direction = -1 if spec["reverse"] else 1
        self.collection("01 · Contact")
        self.width = 0.54
        self.center = (0, 0, 0.05)
        self.elevation = 25
        self.yaw = 12
        self.follow = None
        self.envelopes = []
        self.floor = 0.0

    def phase(self, name, start, end, **predictions):
        start, end = clamp(start, 0, END), clamp(end, 0, END)
        if end - start > 1e-6:
            self.facts["phases"].append(dict(name=name, start_s=start, end_s=end, **predictions))

    def contact(self, time, first, second, **predictions):
        self.facts["contacts"].append(
            dict(
                time_s=time,
                frame=1 + time * FPS,
                bodies=[first.name, second.name if hasattr(second, "name") else second],
                **predictions,
            )
        )

    def collection(self, name):
        self.group = self.b.data.collections.new(name)
        self.scene.collection.children.link(self.group)

    def image(self, name):
        if name not in self.images:
            im = self.b.data.images.load(os.path.join(self.resources, name))
            im.pack()
            self.images[name] = im
            self.facts["external"].append(name)
        return self.images[name]

    def mat(self, kind, col, hero=False, *, role=""):
        treatment = self.s.get("finishes", {}).get(role or ("mover" if hero else ""), "")
        if hero and not role and "finishes" not in self.s:
            treatment = "matte" if self.s.get("matte") else "glossy" if self.s.get("glossy") else ""
        # Opaque moulded pieces have a uniform face. Keep the worktop and
        # other bodies independent even when they share the same pigment.
        uniform_tile = (
            (role == "tile" or role.startswith("member_") and self.s.get("kind") == "domino")
            and kind in ("plastic", "ceramic")
            and (col == "black" or self.s.get("plain_tiles", False))
        )
        if uniform_tile and not treatment:
            treatment = "matte"
        token = kind, col, treatment, uniform_tile
        if token in self.surfaces:
            return self.surfaces[token]
        m = self.b.data.materials.new(kind.title() + " · " + col)
        self.surfaces[token] = m
        m.use_nodes = True
        base = rgb(col)
        m.diffuse_color = base
        tree = m.node_tree

        def node(t, x, y):
            a = tree.nodes.new("ShaderNode" + t)
            a.location = (x, y)
            return a

        def wire(a, o, b, i):
            tree.links.new(a.outputs[o], b.inputs[i])

        p = tree.nodes.get("Principled BSDF")
        p.location = (360, 200)
        out = tree.nodes.get("Material Output")
        out.location = (940, 200)
        p.inputs["Base Color"].default_value = base
        rough = {
            "metal": 0.195,
            "glass": 0.072,
            "water": 0.036,
            "plastic": 0.23,
            "rubber": 0.42,
            "stone": 0.48,
            "wood": 0.34,
            "ceramic": 0.205,
            "foam": 0.78,
            "fabric": 0.86,
            "felt": 0.88,
            "clay": 0.6,
            "wax": 0.30,
            "paper": 0.81,
            "cork": 0.74,
            "leather": 0.43,
        }.get(kind, 0.45)
        if kind == "metal" and col == "chrome":
            rough = 0.088
        rough = {
            "matte": max(rough, 0.64),
            "rough": max(rough, 0.79),
            "glossy": min(rough, 0.115),
            "mirror": 0.035,
            "satin": 0.31,
        }.get(treatment, rough)
        p.inputs["Roughness"].default_value = rough
        m.roughness = rough
        if kind == "metal":
            m.metallic = 1
            p.inputs["Metallic"].default_value = 1
            if "Anisotropic" in p.inputs:
                p.inputs["Anisotropic"].default_value = 0.22
        if kind in ("water", "glass"):
            p.inputs["Transmission Weight"].default_value = 1
            p.inputs["IOR"].default_value = 1.333 if kind == "water" else 1.5
            p.inputs["Base Color"].default_value = tuple(0.72 + 0.28 * c for c in base)
            absorb = node("VolumeAbsorption", 650, -270)
            absorb.inputs["Color"].default_value = base
            absorb.inputs["Density"].default_value = 3.5 if kind == "water" else 10.0
            wire(absorb, 0, out, "Volume")
            path = node("LightPath", 90, -450)
            trans = node("BsdfTransparent", 400, -180)
            mix = node("MixShader", 680, 140)
            wire(path, "Is Shadow Ray", mix, 0)
            wire(p, 0, mix, 1)
            wire(trans, 0, mix, 2)
            wire(mix, 0, out, "Surface")
            return m
        if kind == "wax":
            p.inputs["Subsurface Weight"].default_value = 0.18
            p.inputs["Subsurface Scale"].default_value = 0.0028
            p.inputs["Coat Weight"].default_value = 0.16
            p.inputs["Coat Roughness"].default_value = 0.25
        if kind in ("plastic", "wood", "ceramic"):
            p.inputs["Coat Weight"].default_value = 0.23
            p.inputs["Coat Roughness"].default_value = rough * 0.82
        if kind in ("fabric", "foam", "felt"):
            p.inputs["Sheen Weight"].default_value = 0.24 if kind == "foam" else 0.55
            p.inputs["Sheen Tint"].default_value = base
        if treatment in ("matte", "rough"):
            p.inputs["Coat Weight"].default_value = 0
        if uniform_tile and treatment != "rough":
            if treatment == "matte":
                p.inputs["Specular IOR Level"].default_value = 0.18
            return m
        tc = node("TexCoord", -1450, 230)
        mapping = node("VectorMath", -1240, 250)
        mapping.operation = "MULTIPLY"
        mapping.inputs[1].default_value = (1.0, 1.0, 1.0) if kind != "wood" else (1.9, 25.0, 24.0)
        wire(tc, "Object", mapping, 0)
        noise = node("TexNoise", -990, 300)
        noise.inputs["Scale"].default_value = {
            "wood": 4.5,
            "cork": 175,
            "paper": 335,
            "leather": 360,
            "wax": 41,
            "stone": 13,
            "foam": 22,
            "metal": 90,
        }.get(kind, 32)
        noise.inputs["Detail"].default_value = 5
        noise.inputs["Roughness"].default_value = 0.66
        noise.inputs["Distortion"].default_value = 0.34 if kind == "wood" else 0.12
        wire(mapping, 0, noise, 0)
        ramp = node("ValToRGB", -650, 350)
        d = {"stone": 0.29, "wood": 0.57, "metal": 0.043, "clay": 0.135, "foam": 0.12}.get(
            kind, 0.065
        )
        for ix, el in enumerate(ramp.color_ramp.elements):
            el.position = 0.25 + 0.5 * ix
            el.color = (*tuple(min(1, v * (1 + d * (2 * ix - 1))) for v in base[:3]), 1.0)
        wire(noise, 0, ramp, 0)
        wire(ramp, 0, p, "Base Color")
        if kind == "wood" and self.hybrid:
            uv = node("VectorRotate", -1240, 640)
            uv.inputs["Angle"].default_value = pi / 2
            wire(tc, "Object", uv, 0)
            tex = node("TexImage", -970, 700)
            tex.image = self.image("wood.jpg")
            tex.projection = "BOX"
            tex.projection_blend = 0.24
            wire(uv, 0, tex, 0)
            tint = node("MixRGB", -310, 600)
            tint.blend_type = "MULTIPLY"
            tint.inputs[0].default_value = 0.5
            wire(ramp, 0, tint, 1)
            wire(tex, 0, tint, 2)
            wire(tint, 0, p, 0)
        fine = node("TexNoise", -990, -125)
        fine.inputs["Scale"].default_value = {
            "foam": 705,
            "fabric": 970,
            "stone": 420,
            "metal": 1120,
            "wood": 840,
            "clay": 680,
        }.get(kind, 900)
        fine.inputs["Detail"].default_value = 2
        wire(tc, "Object", fine, 0)
        roughness = node("MapRange", -210, 90)
        variation = min(0.095, rough * 0.42)
        roughness.inputs["To Min"].default_value = max(0.01, rough - variation)
        roughness.inputs["To Max"].default_value = min(1, rough + variation)
        wire(noise, 0, roughness, 0)
        wire(roughness, 0, p, "Roughness")
        bump = node("Bump", 45, -170)
        bump.inputs["Strength"].default_value = {
            "fabric": 0.44,
            "foam": 0.62,
            "metal": 0.09,
            "felt": 0.62,
            "wax": 0.09,
            "paper": 0.27,
            "cork": 0.54,
            "leather": 0.5,
            "clay": 0.33,
        }.get(kind, 0.21)
        bump.inputs["Distance"].default_value = {
            "foam": 0.0017,
            "felt": 0.00063,
            "leather": 0.00058,
            "paper": 0.00012,
            "wax": 0.00008,
            "fabric": 0.00072,
            "metal": 0.000042,
            "rubber": 0.0002,
            "stone": 0.00058,
        }.get(kind, 0.00025)
        if treatment in ("glossy", "mirror"):
            bump.inputs["Strength"].default_value *= 0.15
        wire(fine, 0, bump, "Height")
        if kind == "foam":
            pore = node("TexVoronoi", -980, -490)
            pore.inputs["Scale"].default_value = 485
            wire(tc, "Object", pore, 0)
            pits = node("ValToRGB", -660, -390)
            pits.color_ramp.elements[0].position = 0.095
            pits.color_ramp.elements[1].position = 0.41
            wire(pore, 0, pits, 0)
            join = node("MixRGB", -360, -240)
            join.inputs[0].default_value = 0.42
            wire(fine, 0, join, 1)
            wire(pits, 0, join, 2)
            wire(join, 0, bump, "Height")
            shade = node("MixRGB", 20, 370)
            shade.blend_type = "MULTIPLY"
            shade.inputs[0].default_value = 0.42
            wire(ramp, 0, shade, 1)
            wire(pits, 0, shade, 2)
            wire(shade, 0, p, 0)
        wire(bump, 0, p, "Normal")
        return m

    def obj(self, name, data=None, at=(0, 0, 0), parent=None):
        ob = self.b.data.objects.new(name, data)
        self.group.objects.link(ob)
        ob.parent = parent
        ob.location = at
        if data is None:
            ob.empty_display_size = 0.022
        return ob

    def mesh(self, name, verts, faces, mat, at=(0, 0, 0), parent=None, smooth_faces=True):
        me = self.b.data.meshes.new(name)
        me.from_pydata(verts, [], faces)
        me.update()
        me.materials.append(mat)
        if smooth_faces:
            me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        return self.obj(name, me, at, parent)

    def bevel(self, ob, r):
        if r:
            edge = ob.modifiers.new("Eased edges", "BEVEL")
            edge.width = r
            edge.segments = 5
            edge.limit_method = "ANGLE"
            edge.harden_normals = True
            ob.modifiers.new("Face normals", "WEIGHTED_NORMAL").keep_sharp = True
        return ob

    def box(self, name, at, dims, mat, r=0.002, parent=None, offset=(0, 0, 0)):
        a, b, c = [i * 0.5 for i in dims]
        verts = [
            (x + offset[0], y + offset[1], z + offset[2])
            for z in (-c, c)
            for x, y in ((-a, -b), (a, -b), (a, b), (-a, b))
        ]
        faces = [(3, 2, 1, 0), (4, 5, 6, 7)] + [
            (i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4)
        ]
        return self.bevel(self.mesh(name, verts, faces, mat, at, parent, False), r)

    def lathe(self, name, at, profile, mat, parent=None, n=96, closed=False):
        verts = [
            (r * cos(tau * i / n), r * sin(tau * i / n), z) for r, z in profile for i in range(n)
        ]
        faces = []
        for j in range(len(profile) - int(not closed)):
            a = j * n
            b = (a + n) % len(verts)
            faces.extend((a + i, a + (i + 1) % n, b + (i + 1) % n, b + i) for i in range(n))
        if not closed:
            faces.extend((tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))))
        return self.mesh(name, verts, faces, mat, at, parent)

    def cyl(self, name, at, r, h, mat, parent=None, edge=0.0008):
        ob = self.lathe(name, at, [(r, -h / 2), (r, h / 2)], mat, parent)
        for p in list(ob.data.polygons)[-2:]:
            p.use_smooth = False
        return self.bevel(ob, edge)

    def ball(self, name, at, r, mat, parent=None, detail=64):
        return self.lathe(
            name,
            at,
            [
                (r * cos(pi * (j / detail - 0.5)), r * sin(pi * (j / detail - 0.5)))
                for j in range(1, detail)
            ],
            mat,
            parent,
            detail * 2,
        )

    def tube(self, name, points, r, mat, parent=None):
        cu = self.b.data.curves.new(name, "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = r
        cu.bevel_resolution = 3
        cu.materials.append(mat)
        line = cu.splines.new("POLY")
        line.points.add(len(points) - 1)
        for p, v in zip(line.points, points):
            p.co = (*v, 1.0)
        return self.obj(name, cu, parent=parent)

    def hero(self, ob):
        self.facts["hero"].append(ob.name)
        return ob

    def animate(self, ob, func, extras=()):
        self.facts["animated"].append(ob.name)
        for f in sorted(set(range(1, 97)) | {round(1 + t * FPS, 4) for t in extras if 0 < t < END}):
            func(ob, (f - 1) / FPS)
            for path in ("location", "rotation_euler", "scale"):
                keys(ob, path, f)
        linear(ob)

    def decorate(self, ob, r, mark):
        """Conforming ribbons share their parent's rotation and normal strain."""
        style = mark["style"]
        ink = self.mat("fabric" if style in ("wave", "stitches") else "rubber", mark["color"])
        width = mark["width"]

        def ribbon(name, offset, wave, rotation):
            n = 192
            vertices = []
            faces = []
            for i in range(n):
                angle = tau * i / n
                mid = offset + wave * sin(2 * angle + 0.52)
                for k in range(5):
                    latitude = mid + width * (k / 2 - 1)
                    rad = r * (1.0015 + 0.002 * sin(k * pi / 4))
                    vertices.append(
                        (
                            rad * cos(latitude) * cos(angle),
                            rad * cos(latitude) * sin(angle),
                            rad * sin(latitude),
                        )
                    )
                for k in range(4):
                    u = 5 * i + k
                    v = 5 * ((i + 1) % n) + k
                    faces.append((u, v, v + 1, u + 1))
            part = self.mesh(name, vertices, faces, ink, parent=ob)
            part.rotation_euler = rotation
            return part

        if style == "channels":
            for j in range(3):
                ribbon("Channel", 0, 0, ((j == 1) * pi / 2, (j == 2) * pi / 2, 0.32))
            for side in (-1, 1):
                ribbon("Panel arc", side * 0.62, 0.19, (0, pi / 2, 0.32))
        else:
            n = mark["count"]
            tilt = pi / 2 if mark["vertical"] else 0
            for j in range(n):
                offset = (j - (n - 1) / 2) * min(2.65 * width + 0.1, 1.45 / n)
                wave = 0.70 if style in ("wave", "stitches") else 0.0
                band = ribbon("Seam" if wave else "Band", offset, wave, (0, tilt, 0))
                if style == "stitches":
                    for i in range(72):
                        t = tau * i / 72
                        path = []
                        for k in (-1, 0, 1):
                            theta = t + 0.025 * abs(k)
                            lat = offset + wave * sin(2 * theta + 0.52) + k * 0.093
                            path.append(
                                (
                                    r * 1.004 * cos(lat) * cos(theta),
                                    r * 1.004 * cos(lat) * sin(theta),
                                    r * 1.004 * sin(lat),
                                )
                            )
                        self.tube("Lacing", path, r * 0.014, ink, band)

    def prop(self, shape, mat, col, r, name="Impactor", coin=False):
        role = "receiver" if name.startswith("Receiver") else "mover"
        if (
            self.s.get("member_styles")
            and self.s["kind"] == "collision"
            and name.startswith("Receiver ")
        ):
            mat, col, role = member_style(self.s, int(name.split()[1]), mat, col, role)
        m = self.mat(mat, col, True, role=role)
        h = w = r
        if shape == "cube":
            ob = self.box(name, (0, 0, 0), (2 * r, 2 * r, 2 * r), m, r * 0.082)
        elif shape in ("roller", "cylinder"):
            h = r * 0.115 if coin else r * (1.65 if shape == "roller" else 1.05)
            ob = self.cyl(name, (0, 0, 0), r, 2 * h, m, edge=min(h * 0.15, r * 0.056))
            if coin and mat == "metal":
                for sign in (-1, 1):
                    self.lathe(
                        "Recessed rim",
                        (0, 0, sign * h),
                        [
                            (r * 0.85, 0),
                            (r * 0.887, -h * 0.13),
                            (r * 0.95, 0),
                            (r * 0.918, h * 0.085),
                            (r * 0.877, h * 0.085),
                        ],
                        m,
                        ob,
                        closed=True,
                    )
                for n in range(60):
                    a = n * tau / 60
                    self.box(
                        "Milled edge",
                        (r * cos(a), r * sin(a), 0),
                        (0.00025, 0.00063, 1.38 * h),
                        m,
                        0.0001,
                        ob,
                    ).rotation_euler.z = a
            elif mat in ("metal", "wood"):
                trim = self.mat("metal", "brass" if col not in ("gold", "brass") else "steel")
                for sign in (-1, 1):
                    self.cyl(
                        "Ferrule",
                        (0, 0, sign * h * 0.78),
                        r * 1.003,
                        h * 0.059,
                        trim,
                        ob,
                        h * 0.006,
                    )
            if shape == "roller":
                ob.rotation_euler.x = pi / 2
                h = r
            elif self.s["noun"] in ("stamp", "plunger", "piston", "tamper"):
                self.cyl("Spindle", (0, 0, h * 1.79), r * 0.43, h * 1.62, m, ob, r * 0.08)
        else:
            ob = self.ball(name, (0, 0, 0), r, m)
            if shape == "pebble":
                h = 0.665 * r
                for v in ob.data.vertices:
                    x, y, z = v.co / r
                    v.co.y *= 0.86 + 0.05 * sin(4 * x + 3 * z)
                    v.co.z *= 0.665 + 0.054 * sin(3 * x - 2 * y) * (1 - z * z)
            elif self.s.get("marking") and not name.startswith("Receiver"):
                self.decorate(ob, r, self.s["marking"])
            elif mat == "glass" and "marble" in self.s["noun"]:
                for k, c in enumerate(("ivory", "amber", col)):
                    path = []
                    for j in range(61):
                        a = pi * (j / 60 - 0.5)
                        b = a * 1.45 + k * tau / 3
                        path.append(
                            (
                                0.33 * r * cos(a) * cos(b),
                                0.33 * r * cos(a) * sin(b),
                                0.82 * r * sin(a),
                            )
                        )
                    self.tube("Twisted cane", path, r * 0.094, self.mat("plastic", c), ob)
            elif mat in ("rubber", "plastic"):
                seam = self.lathe(
                    "Mould line",
                    (0, 0, 0),
                    [(r * 0.998, -r * 0.013), (r * 1.001, 0), (r * 0.998, r * 0.013)],
                    m,
                    ob,
                    closed=True,
                )
                seam.rotation_euler.x = 1.09
        return self.hero(ob), w, h

    def light(self, name, start, aim, power, size, height, col):
        from mathutils import Vector

        data = self.b.data.lights.new(name, "AREA")
        data.shape = "RECTANGLE"
        data.size = size
        data.size_y = height
        data.energy = power
        data.color = col
        ob = self.obj(name, data, start)
        ob.rotation_euler = (Vector(aim) - ob.location).to_track_quat("-Z", "Y").to_euler()

    def finish(self):
        from mathutils import Vector

        s = self.s
        w = self.width
        self.collection("02 · Set")
        if self.floor is not None:
            self.box(
                "Worktop",
                (0, 0, self.floor - 0.035),
                (8.0, 8.0, 0.07),
                self.mat(s["table"], s["table_color"], role="table"),
                0.004,
            )
        if s.get("side"):
            self.yaw = 0
        if s.get("backdrop") or s["view"] == "low":
            self.box(
                "Backdrop",
                (0, (0.75 if s.get("backdrop") else 1.7) * w, 0.42 * w),
                (9 * w, 0.04 * w, 5 * w),
                self.mat("paper", s.get("backdrop") or ("charcoal" if s["dark"] else "gray")),
                0,
            )
        world = self.b.data.worlds.new("Atelier")
        self.scene.world = world
        world.use_nodes = True
        nt = world.node_tree
        bg = nt.nodes.get("Background")
        bg.inputs[0].default_value = (0.54, 0.63, 0.82, 1.0)
        bg.inputs[1].default_value = 0.12 if s["dark"] else 0.39
        if self.hybrid:
            env = nt.nodes.new("ShaderNodeTexEnvironment")
            env.location = (-380, 200)
            env.image = self.image("sky.hdr")
            nt.links.new(env.outputs[0], bg.inputs[0])
            bg.inputs[1].default_value = 0.13 if s["dark"] else 0.29
        self.collection("03 · Camera and illumination")
        c = Vector(self.center)
        warm = (
            (1.0, 0.72, 0.48)
            if s["warm"]
            else ((0.69, 0.83, 1.0) if s["cool"] else (1.0, 0.9, 0.78))
        )
        self.light(
            "Window", c + w * Vector((-1.03, -0.48, 1.24)), c, 47 * w * w, w * 1.12, w * 0.93, warm
        )
        self.light(
            "Edge strip",
            c + w * Vector((0.51, 0.97, 0.86)),
            c,
            33 * w * w,
            w * 1.26,
            w * 0.27,
            (0.74, 0.86, 1.0),
        )
        self.light(
            "Bounce card",
            c + w * Vector((1.15, -0.78, 0.41)),
            c,
            (3 if s["dark"] else 12) * w * w,
            0.47 * w,
            w * 1.02,
            (1.0, 0.94, 0.84),
        )
        self.light(
            "Sidelight", c + w * Vector((-1.32, 0.28, 0.54)), c, 9 * w * w, w * 0.14, w * 0.98, warm
        )
        for i in (-1, 1):
            card = self.box(
                "Flag",
                (i * w * 1.6, 0.23 * w, 0.78 * w),
                (w * 0.005, w * 1.2, w * 1.34),
                self.mat("felt", "black"),
                0,
            )
            card.visible_camera = False
            card.visible_shadow = False
        lens = self.b.data.cameras.new("Close focus")
        lens.lens = 59
        lens.sensor_fit = "HORIZONTAL"
        lens.sensor_width = 36
        lens.clip_start = 0.003
        lens.clip_end = 50
        lens.dof.use_dof = True
        lens.dof.aperture_fstop = (9.5 if s["focus"] else 17.0) * max(1, 0.54 / w)
        lens.dof.aperture_blades = 9
        cam = self.obj("Camera", lens)
        self.scene.camera = cam
        path = camera_path(s, w, self.center, self.yaw, self.elevation, self.follow, self.envelopes)
        self.facts["camera_path"] = {
            "mode": s["move"],
            "pitch_deg": math.degrees(path[0][2]),
            "distance_m": [min(p[3] for p in path), max(p[3] for p in path)],
            "target_start_m": path[0][0],
            "target_end_m": path[-1][0],
        }

        def aim(o, t):
            point, yaw, pitch, dist = path[round(t * FPS)]
            center = Vector(point)
            o.location = center + dist * Vector(
                (sin(yaw) * cos(pitch), -cos(yaw) * cos(pitch), sin(pitch))
            )
            o.rotation_euler = (center - o.location).to_track_quat("-Z", "Y").to_euler()
            lens.dof.focus_distance = dist
            if s["move"] in ("in", "out"):
                keys(lens, "dof.focus_distance", 1 + t * FPS)

        if s["move"] != "locked" and (s["move"] != "follow" or self.follow):
            self.animate(cam, aim)
        else:
            aim(cam, 0.0)
        self.scene.frame_set(1)
        self.facts["phases"].sort(key=lambda p: p["start_s"])
        self.facts["contacts"].sort(key=lambda c: c["time_s"])
        self.facts.setdefault("contacts_s", [round(c["time_s"], 5) for c in self.facts["contacts"]])
        return self.facts


def morph(stage, ob, snapshots):
    """Sparse linear blend between adjacent mesh samples. No runtime dependencies."""
    from array import array

    ob.shape_key_add(name="Rest")
    previous = None
    for frame, verts in snapshots:
        key = ob.shape_key_add(name=f"Frame {frame:05.1f}", from_mix=False)
        key.data.foreach_set("co", array("f", (v for xyz in verts for v in xyz)))
        if previous:
            key.value = 0.0
            keys(key, "value", previous[0])
            previous[1].value = 0.0
            keys(previous[1], "value", frame)
        key.value = 1.0
        keys(key, "value", frame)
        previous = frame, key
    linear(ob.data.shape_keys)
    stage.facts["animated"].append(ob.name)


def pad_scene(a):
    s = a.s
    t = s["t"]
    start, hit, end = t["start"], t["hit"], t["end"]
    traverse = s["transit"]
    shape = s["shape"]
    wide = 0.233 if traverse else 0.169
    deep = 0.129
    thick = 0.072
    r = 0.043 if shape != "roller" else 0.038
    ind = min(r * 0.89, 0.034 if s["large_dent"] else 0.026)
    source, remaining = recovery_function(s)
    a.facts["recovery_source"] = source
    if source == "solver":
        a.facts["recovery_samples"] = 60
    a.width = wide * (2.74 if traverse else 3.23)
    a.elevation = 28
    a.yaw = 11
    a.center = (0, 0, thick - 0.012)
    prop, _, h = a.prop(shape, s["mat"], s["color"], r, "Load", s["coin"])
    release = max(hit, t["release"]) if not traverse or t.get("release_explicit") else end - 0.56
    if s["stay"]:
        release = END + 1
    if traverse:
        hit = min(hit, start + 0.38 * (end - start))
        release = max(hit, release)
    run = wide - r * 1.95

    lift_span = min(t.get("lift_duration", 0.49), max(0.05, end - release))
    preload = s.get("preloaded", False)

    def load(time):
        u = 1 if preload else smooth((time - start) / (hit - start))
        out = smooth((time - release) / max(0.04, lift_span))
        x = 0.0
        if traverse:
            x = (
                a.direction
                * run
                * (
                    2 * smooth((time - start - 0.14) / max(0.16, min(end, release) - start - 0.04))
                    - 1
                )
            )
        return x, ind - (ind + 0.036) * (1 - u) - (ind + 0.049) * out

    def motion(o, time):
        x, depth = load(time)
        o.location = (x, 0, thick + h - depth)
        if s["rolling"]:
            o.rotation_euler.y = (x - load(0)[0]) / r

    touch = 0.0
    if not preload:
        lo, hi = start, hit
        for _ in range(28):
            midpoint = (lo + hi) / 2
            if load(midpoint)[1] > 0:
                hi = midpoint
            else:
                lo = midpoint
        touch = hi
    a.animate(prop, motion, [start, touch, hit, release, release + lift_span])

    def load_center(time):
        x, d = load(time)
        return x, thick + h - d

    a.follow = load_center
    a.envelopes.append(lambda time: ((load_center(time)[0], 0, load_center(time)[1]), (r, r, h)))
    a.envelopes.append(lambda time: ((0, 0, thick / 2), (wide * 0.68, deep * 0.53, thick / 2)))
    nx = 132 if traverse else 108
    ny = 84
    points = []
    faces = []

    def idx(i, j):
        return j * (nx + 1) + i

    for j in range(ny + 1):
        for i in range(nx + 1):
            x, y = wide * (2 * i / nx - 1), deep * (2 * j / ny - 1)
            cr = 0.019
            px, py = max(0, abs(x) - wide + cr), max(0, abs(y) - deep + cr)
            q = max(1.0, math.hypot(px, py) / cr)
            points.append(
                (x - math.copysign(px - px / q, x), y - math.copysign(py - py / q, y), thick)
            )
            if i and j:
                faces.append((idx(i - 1, j - 1), idx(i, j - 1), idx(i, j), idx(i - 1, j)))
    count = len(points)
    boundary = (
        [idx(i, 0) for i in range(nx)]
        + [idx(nx, j) for j in range(ny)]
        + [idx(i, ny) for i in range(nx, 0, -1)]
        + [idx(0, j) for j in range(ny, 0, -1)]
    )
    last = boundary
    for z, expand in (
        (thick - 0.001, 0.003),
        (thick - 0.005, 0.006),
        (thick - 0.013, 0.007),
        (thick * 0.5, 0.008),
        (0.009, 0.007),
        (0.003, 0.005),
        (0.0, 0.0),
    ):
        new = []
        for index in boundary:
            x, y, _ = points[index]
            new.append(len(points))
            points.append((x * (1 + expand / wide), y * (1 + expand / deep), z))
        faces.extend((last[i - 1], new[i - 1], new[i], last[i]) for i in range(len(last)))
        last = new
    center_index = len(points)
    points.append((0.0, 0.0, 0.0))
    faces.extend((last[k], last[k - 1], center_index) for k in range(len(last)))
    foam = a.hero(
        a.mesh("Compliant pad", points, faces, a.mat(s["soft"], s["padcolor"], role="bed"))
    )
    a.phase("approach", start, touch)
    a.phase("compression", touch, hit, depth_m=ind)
    a.phase("traverse" if traverse else "hold", hit, release)
    a.phase("lift", release, release + lift_span)
    if source != "none":
        a.phase("recovery", release if not traverse else hit, END)
    a.contact(
        touch,
        prop,
        foam,
        x_m=load(touch)[0],
        peak_s=hit,
        release_s=release if release <= END else None,
    )
    if s["soft"] == "fabric":
        path = [(points[k][0] * 1.048, points[k][1] * 1.062, thick * 0.47) for k in boundary]
        a.tube("Piping", [*path, path[0]], 0.0016, a.mat("fabric", s["padcolor"]))

    # A dense contact grid avoids high-valence subdivision on the hidden base.
    def imprint(dx, y, d):
        if d <= 0:
            return 0.0
        dx = abs(dx)
        y = abs(y)
        if shape in ("sphere", "pebble", "roller"):
            rad = math.hypot(dx, y if shape != "roller" else max(0, y - 1.65 * r))
            radius = sqrt(max(0, 2 * r * d - d * d))
            edge = 0.013
            if rad > radius + 3 * edge:
                return 0.0
            # Smooth tangent extension beyond the circular contact patch.
            join = 0.65 * radius
            z = sqrt(max(0, r * r - min(rad, join) ** 2))
            depth = d + z - r
            if rad > join:
                depth *= exp(-(rad - join) * join / max(0.000001, z * depth * 1.38))
                depth *= 1.0 - smooth((rad - radius) / (0.039))
            return depth - 0.065 * d * exp(-(((rad - radius - 0.015) / 0.009) ** 2))
        edge = (
            math.hypot(max(0, dx - r), max(0, y - r))
            if shape == "cube"
            else max(0, math.hypot(dx, y) - r)
        )
        return d * (exp(-((edge / 0.010) ** 2)) - 0.072 * exp(-(((edge - 0.019) / 0.009) ** 2)))

    def samples():
        trace = [0.0] * count
        stamps = [0.0] * count
        frames = set(range(1, 97, 1 if traverse else 2)) | {96}
        frames.update(
            k
            for k in range(1, 97)
            if start < (k - 1) / FPS < hit or release < (k - 1) / FPS < release + lift_span
        )
        frames.update(
            round(v * FPS + 1, 4)
            for v in (start, touch, hit, release, release + lift_span)
            if 0 < v < END
        )
        max_error = 0.0
        for f in sorted(frames):
            time = (f - 1) / FPS
            x, d = load(time)
            verts = []
            fade = remaining(time - release) if time > release else 1.0
            for k in range(count):
                xx, yy, zz = points[k]
                dep = 0.0
                if abs(yy) < 0.101 and abs(xx) < run + 0.087:
                    if traverse:
                        direct = imprint(xx - x, yy, d) if abs(xx - x) < 0.086 else 0.0
                        old = trace[k] * remaining(time - stamps[k]) if trace[k] else 0.0
                        if direct > old:
                            trace[k] = direct
                            stamps[k] = time
                        dep = max(old, direct)
                    elif time <= release:
                        dep = imprint(xx, yy, d)
                    else:
                        dep = imprint(xx, yy, ind) * fade
                        if d > 0:
                            dep = max(dep, imprint(xx, yy, d))
                verts.append((xx, yy, zz - dep))
            if d > 0 and time <= release:
                center = idx(round(nx * (x / wide + 1) / 2), ny // 2)
                max_error = max(max_error, abs(thick - d - verts[center][2]))
            yield f, verts + points[count:]
        a.facts["peak_indentation_m"] = ind
        a.facts["loaded_grid_error_m"] = round(max_error, 6)
        a.facts["release_s"] = round(release, 5) if release <= END else None
        if source != "none":
            a.facts["residual_fraction_1s"] = round(remaining(1.0), 6)

    morph(a, foam, samples())


def relief_mask(motif, x, y):
    """Bevel the boundary of a unit motif. Coordinates are in die radii."""
    if not motif:
        return 0.0
    x, y = x / 0.65, y / 0.65
    kind = motif["shape"]
    r = math.hypot(x, y)
    theta = math.atan2(x, y)
    if kind in ("star", "sun", "triangle", "hexagon", "pentagon", "diamond"):
        count = {"triangle": 3, "hexagon": 6, "pentagon": 5, "diamond": 4}.get(kind, motif["tips"])
        step = pi / count
        angle = abs((theta + step) % (2 * step) - step)
        valley = 0.49 if kind in ("star", "sun") else cos(step)
        d = 1 - r * (cos(angle) + sin(angle) * (1 / valley - cos(step)) / sin(step))
    elif kind == "heart":
        y = y * 0.99 + 0.18
        d = 1 - x * x - y * y + abs(x) ** (2 / 3) * y
    elif kind == "flower":
        d = 0.83 + 0.17 * cos(motif["tips"] * theta) - r
    elif kind == "square":
        d = 0.77 - max(abs(x), abs(y))
    elif kind == "ring":
        d = 0.115 - abs(0.82 - r)
    elif kind == "cross":
        d = min(1 - max(abs(x), abs(y)), 0.275 - min(abs(x), abs(y)))
    elif kind == "oval":
        d = 1 - math.hypot(x, 1.52 * y)
    else:
        d = 0.93 - r
    return smooth(0.5 + d / 0.095)


def impression_scene(a):
    """Shared contact topology gives the tool a matching negative of the impression."""
    s = a.s
    t = s["t"]
    start, hit = t["start"], t["hit"]
    release = END + 1 if s["stay"] else max(hit, t["release"])
    clear = release + max(0.05, min(t["end"] - release, t.get("lift_duration", 1.46 / s["speed"])))
    radius = 0.043
    wax = s["soft"] == "wax"
    square = s["shape"] == "cube"
    thick = 0.015 if wax else 0.036
    depth = 0.0075 if wax else 0.012
    motif = s["motif"]
    relief = (0.0042 if motif.get("raised") else -0.0033) if motif else 0.0
    material = a.mat(s["soft"], s["padcolor"], role="bed")
    metal = a.mat(s["mat"], s["color"], True)
    a.width = 0.244 if not square else 0.287
    a.center = (0, 0, thick + 0.011)
    a.elevation = 41
    a.yaw = -9
    n = 104
    top = []
    bottom = []
    faces = []
    # Map a regular grid to the disk while keeping a single central vertex.
    for j in range(n + 1):
        for i in range(n + 1):
            u, v = 2 * i / n - 1, 2 * j / n - 1
            x = u if square else u * sqrt(1 - 0.5 * v * v)
            y = v if square else v * sqrt(1 - 0.5 * u * u)
            z = relief * relief_mask(motif, x, y)
            top.append((radius * x, radius * y, thick - depth + z))
            bottom.append((radius * x, radius * y, z))
            k = len(top) - 1
            if i and j:
                faces.append((k - n - 2, k - n - 1, k, k - 1))
    edge = (
        [i for i in range(n)]
        + [n + j * (n + 1) for j in range(n)]
        + [(n + 1) ** 2 - 1 - i for i in range(n)]
        + [(n - j) * (n + 1) for j in range(n)]
    )
    tool_faces = [face[::-1] for face in faces]
    lip = []
    for i in edge:
        x, y, _ = bottom[i]
        lip.append(len(bottom))
        bottom.append((x, y, 0.019))
    tool_faces.extend((edge[i - 1], edge[i], lip[i], lip[i - 1]) for i in range(len(edge)))
    tool_faces.append(tuple(lip))
    tool = a.hero(a.mesh("Die", bottom, tool_faces, metal, smooth_faces=False))
    for face in tool.data.polygons[: n * n]:
        face.use_smooth = True
    if square:
        a.box("Shoulder", (0, 0, 0.021), (0.085, 0.085, 0.009), metal, 0.002, tool)
    else:
        a.lathe(
            "Turned shoulder",
            (0, 0, 0),
            [
                (0.043, 0.015),
                (0.044, 0.017),
                (0.044, 0.021),
                (0.042, 0.023),
                (0.032, 0.024),
                (0.026, 0.029),
                (0.015, 0.03),
            ],
            metal,
            tool,
        )
    a.lathe(
        "Handle",
        (0, 0, 0),
        [
            (0.014, 0.018),
            (0.017, 0.028),
            (0.017, 0.033),
            (0.013, 0.036),
            (0.009, 0.047),
            (0.011, 0.062),
            (0.018, 0.077),
            (0.018, 0.085),
            (0.015, 0.089),
            (0.009, 0.091),
        ],
        metal,
        tool,
    )
    rest = [(x, y, thick) for x, y, z in top]
    prev = edge
    for ratio, z, rest_z in (
        (1.025, thick - depth * 0.98, thick),
        (1.08, thick - depth * 0.18, thick),
        (1.145, thick + 0.0028, thick),
        (1.24, thick + 0.0018, thick),
        (1.34, thick, thick),
        (1.46, thick - 0.001, thick - 0.001),
        (1.53, thick - 0.004, thick - 0.004),
        (1.57, 0.002, 0.002),
        (1.55, 0, 0),
    ):
        new = []
        for index in edge:
            x, y, _ = top[index]
            theta = math.atan2(y, x)
            ripple = (
                (0.056 * sin(5 * theta) + 0.03 * cos(9 * theta) + 0.019 * sin(14 * theta))
                if wax
                else 0.0
            )
            q = ratio + smooth((ratio - 1.16) / 0.4) * ripple
            new.append(len(top))
            top.append((x * q, y * q, z))
            rest.append((x * q, y * q, rest_z))
        faces.extend((prev[i - 1], new[i - 1], new[i], prev[i]) for i in range(len(edge)))
        prev = new
    faces.append(tuple(reversed(prev)))
    pad = a.hero(a.mesh("Impression", top, faces, material))
    pad.data.polygons[-1].use_smooth = False
    preloaded = s["preloaded"]
    touch = 0 if preloaded else start + (hit - start) * 0.57

    def press(time):
        return 1.0 if preloaded else smooth((time - touch) / (hit - touch))

    def height(time):
        lift = 0.156 * smooth((time - release) / (clear - release))
        if not preloaded and time < touch:
            return thick - min(0, relief) + 0.054 * (1 - smooth((time - start) / (touch - start)))
        return thick - depth * press(time) - min(0, relief) * (1 - press(time)) + lift

    if not preloaded:

        def frames():
            times = {0.0, touch, hit, END} | {i / FPS for i in range(96) if touch < i / FPS < hit}
            for time in sorted(times):
                u = press(time)
                yield (
                    1 + FPS * time,
                    [
                        (x, y, z0 + (point[2] - z0) * u)
                        for (x, y, z0), point in zip(rest, top, strict=True)
                    ],
                )

        morph(a, pad, frames())

    def motion(o, time):
        o.location = (0, 0, height(time))

    a.animate(tool, motion, [start, touch, hit, release, clear])
    a.follow = lambda time: (0, thick + 0.33 * (height(time) - thick))
    a.envelopes.append(lambda time: ((0, 0, thick), (0.064, 0.064, 0.014)))
    a.phase("approach", start, touch)
    a.phase("imprint", touch, hit)
    a.phase("hold", hit, release)
    a.phase("lift", release, clear)
    a.phase("reveal", clear, END)
    a.contact(touch, tool, pad, peak_s=hit, release_s=release if release <= END else None)
    a.facts.update(
        peak_indentation_m=depth - min(0, relief),
        loaded_grid_error_m=max(
            abs(height(hit) + p[2] - q[2])
            for p, q in zip(bottom[: (n + 1) ** 2], top[: (n + 1) ** 2], strict=True)
        ),
        relief_m=relief,
        relief_shape=motif.get("shape", ""),
        release_s=release if release <= END else None,
        final_clearance_m=height(END) - height(hit),
        residual_fraction_1s=1.0,
    )


def eased_band(inner, outer, half, edge):
    """Closed, counterclockwise radial section. Both bearing faces remain flat."""
    edge = min(edge, half * 0.84, (outer - inner) * 0.4)
    return [
        (r + edge * cos(angle), z + edge * sin(angle))
        for corner, (r, z) in enumerate(
            (
                (outer - edge, -half + edge),
                (outer - edge, half - edge),
                (inner + edge, half - edge),
                (inner + edge, -half + edge),
            )
        )
        for i in range(9)
        for angle in [(corner - 1 + i / 8) * pi / 2]
    ]


def thread_scene(a):
    s = a.s
    m = thread_schedule(s)
    seat, height, peg = m["seat"], m["height"], m["peg"]
    base, outer, half = m["base"], m["outer"], m["thickness"] / 2
    ring_mat = a.mat(s["mat"], s["color"], True)
    if s["painted"] and s["mat"] == "wood":
        # Pigment obscures most of the grain but preserves the tactile wood pores.
        ring_mat = ring_mat.copy()
        ring_mat.name = "Painted " + ring_mat.name
        for node in ring_mat.node_tree.nodes:
            if node.type == "VALTORGB":
                for el in node.color_ramp.elements:
                    el.color = tuple(
                        0.8 * x + 0.2 * y for x, y in zip(rgb(s["color"]), el.color, strict=True)
                    )
    ring = a.hero(
        a.lathe(
            "Ring · eased bore",
            (0, 0, 0),
            eased_band(m["bore"], outer, half, 0.0045),
            ring_mat,
            n=128,
            closed=True,
        )
    )
    peg_mat = a.mat(s["othermat"], s["othercolor"], role="receiver")
    crown = 0.005
    post = a.hero(
        a.lathe(
            "Guide · peg",
            (0, 0, seat),
            [
                (peg - 0.0006, 0),
                (peg, 0.0006),
                (peg, height - crown),
                *(
                    (
                        peg - crown + crown * cos(i * pi / 24),
                        height - crown + crown * sin(i * pi / 24),
                    )
                    for i in range(1, 13)
                ),
            ],
            peg_mat,
            n=128,
        )
    )
    foot = a.mat(*s["base"], role="base")
    if s["square_base"]:
        support = a.box("Base", (0, 0, seat / 2), (2 * base, 2 * base, seat), foot, 0.003)
    else:
        # Turned foot, recessed reveal and rounded shoulder below the flat seat.
        support = a.lathe(
            "Base · turned seat",
            (0, 0, 0),
            [
                (base - 0.005, 0),
                (base - 0.004, 0),
                (base - 0.002, 0.0015),
                (base - 0.002, 0.003),
                (base - 0.003, 0.0036),
                (base - 0.003, 0.0044),
                (base - 0.001, 0.005),
                (base, 0.006),
                (base, seat - 0.004),
                *(
                    (
                        base - 0.004 + 0.004 * cos(i * pi / 20),
                        seat - 0.004 + 0.004 * sin(i * pi / 20),
                    )
                    for i in range(1, 11)
                ),
                (base - 0.005, seat),
            ],
            foot,
            n=128,
        )
    a.hero(support)
    impacts = m["impacts"]
    start, enter, through = m["start"], m["enter"], m["through"]

    def center(time):
        return seat + half + thread_gap(m, time)

    def drop(ob, time):
        ob.location.z = center(time)

    extras = [start, enter, through, *impacts, *((u + v) / 2 for u, v in pairwise(impacts))]
    a.animate(ring, drop, extras)
    a.phase("Suspended above guide", 0, start)
    a.phase("Free fall", start, enter)
    a.phase("Crown passes through bore", enter, through, radial_clearance_m=m["clearance"])
    a.phase("Descent along peg", through, impacts[0])
    for i, time in enumerate(impacts):
        if time > END:
            break
        a.contact(time, ring, support, point_m=[(outer + m["bore"]) / 2, 0, seat], normal=[0, 0, 1])
        if i + 1 < len(impacts):
            a.phase("Rebound", time, impacts[i + 1])
    a.phase("Seated", impacts[-1], END)
    a.facts.update(
        gravity_m_s2=m["gravity"],
        settled_s=impacts[-1],
        guide=post.name,
        bore_radius_m=m["bore"],
        peg_radius_m=peg,
        radial_clearance_m=m["clearance"],
        entry_s=enter,
        through_s=through,
        seat_z_m=seat,
        support_margin_m=m["support"],
    )
    a.elevation, a.yaw = s["elevation"], 10
    a.center = (0, 0, (center(0) + half) / 2)
    a.width = 2.3 * base
    a.follow = lambda time: (0, center(time))
    a.envelopes = [
        lambda time: ((0, 0, center(time)), (outer, outer, half)),
        lambda time: ((0, 0, seat / 2), (base, base, seat / 2)),
        lambda time: ((0, 0, seat + height / 2), (peg, peg, height / 2)),
    ]


def magnet_body(a, length, spread, width, height):
    """Sweep a single solid yoke. The two unpainted pole shoes share its topology."""
    s = a.s
    tip = 0.013
    if spread:
        path = [(0, 1, 0), (-tip, 1, 0)]
        path += [(-length, cos(i * pi / 64), -sin(i * pi / 64)) for i in range(65)]
        path += [(-tip, -1, 0), (0, -1, 0)]
    else:
        path = [(x, -1, 0) for x in (-length, -length + tip, -tip, 0)]
    verts = []
    for x, ny, nx in path:
        for side, z in ((1, 0), (-1, 0), (-1, height), (1, height)):
            r = spread + side * width / 2
            verts.append((x + r * nx, r * ny, z))
    faces = [(0, 3, 2, 1)]
    for i in range(0, len(verts) - 4, 4):
        for k in range(4):
            j = (k + 1) % 4
            faces.append((i + k, i + j, i + j + 4, i + k + 4))
    faces.append(tuple(range(len(verts) - 4, len(verts))))
    coating = "metal" if has(FINISH["metal"], s["othercolor"]) else "ceramic"
    ob = a.mesh(
        s["magnet_form"].title() + " magnet",
        verts,
        faces,
        a.mat(coating, s["othercolor"], role="receiver"),
        smooth_faces=False,
    )
    ob.data.materials.append(a.mat("metal", s["pole_color"], role="pole"))
    for p in ob.data.polygons:
        if p.index < 5 or p.index >= len(faces) - 5:
            p.material_index = 1
        if spread and 5 <= p.index < len(faces) - 5 and p.index % 2 == 0:
            p.use_smooth = True
    return a.bevel(ob, 0.00065)


def wire_clip(a, material, wire, radius, straight):
    """Sweep round wire along three nested tangent bends with separated free ends."""
    pitch = wire * 2.8
    path = [(-straight + 2 * pitch, -radius, 1, 0)]
    for x, y, r, side in (
        (straight, 0, radius, 1),
        (-straight, pitch / 2, radius - pitch / 2, -1),
        (straight - pitch, 0, radius - pitch, 1),
    ):
        for i in range(41):
            angle = pi * (i / 40 - 0.5)
            path.append(
                (
                    x + side * r * cos(angle),
                    y + side * r * sin(angle),
                    -side * sin(angle),
                    side * cos(angle),
                )
            )
    path.append((-straight + pitch, radius - pitch, -1, 0))
    n = 16
    verts = [
        (
            x + wire * dy * cos(tau * k / n),
            y - wire * dx * cos(tau * k / n),
            wire * sin(tau * k / n),
        )
        for x, y, dx, dy in path
        for k in range(n)
    ]
    faces = [
        (i + k, i + n + k, i + n + (k + 1) % n, i + (k + 1) % n)
        for i in range(0, len(verts) - n, n)
        for k in range(n)
    ]
    faces.extend((tuple(range(n)), tuple(reversed(range(len(verts) - n, len(verts))))))
    ob = a.mesh("Paper clip · bent wire", verts, faces, material)
    for p in list(ob.data.polygons)[-2:]:
        p.use_smooth = False
    return ob


def magnet_scene(a):
    s = a.s
    t = s["t"]
    start, hit, gap = t["start"], t["hit"], s["gap_m"]
    sign = -a.direction  # Local +X points out through the pole face.
    yaw = pi if sign < 0 else 0
    spread = 0.024 if s["magnet_form"] == "horseshoe" else 0
    length, width, height = (0.043, 0.018, 0.016) if spread else (0.079, 0.026, 0.016)
    depth = length + (spread + width / 2 if spread else 0)
    mat = a.mat(s["mat"], s["color"], True)
    offset = 0
    if s["shape"] == "clip":
        wire, radius, straight = 0.00112, 0.0085, 0.017
        obj = wire_clip(a, mat, wire, radius, straight)
        offset = wire * 1.4
        reach, across, half = straight + radius + wire - offset, radius + wire, wire
        extent = across + straight
    else:
        reach = across = extent = 0.013
        half = 0.003
        if s["shape"] == "ring":
            obj = a.lathe(
                "Washer", (0, 0, 0), eased_band(0.006, reach, half, 0.001), mat, closed=True
            )
        elif s["shape"] == "sphere":
            half = reach
            # The rotating silhouette must stay within a micron of both
            # support planes, including at the truncated polar caps.
            obj = a.ball("Bearing", (0, 0, 0), reach, mat, detail=288)
        elif s["shape"] == "cube":
            half = reach = extent = across = 0.009
            obj = a.box("Block", (0, 0, 0), (2 * reach,) * 3, mat, 0.001)
        else:
            obj = a.cyl("Disc", (0, 0, 0), reach, 2 * half, mat)
    if not 0.00065 < half < height - 0.00065:
        raise ValueError("approach would miss the flat pole face")
    a.hero(obj)
    magnet = a.hero(magnet_body(a, length, spread, width, height))
    magnet.rotation_euler.z = obj.rotation_euler.z = yaw
    pole_y = -spread

    def location(time):
        remaining, _ = capture_state(time, start, hit, gap)
        return (sign * (remaining + reach), pole_y - sign * offset, half)

    def slide(ob, time):
        ob.location = location(time)
        if s["rolling"]:
            ob.rotation_euler.y = (abs(ob.location.x) - reach - gap) / reach

    a.animate(obj, slide, [start, hit])
    a.phase("At rest", 0, start)
    a.phase("Magnetic approach", start, hit, initial_gap_m=gap)
    a.phase("Attached", hit, END)
    a.contact(hit, obj, magnet, point_m=[0, pole_y, half], normal=[sign, 0, 0], leave_s=END)
    a.facts.update(
        settled_s=hit,
        initial_gap_m=gap,
        support="Worktop",
        pole_face_x_m=0,
        contact_reach_m=reach,
        support_height_m=half,
        restitution=0.0,
    )
    a.width = (gap + reach + extent + depth) * 1.12
    a.center = (sign * (gap + reach + extent - depth) / 2, 0, height / 2)
    a.elevation, a.yaw = s["elevation"], 0
    a.follow = lambda time: location(time)[0]
    a.envelopes = [
        lambda time: (
            (-sign * depth / 2, 0, height / 2),
            (depth / 2, spread + width / 2, height / 2),
        ),
        lambda time: (location(time), (extent, across, half)),
    ]


def build(spec: dict, asset: str, resources: str):
    """Populate the current empty file. Rendering, output and persistence belong to the caller."""
    import bpy

    a = Stage(bpy, spec, asset, resources)
    kind = spec["kind"]
    if kind == "magnet":
        magnet_scene(a)
    elif kind == "thread":
        thread_scene(a)
    elif spec.get("soft_bounce"):
        obj, _, h = a.prop("sphere", spec["mat"], spec["color"], 0.038, "Mover")
        bounce_scene(a, obj, 0.038, h)
    elif spec.get("impression"):
        impression_scene(a)
    elif kind == "pad":
        pad_scene(a)
    elif kind == "water":
        water_scene(a)
    elif kind == "domino":
        domino_scene(a)
    elif kind == "cradle":
        cradle_scene(a)
    else:
        rigid_scene(a)
    return a.finish()


def rebound_schedule(s):
    """Retimed free fall and successive normal impulses at a common gravity."""
    t = s["t"]
    start, end = t["start"], t["end"]
    n = s["bounces"]
    e = {
        "rubber": 0.71,
        "plastic": 0.65,
        "felt": 0.73,
        "glass": 0.61,
        "metal": 0.5,
        "wood": 0.47,
        "stone": 0.36,
    }.get(s["mat"], 0.54)
    height = 0.176
    squash = s.get("squash", 0.155 if s["mat"] == "rubber" else 0.0)
    hold = 0.105 if squash else 1.05 / FPS
    if s.get("soft_bounce"):
        hold = 0.22
        e *= 0.86
    elif s.get("table") in ("felt", "fabric", "cork", "clay"):
        e *= 0.86
    # A requested series must clear the floor at the output resolution. Preserve
    # explicit material coefficients even when that makes an arc unresolvable.
    e = {"strong": 0.47, "light": 0.84}.get(s.get("damping"), e)
    requested = s.get("requested_restitution")
    if requested is not None:
        e = clamp(requested, 0.01, 1.0)
    elif n:
        e = max(e, (0.065 if s.get("damping") == "strong" else 0.09) ** (0.5 / n))
    explicit = t.get("hit_explicit", True)
    budget = end - (t["hit"] if explicit else start)
    tail = min(0.29 * (end - start), budget * 0.41) if s.get("after_roll") else 0.0
    if s.get("after_roll") and s.get("ground_span") is not None:
        tail = clamp(s["ground_span"], 0, budget * 0.85)
    budget -= tail
    # Allocate at least one sample to a resolved contact, with a longer bed
    # compression for compliant materials. Keep one gravity for every arc.
    holds = [max(1.02 / FPS, hold * max(0.48, e**i)) for i in range(n + 1)]
    budget_factor = min(1.0, 0.33 * budget / sum(holds))
    holds = [v * budget_factor for v in holds]
    available = budget - sum(holds)

    def flights(coefficient):
        return 2 * sum(coefficient**i for i in range(1, n + 1))

    if explicit:
        duration = t["hit"] - start
        extend = (
            n
            and t.get("exact_end")
            and not s.get("after_roll")
            and requested is None
            and duration * flights(e) < available
        )
        if extend:
            e = 0.96
        if n and duration * flights(e) > available:
            if not t.get("start_explicit", True) and not extend:
                # A fixed impact can coexist with an initial hold. Do not
                # sacrifice the final arc just to extend an unspecified fall.
                duration = min(duration, max(2 / FPS, available / flights(e)))
                start = t["hit"] - duration
            if duration * flights(e) > available + 1e-10:
                lo, hi = 0.0, e
                for _ in range(40):
                    trial = (lo + hi) / 2
                    if duration * flights(trial) > available:
                        hi = trial
                    else:
                        lo = trial
                e = lo
    else:
        duration = available / (1 + flights(e))
        if n == 0 and not s.get("ground_span") and not t.get("exact_end"):
            duration = min(duration, 1.18 / s["speed"])
    cursor = start + duration
    events = []
    for i, contact_span in enumerate(holds):
        leave = cursor + contact_span
        apex = height * e ** (2 * i + 2) if i < n else 0.0
        land = leave + (2 * duration * e ** (i + 1) if i < n else 0.0)
        events.append(
            {
                "begin": cursor,
                "leave": leave,
                "land": land,
                "apex_m": apex,
                "compression": squash * e**i,
            }
        )
        cursor = land
    unresolved = duration * FPS < 1.99
    for event in events[:-1]:
        left, right = event["leave"], event["land"]
        apex = (left + right) / 2
        sample = round(apex * FPS) / FPS
        u = clamp((sample - left) / (right - left)) if right > left else 0
        event["sampled_apex_m"] = event["apex_m"] * 4 * u * (1 - u)
        event["apex_frame"] = 1 + round(apex * FPS)
        event["contact_frame"] = 1 + math.ceil(event["begin"] * FPS - 1e-8)
        unresolved |= (
            event["sampled_apex_m"] < 0.005
            or (right - left) * FPS < 2.95
            or event["contact_frame"] > 1 + left * FPS + 1e-8
        )
    return {
        "unresolved": unresolved,
        "events": events,
        "gravity": 2 * height / duration**2,
        "restitution": e,
        "drop_m": height,
        "start": start,
    }


def bounce_state(model, time, stretch=False):
    events = model["events"]
    hit = events[0]["begin"]
    if time < hit:
        u = clamp((time - model["start"]) / (hit - model["start"]))
        return model["drop_m"] * (1 - u * u), 1 + (0.10 * sin(pi * u) ** 2 if stretch else 0.0)
    for event in events:
        begin, leave, land = event["begin"], event["leave"], event["land"]
        if time < leave:
            u = clamp((time - begin) / (leave - begin))
            return 0.0, 1 - event["compression"] * sin(pi * u)
        if time < land:
            u = (time - leave) / (land - leave)
            return 4 * event["apex_m"] * u * (1 - u), 1 + (
                0.065 * sin(tau * u) ** 2 if stretch else 0.0
            )
    return 0.0, 1.0


def spring_pad(a, model, times):
    """An elastic bed with one normal coordinate driven by the same impulse as the load."""
    r = 0.038
    depth = 0.014
    a.floor = -0.052
    n = 64
    points = [
        (0.205 * (2 * i / n - 1), 0.121 * (2 * j / n - 1), 0.0)
        for j in range(n + 1)
        for i in range(n + 1)
    ]
    faces = []
    for j in range(n):
        for i in range(n):
            k = j * (n + 1) + i
            faces.append((k, k + 1, k + n + 2, k + n + 1))
    mat = a.mat(a.s["soft"], a.s["padcolor"], role="bed")
    pad = a.hero(a.mesh("Spring pad", points, faces, mat))
    # Back the skin with fixed side walls. The influence vanishes at the edges.
    border = (
        [i for i in range(n)]
        + [j * (n + 1) + n for j in range(n)]
        + [(n + 1) ** 2 - 1 - i for i in range(n)]
        + [(n - j) * (n + 1) for j in range(n)]
    )
    rim = [points[i] for i in border]
    size = len(rim)
    a.mesh(
        "Pad walls",
        rim + [(x, y, a.floor) for x, y, z in rim],
        [(i, (i + 1) % size, (i + 1) % size + size, i + size)[::-1] for i in range(size)]
        + [tuple(reversed(range(size, 2 * size)))],
        mat,
        smooth_faces=False,
    )
    pad.shape_key_add(name="Rest")
    key = pad.shape_key_add(name="Indentation", from_mix=False)
    for v in key.data:
        x, y, _ = v.co
        d = math.hypot(x, y)
        v.co.z = -depth * exp(-0.5 * (d / r) ** 2) * (1 - smooth((d - 0.07) / 0.05)) + 0.001 * exp(
            -(((d - 0.062) / 0.013) ** 2)
        )

    def load(t):
        for i, event in enumerate(model["events"]):
            begin, leave = event["begin"], event["leave"]
            if begin <= t < leave:
                return model["restitution"] ** i * sin(pi * (t - begin) / (leave - begin))
        return 0.0

    for f in sorted(set(range(1, 97)) | {1 + v * FPS for v in times}):
        key.value = load((f - 1) / FPS)
        keys(key, "value", f)
    linear(pad.data.shape_keys)
    a.facts["animated"].append(pad.name)
    a.facts.update(
        peak_indentation_m=depth,
        release_s=model["events"][0]["leave"],
        recovery_source="elastic",
        residual_fraction_1s=0.0,
    )
    return pad, lambda time: depth * load(time)


def bounce_scene(a, obj, r, h):
    s = a.s
    model = rebound_schedule(s)
    events = model["events"]
    start = model["start"]
    end = s["t"]["end"]
    hit = events[0]["begin"]
    settle = events[-1]["leave"]
    moving = s["oblique"] or s.get("after_roll")
    rolling = s["rolling"] and moving
    stop = end if s.get("after_roll") else settle
    a.width = 0.625
    a.elevation = 13
    a.center = (0, 0, 0.12 if h >= 0.025 else 0.093)
    a.phase("hold", 0, start)
    a.phase("fall", start, hit, drop_m=model["drop_m"])
    extras = [start, stop]
    for i, event in enumerate(events):
        b, leave, land = event["begin"], event["leave"], event["land"]
        peak = (b + leave) / 2
        extras.extend([b, peak, leave, (leave + land) / 2, land])
        a.phase("contact", b, leave, peak_s=peak, normal_scale=1 - event["compression"])
        if land > leave:
            a.phase(
                "rebound",
                leave,
                land,
                apex_s=(leave + land) / 2,
                apex_m=event["apex_m"],
                apex_frame=event["apex_frame"],
                sampled_apex_m=event["sampled_apex_m"],
                index=i + 1,
            )
    a.phase("roll" if rolling else "slide", settle, stop)
    a.phase("rest", stop, END)

    def xpos(time):
        if not moving:
            return 0.0
        # Tangential velocity is continuous at liftoff and falls to zero on the floor.
        roll = max(0.0, stop - settle)
        if roll and s.get("vertical_drop"):
            # Spin or a tangential impulse at the final contact produces
            # the short roll without lateral drift during the free fall.
            onset = events[-1]["begin"]
            u = clamp((time - onset) / (stop - onset))
            return a.direction * 0.15 * (u * (2 - u) - 0.5)
        age = clamp(time - start, 0, stop - start)
        brake = max(0.0, time - settle)
        if roll:
            age -= clamp(brake / roll) ** 2 * roll * 0.5
        return a.direction * 0.35 * (age / (stop - start - 0.5 * roll) - 0.5)

    bed = None
    if s.get("soft_bounce"):
        bed, depth = spring_pad(a, model, extras)
    for e in events:
        a.contact(
            e["begin"],
            obj,
            bed if bed else "Worktop",
            point_m=[xpos(e["begin"]), 0, 0],
            leave_s=e["leave"],
            peak_s=(e["begin"] + e["leave"]) / 2,
        )
    # Rotation is in the unstrained frame. Stretch always follows the support normal.
    root = obj
    if rolling or s.get("air_spin"):
        root = a.obj("Contact normal")
        obj.parent = root

        def spin(o, time):
            o.rotation_euler.y = (
                (xpos(time) - xpos(0)) / r
                if rolling
                else a.direction * tau * clamp((time - start) / (stop - start))
            )

        a.animate(obj, spin, extras)

    def bounce(o, time):
        gap, z = bounce_state(model, time, s.get("stretch"))
        o.scale = (1 / sqrt(z), 1 / sqrt(z), z)
        o.location = (xpos(time), 0, h * z + gap - (depth(time) if bed else 0))

    a.animate(root, bounce, extras)

    def bounds(time):
        gap, z = bounce_state(model, time, s.get("stretch"))
        half = r / sqrt(z)
        return ((xpos(time), 0, h * z + gap - (depth(time) if bed else 0)), (half, half, h * z))

    a.follow = lambda time: (xpos(time), bounds(time)[0][2])
    a.envelopes.append(bounds)
    a.envelopes.append(lambda time: ((xpos(time), 0, 0), (r, r, 0.016 if bed else 0.002)))
    a.facts.update(
        restitution=model["restitution"],
        gravity_m_s2=model["gravity"],
        rebound_heights_m=[event["apex_m"] for event in events[:-1]],
        sampled_rebound_heights_m=[event["sampled_apex_m"] for event in events[:-1]],
        settled_s=stop,
        normal_radius_m=h,
    )


def ramp_path(distance, angle, radius=0.16):
    """Arc length along an incline with a tangent circular join to level ground."""
    arc = radius * angle
    if distance >= 0:
        return distance, 0.0, 0.0
    if distance >= -arc:
        theta = -distance / radius
        return -radius * sin(theta), radius * (1 - cos(theta)), theta
    remainder = distance + arc
    return (
        -radius * sin(angle) + remainder * cos(angle),
        radius * (1 - cos(angle)) - remainder * sin(angle),
        angle,
    )


def rail_pose(distance, angle, r, h, round_body):
    """Parameterize by the centre path, not the longer concave rail arc."""
    if round_body:
        x, z, theta = ramp_path(distance, angle, 0.16 - h)
        return x, z + h, theta
    # A sliding flat base bridges the transition on its two lower edges.
    # Locate the second contact by the fixed chord length, not a tangent
    # plane, which would bury both corners in the rail.
    x0, z0, _ = ramp_path(distance - r, angle)
    lo, hi = distance + r, distance + r + 2 * r * (1 / cos(angle) - 1)
    for _ in range(20):
        s = (lo + hi) / 2
        x1, z1, _ = ramp_path(s, angle)
        if math.hypot(x1 - x0, z1 - z0) < 2 * r:
            lo = s
        else:
            hi = s
    theta = math.atan2(z0 - z1, x1 - x0)
    return (x0 + x1) / 2 + h * sin(theta), (z0 + z1) / 2 + h * cos(theta), theta


def contact_span(shape, target, r, h, other_h):
    """Horizontal centre separation and strike height on a common support."""
    if shape in ("sphere", "roller") or target in ("sphere", "roller"):
        # A thin disc presents its rounded top rim below the ball equator.
        low = min(h, other_h)
        if 2 * low < r:
            edge = min(low * 0.15, r * 0.056)
            delta = r - 2 * low + edge
            return r - edge + sqrt((r + edge) ** 2 - delta**2), r - r * delta / (r + edge)
    return 2 * r, min(h, other_h, r)


def strike_offset(span, h, other_h, r):
    """Offset from the first centre to the common tangent on a thin rim."""
    if span >= 2 * r:
        return r
    edge = min(0.15 * min(h, other_h), r * 0.056)
    reach = r * (span - r + edge) / (r + edge)
    return reach if h >= r else span - reach


def skid_distance(fraction, inertia, stop):
    """Distance in units of the transition speed times the full duration."""
    drag = 1 if stop else 0.18
    return (1 + 0.5 * inertia) * fraction + (1 - fraction) * (1 - 0.5 * drag)


def skid_motion(u, fraction, inertia, stop):
    """Distance and rolled arc fractions for frictional spin-up from zero spin.

    For I = inertia*m*r², the translational speed lost to friction is
    inertia times the rim speed gained. Match speeds at the no-slip point.
    """
    a = clamp(fraction, 0.01, 0.99)
    t = min(a, clamp(u))
    spin = 0.5 * t * t / a
    slip = (1 + inertia) * t - inertia * spin
    after = clamp(u - a, 0, 1 - a)
    drag = 1 if stop else 0.18
    roll = after * (1 - 0.5 * drag * after / (1 - a))
    total = skid_distance(a, inertia, stop)
    return (slip + roll) / total, (spin + roll) / total


def runout_scene(a, obj, r, h):
    s = a.s
    sign = a.direction
    angle = 0.285
    length = 0.398
    ramp = 0.206
    t = s["t"]
    start, end = t["start"], t["end"]
    points = [-0.29] + [-0.16 * angle * (1 - i / 24) for i in range(25)]
    verts = []
    faces = []
    for path in points:
        x, z, _ = ramp_path(path, angle)
        for y, level in ((-0.12, z), (0.12, z), (0.12, -0.008), (-0.12, -0.008)):
            verts.append((x, y, level))
        j = len(verts) - 4
        if j:
            for k in range(4):
                nxt = (k + 1) % 4
                faces.append((j - 4 + k, j + k, j + nxt, j - 4 + nxt))
    faces.extend([(0, 1, 2, 3), (j + 3, j + 2, j + 1, j)])
    rail = a.mesh(
        "Ramp", verts, faces, a.mat(s["ramp_mat"], s["ramp_color"], role="ramp"), smooth_faces=False
    )
    rail.rotation_euler.z = pi if sign < 0 else 0
    if s.get("full_frame"):
        x, _, z = verts[0]
        a.envelopes.append(
            lambda time, x=x, z=z: (
                (sign * x / 2, 0, (z - 0.008) / 2),
                (abs(x) / 2, 0.12, (z + 0.008) / 2),
            )
        )
    collision = s["kind"] == "collision"
    finish = 0.065 if collision else length - ramp
    hit = t["hit"] if collision else end
    # From rest, coast and brake. Equal speeds on both sides of the join.
    coast = finish * (1 if collision or not s["rest"] else 2)
    join = start + (hit - start) * 2 * ramp / (2 * ramp + coast)

    wall = collision and s["target"] == "wall"
    incident = finish / (hit - join)
    outgoing = collision_speeds(s, wall, False, incident) if collision else (0, 0)
    travel = end - hit
    for velocity in outgoing:
        if velocity:
            limit = (
                finish - (r if s["shape"] not in ("sphere", "roller") else 0.005)
                if velocity < 0
                else 0.122
            )
            travel = min(travel, 2 * limit / abs(velocity))
    settled = hit + travel if any(outgoing) else hit

    def distance(time):
        u = clamp((time - start) / (join - start))
        v = clamp((time - join) / (hit - join))
        return (
            ramp * (u * u - 1)
            + finish * (v if coast == finish else v * (2 - v))
            + braking(outgoing[0], time - hit, travel)
        )

    def roll(o, time):
        d = distance(time)
        x, z, theta = rail_pose(d, angle, r, h, s["shape"] in ("sphere", "roller"))
        o.location = (sign * x, 0, z)
        o.rotation_euler.y = sign * (
            (d + ramp) / r
            if s["rolling"]
            else theta
            if s["shape"] not in ("sphere", "roller")
            else 0
        )

    a.phase("descent", start, join)
    a.facts["support_transition"] = {
        "time_s": join,
        "point_m": [0.0, 0.0, 0.0],
        "from": rail.name,
        "to": "Worktop",
    }
    a.phase("runout", join, hit)
    a.width = 0.63
    a.center = (0, 0, h + 0.023)
    a.elevation = 17
    if collision:
        a.width = 0.73
        strike = min(h, r)
        point = finish + r
        if wall:
            receiver = a.hero(
                a.box(
                    "Stop",
                    (sign * (finish + r + 0.018), 0, 0.075),
                    (0.036, 0.18, 0.15),
                    a.mat(s["othermat"], s["othercolor"], role="receiver"),
                )
            )

        else:
            receiver, _, height = a.prop(
                s["target"], s["othermat"], s["othercolor"], r, "Receiver", s["target_coin"]
            )

            span, strike = contact_span(s["shape"], s["target"], r, h, height)
            x = finish + span
            point = finish + strike_offset(span, h, height, r)

            def transfer(o, time):
                shift = braking(outgoing[1], time - hit, travel)
                o.location = (sign * (x + shift), 0, height)
                if s["target"] in ("sphere", "roller"):
                    o.rotation_euler.y = sign * shift / r

            a.animate(receiver, transfer, [hit, settled])
        a.contact(hit, obj, receiver, point_m=[sign * point, 0, strike])
        a.phase("reflection" if wall else "transfer", hit, settled)
        a.facts.update(
            approach_speed_m_s=incident, outgoing_velocity_m_s=[sign * v for v in outgoing]
        )
    a.animate(obj, roll, [start, join, hit, settled])

    def center(time):
        x, z, _ = rail_pose(distance(time), angle, r, h, s["shape"] in ("sphere", "roller"))
        return sign * x, z

    a.follow = center
    a.envelopes.append(
        lambda time: ((center(time)[0], 0, center(time)[1]), (r * 1.25, r, max(h, r)))
    )
    if collision:
        if wall:
            a.envelopes.append(
                lambda time: ((sign * (finish + r + 0.018), 0, 0.075), (0.018, 0.09, 0.075))
            )
        else:

            def receiver_center(time):
                return sign * (x + braking(outgoing[1], time - hit, travel))

            a.envelopes.append(lambda time: ((receiver_center(time), 0, height), (r, r, height)))
            a.follow = lambda time: (
                center(time)[0] + receiver_center(time) - sign * x,
                center(time)[1],
            )
    a.phase("rest", settled, END)
    a.facts.update(
        settled_s=settled,
        join_s=join,
        travel_m=ramp + finish,
        ramp_angle_rad=angle,
        rotation_rad=(ramp + finish) / r if s["rolling"] else 0.0,
    )


def braking(speed, elapsed, travel):
    """Integrate a signed velocity with constant deceleration to rest."""
    if not travel:
        return 0.0
    u = clamp(elapsed / travel)
    return speed * travel * u * (1 - u / 2)


def collision_speeds(s, wall, head, speed):
    """Normal impulse in the direction of travel before support friction."""
    restitution = s.get("collision_restitution", 0.82)
    if wall:
        return (-restitution * speed if not s["stop_mover"] else 0.0, 0.0)
    if s["count"] > 2 or (s["stop_mover"] and not head):
        return 0.0, speed
    # Equal density for unspecified masses. A cube of the same width has
    # 6/pi times a sphere's volume. Never create speed to fill a late shot.
    volume = {"cube": 6 / pi, "sphere": 1.0}
    ratio = volume.get(s["target"], 1) / volume.get(s["shape"], 1)
    incoming = -speed if head else 0.0
    impulse = (speed - incoming) * (1 + restitution) / (1 + ratio)
    return speed - ratio * impulse, incoming + impulse


def rigid_scene(a):
    s = a.s
    k = s["kind"]
    t = s["t"]
    start, hit, end = t["start"], t["hit"], t["end"]
    shape = s["shape"]
    sign = a.direction
    slope = (
        sign * 0.178 * (-1 if s.get("uphill") else 1) if s["slope"] and not s.get("runout") else 0.0
    )
    if slope:
        a.floor = -0.164
        ramp = a.box(
            "Inclined rail",
            (0, 0, 0),
            (0.934, 0.257, 0.03),
            a.mat(s["ramp_mat"], s["ramp_color"], role="ramp"),
            0.003,
            offset=(0, 0, -0.015),
        )
        ramp.rotation_euler.y = slope
        if s.get("full_frame"):
            a.envelopes.append(lambda time: ((0, 0, -0.04), (0.47, 0.129, 0.13)))
        for x in (-0.37, 0.37):
            height = 0.164 - 0.028 - x * math.tan(slope)
            a.box(
                "Trestle",
                (x, 0, -0.164 + height / 2),
                (0.035, 0.219, height),
                a.mat("wood", "oak"),
                0.002,
            )
    r = 0.038
    if k == "spin":
        r = 0.034
    obj, _w, h = a.prop(shape, s["mat"], s["color"], r, "Mover", s["coin"])
    a.center = (0, 0, h * 0.93)
    a.width = 0.59
    a.yaw = sign * 8

    def plane(o, x, z, angle=0):
        o.location = (x * cos(slope) + z * sin(slope), 0, z * cos(slope) - x * sin(slope))
        o.rotation_euler.y = slope + angle

    if s.get("runout"):
        runout_scene(a, obj, r, h)
        return
    if k == "spin":
        a.phase("precession", start, end - 0.04)
        a.phase("rest", end - 0.04, END)
        a.width = 0.244
        a.elevation = 19
        a.center = (0, 0, 0.019)

        def precess(o, time):
            u = clamp((time - start) / (end - start - 0.04))
            tilt = 1.32 * (1 - u) ** 0.84 * (1 - 0.22 * sin(pi * u) ** 2)
            phi = tau * (3.2 * u + 6.5 * u**4)
            precession = phi * (0.38 + 0.62 * u)
            from mathutils import Euler

            rot = Euler((0.0, tilt, phi)).to_matrix() @ Euler((0.0, 0.0, -precession)).to_matrix()
            o.rotation_euler = rot.to_euler("XYZ", o.rotation_euler)
            o.location = (
                0.012 * cos(phi) * (1 - u),
                0.012 * sin(phi) * (1 - u),
                r * sin(tilt) + h * 1.05 * cos(tilt),
            )

        a.animate(obj, precess)
        return
    if k == "travel":
        a.width = 0.568
        a.center = (0, 0, h + 0.003)
        a.elevation = 18 if not slope else 22

        skid = s.get("slip_to_roll")
        fraction = clamp((s.get("slip_span") or 0.32 * (end - start)) / (end - start), 0.01, 0.99)
        transition = start + fraction * (end - start)

        def slip_state(time):
            return skid_motion(
                (time - start) / (end - start),
                fraction,
                0.4 if shape == "sphere" else 0.5,
                s["rest"],
            )

        def distance(time):
            if skid:
                return sign * 0.375 * (slip_state(time)[0] - 0.5)
            u = clamp((time - start) / (end - start))
            if s.get("constant"):
                p = u
            elif s.get("rest") and (s.get("from_rest") or slope):
                p = smooth(u)
            elif slope and not s.get("uphill") or s.get("from_rest"):
                p = u * u
            elif s.get("rest") or s.get("uphill"):
                p = u * (2 - u)
            else:
                p = u * (1.74 - 0.74 * u)
            return sign * 0.375 * (p - 0.5)

        def run(o, time):
            x = distance(time)
            arc = sign * 0.375 * slip_state(time)[1] if skid else x - distance(0.0)
            plane(o, x, h, arc / r if s["rolling"] else 0.0)

        def center(time):
            x = distance(time)
            return x * cos(slope) + h * sin(slope), h * cos(slope) - x * sin(slope)

        a.follow = center
        a.envelopes.append(
            lambda time: (
                (center(time)[0], 0, center(time)[1]),
                (
                    r + h * abs(sin(slope)),
                    r * 1.65 if shape == "roller" else r,
                    h + r * abs(sin(slope)),
                ),
            )
        )
        a.animate(obj, run, [start, transition, end] if skid else [start, end])
        if skid:
            a.phase(
                "slide", start, transition, from_x_m=distance(start), to_x_m=distance(transition)
            )
            a.facts["rolling_onset_s"] = transition
        a.phase(
            "roll" if s["rolling"] else "slide",
            transition if skid else start,
            end,
            from_x_m=distance(transition if skid else start),
            to_x_m=distance(end),
        )
        a.phase("rest", end, END)
        arc = 0.375 * (slip_state(end)[1] if skid else 1)
        a.facts.update(travel_m=0.375, rotation_rad=round(arc / r, 5) if s["rolling"] else 0.0)
        return
    if k == "bounce":
        bounce_scene(a, obj, r, h)
        return
    wall = s["target"] == "wall"
    n = s["count"]
    head = s["headon"] and n == 2 and not wall
    if wall:
        n = 2
    spacing = 2 * r
    gap = 0.005 if n > 2 else 0.0
    x0 = -(n - 1) * r - gap * (n - 2) * 0.5
    run = 0.185
    a.width = (spacing * n + gap * (n - 2) + 2 * run) * 1.105
    a.center = (0, 0, 0.05)
    a.elevation = 21
    if wall:
        x0 = 0.101
        run = 0.267
        a.width = 0.56
        support = a.hero(
            a.box(
                "Stop",
                (sign * (x0 + r + 0.022), 0, 0.079),
                (0.044, 0.245, 0.158),
                a.mat(s["othermat"], s["othercolor"], role="receiver"),
                0.003,
            )
        )
        support.rotation_euler.y = slope
        if slope:
            plane(support, sign * (x0 + r + 0.022), 0.079)
    movers = [(obj, h)]
    if not wall:
        for i in range(1, n):
            ob, _, height = a.prop(
                s["target"],
                s["othermat"],
                s["othercolor"],
                r,
                f"Receiver {i}",
                s.get("target_coin", s["coin"]),
            )
            movers.append((ob, height))
    span, strike = (2 * r, h) if wall else contact_span(shape, s["target"], r, h, movers[1][1])
    # Only close a clearance after the previous impulse reaches that body.
    velocity = run / (hit - start) * (2 if slope or s.get("from_rest") else 1)
    skid = s.get("slip_to_roll")
    if skid:
        fraction = clamp((s.get("slip_span") or 0.32 * (hit - start)) / (hit - start), 0.01, 0.99)
        inertia = 0.4 if shape == "sphere" else 0.5
        transition = start + fraction * (hit - start)
        velocity *= 0.82 / skid_distance(fraction, inertia, False)
        a.facts["rolling_onset_s"] = transition

    def skid_state(time):
        return skid_motion((time - start) / (hit - start), fraction, inertia, False)

    delay = min(gap / velocity, (end - hit) / n * 0.45)
    gap = velocity * delay
    times = [hit + i * delay for i in range(n - 1)]
    strain = (
        s.get("squash", 0)
        if shape == "sphere" and s.get("deform") and n == 2 and not slope and span == 2 * r
        else 0.0
    )
    dwell = min(0.16, 0.21 * (end - hit)) if strain else 0.0
    release = hit + dwell
    last = times[-1] + dwell
    outgoing = collision_speeds(s, wall, head, velocity)
    travel = min(end - last, 2 * run / max(abs(v) for v in outgoing)) if any(outgoing) else 0.0

    def compression(i, time):
        if not dwell or i and s["target"] != "sphere":
            return 0.0
        return strain * sin(pi * clamp((time - hit) / dwell))

    def offset(i, time):
        if i == 0 or (head and i == 1):
            factor = -1 if i else 1
            u = clamp((time - start) / (hit - start))
            approach = (
                skid_state(time)[0] if skid else u * u if slope or s.get("from_rest") else u
            ) - 1
            return factor * run * approach + braking(outgoing[i], time - release, travel)
        if i < n - 1:
            return gap * clamp((time - hit - (i - 1) * delay) / delay)
        return braking(outgoing[1], time - last, travel)

    def location(i, time):
        shift = r * compression(i, time) * (1 if not i else -1)
        return sign * (
            x0 + (span + (i - 1) * (gap + spacing) if i else 0) + offset(i, time) + shift
        )

    def rotation(index, time):
        arc = offset(index, time) - offset(index, 0)
        if skid and not index:
            displacement, rolled = skid_state(time)
            arc -= run * (displacement - rolled)
        return sign * arc / r

    def mover(index, height, roll):
        def position(o, time):
            x = location(index, time)
            normal = 1 - compression(index, time)
            up = 1 / sqrt(normal)
            o.scale = (normal, up, up)
            plane(o, x, height * up, rotation(index, time) if roll else 0.0)

        return position

    extras = [start, *times, hit + dwell / 2, release, last + travel]
    if skid:
        extras.append(transition)
    for i, (ob, height) in enumerate(movers):
        roll = s["rolling"] if i == 0 else s["target"] in ("sphere", "roller")
        if roll and strain and (i == 0 or s["target"] == "sphere"):
            root = a.obj("Impact normal")
            ob.parent = root

            def spin(o, time, i=i):
                o.rotation_euler.y = rotation(i, time)

            a.animate(ob, spin, extras)
            ob = root
            roll = False
        a.animate(ob, mover(i, height, roll), extras)

    def body_center(i, time):
        x = location(i, time)
        z = movers[i][1] / sqrt(1 - compression(i, time))
        return (x * cos(slope) + z * sin(slope), 0, z * cos(slope) - x * sin(slope))

    for index, (_, height) in enumerate(movers):
        a.envelopes.append(
            lambda time, i=index, h=height: (
                body_center(i, time),
                (
                    r * 1.2,
                    r * (1.66 if (shape if i == 0 else s["target"]) == "roller" else 1.2),
                    h * 1.23 + r * abs(sin(slope)),
                ),
            )
        )
    if wall:
        a.envelopes.append(
            lambda time: (tuple(support.location), (0.022 + 0.08 * abs(sin(slope)), 0.1225, 0.084))
        )

    def track(time):
        lead = body_center(0, time)
        if wall or head:
            return lead[0], lead[2]
        # Move through the chain as each previously stationary body is struck.
        fraction = clamp((time - hit) / max(0.12, last - hit + 0.12))
        return lead[0] + sign * (offset(n - 1, time) + fraction * (n - 1) * spacing), lead[2]

    a.follow = track
    if skid:
        a.phase("slide", start, transition)
        a.phase("roll", transition, hit)
    else:
        a.phase("approach", start, hit)
    a.phase("compression", hit, release, normal_scale=1 - strain)
    a.phase("reflection" if head or wall else "transfer", release, last + travel)
    a.phase("rest", last + travel, END)
    for i, onset in enumerate(times):
        a.contact(
            onset,
            movers[i][0],
            support if wall else movers[i + 1][0],
            along_plane_m=location(i, onset)
            + sign * (strike_offset(span, h, movers[1][1], r) if not wall and i == 0 else r),
            strike_height_m=strike if i == 0 else movers[i][1],
            peak_s=onset + dwell * 0.5,
        )
    a.facts.update(
        approach_speed_m_s=velocity,
        settled_s=last + travel,
        outgoing_velocity_m_s=[sign * v for v in outgoing],
        contact_span_m=span,
    )
    a.facts["contacts_s"] = [round(v, 5) for v in times]
    if not wall:
        a.facts["max_contact_gap_m"] = max(
            round(abs(abs(location(i, t0) - location(i + 1, t0)) - (spacing if i else span)), 8)
            for i, t0 in enumerate(times)
        )


def water_response(radius, age, strength=1.0, splash=True, free=False):
    """Causal displacement from a single disturbance, before wall reflections."""
    if age <= 0:
        return 0.0
    delta = radius - 0.113 * age
    envelope = exp(-((delta / (0.026 + 0.027 * age)) ** 2))
    # Suppress the far tail of the packet before its fastest components arrive.
    front = smooth((0.23 * age + 0.033 - radius) / 0.028)
    packet = 0.0082 * exp(-0.55 * age) * cos(tau * delta / (0.030 + 0.007 * age)) * envelope * front
    disturbance = 0
    if not free:
        cavity = -0.018 * exp(-(((age - 0.105) / 0.084) ** 2) - (radius / 0.021) ** 2)
        lip = 0.032 * exp(
            -(((age - 0.165) / 0.097) ** 2) - ((radius - 0.013 - 0.09 * age) / 0.006) ** 2
        )
        jet = 0.046 * exp(-(((age - 0.418) / 0.121) ** 2) - (radius / 0.009) ** 1.45)
        disturbance = cavity + (lip + jet if splash else 0.11 * (lip + jet))
    return strength * (packet * smooth(age / 0.125) + disturbance * front * smooth(age / 0.08))


def entry_state(time, start, hit, h, depth, drop):
    """Free fall matched to a drag-limited penetration at the surface."""
    u = clamp((time - start) / (hit - start))
    age = max(0, time - hit)
    approach = 0.104
    speed = 2 * approach / (hit - start)
    travel = depth - 0.002
    penetration = travel * (1 - exp(-speed * age / travel))
    gap = approach * (1 - u * u) - penetration
    stretch = 1 + 0.135 * smooth(u) if drop else 1
    scale = max(0.00005, 1 - smooth(age / 0.105)) if drop else 1
    return gap + h * scale * stretch, scale / sqrt(stretch), scale * stretch


def water_scene(a):
    s = a.s
    timing = s["t"]
    hit = timing["start"] + 0.09 if s["free_wave"] and not timing["hit_explicit"] else timing["hit"]
    strength, splash = s.get("wave_strength", 1), s.get("splash", True)
    start = timing["start"]
    speed = s["speed"]
    a.width = 0.647 if s["bowl"] else 0.401
    a.center = (0, 0, 0.009 if s["free_wave"] or s["view"] == "overhead" else 0.046)
    a.envelopes.append(lambda time: ((0, 0, 0), (0.112, 0.082, 0.021)))
    if s["view"] == "low":
        a.center = (0, 0, 0.052)
        a.elevation = 11
    a.elevation = 36 if s["bowl"] else 32
    a.floor = -0.082
    outer = 0.214 if s["bowl"] else 0.64
    depth = 0.059
    water = a.mat("water", s.get("water_color", "aqua"))
    basin = a.mat(s.get("basin_mat", "ceramic"), s.get("basin_color", "teal"), role="basin")
    ring = a.lathe(
        "Glazed stoneware",
        (0, 0, 0),
        [
            (outer * 0.63, -0.082),
            (outer * 0.68, -0.082),
            (outer * 0.7, -0.076),
            (outer * 0.86, -0.066),
            (outer - 0.009, -0.051),
            (outer + 0.003, -0.018),
            (outer + 0.006, 0.009),
            (outer + 0.005, 0.012),
            (outer + 0.003, 0.013),
            (outer, 0.012),
            (outer - 0.001, 0.008),
            (outer - 0.002, -0.014),
            (outer - 0.014, -0.045),
            (outer - 0.03, -0.055),
            (0.015, -depth),
        ],
        basin,
        n=180,
    )
    ring.data.materials.append(a.mat("ceramic", "cream"))
    for face in ring.data.polygons[180 * 7 : 180 * 9]:
        face.material_index = 1
    ring.data.polygons[-1].use_smooth = False
    nr = 112
    na = 104
    radius = outer - 0.001
    angles = [(cos(tau * i / na), sin(tau * i / na)) for i in range(na)]
    radii = [radius * (i / nr) ** 1.57 for i in range(1, nr + 1)]
    base = [(0, 0, 0)] + [(x * r, y * r, 0.0) for r in radii for x, y in angles]
    base.extend([(x * (outer - 0.03), y * (outer - 0.03), -depth + 0.001) for x, y in angles])
    faces = [(0, i + 1, (i + 1) % na + 1) for i in range(na)]
    for j in range(nr):
        for i in range(na):
            k = 1 + na * j + i
            nxt = 1 + na * j + (i + 1) % na
            faces.append((k, k + na, nxt + na, nxt))
    faces.append(tuple(reversed(range(len(base) - na, len(base)))))
    sheet = a.hero(a.mesh("Capillary waves", base, faces, water))

    def wave(r, time):
        return water_response(r, (time - hit) * speed, strength, splash, s["free_wave"]) * (
            1 - smooth((r / radius - 0.92) / 0.08)
        )

    def frames():
        for f in sorted(
            {1}
            | {i for i in range(1, 97, 2) if (i - 1) / FPS > hit}
            | {96, 1 + hit * FPS}
            | {i for i in range(1, 97) if hit < (i - 1) / FPS < hit + 0.8 / speed}
        ):
            time = (f - 1) / FPS
            age = (time - hit) * speed
            verts = [(0, 0, wave(0, time))]
            for j, r in enumerate(radii):
                amp = wave(r, time)
                irregular = (
                    0.24 * amp * exp(-(((age - 0.17) / 0.18) ** 2)) * smooth(r / 0.016)
                    if splash
                    else 0.0
                )
                for i in range(na):
                    x, y, _ = base[1 + j * na + i]
                    verts.append(
                        (
                            x,
                            y,
                            amp
                            + irregular * (sin(8 * tau * i / na) + 0.41 * cos(13 * tau * i / na)),
                        )
                    )
            yield f, verts + base[-na:]

    morph(a, sheet, frames())
    a.phase("outward waves", hit, END, radial_speed_m_s=0.113 * speed)
    a.facts["radial_speed_m_s"] = 0.113 * speed
    if s["free_wave"]:
        return
    drop = s["shape"] == "drop"
    r = 0.011 if drop else 0.021
    ob, _, h = a.prop(
        s["shape"],
        s["mat"],
        s["color"],
        r,
        "Falling drop" if drop else "Submerging body",
        s["coin"],
    )

    def entry(time):
        return entry_state(time, start, hit, h, depth, drop)

    def fall(o, time):
        z, xy, normal = entry(time)
        o.scale = (xy, xy, normal)
        o.location = (0, 0, z)

    def bounds(time):
        z, xy, normal = entry(time)
        return ((0, 0, z), (r * xy, r * xy, h * normal))

    a.envelopes.append(bounds)
    a.follow = lambda time: (0, max(0, entry(time)[0]))
    a.animate(ob, fall, [start, hit, hit + 0.105])
    a.contact(hit, ob, sheet, point_m=[0, 0, 0])
    a.phase("fall", start, hit)
    a.phase("cavity and jet" if splash else "surface depression", hit, hit + 0.54 / speed)
    a.facts["wave_strength"] = strength
    a.facts["spray_count"] = 11 if splash else 0
    for i in range(a.facts["spray_count"]):
        theta = i * 2.4
        bead = a.ball("Spray", (0, 0, 0), 0.00162 + 0.00094 * sin(17 * i), water, detail=12)

        def arc(o, time, theta=theta, i=i):
            age = (time - hit) * speed
            u = clamp((age - 0.085 - 0.04 * cos(theta)) / (0.385 + 0.089 * sin(theta)))
            r = 0.019 + 0.068 * u * (1 + 0.26 * sin(theta))
            height = (0.043 + 0.021 * cos(i * 18)) * 4 * u * (1 - u) + wave(r, time)
            o.location = (r * cos(theta), r * sin(theta), height)
            k = max(0.00003, min(1.0, u * 9, (1 - u) * 12))
            o.scale = (k, k, 1.28 * k)

        a.animate(bead, arc)
    a.facts["impact_s"] = hit


TILE_HEIGHT = 0.086
TILE_DEPTH = 0.014


def supported_angle(next_angle, pitch):
    """Maximum tilt before two finite rectangles intersect at their fixed pivots.

    In the successor's frame the leading tip meets the rear face. Once the
    lower rear corner crosses the line of pivots, that corner rides the
    predecessor's front face instead. Both solutions agree at the switch.
    """
    gap = pitch * cos(next_angle) - TILE_DEPTH
    if gap >= 0:
        return next_angle + math.asin(gap / TILE_HEIGHT)
    return math.atan2(pitch - TILE_DEPTH * cos(next_angle), TILE_DEPTH * sin(next_angle))


def cascade_schedule(s):
    """Propagate angular impulses, then scale the whole chain to the shot clock."""
    t = s["t"]
    pitch = s.get("tile_pitch", 0.046)
    onset = supported_angle(0, pitch)
    n = s["count"]
    # An effective angular acceleration over the short free tip. Each hit
    # transfers part of the incident angular speed to the next pivot.
    acceleration = 1.0
    velocity = 0.36
    speeds, times = [], [0.0]
    for i in range(n):
        speeds.append(velocity)
        theta = onset if i < n - 1 else pi / 2
        arrival = sqrt(velocity**2 + 2 * acceleration * theta)
        times.append(times[-1] + (arrival - velocity) / acceleration)
        velocity = 0.66 * arrival * cos(onset)
    scale = 0.263 / (times[1] * s["speed"])
    start = t["hit"] if s["shape"] != "tile" else t["start"]
    contact = s["shape"] == "tile" and t["hit_explicit"]
    if contact:
        start = t["hit"]
    anchor = times[1] if contact else 0.0
    fit = (t["end"] - start) / (times[-1] - anchor)
    if t.get("end_explicit"):
        scale = fit
    else:
        scale = min(scale, fit * 0.97)
    if contact:
        scale = min(scale, (start - t["start"]) / anchor)
    # Retiming changes the shared clock, never the contact angles. Interpolate
    # in physical time between requested triggers, fitting the free ends
    # independently so a long tail cannot move an earlier impact.
    schedule = [start + (v - anchor) * scale for v in times]
    conflict = False
    if s.get("tile_times"):
        cues = list(s["tile_times"])
        if s["shape"] != "tile" and t["hit_explicit"]:
            cues.append((0, t["hit"]))
        elif contact:
            cues.append((1, t["hit"]))
        if t["start_explicit"] and s["shape"] == "tile":
            cues.append((0, t["start"]))
        if t["end_explicit"]:
            cues.append((n, t["end"]))
        knots = dict(cues)
        first, last = min(knots), max(knots)
        earliest = t["start"] + (0.08 if s["shape"] != "tile" else 0)
        knots.setdefault(0, max(earliest, knots[first] - times[first] * scale))
        knots.setdefault(n, min(t["end"], knots[last] + (times[n] - times[last]) * scale))
        segments = list(pairwise(sorted(knots)))
        conflict = (
            any(knots[i] != instant for i, instant in cues)
            or knots[0] < earliest
            or knots[n] > t["end"]
            or any(knots[j] <= knots[i] for i, j in segments)
        )
        if not conflict:
            for i, j in segments:
                rate = (knots[j] - knots[i]) / (times[j] - times[i])
                for k in range(i, j):
                    schedule[k] = knots[i] + (times[k] - times[i]) * rate
            schedule[n] = knots[n]
    return {
        "conflict": conflict,
        "clock": times if s.get("tile_times") else None,
        "times": schedule[:-1],
        "settled": schedule[-1],
        "speeds": speeds,
        "scale": scale,
        "pitch": pitch,
        "onset": onset,
    }


def cascade_angles(model, time):
    # Solve from the leading body back so no predecessor can pass through
    # its neighbour, including after the last body meets the floor.
    times = model["times"]
    scale = model["scale"]
    if model.get("clock"):
        clock = model["clock"]
        for i, (left, right) in enumerate(pairwise([*times, model["settled"]])):
            if time <= right:
                time = clock[i] + (clock[i + 1] - clock[i]) * clamp((time - left) / (right - left))
                break
        else:
            time = clock[-1]
        times, scale = clock[:-1], 1.0
    result = [0.0] * len(times)
    bound = pi / 2
    for i in reversed(range(len(times))):
        age = max(0, (time - times[i]) / scale)
        free = age * (model["speeds"][i] + 0.5 * age)
        result[i] = min(free, bound)
        bound = supported_angle(result[i], model["pitch"])
    return result


def cascade_framing(front, left, right, direction, width):
    """Frame the swept row in travel coordinates, including the final flat tile.

    Short rows stay wholly visible. For longer runs slide a bounded section
    with the advancing front. Bias the aim within that section so even a row
    that fits in one shot has visible lateral travel against the worktop.
    """
    span = right - left
    window = min(span, 6 * TILE_HEIGHT)
    first, last = front(0), front(END)
    height = math.hypot(TILE_HEIGHT, TILE_DEPTH)

    def progress(time):
        return clamp((front(time) - first) / (last - first)) if first != last else 0.5

    def middle(u):
        return left + window / 2 + u * (span - window)

    def follow(time):
        u = progress(time)
        return direction * (middle(u) + 0.26 * window * (u - 0.5))

    def bounds(time):
        x = direction * middle(progress(time))
        return ((x, 0, height / 2), (window / 2, width / 2, height / 2))

    return follow, bounds


def domino_scene(a):
    s = a.s
    n = s["count"]
    sign = a.direction
    start = s["t"]["start"]
    striker = s["shape"] != "tile"
    h, d = TILE_HEIGHT, TILE_DEPTH
    width = 0.043
    model = cascade_schedule(s)
    pitch, events = model["pitch"], model["times"]
    trigger, settled = events[0], model["settled"]
    delay = events[1] - trigger
    onset = model["onset"]
    approach = 0.122
    x0 = -((n - 1) * pitch + h - d - (approach + 0.05 if striker else 0)) * 0.5
    a.center = (0, 0, 0.036)
    a.width = max(0.365, (pitch * (n - 1) + h + (0.16 if striker else 0)) * 1.25)
    a.yaw = -sign * 23
    a.elevation = 19
    ink = None
    if not s.get("plain_tiles"):
        ink = a.mat(
            "ceramic",
            "ivory" if s["tilecolor"] in ("black", "charcoal", "navy", "blue") else "charcoal",
        )
    palette = s.get("tile_colors") or [s["tilecolor"]]
    finishes = []
    for i in range(n):
        material, shade, role = member_style(s, i, s["tilemat"], palette[i % len(palette)], "tile")
        finishes.append(a.mat(material, shade, role=role))
    pips = {
        0: [],
        1: [(0, 0)],
        2: [(-1, -1), (1, 1)],
        3: [(-1, -1), (0, 0), (1, 1)],
        4: [(-1, -1), (-1, 1), (1, -1), (1, 1)],
    }
    pips[5] = [*pips[4], (0, 0)]
    pips[6] = [*pips[4], (-1, 0), (1, 0)]
    tiles = []
    for i in range(n):
        ob = a.hero(
            a.box(
                f"Tile {i + 1:02}",
                (sign * (x0 + i * pitch), 0, 0),
                (d, width, h),
                finishes[i],
                0.0004,
                offset=(-sign * d / 2, 0, h / 2),
            )
        )
        tiles.append(ob)
        if ink is None:
            continue
        face = -sign * d
        a.box("Divider", (face, 0, h / 2), (0.00056, width * 0.86, 0.00088), ink, 0.00022, ob)
        for row, amount in enumerate((1 + i % 6, 1 + (i * 5 + 3) % 6)):
            for y, z in pips[amount]:
                mark = a.ball(
                    "Inset",
                    (face, y * 0.0109, h * (0.25 + 0.5 * row) + z * 0.0106),
                    0.00277,
                    ink,
                    ob,
                    detail=10,
                )
                mark.scale.x = 0.091
    # All tiles use the same time samples at every handoff. The evaluated
    # curves share exact contact poses even between integer frames.
    samples = [*events, settled, *[(a + b) / 2 for a, b in pairwise(events)]]
    poses = {}

    def angles(time):
        if time not in poses:
            poses[time] = cascade_angles(model, time)
        return poses[time]

    for i, tile in enumerate(tiles):

        def topple(o, time, i=i):
            o.rotation_euler.y = sign * angles(time)[i]

        a.animate(tile, topple, samples)
    if striker:
        r = 0.025
        ob, _, z = a.prop(s["shape"], s["mat"], s["color"], r, "Starter", s["coin"])

        def push(o, time):
            u = clamp((time - start) / (trigger - start))
            move = approach * (u - 1)
            # Only advance into space actually vacated by the tilting back
            # face. A thin disc, in particular, must stay behind the pivot.
            if s["shape"] == "sphere":
                theta = min(onset, angles(time)[0])
                clearance = (z * sin(theta) - (r + d) * (1 - cos(theta))) / cos(theta)
                move += min(0.8 * clearance, 0.34 * z * smooth((time - trigger) / delay))
            o.location = (sign * (x0 - d - r + move), 0, z)
            if s["rolling"]:
                o.rotation_euler.y = sign * (move + approach) / r

        a.animate(ob, push, [start, *samples])

    def front(time):
        if time < trigger and striker:
            return x0 - approach * (1 - clamp((time - start) / (trigger - start)))
        for i, (before, after) in enumerate(pairwise(events)):
            if time < after:
                return x0 + pitch * (i + clamp((time - before) / (after - before)))
        return x0 + pitch * (n - 1) + h * 0.5 * smooth((time - events[-1]) / (settled - events[-1]))

    if s["move"] == "follow" and not s.get("full_frame"):
        left = x0 - d - (approach + 2 * r if striker else 0)
        right = x0 + (n - 1) * pitch + h
        a.follow, bounds = cascade_framing(front, left, right, sign, width)
        a.envelopes.append(bounds)
    else:
        if s["move"] == "follow":
            a.follow = lambda time: 0.16 * sign * front(time)
        a.envelopes.append(
            lambda time: (
                (0, 0, h / 2),
                (
                    (n - 1) * pitch / 2 + (h + d + (approach + 0.05 if striker else 0)) / 2,
                    max(width / 2, 0.042 if striker else 0),
                    math.hypot(h, d) - h / 2,
                ),
            )
        )
    if striker:
        a.contact(trigger, ob, tiles[0])
        a.phase("approach", start, trigger)
    for i in range(1, n):
        a.contact(
            events[i],
            tiles[i - 1],
            tiles[i],
            tip_angle_rad=onset,
            point_m=[sign * (x0 + i * pitch - d), 0, h * cos(onset)],
        )
    a.phase("cascade", trigger, settled)
    a.phase("rest", settled, END)
    a.contact(settled, tiles[-1], "Worktop", point_m=[sign * (x0 + (n - 1) * pitch + h), 0, 0])
    a.facts["settled_s"] = settled
    a.facts["tile_pitch_m"] = pitch
    a.facts["trigger_s"] = [round(e, 5) for e in events]
    a.facts["first_tip_contact_error_m"] = round(
        abs(h * sin(angles(events[1])[0]) - (pitch - d)), 8
    )


def cradle_scene(a):
    s = a.s
    n = s["count"]
    r = 0.022
    span = (n - 1) * 2 * r
    length = 0.166
    angle = 0.69
    pivot_height = 0.219
    sign = a.direction
    released = s.get("released", 1)
    width = span + 2 * length * sin(angle) + 0.067
    if s.get("swing_target"):
        width = max(width, 0.392)
    a.width = max(0.552, width * 1.28)
    a.center = (0, 0, 0.119)
    a.elevation = 13
    a.yaw = 13
    metal = a.mat(*s.get("arch", ("metal", "chrome")), role="arch")
    base_material = a.mat(*s.get("plinth", ("wood", "walnut")), role="plinth")
    gold = a.mat("metal", "brass")
    line = a.mat("metal", "gray")
    a.box("Plinth", (0, 0, 0.012), (width, 0.167, 0.024), base_material, 0.007)
    a.box("Inlay", (0, 0, 0.008), (width + 0.0005, 0.1675, 0.002), gold, 0.0008)
    for side in (-1, 1):
        y = 0.063 * side
        tube = []
        for i in (-1, 1):
            x = (width * 0.5 - 0.018) * i
            a.cyl("Socket", (x, y, 0.025), 0.009, 0.011, gold)
            if i < 0:
                tube.append((x, y, 0.025))
            for k in range(13):
                ang = (k if i < 0 else 12 - k) * pi / 24
                tube.append(
                    (x - i * 0.02 * (1 - cos(ang)), y, pivot_height - 0.02 + 0.02 * sin(ang))
                )
            if i > 0:
                tube.append((x, y, 0.025))
        a.tube("Arch", tube, 0.0045, metal)
    start = s["t"]["start"]
    hit = s["t"]["hit"]
    end = s["t"]["end"]
    cycles = s.get("cycles", 0)
    impact = s.get("swing_target")
    if cycles and not impact:
        half_period = (end - start) / (2 * cycles)
        if not s["t"].get("hit_explicit"):
            hit = start + half_period / 2
    elif s["t"].get("hit_explicit"):
        half_period = 2 * (hit - start)
    else:
        half_period = 0.94 / s["speed"]
        hit = min(end - 0.12, start + half_period / 2)
    if impact:
        a.width = 0.62
        a.yaw = sign * 5
        z = pivot_height - length
        block, _, bh = a.prop(
            s["target"], s["othermat"], s["othercolor"], r, "Receiver", s["target_coin"]
        )
        base = z - bh
        if base > 0.024:
            a.box(
                "Receiver rail",
                (sign * 0.104, 0, (base + 0.024) / 2),
                (0.172, 0.062, base - 0.024),
                base_material,
                0.001,
            )

        # Tangential speed at the nadir follows from the release arc.
        # Stop on the supported length, never accelerate to fill the rail.
        speed = length * angle * pi / (2 * (hit - start))
        rebound, transfer = collision_speeds(s, False, False, speed)
        travel = min(end - hit, 2 * 0.091 / transfer)
        a.facts.update(
            approach_speed_m_s=speed, receiver_speed_m_s=transfer, settled_s=hit + travel
        )

        def slide(o, time):
            distance = braking(transfer, time - hit, travel)
            o.location = (sign * (2 * r + distance), 0, z)
            if s["target"] == "sphere":
                o.rotation_euler.y = sign * distance / r

        a.animate(block, slide, [hit, hit + travel])
        a.phase("receiver motion", hit, hit + travel)
    a.phase("release", start, hit)
    a.phase("swing", hit, end)
    a.phase("rest", end, END)
    a.facts["half_period_s"] = half_period
    events = [hit + i * half_period for i in range(32) if hit + i * half_period <= end]
    bobs = []

    def angular(i, t):
        if t < hit:
            return (
                -sign * angle * cos(pi * 0.5 * clamp((t - start) / (hit - start)))
                if i < released
                else 0.0
            )
        q = (min(t, end) - hit) / half_period
        envelope = 1 - smooth((t - hit) / max(0.01, end - hit)) if s.get("rest") else 1.0
        if impact:
            return sign * (rebound / speed) * angle * sin(pi * q) * exp(-1.6 * q) * envelope
        if n == 1:
            return sign * angle * sin(pi * q) * exp(-0.077 * q) * envelope
        index = int(q)
        side = 1 if index % 2 == 0 else -1
        moving = i >= n - released if side == 1 else i < released
        if not moving:
            return 0.0
        return sign * angle * side * (0.93 ** (index + 1)) * sin(pi * (q - index)) * envelope

    for i in range(n):
        x = sign * (2 * r * i - span / 2)
        pivot = a.obj(f"Suspension {i + 1}", at=(x, 0, pivot_height))
        material, shade, role = member_style(s, i, s["mat"], s["color"], "mover")
        mat = a.mat(material, shade, True, role=role)
        bob = a.hero(a.ball(f"Pendulum {i + 1}", (0, 0, -length), r, mat, pivot))
        a.cyl("Eye", (0, 0, r), 0.0033, 0.005, gold, bob)
        for side in (-1, 1):
            y = 0.063 * side
            a.tube("Filament", [(0, y, 0), (0, 0, -length + r)], 0.00039, line, pivot)
            a.cyl("Sleeve", (x, y, pivot_height), 0.005, 0.006, gold).rotation_euler.y = pi / 2

        def swing(o, time, i=i):
            o.rotation_euler.y = -angular(i, time)

        bobs.append(bob)
        a.animate(
            pivot,
            swing,
            [
                start,
                end,
                *events,
                *(v + half_period / 2 for v in events if v + half_period / 2 < end),
            ],
        )
    a.facts["crossings_s"] = events
    if impact:
        a.contact(hit, bobs[0], block, point_m=[sign * r, 0, z])
    elif n > 1:
        for i, v in enumerate(events):
            one, two = (released - 1, released) if i % 2 == 0 else (n - released, n - released - 1)
            a.contact(
                v,
                bobs[one],
                bobs[two],
                point_m=[sign * ((one + two) * r - span / 2), 0, pivot_height - length],
            )
    a.follow = lambda t: length * (sin(angular(0, t)) + (sin(angular(n - 1, t)) if n > 1 else 0))
    a.envelopes.append(
        lambda t: ((0, 0, pivot_height / 2), (width / 2, 0.084, pivot_height / 2 + 0.006))
    )
    a.facts["contacts_s"] = [round(u, 5) for u in events] if n > 1 else [hit] if impact else []
    a.facts["suspension_m"] = length
    a.facts["released"] = released
