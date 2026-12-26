"""Generate mode-2 continuation roulette for the frozen, four-plane Fusion tracer.

The coin seed is separate from the path seed. Choose it independently and uniformly
over uint32 for each replicate. For a fixed pixel and sample, XOR with the event key,
right xorshifts and multiplication by odd integers all permute uint32. Thus each
high word occurs equally often. Shared seeds need not give independent pixels.
"""

from hashlib import sha256
from math import ceil

from .lathe_schema import require

# Pin all source except the trusted material calibration supplied by the caller.
_FUSION = "b464cc3a409762e5379a77fb599986c4ab94f99d0df4f7b9d7510581b0e03b94"
_TABLE = b"constant half ringTable[16384]={\n"
_CAP = b"""        if(hit.type==intersection_type::none) return L+T*shot[20].xyz;
        if(depth==n) break;
"""
_TRACE = b"float3 trace(instance_acceleration_structure scene,"
_KERNEL = b"kernel void fusion_trace("
_LOOP = b"    for(uint s=0;s<spec.z;s++) {"
_SAMPLES = b"albedo,normal,guide,false);"
_TICKETS = 1 << 16

# Save the common prefix only if sample zero reaches a depth-two surface. A miss
# or earlier termination leaves the pilot at zero. The *returned* color includes
# any terminal emitter and sky, even on an early return from the deeper path.
_ADAPT = b"""            if(s==0u) {
                pilot=L;
                reached=true;
                tickets=65536u;
            } else {
                float3 risk=pilot+abs(T);
                float peak=max(risk.x,max(risk.y,risk.z));
                float boost=all(isfinite(risk)) ? saturate(peak) : 1.0f;
                tickets+=uint(ceil(float(65536u-tickets)*boost));
            }
"""
_FINISH = b"""
        if(s==0u && path.reached) path.pilot=abs(color-path.pilot);"""


def source(
    fusion: bytes, policy: str, probability: float = 0.5, coin_seed: int = 0, *, stratum: int = 0
) -> bytes:
    """Return a complete Metal program for Fusion (mode 2, guided profile 2).

    'full' returns the original bytes. 'uniform' uses probability on every eligible
    sample. 'adaptive' always finishes sample zero and uses probability as a floor
    thereafter. The fraction of remaining tickets granted is the maximum across RGB
    of abs(pilot tail) + abs(current throughput), saturated at one. This is a heuristic
    in scene-linear units. Neither the pilot nor any roulette outcome alters path draws.

    Round the floor and boost up separately in units of 1/65536. Conditional on all paths, only
    the suffix after the depth-two lamp and miss tests gets weight I * 65536 / tickets.
    This preserves the raw mode-2 mean in real arithmetic, before OIDN and AgX.
    No history, additional arguments, buffers or film outputs are needed.
    """
    require(type(fusion) is bytes, "Expected Fusion bytes")
    require(
        type(policy) is str and policy in ("full", "uniform", "adaptive", "tiered"),
        "Unknown policy",
    )
    require(
        type(stratum) is int and 0 <= stratum < 4 and (stratum == 0 or policy == "tiered"),
        "Invalid validation stratum",
    )
    require(type(probability) in (float, int) and 0 < probability <= 1, "Invalid probability")
    require(type(coin_seed) is int and 0 <= coin_seed < 2**32, "Invalid uint32 coin_seed")
    prefix, marker, rest = fusion.partition(_TABLE)
    table, end, body = rest.partition(b"\n};\n")
    require(
        marker
        and end
        and table.count(b"h") == 16384
        and sha256(prefix + body).hexdigest() == _FUSION,
        "Unexpected Fusion shader",
    )
    tickets = ceil(probability * _TICKETS)
    if policy == "full" or tickets == _TICKETS:
        return fusion

    # Make trace a method of a thread-local aggregate. Both its argument list and
    # the public kernel signatures stay fixed. No shared state across pixels.
    adaptive = policy in ("adaptive", "tiered")
    fields = b"    float3 pilot;\n    bool reached;\n" if adaptive else b""
    initial = b"p,float3(0),false" if adaptive else b"p"
    gate = (
        b"        if(mode==2u && depth==2u && !guidesOnly) {\n"
        + f"            uint tickets={tickets}u;\n".encode()
        + (_ADAPT if adaptive else b"")
        + b"""            if(tickets<65536u) {
                uint eventKey=scramble(pixelIndex+0x9e3779b9u*(s+1u));
"""
        + f"                uint coin=scramble(eventKey^{coin_seed}u)>>16;\n".encode()
        + b"""                if(coin>=tickets) return L;
                T*=65536.0f/float(tickets);
            }
        }
"""
    )
    if policy == "tiered":
        # A quartet visits each quarter of the coin space once. With p rounded UP to
        # quarters, its raw mean must match mode 2 on every individual path, even though
        # each path's p depends on that pixel's current pilot and incoming throughput.
        gate = gate.replace(
            b"if(tickets<65536u) {",
            b"tickets=(tickets+16383u)&0xffffc000u;\n            if(tickets<65536u) {",
        )
        gate = gate.replace(
            b"if(coin>=tickets)",
            f"coin^={stratum << 14}u;\n                if(coin>=tickets)".encode(),
        )

    def sub(anchor: bytes, replacement: bytes) -> None:
        nonlocal body
        require(body.count(anchor) == 1, "Unexpected Fusion anchor")
        body = body.replace(anchor, replacement)

    sub(_TRACE, b"struct Continuation {\n    uint pixelIndex;\n" + fields + _TRACE)
    sub(_CAP, _CAP + gate)
    sub(_KERNEL, b"};\n\n" + _KERNEL)
    sub(_LOOP, b"    Continuation path={" + initial + b"};\n" + _LOOP)
    sub(b"color+=trace(", b"color+=path.trace(")
    sub(b"            trace(scene,", b"            path.trace(scene,")
    if adaptive:
        sub(_SAMPLES, _SAMPLES + _FINISH)
    return prefix + marker + table + end + body
