"""Conditional contributions for a fixed direction sequence in Forge's opaque tracer.

One shared trajectory, no change to material sampling, light rays or MIS. The eligible
diffuse and glossy history is applied only at a new shaded hit, after any terminal
emitter or sky contribution. An eight-path diagnostic isolates every binary history.
"""

from hashlib import sha256

from .lathe_schema import require

FUSION = "ea6d2dce7c16fb9c70dba08176609d778a9a6258f35a77ed351efcf758a6a812"
MODES = {"full": 2, "deep": 3, "two": 2, "budget": 3, "word": 3, "identity": 3}
SPLIT = b"""float4 scatterParts(thread const Finish& m,float3 wi,thread float3& glossyTerm) {
    glossyTerm=float3(0);"""
ENTRY = b"""float4 response(thread const Finish& m,float3 wi) {
    float3 unused;
    return scatterParts(m,wi,unused);
}

struct Lamp {"""
ARRIVE = b"""        if(depth==n) break;
        T=pure+mixed;
        if(all(T==0.0f)) break;"""
COUNT = b"""
        // F_0 and F_1 store histories with zero and one diffuse event. Once
        // two glossy events have occurred F_0 cannot propagate as glossy.
        if(depth<3u) {
            float3 G=glossyTerm/r.w;
            float3 D=(mat.kd*(dot(mat.n,dir)/pi))/r.w;
            mixed=mixed*G+pure*D;
            pure=depth<2u ? pure*G : float3(0);
        }"""
WORD = b"""
        // Diagnostic. Select exactly one label per step. Multiplying by two
        // recovers each allowed prefix when averaging over all eight words.
        if(depth<3u) {
            const bool useDiffuse=((WORD_ID >> depth)&1u)!=0u;
            float3 selected=useDiffuse ? mat.kd*(dot(mat.n,dir)/pi) : glossyTerm;
            diffuseCount+=uint(useDiffuse);
            glossyCount+=uint(!useDiffuse);
            activeThroughput=(diffuseCount<=1u && glossyCount<=2u)
                ? T*(selected/r.w)*2.0f : float3(0);
        }"""


def source(program: bytes, policy: str, word: int = 0) -> bytes:
    require(type(program) is bytes and sha256(program).hexdigest() == FUSION, "Unexpected shader")
    require(policy in MODES, "Unknown lobe policy")
    require(type(word) is int and 0 <= word < 8 and (policy == "word" or not word), "Invalid word")
    if policy in ("deep", "full"):
        return program

    def replace(old, new):
        nonlocal program
        require(program.count(old) == 1, "Unexpected lobe anchor")
        program = program.replace(old, new)

    replace(b"float4 response(thread const Finish& m,float3 wi) {", SPLIT)
    ret = b"    return float4(spec+m.kd*(nl/pi),pdf);"
    replace(ret, b"    glossyTerm=spec;\n" + ret)
    replace(b"struct Lamp {", ENTRY)
    replace(
        b"        float4 r=response(mat,dir);",
        b"        float3 glossyTerm;\n        float4 r=scatterParts(mat,dir,glossyTerm);",
    )
    if policy == "identity":
        return program

    title = b"    float3 L=0,T=1;"
    cap = b"        if(depth==n) break;"
    flow = b"        T*=r.xyz/r.w;"
    if policy == "word":
        replace(
            title,
            title + b"\n    uint diffuseCount=0,glossyCount=0;\n    float3 activeThroughput=1;",
        )
        replace(cap, ARRIVE.replace(b"pure+mixed", b"activeThroughput"))
        addition = WORD.replace(b"WORD_ID", f"{word}u".encode())
    else:
        replace(title, title + b"\n    float3 pure=1,mixed=0;")
        replace(cap, ARRIVE)
        addition = COUNT
    replace(flow, addition + b"\n" + flow)
    return program
