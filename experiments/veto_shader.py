"""Thin only the four next-event visibility queries in a calibrated Relay shader.

    data = relay_shader.source(build(alloy), "joint")  # or "tangent"
    beauty = source(data, "selective")
    diagnostic = instrument(data, "selective")

Run the two sources separately with the same Relay binary, packet and seed.
Use the normal filter passes for beauty and zero passes for the diagnostic.
In a work PNG, sum R for eligible shadows, G for actual shadow calls (including
blocked rays), B for closest calls (including misses). Sum G+B for total rays.
Only time the beauty shader. See instrument() for high sample counts.

Identity returns the input bytes. Exact tests whether either accumulator would
change if unoccluded, using Relay's float expressions with fast math disabled.
Uniform queries 3/4 of eligible shadows in expectation as a fixed-rate control.
Selective and strong reach full probability at 1/256 and 1/64 scene-linear
units respectively. Indirect protects all primary hits and uses strong after
that. Midpoint uses the strong schedule with a different visibility predictor.
These thresholds are hypotheses for Forge's exposure.

Condition on the path and all four proposed points. Let C be any channel of
the unoccluded contribution, V in {0,1} its visibility and I the query bit.
Return C*(m + I*(V-m)/p). With a uniform phase independent of the proposals,
E[I]=p even though the four decisions are dependent. Rotating by each rounded
probability also keeps the total queries within one of their sum. The bound
uses the largest absolute channel across raw, signed and smooth contributions.
For m=0 a thinned, accepted contribution is bounded by the threshold under
energy sampling. For m=1/2 the worst residual is halved, but corrections can
be negative in shadow. Uniform has no energy cap.

Relay supplies one hashed key. A separate hash domain approximates a uniform
shift. Phases stratify 2, 4 and 8 sample prefixes. This balances repeated
decisions for fixed intervals, but the proposed points and widths can change.
No independence guarantee applies to a fixed seed, nor does the linear
expectation transfer through range weighting, clamping or AgX. The original
BSDF light hits, path choices and MIS stay fixed.
"""

from pathlib import Path

from .lathe_schema import require

VARIANTS = ("identity", "exact", "uniform", "selective", "strong", "indirect", "midpoint")
VIEWS = ("work", "visibility", "wide")
SHADOW = Path(__file__).with_name("veto_shadow.metal")

_TEST = b"shadow.intersect(ray(origin,wi,offset,d),scene,0xff).type!=intersection_type::none"
_LIGHT = b"""        uint dim=1+8*depth;
        for(uint j=0;j<4;++j) {
            Lamp a=lamp(shot,j);"""
_PROPOSAL = b"""            float2 sample=pairSample(key,s,dim+j)-0.5f;
            float3 delta=a.p.xyz+a.u.xyz*(a.u.w*sample.x)+a.v.xyz*(a.v.w*sample.y)-origin;
            if(dot(delta,a.normal())<=0 || dot(delta,ng)<=0 || dot(delta,ns)<=0) continue;
            float d=length(delta);
            float3 wi=delta/d;
            float pdf=a.pdf(wi,d*d);
            float4 r=response(mat,wi);"""
_PAIRED = (
    b"            if(" + _TEST + b")\n                continue;\n            \n"
    b"            float3 k=a.intensity()*(weight(pdf,r.w)/pdf);\n"
    b"            L+=T*r.xyz*k;\n"
    b"            if(measure) albedo+=(r.xyz-response(smoothSurface,wi).xyz)*k;\n"
)
_EXACT = b"""            float3 k=a.intensity()*(weight(pdf,r.w)/pdf);
            float3 nextL=L,nextDetail=albedo;
            nextL+=T*r.xyz*k;
            if(measure) nextDetail+=(r.xyz-response(smoothSurface,wi).xyz)*k;
            if(all(nextL==L) && all(nextDetail==albedo)) continue;
            if(shadow.intersect(ray(origin,wi,offset,d),scene,0xff).type!=intersection_type::none)
                continue;
            L=nextL;
            albedo=nextDetail;
"""
_PHASE = b"""        // Reverse three low bits for nested strata. Rotate each group of eight.
        uint stratum=((s&1u)<<2)|(s&2u)|((s&4u)>>2);
        uint shift=scramble(key^(0xd1b54a35u+depth))+(s>>3)*0x9e3779b9u;
        uint vetoPhase=(shift+(stratum<<29))>>16;
"""
_TRACE = b"float3 trace(instance_acceleration_structure scene,"
_CLOSEST = b"auto hit=closest.intersect(ray(origin,dir,offset,200.0f),scene,0xff);"
_PARAMS = b"thread float3& guide)"
_CALL = b"dir,key,s,spec.w,albedo,normal,guide);"
_SAMPLES = b"for(uint s=0;s<spec.z;s++) {"
_GUIDE = b"film[3*n+p]=packed_float3(guide*inv);"
_FILTER = b"kernel void relay_filter("
_DISPLAY = b"kernel void relay_display("


