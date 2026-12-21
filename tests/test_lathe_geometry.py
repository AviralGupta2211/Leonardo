"""Run the Metal intersection functions as CPU code with Clang vector types."""

import math
import runpy
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "experiments" / "lathe_geometry.metal"
pack_nodes = runpy.run_path(str(SOURCE.with_name("lathe_bvh.py")))["pack_nodes"]

SHIM = r"""
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace metal {
using uint = unsigned;
using uint4 = uint __attribute__((ext_vector_type(4)));
using float2 = float __attribute__((ext_vector_type(2)));
using float3 = float __attribute__((ext_vector_type(3)));
using float4 = float __attribute__((ext_vector_type(4)));
using std::min, std::max, std::abs, std::sqrt, std::copysign, std::fma;
float2 make2(float a) { return float2(a); }
float2 make2(float a, float b) { return {a,b}; }
float3 make3(float a) { return float3(a); }
float3 make3(float2 a, float b) { return {a.x,a.y,b}; }
float3 make3(float a, float b, float c) { return {a,b,c}; }
float3 min(float3 a, float3 b) { return {min(a.x,b.x), min(a.y,b.y), min(a.z,b.z)}; }
float3 max(float3 a, float3 b) { return {max(a.x,b.x), max(a.y,b.y), max(a.z,b.z)}; }
float2 fma(float2 a, float2 b, float2 c) {
    return {fma(a.x,b.x,c.x), fma(a.y,b.y,c.y)};
}
float3 fma(float3 a, float3 b, float3 c) {
    return {fma(a.x,b.x,c.x), fma(a.y,b.y,c.y), fma(a.z,b.z,c.z)};
}
float dot(float2 a, float2 b) { return a.x*b.x + a.y*b.y; }
float dot(float3 a, float3 b) { return a.x*b.x + a.y*b.y + a.z*b.z; }
float3 cross(float3 a, float3 b) { return a.yzx*b.zxy - a.zxy*b.yzx; }
float rsqrt(float a) { return 1.0f/sqrt(a); }
float2 normalize(float2 a) { return a * rsqrt(dot(a,a)); }
}
#define device
#define thread
#define float2(...) make2(__VA_ARGS__)
#define float3(...) make3(__VA_ARGS__)
"""

