"""Small CPU checks on public shader generators, no scene, renderer or GPU."""

import io
import re
from contextlib import nullcontext
from math import atan, hypot, pi, sqrt, tan
from pathlib import Path

import pytest

from experiments import alloy_transfer, relay_shader, signal_shader
from experiments.flux_boundary import gauss_legendre


@pytest.fixture(scope="module")
def calibrated():
    size = alloy_transfer.SIZE
    return alloy_transfer.source([i / (size - 1) for i in range(size)]).encode()


@pytest.fixture(scope="module")
def inputs(calibrated):
    return {base: relay_shader.source(calibrated, base) for base in ("joint", "tangent")}


@pytest.fixture(scope="module")
def programs(inputs):
    return {
        base: {v: signal_shader.source(data, v) for v in signal_shader.VARIANTS}
        for base, data in inputs.items()
    }


def test_variants(inputs, programs):
    variants = signal_shader.VARIANTS
    assert len(set(variants)) == len(variants) <= 5
    assert set(variants) == {"identity", "split", "local", "transfer", "signal"}
    for base, original in inputs.items():
        assert programs[base]["identity"] == original
        assert len(set(programs[base].values())) == len(variants)
    for v in variants[1:]:
        data = programs["joint"][v]
        assert data == programs["tangent"][v]
        for option in ("split", "local", "transfer"):
            flag = f"constant bool signal{option.title()} = {str(option == v).lower()};"
            assert flag.encode() in data
        # Only the switches vary between the experimental kernels.
        assert data.replace(b" = true;", b" = false;") == programs["joint"]["signal"]


def bindings(shader):
    return {
        name: re.findall(rb"(\w+) \[\[buffer\((\d+)\)\]\]", signature)
        for name, signature in re.findall(rb"kernel void (\w+)\((.*?)\) \{", shader, re.DOTALL)
    }


def test_trace_and_binary_protocol(inputs, programs):
    base, shader = inputs["joint"], programs["joint"]["signal"]
    assert set(bindings(shader)) == {b"relay_filter", b"relay_display", b"alloy_trace"}
    assert bindings(base) == bindings(shader)
    assert b"sizeof(SignalFilm)==48" in shader and b"sizeof(SignalPair)==12" in shader
    assert b"packed_float3 raw, guide;" in shader
    assert b"packed_half3 normal, predicted, direct, blocked;" in shader
    assert b"packed_half3 transfer, indirect;" in shader
    assert shader.startswith(base.split(b"float3 trace(")[0])
    assert shader.count(b".intersect(") == 2
    assert shader.count(b"trace(scene,") == 1
    for pattern in (
        rb"\w+\.intersect\(ray\(.*?scene,0xff\)",
        rb"pairSample\(key,s,.*?\)",
        rb"for\(uint (?:depth|s|j)=.*?\) \{",
        rb"uint key=scramble.*?;",
        rb"dir=sampleRay.*?;",
        rb"uint n=1\+min.*?;",
    ):
        before = re.findall(pattern, base[base.index(b"float3 trace(") :])
        after = re.findall(pattern, shader[shader.index(b"float3 trace(") :])
        assert before and before == after
    assert b"if(depth==n) break;" in shader
    assert b"film[p].raw=packed_float3(color*inv);" in shader
    assert b"float3 rgb=f.raw;\n    if(iterations)" in shader
    assert b"float3 budget=" not in shader and b"signedDetail" not in shader
    assert (
        shader.split(b"atomic_fetch_or_explicit")[1] == base.split(b"atomic_fetch_or_explicit")[1]
    )
    assert (
        base[base.index(b"inline uchar3 relayAgX") : base.index(b"kernel void relay_display")]
        in shader
    )


def test_visible_and_blocked_mis_accounting(programs):
    body = programs["joint"]["signal"].decode().split("float3 trace(")[1]
    continuation, surface = body.split("if(depth==n) break;")
    assert "area.covers(origin,dir,depth==1?200.0f:limit,t)" in continuation
    assert "weight(prior,area.pdf(dir,t*t))" in continuation
    assert continuation.index("if(t<limit)") < continuation.index("L+=T*k;")
    assert "if(depth==1) direct+=T*k;" in continuation
    assert "else if(depth==1) blocked+=T*k;" in continuation
    assert "if(!depth && !signalSplit) predicted+=signalLamp(mat,a,origin,ng)" in surface
    assert surface.index("signalLamp(mat,") < surface.index("pairSample(key,s,dim+j)")
    before, after = surface.split("shadow.intersect(")
    assert "weight(pdf,r.w)/pdf" in before
    assert "if(!depth) blocked+=r.xyz*k;" in after.split("continue;")[0]
    assert "if(!depth) direct+=r.xyz*k;" in after.split("continue;")[1]
    assert "tap.indirect=float3(f.raw)-tap.numerator;" in after
    assert "tap.numerator+float3(half3(f.blocked))" in after
    assert "num+=weightD*v.numerator;" in after and "den+=weightD*v.denominator;" in after
    assert "signalRatio(num,den)" in after


