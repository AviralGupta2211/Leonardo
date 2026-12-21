"""Redistribute a fixed Relay path budget between pairs of pixels.

    python -m experiments.quota_shader output/forge/hero/kernels/joint.metal NEW_DIR

Run Relay as usual with one of the emitted shaders. Its --samples is the exact
frame mean, including all pilots. Use the same samples, seed, mode and filter
passes for each comparison. The generator's optional --samples, --mode and
--height only describe the counts printed at generation time.

The identity variant is the unchanged input. The uniform control uses the
same predictor and routing as selective but exchanges packets in both
directions. The strong variant lowers the threshold for a one-way transfer.
For n samples, a transfer moves (n + 2) // 4 paths. Incomplete SIMD groups
and one-sample runs stay uniform. Matching primary counts does not guarantee
equal trace times, since the number of bounces and shadow tests may differ.

Each decision excludes both participating pixels' pilots. With independent
per-pixel random shifts and unbiased prefixes this avoids optional stopping
bias in the linear estimates. Relay's hashed lattice is only pseudorandom.
Neither the existing nonlinear filter nor the display is unbiased. All routed
variants accumulate signed detail per path, so even uniform may round slightly
differently from identity.
"""

import argparse
import json
from pathlib import Path

VARIANTS = ("identity", "uniform", "selective", "strong")
TRACE = Path(__file__).with_name("quota_trace.metal")
ENTRY = b"kernel void alloy_trace("

# Match the complete sampling loop, leaving the calibrated estimator, kernel
# signature, plane writes, reconstruction and display in the supplied source.
ORIGINAL = b"""    uint key=scramble(p+seed*2147483u);
    float3 color=0,albedo=0,normal=0,guide=0;
    for(uint s=0;s<spec.z;s++) {
        float2 sample=pairSample(key,s,0);
        float2 q=(float2(pixel)+sample-0.5f*float2(spec.xy))*(2*shot[0].w/float(spec.x));
        float3 dir=normalize(shot[1].xyz+q.x*shot[2].xyz-q.y*shot[3].xyz);
        color+=trace(scene,tri,prefix,matrices,shot,shot[0].xyz,dir,key,s,spec.w,albedo,normal,guide);
    }
    float inv=1.0f/float(spec.z);
"""
ROUTED = b"""    float3 color=0,albedo=0,normal=0,guide=0;
    uint count=quotaTrace(scene,tri,prefix,matrices,shot,spec,seed,pixel,color,albedo,normal,guide);
    float inv=1.0f/float(count);
"""


def source(data: bytes, variant: str) -> bytes:
    """Return one self-contained Metal source from calibrated Relay source bytes."""
    if variant not in VARIANTS:
        raise ValueError(f"Unknown quota variant {variant!r}")
    # Guard the depth and lighting assumptions behind ray_counts as well as
    # the substitution points. The caller retains the calibration provenance.
    markers = (
        b"constant half ringTable[16384]={",
        b"float(ringTable[k])",
        b"uint n=1+min(mode,3u);\n    for(uint depth=0;depth<=n;depth++) {",
        b"closest.intersect(",
        b"if(depth==n) break;",
        b"for(uint j=0;j<4;++j) {\n            Lamp a=lamp(shot,j);",
        b"shadow.intersect(",
        ENTRY,
        ORIGINAL,
        b"film[p]=packed_float3((color-albedo)*inv);",
        b"film[n+p]=packed_float3(albedo*inv);",
        b"film[2*n+p]=packed_float3(normal*inv);",
        b"film[3*n+p]=packed_float3(guide*inv);",
        b"kernel void relay_filter(",
        b"kernel void relay_display(",
    )
    if any(data.count(marker) != 1 for marker in markers):
        raise ValueError("Expected an unmodified calibrated Relay sampling loop")
    if variant == "identity":
        return data
    policy = (
        f"constant bool quotaUniform = {str(variant == 'uniform').lower()};\n"
        f"constant bool quotaStrong = {str(variant == 'strong').lower()};\n"
    ).encode()
    helpers = policy + TRACE.read_bytes() + b"\n"
    return data.replace(ENTRY, helpers + ENTRY).replace(ORIGINAL, ROUTED)


def ray_counts(
    width: int, height: int, samples: int, mode: int, variant: str = "selective"
) -> dict[str, int]:
    """Per-frame counts implied by Relay settings, without instrumentation.

    Each lane executes exactly samples calls to trace. Each call has one
    primary intersection and up to mode + 1 further closest intersections.
    Each shaded surface tests up to four shadow rays. Paths can miss or end
    early, so the total including secondary and shadow rays is only bounded.
    """
    if variant not in VARIANTS:
        raise ValueError(f"Unknown quota variant {variant!r}")
    if any(type(x) is not int for x in (width, height, samples, mode)):
        raise ValueError("Relay settings must be integers")
    if (width, height) not in ((640, 360), (1920, 1080)):
        raise ValueError("Invalid Relay dimensions")
    if not 1 <= samples <= 256 or not 0 <= mode <= 3:
        raise ValueError("Invalid Relay samples or mode")
    packet = (samples + 2) // 4 if variant in ("selective", "strong") else 0
    primary = width * height * samples
    secondary_max = primary * (mode + 1)
    return {
        "spp_min": samples - packet,
        "spp_max": samples + packet,
        "primary_rays": primary,
        "secondary_rays_max": secondary_max,
        "shadow_rays_max": 4 * secondary_max,
        "total_rays_min": primary,
        "total_rays_max": primary + 5 * secondary_max,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("relay", type=Path)
    parser.add_argument("dest", type=Path, help="new directory for generated Metal files")
    parser.add_argument("--variant", choices=VARIANTS, help="default is all four")
    counts = parser.add_argument_group("count diagnostic only")
    counts.add_argument("--height", type=int, choices=(360, 1080), default=1080)
    counts.add_argument("--samples", type=int, default=2)
    counts.add_argument("--mode", type=int, choices=range(4), default=1)
    args = parser.parse_args(argv)
    width = args.height * 16 // 9
    variants = (args.variant,) if args.variant else VARIANTS
    data = args.relay.read_bytes()
    shaders = {v: source(data, v) for v in variants}
    diagnostic = {v: ray_counts(width, args.height, args.samples, args.mode, v) for v in variants}
    args.dest.mkdir()
    for variant, shader in shaders.items():
        with (args.dest / (variant + ".metal")).open("xb") as handle:
            handle.write(shader)
    report = {
        "size": [width, args.height],
        "samples": args.samples,
        "mode": args.mode,
        "per_frame": diagnostic,
    }
    print(json.dumps(report))


if __name__ == "__main__":
    main()
