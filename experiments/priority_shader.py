"""Equal-primary Fusion replay. The diagnostic reports actual intersector calls."""

import math
import struct

from PIL import Image, ImageChops

from . import lumen4_shader
from .lathe_schema import require
from .quota_record import SIZE

COLS, ROWS = 120, 68
COUNT = COLS * ROWS
FULL = COUNT - COLS
ARMS = ("uniform", "priority", "inverted")
LOOP = b"for(uint s=0;s<spec.z;s++) {"


SPLITS = {
    "10/2": (2, 10),
    "8/3": (3, 8),
    "7/3": (3, 7),
    "6/3": (3, 6),
    "5/3": (3, 5),
    "6/2": (2, 6),
    "5/2": (2, 5),
}


def allocate(risk, split="10/2"):
    """Take opposite ends of one stable order, separately for each tile area."""
    require(len(risk) == COUNT and all(map(math.isfinite, risk)), "Invalid detector output")
    require(split in SPLITS, "Unknown sample split")
    base, boost = SPLITS[split]
    high, low = bytearray([base]) * COUNT, bytearray([base]) * COUNT
    for group in (range(FULL), range(FULL, COUNT)):
        order = sorted(group, key=risk.__getitem__, reverse=True)
        k, rem = divmod(len(order) * (4 - base), boost - base)
        require(rem == 0 and k > 0, "Cannot split tile area")
        for i in order[:k]:
            high[i] = boost
        for i in order[-k:]:
            low[i] = boost
    return dict(zip(ARMS, (bytes([4]) * COUNT, bytes(high), bytes(low)), strict=True))


def words(mask):
    require(len(mask) == COUNT and tuple(sorted(set(mask))) in SPLITS.values(), "Invalid spp")
    boost = max(mask)
    for part in (mask[:FULL], mask[FULL:]):
        require(sum(part) == 4 * len(part), "Wrong stratum budget")
    return [
        sum((value == boost) << bit for bit, value in enumerate(mask[i : i + 32]))
        for i in range(0, COUNT, 32)
    ]


def pose_key(camera):
    # alloy_run.pack writes the camera first, as little-endian float32.
    return struct.unpack("<I", struct.pack("<f", camera[0]))[0]


def lookup(poses):
    """Embed six one-bit planes in 6120 bytes. Relay sends no frame ordinal."""
    require(len(poses) == len({key for key, _ in poses}) == 6, "Ambiguous camera")
    cases, table = [], []
    levels = {tuple(sorted(set(m))) for _, m in poses}
    require(
        len(levels) == 1 and next(iter(levels)) in SPLITS.values(), "Mixed or invalid spp levels"
    )
    base, boost = next(iter(levels))
    for key, mask in poses:
        cases.append(f"        case {key}u: base={len(table)}u; break;")
        table.extend(f"{v}u" for v in words(mask))
    rows = [",".join(table[i : i + 12]) for i in range(0, len(table), 12)]
    return (
        (
            "constant uint priorityBits[1530]={\n" + ",\n".join(rows) + "\n};\n"
            "inline uint prioritySamples(uint cameraX, uint2 pixel) {\n"
            "    uint base;\n"
            "    switch(cameraX) {\n"
            + "\n".join(cases)
            + """
        default: return 0u;
    }
    uint tile=(pixel.y>>4)*120u+(pixel.x>>4);
    uint word=priorityBits[base+(tile>>5)];
    return 2u+8u*((word>>(tile&31u))&1u);
}
"""
        )
        .replace("return 2u+8u*", f"return {base}u+{boost - base}u*")
        .encode()
    )


def replace(data, anchor, value):
    require(data.count(anchor) == 1, "Unexpected Fusion anchor")
    return data.replace(anchor, value)


def program(identity, poses=None, *, counts=False):
    data = identity
    if counts:
        # Lumen4's unused refinement field (low six bits of blue on identity)
        # records primary calls. At 10 spp, mode 1, maxima are 10/30/80.
        data = lumen4_shader.instrument(identity)
        require(b"counts.z+=" not in data, "Expected identity transport")
        data = replace(data, LOOP, LOOP + b"\n        counts.z++;")
    if poses is None:
        return data
    entry = b"kernel void fusion_trace("
    data = replace(data, entry, lookup(poses) + entry)
    data = replace(
        data,
        LOOP,
        b"""uint spp=prioritySamples(as_type<uint>(shot[0].x),pixel);
    if(spp==0u) {
        film[p]=packed_float3(float3(as_type<float>(0x7fc00000u)));
        return;
    }
    for(uint s=0;s<spp;s++) {""",
    )
    return replace(data, b"float inv=1.0f/float(spec.z);", b"float inv=1.0f/float(spp);")


def totals(image, mask):
    """Check every recorded path count against the intended (clipped) grid."""
    require(image.size == SIZE and image.mode == "RGB", "Expected full-frame RGB counters")
    expected = (
        Image.frombytes("L", (COLS, ROWS), mask)
        .resize((COLS * 16, ROWS * 16), Image.Resampling.NEAREST)
        .crop((0, 0, *SIZE))
    )
    shadow, green, blue = image.split()
    low = [i & 63 for i in range(256)]
    primary, closest = blue.point(low), green.point(low)
    hits = ImageChops.add(
        green.point([i >> 6 for i in range(256)]), blue.point([4 * (i >> 6) for i in range(256)])
    )
    require(primary.tobytes() == expected.tobytes(), "Wrong per-pixel sample count")

    def le(a, b):
        return ImageChops.subtract(a, b).getbbox() is None

    extra = ImageChops.subtract(closest, primary)
    vertices = ImageChops.darker(ImageChops.add(hits, extra), hits.point(lambda i: 2 * i))
    require(
        le(hits, primary)
        and le(primary, closest)
        and le(extra, hits.point(lambda i: 2 * i))
        and le(shadow, vertices.point(lambda i: 4 * i)),
        "Invalid intersection counters",
    )
    result = {
        k: sum(im.tobytes())
        for k, im in (
            ("primary", primary),
            ("primary_hits", hits),
            ("closest", closest),
            ("shadow", shadow),
        )
    }
    require(result["primary"] == 4 * math.prod(SIZE), "Wrong sample budget")
    result["total"] = result["closest"] + result["shadow"]
    return result
