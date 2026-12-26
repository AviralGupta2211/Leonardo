"""Stratify selected Fusion draws in 2x2 tiles. The caller must dispatch exactly four spp.

Each complete tile covers every 4x4 cell and every sixteenth of each axis once per
dimension. These are coverage properties of the proposed samples, before path termination.
Separate hash counters do not imply statistical independence.
"""

from hashlib import sha256
from pathlib import Path

from .lathe_schema import require

FUSION = "ea6d2dce7c16fb9c70dba08176609d778a9a6258f35a77ed351efcf758a6a812"
POLICIES = ("original", "camera", "light", "joint")
_SAMPLER = Path(__file__).with_name("strata_sampler.metal")
_PIXEL = b"    uint key=scramble(p+seed*2147483u);"
_TILE = b"    uint2 key=strataKey(pixel,spec.x,seed);"


def _keys(policy: str) -> tuple[bytes, bytes]:
    """Resolve the two overloads statically. All nonzero dimensions are inside trace."""
    camera = _TILE if policy in ("camera", "joint") else _PIXEL
    path = _TILE if policy in ("light", "joint") else _PIXEL
    if camera == path:
        return path, b"key"
    return path + b"\n" + camera.replace(b" key=", b" cameraKey="), b"cameraKey"


def source(program: bytes, policy: str) -> bytes:
    """Patch only the pinned Fusion source, before any reconstruction kernels are appended."""
    require(type(program) is bytes and sha256(program).hexdigest() == FUSION, "Unexpected Fusion")
    require(type(policy) is str and policy in POLICIES, "Unknown strata policy")
    if policy == "original":
        return program

    def replace(anchor: bytes, value: bytes) -> None:
        nonlocal program
        require(program.count(anchor) == 1, "Unexpected Fusion sampler anchor")
        program = program.replace(anchor, value)

    keys, camera = _keys(policy)
    marker = b"struct Finish {"
    replace(marker, _SAMPLER.read_bytes() + b"\n" + marker)
    replace(_PIXEL, keys)
    replace(b"pairSample(key,s,0)", b"pairSample(" + camera + b",s,0)")
    if policy in ("light", "joint"):
        replace(b"uint key,uint s,uint mode", b"uint2 key,uint s,uint mode")
    return program


def diagnostic(program: bytes, policy: str) -> bytes:
    """Return the full program with a separate strata_probe kernel for device validation.

    Dispatch width x height with uint4(width, height, seed, dimension) in buffer 0.
    Buffer 1 gets four consecutive float2 pairs per pixel in row-major order.
    """
    text = source(program, policy)
    keys, camera = _keys(policy)
    return (
        text
        + b"""
kernel void strata_probe(constant uint4& spec [[buffer(0)]],device float2* pairs [[buffer(1)]],
                         uint2 pixel [[thread_position_in_grid]]) {
    if(any(pixel>=spec.xy)) return;
    uint p=pixel.x+spec.x*pixel.y,seed=spec.z;
%s
    for(uint s=0;s<4u;++s) {
        pairs[4u*p+s]=spec.w==0u ? pairSample(%s,s,0) : pairSample(key,s,spec.w);
    }
}
"""
        % (keys, camera)
    )
