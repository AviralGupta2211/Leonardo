// Unit-radiance spherical emitter, Lambertian / pi. See halo_integral.h.
#include <metal_stdlib>
using namespace metal;

struct Cap {
    float3 axis;
    float cosine;
};

inline float prism_radius2(float c) {
    return fma(-c, c, 1.0f);
}

// Only near contact: retain the roundoff of each operation in the second
// component. Independent errors in three nearly tangent pairs can otherwise
// leave unmatched arc ends, even with a symmetric pair discriminant.
inline float2 prism_add(float2 a, float2 b) {
    float s = a.x + b.x, v = s - a.x;
    float e = ((a.x - (s - v)) + (b.x - v)) + (a.y + b.y);
    return float2(s + e, (s - (s + e)) + e);
}

inline float2 prism_mul(float2 a, float2 b) {
    float p = a.x * b.x;
    float e = fma(a.x, b.x, -p) + (a.x * b.y + a.y * b.x);
    return float2(p + e, (p - (p + e)) + e);
}

inline float2 prism_norm2(float3 a, float3 residual) {
    float2 x = float2(a.x, residual.x);
    float2 y = float2(a.y, residual.y);
    float2 z = float2(a.z, residual.z);
    return prism_add(prism_add(prism_mul(x, x), prism_mul(y, y)), prism_mul(z, z));
}

inline float prism_contact(float3 a, float3 b, float c, float d) {
    const float2 one = float2(1.0f, 0.0f);
    const float3 zero = float3(0.0f);
    float da = prism_add(prism_norm2(a, zero), -one).x;
    float db = prism_add(prism_norm2(b, zero), -one).x;
    float3 diff = a - b, v = diff - a;
    float2 chord = prism_norm2(diff, (a - (diff - v)) - (b + v));
    // Correct h for the lengths of both nominally unit axes.
    float2 h = prism_add(chord, float2(-0.25f * (da - db) * (da - db), 0.0f));
    h = prism_mul(h, float2(0.5f, -0.25f * (da + db)));
    float2 cc = float2(c, 0.0f);
    float2 r2 = prism_add(one, -prism_mul(cc, cc));
    float2 sine2 = prism_mul(h, prism_add(2.0f * one, -h));
    float2 k = prism_add(prism_add(float2(d, 0.0f), -cc), prism_mul(cc, h));
    return prism_add(prism_mul(r2, sine2), -prism_mul(k, k)).x;
}

// Bits 0 and 1 select the light and the horizon. Reverse each foreground
// inequality so all boundaries wind around the region we want to integrate.
inline Cap prism_constraint(uint i, float3 n, Cap light, thread const Cap* blockers) {
    if (i == 0) return light;
    if (i == 1) return Cap{n, 0.0f};
    Cap b = blockers[i - 2];
    return Cap{-b.axis, -b.cosine};
}

// Integrate n . (w x dw) over an arc, with w = c*a + r*(u*cos(t) + v*sin(t)).
inline float prism_arc(float lo, float hi, float axial, float x, float y) {
    float area = axial * (hi - lo);
    if (x == 0.0f && y == 0.0f) return area;
    float cl, ch;
    float sl = sincos(lo, cl), sh = sincos(hi, ch);
    return fma(y, ch - cl, fma(x, sl - sh, area));
}

