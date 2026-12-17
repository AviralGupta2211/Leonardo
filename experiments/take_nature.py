"""Procedural location and macro photography. All distances in the file are metres."""

import math
import random
import re
from itertools import pairwise
from math import cos, exp, pi, sin, sqrt, tau
from pathlib import Path

COLORS = {
    "gold": (0.84, 0.465, 0.072),
    "rust": (0.52, 0.093, 0.016),
    "copper": (0.69, 0.17, 0.045),
    "coral": (0.93, 0.13, 0.08),
    "burgundy": (0.29, 0.009, 0.029),
    "lilac": (0.59, 0.34, 0.78),
    "cream": (0.96, 0.81, 0.52),
    "silver": (0.56, 0.61, 0.54),
    "olive": (0.23, 0.29, 0.054),
    "ochre": (0.65, 0.29, 0.038),
    "white": (0.94, 0.91, 0.8),
    "ivory": (0.96, 0.85, 0.62),
    "red": (0.74, 0.015, 0.012),
    "crimson": (0.5, 0.006, 0.018),
    "pink": (1, 0.24, 0.4),
    "magenta": (0.56, 0.016, 0.18),
    "orange": (1, 0.2, 0.008),
    "amber": (0.95, 0.33, 0.01),
    "yellow": (1, 0.61, 0.014),
    "golden": (0.86, 0.43, 0.018),
    "blue": (0.064, 0.18, 0.72),
    "purple": (0.31, 0.04, 0.51),
    "violet": (0.27, 0.064, 0.59),
    "green": (0.075, 0.28, 0.018),
    "emerald": (0.018, 0.22, 0.056),
    "lime": (0.32, 0.54, 0.034),
    "brown": (0.18, 0.056, 0.013),
    "scarlet": (0.88, 0.018, 0.008),
    "teal": (0.01, 0.22, 0.19),
    "turquoise": (0.016, 0.39, 0.36),
}
FLOWERS = {
    "cosmos": "cosmos",
    "crocus": "crocus(?:es)?",
    "daisy": "dais(?:y|ies)|chamomile",
    "sunflower": "sunflowers?",
    "lotus": "lotus(?:es)?|water ?lil(?:y|ies)",
    "lily": "lil(?:y|ies)",
    "tulip": "tulips?",
    "rose": "roses?",
    "poppy": "popp(?:y|ies)",
    "lavender": "lavender",
}
WATER = r"water|ponds?|pools?|lakes?|lakeside|rivers?|streams?|creeks?|brooks?|oceans?|sea|shore|waves?|beach|coast|ripples?|puddles?"
WOODS = r"woodland|forests?|woods|grove|jungle|rainforest|glade|pines?|fir trees?|conifers?|evergreens?|birch(?:es)?"
LAND = r"valleys?|mountains?|peaks?|hills?|hillside|meadows?|fields?|grassland|pasture|alpine|landscape|countryside|rolling hills|cliffs?"
DROPS = r"dew(?:drops?)?|droplets?|drops?|beads?|raindrops?|dewy|drips?|dripping|drooping bead"
PLANTS = r"leaves|leaf|ferns?|fronds?|maple leaf|leaflets?"
FLOWER = "|".join([*FLOWERS.values(), r"(?:wild)?flowers?|blossoms?|petals?|flower buds?"])
COLOR = "|".join(COLORS)


GRASS = r"grass|grasses|wheat|barley|oats?|reeds?|rushes|cattails?|bulrush(?:es)?|pampas|foxtails?"
PADS = r"(?:water )?lily ?pads?|lotus leaves|lotus leaf"
SURFACE = r"ponds?|pools?|lakes?|streams?|creeks?|rivers?|puddles?|water|sea|ocean"


def event_time(text):
    """Read cues separately from duration adjectives and frame rate metadata."""
    s = text.lower().replace("-", " ")
    s = re.sub(r"\b(?:a|one) and a half\b", "1.5", s)
    for n, word in enumerate(("zero", "one", "two", "three", "four", "five", "six")):
        s = re.sub(rf"\b{word}\b", str(n), s)
    cue = re.search(
        r"\b(?:frame\s*#?\s*(\d+)|(?:at|by|after|around|near|on|exactly)\s+(?:the\s+)?"
        r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|frames?)\b(?!\s+(?:per|shot|clip|take|video))"
        r"|(?:at|by|around)\s+second\s+(\d+(?:\.\d+)?)\b)",
        s,
    )
    if cue:
        number = float(cue[1] or cue[2] or cue[4])
        if not math.isfinite(number) or number > 1e6:
            return 97
        frames = cue[1] or (cue[3] or "").startswith("frame")
        return round(number) if frames else max(1, round(number * 24))
    if re.search(r"\b(?:halfway|midway|midpoint|half way|in the middle of the (?:shot|clip))\b", s):
        return 48
    return None


def direction_of(t, verbs, default=1):
    """Bind a screen direction to the closest preceding action in the same phrase."""
    result = []
    for m in re.finditer(r"\b(?:" + verbs + r")\b", t):
        tail = t[m.end() :].split()
        for i, word in enumerate(tail[:7]):
            if word in (
                "while",
                "but",
                "then",
                "as",
                "and",
                "before",
                "reflections",
                "camera",
                "light",
                "sky",
            ):
                break
            if word in ("left", "right", "leftward", "rightward", "leftwards", "rightwards"):
                value = -1 if word.startswith("left") else 1
                result.append((i, -value if "from" in tail[:i] else value))
                break
    return min(result)[1] if result else default


