
// Appended to Fusion. Each dispatch writes its complete output. The host clears
// errors once before tracing and rejects the frame if any stage sets a bit.
struct RVSample {
    float3 color, normal, albedo;
};

inline RVSample rv_read(device const packed_float3* film, uint p, uint n) {
    return RVSample{float3(film[p]), float3(film[2*n+p]), float3(film[3*n+p])};
}

inline bool rv_valid(RVSample s) {
    // Normals are means of primary hits. Misses contribute zero. Allow roundoff
    // in the camera basis, but never normalize a mixed footprint into a hit.
    return all(isfinite(s.color)) && all(isfinite(s.normal)) && all(isfinite(s.albedo))
        && all(abs(s.normal) <= 1.001f) && dot(s.normal, s.normal) <= 1.001f
        && all(s.albedo >= 0.0f) && all(s.albedo <= 1.0f);
}

inline void rv_error(device atomic_uint* errors) {
    atomic_fetch_or_explicit(errors, 1u, memory_order_relaxed);
}

inline bool rv_shape(uint4 spec) {
    return all(spec.xy > 0u) && all((spec.xy & 1u) == 0u) && spec.z > 0u
        && ulong(spec.x) * ulong(spec.y) <= 0x40000000ul;
}

kernel void rv_reduce(device const packed_float3* film [[buffer(0)]],
    device packed_float3* smallFilm [[buffer(1)]],
    constant uint4& spec [[buffer(2)]],
    device atomic_uint* errors [[buffer(3)]],
    uint2 pixel [[thread_position_in_grid]]) {
    if (!rv_shape(spec)) {
        rv_error(errors);
        return;
    }
    uint2 size = spec.xy / 2u;
    if (any(pixel >= size)) return;
    uint n = spec.x * spec.y, m = n / 4u, q = pixel.x + size.x * pixel.y;
    uint first = 2u * (pixel.x + spec.x * pixel.y);
    RVSample mean = {float3(0), float3(0), float3(0)};
    for (uint i = 0; i < 4u; ++i) {
        uint p = first + (i & 1u) + (i >> 1u) * spec.x;
        RVSample s = rv_read(film, p, n);
        if (!rv_valid(s) || !all(isfinite(float3(film[n+p])))) {
            rv_error(errors);
            mean = RVSample{float3(0), float3(0), float3(0)};
            break;
        }
        mean.color += 0.25f * s.color;
        mean.normal += 0.25f * s.normal;
        mean.albedo += 0.25f * s.albedo;
    }
    smallFilm[q] = packed_float3(mean.color);
    smallFilm[m+q] = packed_float3(float3(0));  // Never filter or resample signed detail.
    smallFilm[2*m+q] = packed_float3(mean.normal);
    smallFilm[3*m+q] = packed_float3(mean.albedo);
}

inline float rv_gate(RVSample a, RVSample b) {
    float3 dn = a.normal - b.normal, da = a.albedo - b.albedo;
    float w = saturate(1.0f - 4.0f * dot(dn, dn) - 12.0f * dot(da, da));
    return w * w;
}

inline float rv_peak(float3 v) {
    return max(abs(v.x), max(abs(v.y), abs(v.z)));
}

