"""Small-scale interaction cinematography. All lengths in metres, all times in seconds."""

import math
import os
import re
from math import cos, exp, pi, sin, sqrt, tau

FPS = 24
END = 95 / FPS
COLORS = {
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
    "metal": r"metals?|metallic|stainless|steel|iron|chrome|chromed|alumini?um|brass|bronze|copper|gold|silver|titanium",
    "wood": r"wood(?:en)?|timber|oak|walnut|maple|birch|pine|bamboo|hardwood|parquet|butcher block",
    "glass": r"glass|crystal|transparent|translucent|clear",
    "stone": r"granite|concrete|slate|stone|cement|rock|basalt|terrazzo",
    "rubber": r"rubber(?:y|ized)?|silicone|latex|elastic",
    "felt": r"felt|baize|velvet|suede",
    "ceramic": r"ceramic|porcelain|china|enamel|glazed|tile[ds]?",
    "plastic": r"plastic|resin|acrylic",
}
SHAPE = {
    "sphere": r"ball bearings?|balls?|spheres?|bearings?|marbles?|orbs?|beads?|billiards?",
    "cube": r"cubes?|blocks?|boxes|box|bricks?|cuboids?|dice|die|weights?",
    "roller": r"rollers?|rolling pins?",
    "cylinder": r"cylinders?|rods?|pistons?|plungers?|stamps?|dowels?|tampers?|pucks?|dis[ck]s?|penn(?:y|ies)|coins?|washers?",
    "pebble": r"pebbles?|stones?|rocks?",
    "drop": r"droplets?|raindrops?|drops?",
}
SOFT = r"(?:memory |viscoelastic |soft )?foam|sponge[s]?|cushions?|pillows?|mattress|putty|dough|clay|sand|gel(?:atin)?|rubber (?:pad|mat|sheet)|silicone (?:pad|mat|sheet)|soft (?:pad|mat|surface|slab)"
WET = r"water|pond|puddle|liquid|pool|lake|ripple\w*|rain(?:drop)?s?"
ACT = r"(?:roll|slid|glid|bounc|drop|fall|land|rais|lift|descend|mov|push|pull|releas|indent|dent|press|squash|squeez|sink|sank|compress|deform|recover|rebound|resil|restor|settle|collid|knock|impact|contact|hit|tap|strik|struck|smash|crash|bang|slam|smack|transfer|swing|wobbl|spin|spun|toppl|tip|tumb|rocking|ripple|splash|drip|skip|skim|bump|depress|run|flatten|displac|bounc|oscillat|leav|spring|dimpl|plung|dip|return|toss|throw|launch)\w*"
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()  # noqa: SIM905 - Keep the ordered vocabulary intact.
NUMBER = r"(?:\d*\.?\d+|" + "|".join(NUMBERS) + r"|half(?: a)?)"
UNIT = r"(?:seconds?|secs?|s|frames?)"


def has(p, s):
    return re.search(r"\b(?:" + p + r")\b", s)


def number(n):
    if n.startswith("half"):
        return 0.5
    return float(NUMBERS.index(n)) if n in NUMBERS else float(n)


def clamp(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))


def timing(s, kind):
    defaults = {
        "pad": 0.68,
        "water": 0.94,
        "cradle": 0.95,
        "domino": 0.54,
        "collision": 1.4,
        "bounce": 0.85,
    }
    t = {"hit": defaults.get(kind, 0.0), "start": 0.0, "end": END}
    for m in re.finditer(
        r"\b(?:(at|by|after|for|over|from)\s+(?:about |the )?)?(?:frame\s+("
        + NUMBER
        + r")|("
        + NUMBER
        + r")\s*("
        + UNIT
        + r"))\b",
        s,
    ):
        op, frame, n, u = m.groups()
        v = number(frame or n)
        if frame or u.startswith("frame"):
            v = (v - int(op not in ("for", "over"))) / FPS
        before = s[max(0, m.start() - 45) : m.start()]
        verbs = re.findall(
            r"\b(?:hold|rest|stay|wait|paus|linger|lift|releas|remov|withdraw|leav|rais|pull|recover|return|stop|end|settle|hit|land|impact|contact|collid|strik|compress|press|drop|start|begin|roll|slid|bounc|fall)\w*",
            before,
        )
        verb = verbs[-1] if verbs else ""
        after = s[m.end() : m.end() + 28]
        if op in ("for", "over") or (not op and not frame):
            if re.match("hold|stay|paus|rest|linger", verb) or has("hold|pause", after):
                t["hold"] = v
            elif verb.startswith(("recover", "return")):
                t["recover"] = v
            elif verb.startswith(("wait", "start")):
                t["start"] = v
            elif verb.startswith(("press", "compress")):
                t["hit"] = v
            elif op or frame:
                t["end"] = v
            continue
        if not verb or before.rstrip().endswith((",", ".")):
            verb = next(
                iter(
                    re.findall(
                        r"\b(?:lift|releas|remov|withdraw|stop|start|drop|begin|roll|slid|settle|hit|land|impact)\w*",
                        after,
                    )
                ),
                verb,
            )
        k = "hit"
        if verb.startswith(("lift", "releas", "remov", "withdraw", "leav", "rais", "pull")) or (
            op == "after" and kind == "pad"
        ):
            k = "release"
        elif verb.startswith(("stop", "end", "settle", "recover", "return")) or (
            kind in ("travel", "spin") and op == "by"
        ):
            k = "end"
        elif verb.startswith(("start", "begin", "roll", "slid", "drop", "fall")) or op == "from":
            k = "start"
        t[k] = clamp(v, 0, END)
    t["start"] = min(t["start"], END - 0.4)
    t["end"] = clamp(t["end"], t["start"] + 0.35, END)
    t["hit"] = clamp(t["hit"], t["start"] + 0.16, t["end"] - 0.12)
    t.setdefault("release", t["hit"] + t.get("hold", 0.65 if kind == "pad" else 0))
    return t


