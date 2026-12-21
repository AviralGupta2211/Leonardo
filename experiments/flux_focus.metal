#include <metal_stdlib>
using namespace metal;

// Proposed standalone replacement for flux_eval.metal. Keep the same
// quadrature rule and panel budget, including for caps covering the pole.
namespace flux_math {

constant float pi = 3.14159265358979323846f;

// Symmetric quadrature on u in [0,1]. Gaussian in t = 2 sqrt(u(1-u))
// with measure t dt / sqrt(1-t^2), then split each weight over the two
// preimages. This integrates the sqrt(u(1-u)) tangency factor exactly.
// Moments for generating the table: M0=1, M1=pi/4, Mn=n M(n-2)/(n+1).
constant float2 nodes[] = {
    float2(0.1905045538f, 0.5000000000f),
    float2(0.0416058583f, 0.1252729595f),
    float2(0.2976482335f, 0.3747270405f),
    float2(0.0056001891f, 0.0180250522f),
    float2(0.0522887496f, 0.0825504892f),
    float2(0.1784128918f, 0.1694197083f),
    float2(0.3821799378f, 0.2300047504f),
    float2(0.0005337183f, 0.0017676490f),
    float2(0.0056250805f, 0.0096989058f),
    float2(0.0226257201f, 0.0256004060f),
    float2(0.0590411362f, 0.0480760528f),
    float2(0.1198010981f, 0.0735955261f),
    float2(0.2057940434f, 0.0978097087f),
    float2(0.3136031904f, 0.1166054963f),
    float2(0.4361369262f, 0.1268462552f),
};

// H = v + l, Q = |H.xy|^2 + alpha^2 H.z^2. Integrate (H.H/Q)^2
// over the visible arc using tan(phi/2) = k tan(q), phi from the mirror.
// x,y are the rim endpoint in the frame of the emitter's horizontal axis.
inline float arc(float x, float y, float radial, float co, float so, float k, float peak) {
    float sum = x + radial * co;
    float diff = x - radial * co;
    if (abs(sum) > 0.5f * radial) {
        // Rationalize near the mirror meridian.
        float lateral = radial * so;
        diff = (lateral - y) * (lateral + y) / sum;
    }
    float k2 = k * k;
    float common = k2 * sum;
    float sn = 2.0f * k * y;
    float cs = common + diff;
    float span = atan2(sn, cs);
    float edge = sn * (common - diff) / max(sn * sn + cs * cs, 1e-35f);
    float second = (1.0f + k2) * span + (1.0f - k2) * edge;
    return 2.0f * atan2(y, x) + peak * k * (4.0f * span + peak * second);
}

struct Integrand {
    float w, p, a, co, so;
    float z, r, topX, width;

    // fraction = visible fraction of rim height, or zero for complete rings.
    float band(float low, float height, float fraction, uint order,
               float cut0, float cut1) const {
        if (height < 1e-30f) return 0.0f;
        float a2 = a * a;
        // Small bands need no extra interval around the mirror.
        float split = width > 4.0f * height ? 0.0f : clamp((w - low) / height, 0.0f, 1.0f);
        float first = min(split, cut0);
        float last = max(split, cut1);
        float mid = clamp(split, cut0, cut1);
        float total = 0.0f;
        float right = 0.0f;
        for (uint panel = 0; panel < 4; ++panel) {
            float left = right;
            right = panel == 0 ? first : panel == 1 ? mid : panel == 2 ? last : 1.0f;
            if (left >= right) continue;

            // Linear in 1/(width + |mu-w|) on either side of the peak.
            // Preserve both distances to the rim for tiny caps near the pole.
            float b0 = width + abs(low + height * left - w);
            float b1 = width + abs(low + height * right - w);
            float scale = height * (right - left) * b0 * b1;
            for (uint i = 0; i < order; ++i) {
                float2 node = nodes[order / 2 - 1 + i / 2];
                float u = (i & 1) ? 1.0f - node.x : node.x;
                float l = (1.0f - u) * b1;
                float t = u * b0;
                float inv = 1.0f / (l + t);
                float up = (left * l + right * t) * inv;
                float down = ((1.0f - left) * l + (1.0f - right) * t) * inv;
                float mu = low + height * up;
                float x = 0.0f, y = 0.0f, radial;
                if (fraction > 0.0f) {
                    float d = fraction * down;
                    x = topX + 2.0f * z * r * d;
                    y = 2.0f * r * sqrt(d * (up + (1.0f - fraction) * down));
                    radial = sqrt(x * x + y * y);
                } else {
                    radial = sqrt(height * down * (1.0f + mu));
                }
                float h = w + mu;
                // (p-radial)/h loses all precision at opposing grazing angles.
                float delta = h < 1.0f ? (mu - w) / (p + radial) : (p - radial) / h;
                float d0 = a2 + delta * delta;
                float k = h * sqrt(d0 / (h * h * d0 + 4.0f * p * radial));
                float peak = (1.0f - a2) / d0;
                float azimuth = fraction > 0.0f
                    ? arc(x, y, radial, co, so, k, peak)
                    : pi * (2.0f + k * peak * (4.0f + peak * (1.0f + k * k)));
                float g = 2.0f * mu / (mu + sqrt(mu * mu + a2 * radial * radial));
                total += scale * node.y * inv * inv * g * azimuth;
            }
        }
        return total;
    }
};

} // namespace flux_math

