"""Independent, local seven-frame camera translation fixtures. See docs/MOTION_CASES.md."""

import argparse
import json
import math
import random
from pathlib import Path
from statistics import mean

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps

W, H = 384, 216
FRAMES = range(1, 8)
# Overscan in the coordinate system of the intended middle frame.
MX, MY = 104, 64
WIDTH, HEIGHT = W + 2 * MX, H + 2 * MY

# Zenith, horizon, cloud highlights, foreground shadow.
LIGHT = [
    ("#29567b", "#ffc784", "#ffebc0", "#142937"),
    ("#255985", "#e2f4ee", "#ffffff", "#143844"),
    ("#383760", "#ff9674", "#ffd2ba", "#201c36"),
    ("#598091", "#fae9c9", "#fff9e6", "#213539"),
    ("#182c56", "#ec9b96", "#f8d7bf", "#141934"),
    ("#18678a", "#ffde9d", "#ffefc6", "#153444"),
]


def _noise(rng, size, scale):
    small = tuple(max(1, n // s) for n, s in zip(size, scale))
    pixels = rng.randbytes(math.prod(small))
    return Image.frombytes("L", small, pixels).resize(size, Image.BICUBIC)


def _landscape(rng, light, terrain, shore):
    """Paint a fixed, oversized plate. All texture lives in world space."""
    high, low, white, ink = light
    size = (WIDTH, shore)
    ramp = Image.linear_gradient("L").resize(size)
    sky = ImageOps.colorize(ramp, high, low)
    cloud = _noise(rng, size, (68, 22))
    for scale, weight in [((23, 9), 0.32), ((8, 4), 0.21), ((3, 2), 0.10)]:
        cloud = Image.blend(cloud, _noise(rng, size, scale), weight)
    sky.paste(white, (0, 0, *size), cloud.point(lambda v: max(0, (v - 126) * 3)))
    sun = MX + rng.choice([rng.randint(42, 119), rng.randint(265, 342)])
    sy = MY + rng.randint(25, 66)
    glow = (
        Image.radial_gradient("L")
        .resize((240, 240))
        .point(lambda v: round(170 * (1 - v / 255) ** 4))
    )
    sky.paste(low, (sun - 120, sy - 120, sun + 120, sy + 120), glow)
    disk = Image.new("L", size)
    r = rng.randint(8, 16)
    ImageDraw.Draw(disk).ellipse((sun - r, sy - r, sun + r, sy + r), 255)

    # Hazy ridgelines. Nested 1-D noise adds small, nonrepeating rock faces.
    reliefs = (92, 52, 19) if terrain == "ridge" else (51, 32, 14)
    for depth, relief in enumerate(reliefs):
        peaks = _noise(rng, (WIDTH, 1), (rng.randint(54, 80), 1))
        for scale, weight in [(22, 0.25), (9, 0.14), (3, 0.07), (1, 0.04)]:
            peaks = Image.blend(peaks, _noise(rng, (WIDTH, 1), (scale, 1)), weight)
        y0 = shore - (2 - depth) * (10 if terrain != "city" else 3)
        ridge = [y0 - round(relief * v / 255) for v in peaks.tobytes()]
        mask = Image.new("L", size)
        face = ImageDraw.Draw(mask)
        opacity = (96, 161, 232)[depth]
        face.polygon([(0, shore), *enumerate(ridge), (WIDTH, shore)], opacity)
        if terrain == "ridge" and depth < 2:
            # Break the sunward slopes into tapering facets.
            for x in range(8, WIDTH - 8, 4):
                side = 7 if x < sun else -7
                if ridge[x + side] > ridge[x]:
                    face.polygon(
                        [(x, ridge[x]), (x + side, ridge[x + side]), (x + 2 * side, y0)],
                        opacity - rng.randint(10, 38),
                    )
        if terrain == "forest" and depth > 0:
            for x in range(0, WIDTH, 3):
                h = rng.randint(6, 15 * depth)
                tip = ridge[x] - h
                for k in range(4, h + 1, 3):
                    face.polygon([(x, tip), (x - k // 5, tip + k), (x + k // 5, tip + k)], opacity)
        sky.paste(ink, (0, 0, *size), mask)
        disk.paste(0, (0, 0, *size), mask.point(lambda v: 255 if v else 0))
    sky.paste("#fffbe1", (0, 0, *size), disk)

    if terrain == "city":
        draw = ImageDraw.Draw(sky, "RGBA")
        for _ in range(85):
            x, w = rng.randrange(WIDTH), rng.randint(7, 25)
            y = shore - rng.randint(13, 66)
            draw.rectangle((x, y, x + w, shore), ink)
            draw.rectangle((x, y, x + 3, shore), (245, 189, 152, 54))
            draw.line((x + 5, y, x + 5, y - rng.randrange(12)), ink)
            for wy in range(y + 3, shore, 5):
                for wx in range(x + 3, x + w - 1, 4):
                    if rng.random() < 0.27:
                        draw.line((wx, wy, wx + 1, wy), (255, 216, 153, rng.randint(60, 215)))

    # Reflected scenery broken into narrow ripples, fading into deeper water.
    water_h = HEIGHT - shore
    water = Image.new("RGB", (WIDTH, water_h))
    reflected = sky.filter(ImageFilter.GaussianBlur(1.3)).resize((WIDTH + 32, shore))
    for y in range(water_h):
        row = shore - 1 - max(0, round(y * 0.92 + rng.uniform(-4, 4)))
        start = 16 + rng.randint(-3 - y // 14, 3 + y // 14)
        water.paste(reflected.crop((start, row, start + WIDTH, row + 1)), (0, y))
    tint = Image.linear_gradient("L").resize(water.size).point(lambda v: round(38 + v * 0.46))
    water.paste(ink, (0, 0, *water.size), tint)
    draw = ImageDraw.Draw(water, "RGBA")
    for _ in range(3600):
        x, y = rng.randrange(WIDTH), rng.randrange(water_h)
        glint = abs(x - sun) < rng.uniform(3, 10 + y / 3)
        color = (255, 237, 185, 164) if glint else (205, 228, 237, rng.randrange(64))
        draw.line((x, y, x + rng.randint(1, 3 + y // 10), y), color)
    plate = Image.new("RGB", (WIDTH, HEIGHT))
    plate.paste(sky)
    plate.paste(water, (0, shore))
    grain = _noise(rng, plate.size, (1, 1))
    return Image.blend(plate, grain.convert("RGB"), 0.045)


def _subject(rng, balloon):
    """A tight antialiased cutout, including visible rigging."""
    fabric = rng.choice(["#cb3925", "#e3861a", "#158085", "#264975", "#96324c"])
    cream, ink = "#fff1cc", "#201e27"
    sprite = Image.new("RGBA", (300, 252))
    draw = ImageDraw.Draw(sprite)
    if balloon:
        # Tapered gores follow the curvature of the envelope.
        for x in (128, 172):
            draw.line((x, 183, 150 + (x - 150) // 2, 223), ink, 3)
        draw.rectangle((137, 218, 163, 238), "#6b3d28")
        draw.rectangle((137, 218, 147, 234), "#bc7840")
        draw.line((134, 218, 166, 218), ink, 5)
        for y in range(1, 196):
            radius = 86 * math.sqrt(1 - ((y - 88) / 88) ** 2) if y < 128 else 77 - (y - 128)
            for i in range(9):
                a, b = [math.cos(math.pi * k / 9) for k in (i, i + 1)]
                base = cream if (i % 3 == 1) ^ (86 < y < 117) else fabric
                shade = 0.73 + 0.28 * a + 0.15 * math.sin(y / 55)
                rgb = tuple(min(255, int(c * shade)) for c in ImageColor.getrgb(base))
                draw.line((150 + a * radius, y, 150 + b * radius, y), rgb)
                draw.point((150 + a * radius, y), ink)
    else:
        # Sloop, mainsail and jib with battens, deckhouse and rail.
        draw.line((18, 212, 135, 9, 285, 209), ink, 2)
        draw.line((135, 8, 135, 214), ink, 5)
        draw.polygon([(136, 9), (173, 16), (136, 24)], fabric)
        draw.polygon([(129, 27), (122, 188), (28, 197)], cream)
        draw.polygon([(143, 39), (247, 184), (143, 181)], fabric)
        for y in range(60, 181, 24):
            draw.line((128, y, 128 - (y - 29) * 0.57, y + 4), "#d8c8ac", 2)
            draw.line((144, y, 142 + (y - 40) * 0.70, y + 1), cream, 11 if y == 132 else 1)
        draw.line((137, 183, 252, 187), ink, 4)
        draw.polygon([(78, 213), (97, 194), (182, 194), (207, 213)], "#eee1c4")
        for x in range(105, 180, 20):
            draw.rectangle((x, 198, x + 13, 206), "#293644")
        draw.polygon([(12, 206), (146, 211), (290, 202), (269, 231), (48, 236)], ink)
        draw.line((23, 214, 150, 219, 281, 211), fabric, 6)
        draw.line((12, 206, 146, 211, 290, 202), cream, 4)
        draw.line((32, 235, 121, 238, 285, 231), "#ceddde", 3)
    width = rng.randint(77, 100)
    sprite = sprite.resize((width, round(width * 0.84)), Image.BOX)
    if rng.randrange(2):
        sprite = ImageOps.mirror(sprite)
    return sprite.crop(sprite.getchannel("A").getbbox())


def _trials(rng):
    # Draw from the same pan speeds for clean and disturbed scenes.
    def pan(diagonal=False):
        return rng.choice((-4, -3, 3, 4)), rng.choice((-2, -1, 1, 2)) if diagonal else 0

    # (pan per frame, foreground speed, displacement, duration)
    locked = (0, 0)
    sign = rng.choice((-1, 1))
    plans = [
        (locked, 0, (48, 0), 1),
        (locked, 0, (-48, 0), 1),
        (pan(), 0, (rng.randint(55, 63), 0), 1),
        (pan(diagonal=True), 0, (-rng.randint(64, 76), 0), 1),
        (pan(diagonal=True), 0, (0, sign * rng.randint(26, 34)), 1),
        (locked, 0, (0, -sign * rng.randint(35, 43)), 2),
        (locked, 0, (-rng.randint(50, 62), 0), 2),
        (pan(), 0, (rng.randint(63, 76), 0), 2),
        (locked, 0, locked, 0),
        (pan(), 0, locked, 0),
        (pan(diagonal=True), 0, locked, 0),
        (locked, rng.choice((-17, 17)), locked, 0),
    ]
    rng.shuffle(plans)
    for step, speed, (dx, dy), duration in plans:
        start = rng.randint(2, 7 - duration)
        affected = list(range(start, start + duration))
        x, y = rng.randint(-60, 60), rng.randint(-24, 24)
        intended = [[x + (f - 4) * step[0], y + (f - 4) * step[1]] for f in FRAMES]
        observed = [
            [u + dx, v + dy] if f in affected else [u, v] for f, (u, v) in zip(FRAMES, intended)
        ]
        yield speed, {"frames": affected, "intended": intended, "observed": observed}


def _render(folder, rng, style, speed, truth):
    light, terrain, balloon = style
    shore = MY + rng.randint(114, 132)
    plate = _landscape(rng, light, terrain, shore)
    sprite = _subject(rng, balloon)
    if balloon:
        bottom = MY + rng.randint(51, 62) + sprite.height
    else:
        bottom = shore + rng.randint(14, 28)
    left = MX + rng.randint(157, 227) - sprite.width // 2
    top = bottom - sprite.height
    # The plate's origin is relative to the intended midpoint. Positive camera
    # offsets move every world point right/down, so the crop moves left/up.
    mid_x, mid_y = truth["intended"][3]
    track = []
    for f, (x, y) in zip(FRAMES, truth["observed"]):
        u, v = MX + mid_x - x, MY + mid_y - y
        image = plate.crop((u, v, u + W, v + H))
        sx, sy = left - u + speed * (f - 4), top - v
        image.paste(sprite, (sx, sy), sprite)
        image.save(folder / f"frame_{f:04d}.png")
        bounds = [sx / W, sy / H, (sx + sprite.width) / W, (sy + sprite.height) / H]
        track.append({"frame": f, "bbox": bounds, "camera": [x, y]})
    (folder / "track.json").write_text(json.dumps(track, indent=2) + "\n", encoding="utf-8")


def generate(out: Path, seed: int) -> None:
    """Write one batch without merging with existing inputs or overwriting a key."""
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    key = out / "truth.json"
    if key.exists() or key.is_symlink():
        raise FileExistsError(key)
    inputs = out / "inputs"
    inputs.mkdir(parents=True)

    # Separate streams keep scenery, IDs and render costs independent of fault assignment.
    ids = random.Random(f"ids/{seed}")
    art = random.Random(f"art/{seed}")
    lights = LIGHT * 2
    art.shuffle(lights)
    styles = [
        (lights.pop(), terrain, balloon)
        for terrain in ("city", "forest", "ridge")
        for balloon in (False, True)
        for _ in range(2)
    ]
    art.shuffle(styles)
    cases = {}
    for style, (speed, truth) in zip(styles, _trials(random.Random(f"motion/{seed}")), strict=True):
        name = ids.randbytes(16).hex()
        folder = inputs / name
        folder.mkdir()
        _render(folder, art, style, speed, truth)
        cases[name] = truth
    with key.open("x", encoding="utf-8") as stream:
        key.chmod(0o600)
        json.dump({"version": 1, "cases": cases}, stream, indent=2)
        stream.write("\n")


def _prediction(row):
    if type(row) is not dict or row.keys() != {"frames", "repair"}:
        raise ValueError("each prediction needs exactly frames and repair")
    frames, edits = row["frames"], row["repair"]
    if type(frames) is not list or any(type(f) is not int or f not in FRAMES for f in frames):
        raise ValueError("flags must be integer frame numbers 1..7")
    if len(set(frames)) != len(frames):
        raise ValueError("duplicate flag")
    if type(edits) is not dict or edits.keys() - {str(f) for f in FRAMES}:
        raise ValueError("repair keys must be strings '1' through '7'")
    for xy in edits.values():
        if type(xy) is not list or len(xy) != 2 or any(type(c) not in (int, float) for c in xy):
            raise ValueError("each replacement must be a numeric [x, y]")
        try:
            finite = math.isfinite(math.hypot(*xy))
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError("replacement magnitude must be finite")
    return set(frames), edits


def score(out: Path, predictions: dict) -> dict:
    """Score JSON data against the original private key, without running a candidate."""
    key = json.loads((out / "truth.json").read_text(encoding="utf-8"))
    cases = key["cases"]
    if key["version"] != 1 or len(cases) != 12:
        raise ValueError("expected a complete v1 motion batch")
    if type(predictions) is not dict or predictions.keys() - cases.keys():
        raise ValueError("predictions must be keyed by known trial IDs")

    results = {}
    affected_errors, initial_errors, all_errors = [], [], []
    for name, truth in cases.items():
        flagged, edits = _prediction(predictions.get(name, {"frames": [], "repair": {}}))
        affected = set(truth["frames"])
        errors, collateral = {}, []
        for f, original, target in zip(FRAMES, truth["observed"], truth["intended"], strict=True):
            replacement = edits.get(str(f), original)
            error = math.dist(replacement, target)
            errors[str(f)] = error
            all_errors.append(error)
            if f in affected:
                initial_errors.append(math.dist(original, target))
                affected_errors.append(error)
            elif replacement != original:
                collateral.append(f)

        fixed = all(errors[str(f)] <= 1.0 for f in affected)
        results[name] = {
            "clean": not affected,
            "exact_localization": flagged == affected,
            "missed_frames": sorted(affected - flagged),
            "false_positive_frames": sorted(flagged - affected),
            "collateral_edits": collateral,
            "error_px": errors,
            "repair_success": (fixed and not collateral) if affected else None,
        }

    rows = list(results.values())
    clean = [r for r in rows if r["clean"]]
    bad = [r for r in rows if not r["clean"]]
    aggregate = {
        "cases": len(rows),
        "submitted_cases": len(predictions),
        "bad_cases": len(bad),
        "clean_cases": len(clean),
        "exact_localizations": sum(r["exact_localization"] for r in rows),
        "exact_bad_localizations": sum(r["exact_localization"] for r in bad),
        "affected_frames": len(affected_errors),
        "missed_frames": sum(len(r["missed_frames"]) for r in rows),
        "false_positive_frames": sum(len(r["false_positive_frames"]) for r in rows),
        "clean_false_positive_cases": sum(bool(r["false_positive_frames"]) for r in clean),
        "clean_false_positive_frames": sum(len(r["false_positive_frames"]) for r in clean),
        "collateral_edits": sum(len(r["collateral_edits"]) for r in rows),
        "clean_cases_edited": sum(bool(r["collateral_edits"]) for r in clean),
        "initial_mean_affected_error_px": mean(initial_errors),
        "mean_affected_error_px": mean(affected_errors),
        "max_affected_error_px": max(affected_errors),
        "mean_error_px": mean(all_errors),
        "successful_repairs": sum(r["repair_success"] for r in bad),
    }
    return {"cases": results, "aggregate": aggregate}


def _unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON key")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("generate", help="create a fresh batch and private truth file")
    create.add_argument("out", type=Path)
    create.add_argument("--seed", required=True, type=int)
    evaluate = commands.add_parser("score", help="read predictions as JSON and print scores")
    evaluate.add_argument("out", type=Path)
    evaluate.add_argument("predictions", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            generate(args.out, args.seed)
        else:
            data = json.loads(
                args.predictions.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
            )
            print(json.dumps(score(args.out, data), indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