// Recover a missing surface locally. On well-supported surfaces restore contrast
// only where neighbors confirm it and both coarse estimates lose it in the same
// direction. This leaves uniform changes made by OIDN in place.
inline float3 rv_refine(device const packed_float3* film, uint2 pixel, uint4 spec,
                        RVSample center, float3 raw, float3 base, float mass) {
    float3 sum = 0.125f * center.color;
    float support = 0.0f, ceiling = 0.0f;
    uint peers = 0u;
    float scale = max(1e-4f, rv_peak(center.color));
    for (uint j = 0; j < 4u; ++j) {
        int step = (j & 1u) ? 1 : -1;
        uint2 q = uint2(int2(pixel) + (j < 2u ? int2(step, 0) : int2(0, step)));
        if (any(q >= spec.xy)) continue;  // No repeated votes at the border.
        RVSample a = rv_read(film, q.x + spec.x * q.y, spec.x * spec.y);
        float guide = rv_gate(center, a), peak = rv_peak(a.color);
        if (guide >= 0.5f) {
            ceiling = max(ceiling, peak);
            ++peers;
        }
        float inv = 1.0f / max(scale, peak);
        float d = rv_peak(center.color * inv - a.color * inv);
        float range = saturate(1.0f - 4.0f * d * d);
        float w = guide * range * range;
        sum += (0.125f * w) * a.color;
        support += w;
    }
    float3 local = sum / (0.125f * (1.0f + support));
    // In gaps even a firefly can be the only range-compatible sample. Two
    // same-surface peers can bound its peak without dimming a supported ridge.
    if (mass < 0.25f && peers >= 2u && 0.5f * scale > max(1e-4f, ceiling))
        local = (local / scale) * ceiling;
    if (mass <= 1e-6f) return local;
    float inv = 1.0f / max(1e-4f, max(rv_peak(local), max(rv_peak(raw), rv_peak(base))));
    float3 a = local * inv - raw * inv, b = local * inv - base * inv;
    float contrast = dot(a, b) > 0.0f ? min(rv_peak(a), rv_peak(b)) : 0.0f;
    float noise = 0.12f + 0.18f * rsqrt(float(spec.z));
    float gain = saturate(0.5f * support) * smoothstep(noise, noise + 0.30f, contrast);
    float blend = max(gain, 1.0f - smoothstep(0.0f, 0.25f, mass));
    return (1.0f - blend) * base + blend * local;
}

kernel void rv_resolve(device const packed_float3* film [[buffer(0)]],
    device const packed_float3* smallFilm [[buffer(1)]],
    device const packed_float3* lowFiltered [[buffer(2)]],
    device packed_float3* fullFiltered [[buffer(3)]],
    constant uint4& spec [[buffer(4)]],
    constant uint& variant [[buffer(5)]],
    device atomic_uint* errors [[buffer(6)]],
    uint2 pixel [[thread_position_in_grid]]) {
    if (!rv_shape(spec) || variant < 1u || variant > 3u) {
        rv_error(errors);
        return;
    }
    if (any(pixel >= spec.xy)) return;
    uint n = spec.x * spec.y, m = n / 4u, p = pixel.x + spec.x * pixel.y;
    uint2 size = spec.xy / 2u;
    int2 parent = int2(pixel / 2u), side = 2 * int2(pixel & 1u) - 1;
    RVSample center = rv_read(film, p, n);
    bool valid = rv_valid(center);
    float3 base = 0, raw = 0;
    float mass = 0;
    // Cell centers sit half a full pixel between the two sample centers.
    // Parent, horizontal, vertical, diagonal have weights 9, 3, 3, 1 over 16.
    for (uint j = 0; j < 4u; ++j) {
        int2 delta = side * int2(j & 1u, j >> 1u);
        uint2 q = uint2(clamp(parent + delta, int2(0), int2(size) - 1));
        uint k = q.x + size.x * q.y;
        float w = (j == 0u ? 9.0f : (j == 3u ? 1.0f : 3.0f)) * 0.0625f;
        float3 denoised = lowFiltered[k];
        valid = valid && all(isfinite(denoised));
        if (variant != 1u) {
            RVSample tap = rv_read(smallFilm, k, m);
            valid = valid && rv_valid(tap);
            w *= rv_gate(center, tap);
            if (variant == 3u) raw += w * tap.color;
        }
        base += w * denoised;
        mass += w;
    }
    if (variant != 1u) {
        float inv = mass > 1e-6f ? 1.0f / mass : 0.0f;
        base = mass > 1e-6f ? base * inv : center.color;
        if (variant == 3u) {
            raw *= inv;
            valid = valid && all(isfinite(base)) && all(isfinite(raw));
            base = rv_refine(film, pixel, spec, center, raw, base, mass);
        }
    }
    if (!valid || !all(isfinite(base))) {
        rv_error(errors);
        base = 0;
    }
    fullFiltered[p] = packed_float3(base);
}