def source(data: bytes, variant: str, *, shadow=None) -> bytes:
    """Patch the shadow loop in an existing paired shader. Preserve all kernels' ABI."""
    require(variant in VARIANTS, f"Unknown veto variant {variant!r}")
    # The supplied calibration and its provenance belong to the caller. Guard
    # both the estimator and the loop bounds used for diagnostic packing.
    markers = (
        b"constant half ringTable[16384]={",
        b"float(ringTable[k])",
        _TRACE,
        _PARAMS,
        b"uint n=1+min(mode,3u);\n    for(uint depth=0;depth<=n;depth++) {",
        _CLOSEST,
        b"if(depth==n) break;",
        b"bool measure=depth==0 && p[7].y>0;",
        b"if(depth==1) albedo+=priorDelta*k;",
        _LIGHT + b"\n" + _PROPOSAL + b"\n" + _PAIRED,
        b"shadow.intersect(",
        b"closest.intersect(",
        b"kernel void alloy_trace(",
        _SAMPLES,
        _CALL,
        b"film[p]=packed_float3((color-albedo)*inv);",
        b"film[n+p]=packed_float3(albedo*inv);",
        b"film[2*n+p]=packed_float3(normal*inv);",
        _GUIDE,
        _FILTER,
        _DISPLAY,
    )
    require(
        isinstance(data, bytes)
        and data.count(b"kernel void ") == 3
        and all(data.count(marker) == 1 for marker in markers),
        "Expected an unmodified calibrated Relay shader",
    )
    if variant == "identity":
        return data
    if variant == "exact":
        return data.replace(_PAIRED, _EXACT)
    constants = (
        f"constant float vetoScale={256 if variant == 'selective' else 64}.0f;\n"
        f"constant bool vetoUniform={str(variant == 'uniform').lower()};\n"
        f"constant bool vetoIndirect={str(variant == 'indirect').lower()};\n"
        f"constant bool vetoMidpoint={str(variant == 'midpoint').lower()};\n\n"
    ).encode()
    return (
        data.replace(_TRACE, constants + _TRACE)
        .replace(_LIGHT, _PHASE + _LIGHT)
        .replace(_PAIRED, SHADOW.read_bytes() if shadow is None else shadow)
    )


def count_limits(samples: int, mode: int, view: str = "work") -> dict[str, int]:
    """Check settings before dispatch and return worst-case per-pixel counts."""
    require(view in VIEWS, "Unknown veto diagnostic")
    require(type(samples) is int and 1 <= samples <= 256, "Invalid Relay samples")
    require(type(mode) is int and 0 <= mode <= 3, "Invalid Relay mode")
    shadow = 4 * (mode + 1) * samples
    closest = (mode + 2) * samples
    if view == "wide":
        return {"shadow": shadow, "closest": closest}
    require(shadow <= 255, "Possible RGB8 count overflow, use wide")
    if view == "visibility":
        return {"eligible": shadow, "shadow": shadow, "visible": shadow}
    return {"eligible": shadow, "shadow": shadow, "closest": closest}


_COUNT_TEST = b"""inline bool vetoOccluded(bool blocked,thread uint4& work) {
    work.y++;
    if(!blocked) work.w++;
    return blocked;
}

"""
_BYTES = b"""    float3 work=film[3*n+p];
    if(4u*(1u+spec.w)*spec.z>255u || any(work<0.0f) || any(work>255.0f)) {
        atomic_fetch_or_explicit(errors,2u,memory_order_relaxed);
        return;
    }
    uchar3 bytes=uchar3(work);"""
