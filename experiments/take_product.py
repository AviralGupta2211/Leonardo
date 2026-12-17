"""Product studies. The parser has no dependency on a running Blender process."""

import itertools
import math
import re

# Specific compounds precede the generic vessels and boxes they often arrive in.
_FORMS = {
    "suitcase": r"suit[ -]?cases?|luggage|carry[ -]?ons?(?: (?:bags?|cases?))?|(?:roller|rolling|wheeled|spinner|trolley) (?:bags?|cases?)",
    "boot": r"(?:rain|rubber|gum|wellington|wellie|waterproof|garden)[ -]?boots?|wellies|wellingtons?|boots?(?! (?:up|sequence|drive|loader))",
    "shoe": r"(?:low[ -]?(?:top|cut) )?(?:sneakers?|trainers?|shoes?|plimsolls?|tennis shoes?)",
    "fork": r"(?<!tuning )(?<!bicycle )(?<!garden )(?<!pitch )forks?(?! (?:in the road|lift|of|the repo))",
    "spoon": r"(?:tea|table|dessert|soup)?spoons?(?! (?:of|fed))",
}
_TYPES = {
    **_FORMS,
    "laptop": r"laptops?|notebook computer|ultrabook|macbook(?: pro| air)?",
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
    "mug": r"(?:ceramic |coffee |tea |espresso )?mugs?|tea ?cups?|(?:coffee|espresso|ceramic|porcelain|cappuccino|latte) cup|demitasse",
    "flask": r"(?:travel|insulated|thermal|to[- ]go) (?:mug|cup|flask)|thermos|tumblers?|(?:metal|steel|sports|vacuum|water|insulated|travel) flask|hydro ?flask",
    "lipstick": r"lipsticks?|lip balm",
    "tube": r"(?:squeeze|cosmetic|cream|toothpaste|sunscreen|skincare) tube|tube of (?:hand |face |sun )?(?:cream|lotion|toothpaste|gel|sunscreen)|toothpaste",
    "serum": r"(?:facial |face |skin )?serums?|droppers?|tincture|essential oil",
    "jar": r"jars?|face cream|moisturi[sz]er|pomade|cosmetic pot",
    "candle": r"(?:scented |soy |wax )?candle",
    "perfume": r"perfum(?:e|es)|fragrance|cologne|eau de (?:parfum|toilette)|parfum|atomizer|aftershave",
    "pump": r"(?:soap|lotion|pump|saniti[sz]er) dispensers?|pump(?: top| action)? bottle|liquid soap|hand ?wash|hand soap|soap pump|pump dispenser|body wash|shampoo|lotion|conditioner",
    "can": r"(?:(?:soda|drink|beverage|beer|cola|pop|seltzer|sparkling water|coffee|alumini?um|tin|energy|juice|soft drink|tonic|metal) cans?|can of (?:[a-z]+ ){0,2}(?:cola|soda|beer|tea|coffee|water|juice|seltzer|lemonade|drink|pop|tonic))",
    "bottle": r"(?:[a-z]+[- ])?bottles?|decanter|whisk(?:e)?y|vodka|gin|tequila|olive oil|lemonade",
    "flashlight": r"flash ?lights?|(?:electric|led|pocket|handheld) torch",
    "pen": r"(?:fountain|ballpoint|rollerball|luxury|metal|retractable|writing) pen|stylus",
    "lens": r"(?:(?:camera|photographic|cinema|prime|zoom|macro|telephoto|portrait|wide[ -]angle|pancake|interchangeable|cine|mirrorless|dslr|fisheye) |(?:\d+[-–])?\d+\s*mm (?:f/?[\d.]+ )?)lens(?![ -](?:shift|flare|cap|hood|filter|cloth|cleaner|cover|adapter))",
    "camera": r"(?:(?:retro|compact|mirrorless|film|vintage|digital|slr|dslr|rangefinder|instant|photographic) )camera|dslr|rangefinder",
    "tin": r"tins?(?![ -](?:cans?|foil|soldiers?|toys?|roof|man|plated|whistle|snips?|mould|mold|baking|tray))|(?:tea|coffee|storage|kitchen|metal|food|sugar|flour|airtight|cylindrical) canister",
    "ring": r"(?:wedding|engagement|promise|solitaire|jewel(?:ry|lery)|diamond|gemstone|sapphire|ruby|emerald|amethyst|platinum|gold|silver|titanium|tungsten|metal|comfort[ -]fit) (?:\w+ ){0,2}(?<!focus )(?<!zoom )(?:ring|band)(?![ -](?:light|of|around|on the lens|box|stand|holder|dish|case))",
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
    "white gold": "ded9cc",
    "yellow gold": "edba64",
    "platinum": "d6d5cf",
    "tungsten": "707479",
    "sapphire": "1647be",
    "amethyst": "8b52ba",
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
_TRIM = r"caps?|lid|rim|trim|accents?|details?|buttons?|band|ring|hardware|bezel|collar|edges?|stripe|nozzle|pump head|knob|pull tab|sprayer|stopper|crown|hinges?|clip|fittings|atomizer"
_FORM_PARTS = {
    "wheels": r"wheels?|casters?|castors?|tyres?|tires?",
    "rails": r"rails?|rods?|telescoping tubes?",
    "sole": r"(?:out|mid)?soles?|foxing",
    "laces": r"(?:shoe ?)?laces|lacing|shoelaces",
}
_PARTS = {
    "gem": r"gemstone",
    "light": r"(?:rim |key |fill |strip )?(?:lights?|lighting|glow|highlights?|reflections?|glints?|softbox|led|halo|shadow)",
    "back": _BACK,
    "handle": r"handles?|grips?|(?:carry|carrying|finger) loop",
    "buds": r"(?:wireless )?(?:ear ?buds?|earphones?|airpods?)(?! (?:charging )?case)",
    "knob": r"knobs?",
    "lens": r"lens(?: barrel| housing)?(?! shift)",
    "arm": r"arms?|stem|column|uprights?|posts?",
    "pads": r"(?:ear ?)?(?:cushions?|pads?)|earcups?",
    "headband": r"headband",
    "keys": r"keys|keycaps|keyboard",
    "bulb": r"(?:rubber |silicone )?(?:bulb|dropper(?! bottle))",
    "spout": r"spout|gooseneck|goose neck",
    "strap": r"strap|watchband|watch band|bracelet",
    "dial": r"dial|watch face",
    "hands": r"hands?(?! (?:soap|wash|cream|lotion|sanitizer))|indices|markers",
    "shade": r"(?:lamp)?shade",
    "blades": r"blades?|rotor",
    "grille": r"grill[e]?|guard|cage",
    "base": r"base|foot",
    "trim": _TRIM + r"|pump(?! (?:bottle|dispenser))|actuator",
    "liquid": r"liquid|juice|fluid|oil|contents|wax|water(?! bottle)",
    "ink": r"letters|logo|lettering|type|text|print|label",
    "body": r"body|shell|housing|case|bottle|flask|jar|tube|can|bowl|vessel|enclosure|finish|exterior",
    "surface": _SURFACE,
}
_FINISH = {
    "matte": r"matt[e]?|satin|soft touch|rubberi[sz]ed|powder coated|eggshell|non reflective",
    "gloss": r"gloss(?:y)?|lacquer(?:ed)?|polished|shiny|glazed|mirror(?:ed)?|reflective",
    "frost": r"frosted|frosting|milky|etched glass",
    "clear": r"clear|transparent|crystal",
    "metal": r"steel|metal(?:lic)?|aluminum|chrome|anodi[sz]ed|brushed|titanium|silver|gold|brass|copper|bronze|platinum|tungsten|gunmetal",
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
_CLOSE = {
    *_GLASS,
    "laptop",
    "jar",
    "flask",
    "tube",
    "lipstick",
    "earbuds",
    "box",
    "kettle",
    "pen",
    "can",
    "tin",
}
_DEFAULT = {
    "suitcase": "navy",
    "boot": "forest green",
    "shoe": "red",
    "fork": "silver",
    "spoon": "silver",
    "ring": "gold",
    "tin": "silver",
    "lens": "graphite",
    "laptop": "silver",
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


def _role(t, m, kind=None):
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
        r"(?:\w+ ){0,2}(?:kettle|mug|vase|tumbler|laptop|perfume|jar|phone|smartphone|fan|lamp|wristwatch|camera|bottle|flask|can|dispenser|soap|serum|charging case|shampoo|tube|toothbrush|shaver|headphones|earbud case)\b",
        phrase,
    ):
        return "body"
    if re.match(
        r"(?:stainless )?(?:steel|aluminum|metal)? ?(?:water |travel )?(?:bottle|flask|mug)\b",
        phrase,
    ):
        return "body"
    if re.match(r"(?:rubber |silicone )?dropper$", phrase) and re.search(
        r"\b(?:with|and|has|featuring)\b[^.,;]*$", before
    ):
        return "bulb"
    if re.match(r"light (?:gray|blue|pink|green|brown|teal|yellow|purple|red|cream)\b", phrase):
        phrase = phrase[6:]
    if re.match(
        r"(?:rim |key |fill )?(?:light(?:ing)?|highlights?|reflections?|glow|softbox|shadows?|led|illumination|beam)\b",
        phrase,
    ):
        return "light"
    if kind in _FORMS:
        if re.match(r"(?:\w+ ){0,4}body\b", phrase) and not re.search(
            r"\b(?:handle|laces|soles?|wheels?|rails?)\b.*\bbody\b", phrase
        ):
            return "body"
        if re.match(
            r"(?:seamless |studio |matte |smooth |glossy |paper )*(?:floor|ground|surface|paper)\b",
            phrase,
        ):
            return "surface"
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
    if re.search(
        r"\b(?:glows?|glowing|shines?|lit|lights up|emits?|glow of|illuminates?)(?: in| with| a| soft| warm| cool| bright){0,4} $",
        before,
    ):
        return "light"
    # A paint or coating adjective can intervene before a more specific noun.
    parts = {**_FORM_PARTS, **_PARTS} if kind in _FORMS else _PARTS
    for role, words in parts.items():
        if re.search(r"\b(?:" + words + r")\b", phrase):
            return role
    for role, words in parts.items():
        if re.search(
            r"\b(?:"
            + words
            + r")(?: is| are| in| a| of|:| with| made| finished| painted| colored| brushed| glossy| matte| polished| solid| metallic| satin){0,5} $",
            before,
        ):
            return role
    return "body"


def _part_text(t, kind):
    """Resolve nouns whose role depends on the subject, before binding finishes."""
    if kind in _FORMS:
        t = re.sub(r"\b(?:" + _FORMS[kind] + r"|uppers?)\b", "body", t)
        t = re.sub(r"\b(?:cross ?bar|handgrip)\b", "handle", t)
        # Bind shared modifiers to both parts before resolving individual clauses.
        t = re.sub(
            r"\b("
            + _HUE.pattern
            + r") (?:rubber |cotton )?(laces|soles?) and (?:rubber |cotton )?(soles?|laces)\b",
            r"\1 \2 and \1 \3",
            t,
        )
    if kind == "ring":
        t = re.sub(
            r"\b(emerald|sapphire|ruby|amethyst)\b(?! (?:green|red|blue|colou?red))",
            r"\1 gemstone",
            t,
        )
        t = re.sub(
            r"\b(?:diamond|(?:cent(?:er|re) )?stone|gem)\b(?! (?:floor|table|surface|plinth|slab|pedestal|background))",
            "gemstone",
            t,
        )
        t = re.sub(
            r"\b(gold|silver|platinum|titanium|tungsten) ((?:\w+ )?gemstone)\b",
            r"\1 body with \2",
            t,
        )
        t = re.sub(r"\b(?:prongs?|claws?|setting|basket|inlay|edges?)\b", "trim", t)
        t = re.sub(r"\b(?:ring|band|shank)\b(?! light)", "body", t)
    elif kind == "lens":
        t = re.sub(r"\b(?:focus|zoom|control|grip) ring\b", "grip", t)
        t = re.sub(r"\b(?:front (?:glass|element)|optical glass|coating)\b", "glass lens", t)
        t = re.sub(r"\b(?:barrel|housing|lens(?![ -]shift))\b", "body", t)
        t = t.replace("glass body", "glass lens")
    elif kind == "tin":
        t = re.sub(r"\b(?:tins?|canister)\b", "body", t)
        t = re.sub(r"\b(?:cover|top)\b(?! (?:view|down))", "lid", t)
    return t


def _appearance(t, kind=None):
    t = t.replace("-", " ").replace("grey", "gray").replace("aluminium", "aluminum")
    t = _part_text(t, kind)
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
        role = _role(t, m, kind)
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
            role = _role(t, m, kind)
            if (
                finish in {"wood", "stone"}
                and role == "body"
                and re.search(r"\b(?:on|atop|over)(?: \w+){0,3} $", t[: m.start()])
            ):
                role = "surface"
            if finish == "gloss" and t[: m.start()].endswith(("non ", "anti ")):
                continue
            finishes.setdefault(role, []).append(finish)
    if re.search(
        r"\b(?:matching (?:background|surface|floor|backdrop)|same (?:color|colour|tone) (?:background|surface|floor|backdrop)|seamless|continuous|infinity|cyclorama|studio sweep|sweep(?!s| across| over))\b",
        t,
    ):
        if "surface" in colors:
            colors.setdefault("back", colors["surface"])
        elif "back" in colors:
            colors["surface"] = colors["back"]
        if "surface" not in finishes and "back" in finishes:
            finishes["surface"] = finishes["back"]
    if "buds" in colors and "body" not in colors and not re.search(r"\b(?:charging )?case\b", t):
        colors["body"] = colors["buds"]
    return colors, {role: sorted(set(values)) for role, values in finishes.items()}


def _matching_parts(t, kind=None):
    """Bind coordinated attachments to the body material, including its shader."""
    matches = set()
    t = t.replace("-", " ")
    for phrase in re.split(r"[.,;]|\b(?:against|on|atop|but|under|over)\b", t):
        for m in re.finditer(
            r"\b(?:matching|same (?:colou?r|finish|material)|tone on tone|body colou?red|colou?r matched|monochrome)\b",
            phrase,
        ):
            tail = re.split(r"\b(?:with|in|featuring)\b", phrase[m.end() :])[0]
            if m[0] == "monochrome":
                matches.update(("handle", "spout", "base", "shade", "arm", "trim", "grille"))
            if re.match(r" (?:as|to|the body|body)\b", tail) or not tail.strip():
                tail = phrase[: m.start()].rsplit("with", 1)[-1]
            parts = {**_FORM_PARTS, **_PARTS} if kind in _FORMS else _PARTS
            for role, words in parts.items():
                if role not in {"body", "surface", "back", "light", "ink", "liquid"} and re.search(
                    r"\b(?:" + words + r")\b", tail
                ):
                    matches.add(role)
        for role in ("handle", "spout", "base", "shade", "arm", "trim", "grille", "headband"):
            if re.search(
                r"\b(?:"
                + _PARTS[role]
                + r") (?:that )?match(?:es|ing)? (?:the |its )?(?:body|shell|housing|case|finish)",
                phrase,
            ):
                matches.add(role)
    return sorted(matches)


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
        "joint": r"\b(?:lid|cap|stopper|cover|dropper|opens?|closes?|opening|closing|unscrew\w*|button|actuator|lever|shutter|switch|hinge|press\w*|depress\w*)\b",
        "camera": r"\b(?:camera|orbit\w*|arc\w*|push\w*|dolly|pulls? back|zoom\w*)\b",
        "spin": r"\b(?:rotat\w*|spin\w*|turntable|turns?(?! (?:on|off)))\b",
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


# Key poses are JSON-safe [frame, normalized displacement] pairs. Geometry
# supplies the pivot, direction and stroke. The same timing drives actual lights.
def _track(interval, reverse=False, returning=False, hold=False, repeats=1):
    a, b = interval
    if returning:
        phases = (
            [(0, 0), (0.37, 1), (0.63, 1), (1, 0)]
            if hold
            else [(0, 0), (0.46, 1), (0.54, 1), (1, 0)]
        )
    else:
        phases = [(0, 0), (1, 1)]
    return [
        [a + (b - a) * (i + t) / repeats, 1 - v if reverse else v]
        for i in range(repeats)
        for t, v in phases
        if not i or t
    ]


def _samples(track, steps=8):
    """Zero-velocity arrivals, with exact dwell and endpoint keys."""
    for (a, x), (b, y) in itertools.pairwise(track):
        for i in range(steps if x != y else 1):
            u = i / steps
            yield a + (b - a) * u, x + (y - x) * u * u * (3 - 2 * u)
    if track:
        yield tuple(track[-1])


def _drive(mode, p):
    """A threaded closure unwinds at low pitch, then extracts axially."""
    if mode != "screw":
        return p, p
    rotation = min(1, p / 0.48)
    lift = max(0, (p - 0.48) / 0.52)
    return 0.11 * rotation + 0.89 * lift, rotation


def _rotor_phase(u, ramp, coast):
    """Integral of a linear speed ramp with optional run-up and coast."""
    start = 0.34 if ramp else 0
    stop = 0.31 if coast else 0
    area = 1 - (start + stop) / 2
    if u < start:
        return 0.5 * u * u / start / area
    if u > 1 - stop:
        return 1 - 0.5 * (1 - u) ** 2 / stop / area
    return (u - start / 2) / area


def _sequence(t, interval, opening, closing):
    """Preserve independently specified departure and return intervals."""
    first = re.search(
        r"\b(?:closes?|closing|shuts?|lowers?|retracts?|descends?)\b(?![- ](?:up|on))", t
    )
    second = re.search(r"\b(?:opens?|opening|rises?|lifts?|extends?|unscrew\w*)\b", t)
    reverse = closing and (not opening or (first and second and first.start() < second.start()))
    if opening and closing:
        slots = []
        for phrase in re.split(r"[;,]|\.(?!\d)|\bthen\b", t):
            if re.search(
                r"\b(?:open\w*|clos\w*|lift\w*|rise\w*|extend\w*|retract\w*|lower\w*|descend\w*|return\w*|shut\w*)\b",
                phrase,
            ):
                slot = _timing(phrase)
                if slot != [1, 96]:
                    slots.append(slot)
        if len(slots) == 2 and slots[0][1] < slots[1][0]:
            return _track(slots[0], reverse) + _track(slots[1], not reverse)
    return _track(interval, reverse, opening and closing, hold=True)


def _articulation(t, kind, flags, interval):
    """Geometry families share a normalized drive and a constrained hinge range."""
    mode = {
        "earbuds": "hinge",
        "laptop": "hinge",
        "tube": "hinge",
        "can": "hinge",
        "lipstick": "extend",
    }.get(kind, "lift")
    if kind in {"kettle", "box", "jar", "flask"} and re.search(
        r"\b(?:hinge\w*|flip\w*|swing\w*)\b", t
    ):
        mode = "hinge"
    if kind in {"bottle", "jar", "flask", "serum", "pen"} and re.search(
        r"\b(?:unscrew\w*|screws? (?:on|off)|twist\w*|rotating cap|cap rotates)\b", t
    ):
        mode = "screw"
    if kind == "box" and re.search(
        r"\b(?:slid\w*|slip\w*) (?:the )?(?:lid|cover|left|right|off|back|aside|away|to)\b", t
    ):
        mode = "slide"
    nominal, maximum = {
        "laptop": (106, 142),
        "earbuds": (105, 120),
        "can": (71, 85),
        "tube": (105, 135),
    }.get(kind, (103, 120))
    angle = re.search(
        r"\b(?:open\w*|flip\w*|swing\w*|hinge\w*|lid|screen)\b(?: (?:to|at|about|by|through|an|angle|of|roughly|back|up|opens?)){0,5} (\d{1,3}(?:\.\d+)?)\s*[- ]?(?:°|deg)",
        t,
    )
    requested = float(angle[1]) if angle else nominal
    if not angle and re.search(
        r"\b(?:ajar|partway|half[- ]open|partially open|opens? halfway)\b", t
    ):
        requested = nominal * 0.5
    driven = flags["open"] or flags["close"]
    poses = (
        _sequence(t, interval, flags["open"], flags["close"]) if driven and kind in _CLOSE else []
    )
    static_open = kind in {"laptop", "earbuds"} and not re.search(
        r"\b(?:closed|shut|sealed|folded)\b", t
    )
    if kind in _CLOSE and re.search(
        r"\b(?:already open|held open|stays open|remains open|ajar|(?:an|fully|partially|half|wide)[ -]open (?:lid|box|jar|cover|can|cap|case|laptop))\b",
        t,
    ):
        static_open = True
    return {
        "mode": mode,
        "angle": min(maximum, requested),
        "limited": mode == "hinge" and requested > maximum,
        "poses": poses,
        "rest": int(static_open),
        "direction": -1 if re.search(r"\b(?:to the left|slides? left|leftward)\b", t) else 1,
    }


def _power(t, kind, sensor, interval):
    """Local illumination is distinct from studio lighting and camera motion."""
    positive = r"(?:turns?|switch\w*|power\w*|com\w*|fad\w*) (?:slowly |gradually )?on|lights? up|illuminates?|brightens?|fades? in|ramps? up|glows? brighter|warms? up|from (?:dark|off|unlit) to"
    negative = r"(?:turns?|switch\w*|power\w*|go\w*|fad\w*) (?:slowly |gradually )?off|dims?(?: down)?|fades? (?:out|to black)|goes dark"
    pulse = r"(?:puls(?:e[sd]?|ing)|breath(?:es|ing)|blinks?)"
    changes = []
    for clause in re.split(r"[;,]|\.(?!\d)|\bthen\b", t):
        if re.search(
            r"\b(?:studio light|key light|background light|rim light|softbox|spotlight|fill light|backdrop) (?:slowly |gradually )?(?:turns?|switch\w*|fad\w*|brighten\w*|dim\w*|puls\w*)\b",
            clause,
        ):
            continue
        if re.search(
            r"\b(?:does not|never|do not|no|without) (?:turn|switch|fade|puls|blink)", clause
        ):
            continue
        # Imperative forms, e.g. "switch the lamp on".
        clause = re.sub(
            r"\b(turn|switch|power) (?:the )?(?:lamp|bulb|flashlight|light|torch) (on|off)\b",
            r"\1 \2",
            clause,
        )
        for m in re.finditer(
            r"\b(?:(?P<on>"
            + positive
            + r")|(?P<off>"
            + negative
            + r")|(?P<pulse>"
            + pulse
            + r"))\b",
            clause,
        ):
            if m[0] in {"switched off", "turned off", "switched on", "turned on"} and not re.search(
                r"\b(?:frame|then|gets|is being)\b", clause
            ):
                continue
            if m[0] == "illuminates" and re.match(r" (?:the|a) ", clause[m.end() :]):
                continue
            changes.append((m.lastgroup, _timing(clause)))
    if not changes or sensor or kind not in {"lamp", "flashlight"}:
        return []
    op, slot = changes[0]
    reverse = op == "off"
    if slot == [1, 96]:
        slot = interval
    pulse = op == "pulse"
    other = next((x for x in changes[1:] if x[0] != op), None)
    if other and other[1][0] > slot[1]:
        return _track(slot, reverse) + _track(other[1], not reverse)
    if other:
        slot = [slot[0], max(slot[1], other[1][1])]
    return _track(
        slot,
        reverse,
        pulse or bool(other),
        hold=not pulse,
        repeats=2 if pulse and "once" not in t else 1,
    )


# Azimuth of a camera looking through the product toward the named landmark,
# and the travel from there to a profile (projection) or face-on view (print).
_OCCLUSION_VIEWS = {
    "handle": ({"mug", "kettle", "flask"}, -90, 90),
    "spout": ({"kettle"}, 90, 90),
    "lever": ({"toaster"}, 90, 115),
    "crown": ({"watch"}, -90, 90),
    "label": ({"mug", "flask", "can", "jar", "bottle", "box"}, 180, 180),
    "camera bump": ({"phone"}, 0, 180),
    "camera module": ({"phone"}, 0, 180),
}


def _occlusion(t, kind):
    """Bind a visibility change independently of detail framing and lighting."""
    t = t.replace("-", " ")
    turning = re.search(
        r"\b(?:rotat|turn|spin|orbit|arc|revol)\w*\b",
        re.sub(
            r"\b(?:no|do not|without|avoid|never) (?:any |product |camera )*(?:rotat|turn|spin|orbit)\w*\b",
            "",
            t,
        ),
    )
    features = "|".join(_OCCLUSION_VIEWS) + "|grip"
    hidden = (
        r"(?:hidden|occluded|concealed|obscured|invisible|not visible|out of (?:sight|view)|behind)"
    )
    shown = r"(?:visible|revealed|exposed|in (?:full )?(?:view|sight))"
    for mark in re.finditer(rf"\b({features})\b", t):
        feature = "handle" if mark[1] == "grip" else mark[1]
        if kind not in _OCCLUSION_VIEWS[feature][0]:
            continue
        boundary = rf"[.;]|\b(?:{features}|lighting|light|highlight|shadow|reflection)\b"
        before = re.split(boundary, t[: mark.start()])[-1]
        after = re.split(boundary, t[mark.end() :])[0]
        if (
            re.search(r"\b(?:never|do not|don't|avoid|without|no|keep) (?:\w+ ){0,4}$", before)
            or re.match(r" (?:never|does not|doesn't|must not|stays|remains)\b", after)
            or re.search(
                r"\b(?:stays?|remains?) (?:fully |completely )?(?:hidden|visible)\b", after
            )
        ):
            continue
        # Changes of state take precedence over adjectives describing the start.
        end_cue = r"\b(?:becomes?|ends?(?: up)?|gets?|to|finally|now|then|until) (?:it |it's |is |fully |completely |clearly )*"
        hide = (
            re.search(r"\b(?:hides?|hiding|conceals?|obscures?)(?: \w+){0,4} $", before)
            or re.search(
                r"\b(?:disappear(?:s|ed|ing)?|vanish(?:es|ed|ing)?|no longer visible|hid(?:e|es|ing) it)\b",
                after,
            )
            or re.search(
                r"\b(?:goes|slips?|moves?|turns?|rotates?|swings?|slides?) (?:back )?(?:out of (?:sight|view)|behind)\b",
                after,
            )
            or re.search(end_cue + hidden + r"\b", after)
        )
        reveal = (
            re.search(
                r"\b(?:reveal(?:s|ing)?|exposes?|uncover(?:s|ing)?|until (?:you |we )?can see) (?!(?:the )?(?:whole|entire|full) )(?:\w+ ){0,4}$",
                before,
            )
            or re.search(
                r"\b(?:appear(?:s|ing)?|emerg(?:es?|ing)|into (?:full )?(?:view|sight)|is revealed|comes? around|shows? (?:up|on))\b",
                after,
            )
            or re.search(end_cue + shown + r"\b", after)
        )
        if hide and re.search(r"\binitially (?:hides?|conceals?)\b", before):
            hide = False
            reveal = bool(turning)
        state = re.search(rf"\b{hidden} (?:\w+ ){{0,2}}$", before) or re.match(
            rf" (?:is |starts? |initially |at first |fully |completely )*{hidden}\b", after
        )
        if not (hide or reveal) and turning:
            ending = re.search(r"\b(?:until|ends? with|finish\w* with)\b", before)
            if state:
                hide, reveal = bool(ending), not ending
            elif ending and re.match(rf" (?:is |fully |clearly )*{shown}\b", after):
                reveal = True
        if not (hide or reveal):
            continue
        # A pullback or an opening mechanism may reveal detail without a turn.
        if not (turning or state) and re.search(
            r"\b(?:pull|doll|zoom|push|lift|open|close up)\w*\b", t
        ):
            continue
        # A side may be given in an adjacent sentence about the same part.
        # Stop at a different part or a lighting instruction.
        side_pattern = r"\b(?:on|at|from|to|around|towards?) (?:the |its )?(?:screen |camera |viewer'?s )?(left|right)\b|\bscreen (left|right)\b"
        stop = rf"\b(?:(?!{mark[1]}\b)(?:{features})|lit|lighting|light|highlight|shadow|reflection|illuminated|key|fill)\b"
        side_text = re.split(stop, t[mark.end() :])[0]
        side = re.search(side_pattern, side_text)
        if hide and not side:
            earlier = re.split(stop, t[: mark.start()])[-1]
            side = re.search(rf"\b{mark[1]}\b.{{0,28}}?(?:{side_pattern})", earlier)
        return {
            "feature": feature,
            "start": "visible" if hide else "hidden",
            "end": "hidden" if hide else "visible",
            "side": (side[1] or side[2]) if side else None,
        }
    return None


def _orient_occlusion(shot, motion, constraint, directed):
    """Solve relative yaw = camera azimuth minus product rotation."""
    _, hidden, _ = _OCCLUSION_VIEWS[constraint["feature"]]
    travel = motion["orbit"] - motion["spin"]
    opening = constraint["start"] == "hidden"
    side = constraint["side"]
    lateral = math.sin(math.radians(travel if opening else -travel))
    if side and abs(lateral) > 1e-6 and (lateral > 0) != (side == "right"):
        if directed:
            return False
        motion["orbit"] *= -1
        motion["spin"] *= -1
        travel *= -1
    if abs(travel) % 360 == 0 or shot["top"] or shot["flat"] or shot["elevation"] == 90:
        return False
    # Leave the far pose slightly off the central meridian to avoid grazing
    # paired mesh seams. For shorter arcs start closer to the silhouette.
    delta = math.remainder(travel if opening else -travel, 360)
    # The lever and crown are almost flush with the body. They need more
    # travel to clear its silhouette than an extended handle or outlet.
    # Each pair bounds the desired exposed angle and off-axis hidden angle.
    clearance = {
        "handle": (60, 25),
        "spout": (48, 18),
        "lever": (110, 65),
        "crown": (90, 45),
    }
    feature = constraint["feature"]
    if feature in clearance:
        exposed, limit = clearance[feature]
        minimum = 2 if feature == "handle" else 0
        offset = min(limit, max(minimum, exposed - abs(delta)))
        if side and abs(delta) == 180:
            hidden += limit if side == "left" else -limit
        else:
            hidden += math.copysign(offset, delta)
    shot["yaw"] = hidden if opening else hidden - travel
    shot["occlusion"] = constraint
    return True


def _shot(t, kind):
    """Separate camera position, product pose and local detail framing."""
    t = t.replace("-", " ")

    def has(p):
        return bool(re.search(p, t))

    top = has(
        r"\b(?:overhead (?:view|shot|camera)|top down|bird.s eye|(?:view(?:ed)?|shot|filmed|seen|looking|camera) from (?:directly )?above|camera (?:directly )?above|flat lay|directly overhead|top view)\b"
    )
    straight = has(
        r"\b(?:front (?:on|view|facing|elevation)|straight (?:on|ahead)|head on|face on|dead cent(?:er|re)|squarely|from the front|faces? (?:the )?camera|frontally)\b"
    )
    angled = has(r"\b(?:three quarters?|3/4|¾)\b")
    profile = has(
        r"\b(?:side (?:view|profile|on|elevation|shot|angle)|(?:left|right) profile|in profile|profile (?:view|shot)|from (?:the )?(?:(?:left|right) )?side|(?:camera|view(?:ed)?|shot|seen) (?:placed |positioned )?(?:on|at|from) (?:the )?(?:left|right))\b"
    )
    elevation = re.search(
        r"\b(\d{1,2}(?:\.\d+)?)\s*(?:°|deg(?:ree)?s?)\s*(?:above|down(?:ward)?|elevation|high angle|looking down|from above)|\b(?:elevation|elevated|looking down|downward angle|above horizontal) (?:of |by |at )?(\d{1,2}(?:\.\d+)?)\s*(?:°|deg)",
        t,
    )
    tilt = min(90, float(elevation[1] or elevation[2])) if elevation else None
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
            -1
            if has(
                r"left (?:side|profile|three|3/4)|(?:view(?:ed)?|camera|shot|seen) (?:on|at|from) (?:the )?left"
            )
            else 1
        )
    elif has(r"\b(?:rear view|back view|from behind|rear facing)\b"):
        yaw = 180
    # For a vessel whose handle and outlet span the X axis, a generic
    # profile should show both silhouettes. Named viewpoints retain their yaw.
    if (
        profile
        and kind in {"mug", "kettle", "pump", "flask", "lamp"}
        and not has(
            r"(?:left|right) (?:profile|side)|(?:camera|shot|view) from (?:the )?(?:left|right)"
        )
    ):
        yaw = 0
    if kind in {"mug", "kettle", "lamp", "flask"} and reverse and (not profile or yaw == 0):
        yaw = 180 - (yaw or 0)
    tight = has(
        r"\b(?:macro|tight(?:ly)?|extreme close|detail (?:of|shot)|close (?:up|on)|fills? (?:the )?frame|closeup)\b"
    )
    full = has(
        r"\b(?:full(?:y)?|whole|entire|uncropped|head to toe|complete|in full|no cropping|fully visible|room around|uncut)\b"
    )
    feature = None
    match = re.search(
        r"(?:tight(?:ly)?|macro|detail|close ?up|close on|push\w* (?:in )?(?:to|towards?|on)|zoom\w* (?:in )?(?:on|to)|focus (?:on|to)|start\w* (?:on|at)|begin\w* (?:on|at)|end\w* on)\b[^.;,]{0,42}?\b(grille?|blades?|rotor|hub|cap|lid|sprayer|nozzle|stopper|pull tab|tab|top|label|face|dial|lens(?! shift)|spout|handle|rim|base|shade|crown|button|switch|earbuds?|earphones?|hinge|keyboard|trackpad|screen|display|keys|wheel|dropper|pipette|pump head|actuator|bulb|flame|wick|lever|knob|tip|bezel|strap|hands|camera bump|camera module|shutter|logo|lettering|nib|indicator|outlet)\b",
        t,
    )
    if match and not re.search(r"\b(?:with|against|and|under|behind|wearing)\b", match[0]):
        feature = match[1]
    if feature == "top" and re.search(r"\btop (?:down|view|of the frame)\b", t):
        feature = None
    if kind in {"ring", "lens"}:
        detail = re.search(
            r"\b(?:macro|detail|close ?up|close on|push\w* (?:in )?to|focus on)\b[^.,;]{0,32}?\b(diamond|gemstone|prongs?|front element|focus ring|aperture|iris)\b",
            t,
        )
        if detail:
            feature = detail[1]
        elif kind == "lens" and feature == "lens":
            # The bare noun denotes the entire product, not just its front glass.
            feature = None
    high = has(
        r"\b(?:high angle|looking down|from (?:slightly |just |obliquely )?above|(?:slightly |gently )?elevated|raised (?:camera|view)|(?:camera|viewpoint) (?:is )?(?:high|higher)|downward angle|above eye level)\b"
    )
    if has(r"\b(?:above and (?:to )?(?:the )?|high (?:on )?(?:the )?)(?:left|right)\b"):
        high = True
        yaw = -40 if has(r"(?:above and (?:to )?(?:the )?|high (?:on )?(?:the )?)left\b") else 40
    if tilt is None and has(r"\b(?:slightly|just) above (?:the |its )?(?:rim|lip)\b"):
        tilt = 12
    if tilt is None and high and has(r"(?:slightly|gently|just) (?:above|elevated|high)"):
        tilt = 19
    return {
        "yaw": yaw,
        "top": top and tilt is None,
        "turn_to": turn_to,
        "full": full,
        "tight": tight,
        "feature": feature,
        "reverse": reverse,
        "level": straight
        or profile
        or has(r"\b(?:eye level|level camera|straight back|straight in|horizontal view)\b"),
        "high": high or tilt is not None,
        "elevation": tilt,
        "profile": profile,
        "low": has(r"\b(?:low angle|from below|looking up)\b"),
        "wide": has(
            r"\b(?:wide shot|wide view|generous space|negative space|plenty of room|wide framing)\b"
        ),
        "flat": kind in {"phone", "watch", "pen", "flashlight", "toothbrush", "razor", "lens"}
        and has(
            r"\b(?:flat lay|lying (?:flat|down|on)|lies? flat|laid flat|face up|resting flat)\b"
            if kind != "lens"
            else r"\b(?:on its side|lying (?:flat|down|on)|horizontal(?:ly)?|faces (?:the )?camera|front facing)\b"
        ),
    }


def _end_side(t, parts):
    match = re.search(
        rf"\b(?:{parts})\b(?: (?:end|side|is|are|points?|pointing|faces?|facing|sits?|extends?|aimed|towards?|to|at|on|the|frame|screen|viewer.s|camera|directly|straight|far|goes))* (left|right)\b",
        t,
    )
    return (1 if match[1] == "right" else -1) if match else 0


def _toe_side(t):
    return _end_side(
        t, "toes?|tips?|shoes?|boots?|sneakers?|trainers?|facing|pointing"
    ) or -_end_side(t, "heels?")


def _form_view(t, kind, shot):
    t = t.replace("-", " ")
    if kind in {"fork", "spoon"}:
        end = _end_side(t, "tines?|prongs?|teeth|tips?|head|bowl|fork|spoon")
        handle = _end_side(t, "handle|grip|stem")
        shot["reverse"] = (end or -handle) < 0
        shot["flat"] = True
        shot["yaw"] = 180 if shot["reverse"] else 0
        if shot["elevation"] is None and (
            re.search(r"\b(?:overhead|from above|straight down|topdown)\b", t)
            or not any(shot[k] for k in ("high", "low", "level"))
        ):
            shot["top"] = True
    elif kind in {"boot", "shoe"}:
        toe = _toe_side(t)
        shot["face_end"] = bool(
            re.search(
                r"\b(?:to|so|until|ends?|ending|finishes?|finally|then|turns?|rotates?)\b[^.;]{0,54}\b(?:(?:fac(?:e|es|ing)|point(?:s|ing)?) (?:directly |straight )?(?:towards? |at )?(?:the )?(?:camera|viewer|front|forward)|front (?:view|on|facing)|head on|straight on)\b",
                t,
            )
        )
        if toe:
            shot["yaw"] = -90 * toe
        elif shot["yaw"] is None and re.search(r"\bprofile\b", t):
            shot["yaw"] = 90
        if toe or shot["profile"] or shot["face_end"]:
            shot["level"] = True
    elif re.search(
        r"\b(?:front(?:al)? (?:shot|angle|camera|viewpoint)|straight from (?:the )?front|seen from front|frontally|steady front)\b",
        t,
    ):
        shot.update(yaw=0, level=True)


def _handle_motion(t):
    """Distinguish a position adjective from a change of extension."""
    t = re.sub(
        r"\b(?:camera|viewpoint) (?:slowly |steadily )?(?:rises?|lifts?|lowers?|descends?)\b", "", t
    )
    raise_cue = r"\b(?:extend(?:s|ing)?|rais(?:e|es|ing)|ris(?:e|es|ing)|lift(?:s|ing)?|pops? up|pull(?:s|ed|ing)? (?:up|out)|slid(?:e|es|ing) (?:straight |smoothly |slowly )?(?:up(?:wards?)?|out)|telescopes?(?: up| out)?|(?:moves?|travels?|goes?) (?:straight |smoothly |slowly )?(?:up(?:wards?)?|out)|(?:is |gets )?(?:slowly |gradually |smoothly )(?:raised|extended|pulled up)|to (?:its )?(?:full(?:y)? )?(?:extension|extended|raised|upright|up))\b"
    lower_cue = r"\b(?:retract(?:s|ing)?|lower(?:s|ing)?|descend(?:s|ing)?|collapses?|(?:slides?|moves?|goes?|push(?:es|ed)?) (?:back )?(?:down|in)|returns? to (?:rest|base)|(?:is |gets )?(?:slowly |gradually |smoothly )(?:lowered|retracted)|to (?:fully )?(?:retracted|lowered|collapsed|rest))\b"
    up, down = re.search(raise_cue, t), re.search(lower_cue, t)
    rest = bool(re.search(r"\b(?:raised|extended|fully up|pulled out|full extension)\b", t))
    if re.search(
        r"\b(?:no|never|does not|do not|without) (?:any |handle )?(?:extend\w*|rais\w*|ris\w*|lift\w*|retract\w*|lower\w*)\b",
        t,
    ):
        return False, False, rest
    return bool(up), bool(down), rest and not (up or down)


def _subject_words(text):
    """Exclude taking-lens instructions only from product identification."""

    def resolve(match):
        before, after = text[: match.start()], text[match.end() :]
        # A camera operator can frame a product that is itself a lens.
        # In "focus the shot on", shot is the object of the framing verb.
        if match[0].startswith("shot on ") and re.search(
            r"\b(?:the|a|this|that|my|our|your|its|their|his|her|another|opening|final|first|last|tight|wide|close|hero|studio|product) $",
            before,
        ):
            return match[0]
        if re.match(
            r" (?:as (?:\w+ ){0,5}(?:subject|object|product|hero|protagonist|cent(?:er|re)piece|focal point|focus|prop)|"
            r"(?:standing|resting|sitting|lying|spinning|rotating|displayed|mounted|placed) (?:flat|upright|on|in|against)|"
            r"on (?:\w+ ){0,4}(?:turntable|plinth|pedestal|shelf|display stand))\b",
            after,
        ):
            return match[0]
        return "taking optics"

    return re.sub(
        r"\b(?:(?:use|using|through|with|via|fit|mount|choose|(?:film(?:ed)?|shoot|shot|capture[d]?) on) (?:an? |the )?"
        r"(?:(?:\d+(?:\.\d+)?(?: ?[-–—] ?\d+)? ?mm|f/?[\d.]+|camera|(?:ultra[- ]?)?wide[- ]angle|"
        r"prime|zoom|telephoto|macro|portrait|fixed|cinema|standard|photographic|normal|anamorphic|"
        r"fisheye|fish[- ]eye|pancake|interchangeable|cine|mirrorless|dslr|tilt[- ]shift) ){0,5}?|"
        r"(?:taking|shooting|filming) )"
        r"lens\b(?! (?:barrel|cap|hood|case|cloth|adapter))",
        resolve,
        text,
    )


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
        r"\b(top[ -]down|side (?:profile|view)|overhead (?:view|shot)|elevated view|product|hero|packshot|commercial|advert|ad|promo|showcase|studio|turntable|tabletop|macro|plinth|pedestal|close[- ]?up|still life|beauty shot|pack shot|catalog|reveal|shot of|orbits?|spins?|rotates?|locked camera|camera push|lid opens|light sweep|on a table|lens[ -]shift|shift the lens|wristwatch|dial|strap|front view|flat lay|photograph|still|sweep|backdrop|surface|background|floor|highlight|turns?|frame|shot|camera|pan|push in|pushes in|pull back|lighting)\b"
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
    subject = _subject_words(t)

    def identifies(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", subject)

    kind = next((k for k, p in kinds.items() if identifies(p)), None)
    if kind in {None, "ring"} and identifies(
        r"lens (?:barrel|with (?:a |an |its )?(?:\w+ ){0,4}(?:focus ring|zoom ring|aperture|front element|barrel))"
    ):
        kind = "lens"
    if kind == "lens" and has(r"\bcamera (?:body|with|fitted|featuring|wearing|and)\b"):
        kind = "camera"
    if kind == "lens" and has(r"\bphone\b[^.;]*\bcamera lens\b"):
        kind = "phone"
    if kind == "tin" and has(r"\b(?:muffin|cake|baking|bread|roasting) tin\b"):
        return None
    score = 83
    if not kind:
        for k, p in {
            "phone": "phone",
            "watch": "watch",
            "camera": "camera (?:body|taking optics|with (?:a )?lens|on (?:a )?(?:plinth|pedestal))",
            "box": "box|packaging",
            "pen": "pen",
            "speaker": "speaker",
            "mouse": "mouse",
            "lens": r"lens(?= (?:on|with|stands|sits|rotates|spins|barrel)|$|[,.;])",
            "ring": r"(?<!focus )(?<!zoom )(?<!key )(?<!boxing )(?<!wrestling )(?<!saw )ring(?= (?:with|on|sits|rests|spins|rotates|against|made|in)|$|[,.;])",
            "tin": r"canister",
            "can": "(?:a|the|sleek|cold|chilled) can(?= (?:on|with|sits|spins|rotates|against)|$|[,.])",
            "flask": "flask",
            "gamepad": "controller",
        }.items():
            if identifies(p) and (context or t == k):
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
    if kind in _FORMS and has(
        r"\b(?:boot(?:s|ing)? (?:the |a )?(?:system|computer|machine)|fork in (?:a |the )?(?:path|road|trail)|personal trainer|carry on (?:with|walking|talking|working))\b"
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
    constraint = _occlusion(t, kind)
    if (
        not constraint
        and kind in {"box", "bottle", "watch", "candle", "jar", "mug"}
        and not context
        and len(t.split()) > 14
        and not has(
            r"\b(?:spins?|rotates?|orbits?|dolly|lighting|cap|lid|ceramic|glass|metal|label)\b"
        )
    ):
        return None
    if kind == "bottle" and has(r"\b(?:dropper|pipette)\b"):
        kind = "serum"
    if t in {"bottle", "jar", "watch", "box", "can", "mug"}:
        score = 50
    color, finishes = _appearance(t, kind)
    matches = _matching_parts(_part_text(t, kind), kind)
    # A material alone need not remove the paint from a lamp's main shell.
    # A separately named color or metal (e.g. steel) still takes precedence.
    if (
        kind == "lamp"
        and "body" in color
        and "shade" not in color
        and "metal" in finishes.get("shade", [])
        and not has(r"\b(?:bare|unpainted|raw|uncoated)\b")
    ):
        matches = sorted({*matches, "shade"})
    body_finish = finishes.get("body", [])
    surface_finish = finishes.get("surface", [])
    shot = _shot(t, kind)
    if kind in _FORMS:
        _form_view(t, kind, shot)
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
    seamless = has(
        r"\b(?:seamless|infinity|cyclorama|edge[- ]?less|unbroken|continuous (?:backdrop|surface|sweep)|(?:solid|plain|uniform|flat) (?:\w+ ){0,2}(?:background|backdrop|studio)|no (?:visible )?(?:horizon|seam|edges?|floor line))\b"
    )
    if (
        "surface" in color
        and "back" not in color
        and not {"wood", "stone"}.intersection(surface_finish)
    ):
        back = color["surface"]
    if back == "warm ivory":
        back = "ivory"
    if (
        kind in {"vase", "lamp", "fan", "ring", "tin", "lens", *_FORMS}
        and not low
        and "back" not in color
        and "surface" not in color
    ):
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
        seamless=seamless,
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
    if kind == "bottle" and has(
        r"\bcork(?: stopper)? (?:slowly |gently )?(?:lifts?|pops?|rises?|pulls? out)\b"
    ):
        flags["open"] = True
    if kind in _CLOSE:
        if (
            has(
                r"\b(?:opens|unfolds?|flips? up|swings? (?:back|up|out)|raises?|rises?|opening|lifting)\b"
            )
            and has(
                r"\b(?:lid|laptop|screen|top|case|tab|cap|hinge|stopper|dropper|box|cover|jar|bottle|can)\b"
            )
            and not has(r"\b(?:camera|viewpoint|crane) (?:slowly )?(?:rises?|raises?)\b")
        ):
            flags["open"] = True
        if has(
            r"\b(?:folds? shut|swings? shut|shuts?|descends?|lowers?|folds? down|returns? (?:to )?(?:closed|shut|into place|to the bottle))\b"
        ) and not has(r"\b(?:camera|viewpoint|crane) (?:slowly )?(?:descends?|lowers?)\b"):
            flags["close"] = True
    if has(
        r"\b(?:button|switch|actuator|lever|pump(?: head)?|shutter) (?:is |gets |slowly |gently |smoothly )*(?:push(?:es|ed)? down|pushed|press\w*|depress\w*|moves? down|goes down|sinks?|travels? down|lowers?|slides? down)\b"
    ):
        flags["press"] = True
    flags["plain"] |= not (name or flags["label"])
    if kind == "ring":
        flags["stone_set"] = (
            "gem" in color
            or has(
                r"\b(?:engagement|solitaire|diamonds?|gemstones?|prongs?|centre stone|center stone)\b"
            )
        ) and not has(
            r"\b(?:without|no|free of) (?:a |any )?(?:gemstones?|stones?|diamonds?|gems?)\b"
        )
        if has(
            r"\b(?:pav[eé]|halo setting|eternity|signet|cluster|three[ -]stone|pear[ -]cut|princess[ -]cut|emerald[ -]cut|square[ -]cut|bezel[ -]set|six[ -]prong)\b"
        ):
            missing.append("specialized ring design")
    if kind == "tin":
        flags["lidless"] = has(r"\b(?:lidless|without (?:a |its |the )?lid|no lid)\b") or (
            has(r"\bopen (?:\w+ ){0,2}(?:tin|canister)\b")
            and not flags["close"]
            and not flags["open"]
        )
        if has(
            r"\b(?:hinge\w*|slide[ -]off|sliding lid|lid (?:slowly )?(?:slides|swings|flips)|flip[ -]top|screw[ -]top|unscrew\w*|twist[ -]off|latch)\b"
        ):
            missing.append("specialized lid mechanism")
    if kind == "lens":
        if has(
            r"\b(?:focus ring|zoom ring|iris|aperture|barrel) (?:slowly |gently )?(?:turns?|rotates?|opens?|closes?|extends?|retracts?|spins?)\b"
        ):
            missing.append("moving lens components")
        if has(r"\b(?:lens hood|lens cap|tripod mount)\b"):
            missing.append("lens accessories")
    if kind in {"ring", "tin", "lens"} and has(
        r"\b(?:two|three|pair of|row of|collection of|several|multiple) (?:[a-z-]+ ){0,3}(?:rings|bands|tins|canisters|lenses)\b"
    ):
        missing.append("additional products")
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
    if kind == "lipstick" and has("twist|wind up|rise") and not flags["close"]:
        flags["open"] = True
    if has(
        r"\b(?:no|without|avoid|hide) (?:a |any |visible |the )*(?:pedestal|plinth|turntable|platform|display stand|base edge|receiver|riser)\b"
    ) or (
        seamless
        and not has(
            r"\b(?:on|atop|with|over|above) (?:\w+ ){0,5}(?:pedestal|plinth|podium|platform|turntable|slab|display stand)\b"
        )
    ):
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
    if (
        kind == "tin"
        and flags["open"]
        and has(
            r"\b(?:lid|cover)\b[^.,;]{0,48}\b(?:and|then) (?:slowly |gently )?(?:returns|reseats|settles back)\b"
        )
    ):
        flags["close"] = True
    if flags["open"] and has(
        r"\b(?:then |and )?(?:returns?|settles? back|comes? back|drops? back|lowers? back|reseats?|goes back|slides? back) (?:down|on|onto|to|into|in place)\b"
    ):
        flags["close"] = True
    if (
        kind in _CLOSE
        and has(r"\b(?:open|lift|raise|unfold) (?:the |its )?(?:laptop|screen|tab|cover)\b")
        and not has(r"\b(?:an|the|already) open (?:laptop|screen)\b")
    ):
        flags["open"] = True
    if kind in _CLOSE and has(r"\b(?:close|fold) (?:the |its )?(?:laptop|screen|tab|cover)\b"):
        flags["close"] = True
    if has(
        r"\b(?:(?:already|held|stays?|remains?|keep (?:it|the lid)) (?:wide |fully )?open|no opening|(?:do not|does not|never) open)\b"
    ):
        flags["open"] = False
    if (
        kind in _CLOSE
        and has(
            r"\b(?:an|already|shown|sitting|held|stands?|sits?|partially|half|wide|fully)[ -]open (?:laptop|lid|case|box|bottle|jar|cover|can|cap)\b"
        )
        and not has(r"\b(?:opens|opening|lifts|swings)\b")
    ):
        flags["open"] = False
    if has(
        r"\b(?:no|without|never|does not|do not) (?:any |a )?(?:button |switch )?(?:press\w*|depress\w*|click\w*)\b"
    ):
        flags["press"] = False
    if kind in _FORMS:
        if kind == "suitcase":
            flags["open"], flags["close"], flags["raised"] = _handle_motion(t)
            if has(r"\b(?:opens?|opening|unzips?|unzipping|closes?)\b(?![ -]up)"):
                missing.append("opening luggage shell")
        elif kind in {"boot", "shoe"}:
            flags["pair"] = has(
                r"\b(?:pair of|two|both)\b[^.,;]{0,44}\b(?:boots|shoes|sneakers|trainers|wellies|wellingtons|rainboots|plimsolls)\b"
            ) or (
                has(
                    r"\b(?:boots|shoes|sneakers|trainers|wellies|wellingtons|rainboots|plimsolls)\b"
                )
                and not has(r"\b(?:one|single|lone)\b")
            )
            if kind == "shoe" and has(
                r"\b(?:high[ -]?tops?|stilettos?|high heels?|loafers?|sandals?|dress shoes?)\b"
            ):
                missing.append("specialized footwear")
        elif kind == "fork":
            count = re.search(r"\b(\d+|two|three|four|five|six)[ -](?:tines?|prongs?)(?:d)?\b", t)
            number = count[1] if count else "four"
            flags["tines"] = (
                int(number)
                if number.isdigit()
                else {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}[number]
            )
            if not 2 <= flags["tines"] <= 6:
                missing.append("unsupported tine count")
                flags["tines"] = 4
        if kind in {"fork", "spoon", "suitcase"} and has(
            r"\b(?:two|three|pair of|row of|set of|several) (?:[\w-]+ ){0,4}(?:forks|spoons|suitcases|bags)\b|\bforks?\b.*\bspoons?\b|\bspoons?\b.*\bforks?\b"
        ):
            missing.append("additional products")
    if sensor:
        for key in ("open", "close", "press", "rack", "float", "sweep", "dof"):
            flags[key] = False
    windows = _windows(t)
    if kind == "suitcase":
        for clause in re.split(r"[;]|\.(?!\d)|\b(?:then|while)\b", t):
            if any(_handle_motion(clause)[:2]) and _timing(clause) != [1, 96]:
                windows.setdefault("joint", _timing(clause))
    interval = _timing(t)
    default = [1, 96] if len(windows) > 1 else interval
    joint = windows.get("joint", default)
    articulation = _articulation(t, kind, flags, joint)
    if kind == "suitcase":
        articulation.update(
            mode="extend",
            rest=int(flags["raised"]),
            poses=_sequence(t, joint, flags["open"], flags["close"])
            if flags["open"] or flags["close"]
            else [],
        )
    power = _power(t, kind, sensor, default)
    if power:
        req.append("changing illumination")
        windows["power"] = [power[0][0], power[-1][0]]
    if articulation["limited"]:
        missing.append("hinge angle outside travel")
    if kind in {"lamp", "flashlight"}:
        flags["lit"] = not has(
            r"\b(?:switched off|unlit|turned off|lamp off|light off|off at first|not lit|powered off)\b"
        ) and (
            kind == "lamp"
            or has(r"\b(?:lit|switched on|powered on|light on|glowing|illuminated|shining)\b")
        )
        if power:
            flags["lit"] = bool(power[0][1])
        elif not sensor and has(
            r"\b(?:lamp|bulb|flashlight) (?:slowly |gradually )?(?:pulses?|changes? brightness|(?:turns?|switches?|fades?) (?:on|off))\b"
        ):
            missing.append("changing illumination")
    action = (flags["open"] or flags["close"]) and (kind in _CLOSE or kind == "suitcase")
    if kind == "tin" and flags["lidless"]:
        action = False
    if kind in {"bottle", "flask", "jar"} and has(
        r"\b(?:capless|lidless|(?:no|without) (?:a )?(?:cap|lid))\b"
    ):
        action = False
    if kind == "candle" and (flags["lit"] or not has("cap|lid")):
        action = False
    if kind == "perfume" and flags["press"]:
        action = False
    if (
        kind == "perfume"
        and has(r"uncapped|without (?:a )?cap|no cap|exposed")
        and not has(r"cap (?:slowly )?(?:lifts?|rises?|comes off)")
    ):
        action = False
    if action:
        req.append(
            {"suitcase": "telescoping handle", "lipstick": "lipstick mechanism"}.get(
                kind, "moving closure"
            )
        )
    elif (flags["open"] or flags["close"]) and has("cap|lid|hinge"):
        missing.append("opening mechanism")
    if not action:
        articulation["poses"] = []
    elif flags["open"] and flags["close"]:
        windows["joint"] = [articulation["poses"][0][0], articulation["poses"][-1][0]]
    if flags["press"] and kind in {
        "pump",
        "perfume",
        "gamepad",
        "toaster",
        "lamp",
        "flashlight",
        "toothbrush",
        "razor",
        "camera",
    }:
        req.append("button travel")
        held = has(
            r"\b(?:stays? down|held down|holds? (?:it )?down|remains? (?:depressed|down)|without releas\w*)\b"
        )
        count = 2 if has(r"\b(?:twice|two presses|double[- ]click)\b") and not held else 1
        articulation["actuator"] = _track(
            joint, returning=not held, hold=has(r"\b(?:hold|pause|dwell)\w*\b"), repeats=count
        )
    # Isolate local motion and negated instructions before inferring subject turns.
    motion_text = re.sub(
        r"\b(?:no|without|avoid|never|do not|does not|don't|not|zero) (?:any |a |the |camera |product |object |further )*(?:rotat\w*|spin\w*|turn\w*|parallax|orbit\w*|zoom\w*|push\w*|dolly\w*|pan\w*)\b",
        "",
        t,
    )

    motion_text = re.sub(
        r"\bturn(?:s|ing)? (?:the )?(?:(?:lamp|light|flashlight|bulb|torch) )?(?:slowly |gradually )?(?:on|off)\b",
        "",
        motion_text,
    )
    motion_text = re.sub(
        r"\b(?:cap|lid|button|switch|lever|actuator|pump head|dropper) (?:slowly |gently )?(?:pulls? (?:back|away)|pushes? in|slides? (?:away|back)|turns?|rotates?|spins?)\b",
        "",
        motion_text,
    )

    if kind == "suitcase":
        motion_text = re.sub(
            r"\b(?:spinner|(?:handle|rails?|grip) (?:slowly |smoothly )?(?:pulls? out|pushes? in))\b",
            "",
            motion_text,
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
    if flags["rotor"]:
        flags["ramp"] = has(
            r"\b(?:spins? up|accelerat\w*|speeds? up|starts?|from rest|gains? speed|ramps? up)\b"
        )
        flags["coast"] = has(
            r"\b(?:coasts?|slows? down|stops?|decelerat\w*|winds? down|spins? down)\b"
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
    fixed_product = has(
        r"\b(?:stationary|motionless|fixed|static) (?:product|object|hero|turntable)|(?:product|object|bottle|can|hero|kettle|fan|watch|lamp|mug) (?:is |remains |stays |perfectly )*(?:static|still|fixed|stationary|motionless)|(?:no|without|zero) (?:any |product |object )?(?:spin|rotation)|(?:does not|doesn't|do not) (?:spin|rotate|turn)"
    )
    if constraint and has(
        r"\b(?:stationary|motionless|fixed|static) (?!(?:camera|viewpoint|view|shot)\b)(?:\w+ ){0,2}(?:mug|cup|kettle|flask|watch|can|phone|bottle)\b"
    ):
        fixed_product = True
    if fixed_product:
        spin = False
    lock = sensor or has(
        r"\b(?:locked(?:[ -]off)?|(?:static|fixed|stationary|steady|still|motionless) (?:camera|viewpoint|view|shot|framing|image|photo)|(?:camera|viewpoint|framing|view) (?:is |stays |remains |perfectly |completely )*(?:fixed|static|still|stationary|steady|motionless)|no camera (?:move\w*|motion|travel)|tripod|still (?:life|product|photograph|render|of)|(?:studio|product|catalog|packshot) still|no motion|no movement|hold (?:the |a |an )?(?:steady|fixed|camera|viewpoint|view|framing))\b"
    )
    if has(
        r"\b(?:static|motionless|still) (?:image|photo|frame|render|life)\b|\b(?:studio )?still of\b"
    ) and not (push or pull or orbit):
        lock = True
    fixed_view = (
        shot["yaw"] is not None
        or shot["top"]
        or shot["high"]
        or shot["low"]
        or shot["level"]
        or shot["flat"]
    )
    if has(
        r"\b(?:stationary (?:side |front |elevated |wide )?(?:view|camera|shot)|camera (?:does not|doesn't|never) move|camera stays put|keep (?:the )?camera (?:still|stationary|fixed)|fixed viewpoint|(?:from|in) (?:a )?fixed position)\b"
    ) or (fixed_view and not (orbit or push or pull)):
        lock = True
    if lock:
        orbit = push = pull = False
    if sensor:
        spin = False
    if constraint and not (spin or orbit or sensor):
        if not fixed_product and not has(
            r"\b(?:no motion|no movement|still life|still image|static image|still photo)\b"
        ):
            spin = True
        elif fixed_product and not lock:
            orbit = True
    if not any(
        (
            orbit,
            push,
            pull,
            spin,
            lock,
            rotor,
            flags["tick"],
            power,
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
        if constraint:
            part = re.sub(r"\d+(?:\.\d+)?\s*(?:°|degrees?)\s*(?:above|down|elevation)", "", part)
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
        return sign * (-1 if reverse else 1) * (angle if angle is not None else default)

    sweep = _OCCLUSION_VIEWS[constraint["feature"]][2] if constraint else None
    if sweep and orbit and spin:
        sweep /= 2
    motion = {
        "orbit": degrees("camera", sweep or 31, 1) if orbit else 0,
        "spin": degrees("product", sweep or (360 if has("turntable|spin|revolution") else 90), -1)
        if spin
        else 0,
        "push": -1 if pull else int(push),
        "lock": lock,
    }
    if kind in {"shoe", "boot"} and shot["face_end"] and (spin or orbit):
        side = _toe_side(t.replace("-", " "))
        if (
            side
            and spin
            and not orbit
            and not has("clockwise|turns? (?:to )?(?:the )?(?:left|right)")
        ):
            motion["spin"] = -side * abs(motion["spin"])
        shot["yaw"] = motion["spin"] - motion["orbit"]
        if side and not math.isclose(math.sin(math.radians(shot["yaw"])), -side, abs_tol=0.01):
            missing.append("conflicting toe direction and turn")
    if constraint:
        feature = constraint["feature"]
        req.append(f"{feature} {constraint['start']} to {constraint['end']}")
        directed = moves(
            r"clockwise|(?:right|left)[ -]to[ -](?:left|right)|(?:orbit|turn|rotate|spin|arc)s? (?:to )?(?:the )?(?:left|right)\b"
        )
        cap_loop = (
            kind == "flask"
            and feature == "handle"
            and has(
                r"\b(?:carry(?:ing)?|finger|loop|cap|lid|top)[ -](?:loop|handle)|handle on (?:the )?(?:cap|lid)"
            )
        )
        if (
            glass
            or sensor
            or cap_loop
            or (feature == "label" and flags["plain"])
            or not _orient_occlusion(shot, motion, constraint, directed)
        ):
            missing.append(f"{feature} visibility transition")
        elif feature == "spout" and not (shot["high"] or shot["low"] or shot["level"]):
            # A raised outlet can peek out over the lid at a steep angle.
            shot["elevation"] = 4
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
        if (
            miss == "changing illumination"
            and power
            and not has(
                r"\b(?:key|studio|rim|background|fill) light (?:turns?|switches?|fades?) (?:on|off)\b"
            )
        ):
            continue
        if miss == "camera travel outside orbit or dolly" and sensor:
            continue
        if kind == "suitcase" and miss == "free body dynamics":
            # "Rolling" can describe the bag class. Keep actual travel unsupported.
            travel = re.sub(
                r"\brolling (?=(?:[\w-]+ ){0,2}(?:case|luggage|suitcase|carry[ -]?on|bag)\b)", "", t
            )
            if re.search(pat, travel) and not re.search(
                r"\b(?:no|without) (?:any )?(?:" + pat + r")", travel
            ):
                missing.append(miss)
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
        if has(r"\b(?:uncapped|capless|lidless|(?:no|without) (?:a )?(?:cap|lid))\b"):
            missing.append("cork stopper")
        else:
            flags["cork"] = True
            req.append("cork stopper")
    if kind == "laptop" and has(
        r"\b(?:typing|types|webpage|desktop interface|wallpaper|video playing|application|screen shows|screen displays)\b"
    ):
        missing.append("display content or interaction")
    if kind in {"earbuds", "laptop"} and has(r"\b(?:detaches|separates|lifts off|comes off)\b"):
        missing.append("detachable parts")
    if kind == "earbuds" and has(
        r"\b(?:earbuds?|buds?) (?:slowly |gently )?(?:emerge|rise|lift|float|fly|pop out)\w*\b"
    ):
        missing.append("earbud extraction")
    if kind == "lamp" and has(
        r"\b(?:arm|shade|head) (?:slowly |gently )?(?:bend|tilt|pivot|swing|rotat|lower|rise|extend|swivel)\w*\b"
    ):
        missing.append("lamp articulation")
    if kind in {"laptop", "lamp", "flashlight"} and has(
        r"\b(?:color changing|colour changing|changes? colou?r|cycles? through|rainbow|strobe)\b"
    ):
        missing.append("changing light color or pattern")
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
            "tin",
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
        not in {
            "can",
            "perfume",
            "jar",
            "serum",
            "flask",
            "bottle",
            "pump",
            "tube",
            "mug",
            "box",
            "tin",
        }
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
        "matching": matches,
        "articulation": articulation,
        "power": power,
        "explicit": sorted(color),
        "glass": glass,
        "motion": motion,
        "window": interval,
        "windows": windows,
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


# Use object names at construction precision. Blender appends numeric suffixes
# to repeated parts. Subject overrides prevent a bezel, lid or base elsewhere
# in the assembly from pulling the close-up off target.
_LANDMARKS = {
    "grille": "Front guard|Grille hoop|Grille medallion",
    "blades": "Blade|Hub",
    "hub": "Hub inset|Hub trim",
    "cap": "Cap|Cork stopper|Screw lid|Hollow stopper|Dropper collar|Rubber bulb|Candle cover",
    "lid": "Lid|Lid shell|Screw lid|Cover|Flip top|Candle cover|Screen housing",
    "dial": "Dial|Polished bezel|Display",
    "lens": "Front element|Filter thread|Iris|Camera lens",
    "label": "Cartouche|Printed patch|Print .*|Badge",
    "spout": "Spout|Gooseneck|Spout rim",
    "handle": "Loop handle|Handle|Ergonomic handle|Grip",
    "rim": "Lip|Rolled seam|Rim|Rolled shade rim|Spout rim",
    "shade": "Shade|Rolled shade rim",
    "top": "Screw lid|Hollow stopper|Lid|Cap|Bezel|Lid shell|Cover",
    "actuator": "Actuator crown|Jet|Spout|Outlet",
    "button": "Action button|Switch|Shutter|Tactile control|Button|Actuator crown|Side key",
    "base": "Base|Oval base|Power base|Base ring|Foot|Base seam",
    "earbuds": "Acoustic pod|Mesh vent|Ear tip|Earbud stem",
    "hinge": "Clutch|Hinge barrel|Hinge pin",
    "keyboard": "Keycap|Space bar",
    "screen": "Display|Rear LCD|Screen glass",
    "pipette": "Dropper collar|Rubber bulb|Pipette",
    "tab": "Pull tab|Tab bridge|Rivet",
    "wheel": "Wheel|Wheel inlay",
    "bulb": "Opal bulb|Rubber bulb|Emitter",
    "hands": "Hand|Pinion",
    "indicator": "Charge indicator|Indicator|Status light|Charge|Power symbol",
    "knob": "Knob|Browning knob|Speed selector",
    "tip": "Nib|Pigment|Ear tip|Tuft",
    "bezel": "Bezel|Polished bezel|Crystal seat",
    "strap": "Strap|Stitch",
}
_ALIASES = {
    "grill": "grille",
    "rotor": "blades",
    "blade": "blades",
    "logo": "label",
    "lettering": "label",
    "stopper": "cap",
    "sprayer": "actuator",
    "nozzle": "actuator",
    "pump head": "actuator",
    "dropper": "pipette",
    "face": "dial",
    "earbud": "earbuds",
    "earphone": "earbuds",
    "earphones": "earbuds",
    "keys": "keyboard",
    "display": "screen",
    "pull tab": "tab",
    "camera bump": "lens",
    "camera module": "lens",
    "switch": "button",
}
_SUBJECT_MARKS = {
    ("ring", "diamond"): "Brilliant",
    ("ring", "gemstone"): "Brilliant",
    ("ring", "prong"): "Claw",
    ("ring", "prongs"): "Claw",
    ("lens", "focus ring"): "Focus ring",
    ("lens", "aperture"): "Iris blade",
    ("lens", "iris"): "Iris blade",
    ("lens", "front element"): "Front element",
    ("tin", "rim"): "Rim",
    ("watch", "crown"): "Crown|Crown knurl",
    ("watch", "face"): "Dial|Polished bezel|Display",
    ("phone", "lens"): "Camera lens|Camera platform",
    ("camera", "dial"): "Mode dial|Knurl",
    ("fan", "base"): "Oval base|Speed selector",
    ("can", "rim"): "Lid|Countersink",
    ("can", "top"): "Lid|Countersink|Pull tab",
    ("kettle", "lid"): "Lid|Knob|Knob stem",
    ("kettle", "rim"): "Lid",
    ("pump", "nozzle"): "Outlet|Spout",
    ("earbuds", "case"): "Charging cradle|Lid shell",
    ("tube", "cap"): "Cap|Flip top",
    ("perfume", "nozzle"): "Actuator crown|Atomizer aperture|Jet",
    ("perfume", "crown"): "Actuator crown|Crown seal",
    ("serum", "dropper"): "Rubber bulb|Dropper collar",
    ("toaster", "button"): "Button",
}


def _landmark(kind, feature):
    role = _ALIASES.get(feature, feature)
    pattern = _SUBJECT_MARKS.get(
        (kind, feature), _SUBJECT_MARKS.get((kind, role), _LANDMARKS.get(role, role))
    )
    return re.compile(r"(?:" + pattern + r")(?:\.\d+)?$", re.IGNORECASE) if pattern else None


def _visibility_matches(stats, state, side):
    if not stats["samples"]:
        return False
    if state == "hidden":
        return stats["occluded"] == stats["samples"]
    if state != "visible" or stats["visible"] * 2 < stats["samples"]:
        return False
    if side:
        return stats["screen_x"] * (1 if side == "right" else -1) > 0.05
    return True


def _view_height(kind, shot, height, articulated):
    # Depth-facing controls need a sight line over the surrounding lip.
    default = 10 if height > 3.3 else 16
    if kind in {"ring", "tin", "lens"}:
        default = {"ring": 29, "tin": 23, "lens": 35}[kind]
    if kind in {"mouse", "gamepad", "earbuds", "laptop"}:
        default = 23 if articulated else 31
    elif kind in {"watch", "fan", "phone"}:
        default = 5
    elif kind == "can" and articulated:
        default = 35
    elif kind in {"box", "kettle", "jar", "flask"} and articulated:
        default = 22
    if shot["feature"] in {
        "tab",
        "pull tab",
        "keyboard",
        "keys",
        "trackpad",
        "wheel",
        "top",
        "rim",
        "shutter",
    }:
        default = 47
    if shot["flat"]:
        default = 14 if kind == "lens" else 66
    elif kind == "lens" and shot["feature"] in {"front element", "iris", "aperture"}:
        default = 72
    if shot["level"]:
        default = 0
    if shot["high"] or shot["low"]:
        default = 0.25 if shot["low"] else 34
    if shot.get("elevation") is not None:
        default = shot["elevation"]
    return 90 if shot["top"] else default


def _support_fit(points, angles, elevation, focal, coverage):
    """Fit the perspective frustum to support planes of actual hero geometry.

    Each point constrains distance by depth + projected extent / coverage.
    For one view we can also balance each opposing pair of planes by moving
    the aim point in the image plane. During turns keep the rotation axis fixed.
    """
    import numpy as np

    mid = (points.max(0) + points.min(0)) * 0.5
    if len(angles) > 1:
        mid[:2] = 0
    x, y, z = (points - mid).T
    sx, sy = 2 * focal / (36 * coverage), 2 * focal / (20.25 * coverage)
    ce, se = math.cos(elevation), math.sin(elevation)
    distance = 0
    for a in angles:
        ca, sa = math.cos(a), math.sin(a)
        lateral = x * ca + y * sa
        depth = x * sa - y * ca
        vertical = z * ce - depth * se
        near = depth * ce + z * se
        if len(angles) > 1:
            extent = np.maximum(np.abs(lateral) * sx, np.abs(vertical) * sy)
            distance = max(distance, float((near + extent).max()))
        else:
            right, left = float((near + sx * lateral).max()), float((near - sx * lateral).max())
            top, bottom = float((near + sy * vertical).max()), float((near - sy * vertical).max())
            distance = max(right + left, top + bottom) * 0.5
            dx, dy = (right - left) / (2 * sx), (top - bottom) / (2 * sy)
            mid += np.array((dx * ca - dy * se * sa, dx * sa + dy * se * ca, dy * ce))
    return mid, distance


def _pool_light(hue, surface, height, incidence):
    """Return linear RGB and full-power spot watts in design units.

    A dielectric reflects some of the illuminant independently of its pigment.
    Estimate that return, then partially compensate selective absorption. Only
    attenuate channels, so a colored beam never acquires a missing wavelength.
    """
    rgb = _rgb(hue)
    reflectance = tuple(0.04 + 0.96 * c for c in _rgb(surface))
    floor = min(reflectance)
    intensity = max(max(rgb), 1e-6)
    color = tuple(c / intensity * (floor / r) ** 0.6 for c, r in zip(rgb, reflectance))
    # Cycles normalizes a spot like an isotropic point. For a diffuse
    # receiver L = P * reflectance * cos(theta) / (4*pi^2 * distance^2).
    # Bound gain on very dark receivers and leave headroom on white ones.
    peak = max(c * r for c, r in zip(color, reflectance))
    gain = 1.35 / (0.12 + peak)
    distance = height / incidence
    return color, gain * (math.tau * distance) ** 2 / incidence


def _strip_center(z, height):
    # The long side of a tracking rectangle is at most vertical. Allow
    # clearance even at the lowest point on a moving highlight path.
    return max(z, height * 0.5 + 0.55)


def _sweep_mesh(orbit):
    """Return one inward-facing receiver with a tangent floor-to-wall join.

    For stationary/shift/dolly views the sweep runs across the optical axis.
    It has no camera-side return, no overlapping plane and no radial triangles
    across the ground. Keep the bend's smooth normals off the planar receiver
    with an additional coplanar row. Arcing cameras need the circular version.
    """
    bend = [
        (9 + 3.6 * math.sin(i * math.pi / 96), 3.6 * (1 - math.cos(i * math.pi / 96)))
        for i in range(49)
    ]
    if not orbit:
        profile = [(-256, 0), (8.75, 0), *bend, (12.6, 4), (12.6, 256)]
        verts = [(x, y, z) for y, z in profile for x in (-256, 256)]
        faces = [(i, i + 1, i + 3, i + 2) for i in range(0, len(verts) - 2, 2)]
        return verts, faces
    n = 144
    verts = [(0, 0, 0)]
    faces = []
    for j, (r, z) in enumerate([(8.75, 0), *bend, (12.6, 4), (12.6, 128)]):
        for i in range(n):
            a = i * math.tau / n
            verts.append((r * math.sin(a), r * math.cos(a), z))
            u = 1 + j * n + i
            v = 1 + j * n + (i + 1) % n
            faces.append((u - n, v - n, v, u) if j else (0, v, u))
    return verts, faces


def _formed_shell(profile, flats=(0, 0), ribs=0, hollow=False):
    """Sweep a radial section around a circle or a rounded rectangular die.

    Radii are measured from the corner centres, so successive offsets leave
    constant wall thickness even along the flats. A third value on a station
    cuts longitudinal grooves only into that part of the profile.
    """
    x, y = flats
    if x or y:
        perimeter = [
            (sx * x, sy * y, math.pi / 2 * (q + j / 12))
            for q, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1)))
            for j in range(13)
        ]
    else:
        count = max(112, ribs * 6)
        perimeter = [(0, 0, math.tau * i / count) for i in range(count)]
    n = len(perimeter)
    section = [
        (cx, cy, math.cos(a), math.sin(a), (0.5 - 0.5 * math.cos(ribs * a)) ** 2)
        for cx, cy, a in perimeter
    ]
    verts, faces = [], []
    for radius, z, *groove in profile:
        depth = groove[0] if groove else 0
        for cx, cy, u, v, cut in section:
            r = radius - depth * cut
            verts.append((cx + r * u, cy + r * v, z))
    for j in range(len(profile) if hollow else len(profile) - 1):
        lo, hi = j * n, (j + 1) * n % len(verts)
        for i in range(n):
            k = (i + 1) % n
            faces.append((lo + i, lo + k, hi + k, hi + i))
    if not hollow:
        faces.extend((tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))))
    return verts, faces


def _brilliant(radius):
    """Round brilliant with a table, cut crown, girdle and pavilion."""
    vertices, faces = [], []
    for n, r, h, offset in (
        (8, 0.018, -0.84, 0.5),
        (16, 1, -0.035, 0),
        (16, 1, 0.035, 0),
        (8, 0.57, 0.34, 0.5),
    ):
        for i in range(n):
            a = math.tau * (i + offset) / n
            vertices.append((r * radius * math.cos(a), r * radius * math.sin(a), h * radius))
    faces.append(tuple(reversed(range(8))))
    for i in range(16):
        j = (i + 1) % 16
        faces.append((8 + i, 8 + j, 24 + j, 24 + i))
    for i in range(8):
        j = (i + 1) % 8
        a, b, c = 8 + 2 * i, 9 + 2 * i, 8 + 2 * j
        faces.extend(((i, b, a), (i, c, b), (i, j, c)))
        faces.extend(((a + 16, b + 16, 40 + i), (b + 16, c + 16, 40 + i), (c + 16, 40 + j, 40 + i)))
    faces.append(tuple(range(40, 48)))
    return vertices, faces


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
        self.matching = set(spec.get("matching", []))
        self.act = spec.get("articulation") or _articulation(self.t, self.k, self.f, spec["window"])
        self.power = spec.get("power", [])
        self.paths = {}
        self.windows = spec.get("windows", {})
        self.default = [1, 96] if len(self.windows) > 1 else spec["window"]
        self.asset, self.directory = asset, os.path.abspath(resources)
        self.external, self.animated, self.hero = [], [], []
        self.scale = {
            "suitcase": 0.125,
            "boot": 0.065,
            "shoe": 0.065,
            "fork": 0.045,
            "spoon": 0.045,
            "ring": 0.0067,
            "tin": 0.032,
            "lens": 0.026,
            "laptop": 0.054,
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
        self.height, self.width = 4.7, 2.6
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
        self.body_material = (
            self.metal
            if self.k in {"can", "pen", "flashlight", "laptop", "phone"}
            or (f["metal"] and self.k in {"flask", "kettle", "watch"})
            else self.skin
        )
        if self.k in {"ring", "tin", "lens"}:
            cues = self.finishes.get("body", [])
            coated = "opaque" in cues or (
                self.k == "tin" and "body" in self.explicit and "metal" not in cues
            )
            self.body_material = self.mat(
                "Band alloy" if self.k == "ring" else "Shell finish",
                self.hue,
                0.035 if coated else 0.96 if self.k == "ring" else 0.78,
                self.roughness("body", {"ring": 0.145, "tin": 0.3, "lens": 0.34}[self.k]),
                grain=0.02 if self.k == "ring" else 0.06,
                pattern="brush" if "brushed" in cues else None,
            )
        self.steel = self.mat("Machined aluminium", "ced2d7", 0.94, 0.235, grain=0.09)
        self.black = self.mat("Soft touch", "111319", 0.07, 0.49, grain=0.13)
        self.dark = self.mat("Obsidian", "0d1016", 0.32, 0.135)
        self.white = self.mat("Porcelain", "f8f6f1", 0.03, 0.22)
        self.ink = self.mat(
            "Print", self.c.get("ink", "17212b" if _bright(self.hue) else "fff3da"), 0.12, 0.36
        )
        self.led = self.mat("Pilot light", self.c.get("light", "72faff"), 0.1, 0.18, emit=2.8)
        self.glass = self.mat("Optical glass", "f6fbff", 0, 0.045, trans=0.99)
        if spec["glass"]:
            tint = (
                "f6fafa"
                if f["clear"] or "liquid" in self.c or "body" not in self.explicit
                else tuple(0.54 + 0.46 * v for v in _rgb(self.hue))
            )
            self.body_material = self.mat(
                "Blown glass", tint, 0, 0.27 if f["frost"] or f["matte"] else 0.055, 0.96
            )
        self.trim = self.part("trim", self.c["trim"], 0.21, "Edge finish")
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

    def specified(self, role):
        return role in self.explicit or role in self.finishes or role in self.matching

    def part(self, role, default, rough=0.26, name=None):
        cues = self.finishes.get(role, [])
        if role in self.matching and role not in self.explicit:
            default = self.body_material
            if not cues or set(cues) <= set(self.finishes.get("body", ())):
                return default
        hue = self.c[role] if role in self.explicit else default
        if "wood" in cues and role not in self.explicit:
            hue = "walnut"
        if {"glass", "frost", "clear"}.intersection(cues) and role not in self.explicit:
            hue = "f6fafa"
        if (
            "metal" in cues
            and role not in self.explicit
            and not isinstance(default, str)
            and role not in self.matching
        ):
            hue = "steel"
        if (
            role in self.explicit
            and hue == self.hue
            and not set(cues).difference(self.finishes.get("body", ()))
        ):
            return self.body_material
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
        transmissive = bool({"glass", "clear", "frost"}.intersection(cues)) and "opaque" not in cues
        if (
            not isinstance(default, str)
            and role not in self.explicit
            and not {"opaque", "glass", "wood", "stone", "metal"}.intersection(cues)
        ):
            shader = default.node_tree.nodes["Principled BSDF"].inputs
            metallic = shader["Metallic"].default_value > 0.5
            transmissive = transmissive or shader["Transmission Weight"].default_value > 0.5
        pattern = next((p for p in ("wood", "stone") if p in cues), "brush" if brushed else None)
        return self.mat(
            name or role.title() + " finish",
            hue,
            0.92 if metallic and "opaque" not in cues and not transmissive else 0.045,
            self.roughness(role, 0.28 if "frost" in cues else 0.062 if transmissive else rough),
            trans=0.95 if transmissive else 0,
            grain=0.085 if brushed else 0.025,
            pattern=pattern,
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
        """Drive a rigid assembly in parent space. Retain the sweep for framing."""
        track = self.act.get("actuator", []) if pulse else self.act["poses"]
        pos, angles = self.V(o.location), self.V(o.rotation_euler)
        delta, turn = self.V(offset), self.V(rot)
        if not track:
            if not pulse and self.act["rest"]:
                o.location = pos + delta
                o.rotation_euler = angles + turn
            return
        self.paths[o] = set()
        for frame, p in _samples(track):
            stroke, rotation = _drive(self.act["mode"], p) if not pulse and any(rot) else (p, p)
            o.location = pos + delta * stroke
            o.rotation_euler = angles + turn * rotation
            if any(offset):
                self.key(o, "location", frame)
            if any(rot):
                self.key(o, "rotation_euler", frame)
            # Pure translations have extrema at key poses. Hinges need
            # intermediate samples, e.g. the top of an over-centre arc.
            if any(rot) or p in {0, 1}:
                self.paths[o].add(frame)

    def hinge(self, o, radius, underside=False):
        """Move the local origin to the rear seam without shifting the closed pose."""
        o.location.y += radius
        for child in o.children:
            child.location.y -= radius
        self.move(o, rot=(math.radians(self.act["angle"]) * (1 if underside else -1), 0, 0))

    def switch(self, loc, r, depth, axis="y"):
        x, y, z = loc
        knob = self.cyl(
            "Switch",
            r,
            depth,
            z,
            self.part("trim", self.black) if self.specified("trim") else self.black,
            min(depth * 0.27, r * 0.23),
            x,
            y,
            axis,
        )
        if self.f["press"]:
            self.move(
                knob, (0, depth * 0.43, 0) if axis == "y" else (0, 0, -depth * 0.56), pulse=True
            )
        return knob

    def cap(self, name, z, r, h, mat, travel=0.9, twist=0):
        o = self.group(name + " • joint", (0, 0, z))
        wall = min(0.062, r * 0.12)
        self.lathe(
            name,
            [
                (r - 0.018, 0),
                (r, 0.025),
                (r, h - 0.06),
                (r - 0.013, h - 0.027),
                (r - 0.052, h),
                (0.012, h),
                (0.012, h - wall),
                (r - wall - 0.025, h - wall),
                (r - wall, h - wall - 0.025),
                (r - wall, 0.012),
                (r - wall + 0.012, 0),
            ],
            mat,
            seal=False,
        )
        self.ring(
            "Lower bevel", r - 0.003, 0.058, 0.012, mat if self.specified("trim") else self.trim
        )
        if self.k in {"bottle", "flask"} and self.has(
            r"\b(?:carry(?:ing)?|finger|loop|cap|lid|top)[ -](?:loop|handle)|handle on (?:the )?(?:cap|lid)"
        ):
            loop = self.part("handle", mat)
            self.pipe(
                "Handle",
                [
                    (-0.53 * r, 0, h - 0.04),
                    (-0.54 * r, 0, h + 0.32 * r),
                    (-0.34 * r, 0, h + 0.62 * r),
                    (0.34 * r, 0, h + 0.62 * r),
                    (0.54 * r, 0, h + 0.32 * r),
                    (0.53 * r, 0, h - 0.04),
                ],
                0.126 * r,
                loop,
            )
            for sign in (-1, 1):
                self.cyl(
                    "Loop socket", 0.17 * r, 0.12 * r, h + 0.035 * r, loop, 0.014, x=sign * 0.53 * r
                )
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
        if self.act["mode"] == "hinge":
            self.cyl("Hinge pin", 0.058, 0.42, 0.025, self.trim, y=r, axis="x")
            self.hinge(o, r)
        else:
            if self.act["mode"] == "screw" and twist:
                self.box(
                    "Alignment index", (0, -r, h * 0.54), (0.045, 0.014, h * 0.43), self.ink, 0.004
                )
            self.move(o, (0, 0, travel), (0, 0, twist if self.act["mode"] == "screw" else 0))
        self.parent = self.root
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
        transparent = self.spec["glass"]
        mat = self.body_material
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
        if k in {"bottle", "flask", "jar", "pump", "serum", "perfume"} and self.specified("base"):
            foot = self.part("base", mat)
            self.lathe(
                "Base ring",
                [
                    (r - 0.093, 0.005),
                    (r - 0.023, 0.044),
                    (r + 0.008, 0.118),
                    (r + 0.008, 0.205),
                    (r + 0.001, 0.224),
                    (r - 0.026, 0.226),
                    (r - 0.093, 0.027),
                ],
                foot,
                power=power,
                depth=d,
                seal=False,
            )
        if (
            k == "flask"
            and self.has(r"\b(?:handle|grip)\b")
            and not self.has(
                r"\b(?:no|without|carry(?:ing)?|finger|loop|cap|lid|top)[ -](?:a )?(?:handle|grip)|handle on (?:the )?(?:cap|lid)"
            )
        ):
            handle = self.part("handle", mat)
            self.pipe(
                "Handle",
                [
                    (r - 0.09, 0, side * 0.88),
                    (r + 0.72, 0, side * 0.88),
                    (r + 0.878, 0, side * 0.71),
                    (r + 0.714, 0, side * 0.35),
                    (r - 0.075, 0, side * 0.25),
                ],
                0.14,
                handle,
            )
            for z in (0.25, 0.88):
                self.cyl("Handle collar", 0.185, 0.149, side * z, handle, 0.042, x=r, axis="x")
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
            if k in {"pump", "perfume"}:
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
                self.lathe(
                    "Bottle finish",
                    [
                        (neck, lip - 0.024),
                        (neck, lip + 0.54),
                        (neck - 0.008, lip + 0.58),
                        (neck - 0.067, lip + 0.58),
                        (neck - 0.076, lip + 0.557),
                        (neck - 0.076, lip - 0.024),
                    ],
                    mat,
                    seal=False,
                )
                lip += 0.58
            if self.has(r"\b(?:uncapped|capless|lidless|(?:no|without) (?:a )?(?:cap|lid))\b"):
                self.height = lip
                return
            if f.get("cork"):
                # Taper fits the interior diameter and clears the mouth before
                # the stopper reaches its upper resting position.
                cork = self.mat("Natural cork", "bf8954", rough=0.71, grain=0.75)
                plug = self.group("Stopper joint", (0, 0, lip))
                self.lathe(
                    "Cork stopper",
                    [
                        (neck - 0.098, -0.38),
                        (neck - 0.081, -0.316),
                        (neck - 0.077, 0.026),
                        (neck + 0.025, 0.049),
                        (neck + 0.047, 0.079),
                        (neck + 0.047, 0.335),
                        (neck + 0.018, 0.368),
                    ],
                    cork,
                    power=power,
                    depth=d,
                )
                self.move(plug, (0, 0, 1.18), (0, 0, 0 if square else 0.26))
                self.height = lip + 0.368
                self.parent = self.root
                return
            self.cyl("Neck gasket", neck + 0.013, 0.055, lip - 0.084, self.black)
            for i in range(3):
                self.ring("Thread", neck + 0.005, lip - 0.045 + i * 0.028, 0.012, self.trim)
            self.cap(
                "Screw lid",
                lip - 0.04,
                r + 0.012 if k == "jar" else neck + 0.073,
                h,
                self.trim if k != "flask" or self.specified("trim") else self.black,
                1,
                -math.tau,
            )
            self.height = lip + h - 0.04
        elif k == "serum":
            self.cyl("Tamper ring", neck + 0.081, 0.12, lip - 0.173, self.trim)
            o = self.group("Pipette • joint", (0, 0, lip - 0.103))
            self.cyl("Dropper collar", neck + 0.08, 0.57, 0.285, self.trim, 0.04)
            self.ring("Shadow line", neck + 0.078, 0.093, 0.011, self.black)
            rubber = self.white if self.has("white cap") or _bright(self.hue) else self.black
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
                self.part("bulb", rubber),
            )
            self.lathe(
                "Pipette",
                [(0.035, -1.85), (0.082, -1.8), (0.098, -1.62), (0.098, 0.01)],
                self.glass,
            )
            self.move(o, (0, 0, 2.42), (0, 0, math.tau if self.has("twist|unscrew") else 0))
            self.height = lip + 1.25
        else:
            self.cyl("Ferrule", neck + 0.105, 0.34, lip - 0.07, self.trim, 0.025)
            self.ring("Seal", neck + 0.095, lip + 0.093, 0.014, self.black)
            stroke = 0.345 if k == "pump" else 0.176
            self.cyl("Stem", 0.154, stroke + 0.163, lip + 0.11 + stroke * 0.5, self.steel)
            self.cyl("Piston guide", 0.209, 0.089, lip + 0.121, self.trim, 0.015)
            button = self.group("Actuator", (0, 0, lip + 0.16 + stroke))
            self.cyl("Actuator crown", 0.313, 0.46, 0.23, self.trim)
            if k == "pump":
                self.pipe(
                    "Spout",
                    [(0, 0, 0.36), (0.53, 0, 0.39), (1.06, 0, 0.35), (1.24, 0, 0.24)],
                    0.109,
                    self.part("spout", self.trim),
                )
                self.cyl("Outlet", 0.064, 0.024, 0.165, self.black, x=1.25)
            else:
                self.cyl("Atomizer aperture", 0.086, 0.024, 0.245, self.black, y=-0.31, axis="y")
                self.cyl("Jet", 0.043, 0.026, 0.245, self.steel, y=-0.322, axis="y")
            self.parent = self.root
            if f["press"]:
                self.move(button, (0, 0, -stroke), pulse=True)
            self.height = lip + 0.62 + stroke
            if (
                k == "perfume"
                and not f["press"]
                and (
                    self.act["poses"] or not self.has("uncapped|without (?:a )?cap|no cap|exposed")
                )
            ):
                cap = self.trim if self.specified("trim") else self.dark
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
        tab = self.trim if self.specified("trim") else self.steel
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
            tab,
            True,
        )
        self.box("Tab bridge", (0, 0.022, 0.016), (0.34, 0.28, 0.061), tab, 0.03)
        self.move(o, rot=(math.radians(self.act["angle"]), 0, 0))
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

    def surface_color(self):
        c, f = self.c, self.f
        return c.get(
            "surface",
            "walnut" if f["wood"] else "ivory" if f["stone"] and _bright(c["back"]) else c["back"],
        )

    def stage_set(self):
        b, c, f = self.b, self.c, self.f
        self.parent = None
        self.stage = self.empty("Studio • set")
        self.stage.scale = (self.scale,) * 3
        self.parent = self.stage
        surf = self.surface_color()
        pattern = "wood" if f["wood"] else "stone" if f["stone"] else None
        # Separate product support from an explicitly requested raised prop.
        # A colored plinth on a solid backdrop must not recolor the floor.
        continuous = f.get("seamless")
        unified = continuous or (not pattern and surf == c["back"])
        material = self.mat(
            "Tabletop",
            surf,
            0.32 if f["mirror"] else 0.03,
            0.125 if f["mirror"] else 0.68 if "matte" in self.finishes.get("surface", []) else 0.52,
            grain=0.11 if pattern else 0 if unified else 0.024,
            pattern=pattern,
        )
        if not f["mirror"]:
            # Avoid a sharp secondary image of studio cards on rough ground.
            material.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = 0
        back = (
            material
            if unified
            and (not f["plinth"] or (surf == c["back"] and not pattern and not f["mirror"]))
            else self.mat("Sweep", c["back"], rough=0.77, emit=0.1)
        )
        # Outside faces transmit camera rays when a long-lens dolly crosses the cove.
        nodes, link = back.node_tree.nodes, back.node_tree.links.new
        if continuous and not f["plinth"] and surf != c["back"]:
            # Two requested colors on one seamless set transition continuously
            # over the bend. Height in local units is independent of lens shift.
            coords = nodes.new("ShaderNodeTexCoord")
            separate = nodes.new("ShaderNodeSeparateXYZ")
            ramp = nodes.new("ShaderNodeMapRange")
            ramp.interpolation_type = "SMOOTHSTEP"
            ramp.inputs["From Max"].default_value = 3.6
            gradient = nodes.new("ShaderNodeMixRGB")
            gradient.inputs[1].default_value = (*_rgb(surf), 1)
            gradient.inputs[2].default_value = (*_rgb(c["back"]), 1)
            base_input = nodes["Principled BSDF"].inputs["Base Color"]
            if base_input.is_linked:
                link(base_input.links[0].from_socket, gradient.inputs[1])
            link(coords.outputs["Object"], separate.inputs[0])
            link(separate.outputs["Z"], ramp.inputs[0])
            link(ramp.outputs[0], gradient.inputs[0])
            link(gradient.outputs[0], base_input)
            for i, node in enumerate((coords, separate, ramp, gradient)):
                node.location = (-1000 + i * 210, 835)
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
        orbit = bool(self.motion["orbit"])
        verts, faces = _sweep_mesh(orbit)
        cove = self.mesh("Infinite cove", verts, faces, back)
        self.cove = cove
        if not orbit:
            cove.rotation_euler.z = math.radians(self.front)
        if not unified:
            # A deliberately different tabletop shares the same continuous mesh.
            cove.data.materials.append(material)
            for polygon in cove.data.polygons:
                if all(verts[i][2] == 0 for i in polygon.vertices):
                    polygon.material_index = 1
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
            "fff8ef" if self.power or self.k == "lamp" else c.get("light", "fff8ef"),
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
        strip_height = max(5.8, self.height * 1.5)
        strip = self.light(
            "Reflection • strip",
            self.rig(3.7 * side, -4.1, _strip_center(target[2] + 0.95, strip_height)),
            target,
            240 * width**0.64,
            width,
            strip_height,
            "ffffff" if self.power or self.k == "lamp" else c.get("light", "ffffff"),
        )
        if self.power:
            # Keep exposure constant across the transition. Let the practical
            # compete with the studio key without washing out its local pool.
            for source in self.scene.objects:
                if source.type == "LIGHT" and source.parent is None:
                    source.data.energy *= 0.32 if self.k == "lamp" else 0.55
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

        clouds, detail = [], []
        feature = self.shot["feature"]
        match = _landmark(self.k, feature)
        self.scene.frame_set(1)
        graph = self.b.context.evaluated_depsgraph_get()
        moving = {}

        def collect(obj, vertices, graph, include_detail=True):
            world = np.asarray(obj.evaluated_get(graph).matrix_world, dtype=np.float32) / self.scale
            xyz = vertices @ world[:3, :3].T + world[:3, 3]
            clouds.append(xyz)
            if not include_detail:
                return
            if match and match.fullmatch(obj.name):
                detail.append(xyz)
            elif feature in {"rim", "top", "base"} and obj.name in {
                "Thrown ceramic",
                "Vase",
                "Reservoir",
                "Drawn aluminium",
                "Boiler",
            }:
                # A turned rim or foot often belongs to the body mesh. Select
                # a narrow band instead of a coincidental piece of trim.
                if feature == "base":
                    detail.append(xyz[xyz[:, 2] <= xyz[:, 2].min() + 0.24])
                elif feature == "rim" or self.k in {"mug", "vase"}:
                    detail.append(xyz[xyz[:, 2] >= xyz[:, 2].max() - 0.14])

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
            vertices = vertices.reshape(-1, 3)
            parent = obj
            while parent != self.root and parent not in self.paths:
                parent = parent.parent
            if parent in self.paths:
                moving[obj] = (vertices, self.paths[parent])
            else:
                collect(obj, vertices, graph)
        # Reuse local evaluated vertices. Only rigidly moving assemblies need
        # further transforms. Use the actual near-end pose for a dolly reveal.
        if moving:
            push = self.motion["push"]
            endpoint = self.windows.get("camera", self.default)[int(push > 0)]
            frames = {f for _, times in moving.values() for f in times}
            if push:
                frames.add(endpoint)
            for frame in sorted(frames):
                self.scene.frame_set(int(frame), subframe=frame % 1)
                graph = self.b.context.evaluated_depsgraph_get()
                for obj, (vertices, times) in moving.items():
                    if frame in times or (push and frame == endpoint):
                        collect(obj, vertices, graph, not push or frame == endpoint)
            self.scene.frame_set(1)
        return np.concatenate(clouds), np.concatenate(detail) if detail else None

    def framing(self, data, e):
        xyz, detail = self.bounds()
        m, s = self.motion, self.shot
        orbit, spin = m["orbit"], m["spin"]
        # Relative angles may reverse when spin and orbit are timed separately.
        lo = min(0, orbit) - max(0, spin)
        hi = max(0, orbit) - min(0, spin)
        turns = math.ceil(min(360, hi - lo) / 10)
        angles = [
            math.radians(self.front + lo + min(360, hi - lo) * i / max(1, turns))
            for i in range(turns + 1)
        ]

        def fit(points, coverage, views=angles):
            center, distance = _support_fit(points, views, e, data.lens, coverage)
            return self.V(center), distance

        full = 0.68 if s["wide"] else 0.81 if s["full"] else 0.84
        if s["tight"] and not m["push"] and not s["full"]:
            full = 0.91
        center, distance = fit(xyz, full)
        if self.f["float"]:
            distance *= 1.12
        if self.f["plinth"]:
            center.z -= 0.08
            distance *= 1.055
        far = (center, distance)
        near = far
        self.detail_focus = None
        if detail is not None:
            # At the near end the product may have turned. Convert the
            # landmark from object space into its pose at that instant.
            frame = self.windows.get("camera", self.default)[int(m["push"] > 0)]
            a, b = self.windows.get("spin", self.default)
            u = max(0, min(1, (frame - a) / (b - a)))
            phase = (
                u
                if abs(spin) >= 360 or self.has("constant speed|uniformly")
                else u * u * (3 - 2 * u)
            )
            angle = math.radians(spin * phase)
            if angle and m["push"]:
                ca, sa = math.cos(angle), math.sin(angle)
                detail = detail @ ((ca, sa, 0), (-sa, ca, 0), (0, 0, 1))
            views = (
                [math.radians(self.front + (orbit if m["push"] > 0 else 0))]
                if m["push"]
                else angles
            )
            close, dist = fit(detail, 0.86, views)
            self.detail_focus = close
        if (s["tight"] or s["feature"]) and (m["push"] or not s["full"]):
            if detail is not None:
                near = (close, max(dist, distance * 0.235))
            else:
                near = (center, distance * (0.51 if self.f["macro"] else 0.64 if m["push"] else 1))
        elif m["push"]:
            near = (center, distance * (1 if s["full"] else 0.935))
            far = (center, distance * (1.23 if s["full"] else 1.26))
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
        elev = _view_height(self.k, s, self.height, bool(self.act["poses"] or self.act["rest"]))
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
            target = center + vector * depth
            if self.detail_focus is not None and f["rack"]:
                target = target.lerp(self.detail_focus, p)
            focus.location = target * self.scale
            if f["rack"] or m["orbit"] or (first != last and data.dof.use_dof):
                self.key(focus, "location", slot("focus", u) if f["rack"] else frame)
            if self.sweep:
                angle = self.lighting["travel"] * (2 * p - 1) * 1.53
                z = self.base + self.height * 0.51
                center = _strip_center(z + 0.38, self.sweep.data.size_y / self.scale)
                loc = self.V(self.rig(5.6 * math.sin(angle), -5.6 * math.cos(angle), center))
                self.sweep.location = loc * self.scale
                self.sweep.rotation_euler = (
                    (self.V((0, 0, z)) - loc).to_track_quat("-Z", "Y").to_euler()
                )
                self.key(self.sweep, "location", slot("light", u))
                self.key(self.sweep, "rotation_euler", slot("light", u))
        self.scene.frame_set(1)

    def _visibility(self, feature, frame):
        """Trace a bounded set of perspective rays to evaluated landmark faces.

        Only a nearer product part can prove occlusion. Cropping, a miss, or
        a hit on the set is not evidence that the feature is hidden.
        """
        self.scene.frame_set(frame)
        graph = self.b.context.evaluated_depsgraph_get()
        camera = self.scene.camera.evaluated_get(graph)
        origin = camera.matrix_world.translation
        render = self.scene.render
        projection = (
            camera.calc_matrix_camera(graph, x=render.resolution_x, y=render.resolution_y)
            @ camera.matrix_world.inverted()
        )
        match = _landmark(self.k, feature)
        product = set(self.root.children_recursive)
        parts = sorted((o for o in product if match.fullmatch(o.name)), key=lambda o: o.name)
        samples = visible = blocked = 0
        offsets = []
        for obj in parts:
            ob = obj.evaluated_get(graph)
            mesh = ob.to_mesh()
            try:
                count = len(mesh.polygons)
                size = min(count, max(1, 256 // len(parts)))
                for i in range(size):
                    face = mesh.polygons[(2 * i + 1) * count // (2 * size)]
                    point = ob.matrix_world @ face.center
                    samples += 1
                    x, y, z, w = projection @ point.to_4d()
                    if w <= 0 or max(abs(x), abs(y), abs(z)) > w:
                        continue
                    delta = point - origin
                    direction = delta.normalized()
                    epsilon = self.scale * 1e-4
                    hit, location, normal, _, other, _ = self.scene.ray_cast(
                        graph, origin, direction, distance=delta.length + epsilon
                    )
                    # The circular sweep transmits backfaces in stage_set.
                    # Follow that ray through the near wall, never through props.
                    if hit and other == self.cove and normal.dot(direction) > 0:
                        hit, _, _, _, other, _ = self.scene.ray_cast(
                            graph,
                            location + direction * epsilon,
                            direction,
                            distance=(point - location).length,
                        )
                    if not hit or other not in product:
                        continue
                    if other in parts:
                        visible += 1
                        offsets.append(x / w)
                    else:
                        blocked += 1
            finally:
                ob.to_mesh_clear()
        return {
            "frame": frame,
            "samples": samples,
            "visible": visible,
            "occluded": blocked,
            "screen_x": sum(offsets) / visible if visible else None,
        }

    def _verify_occlusion(self, constraint):
        # Check actual keyed poses, including separate orbit and turn windows.
        active = [
            self.windows.get(track, self.default)
            for track, moving in (
                ("spin", self.motion["spin"]),
                ("camera", self.motion["orbit"] or self.motion["push"]),
            )
            if moving
        ]
        start, end = min(a for a, _ in active), max(b for _, b in active)
        result = {"feature": constraint["feature"]}
        try:
            for key, frame in (("start", start), ("end", end)):
                stats = self._visibility(constraint["feature"], frame)
                result[key] = stats
                if not _visibility_matches(stats, constraint[key], constraint["side"]):
                    raise ValueError(
                        f"{constraint['feature']} expected {constraint[key]} at {key} "
                        f"(side={constraint['side']}, measured={stats})"
                    )
        finally:
            self.scene.frame_set(1)
        return result

    def run(self):
        if self.k in {"perfume", "bottle", "pump", "serum", "flask", "jar", "candle"}:
            self.vessel()
        elif self.k in {"tube", "lipstick", "pen", "flashlight", "toothbrush", "razor"}:
            self.handheld()
        elif self.k in {"mug", "kettle", "toaster"}:
            self.kitchen()
        elif self.k in {"earbuds", "headphones", "speaker"}:
            self.audio()
        elif self.k == "laptop":
            self.laptop()
        elif self.k in {"gamepad", "mouse", "phone", "watch", "camera"}:
            self.devices()
        elif self.k in {"fan", "lamp", "vase", "tin", "lens"}:
            getattr(self, self.k)()
        elif self.k == "ring":
            self.jewelry()
        elif self.k in _FORMS:
            if __package__:
                from . import take_forms
            else:
                import take_forms

            take_forms.build(self)
        elif self.k == "box":
            self.carton()
        else:
            self.can()
        if self.shot["yaw"] is not None:
            self.front = self.shot["yaw"]
        elif self.shot["flat"]:
            self.front = 0
        elif self.shot["feature"] and not self.motion["orbit"]:
            self.front = {
                "handle": 29,
                "spout": -27,
                "crown": 36,
                "lever": -49,
                "hinge": 140,
                "lens": 157 if self.k == "phone" else 7,
                "camera bump": 157,
                "camera module": 157,
                "label": 0,
                "logo": 0,
                "lettering": 0,
                "screen": 0,
                "dial": 0,
                "nozzle": 24 if self.k == "pump" else 0,
            }.get(self.shot["feature"], self.front)
        elif self.motion["orbit"] and abs(self.motion["orbit"]) < 135:
            self.front -= self.motion["orbit"] * 0.5
        if self.shot["flat"] and self.k not in {"fork", "spoon"}:
            children = list(self.root.children)
            pose = self.group("Resting pose", (0, self.height / 2, 0))
            pose.rotation_euler.x = (
                math.pi / 2
                if self.k == "lens" or (self.k == "phone" and self.f["rear"])
                else -math.pi / 2
            )
            if pose.rotation_euler.x < 0:
                pose.location.y *= -1
            for obj in children:
                obj.parent = pose
            self.parent = self.root
            points, _ = self.bounds()
            pose.location.z = -float(points[:, 2].min())
        self.stage_set()
        if self.k in {"fork", "spoon"}:
            # A long soft reflection describes the camber even at normal incidence.
            self.light("Silverware strip", (0, 1.05, 5.8), (0, 0, 0), 115, 6.2, 1.3, "f6faff")
        self.animate()
        constraint = self.shot.get("occlusion")
        visibility = self._verify_occlusion(constraint) if constraint else None
        return {
            **({"feature_visibility": visibility} if visibility else {}),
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

    def formed(self, name, profile, material, *, flats=(0, 0), ribs=0, hollow=False):
        vertices, faces = _formed_shell(profile, flats, ribs, hollow)
        obj = self.mesh(name, vertices, faces, material)
        if not hollow:
            for polygon in obj.data.polygons[-2:]:
                polygon.use_smooth = False
        return obj

    def tin(self):
        """Drawn, return-lipped container and a separate slip-fit overcap."""
        square = self.f["square"]
        long = self.has(r"\b(?:rectangular|oblong)\b")
        flats = (1.55, 0.9 if long else 1.55) if square else (0, 0)
        r = 0.26 if square else 1.52
        h = (
            3.72
            if self.f["slim"]
            else 1.02
            if self.has(r"\b(?:shallow|low.profile|flat|short|mint|biscuit|cookie|pocket)\b")
            or self.has(r"\blow[ ,\-]+(?:(?!angle|camera|view|lighting|key)\w+[ ,\-]+){0,6}tin\b")
            else 2.22
        )
        self.width, self.height = 2 * (flats[0] + r + 0.04), h + 0.08
        self.front = -26 if square else -12
        shell = self.body_material
        lid = self.trim if self.specified("trim") else shell
        shoulder = h - 0.29
        # The recessed underside leaves a flat rolled foot. The neck is
        # narrower than the skirt bore, even at its returned top edge.
        self.formed(
            "Drawn shell",
            [
                (r - 0.16, 0.065),
                (r - 0.115, 0.065),
                (r - 0.084, 0.054),
                (r - 0.063, 0.017),
                (r - 0.047, 0),
                (r - 0.008, 0),
                (r + 0.01, 0.01),
                (r + 0.015, 0.026),
                (r + 0.015, 0.069),
                (r + 0.01, 0.085),
                (r, 0.093),
                (r, 0.115),
                (r, shoulder - 0.046),
                (r, shoulder - 0.025),
                (r - 0.006, shoulder - 0.009),
                (r - 0.018, shoulder),
                (r - 0.045, shoulder),
                (r - 0.059, shoulder + 0.009),
                (r - 0.064, shoulder + 0.028),
                (r - 0.064, h - 0.035),
                (r - 0.065, h - 0.016),
                (r - 0.072, h - 0.008),
                (r - 0.083, h - 0.016),
                (r - 0.084, h - 0.035),
                (r - 0.084, shoulder + 0.023),
                (r - 0.076, shoulder - 0.003),
                (r - 0.052, shoulder - 0.021),
                (r - 0.032, shoulder - 0.026),
                (r - 0.022, shoulder - 0.046),
                (r - 0.022, 0.14),
                (r - 0.031, 0.115),
                (r - 0.059, 0.094),
                (r - 0.097, 0.087),
                (r - 0.16, 0.087),
            ],
            shell,
            flats=flats,
        )
        self.formed(
            "Rim",
            [
                (r - 0.074, h - 0.04),
                (r - 0.057, h - 0.036),
                (r - 0.05, h - 0.024),
                (r - 0.05, h - 0.013),
                (r - 0.058, h - 0.003),
                (r - 0.072, h),
                (r - 0.085, h - 0.003),
                (r - 0.094, h - 0.014),
                (r - 0.094, h - 0.027),
                (r - 0.086, h - 0.036),
            ],
            self.steel,
            flats=flats,
            hollow=True,
        )
        self.mark(
            "FORMA", "", flats[1] + r, shoulder * 0.54, min(1.92, shoulder * 1.4), flat=square
        )
        if self.f["lidless"]:
            self.height = h
            return
        cover = self.group("Slip lid", (0, 0, shoulder))
        self.formed(
            "Lid",
            [
                (r - 0.21, 0.321),
                (r - 0.158, 0.321),
                (r - 0.131, 0.33),
                (r - 0.108, 0.348),
                (r - 0.077, 0.35),
                (r - 0.051, 0.343),
                (r - 0.034, 0.322),
                (r - 0.029, 0.29),
                (r - 0.029, 0.048),
                (r - 0.031, 0.02),
                (r - 0.027, 0.007),
                (r - 0.018, 0),
                (r + 0.008, 0),
                (r + 0.023, 0.008),
                (r + 0.029, 0.021),
                (r + 0.028, 0.035),
                (r + 0.02, 0.046),
                (r + 0.006, 0.052),
                (r + 0.003, 0.066),
                (r + 0.003, 0.294),
                (r, 0.323),
                (r - 0.009, 0.345),
                (r - 0.028, 0.362),
                (r - 0.051, 0.369),
                (r - 0.11, 0.369),
                (r - 0.134, 0.361),
                (r - 0.156, 0.346),
                (r - 0.181, 0.344),
                (r - 0.215, 0.344),
            ],
            lid,
            flats=flats,
        )
        self.move(cover, (0, 0, 1.14))
        self.parent = self.root

    def lens(self):
        """Interchangeable optic with an open light path and independent sleeves."""
        zoom = self.has(r"\b(?:zoom|telephoto|\d+[-–]\d+\s*mm)\b")
        h = 4.58 if zoom else 1.85 if self.has(r"\b(?:pancake|compact)\b") else 3.04
        self.width, self.height, self.depth = 2.84, h, 1.42
        self.front = -22
        housing = self.body_material
        grip = self.part("handle", self.black, 0.52, "Grip rubber")
        accent = self.trim if self.specified("trim") else housing
        lining = self.mat("Light trap", "111218", 0.09, 0.64)

        # Axial lands and tiny chamfers catch the strip reflection even
        # when the entire barrel has a single unmarked finish.
        def sleeve(name, bore, radius, low, high, finish, teeth=0):
            b = min(0.034, (high - low) * 0.23, (radius - bore) * 0.29)
            d = 0.042 if teeth else 0
            return self.formed(
                name,
                [
                    (bore + b, low),
                    (radius - b, low),
                    (radius - b * 0.3, low + b * 0.3),
                    (radius, low + b),
                    (radius, low + 1.7 * b, d),
                    (radius, high - 1.7 * b, d),
                    (radius, high - b),
                    (radius - b * 0.3, high - b * 0.3),
                    (radius - b, high),
                    (bore + b, high),
                    (bore, high - b),
                    (bore, low + b),
                ],
                finish,
                ribs=teeth,
                hollow=True,
            )

        sleeve("Bayonet mount", 0.79, 1.038, 0, 0.165, self.steel)
        sleeve("Mount flange", 0.79, 1.22, 0.165, 0.245, self.steel)
        sleeve("Rear baffle", 0.68, 0.79, 0.03, 0.38, lining)
        self.formed(
            "Barrel",
            [
                (0.81, 0.245),
                (1.2, 0.245),
                (1.24, 0.26),
                (1.263, 0.29),
                (1.27, 0.34),
                (1.27, h - 0.36),
                (1.26, h - 0.34),
                (1.24, h - 0.33),
                (1.112, h - 0.33),
                (1.093, h - 0.35),
                (1.093, h - 0.62),
                (1.074, h - 0.65),
                (0.815, h - 0.86),
                (0.79, h - 0.91),
                (0.79, 0.274),
            ],
            housing,
            hollow=True,
        )
        sleeve("Control collar", 1.27, 1.327, 0.37, 0.57, housing)
        if zoom:
            sleeve("Zoom ring", 1.27, 1.42, 0.59, 1.96, grip, 84)
            sleeve("Zoom shoulder", 1.27, 1.35, 1.98, 2.34, housing)
        start = 2.36 if zoom else max(0.59, h - 1.79)
        if start > 0.59 and not zoom:
            sleeve("Barrel shoulder", 1.27, 1.35, 0.59, start - 0.018, housing)
        sleeve("Focus ring", 1.27, 1.42, start, h - 0.59, grip, 96)
        sleeve("Index band", 1.27, 1.374, h - 0.576, h - 0.514, accent)
        self.formed(
            "Filter thread",
            [
                (1.27, h - 0.5),
                (1.35, h - 0.5),
                (1.382, h - 0.48),
                (1.39, h - 0.45),
                (1.39, h - 0.046),
                (1.385, h - 0.018),
                (1.366, h - 0.003),
                (1.34, h),
                (1.24, h),
                (1.215, h - 0.014),
                (1.204, h - 0.029),
                *((1.19 + 0.014 * (i % 2), h - 0.042 - i * 0.022) for i in range(8)),
                (1.19, h - 0.21),
                (1.17, h - 0.23),
                (1.098, h - 0.23),
                (1.083, h - 0.244),
                (1.083, h - 0.32),
                (1.098, h - 0.33),
                (1.27, h - 0.33),
            ],
            housing,
            hollow=True,
        )
        # Equal sectors sharing swept boundaries form a nine-sided stop.
        blades = [self.mat("Diaphragm", hue, 0.49, 0.38) for hue in ("292c32", "202229")]
        iris = 0.56 if self.has(r"\b(?:wide open|wide aperture)\b") else 0.31
        for i in range(9):
            a = math.tau * i / 9
            pts = [
                (r * math.cos(a + t), r * math.sin(a + t))
                for r, t in (
                    (iris, 0),
                    (0.899, 0.41),
                    (0.899, 0.41 + math.tau / 9),
                    (iris, math.tau / 9),
                )
            ]
            verts = [(x, y, z) for z in (h - 0.727, h - 0.716) for x, y in pts]
            sides = [(j, (j + 1) % 4, 4 + (j + 1) % 4, j + 4) for j in range(4)]
            self.mesh(
                "Iris blade",
                verts,
                [(3, 2, 1, 0), (4, 5, 6, 7), *sides],
                blades[i % 2],
                smooth=False,
            )
        sleeve("Iris seat", 0.806, 1.074, h - 0.72, h - 0.651, lining)
        sleeve("Retainer", 1.028, 1.093, h - 0.395, h - 0.328, lining)
        optics = self.mat(
            "Multicoated glass",
            self.c.get("lens", "bfd6e5"),
            rough=self.roughness("lens", 0.036),
            trans=0.95,
        )
        optics.node_tree.nodes["Principled BSDF"].inputs["IOR"].default_value = 1.61
        self.formed(
            "Front element",
            [
                (0.08, h - 0.512),
                (0.34, h - 0.509),
                (0.68, h - 0.491),
                (0.97, h - 0.457),
                (1.053, h - 0.446),
                (1.066, h - 0.427),
                (1.066, h - 0.395),
                *((1.05 * i / 16, h - 0.134 - 0.261 * (i / 16) ** 2) for i in range(16, 0, -1)),
            ],
            optics,
        )
        self.formed(
            "Rear element",
            [
                (0.055, 0.071),
                (0.22, 0.084),
                (0.48, 0.129),
                (0.65, 0.185),
                (0.68, 0.211),
                (0.68, 0.275),
                (0.64, 0.288),
                (0.35, 0.328),
                (0.055, 0.346),
            ],
            optics,
        )

    def jewelry(self):
        set_stone = self.f["stone_set"]
        upright = set_stone or self.has(r"\b(?:upright|standing|on (?:its )?edge|vertical)\b")
        half = (
            0.44
            if self.has(r"\b(?:wide band|wide ring|broad|chunky)\b")
            else 0.17
            if set_stone or self.f["slim"] or self.has(r"\b(?:thin|delicate|narrow)\b")
            else 0.32
        )
        self.width, self.height = 3.16, 3.16 if upright else 2 * half
        self.front = -24
        # A shallow convex bore eases the contact edges. Keep an actual
        # bearing face on each side, including the resting face at z=0.
        section = [
            (1.389, -1),
            (1.469, -1),
            (1.498, -0.967),
            (1.522, -0.86),
            (1.551, -0.63),
            (1.572, -0.34),
            (1.58, 0),
            (1.572, 0.34),
            (1.551, 0.63),
            (1.522, 0.86),
            (1.498, 0.967),
            (1.469, 1),
            (1.389, 1),
            (1.355, 0.95),
            (1.331, 0.79),
            (1.316, 0.52),
            (1.308, 0.27),
            (1.306, 0),
            (1.308, -0.27),
            (1.316, -0.52),
            (1.331, -0.79),
            (1.355, -0.95),
        ]
        band = self.formed(
            "Comfort band", [(r, z * half) for r, z in section], self.body_material, hollow=True
        )
        band.location.z = 1.58 if upright else half
        if self.has(r"\b(?:stripe|inlay|two[ -]tone)\b"):
            # Flush metal inlay, sharing the band topology and finish breaks.
            band.data.materials.append(self.trim)
            for polygon in band.data.polygons:
                if abs(polygon.center.z) < half * 0.34 and math.hypot(*polygon.center[:2]) > 1.55:
                    polygon.material_index = 1
        if upright:
            band.rotation_euler.x = math.pi / 2
        if not set_stone:
            return
        setting = self.trim if self.specified("trim") else self.body_material
        size = 0.57 if self.has(r"\b(?:large|oversized|bold)\b") else 0.46
        center = 3.2 + 0.84 * size
        self.height = center + 0.34 * size
        # Taper the collet around the pavilion, leaving the culet clear.
        self.formed(
            "Gallery",
            [
                (0.195, 3.115),
                (0.225, 3.14),
                (0.235, 3.18),
                (0.88 * size, center - 0.24 * size),
                (0.9 * size, center - 0.19 * size),
                (0.89 * size, center - 0.16 * size),
                (0.85 * size, center - 0.16 * size),
                (0.81 * size, center - 0.215 * size),
                (0.152, 3.19),
                (0.145, 3.115),
            ],
            setting,
            hollow=True,
        )
        for i in range(4):
            a = math.tau * (i + 0.5) / 4
            x, y = math.cos(a), math.sin(a)
            self.pipe(
                "Claw",
                [
                    (u * size * x, u * size * y, center + z * size)
                    for u, z in (
                        (0.75, -0.34),
                        (0.97, -0.15),
                        (1.055, 0.025),
                        (0.98, 0.103),
                        (0.91, 0.126),
                    )
                ],
                0.083 * size,
                setting,
            )
            self.ball(
                "Claw tip",
                (0.91 * size * x, 0.91 * size * y, center + 0.126 * size),
                (0.083 * size,) * 3,
                setting,
                n=16,
            )
        hue = self.c.get("gem", "f5fbff")
        gem = self.mat("Cut crystal", hue, rough=0.027, trans=0.98)
        gem.node_tree.nodes["Principled BSDF"].inputs["IOR"].default_value = (
            2.417 if self.has("diamond") or "gem" not in self.explicit else 1.76
        )
        self.mesh("Brilliant", *_brilliant(size), gem, loc=(0, 0, center), smooth=False)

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
        self.cyl("Speed selector", 0.19, 0.141, 0.367, self.part("knob", base), 0.021, y=-0.55)
        self.box("Detent", (0, -0.669, 0.436), (0.025, 0.094, 0.013), self.ink)
        self.lathe(
            "Column",
            [(0.45, 0.277), (0.427, 0.32), (0.288, 0.48), (0.197, 0.76), (0.194, 3.29)],
            self.part("arm", self.skin),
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
            a, b = self.windows.get("spin", self.default)
            turns = 1.6 if self.has("slowly|gentle|lazy") else 6 if self.has("fast|rapid") else 4
            direction = -1 if self.has("counter.?clockwise") else 1
            for i in range(33):
                phase = _rotor_phase(i / 32, self.f.get("ramp"), self.f.get("coast"))
                rotor.rotation_euler.y = direction * turns * math.tau * phase
                self.key(rotor, "rotation_euler", a + (b - a) * i / 32)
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
        self.ring(
            "Guard binding",
            2.01,
            z,
            0.068,
            self.trim if self.specified("trim") else grille,
            axis="y",
        )
        self.cyl("Grille medallion", 0.378, 0.18, z, grille, 0.058, y=-0.561, axis="y")
        self.ring("Hub trim", 0.327, z, 0.015, self.trim, y=-0.65, axis="y")
        self.cyl("Hub inset", 0.295, 0.026, z, grille, 0.012, y=-0.65, axis="y")

    def emitter(self, name, loc, *, pitch=0, bezel_radius=None):
        """Drive a visible diffuser and socket-local lights from one power track."""
        torch = bezel_radius is not None
        hue = self.c.get("light", "dceeff" if self.has(r"\bcool\b") or torch else "ffad56")
        if self.has(r"\bwarm\b") and "light" not in self.explicit:
            hue = "ffad56"
        diffuser = self.mat("Opal diffuser", "ede8dc", rough=0.34)
        bs = diffuser.node_tree.nodes["Principled BSDF"].inputs
        bs["Emission Color"].default_value = (*_rgb(hue), 1)
        strength = bs["Emission Strength"]
        samples = list(_samples(self.power, 12)) or [(1, float(self.f["lit"]))]
        for frame, p in samples:
            strength.default_value = (8 if torch else 5.6) * p
            if self.power:
                strength.keyframe_insert(data_path="default_value", frame=frame)

        def spot(label, origin, pitch, angle, radius, color, watts, roll=0):
            data = self.b.data.lights.new(label, "SPOT")
            data.color = color
            data.spot_size = math.radians(angle)
            data.spot_blend = 0.88
            data.shadow_soft_size = radius * self.scale
            source = self.obj(label, data, origin)
            source.rotation_euler = (pitch, 0, roll)
            for frame, p in samples:
                data.energy = watts * self.scale**2 * p
                if self.power:
                    data.keyframe_insert(data_path="energy", frame=frame)
            if self.power:
                self.animated.append(source.name)

        if torch:
            # Preserve the axial beam. In the resting pose local +Y points
            # down, so divergent spill from the lower reflector hits the desk.
            spot(name, loc, math.pi, 34, 0.055, _rgb(hue), 145)
            if self.shot["flat"]:
                # Sample both lower quadrants of the reflector. A central
                # spill alone disappears behind the barrel in axial views.
                spread = math.radians(54)
                for sign in (-1, 1):
                    roll = sign * math.radians(50)
                    offset = 0.7 * bezel_radius
                    x, y = -offset * math.sin(roll), offset * math.cos(roll)
                    incidence = math.sin(spread) * math.cos(roll)
                    color, watts = _pool_light(
                        hue, self.surface_color(), bezel_radius - y, incidence
                    )
                    spot(
                        "Reflector spill",
                        (x, y, loc[2]),
                        math.pi - spread,
                        58,
                        0.052,
                        color,
                        0.7 * watts,
                        roll,
                    )
        else:
            # The task socket already supplies its tilt around Y. A straight
            # shade instead aims forward past the central post and base.
            rotation = self.parent.rotation_euler.to_matrix()
            height = self.parent.location.z + (rotation @ self.V(loc)).z
            axis = rotation @ self.V((0, math.sin(pitch), -math.cos(pitch)))
            color, watts = _pool_light(hue, self.surface_color(), height, -axis.z)
            spot(name, loc, pitch, 52 if pitch else 44, 0.14, color, watts)
        return diffuser

    def lamp(self):
        task = self.has(
            "angled arm|task lamp|articulat|adjustable|architect|reading lamp|desk lamp|gooseneck"
        )
        self.width, self.height, self.depth, self.front = 4.28, 5.47, 1.49, -15
        base = self.part("base", self.skin)
        shade = self.part("shade", self.skin)
        arm = self.part("arm", self.skin)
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
        self.switch((0.48, -0.54, 0.364), 0.09, 0.074, "z")
        self.cyl("Foot socket", 0.276, 0.254, 0.392, self.trim, 0.056)
        if task:
            joints = [(0, 0, 0.48), (0.915, 0, 3.539), (-0.986, 0, 4.759)]
            for a, b in itertools.pairwise(joints):
                for sign in (-1, 1):
                    self.pipe(
                        "Arm",
                        [(x, sign * 0.116, z) for x, _, z in (a, b)],
                        0.073,
                        arm,
                        poly=True,
                    )
            for x, y, z in joints:
                self.cyl("Joint", 0.19, 0.433, z, self.trim, 0.042, x, y, "y")
                self.cyl("Pivot screw", 0.097, 0.461, z, self.dark, 0.019, x, y, "y")
            joint = self.group("Reflector tilt", joints[-1])
            joint.rotation_euler.y = 0.39
            self.cyl("Socket", 0.272, 0.682, -0.073, shade, 0.09)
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
                arm,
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
        if task:
            self.cyl("Lamp holder", 0.248, 0.69, -0.694, self.white, 0.045)
            for z in (-0.83, -0.91, -0.99):
                self.ring("Socket thread", 0.239, z, 0.018, self.steel)
            # Keep the entire source outside the opal ellipsoid.
            outlet = bulb - 0.37 - 0.17
            glass = self.emitter("Reading pool", (0, 0, outlet))
            self.ball("Opal bulb", (0, 0, bulb), (0.391, 0.391, 0.37), glass, 48)
        else:
            # Annular diffuser clears the central support post.
            self.cyl("Shade hub", 0.312, 0.292, -0.085, self.trim, 0.034)
            self.cyl("Finial", 0.121, 1.372, 0.608, arm, 0.042)
            # Place the source under the opal ring, clear of the opaque post.
            outlet = bulb - 0.155 - 0.17
            glass = self.emitter("Reading pool", (0, -0.75, outlet), pitch=-0.32)
            self.lathe(
                "Opal bulb",
                [
                    (1.43, bulb - 0.037),
                    (1.46, bulb + 0.056),
                    (1.39, bulb + 0.18),
                    (0.293, bulb + 0.18),
                    (0.293, bulb - 0.098),
                    (0.89, bulb - 0.155),
                ],
                glass,
                seal=False,
            )
        self.parent = self.root

    def vase(self):
        self.width, self.height, self.depth, self.front = 3.32, 4.716, 1.66, -12
        body = self.body_material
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
            "Rim", shape[-1][0] - 0.042, 4.71, 0.043, self.trim if self.specified("trim") else body
        )

    def audio(self):
        k = self.k
        if k == "earbuds":
            self.height, self.width, self.depth = 2.72, 4.48, 1.21
            lid_material = (
                self.trim if self.specified("trim") and self.has(r"\blid\b") else self.skin
            )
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
            bud_material = self.part("buds", self.skin)
            for side in (-1, 1):
                x = 0.985 * side
                self.ball("Magnetic seat", (x, 0, 1.715), (0.818, 0.796, 0.121), self.black)
                bud = self.group("Wireless earbud", (x, 0, 1.69))
                bud.rotation_euler.y = side * 0.24
                self.cyl(
                    "Earbud stem", 0.216, 1.05, -0.021, bud_material, 0.099, x=0.27 * side, y=-0.35
                )
                self.ball("Acoustic pod", (0, 0, 0.374), (0.56, 0.575, 0.512), bud_material, 48)
                self.ball("Ear tip", (-side * 0.456, 0, 0.36), (0.28, 0.389, 0.326), bud_material)
                self.ball(
                    "Mesh vent", (side * 0.108, -0.553, 0.48), (0.237, 0.045, 0.087), self.dark
                )
                self.ball("Mic", (side * 0.303, -0.532, 0.184), (0.033, 0.034, 0.065), self.black)
                self.parent = self.root
            lid = self.group("Case hinge", (0, 0, 1.676))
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
                    (0.049, 1.04),
                    (0.049, 0.976),
                    (1.57, 0.976),
                    (1.738, 0.916),
                    (1.858, 0.826),
                    (2.003, 0.664),
                    (2.091, 0.412),
                    (2.112, 0.126),
                    (2.102, 0.027),
                ],
                lid_material,
                (0, 0, 0),
                power=0.58,
                depth=0.55,
                seal=False,
            )
            self.lathe(
                "Lid lining",
                [(2.092, 0.022), (2.102, -0.008), (2.177, -0.008), (2.177, 0.017)],
                self.trim,
                (0, 0, 0),
                power=0.58,
                depth=0.55,
                seal=False,
            )
            self.cyl("Lid medallion", 0.086, 0.063, 1.008, lid_material, 0.004)
            self.hinge(lid, 1.17)
            self.parent = self.root
        elif k == "headphones":
            self.width, self.depth, self.height, self.front = 5.65, 1.12, 5.8, -31
            pads = self.part("pads", self.black, 0.52)
            band = self.part("headband", self.skin, 0.44)
            # Sweep a padded band along a semicircle, with independent rails and cups.
            for name, ri, ro, y, mat in [
                ("Spring steel", 2.334, 2.396, 0.42, self.trim),
                ("Cushioned headband", 2.145, 2.451, 0.494, band),
                ("Headband lining", 2.084, 2.192, 0.431, pads),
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
                o = self.lathe("Memory foam", profile, pads, n=80)
                o.rotation_euler.y = sign * math.pi / 2
                o.scale.x = 1.31
                for x in (-0.68, -0.29):
                    o = self.cyl("Piping", 1.07, 0.014, 0, pads, 0.005, sign * x, axis="x")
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
            fabric = self.mat(
                "Woven acoustic mesh", self.c.get("grille", self.hue), 0.14, 0.56, grain=0.79
            )
            if "grille" in self.finishes or "grille" in self.matching:
                fabric = self.part("grille", fabric, 0.56)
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
            self.cyl(
                "Browning knob",
                0.358,
                0.215,
                1.27,
                self.part("knob", self.trim),
                0.037,
                1.817,
                -1.797,
                "y",
            )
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
                self.body_material,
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
                self.part("handle", self.body_material),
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
        self.cyl("Power base", 1.631, 0.262, 0.132, self.part("base", self.black), 0.072)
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
            self.body_material,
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
        spout = self.part("spout", self.body_material)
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
            self.cyl(
                "Spout rim",
                0.186,
                0.081,
                3.418,
                self.trim if self.specified("trim") else spout,
                0.016,
                -3.595,
                axis="x",
            )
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
            "Lid",
            1.217,
            0.146,
            0.031,
            self.trim if self.specified("trim") else self.body_material,
            0.066,
        )
        self.cyl("Knob stem", 0.146, 0.262, 0.201, self.trim)
        knob = self.part("knob", self.part("handle", self.black, 0.43))
        self.ball("Knob", (0, 0, 0.424), (0.336, 0.336, 0.192), knob)
        if self.act["mode"] == "hinge":
            self.cyl("Hinge pin", 0.083, 0.5, 0.063, self.trim, y=1.19, axis="x")
            self.hinge(lid, 1.19)
        else:
            self.move(lid, (0, 0, 0.975))
        self.parent = self.root

    def laptop(self):
        """Clamshell in a closed reference pose, with the display facing the deck."""
        self.width, self.depth, self.height, self.front = 6.12, 2.06, 4.37, -28
        shell = self.body_material
        keys = self.part("keys", self.black, 0.44)
        cover = self.trim if self.specified("trim") and self.has(r"\blid\b") else shell

        def panel(name, w, d, z, h, r, material):
            # Plan radius independent of the small rolled edge of a thin shell.
            perimeter = []
            for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
                for j in range(9):
                    a = (i + j / 8) * math.pi / 2
                    perimeter.append(
                        (sx * (w / 2 - r) + r * math.cos(a), sy * (d / 2 - r) + r * math.sin(a))
                    )
            n = len(perimeter)
            faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
            for i in range(n):
                j = (i + 1) % n
                faces.append((i, j, j + n, i + n))
            verts = [(x, y, dz) for dz in (-h / 2, h / 2) for x, y in perimeter]
            return self.bevel(
                self.mesh(name, verts, faces, material, (0, 0, z)), min(h * 0.31, 0.036)
            )

        for x in (-2.59, 2.59):
            for y in (-1.64, 1.64):
                self.cyl("Rubber foot", 0.175, 0.052, 0.026, self.black, 0.014, x, y)
        panel("Unibody base", 6.12, 4.12, 0.145, 0.207, 0.243, shell)
        panel("Edge reveal", 6.097, 4.096, 0.243, 0.014, 0.238, self.dark)
        panel("Palm rest", 6.12, 4.12, 0.267, 0.045, 0.243, shell)
        self.box("Keyboard well", (0, 0.556, 0.29), (5.146, 2.29, 0.018), self.dark, 0.008)
        for row in range(6):
            # Staggered keys and wider end modifiers, fitted to the same well.
            weights = (
                [1.22, 1, 1, 1.25, 5.55, 1.25, 1, 1, 1.22]
                if row == 0
                else [1 + 0.22 * (4 - row)] + [1] * 11 + [1.84 - 0.22 * (4 - row)]
            )
            x = -2.531
            for i, weight in enumerate(weights):
                width = weight * 5.062 / sum(weights)
                self.box(
                    "Space bar" if weight > 4 else "Keycap",
                    (x + width / 2, -0.389 + row * 0.379, 0.313),
                    (width - 0.027, 0.341 if row < 5 else 0.272, 0.058),
                    keys,
                    0.024,
                )
                if row == 5 and i == len(weights) - 1:
                    self.ring("Power key", 0.076, 0.343, 0.008, self.trim, x=x + width / 2, y=1.506)
                x += width
        for x in (-2.77, 2.77):
            for i in range(25):
                self.box(
                    "Speaker slot",
                    (x, -0.406 + 0.081 * i, 0.29),
                    (0.188, 0.024, 0.009),
                    self.black,
                    0.004,
                )
        self.box("Trackpad seam", (0, -1.257, 0.292), (2.223, 1.117, 0.013), self.dark, 0.006)
        self.box("Trackpad", (0, -1.257, 0.299), (2.189, 1.082, 0.014), shell, 0.006)
        self.box("Finger recess", (0, -2.052, 0.237), (1.064, 0.025, 0.073), self.dark, 0.012)
        for side in (-1, 1):
            for y in (0.87, 1.338):
                self.box(
                    "Port liner", (side * 3.057, y, 0.168), (0.019, 0.238, 0.077), self.black, 0.009
                )
                self.box(
                    "Port tongue", (side * 3.068, y, 0.168), (0.008, 0.139, 0.02), self.trim, 0.003
                )
            self.cyl(
                "Hinge barrel",
                0.124,
                0.806,
                0.337,
                self.trim,
                0.025,
                x=side * 2.081,
                y=1.916,
                axis="x",
            )
        self.box("Exhaust", (0, 2.042, 0.185), (3.194, 0.047, 0.092), self.black, 0.021)
        lid = self.group("Display hinge", (0, 0, 0.368))
        panel("Screen housing", 6.116, 4.106, 0.084, 0.127, 0.241, cover)
        panel("Display gasket", 6.002, 3.997, 0.018, 0.029, 0.202, self.black)
        panel("Screen glass", 5.963, 3.955, 0.001, 0.023, 0.176, self.dark)
        if not self.has(r"\b(?:off|black screen|blank screen|dark screen|unlit)\b"):
            screen = self.mat("Display coating", "18345c", 0.16, 0.148, emit=0.18)
            panel("Display", 5.714, 3.625, -0.012, 0.012, 0.097, screen)
        self.cyl("Webcam", 0.039, 0.018, -0.012, self.black, 0.005, y=-1.89)
        self.cyl("Webcam lens", 0.022, 0.012, -0.021, self.steel, 0.004, y=-1.89)
        self.hinge(lid, 1.916)
        self.parent = self.root
        if not (self.act["poses"] or self.act["rest"]):
            self.height = 0.515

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
            self.box(
                "Grip",
                (-2.265, -0.932, 1.485),
                (0.926, 0.752, 2.446),
                self.part("handle", leather),
                0.307,
            )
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
                shutter = self.cyl("Shutter", 0.256, 0.119, 3.617, self.black, 0.022, x)
                if x < 0 and self.f["press"]:
                    self.move(shutter, (0, 0, -0.068), pulse=True)
            barrel = self.part("lens", self.black)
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
                self.cyl(
                    "Lens barrel " + str(i),
                    r,
                    h,
                    1.59,
                    barrel if mat == self.black else mat,
                    0.023,
                    0.204,
                    -y,
                    "y",
                    112,
                )
            for i in range(88):
                a = math.tau * i / 88
                self.cyl(
                    "Focus ridge",
                    0.027,
                    0.501,
                    1.59 + 1.318 * math.cos(a),
                    barrel,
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
            if "strap" in self.finishes or "strap" in self.matching:
                strap = self.part("strap", strap, 0.49)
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
            self.cyl(
                "Wheel inlay",
                0.362,
                0.059,
                1.574,
                self.led if self.has("glow|illuminat|backlit") else self.trim,
                0.008,
                0,
                -1.03,
                "x",
            )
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
                self.hinge(hinge, 0, underside=True)
                self.parent = self.root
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
                self.move(bullet, (0, 0, 1.127), (0, 0, math.tau))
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
                    self.trim if self.specified("trim") else self.dark,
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
                [
                    (0.354, 0),
                    (0.354, 1.699),
                    (0.312, 1.894),
                    (0.235, 1.942),
                    (0.014, 1.957),
                    (0.014, 1.894),
                    (0.235, 1.884),
                    (0.305, 1.699),
                    (0.305, 0),
                ],
                self.trim if self.specified("trim") else self.metal,
                seal=False,
            )
            self.lathe(
                "Cap band",
                [(0.354, 0.022), (0.359, 0.026), (0.359, 0.146), (0.354, 0.156)],
                self.trim,
                seal=False,
            )
            self.pipe(
                "Pocket clip",
                [(0, -0.313, 1.778), (0, -0.441, 1.677), (0, -0.456, 0.477), (0, -0.348, 0.399)],
                0.054,
                self.trim,
            )
            self.move(cover, (0, 0, 1.91), (0, 0, 0.516))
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
            rim, tube = 0.965, 0.058
            optic = self.emitter("Torch beam", (0, 0, 4.72), bezel_radius=rim + tube)
            self.cyl("Emitter", 0.295, 0.059, 4.617, optic)
            self.ring("Emitter seat", 0.326, 4.616, 0.024, self.gold)
            self.ring("Bezel", rim, 4.587, tube, self.trim)
            self.switch((0, -0.644, 2.871), 0.232, 0.194)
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
            control = self.group("Control assembly", (0, -r * 0.902, 2.579))
            self.cyl("Switch", r * 0.39, 0.09, 0, self.black, 0.026, axis="y")
            self.ring("Power symbol", r * 0.211, 0, 0.009, self.led, y=-0.049, axis="y")
            if f["press"]:
                self.move(control, (0, 0.041, 0), pulse=True)
            self.parent = self.root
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
            self.trim if self.specified("trim") else self.skin,
            0.039,
        )
        self.box("Foil seam", (0, 0, -0.031), (3.828, 2.79, 0.041), self.trim, 0.009)
        if self.act["mode"] == "hinge":
            self.cyl("Hinge pin", 0.066, 2.46, 0.021, self.trim, y=1.39, axis="x")
            self.hinge(lid, 1.39)
        elif self.act["mode"] == "slide":
            self.move(lid, (self.act["direction"] * 3.28, 0, 0))
        else:
            self.move(lid, (0, 0, 1.354))
        self.parent = self.root


def build(spec: dict, asset: str, resources: str):
    """Construct one editable scene in the caller's empty factory file."""
    import bpy

    return _Studio(bpy, spec, asset, resources).run()