CASES = r"""
static_assert(sizeof(Body) == 64);
static_assert(sizeof(Node) == 48);
const float3 X = {1,0,0}, Y = {0,1,0}, Z = {0,0,1}, O = {0,0,0};
const float4 identity = {1,0,0,0};

void near(float got, float want) {
    if (!(abs(got-want) < 2e-5f)) {
        fprintf(stderr, "got %.9g, expected %.9g\n", got, want);
        std::exit(1);
    }
}
void near(float3 got, float3 want) {
    for (int i = 0; i < 3; ++i) near(got[i], want[i]);
}

struct Scene {
    const Body *b;
    const float4 *e;
    uint n = 1;

    Hit ray(float3 p, float3 d, int id, float t, float lo = 0, float hi = 100) {
        Hit h = closest(b, e, n, p, d, lo, hi);
        if (h.id != id) {
            fprintf(stderr, "ray (%g,%g,%g) + t*(%g,%g,%g) in (%g,%g): got %d at %g, expected %d\n",
                    p.x,p.y,p.z,d.x,d.y,d.z,lo,hi,h.id,h.t,id);
            std::exit(1);
        }
        near(h.t, t);
        assert(occluded(b, e, n, p, d, lo, hi) == (id >= 0));
        return h;
    }
};

void compareTraversal() {
    uint n, count;
    Body bodies[128];
    float4 edges[128*96];
    Node nodes[255];
    assert(fread(&n, sizeof(uint), 1, stdin) == 1 && n <= 128);
    assert(fread(&count, sizeof(uint), 1, stdin) == 1 && count <= 128*96);
    assert(fread(bodies, sizeof(Body), n, stdin) == n);
    assert(fread(edges, sizeof(float4), count, stdin) == count);
    assert(fread(nodes, sizeof(Node), 2*n-1, stdin) == 2*n-1);
    uint hits = 0;
    for (int i = 0; i < 2048; ++i) {
        float3 p = {float(i%19-9), float(i/19%17-8), float(i/323-3)};
        float3 v = bodies[i%n].center.xyz - p;
        float3 d = (i%5 == 0 || dot(v,v) == 0) ? -Z : v*rsqrt(dot(v,v));
        float lo = i%2 ? 0.001f : 0, hi = i%3 ? 4 : 100;
        Hit ref = closest(bodies, edges, n, p, d, lo, hi);
        Hit h = closest(bodies, edges, n, p, d, lo, hi, nodes);
        assert(h.id == ref.id);
        near(h.t, ref.t);
        near(h.local, ref.local);
        near(h.normal, ref.normal);
        bool shadow = occluded(bodies, edges, n, p, d, lo, hi);
        assert(shadow == (ref.id >= 0));
        assert(occluded(bodies, edges, n, p, d, lo, hi, nodes) == shadow);
        hits += shadow;
    }
    assert(hits > 0 && hits < 2048);
}

int main() {
    // A solid cylinder and a translated, rotated tube with a different edge offset.
    const float4 edges[] = {
        {0,-1,2,-1}, {2,-1,2,1}, {2,1,0,1}, {0,1,0,-1},
        {1,-1,2,-1}, {2,-1,2,1}, {2,1,1,1}, {1,1,1,-1}
    };
    const float s = sqrt(0.5f);
    const Body bodies[] = {
        {{}, identity, {2,-1,1,0}, {0,4,0,0}},
        {{5,0,0,0}, {s,0,s,0}, {2,-1,1,0}, {4,4,0,0}}
    };
    Scene solid{bodies, edges}, both{bodies, edges, 2}, tube{bodies+1, edges};
    near(solid.ray(3*Z,-Z,0,2).normal, Z);
    near(solid.ray(-3*Z,Z,0,2).normal, -Z);
    near(solid.ray(O,X,0,2).normal, X);
    near(solid.ray((2.0f+1.0f/8192)*X, Z-X/4096, 0, 0.5f).normal, X);
    near(solid.ray(3*X,-X,0,5,1.1f).normal, -X);
    near(solid.ray(3*X+2*Y,-X,0,3).normal, Y);
    solid.ray(3*X+2.001f*Y,-X,-1,100);
    solid.ray(3*X,-X,-1,1,0,1);
    solid.ray(3*X,-X,-1,4,1,4);
    solid.ray(3*Z,X,-1,100);
    tube.ray(9*X,-X,-1,100);
    Hit cap = both.ray(9*X+1.5f*Y,-X,1,3);
    near(cap.local, 1.5f*Y+Z);
    near(cap.normal, X);
    near(tube.ray(5*X,-Z,0,1).normal, Z);
    near(both.ray(9*X,-X,0,7).normal, X);

    // Reversed traversal of coincident leaves on a parallel slab boundary.
    const Body duplicates[] = {bodies[0], bodies[0]};
    const Node reversed[] = {
        {{-2,-2,-1,0}, {2,2,1,0}, {3,0xffffffffu,0,0}},
        {{-2,-2,-1,0}, {2,2,1,0}, {2,1,0,0}},
        {{-2,-2,-1,0}, {2,2,1,0}, {3,0,0,0}},
    };
    assert(closest(duplicates,edges,2,3*X+2*Y,-X,0,10,reversed).id == 0);
    assert(occluded(duplicates,edges,2,3*X+2*Y,-X,0,10,reversed));
    assert(!occluded(duplicates,edges,2,3*X+2*Y,-X,0,3,reversed));

    // Cone with apex at z=2. Include the double root, a tangent, the
    // generator-parallel linear case and an inside-out crossing.
    const float4 cone[] = {{0,0,2,0}, {2,0,0,2}, {0,2,0,0}};
    const Body body = {{}, identity, {2,0,2,0}, {0,3,0,0}};
    Scene tip{&body, cone};
    near(tip.ray(4*Z,-Z,0,2).normal, Z);
    near(tip.ray(3*X+Y+Z,-X,0,3).normal, s*(Y+Z));
    near(tip.ray(Z,s*(X+Z),0,s).normal, s*(X+Z));
    near(tip.ray(0.5f*X+3*Z,-Z,0,1.5f).normal, s*(X+Z));
    near(tip.ray(0.5f*X+1.75f*Z,-Z,0,0.25f).normal, s*(X+Z));
    tip.ray(3*Z,X,-1,100);

    const float4 shallow[] = {{0,0,2,0}, {2,0,2,1}, {2,1,0,1.000001f}, {0,1.000001f,0,0}};
    const Body disk = {{}, identity, {2,0,1.000001f,0}, {0,4,0,0}};
    Scene lid{&disk, shallow};
    near(lid.ray(X+4*Z,-Z,0,3).normal, Z);
    lid.ray(2.1f*X+4*Z,-Z,-1,100);
    compareTraversal();
}
"""


