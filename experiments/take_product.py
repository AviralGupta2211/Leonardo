"""Product studies. The parser has no dependency on a running Blender process."""

import itertools
import math
import re

# Specific compounds precede the generic vessels and boxes they often arrive in.
_TYPES = {
    "fan": r"(?:(?:table ?top|desk|table|retro|portable|electric|oscillating|mini|personal|desktop)[ -])?fan(?! (?:of|club|base))",
    "lamp": r"(?:(?:desk|task|reading|table|bedside|mushroom|tabletop|study|dome|architect)[ -])?lamp",
    "vase": r"vases?|bud vase",
    "earbuds": r"ear ?buds?|earphones?|airpods?|(?:earbud |wireless )?charging case|in[- ]ear monitors?",
    "headphones": r"head ?phones?|headsets?|over[- ]ears?",
    "watch": r"(?:wrist|smart|sport|dive|luxury|chronograph|analog|analogue|digital)[ -]?watch|chronograph|timepiece|watch(?= (?:face|dial|case|strap|with|on|rests|sits|spins|rotates))",
    "phone": r"smart ?phones?|mobile phones?|cell ?phones?|iphones?|handsets?",
    "gamepad": r"game ?pads?|(?:(?:video )?game|gaming|console|xbox|playstation|wireless) controllers?|dual ?sense",
    "mouse": r"(?:computer|gaming|wireless|optical|bluetooth|ergonomic) mouse",
    "speaker": r"(?:(?:portable|bluetooth|wireless|smart|bookshelf|mini|pocket|audio|stereo) )?loudspeakers?|(?:portable|bluetooth|wireless|smart|bookshelf|mini|pocket|audio|stereo) speakers?",
    "toothbrush": r"(?:electric |sonic )?toothbrush",
    "razor": r"(?:electric )?(?:shaver|beard trimmer|hair clippers?|electric razor)",
    "kettle": r"(?:tea|electric |gooseneck )?kettles?",
    "toaster": r"toaster(?! oven)",
    "mug": r"(?:ceramic |coffee |tea |espresso )?mugs?|tea ?cups?|(?:coffee|espresso|ceramic|porcelain) cup",
    "flask": r"(?:travel|insulated|thermal|to[- ]go) (?:mug|cup|flask)|thermos|tumblers?|(?:metal|steel|sports|vacuum|water|insulated|travel) flask|hydro ?flask",
    "lipstick": r"lipsticks?|lip balm",
    "tube": r"(?:squeeze|cosmetic|cream|toothpaste|sunscreen|skincare) tube|tube of (?:hand |face |sun )?(?:cream|lotion|toothpaste|gel|sunscreen)|toothpaste",
    "serum": r"(?:facial |face |skin )?serums?|droppers?|tincture|essential oil",
    "jar": r"jars?|face cream|moisturi[sz]er|pomade|cosmetic pot",
    "candle": r"(?:scented |soy |wax )?candle",
    "perfume": r"perfum(?:e|es)|fragrance|cologne|eau de (?:parfum|toilette)|parfum|atomizer|aftershave",
    "pump": r"(?:soap|lotion|pump|saniti[sz]er) dispensers?|pump bottle|liquid soap|hand wash|body wash|shampoo|lotion|conditioner",
    "can": r"(?:(?:soda|drink|beverage|beer|cola|pop|seltzer|sparkling water|coffee|alumini?um|tin|energy|juice|soft drink|tonic|metal) cans?|can of (?:[a-z]+ ){0,2}(?:cola|soda|beer|tea|coffee|water|juice|seltzer|lemonade|drink|pop|tonic))",
    "bottle": r"(?:[a-z]+[- ])?bottles?|decanter|whisk(?:e)?y|vodka|gin|tequila|olive oil|lemonade",
    "flashlight": r"flashlight|electric torch",
    "pen": r"(?:fountain|ballpoint|rollerball|luxury|metal|retractable|writing) pen|stylus",
    "camera": r"(?:(?:retro|compact|mirrorless|film|vintage|digital|slr|dslr|rangefinder|instant|photographic) )camera|dslr|rangefinder",
    "box": r"(?:packaging|gift|product|cardboard|retail|presentation|cosmetic|tea|cereal|chocolate|perfume|luxury) box|carton|shoebox",
}
_RGB = {
    "warm white": "faf3e5",
    "off white": "f8f5ed",
    "warm cream": "f6e6ca",
    "warm gray": "b7afa3",
    "cool gray": "acb5c1",
    "powder blue": "a4c9e4",
    "ice blue": "c1dfed",
    "baby blue": "9dc6eb",
    "dusty blue": "7793ae",
    "petrol blue": "165565",
    "royal blue": "2345b4",
    "denim": "486283",
    "cherry red": "bd1323",
    "cherry": "bd1323",
    "scarlet": "e52324",
    "vermilion": "e9381c",
    "wine": "701730",
    "maroon": "651727",
    "rust": "b64b2e",
    "terracotta": "cc704e",
    "burnt orange": "c9591a",
    "apricot": "ffbe92",
    "mustard": "d69b1e",
    "lemon": "ffdf41",
    "butter": "f8de89",
    "mint green": "94ddbc",
    "sage green": "98af90",
    "seafoam": "92d9c0",
    "seafoam green": "8cdaba",
    "pistachio": "b9cf8a",
    "olive green": "7b8841",
    "bottle green": "074d38",
    "jade": "148568",
    "moss": "61784d",
    "hunter green": "1b4432",
    "dusty rose": "cf9693",
    "dusty pink": "dcabb1",
    "mauve": "b589ae",
    "periwinkle": "a4aee7",
    "taupe": "988476",
    "oatmeal": "dfcdb2",
    "linen": "f2eade",
    "camel": "bd8958",
    "cognac": "96502a",
    "gunmetal": "505862",
    "pewter": "969ca4",
    "aluminum": "c5cbd1",
    "porcelain white": "fafafa",
    "midnight": "151d39",
    "navy blue": "16294a",
    "black": "18191c",
    "charcoal": "33363c",
    "graphite": "42464d",
    "slate": "485363",
    "white": "f6f5f2",
    "ivory": "f1e8d4",
    "cream": "f2ddbc",
    "beige": "d5bea4",
    "silver": "c3c9d0",
    "chrome": "dee2e7",
    "gray": "858991",
    "grey": "858991",
    "steel": "b6bdc7",
    "titanium": "90919a",
    "gold": "edba64",
    "brass": "d4a54f",
    "copper": "c37b4e",
    "bronze": "ae7643",
    "rose gold": "e4af99",
    "champagne": "e5c697",
    "sand": "d3b58c",
    "tan": "b9895c",
    "orange": "ee5a12",
    "amber": "b8540b",
    "honey": "dc8b22",
    "yellow": "ffd02b",
    "red": "ce1925",
    "crimson": "a00b2d",
    "burgundy": "660f23",
    "ruby": "ab1035",
    "coral": "fa6650",
    "salmon": "f99183",
    "blush": "eab0ab",
    "pink": "f895b7",
    "rose": "d65e76",
    "peach": "ffc79a",
    "magenta": "d01f78",
    "purple": "762da1",
    "violet": "6842bf",
    "lavender": "c0a9e3",
    "lilac": "ceb5ec",
    "plum": "51223f",
    "blue": "215ab3",
    "sky blue": "79bced",
    "navy": "152344",
    "cobalt": "123bc8",
    "midnight blue": "0f1b36",
    "indigo": "37326e",
    "cyan": "10c8eb",
    "turquoise": "13c1b5",
    "teal": "057279",
    "aqua": "30cacc",
    "mint": "99dfbf",
    "sage": "91a58b",
    "olive": "6d7737",
    "green": "208553",
    "forest green": "164734",
    "emerald": "037252",
    "lime": "abdb24",
    "brown": "67391d",
    "chocolate": "41251c",
    "espresso": "321f19",
    "walnut": "67412c",
    "oak": "bc9161",
    "dark": "21232b",
    "pastel": "d8bdda",
}
_HUE = re.compile(
    r"(?<!\w)(?:(?:pale|light|dark|deep|pastel|soft|bright|muted|warm|cool|rich) )?(?:"
    + "|".join(sorted(_RGB, key=len, reverse=True))
    + r"|#[a-f0-9]{6})\b"
)
_SURFACE = r"table(?:top)?|counter(?:top)?|floor|surface|plinth|pedestal|platform|slab|puck|podium|stand|turntable|block|desk|marble|wood|stone|concrete|acrylic|ground|paper"
_BACK = r"background|backdrop|cyclorama|seamless|sweep|void|studio (?:set|sweep|wall|background|backdrop)|infinity (?:wall|curve)|gradient|wall|setting|environment|cove|cyc"
_TRIM = r"caps?|lid|rim|trim|accents?|details?|buttons?|band|ring|hardware|bezel|collar|edges?|stripe|nozzle|pump head|knob|pull tab|sprayer|stopper|crown"
_PARTS = {
    "light": r"(?:rim |key |fill |strip )?(?:lights?|lighting|glow|highlights?|reflections?|glints?|softbox|led|halo|shadow)",
    "back": _BACK,
    "handle": r"handle|grip",
    "spout": r"spout|gooseneck",
    "strap": r"strap|watchband|bracelet",
    "dial": r"dial|watch face",
    "hands": r"hands?|indices|markers",
    "shade": r"(?:lamp)?shade",
    "blades": r"blades?|rotor",
    "grille": r"grill[e]?|guard|cage",
    "base": r"base|foot",
    "trim": _TRIM,
    "liquid": r"liquid|juice|fluid|oil|contents|wax|water(?! bottle)",
    "ink": r"letters|logo|lettering|type|text|print|label|lens(?! shift)",
    "body": r"body|shell|housing|case|bottle|flask|jar|tube|can|bowl|vessel|enclosure|finish|exterior",
    "surface": _SURFACE,
}
_FINISH = {
    "matte": r"matt[e]?|satin|soft touch|rubberized|powder coated|eggshell|non reflective",
    "gloss": r"gloss(?:y)?|lacquer(?:ed)?|polished|shiny|glazed|mirror(?:ed)?|reflective",
    "frost": r"frosted|frosting|milky|etched glass",
    "clear": r"clear|transparent|crystal",
    "metal": r"steel|metal(?:lic)?|aluminum|chrome|anodized|brushed|titanium|silver|gold|brass|copper|bronze",
    "brushed": r"brushed|hairline",
    "glass": r"glass|translucent|transparent",
    "opaque": r"opaque|plastic|ceramic|stoneware|porcelain|enamel(?:ed)?|rubber",
    "square": r"square|rectangular|blocky|faceted|cuboid|boxy",
    "round": r"round|circular|cylindrical|oval|spherical|cylinder",
    "ribbed": r"fluted|ribbed|ridged|knurled|grooved",
    "wood": r"wood(?:en)?|walnut|oak|timber|butcher block",
    "stone": r"marble|stone|concrete|travertine|granite|terrazzo|slate slab",
}
_GLASS = {"perfume", "serum", "bottle", "candle"}
_CLOSE = {*_GLASS, "jar", "flask", "tube", "lipstick", "earbuds", "box", "kettle", "pen", "can"}
_DEFAULT = {
    "fan": "mint",
    "lamp": "cream",
    "vase": "ivory",
    "earbuds": "white",
    "headphones": "graphite",
    "phone": "midnight blue",
    "watch": "navy",
    "bottle": "emerald",
    "flask": "sage",
    "serum": "amber",
    "jar": "ivory",
    "lipstick": "red",
    "perfume": "champagne",
    "mug": "teal",
    "tube": "peach",
    "speaker": "teal",
    "candle": "amber",
    "kettle": "cream",
    "can": "orange",
    "toaster": "red",
    "camera": "black",
    "pen": "navy",
    "mouse": "white",
    "toothbrush": "white",
    "box": "navy",
    "pump": "mint",
}


def _role(t, m):
    """Prefer an adjacent part noun, then a predicate or staging preposition."""
    before, after = t[: m.start()], t[m.end() :]
    # Stop at clause boundaries so a part never borrows the next one's finish.
    phrase = re.split(
        r"[.,;:]|\b(?:with|against|along|over|and|or|of|on|atop|in|under|from|behind|beside|to|for|that|is|sits|rests|stands|labeled|labelled|marked|featuring|showing|bearing|reading|wearing)\b",
        after,
        maxsplit=1,
    )[0]
    phrase = " ".join(phrase.split()[:5])
    if re.search(r"\b(?:tabletop|desk|table) (?:fan|lamp)\b", phrase) or re.match(
        r"(?:\w+ ){0,2}(?:kettle|mug|vase|tumbler|laptop|perfume|jar|phone|smartphone|fan|lamp|wristwatch|camera|bottle|flask|can)\b",
        phrase,
    ):
        return "body"
    if re.match(
        r"(?:stainless )?(?:steel|aluminum|metal)? ?(?:water |travel )?(?:bottle|flask|mug)\b",
        phrase,
    ):
        return "body"
    if re.match(r"light (?:gray|blue|pink|green|brown|teal|yellow|purple|red|cream)\b", phrase):
        phrase = phrase[6:]
    if re.match(
        r"(?:rim |key |fill )?(?:light(?:ing)?|highlights?|reflections?|glow|softbox|shadows?)\b",
        phrase,
    ):
        return "light"
    if re.search(r"\b(?:" + _BACK + r")\b", phrase):
        return "back"
    if re.search(
        r"\b(?:against|backdrop|background|cyclorama|sweep|wall|cove|fades? to)(?:(?: is| of| in| a| an|:| the| to| soft| seamless| matching| studio| solid| flat| painted| colored)){0,6} $",
        before,
    ):
        return "back"
    if re.search(
        r"\b(?:on|atop|floor|surface|table|pedestal|plinth|ground)(?: is| of| a| an| the|:| in| solid| matte| polished| glossy| smooth| reflective| flat| clean){0,5} $",
        before,
    ):
        return "surface"
    # A paint or coating adjective can intervene before a more specific noun.
    for role, words in _PARTS.items():
        if re.search(r"\b(?:" + words + r")\b", phrase):
            return role
    for role, words in _PARTS.items():
        if re.search(
            r"\b(?:"
            + words
            + r")(?: is| are| in| a| of|:| with| made| finished| painted| colored| brushed| glossy| matte| polished| solid| metallic| satin){0,5} $",
            before,
        ):
            return role
    return "body"


def _appearance(t):
    t = t.replace("-", " ").replace("grey", "gray").replace("aluminium", "aluminum")
    colors, finishes = {}, {}
    for m in _HUE.finditer(t):
        hue = m[0].lstrip("#")
        if hue in {
            "cream",
            "espresso",
            "rose",
            "olive",
            "chocolate",
            "bottle green",
            "wine",
            "cognac",
            "lemon",
            "cherry",
        } and (
            re.search(r"\b(?:face|hand|eye|skin|jar of|tube of|filled with) $", t[: m.start()])
            or re.match(
                r" (?:oil|cup|mug|box|petals?|jar|tube|cheese|juice|wine|bottle of)\b", t[m.end() :]
            )
        ):
            continue
        if hue in {"dark", "pastel"} and re.match(
            r" (?:studio|lighting|palette|tones?|mood)\b", t[m.end() :]
        ):
            continue
        role = _role(t, m)
        if (
            hue in {"walnut", "oak"}
            and role == "body"
            and re.search(r"\b(?:on|atop|over) (?:a )?$", t[: m.start()])
        ):
            role = "surface"
        if role == "body" and role in colors and re.search(r"(?:and|/|&) $", t[: m.start()]):
            role = "trim"
        if colors.get(role) in {"aluminum", "steel", "titanium"} and hue not in {
            "aluminum",
            "steel",
        }:
            colors[role] = hue
        colors.setdefault(role, hue)
    for finish, words in _FINISH.items():
        for m in re.finditer(r"\b(?:" + words + r")\b", t):
            role = _role(t, m)
            if finish in {"wood", "stone"} and role == "body":
                role = "surface"
            if finish == "gloss" and t[: m.start()].endswith(("non ", "anti ")):
                continue
            finishes.setdefault(role, []).append(finish)
    if re.search(
        r"\b(?:matching|same (?:color|colour|tone)|seamless|continuous|infinity|cyclorama|studio sweep|sweep(?!s| across| over))\b",
        t,
    ):
        if "surface" in colors:
            colors.setdefault("back", colors["surface"])
        elif "back" in colors:
            colors["surface"] = colors["back"]
        if "surface" not in finishes and "back" in finishes:
            finishes["surface"] = finishes["back"]
    return colors, {role: sorted(set(values)) for role, values in finishes.items()}


def _timing(t):
    start, end = 1, 96
    span = re.search(
        r"(?:frames? )?(\d+(?:\.\d+)?)\s*(s|sec(?:onds?)?)?\s*(?:-|\u2013|to|through|until|and)\s*(?:frame )?(\d+(?:\.\d+)?)\s*(s(?:ec(?:onds?)?)?|frames?)?\b",
        t,
    )
    if span and (span[2] or span[4] or "frame" in span[0]):
        rate = 24 if (span[2] or (span[4] or "").startswith("s")) else 1
        start, end = (max(1, min(96, round(float(span[i]) * rate))) for i in (1, 3))
    else:
        a = re.search(r"(?:at|after|from|starting (?:at|on)) (?:frame (\d+)|([\d.]+) ?s)", t)
        b = re.search(r"(?:by|until|to|over) (?:frame (\d+)|(\d+(?:\.\d+)?) ?s)", t)
        for x in [a, b]:
            if x and (x[1] or re.fullmatch(r"\d+(?:\.\d+)?", x[2])):
                f = min(96, max(1, round(float(x[1] or x[2]) * (1 if x[1] else 24))))
                if x is a:
                    start = f
                else:
                    end = f
        if "second half" in t:
            start = 48
        if "first half" in t:
            end = 48
    return [start, end] if start < end else [1, 96]


def _windows(t):
    """Keep separately timed clauses independent when explicit cues are available."""
    cues = {
        "joint": r"\b(?:lid|cap|stopper|cover|dropper|opens?|closes?|opening|closing|unscrew\w*|button|actuator|hinge|press\w*)\b",
        "camera": r"\b(?:camera|orbit\w*|arc\w*|push\w*|dolly|pulls? back|zoom\w*)\b",
        "spin": r"\b(?:rotat\w*|spin\w*|turntable|turns?)\b",
        "light": r"\b(?:light|highlight|sweep\w*|glint|reflection)\b",
        "focus": r"\b(?:focus|rack)\b",
    }
    parts = re.split(
        r"(?<!\d)[.;] |\.(?= [a-z])|,\s*(?:and )?then | and then | then | while |;\s*", t
    )
    result = {}
    for clause in parts:
        slot = _timing(clause)
        if slot == [1, 96]:
            continue
        for name, pattern in cues.items():
            if re.search(pattern, clause):
                result.setdefault(name, slot)
    return result


