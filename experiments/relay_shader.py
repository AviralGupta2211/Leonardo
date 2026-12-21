"""Generate the four-plane shader from signed-detail Alloy, with explicit variants."""

import argparse
from pathlib import Path

from .alloy_relief import paired
from .alloy_transfer import build
from .lathe_schema import require

HERE = Path(__file__).resolve().parent
VARIANTS = ("tangent", "color", "geometry", "flat", "bound", "wide", "joint")


def source(data, variant):
    require(variant in VARIANTS, "Unsupported filter")
    text = paired(data).decode() + "\n" + (HERE / "relay_filter.metal").read_text()

    def sub(before, after):
        nonlocal text
        require(text.count(before) == 1, "Unexpected shader structure")
        text = text.replace(before, after)

    sub("thread float3& normal)", "thread float3& normal,thread float3& guide)")
    sub(
        "normal+=float3(",
        """
            guide+=float3(limit*dot(dir,shot[1].xyz),p[7].x,dot(base.xyz,float3(0.3f,0.6f,0.1f)));
            normal+=float3(""",
    )
    sub("albedo=0,normal=0;", "albedo=0,normal=0,guide=0;")
    sub("spec.w,albedo,normal);", "spec.w,albedo,normal,guide);")
    sub(
        "film[2*n+p]=packed_float3(normal*inv);",
        """film[2*n+p]=packed_float3(normal*inv);
    film[3*n+p]=packed_float3(guide*inv);""",
    )
    if variant == "color":
        sub("1+discontinuity+range", "1+range")
    if variant == "geometry":
        sub("1+discontinuity+range", "1+discontinuity")
    if variant == "flat":
        sub("pad*pad+39.0f", "39.0f")
    if variant in ("bound", "wide", "joint"):
        # Cap the signed detail in proportion to the filtered base. Bias is measured.
        sub(
            "float3 rgb=base+signedDetail;",
            """
    float3 budget=0.015f+0.14f*abs(base);
    float3 rgb=base+clamp(signedDetail,-budget,budget);""",
        )
    if variant in ("wide", "joint"):
        sub("float3 sum=4*center;", "float3 sum=2*center;")
        sub("float total=4;", "float total=2;")
        sub("pad*pad+39.0f", "0.21f*pad*pad+23.0f")
        sub("1+discontinuity+range", "1+discontinuity+min(range,4.0f+levels*5.0f)")
        sub("0.7f+1.9f*levels", "0.12f+1.35f*levels")
    if variant == "joint":
        sub("int h=1<<stepIndex;", "int h=1<<max(int(stepIndex)-1,0);")
        sub(
            "float3 rgb=base+clamp(signedDetail,-budget,budget);",
            "float3 rgb=base+0.5f*clamp(signedDetail,-budget,budget);",
        )
    return text.encode()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("alloy", type=Path)
    p.add_argument("dest", type=Path)
    a = p.parse_args()
    a.dest.mkdir()
    data = build(a.alloy)
    for v in VARIANTS:
        with (a.dest / (v + ".metal")).open("xb") as handle:
            handle.write(source(data, v))
