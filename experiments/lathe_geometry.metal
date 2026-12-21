#include <metal_stdlib>
using namespace metal;

struct Body {
    float4 center;
    float4 q;       // scalar first: (w, x, y, z)
    float4 bounds;  // max radius, min z, max z, unused
    uint4 info;     // first edge, edge count, material, unused
};

struct Hit {
    float t;
    int id;
    float3 normal;
    float3 local;
};

// Preorder. info.x skips the complete subtree, info.y is the original
// body index for a leaf and UINT_MAX for an internal node.
struct Node {
    float4 low, high;
    uint4 info;
};

namespace lathe_geometry {

inline float3 rotate(float w, float3 v, float3 p) {
    float3 t = 2.0f * cross(v, p);
    return p + w * t + cross(v, t);
}

inline float det(float2 p, float2 d) {
    return p.x * d.y - p.y * d.x;
}

// Clip the search interval to the finite enclosing cylinder. Compute the
// distance to its axis by the 2D determinant to retain grazing chords.
inline bool clipCylinder(float3 o, float3 d, float3 bounds, float speed2,
                         float pad, thread float& lo, thread float& hi) {
    float z0 = bounds.y - pad - o.z;
    float z1 = bounds.z + pad - o.z;
    if (abs(d.z) > 1.0e-18f) {
        float inv = 1.0f / d.z;
        lo = max(lo, min(z0 * inv, z1 * inv));
        hi = min(hi, max(z0 * inv, z1 * inv));
        if (lo > hi) return false;
    } else if (z0 > 0.0f || z1 < 0.0f) {
        return false;
    }

    float r = bounds.x + pad;
    if (speed2 < 1.0e-30f) return dot(o.xy, o.xy) <= r * r;
    float h = det(o.xy, d.xy);
    float disc = fma(speed2, r * r, -h * h);
    if (disc < 0.0f) return false;
    float b = -dot(o.xy, d.xy);
    float span = sqrt(disc);
    float inv = 1.0f / speed2;
    lo = max(lo, (b - span) * inv);
    hi = min(hi, (b + span) * inv);
    return lo <= hi;
}

// a*x^2 + 2*b*x + c = 0. The second root uses the product of the
// roots to avoid cancellation. A ray parallel to a cone generator can
// give a linear equation. Coincident lines have no isolated crossing.
inline bool roots(float a, float b, float c, float disc, float scale,
                  thread float2& pair) {
    if (abs(a) < 1.0e-30f) {
        if (abs(b) < 1.0e-30f) return false;
        pair = float2(-0.5f * c / b);
        return true;
    }
    if (disc < -5.0e-7f * scale) return false;
    if (disc <= 0.0f) {
        pair = float2(-b / a);
        return true;
    }
    float q = -b - copysign(sqrt(disc), b);
    float x = q / a, y = c / q;
    pair = float2(min(x, y), max(x, y));
    return true;
}

// Solve |p + x*v| = r + x*s. The determinant form of the discriminant
// avoids subtracting two large, nearly equal values near a cone tip.
inline bool cone(float2 p, float2 v, float r, float s, thread float2& pair) {
    float2 m = r * v - s * p;
    float h = det(p, v);
    float scale = dot(m, m);
    return roots(dot(v, v) - s * s, dot(p, v) - r * s, dot(p, p) - r * r,
                 scale - h * h, scale, pair);
}

inline float3 outward(float3 p, float2 edge) {
    // CCW profile in (radius, z) has exterior on the right.
    float r2 = dot(p.xy, p.xy);
    if (edge.y == 0.0f || r2 == 0.0f)
        return float3(0.0f, 0.0f, copysign(1.0f, -edge.x));
    float2 n = normalize(float2(edge.y, -edge.x));
    return float3(p.xy * (n.x * rsqrt(r2)), n.y);
}

inline float inverseDirection(float x) {
    return abs(x) < 1.0e-18f ? 0.0f : 1.0f / x;
}

inline bool inBox(device const Node& node, float3 origin, float3 inv,
                  float tMin, float tMax) {
    float3 low = node.low.xyz - origin, high = node.high.xyz - origin;
    float3 a = low * inv, b = high * inv;
    float3 enter = min(a, b), leave = max(a, b);
    // Parallel rays on a slab boundary are inside. Avoid 0 * infinity.
    for (uint k = 0; k < 3; ++k) {
        if (inv[k] == 0.0f) {
            if (low[k] > 0.0f || high[k] < 0.0f) return false;
        } else {
            tMin = max(tMin, enter[k]);
            tMax = min(tMax, leave[k]);
        }
    }
    return tMin <= tMax;
}

template <bool anyHit, bool useBVH>
inline Hit trace(device const Body* bodies, device const float4* edges, uint count,
                 float3 origin, float3 direction, float tMin, float tMax,
                 device const Node* nodes) {
    Hit hit = {tMax, -1, float3(0.0f), float3(0.0f)};
    float2 winner = float2(0.0f);
    if (count == 0 || tMin >= tMax) return hit;
    float3 invDir = float3(inverseDirection(direction.x), inverseDirection(direction.y),
                           inverseDirection(direction.z));
    uint limit = useBVH ? 2 * count - 1 : count;
    for (uint next = 0; next < limit;) {
        uint i = next++;
        if (useBVH) {
            device const Node& node = nodes[i];
            if (!inBox(node, origin, invDir, tMin, hit.t)) {
                next = node.info.x;
                continue;
            }
            i = node.info.y;
            if (i == 0xffffffffu) continue;
        }
        device const Body& body = bodies[i];
        // Shift to the point on the line nearest the body origin. This
        // also gives a cheap rejection before rotating either vector.
        float3 delta = origin - body.center.xyz;
        float mid = -dot(delta, direction);
        float3 offset = fma(direction, float3(mid), delta);
        float3 bounds = body.bounds.xyz;
        float height = max(abs(bounds.y), abs(bounds.z));
        float sphere2 = bounds.x * bounds.x + height * height;
        if (dot(offset, offset) > sphere2 * 1.00001f) continue;
        // For nearby origins a shift can round away a small radial gap
        // that matters when the ray is nearly parallel to a side wall.
        if (abs(mid) <= max(bounds.x, height)) {
            mid = 0.0f;
            offset = delta;
        }

        float4 q = body.q;
        float3 p = rotate(q.x, -q.yzw, offset);
        float3 d = rotate(q.x, -q.yzw, direction);
        float speed2 = dot(d.xy, d.xy);
        float lo = tMin - mid, hi = hit.t - mid;
        float pad = 5.0e-7f * (1.0f + max(bounds.x, height));
        if (!clipCylinder(p, d, bounds, speed2, pad, lo, hi)) continue;

        // Reject edges outside the clipped ray's (r,z) rectangle. Radius
        // is minimized at the projected axis or the nearer endpoint.
        float z0 = fma(d.z, lo, p.z), z1 = fma(d.z, hi, p.z);
        float lowZ = min(z0, z1) - pad, highZ = max(z0, z1) + pad;
        float b = dot(p.xy, d.xy);
        float h = det(p.xy, d.xy);
        float invSpeed2 = 1.0f / max(speed2, 1.0e-30f);
        float axisT = -b * invSpeed2;
        float2 innerXY = fma(d.xy, float2(min(max(axisT, lo), hi)), p.xy);
        float2 outerXY = fma(d.xy, float2(axisT < 0.5f * (lo + hi) ? hi : lo), p.xy);
        float lowR = sqrt(dot(innerXY, innerXY)) - pad;
        float highR = sqrt(dot(outerXY, outerXY)) + pad;
        uint end = body.info.x + body.info.y;
        for (uint j = body.info.x; j < end; ++j) {
            float4 e = edges[j];
            float bottom = min(e.y, e.w), top = max(e.y, e.w);
            float rMin = min(e.x, e.z), rMax = max(e.x, e.z);
            if (top < lowZ || bottom > highZ || rMax < lowR || rMin > highR || rMax == 0.0f)
                continue;
            float dr = e.z - e.x, dz = e.w - e.y;
            float t;
            if (dz == 0.0f) {
                // A radial edge sweeps out a disk or an annulus.
                if (abs(d.z) < 1.0e-18f) continue;
                t = (e.y - p.z) / d.z;
                float2 xy = fma(d.xy, float2(t), p.xy);
                float radius2 = dot(xy, xy);
                float inner = max(0.0f, rMin - pad);
                float outer = rMax + pad;
                if (radius2 < inner * inner || radius2 > outer * outer) continue;
            } else {
                float2 pair, coord;
                if (dr == 0.0f) {
                    float radius2 = e.x * e.x;
                    float scale = speed2 * radius2;
                    float disc = scale - h * h;
                    if (speed2 < 1.0e-30f || disc < -5.0e-7f * scale) continue;
                    // Reuse the projected axis for every cylinder. Nearly
                    // axial rays can put it far outside the body, where
                    // subtracting the half chord would lose precision.
                    if (abs(axisT) <= 2.0f * max(bounds.x, height)) {
                        float span = sqrt(max(0.0f, disc)) * invSpeed2;
                        pair = float2(axisT - span, axisT + span);
                    } else {
                        float large = max(abs(p.x), abs(p.y));
                        float small = min(abs(p.x), abs(p.y));
                        float gap = fma(large, large, fma(small, small, -radius2));
                        if (!roots(speed2, b, gap, disc, scale, pair)) continue;
                    }
                    coord = fma(pair, float2(d.z), float2(p.z));
                } else if (abs(dr * d.z) > abs(dz)) {
                    // Parameterize shallow cones by edge fraction u. This
                    // keeps both roots distinct even for almost flat caps.
                    float base = (e.y - p.z) / d.z;
                    float step = dz / d.z;
                    float2 xy = fma(d.xy, float2(base), p.xy);
                    if (!cone(xy, d.xy * step, e.x, dr, pair)) continue;
                    if (step < 0.0f) pair = pair.yx;
                    coord = fma(pair, float2(dr), float2(e.x));
                    bottom = rMin;
                    top = rMax;
                    pair = fma(pair, float2(step), float2(base));
                } else {
                    float inv = 1.0f / dz;
                    float r = fma((p.z - e.y) * inv, dr, e.x);
                    float s = dr * d.z * inv;
                    if (!cone(p.xy, d.xy, r, s, pair)) continue;
                    // Clip on the longer profile dimension. A z tolerance
                    // alone would admit the mirrored cone for tiny dz.
                    if (abs(dr) > abs(dz)) {
                        coord = fma(pair, float2(s), float2(r));
                        bottom = rMin;
                        top = rMax;
                    } else {
                        coord = fma(pair, float2(d.z), float2(p.z));
                    }
                }
                // Both sides are visible. The first crossing can be outside
                // the finite edge or behind a ray starting inside the solid.
                if (mid + pair.x > tMin && coord.x >= bottom - pad && coord.x <= top + pad) {
                    t = pair.x;
                } else {
                    t = pair.y;
                    if (coord.y < bottom - pad || coord.y > top + pad) continue;
                }
            }
            // Keep the same body for exact ties in either traversal order.
            float worldT = mid + t;
            if (!(worldT > tMin && (worldT < hit.t || (worldT == hit.t && int(i) < hit.id))))
                continue;
            hit.id = int(i);
            if (anyHit) return hit;
            hit.t = worldT;
            hit.local = fma(d, float3(t), p);
            winner = float2(dr, dz);
        }
    }
    if (!anyHit && hit.id >= 0) {
        float4 q = bodies[hit.id].q;
        hit.normal = rotate(q.x, q.yzw, outward(hit.local, winner));
    }
    return hit;
}

} // namespace lathe_geometry

inline Hit closest(device const Body* bodies, device const float4* edges, uint count,
                   float3 origin, float3 direction, float tMin, float tMax) {
    return lathe_geometry::trace<false, false>(bodies, edges, count, origin, direction,
                                               tMin, tMax, nullptr);
}

inline bool occluded(device const Body* bodies, device const float4* edges, uint count,
                     float3 origin, float3 direction, float tMin, float tMax) {
    return lathe_geometry::trace<true, false>(bodies, edges, count, origin, direction,
                                              tMin, tMax, nullptr).id >= 0;
}

inline Hit closest(device const Body* bodies, device const float4* edges, uint count,
                   float3 origin, float3 direction, float tMin, float tMax,
                   device const Node* nodes) {
    return lathe_geometry::trace<false, true>(bodies, edges, count, origin, direction,
                                              tMin, tMax, nodes);
}

inline bool occluded(device const Body* bodies, device const float4* edges, uint count,
                     float3 origin, float3 direction, float tMin, float tMax,
                     device const Node* nodes) {
    return lathe_geometry::trace<true, true>(bodies, edges, count, origin, direction,
                                             tMin, tMax, nodes).id >= 0;
}