def _lighting(t):
    t = t.replace("-", " ")
    source = (
        r"(?:spotlight|light(?:ing|s)?|lit|key|softbox|soft box|illuminat(?:e[ds]?|ion)|sunlight)"
    )
    side = r"(left|right)"
    # A cast shadow indicates the opposite side when the source is implicit.
    direction = re.search(
        r"\b"
        + source
        + r"\b[^.,;]{0,31}?\b(?:from|on|at|coming)\b(?: the| camera| upper| lower| high| front| back| top| screen| far){0,4} "
        + side
        + r"\b",
        t,
    )
    if not direction:
        direction = re.search(
            r"\b"
            + side
            + r"(?: side| hand| key| rim| soft| main| studio| fill| area| front| back){0,4} "
            + source
            + r"\b",
            t,
        )
    shadow = re.search(r"\bshadow\w*\b[^.,;]{0,32}?\b" + side + r"(?:ward|wards)?\b", t)
    sign = 1 if direction and direction[1] == "right" else -1
    if not direction and shadow:
        sign = -1 if shadow[1] == "right" else 1

    def has(words):
        return bool(re.search(words, t))

    return {
        "side": sign,
        "height": "high"
        if has(
            r"\b(?:short|compact) (?:\w+ ){0,2}shadow|overhead (?:key |soft )?light|light from (?:directly )?above"
        )
        else "low"
        if has(r"long (?:\w+ ){0,2}shadow|low (?:key )?light from")
        else "normal",
        "soft": has(
            r"\b(?:soft\w*|diffuse[ds]?|gentle|feathered|subtle|faint) (?:\w+ ){0,3}(?:shadow|light|key|illumination)|softbox"
        ),
        "hard": has(r"\b(?:hard|sharp|crisp|direct) (?:\w+ ){0,2}(?:shadow|light|key)"),
        "strip": has(
            r"\b(?:vertical|narrow|thin|slim|linear|strip|ribbon|line|sliver) (?:\w+ ){0,4}(?:reflection|specular|highlight|light|glint)|striplight"
        ),
        "broad": has(
            r"\b(?:large|broad|wide|big) (?:\w+ ){0,3}(?:reflection|specular|highlight|softbox)"
        ),
        "travel": -1
        if has(
            r"right (?:across )?to (?:the )?left|(?:highlight|reflection|strip|glint)[^.;]{0,35}leftward"
        )
        else 1,
    }


def _shot(t, kind):
    """Separate camera position, product pose and local detail framing."""
    t = t.replace("-", " ")

    def has(p):
        return bool(re.search(p, t))

    top = has(
        r"\b(?:overhead (?:view|shot|camera)|top down|bird.s eye|(?:view(?:ed)?|shot|filmed|seen|looking|camera) from above|camera (?:directly )?above|flat lay|directly overhead)\b"
    )
    straight = has(
        r"\b(?:front (?:on|view|facing|elevation)|straight (?:on|ahead)|head on|face on|dead cent(?:er|re)|squarely|from the front|faces? (?:the )?camera|frontally)\b"
    )
    angled = has(r"\b(?:three quarters?|3/4|¾)\b")
    profile = has(r"\b(?:side (?:view|profile|on)|in profile|from the side)\b")
    turn_to = has(
        r"\b(?:to|into|end(?:ing)? (?:on|in|at)) (?:a |the |its )?(?:three quarters?|3/4|¾|side (?:view|profile)|profile|rear|back view)"
    )
    reverse = has(
        r"\b(?:handle|grip|crown|knob)(?: (?:is|points?|pointing|faces?|facing|sits?|extends?|on|at|towards?|to|the|camera|viewer's|screen)){0,6} left\b|\bleft (?:side |hand |loop )?handle\b|\bspout(?: (?:is|points?|pointing|faces?|facing|sits?|extends?|on|at|towards?|to|the|camera|viewer's|screen)){0,6} right\b|\bright (?:side |hand )?spout\b"
    )
    yaw = None
    if straight or turn_to:
        yaw = 0
    elif angled or profile:
        yaw = (90 if profile else 42) * (
            -1 if has(r"left (?:side|three|3/4)|from (?:the )?left") else 1
        )
    elif has(r"\b(?:rear view|back view|from behind|rear facing)\b"):
        yaw = 180
    if kind in {"mug", "kettle", "pump", "watch", "lamp"} and reverse:
        yaw = 180 - (yaw or 0)
    tight = has(
        r"\b(?:macro|tight(?:ly)?|extreme close|detail (?:of|shot)|close (?:up|on)|fills? (?:the )?frame|closeup)\b"
    )
    full = has(
        r"\b(?:full(?:y)?|whole|entire|uncropped|head to toe|complete|in full|no cropping|fully visible|room around|uncut)\b"
    )
    feature = None
    match = re.search(
        r"(?:tight(?:ly)?|macro|detail|close ?up|close on|push\w* (?:in )?(?:to|towards?|on)|zoom\w* (?:in )?(?:on|to)|focus on)\b[^.;,]{0,34}?\b(grille?|blades?|rotor|hub|cap|lid|sprayer|nozzle|stopper|top|label|face|dial|lens(?! shift)|spout|handle|rim|base|shade|crown|button)\b",
        t,
    )
    if match and not re.search(r"\b(?:with|against|and|under|behind|wearing)\b", match[0]):
        feature = match[1]
    return {
        "yaw": yaw,
        "top": top,
        "turn_to": turn_to,
        "full": full,
        "tight": tight,
        "feature": feature,
        "reverse": reverse,
        "level": straight
        or has(r"\b(?:eye level|level camera|straight back|straight in|horizontal view)\b"),
        "high": has(r"\b(?:high angle|looking down|from slightly above|view from above)\b"),
        "low": has(r"\b(?:low angle|from below|looking up)\b"),
        "wide": has(
            r"\b(?:wide shot|wide view|generous space|negative space|plenty of room|wide framing)\b"
        ),
        "flat": kind in {"phone", "watch", "pen", "flashlight", "toothbrush", "razor"}
        and has(
            r"\b(?:flat lay|lying (?:flat|down|on)|lies? flat|laid flat|face up|resting flat)\b"
        ),
    }