def _scene():
    profile = [[0, -1], [0.8, -1], [0.8, 0], [0.3, 1.2], [0, 1.2]]
    objects = []
    for i in range(12):
        a = i * 0.37
        s = math.sin(a) / math.sqrt(2)
        pose = [3 * (i % 4) - 4, 3 * (i // 4) - 3, i % 2, math.cos(a), s, 0, s]
        objects.append({"profile": profile, "poses": [[0, 0, 0, 1, 0, 0, 0]] * 95 + [pose]})
    return objects


def test_packed_nodes():
    objects = _scene()
    single = pack_nodes(objects[:1], 1)
    assert len(single) == 48
    assert struct.unpack("<8f4I", single) == pytest.approx(
        (-0.8, -0.8, -1, 0, 0.8, 0.8, 1.2, 0, 1, 0, 0, 0), abs=1e-5
    )
    nodes = list(struct.iter_unpack("<8f4I", pack_nodes(objects, 96)))
    assert len(nodes) == 2 * len(objects) - 1
    leaves = []

    def visit(i):
        node = nodes[i]
        end, body, _, _ = node[8:]
        if body == 0xFFFFFFFF:
            right = visit(i + 1)
            assert visit(right) == end
            for child in (nodes[i + 1], nodes[right]):
                for k in range(3):
                    assert node[k] <= child[k] <= child[k + 4] <= node[k + 4]
        else:
            assert end == i + 1
            leaves.append(body)
            for k, c in enumerate(objects[body]["poses"][-1][:3]):
                assert node[k] < c < node[k + 4]
        return end

    assert visit(0) == len(nodes)
    assert sorted(leaves) == list(range(len(objects)))


def test_sideways_bounds_and_capacity():
    # The local z range becomes the world x range after this quarter turn.
    s = math.sqrt(0.5)
    obj = _scene()[0]
    obj["poses"][0] = [3, 0, 0, s, 0, s, 0]
    packed = pack_nodes([obj] * 128, 1)
    assert len(packed) == 255 * 48
    bounds = struct.unpack_from("<8f", packed)
    assert bounds == pytest.approx((2, -0.8, -0.8, 0, 4.2, 0.8, 0.8, 0), abs=2e-5)
    assert struct.unpack_from("<4I", packed, 32) == (255, 0xFFFFFFFF, 0, 0)


def _buffers(objects):
    bodies, edges = bytearray(), bytearray()
    for obj in objects:
        pose = obj["poses"][-1]
        profile = obj["profile"]
        bodies.extend(
            struct.pack(
                "<12f4I",
                *pose[:3],
                0,
                *pose[3:],
                0.8,
                -1,
                1.2,
                0,
                len(edges) // 16,
                len(profile),
                0,
                0,
            )
        )
        for a, b in zip(profile, profile[1:] + profile[:1], strict=True):
            edges.extend(struct.pack("<4f", *a, *b))
    header = struct.pack("<2I", len(objects), len(edges) // 16)
    return header + bodies + edges + pack_nodes(objects, 96)


@pytest.mark.skipif(not shutil.which("clang++"), reason="requires Clang vector extensions")
def test_lathe_geometry(tmp_path):
    binary = tmp_path / "lathe_geometry"
    source = SOURCE.read_text().removeprefix("#include <metal_stdlib>")
    subprocess.run(
        ["clang++", "-std=c++17", "-O2", "-x", "c++", "-", "-o", str(binary)],
        input=SHIM + source + CASES,
        text=True,
        check=True,
    )
    subprocess.run([binary], input=_buffers(_scene()), check=True)
