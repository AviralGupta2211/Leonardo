"""Derive a paired HDR film, OIDN guides and unmodified AgX display from Relay."""

from hashlib import sha256

from . import relay_shader
from .lathe_schema import require

# Pin the generator output except the calibrated table, checked by alloy_transfer.build.
_TANGENT = "8c186eb0e18f8826dcfeb135351ecd9c49945984f7dbc0f3a7758a49f75c5fea"

# A rotated four-point footprint has four distinct x and y strata. Only these
# auxiliary rays are fixed. The sampled radiance and signed term still use the
# original key, dimensions, proposals, throughput, MIS and sample count.
_FOOTPRINT = """    float guideInv=inv;
    if(profile>=4u) {
        normal=0;
        guide=0;
        guideInv=0.25f;
        float3 unused=0;
        for(uint j=0;j<4u;++j) {
            float2 sample=float2(0.125f)+0.25f*float2((2u*j+1u-j/2u)%4u,j);
            float2 q=(float2(pixel)+sample-0.5f*float2(spec.xy))*(2*shot[0].w/float(spec.x));
            float3 dir=normalize(shot[1].xyz+q.x*shot[2].xyz-q.y*shot[3].xyz);
            trace(scene,tri,prefix,matrices,shot,shot[0].xyz,dir,key,j,spec.w,
                  unused,normal,guide,true);
        }
    }
    film[2*n+p]=packed_float3(normal*guideInv);
    film[3*n+p]=packed_float3(guide*guideInv);"""


def source(data: bytes) -> bytes:
    """Take the calibrated Alloy program, as in relay_shader.source(data, 'tangent')."""
    original = relay_shader.source(data, "tangent")
    prefix, marker, rest = original.partition(b"constant half ringTable[16384]={\n")
    table, end, body = rest.partition(b"\n};\n")
    require(
        marker
        and end
        and table.count(b"h") == 16384
        and sha256(prefix + body).hexdigest() == _TANGENT,
        "Unexpected calibrated Relay shader",
    )
    # Keep the full, uncapped display kernel byte for byte. No spatial filter.
    trace, display = body.split(b"// Camera coordinates", 1)
    display = display[display.index(b"inline uchar3 relayAgX(") :]
    text = trace.decode()

    def sub(old, new):
        nonlocal text
        require(text.count(old) == 1, f"Unexpected Fusion shader anchor {old!r}")
        text = text.replace(old, new)

    sub("kernel void alloy_trace(", "kernel void fusion_trace(")
    sub("film [[buffer(7)]],", "film [[buffer(7)]],constant uint& profile [[buffer(8)]],")
    sub("thread float3& guide)", "thread float3& guide,bool guidesOnly)")
    sub("spec.w,albedo,normal,guide);", "spec.w,albedo,normal,guide,false);")
    sub(
        "guide+=float3(limit*dot(dir,shot[1].xyz),p[7].x,dot(base.xyz,float3(0.3f,0.6f,0.1f)));",
        "guide+=base.xyz;",
    )
    sub(
        "float nv=saturate(-dot(dir,ns));",
        "if(guidesOnly) return float3(0);\n        float nv=saturate(-dot(dir,ns));",
    )
    sub(
        "    film[2*n+p]=packed_float3(normal*inv);\n    film[3*n+p]=packed_float3(guide*inv);",
        _FOOTPRINT,
    )
    return prefix + marker + table + end + text.encode() + display
