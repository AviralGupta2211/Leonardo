"""Selective first-surface integration for Signal on Relay's existing buffers.

    python -m experiments.glint_shader path/to/joint.metal NEW_DIRECTORY

The input is calibrated Relay joint or tangent source, including for the
Signal control. Keep samples, mode, seed and iterations fixed across variants.

identity  Original Relay bytes.
signal    Original Signal bytes, up to 16 response evaluations per lamp/hit.
adaptive  Algebraic change of variables and 4, 6 or 9 nodes per lamp/hit.
shared    Original Signal rule on compatible groups of hits in one pixel.
glint     Adaptive rule on those groups.

The two interventions affect only the unoccluded prediction. The first
adapts to lamp footprint and GGX width without using stochastic visibility.
The second averages compatible hit attributes before prediction and weights
each prediction by its sample count. A different layer, material, crease,
grazing view or excessive roughness spread starts a new group. Misses add
sky individually. No extra intersections, inter-pixel reuse in the tracer,
radiance caps, reference inputs or modifications to Signal's filter/display.

Both approximations can bias the result. Check grazing strip lights, partial
occlusion, nonlinear roughness variation and temporal changes of rule or
group membership. Counts exclude the unchanged path estimator. Fewer nodes
need not imply proportional time savings on divergent SIMD groups.
"""

import argparse
from pathlib import Path

from . import signal_shader

VARIANTS = ("identity", "signal", "adaptive", "shared", "glint")
LIGHT = Path(__file__).with_name("glint_light.metal")
SHARED = Path(__file__).with_name("glint_shared.metal")


def source(data: bytes, variant: str) -> bytes:
    """Return one self-contained Metal program from calibrated Relay bytes."""
    if variant not in VARIANTS:
        raise ValueError(f"Unknown Glint variant {variant!r}")
    # Signal checks exact calibrated joint/tangent structure for both controls.
    if variant in ("identity", "signal"):
        return signal_shader.source(data, variant)
    code = signal_shader.source(data, "signal")

    def replace(old: bytes, new: bytes) -> None:
        nonlocal code
        if code.count(old) != 1:
            raise ValueError(f"Unexpected Signal anchor {old!r}")
        code = code.replace(old, new)

    if variant in ("adaptive", "glint"):
        # Retain Signal's half-space and projected-axis helpers. Remove the
        # unused high-order program so the benchmark compiles just one rule.
        start = code.index(b"// Gauss-Legendre on [0,1]")
        axis = code.index(b"// Near the mirror direction", start)
        lamp = code.index(b"inline float3 signalLamp(", axis)
        end = code.index(b"float3 trace(", lamp)
        replace(code[start:end], code[axis:lamp] + LIGHT.read_bytes() + b"\n")
    else:
        replace(b"inline float3 signalLamp(", b"inline float3 glintLamp(")

    predict = b"            if(!depth && !signalSplit) predicted+=signalLamp(mat,a,origin,ng);\n"
    if variant == "adaptive":
        replace(predict, predict.replace(b"signalLamp", b"glintLamp"))
    else:
        replace(predict, b"")
        replace(b"float3 trace(", SHARED.read_bytes() + b"\nfloat3 trace(")
        replace(
            b"thread float3& normal,thread float3& guide)",
            b"thread float3& normal,thread float3& guide,thread GlintGroup& group)",
        )
        replace(
            b"        origin+=dir*limit+offset*ng;",
            b"        if(!depth) glintPush(group,shot,predicted,obj,base,dir*limit,ns,ng,rough,nv);\n"
            b"        origin+=dir*limit+offset*ng;",
        )
        replace(
            b"    for(uint s=0;s<spec.z;s++) {",
            b"    GlintGroup group={};\n    for(uint s=0;s<spec.z;s++) {",
        )
        replace(b"predicted,normal,guide);", b"predicted,normal,guide,group);")
        replace(
            b"    float inv=1.0f/float(spec.z);",
            b"    if(group.count>0u) predicted+=glintEvaluate(group,shot);\n"
            b"    float inv=1.0f/float(spec.z);",
        )
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("relay", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--variant", choices=VARIANTS)
    args = parser.parse_args(argv)
    data = args.relay.read_bytes()
    names = (args.variant,) if args.variant else VARIANTS
    programs = {v: source(data, v) for v in names}
    args.dest.mkdir()
    for name, program in programs.items():
        with (args.dest / (name + ".metal")).open("xb") as stream:
            stream.write(program)


if __name__ == "__main__":
    main()
