"""Reconstruct Forge's rectangular reflections from calibrated Relay source.

    python -m experiments.signal_shader path/to/joint.metal NEW_DIRECTORY

Use the unchanged Relay executable, samples, seed, mode and pass count. Only
the identity preserves the selected Relay filter. Other variants start from
the same calibrated tracer and use the same spacing schedule (1,1,2,4,8).
With zero passes they show the original sampled radiance, including the full
varying roughness. The trace has the same proposals and intersection calls.

identity   Exact joint or tangent input bytes.
split      Filter sampled direct and remaining transport separately.
transfer   Predict unblocked light P by quadrature at each primary hit.
           Filter D/P as a ratio of local sums, then remultiply by P.
local      Use D/(D+B) per pixel, without sharing visibility. B measures
           blocked contributions from the same two MIS techniques as D.
signal     Use spatial ratios of sums of D and D+B, then remultiply by P.

The latter two recover P exactly for fully visible, sampled lights in exact
arithmetic, even for a single isolated bright pixel. This is a biased filter.
The quadrature is approximate, the RGB ratio pools lamps and subpixel hits,
and visibility may differ within that support. Thin occluders, grazing angles,
and rare indirect reflections remain risks. No new visibility queries, prior
frames or reference images. Extra arithmetic and half storage need measuring.
"""

import argparse
from pathlib import Path

from . import alloy_transfer, relay_shader

VARIANTS = ("identity", "split", "transfer", "local", "signal")
HERE = Path(__file__).resolve().parent


def _check(data: bytes) -> None:
    # Round-trip the public generator, including table format, without
    # reading a project. The caller remains responsible for its provenance.
    first = b"constant half ringTable[16384]={\n"
    body = data.partition(first)[2].partition(b"\n};")[0]
    values = body.split(b",")
    if len(values) == alloy_transfer.SIZE:
        try:
            table = [float(value.strip().removesuffix(b"h")) for value in values]
            calibrated = alloy_transfer.source(table).encode()
        except ValueError:
            pass
        else:
            if any(data == relay_shader.source(calibrated, v) for v in ("joint", "tangent")):
                return
    raise ValueError("Expected calibrated joint or tangent Relay source")


def source(data: bytes, variant: str) -> bytes:
    """Return a complete Metal program with the existing three kernel bindings."""
    if variant not in VARIANTS:
        raise ValueError(f"Unknown signal variant {variant!r}")
    _check(data)
    if variant == "identity":
        return data

    text = data.decode()

    def sub(old, new):
        nonlocal text
        if text.count(old) != 1:
            raise ValueError(f"Unexpected Relay source around {old!r}")
        text = text.replace(old, new)

    def section(start, end, new):
        left = text.index(start)
        right = text.index(end, left)
        sub(text[left:right], new)

    options = (
        f"constant bool signalSplit = {str(variant == 'split').lower()};\n"
        f"constant bool signalTransfer = {str(variant == 'transfer').lower()};\n"
        f"constant bool signalLocal = {str(variant == 'local').lower()};\n"
    )
    helpers = (HERE / "signal_light.metal").read_text()
    sub("float3 trace(", options + helpers + "\nfloat3 trace(")
    sub(
        "thread float3& albedo,",
        "thread float3& direct,thread float3& blocked,thread float3& predicted,\n             ",
    )
    sub("float prior=0; float3 priorDelta=0;", "float prior=0;")
    # The continuation intersection already gives the blocker distance.
    # Extend only the analytic rectangle test to account for hidden energy.
    section(
        "                if(area.covers(",
        "        if(depth==n) break;",
        """                if(area.covers(origin,dir,depth==1?200.0f:limit,t)) {
                    float3 k=area.intensity()*weight(prior,area.pdf(dir,t*t));
                    if(t<limit) {
                        L+=T*k;
                        if(depth==1) direct+=T*k;
                    } else if(depth==1) blocked+=T*k;
                }
            }
        }
        if(hit.type==intersection_type::none) {
            if(!depth) {
                predicted+=shot[20].xyz;
                direct+=shot[20].xyz;
            }
            return L+T*shot[20].xyz;
        }
""",
    )
    section("            // The albedo plane", "            guide+=", "")
    section("        Finish smoothSurface=mat;", "        origin+=dir*limit+offset*ng;", "")
    sub(
        "            Lamp a=lamp(shot,j);",
        """            Lamp a=lamp(shot,j);
            if(!depth && !signalSplit) predicted+=signalLamp(mat,a,origin,ng);""",
    )
    section(
        "            if(shadow.intersect(",
        "        }\n        bool glossy=",
        """            float3 k=a.intensity()*(weight(pdf,r.w)/pdf);
            if(shadow.intersect(ray(origin,wi,offset,d),scene,0xff).type!=intersection_type::none) {
                if(!depth) blocked+=r.xyz*k;
                continue;
            }
            L+=T*r.xyz*k;
            if(!depth) direct+=r.xyz*k;
""",
    )
    section("        if(measure) priorDelta=", "        T*=r.xyz/r.w;", "")
    sub("device packed_float3* film [[buffer(7)]]", "device SignalFilm* film [[buffer(7)]]")
    sub("color=0,albedo=0,normal=0", "color=0,direct=0,blocked=0,predicted=0,normal=0")
    sub("spec.w,albedo,normal,guide);", "spec.w,direct,blocked,predicted,normal,guide);")
    section(
        "    film[p]=packed_float3((color-albedo)*inv);",
        "// Camera coordinates",
        """    film[p].raw=packed_float3(color*inv);
    film[p].guide=packed_float3(guide*inv);
    film[p].normal=packed_half3(half3(normal*inv));
    film[p].predicted=packed_half3(half3(predicted*inv));
    film[p].direct=packed_half3(half3(direct*inv));
    film[p].blocked=packed_half3(half3(blocked*inv));
}

""",
    )
    section(
        "inline float3 compand(",
        "inline uchar3 relayAgX(",
        (HERE / "signal_filter.metal").read_text() + "\n",
    )
    sub("uint p=pixel.x+spec.x*pixel.y,n=spec.x*spec.y;", "uint p=pixel.x+spec.x*pixel.y;")
    sub(
        "device const packed_float3* film [[buffer(0)]]",
        "device const SignalFilm* film [[buffer(0)]]",
    )
    sub(
        "device const packed_float3* filtered [[buffer(1)]]",
        "device const SignalPair* filtered [[buffer(1)]]",
    )
    section(
        "    uint p=pixel.x+pixel.y*spec.x,",
        "        atomic_fetch_or_explicit(",
        """    uint p=pixel.x+pixel.y*spec.x;
    SignalFilm f=film[p];
    float3 rgb=f.raw;
    if(iterations) {
        float3 factor=signalScale(float3(half3(f.predicted)));
        rgb=factor*float3(half3(filtered[p].transfer))+float3(half3(filtered[p].indirect));
    }
    if(!all(isfinite(rgb)) || !all(isfinite(float3(f.raw))) || !all(isfinite(float3(f.guide))) ||
       !all(isfinite(half3(f.normal))) || !all(isfinite(half3(f.direct))) ||
       !all(isfinite(half3(f.blocked))) || !all(isfinite(half3(f.predicted)))) {
""",
    )
    return text.encode()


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
    outputs = {name: source(data, name) for name in names}
    args.dest.mkdir()
    for name, body in outputs.items():
        with (args.dest / (name + ".metal")).open("xb") as stream:
            stream.write(body)


if __name__ == "__main__":
    main()