def test_reject_unexpected_source(inputs, calibrated, programs):
    data = inputs["joint"]
    for bad in (
        b"",
        calibrated,
        relay_shader.source(calibrated, "wide"),
        data.replace(b"s<spec.z", b"s<=spec.z"),
        data.replace(b"weight(prior,", b"weight(0,"),
        data.replace(b"0.000000000h", b"2.000000000h"),
        data.replace(b"0.000000000h", b"?.000000000h"),
        data + data,
        programs["joint"]["signal"],
    ):
        with pytest.raises(ValueError, match="calibrated"):
            signal_shader.source(bad, "signal")
    with pytest.raises(ValueError, match="variant"):
        signal_shader.source(data, "unknown")


def test_cli_exclusive_writes(inputs, programs, monkeypatch):
    src, dest = Path("joint.metal"), Path("new")
    original = Path.open
    created, emitted = [], {}

    def fake_open(path, mode="r", *args, **kwargs):
        if path == src:
            assert mode == "rb"
            return io.BytesIO(inputs["joint"])
        if path.parent != dest:
            return original(path, mode, *args, **kwargs)
        assert created == [dest] and mode == "xb" and path not in emitted
        emitted[path] = io.BytesIO()
        return nullcontext(emitted[path])

    monkeypatch.setattr(Path, "mkdir", lambda path: created.append(path))
    monkeypatch.setattr(Path, "open", fake_open)
    signal_shader.main([str(src), str(dest)])
    assert {path: stream.getvalue() for path, stream in emitted.items()} == {
        dest / f"{v}.metal": body for v, body in programs["joint"].items()
    }


def test_visibility_is_an_energy_ratio():
    # One channel, first pass. Scale the local shape with shared evidence.
    # Pool weighted energies before division. A mean of per-pixel
    # ratios would give 0.5 instead of 0.1 in the partial visibility example.
    def predict(shape, taps):
        den = sum(w * (d + b) for w, d, b in taps)
        return shape * sum(w * d for w, d, _ in taps) / den if den else 0

    assert predict(75, [(4, 0.01, 0), (1, 20, 0)]) == pytest.approx(75)
    assert predict(75, [(4, 0, 0), (1, 0, 0)]) == 0
    assert predict(75, [(4, 0, 1), (1, 0, 3)]) == 0
    assert predict(75, [(1, 0.1, 0), (1, 0, 0.9)]) == pytest.approx(7.5)


def nodes(center, width, rule, upper=0.5):
    width = max(0.01, min(4, width))
    lo = atan((-0.5 - center) / width)
    span = atan((upper - center) / width) - lo
    for t, wt in rule:
        u = tan(lo + t * span)
        yield center + width * u, wt * span * width * (1 + u * u)


@pytest.mark.parametrize(
    "rough,offset,nv",
    [
        (0.185, 0, 1),
        (0.215, 0.45, 1),
        (0.285, 0.55, 1),
        (0.42, -0.2, 1),
        (0.20, 0, 0.1),
        (0.285, 0, 0.2),
    ],
)
def test_rectangle_quadrature(rough, offset, nv):
    # Scalar specialization of signalLamp. Compare actual node constants
    # against an independent unwarped area rule. The light faces the
    # mirror ray and slides along the incidence plane by offset widths.
    text = (signal_shader.HERE / "signal_light.metal").read_text()
    tables = re.findall(r"float4\(([0-9.f,]+)\)", text)
    assert len(tables) == 2
    rule = tuple(zip(*([float(x[:-1]) for x in t.split(",")] for t in tables), strict=True))
    width, height, z = 3.1, 0.84, 4.0
    radius = 2 * rough**2 * nv * hypot(z, offset * width)
    sine = sqrt(1 - nv**2)

    def response(x, y):
        dx = (x - offset) * width
        distance = hypot(dx, y * height, z)
        nl = (nv * z - sine * dx) / distance
        if nl <= 0:
            return 0
        vl = ((2 * nv**2 - 1) * z - 2 * nv * sine * dx) / distance
        nh2 = (nv + nl) ** 2 / (2 + 2 * vl)
        a2 = rough**4
        distribution = a2 / (pi * (1 - nh2 * (1 - a2)) ** 2)
        lv = sqrt(a2 + (1 - a2) * nv**2)
        smith = nl / (2 * (nl * lv + nv * sqrt(a2 + (1 - a2) * nl**2)))
        return distribution * smith * z / distance**3

    upper = min(0.5, offset + z * nv / (sine * width)) if sine else 0.5
    cx = max(-0.5, min(upper, offset))
    warped = 0
    for y, yw in nodes(0, radius / height, rule):
        wx = hypot(radius, y * height, nv * width * (cx - offset)) / (nv * width)
        for x, xw in nodes(cx, wx, rule, upper):
            assert -0.5 < x < upper and -0.5 < y < 0.5 and xw * yw > 0
            warped += xw * yw * response(x, y)
    control = gauss_legendre(64)
    reference = sum(xw * yw * response(x / 2, y / 2) / 4 for x, xw in control for y, yw in control)
    assert warped == pytest.approx(reference, rel=0.01)