// Unit outgoing directions in the +Z frame. Radius is R/d, roughness is
// perceptual [0.1,1], order is 2, 4, 8 or 16 per height interval.
inline float flux_eval(float3 v, float3 axis, float radius, float rough, uint order) {
    float w = v.z, z = axis.z, r = radius;
    if (w < 0.0f || r < 1e-30f || (r < 1.0f && z <= -r)) return 0.0f;
    float p = sqrt(dot(v.xy, v.xy));
    float s = sqrt(dot(axis.xy, axis.xy));
    float a = rough * rough;
    float c = sqrt((1.0f - r) * (1.0f + r));
    float co = 1.0f, so = 0.0f;
    if (p * s > 1e-30f) {
        co = -dot(v.xy, axis.xy) / (p * s);
        so = abs(v.x * axis.y - v.y * axis.x) / (p * s);
    }
    float topX = c * s - r * z;
    // The height scale is O(alpha*p) obliquely and O(alpha^2) at the
    // pole. The empirical multiplier falls from 1.5 to 0.85 at grazing,
    // where the Smith transition also needs samples near zero.
    float lateral = s * so;
    float miss = (co > 0.0f ? lateral : s) - r;
    float width = 2.0f * a * ((1.5f - 0.65f * a / (w + a)) * p + a);
    // A horizontal miss d changes height by O(d*(p+d)/w) near the
    // pole, since mu^2 = 1 - rho^2. Keep the original grazing bound.
    float reach = min(1.0f, p + a + max(0.0f, miss));
    width = max(width, min(1.0f, 2.0f * miss * reach / (w + a)));
    flux_math::Integrand f = {w, p, a, co, so, z, r, topX, width};
    float halfHeight = r * s;
    float top = c * z + halfHeight;
    float integral = 0.0f;
    if (halfHeight > 1e-30f) {
        float gap = r == 1.0f ? s * s : (r - z) * (r + z);
        if (z < 0.0f) top = gap / (halfHeight - c * z);
        bool above = z >= r && gap <= 0.0f;
        float low = above ? -gap / top : 0.0f;
        float height = above ? 2.0f * halfHeight : top;
        // Cut where the rim crosses the mirror meridian. At grazing these
        // transitions can be much narrower than the height of the GGX lobe.
        float cut0 = 0.0f, cut1 = 0.0f;
        if (co <= 0.0f && z > 0.0f && s < r && height > 1e-30f && r > a * w) {
            // The cap contains +Z. Even with the axis behind the mirror,
            // b*rho + z*mu = c intersects the forward semicircle once.
            // Keep the signed b and rationalize rho near a pole tangency.
            float b = s * co;
            float gap2 = (r - s) * (r + s);
            float root = sqrt(gap2 + b * b);
            // Bound rho by one even if s rounds down at the equator.
            float rho = gap2 / max(gap2, z * root - b * c);
            float norm = max(b * b + z * z, 1.0e-30f);
            float crossing = (z * c - b * root) / norm;
            cut1 = clamp((crossing - low) / height, 0.0f, 1.0f);

            // Resolve the outer flank. Rotate the crossing around the cap
            // axis toward lower mu by a chord of two lateral GGX widths
            // (at most one rim radius). t = sin(rotation / 2).
            float t = min(0.5f, a * (w + crossing) / r);
            float drop = 2.0f * t * (t * (crossing - z * c)
                                     + sqrt(1.0f - t * t) * lateral * rho);
            // If the crossing is far above the peak, also resolve the
            // long tail by splitting at the geometric mean of the scales.
            float span = max(0.0f, crossing - max(low, w));
            drop = max(drop, span - sqrt(span * width));
            cut0 = max(0.0f, cut1 - drop / height);
        } else if (co > 0.0f && lateral > 0.0f && height > 1e-30f &&
                   r > a * w && miss < 2.0f * a * (w + top)) {
            float b = s * co;
            float norm = max(b * b + z * z, 1.0e-30f);
            float disc = (r - lateral) * (r + lateral);
            if (disc <= 0.0f) {
                // Bracket closest approach using the miss distance plus
                // one lateral GGX width, alpha * (w + mu).
                float center = clamp(z * c / norm, low, low + height);
                f.width = max(width, abs(center - w));
                disc = -disc + 2.0f * r * a * (w + center);
            }
            float halfChord = b * sqrt(disc);
            cut0 = clamp(((z * c - halfChord) / norm - low) / height, 0.0f, 1.0f);
            cut1 = clamp(((z * c + halfChord) / norm - low) / height, 0.0f, 1.0f);
        }
        integral = f.band(low, height, min(1.0f, height / (2.0f * halfHeight)), order,
                          cut0, cut1);
    }
    if (z > 0.0f && s < r) {
        integral += f.band(top, topX * topX / (1.0f + top), 0.0f, order, 0.0f, 0.0f);
    }
    // G1(v)/v.z has a finite limit at exactly grazing.
    float viewDen = w + sqrt(w * w + a * a * p * p);
    return clamp(integral * (a * a / (2.0f * flux_math::pi * viewDen)), 0.0f, 1.0f);
}
