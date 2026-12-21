// Appended after prism_cap.metal. Offsets are in floats in halo_scene.payload,
// not in aligned Metal vectors. The host supplies one validated pose per frame.
namespace prism_trace {

constant int floorId = 16;

inline float3 load3(constant float* p) {
    return float3(p[0], p[1], p[2]);
}

// After the 15-float header, objects have kd and ks, lights have emission.
// Both records start with center.xyz and radius.
inline int sphereOffset(int i, int n) {
    return 15 + (i < n ? 10 * i : 10 * n + 7 * (i - n));
}

inline float3 unitVector(float3 v) {
    return v / sqrt(dot(v, v));
}

struct Camera {
    float3 eye, forward, right, up;
    float2 halfSize;
};

inline Camera camera(constant float* pose, uint2 size) {
    float3 eye = load3(pose);
    float3 forward = unitVector(load3(pose + 3) - eye);
    float3 horizontal = unitVector(cross(forward, float3(0, 0, 1)));
    float stepSize = 2.0f * tan(pose[6] * M_PI_F / 360.0f) / float(size.y);
    return {eye, forward, horizontal * stepSize, cross(horizontal, forward) * stepSize,
            float2(size) * 0.5f};
}

inline int nearest(constant float* pose, int n, int count, float3 p, float3 dir,
                   int previous, thread float& dist) {
    dist = 1.0e20f;
    int hit = -1;
    if (previous != floorId && dir.z < 0.0f) {
        float t = -p.z / dir.z;
        if (t > 1.0e-10f && t < dist) {
            dist = t;
            hit = floorId;
        }
    }
    for (int i = 0; i < count; ++i) {
        if (i == previous) continue;
        constant float* ball = pose + sphereOffset(i, n);
        float3 q = load3(ball) - p;
        float r = ball[3];
        float t = dot(dir, q);
        if (t <= 0.0f || t - r >= dist) continue;
        float3 across = q - dir * t;
        float disc = r * r - dot(across, across);
        if (disc <= 0.0f) continue;
        float first = t - sqrt(disc);
        if (first > 1.0e-10f && first < dist) {
            dist = first;
            hit = i;
        }
    }
    return hit;
}

inline float3 direct(constant float* pose, int n, int count, float3 p, float3 normal, int self) {
    Cap caps[16];
    float power[16];
    for (int i = 0; i < count; ++i) {
        if (i == self) continue;
        constant float* ball = pose + sphereOffset(i, n);
        float3 v = load3(ball) - p;
        float sq = dot(v, v);
        float inv = 1.0f / sqrt(sq);
        power[i] = max(0.0f, sq - ball[3] * ball[3]);
        caps[i] = Cap{v * inv, min(1.0f, sqrt(power[i]) * inv)};
    }

    float3 result = float3(0.0f);
    for (int i = n; i < count; ++i) {
        // On shared rays the nearer disjoint sphere has the smaller product
        // of roots. Other lights can therefore also block this light.
        Cap blockers[16];
        int used = 0;
        for (int j = 0; j < count; ++j) {
            if (j != self && power[j] < power[i]) blockers[used++] = caps[j];
        }
        float weight = irradiance(normal, caps[i], blockers, used);
        result += load3(pose + sphereOffset(i, n) + 4) * weight;
    }
    return result;
}

// Bound the family of rays through a pixel by an origin ball followed
// by a directional chord. Follow specular bounces until a ray could
// cross a silhouette, including an emitter too small for a center hit.
struct Footprint {
    float origin;
    float direction;
    bool risky;
};

inline void advance(constant float* pose, int n, int count, float3 p, float3 d,
                    int previous, int hit, float t, thread Footprint& cone) {
    if (cone.risky) return;
    if (cone.direction >= 1.0f || !isfinite(cone.direction + cone.origin)) {
        cone.risky = true;
        return;
    }
    const float e = cone.origin;
    const float u = cone.direction;
    // A horizon transition can change the next event. For a miss from
    // a plane the self intersection is excluded.
    if (previous != floorId && abs(d.z) <= u) {
        cone.risky = true;
        return;
    }
    float bound = 0;
    for (int j = 0; j < count; ++j) {
        if (j == previous) continue;
        constant float* b = pose + sphereOffset(j, n);
        float3 q = load3(b) - p;
        float proj = dot(q, d);
        float distance = length(q);
        float width = e + distance * u + 2e-6f * distance;
        if (proj < -width) continue;
        // Perpendicular distance is |q cross d|. Its change is bounded
        // by e + |q| u, including the change of the origin at a bounce.
        float impact = length(cross(q, d));
        float radius = b[3];
        if (abs(impact - radius) <= width || distance - radius <= e) {
            cone.risky = true;
            return;
        }
        if (j == hit) {
            float lo = sqrt(max(0.0f, radius*radius - (impact+width)*(impact+width)));
            float mid = sqrt(max(0.0f, radius*radius - impact*impact));
            bound = width + width * (2*impact + width) / max(lo+mid, 1e-12f);
        }
    }
    if (hit < 0 || (hit >= n && hit != floorId)) return;
    float shift = e + t*u;
    if (hit == floorId) {
        cone.origin = shift + shift / max(abs(d.z)-u,1e-12f);
    } else {
        cone.origin = shift + bound;
        // Difference of Householder reflections is at most twice the
        // difference in unit normals, bounded by the hit shift / radius.
        cone.direction += 2 * cone.origin / pose[sphereOffset(hit,n)+3];
    }
}

// An inexpensive numerical-risk estimate for an ideal mirror path.
// Width grows with travel relative to radius and with grazing incidence.
// Check both hits and misses. This is a policy, not an interval certificate.
inline bool near_boundary(constant float* pose, int n, int count, float3 p,
                          float3 d, int previous, float width) {
    for (int j = 0; j < count; ++j) {
        if (j == previous) continue;
        constant float* b = pose + sphereOffset(j, n);
        float3 q = load3(b) - p;
        if (dot(d,q) <= 0) continue;
        float3 v = cross(q,d);
        float delta = width * length(q) + 1e-6f;
        if (abs(dot(v,v)-b[3]*b[3]) <= delta * (2*b[3]+delta)) return true;
    }
    return false;
}

inline float4 trace(constant float* pose, thread const Camera& cam, float2 xy, uint policy) {
    int n = int(pose[13]);
    int count = n + int(pose[14]);
    float3 dir = unitVector(cam.forward + cam.right * (xy.x - cam.halfSize.x)
                            + cam.up * (cam.halfSize.y - xy.y));
    float3 p = cam.eye;
    float3 throughput = float3(1.0f);
    float3 color = float3(0.0f);
    uint path = 0;
    Footprint cone{0.0f, policy == 11 ? 6e-7f : length(cam.right) * 0.708f, false};
    float tolerance = 6e-7f;
    int id = -1;
    for (int depth = 0; depth <= 3; ++depth) {
        float t;
        int previous = id;
        id = nearest(pose, n, count, p, dir, id, t);
        if (policy == 9 || policy == 11) advance(pose, n, count, p, dir, previous, id, t, cone);
        if (policy == 12 && !cone.risky) {
            cone.risky = near_boundary(pose,n,count,p,dir,previous,tolerance);
        }
        if (policy == 10 && id >= 0 && id < n) cone.risky = true;
        path = (path << 5) + uint(id + 1);
        if (id < 0) break;
        if (id >= n && id != floorId) {
            color += throughput * load3(pose + sphereOffset(id, n) + 4);
            break;
        }

        p += dir * t;
        float3 normal;
        int material;
        if (id == floorId) {
            normal = float3(0, 0, 1);
            p.z = 0.0f;
            material = 7;
        } else {
            int offset = sphereOffset(id, n);
            normal = unitVector(p - load3(pose + offset));
            material = offset + 4;
            if (policy == 12) {
                float grazing = max(0.06f, abs(dot(dir,normal)));
                tolerance = min(0.001f, tolerance * (1 + 2*t/(pose[offset+3]*grazing)));
            }
        }
        float3 kd = load3(pose + material);
        if (any(kd > 0.0f)) color += kd * throughput * direct(pose, n, count, p, normal, id);
        throughput *= load3(pose + material + 3);
        if (depth == 3 || !any(throughput > 0.0f)) break;
        dir = unitVector(dir - normal * (2.0f * dot(dir, normal)));
    }
    return float4(color, float(path + (cone.risky ? (1u<<21) : 0u)));
}

inline bool change(float4 a, float4 b) {
    return a.w != b.w || any(abs(a.xyz - b.xyz) > 0.03f);
}

inline uchar encode(float linear) {
    float x = clamp(linear, 0.0f, 1.0f);
    float srgb = x <= 0.0031308f ? 12.92f * x : 1.055f * pow(x, 1.0f / 2.4f) - 0.055f;
    return uchar(0.5f + 255.0f * srgb);
}

} // namespace prism_trace

