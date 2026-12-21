"""Small CPU checks of Glint's prediction, grouping, and unchanged trace."""

import re
from math import hypot, pi, sqrt

import pytest

from experiments import alloy_transfer, glint_shader, relay_shader, signal_shader
from experiments.flux_boundary import gauss_legendre


@pytest.fixture(scope="module")
def inputs():
    size = alloy_transfer.SIZE
    table = alloy_transfer.source([i / size for i in range(size)]).encode()
    return {base: relay_shader.source(table, base) for base in ("joint", "tangent")}


@pytest.fixture(scope="module")
def programs(inputs):
    return {
        base: {v: glint_shader.source(data, v) for v in glint_shader.VARIANTS}
        for base, data in inputs.items()
    }


def test_controls_and_factorial(inputs, programs):
    assert glint_shader.VARIANTS == ("identity", "signal", "adaptive", "shared", "glint")
    for base, data in inputs.items():
        arms = programs[base]
        assert arms["identity"] == data
        assert arms["signal"] == signal_shader.source(data, "signal")
        assert len(set(arms.values())) == 5
        for name in ("adaptive", "shared", "glint"):
            shader = arms[name]
            assert shader == programs["joint"][name]
            assert (glint_shader.LIGHT.read_bytes() in shader) == (name != "shared")
            assert (glint_shader.SHARED.read_bytes() in shader) == (name != "adaptive")
            assert shader.count(b"inline float3 glintLamp(") == 1
            assert (b"signalNodes(" in shader) == (name == "shared")
    # Shared alone retains Signal's exact quadrature body.
    signal = programs["joint"]["signal"]
    rule = signal[signal.index(b"inline void signalNodes(") : signal.index(b"float3 trace(")]
    assert rule.replace(b"signalLamp", b"glintLamp") in programs["joint"]["shared"]


def test_reject_drift_and_double_application(inputs, programs):
    original = inputs["joint"]
    for data in (b"", original.replace(b"s<spec.z", b"s<=spec.z"), programs["joint"]["glint"]):
        with pytest.raises(ValueError, match="calibrated"):
            glint_shader.source(data, "glint")
    with pytest.raises(ValueError, match="variant"):
        glint_shader.source(original, "unknown")


@pytest.mark.parametrize("variant", ["adaptive", "shared", "glint"])
def test_only_prediction_changes(programs, variant):
    # Remove the prediction sites. The complete remaining path code must
    # agree, including sampling, visibility, MIS, sky, film and display.
    def without_prediction(data):
        trace = data[data.index(b"float3 trace(") :]
        trace = trace.replace(b",thread GlintGroup& group", b"")
        trace = trace.replace(b"normal,guide,group);", b"normal,guide);")
        return [
            line
            for line in trace.splitlines()
            if not any(
                tag in line
                for tag in (
                    b"if(!depth && !signalSplit) predicted+=",
                    b"if(!depth) glintPush(",
                    b"GlintGroup group={};",
                    b"if(group.count>0u) predicted+=glintEvaluate(",
                )
            )
        ]

    signal = programs["joint"]["signal"]
    result = programs["joint"][variant]
    assert result.startswith(signal[: signal.index(b"// Gauss-Legendre")])
    assert result.count(b".intersect(") == 2
    assert result.count(b"kernel void ") == 3
    assert without_prediction(result) == without_prediction(signal)
    assert (
        result[result.index(b"// Camera coordinates") :]
        == signal[signal.index(b"// Camera coordinates") :]
    )


def test_group_boundaries_and_multiplicity(programs):
    shader = programs["joint"]["glint"].decode()
    assert shader.count("if(!depth) glintPush(") == 1
    assert "if(group.count>0u) predicted+=glintEvaluate(group,shot);" in shader
    assert "return float(g.count)*light;" in shader
    assert "obj==g.objId && all(base==g.base)" in shader
    assert "dot(dn,dn)<=angle*angle" in shader and "dot(dg,dg)<=1.e-6f" in shader
    assert "abs(dot(dp,ng))<=2.e-5f" in shader and "nv>=0.10f" in shader
    assert "hi<=1.12f*lo" in shader
    assert shader.index("g.count++;") < shader.index("predicted+=glintEvaluate(g,shot);")
    assert shader.index("predicted+=glintEvaluate(g,shot);") < shader.index("g=GlintGroup{")
    # Even matching foreground samples cannot displace the intervening sky.
    assert "predicted+=shot[20].xyz;" in shader


def rule(fine, inner):
    source = glint_shader.LIGHT.read_text()
    if fine:
        pairs = re.findall(r"inner\?([0-9.]+)f:([0-9.]+)f;", source)
        a, b = (float(pair[0 if inner else 1]) for pair in pairs)
        return [(-a, b), (a, b), (0, 1 - 2 * b)]
    a = float(re.search(r"nodes=float3\(-([0-9.]+)f,", source)[1])
    return [(-a, 0.5), (a, 0.5)]


def test_warped_moments():
    for fine, inner in [(False, False), (True, False), (True, True)]:
        points = rule(fine, inner)
        assert sum(w for _, w in points) == pytest.approx(1)
        assert sum(w * x * x for x, w in points) == pytest.approx(1 / 3)
    semicircle = sum(w * sqrt(1 - x * x) for x, w in rule(True, True))
    assert semicircle == pytest.approx(pi / 4)


def nodes(center, width, points):
    width = max(0.001, min(4.0, width))
    a, b = (x / hypot(x, width) for x in (-0.5 - center, 0.5 - center))
    for point, mass in points:
        t = (a + b + (b - a) * point) * 0.5
        inv = 1 / sqrt(1 - t * t)
        x = center + width * t * inv
        assert -0.5 < x < 0.5
        yield x, (b - a) * width * mass * inv**3


@pytest.mark.parametrize(
    "rough,width,height,offset,count",
    [
        (0.185, 3.6, 2.15, 0.0, 9),
        (0.215, 3.1, 0.17, 0.5, 6),
        (0.285, 2.65, 0.84, 0.55, 6),
        (0.42, 0.75, 0.35, 0.0, 4),
        (0.29, 3.1, 0.84, 1.2, 4),
    ],
)
def test_normal_incidence_against_independent_area_integral(rough, width, height, offset, count):
    # Lamp parallel to surface, long axis through the mirror point. The
    # unwarped control uses a fixed 64x64 rule, no selection or lobe model.
    z = 4.0
    distance = hypot(z, offset * width)
    radius = 2 * rough**2 * distance
    q = (offset * width) ** 2 + (rough**2 * (z + distance)) ** 2
    fine = q < 0.5625 * (width**2 + height**2)
    cx = min(offset, 0.5)
    wy = hypot(radius, (offset - cx) * width) / height
    outer = rule(fine and wy < 0.75, False)
    inner = rule(fine, True)
    assert len(outer) * len(inner) == count

    def light(x, y):
        d = hypot((x - offset) * width, y * height, z)
        nl = z / d
        a2 = rough**4
        ggx = a2 / (pi * (1 - 0.5 * (1 + nl) * (1 - a2)) ** 2)
        smith = 0.5 * nl / (nl + sqrt(a2 + (1 - a2) * nl**2))
        return ggx * smith * z / d**3

    estimate = 0.0
    for y, yw in nodes(0, wy, outer):
        wx = hypot(radius, y * height, (offset - cx) * width) / width
        estimate += yw * sum(xw * light(x, y) for x, xw in nodes(cx, wx, inner))
    grid = gauss_legendre(64)
    control = sum(xw * yw * light(x / 2, y / 2) / 4 for x, xw in grid for y, yw in grid)
    assert estimate == pytest.approx(control, rel=0.03)