_WIDE = b"""    float3 work=film[3*n+p];
    if(any(work<0.0f) || work.y>8191.0f || work.z>2047.0f) {
        atomic_fetch_or_explicit(errors,2u,memory_order_relaxed);
        return;
    }
    uint word=uint(work.y)|(uint(work.z)<<13);
    uchar3 bytes=uchar3(word&255u,(word>>8)&255u,word>>16);"""


def instrument(data: bytes, variant: str, view: str = "work") -> bytes:
    """Generate a separate diagnostic from the same *input* as source().

    work        RGB = eligible, issued, closest
    visibility  RGB = eligible, issued, visible among issued
    wide        R + 256*G + 65536*B = issued + 8192*closest

    The first two support up to 63, 31, 21, 15 spp for modes 0..3. Wide fits
    all Relay settings (4096 shadow, 1280 closest at 256 spp, mode 3). The
    shader signals Relay error 2 on overflow. Use count_limits to preflight.
    Filters are inert and no LUT is applied. Counts describe logical calls,
    not BVH node visits, SIMD occupancy or elapsed time.
    """
    return instrument_program(source(data, variant), view)


def instrument_program(text, view="work"):
    """Derive the counter shader directly from immutable beauty shader bytes."""
    require(view in VIEWS, "Unknown veto diagnostic")

    def sub(old: bytes, new: bytes):
        nonlocal text
        require(text.count(old) == 1, "Unexpected Relay diagnostic structure")
        text = text.replace(old, new)

    sub(_TRACE, _COUNT_TEST + _TRACE)
    sub(_PARAMS, b"thread float3& guide,thread uint4& vetoWork)")
    sub(_SAMPLES, b"uint4 vetoWork=0;\n    " + _SAMPLES)
    sub(_CALL, b"dir,key,s,spec.w,albedo,normal,guide,vetoWork);")
    sub(_CLOSEST, b"vetoWork.z++;\n        " + _CLOSEST)
    sub(_PROPOSAL, _PROPOSAL + b"\n            vetoWork.x++;")
    sub(_TEST, b"vetoOccluded(" + _TEST + b",vetoWork)")
    # Preserve the finite checks on the computed films so visibility results
    # remain live even when the caller only requests ray counts.
    fields = b"xyw" if view == "visibility" else b"xyz"
    sub(
        _GUIDE,
        b"film[3*n+p]=packed_float3(all(isfinite(guide)) ? float3(vetoWork."
        + fields
        + b") : float3(-1.0f));",
    )
    # Keep the native entry points and bindings. Do not let any configured
    # passes average counts, interpret them as guide data or touch the LUT.
    start = text.index(b"{", text.index(_FILTER)) + 1
    end = text.index(b"\n}", start)
    text = text[:start] + b"\n    return;" + text[end:]
    start = text.index(b"    float3 base=iterations ?", text.index(_DISPLAY))
    end = text.index(b"    if(!all(isfinite(rgb))", start)
    text = text[:start] + b"    float3 rgb=film[n+p];\n" + text[end:]
    sub(b"    uchar3 bytes=relayAgX(rgb,lut);", _WIDE if view == "wide" else _BYTES)
    return text


def totals(rgb: bytes, view: str = "work") -> dict[str, int]:
    """Sum raw diagnostic RGB24 bytes, e.g. Image.open(path).tobytes() on Relay PNGs."""
    require(view in VIEWS, "Unknown veto diagnostic")
    require(isinstance(rgb, bytes) and rgb and len(rgb) % 3 == 0, "Expected RGB24 bytes")
    red, green, blue = rgb[::3], rgb[1::3], rgb[2::3]
    if view == "wide":
        low = green.translate(bytes(i & 31 for i in range(256)))
        high = green.translate(bytes(i >> 5 for i in range(256)))
        return {"shadow": sum(red) + 256 * sum(low), "closest": sum(high) + 8 * sum(blue)}
    last = "visible" if view == "visibility" else "closest"
    return {"eligible": sum(red), "shadow": sum(green), last: sum(blue)}