// Unit normal and axes, cosines in [0,1], up to 16 foreground caps.
inline float irradiance(float3 normal, Cap light, thread const Cap* blockers, int count) {
    const float pi = 3.14159265358979323846f;
    const float tau = 2.0f * pi;
    float c = light.cosine;
    if (c >= 1.0f || count < 0 || count > 16) return 0.0f;
    float r2 = prism_radius2(c), r = sqrt(r2), z = dot(normal, light.axis);
    if (z <= -r) return 0.0f;

    uint active = z < r ? 3u : 1u;
    for (int i = 0; i < count; ++i) {
        Cap b = blockers[i];
        if (b.cosine >= 1.0f) continue;
        float s = sqrt(prism_radius2(b.cosine));
        if (dot(normal, b.axis) <= -s) continue;
        // Let the chord calculation below decide close calls.
        float d = fma(-c, b.cosine, dot(light.axis, b.axis));
        float limit = r * s + 1.0e-6f;
        if (d < -limit) continue;
        if (d > limit && b.cosine <= c) return 0.0f;
        active |= 4u << i;
    }
    if (active == 1u) return min(1.0f, r2 * z);

    // Revisit each pair from both sides to keep only one circle's cuts
    // in thread memory. Even a fully clipped boundary can cut other circles.
    const bool pairOnly = popcount(active) == 2;
    float2 cuts[17];
    float sum = 0.0f;
    for (uint rest = active; rest; rest &= rest - 1u) {
        uint i = ctz(rest);
        Cap p = prism_constraint(i, normal, light, blockers);
        float pr2 = prism_radius2(p.cosine);
        float axial = pr2 * dot(normal, p.axis);
        float lo = -pi, hi = pi;
        float3 u, v;
        int size = 0;
        for (uint others = active ^ (1u << i); others; others &= others - 1u) {
            uint j = ctz(others);
            Cap q = prism_constraint(j, normal, light, blockers);
            float t = dot(p.axis, q.axis);
            float side = t < 0.0f ? -1.0f : 1.0f;
            float3 delta = q.axis - side * p.axis;
            // h = 1 - |t|, excluding radial roundoff at tiny separations.
            float h = 0.5f * dot(delta, delta);
            if (h < 1.0e-4f) {
                float3 transverse = cross(i < j ? p.axis : q.axis, delta);
                h = dot(transverse, transverse) / (1.0f + abs(t));
            }
            if (h == 0.0f) {
                if (side < 0.0f) {
                    if (p.cosine + q.cosine >= 0.0f) return 0.0f;
                } else if (p.cosine < q.cosine || (p.cosine == q.cosine && j < i)) {
                    hi = lo; // Stricter constraint or earlier copy owns this boundary.
                    break;
                }
                continue;
            }
            float kp, kq, sine2;
            if (abs(t) < 0.5f) {
                kp = fma(-p.cosine, t, q.cosine);
                kq = fma(-q.cosine, t, p.cosine);
                sine2 = fma(-t, t, 1.0f);
            } else {
                kp = fma(side * p.cosine, h, q.cosine - side * p.cosine);
                kq = fma(side * q.cosine, h, p.cosine - side * q.cosine);
                sine2 = h * (2.0f - h);
            }
            // Use the same (smaller) circle for both evaluations.
            float qr2 = prism_radius2(q.cosine);
            bool useP = pr2 < qr2 || (pr2 == qr2 && i < j);
            float k = useP ? kp : kq;
            float disc = fma(min(pr2, qr2), sine2, -k * k);
            if (abs(disc) < 1.0e-5f * min(pr2, qr2) * sine2) {
                Cap a = useP ? p : q;
                Cap b = useP ? q : p;
                disc = prism_contact(a.axis, side * b.axis, a.cosine, side * b.cosine);
            }
            if (disc <= 0.0f) {
                if (kp > 0.0f) {
                    if (kq > 0.0f) return 0.0f;
                    hi = lo;
                    break;
                }
                continue;
            }
            float root = sqrt(disc);
            if (pairOnly) {
                // One surviving arc per circle. Combine transverse terms
                // before projecting to avoid subtracting nearly equal arcs.
                float3 axisCross = cross(p.axis, delta);
                float3 offset = (p.cosine - side * q.cosine) * p.axis - q.cosine * delta;
                float transverse = dot(normal, cross(axisCross, offset));
                float arcs = axial * atan2(root, kp)
                           + qr2 * dot(normal, q.axis) * atan2(root, kq);
                return clamp(fma(-root / sine2, transverse, arcs) / pi, 0.0f, 1.0f);
            }

            if (size == 0 && lo == -pi && hi == pi) {
                u = normalize(abs(p.axis.z) < 0.8f ? float3(-p.axis.y, p.axis.x, 0.0f)
                                                   : float3(0.0f, -p.axis.z, p.axis.y));
                v = cross(p.axis, u);
            }
            float center = atan2(-dot(delta, v), -dot(delta, u));
            float span = atan2(root, -kp);
            float left = center - span, right = center + span;
            // Fold seam-crossing cuts into the domain. Insert all others
            // sorted by start, at most one interval per other constraint.
            if (left <= -pi) {
                lo = max(lo, right);
                hi = min(hi, left + tau);
            } else if (right >= pi) {
                lo = max(lo, right - tau);
                hi = min(hi, left);
            } else {
                int pos = size++;
                while (pos > 0 && cuts[pos - 1].x > left) {
                    cuts[pos] = cuts[pos - 1];
                    --pos;
                }
                cuts[pos] = float2(left, right);
            }
            if (lo >= hi) break;
        }
        if (lo >= hi) continue;
        if (size == 0 && lo == -pi && hi == pi) {
            sum += axial * tau;
            continue;
        }
        float scale = p.cosine * sqrt(pr2);
        float x = scale * dot(normal, u), y = scale * dot(normal, v);
        for (int j = 0; j < size && lo < hi; ++j) {
            if (lo < cuts[j].x)
                sum += prism_arc(lo, min(hi, cuts[j].x), axial, x, y);
            lo = max(lo, cuts[j].y);
        }
        if (lo < hi) sum += prism_arc(lo, hi, axial, x, y);
    }
    return clamp(sum / tau, 0.0f, 1.0f);
}