def plan(text: str):
    """Extract only product subjects whose geometry is implemented here."""
    if not isinstance(text, str) or not text.strip():
        return None
    t = re.sub(r"\s+", " ", text.lower().replace("\u2011", "-").replace("\u2019", "'")).strip()

    name = re.search(
        r"""(?<!\w)["“\u2018']([A-Za-z0-9][A-Za-z0-9 &.\-]{0,17})["”\u2019'](?!\w)""", text
    )
    if name and name[1].lower() in {
        "left",
        "right",
        "up",
        "down",
        "front",
        "back",
        "stationary",
        "locked",
        "side view",
        "three-quarter",
        "three-quarter view",
    }:
        name = None
    if name:
        t = t.replace(name[0].lower().replace("\u2019", "'"), "quoted lettering")

    def has(p):
        return bool(re.search(p, t))

    context = has(
        r"\b(product|hero|packshot|commercial|advert|ad|promo|showcase|studio|turntable|tabletop|macro|plinth|pedestal|close[- ]?up|still life|beauty shot|pack shot|catalog|reveal|shot of|orbits?|spins?|rotates?|locked camera|camera push|lid opens|light sweep|on a table|lens[ -]shift|shift the lens|wristwatch|dial|strap|front view|flat lay|photograph|still|sweep|backdrop|surface|background|floor|highlight|turns?|frame|shot|camera|pan|push in|pushes in|pull back|lighting)\b"
    )
    if has(
        r"\b(person|man|woman|girl|boy|dog|cat|dancer|robot|astronaut|child|crowd|character|someone)\b"
    ) and not has(r"\b(no|without) (?:a )?(?:person|character|man|woman|dog|cat)\b"):
        return None
    if has(
        r"\b(?:bottle (?:shop|store|rocket|brush|opener|cap alone)|message in a bottle|ship in a bottle|music box|jack.in.the.box|cardboard box city|phone booth|phone call|box truck|bottle flip|speaker at|watch tower|watching|watch over|watch (?:a |the )?(?:sun|birds|as|it|them)|can of worms|mouse trap|mouse pad|jar of fireflies|kettle bell|camera movement only)\b"
    ):
        return None
    if has(
        r"\b(?:car|horse|train|truck|bird|fox|dragon|animal|spaceship|racecar|castle|puppy|kitten|pedestrian|runner|cyclist|village|forest trail)\b"
    ) and not has(r"packshot|product (?:ad|shot|video)|commercial"):
        return None
    kinds = dict(_TYPES)
    if has(r"\b(?:travel|thermal|insulated) (?:coffee )?mug\b"):
        kinds = {
            "flask": r"(?:travel|thermal|insulated) (?:coffee )?mug",
            **{k: v for k, v in kinds.items() if k != "flask"},
        }
    kind = next((k for k, p in kinds.items() if has(r"\b(?:" + p + r")\b")), None)
    score = 83
    if not kind:
        for k, p in {
            "phone": "phone",
            "watch": "watch",
            "camera": "camera (?:body|with (?:a )?lens|on (?:a )?(?:plinth|pedestal))",
            "box": "box|packaging",
            "pen": "pen",
            "speaker": "speaker",
            "mouse": "mouse",
            "can": "(?:a|the|sleek|cold|chilled) can(?= (?:on|with|sits|spins|rotates|against)|$|[,.])",
            "bottle": "flask",
            "gamepad": "controller",
        }.items():
            if has(r"\b(?:" + p + r")\b") and (context or t == k):
                kind, score = k, 52
                break
    if not kind:
        return None
    if (
        kind == "camera"
        and has(
            r"\b(?:retro|compact|film|digital|vintage) camera (?:pans?|orbits?|arcs?|doll(?:y|ies)|moves?|follows?|tracking)\b"
        )
        and not has(r"\b(?:lens|dslr|rangefinder)\b")
    ):
        return None
    if (
        kind == "box"
        and score < 60
        and not has(
            r"lid|gift|package|packaging|cardboard|product|open|ribbon|velvet|presentation|display"
        )
    ):
        return None
    if kind == "fan" and not (
        context
        or t == "fan"
        or has(r"blade|grill|desk|table|electric|rotor|portable|oscillat|cooling")
    ):
        return None
    if kind == "watch" and has(r"\bwatch (?:the|a|an|this|that|our|it|as)\b"):
        return None
    if (
        kind == "bottle"
        and has(
            r"\b(?:stainless|insulated|sports?|metal|reusable|vacuum|steel|alumini?um|cycling|gym|water) (?:water )?bottle\b"
        )
        and not has(r"glass|plastic|clear|transparent")
    ):
        kind = "flask"
    if kind == "bottle" and has(r"spray|pump"):
        kind = "pump"
    if kind == "jar" and has(r"pump bottle|pump dispenser"):
        kind = "pump"
    if kind == "mug" and has(r"travel|insulated|thermal"):
        kind = "flask"
    if (
        kind in {"box", "bottle", "watch", "candle", "jar", "mug"}
        and not context
        and len(t.split()) > 14
        and not has(
            r"\b(?:spins?|rotates?|orbits?|dolly|lighting|cap|lid|ceramic|glass|metal|label)\b"
        )
    ):
        return None
    if t in {"bottle", "jar", "watch", "box", "can", "mug"}:
        score = 50
    color, finishes = _appearance(t)
    body_finish = finishes.get("body", [])
    surface_finish = finishes.get("surface", [])
    shot = _shot(t, kind)
    lighting = _lighting(t)
    sensor = has(
        r"\b(?:(?:lens|sensor|optical)[ -]shift\w*|shift\w* (?:only |just |the |camera |its |horizontal(?:ly)? |vertical(?:ly)? ){0,5}(?:lens|sensor))\b"
    )
    body = color.get("body", _DEFAULT.get(kind, "graphite"))
    if "body" not in color and kind == "bottle" and has("whisk|bourbon|rum|cognac"):
        body = "amber"
    pale = has(r"high[- ]key|bright studio|minimalist|airy|daylight|bright white|sunlit")
    low = has(r"low[- ]key|moody|dramatic|dark studio|black background|black studio")
    back = color.get(
        "back",
        "charcoal"
        if low
        else (
            "warm ivory"
            if pale
            or kind in {"perfume", "serum", "jar", "pump", "mug", "tube", "earbuds", "toothbrush"}
            else "slate"
        ),
    )
    if back == "warm ivory":
        back = "ivory"
    if kind in {"vase", "lamp", "fan"} and not low and "back" not in color:
        back = "ivory" if not _bright(body) else "warm gray"
    glass = (
        kind in _GLASS
        or (kind in {"jar", "pump", "mug", "flask", "kettle", "vase"} and "glass" in body_finish)
    ) and not (
        "opaque" in body_finish
        or has("tin candle")
        or (kind == "bottle" and "metal" in body_finish and "glass" not in body_finish)
    )
    trim = color.get(
        "trim",
        "gold"
        if kind in {"perfume", "lipstick", "pen", "jar", "serum", "candle", "box"}
        else "silver",
    )
    req = [kind, body + " body", back + " background"]
    missing = []
    flags = {
        key: key in body_finish
        for key in ("matte", "gloss", "frost", "clear", "metal", "square", "round", "ribbed")
    }
    flags.update(
        wood="wood" in surface_finish,
        stone="stone" in surface_finish,
        mirror="gloss" in surface_finish and "matte" not in surface_finish,
        sensor=sensor,
    )
    for key, pattern in {
        "plinth": r"\b(?:pedestal|plinth|podium|dais|platform|on (?:a |the )?(?:rotating |round )?(?:disc|turntable)|display stand|slab)\b",
        "slim": r"slim|tall|slender|skinny",
        "plain": r"\b(?:no|without|avoid|free of|do not (?:show|add)) (?:any |visible |a |printed |added |extra |readable |on.screen ){0,4}(?:text\b|typography|lettering|labels?|logos?|brand|words|writing|markings?|graphics?|printing|print\b)|\b(?:unbranded|blank|unmarked|plain|unlabelled|unlabeled|unprinted|minimal branding|label.less|(?:text|logo|label|brand)[ -]free)\b",
        "label": r"\b(?:label(?:ed|led|s)?|branding|typography|letters|lettering|logo|inscription|wordmark|printed text)\b",
        "wet": r"condensation|dewdrops?|water (?:beads?|drops?|droplets?)|beads of water|droplets",
        "digital": r"smart.?watch|digital|fitness",
        "rear": r"rear|back (?:of|panel|glass|side)|camera (?:bump|array|module|lenses)",
        "lit": r"\b(?:lit|flame|burning|flicker)\b",
        "coffee": r"coffee|latte|espresso|tea\b|filled",
        "open": r"\b(?:opens|uncap(?:s|ping)?|unscrew\w*|twists? off|pops? (?:up|off)|lift(?:s|ing|ed)?(?: [a-z]+){0,2} (?:off|up|out|away)|remove[ds]?|detaches?|extend[sed]*)\b|\bopen(?:ing|ed)? (?:the |its |a )?(?:lid|cap|case|box|cover|bottle|jar|can|compact)\b|\b(?:lid|cap|case|stopper|cover|box|dropper|jar) (?:slowly |gently |smoothly |swings? |flips? |slides? |hinges? )*(?:opening|open|rises)\b",
        "close": r"\b(?:closes|snaps? shut|shuts|replaces?|screws? on|drops? (?:onto|into)|retracts?)\b|\b(?:lid|cap|case|stopper|cover|box|dropper|jar) (?:slowly )?(?:lowers?|closing)\b|\bclos(?:e|ing) (?:the |its )?(?:lid|cap|case|box|cover)\b",
        "press": r"\b(?:press(?:es|ing|ed)?|depress(?:es|ing|ed)?)\b|pump(?:s|ing) down|clicks",
        "float": r"levitat|hover|suspended|float|mid.?air",
        "macro": r"macro|extreme close",
        "rack": r"rack.focus|focus (?:pull|shift|rack|moves?|from|transition)|pulls? focus",
        "dof": "shallow|bokeh|depth of field|soft focus",
        "sweep": r"\b(?:light|highlight|reflection|glint|shine|specular|glow|softbox|strip|band of light)s? (?:that |which |slowly |gradually |gently |smoothly |to |should |will |must |is |softly ){0,4}(?:sweep\w*|mov(?:es?|ing)|slid(?:es?|ing)|travel\w*|pass\w*|rak\w*|track\w*|scan\w*|glid\w*)\b|\b(?:moving|sweep\w*|sliding|passing|travel+ing|move|glid\w*) (?:\w+ ){0,4}(?:light|highlight|reflection|glint|softbox)\b",
    }.items():
        flags[key] = has(pattern)
    flags["plain"] |= not (name or flags["label"])
    flags["top"], flags["low"] = shot["top"], shot["low"]
    flags["label"] &= not flags["plain"]
    if has(
        r"\b(?:cap|lid|stopper|dropper|top|cover) (?:(?:that|which|then|gently|slowly|smoothly|gradually|is) ){0,3}(?:lifts?|flies|floats?|slides?|comes?|pops?|flips?|hinges?|spins?|pulls?|separates?)\b|(?:lift|lifting|lifts|remove|removing) (?:the |its )?(?:cap|lid|stopper|dropper)\b"
    ):
        flags["open"] = True
        if has(r"(?:cap|lid|stopper|dropper) (?:slowly )?floats?"):
            flags["float"] = False
    if has(r"\b(?:lock|keep|leave) (?:the |its )?(?:lid|cap) (?:on|shut|closed)\b"):
        flags["open"] = False
    if kind == "lipstick" and has("twist|wind up"):
        flags["open"] = True
    if has(r"no (?:pedestal|plinth|turntable)|without (?:a )?(?:plinth|pedestal)"):
        flags["plinth"] = False
    if has(
        r"no (?:label|branding|logo|text|writing)|without (?:a )?(?:label|branding|logo|text|writing)"
    ):
        flags["plain"] = True
    if (
        kind == "candle"
        and has(r"(?:softly |side |back |front |well )lit|lit (?:by|from|with)")
        and not has(r"flame|burning|wick")
    ):
        flags["lit"] = False
    if has(r"unlit|no flame"):
        flags["lit"] = False
    if has(r"(?:camera|view|crane) (?:slowly )?(?:rises|lifts)") and not has(r"cap|lid|dropper"):
        flags["open"] = False
    if has(r"(?:stays?|remains?|keep it) closed|unopened|sealed shut"):
        flags["open"] = False
    if has(
        r"(?:no|without|avoid) (?:any |a )?(?:light|highlight|reflection) sweep|(?:static|stationary|unchanging|fixed) lighting"
    ):
        flags["sweep"] = False
    if has(r"\b(?:no|without) (?:any |a )?(?:droplets|condensation|water beads)\b"):
        flags["wet"] = False
    if sensor:
        for key in ("open", "close", "press", "rack", "float", "sweep", "dof"):
            flags[key] = False
    action = (flags["open"] or flags["close"]) and kind in _CLOSE
    if kind == "candle" and (flags["lit"] or not has("cap|lid")):
        action = False
    if kind == "perfume" and flags["press"]:
        action = False
    if kind == "perfume" and has(r"uncapped|without (?:a )?cap|no cap|exposed"):
        action = False
    if action:
        req.append("moving closure" if kind != "lipstick" else "lipstick mechanism")
    elif flags["press"] and kind in {"pump", "perfume", "gamepad", "toaster"}:
        req.append("button travel")
    elif (flags["open"] or flags["close"]) and has("cap|lid|hinge"):
        missing.append("opening mechanism")
    # Isolate local motion and negated instructions before inferring subject turns.
    motion_text = re.sub(
        r"\b(?:no|without|avoid|never|do not|does not|don't|not|zero) (?:any |a |the |camera |product |object |further )*(?:rotat\w*|spin\w*|turn\w*|parallax|orbit\w*|zoom\w*|push\w*|dolly\w*|pan\w*)\b",
        "",
        t,
    )

    def moves(p):
        return bool(re.search(p, motion_text))

    rotor = kind == "fan" and moves(
        r"\b(?:blades?|rotor|fan) (?:are |start |begin |to |slowly |gently |smoothly |steadily )*(?:spin\w*|rotat\w*|turn\w*|whir\w*)|\b(?:spinning|rotating|turning|spin|rotate|turn) (?:the |its )?(?:fan )?(?:blades?|rotor)\b"
    )
    flags["rotor"] = rotor and not (
        sensor
        or has(
            r"(?:blades?|rotor) (?:are |stay |remain |held |perfectly |completely )*(?:still|stationary|fixed|motionless|stopped)|(?:stationary|still|motionless) (?:fan )?blades?"
        )
    )
    flags["tick"] = (
        kind == "watch"
        and not sensor
        and not flags["digital"]
        and has(
            r"\b(?:ticking|ticks|seconds? hand (?:moves?|sweeps?|turns?|rotates?)|tick the second hand)\b"
        )
        and not has(r"\b(?:no ticking|hands? (?:stay|remain|held) still)\b")
    )
    orbit = moves(
        r"\b(?:orbit\w*|arc(?:s|ing)?|circles? (?:the|around)|(?:camera|viewpoint) (?:slowly |smoothly |gently )?(?:rotat\w*|circles?|swing\w*|turn\w*)|(?:moves?|travels?|glides?|dollies) around)\b"
    )
    push = moves(
        r"\b(?:(?:push(?:es|ing)?|doll(?:y|ies)|zoom(?:s|ing)?|track(?:s|ing)?|moves?|glides?|creeps?)[ -](?:(?:straight|slowly|gently|smoothly|gradually|directly) )*(?:in|forward|towards?|closer)|closer|approach\w*|tighten\w*|push[- ]?in)\b"
    )
    pull = moves(
        r"\b(?:(?:pull(?:s|ing)?|zoom(?:s|ing)?|doll(?:y|ies)|track(?:s|ing)?|moves?|glides?|draws?|ease[sd]?)[ -](?:(?:straight|slowly|gently|smoothly|gradually|directly|steadily) )*(?:back|out|away|backwards?)|pullback|widen\w*|reced\w*|retreat\w*)\b"
    ) or (
        shot["tight"]
        and shot["full"]
        and moves(r"\breveal\w* (?:the |its |a )?(?:entire|whole|full|complete)")
    )
    spin_text = re.sub(
        r"\b(?:camera|viewpoint|lid|cap|knob|blades?|rotor|fan blades?|light|softbox|highlight|reflection|backdrop|background|shadow|second hand) (?:are |start |to |slowly |smoothly |gently |steadily )*(?:rotat\w*|spin\w*|turn\w*)\b|\b(?:spin\w*|rotat\w*|turn\w*) (?:the |its )?(?:camera|lid|cap|knob|(?:fan )?blades?|rotor)\b",
        "",
        motion_text,
    )
    spin = bool(
        re.search(
            r"\b(?:rotat\w*|spin\w*|revol\w*|turntable|turns?|turning|twirl\w*|revolution)\b",
            spin_text,
        )
    )
    if shot["turn_to"] and not orbit and moves(r"\b(?:turn\w*|rotat\w*|spin\w*)\b"):
        spin = True
    if kind == "fan" and rotor and "turntable" not in t and not has(r"(?:whole|entire) fan"):
        spin = False
    if has(
        r"\b(?:stationary|motionless|fixed|static) (?:product|object|hero|turntable)|(?:product|object|bottle|can|hero|kettle|fan|watch|lamp|mug) (?:is |remains |stays |perfectly )*(?:static|still|fixed|stationary|motionless)|(?:no|without|zero) (?:any |product |object )?(?:spin|rotation)|(?:does not|doesn't|do not) (?:spin|rotate|turn)"
    ):
        spin = False
    lock = sensor or has(
        r"\b(?:locked(?:[ -]off)?|(?:static|fixed|stationary|steady|still|motionless) (?:camera|viewpoint|view|shot|framing|image|photo)|(?:camera|viewpoint|framing|view) (?:is |stays |remains |perfectly |completely )*(?:fixed|static|still|stationary|steady|motionless)|no camera (?:move\w*|motion|travel)|tripod|still (?:life|product|photograph|render|of)|(?:studio|product|catalog|packshot) still|no motion|no movement|hold (?:the |a |an )?(?:steady|fixed|camera|viewpoint|view|framing))\b"
    )
    if has(
        r"\b(?:static|motionless|still) (?:image|photo|frame|render|life)\b|\b(?:studio )?still of\b"
    ) and not (push or pull or orbit):
        lock = True
    if lock:
        orbit = push = pull = False
    if sensor:
        spin = False
    if not any(
        (
            orbit,
            push,
            pull,
            spin,
            lock,
            rotor,
            flags["tick"],
            flags["rack"],
            flags["sweep"],
            action,
            flags["float"],
            flags["press"],
        )
    ):
        orbit, push = True, True

    def degrees(subject, default, sign):
        # Assign different amounts and directions to independently timed clauses.
        clauses = re.split(
            r"[;,]|\.(?!\d)|\b(?:while|then|as|and (?=(?:the )?(?:camera|light|key|highlight|reflection|backdrop|bottle|product)))\b",
            motion_text,
        )
        cue = (
            r"orbit|arc|(?:camera|viewpoint) (?:slowly )?(?:rotat|turn)"
            if subject == "camera"
            else r"rotat|spin|turn|revol"
        )
        part = next(
            (
                c
                for c in clauses
                if re.search(cue, c)
                and not (
                    subject == "product"
                    and re.search(r"\b(?:camera|light|backdrop) (?:slowly )?(?:rotat|turn|spin)", c)
                )
            ),
            motion_text,
        )
        deg = re.search(r"(?<!\d)(\d{1,3}(?:\.\d+)?)\s*[- ]?(?:°|deg)", part)
        angle = float(deg[1]) if deg else None
        if angle is None:
            for words, value in [
                (r"full (?:turn|circle|revolution|rotation|orbit)|once around|all the way", 360),
                (
                    r"half[ -](?:a |an )?(?:turn|circle|orbit|rotation)|to (?:the |a )?(?:back|rear)",
                    180,
                ),
                (
                    r"(?:three[ -]quarters?|3/4|¾)(?: of a)?[ -](?:turn|revolution|circle|rotation)",
                    270,
                ),
                (r"three[ -]quarters?|3/4|¾", 45),
                (r"quarter[ -](?:turn|circle|orbit|rotation)|to (?:a |the )?(?:side|profile)", 90),
            ]:
                if re.search(words, part):
                    angle = value
                    break
        reverse = bool(
            re.search(
                r"\b(?:counter.?clockwise|anti.?clockwise|right[ -]to[ -]left|(?:orbit|turn|rotate|spin|arc)s? (?:to )?(?:the )?left)\b",
                part,
            )
        )
        return sign * (-1 if reverse else 1) * (angle or default)

    motion = {
        "orbit": degrees("camera", 31, 1) if orbit else 0,
        "spin": degrees("product", 360 if has("turntable|spin|revolution") else 90, -1)
        if spin
        else 0,
        "push": -1 if pull else int(push),
        "lock": lock,
    }
    if sensor:
        req.append("lens shift by caller")
    if flags["rotor"]:
        req.append("turning blades")
    for k, val in motion.items():
        if val:
            req.append(
                {
                    "orbit": "camera arc",
                    "push": "pull back" if pull else "push in",
                    "spin": "product rotation",
                    "lock": "fixed camera",
                }[k]
            )
    for k, phrase in {
        "plinth": "raised display",
        "wood": "wood surface",
        "stone": "stone surface",
        "sweep": "moving light",
        "float": "floating product",
        "rack": "changing focus",
        "matte": "matte finish",
        "wet": "water beads",
    }.items():
        if flags[k] and (
            k != "wet"
            or kind in {"can", "flask", "bottle", "serum", "perfume", "pump", "jar", "mug"}
        ):
            req.append(phrase)
    if glass:
        req.append("glass vessel")
    for pat, miss in {
        r"\b(?:splash\w*|pours?|pouring|drips?|dripping|sprays|spritz|mist|foam|steam|smoke|vapor|bubbles|ripples?|running water|splatter)\b": "fluid or particle effects",
        r"\b(?:fingers?|wearing|held by|(?:hand|hands) (?:holds?|touch\w*|reach\w*|grip\w*|press\w*|lift\w*|turn\w*|pick\w*)|(?:in|by) (?:a |the |one |two )?hands?|hand holding)\b": "human interaction",
        r"\b(?:petals?|flowers?|fruit|lemons?|ice cubes?|leaves|beans|pebbles?|rocks|cloth|silk|fabric drape|books|plants?)\b": "surrounding props",
        r"\b(?:two|three|pair of|row of|collection of|several|multiple) (?:[a-z-]+ ){0,3}(?:products|items|bottles|cans|boxes|jars|tubes|flasks|mugs|vases|lamps|fans|watches|pens|speakers|phones|kettles|candles|cameras)\b": "additional products",
        r"\b(?:exploded|explodes|disassemb\w*|assembly|morph\w*|transform\w*|cross.section)\b": "assembly or transformation",
        r"\b(?:scene cut|cuts? to|montage|split.screen)\b": "multiple shots",
        r"\b(?:logo|brand name|branded|exact text|engraved)\b": "exact brand artwork",
        r"\b(?:beach|mountains?|city|forest(?! green)|kitchen|bathroom|living room|cafe)\b": "detailed location",
        r"\b(?:rolls?|rolling|bounces?|tumbles?|lands?|(?:product|bottle|can|mug|box|phone|hero) (?:falls?|slides? (?:in|out|across)))\b": "free body dynamics",
        r"\b(?:oscillat\w*|fan head (?:pans?|tilts?))\b": "head oscillation",
        r"\b(?:tilts?|pans?|trucks?|cranes?|camera slides?) (?:the camera |smoothly |slowly )?(?:left|right|up|down|sideways)\b": "camera travel outside orbit or dolly",
        r"\b(?:lamp|bulb|light) (?:turns?|switches?|fades?) (?:on|off)\b": "changing illumination",
    }.items():
        if miss == "exact brand artwork" and flags["plain"] and not has("engraved|exact text"):
            continue
        if miss == "camera travel outside orbit or dolly" and sensor:
            continue
        if has(pat) and not has(r"(?:no|without) (?:a |any )?(?:" + pat + r")"):
            missing.append(miss)
    if has(
        r"\b(?:backdrop|background) (?:smoothly |slowly )?(?:rotat\w*|turn\w*|spin\w*|slides?|changes?)\b"
    ):
        missing.append("moving backdrop")
    if has(r"\b(?:exact|identical) (?:copy|replica|model|likeness)\b"):
        missing.append("exact replica")
    if has(
        r"\b(?:beside|alongside|next to|paired with|flanked by) (?:a |an |the |two )?(?:[a-z-]+ ){0,3}(?:vases?|cups?|mugs?|saucers?|books?|kettles?|bottles?|boxes?|jars?|lamps?|cans?|clocks?|watch|pens?|phones?)\b"
    ):
        missing.append("additional products")
    if has(r"\b(?:brick|tiled|striped|patterned|checkered) (?:wall|backdrop|floor|surface)\b"):
        missing.append("patterned set")
    if kind == "bottle" and has(r"\b(?:cork|corked|cork stopper)\b"):
        missing.append("cork stopper")
    if kind == "fan" and has(r"\b(?:ceiling|tower|bladeless|wall mounted|pedestal) fan\b"):
        missing.append("non-table fan structure")
    if kind == "lamp" and has(r"\b(?:floor|wall|pendant|hanging|ceiling|lava) lamp\b"):
        missing.append("non-table lamp structure")
    if kind == "watch" and has(
        r"\b(?:roman numerals|arabic numerals|numbered dial|numbers on the dial)\b"
    ):
        missing.append("numbered dial")
    if kind == "watch" and has(r"\b(?:chronograph|tourbillon|skeleton|subdials?|date window)\b"):
        missing.append("watch complications")
    if has(r"\b(?:checkered|chequered|striped|polka dot|paisley|floral pattern)\b"):
        missing.append("custom surface pattern")
    if (
        name
        and not flags["plain"]
        and kind
        not in {
            "perfume",
            "serum",
            "bottle",
            "can",
            "jar",
            "flask",
            "tube",
            "pump",
            "box",
            "mug",
            "phone",
            "watch",
        }
    ):
        missing.append("custom lettering")
    if flags["tick"]:
        req.append("moving watch hand")
    if kind == "lipstick" and has("cap|lid") and action:
        missing.append("cap travel")
    if kind == "pump" and has(r"\bspray\b"):
        missing.append("trigger sprayer")
    if kind == "can" and action:
        missing.append("changing lid aperture")
    if kind == "pen" and has("fountain"):
        missing.append("split fountain nib")
    if kind == "candle" and flags["lit"] and has("flicker|ignites|lights up"):
        missing.append("animated flame")
    if kind == "tube" and action:
        req.append("suspended tube")
    if flags["wet"] and "water beads" not in req:
        missing.append("surface droplets")
    if flags["press"] and "button travel" not in req:
        missing.append("button travel")
    if has(
        r"\b(?:ribbon(?! of light)|bow|tissue paper|gift wrap|carrying strap|lanyard|straw|cable|cord)\b"
    ) and not has(r"\b(?:no|without) (?:a |any |visible )*(?:straw|cable|cord|bow|ribbon)\b"):
        missing.append("accessory details")
    if (
        has(
            r"\b(?:spraying|dispenses?|spritzes|sprays?|spray cloud|liquid stream|squirts?|vapor|squirting|dropping liquid)\b"
        )
        and "fluid or particle effects" not in missing
        and not has("spray bottle|spray nozzle")
    ):
        missing.append("fluid or particle effects")
    if (
        flags["label"]
        and not name
        and kind
        not in {"can", "perfume", "jar", "serum", "flask", "bottle", "pump", "tube", "mug", "box"}
    ):
        missing.append("product label")
    return {
        "subject": kind,
        "score": score,
        "requirements": req,
        "unhandled": list(dict.fromkeys(missing)),
        "colors": {"body": body, "trim": trim, "back": back, **color},
        "flags": flags,
        "finishes": finishes,
        "shot": shot,
        "lighting": lighting,
        "explicit": sorted(color),
        "glass": glass,
        "motion": motion,
        "window": _timing(t),
        "windows": _windows(t),
        "title": name[1] if name and not flags["plain"] else "",
        "text": t,
    }