def plan(text: str) -> dict | None:
    """Route only concrete motifs. Keep the output directly JSON serializable."""
    t = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    t = re.sub(r"\b(?:bird s eye|birds eye|birdseye)\b", "overhead", t)
    t = re.sub(r"\b(?:no|without) (?:any )?(?:rain|rainfall|mist|fog|snow|haze)\b", " ", t)
    t = re.sub(r"\b(?:rain|dew) (drop(?:let)?s?)\b", lambda m: m[0].replace(" ", ""), t)
    t = t.replace("dewdroplet", "dewdrop").replace("raindroplet", "raindrop")

    def has(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", t))

    t = re.sub(
        r"\b(?:no|without|exclude) (?:any )?(?:people|humans?|animals?|birds?|insects?|text|logos?|watermarks?|buildings?|characters?)(?: (?:or |and )?(?:people|humans?|animals?|birds?|insects?|text|logos?|watermarks?|buildings?|characters?))*\b",
        " ",
        t,
    )
    if has(r"depth of field|field of view"):
        t = re.sub(r"\b(?:depth of field|field of view)\b", " ", t).strip()
    # Reject competing foreground subjects before considering scenery.
    if not t or has(
        r"sound waves?|sine waves?|radio waves?|waveform|data stream|live stream|electric field|magnetic field|"
        r"football|soccer|green screen|flower shop|flower pot|tree diagram|tree house|wooden|fabric|metal|steel|"
        r"watch face|rain drops on glass|parquet|water park|concrete|tile|tap water|artificial|vessel|machine|engine|"
        r"jet|airplane|bicycle|camera lens on|vial|plate|glass of|glass vase|statue|lantern|lighthouse|train|tower|"
        r"vehicle|shoe|sneaker|sword|guitar|container|honey|chocolate|bread|brush|paint|ink|smoke|fire|flame|lava|"
        r"castle|crowd|dancers?|runners?|traveler|traveller|human|humanity|animals?|wildlife|ducks?|geese|swan|rabbit|"
        r"wolf|wolves|tiger|bear|elephant|tent|sign|bulb|lamp|jellyfish|whale|dolphin|shell|seashell|coral reef|shark"
    ):
        return None
    if has(r"sinks?") and not has(r"(?:leaf|pad|petal|it) (?:slowly |gradually )?sinks?"):
        return None
    if has(r"glass") and not has(r"glass like|like glass|glass smooth|smooth as glass|glassy"):
        return None
    if has(
        r"logo|packaging|advert|bottles?|cups?|mugs?|vases?|perfume|glass of|glasses|glass sphere|faucet|taps?|kitchen sink|bathroom sink|"
        r"bowls?|pitchers?|cans?|pour(?:ing|s)?|tea|coffee|watches|wristwatch|phone|table(?:top)?|desk|houseplant|"
        r"potted|pots?|window(?:pane)?|windshield|shower head|bathroom|interior|cars?|trucks?|trains?|roads?|streets?|city|"
        r"cities|buildings?|robots?|spaceship|studio product|text|typography|portraits?|faces?|hands?|fingers?|figure|"
        r"man|men|woman|women|children|child|people|person|hikers?|girls?|boys?|dogs?|cats?|horses?|fish|frogs?|"
        r"snails?|insects?|butterfl(?:y|ies)|dragonfl(?:y|ies)|bees?|ladybugs?|spiders?|birds?|eagles?|deer|fox|"
        r"boats?|ships?|character|underwater|waterfalls?|explosion|abstract|cartoon|diagram|snow globe|rose gold|"
        r"traffic|fountains?"
    ):
        return None
    close = has(
        r"macro|close ups?|closeup|extreme detail|micro|bokeh|tight shot|up close|tight view|close view|ground level|low angle"
    )
    wide = has(r"wide|aerial|panoramic|vista|drone|establishing|panorama|sweeping")
    flower, leaf, drops = has(FLOWER), has(PLANTS), has(DROPS)
    leaves_tip = has(r"leaves (?:the |its |a )?(?:tip|edge|blade|stem|surface)")
    if leaves_tip:
        leaf = has(r"leaf|frond|fern")
    # Separate camera verbs from subject motion before interpreting water or wind.
    action = re.sub(
        r"\b(?:camera|viewpoint|lens) (?:slowly |gently )?(?:slides?|moves?|drifts?|glides?|rolls?|travels?|tracks?) (?:slowly |gently )?(?:to the )?(?:left|right|across|forward|back|in|past|over|along)\b",
        "",
        t,
    )

    def acts(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", action))

    pad = has(PADS) and not has(r"bloom|blossom|flower|petals?|water ?lil(?:y|ies)(?! pads?)")
    if pad:
        flower, leaf = False, True
    tree = has(r"trees?|oak|willow|maple|sapling|" + WOODS)
    grass = has(GRASS)
    plumes = has(
        r"seed ?heads?|plumes?|feathery|wheat|barley|oats?|foxtails?|cattails?|bulrush(?:es)?|pampas|tassels?|ears? of"
    )
    if (
        grass
        and not wide
        and has(
            r"stalks?|stems?|tufts?|clump|cattails?|reeds?|against (?:a |the )?(?:clear |blue )*sky"
        )
    ):
        close = True
    wild = has(LAND)
    sea = has(r"ocean|sea|beach|shoreline|coast|surf|seascape|tide|waves?")
    flow = has(r"river|stream|creek|brook|rapids")
    water = sea or flow or has(WATER)
    rain = has(
        r"rain|rains|raining|rainfall|drizzle|drizzling|raindrops|downpour|rain shower"
    ) and not has(
        r"after (?:the |a )?(?:rain|rainfall|shower|storm)|rain (?:has )?(?:stopped|ended)|post rain|rain soaked|rain wet|beads? of rain|drop(?:let)?s? of rain|rain beads?|rain drenched"
    )
    wet = (
        drops
        or rain
        or has(
            r"wet|glisten(?:ing|s)?|moisture|damp|moist|after (?:the |a )?(?:rain|shower|rainfall)|rain soaked|rain wet"
        )
    )
    autumn = has(r"autumn(?:al)?|fall foliage|fall colors|fall colours|fall leaves")
    fungus = has(r"mushrooms?|fungi|toadstools?")
    species = next((k for k, v in FLOWERS.items() if has(v)), "flower")
    ground = has(r"moss|mossy|forest floor|pebbles?|rocks?|boulders?|stones?")
    petal = (
        flower
        and has(r"petals?")
        and has(
            r"detached|loose|fallen|(?:single|one|lone|a) (?:\w+ ){0,3}petal|petals? (?:float\w*|drift\w*|fall\w*|flutter\w*)"
        )
        and not has("bloom|opens|unfolds|opening|unfolding|closing|unfurling")
    )
    drifting = acts(r"drift(?:s|ing)?|float(?:s|ing)?|bob(?:s|bing)?|afloat|carried|glides?|rides?")
    anchored = has(
        r"attached|tethered|anchored|rooted|moored|held in place|stays in place|on its stem|fixed in place|pinned|without drifting|stays put|bobs? in place"
    )
    aquatic = has(SURFACE) and not (
        has("water droplet|water drop|drop of water|bead of water")
        and not has(r"pond|lake|stream|river|pool|puddle|water surface|into (?:the )?water")
    )
    floating = pad or (
        (leaf or petal)
        and aquatic
        and (
            drifting
            or has(
                r"rests? on|resting on|lies?|lying|sits?|sitting|on the surface|on (?:a |the )?(?:\w+ ){0,2}(?:pond|lake|water|pool)"
            )
            or (anchored and not drops)
            or has(r"sinks|sinking|submerges|submerging")
        )
        and not has(
            r"above (?:the |a )?(?:pond|water|lake)|overhangs?|hanging over|falls? into|falling onto|drips? into"
        )
    )
    falling = (
        (leaf or petal)
        and not floating
        and not drops
        and (drifting or has(r"falls?|falling|tumbles?|fluttering|descends?"))
    )
    if has(
        r"water (?:bottle|glass|balloon)|drop shadow|leaf blower|family tree|rock band|palm trees?|cactus|bonsai|"
        r"orchids?|dandelions?|pine cone|pinecone|desert|volcano|cave|planets?|moon surface|ice cubes?|paper|plastic|"
        r"toy|computer|screen|wedding ring|diamond ring|clock|jewelry|jewellery|ball|marble|book|apples?|lemon|oranges|fruit|feathers?|"
        r"candles?|skyscraper|castle"
    ):
        return None
    if sea and not has(
        r"sea|ocean|seascape|surf|beach|coast|tide|shore|shoreline|seashore|coastal|water|rolling waves|breaking waves|waves crash(?:ing)?"
    ):
        sea = False
        water = flow or has(WATER.replace("waves?|", ""))
    if (
        species == "rose"
        and has(r"rose colored|rose tinted|rose pink|rose quartz")
        and not has(r"rose (?:petals?|flowers?|buds?)")
    ):
        flower = has(r"petals?|flowers?|buds?|blossoms?")
        species = next((k for k, v in FLOWERS.items() if k != "rose" and has(v)), "flower")
        flower = flower or species != "flower"
    if not (leaf or grass or tree or flower or wild or ground or fungus or water):
        return None
    if has(r"blades? of grass|grass blades?") and not wide and not flower:
        close = True
    if has(r"falling leaves|leaves (?:are )?falling") and not close and not has("single|one"):
        tree = True
        falling = False
    if pad:
        subject = "lily pad"
    elif petal:
        subject = "petal"
    elif (
        has(r"forest floor|moss|mossy")
        and close
        and not (leaf or flower or fungus or grass or water)
    ):
        subject = "moss"
    elif fungus and not wide:
        subject = "mushroom"
    elif (
        leaf
        and (
            floating
            or drops
            or falling
            or close
            or (has(r"leaf|frond") and not wide and not flower)
            or not (tree or wild or flower or wide or flow or sea)
        )
        and not (flower and has(r"petal|petals|bud"))
    ):
        subject = "leaf"
    elif flower and (
        close or species == "lotus" or not (wide or wild or tree) or has(r"single|one|solitary")
    ):
        subject = species
    elif grass and (close or (plumes and not wide and not wild) or (wet and not water)):
        subject = "grass blade"
    elif (
        water
        and not sea
        and (
            has(r"puddles?|water surface|surface of (?:a |the )?(?:water|pond)")
            or (drops and (not rain or has("raindrop|pond|puddle|surface|ripples")))
            or close
            or (
                has(r"ripples?|splash(?:es)?")
                and not (tree or wild or flow or has(r"lake|lakeside"))
            )
        )
        and not wide
    ):
        subject = "ripples"
    elif sea:
        subject = "ocean"
    elif flow:
        subject = "river"
    elif water and has(
        WATER.replace("water|", "") + r"|still water|calm water|body of water|reflective water"
    ):
        subject = "lake"
    elif tree and (
        has(r"lone|single|solitary|old|large|one|isolated|ancient")
        or (not has(WOODS) and not wild and not has("trees|falling leaves"))
    ):
        subject = "tree"
    elif has(WOODS) or (tree and has("trees|falling leaves")):
        subject = "forest"
    elif grass or flower or has(r"meadows?|fields?|pasture|grassland"):
        subject = "meadow"
    elif wild and has(r"mountains?|peaks?|hills?|hillside|valleys?|alpine|cliffs?"):
        subject = "mountains"
    elif ground and has(r"moss|mossy|forest floor"):
        subject = "moss"
    else:
        return None
    macro = subject in {
        *FLOWERS,
        "flower",
        "mushroom",
        "leaf",
        "grass blade",
        "moss",
        "lily pad",
        "petal",
    }
    if subject not in ("leaf", "lily pad", "petal"):
        floating = falling = False
    if subject == "lotus":
        floating = True
        anchored = anchored or not has(r"drift(?:s|ing)?|floats? away|carried|downstream")
    anchored = floating and (
        anchored or has(r"no drift|in one spot|stationary leaf|stationary pad")
    )
    stand = (
        subject == "grass blade"
        and not drops
        and (
            plumes
            or has(
                r"stalks?|stems?|blades|upright|gust|wind|sky|sway\w*|reeds?|bends?|tufts?|clump|blowing|breeze"
            )
        )
    )
    nearby = (
        floating
        and drops
        and has(
            r"nearby|beside|next to|alongside|near (?:the |a |it)|hits? (?:the )?(?:pond|water|pool)|strikes? (?:the )?water|around (?:it|the)|lands? in"
        )
    )
    if nearby and not rain and not has("wet|dewy|covered|dotted|glistening"):
        wet = False
    impact = nearby or (subject == "ripples" and (drops or rain or has(r"splash|impact|hits?")))
    release = leaves_tip or acts(
        r"(?<!locked )(?<!lock )off|falls?|drips?|dripping|falling|detaches?|detaching|lets? go|breaks? free|drops? (?:away|from|into|down)|plummets?"
    )
    rolling = (
        macro
        and drops
        and not nearby
        and (
            release
            or acts(
                r"rolls?|rolling|slides?|sliding|runs?|running|glides?|gliding|slips?|slipping|trickles?|trickling|travels?|travelling|traveling|moves?|moving|creeps?|creeping|skims?|traces?|flows?|races?|racing|crawls?|inches|inching|streams? down"
            )
        )
        and not has(
            r"motionless (?:dew)?drop|stays? put|stationary (?:dew)?drop|without (?:sliding|rolling|moving)"
        )
    )
    closing = has(
        r"closes|close(?! (?:up|view|shot|focus|to|framing|detail))|closing|folds? (?:up|inward|shut)|folding shut|curls? shut"
    )
    bloom = subject in {*FLOWERS, "flower"} - {"lavender"} and (
        closing
        or has(
            r"opens?|opening|unfurls?|unfurling|unfolds?|unfolding|blossoming|blooms|blooming|time lapse|timelapse|bud to"
        )
    )
    clear = has(
        r"clear (?:\w+ ){0,2}(?:sky|skies)|cloudless|no clouds?|without clouds?|blue sky|blue skies"
    )
    low = has(
        r"low angle|worm s eye|looking up|look up|from below|against (?:a |the )?(?:\w+ ){0,3}sky"
    )
    windless = has(
        r"windless|no wind|without wind|no breeze|no sway|(?<!camera )perfectly still|(?<!camera )motionless|(?:leaf|grass|plant) (?:stays|remains|held) still|only (?:the )?(?:drop|dew|water|camera) moves"
    )
    gust = not windless and has(
        r"gusts?|puff|blast|burst|brief (?:wind|breeze)|squall|springs? back|rebound\w*|recovers?|returns? (?:to )?upright|wind (?:dies|eases|subsides)"
    )
    wind_dir = direction_of(
        t,
        r"wind|gust|breeze|bent|nod\w*|bend\w*|sway\w*|lean\w*|blow\w*|push\w*|toward\w*|bow\w*|sweep\w*",
    )
    if has(r"right to left|left bending|leftward\w* (?:wind|gust|bend)"):
        wind_dir = -1
    elif has(r"left to right|right bending|rightward\w* (?:wind|gust|bend)"):
        wind_dir = 1
    when = event_time(text)
    event = 45 if when is None else when
    night = has(r"night|moonlit|moonlight|moon|midnight|stars|starry")
    warm = has(
        r"sunset|sunrise|rising sun|setting sun|golden (?:hour|light|sun|glow|sunlight)|warm|dawn|dusk|amber light|evening|sunlit|backlit|backlight|morning|sunbeam|orange sky"
    )
    fog = has(r"fog|foggy|mist|misty|haze|hazy|hushed")
    snow = has(r"winter|snow|snowy|snowfall|snowflakes|snowing|frost")
    overcast = rain or has(
        r"cloudy|overcast|soft light|diffuse|diffused|soft lighting|soft daylight"
    )
    track = has(
        r"follow\w*|tracks?|tracked|tracking|locked (?:on|onto) (?:the )?(?:leaf|petal|drop)|keep\w* (?:\w+ ){0,5}cent(?:er|re)\w*|stays? (?:\w+ ){0,2}cent(?:er|re)\w*"
    )
    focus = floating or falling or (rolling and subject in ("leaf", "grass blade", "petal"))
    motion = "track" if track and focus else "drift"
    for pattern, move in [
        (
            r"camera (?:\w+ ){0,2}motionless|locked(?! (?:on|onto) (?:the )?(?:leaf|petal|drop))|fixed(?! (?:in place|to|on its))|static|stationary(?! (?:leaf|pad|drop))|still camera|tripod|no camera (?:movement|motion|move|travel)|steady|unmoving camera|camera (?:\w+ ){0,3}still|without (?:moving the camera|camera movement)|hold (?:the |a )?(?:shot|view|camera|frame)|no (?:pan|panning|zoom)",
            "still",
        ),
        (r"orbits?|orbiting|circling|arc|camera moves around", "orbit"),
        (r"pulls? back|pulling back|dolly out|zoom out|retreats?", "out"),
        (
            r"push(?:es|ing)? (?:in|slowly|toward\w*)|camera (?:moves? )?(?:forward|closer)|dolly in|zooms? in|fly|flies|flying|approach",
            "in",
        ),
        (
            r"pan(?:s|ning)?|tracks?|tracking|truck|camera (?:slowly |gently )?(?:moves?|slides?|glides?|travels?) (?:to the )?(?:left|right|sideways)",
            "across",
        ),
    ]:
        if (move == "still" or motion != "track") and has(pattern):
            motion = move
            break
    color = ""
    target = (
        PLANTS + "|" + PADS
        if subject in ("leaf", "lily pad")
        else GRASS + "|blades?|seed heads?|stalks?"
        if subject == "grass blade" or (grass and not flower)
        else FLOWER + "|mushrooms?|caps?|buds?"
    )
    # Adjectives can include a cultivar or an intervening colour modifier.
    adj = (
        r"(?!(?:of|on|from|with|under|and|sky|light|lighting|sun|sunlight|hour|background|pond|beside|in|the|a|"
        + COLOR
        + r")\b)[a-z]+ "
    )
    m = re.search(r"\b(" + COLOR + r") (?:" + adj + r"){0,3}(?:" + target + r")\b", t)
    m = m or re.search(
        r"\b(?:" + target + r") (?:are |is |of |in )?(?:a |deep |bright )?(" + COLOR + r")\b", t
    )
    if m:
        color = m[1]
    elif has("maple") and autumn:
        color = "red"
    elif autumn and leaf:
        color = "orange"
    reflected = has(r"reflections?|reflects?|reflecting|mirrors?|mirrored|reflected")
    flow_dir = direction_of(
        t, r"drift\w*|float\w*|glid\w*|travels?|moves?|carried|flows?|slides?|towards?", 0
    )
    if reflected:
        reflection_dir = direction_of(
            t, r"reflections?|reflected|trunks?|branches|mirrors?|shadows?", 0
        )
        if reflection_dir and not direction_of(t, r"drift\w*|float\w*|glid\w*|carried", 0):
            flow_dir = -reflection_dir
    if has("right to left") and not reflected:
        flow_dir = -1
    elif has("left to right") and not reflected:
        flow_dir = 1
    light_side = (
        -1
        if has(r"left (?:side )?(?:light|sun)|from (?:the )?(?:upper )?left")
        else 1
        if has(r"right (?:side )?(?:light|sun)|from (?:the )?(?:upper )?right")
        else 0
    )
    drip_water = (
        rolling
        and release
        and subject in ("leaf", "grass blade", "petal")
        and not floating
        and aquatic
        and has(r"into|below|underneath|beneath|over (?:a |the )?(?:pond|water|pool)")
    )
    requirements = [f"{color} {subject}" if color and macro else subject]
    misses = []
    if macro and wet and subject != "lavender" and not stand:
        requirements.append("beads of water")
    if stand and wet:
        misses.append("individual droplets on upright stems")
    if rolling and subject in ("leaf", "grass blade", "petal"):
        requirements.append("moving drop")
    if bloom:
        requirements.append("closing petals" if closing else "opening petals")
    if impact:
        requirements.append("drop striking water")
    if rain:
        requirements.append("falling rain")
    if night or warm:
        requirements.append("cool night light" if night else "warm light")
    if motion != "drift":
        requirements.append(
            {
                "in": "camera pushes in",
                "out": "camera pulls back",
                "still": "fixed camera",
                "track": "subject tracking",
                "across": "lateral camera move",
                "orbit": "camera arc",
            }[motion]
        )
    if not macro and has(r"mountains?|peaks?|alpine") and subject != "ocean":
        requirements.append("mountain ridges")
    if not macro and has(r"snowing|snowfall|snowflakes|falling snow"):
        requirements.append("falling snow")
    if floating or falling:
        requirements.append(
            ("anchored " if anchored else "floating " if floating else "falling ") + subject
        )
    if gust:
        if stand or (
            not floating
            and not falling
            and subject in ("meadow", "tree", "forest", "leaf", "grass blade", *FLOWERS, "flower")
        ):
            requirements.append("gust and recovery")
        else:
            misses.append("wind response")
    if clear:
        requirements.append("clear sky lighting")
    if plumes and stand:
        requirements.append("seed heads")
    if drip_water:
        if when is not None and event > 91:
            misses.append("water contact beyond shot")
        else:
            requirements.append("ripples after release")
    if (
        floating
        and drops
        and not nearby
        and has(
            r"lands? on|hits? (?:a |the )?(?:leaf|pad|petal)|strikes? (?:a |the )?(?:leaf|pad|petal)"
        )
    ):
        misses.append("drop impact on foliage")
    if rolling and floating and release:
        misses.append("release from a floating subject")
    if has(
        r"(?:one|two|three|five|six|seven|eight|nine|ten|[1-35-9]|\d\d+) seconds? (?:clip|shot|take|film|video)|(?:clip|shot|take|video) (?:of |lasts? |lasting )(?:one|two|three|five|six|seven|eight|nine|ten|[1-35-9]|\d\d+) seconds?"
    ):
        misses.append("clip duration other than four seconds")
    if reflected and (floating or drip_water or subject in ("lake", "river", "ripples", "ocean")):
        requirements.append("water reflections")
    if autumn and tree and not macro and subject != "ocean":
        requirements.append("autumn foliage")
    for pattern, miss in [
        (r"splash|crown|spray|foam|crash(?:ing)?|breaking|whitecaps", "fluid breakup and spray"),
        (r"reflect(?:s|ing)? .* inside|upside down", "specific reflected image"),
        (r"ray[s]?|shafts?|sunbeams?|godrays", "volumetric rays"),
        (r"lightning|thunder", "lightning"),
        (r"rainbow|aurora|galaxy|milky way", "sky phenomenon"),
        (r"rack focus|focus pull", "focus transition"),
        (r"germinates?|grows?|sprouts?|growing", "plant growth"),
        (
            r"bamboo|willow|cherry|magnolia|eucalyptus|jungle|tropical|birch|ginkgo|monstera|lotus leaves",
            "exact botanical species",
        ),
        (r"cabin|cottage|bridge|path|trail|pier|fence|bench", "built features"),
        (r"frost|ice|frozen", "ice crystals"),
        (r"coalesce|merge|merging|splits?|bounces?", "drop interactions"),
    ]:
        if has(pattern):
            misses.append(miss)
    if not clear and has("clouds?") and has("passing|moving|drifting|race|time lapse"):
        misses.append("cloud travel")
    if has("fog|mist|misty|foggy") and (macro or subject == "ocean"):
        misses.append("localized mist")
    if has("waterfall|cascades?|cascading|rapids"):
        misses.append("cascading water")
    if has(r"clouds?|cloudy") and macro and not (clear or overcast):
        misses.append("individual clouds")
    if has("raft|sailboat|canoe|dock|pier"):
        misses.append("watercraft and docks")
    if has("falls?|falling|lands?") and leaf and water and not floating and not drops:
        misses.append("leaf landing on water")
    if has("blossom|blossoms") and tree and not macro:
        misses.append("blossoms on branches")
    if has("tall|long") and has("grass|grassland") and subject == "meadow":
        requirements.append("tall grass")
    if subject != "petal" and has(
        "detached petals?|petals? (?:drift|fall|float|blow|fly)|falling petals?"
    ):
        misses.append("detached petal motion")
    if has("stars|starry"):
        misses.append("star field")
    if subject == "lavender" and wet:
        misses.append("droplets on florets")
    if subject == "meadow" and species != "flower":
        misses.append("individual flower variety")
    if subject == "ocean" and has("beach|sand|shore|rocks|rocky|cliff|coast"):
        misses.append("detailed shoreline")
    if macro and water and not (floating or drip_water) and has("pond|stream|lake|river"):
        misses.append("surrounding water")
    if (
        has("sunrise|sunset|rising sun|setting sun")
        and macro
        and has("visible|disc|disk|horizon|behind|framed")
    ):
        misses.append("visible sun disc")
    if rolling and macro and subject not in ("leaf", "grass blade", "petal"):
        misses.append("drop travel")
    if when is not None and not 1 <= event <= 96:
        misses.append("event outside shot")
    if when is not None and not (impact or rolling or bloom or gust):
        misses.append("precise event time")
    if has(
        r"gusts|flurries|between (?:frames?|[0-9]+)|first \w+ seconds?|last \w+ seconds?|(?:two|three|2|3|multiple|several|successive|repeated) (?:\w+ ){0,2}(?:pulses|waves of wind|impacts|drops|drips)|gust after gust|opens? (?:and|then) closes?"
    ):
        misses.append("multiple event timing")
    if (
        has(
            r"(?:[2-9]|two|three|several|multiple) (?:\w+ ){0,2}(?:leaves|flowers|petals|tulips|roses|poppies|daisies)"
        )
        and macro
        and not floating
        and subject != "petal"
    ):
        misses.append("multiple individual plants")
    if (
        has(r"gust starts|gust begins|wind picks up|gust hits|gust arrives")
        and when is not None
        and event > 72
    ):
        misses.append("gust recovery beyond shot")
    if has(
        r"rain (?:stops|begins|starts)|stops raining|starts raining|wind changes direction|sun (?:breaks|comes) through"
    ):
        misses.append("weather transition")
    if has(r"lens shift|shift the lens|dolly zoom|parallax free"):
        misses.append("special camera optics")
    if has(r"unfurl\w*|unroll\w*|curl\w* up|unfold\w*") and subject == "leaf":
        misses.append("leaf unfolding")
    if subject == "petal" and has("petals"):
        misses.append("multiple detached petals")
    if has(r"dew|raindrop|droplet|bead") and has(
        r"forms?|swells?|gathers?|collects?|builds? up|condenses?"
    ):
        misses.append("droplet accumulation")
    if track and not focus and not has("across|along|past|sideways") and motion != "still":
        misses.append("subject tracking")
    if has("reflections?|reflected") and has("buildings?|faces?|letters?|exact|recognizable"):
        misses.append("specific reflected image")
    if has(r"(?:two|three|several|multiple) (?:\w+ ){0,2}(?:leaves|pads)") and floating:
        misses.append("multiple floating subjects")
    if plumes and not stand:
        misses.append("individual seed heads")
    if has(r"seeds?|florets?|pollen") and has(
        r"detaches?|disperse\w*|scatter\w*|blow\w* away|lifts? off|fly|flies|drift\w* away|break\w* (?:free|away)"
    ):
        misses.append("seed or pollen dispersal")
    if floating and has(r"ferns?|fronds?"):
        misses.append("floating fern geometry")
    if subject in ("tree", "forest") and has(r"maple|oak"):
        misses.append("species-specific tree crown")
    if floating and has(r"sinks?|sinking|submerg\w*|capsiz\w*"):
        misses.append("submersion")
    specific = (
        close
        or species != "flower"
        or impact
        or wet
        or has(
            r"lone|single|solitary|pine|alpine|snow|meadow|mountain|pond|sunset|sunrise|forest|river|lake|sea|ocean|streams?|creek|woodland|wildflowers?|mushroom|fern|maple"
        )
    )
    return {
        "subject": subject,
        "score": 84 if specific else 50,
        "requirements": requirements,
        "unhandled": misses,
        "macro": macro,
        "color": color,
        "warm": warm,
        "night": night,
        "fog": fog,
        "snow": snow,
        "rain": rain,
        "soft": overcast,
        "water": water,
        "grass": grass,
        "tree": tree,
        "autumn": autumn,
        "bloom": bloom,
        "rolling": rolling,
        "falling": falling,
        "floating": floating,
        "impact": impact,
        "wet": wet,
        "mountain": has(r"mountains?|peaks?|alpine|snow capped|snowcapped"),
        "pine": has(r"pine[s]?|conifers?|evergreen|firs?|spruce|alpine"),
        "wildflowers": flower or has(r"meadow|wildflowers"),
        "variety": species,
        "tall": has("tall|long"),
        "straw": color in ("gold", "golden", "amber", "ochre")
        or has("wheat|dry grass|golden field|straw|dried"),
        "water_color": next(
            (
                m[1]
                for m in re.finditer(
                    r"\b(blue|emerald|green|teal|turquoise) (?:clear |still |calm )?(?:"
                    + WATER
                    + r")\b",
                    t,
                )
            ),
            "",
        ),
        "clear": clear,
        "low": low,
        "attached": anchored
        or (
            subject in ("leaf", "grass blade")
            and not (floating or falling)
            and has("attached|stem|twig|branch|still on")
        ),
        "edge_drop": has(
            r"hang\w*|dangl\w*|suspend\w*|underside|clings? to (?:the |a )?(?:tip|edge)"
        ),
        "lone_drop": has(
            r"(?:single|one|lone|solitary|only one) (?:\w+ ){0,2}(?:bead|raindrop|dewdrop|droplet|drop)"
        ),
        "waterline": has(r"water level|waterline|surface level|just above (?:the )?water"),
        "side": has(r"side on|side view|in profile|from the side"),
        "light_side": light_side,
        "backlit": has(
            r"backlit|backlight\w*|rim light|light from behind|sun behind|lit from behind"
        ),
        "stand": stand,
        "one_stem": has(
            r"(?:single|one|lone|solitary) (?:\w+ ){0,2}(?:blade|stalk|stem|reed|cattail)"
        ),
        "plumes": plumes,
        "cattail": has("cattails?|bulrush(?:es)?"),
        "grain": has("wheat|barley|oats?"),
        "wind": 0
        if windless
        else 2.5
        if gust or has(r"strong|windy|storm|blowing|windswept")
        else 1.4
        if has(r"wind|breeze|sway\w*|flutter\w*")
        else 1,
        "wind_dir": wind_dir,
        "gust": gust,
        "gust_onset": gust
        and when is not None
        and has(r"gust starts|gust begins|wind picks up|gust hits|gust arrives"),
        "anchored": anchored,
        "flow_dir": flow_dir or 1,
        "reflected": reflected,
        "trunks": has("trunks?|trees?|forest|branches|woods|woodland|canopy|birch|pines?"),
        "pale": has(
            r"(?:pale|silver|white|bright|luminous) (?:\w+ ){0,3}(?:reflections?|trunks?|trees?|branches|birch|sky)"
        ),
        "dark": has(r"dark (?:\w+ ){0,2}(?:" + SURFACE + r")|inky|black water|midnight blue"),
        "drip_water": drip_water,
        "nearby": nearby,
        "drop_side": -1 if has("left of|left side|to (?:its|the) left") else 1,
        "closing": closing,
        "oak": has(r"oak (?:leaf|leaves)|leaf of (?:a |the )?oak"),
        "turn": acts("turns?|turning|rotates?|rotating|spins?|spinning|twirls?|twirling"),
        "drift": acts(
            "downstream|drifts?|drifting|carried|glides?|floating across|floats? across|current"
        ),
        "tip": has(r"(?:at|on|from|under) (?:the |a |its )?(?:\w+ ){0,2}(?:tip|edge)")
        and not has(r"along|down|toward\w*|across|rolls?|slides?|glides?"),
        "motion": motion,
        "direction": -1
        if has(r"counterclockwise|counter clockwise")
        else direction_of(t, r"pan\w*|camera|orbit\w*|track\w*"),
        "top": has(
            r"top down|overhead|from above|directly above|looking (?:straight )?down|bird s eye"
        ),
        "aerial": has(r"drone|aerial|flyover|flying above"),
        "event": min(96, max(2, event)),
        "timed": when is not None,
        "singular": has(r"single|one|lone|solitary"),
        "leaf_fall": has("falling leaves|leaves (?:are )?falling"),
        "fern": subject == "leaf" and has(r"ferns?|fronds?") and not floating,
        "maple": has(r"maple(?: tree)? (?:leaf|leaves)|maple shaped|leaf of (?:a |the )?maple"),
        "stones": ground,
        "snowing": has("snowing|snowfall|snowflakes|falling snow"),
        "rough": has("choppy|waves|storm|windy|rough"),
        "calm": has(
            r"mirror|calm|tranquil|glassy|still (?:\w+ )?(?:pond|water|pool|lake)|(?:pond|water|lake) (?:is |stays )?still"
        ),
        "sunset": has("sunset|setting sun|dusk"),
        "sun": has("sun|sunrise|sunset|moon"),
        "dissolve": release,
    }


def smooth(t):
    t = max(0, min(1, t))
    return t * t * (3 - 2 * t)


def wind_load(p, f, phase=0):
    """Signed lateral load. A short impulse excites a damped return."""
    if not p["wind"]:
        return 0.0
    if not p["gust"]:
        force = 0.19 + 0.61 * sin(f * 0.103 + phase) + 0.14 * cos(0.23 * f + phase)
    else:
        peak = p["event"] + (13 if p["gust_onset"] else 0) + 2.2 * sin(phase)
        t = f - peak
        if t < 0:
            force = smooth(1 + t / (13 if p["gust_onset"] else min(24, max(1, peak - 1))))
        else:
            force = exp(-0.102 * t) * (cos(0.157 * t) + 0.65 * sin(0.157 * t))
    return p["wind_dir"] * p["wind"] * force


def samples(p, step=4):
    return sorted({*range(1, 96, step), p["event"], 96})


def bend_point(x, y, z, angle):
    """Map a vertical stem to a circular arc, continuing the tangent into its head."""
    if abs(angle) < 1e-6:
        return (x, y, z)
    h = min(1, max(0, z))
    c, s = cos(h * angle), sin(h * angle)
    return ((1 - c) / angle + x * c + (z - h) * s, y, s / angle - x * s + (z - h) * c)


def drift_xy(p, f):
    t = (f - 1) / 95
    if p["anchored"]:
        return 0.0, 0.0
    distance = (2.45 if p["motion"] == "track" else 1.12) * (1 if p["drift"] else 0.64)
    return p["flow_dir"] * distance * (t - 0.5), 0.095 * sin(5.1 * t)


def surface_height(p, x, y, f, source=None):
    """Short and long gravity waves shared by the water mesh and floating rigs."""
    time = (f - 1) / 24
    strength = 0.35 if p["calm"] else 1.5 if p["rough"] else 1
    wave = strength * (
        0.023 * sin(1.62 * y + 0.78 * x + 2.3 * time)
        + 0.009 * cos(3.17 * x - y - 3.4 * time)
        + 0.003 * sin(5.2 * y + 3.9 * x + 4.7 * time)
        + 0.0017 * cos(9.1 * x - 7.6 * y - 5.6 * time)
    )

    if p["nearby"] and f >= p["event"]:
        a, b = source or impact_position(p)
        wave += ripple_height(math.hypot(x - a, y - b), (f - p["event"]) / 24, 1.32)
    return wave


def impact_position(p):
    x, y = drift_xy(p, p["event"])
    return x + 1.42 * p["drop_side"], y - 0.28


def buoyancy(p, f):
    x, y = drift_xy(p, f)

    def h(dx, dy):
        return surface_height(p, x + dx, y + dy, f)

    # A broad subject averages slope over its footprint.
    roll = h(0, 0.5) - h(0, -0.5)
    pitch = h(-0.5, 0) - h(0.5, 0)
    yaw = (f - 48) / 95 * (1.55 if p["turn"] else 0.08 if p["anchored"] else 0.38)
    return (x, y, h(0, 0)), (
        roll * cos(yaw) - pitch * sin(yaw),
        pitch * cos(yaw) + roll * sin(yaw),
        yaw,
    )


def drop_end(p):
    return p["event"] if p["timed"] else 73 if p["dissolve"] else 96


def drop_phase(p, f):
    end = drop_end(p)
    t = min(1, max(0, (f - 1) / (end - 1)))
    start = 0.985 if p["edge_drop"] else 0.88 if p["tip"] else 0.22
    target = 0.995 if p["dissolve"] else 0.875
    return start + (target - start) * t**1.65, max(0, (f - end) / 24) if p["dissolve"] else 0


def ripple_height(distance, dt, speed=0.53):
    if dt < 0 or distance > speed * dt + 0.08 or distance < speed * dt - 0.58:
        return 0.0
    wave = distance - speed * dt
    front = smooth((speed * dt + 0.08 - distance) / 0.08)
    return front * (
        0.028 * cos(wave * 42) * exp(-wave * wave * 19 - 1.1 * dt)
        + 0.084 * exp(-(distance**2) * 270 - (dt - 0.154) ** 2 * 73)
    )


def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b, strict=True))


