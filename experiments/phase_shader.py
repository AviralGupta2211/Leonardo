"""Four-spp Fusion controls and single changes to #177's joint sampler.

Coverage applies to proposed draws, before path termination. Distinct hash inputs
do not establish statistical independence.
"""

from . import strata_shader
from .lathe_schema import require

POLICIES = ("original", "joint", "separated", "pixel", "quarter")

# Edit the shared sampler definition, so trace and diagnostic use identical draws.
# Swapping the two low bits maps offsets (0,2) and (1,3) to adjacent pairs.
# Round the row width to a whole footprint before computing the tile pitch.
_EDITS = {
    "separated": (
        b"    uint pitch=",
        b"    uint tile=",
        b"""    pixel=(pixel&~3u)|((pixel&1u)<<1u)|((pixel&2u)>>1u);
    uint pitch=((width+3u)&~3u)>>1u;
""",
    ),
    "pixel": (
        b"    uint pitch=",
        b"    return uint2(scramble(tile",
        b"""    uint tile=pixel.x+width*pixel.y;
    uint lane=scramble(tile)&3u;
""",
    ),
    "quarter": (
        b"    // Transpose the lane",
        b"    return float2(x,y)",
        b"""    uint j=stream+8u+8u*lane+2u*sample;
    uint x=(rx<<22u)|(scramble(j)>>10u);
    uint y=(ry<<22u)|(scramble(j+1u)>>10u);
""",
    ),
}


def _generate(program, policy, generate):
    require(type(policy) is str and policy in POLICIES, "Unknown phase policy")
    if policy in ("original", "joint"):
        return generate(program, policy)
    text = generate(program, "joint")
    start, stop, replacement = _EDITS[policy]
    require(text.count(start) == text.count(stop) == 1, "Unexpected joint sampler anchors")
    left, right = text.index(start), text.index(stop)
    require(left < right, "Reversed joint sampler anchors")
    return text[:left] + replacement + text[right:]


def source(program: bytes, policy: str) -> bytes:
    return _generate(program, policy, strata_shader.source)


def diagnostic(program: bytes, policy: str) -> bytes:
    return _generate(program, policy, strata_shader.diagnostic)