def _rgb(h):
    if isinstance(h, tuple):
        return h
    base = h if h in _RGB else h.split(" ", 1)[-1]
    value = _RGB.get(base, base if re.fullmatch("[a-f0-9]{6}", base) else "808080")
    c = tuple((int(value[i : i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4))
    if h != base:
        if h.startswith(("light ", "pale ", "soft ", "pastel ")):
            c = tuple(0.39 + 0.61 * v for v in c)
        elif h.startswith(("dark ", "deep ")):
            c = tuple(0.33 * v for v in c)
        elif h.startswith(("warm ", "cool ")):
            c = tuple(
                v * f for v, f in zip(c, (1, 0.92, 0.8) if h.startswith("warm") else (0.8, 0.93, 1))
            )
        elif h.startswith("muted "):
            c = tuple(0.68 * v + 0.32 * sum(c) / 3 for v in c)
    return c


def _bright(h):
    return sum(a * b for a, b in zip(_rgb(h), (0.24, 0.64, 0.12))) > 0.36


class _Studio:
    def __init__(self, bpy, spec, asset, resources):
        import os
        import random

        from mathutils import Vector

        self.b = bpy
        self.V = Vector
        self.random = random.Random(728)
        self.scene = bpy.context.scene
        self.scene.frame_start, self.scene.frame_end = 1, 96
        self.scene.render.fps = 24
        self.scene.render.fps_base = 1
        self.scene.render.resolution_x, self.scene.render.resolution_y = 640, 360
        self.scene.render.pixel_aspect_x = self.scene.render.pixel_aspect_y = 1
        self.scene.unit_settings.system = "METRIC"
        self.spec, self.k, self.t = spec, spec["subject"], spec["text"]
        self.c, self.f, self.motion = spec["colors"], spec["flags"], spec["motion"]
        self.shot = spec.get("shot") or _shot(self.t, self.k)
        self.lighting = spec.get("lighting") or _lighting(self.t)
        self.finishes = spec.get("finishes", {})
        self.explicit = spec.get("explicit", [])
        self.windows = spec.get("windows", {})
        self.default = [1, 96] if len(self.windows) > 1 else spec["window"]
        self.start, self.end = self.windows.get("joint", self.default)
        self.asset, self.directory = asset, os.path.abspath(resources)
        self.external, self.animated, self.hero = [], [], []
        self.scale = {
            "fan": 0.069,
            "lamp": 0.081,
            "vase": 0.055,
            "flask": 0.053,
            "headphones": 0.043,
            "phone": 0.032,
            "earbuds": 0.014,
            "watch": 0.012,
            "can": 0.031,
            "kettle": 0.05,
            "toaster": 0.06,
            "lipstick": 0.019,
            "mouse": 0.026,
            "gamepad": 0.033,
            "jar": 0.021,
            "perfume": 0.024,
            "serum": 0.023,
            "camera": 0.03,
            "mug": 0.029,
        }.get(self.k, 0.04)
        self.root = self.empty("Product • turn axis")
        self.root.scale = (self.scale,) * 3
        self.parent = self.root
        self.height, self.width, self.extra = 4.7, 2.6, 0
        self.front = -11
        self.depth = 1
        self.hue = self.c["body"]
        f = self.f
        self.rough = self.roughness("body", 0.275)
        self.skin = self.mat(
            "Enamel",
            self.hue,
            0.72 if f["metal"] and "opaque" not in self.finishes.get("body", []) else 0.035,
            self.rough,
            grain=0.045,
            pattern="brush" if "brushed" in self.finishes.get("body", []) else None,
        )
        self.metal = self.mat(
            "Anodized shell",
            self.hue,
            0.13 if f["matte"] or "opaque" in self.finishes.get("body", []) else 0.78,
            self.rough,
            grain=0.065,
            pattern="brush" if "brushed" in self.finishes.get("body", []) else None,
        )
        self.trim = self.part("trim", self.c["trim"], 0.21, "Edge finish")
        self.steel = self.mat("Machined aluminium", "ced2d7", 0.94, 0.235, grain=0.09)
        self.black = self.mat("Soft touch", "111319", 0.07, 0.49, grain=0.13)
        self.dark = self.mat("Obsidian", "0d1016", 0.32, 0.135)
        self.white = self.mat("Porcelain", "f8f6f1", 0.03, 0.22)
        self.ink = self.mat(
            "Print", self.c.get("ink", "17212b" if _bright(self.hue) else "fff3da"), 0.12, 0.36
        )
        self.led = self.mat("Pilot light", "72faff", 0.1, 0.18, emit=2.8)
        self.glass = self.mat("Optical glass", "f6fbff", 0, 0.045, trans=0.99)
        self.gold = self.mat("Warm alloy", "ecb768", 0.92, 0.22)
        self.label = self.spec["title"]
        self.plain = f["plain"]

    def roughness(self, role, fallback):
        cues = self.finishes.get(role, [])
        if "matte" in cues:
            return 0.49
        if "brushed" in cues:
            return 0.275
        if "gloss" in cues:
            return 0.126
        return fallback

    def part(self, role, default, rough=0.26, name=None):
        cues = self.finishes.get(role, [])
        hue = self.c.get(role, default)
        if not isinstance(hue, str):
            if not cues:
                return default
            hue = tuple(default.diffuse_color[:3])
        metallic = "metal" in cues or hue in {
            "gold",
            "chrome",
            "brass",
            "rose gold",
            "silver",
            "steel",
            "aluminum",
            "titanium",
            "copper",
            "bronze",
            "gunmetal",
        }
        brushed = "brushed" in cues
        return self.mat(
            name or role.title() + " finish",
            hue,
            0.92 if metallic and "opaque" not in cues else 0.045,
            self.roughness(role, rough),
            grain=0.085 if brushed else 0.025,
            pattern="brush" if brushed else None,
        )

    def has(self, p):
        return bool(re.search(p, self.t))

    def image(self, name):
        import os

        img = self.b.data.images.load(os.path.join(self.directory, name))
        img.pack()
        self.external.append(name)
        return img

    def mat(self, name, hue, metal=0, rough=0.32, trans=0, grain=0, emit=0, pattern=None):
        m = self.b.data.materials.new(name)
        rgb = (*_rgb(hue), 1)
        m.diffuse_color = rgb
        m.use_nodes = True
        n, link = m.node_tree.nodes, m.node_tree.links.new
        bs = n.get("Principled BSDF")
        for key, val in {
            "Base Color": rgb,
            "Roughness": rough,
            "Metallic": metal,
            "IOR": 1.46,
            "Transmission Weight": trans,
            "Coat Weight": 0.13 if rough < 0.35 else 0.02,
            "Coat Roughness": 0.13,
            "Emission Color": rgb,
            "Emission Strength": emit,
        }.items():
            bs.inputs[key].default_value = val
        if grain or pattern:
            uv = n.new("ShaderNodeTexCoord")
            uv.location = (-1150, 0)
            noise = n.new("ShaderNodeTexNoise")
            noise.location = (-660, 0)
            noise.inputs["Scale"].default_value = 155 if not pattern else 4
            noise.inputs["Detail"].default_value = 3
            link(uv.outputs["Generated"], noise.inputs["Vector"])
            factor = noise.outputs["Fac"]
            if pattern == "brush":
                vec = n.new("ShaderNodeVectorMath")
                vec.operation = "MULTIPLY"
                vec.location = (-940, 0)
                vec.inputs[1].default_value = (0.9, 0.9, 82)
                link(uv.outputs["Generated"], vec.inputs[0])
                link(vec.outputs[0], noise.inputs[0])
                for port in ("Anisotropic", "Anisotropic IOR Level", "Anisotropy"):
                    socket = bs.inputs.get(port)
                    if socket is not None:
                        socket.default_value = 0.42
                        break
            elif pattern:
                vec = n.new("ShaderNodeVectorMath")
                vec.operation = "MULTIPLY"
                vec.location = (-940, 0)
                vec.inputs[1].default_value = (1.8, 14, 2) if pattern == "wood" else (3.4, 3.4, 3.4)
                link(uv.outputs["Generated"], vec.inputs[0])
                link(vec.outputs[0], noise.inputs[0])
                if pattern == "wood" and self.asset == "hybrid":
                    tex = n.new("ShaderNodeTexImage")
                    tex.image = self.image("wood.jpg")
                    tex.location = (-645, 330)
                    vec.inputs[1].default_value = (4, 4, 4)
                    link(vec.outputs[0], tex.inputs[0])
                    factor = tex.outputs[0]
                    mix = n.new("ShaderNodeMixRGB")
                    mix.blend_type = "MULTIPLY"
                    mix.inputs[0].default_value = 0.7
                    mix.inputs[2].default_value = rgb
                    mix.location = (-300, 220)
                    link(factor, mix.inputs[1])
                    link(mix.outputs[0], bs.inputs[0])
                else:
                    ramp = n.new("ShaderNodeValToRGB")
                    ramp.location = (-380, 345)
                    a, b = ramp.color_ramp.elements
                    a.position, b.position = (0.36, 0.68) if pattern == "wood" else (0.49, 0.54)
                    a.color = (*(0.62 * v for v in rgb[:3]), 1)
                    b.color = rgb
                    if pattern == "stone":
                        noise.inputs["Distortion"].default_value = 0.36
                        a.color = b.color
                        ramp.color_ramp.elements.new(0.513).color = (
                            *(0.56 * v for v in rgb[:3]),
                            1,
                        )
                    link(factor, ramp.inputs[0])
                    link(ramp.outputs[0], bs.inputs[0])
            bump = n.new("ShaderNodeBump")
            bump.location = (-285, -110)
            bump.inputs["Strength"].default_value = grain or 0.08
            bump.inputs["Distance"].default_value = self.scale * (
                0.015 if pattern in {"wood", "stone"} else 0.002
            )
            link(factor, bump.inputs["Height"])
            link(bump.outputs[0], bs.inputs["Normal"])
        return m

    def obj(self, name, data, loc, parent=None):
        o = self.b.data.objects.new(name, data)
        self.scene.collection.objects.link(o)
        o.parent = parent if parent is not None else getattr(self, "parent", None)
        o.location = loc
        return o

    def empty(self, name, loc=(0, 0, 0)):
        o = self.obj(name, None, loc)
        o.empty_display_size = 0.25
        return o

    def mesh(self, name, verts, faces, mat, loc=(0, 0, 0), smooth=True):
        me = self.b.data.meshes.new(name)
        me.from_pydata(verts, [], faces)
        me.update()
        if smooth:
            me.polygons.foreach_set("use_smooth", [True] * len(faces))
        me.materials.append(mat)
        o = self.obj(name, me, loc)
        if self.parent and self.parent != getattr(self, "stage", None):
            self.hero.append(o.name)
        return o

    def bevel(self, o, w, segments=5):
        if w:
            mod = o.modifiers.new("Milled edges", "BEVEL")
            mod.width, mod.segments = w, segments
            mod.limit_method = "ANGLE"
            mod.angle_limit = 0.48
            mod.harden_normals = True
            o.modifiers.new("Face normals", "WEIGHTED_NORMAL")
        return o

    def box(self, name, loc, dims, mat, b=0.04, rot=None):
        x, y, z = [v / 2 for v in dims]
        v = [
            (i * x, j * y, k * z) for k in (-1, 1) for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        ]
        faces = [
            (3, 2, 1, 0),
            (4, 5, 6, 7),
            *((i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)),
        ]
        o = self.mesh(name, v, faces, mat, loc)
        if rot:
            o.rotation_euler = rot
        return self.bevel(o, min(b, 0.49 * min(dims)), 7 if b > 0.14 else 4)

    def lathe(self, name, profile, mat, loc=(0, 0, 0), n=96, power=1, depth=1, flute=0, seal=True):
        # Profiles travel up the outside and back down the bore, in radius/height pairs.
        vertices, faces = [], []
        for r, z in profile:
            for i in range(n):
                a = math.tau * i / n
                c, s = math.cos(a), math.sin(a)
                radius = r * (1 + flute * math.cos(48 * a))
                vertices.append(
                    (
                        radius * math.copysign(abs(c) ** power, c),
                        depth * radius * math.copysign(abs(s) ** power, s),
                        z,
                    )
                )
        for j in range(len(profile) - 1):
            for i in range(n):
                a, b = j * n + i, j * n + (i + 1) % n
                faces.append((a, b, b + n, a + n))
        last = len(vertices) - n
        if seal:
            faces.extend((tuple(reversed(range(n))), tuple(range(last, last + n))))
        else:
            faces.extend((last + i, last + (i + 1) % n, (i + 1) % n, i) for i in range(n))
        o = self.mesh(name, vertices, faces, mat, loc)
        for p in o.data.polygons[-2:]:
            p.use_smooth = False
        return o

    def cyl(self, name, r, h, z, mat, b=0.018, x=0, y=0, axis="z", n=80):
        o = self.lathe(name, [(r, -h / 2), (r, h / 2)], mat, (x, y, z), n)
        if axis == "y":
            o.rotation_euler.x = math.pi / 2
        elif axis == "x":
            o.rotation_euler.y = math.pi / 2
        return self.bevel(o, min(b, 0.48 * h, 0.48 * r), 4)

    def ball(self, name, loc, r, mat, n=32):
        p = [
            (math.cos(a), math.sin(a))
            for a in [math.pi * (i / (n // 2) - 0.5) for i in range(n // 2 + 1)]
        ]
        o = self.lathe(name, p, mat, loc, n)
        o.scale = (r,) * 3 if isinstance(r, (float, int)) else r
        return o

    def pipe(self, name, pts, w, mat, loop=False, poly=False):
        curve = self.b.data.curves.new(name, "CURVE")
        curve.dimensions = "3D"
        curve.bevel_depth, curve.bevel_resolution = w, 4
        curve.use_fill_caps = True
        s = curve.splines.new("POLY" if poly else "BEZIER")
        points = s.points if poly else s.bezier_points
        points.add(len(pts) - 1)
        for p, co in zip(points, pts):
            p.co = (*co, 1) if poly else co
            if not poly:
                p.handle_left_type = p.handle_right_type = "AUTO"
        s.use_cyclic_u = loop
        curve.materials.append(mat)
        return self.obj(name, curve, (0, 0, 0))

    def ring(self, name, r, z, w, mat, x=0, y=0, axis="z"):
        pts = []
        for i in range(64):
            a = math.tau * i / 64
            u, v = r * math.cos(a), r * math.sin(a)
            pts.append((x + u, y + v, z) if axis == "z" else (x + u, y, z + v))
        return self.pipe(name, pts, w, mat, True, True)

    def text(self, txt, x, y, z, size, mat, angle=0):
        if (
            not txt
            or self.plain
            or (self.label and txt != self.label and (len(txt) > 1 or txt not in self.label))
        ):
            return
        data = self.b.data.curves.new("Typeset " + txt, "FONT")
        data.body, data.size, data.align_x, data.align_y = txt, size, "CENTER", "CENTER"
        data.extrude = 0.0018
        data.bevel_depth = 0.00045
        data.materials.append(mat)
        o = self.obj("Print • " + txt, data, (x, y, z))
        o.rotation_euler = (math.pi / 2, 0, angle)

    def mark(self, title, sub, r, z, width, flat=False, mat=None):
        if self.plain:
            return
        word = self.label or title
        ink = mat or self.ink
        size = min(width / (0.72 * max(2, len(word))), 0.36 * width)
        if flat:
            self.text(word, 0, -r - 0.006, z, size, ink)
        else:
            for i, ch in enumerate(word):
                a = (i - (len(word) - 1) * 0.5) * size * 0.78 / r
                self.text(
                    ch, (r + 0.006) * math.sin(a), -(r + 0.006) * math.cos(a), z, size, ink, a
                )
        if self.label:
            return
        for sign in (-1, 1):
            self.box(
                "Foil dash",
                (sign * 0.083 * width, -r - 0.006, z + size * 0.87),
                (0.125 * width, 0.009, 0.011),
                ink,
                0.004,
            )
        if sub:
            if flat:
                self.text(sub, 0, -r - 0.006, z - size * 0.95, 0.072 * width, ink)
            else:
                for i, ch in enumerate(sub):
                    a = (i - (len(sub) - 1) * 0.5) * 0.051 * width / r
                    self.text(
                        ch,
                        (r + 0.005) * math.sin(a),
                        -(r + 0.005) * math.cos(a),
                        z - size * 0.95,
                        0.072 * width,
                        ink,
                        a,
                    )

    def group(self, name, loc=(0, 0, 0)):
        o = self.empty(name, loc)
        self.parent = o
        return o

    def key(self, o, prop, frame):
        o.keyframe_insert(data_path=prop, frame=frame)
        if o.name not in self.animated:
            self.animated.append(o.name)

    def move(self, o, offset=(0, 0, 0), rot=(0, 0, 0), pulse=False):
        f = self.f
        if not (f["open"] or f["close"] or pulse):
            return
        base, a = self.V(o.location), self.V(o.rotation_euler)
        both = (f["open"] and f["close"]) or pulse
        for i in range(13):
            u = i / 12
            p = (
                (0.5 - 0.5 * math.cos(math.tau * u))
                if both
                else (0.5 - 0.5 * math.cos(math.pi * u))
            )
            if not both and f["close"]:
                p = 1 - p
            frame = self.start + (self.end - self.start) * u
            o.location = base + self.V(offset) * p
            o.rotation_euler = a + self.V(rot) * p
            if any(offset):
                self.key(o, "location", frame)
            if any(rot):
                self.key(o, "rotation_euler", frame)
        self.parent = self.root

    def cap(self, name, z, r, h, mat, travel=0.9, twist=0):
        o = self.group(name + " • joint", (0, 0, z))
        self.cyl(name, r, h, h * 0.5, mat, min(0.065, h * 0.12))
        self.cyl("Lower bevel", r + 0.002, 0.043, 0.058, self.trim)
        if "ribbed" in self.finishes.get("trim", []) or (
            self.k == "jar" and "trim" not in self.explicit
        ):
            for i in range(56):
                a = i * math.tau / 56
                self.cyl(
                    "Grip flute",
                    0.011,
                    h * 0.65,
                    h * 0.53,
                    mat,
                    0.004,
                    r * math.cos(a),
                    r * math.sin(a),
                    n=8,
                )
        self.move(o, (0, 0, travel), (0, 0, twist))
        self.parent = self.root
        if self.f["open"] or self.f["close"]:
            self.extra = travel
        return o

    def beads(self, r, lo, hi, power=1, depth=1):
        if not self.f["wet"]:
            return
        rng = self.random
        for _ in range(135):
            a = rng.uniform(-2.9, 2.9)
            z = rng.uniform(lo, hi)
            if abs(a) < 0.85 and abs(z - (lo + hi) * 0.5) < 0.56:
                continue
            w = 0.012 + 0.052 * rng.random() ** 3
            x, y = math.sin(a), -math.cos(a)
            loc = (
                r * math.copysign(abs(x) ** power, x),
                r * depth * math.copysign(abs(y) ** power, y),
                z,
            )
            self.ball("Condensate", loc, (w, w, w * 1.21), self.glass, 12)

    def vessel(self):
        k, f = self.k, self.f
        square = f["square"] or (k == "perfume" and not f["round"])
        power, d = (0.30, 0.62) if square else (1, 1)
        r, top, neck, shoulder = {
            "perfume": (1.49, 2.75, 0.37, 0.18),
            "serum": (1, 2.9, 0.46, 0.29),
            "bottle": (0.96, 3.4, 0.34, 0.79),
            "pump": (1.07, 3.65, 0.44, 0.35),
            "jar": (1.59, 1.92, 1.44, 0.13),
            "candle": (1.38, 2.65, 1.28, 0.07),
            "flask": (1, 4.1, 0.74, 0.34),
        }[k]
        if f["slim"]:
            r *= 0.84
            neck = min(neck, r - 0.06)
        if k == "flask" and self.has("mug|tumbler|cup"):
            neck, shoulder = r - 0.04, 0.1
        if k == "flask" and self.has("rounded|sloping|curved|soft shoulders"):
            neck, shoulder = r * 0.62, 0.48
        if self.has(r"\b(?:squat|short|stubby|wide) (?:\w+ ){0,2}(?:bottle|flask|jar)\b"):
            top *= 0.79
        self.width, self.depth = r * 2, r * d
        self.front = -14 if square else -7
        lip = top + (0.08 if k == "candle" else 0.23)
        side = top - shoulder
        outer = [
            (r - 0.18, 0),
            (r - 0.09, 0.009),
            (r - 0.038, 0.045),
            (r - 0.009, 0.104),
            (r, 0.19),
            (r, side),
            (r - 0.012, side + shoulder * 0.27),
            (r - 0.045, side + shoulder * 0.5),
            (r - (r - neck) * 0.37, side + shoulder * 0.79),
            (neck + 0.045, top - 0.025),
            (neck, top),
            (neck, lip - 0.035),
            (neck - 0.009, lip),
            (neck - 0.045, lip + 0.008),
        ]
        inner = [
            (neck - 0.076, lip - 0.012),
            (neck - 0.076, top - 0.065),
            (r - 0.145, side - 0.02),
            (r - 0.118, side - 0.11),
            (r - 0.118, 0.36),
            (r - 0.16, 0.26),
            (r - 0.235, 0.235),
        ]
        clear = f["clear"] or "liquid" in self.c
        transparent = self.spec["glass"]
        mat = self.metal if k == "flask" and f["metal"] else self.skin
        if transparent:
            tint = "f6fafa" if clear else tuple(0.54 + 0.46 * v for v in _rgb(self.hue))
            mat = self.mat(
                "Blown glass", tint, 0, 0.27 if f["frost"] or f["matte"] else 0.055, 0.96
            )
        rib = f["ribbed"] and k not in {"jar", "flask"}
        self.lathe(
            "Reservoir",
            outer + inner,
            mat,
            n=240 if rib else 128,
            power=power,
            depth=d,
            flute=0.009 if rib else 0,
        )
        if (transparent or k in {"jar", "candle"}) and not self.has(
            r"\b(?:empty|unfilled|no liquid)\b"
        ):
            fill = self.c.get("liquid", "edf5f7" if f["clear"] else self.hue)
            liquid = self.mat("Infusion", fill, 0.025, 0.16 if f["frost"] else 0.075, 0.58)
            cream = self.mat("Wax or balm", "ffecd1", 0, 0.51)
            self.lathe(
                "Contents",
                [
                    (r - 0.25, 0.238),
                    (r - 0.165, 0.264),
                    (r - 0.123, 0.36),
                    (r - 0.123, side - 0.15),
                    (r - 0.134, side - 0.129),
                    (r - 0.17, side - 0.148),
                ],
                cream if k in {"jar", "candle"} else liquid,
                power=power,
                depth=d,
            )
            if k in {"pump", "perfume", "serum"}:
                self.cyl("Dip tube", 0.038, top - 0.33, (top + 0.41) / 2, self.glass)
        self.beads(r, 0.25, side - 0.1, power, d)
        if f["label"] or (transparent and k != "candle" and not f["plain"]):
            if not self.plain:
                label = self.mat(
                    "Cotton label",
                    "fbf3dc" if not self.has("black label") else "16171a",
                    0,
                    0.55,
                    grain=0.13,
                )
                ink = self.dark if not self.has("black label") else self.white
                if square:
                    self.box(
                        "Cartouche",
                        (0, -r * d - 0.012, side * 0.54),
                        (1.43 * r, 0.03, side * 0.55),
                        label,
                        0.013,
                    )
                    self.mark(
                        "A U R E" if k == "perfume" else "SOLA",
                        "Nº  07   /   PARIS",
                        r * d + 0.028,
                        side * 0.565,
                        r * 1.07,
                        True,
                        ink,
                    )
                else:
                    self.cyl("Paper stock", r + 0.009, side * 0.56, side * 0.547, label, 0.003)
                    self.mark("SOLA", "N°  07", r + 0.009, side * 0.57, r * 1.29, False, ink)
                    self.ring("Foil rule", r + 0.011, side * 0.334, 0.009, self.gold)
        elif k != "candle":
            self.mark("MIRA", "S T U D I O", r * d, side * 0.54, r * 1.25, square)
        self.height = lip
        if k == "candle":
            self.cyl("Cotton wick", 0.031, 0.34, side - 0.007, self.black)
            if f["lit"]:
                fire = self.mat("Fire", "ff9b2c", emit=6)
                self.lathe(
                    "Flame",
                    [
                        (0.014, side + 0.07),
                        (0.106, side + 0.17),
                        (0.08, side + 0.32),
                        (0.002, side + 0.61),
                    ],
                    fire,
                )
                self.height += 0.5
            elif self.has("lid|cap"):
                self.cap("Candle cover", lip, r, 0.2, self.trim)
                self.height += 0.2
        elif k in {"jar", "flask", "bottle"}:
            h = 0.54 if k == "jar" else 0.73 if k == "flask" else 0.49
            if k == "bottle" and not f["square"]:
                self.cyl("Bottle finish", neck, 0.68, lip + 0.27, mat, 0.032)
                lip += 0.58
            if self.has(r"\b(?:uncapped|capless|lidless|(?:no|without) (?:a )?(?:cap|lid))\b"):
                self.height = lip
                return
            self.cyl("Neck gasket", neck + 0.013, 0.055, lip - 0.084, self.black)
            for i in range(3):
                self.ring("Thread", neck + 0.005, lip - 0.045 + i * 0.028, 0.012, self.trim)
            self.cap(
                "Screw lid",
                lip - 0.04,
                r + 0.012 if k == "jar" else neck + 0.073,
                h,
                self.trim
                if k != "flask" or "trim" in self.explicit or "trim" in self.finishes
                else self.black,
                1,
                -math.tau,
            )
            self.height = lip + h - 0.04
        elif k == "serum":
            self.cyl("Tamper ring", neck + 0.081, 0.12, lip - 0.173, self.trim)
            o = self.group("Pipette • joint", (0, 0, lip - 0.103))
            self.cyl("Dropper collar", neck + 0.08, 0.57, 0.285, self.trim, 0.04)
            self.ring("Shadow line", neck + 0.078, 0.093, 0.011, self.black)
            self.lathe(
                "Rubber bulb",
                [
                    (0.32, 0.55),
                    (0.296, 0.64),
                    (0.267, 1.15),
                    (0.245, 1.23),
                    (0.16, 1.32),
                    (0.07, 1.35),
                ],
                self.white
                if self.has("white (?:rubber |silicone )?(?:bulb|dropper)|white cap")
                or _bright(self.hue)
                else self.black,
            )
            self.lathe(
                "Pipette",
                [(0.035, -1.85), (0.082, -1.8), (0.098, -1.62), (0.098, 0.01)],
                self.glass,
            )
            self.move(o, (0, 0, 1.54), (0, 0, math.tau))
            self.extra = 1.54 if f["open"] or f["close"] else 0
            self.height = lip + 1.25
        else:
            self.cyl("Ferrule", neck + 0.105, 0.34, lip - 0.07, self.trim, 0.025)
            self.ring("Seal", neck + 0.095, lip + 0.093, 0.014, self.black)
            self.cyl("Stem", 0.17, 0.32, lip + 0.242, self.steel)
            button = self.group("Actuator", (0, 0, lip + 0.24))
            self.cyl("Actuator crown", 0.313, 0.46, 0.23, self.trim)
            if k == "pump":
                self.pipe(
                    "Spout",
                    [(0, 0, 0.36), (0.53, 0, 0.39), (1.06, 0, 0.35), (1.24, 0, 0.24)],
                    0.109,
                    self.trim,
                )
                self.cyl("Outlet", 0.064, 0.024, 0.165, self.black, x=1.25)
            else:
                self.cyl("Atomizer aperture", 0.086, 0.024, 0.245, self.black, y=-0.31, axis="y")
                self.cyl("Jet", 0.043, 0.026, 0.245, self.steel, y=-0.322, axis="y")
            self.parent = self.root
            if f["press"]:
                self.move(button, (0, 0, -0.133), pulse=True)
            self.height = lip + 0.7
            if (
                k == "perfume"
                and not f["press"]
                and not self.has("uncapped|without (?:a )?cap|no cap|exposed")
            ):
                cap = self.trim if "trim" in self.explicit or "trim" in self.finishes else self.dark
                o = self.group("Stopper • joint", (0, 0, lip + 0.11))
                self.lathe(
                    "Hollow stopper",
                    [
                        (0.61, 0),
                        (0.644, 0.028),
                        (0.644, 0.942),
                        (0.615, 0.986),
                        (0.58, 1),
                        (0.012, 1),
                        (0.012, 0.903),
                        (0.49, 0.903),
                        (0.49, 0.02),
                        (0.51, 0),
                        (0.61, 0),
                    ],
                    cap,
                    power=0.32 if "square" in self.finishes.get("trim", []) else 1,
                )
                self.ring("Crown inlay", 0.642, 0.112, 0.015, self.trim)
                self.cyl("Crown seal", 0.24, 0.015, 1, self.trim)
                self.move(o, (0, 0, 1.24), (0, 0, 0.5))
                self.height = lip + 1.11
                self.extra = 1.24 if f["open"] or f["close"] else 0
        self.parent = self.root

    def can(self):
        r = 0.968 if self.f["slim"] else 1.17
        h = 4.56
        self.width, self.height, self.depth, self.front = 2 * r, h + 0.08, r, -4
        self.lathe(
            "Drawn aluminium",
            [
                (r - 0.29, 0.014),
                (r - 0.21, 0.01),
                (r - 0.19, 0.026),
                (r - 0.165, 0.103),
                (r - 0.06, 0.218),
                (r - 0.012, 0.308),
                (r, 0.39),
                (r, h - 0.49),
                (r - 0.012, h - 0.406),
                (r - 0.049, h - 0.318),
                (r - 0.15, h - 0.194),
                (r - 0.195, h - 0.09),
                (r - 0.19, h),
            ],
            self.metal,
        )
        for z, rad, w in [
            (0.045, r - 0.204, 0.048),
            (0.163, r - 0.117, 0.012),
            (h - 0.045, r - 0.198, 0.034),
            (h, r - 0.164, 0.057),
        ]:
            self.ring("Rolled seam", rad, z, w, self.steel)
        self.cyl("Lid", r - 0.166, 0.083, h - 0.073, self.steel, 0.028)
        self.ring("Countersink", r - 0.277, h - 0.03, 0.018, self.steel)
        self.ball(
            "Scored panel",
            (0, -0.37, h - 0.028),
            (0.302, 0.367, 0.009),
            self.black if self.f["open"] else self.trim,
        )
        self.cyl("Rivet", 0.08, 0.035, h - 0.015, self.steel)
        o = self.group("Tab hinge", (0, 0, h - 0.012))
        self.pipe(
            "Pull tab",
            [
                (-0.17, -0.17, 0.02),
                (-0.191, 0.3, 0.02),
                (0, 0.51, 0.02),
                (0.191, 0.3, 0.02),
                (0.17, -0.17, 0.02),
            ],
            0.064,
            self.steel,
            True,
        )
        self.box("Tab bridge", (0, 0.022, 0.016), (0.34, 0.28, 0.061), self.steel, 0.03)
        self.move(o, rot=(1.23, 0, 0))
        self.parent = self.root
        if not self.plain:
            self.mark("FIZZ", "S P A R K", r, 2.58, r * 1.68)
            for z, w in [(0.64, 0.012), (0.7, 0.025), (3.73, 0.009)]:
                self.ring("Printed rule", r, z, w, self.ink)
            for j in range(3):
                pts = []
                for i in range(101):
                    a = math.tau * i / 100
                    pts.append(
                        (
                            (r + 0.002) * math.sin(a),
                            -(r + 0.002) * math.cos(a),
                            1.37 + 0.115 * j + 0.245 * math.sin(3 * a + 0.4 * j),
                        )
                    )
                self.pipe("Wave ink", pts, 0.023, self.ink, True, True)
            self.text("330", 0, -r - 0.012, 0.93, 0.127, self.ink)
        self.beads(r, 0.42, h - 0.5)

    def stage_set(self):
        b, c, f = self.b, self.c, self.f
        self.parent = None
        self.stage = self.empty("Studio • set")
        self.stage.scale = (self.scale,) * 3
        self.parent = self.stage
        surf = c.get(
            "surface",
            "walnut" if f["wood"] else "ivory" if f["stone"] and _bright(c["back"]) else c["back"],
        )
        pattern = "wood" if f["wood"] else "stone" if f["stone"] else None
        material = self.mat(
            "Tabletop",
            surf,
            0.32 if f["mirror"] else 0.03,
            0.125 if f["mirror"] else 0.68 if "matte" in self.finishes.get("surface", []) else 0.52,
            grain=0.11 if pattern else 0.024,
            pattern=pattern,
        )
        unified = not pattern and surf == c["back"] and not f["mirror"]
        back = material if unified else self.mat("Sweep", c["back"], rough=0.77, emit=0.1)
        # Outside faces transmit camera rays when a long-lens dolly crosses the cove.
        nodes, link = back.node_tree.nodes, back.node_tree.links.new
        mix = nodes.new("ShaderNodeMixShader")
        mix.location = (400, 90)
        geo = nodes.new("ShaderNodeNewGeometry")
        geo.location = (0, 600)
        clear = nodes.new("ShaderNodeBsdfTransparent")
        clear.location = (110, 335)
        link(geo.outputs["Backfacing"], mix.inputs[0])
        link(nodes["Principled BSDF"].outputs[0], mix.inputs[1])
        link(clear.outputs[0], mix.inputs[2])
        output = nodes.get("Material Output")
        output.location = (650, 80)
        link(mix.outputs[0], output.inputs[0])
        if not unified:
            self.cyl("Stage floor", 9.01, 0.24, -0.12, material, 0.009, n=128)
        # The normals of the curved set face the subject throughout a full orbit.
        verts, faces = [], []
        curve = [
            (9 + 3.6 * math.sin(i * math.pi / 32), 3.6 * (1 - math.cos(i * math.pi / 32)))
            for i in range(17)
        ]
        curve.append((12.6, 26))
        if unified:
            faces.append(tuple(reversed(range(128))))
        for j, (r, z) in enumerate(curve):
            for i in range(128):
                a = i * math.tau / 128
                verts.append((r * math.sin(a), r * math.cos(a), z))
                if j:
                    u, v = (j - 1) * 128 + i, (j - 1) * 128 + (i + 1) % 128
                    faces.append((u, v, v + 128, u + 128))
        cove = self.mesh("Infinite cove", verts, faces, back)
        if unified:
            cove.data.polygons[0].use_smooth = False
        base = 0
        if f["plinth"]:
            radius = max(2.46, 0.62 * self.width, 0.96 * self.depth)
            base = 0.34
            if self.has("square (?:pedestal|plinth|podium)|block|slab"):
                self.box(
                    "Riser", (0, 0, base / 2), (radius * 2, radius * 1.72, base), material, 0.045
                )
            else:
                self.cyl(
                    "Turntable", radius, base - 0.04, base * 0.5 + 0.02, material, 0.046, n=144
                )
                self.cyl("Recessed foot", radius - 0.073, 0.064, 0.032, self.black)
                self.ring("Inlay", radius - 0.005, 0.107, 0.009, self.trim)
        if f["float"]:
            base += 0.47
        self.base = base + getattr(self, "rest_raise", 0)
        self.root.location.z = self.base * self.scale
        world = self.scene.world = b.data.worlds.new("Studio ambient")
        world.use_nodes = True
        nodes = world.node_tree.nodes
        bg = nodes.get("Background")
        bg.inputs["Strength"].default_value = 0.32
        bg.inputs[0].default_value = (0.55, 0.6, 0.7, 1)
        if self.asset == "hybrid":
            env = nodes.new("ShaderNodeTexEnvironment")
            env.image = self.image("sky.hdr")
            env.location = (-360, 20)
            world.node_tree.links.new(env.outputs[0], bg.inputs[0])
            bg.inputs[1].default_value = 0.41
        self.parent = None
        scheme = self.lighting
        side = scheme["side"]
        height = {"high": 10.6, "normal": 7.5, "low": 4.8}[scheme["height"]]
        size = 1.15 if scheme["hard"] else 5.5 if scheme["soft"] else 4.1
        target = (0, 0, self.base + self.height * 0.47)
        key_energy = 640 * ((height - target[2]) ** 2 + 33) / 60
        # Orient the rig in screen space at the starting view. Keep it world-fixed after that.
        self.light(
            "Key • silk",
            self.rig(4.9 * side, -3.0, height),
            target,
            key_energy,
            size,
            size * 0.91,
            c.get("light", "fff8ef"),
        )
        self.light(
            "Bounce",
            self.rig(-4 * side, -4, 4.1),
            target,
            105 if _bright(self.hue) else 153,
            4,
            5.1,
            "eef4ff",
        )
        self.light(
            "Edge • softbox",
            self.rig(-3.7 * side, 3.3, 6.5),
            target,
            215 if scheme["soft"] else 352,
            1.8,
            4.5,
            "fffaf5",
        )
        self.light(
            "Halo",
            self.rig(0, 5.2, 5.3),
            self.rig(0, 12, 2.1),
            390 if _bright(c["back"]) else 565,
            7.3,
            6.8,
            "fffdf9",
        )
        # A separate specular card controls reflection width independently of shadow softness.
        width = 0.53 if scheme["strip"] else 3.9 if scheme["broad"] else 1.18
        strip = self.light(
            "Reflection • strip",
            self.rig(3.7 * side, -4.1, target[2] + 0.95),
            target,
            240 * width**0.64,
            width,
            max(5.8, self.height * 1.5),
            c.get("light", "ffffff"),
        )
        strip.visible_diffuse = False
        self.sweep = strip if f["sweep"] else None
        if self.k == "candle" and f["lit"]:
            self.light("Wick", (0, 0, base + 2.87), (0, 0, 0), 8, 0.15, 0.15, "ff7a1b", True)

    def rig(self, x, y, z):
        a = math.radians(self.front)
        return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a), z

    def light(self, name, loc, target, power, w, h, hue, point=False):
        data = self.b.data.lights.new(name, "POINT" if point else "AREA")
        if not point:
            data.shape = "RECTANGLE"
            data.size, data.size_y = w * self.scale, h * self.scale
        else:
            data.shadow_soft_size = w * self.scale
        data.energy = power * self.scale**2
        data.color = _rgb(hue)
        o = self.obj(name, data, self.V(loc) * self.scale)
        o.rotation_euler = (self.V(target) - self.V(loc)).to_track_quat("-Z", "Y").to_euler()
        return o

    def bounds(self):
        """Read evaluated vertices without baking modifiers or replacing editable curves."""
        import numpy as np

        clouds = []
        detail = []
        feature = self.shot["feature"]
        names = {
            "grill": "Front guard|Grille|Hub",
            "grille": "Front guard|Grille|Hub",
            "rotor": "Blade|Hub",
            "blades": "Blade|Hub",
            "hub": "Hub",
            "cap": "Stopper|Screw lid|Cap$|Dropper collar|Rubber bulb",
            "stopper": "Stopper",
            "lid": "Lid|Screw lid|Cover|Flip top",
            "face": "Dial|Bezel|Display",
            "dial": "Dial|Bezel",
            "lens": "Lens barrel|Front element|Camera lens",
            "label": "Cartouche|Paper stock|Printed patch|Print",
            "spout": "Spout|Gooseneck",
            "rim": "Lip|Rolled seam|Rim",
            "shade": "Shade",
            "top": "Screw lid|Stopper|Lid|Cap|Bezel",
            "sprayer": "Actuator|Jet",
            "nozzle": "Actuator|Spout",
        }
        frames = [1]
        if self.extra:
            frames.extend([round((self.start + self.end) / 2), self.end])
        for frame in frames:
            self.scene.frame_set(frame)
            graph = self.b.context.evaluated_depsgraph_get()
            for obj in self.root.children_recursive:
                if obj.type not in {"MESH", "CURVE", "FONT"}:
                    continue
                ob = obj.evaluated_get(graph)
                mesh = ob.data if ob.type == "MESH" else ob.to_mesh()
                vertices = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
                mesh.vertices.foreach_get("co", vertices)
                if ob.type != "MESH":
                    ob.to_mesh_clear()
                if not len(vertices):
                    continue
                world = np.asarray(ob.matrix_world, dtype=np.float32) / self.scale
                xyz = vertices.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
                clouds.append(xyz)
                if feature and re.search(names.get(feature, feature), obj.name, re.IGNORECASE):
                    detail.append(xyz)
        self.scene.frame_set(1)
        xyz = np.concatenate(clouds)
        return xyz, np.concatenate(detail) if detail else None

    def framing(self, data, e):
        """Fit perspective support planes over the travel range and all closure poses."""
        import numpy as np

        xyz, detail = self.bounds()
        m, s = self.motion, self.shot
        travel = m["orbit"] - m["spin"]
        turns = math.ceil(abs(travel) / 12)
        angles = [math.radians(self.front + travel * i / max(1, turns)) for i in range(turns + 1)]
        sine, cosine = math.sin(e), math.cos(e)
        fx, fy = 2 * data.lens / 36, 2 * data.lens / 20.25

        def fit(points, coverage):
            mid = (points.max(0) + points.min(0)) * 0.5
            if turns:
                mid[0:2] = 0
            x, y, z = (points - mid).T
            distance = 0
            for a in angles:
                ca, sa = math.cos(a), math.sin(a)
                lateral = x * ca + y * sa
                depth = x * sa - y * ca
                vertical = z * cosine - depth * sine
                near = depth * cosine + z * sine
                extent = np.maximum(np.abs(lateral) * fx, np.abs(vertical) * fy)
                distance = max(distance, float(np.max(near + extent / coverage)))
            return self.V(mid), distance

        full = 0.68 if s["wide"] else 0.81 if s["full"] else 0.84
        if s["tight"] and not m["push"] and not s["full"]:
            full = 0.91
        center, distance = fit(xyz, full)
        if self.f["plinth"]:
            center.z -= 0.08
            distance *= 1.055
        far = (center, distance)
        near = far
        if (s["tight"] or s["feature"]) and (m["push"] or not s["full"]):
            if detail is not None and not turns:
                close, dist = fit(detail, 0.96)
                near = (close, max(dist, distance * 0.275))
            else:
                near = (center, distance * (0.51 if self.f["macro"] else 0.64 if m["push"] else 1))
        elif m["push"]:
            near = (center, distance * (0.92 if s["full"] else 0.935))
            far = (center, distance * (1.19 if s["full"] else 1.26))
        if not m["push"]:
            return near, near
        return (near, far) if m["push"] < 0 else (far, near)

    def animate(self):
        data = self.b.data.cameras.new("Studio prime")
        cam = self.obj("Camera • dolly", data, (0, 0, 0))
        self.scene.camera = cam
        data.lens = 52 if self.scale < 0.02 else 65
        data.sensor_width = 36
        data.sensor_fit = "HORIZONTAL"
        data.clip_start, data.clip_end = 0.001, 100
        f, m, s = self.f, self.motion, self.shot
        focus = self.empty("Focus • subject")
        data.dof.use_dof = bool((f["rack"] or f["dof"]) and not f.get("sensor"))
        data.dof.focus_object = focus
        data.dof.aperture_fstop = 2.2 if f["rack"] else 5.6
        data.dof.aperture_blades = 9
        elev = 10 if self.height > 3.3 else 16
        if self.k in {"mouse", "gamepad", "earbuds"}:
            elev = 29 if not self.extra else 21
        elif self.k == "can" and (f["open"] or f["close"]):
            elev = 23
        elif self.k in {"watch", "fan", "phone"}:
            elev = 5
        if s["flat"]:
            elev = 66
        if s["level"]:
            elev = 1.5
        if s["low"] or s["high"]:
            elev = 0.25 if s["low"] else 36
        if s["top"]:
            elev = 90
        e = math.radians(elev)
        (first, near), (last, far) = self.framing(data, e)

        def slot(name, u):
            start, stop = self.windows.get(name, self.default)
            return start + (stop - start) * u

        for i in range(33):
            u = i / 32
            p = u * u * (3 - 2 * u)
            frame = slot("camera", u)
            if m["spin"]:
                phase = u if abs(m["spin"]) >= 360 or self.has("constant speed|uniformly") else p
                self.root.rotation_euler.z = math.radians(m["spin"] * phase)
                self.key(self.root, "rotation_euler", slot("spin", u))
            if f["float"]:
                self.root.location.z = (self.base + 0.145 * math.sin(math.tau * u)) * self.scale
                self.root.rotation_euler.x = 0.089 * math.sin(math.tau * u)
                self.key(self.root, "location", frame)
                self.key(self.root, "rotation_euler", slot("spin", u))
            a = math.radians(self.front + m["orbit"] * p)
            vector = self.V((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
            center = first.lerp(last, p)
            distance = near + (far - near) * p
            cam.location = (center + vector * distance) * self.scale
            cam.rotation_euler = (math.pi / 2 - e, 0, a)
            if m["orbit"] or m["push"]:
                self.key(cam, "location", frame)
                if m["orbit"]:
                    self.key(cam, "rotation_euler", frame)
            depth = self.depth * (-1.1 + 2.05 * p if f["rack"] else 0.72 if not s["feature"] else 0)
            focus.location = (center + vector * depth) * self.scale
            if f["rack"] or m["orbit"] or (first != last and data.dof.use_dof):
                self.key(focus, "location", slot("focus", u) if f["rack"] else frame)
            if self.sweep:
                angle = self.lighting["travel"] * (2 * p - 1) * 1.53
                z = self.base + self.height * 0.51
                loc = self.V(self.rig(5.6 * math.sin(angle), -5.6 * math.cos(angle), z + 0.38))
                self.sweep.location = loc * self.scale
                self.sweep.rotation_euler = (
                    (self.V((0, 0, z)) - loc).to_track_quat("-Z", "Y").to_euler()
                )
                self.key(self.sweep, "location", slot("light", u))
                self.key(self.sweep, "rotation_euler", slot("light", u))
        self.scene.frame_set(1)

    def run(self):
        if self.k in {"perfume", "bottle", "pump", "serum", "flask", "jar", "candle"}:
            self.vessel()
        elif self.k in {"tube", "lipstick", "pen", "flashlight", "toothbrush", "razor"}:
            self.handheld()
        elif self.k in {"mug", "kettle", "toaster"}:
            self.kitchen()
        elif self.k in {"earbuds", "headphones", "speaker"}:
            self.audio()
        elif self.k in {"gamepad", "mouse", "phone", "watch", "camera"}:
            self.devices()
        elif self.k in {"fan", "lamp", "vase"}:
            getattr(self, self.k)()
        elif self.k == "box":
            self.carton()
        else:
            self.can()
        if self.shot["yaw"] is not None:
            self.front = self.shot["yaw"]
        elif self.shot["flat"]:
            self.front = 0
        elif self.motion["orbit"] and abs(self.motion["orbit"]) < 135:
            self.front -= self.motion["orbit"] * 0.5
        if self.shot["flat"]:
            children = list(self.root.children)
            pose = self.group("Resting pose", (0, self.height / 2, 0))
            pose.rotation_euler.x = (
                math.pi / 2 if self.k == "phone" and self.f["rear"] else -math.pi / 2
            )
            if pose.rotation_euler.x < 0:
                pose.location.y *= -1
            for obj in children:
                obj.parent = pose
            self.parent = self.root
            points, _ = self.bounds()
            pose.location.z = -float(points[:, 2].min())
        self.stage_set()
        self.animate()
        return {
            "hero": self.hero,
            "hero_geometry": [
                o.name for o in self.root.children_recursive if o.type in {"MESH", "CURVE", "FONT"}
            ],
            "props": [
                o.name for o in self.stage.children_recursive if o.type in {"MESH", "CURVE", "FONT"}
            ],
            "stage": self.stage.name,
            "animated": self.animated,
            "external": self.external,
            "subject": self.k,
            "camera": self.scene.camera.name,
            "root": self.root.name,
            "meters_per_design_unit": self.scale,
            "motion_frames": self.spec["window"],
            "motion_windows": self.windows,
        }

    def fan(self):
        self.height, self.width, self.depth, self.front = 5.41, 4.16, 1.18, -8
        base = self.part("base", self.skin)
        grille = self.part("grille", self.skin)
        blade = self.part("blades", self.metal)
        self.lathe("Foot", [(1.22, 0), (1.25, 0.025), (1.25, 0.07)], self.black, depth=0.69)
        self.lathe(
            "Oval base",
            [
                (1.24, 0.048),
                (1.37, 0.078),
                (1.39, 0.14),
                (1.31, 0.234),
                (0.96, 0.291),
                (0.35, 0.32),
            ],
            base,
            depth=0.69,
        )
        self.cyl("Speed collar", 0.217, 0.056, 0.29, self.trim, 0.017, y=-0.55)
        self.cyl("Speed selector", 0.19, 0.141, 0.367, self.skin, 0.021, y=-0.55)
        self.box("Detent", (0, -0.669, 0.436), (0.025, 0.094, 0.013), self.ink)
        self.lathe(
            "Column",
            [(0.45, 0.277), (0.427, 0.32), (0.288, 0.48), (0.197, 0.76), (0.194, 3.29)],
            self.skin,
            (0, 0.663, 0),
        )
        self.cyl("Neck ferrule", 0.209, 0.12, 1.109, self.trim, 0.014, y=0.663)
        z = 3.34
        self.cyl("Motor", 0.652, 1.255, z, self.skin, 0.19, y=0.648, axis="y")
        self.cyl("Pivot", 0.281, 1.394, z, self.trim, 0.039, y=0.72, axis="x")
        for i in range(5):
            self.ring("Vent", 0.22 + 0.06 * i, z, 0.014, self.black, y=1.276, axis="y")
        # Pressed blade sections flare and twist towards their rounded tips.
        rotor = self.group("Blade spindle", (0, 0, z))
        count = next(
            (
                n
                for n, w in enumerate(
                    ("zero", "one", "two", "three", "four", "five", "six", "seven")
                )
                if n >= 2 and self.has(r"\b(?:" + w + "|" + str(n) + r")[ -]blade")
            ),
            4,
        )
        for i in range(count):
            vertices, faces = [], []
            for j in range(25):
                t = j / 24
                for k in range(9):
                    v = k / 4 - 1
                    r = 0.237 + 1.54 * t - 0.225 * t * v * v
                    angle = math.tau * i / count + 0.63 * t + (0.69 - 0.17 * t) * v * 4 / count
                    vertices.append(
                        (
                            r * math.sin(angle),
                            0.16 * v + 0.049 * v * v - 0.02 * t,
                            r * math.cos(angle),
                        )
                    )
                    if j and k:
                        idx = j * 9 + k
                        faces.append((idx - 10, idx - 9, idx, idx - 1))
            o = self.mesh("Blade", vertices, faces, blade)
            o.modifiers.new("Airfoil", "SOLIDIFY").thickness = 0.045
            self.bevel(o, 0.017, 3)
        self.cyl("Hub", 0.42, 0.571, 0, blade, 0.078, y=-0.03, axis="y")
        if self.f.get("rotor"):
            for i in range(33):
                rotor.rotation_euler.y = (
                    i * math.tau / 8 * (-1 if self.has("counter.?clockwise") else 1)
                )
                self.key(rotor, "rotation_euler", 1 + 95 * i / 32)
        self.parent = self.root
        # Paired bowed guards leave the blades visible between radial wires.
        for sign in (-1, 1):
            front = sign < 0
            for i in range(36 if front else 18):
                a = i * math.tau / (36 if front else 18)
                points = [
                    (r * math.sin(a), sign * y, z + r * math.cos(a))
                    for r, y in [
                        (0.28, 0.558),
                        (1, 0.536),
                        (1.74, 0.42),
                        (1.95, 0.29),
                        (2.006, 0.07),
                    ]
                ]
                self.pipe(
                    "Front guard" if front else "Rear guard",
                    points,
                    0.014 if front else 0.02,
                    grille,
                )
            for r, y in [(0.413, 0.555), (1.41, 0.495), (1.94, 0.302), (2.005, 0.08)]:
                self.ring(
                    "Grille hoop", r, z, 0.022 if r < 1.9 else 0.039, grille, y=sign * y, axis="y"
                )
        self.ring("Guard binding", 2.01, z, 0.068, self.trim, axis="y")
        self.cyl("Grille medallion", 0.378, 0.18, z, grille, 0.058, y=-0.561, axis="y")
        self.ring("Hub trim", 0.327, z, 0.015, self.trim, y=-0.65, axis="y")
        self.cyl("Hub inset", 0.295, 0.026, z, self.skin, 0.012, y=-0.65, axis="y")

    def lamp(self):
        task = self.has(
            "angled arm|task lamp|articulat|adjustable|architect|reading lamp|desk lamp|gooseneck"
        )
        self.width, self.height, self.depth, self.front = 4.28, 5.47, 1.49, -15
        base = self.part("base", self.skin)
        shade = self.part("shade", self.skin)
        self.cyl("Non-slip pad", 1.067, 0.072, 0.036, self.black)
        self.lathe(
            "Base",
            [
                (1.07, 0.05),
                (1.19, 0.095),
                (1.206, 0.169),
                (1.15, 0.268),
                (0.95, 0.311),
                (0.24, 0.318),
            ],
            base,
        )
        self.ring("Base trim", 1.185, 0.111, 0.018, self.trim)
        self.cyl("Switch bezel", 0.123, 0.056, 0.319, self.trim, x=0.48, y=-0.54)
        self.cyl("Switch", 0.09, 0.074, 0.364, self.black, x=0.48, y=-0.54)
        self.cyl("Foot socket", 0.276, 0.254, 0.392, self.trim, 0.056)
        if task:
            joints = [(0, 0, 0.48), (0.915, 0, 3.539), (-0.986, 0, 4.759)]
            for a, b in itertools.pairwise(joints):
                for sign in (-1, 1):
                    self.pipe(
                        "Arm",
                        [(x, sign * 0.116, z) for x, _, z in (a, b)],
                        0.073,
                        self.skin,
                        poly=True,
                    )
            for x, y, z in joints:
                self.cyl("Joint", 0.19, 0.433, z, self.trim, 0.042, x, y, "y")
                self.cyl("Pivot screw", 0.097, 0.461, z, self.dark, 0.019, x, y, "y")
            joint = self.group("Reflector tilt", joints[-1])
            joint.rotation_euler.y = 0.56
            self.cyl("Socket", 0.272, 0.682, -0.073, self.skin, 0.09)
            self.ring("Socket band", 0.276, -0.218, 0.031, self.trim)
            shape = [
                (1.014, -1.47),
                (1.03, -1.405),
                (0.847, -0.941),
                (0.551, -0.488),
                (0.347, -0.325),
                (0.19, -0.302),
            ]
            bulb = -1.34
        else:
            self.lathe(
                "Stem",
                [(0.221, 0.385), (0.21, 0.529), (0.139, 0.743), (0.139, 3.66), (0.31, 3.92)],
                self.skin,
            )
            self.cyl("Stem collar", 0.165, 0.24, 3.45, self.trim)
            self.group("Shade assembly", (0, 0, 3.97))
            shape = [
                (1.67, -0.38),
                (1.693, -0.334),
                (1.62, 0.19),
                (1.489, 0.56),
                (1.24, 0.897),
                (0.85, 1.169),
                (0.52, 1.261),
                (0.22, 1.315),
                (0.03, 1.318),
            ]
            if self.has("cone|tapered|linen|fabric|drum"):
                shape = [(1.647, -0.39), (1.657, -0.36), (1.188, 1.174), (1.158, 1.198)]
            bulb = -0.24
        self.lathe(
            "Shade", shape + [(r * 0.96, h - 0.018) for r, h in reversed(shape)], shade, seal=False
        )
        self.ring("Rolled shade rim", shape[0][0], shape[0][1], 0.031, self.trim)
        glow = not self.has("switched off|unlit|turned off|lamp off")
        glass = self.mat("Opal diffuser", "ffe4b6", rough=0.38, emit=2.2 if glow else 0)
        self.ball("Opal bulb", (0, 0, bulb), (0.391, 0.391, 0.37), glass, 48)
        if glow:
            self.light(
                "Reading pool",
                (0, 0, (bulb - 0.44) / self.scale),
                (0, 0, (bulb - 2) / self.scale),
                41,
                0.37,
                0.37,
                "ffca8a",
                True,
            )
        self.parent = self.root

    def vase(self):
        self.width, self.height, self.depth, self.front = 3.32, 4.716, 1.66, -12
        body = self.glass if self.spec["glass"] else self.skin
        shape = [
            (0.837, 0),
            (0.92, 0.026),
            (1.03, 0.144),
            (1.379, 0.544),
            (1.576, 1.012),
            (1.656, 1.52),
            (1.623, 2.07),
            (1.433, 2.664),
            (0.913, 3.34),
            (0.641, 3.68),
            (0.559, 3.961),
            (0.558, 4.466),
            (0.626, 4.662),
            (0.616, 4.71),
        ]
        if self.has("cylindrical|straight sided|column"):
            shape = [(1.02, 0), (1.086, 0.041), (1.11, 0.14), (1.11, 4.665), (1.099, 4.71)]
        inside = [(r - 0.084, z) for r, z in reversed(shape[2:])]
        self.lathe("Vase", shape + inside, body, n=240, flute=0.019 if self.f["ribbed"] else 0)
        self.ring(
            "Rim", shape[-1][0] - 0.042, 4.71, 0.043, self.trim if "trim" in self.explicit else body
        )

    def audio(self):
        k = self.k
        if k == "earbuds":
            self.height, self.width, self.depth = 2.72, 4.48, 1.21
            self.front = -19
            # A split superellipsoid puts the hinge directly on the back seam.
            shape = [
                (1.61, 0),
                (1.87, 0.06),
                (2.05, 0.21),
                (2.177, 0.43),
                (2.24, 0.76),
                (2.24, 1.55),
                (2.21, 1.62),
            ]
            self.lathe("Charging cradle", shape, self.skin, power=0.58, depth=0.55)
            self.lathe(
                "Soft gasket",
                [(2.19, 1.61), (2.197, 1.65), (2.18, 1.68)],
                self.black,
                power=0.58,
                depth=0.55,
            )
            self.lathe(
                "Dock insert",
                [(2.09, 1.66), (2.06, 1.71), (2, 1.742)],
                self.skin,
                power=0.58,
                depth=0.55,
            )
            self.cyl("Charge indicator", 0.056, 0.023, 1.26, self.led, y=-1.234, axis="y")
            self.box("Latch", (0, -1.219, 1.594), (0.97, 0.049, 0.071), self.dark, 0.034)
            self.cyl("Clutch", 0.093, 2.26, 1.654, self.trim, y=1.16, axis="x")
            for side in (-1, 1):
                x = 0.985 * side
                self.ball("Magnetic seat", (x, 0, 1.715), (0.818, 0.796, 0.121), self.black)
                bud = self.group("Wireless earbud", (x, 0, 1.69))
                bud.rotation_euler.y = side * 0.24
                self.cyl(
                    "Earbud stem", 0.216, 1.05, -0.021, self.skin, 0.099, x=0.27 * side, y=-0.35
                )
                self.ball("Acoustic pod", (0, 0, 0.374), (0.56, 0.575, 0.512), self.skin, 48)
                self.ball("Ear tip", (-side * 0.456, 0, 0.36), (0.28, 0.389, 0.326), self.skin)
                self.ball(
                    "Mesh vent", (side * 0.108, -0.553, 0.48), (0.237, 0.045, 0.087), self.dark
                )
                self.ball("Mic", (side * 0.303, -0.532, 0.184), (0.033, 0.034, 0.065), self.black)
                self.parent = self.root
            lid = self.group("Case hinge", (0, 1.17, 1.676))
            self.lathe(
                "Lid shell",
                [
                    (2.19, 0),
                    (2.236, 0.047),
                    (2.24, 0.292),
                    (2.205, 0.52),
                    (2.105, 0.735),
                    (1.956, 0.89),
                    (1.78, 0.993),
                    (1.57, 1.04),
                ],
                self.skin,
                (0, -1.17, 0),
                power=0.58,
                depth=0.55,
            )
            self.lathe(
                "Lid lining",
                [(1.99, -0.021), (2.06, 0.002)],
                self.skin,
                (0, -1.17, 0),
                power=0.58,
                depth=0.55,
            )
            for x in (-0.985, 0.985):
                self.ball("Recess lip", (x, -1.17, -0.026), (0.765, 0.76, 0.053), self.trim)
                self.ball("Recess", (x, -1.17, -0.05), (0.735, 0.72, 0.049), self.skin)
            if self.f["open"] or self.f["close"]:
                self.move(lid, rot=(-1.83, 0, 0))
                self.extra = 1.49
            elif not self.has("closed|shut|sealed"):
                lid.rotation_euler.x = -1.84
                self.extra = 1.49
            self.parent = self.root
        elif k == "headphones":
            self.width, self.depth, self.height, self.front = 5.65, 1.12, 5.8, -31
            # Sweep a padded band along a semicircle, with independent rails and cups.
            for name, ri, ro, y, mat in [
                ("Spring steel", 2.334, 2.396, 0.42, self.trim),
                ("Cushioned headband", 2.145, 2.451, 0.494, self.skin),
                ("Headband lining", 2.084, 2.192, 0.431, self.black),
            ]:
                limit = 1.62 if name == "Spring steel" else 1.18
                verts, faces = [], []
                for i in range(65):
                    a = limit * (2 * i / 64 - 1)
                    for r, dy in [(ri, -y), (ro, -y), (ro, y), (ri, y)]:
                        verts.append((math.sin(a) * r, dy, 3.35 + math.cos(a) * r))
                    if i:
                        for j in range(4):
                            u, v = (i - 1) * 4 + j, (i - 1) * 4 + (j + 1) % 4
                            faces.append((u, u + 4, v + 4, v))
                faces.extend([(0, 1, 2, 3), (259, 258, 257, 256)])
                self.bevel(self.mesh(name, verts, faces, mat), min(0.103, (ro - ri) * 0.45))
            for sign in (-1, 1):
                self.box(
                    "Telescoping slide",
                    (sign * 2.356, 0, 3.322),
                    (0.235, 0.681, 0.745),
                    self.skin,
                    0.104,
                )
                self.cyl("Pivot", 0.155, 0.32, 3.075, self.trim, 0.015, 2.379 * sign, axis="x")
                self.pipe(
                    "Fork",
                    [
                        (sign * 2.36, 0, 3.09),
                        (sign * 2.41, -0.64, 2.765),
                        (sign * 2.29, -1.04, 2.21),
                        (sign * 2.15, -1.08, 1.5),
                    ],
                    0.087,
                    self.trim,
                )
                self.pipe(
                    "Rear fork",
                    [
                        (sign * 2.36, 0, 3.09),
                        (sign * 2.41, 0.64, 2.765),
                        (sign * 2.29, 1.04, 2.21),
                        (sign * 2.15, 1.08, 1.5),
                    ],
                    0.087,
                    self.trim,
                )
                cup = self.group("Ear cup joint", (sign * 2.04, 0, 1.519))
                cup.rotation_euler.y = 0.197 * sign
                for name, r, h, x, m, b in [
                    ("Baffle", 1.094, 0.42, 0.021, self.black, 0.105),
                    ("Accent", 1.109, 0.061, 0.208, self.trim, 0.021),
                    ("Housing", 1.09, 0.522, 0.494, self.skin, 0.24),
                    ("Inset ring", 0.875, 0.057, 0.748, self.trim, 0.027),
                    ("Touch plate", 0.833, 0.046, 0.793, self.metal, 0.022),
                    ("Hub", 0.117, 0.026, 0.83, self.trim, 0.01),
                ]:
                    o = self.cyl(name, r, h, 0, m, b, x * sign, axis="x", n=96)
                    o.scale.x = 1.31
                # Closed elliptical cushion with a recessed central bore.
                profile = []
                for j in range(33):
                    a = math.tau * j / 32
                    profile.append((0.852 + 0.274 * math.cos(a), -0.47 + 0.359 * math.sin(a)))
                o = self.lathe("Memory foam", profile, self.black, n=80)
                o.rotation_euler.y = sign * math.pi / 2
                o.scale.x = 1.31
                for x in (-0.68, -0.29):
                    o = self.cyl("Piping", 1.07, 0.014, 0, self.black, 0.005, sign * x, axis="x")
                    o.scale.x = 1.31
                self.cyl("Yoke pin", 0.157, 0.122, 0, self.trim, 0.029, sign * 0.083, -1.086, "y")
                for j in range(7):
                    self.cyl(
                        "Microphone",
                        0.026,
                        0.018,
                        -0.67,
                        self.black,
                        0.004,
                        0.827 * sign,
                        (j - 3) * 0.091,
                        "x",
                        12,
                    )
                self.parent = self.root
        else:
            self.height, self.width, self.depth, self.front = 4.4, 3, 1.5, -21
            fabric = self.mat("Woven acoustic mesh", self.hue, 0.14, 0.56, grain=0.79)
            if self.f["square"] or self.has("bookshelf|rectangular|box speaker"):
                self.box("Cabinet", (0, 0, 2.2), (3, 2.53, 4.4), self.skin, 0.17)
                for z, r in [(1.53, 1.14), (3.414, 0.545)]:
                    self.cyl("Surround", r, 0.168, z, self.black, 0.075, 0, -1.31, "y")
                    self.cyl("Driver", r * 0.856, 0.134, z, fabric, 0.052, 0, -1.38, "y")
                    self.ring("Trim", r * 0.95, z, 0.028, self.trim, 0, -1.396, "y")
                    self.ball("Dome", (0, -1.436, z), (0.33 * r, 0.197, 0.33 * r), self.dark)
            else:
                self.cyl("Acoustic mesh", 1.483, 4.17, 2.21, fabric, 0.183)
                for z in (0.148, 4.25):
                    self.cyl("End bumper", 1.495, 0.285, z, self.skin, 0.126)
                self.ring("Status light", 1.47, 4.12, 0.017, self.led)
                self.cyl("Control panel", 1.24, 0.047, 4.396, self.black)
                for x in (-0.736, 0, 0.736):
                    self.cyl("Tactile control", 0.244, 0.058, 4.439, self.skin, 0.023, x=x)
                    self.box("Mark", (x, 0, 4.471), (0.233, 0.036, 0.007), self.ink)
                    if x > 0:
                        self.box("Plus", (x, 0, 4.471), (0.036, 0.233, 0.007), self.ink)
                self.box("Badge", (0, -1.476, 2.2), (0.89, 0.094, 0.476), self.trim, 0.04)
                self.text("S O N A", 0, -1.529, 2.2, 0.148, self.dark)

    def kitchen(self):
        k = self.k
        if k == "toaster":
            self.width, self.depth, self.height, self.front = 5.86, 1.74, 3.43, -24
            self.box("Foot", (0, 0, 0.196), (5.24, 3.13, 0.39), self.black, 0.16)
            self.box("Body", (0, 0, 1.785), (5.86, 3.47, 3.134), self.skin, 0.557)
            self.box("Top bezel", (0, 0, 3.331), (5.179, 2.869, 0.196), self.trim, 0.096)
            for y in (-0.617, 0.617):
                self.box("Toast slot", (0, y, 3.433), (4.648, 0.78, 0.02), self.black, 0.008)
                for i in range(18):
                    self.box(
                        "Wire guide", ((i - 8.5) * 0.247, y, 3.45), (0.023, 0.73, 0.021), self.steel
                    )
            self.cyl("Browning knob", 0.358, 0.215, 1.27, self.trim, 0.037, 1.817, -1.797, "y")
            for z in (1.03, 1.341, 1.65):
                self.cyl("Button", 0.117, 0.149, z, self.dark, 0.04, 1.095, -1.766, "y")
            self.box("Carriage slot", (-2.931, 0, 2.026), (0.021, 0.14, 1.67), self.black)
            knob = self.box("Lever", (-3.148, 0, 2.641), (0.487, 0.729, 0.256), self.trim, 0.091)
            if self.f["press"]:
                self.move(knob, (0, 0, -1.28), pulse=True)
            self.text("M O D O", -0.841, -1.742, 1.89, 0.251, self.ink)
            return
        if k == "mug":
            self.width, self.depth, self.height, self.front = 4.68, 1.55, 3.24, 17
            self.lathe(
                "Thrown ceramic",
                [
                    (1.12, 0.012),
                    (1.193, 0),
                    (1.261, 0.028),
                    (1.269, 0.133),
                    (1.375, 0.204),
                    (1.443, 0.323),
                    (1.501, 0.594),
                    (1.54, 1.41),
                    (1.558, 3.154),
                    (1.546, 3.206),
                    (1.505, 3.232),
                    (1.46, 3.217),
                    (1.436, 3.179),
                    (1.43, 1),
                    (1.396, 0.735),
                    (1.302, 0.485),
                    (1.17, 0.369),
                    (0.921, 0.31),
                ],
                self.glass if self.spec["glass"] else self.skin,
            )
            self.pipe(
                "Handle",
                [
                    (1.48, 0, 2.653),
                    (2.204, 0, 2.691),
                    (2.573, 0, 2.418),
                    (2.613, 0, 1.843),
                    (2.302, 0, 1.224),
                    (1.437, 0, 0.762),
                ],
                0.195,
                self.part("handle", self.glass if self.spec["glass"] else self.skin),
            )
            if self.f["coffee"]:
                self.cyl(
                    "Brew", 1.431, 0.18, 2.774, self.mat("Coffee", "381606", rough=0.128), 0.006
                )
                self.ring("Crema", 1.402, 2.866, 0.027, self.mat("Crema", "cb9053"))
            if self.f["label"] or self.label:
                self.mark("NOOK", "", 1.561, 1.758, 1.32)
            if self.has(r"\b(?:rim|gilt)\b") or "trim" in self.explicit:
                self.ring("Lip", 1.498, 3.226, 0.024, self.trim)
            self.beads(1.54, 1.11, 3)
            return
        self.width, self.depth, self.height, self.front = 6.31, 1.76, 4.295, 16
        self.cyl("Power base", 1.631, 0.262, 0.132, self.black, 0.072)
        self.cyl("Base ring", 1.684, 0.134, 0.269, self.trim, 0.041)
        self.lathe(
            "Boiler",
            [
                (1.513, 0.315),
                (1.63, 0.349),
                (1.711, 0.479),
                (1.752, 0.77),
                (1.688, 1.508),
                (1.473, 2.768),
                (1.321, 3.391),
                (1.252, 3.563),
                (1.167, 3.618),
                (1.06, 3.618),
                (1.027, 3.576),
                (1.088, 3.441),
                (1.245, 3.18),
            ],
            self.glass if self.spec["glass"] else self.metal if self.f["metal"] else self.skin,
        )
        self.pipe(
            "Loop handle",
            [
                (1.152, 0, 3.254),
                (1.924, 0, 3.36),
                (2.591, 0, 3.129),
                (2.749, 0, 2.44),
                (2.604, 0, 1.154),
                (1.604, 0, 0.818),
            ],
            0.211,
            self.part("handle", self.black, 0.43),
        )
        for z, x in [(3.24, 1.36), (0.842, 1.79)]:
            self.cyl("Handle collar", 0.294, 0.229, z, self.trim, 0.034, x, axis="x")
        spout = self.part("spout", self.skin)
        if self.has("goose[ -]?neck|long spout|pour.over|swan neck"):
            self.pipe(
                "Gooseneck",
                [
                    (-1.524, 0, 0.823),
                    (-2.036, 0, 0.909),
                    (-2.485, 0, 1.542),
                    (-2.849, 0, 2.885),
                    (-3.316, 0, 3.368),
                    (-3.603, 0, 3.417),
                ],
                0.165,
                spout,
            )
            self.cyl("Spout rim", 0.186, 0.081, 3.418, self.trim, 0.016, -3.595, axis="x")
            self.cyl("Spout bore", 0.135, 0.025, 3.418, self.black, 0.007, -3.634, axis="x")
        else:
            length = 1.32 if self.has(r"\b(?:short|stubby|compact) (?:\w+ ){0,2}spout\b") else 1.69
            neck = self.group("Pouring lip", (-1.17, 0, 2.36))
            neck.rotation_euler.y = -0.86
            self.lathe(
                "Spout",
                [
                    (0.717, 0),
                    (0.69, 0.32),
                    (0.553, 0.58),
                    (0.387, length - 0.25),
                    (0.359, length - 0.06),
                    (0.368, length),
                    (0.322, length),
                    (0.318, length - 0.061),
                    (0.342, length - 0.242),
                    (0.506, 0.58),
                    (0.63, 0.32),
                ],
                spout,
                depth=0.83,
                seal=False,
            )
            bore = self.cyl("Spout bore", 0.39, 0.019, length - 0.272, self.black)
            bore.scale.y = 0.83
            self.parent = self.root
        if self.has("gauge|temperature|dial|thermometer"):
            self.cyl("Temperature dial", 0.414, 0.11, 2.326, self.trim, 0.027, 0, -1.568, "y")
            self.cyl("Dial", 0.341, 0.109, 2.326, self.white, 0.026, 0, -1.602, "y")
            for i in range(11):
                a = (i - 5) * 0.41
                self.box(
                    "Scale",
                    (0.273 * math.sin(a), -1.662, 2.326 + 0.273 * math.cos(a)),
                    (0.012, 0.011, 0.051),
                    self.black,
                    0.004,
                    (0, a, 0),
                )
            self.box(
                "Needle",
                (0, -1.661, 2.326),
                (0.019, 0.012, 0.495),
                self.black,
                0.006,
                (0, 0.664, 0),
            )
            self.cyl("Dial hub", 0.047, 0.121, 2.326, self.dark, 0.012, 0, -1.62, "y")
        lid = self.group("Lid joint", (0, 0, 3.625))
        self.cyl(
            "Lid", 1.217, 0.146, 0.031, self.trim if "trim" in self.explicit else self.skin, 0.066
        )
        self.cyl("Knob stem", 0.146, 0.262, 0.201, self.trim)
        self.ball("Knob", (0, 0, 0.424), (0.336, 0.336, 0.192), self.black)
        self.move(lid, (0, 0, 0.975))
        self.extra = 0.975 if self.f["open"] or self.f["close"] else 0
        self.parent = self.root

    def devices(self):
        k = self.k
        if k == "camera":
            self.width, self.depth, self.height, self.front = 5.65, 2.76, 3.631, 26
            leather = self.mat(
                "Pebbled leather",
                "181a1c" if self.hue in {"silver", "black"} else self.hue,
                0.02,
                0.56,
                grain=0.48,
            )
            metal = self.metal if "body" in self.spec.get("explicit", ()) else self.steel
            self.box("Chassis", (0, 0, 1.67), (5.53, 1.836, 3.34), metal, 0.21)
            self.box("Leather wrap", (0, 0, 1.494), (5.563, 1.875, 2.394), leather, 0.19)
            self.box("Grip", (-2.265, -0.932, 1.485), (0.926, 0.752, 2.446), leather, 0.307)
            self.box("Finder window", (1.809, -0.929, 3), (0.982, 0.088, 0.426), self.dark, 0.04)
            self.box(
                "Finder glass",
                (1.809, -0.978, 3),
                (0.751, 0.016, 0.309),
                self.mat("Coated optics", "183d49", 0.5, 0.075),
                0.008,
            )
            self.box("Display", (0, 0.934, 1.669), (3.377, 0.107, 2.317), self.dark, 0.049)
            self.box("Rear LCD", (0, 1, 1.669), (3.076, 0.038, 2.041), self.black)
            self.text("R  /  8", -0.944, -0.924, 3, 0.217, self.ink)
            for x in (-1.949, 1.869):
                self.cyl("Mode dial", 0.526, 0.298, 3.441, metal, 0.026, x)
                for j in range(42):
                    a = math.tau * j / 42
                    self.cyl(
                        "Knurl",
                        0.021,
                        0.195,
                        3.448,
                        metal,
                        0.006,
                        x + 0.518 * math.sin(a),
                        0.518 * math.cos(a),
                        n=8,
                    )
                self.cyl("Shutter", 0.256, 0.119, 3.617, self.black, 0.022, x)
            for i, (r, y, h, mat) in enumerate(
                [
                    (1.48, 1.04, 0.31, self.steel),
                    (1.398, 1.236, 0.136, self.black),
                    (1.334, 1.414, 0.221, self.dark),
                    (1.319, 1.827, 0.622, self.black),
                    (1.306, 2.149, 0.131, self.dark),
                    (1.308, 2.217, 0.033, self.trim),
                    (1.302, 2.362, 0.237, self.black),
                    (1.284, 2.505, 0.106, self.dark),
                ]
            ):
                self.cyl("Lens barrel " + str(i), r, h, 1.59, mat, 0.023, 0.204, -y, "y", 112)
            for i in range(88):
                a = math.tau * i / 88
                self.cyl(
                    "Focus ridge",
                    0.027,
                    0.501,
                    1.59 + 1.318 * math.cos(a),
                    self.black,
                    0.012,
                    0.204 + 1.318 * math.sin(a),
                    -1.829,
                    "y",
                    8,
                )
            for i in range(6):
                self.ring(
                    "Filter thread", 1.213 - 0.054 * i, 1.59, 0.014, self.black, 0.204, -2.562, "y"
                )
            optics = self.mat("Anti-reflective coating", "152736", 0.53, 0.067)
            self.ball("Front element", (0.204, -2.565, 1.59), (0.921, 0.169, 0.921), optics, 64)
            self.ring("Iris", 0.572, 1.59, 0.014, self.dark, 0.204, -2.708, "y")
            self.ball("Aperture", (0.204, -2.713, 1.59), (0.414, 0.066, 0.414), self.dark)
            self.text("1 : 1.8", 0.204, -2.581, 2.678, 0.127, self.white)
            self.text("50 mm", 0.204, -2.581, 0.514, 0.112, self.white)
            self.cyl(
                "Index",
                0.065,
                0.062,
                2.51,
                self.mat("Vermilion", "red"),
                0.008,
                -1.023,
                -1.204,
                "y",
            )
        elif k == "phone":
            self.width, self.depth, self.height, self.front = 2.466, 0.292, 5.075, -27

            # A rounded rectangular perimeter with flat glass faces.
            def panel(name, w, h, d, y, mat):
                corners, faces = [], []
                rad = 0.31 * w / 2.466
                for dy in [-d / 2, d / 2]:
                    for i in range(4):
                        for j in range(13):
                            a = (i + j / 12) * math.pi / 2
                            corners.append(
                                (
                                    (w / 2 - rad) * (1 if i in {0, 3} else -1) + rad * math.cos(a),
                                    dy,
                                    (h / 2 - rad) * (1 if i < 2 else -1) + rad * math.sin(a),
                                )
                            )
                faces.extend([tuple(range(52)), tuple(reversed(range(52, 104)))])
                faces.extend((i, i + 52, (i + 1) % 52 + 52, (i + 1) % 52) for i in range(52))
                self.bevel(
                    self.mesh(name, corners, faces, mat, (0, y, self.height / 2)),
                    min(0.031, d * 0.41),
                )

            panel("Chamfered chassis", 2.466, 5.075, 0.244, 0, self.metal)
            panel("Ceramic rear", 2.436, 5.046, 0.046, 0.131, self.skin)
            panel("Cover glass", 2.439, 5.054, 0.048, -0.133, self.dark)
            active = not self.has("screen off|black screen|screen is dark|blank screen")
            if active:
                panel(
                    "Display",
                    2.314,
                    4.918,
                    0.013,
                    -0.159,
                    self.mat("Display", self.hue, 0.26, 0.124, emit=0.31),
                )
                self.text(self.label or "09 41", 0, -0.174, 3.878, 0.498, self.white)
                for i in range(4):
                    self.ring(
                        "Wallpaper", 0.904 - i * 0.165, 1.754, 0.057, self.trim, 0, -0.174, "y"
                    )
                self.box("Home bar", (0, -0.172, 0.199), (0.74, 0.014, 0.029), self.white)
            self.box("Earpiece", (0, -0.178, 4.8), (0.691, 0.029, 0.157), self.dark, 0.014)
            self.cyl("Selfie camera", 0.054, 0.029, 4.8, self.black, 0.009, 0.254, -0.191, "y")
            self.box(
                "Camera platform", (0.556, 0.193, 4.233), (1.166, 0.135, 1.336), self.metal, 0.063
            )
            for x, z in [(0.816, 4.579), (0.816, 3.916), (0.292, 4.239)]:
                for r, y, m in [
                    (0.298, 0.291, self.trim),
                    (0.26, 0.331, self.black),
                    (0.216, 0.35, self.dark),
                    (0.129, 0.365, self.metal),
                    (0.095, 0.383, self.dark),
                ]:
                    self.cyl("Camera lens", r, 0.043, z, m, 0.013, x, y, "y")
            self.cyl("Flash", 0.108, 0.026, 4.719, self.white, 0.011, 0.274, 0.268, "y")
            for z, x in [(2.984, -1.238), (3.531, -1.238), (3.335, 1.238)]:
                self.box("Side key", (x, 0, z), (0.046, 0.113, 0.444), self.trim, 0.019)
            if self.f["rear"]:
                self.front = 151
        elif k == "watch":
            self.width, self.height, self.depth, self.front = 3.498, 6.57, 0.548, -17
            strap = self.mat(
                "Strap leather",
                self.c.get("strap", "553329" if self.has("leather") else "191b20"),
                rough=0.49,
                grain=0.24,
            )
            dial = self.part("dial", self.metal)
            hands = self.part("hands", self.trim)
            case = self.metal if "body" in self.explicit else self.trim
            for z in (1.068, 5.502):
                self.box("Strap", (0, 0, z), (1.827, 0.257, 2.137), strap, 0.119)
                for side in [-1, 1]:
                    self.box(
                        "Lug",
                        (side * 0.983, 0, 1.912 if z < 3 else 4.658),
                        (0.236, 0.462, 0.788),
                        self.trim,
                        0.097,
                    )
                    for j in range(10):
                        self.box(
                            "Stitch",
                            (side * 0.789, -0.133, z - 0.882 + j * 0.18),
                            (0.018, 0.016, 0.111),
                            self.trim,
                            0.007,
                        )
            for j in range(4):
                self.cyl(
                    "Strap recess", 0.073, 0.011, 0.255 + 0.31 * j, self.dark, 0.004, 0, -0.132, "y"
                )
            z = 3.285
            if self.f["digital"]:
                self.box("Case", (0, 0, z), (3.076, 0.793, 3.627), case, 0.384)
                self.box("Display", (0, -0.39, z), (2.895, 0.273, 3.423), self.dark, 0.136)
                for i, m in enumerate((self.led, self.skin, self.gold)):
                    self.ring("Activity", 0.831 - i * 0.18, z - 0.34, 0.063, m, 0, -0.531, "y")
                self.text(self.label or "10 08", 0, -0.531, z + 0.951, 0.518, self.white)
            else:
                self.cyl("Case", 1.703, 0.842, z, case, 0.123, 0, 0, "y")
                self.cyl("Bezel", 1.623, 0.119, z, self.dark, 0.043, 0, -0.421, "y")
                self.ring("Polished bezel", 1.527, z, 0.053, self.trim, 0, -0.466, "y")
                self.cyl("Dial", 1.487, 0.066, z, dial, 0.013, 0, -0.469, "y")
                for i in range(60):
                    a = math.tau * i / 60
                    r, length, width = (1.273, 0.283, 0.083) if i % 5 == 0 else (1.362, 0.113, 0.02)
                    self.box(
                        "Index",
                        (r * math.sin(a), -0.526, z + r * math.cos(a)),
                        (width, 0.035, length),
                        self.trim,
                        0.008,
                        (0, a, 0),
                    )
                self.text(self.label or "A T L A S", 0, -0.522, z + 0.564, 0.142, self.ink)
                self.text("AUTOMATIC", 0, -0.522, z - 0.63, 0.087, self.ink)
                clock = re.search(r"\b(1[0-2]|0?[1-9]):([0-5]\d)\b", self.t)
                hour, minute = map(int, clock.groups()) if clock else (10, 9)
                for i, (a, length, w, m) in enumerate(
                    [
                        ((hour + minute / 60) * math.tau / 12, 0.864, 0.101, hands),
                        (minute * math.tau / 60, 1.158, 0.077, hands),
                        (2.65, 1.28, 0.025, self.gold if "hands" not in self.explicit else hands),
                    ]
                ):
                    pivot = self.group("Hand pivot", (0, -0.57 - i * 0.04, z))
                    self.box("Hand", (0, 0, length * 0.384), (w, 0.034, length * 1.23), m, 0.013)
                    pivot.rotation_euler.y = a
                    if i == 2 and self.f.get("tick"):
                        self.key(pivot, "rotation_euler", 1)
                        pivot.rotation_euler.y += math.tau / 15
                        self.key(pivot, "rotation_euler", 96)
                    self.parent = self.root
                self.cyl("Pinion", 0.093, 0.078, z, self.trim, 0.022, 0, -0.68, "y")
                self.cyl(
                    "Sapphire crystal",
                    1.493,
                    0.041,
                    z,
                    self.mat("Crystal", "fdfefe", rough=0.039, trans=1),
                    0.017,
                    0,
                    -0.761,
                    "y",
                )
                self.ring("Crystal seat", 1.54, z, 0.047, self.trim, y=-0.743, axis="y")
                self.lathe(
                    "Bezel wall",
                    [(1.597, -0.72), (1.596, -0.48), (1.536, -0.48), (1.505, -0.72)],
                    self.trim,
                    (0, 0, z),
                    seal=False,
                ).rotation_euler.x = -math.pi / 2
            self.cyl("Crown", 0.255, 0.317, z, self.trim, 0.019, 1.72, axis="x")
            for j in range(24):
                a = j * math.tau / 24
                self.cyl(
                    "Crown knurl",
                    0.015,
                    0.178,
                    z + 0.255 * math.sin(a),
                    self.trim,
                    0.006,
                    1.752,
                    0.255 * math.cos(a),
                    "x",
                    10,
                )
        elif k == "mouse":
            self.width, self.depth, self.height, self.front = 2.969, 2.274, 1.815, -33
            self.lathe(
                "Glide shell",
                [
                    (1.235, 0),
                    (1.397, 0.097),
                    (1.466, 0.277),
                    (1.47, 0.741),
                    (1.381, 1.073),
                    (1.221, 1.365),
                    (0.937, 1.594),
                    (0.449, 1.779),
                    (0.102, 1.814),
                ],
                self.skin,
                depth=1.55,
            )
            self.lathe(
                "Base seam", [(1.393, 0.091), (1.463, 0.19), (1.469, 0.231)], self.black, depth=1.55
            )
            self.pipe(
                "Button split",
                [
                    (0, -2.29, 0.581),
                    (0, -2.217, 0.991),
                    (0, -1.881, 1.382),
                    (0, -0.91, 1.736),
                    (0, -0.44, 1.806),
                ],
                0.021,
                self.black,
            )
            self.ball("Wheel well", (0, -1.03, 1.68), (0.239, 0.523, 0.098), self.dark)
            self.cyl("Wheel", 0.357, 0.244, 1.574, self.black, 0.048, 0, -1.03, "x")
            self.cyl("Wheel inlay", 0.362, 0.059, 1.574, self.trim, 0.008, 0, -1.03, "x")
            for z in (0.663, 0.968):
                self.box("Thumb key", (-1.45, -0.06, z), (0.096, 0.687, 0.145), self.black)
        else:
            self.height, self.width, self.depth, self.front = 2.21, 1.842, 0.966, -18
            self.box("Controller body", (0, 0.217, 0.909), (4.695, 2.302, 1.29), self.skin, 0.615)
            for sign in [-1, 1]:
                o = self.ball(
                    "Grip", (sign * 2.009, -0.341, 0.868), (0.817, 1.789, 0.838), self.skin, 48
                )
                o.rotation_euler.z = sign * 0.296
                self.box(
                    "Trigger",
                    (sign * 1.768, 1.256, 1.073),
                    (1.097, 0.518, 0.515),
                    self.black,
                    0.167,
                )
                x = sign * 0.934
                self.cyl("Socket", 0.545, 0.164, 1.569, self.dark, 0.055, x, -0.477)
                self.cyl("Stick", 0.204, 0.443, 1.786, self.black, 0.053, x, -0.477)
                self.cyl("Thumb pad", 0.386, 0.24, 2.037, self.black, 0.108, x, -0.477)
                self.ring("Thumb grip", 0.304, 2.147, 0.024, self.trim, x, -0.477)
            for dims in [(0.987, 0.317, 0.181), (0.317, 0.987, 0.181)]:
                self.box("D-pad", (-1.787, 0.404, 1.609), dims, self.black, 0.064)
            for i, h in enumerate(["red", "blue", "green", "yellow"]):
                a = i * math.pi / 2
                button = self.cyl(
                    "Action button",
                    0.194,
                    0.242,
                    1.627,
                    self.mat("Key", h, 0.15, 0.19),
                    0.06,
                    1.783 + 0.411 * math.sin(a),
                    0.391 + 0.411 * math.cos(a),
                )
                if not i and self.f["press"]:
                    self.move(button, (0, 0, -0.129), pulse=True)
            self.box("Touch panel", (0, 0.694, 1.556), (1.952, 1.108, 0.143), self.black, 0.067)
            self.box("Indicator", (0, 0.109, 1.598), (0.766, 0.05, 0.04), self.led)
            self.width = 6.112

    def handheld(self):
        k, f = self.k, self.f
        self.width, self.depth, self.front = 1.712, 0.856, -17
        if k == "tube":
            self.height = 4.927
            # Flatten the cylinder progressively towards the heat-sealed end.
            verts, faces = [], []
            for j, (z, r, d) in enumerate(
                [
                    (0.806, 0.661, 0.691),
                    (0.88, 0.781, 0.788),
                    (1.05, 0.853, 0.856),
                    (2.71, 0.982, 0.579),
                    (4.627, 1.151, 0.122),
                    (4.758, 1.157, 0.033),
                ]
            ):
                for i in range(80):
                    a = math.tau * i / 80
                    verts.append((r * math.cos(a), d * math.sin(a), z))
                    if j:
                        u, v = (j - 1) * 80 + i, (j - 1) * 80 + (i + 1) % 80
                        faces.append((u, v, v + 80, u + 80))
            self.mesh("Flexible tube", verts, faces, self.skin)
            self.box("Heat seal", (0, 0, 4.821), (2.329, 0.09, 0.221), self.skin)
            for i in range(44):
                self.box(
                    "Crimp",
                    ((i - 21.5) * 0.051, -0.046, 4.822),
                    (0.017, 0.015, 0.154),
                    self.skin,
                    0.007,
                )
            self.cyl("Cap", 0.765, 0.589, 0.506, self.trim, 0.052)
            if not (f["open"] or f["close"]):
                self.cyl("Flip top", 0.765, 0.21, 0.105, self.trim, 0.055)
            self.cyl("Shoulder", 0.74, 0.146, 0.807, self.skin, 0.042)
            self.cyl("Cap seam", 0.767, 0.032, 0.211, self.dark)
            if f["open"] or f["close"]:
                hinge = self.group("Flip lid", (0, 0.705, 0.212))
                self.cyl("Flip top", 0.765, 0.21, -0.101, self.trim, 0.055, y=-0.705)
                self.move(hinge, rot=(1.24, 0, 0))
                self.extra = 1.52
                self.rest_raise = 1.52
            if self.plain:
                return
            self.box(
                "Printed patch",
                (0, -0.711, 2.32),
                (1.249, 0.04, 1.34),
                self.white,
                0.016,
                (-0.166, 0, 0),
            )
            self.text(self.label or "L U M E", 0, -0.74, 2.35, 0.233, self.dark)
            self.text("HAND CREAM", 0, -0.796, 1.991, 0.116, self.dark)
        elif k == "lipstick":
            self.height = 4.445
            self.cyl("Lipstick case", 0.822, 2.065, 1.035, self.dark, 0.093)
            self.cyl("Base ring", 0.813, 0.083, 0.104, self.trim)
            self.cyl("Clutch", 0.777, 0.291, 2.155, self.trim, 0.039)
            self.cyl("Barrel", 0.674, 1.056, 2.727, self.trim, 0.023)
            self.cyl("Sleeve", 0.584, 0.153, 3.244, self.black, 0.021)
            self.ring("Lip", 0.667, 3.076, 0.013, self.dark)
            bullet = self.lathe(
                "Pigment",
                [
                    (0.495, -0.37),
                    (0.506, 0.029),
                    (0.509, 0.749),
                    (0.494, 0.824),
                    (0.446, 0.882),
                    (0.369, 0.899),
                ],
                self.skin,
                (0, 0, 3.212),
            )
            for v in bullet.data.vertices:
                v.co.z += 0.589 * v.co.x * min(1, max(0, (v.co.z + 0.24) / 0.83))
            if f["open"] or f["close"] or (not f.get("sensor") and self.has("twist|rise|wind up")):
                bullet.location.z -= 1.127
                fcopy = self.f
                self.f = {**f, "open": not f["close"]}
                self.move(bullet, (0, 0, 1.127), (0, 0, math.tau))
                self.f = fcopy
            if (
                self.has("cap|lid")
                and self.has("closed|capped|cap on")
                and not (f["open"] or f["close"])
            ):
                bullet.location.z -= 1.127
                self.cyl(
                    "Cap",
                    0.836,
                    2.469,
                    3.36,
                    self.trim if "trim" in self.explicit else self.dark,
                    0.105,
                )
            elif self.has("cap|lid"):
                self.width, self.depth = 5.7, 2.48
                self.cyl("Loose cap", 0.836, 2.469, 1.235, self.dark, 0.105, x=1.904, y=0.539)
                self.cyl("Cap ring", 0.839, 0.046, 0.142, self.trim, x=1.904, y=0.539)
        elif k == "pen":
            self.width, self.depth, self.height = 0.731, 0.358, 5.668
            self.lathe(
                "Lacquer barrel",
                [(0.212, 0), (0.277, 0.088), (0.302, 0.334), (0.309, 3.652), (0.267, 3.892)],
                self.metal,
            )
            self.cyl("Grip", 0.276, 1.01, 4.117, self.black, 0.069)
            self.lathe(
                "Nib", [(0.238, 4.559), (0.216, 4.834), (0.071, 5.347), (0.012, 5.428)], self.trim
            )
            self.cyl("Band", 0.319, 0.114, 3.627, self.trim)
            self.cyl("Finial", 0.265, 0.17, 0.101, self.trim)
            cover = self.group("Pen cap", (0, 0, 3.711))
            self.lathe(
                "Cap",
                [(0.354, 0), (0.354, 1.699), (0.312, 1.894), (0.235, 1.942), (0.061, 1.957)],
                self.trim if "trim" in self.explicit else self.metal,
            )
            self.cyl("Cap band", 0.359, 0.134, 0.089, self.trim)
            self.pipe(
                "Pocket clip",
                [(0, -0.313, 1.778), (0, -0.441, 1.677), (0, -0.456, 0.477), (0, -0.348, 0.399)],
                0.054,
                self.trim,
            )
            self.move(cover, (0, 0, 1.91), (0, 0, 0.516))
            self.extra = 1.91 if f["open"] or f["close"] else 0
        elif k == "flashlight":
            self.height = 4.59
            self.cyl("Handle", 0.636, 3.27, 1.636, self.metal, 0.062)
            for j in range(22):
                self.ring("Grip", 0.631, 0.32 + j * 0.095, 0.018, self.black)
            self.lathe(
                "Reflector housing",
                [(0.635, 3.241), (0.671, 3.453), (0.99, 3.874), (1, 4.528), (0.945, 4.579)],
                self.metal,
            )
            self.cyl("Reflector", 0.869, 0.053, 4.583, self.steel)
            self.cyl("Emitter", 0.295, 0.059, 4.617, self.led if f["lit"] else self.gold)
            self.ring("Bezel", 0.965, 4.587, 0.058, self.trim)
            self.cyl("Switch", 0.232, 0.194, 2.871, self.black, 0.037, y=-0.644, axis="y")
        else:
            brush = k == "toothbrush"
            r = 0.406 if brush else 0.716
            self.depth, self.height = r, 5.782 if brush else 4.338
            self.lathe(
                "Ergonomic handle",
                [
                    (0.736 * r, 0),
                    (0.924 * r, 0.072),
                    (r, 0.341),
                    (0.911 * r, 1.772),
                    (1.017 * r, 2.769),
                    (0.983 * r, 3.347),
                    (0.794 * r, 3.57),
                ],
                self.skin,
                depth=0.91,
            )
            self.cyl("Collar", r * 0.849, 0.136, 3.576, self.trim)
            self.cyl("Switch", r * 0.39, 0.09, 2.579, self.black, 0.026, 0, -r * 0.902, "y")
            self.ring(
                "Power symbol", r * 0.211, 2.579, 0.009, self.led, y=-r * 0.902 - 0.049, axis="y"
            )
            for i in range(3):
                self.ball("Charge", (0, -r * 0.879, 1.286 + i * 0.182), 0.026, self.led, 16)
            if brush:
                self.lathe(
                    "Brush shaft", [(0.273, 3.635), (0.222, 3.987), (0.132, 5.194)], self.skin
                )
                self.ball("Head", (0, 0, 5.404), (0.231, 0.168, 0.381), self.skin)
                for i in range(-2, 3):
                    for j in range(-3, 4):
                        if abs(i) + abs(j) < 5:
                            self.cyl(
                                "Tuft",
                                0.034,
                                0.357 + 0.018 * j * j,
                                5.403 + j * 0.083,
                                self.white if i % 2 else self.skin,
                                0.021,
                                i * 0.077,
                                -0.263,
                                "y",
                                12,
                            )
            else:
                self.box("Foil head", (0, 0, 3.919), (1.955, 1.043, 0.628), self.black, 0.239)
                for y in (-0.228, 0.228):
                    self.cyl("Shaving foil", 0.232, 1.757, 4.19, self.steel, 0.019, y=y, axis="x")
                    for j in range(33):
                        self.cyl(
                            "Foil slot",
                            0.234,
                            0.013,
                            4.191,
                            self.black,
                            0.004,
                            (j - 16) * 0.049,
                            y,
                            "x",
                            24,
                        )

    def carton(self):
        self.width, self.depth, self.height, self.front = 3.8, 1.38, 3.694, -26
        self.box("Rigid box", (0, 0, 1.628), (3.739, 2.722, 3.251), self.skin, 0.044)
        self.box("Inner tray", (0, 0, 3.243), (3.567, 2.561, 0.08), self.black, 0.038)
        self.box("Velvet insert", (0, 0, 3.274), (3.321, 2.31, 0.052), self.skin, 0.018)
        self.mark("O R A", "E D I T I O N    0 1", 1.361, 1.689, 2.368, True)
        lid = self.group("Box lid • joint", (0, 0, 3.284))
        self.box(
            "Cover",
            (0, 0, 0.183),
            (3.819, 2.778, 0.442),
            self.trim if "trim" in self.explicit else self.skin,
            0.039,
        )
        self.box("Foil seam", (0, 0, -0.031), (3.828, 2.79, 0.041), self.trim, 0.009)
        self.move(lid, (0, 0, 1.354), (0, 0, 0.114))
        self.extra = 1.354 if self.f["open"] or self.f["close"] else 0
        self.parent = self.root


def build(spec: dict, asset: str, resources: str):
    """Construct one editable scene in the caller's empty factory file."""
    import bpy

    return _Studio(bpy, spec, asset, resources).run()