def tint(col, factor):
    return tuple(k * factor for k in col)


class Batch:
    """Accumulate indexed geometry by local coordinate system, with per-face shaders."""

    def __init__(self, scene, name):
        self.s, self.name = scene, name
        self.v, self.f, self.materials, self.index = [], [], [], []

    def face(self, ids, mat):
        if mat not in self.materials:
            self.materials.append(mat)
        self.f.append(ids)
        self.index.append(self.materials.index(mat))

    def grid(self, rows, cols, fun, mat, wrap=False):
        base = len(self.v)
        n = cols + (not wrap)
        for i in range(rows + 1):
            for j in range(n):
                self.v.append(fun(i / rows, j / cols))
                if i:
                    if j == cols:
                        continue
                    k = base + i * n + j
                    h = base + i * n + (j + 1) % n
                    self.face((k - n, k, h, h - n), mat)

    def ball(self, c, size, mat, n=8, rows=None):
        x, y, z = c
        a, b, d = size

        def point(u, v):
            w = pi * (u - 0.5)
            return (x + a * cos(w) * cos(tau * v), y + b * cos(w) * sin(tau * v), z - d * sin(w))

        self.grid(rows or n // 2, n, point, mat, True)

    def tube(self, points, radii, mat, n=6):
        vec = self.s.vec
        pts = list(map(vec, points))
        axis = (pts[0] - pts[-1]).orthogonal().normalized()
        for i, p in enumerate(pts):
            normal = (pts[max(0, i - 1)] - pts[min(len(pts) - 1, i + 1)]).normalized()
            b = normal.cross(axis).normalized()
            axis = b.cross(normal)
            k = len(self.v)
            for j in range(n):
                angle = j * tau / n
                self.v.append(tuple(p + radii[i] * (axis * cos(angle) + b * sin(angle))))
                if i:
                    h, span = k + j, k + (j + 1) % n
                    self.face((h - n, h, span, span - n), mat)

    def finish(self, parent=None, smooth=True):
        data = self.s.bpy.data
        mesh = data.meshes.new(self.name)
        mesh.from_pydata(self.v, [], self.f)
        for mat in self.materials:
            mesh.materials.append(mat)
        if self.f:
            mesh.polygons.foreach_set("material_index", self.index)
            if smooth:
                mesh.polygons.foreach_set("use_smooth", [True] * len(self.f))
        mesh.update()
        return self.s.obj(self.name, mesh, parent)


class Studio:
    def __init__(self, p, asset, resources):
        import bpy
        from mathutils import Vector

        self.vec, self.bpy = Vector, bpy
        self.p, self.sc = p, bpy.context.scene
        self.r = random.Random(410)
        self.u = self.r.uniform
        self.sub = p["subject"]
        self.hero, self.animated, self.external = [], [], []
        self.sc.frame_start, self.sc.frame_end = 1, 96
        self.sc.render.fps, self.sc.render.fps_base = 24, 1
        self.sc.unit_settings.system = "METRIC"
        self.unit = 0.05 if p["macro"] else 1
        self.root = self.obj("Habitat")
        self.root.scale = (self.unit,) * 3
        self.mats = {}
        self.path = {}
        self.contact = None
        self.light(asset, resources)

    def obj(self, name, data=None, parent=None):
        ob = self.bpy.data.objects.new(name, data)
        self.sc.collection.objects.link(ob)
        ob.parent = parent
        return ob

    def key(self, ob, attr, frame, value):
        setattr(ob, attr, value)
        ob.keyframe_insert(data_path=attr, frame=frame)
        if ob.name not in self.animated:
            self.animated.append(ob.name)

    def sway(self, ob, amp, base=(0, 0, 0), phase=0):
        p = self.p
        for f in samples(p, 5 if p["gust"] else 8):
            bend = amp * wind_load(p, f, phase)
            twist = 0.55 * bend if p["gust"] else amp * wind_load(p, f, phase + 1.5)
            turn = 0.82 * (f - 48) / 95 if p["turn"] and ob.name.startswith("Plant") else 0
            # Apply wind in world axes even when the plant has a random azimuth.
            self.key(
                ob,
                "rotation_euler",
                f,
                (
                    base[0] + bend * sin(base[2]) + 0.52 * twist,
                    base[1] + bend * cos(base[2]),
                    base[2] + 0.46 * twist + turn,
                ),
            )

    @staticmethod
    def node(nt, kind, x, y, **kw):
        no = nt.nodes.new("ShaderNode" + kind)
        no.location = (x, y)
        for name, value in kw.items():
            setattr(no, name, value)
        return no

    def mat(self, name, col, rough=0.58, grain=0, bump=0.14, leaf=False, glass=0, contrast=0.45):
        if name in self.mats:
            return self.mats[name]
        m = self.bpy.data.materials.new(name)
        self.mats[name] = m
        m.use_nodes = True
        m.diffuse_color = (*col, 1)
        nt = m.node_tree
        bs = nt.nodes.get("Principled BSDF")
        bs.inputs["Base Color"].default_value = (*col, 1)
        bs.inputs["Roughness"].default_value = rough
        if glass:
            bs.inputs["IOR"].default_value = 1.333
            bs.inputs["Transmission Weight"].default_value = glass
        src = None
        if grain:
            tex = self.node(nt, "TexCoord", -1160, 50)
            noise = self.node(nt, "TexNoise", -950, 60)
            noise.inputs["Scale"].default_value = grain
            noise.inputs["Detail"].default_value = 5
            noise.inputs["Roughness"].default_value = 0.66
            nt.links.new(tex.outputs["Object"], noise.inputs[0])
            ramp = self.node(nt, "ValToRGB", -680, 180)
            a, b = ramp.color_ramp.elements
            a.position, b.position = 0.28, 0.72
            a.color = (*tint(col, 1 - contrast), 1)
            b.color = (*tint(col, 1 + contrast * 0.65), 1)
            src = ramp.outputs[0]
            nt.links.new(noise.outputs[0], ramp.inputs[0])
            nt.links.new(src, bs.inputs["Base Color"])
            if bump:
                relief = self.node(nt, "Bump", -650, -110)
                relief.inputs["Strength"].default_value = bump
                relief.inputs["Distance"].default_value = self.unit * 0.1 / grain
                nt.links.new(noise.outputs[0], relief.inputs["Height"])
                nt.links.new(relief.outputs[0], bs.inputs["Normal"])
        if leaf:
            # A thin cuticle catches glancing highlights above diffuse tissue.
            bs.inputs["Coat Weight"].default_value = 0.3 if self.p["wet"] else 0.08
            bs.inputs["Coat Roughness"].default_value = 0.125 if self.p["wet"] else 0.3
            bs.inputs["Coat IOR"].default_value = 1.43
            tr = self.node(nt, "BsdfTranslucent", -180, 410)
            tr.inputs[0].default_value = (*col, 1)
            if src:
                nt.links.new(src, tr.inputs[0])
            mixnode = self.node(nt, "MixShader", 140, 220)
            mixnode.inputs[0].default_value = 0.28
            nt.links.new(tr.outputs[0], mixnode.inputs[2])
            nt.links.new(bs.outputs[0], mixnode.inputs[1])
            nt.links.new(mixnode.outputs[0], nt.nodes.get("Material Output").inputs[0])
        return m

    def light(self, asset, resources):
        p, sc = self.p, self.sc
        world = self.bpy.data.worlds.new("Skylight")
        sc.world, world.use_nodes = world, True
        nt = world.node_tree
        nd, link = self.node, nt.links.new
        bg = nt.nodes["Background"]
        night, warm, soft = p["night"], p["warm"], p["soft"]
        sky = (0.038, 0.066, 0.15) if night else (0.32, 0.54, 0.9)
        haze = (0.22, 0.28, 0.44) if night else (1, 0.57, 0.27) if warm else (0.91, 0.94, 1)
        if p["clear"] and not night:
            sky, haze = (0.064, 0.31, 0.84), (0.61, 0.8, 1)
        elif soft and not night:
            sky = (0.43, 0.55, 0.64)
            haze = (0.78, 0.84, 0.92)
        tex = nd(nt, "TexCoord", -1480, 60)
        split = nd(nt, "SeparateXYZ", -1240, 100)
        link(tex.outputs["Generated"], split.inputs[0])
        ramp = nd(nt, "ValToRGB", -990, 70)
        a, b = ramp.color_ramp.elements
        a.color, b.color, b.position = (
            (*haze, 1),
            (*sky, 1),
            0.45 if p["clear"] else 0.42 if not warm else 0.32,
        )
        link(split.outputs[2], ramp.inputs[0])
        elevation = 0.163 if warm or night or p["sun"] else 0.58
        azimuth = p["light_side"] * 0.86 or 0.31
        direction = self.vec((azimuth, 1, elevation)).normalized()
        if p["macro"] or not (warm or night or p["sun"]):
            direction = self.vec(
                (
                    p["light_side"] or -0.75,
                    1.5 if p["backlit"] else 0.55,
                    0.46 if p["backlit"] else 0.86,
                )
            ).normalized()
        dot = nd(nt, "VectorMath", -1190, -190, operation="DOT_PRODUCT")
        dot.inputs[1].default_value = direction
        link(tex.outputs["Generated"], dot.inputs[0])
        glow = nd(nt, "ValToRGB", -950, -200)
        a, b = glow.color_ramp.elements
        a.position, b.position = 0.929, 1
        a.color = (0, 0, 0, 1)
        b.color = (0.8, 0.89, 1, 1) if night else (1, 0.52, 0.18, 1) if warm else (1, 1, 1, 1)
        for pos, val in [(0.99, 0.48), (0.9998, 2), (0.99985, 2.2)]:
            e = glow.color_ramp.elements.new(pos)
            e.color = (*tint(b.color[:3], val), 1)
        link(dot.outputs["Value"], glow.inputs[0])
        add = nd(nt, "MixRGB", -600, 60, blend_type="ADD")
        add.inputs[0].default_value = 0.05 if soft else 1
        link(ramp.outputs[0], add.inputs[1])
        link(glow.outputs[0], add.inputs[2])
        src = add.outputs[0]
        if not p["macro"] and not night and not p["clear"]:
            # Stretch the horizontal coordinates to draw cloud bands at grazing angles.
            vector = nd(nt, "VectorMath", -1490, 795, operation="MULTIPLY")
            vector.inputs[1].default_value = (2, 2.8, 9.6)
            link(tex.outputs["Generated"], vector.inputs[0])
            clouds = nd(nt, "TexNoise", -1210, 790)
            clouds.inputs["Scale"].default_value = 2.7
            clouds.inputs["Detail"].default_value = 6
            clouds.inputs["Roughness"].default_value = 0.64
            link(vector.outputs[0], clouds.inputs[0])
            cloudiness = nd(nt, "ValToRGB", -920, 810)
            cloudiness.color_ramp.elements[0].position = 0.37 if soft else 0.52
            cloudiness.color_ramp.elements[1].position = 0.68
            link(clouds.outputs[0], cloudiness.inputs[0])
            layer = nd(nt, "MixRGB", -540, 780)
            layer.inputs[2].default_value = (0.71, 0.29, 0.13, 1) if warm else (0.95, 0.98, 1, 1)
            link(cloudiness.outputs[0], layer.inputs[0])
            link(src, layer.inputs[1])
            src = layer.outputs[0]
        if asset == "hybrid":
            image = self.bpy.data.images.load(str(Path(resources) / "sky.hdr"))
            image.pack()
            env = nd(nt, "TexEnvironment", -980, 450, image=image)
            self.external.append("sky.hdr")
            blend = nd(nt, "MixRGB", -390, 190)
            blend.inputs[0].default_value = 0.53 if p["macro"] and not night else 0.09
            if p["clear"]:
                ray = nd(nt, "LightPath", -960, 850)
                indirect = nd(nt, "Math", -660, 580, operation="MULTIPLY")
                indirect.inputs[1].default_value = 0.18
                link(ray.outputs["Is Diffuse Ray"], indirect.inputs[0])
                link(indirect.outputs[0], blend.inputs[0])
            link(src, blend.inputs[1])
            link(env.outputs[0], blend.inputs[2])
            src = blend.outputs[0]
        link(src, bg.inputs[0])
        bg.inputs[1].default_value = 0.48 if night else 0.67 if warm else 0.88
        data = self.bpy.data.lights.new("Raking light", "SUN")
        sun = self.obj("Raking light", data)
        data.energy = 0.62 if night else 1.35 if soft else 8.4 if warm else 4.9
        data.angle = 0.27 if soft else 0.055
        data.color = (0.49, 0.68, 1) if night else (1, 0.62, 0.29) if warm else (1, 0.9, 0.78)
        sun.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
        if not p["macro"] and (p["sun"] or warm or night) and not soft:
            disk = Batch(self, "Moon" if night else "Sun")
            radiant = self.mat("Celestial light", (1, 0.8, 0.52))
            nodes = radiant.node_tree
            lamp = self.node(nodes, "Emission", 0, 360)
            lamp.inputs[0].default_value = (0.72, 0.87, 1, 1) if night else (1, 0.63, 0.22, 1)
            lamp.inputs[1].default_value = 2.4 if night else 10
            nodes.links.new(lamp.outputs[0], nodes.nodes["Material Output"].inputs[0])
            disk.ball((0, 0, 0), (9.7,) * 3, radiant, 40)
            orb = disk.finish(self.root)
            orb.visible_shadow = orb.visible_diffuse = orb.visible_glossy = False
            for f in (1, 96):
                delta = (0.047 if f == 96 else -0.047) * (-1 if p["sunset"] else 1)
                aim = self.vec((azimuth, 1, elevation + delta)).normalized()
                self.key(orb, "location", f, aim * 540 + self.vec((0, -6, 1.4)))
                dot.inputs[1].default_value = aim
                dot.inputs[1].keyframe_insert(data_path="default_value", frame=f)
                self.key(sun, "rotation_euler", f, aim.to_track_quat("Z", "Y").to_euler())
        if p["macro"]:
            if p["wet"]:
                rim = self.bpy.data.lights.new("Dew highlight", "AREA")
                rim.shape, rim.size, rim.size_y = "RECTANGLE", 0.034, 0.009
                rim.energy = 0.026 if night else 0.36
                edge = self.obj(rim.name, rim)
                edge.location = (-0.052, 0.126, 0.117)
                edge.rotation_euler = edge.location.to_track_quat("Z", "Y").to_euler()
            fill = self.bpy.data.lights.new("Window in canopy", "AREA")
            fill.shape, fill.size, fill.size_y = "RECTANGLE", 0.14, 0.055
            fill.energy = 0.025 if night else 0.25
            ob = self.obj(fill.name, fill)
            ob.location = (0.115, -0.082, 0.16)
            ob.rotation_euler = ob.location.to_track_quat("Z", "Y").to_euler()

    def camera(self, pos, target, lens, aperture):
        p, vec = self.p, self.vec
        cam = self.bpy.data.cameras.new("Prime")
        ob = self.obj("Camera", cam)
        self.sc.camera = ob
        cam.lens, cam.clip_start, cam.clip_end = lens, 0.001 if self.unit < 1 else 0.025, 2000
        cam.dof.use_dof, cam.dof.aperture_fstop = True, aperture
        cam.dof.aperture_blades = 9
        mark = self.obj("Focal plane")
        cam.dof.focus_object = mark
        tracking = p["motion"] == "track"
        frames = sorted(self.path) if tracking and self.path else (1, 25, 49, 73, 96)
        for f in frames:
            t = (f - 1) / 95 - 0.5
            aim = vec(target)
            offset = vec(pos) - aim
            motion = p["motion"]
            if motion == "still" and f > 1:
                break
            if tracking and self.path:
                aim = vec(self.path[f])
            if p["floating"] and (p["low"] or p["waterline"] or p["side"]):
                offset = vec((0, -1, 0.29)).normalized() * offset.length
            elif p["side"] and p["macro"]:
                offset = vec((0, -1, 0.11)).normalized() * offset.length
            elif p["low"] and p["macro"] and not p["drip_water"]:
                offset = vec((0, -1, -0.41)).normalized() * offset.length
            angle = (
                {"orbit": 0.66, "across": 0.29, "still": 0, "track": 0}.get(motion, 0.065)
                * t
                * p["direction"]
            )
            offset.xy = (
                offset.x * cos(angle) - offset.y * sin(angle),
                offset.x * sin(angle) + offset.y * cos(angle),
            )
            dist = {"in": 0.26, "out": -0.26, "still": 0, "track": 0}.get(motion, 0.06)
            if p["top"]:
                offset = vec((0, -0.003, 1)).normalized() * offset.length
                if motion == "across":
                    aim.x += t * p["direction"] * 0.16 * offset.length
            if (
                p["rolling"]
                and self.sub in ("leaf", "grass blade")
                and motion not in ("still", "track")
                and not p["drip_water"]
            ):
                aim.x += t * (0.86 if self.sub == "grass blade" else 0.48)
                aim.z -= t * 0.16
                aim.y -= t * 0.21
            if p["waterline"] and not p["macro"]:
                offset.z = 0.12
                aim.z = 0.12
            if p["aerial"] and not p["macro"] and not p["top"]:
                offset.z += 5
            where = (aim + offset * (1 - dist * t)) * self.unit
            rot = (-offset).to_track_quat("-Z", "Y").to_euler()
            if motion == "still":
                ob.location, ob.rotation_euler, mark.location = where, rot, aim * self.unit
            else:
                self.key(ob, "location", f, where)
                self.key(ob, "rotation_euler", f, rot)
                self.key(mark, "location", f, aim * self.unit)

    def dew(self, batch, pos, size, normal=(0, 0, 1)):
        """A sessile bead, with a flat contact patch and round shoulders."""
        mat = self.mat("Water • clear", (0.96, 0.995, 1), 0.035, glass=1)
        n = self.vec(normal).normalized()
        a = n.orthogonal().normalized()
        b = n.cross(a)
        center = self.vec(pos)

        def cap(t, v):
            w = t * 1.97
            return tuple(
                center
                + size * ((cos(w) + 0.38) * n + sin(w) * (a * cos(tau * v) + b * sin(tau * v)))
            )

        res = 32 if size > 0.05 else 12
        batch.grid(res // 2, res, cap, mat, True)
        batch.face(tuple(range(len(batch.v) - 1, len(batch.v) - res - 1, -1)), mat)

    def stand(self):
        """Small stands use curved, rooted culms and tapered leaves with a central fold."""
        p = self.p
        straw = p["straw"] or p["grain"]
        col = COLORS.get(p["color"], (0.51, 0.34, 0.077) if straw else (0.13, 0.29, 0.032))
        stem = self.mat("Culm", tint(col, 0.78), 0.51, 16, 0.17, True)
        blades = [
            self.mat(f"Sheath {i}", tint(col, k), 0.52, 21, 0.14, True, contrast=0.34)
            for i, k in enumerate((0.76, 1.0, 1.21))
        ]
        silk = mix(col, (0.98, 0.82, 0.48), 0.52)
        chaff = self.mat("Husks", silk, 0.57, 14, 0.19, True)
        hair = self.mat("Awns", mix(silk, (1, 0.94, 0.75), 0.34), 0.62, leaf=True)
        velvet = self.mat("Velvet spike", (0.21, 0.068, 0.015), 0.73, 24, 0.25)
        single = p["one_stem"]
        for i in range(1 if single else 9):
            batch = Batch(self, f"Culm {i + 1}")
            lean = self.u(-0.14, 0.14)

            def axis(z, lean=lean):
                return (lean * z**2, 0, z)

            batch.tube(
                [(0, 0, -0.85), *[axis(j / 14) for j in range(15)]],
                [0.011, *[0.009 - 0.00034 * j for j in range(15)]],
                stem,
                8,
            )
            for j in range(6):
                side = (-1) ** j
                start = 0.065 + 0.115 * j
                length = self.u(0.34, 0.65) * (1 - 0.049 * j)
                spread = self.u(0.22, 0.83)

                def ribbon(t, v, start=start, side=side, length=length, spread=spread, axis=axis):
                    w = (2 * v - 1) * 0.024 * (1 - t**1.6)
                    return (
                        axis(start)[0] + side * length * (0.11 * t + spread * t * t) + w,
                        0.14 * sin(4 * start + side) * t + 0.53 * w + 0.28 * abs(w),
                        start + length * (t - 0.68 * spread * t**3),
                    )

                batch.grid(16, 4, ribbon, self.r.choice(blades))
            if p["plumes"]:
                if p["cattail"]:
                    batch.ball(axis(1.04), (0.035, 0.035, 0.17), velvet, 22)
                    batch.tube([axis(1.14), axis(1.29)], [0.006, 0.002], stem)
                else:
                    batch.tube([axis(0.95), axis(1.13), axis(1.27)], [0.006, 0.004, 0.001], chaff)
                    for j in range(62):
                        u = j / 62
                        z = 0.91 + 0.34 * u
                        a = j * 2.4
                        r = (0.017 if p["grain"] else 0.057) * (1 - u**2) * self.u(0.6, 1.2)
                        x, y, _ = axis(z)
                        tip = (x + r * cos(a), y + r * sin(a), z + 0.042)
                        batch.tube([(x, y, z), tip], [0.003, 0.0013], chaff, 4)
                        w = 0.009 if p["grain"] else 0.005
                        batch.ball(tip, (w, w, 0.019), chaff, 6, 4)
                        for side in (-1, 1):
                            d = self.u(0.035, 0.11)
                            batch.tube(
                                [
                                    tip,
                                    (
                                        tip[0] + d * 0.35 * cos(a + side),
                                        tip[1] + d * 0.35 * sin(a + side),
                                        z + 0.045 + d,
                                    ),
                                ],
                                [0.0017, 0.00022],
                                hair,
                                3,
                            )
            ob = batch.finish(self.root)
            self.hero.append(ob.name)
            ob.location = (
                0 if single else (i - 4) * 0.235 + self.u(-0.062, 0.062),
                self.u(-0.19, 0.24),
                0,
            )
            ob.scale = (1, 1, self.u(0.86, 1.1))
            ob.shape_key_add(name="Rest")
            # Interpolate between fixed arc lengths. Only three poses are needed per side.
            phase = i * 0.61
            for sign in (-1, 1):
                for j in (1, 2, 3):
                    key = ob.shape_key_add(name=f"Arc {sign * j:+d}")
                    coords = []
                    for xyz in batch.v:
                        coords.extend(bend_point(*xyz, sign * j * 0.34))
                    key.data.foreach_set("co", coords)
                    for f in samples(p):
                        pose = sign * wind_load(p, f, phase) * 1.1
                        key.value = max(0, 1 - abs(pose - j))
                        key.keyframe_insert(data_path="value", frame=f)
            self.animated.append(ob.name)
            if not single:
                for row in (1, 2):
                    distant = self.obj("Distant culm", ob.data, self.root)
                    distant.location = (self.u(-1.9, 1.9), row * 0.56 + self.u(0, 0.28), 0)
                    distant.scale = (1, 1, self.u(0.68, 1.02))
        self.camera(
            (0, -3.8, 0.75), (0, 0, 0.82 if p["plumes"] else 0.58), 43 if not single else 50, 8
        )

    def moving_drop(self, rig, surface, radius):
        """Maintain contact in local coordinates, then fly in the habitat frame."""
        from mathutils import Euler

        p = self.p
        bead = Batch(self, "Dewdrop")
        self.dew(bead, (0, 0, 0), radius)
        ob = bead.finish(self.root if p["rolling"] else rig)
        self.hero.append(ob.name)

        def contact(t):
            v = -0.14 if not p["fern"] else 0
            point = self.vec(surface(t, v))
            tangent = self.vec(surface(t + 0.001, v)) - point
            span = self.vec(surface(t, v + 0.001)) - point
            normal = tangent.cross(span).normalized()
            if normal.z < 0:
                normal.negate()
            if p["edge_drop"]:
                normal = self.vec((0.18, 0, -1)).normalized()
            return point + normal * (0.013 if p["fern"] else 0.003), normal

        if not p["rolling"]:
            pos, normal = contact(0.99 if p["edge_drop"] else 0.94 if p["tip"] else 0.55)
            ob.location = pos
            ob.rotation_euler = normal.to_track_quat("Z", "Y").to_euler()
            return
        end = drop_end(p)
        if p["dissolve"]:
            ob.shape_key_add(name="Sessile")
            sphere = ob.shape_key_add(name="Free drop")
            for vertex in sphere.data:
                v = vertex.co.copy()
                v.z -= radius * 0.38
                theta = math.acos(min(1, max(-1, v.z / radius))) * pi / 1.97
                v.z = 0
                vertex.co = (
                    radius
                    * 0.9
                    * (v.normalized() * sin(theta) + self.vec((0, 0, 0.42 + cos(theta))))
                )
            for f, value in ((end - 1, 0), (end + 1, 1)):
                sphere.value = value
                sphere.keyframe_insert(data_path="value", frame=f)
        frames = sorted({*samples(p, 3), *range(max(1, end - 6), min(97, end + 15))})
        focus = (0, 0, 0)
        for f in frames:
            t, dt = drop_phase(p, f)
            pos, n = contact(t)
            pivot, rot = self.blade_pose(min(end, f))
            matrix = Euler(rot).to_matrix()
            pos = matrix @ pos + self.vec(pivot)
            n = matrix @ n
            if dt:
                pos += self.vec((1.14 * dt, -0.2 * dt, -98.1 * (0.4 * dt) ** 2))
                if p["drip_water"] and self.contact is None and pos.z <= -0.92:
                    self.contact = (*pos.xy, f)
                    self.key(ob, "scale", f - 1, (1, 1, 1))
                    self.key(ob, "scale", f, (0, 0, 0))
            elif p["dissolve"]:
                neck = smooth((f - end + 5) / 5)
                self.key(ob, "scale", f, (1 - 0.11 * neck, 1 - 0.11 * neck, 1 + 0.25 * neck))
            if f == end + 1:
                self.key(ob, "scale", f, (1, 1, 1))
            self.key(ob, "location", f, pos)
            self.key(ob, "rotation_euler", f, n.to_track_quat("Z", "Y").to_euler())
            if dt < 0.25:
                focus = (pos.x, pos.y, pos.z + 0.06)
            self.path[f] = focus

    def blade_pose(self, f):
        from mathutils import Euler

        p = self.p
        if p["floating"]:
            return buoyancy(p, f)
        if p["falling"]:
            v = (f - 1) / 95
            return (0.24 * sin(7 * v), 0.15 * cos(8 * v), 0.53 - 1.12 * v), (
                0.39 * sin(10 * v),
                0.12 * cos(9 * v),
                v * (3.2 if p["turn"] else 1.2) - 0.63,
            )
        a = wind_load(p, f) * 0.082
        rot = (0.58 * a, a * 0.71, a * 0.91)
        pivot = self.vec((-1.24, 0.22, 0.32))
        return pivot - Euler(rot).to_matrix() @ pivot, rot

    def blade(self, rig):
        p = self.p
        grass = self.sub == "grass blade"
        maple = p["maple"]
        petal = self.sub == "petal"
        col = COLORS.get(p["color"], (0.83, 0.048, 0.12) if petal else (0.065, 0.265, 0.012))
        skin = self.mat("Cuticle", col, 0.35 if p["wet"] else 0.46, 15, 0.24, True, contrast=0.62)
        vein = self.mat("Leaf veins", mix(col, (0.69, 0.72, 0.2), 0.33), 0.46, 18, 0.13, True)
        fine = self.mat("Reticulation", tint(col, 1.36), 0.5, leaf=True)
        branch = self.mat("Petiole", (0.17, 0.23, 0.032), 0.53, 7)
        blade = Batch(self, "Folded lamina")
        veins = Batch(self, "Vascular network")

        def point(t, v):
            # v spans -1..1 across a section perpendicular to the midrib.
            w = 0.005 + (0.177 if grass else 0.658) * sin(pi * t) ** (0.72 if grass else 0.78) * (
                1.12 - 0.33 * t
            )
            if maple:
                # Deep sinuses and pointed palmate lobes.
                outline = (
                    (0, 0.01),
                    (0.09, 0.48),
                    (0.15, 0.42),
                    (0.235, 0.83),
                    (0.34, 0.49),
                    (0.51, 1.04),
                    (0.54, 0.87),
                    (0.6, 0.92),
                    (0.65, 0.39),
                    (0.78, 0.5),
                    (0.83, 0.31),
                    (1, 0.004),
                )
                for (a, wa), (b, wb) in pairwise(outline):
                    if t <= b:
                        w = wa + (wb - wa) * (t - a) / (b - a)
                        break
            elif p["oak"]:
                w *= 0.93 - 0.22 * cos(10 * pi * t + 0.34 * v)
            elif petal:
                w *= 0.62 + 1.14 * t
            w *= 1 + abs(v) ** 4 * (0.019 * sin(t * 265 + v * 3) + 0.035 * sin(t * 32 + v * 2))
            x = -1.24 + 2.52 * t + 0.16 * v * v * sin(pi * t)
            y = 0.22 - 0.44 * t + v * w + 0.08 * sin(t * tau)
            z = (
                0.32
                - 0.69 * t
                + 0.16 * sin(t * pi)
                + w * (0.36 * v * v - 0.19 * abs(v) + 0.055 * sin(10 * t + v) * v)
            )
            z += w * (0.04 * sin(t * 30 + v) * v**3 + 0.013 * sin(86 * t - 3 * abs(v)) * abs(v))
            if p["floating"]:
                z = 0.015 + 0.024 * (1 + cos(t * tau)) + 0.072 * w * v * v + 0.006 * sin(t * 32 + v)
            elif petal:
                z += 0.16 * w * v * v
            return self.vec((x, y, z))

        blade.grid(134, 40, lambda t, v: tuple(point(t, 2 * v - 1)), skin)
        veins.tube(
            [point(i / 80, 0) for i in range(81)],
            [0.023 - 0.021 * i / 80 for i in range(81)],
            vein,
            10,
        )
        if p["falling"] or p["floating"]:
            veins.tube([(-1.51, 0.26, point(0, 0).z + 0.036), point(0, 0)], [0.015, 0.024], branch)
        else:
            veins.tube(
                [(-2.2, 0.77, 0.43), (-1.64, 0.32, 0.41), point(0, 0)],
                [0.048, 0.038, 0.024],
                branch,
            )
        for sign in () if petal else (-1, 1):
            if grass:
                for i in range(1, 10):
                    veins.tube(
                        [point(t / 50, sign * i * 0.1) for t in range(51)], [0.0012] * 51, fine, 4
                    )
                continue
            for i in range(13):
                t = 0.035 + i * 0.069 + self.u(-0.013, 0.013)
                length = min(0.36 * (1 - t), 0.22)

                def path(q, fork=0, t=t, sign=sign, length=length):
                    return point(
                        min(0.999, t + length * (0.68 * q + 0.32 * q * q) + fork), sign * q
                    )

                veins.tube(
                    [path(j / 20) for j in range(21)],
                    [0.006 * (1 - j / 23) for j in range(21)],
                    vein,
                )
                for j in range(1, 7):
                    q = j * 0.125
                    for sense in (-1, 1):
                        veins.tube(
                            [path(q + k * 0.021, sense * k * 0.006) for k in range(7)],
                            [0.0017 * (1 - k / 8) for k in range(7)],
                            fine,
                            4,
                        )
        ob = blade.finish(rig)
        if not petal:
            veins.finish(rig)
        if p["attached"] and not p["floating"]:
            twig = Batch(self, "Supporting twig")
            wood = self.mat("Young bark", (0.104, 0.052, 0.018), 0.7, 7, 0.4)
            twig.tube(
                [
                    (-2.54, 1.26, -1.32),
                    (-2.2, 0.77, 0.43),
                    (-2.04, 0.65, 1.18),
                    (-2.21, 0.94, 1.94),
                ],
                [0.115, 0.091, 0.074, 0.048],
                wood,
                10,
            )
            twig.finish(rig)
        self.hero.append(ob.name)
        if p["wet"]:
            dust = Batch(self, "Mist beads")
            taken = []
            for _ in range(0 if p["lone_drop"] else 28 if p["singular"] else 165):
                t, v = self.u(0.03, 0.96), self.u(-0.93, 0.93)
                rad = 0.004 + self.r.random() ** 4 * (0.012 if p["singular"] else 0.041)
                loc = point(t, v)
                if abs(v) < (0.55 if grass else 0.21) or any(
                    (loc - q).length < rad + r + 0.009 for q, r in taken
                ):
                    continue
                taken.append((loc, rad))
                n = (point(t + 0.003, v) - loc).cross(point(t, v + 0.003) - loc)
                self.dew(dust, loc, rad, n)
            if dust.v:
                dust.finish(rig)
            self.moving_drop(rig, point, 0.087 if grass else 0.105)

    def fern(self, rig):
        frond = Batch(self, "Pinnate frond")
        p = self.p
        rachis = self.mat("Rachis", (0.26, 0.39, 0.029), 0.5, 6, 0.15, True)
        skin = [
            self.mat(
                f"Fern {i}",
                tint(COLORS.get(p["color"], (0.062, 0.24, 0.012)), k),
                0.39,
                13,
                0.24,
                True,
            )
            for i, k in enumerate([0.69, 0.97, 1.36])
        ]

        def mid(t):
            return self.vec(
                (-1.46 + 2.74 * t, 0.11 - 0.32 * t, 0.27 - 0.52 * t + 0.13 * sin(pi * t))
            )

        frond.tube(
            [mid(j / 52) for j in range(53)],
            [0.023 - 0.021 * j / 52 for j in range(53)],
            rachis,
            10,
        )
        for j in range(19):
            for sign in (-1, 1):
                t = 0.082 + j * 0.047 + 0.009 * sign
                width = (0.26 + 0.65 * sin(t * pi) ** 0.6) * (1 - 0.61 * t)
                base = mid(t)

                def pinna(u, v, base=base, width=width, sign=sign):
                    span = (
                        (2 * v - 1)
                        * 0.162
                        * width
                        * sin(pi * u) ** 0.54
                        * (1 + 0.119 * sin(65 * u))
                    )
                    return tuple(
                        base
                        + self.vec(
                            (
                                width * u * 0.49 + span,
                                sign * (u * width - 0.29 * span),
                                0.14 * sin(u * pi) + 0.37 * abs(span) + 0.022 * sin(u * 9),
                            )
                        )
                    )

                frond.grid(31, 6, pinna, self.r.choice(skin))
                frond.tube(
                    [pinna(j / 20, 0.5) for j in range(21)],
                    [0.007 - 0.006 * j / 20 for j in range(21)],
                    rachis,
                )
                if p["wet"] and not p["lone_drop"]:
                    self.dew(frond, pinna(0.53, 0.34), self.u(0.014, 0.048))
        self.hero.append(frond.finish(rig).name)
        if p["wet"]:
            self.moving_drop(rig, lambda t, v: mid(t) + self.vec((0, v, 0)), 0.069)

    def petals(self, rig):
        p, sub = self.p, self.sub
        col = COLORS.get(
            p["color"],
            {
                "crocus": (0.35, 0.064, 0.71),
                "cosmos": (0.89, 0.081, 0.35),
                "lily": (0.95, 0.89, 0.71),
                "rose": (0.65, 0.008, 0.029),
                "poppy": (0.95, 0.041, 0.008),
                "lotus": (1, 0.39, 0.54),
                "sunflower": (1, 0.49, 0.009),
                "tulip": (1, 0.069, 0.122),
                "lavender": (0.33, 0.08, 0.66),
            }.get(sub, (0.89, 0.83, 0.65)),
        )
        sun = sub == "sunflower"
        rose = sub == "rose"
        bud = sub in ("tulip", "crocus")
        lotus = sub == "lotus"
        poppy = sub == "poppy"
        layers, count, width, core = {
            "crocus": (2, 3, 0.28, 0.08),
            "lily": (2, 3, 0.25, 0.124),
            "cosmos": (1, 8, 0.234, 0.17),
            "rose": (6, 7, 0.38, 0.038),
            "lotus": (3, 9, 0.202, 0.16),
            "tulip": (2, 3, 0.39, 0.088),
            "poppy": (2, 4, 0.455, 0.18),
            "sunflower": (2, 27, 0.093, 0.39),
        }.get(sub, (2, 20, 0.088, 0.205))
        petals = [
            self.mat(f"Silk {i}", tint(col, 0.76 + 0.13 * i), 0.43, 10, 0.13, True, contrast=0.25)
            for i in range(4)
        ]
        base = self.mat("Corolla throat", mix(col, (0.69, 0.21, 0.007), 0.35), 0.52, 12, 0.1, True)
        pale = self.mat("Silk edge", mix(col, (1, 0.76, 0.5), 0.21), 0.55, leaf=True)
        ring = Batch(self, "Corolla")
        closed, folded_dew = [], []
        mist = Batch(self, "Petal dew")
        for layer in range(layers):
            k = layer / layers
            for i in range(count):
                angle = (i + 0.5 * layer) * tau / count + self.u(-0.045, 0.045)
                reach = (0.95 - core) * (1 - 0.49 * k) * self.u(0.9, 1.06)
                breadth = width * (1 - 0.72 * k) * self.u(0.8, 1.15)
                pitch = (1.58 if rose else 0.86) * k + self.u(-0.08, 0.08)
                if lotus:
                    pitch += 0.18
                if bud:
                    pitch = (0.78 if sub == "crocus" else 1.02) + k * 0.58
                wave, roll = self.u(0, 6.28), self.u(-0.14, 0.14)
                radial = self.vec((cos(angle), sin(angle), 0))
                cross = self.vec((-sin(angle), cos(angle), 0))

                def petal(
                    t,
                    v,
                    fold=False,
                    k=k,
                    layer=layer,
                    radial=radial,
                    cross=cross,
                    wave=wave,
                    roll=roll,
                    pitch=pitch,
                    breadth=breadth,
                    reach=reach,
                ):
                    w = sin(pi * t) ** (
                        0.28 if rose or poppy or bud else 0.75 if lotus or sun else 0.44
                    )
                    w *= (0.56 + 0.78 * t) * breadth
                    phi = 1.23 + 0.44 * k if fold else pitch
                    arc = sin(t * pi) * (0.15 if rose or bud or fold else 0.035)
                    d = core * (0.74 - 0.48 * k) + reach * t * cos(phi) + arc
                    if fold or bud:
                        d -= 0.12 * t**4
                    smooth = 0.032 if poppy else 0.008
                    crimp = smooth * sin(16 * v + wave + t * 3) * t**2
                    height = reach * t * sin(phi) + 0.052 * layer + roll * v * t
                    height += (
                        w
                        * (0.45 * v * v + 0.058 * cos(11 * v + 3 * t) + 0.028 * sin(24 * v + wave))
                        + crimp
                    )
                    height -= (0.17 if rose else 0.08) * t**4
                    height += 0.055 * sin(pi * t + wave) * t
                    if sub == "lily":
                        height += 0.26 * sin(pi * t) - 0.17 * t**3
                    if rose:
                        height += 0.14 * t - 0.12 * v * v * t
                    vec = radial * (
                        d - w * v * v * (0.35 if rose or bud or fold else 0.042)
                    ) + cross * (w * v + 0.038 * t * t)
                    vec.z = height
                    return tuple(vec)

                mat = self.r.choice(petals)
                n = 26 if count < 10 else 12
                for u in range(21):
                    for j in range(n + 1):
                        v = 2 * j / n - 1
                        ring.v.append(petal(u / 20, v))
                        if p["bloom"]:
                            closed.append(petal(u / 20, v, True))
                        if j and u:
                            a = len(ring.v) - 1
                            ring.face(
                                (a - n - 2, a - 1, a, a - n - 1),
                                base if u < 5 else pale if u == 20 and rose else mat,
                            )
                if p["wet"]:
                    for _ in range(4):
                        t, v = self.u(0.35, 0.84), self.u(-0.66, 0.66)
                        start = len(mist.v)
                        self.dew(mist, petal(t, v), self.u(0.005, 0.034))
                        if p["bloom"]:
                            delta = self.vec(petal(t, v, True)) - self.vec(petal(t, v))
                            folded_dew.extend(tuple(self.vec(pt) + delta) for pt in mist.v[start:])
        ob = ring.finish(rig)
        self.hero.append(ob.name)
        if p["bloom"]:
            timing = (
                (1, float(not p["closing"])),
                (p["event"] if p["timed"] else 96, float(p["closing"])),
            )
            ob.shape_key_add(name="Open")
            key = ob.shape_key_add(name="Folded")
            for item, xyz in zip(key.data, closed, strict=True):
                item.co = xyz
            for f, value in timing:
                key.value = value
                key.keyframe_insert(data_path="value", frame=f)
            self.animated.append(ob.name)
        if mist.v:
            beads = mist.finish(rig)
            if p["bloom"]:
                beads.shape_key_add(name="Open")
                key = beads.shape_key_add(name="Folded")
                for item, xyz in zip(key.data, folded_dew, strict=True):
                    item.co = xyz
                for f, value in timing:
                    key.value = value
                    key.keyframe_insert(data_path="value", frame=f)
                self.animated.append(beads.name)
        if rose:
            return
        heart = Batch(self, "Disc florets")
        dark = (0.054, 0.012, 0.003) if sun or poppy else (0.8, 0.24, 0.008)
        mats = [
            self.mat(f"Pollen {i}", c)
            for i, c in enumerate([dark, tint(dark, 0.52), tint(dark, 1.6), (1, 0.57, 0.021)])
        ]
        heart.ball((0, 0, 0.046), (core, core, 0.115), mats[0], 32)
        total = 910 if sun else 330
        for i in range(total):
            a, r = 2.399963 * i, sqrt(i / total)
            x, y = core * r * cos(a), core * r * sin(a)
            z = 0.046 + 0.12 * sqrt(1 - r * r) + self.u(0, 0.02)
            radius = core / sqrt(total) * self.u(0.7, 1.16)
            mat = self.r.choice(mats[:3] if sun or poppy else mats)
            if r > 0.88:
                mat = self.r.choice(mats[2:])
            heart.ball((x, y, z), (radius, radius, 0.022), mat, 6, 4)
            if r > 0.89:
                heart.tube(
                    [(x, y, z), (1.08 * x, 1.08 * y, z + 0.062)], [0.0028, 0.003], mats[2], 4
                )
                heart.ball((1.08 * x, 1.08 * y, z + 0.062), (0.006, 0.008, 0.01), mats[3], 6)
        if sub in ("lily", "crocus"):
            for j in range(6):
                angle = tau * j / 6
                tip = (0.15 * cos(angle), 0.15 * sin(angle), 0.49 + 0.03 * cos(3 * angle))
                heart.tube([(0, 0, 0.08), tip], [0.014, 0.008], mats[3], 7)
                heart.ball(tip, (0.023, 0.025, 0.067), mats[1], 10)
        heart.finish(rig)

    def mushroom(self, rig):
        p = self.p
        stem = self.mat("Stipe", (0.68, 0.51, 0.28), 0.58, 9, 0.28)
        cap = self.mat(
            "Pileus", COLORS.get(p["color"], (0.58, 0.058, 0.012)), 0.34, 4, 0.28, contrast=0.67
        )
        gold = self.mat("Gills", (0.68, 0.36, 0.15), 0.58, 10, 0.24, True)
        white = self.mat("Scales", (0.89, 0.75, 0.55), 0.66, 20, 0.36)
        shroom = Batch(self, "Fruit body")
        shroom.grid(
            25,
            44,
            lambda t, v: (
                (0.12 + 0.056 * cos(t * 5) + 0.013 * sin(v * 106)) * cos(v * tau)
                + 0.073 * sin(t * pi),
                (0.12 + 0.054 * cos(t * 5)) * sin(v * tau),
                -1.12 + 1.19 * t,
            ),
            stem,
            True,
        )

        def surface(t, v):
            radius = 0.826 * t * (1 + 0.028 * sin(7 * v) + 0.025 * sin(4 * v))
            return (
                radius * cos(v),
                radius * sin(v),
                0.51 - 0.56 * t**2.4 + 0.033 * t * sin(5 * v) + 0.047 * t * cos(3 * v),
            )

        shroom.grid(36, 112, lambda t, v: surface(t, tau * v), cap, True)
        for i in range(142):
            a = i * tau / 142
            x, y, z = surface(1, a)
            shroom.tube(
                [(0.093 * cos(a), 0.093 * sin(a), -0.135), (0.56 * x, 0.56 * y, 0.013), (x, y, z)],
                [0.016, 0.019, 0.007],
                gold,
                5,
            )
        for _ in range(149):
            t, a = self.u(0.08, 0.98), self.u(0, tau)
            loc = surface(t, a)
            r = self.u(0.009, 0.035)
            shroom.ball(loc, (r, r * 0.83, r * 0.57), white, 7, 4)
            if p["wet"] and self.r.random() < 0.33:
                self.dew(shroom, surface(t, a + 0.42), r)
        ob = shroom.finish(rig)
        self.hero.append(ob.name)

    def sprig(self, batch, start, end, w, mat):
        x, y, z = start
        a, b, c = end

        def point(t, v):
            span = w * (v * 2 - 1) * sin(pi * t) ** 0.76
            return (
                x + (a - x) * t - (b - y) * span,
                y + (b - y) * t + (a - x) * span,
                z + (c - z) * t + w * 0.5 * sin(pi * t) + 0.23 * abs(span),
            )

        batch.grid(9, 4, point, mat)

    def pad(self, rig):
        pad = Batch(self, "Notched lamina")
        col = COLORS.get(self.p["color"], (0.052, 0.23, 0.038))
        skin = self.mat("Pad wax", col, 0.29, 8, 0.16, True)
        vein = self.mat("Pad ribs", mix(col, (0.71, 0.79, 0.26), 0.25), 0.47, leaf=True)

        def point(u, v):
            angle = -1.39 + 5.93 * v
            r = u * (1 + 0.021 * sin(7 * angle) + 0.009 * cos(19 * angle))
            return (
                1.12 * r * cos(angle),
                0.91 * r * sin(angle),
                0.016 + 0.064 * u**5 + 0.021 * u * sin(6 * angle),
            )

        pad.grid(26, 104, point, skin)
        for i in range(21):
            pad.tube(
                [point(j / 24, i / 20) for j in range(25)],
                [0.009 - 0.007 * j / 24 for j in range(25)],
                vein,
            )
        if self.p["wet"]:
            for _ in range(38):
                self.dew(pad, point(self.u(0.22, 0.9), self.r.random()), self.u(0.016, 0.058))
        self.hero.append(pad.finish(rig).name)

    def flora(self):
        p, sub = self.p, self.sub
        if p["stand"]:
            self.stand()
            return
        blade = sub in ("leaf", "grass blade", "petal", "lily pad")
        stem = self.mat("Reed", (0.13, 0.25, 0.011), 0.49, 12, 0.26, True)
        greens = [
            self.mat(f"Undergrowth {i}", c, 0.5, 7, 0.2, True)
            for i, c in enumerate(
                [(0.12, 0.24, 0.023), (0.027, 0.12, 0.016), (0.18, 0.34, 0.04), (0.38, 0.47, 0.041)]
            )
        ]
        rig = self.obj("Plant • breeze", None, self.root)
        if blade:
            if sub == "lily pad":
                self.pad(rig)
            elif p["fern"]:
                self.fern(rig)
            else:
                self.blade(rig)
            for f in sorted(set(samples(p)) | set(self.path)):
                pos, rot = self.blade_pose(f)
                self.key(rig, "location", f, pos)
                self.key(rig, "rotation_euler", f, rot)
                if not p["rolling"] or sub == "lily pad":
                    self.path[f] = pos
            narrow = sub == "grass blade"
            if p["floating"]:
                self.pond(0)
                self.camera((0, -3.4, 5.21), (0, 0, 0), 46 if p["motion"] != "track" else 51, 11)
            elif p["drip_water"]:
                self.pond(-0.92)
                self.camera((0, -5.2, 2.15), (0.22, 0, -0.27), 49, 11)
            elif p["falling"]:
                self.camera((0, -5.4, 3.3), (0, 0, 0), 48, 8)
            else:
                focal = 76 if narrow and not p["dissolve"] else 59 if not p["dissolve"] else 53
                self.camera(
                    (0, -4.7, 3.1),
                    (0.1, 0, 0 if p["dissolve"] else 0.114),
                    focal,
                    8 if p["rolling"] else 5.8,
                )
        elif sub == "mushroom":
            self.mushroom(rig)
            self.camera((0.56, -4.8, 0.41), (0, 0, -0.15), 65, 6.5)
        elif sub == "moss":
            self.camera((0, -3, 1), (0, 0, -0.77), 75, 6)
        else:
            if sub == "lotus":
                for f in samples(p):
                    pos, rot = buoyancy(p, f)
                    self.path[f] = pos
                    self.key(rig, "location", f, pos)
                    self.key(rig, "rotation_euler", f, (rot[0] + 0.135, rot[1], rot[2]))
            else:
                tilt = 0.15 if p["top"] else 0.48 if sub in ("tulip", "crocus", "rose") else 0.91
                self.sway(rig, 0.118, (tilt, 0.12, -0.12))
            if sub == "lavender":
                spike = Batch(self, "Lavender spike")
                floret = [
                    self.mat(
                        f"Violet {i}", tint(COLORS.get(p["color"], COLORS["purple"]), k), leaf=True
                    )
                    for i, k in enumerate([0.54, 0.91, 1.44])
                ]
                spike.tube([(0, 0, -0.74), (0, 0, 0.73)], [0.034, 0.014], stem)
                for j in range(124):
                    z = 0.7 - (j // 8) * 0.081
                    r = 0.091 + 0.068 * sin(j / 124 * pi)
                    a = j * 2.4
                    spike.ball(
                        (r * cos(a), r * sin(a), z + self.u(-0.021, 0.021)),
                        (0.062, 0.069, 0.091),
                        self.r.choice(floret),
                    )
                self.hero.append(spike.finish(rig).name)
                self.sway(rig, 0.039, (0.17, 0.18, 0.01))
            else:
                self.petals(rig)
            stalk = Batch(self, "Stem and bracts")
            stalk.tube(
                [(0, 0, 0), (0.05, 0.12, -0.41), (0.22, 0.06, -1.25), (0.16, 0.19, -2.4)],
                [0.068, 0.046, 0.049, 0.056],
                stem,
                14,
            )
            for sign, h in ((-1, -0.68), (1, -0.91), (-1, -1.23)):
                self.sprig(
                    stalk,
                    (0.13, 0.1, h),
                    (0.98 * sign, 0.32, h + 0.17),
                    0.25,
                    greens[1 if sign < 0 else 0],
                )
            support = stalk.finish(rig if sub == "lotus" else self.root)
            if sub != "lotus":
                # A quadratic displacement lets the base stay rooted and the tip carry the bloom.
                support.shape_key_add(name="Relaxed")
                bend = support.shape_key_add(name="Wind load")
                bend.slider_min = -1
                for v in bend.data:
                    v.co.x += 0.4 * max(0, 1 + v.co.z / 2.4) ** 2
                for frame in samples(p):
                    bend.value = wind_load(p, frame) / 2.5
                    bend.keyframe_insert(data_path="value", frame=frame)
                    self.key(rig, "location", frame, (0.4 * bend.value, 0, 0))
                self.animated.append(support.name)
            if sub == "lotus":
                self.camera((0, -3.3, 4.45), (0, 0, 0.095), 48, 8)
            else:
                self.camera((0.18, -4.63, 2.13), (0, 0, 0.095), 47 if p["top"] else 51, 5.6)
        if sub in ("mushroom", "moss"):
            earth = Batch(self, "Forest floor")
            earth.grid(
                36,
                36,
                lambda t, v: (9 * t - 4.5, 9 * v - 3, -1.05 + 0.076 * sin(21 * t) * cos(29 * v)),
                self.mat("Humus", (0.089, 0.034, 0.008), 0.85, 6, 0.62),
            )
            for _ in range(2800):
                x, y = self.u(-2.7, 2.7), self.u(-1.7, 2.6)
                r = self.u(0.03, 0.165)
                z = -1 + 0.073 * sin(6 * x) * cos(6 * y)
                earth.ball((x, y, z), (r, r, r * 0.9), self.r.choice(greens), 6, 4)
                for j in range(5):
                    a, b = x + self.u(-r, r), y + self.u(-r, r)
                    h = self.u(0.06, 0.235)
                    earth.tube(
                        [(a, b, z), (a + 0.022, b, z + h)], [0.012, 0.002], self.r.choice(greens), 4
                    )
                    if p["wet"] and j == 0 and self.r.random() < 0.15:
                        self.dew(earth, (a + 0.022, b, z + h), 0.016)
            ob = earth.finish(self.root)
            if sub == "moss":
                self.hero.append(ob.name)
                self.sway(ob, 0.006)
        if sub == "lotus":
            self.pond(-0.22)
        if not (p["floating"] or p["drip_water"] or p["low"]):
            self.backdrop(greens)

    def backdrop(self, greens):
        p = self.p
        # A bank of foliage behind the focus plane with real gaps to the sky.
        bark = self.mat("Coppice", (0.046, 0.021, 0.008), 0.7, 4)
        bg = Batch(self, "Coppice")
        for _ in range(26):
            x, y = self.u(-16, 16), self.u(6, 22)
            bg.tube([(x, y, -24), (x + self.u(-2, 2), y, 12)], [self.u(0.28, 0.94), 0.21], bark, 8)
        for _ in range(1750):
            x, y, z = self.u(-12, 12), self.u(3, 16), self.u(-18, 5)
            r = self.u(0.16, 1.08)
            bg.ball((x, y, z), (r * 1.46, r, r * 0.72), self.r.choice(greens[:3]), 6, 4)
        bg.finish(self.root)
        for i in range(4):
            bed = Batch(self, f"Sedges {i:02d}")
            for _ in range(57):
                x, y = self.u(-4, 4), self.u(2.8 if self.sub == "lotus" else 1.42, 5)
                z = self.u(-3.2, -0.61)
                top = (x + self.u(-1, 1), y + self.u(-0.54, 0.3), z + self.u(0.7, 2.43))
                self.sprig(bed, (x, y, z), top, self.u(0.085, 0.26), self.r.choice(greens))
                if (p["wildflowers"] or self.sub == "lavender") and self.r.random() < 0.25:
                    distant = self.mat(
                        "Distant flowers", COLORS.get(p["color"], (0.96, 0.49, 0.071)), leaf=True
                    )
                    for j in range(7):
                        angle = tau * j / 7
                        bed.ball(
                            (
                                top[0] + 0.086 * cos(angle),
                                top[1] + 0.086 * sin(angle),
                                top[2] + 0.042 * sin(angle),
                            ),
                            (0.081, 0.088, 0.052),
                            distant,
                            7,
                            4,
                        )
                if p["wet"]:
                    self.dew(bed, top, 0.044)
            self.sway(bed.finish(self.root), 0.026, phase=i)

    def animate_mesh(self, ob, frames, coordinates):
        ob.shape_key_add(name="Rest")
        for i, f in enumerate(frames):
            key = ob.shape_key_add(name=f"Phase {f:02d}")
            key.data.foreach_set("co", coordinates(f))
            for j in range(max(0, i - 1), min(len(frames), i + 2)):
                key.value = float(i == j)
                key.keyframe_insert(data_path="value", frame=frames[j])
        self.animated.append(ob.name)

    def water(self, level, size):
        p = self.p
        sea = self.sub == "ocean"
        river = self.sub == "river"
        rings = self.sub == "ripples"
        water = Batch(self, "Water surface")
        col = (0.016, 0.098, 0.113) if not river else (0.025, 0.109, 0.085)
        if p["water_color"]:
            col = tint(COLORS[p["water_color"]], 0.46)
        if p["dark"]:
            col = tint(col, 0.054)
        elif p["macro"]:
            col = tint(col, 0.32)
        mirror = p["calm"] or p["reflected"] or p["macro"]
        mat = self.mat(
            "Water • surface", col, 0.036 if mirror else 0.105, 0, glass=0.03 if p["dark"] else 0.13
        )
        bs = mat.node_tree.nodes["Principled BSDF"]
        bs.inputs["Coat Weight"].default_value = 0.87 if mirror else 0.56
        bs.inputs["Coat IOR"].default_value = 1.333
        bs.inputs["Coat Roughness"].default_value = 0.026 if mirror else 0.061
        if sea or river:
            tex = self.node(mat.node_tree, "TexNoise", -800, 60)
            tex.inputs["Scale"].default_value = 190
            tex.inputs["Detail"].default_value = 4
            bump = self.node(mat.node_tree, "Bump", -480, 0)
            bump.inputs["Strength"].default_value = 0.22
            bump.inputs["Distance"].default_value = 0.018 if river else 0.076
            mat.node_tree.links.new(tex.outputs[0], bump.inputs["Height"])
            mat.node_tree.links.new(bump.outputs[0], bs.inputs["Normal"])

        def coord(t, v):
            x, y = 2 * t - 1, 2 * v - 1
            if rings:
                return x * (1.65 + size * x * x), y * (1.65 + size * y * y), level
            return size * x * (0.24 + 0.76 * x * x), size * y * (0.24 + 0.76 * y * y), level

        n = 192 if sea or rings or self.contact or p["nearby"] else 144 if p["macro"] else 124
        water.grid(n, n, coord, mat)
        ob = water.finish(self.root)
        self.hero.append(ob.name)
        if sea:
            far = Batch(self, "Ocean to horizon")
            far.grid(2, 2, lambda u, v: (1600 * (u - 0.5), 790 * v - 0.5, -0.42), mat)
            far.finish(self.root)
        amplitude = (
            0.007 if p["macro"] else 0.021 if river else 0.19 if sea else 0.0014 if rings else 0.012
        )
        amplitude *= 0.24 if p["calm"] else 1.65 if p["rough"] else 1
        frequency = 0.94 if sea else 6.5 if river else 3.76
        sources = [(0, 0, p["event"] if p["impact"] else -9)]
        if p["rain"] and rings:
            sources.extend(
                (self.u(-1.8, 1.8), self.u(-0.88, 2.1), self.u(-24, 94)) for _ in range(9)
            )

        impact_xy = impact_position(p) if p["nearby"] else None

        def shape(f):
            time = f / 24
            out = []
            for x, y, z in water.v:
                if p["macro"]:
                    h = z + surface_height(p, x, y, f, impact_xy)
                    if self.contact:
                        a, b, start = self.contact
                        h += ripple_height(math.hypot(x - a, y - b), (f - start) / 24, 1.16)
                    out.extend((x, y, h))
                    continue
                yy = frequency * y + time * (2.86 if river else 1.35)
                xx = frequency * x
                w = sin(yy + 0.28 * xx + 0.5 * sin(xx)) + 0.4 * cos(2.34 * yy - 0.84 * xx - time)
                w += 0.22 * sin(3.52 * yy + 1.3 * xx + time) + 0.16 * cos(2.1 * xx + 5.43 * yy)
                h = z + amplitude * w
                if rings:
                    for a, b, start in sources:
                        dt = (f - start) / 24
                        if dt < 0:
                            continue
                        d = math.hypot(x - a, y - b)
                        if d > dt * 0.59 + 0.56:
                            continue
                        h += ripple_height(d, dt)
                out.extend((x, y, h))
            return out

        frames = [*range(1, 96, 4 if rings else 10), 96]
        if p["macro"]:
            frames = samples(p, 4 if self.contact or p["nearby"] else 6)
            if self.contact:
                impact = self.contact[2]
                frames = sorted({*frames, *range(impact - 1, min(97, impact + 6))})
        if p["impact"]:
            impact = p["event"]
            frames = sorted(set(frames).union(range(max(1, impact - 1), min(97, impact + 6))))
        self.animate_mesh(ob, frames, shape)
        if p["impact"]:
            a, b = impact_position(p) if p["nearby"] else (0, 0)
            fall = Batch(self, "Raindrop")
            dropmat = self.mat("Rain glass", (0.96, 1, 1), 0.025, glass=1)
            fall.ball((0, 0, 0), (0.043, 0.043, 0.055), dropmat, 24)
            ob = fall.finish(self.root)
            self.hero.append(ob.name)
            f = p["event"]
            gravity = 12.5 if p["macro"] else 4.905
            for t in range(1, f + 2):
                self.key(ob, "location", t, (a, b, level + 0.026 + gravity * ((f - t) / 24) ** 2))
            self.key(ob, "scale", f, (1, 1, 1))
            self.key(ob, "scale", f + 1, (0, 0, 0))
            for j in range(10):
                angle = tau * j / 10
                bead = self.obj("Secondary bead", ob.data, self.root)
                v = self.u(0.5, 1.1)
                for i in range(9):
                    dt = i / 24
                    self.key(
                        bead,
                        "location",
                        f + i,
                        (
                            a + (0.046 + v * dt) * cos(angle),
                            b + (0.046 + v * dt) * sin(angle),
                            level + 1.2 * v * dt - gravity * dt * dt,
                        ),
                    )
                    self.key(bead, "scale", f + i, (0.17 if 0 < dt < 1.2 * v / gravity else 0,) * 3)

    def reflected_bank(self, level):
        """Geometry above the pool contributes only through glossy rays."""
        p = self.p
        pale = p["pale"]
        bark = self.mat(
            "Reflected bark", (0.67, 0.71, 0.73) if pale else (0.044, 0.033, 0.024), 0.74, 1.9, 0.22
        )
        if pale:
            bs = bark.node_tree.nodes["Principled BSDF"]
            bs.inputs["Emission Color"].default_value = (0.76, 0.84, 1, 1)
            bs.inputs["Emission Strength"].default_value = 1.38
        batch = Batch(self, "Overhanging woodland")
        # Inclined trunks run along the reflected field of view, with a forked canopy.
        for j in range(13):
            x = (j - 6) * 1.17 + self.u(-0.34, 0.34)
            w = self.u(0.084, 0.32)
            slope = self.u(-0.18, 0.18)
            start = (x, -5.5, level + 2.9)
            mid = (x + slope * 5, 0.4, level + 3.7)
            top = (x + slope * 12, 8, level + 5.8)
            batch.tube([start, mid, top], [w * 1.32, w, 0.4 * w], bark, 9)
            for k in range(4):
                org = mix(mid, top, k / 5)
                side = (-1) ** k
                batch.tube(
                    [
                        org,
                        (org[0] + 0.62 * side, org[1] + 0.7, org[2] + 0.18),
                        (org[0] + side, org[1] + 1.65, org[2] + 0.43),
                    ],
                    [w * 0.34, w * 0.17, 0.014],
                    bark,
                )
        ob = batch.finish(self.root)
        ob.visible_camera = ob.visible_diffuse = ob.visible_shadow = ob.visible_transmission = False

    def pond(self, level):
        self.water(level, 9)
        if self.p["trunks"] or (self.p["reflected"] and not self.p["clear"]):
            self.reflected_bank(level)
        if self.sub != "lotus":
            return
        pad = [
            self.mat(f"Lily pad {i}", c, 0.31, 7, 0.16, True)
            for i, c in enumerate([(0.053, 0.19, 0.026), (0.16, 0.29, 0.019), (0.021, 0.11, 0.039)])
        ]
        for group in range(3):
            batch = Batch(self, "Floating pads")
            for _ in range(23):
                x, y = self.u(-5, 5), self.u(-1.9, 6)
                radius = self.u(0.28, 1.01)
                if math.hypot(x, y) < radius + 0.65:
                    continue
                phase = self.u(0, tau)

                def shape(u, v, x=x, y=y, r=radius, a=phase):
                    theta = a + v * 6.03
                    d = r * u * (1 + 0.021 * sin(8 * theta))
                    return (
                        x + d * cos(theta),
                        y + d * sin(theta),
                        level + 0.03 + 0.05 * u * u + 0.021 * u * sin(6 * theta),
                    )

                batch.grid(9, 44, shape, self.r.choice(pad))
                for j in range(5):
                    self.dew(batch, shape(self.u(0.15, 0.9), self.r.random()), self.u(0.008, 0.034))
            pads = batch.finish(self.root)
            for f in samples(self.p, 8):
                self.key(pads, "location", f, (0, 0, surface_height(self.p, group, 1, f)))

    def weather(self):
        p = self.p
        snow = p["snowing"]
        macro = p["macro"]
        mat = self.mat(
            "Snowflakes" if snow else "Rain streaks",
            (0.81, 0.88, 0.93),
            0.36,
            glass=0 if snow else 0.35,
        )
        for k in range(3):
            batch = Batch(self, "Precipitation")
            for _ in range(630):
                x, y, z = self.u(-8, 8), self.u(-2 if macro else -6, 12), self.u(-4, 16)
                if snow:
                    r = self.u(0.013, 0.037)
                    batch.ball((x, y, z), (r, r, r * 0.58), mat, 6)
                else:
                    batch.tube(
                        [(x, y, z), (x + 0.019, y, z - self.u(0.12, 0.32))],
                        [0.0022, 0.0041],
                        mat,
                        4,
                    )
            ob = batch.finish(self.root)
            for f in (1, 25, 49, 73, 96):
                t = (f - 1) / 24
                self.key(
                    ob,
                    "location",
                    f,
                    (
                        (sin(t * 2 + k) * 0.38 if snow else 0.22 * t),
                        0,
                        -t * ((0.71 if snow else 2.98) + 0.19 * k),
                    ),
                )

    def haze(self):
        """Distance-dependent aerial perspective on opaque landscape materials."""
        p = self.p
        start, end = (3, 29) if p["fog"] else (6, 73) if self.sub == "forest" else (19, 250)
        color = (
            (0.04, 0.064, 0.098)
            if p["night"]
            else (0.56, 0.38, 0.265)
            if p["warm"]
            else (0.57, 0.72, 0.89)
        )
        for mat in self.mats.values():
            if mat.name == "Celestial light":
                continue
            nt = mat.node_tree
            out = nt.nodes.get("Material Output")
            source = out.inputs[0].links[0].from_socket
            link = nt.links.new
            camera = self.node(nt, "CameraData", -330, -520)
            factor = self.node(nt, "MapRange", -89, -520)
            factor.inputs[1].default_value = start
            factor.inputs[2].default_value = end
            factor.inputs[4].default_value = 0.94
            factor.clamp = True
            link(camera.outputs["View Distance"], factor.inputs[0])
            radiance = self.node(nt, "Emission", 175, -285)
            radiance.inputs[0].default_value = (*color, 1)
            comb = self.node(nt, "MixShader", 420, 85)
            link(factor.outputs[0], comb.inputs[0])
            link(source, comb.inputs[1])
            link(radiance.outputs[0], comb.inputs[2])
            out.location.x = 655
            link(comb.outputs[0], out.inputs[0])

    def mountains(self):
        from mathutils.noise import fractal

        p = self.p
        for layer in range(3):
            slope = Batch(self, f"Ridgeline {layer + 1}")
            stone = self.mat("Granite", (0.093, 0.099, 0.106), 0.76, 0.66, 0.62, contrast=0.8)
            forest = self.mat("High forest", (0.028, 0.072, 0.042), 0.8, 1.3, 0.47)
            snow = self.mat("Cornices", (0.77, 0.83, 0.88), 0.78, 1, 0.37)
            mountain = p["mountain"] or self.sub == "mountains"
            scale = [37, 66, 114][layer]
            height = ([0.135, 0.226, 0.273] if mountain else [0.12, 0.155, 0.18])[layer]

            def point(t, v, scale=scale, height=height, layer=layer):
                u = (t - 0.5) * 2.65
                x = u * scale
                y = scale * (0.71 + 0.75 * v)
                line = 0.41 + 0.072 * sin(u * 11 + layer)
                value = max(0, 1 - abs(v - line) * 2.46)
                crown = 0.76 + 0.29 * sin(u * 7 + layer * 8) + 0.15 * cos(u * 19 + layer)
                if p["sun"] or p["warm"]:
                    crown *= 1 - 0.93 * exp(-(((u - 0.36) / 0.22) ** 2))
                q = fractal((u * 4.7, v * 4.9, 2.37 * layer), 0.86, 2.16, 6)
                h = value * crown * (1 + 0.52 * q) * scale * height - 1.36
                return (x, y, h)

            slope.grid(300, 106, point, stone)
            slope.materials.extend([forest, snow])
            line = scale * height * (0.46 if p["snow"] else 0.77)
            for j, ids in enumerate(slope.f):
                coords = [slope.v[n][2] for n in ids]
                h = sum(coords) * 0.25
                grade = (max(coords) - min(coords)) / scale * 126
                if (mountain or p["snow"]) and h > line * (0.64 + 0.37 * grade) + self.u(
                    -0.57, 0.57
                ):
                    slope.index[j] = 2
                elif h < scale * height * 0.49 and grade < 0.95:
                    slope.index[j] = 1
            ob = slope.finish(self.root)
            if mountain or self.sub == "mountains":
                self.hero.append(ob.name)

    def tree_mesh(self, pine, detailed, variant):
        p = self.p
        tree = Batch(self, "Spruce" if pine else "Canopy")
        trunk = self.mat("Fissured bark", (0.096, 0.044, 0.019), 0.83, 4.2, 0.68, contrast=0.87)
        wood = self.mat("Twigs", (0.064, 0.032, 0.011), 0.7)
        colors = [
            (0.011, 0.052, 0.024),
            (0.016, 0.092, 0.054),
            (0.044, 0.11, 0.033),
            (0.079, 0.16, 0.055),
        ]
        if p["autumn"]:
            colors = [
                (0.69, 0.089, 0.009),
                (0.28, 0.031, 0.004),
                (0.89, 0.32, 0.018),
                (0.62, 0.47, 0.019),
            ]
        elif not pine:
            colors = [
                (0.056, 0.14, 0.017),
                (0.21, 0.36, 0.024),
                (0.092, 0.27, 0.027),
                (0.04, 0.12, 0.008),
            ]
        if p["snow"]:
            colors[2:] = [(0.6, 0.7, 0.79), (0.86, 0.89, 0.91)]
        leaves = [
            self.mat(f"Needles {int(pine)} {i}", c, 0.68, leaf=True) for i, c in enumerate(colors)
        ]
        if pine:
            tree.tube([(0, 0, -0.5), (0, 0, 3.4), (0.025, 0, 7.6)], [0.156, 0.104, 0.012], trunk, 9)
            count = 156 if detailed else 121
            for i in range(count):
                t = i / count
                z = 0.71 + 6.86 * t
                a = i * 2.4 + self.u(-0.36, 0.36)
                r = (0.13 + 1.66 * (1 - t) ** 0.84) * self.u(0.67, 1.2)
                drift = self.u(-0.36, 0.28)
                tip = (r * cos(a), r * sin(a), z + drift)
                tree.tube(
                    [(0, 0, z), (0.49 * tip[0], 0.49 * tip[1], z + drift * 0.57 - 0.12), tip],
                    [0.036, 0.023, 0.006],
                    wood,
                    4,
                )
                for j in range(21 if detailed else 13):
                    f = self.u(0.12, 1)
                    radius = r * f
                    x, y, h = radius * cos(a), radius * sin(a), z + drift * f - 0.125 * sin(f * pi)
                    angle = a + self.u(-1.16, 1.16)
                    width = self.u(0.31, 0.64) * (1 - 0.63 * t)
                    base = len(tree.v)
                    for k in range(6):
                        q = k / 5
                        span = width * q
                        for sign in (-1, 1):
                            w = sign * width * (1 - q) * self.u(0.27, 0.69)
                            tree.v.append(
                                (
                                    x + span * cos(angle) - w * sin(angle),
                                    y + span * sin(angle) + w * cos(angle),
                                    h - span * 0.65 + self.u(-0.14, 0.11) * (1 - t) + 0.18 * q * q,
                                )
                            )
                        if k:
                            n = base + 2 * k
                            tree.face((n - 2, n, n + 1, n - 1), self.r.choice(leaves))
        else:
            vec = self.vec
            tree.tube(
                [
                    (0, 0, -0.42),
                    (0.17, -0.076, 0.86),
                    (0.094, 0.03, 1.74),
                    (0.27, 0, 2.68),
                    (0.14, 0, 4.4),
                ],
                [0.46, 0.31, 0.25, 0.18, 0.045],
                trunk,
                14,
            )

            def branch(start, axis, length, thick, depth):
                mid = start + axis * length * 0.49 + vec((0.14, -0.08, -0.086))
                end = start + axis * length
                tree.tube(
                    [start, mid, end],
                    [thick, 0.68 * thick, 0.41 * thick],
                    trunk if depth > 1 else wood,
                    7 if depth > 1 else 4,
                )
                if depth:
                    for j in range(3):
                        a = j * 2.1 + self.u(-0.76, 0.76) + end.x * 3
                        d = axis * 0.51 + vec((cos(a), sin(a), self.u(-0.5, 1.07)))
                        branch(
                            end,
                            d.normalized(),
                            length * self.u(0.51, 0.78),
                            thick * 0.51,
                            depth - 1,
                        )
                    return
                mat = self.r.choice(leaves)
                for j in range(81 if detailed else 42):
                    a = self.u(0, tau)
                    r = self.u(0.1, 0.68)
                    v = vec((cos(a) * r, sin(a) * r, self.u(-0.29, 0.38)))
                    pos = end + v
                    b = self.u(0, tau)
                    size = self.u(0.061, 0.14) if detailed else self.u(0.12, 0.22)
                    direction = vec((cos(b), sin(b), self.u(-0.96, 0.5))) * size
                    normal = vec((-sin(b), cos(b), self.u(-0.5, 0.5))) * size * 0.57
                    k = len(tree.v)
                    tree.v.extend(
                        [
                            tuple(pos - direction),
                            tuple(pos - normal),
                            tuple(pos + direction),
                            tuple(pos + normal),
                        ]
                    )
                    tree.face((k, k + 1, k + 2, k + 3), mat if j % 4 else self.r.choice(leaves))

            for j in range(14 if detailed else 10):
                a = j * 2.4
                h = self.u(1.34, 3.66)
                d = vec((cos(a), sin(a), self.u(0.5, 1.3))).normalized()
                branch(vec((0.16, 0, h)), d, self.u(1.48, 2.33), 0.154, 3 if detailed else 2)
        ob = tree.finish(self.root, False)
        ob.name += f" • {variant:02d}"
        return ob

    def ground(self, water):
        from mathutils.noise import noise

        p, sub = self.p, self.sub
        river = sub == "river"
        forest = sub == "forest"
        pond = sub == "ripples"

        def height(x, y):
            q = noise((x * 0.21, y * 0.23, 1.0))
            w = noise((x * 0.71, y * 0.84, 0.5))
            rough = q * 0.45 + 0.116 * w + 0.029 * sin(x * 5 + y * 4)
            if water:
                center = 1.46 * sin(0.33 * y) + 0.088 * y if river else 0.97 * sin(0.33 * y)
                width = (
                    1.95 + 0.44 * sin(0.75 * y)
                    if river
                    else 2.57
                    if pond
                    else 4.38 + min(10, max(y + 4, 0) * 0.68)
                )
                bank = min(abs(x - center) - width, 3.9)
                return 0.33 * max(bank, (y - (6 if pond else 26)) * 0.83, -2) + rough
            return (
                rough
                + 0.044 * max(0, y) * sin(0.31 * x + 0.14 * y)
                + 0.34 * cos(0.71 * x + y * 0.18)
            )

        ground = self.mat(
            "Banks",
            (0.64, 0.75, 0.83)
            if p["snow"]
            else (0.113, 0.124, 0.024)
            if not forest
            else (0.086, 0.056, 0.023),
            0.84,
            1.66,
            0.61,
            contrast=0.81,
        )
        field = Batch(self, "Rolling ground")
        field.grid(
            161,
            201,
            lambda u, v: (58 * u - 29, 49 * v - 10, height(58 * u - 29, 49 * v - 10)),
            ground,
        )
        land = field.finish(self.root)
        if sub in ("meadow", "mountains"):
            self.hero.append(land.name)
        rocks = self.rocks()
        for i in range(266 if water else 103):
            y = self.u(-7, 19)
            x = self.u(-10, 10)
            z = height(x, y)
            if water and (z < -0.46 or z > 0.68):
                continue
            if not water and abs(x) < 1.2 and y < 2:
                continue
            obj = self.instance(self.r.choice(rocks), (x, y, z - 0.064), self.u(0.11, 0.66) ** 1.16)
            if i % 12 == 0:
                obj.scale *= 2.14
        if sub == "lake" and not p["aerial"]:
            for x, y, s in [
                (-1.97, -2.26, 0.53),
                (-2.21, -1.66, 0.84),
                (-1.51, -2.21, 0.27),
                (-2.03, -1.24, 0.41),
                (2.16, -1.92, 0.42),
                (2.48, -1.74, 0.48),
            ]:
                self.instance(self.r.choice(rocks), (x, y, -0.18 * s), s)
        for ob in rocks:
            self.bpy.data.objects.remove(ob, do_unlink=True)
        if water or forest or p["tree"] or sub == "tree" or sub == "mountains":
            pine = p["pine"] or (not p["autumn"] and sub not in ("tree", "forest"))
            if sub == "tree":
                hero = self.tree_mesh(pine, True, 0)
                hero.location = (-1.22, 3, height(-1.22, 3))
                self.hero.append(hero.name)
                self.sway(hero, 0.011)
            group = [self.tree_mesh(pine, False, i + 1) for i in range(3)]
            quota = 218 if forest else 151 if water else 51
            for i in range(quota):
                x, y = self.u(-24, 24), self.u(-6 if forest else 1, 34)
                z = height(x, y)
                if water and (z < 0.16 or (p["warm"] and abs(x - 0.31 * (y + 6)) < 3.1)):
                    continue
                if not water and (y < (5 if forest else 12) and abs(x) < (2.05 if forest else 9)):
                    continue
                s = (
                    self.u(0.68, 1.72)
                    if forest
                    else self.u(0.43, 1.06)
                    if water
                    else self.u(0.31, 0.76)
                )
                ob = self.instance(self.r.choice(group), (x, y, z), s)
                if y < 10 and abs(x) < 12:
                    self.sway(ob, 0.009, tuple(ob.rotation_euler), i * 0.74)
                if forest and len(self.hero) < 5:
                    self.hero.append(ob.name)
            if sub == "lake":
                for x, y in [(-4.58, -2.68), (5.73, -1.46), (-6.75, 1.16), (-6.22, -0.29)]:
                    self.instance(self.r.choice(group), (x, y, height(x, y)), self.u(0.61, 0.98))
            if forest:
                for x, y in [(-3.54, -2), (3.78, -0.59), (-1.82, 3), (1.64, 6)]:
                    ob = self.instance(
                        self.r.choice(group), (x, y, height(x, y)), self.u(1.14, 1.74)
                    )
                    self.hero.append(ob.name)
            for ob in group:
                self.bpy.data.objects.remove(ob, do_unlink=True)
        self.grasses(height, water)

    def instance(self, template, pos, scale):
        ob = self.obj(template.name, template.data, self.root)
        ob.scale = (scale, scale, scale * self.u(0.86, 1.23))
        ob.location = pos
        ob.rotation_euler.z = self.u(0, tau)
        return ob

    def rocks(self):
        import bmesh
        from mathutils.noise import noise

        obs = []
        for j in range(6):
            mesh = self.bpy.data.meshes.new(f"Weathered stone {j}")
            bm = bmesh.new()
            bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1)
            for v in bm.verts:
                n = noise(v.co * 2.3)
                v.co *= 1 + n * 0.24
                v.co.x *= 1.33
                v.co.z = max(-0.54, min(0.7, v.co.z)) + 0.14 * v.co.y + n * 0.14
            bm.to_mesh(mesh)
            bm.free()
            col = self.r.choice(
                [
                    (0.15, 0.138, 0.122),
                    (0.071, 0.058, 0.054),
                    (0.18, 0.168, 0.15),
                    (0.092, 0.109, 0.11),
                ]
            )
            mat = self.mat(f"Schist {j}", col, 0.56, 4.6, 0.67, contrast=0.84)
            mesh.materials.append(mat)
            mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
            obs.append(self.obj("River stone", mesh, self.root))
        return obs

    def grasses(self, height, water):
        p = self.p
        meadow = self.sub == "meadow"
        straw = [(0.31, 0.18, 0.017), (0.52, 0.36, 0.051), (0.24, 0.13, 0.021), (0.53, 0.45, 0.16)]
        green = [
            (0.176, 0.29, 0.012),
            (0.29, 0.36, 0.041),
            (0.076, 0.179, 0.017),
            (0.029, 0.103, 0.011),
        ]
        hues = straw if p["autumn"] or p["straw"] else green
        if p["color"] and p["grass"] and not p["wildflowers"]:
            hues = [tint(COLORS[p["color"]], k) for k in (0.61, 0.8, 0.97, 1.08)]
        grass = [self.mat(f"Grass {i}", c, 0.57, leaf=True) for i, c in enumerate(hues)]
        flower = [
            self.mat(f"Meadow flowers {i}", c, 0.5, leaf=True)
            for i, c in enumerate(
                [(0.93, 0.72, 0.49), (0.56, 0.04, 0.019), (0.47, 0.086, 0.38), (0.89, 0.49, 0.01)]
            )
        ]
        if p["color"] and p["wildflowers"]:
            flower = [self.mat("Field color", COLORS[p["color"]], 0.5, leaf=True)]
        variety = p["variety"]
        if not p["color"] and variety != "flower":
            hue = {
                "sunflower": "yellow",
                "daisy": "white",
                "poppy": "red",
                "rose": "red",
                "lavender": "purple",
                "tulip": "pink",
            }.get(variety, "white")
            flower = [self.mat("Cultivar", COLORS[hue], 0.5, leaf=True)]
        center = self.mat(
            "Pollen",
            (0.067, 0.018, 0.004) if variety in ("sunflower", "poppy") else (0.73, 0.27, 0.009),
            0.61,
        )
        for j in range(5):
            batch = Batch(self, f"Wind in grass {j:02d}")
            tips = []
            for i in range(2280 if meadow else 1290):
                x, y = self.u(-12, 12), self.u(-8, 18)
                z = height(x, y)
                if water and z < -0.029:
                    continue
                if p["snow"] and self.r.random() < 0.82:
                    continue
                root = (x, y, z - 0.068)
                h = self.u(0.18, 0.61) if meadow or water else self.u(0.12, 0.36)
                if meadow and p["tall"]:
                    h *= 1.83
                near = y < 6
                mat = self.r.choice(grass)
                for _ in range(8 if near else 5):
                    a = self.u(0, tau)
                    r = self.u(0.06, 0.34)
                    width = self.u(0.017, 0.041) if near else 0.066
                    span = h * self.u(0.61, 1.41)
                    dx, dy = cos(a) * r, sin(a) * r
                    vx, vy = width * sin(a), -width * cos(a)
                    k = len(batch.v)
                    batch.v.extend(
                        [
                            root,
                            (x + vx, y + vy, z - 0.067),
                            (x + 0.41 * dx + vx, y + 0.41 * dy + vy, z + span * 0.43),
                            (x + 0.41 * dx, y + 0.41 * dy, z + span * 0.43),
                            (x + dx + 0.061, y + dy, z + span),
                        ]
                    )
                    batch.face((k, k + 1, k + 2, k + 3), mat)
                    batch.face((k + 3, k + 2, k + 4), mat)
                    tips.extend([0, 0, 0.23 * span, 0.23 * span, span])
                if p["wildflowers"] and self.r.random() < 0.32:
                    before = len(batch.v)
                    petals = self.r.choice(flower)
                    x1, y1, z1 = x + 0.084, y, z + h + 0.095
                    batch.tube([root, (x1, y1, z1)], [0.013, 0.006], mat, 4)
                    size = self.u(0.091, 0.172) if variety == "sunflower" else self.u(0.046, 0.114)
                    batch.ball((x1, y1, z1), (size * 0.52, size * 0.51, size * 0.41), center, 6, 4)
                    for a in range(6):
                        k = len(batch.v)
                        for b, d in [(a, 0), (a - 0.41, 1), (a, 1.29), (a + 0.41, 1)]:
                            batch.v.append(
                                (
                                    x1 + size * d * cos(b),
                                    y1 + size * d * sin(b),
                                    z1 + 0.02 * d + 0.51 * size * d * sin(b),
                                )
                            )
                        batch.face((k, k + 1, k + 2, k + 3), petals)
                    tips.extend([0] * 4 + [h] * (len(batch.v) - before - 4))
            if not batch.v:
                continue
            ob = batch.finish(self.root, False)
            if meadow:
                self.hero.append(ob.name)
            ob.shape_key_add(name="Upright")
            key = ob.shape_key_add(name="Breeze")
            key.slider_min = -1
            coords = []
            for (x, y, z), span in zip(batch.v, tips, strict=True):
                d = span * (0.27 + 0.13 * sin(x + y)) * p["wind"]
                coords.extend((x + d, y + d * 0.12, z - abs(d) * 0.13))
            key.data.foreach_set("co", coords)
            for f in samples(p, 5 if p["gust"] else 8):
                key.value = wind_load(p, f, j * 0.86) / max(1, p["wind"])
                key.keyframe_insert(data_path="value", frame=f)
            self.animated.append(ob.name)

    def autumn_leaves(self):
        for j in range(42):
            batch = Batch(self, "Leaf litter")
            mat = self.mat(
                f"Fallen {j % 3}",
                [(0.59, 0.15, 0.003), (0.74, 0.29, 0.015), (0.36, 0.035, 0.012)][j % 3],
                leaf=True,
            )
            batch.grid(
                8,
                4,
                lambda u, v: (
                    0.22 * u,
                    (v - 0.5) * 0.131 * sin(pi * u) ** 0.69,
                    0.036 * sin(pi * u) + 0.028 * abs(v - 0.5),
                ),
                mat,
            )
            ob = batch.finish(self.root)
            x, y, z = self.u(-5, 5), self.u(-3.6, 7), self.u(1, 6)
            for f in range(1, 101, 6):
                t = (f - 1) / 24
                self.key(
                    ob,
                    "location",
                    f,
                    (x + 0.41 * t + 0.49 * sin(t * 3 + j), y + 0.3 * cos(t * 3 + j), z - 1.1 * t),
                )
                self.key(ob, "rotation_euler", f, (j + 4 * t, 1.2 * sin(j + 3 * t), 2 * t + j))

    def landscape(self):
        p, sub = self.p, self.sub
        water = sub in ("lake", "river", "ripples", "ocean")
        if sub != "ocean":
            if sub != "ripples" or p["mountain"]:
                self.mountains()
            self.ground(water)
        if water:
            self.water(0, 5 if sub == "ripples" else 67 if sub == "ocean" else 35)
        if sub == "ripples":
            self.camera((0, -2.69, 1.12), (0, 0, 0.043), 56, 8)
        elif sub == "tree":
            self.camera((0.43, -12, 1.68), (0, 3, 3.37), 34, 8)
        elif sub == "forest":
            self.camera((0.44, -6, 1.38), (0.24, 4, 1.69), 28, 5.6)
        elif sub == "meadow":
            self.camera((0, -6, 0.94), (0, 2, 1.04), 34, 4.5)
        elif sub == "river":
            self.camera((-0.94, -6.1, 1.25), (0, 3, 0.72), 30, 6.3)
        elif sub == "ocean":
            self.camera((0, -6, 1.79), (0, 5, 1.16), 32, 8)
        else:
            self.camera((0, -6, 1.49), (0, 6, 1.84), 30, 8)
        if p["leaf_fall"] and sub in ("forest", "tree", "meadow"):
            self.autumn_leaves()
        self.haze()

    def run(self):
        if self.p["macro"]:
            self.flora()
        else:
            self.landscape()
        if self.p["rain"] or self.p["snowing"]:
            self.weather()
        self.sc.frame_set(1)
        return {
            "hero": self.hero,
            "animated": self.animated,
            "external": self.external,
            "subject": self.sub,
            "objects": len(self.sc.objects),
            "units": "metres",
        }


def build(spec: dict, asset: str, resources: str) -> dict:
    return Studio(spec, asset, resources).run()
