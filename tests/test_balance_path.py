"""CPU checks of the private path. No Metal runtime, scene files or rendered images."""

import shutil
import subprocess
from math import acos, asin, cos, pi, sin, sqrt
from pathlib import Path

import pytest

from experiments.balance_identity import Light, Surface, transport
from experiments.flux_boundary import gauss_legendre
from experiments.flux_reference import integrate
from tests.test_lathe_geometry import SHIM

HERE = Path(__file__).resolve().parents[1] / "experiments"
PATH = (HERE / "balance_path.metal").read_text()


def clang(source, *options):
    compiler = shutil.which("clang++")
    if not compiler:
        pytest.skip("requires Clang vector extensions")
    return subprocess.run(
        [compiler, "-std=c++17", "-x", "c++", *options, "-"],
        input=source,
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout


def test_disabled_is_original_translation_unit():
    original = (HERE / "lathe_path.metal").read_text()
    flags = ("-E", "-P", "-DBALANCE_MODE=0", "-DBALANCE_ORDER=8")
    assert clang(PATH, *flags).split() == clang(original, *flags).split()


def test_visibility_and_termination_order():
    # The scalar cancellation test alone cannot detect moving a debit behind
    # a visibility check, or losing the mask bit for a null light draw.
    path = "".join(PATH.split("inline float3 path(")[1].split())
    frozen, draws = path.split("samplePair(key,s,dim+l)")
    assert "use=bounce==0" in frozen
    assert "o,axis,epsilonRay,d-sphere.w,nodes" in frozen
    assert "enabled|=1u<<l" in frozen and "radiance+=gain*credit(" in frozen

    direct, continuation = draws.split("ray=sampleDirection(")
    above = direct.split("if(dot(dir,n)<=0)continue")[1]
    before_shadow = above.split("lathe_geometry::trace<")[0]
    assert "radiance-=gain*debit(unit,response.w,omega,false)" in before_shadow

    shared_draw = continuation.split("if(b.w<=0")[0]
    assert "if(!(enabled&(1u<<l)))continue" in shared_draw
    assert "if(!inCap(q/d,r,ray))continue" in shared_draw
    assert "radiance-=shot[2*l+3].xyz*f0*debit(unit,b.w,omega,true)" in shared_draw
    assert "trace<" not in shared_draw and "break" not in shared_draw


# Reuse the geometry tests' host vector types and run Clang's constant evaluator
# on the actual scalar shader functions. No executable or temporary source files.
EXTRA = r"""
namespace metal {
using std::atan2, std::clamp, std::cos, std::floor, std::isfinite, std::sin;
using int3 = int __attribute__((ext_vector_type(3)));
float4 make4(float a) { return float4(a); }
float4 make4(float3 v, float a) { return {v.x,v.y,v.z,a}; }
float length(float2 v) { return sqrt(dot(v,v)); }
float length(float3 v) { return sqrt(dot(v,v)); }
float3 normalize(float3 v) { return v/length(v); }
float3 reflect(float3 v, float3 n) { return v-2*dot(n,v)*n; }
float3 floor(float3 v) { return {floor(v.x),floor(v.y),floor(v.z)}; }
float2 fract(float2 v) { return {v.x-floor(v.x),v.y-floor(v.y)}; }
float saturate(float v) { return clamp(v,0.0f,1.0f); }
template<class T> T mix(T a, T b, float t) { return a+(b-a)*t; }
}
#define float4(...) make4(__VA_ARGS__)
#define constant const
"""

CALLERS = r"""
void check(uint4 counts, uint key, uint s, float3 eye, float3 dir,
           const float4 *edges, const float4 *materials, const float4 *shot,
           const Body *bodies, const Node *nodes) {
    float3 a = lathe_path::path<false>(counts,key,s,eye,dir,edges,materials,shot,bodies,nodes);
    float3 b = lathe_path::path<true>(counts,key,s,eye,dir,edges,materials,shot,bodies,nodes);
}
"""


def host_source():
    def read(name):
        return (HERE / name).read_text().removeprefix("#include <metal_stdlib>")

    shade = read("lathe_shade.metal")
    # Omit the LUT and the alternative integrator, retaining the actual sampler,
    # material evaluation and planar lobe used by the conservative gate.
    helpers = shade[: shade.index("inline float3 trilinear")]
    helpers += shade[shade.index("inline uint hash32") : shade.index("template<bool tree>")]
    return SHIM + EXTRA + read("lathe_geometry.metal") + helpers + read("flux_focus.metal")


@pytest.mark.parametrize(("mode", "order"), [(0, 8), (1, 4), (2, 8), (3, 16)])
def test_both_traversals(mode, order):
    clang(
        host_source() + PATH + CALLERS,
        "-fsyntax-only",
        f"-DBALANCE_MODE={mode}",
        f"-DBALANCE_ORDER={order}",
    )


def clipped_cap_samples(light):
    """Oblique cap with center below the horizon, integrated about its own axis."""
    x, _, z = light.axis
    start = asin(-z)
    span = asin(light.radius) - start
    # theta = start + span*u^2 smooths the first contact with the horizon.
    rule = gauss_legendre(16)
    for t, wt in rule:
        u = (1 + t) / 2
        theta = start + span * u * u
        c, s = cos(theta), sin(theta)
        limit = acos(-z * c / (x * s))
        for a, wa in rule:
            phi = limit * a
            direction = (x * c - z * s * cos(phi), s * sin(phi), z * c + x * s * cos(phi))
            area = wt * span * u * s * wa * limit
            yield direction, area


def test_clipped_cap_debits_against_independent_height_integral():
    surface = Surface.material((-0.48, 0.64, 0.6), 0.72, (0.83, 0.21, 0.14), 0.57)
    light = Light((0.96, 0, -0.28), 0.8, 1, surface.f0)
    q = 1 / (2 * pi * (1 - sqrt(1 - light.radius**2)))
    expected_light = expected_bsdf = 0
    rows = []
    for direction, area in clipped_cap_samples(light):
        # Reconstruct the reflection density from the mixture, independently
        # of the shader's GGX expression. All other BSDF outcomes have zero mass
        # in this integral, including the lower hemisphere of the emitter.
        mu = direction[2]
        response = transport(surface, direction)
        mass = area * response.unit / (q**2 + response.pdf**2)
        expected_light += mass * q**2
        expected_bsdf += mass * response.pdf**2
        p = surface.p_spec
        reflection = (response.pdf - (1 - p) * mu / pi) / p
        lens = sqrt(mu**2 + surface.rough**4 * (1 - mu**2))
        rows.append(f"{{{area},{reflection},{mu},{lens},{response.pdf}}},")
    expected = integrate(surface.view, light.axis, light.radius, surface.rough)
    assert expected_light + expected_bsdf == pytest.approx(expected, abs=2e-7)
    checks = r"""
    using namespace lathe_path;
    struct Sample { double area, reflection, mu, lens, pdf; };
    constexpr Sample samples[] = {
    """
    checks += "\n".join(rows)
    checks += r"""
    };
    constexpr double contribution(bool bsdf, float omega) {
        double sum=0;
        for (auto s : samples) {
            float unit=unitResponse(s.reflection,s.mu,s.lens);
            double density=bsdf ? s.pdf : 1/omega;
            sum+=s.area*density*debit(unit,s.pdf,omega,bsdf);
        }
        return sum;
    }
    static_assert(debit(1,0,2,true)==0 && debit(1,0,2,false)==2);
    constexpr bool close(double x, double y) { return x-y>-2e-7 && x-y<2e-7; }
    """
    checks += f"""
    constexpr double light=contribution(false,{light.omega});
    constexpr double bsdf=contribution(true,{light.omega});
    static_assert(close(light,{expected_light}));
    static_assert(close(bsdf,{expected_bsdf}));
    static_assert(close(light+bsdf,{expected}));
    """
    shader = PATH.replace("inline float unitResponse(", "constexpr float unitResponse(")
    shader = shader.replace("inline float debit(", "constexpr float debit(")
    clang(
        host_source() + shader + checks,
        "-fsyntax-only",
        "-DBALANCE_MODE=1",
        "-DBALANCE_ORDER=8",
    )
