"""Selective rectangular light integration in the frozen guided Fusion worker."""

from pathlib import Path

from . import fusion_shader, kernel3_shader, veto_shader
from .lathe_schema import require

VARIANTS = ("identity", "net", "focus")
LIGHT = Path(__file__).with_name("lumen4_light.metal")


def _argument(data, declaration, argument):
    """Extend only the internal trace function, including the optional guide call."""
    for anchor, extra in (
        (b"bool guidesOnly", declaration),
        (b"albedo,normal,guide,false", argument),
        (b"unused,normal,guide,true", argument),
    ):
        require(data.count(anchor) == 1, "Unexpected Fusion trace signature")
        data = data.replace(anchor, anchor + b"," + extra)
    return data


def source(table: bytes, variant: str) -> bytes:
    require(variant in VARIANTS, "Unknown Lumen4 variant")
    original = fusion_shader.source(table)
    if variant == "identity":
        return original
    header, path, _, tail = kernel3_shader._parts(original)
    switch = b"constant bool lumenSplit=" + (b"true" if variant == "focus" else b"false") + b";\n"
    return _argument(header + switch + path + LIGHT.read_bytes() + tail, b"uint spp", b"spec.z")


# R = shadow calls, G = closest calls, B = additional shadow calls on
# refined lamps. Pack the primary hit count in the high two bits of G and B.
# The trace entry point is unchanged. Use profile zero for diagnostic replays.
_PACK = b"""    float3 work=film[3*n+p];
    if(iterations!=0u || spec.z>8u || spec.w>2u || any(work<0.0f) ||
       work.x>255.0f || work.y>255.0f || work.z>255.0f) {
        atomic_fetch_or_explicit(errors,2u,memory_order_relaxed);
        return;
    }
    uchar3 bytes=uchar3(work);"""


def instrument(data: bytes) -> bytes:
    """Count calls in a copy of the actual program. Keep finite checks live."""
    require(
        data.count(b"shadow.intersect(") == data.count(b"closest.intersect(") == 1,
        "Unexpected intersection sites",
    )
    data = _argument(data, b"thread uint4& counts", b"counts")

    def sub(anchor, new):
        nonlocal data
        require(data.count(anchor) == 1, "Unexpected counter anchor")
        data = data.replace(anchor, new)

    sub(veto_shader._SAMPLES, b"uint4 counts=0;\n    " + veto_shader._SAMPLES)
    sub(veto_shader._CLOSEST, b"counts.y++;\n        " + veto_shader._CLOSEST)
    sub(b"guide+=base.xyz;", b"counts.w++;\n            guide+=base.xyz;")
    test = veto_shader._TEST
    # Increment immediately before both the unconditional and gated call.
    if b"bool blocked=" + test in data:
        sub(
            b"bool blocked=" + test,
            b"counts.x++; counts.z+=part;\n                    bool blocked=" + test,
        )
    else:
        sub(b"if(" + test, b"counts.x++;\n            if(" + test)
    sub(
        b"film[3*n+p]=packed_float3(guide*guideInv);",
        b"""uint3 packedCounts=uint3(counts.x,counts.y+((counts.w&3u)<<6),
                             counts.z+((counts.w>>2)<<6));
    film[3*n+p]=packed_float3(all(isfinite(guide)) ? float3(packedCounts) : float3(-1));""",
    )
    sub(b"    uchar3 bytes=relayAgX(rgb,lut);", _PACK)
    return data


def totals(rgb: bytes, samples: int, mode: int, variant: str) -> dict:
    """Decode the three diagnostic bytes per pixel without a Python pixel loop."""
    require(variant in VARIANTS, "Unknown Lumen4 variant")
    require((samples, mode) in ((2, 1), (8, 2)), "Unsupported probe budget")
    require(isinstance(rgb, bytes) and rgb and len(rgb) % 3 == 0, "Expected RGB24 counters")
    shadow, green, blue = rgb[::3], rgb[1::3], rgb[2::3]
    low = bytes(i & 63 for i in range(256))
    high = bytes(i >> 6 for i in range(256))
    closest, extra = green.translate(low), blue.translate(low)
    primary = len(shadow) * samples
    hits = sum(green.translate(high)) + 4 * sum(blue.translate(high))
    issued, refined, traced = sum(shadow), sum(extra), sum(closest)
    # Each occupied primary can launch at most mode+1 further closest calls.
    # The final closest call at the depth cap cannot shade another vertex.
    vertices = min(hits + traced - primary, hits * (mode + 1))
    require(
        min(closest) >= samples
        and max(closest) <= samples * (mode + 2)
        and max(extra) <= (4 * samples if variant == "focus" else 0)
        and max(shadow) <= 4 * samples * (mode + 1 + int(variant == "focus"))
        and hits <= primary
        and traced - primary <= hits * (mode + 1)
        and refined <= 4 * hits
        and refined <= issued <= refined + 4 * vertices,
        "Invalid ray counts",
    )
    return {
        "primary": primary,
        "primary_hits": hits,
        "closest": traced,
        "shadow": issued,
        "refinement_shadow": refined,
        "total": traced + issued,
    }