kernel void prism_center(constant float* pose [[buffer(0)]],
                         constant uint4& spec [[buffer(1)]],
                         device float4* centers [[buffer(2)]],
                         device uchar* output [[buffer(3)]],
                         device uint* costs [[buffer(4)]],
                         uint2 pixel [[thread_position_in_grid]]) {
    if (any(pixel >= spec.xy)) return;
    prism_trace::Camera cam = prism_trace::camera(pose, spec.xy);
    centers[pixel.y * spec.x + pixel.x] = prism_trace::trace(pose, cam, float2(pixel) + 0.5f, spec.z >= 11 ? 9 : spec.z);
}

kernel void prism_resolve(constant float* pose [[buffer(0)]],
                          constant uint4& spec [[buffer(1)]],
                          device float4* centers [[buffer(2)]],
                          device uchar* output [[buffer(3)]],
                          device uint* costs [[buffer(4)]],
                          uint2 pixel [[thread_position_in_grid]]) {
    if (any(pixel >= spec.xy)) return;
    uint i = pixel.y * spec.x + pixel.x;
    uint k = spec.z;
    uint cost = 0;
    bool repair = false;
    float3 color = float3(0.0f);
    if (k == 0 || k >= 9) {
        k = 0;
        float4 c = centers[i];
        cost = 1;
        color = c.xyz;
        if (c.w >= float(1u << 21) || (pixel.x > 0 && prism_trace::change(c, centers[i - 1])) ||
            (pixel.x + 1 < spec.x && prism_trace::change(c, centers[i + 1])) ||
            (pixel.y > 0 && prism_trace::change(c, centers[i - spec.x])) ||
            (pixel.y + 1 < spec.y && prism_trace::change(c, centers[i + spec.x]))) {
            k = 4;
        }
    }
    if (k > 0) {
        // Refinement replaces the center color but still charges the center ray.
        prism_trace::Camera cam = prism_trace::camera(pose, spec.xy);
        color = float3(0.0f);
        for (uint y = 0; y < k; ++y) {
            for (uint x = 0; x < k; ++x) {
                float2 xy = float2(pixel) + (float2(x, y) + 0.5f) / float(k);
                float4 sub = prism_trace::trace(pose, cam, xy, spec.z >= 11 ? spec.z : 0);
                if (spec.z >= 11 && sub.w >= float(1u << 21)) repair = true;
                color += sub.xyz;
            }
        }
        color /= float(k * k);
        cost += k * k;
    }
    costs[i] = cost | (repair ? 0x80000000u : 0u);
    output[3 * i] = prism_trace::encode(color.x);
    output[3 * i + 1] = prism_trace::encode(color.y);
    output[3 * i + 2] = prism_trace::encode(color.z);
}