def label(table, s, default):
    matches = [
        (m.start(), k) for k, v in table.items() for m in re.finditer(r"\b(?:" + v + r")\b", s)
    ]
    return max(matches)[1] if matches else default


def color(s, default):
    return label({k: k for k in COLORS}, s, default)


def plan(text: str):
    """Recognise coupled motions with at least one identifiable participant."""
    s = re.sub(r"\s+", " ", re.sub(r"[-_/\u2013\u2014]", " ", text.lower())).strip()
    if not s or has(
        r"stack|stacked|tower|juggle|juggling|orbiting planets|still life|balloon|crystal ball on|person|people|man|woman|child|dog|cat|car|vehicle|robot|character|basketball|soccer|baseball|football|golf|planet|explosion|ocean|pour\w*|faucet|syrup|milk|coffee|lava|shatter\w*|breaks|melts?|fire|smoke|snowball|city|bowling|ping pong game|pool table game|bouncing castle|dance\w*",
        s,
    ):
        return None
    s_motion = re.sub(
        r"\b(?:camera|lens|viewpoint) (?:slowly |gently )?(?:roll|glid|slid|mov|fall|drop|swing)\w*",
        "",
        s,
    )
    pad = has(SOFT, s)
    wet = has(WET, re.sub(r"\bpool (?:balls?|table)\b", "", s))
    cradle = has(r"newton(?:'s|\u2019s|s)? cradle|cradle|pendulums?", s)
    dom = has(r"domino(?:es|s)?", s)
    action = has(ACT, s_motion)
    if not action and not (
        (cradle and "newton" in s) or (dom and has("cascade|chain reaction", s))
    ):
        return None
    props = []
    for k, pat in SHAPE.items():
        for m in re.finditer(r"\b(?:" + pat + r")\b", s):
            tail = s[m.end() :]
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
    if cradle and ("newton" in s or (not pad and not wet and not dom)):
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
        r"collid\w*|collision\w*|knock\w*|hits?|strik\w*|bump\w*|crash\w*|smash\w*|transfer\w*|into|against|ricochet\w*",
        s,
    ) and (
        len(props) > 1
        or has(r"another|each other|wall|two|pair|second|2|together|line of|row of", s)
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
    elif has(r"bounc\w*|fall\w*|drop\w*|land\w*|rebound\w*|thrown|toss\w*|jump\w*", s):
        kind = "bounce"
    elif has(r"roll\w*|slid\w*|glid\w*|skid\w*", s):
        kind = "travel"
    else:
        return None
    misses = []
    if has(r"finger\w*|thumb|hands?|fist|palm|foot|feet|boot\w*|shoe\w*|human|handheld", s):
        if "handheld" not in s and not props:
            return None
        misses.append("human anatomy or handheld operation")
    if has(
        "stairs|steps|loop|curved|spiral|zigzag|circle|arc|tracks|curve|pathway|leaves the edge|off the edge",
        s,
    ):
        misses.append("complex path or edge transition")
    if has(
        r"text|logo|letter\w*|engraved|numbered|printed|patterned|striped|stripe|checker\w*|label\w*",
        s,
    ):
        misses.append("specific markings")
    if has("dice|die", s):
        misses.append("die markings and tumbling")
    if has(
        r"debris|crumb\w*|cracks?|dust|fragment\w*|grains|particles|spray|bubbles|mist|splatter|drips|wet trail",
        s,
    ):
        misses.append("fine particle or fluid detail")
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
    i, j, shape, noun = props[0]
    if kind == "cradle":
        shape = "sphere"
    if kind == "domino" and not j:
        shape = "tile"
    coin = noun in ("coin", "penny", "disc", "disk", "puck", "washer")
    if shape == "cylinder" and not coin and has(r"roll\w*", s):
        shape = "roller"
    if shape == "cube" and has(r"roll\w*|tumb\w*", s) and not has("slide|sliding|slides", s):
        return None
    basic = {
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
    if "tennis ball" in s:
        mat = "felt"
    if noun in ("marble", "marbles") and has("opaque", s):
        mat = "stone"
    if noun == "brick":
        mat = "stone"
    prefix = s[max(0, i - 42) : i]
    if kind == "cradle":
        prefix = s[:i] if j else s
    if shape == "tile":
        prefix = s[max(0, dom.start() - 32) : dom.start()]
    if pad and pad.start() < i:
        prefix = s[pad.end() : i]
    prefix = re.split(r",|\b(?:on|and|with|by|a|an|the|then|from|under|as)\b", prefix)[-1]
    mat = label(FINISH, prefix, mat) if shape != "drop" else "water"
    defaults = {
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
    col = color(prefix, "black" if noun == "puck" else defaults[mat])
    if kind == "cradle" and mat == "metal":
        col = color(prefix, "chrome")
    base_pat = r"(?:table\w*|counter\w*|bench|floor|ground|surface|desk|track|board|shelf|ramp|incline|plane|platform|plinth|slab|base|stage|backdrop)"
    surfaces = list(re.finditer(r"\b" + base_pat + r"\b", s))
    base = ""
    bare_support = re.split(r"\b(?:on|across|onto|over|along|down|off)\b", s[j:])
    if len(bare_support) > 1:
        base = bare_support[-1].split(",")[0].split(".")[0]
    if surfaces:
        b = surfaces[-1].start()
        base = re.split(
            r",|\b(?:on|over|across|onto|a|the|down|along|off|against|and|of|from)\b",
            s[max(0, b - 35) : b],
        )[-1]
    if kind == "pad" and pad and (pad[0] in base or (surfaces and abs(pad.end() - b) < 5)):
        base = ""
    table = label(FINISH, base, "stone" if has("marble", base) else "wood")
    if "marble" in base:
        table = "stone"
    elif "pool table" in s or "billiard table" in s:
        table = "felt"
    table_color = color(
        base, "walnut" if table == "wood" else ("charcoal" if table == "stone" else defaults[table])
    )
    field = pad or dom
    context = (
        re.split(
            r",|\b(?:a|the|on|onto|into|and|over|of|against|across)\b",
            s[max(0, field.start() - 35) : field.start()],
        )[-1]
        if field
        else ""
    )
    substrate = pad[0] if pad else ""
    soft = "foam"
    if has("pillow|mattress|cushion|pillows|cushions", substrate):
        soft = "fabric"
    elif has("sand|clay|putty|dough", substrate):
        soft = "clay"
    elif has("rubber|silicone|gel|gelatin", substrate):
        soft = "rubber"
    padcolor = color(
        context,
        {
            "clay": "tan",
            "fabric": "cream",
            "rubber": "teal",
            "foam": "yellow" if "sponge" in substrate else "peach",
        }[soft],
    )
    pair = props[1] if len(props) > 1 else props[0]
    more = (
        s[j : pair[0]]
        if len(props) > 1
        else re.split(r"\b(?:on|across|over|along|down)\b", s[j:])[0]
    )
    more = re.split(r"\b(?:against|into|hits?|another|second|and|with|strikes?|to|a)\b", more)[-1]
    target = pair[2] if len(props) > 1 else shape
    if has("wall|barrier", s) and kind == "collision":
        target = "wall"
    othermat = label(FINISH, more, mat if target == shape else basic.get(target, "stone"))
    othercolor = color(more, col if target == shape else defaults[othermat])
    pair_colors = re.findall(
        r"\b(" + "|".join(COLORS) + r")\b",
        s[:j] if len(props) > 1 else re.split(r"\b(?:on|across|over)\b", s)[0],
    )
    if kind == "collision" and len(props) == 1 and len(pair_colors) >= 2:
        col, othercolor = pair_colors[:2]
    count = {"domino": 10, "cradle": 5, "collision": 2}.get(kind, 1)
    plural = (
        r"(?:domino(?:es|s)|tiles|pieces)"
        if dom
        else r"(?:balls|marbles|spheres|bearings|blocks|pendulums|beads|orbs|cubes)"
    )
    many = has("(" + NUMBER + r")\s+(?:[a-z]+ ){0,4}" + plural, s)
    if many:
        count = int(number(many[1]))
    if kind == "cradle" and "pendulum" in s and not many and not has("newton|cradle", s):
        count = 1
    if kind == "collision" and not many and has("row|line|chain", s):
        count = 5
    if count > 1 and kind not in ("cradle", "domino", "collision"):
        misses.append("additional moving objects")
        count = 1
    if count > 20 or (kind == "collision" and target == "wall"):
        count = 2 if target == "wall" else 20
        if target != "wall":
            misses.append("count above twenty")
    count = max(count, 2 if kind in ("collision", "domino") else 1)
    rolling = shape in ("roller", "sphere", "pebble") and not has(r"slid\w*|glid\w*|skid\w*", s)
    transit = kind == "pad" and bool(has(r"rolls?|rolling|slid\w*|glid\w*|across|drag\w*", s))
    if transit and "rolling pin" in s and not has(r"across|rolls?|moves|back and forth", s):
        transit = False
    stay = bool(
        has(
            r"remains?|stays?|rests?|comes to rest|settles?|sits?|no rebound|does not bounce|without bouncing",
            s,
        )
        and not has(r"lift\w*|remov\w*|releas\w*|withdraw\w*|pull\w*|bounc\w* back|recov\w*", s)
    )
    t = timing(s, kind)
    if (
        kind == "pad"
        and has(r"(?:drops?|dropped|falls?|lands?) (?:on|onto|into)", s)
        and not has(
            r"lift\w*|remov\w*|releas\w*|recover\w*|bounce\w*|withdraw\w*|rais\w*|pull\w*", s
        )
    ):
        stay = True
    if kind == "pad" and (has("no recovery|permanent dent|permanent impression", s)):
        soft = "clay"
    bounces = has(
        r"(?:bounc\w*|rebound\w*) (once|twice|thrice|"
        + NUMBER
        + r")|("
        + NUMBER
        + r") (?:times|bounces|rebounds)",
        s,
    )
    nb = 0 if stay and has(r"without bouncing|no rebound|does not bounce", s) else 3
    if bounces:
        amount = bounces[1] or bounces[2]
        nb = (
            ["zero", "once", "twice", "thrice"].index(amount)
            if amount in ("once", "twice", "thrice")
            else int(number(amount))
        )
        if nb > 6:
            misses.append("more than six rebounds")
            nb = 6
    extent = has(r"ramp|incline\w*|slope\w*|tilted", s)
    slope = bool(extent and kind in ("travel", "collision"))
    if extent and not slope:
        misses.append("inclined support")
    view = (
        "overhead"
        if has(r"overhead|bird.s eye|top down|from above|straight down", s)
        else (
            "low"
            if has(r"low angle|table level|eye level|side view|ground level|profile", s)
            else "three-quarter"
        )
    )
    move = "locked"
    for k, p in (
        ("in", r"dolly in|push\w* in|moves? closer|zoom\w* in|dollies in|push in"),
        ("out", r"pull\w* back|zoom\w* out|dolly out"),
        ("orbit", r"orbit\w*|arc\w* around|circles? around"),
        ("follow", r"track\w*|follow\w*|pan\w*"),
    ):
        if has(p, s):
            move = k
    if has("static|fixed|locked|stationary camera", s):
        move = "locked"
    reverse = bool(
        has(
            "right to (?:the )?left|leftward[s]?|towards? (?:the )?left|from (?:the )?right|rolls left|slides left",
            s,
        )
    )
    if kind == "travel" and has(r"off the|leaps?|falls?|bounces?", s):
        misses.append("transition into flight")
    if kind == "bounce" and has(r"rolls?|rolling|slid\w*", s):
        misses.append("separate rolling or sliding phase")
    if kind == "water" and has(r"skip\w*|skim\w*|float\w*|bounc\w*", s):
        misses.append("water skips or buoyancy")
    if kind == "pad" and has(r"bounces?|bouncing|rebound\w*", s) and not has(r"bounc\w* back", s):
        misses.append("ballistic rebound after compression")
    if kind == "pad" and has(r"tears?|splits?|squirt\w*|extrud\w*", s):
        misses.append("tearing or extrusion")
    if kind == "collision" and has(
        "scatter|scatters|angles|perpendicular|right angle|deflects|sideways", s
    ):
        misses.append("off-axis scattering")
    if kind == "pad" and not transit and t["release"] >= END:
        stay = True
    if has("centimeters?|millimeters?|metres?|cm|mm|inches|kilograms?|kg", s):
        misses.append("exact physical dimensions or mass")
    if kind == "pad":
        subject = shape + " on " + substrate
        req = [
            col + " " + mat + " " + shape,
            padcolor + " " + substrate,
            "moving depression" if transit else "compression beneath load",
        ]
        if not stay and not transit:
            req.append("load lifts")
        if (soft != "clay" or has(r"recover\w*|return\w*|viscoelastic", s)) and (
            transit or not stay
        ):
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
        if "two balls" in s and "end" in s:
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
        if kind == "bounce" and nb:
            req.append("rebound")
        if slope:
            req.append("incline")
    if kind == "bounce" and has(r"flatten\w*|squash\w*|squeez\w*", s) and shape != "sphere":
        misses.append("non-spherical squash")
    if (
        kind == "bounce"
        and shape == "sphere"
        and mat != "rubber"
        and has(r"squash\w*|flatten\w*", s)
    ):
        misses.append("deformation of a rigid ball")
    if has(r"tennis|billiard|cue ball|pool ball|ping pong", s):
        misses.append("sports ball details")
    if kind != "pad" and has(r"dent\w*|indent\w*|compress\w*|recover\w*", s):
        misses.append("substrate deformation")
    if has("back and forth|reverses|looping|returns to the start|repeats", s) and kind != "cradle":
        misses.append("repeated motion")
    generic = (
        noun in ("ball", "balls", "cube", "block", "sphere")
        and not has("|".join(FINISH.values()), s)
        and not has("|".join(COLORS), s)
    )
    score = 50 if (generic and kind in ("travel", "bounce")) or (kind == "water" and not j) else 83
    return {
        "subject": subject,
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
        "reverse": reverse,
        "move": move,
        "view": view,
        "slope": slope,
        "transit": transit,
        "stay": stay,
        "soft": soft,
        "padcolor": padcolor,
        "tilecolor": color(context, "ivory"),
        "tilemat": label(FINISH, context, "ceramic"),
        "bounces": nb,
        "headon": bool(
            has("towards? each other|opposite directions|head on|meet in the middle", s)
        ),
        "oblique": bool(
            has(r"across|forward|diagonal\w*|travels?|to (?:the )?(?:left|right)|roll\w*", s)
        ),
        "free_wave": kind == "water" and not j,
        "bowl": bool(has("bowl|dish|basin|tray", s)),
        "firm": bool(has(r"hard|rigid|solid|stiff", s)),
        "large_dent": bool(has(r"deep\w*|heavy|squash\w*|strong\w*", s)),
        "dark": bool(has("black background|dark|moody|dramatic|black backdrop|low key", s)),
        "warm": bool(has(r"warm|golden hour|sun\w*|amber light", s)),
        "cool": bool(has("cool|cold|blue light", s)),
        "glossy": bool(has(r"shiny|polished|glossy|mirror\w*", s)),
        "matte": bool(has("matte|dull", s)),
        "focus": bool(has("macro|shallow|depth of field|bokeh|close up", s)),
        "permanent": soft == "clay" and not has(r"recover\w*|return\w*|viscoelastic", s),
    }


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
    if spec["permanent"] or (spec["stay"] and not spec["transit"]):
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
        self.floor = 0.0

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

    def mat(self, kind, col, hero=False):
        token = kind, col, hero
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
        }.get(kind, 0.45)
        if hero and self.s["glossy"]:
            rough = min(0.135, rough)
        if hero and self.s["matte"]:
            rough = max(rough, 0.58)
        p.inputs["Roughness"].default_value = rough
        if kind == "metal":
            p.inputs["Metallic"].default_value = 1
            if col == "chrome" or self.s["glossy"]:
                rough = 0.088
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
        if kind in ("plastic", "wood", "ceramic"):
            p.inputs["Coat Weight"].default_value = 0.23
            p.inputs["Coat Roughness"].default_value = rough * 0.82
        if kind in ("fabric", "foam", "felt"):
            p.inputs["Sheen Weight"].default_value = 0.24 if kind == "foam" else 0.55
            p.inputs["Sheen Tint"].default_value = base
        tc = node("TexCoord", -1450, 230)
        mapping = node("VectorMath", -1240, 250)
        mapping.operation = "MULTIPLY"
        mapping.inputs[1].default_value = (1.0, 1.0, 1.0) if kind != "wood" else (1.9, 25.0, 24.0)
        wire(tc, "Object", mapping, 0)
        noise = node("TexNoise", -990, 300)
        noise.inputs["Scale"].default_value = {
            "wood": 4.5,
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
        roughness.inputs["To Min"].default_value = max(0.02, rough - 0.095)
        roughness.inputs["To Max"].default_value = rough + 0.095
        wire(noise, 0, roughness, 0)
        wire(roughness, 0, p, "Roughness")
        bump = node("Bump", 45, -170)
        bump.inputs["Strength"].default_value = {
            "fabric": 0.44,
            "foam": 0.62,
            "metal": 0.09,
            "felt": 0.52,
            "clay": 0.33,
        }.get(kind, 0.21)
        bump.inputs["Distance"].default_value = {
            "foam": 0.0017,
            "fabric": 0.00072,
            "metal": 0.000042,
            "rubber": 0.0002,
            "stone": 0.00058,
        }.get(kind, 0.00025)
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

    def prop(self, shape, mat, col, r, name="Impactor", coin=False):
        m = self.mat(mat, col, True)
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
                self.mat(s["table"], s["table_color"]),
                0.004,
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
                (i * w * 1.6, 0.23 * w, 0.66 * w),
                (w * 0.005, w * 1.2, w * 1.34),
                self.mat("felt", "black"),
                0,
            )
            card.visible_camera = False
            card.visible_shadow = False
        lens = self.b.data.cameras.new("Close focus")
        lens.lens = 59
        lens.clip_start = 0.003
        lens.clip_end = 50
        lens.dof.use_dof = True
        lens.dof.aperture_fstop = (9.5 if s["focus"] else 17.0) * max(1, 0.54 / w)
        lens.dof.aperture_blades = 9
        cam = self.obj("Camera", lens)
        self.scene.camera = cam
        pitch = math.radians({"overhead": 89.95, "low": 10}.get(s["view"], self.elevation))

        def aim(o, t):
            u = smooth(t / END)
            yaw = math.radians(self.yaw + (u - 0.5) * 39 if s["move"] == "orbit" else self.yaw)
            center = c.copy()
            if s["move"] == "follow" and self.follow:
                center.x += self.follow(t) * 0.64
            dist = (
                w
                * lens.lens
                / 36
                * {"in": 1.19 - 0.24 * u, "out": 0.96 + 0.23 * u, "follow": 0.79}.get(
                    s["move"], 1.0
                )
            )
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
    release = max(hit, t["release"]) if not traverse else end - 0.56
    if s["stay"]:
        release = END + 1
    if traverse:
        hit = min(hit, start + 0.38 * (end - start))
        release = max(hit, release)
    run = wide - r * 1.95

    def load(time):
        u = smooth((time - start) / (hit - start))
        out = smooth((time - release) / 0.49)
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

    a.animate(prop, motion, [hit, release])
    a.follow = lambda time: load(time)[0]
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
    foam = a.hero(a.mesh("Compliant pad", points, faces, a.mat(s["soft"], s["padcolor"])))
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
        frames = set(range(1, 97, 2)) | {96}
        frames.update(
            k
            for k in range(1, 97)
            if start < (k - 1) / FPS < hit or release < (k - 1) / FPS < release + 0.49
        )
        frames.update(
            round(v * FPS + 1, 4) for v in (start, hit, release, release + 0.49) if 0 < v < END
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


def build(spec: dict, asset: str, resources: str):
    """Populate the current empty file. Rendering, output and persistence belong to the caller."""
    import bpy

    a = Stage(bpy, spec, asset, resources)
    kind = spec["kind"]
    if kind == "pad":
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


def rigid_scene(a):
    s = a.s
    k = s["kind"]
    t = s["t"]
    start, hit, end = t["start"], t["hit"], t["end"]
    shape = s["shape"]
    sign = a.direction
    slope = sign * 0.178 if s["slope"] else 0.0
    if slope:
        a.floor = -0.164
        ramp = a.box(
            "Inclined rail",
            (0, 0, 0),
            (0.934, 0.257, 0.03),
            a.mat(s["table"], s["table_color"]),
            0.003,
            offset=(0, 0, -0.015),
        )
        ramp.rotation_euler.y = slope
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

    if k == "spin":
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

        def distance(time):
            u = clamp((time - start) / (end - start))
            p = 0.28 * u + 0.72 * u * u if slope else u * (1.74 - 0.74 * u)
            return sign * 0.375 * (p - 0.5)

        def run(o, time):
            x = distance(time)
            plane(o, x, h, (x - distance(0.0)) / r if s["rolling"] else 0.0)

        a.follow = distance
        a.animate(obj, run)
        a.facts.update(travel_m=0.375, rotation_rad=round(0.375 / r, 5) if s["rolling"] else 0.0)
        return
    if k == "bounce":
        n = s["bounces"]
        restitution = {
            "rubber": 0.69,
            "plastic": 0.63,
            "glass": 0.59,
            "metal": 0.48,
            "wood": 0.48,
            "stone": 0.32,
        }.get(s["mat"], 0.5)
        height = 0.184
        elastic = s["mat"] == "rubber" and shape == "sphere"
        squash = 0.185 if elastic else 0
        a.width = 0.615
        a.elevation = 15.0
        a.center = (0, 0, 0.119)
        duration = hit - start
        contact = 0.092 if elastic else 0.025
        weight = sum(restitution**j for j in range(1, n + 1))
        unit = min(duration * 2, max(0.0, (end - hit - (n + 1) * contact) / max(0.001, weight)))
        if unit <= 0:
            contact = 0.018
            unit = max(0.001, (end - hit - (n + 1) * contact) / max(0.001, weight))
        events = []
        cursor = hit
        for i in range(n + 1):
            hold = contact * max(0.49, restitution**i)
            span = unit * restitution ** (i + 1) if i < n else 0.0
            events.append((cursor, cursor + hold, cursor + hold + span, i))
            cursor += hold + span

        def state(time):
            if time < hit:
                return height * (1 - clamp((time - start) / duration) ** 2), 1.0
            for begin, leave, land, i in events:
                if time < leave:
                    f = clamp((time - begin) / (leave - begin))
                    return 0, 1 - squash * restitution**i * sin(pi * f)
                if time < land:
                    p = (time - leave) / (land - leave)
                    return 4 * height * restitution ** (2 * i + 2) * p * (1 - p), 1.0
            return 0.0, 1.0

        def xpos(time):
            if not s["oblique"]:
                return 0.0
            u = clamp((time - start) / (end - start))
            return 0.35 * sign * (u * (1.38 - 0.38 * u) - 0.5)

        def bounce(o, time):
            gap, z = state(time)
            o.scale = (1 / sqrt(z), 1 / sqrt(z), z)
            x = xpos(time)
            plane(
                o,
                x,
                h * z + gap,
                (x - xpos(0.0)) / r if s["rolling"] and z == 1 and not elastic else 0.0,
            )

        a.follow = xpos
        extra = [
            v for b, leave, f, _ in events for v in (b, (b + leave) / 2, leave, (leave + f) / 2, f)
        ]
        a.animate(obj, bounce, extra)
        a.facts["contacts_s"] = [round(b, 5) for b, _, _, _ in events]
        a.facts["restitution"] = restitution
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
                a.mat(s["othermat"], s["othercolor"]),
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
                s["target"], s["othermat"], s["othercolor"], r, f"Receiver {i}", s["coin"]
            )
            movers.append((ob, height))
    # Adjacent equal widths. Each transfer starts only upon closing its clearance.
    velocity = run / (hit - start) * (1.8 if slope else 1.0)
    delay = min(gap / max(velocity * 0.86, 0.01), (end - hit) / n * 0.45)
    last = hit + max(0, n - 2) * delay
    travel = min(end - last, 1.82 * run / max(0.01, velocity))

    def offset(i, time):
        if i == 0 or (head and i == 1):
            factor = -1 if i else 1
            u = clamp((time - start) / (hit - start))
            approach = (u**1.8 if slope else u) - 1
            recoil = (
                0.83
                if head or wall
                else (0.22 if shape == "sphere" and s["target"] == "cube" else 0.04)
            )
            v = clamp((time - hit) / travel)
            return factor * run * (approach - recoil * v * (2 - v))
        if i < n - 1:
            return gap * clamp((time - hit - (i - 1) * delay) / delay)
        v = clamp((time - last) / travel)
        return 0.91 * run * v * (2 - v)

    def location(i, time):
        return sign * (x0 + i * spacing + max(0, i - 1) * gap + offset(i, time))

    times = [hit + i * delay for i in range(n - 1)]

    def mover(index, height):
        roll = s["rolling"] if index == 0 else s["target"] in ("sphere", "roller")

        def position(o, time):
            x = location(index, time)
            plane(o, x, height, (x - location(index, 0)) / r if roll else 0.0)

        return position

    for i, (ob, height) in enumerate(movers):
        a.animate(ob, mover(i, height), times)
    a.follow = lambda time: (
        location(0, time)
        if time < hit or wall
        else location(n - 1, time) - sign * (n - 1) * spacing
    )
    a.facts["contacts_s"] = [round(v, 5) for v in times]
    if not wall:
        a.facts["max_contact_gap_m"] = max(
            round(abs(abs(location(i, t0) - location(i + 1, t0)) - spacing), 8)
            for i, t0 in enumerate(times)
        )


def water_scene(a):
    s = a.s
    timing = s["t"]
    hit = 0.09 if s["free_wave"] else timing["hit"]
    start = timing["start"]
    speed = s["speed"]
    a.width = 0.647 if s["bowl"] else 0.401
    a.center = (0, 0, 0.009)
    a.elevation = 36 if s["bowl"] else 32
    a.floor = -0.082
    outer = 0.214 if s["bowl"] else 0.64
    depth = 0.059
    water = a.mat("water", "aqua")
    basin = a.mat("ceramic", "teal")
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
        age = (time - hit) * speed
        if age <= 0:
            return 0.0
        # Damped dispersing ring packet, rebound jet and toroidal splash lip.
        delta = r - 0.113 * age
        amp = 0.0082 * exp(-0.55 * age) * min(1, age * 8)
        packet = (
            amp
            * cos(tau * delta / (0.030 + 0.007 * age))
            * exp(-((delta / (0.026 + 0.027 * age)) ** 2))
        )
        if s["free_wave"]:
            return packet
        crest = (
            0.032
            * exp(-(((age - 0.165) / 0.097) ** 2))
            * exp(-(((r - 0.013 - 0.09 * age) / 0.006) ** 2))
        )
        hole = -0.018 * exp(-(((age - 0.105) / 0.084) ** 2)) * exp(-((r / 0.021) ** 2))
        jet = 0.046 * exp(-(((age - 0.418) / 0.121) ** 2)) * exp(-((r / 0.009) ** 1.45))
        return (jet + crest + hole) * min(1.0, age / 0.08) + packet

    def frames():
        for f in sorted(
            set(range(1, 97, 3))
            | {96}
            | {i for i in range(1, 97) if hit - 0.1 < (i - 1) / FPS < hit + 0.8}
        ):
            time = (f - 1) / FPS
            age = (time - hit) * speed
            verts = [(0, 0, wave(0, time))]
            for j, r in enumerate(radii):
                amp = wave(r, time)
                irregular = 0.24 * amp * exp(-(((age - 0.17) / 0.18) ** 2))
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

    def fall(o, time):
        u = clamp((time - start) / max(0.01, hit - start))
        age = max(0.0, time - hit)
        height = h + 0.104 * (1 - u * u) - depth * (1 - exp(-7 * age))
        scale = max(0.00005, 1 - smooth(age / 0.105)) if drop else 1
        o.scale = (scale, scale, scale * (1 + 0.135 * u) if drop else scale)
        o.location = (0, 0, height + 0.0015 * u if drop else height + 0.001)

    a.animate(ob, fall, [hit])
    for i in range(11):
        theta = i * 2.4
        bead = a.ball("Spray", (0, 0, 0), 0.00162 + 0.00094 * sin(17 * i), water, detail=12)

        def arc(o, time, theta=theta, i=i):
            age = (time - hit) * speed
            u = clamp((age - 0.085 - 0.04 * cos(theta)) / (0.385 + 0.089 * sin(theta)))
            r = 0.019 + 0.068 * u * (1 + 0.26 * sin(theta))
            height = (0.043 + 0.021 * cos(i * 18)) * 4 * u * (1 - u)
            o.location = (r * cos(theta), r * sin(theta), height)
            k = max(0.00003, min(1.0, u * 9, (1 - u) * 12))
            o.scale = (k, k, 1.28 * k)

        a.animate(bead, arc)
    a.facts["impact_s"] = hit
    a.facts["radial_speed_m_s"] = 0.113 * speed


def domino_scene(a):
    s = a.s
    n = s["count"]
    sign = a.direction
    start = s["t"]["start"]
    end = s["t"]["end"]
    striker = s["shape"] != "tile"
    h = 0.086
    d = 0.014
    width = 0.043
    pitch = 0.046
    x0 = -((n - 1) * pitch + h - (0.145 if striker else 0)) * 0.5
    trigger = s["t"]["hit"] if striker else start + 0.084
    delay = min(0.263 / s["speed"], 0.84 * (end - trigger) / (n - 1))
    onset = math.asin((pitch - d) / h)
    rate = onset / delay
    a.center = (0, 0, 0.036)
    a.width = max(0.365, (pitch * (n - 1) + h + (0.16 if striker else 0)) * 1.25)
    a.yaw = -sign * 23
    a.elevation = 19
    ink = a.mat(
        "ceramic",
        "ivory" if s["tilecolor"] in ("black", "charcoal", "navy", "blue") else "charcoal",
    )
    finish = a.mat(s["tilemat"], s["tilecolor"], True)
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
                finish,
                0.00155,
                offset=(-sign * d / 2, 0, h / 2),
            )
        )
        tiles.append(ob)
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
    events = [trigger + i * delay for i in range(n)]

    def angles(time):
        result = [0.0] * n
        for i in reversed(range(n)):
            t = max(0, time - events[i])
            free = rate * t * (0.57 + 0.43 * t / delay)
            if i == n - 1:
                bound = pi / 2
            else:
                b = result[i + 1]
                # Contact switches from the upper leading edge to the lower trailing edge.
                if pitch * cos(b) >= d:
                    bound = b + math.asin((pitch * cos(b) - d) / h)
                else:
                    bound = math.atan2(pitch - d * cos(b), d * sin(b))
            result[i] = min(free, bound)
        return result

    for i, tile in enumerate(tiles):

        def topple(o, time, i=i):
            o.rotation_euler.y = sign * angles(time)[i]

        a.animate(tile, topple, events)
    if striker:
        r = 0.025
        ob, _, z = a.prop(s["shape"], s["mat"], s["color"], r, "Starter", s["coin"])

        def push(o, time):
            u = clamp((time - start) / (trigger - start))
            move = 0.122 * (u - 1) + z * 0.46 * smooth((time - trigger) / delay)
            o.location = (sign * (x0 - d - r + move), 0, z)
            if s["rolling"]:
                o.rotation_euler.y = sign * (move + 0.122) / r

        a.animate(ob, push, [trigger])
    a.follow = lambda time: sign * (x0 + pitch * clamp((time - trigger) / delay, 0, n - 1))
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
    width = span + 2 * length * sin(angle) + 0.067
    a.width = max(0.552, width * 1.28)
    a.center = (0, 0, 0.119)
    a.elevation = 13
    a.yaw = 13
    metal = a.mat("metal", "chrome")
    gold = a.mat("metal", "brass")
    line = a.mat("metal", "gray")
    a.box("Plinth", (0, 0, 0.012), (width, 0.167, 0.024), a.mat("wood", "walnut"), 0.007)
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
    half_period = 0.898 / s["speed"]
    events = [hit + i * half_period for i in range(8) if hit + i * half_period <= END]

    def angular(i, t):
        if t < hit:
            return (
                -sign * angle * cos(pi * 0.5 * clamp((t - start) / (hit - start))) if i == 0 else 0
            )
        q = (t - hit) / half_period
        index = int(q)
        side = 1 if index % 2 == 0 else -1
        moving = n - 1 if side == 1 else 0
        if i != moving:
            return 0.0
        return sign * angle * side * (0.93 ** (index + 1)) * sin(pi * (q - index))

    for i in range(n):
        x = sign * (2 * r * i - span / 2)
        pivot = a.obj(f"Suspension {i + 1}", at=(x, 0, pivot_height))
        mat = a.mat(s["mat"], s["color"], True)
        bob = a.hero(a.ball(f"Pendulum {i + 1}", (0, 0, -length), r, mat, pivot))
        a.cyl("Eye", (0, 0, r), 0.0033, 0.005, gold, bob)
        for side in (-1, 1):
            y = 0.063 * side
            a.tube("Filament", [(0, y, 0), (0, 0, -length + r)], 0.00039, line, pivot)
            a.cyl("Sleeve", (x, y, pivot_height), 0.005, 0.006, gold).rotation_euler.y = pi / 2

        def swing(o, time, i=i):
            o.rotation_euler.y = -angular(i, time)

        a.animate(pivot, swing, events)
    a.facts["contacts_s"] = [round(u, 5) for u in events] if n > 1 else []
    a.facts["suspension_m"] = length
