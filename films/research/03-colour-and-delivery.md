# Colour pipeline and delivery encoding

Research note, 25 December 2026. From scene-linear Rec.709 floats to files that look right on
browsers, phones, Apple players and video platforms.

Evidence marks:

- **[measured]**: run on this machine's ffmpeg 6.1.1 (libx264, libx265, SVT-AV1 1.7.0) with
  synthetic frames piped in.
- **[read]**: I read the linked page today.
- **[unverified]**: from memory, or a page I located but could not read because the web-fetch
  budget ran out. Re-check before relying on it.

## 1. What to do

### 1.1 The pipeline at a glance

| Stage | Default |
|---|---|
| Working space | Scene-linear Rec.709 float. No ACEScg for now (1.3). |
| Exposure | One scalar multiply before the curve. Mid grey 0.18, diffuse white near 1.0. |
| Tone map | AgX with look power 1.35 and saturation 1.4. Range 1.0 to 1.5 for both (1.2). |
| Titles and 2D | Composite after the tone map, in display-linear, so specified colours stay exact. |
| Display encode | sRGB piecewise curve, the same code values as our PNG stills (1.4). |
| Quantise and pipe | 16 bits per channel, plain rounding, `rgb48le` to ffmpeg. This replaces the 8-bit pipe (1.6). |
| RGB to Y'CbCr | Explicit `scale` filter, BT.709, limited range. The ffmpeg default is wrong (1.5). |
| Tags | 1-13-1 for our own web file, 1-1-1 for platforms and masters. Same pixels (1.4). |
| Frame rate | 24/1. Use 30/1 for vertical social cuts (1.9). |
| Audio | 48 kHz stereo, -14 LUFS, -1 dBTP. AAC-LC in MP4, PCM in MOV (1.10). |

### 1.2 Tone mapping

**Default: AgX with a contrast look.** Computer-generated emitters and coloured lights are far
more saturated than anything a camera records. Of the compact curves here, only AgX and PBR
Neutral take such colours to white without bending their hue, and only AgX also has a long
highlight range (6.5 stops above grey).

Numbers are **[measured]** from my own implementation of each formula. Input is scene-linear
Rec.709, output is display-linear, with the sRGB 8-bit code in brackets.

| Curve | 0.18 lands at | 1.0 lands at | Slope at grey | Pure red at 8x | Orange (1, 0.25, 0.02) at 8x |
|---|---|---|---|---|---|
| Reinhard | 0.153 (109) | 0.500 (188) | 0.85 | (0.89, 0, 0), never whitens | hue 14° to 42° |
| Hable, bias 2, W 11.2 | 0.128 (100) | 0.493 (186) | 0.91 | (1, 0, 0), never whitens | hue 14° to 41° |
| ACES 1.x, Narkowicz fit | 0.140 (105) | 0.673 (214) | 1.38 | (0.98, 0, 0), never whitens | hue 14° to 50° |
| ACES 1.x, Hill fit | 0.106 (91) | 0.619 (206) | 1.48 | (1, 0.40, 0.12), turns orange | hue 14° to 42° |
| ACES 2.0 tonescale, 100 nits | 0.100 (89) | 0.458 (180) | 1.19 | needs the full transform | needs the full transform |
| AgX base | 0.215 (128) | 0.590 (202) | 0.80 | (1, 0.32, 0.32), hue held | hue 14° to 36° |
| **AgX, power 1.35, sat 1.4** | 0.125 (99) | 0.491 (186) | 1.08 | (1, 0.17, 0.17), hue held | (1, 0.71, 0.22) |
| Khronos PBR Neutral | 0.140 (105) | 0.869 (240) | 1.29 | (0.99, 0.51, 0.51), hue exact | hue exact at 14° |

- **Per-channel curves** (Reinhard, Hable, Narkowicz) never desaturate a pure primary and bend
  mixed colours toward a display secondary: orange turns yellow, blue turns cyan.
- **The Hill fit** desaturates, but at 32x red drifts to orange (0° to 36°), blue to purple
  (238° to 257°) and green to yellow-green (120° to 84°).
- **AgX** holds red at 0° and moves blue only 238° to 228° at 32x. The base curve is flat by
  design and expects a look on top.
- **PBR Neutral** keeps hue exactly and reproduces base colours 1:1 below 0.76, but scene 1.0
  already sits at code 240. Use it where a specified colour must come out as specified, not for
  high-contrast scenes.
- **ACES 2.0** is the industry reference, but the real transform is a colour appearance model
  plus chroma and gamut compression. Do not hand-roll it. The tonescale alone is small and worth
  having.

Mid grey differs by a factor of two between curves, so never switch curves without re-exposing.

Formulas, per channel unless stated:

- Reinhard: `y = x / (1 + x)`. With white point `w`: `y = x (1 + x / w²) / (1 + x)`.
- Hable: `f(x) = (x(Ax + CB) + DE) / (x(Ax + B) + DF) - E/F`, with A 0.15, B 0.50, C 0.10,
  D 0.20, E 0.02, F 0.30. Output `y = f(2x) / f(11.2)`.
- ACES 1.x, Narkowicz: `y = x(2.51x + 0.03) / (x(2.43x + 0.59) + 0.14)`, with `x = 0.6 · scene`.
- ACES 1.x, Hill: input matrix, then
  `(v(v + 0.0245786) - 0.000090537) / (v(0.983729v + 0.4329510) + 0.238081)`, output matrix,
  clamp. Input rows: (0.59719, 0.35458, 0.04823), (0.07600, 0.90834, 0.01566),
  (0.02840, 0.13383, 0.83777). Output rows: (1.60475, -0.53108, -0.07367),
  (-0.10208, 1.10813, -0.00605), (-0.00327, -0.07276, 1.07602).
- ACES 2.0 tonescale at 100 nits: `f = m2 · (x / (x + s2))^g`, `y = f² / (f + t1)`, with g 1.15,
  t1 0.04, and derived m2 1.047104, s2 0.919858.

```cpp
struct V3 { float r, g, b; };

inline float agx_curve(float x) {   // sixth-order fit of the AgX sigmoid, x in [0,1]
    float x2 = x * x, x4 = x2 * x2;
    return 15.5f*x4*x2 - 40.14f*x4*x + 31.96f*x4 - 6.868f*x2*x + 0.4298f*x2 + 0.1191f*x - 0.00232f;
}

// Scene-linear Rec.709 in (already exposed), display-linear Rec.709 out in [0,1].
inline V3 agx(V3 c, float power = 1.35f, float sat = 1.4f) {
    auto pos = [](float v) { return v > 0.0f ? v : 0.0f; };
    float cr = pos(c.r), cg = pos(c.g), cb = pos(c.b);
    // Inset: pulls saturated colours inward so they can roll off to white.
    float r = 0.842479062253094f*cr + 0.0784335999999992f*cg + 0.0792237451477643f*cb;
    float g = 0.0423282422610123f*cr + 0.878468636469772f*cg + 0.0791661274605434f*cb;
    float b = 0.0423756549057051f*cr + 0.0784336f*cg + 0.879142973793104f*cb;
    // Log2 over 16.5 stops: 10 below mid grey to 6.5 above (scene 0.00018 to 16.3).
    auto enc = [&](float v) {
        float e = (std::log2(std::max(v, 1e-10f)) + 12.47393f) / 16.5f;
        return pos(agx_curve(std::clamp(e, 0.0f, 1.0f)));
    };
    r = std::pow(enc(r), power); g = std::pow(enc(g), power); b = std::pow(enc(b), power);
    float l = 0.2126f*r + 0.7152f*g + 0.0722f*b;   // CDL order: luma after the power
    r = l + sat*(r - l); g = l + sat*(g - l); b = l + sat*(b - l);
    // Outset, then the 2.2 display response to get display-linear light.
    float R =  1.19687900512017f*r - 0.0980208811401368f*g - 0.0990297440797205f*b;
    float G = -0.0528968517574562f*r + 1.15190312990417f*g - 0.0989611768448433f*b;
    float B = -0.0529716355144438f*r - 0.0980434501171241f*g + 1.15107367264116f*b;
    auto lin = [](float v) { return std::pow(std::clamp(v, 0.0f, 1.0f), 2.2f); };
    return { lin(R), lin(G), lin(B) };
}

inline V3 pbr_neutral(V3 c) {       // Khronos PBR Neutral, same convention
    const float start = 0.8f - 0.04f, desat = 0.15f;
    float x = std::min({c.r, c.g, c.b});
    float off = x < 0.08f ? x - 6.25f*x*x : 0.04f;
    c = { c.r - off, c.g - off, c.b - off };
    float peak = std::max({c.r, c.g, c.b});
    if (peak < start) return c;
    float d = 1.0f - start, np = 1.0f - d*d / (peak + d - start), s = np / peak;
    float k = 1.0f - 1.0f / (desat * (peak - np) + 1.0f);
    return { c.r*s + (np - c.r*s)*k, c.g*s + (np - c.g*s)*k, c.b*s + (np - c.b*s)*k };
}

inline float aces2_tonescale_100(float x) {   // apply to luminance, not per channel
    float f = 1.047104f * std::pow(std::max(x, 0.0f) / (x + 0.919858f), 1.15f);
    return f * f / (f + 0.04f);
}
```

Tests to carry: grey 0.18 through `agx` gives 0.125 with the defaults and 0.2145 with power 1
and saturation 1. `pbr_neutral({1,1,1})` gives 0.869. `aces2_tonescale_100` gives 0.1000 at 0.18,
0.4576 at 1.0 and 0.6399 at 2.0.

### 1.3 Working gamut

**Default: stay in linear Rec.709. Do not move to ACEScg now.**

- **Gain:** saturated multi-bounce light comes out closer to spectral ground truth, and
  wide-gamut emitters become representable. This shows only in scenes dominated by saturated
  indirect light, or once we deliver Display P3 or HDR.
- **Cost:** every colour input needs a 3x3 matrix as well as a curve. Every hard-coded luminance
  weight changes (0.2722, 0.6741, 0.0537 for ACEScg). The denoiser, sky, blackbody and
  procedural colours all need re-checking. The output needs gamut compression back to Rec.709,
  which is the hard part.
- AgX already handles the visible failure of a narrow gamut, which is saturated brights clipping
  to a primary.
- Revisit when HDR delivery starts.

### 1.4 Display encoding and tags

**Pixels: always encode with the sRGB piecewise curve.**

```cpp
inline float srgb_oetf(float x) {      // display-linear [0,1] to code value [0,1]
    x = std::clamp(x, 0.0f, 1.0f);
    return x <= 0.0031308f ? 12.92f * x : 1.055f * std::pow(x, 1.0f / 2.4f) - 0.055f;
}
```

**Tags: the same pixels get a different transfer tag by destination.**

| File | Primaries, transfer, matrix | Why |
|---|---|---|
| Web master we host or view locally | `bt709`, `iec61966-2-1`, `bt709` (1-13-1) | The only transfer tag that tested correct in every browser |
| Platform upload | `bt709`, `bt709`, `bt709` (1-1-1) | What platforms ask for; nothing gets converted |
| ProRes or DNxHR master | 1-1-1 | What editing software and facilities assume |

All are limited range (`tv`). What players do with a `bt709` transfer tag:

| Player | Behaviour | Source |
|---|---|---|
| QuickTime, Safari, Preview on macOS | Decodes with about gamma 1.96, then re-encodes for the display. Midtones come out lighter. | [read] |
| Chrome | On macOS, same as Safari. On Windows, treats it as sRGB; code values pass through. | [read], 2022 tests |
| VLC | Not colour-managed as of 2023; pass-through | [read] |
| iPhone and iPad | Reported not to show the macOS shift | [read], one source |
| Android | Pass-through to the panel | [unverified] |
| YouTube | Keeps 1-1-1. Converts an sRGB transfer to BT.709 and full range to limited. Assumes BT.709 when untagged. | [read] |

Size of the Apple shift: code 118 shows as 0.221 display-linear at gamma 1.961 against 0.184 at
2.2. That is 20% more light in the midtones and reads as washed out. Tagging 1-13-1 removes it,
because the system then inverts the curve we actually used.

- Never tag `gamma22` (it failed on macOS in the published tests), `unknown`, or full range.
- Never upload 1-13-1 to YouTube. It triggers a conversion we do not control.
- For broadcast or festival delivery, encode with a pure `1/2.4` power and tag 1-1-1. That is
  the Rec.709 with BT.1886 convention for a dim room.
- ffmpeg 6.1 writes the `colr` box in MP4 and MOV whenever the tags are set **[measured]**.

### 1.5 RGB to Y'CbCr in ffmpeg

The frame size does not change, so the scaler only resamples chroma.

```text
F420   = scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int+bitexact:out_h_chr_pos=0:out_v_chr_pos=128,format=yuv420p
F42010 = (the same, ending in) format=yuv420p10le
F422   = scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int+bitexact:out_h_chr_pos=0,format=yuv422p10le
```

Add on every encode: `-color_primaries bt709 -color_trc <bt709 or iec61966-2-1> -colorspace bt709
-color_range tv`, plus `-chroma_sample_location left` for 4:2:0.

What the filter prevents **[measured]**:

| Command | Red (255, 0, 0) becomes Y, Cb, Cr | Verdict |
|---|---|---|
| `-pix_fmt yuv420p` alone | 81, 90, 240 | BT.601 matrix. Wrong. |
| `-pix_fmt yuv420p` plus the four colour tags | 81, 90, 240 | Still BT.601, now labelled BT.709. The worst case. |
| `scale=out_color_matrix=bt709` | 63, 102, 240 | Correct |
| `zscale=matrix=709:range=limited` | 63, 102, 240 | Correct |

- Other expected values: green 173, 42, 26; blue 32, 240, 118; grey 128 gives 126, 128, 128;
  white 235; black 16.
- Formulas: `Y' = 0.2126R' + 0.7152G' + 0.0722B'`, `Cb = (B' - Y')/1.8556`,
  `Cr = (R' - Y')/1.5748`. For 8 bits, `Y = 16 + 219Y'` and `C = 128 + 224C`. For 10 bits,
  `Y = 64 + 876Y'` and `C = 512 + 896C`.
- **Chroma siting.** Without `out_h_chr_pos=0` swscale averages pixel pairs, which is centre
  siting. Players assume left siting for H.264 and HEVC, so colour lands half a pixel to the
  left. `zscale` uses left siting by default.
- **Round trip.** Decode with the mirror filter
  `scale=in_color_matrix=bt709:in_range=tv:out_range=full:flags=accurate_rnd+full_chroma_int+bitexact`
  and compare. Flat patches came back within ±1 code through x264 at CRF 16. A plain decode was
  off by up to 2 codes.

### 1.6 Bit depth, banding and dither

**Default: pipe `rgb48le`, make every master 10-bit, and let the converter do the only 8-bit
quantisation.**

Test **[measured]**: a dark ramp of 16 code values across 1280 pixels, 24 frames. "Banding" is
the RMS error of the column means against the ideal ramp, in 8-bit codes. A hard staircase
scores about 0.46 and a perfect 10-bit ramp 0.08.

| Path | Banding | kbit/s |
|---|---|---|
| `rgb24` rounded, x264 CRF 18 | 0.46 | 21 |
| `rgb24`, white-noise TPDF dither new each frame, x264 CRF 18 | 0.42 | 303 |
| `rgb24`, same TPDF pattern every frame, x264 CRF 18 | 0.32 | 584 |
| `rgb48le`, swscale to 8-bit 4:2:0, x264 CRF 18 | 0.21 | 212 |
| `rgb48le`, `zscale` with `dither=error_diffusion`, lossless 8-bit | 0.12 | n/a |
| `rgb48le` to `yuv420p10le`, x264 High 10 or x265 Main10, CRF 18 | 0.08 | 38 to 42 |

- Dither that changes every frame at ±1 code does not survive x264 at CRF 18. The encoder
  removes most of it and the bands return. `-tune grain` does not rescue it (0.43).
- Dithering to 8-bit RGB and then converting to limited range quantises twice, from 256 levels
  to 219. Dithered `rgb24` scored 0.31 even before compression.
- Ten bits removes the problem at a fraction of the bitrate.
- 8-bit bands on slow, grain-free gradients: dark skies, fog, vignettes, title cards. Grain of
  2 codes or more hides it, if the bitrate keeps the grain (1.8).

Dither is still needed for 8-bit stills, and for the `rgb24` pipe if it stays. Use triangular
noise of ±1 code, fixed in time for video:

```cpp
// u1, u2: uniform [0,1) hashes of (x, y, channel). Leave the frame number out for video.
inline uint8_t quantise8(float code01, float u1, float u2) {
    return (uint8_t)std::clamp(std::floor(code01 * 255.0f + 0.5f + (u1 - u2)), 0.0f, 255.0f);
}
inline uint16_t quantise16(float code01) {     // the video pipe: no dither needed
    return (uint16_t)std::clamp(std::floor(code01 * 65535.0f + 0.5f), 0.0f, 65535.0f);
}
```

Who accepts 10-bit: YouTube and Vimeo do, and Vimeo recommends it **[read]**. X requires 4:2:0
H.264, so 8-bit **[read]**. Browsers do not play 10-bit H.264; for 10-bit on the web use AV1, or
HEVC where supported **[unverified]**.

### 1.7 Encoder settings for three targets

Common input: `ffmpeg -f rawvideo -pix_fmt rgb48le -s WxH -r 24 -i - -i score.wav`. Every
command below ran on this machine **[measured]**.

**Web master (H.264, plays everywhere):**

```bash
-vf "$F420" -c:v libx264 -preset slow -crf 18 -profile:v high -level:v 4.1 -g 48 \
  -maxrate 16M -bufsize 32M \
  -color_primaries bt709 -color_trc iec61966-2-1 -colorspace bt709 -color_range tv \
  -chroma_sample_location left \
  -c:a aac -b:a 256k -ar 48000 -ac 2 -movflags +faststart film-web.mp4
```

- CRF 18, range 16 to 21. `-g` is two seconds of frames. B-frames stay at the preset default.
- Set the level. Without it, `-preset slow` at 1080p produces level 5.0 (five reference
  frames), which some hardware decoders refuse. Use 4.1 for 1080p up to 30 fps, 4.2 for 1080p60,
  5.1 for 2160p up to 30 fps.
- Add `-tune film` when the look has grain.

**Archive master (ProRes 422 HQ, 10-bit, PCM):**

```bash
-vf "$F422" -c:v prores_ks -profile:v 3 -vendor apl0 \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
  -c:a pcm_s24le film-master.mov
```

- Use `-profile:v 4` with `format=yuv444p10le` (ProRes 4444) only when fine coloured detail must
  survive, such as small coloured type. ffprobe reports that file as `yuv444p12le`.
- Apple's target for 422 HQ at 1080p24 is about 176 Mbit/s, or 1.3 GB per minute; 4444 is about
  264 Mbit/s **[unverified]**.
- Bit-exact option:
  `-c:v ffv1 -level 3 -coder 1 -context 1 -g 1 -slices 16 -slicecrc 1 -pix_fmt gbrp16le` in
  `.mkv` with `-c:a flac` and no `-vf`. The RGB round trip was bit-exact, but a noisy 640x360
  test needed 229 Mbit/s. Source code plus the linear frame cache is the cheaper archive.

**Upload masters.** For YouTube and Vimeo, upload the ProRes master itself when its size is
practical. Both re-encode everything, and a 10-bit 4:2:2 source avoids one lossy generation.
Otherwise use the recipe YouTube publishes:

```bash
-vf "$F420" -c:v libx264 -preset slow -crf 15 -profile:v high -level:v 4.2 -bf 2 -g 12 \
  -x264-params open-gop=0 \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
  -chroma_sample_location left \
  -c:a aac -b:a 384k -ar 48000 -ac 2 \
  -movflags +faststart+negative_cts_offsets film-upload.mp4
```

`-g` is half the frame rate. Check that the resulting bitrate is at or above the platform
figure. A 10-bit alternative: `-vf "$F42010" -c:v libx265 -preset medium -crf 16 -tag:v hvc1`.

| Platform | Published recommendation | Status |
|---|---|---|
| YouTube, SDR | MP4, moov at front, no edit lists. H.264 High, 2 B-frames, closed GOP of half the frame rate, CABAC, 4:2:0, variable bitrate. 1080p: 8 Mbit/s at 24 to 30 fps, 12 at 48 to 60. 1440p: 16 and 24. 2160p: 35 to 45 and 53 to 68. AAC-LC, 48 kHz, stereo 384 kbit/s. BT.709 throughout. | [read] |
| Vimeo | H.264 High, ProRes 422 HQ or HEVC. Constant frame rate. CRF 18 or lower. 1080p 10 to 20 Mbit/s, 2K 20 to 30, 4K 30 to 60. 10-bit or more recommended. AAC-LC 320 kbit/s, 48 kHz. | [read] |
| X | H.264 High, 4:2:0, closed GOP, 30 or 60 fps. 1280x720 recommended, 1080p for subscribers. At least 5 Mbit/s. AAC-LC, at least 128 kbit/s. Default accounts: 512 MB, 20 minutes. | [read] |
| Instagram Reels, TikTok | H.264 High 4:2:0 in MP4, 1080x1920, 30 fps, AAC 48 kHz, 8 to 12 Mbit/s | [unverified] |

### 1.8 Film grain and encoders

Test **[measured]**: 1280x720 at 24 fps, luma grain of 2.5 codes RMS correlated over 2x2 pixels.
"Kept" is decoded grain energy relative to the source. "Match" is correlation with the source
grain.

| Encode | Mbit/s | Kept | Match |
|---|---|---|---|
| x264 slow CRF 18 | 12.4 | 0.94 | 0.69 |
| x264 slow CRF 18 `-tune film` | 13.9 | 1.02 | 0.74 |
| x264 slow CRF 18 `-tune grain` | 16.2 | 1.05 | 0.79 |
| x264 slow CRF 23 | 1.8 | 0.49 | 0.21 |
| x265 medium CRF 18 | 5.9 | 0.68 | 0.50 |
| x265 medium CRF 18 `-tune grain` | 11.9 | 0.92 | 0.65 |
| SVT-AV1 preset 6 CRF 28 | 0.09 | 0.19 | 0.03 |
| SVT-AV1, same, `film-grain=10` | 0.10 | 0.52 | 0.01 |

- **Grain is the bitrate.** With the grain wiped, SVT-AV1 coded this scene in 0.09 Mbit/s. Keeping
  it in H.264 at CRF 18 took 12 Mbit/s at 720p, which scales to 25 to 30 at 1080p.
- **Masters and uploads:** x264 at CRF 18 or lower with `-tune film`. `-tune grain` costs 30%
  more bits for slightly better fidelity; use it when grain matters more than size. x265 needs
  `-tune grain`, or it drops a third of the grain.
- **Low-bitrate web:** grain will not survive. At CRF 23 half the energy is gone and the rest
  does not match the source. Either accept a clean picture, or use AV1 synthesis with `$F42010`:
  `-c:v libsvtav1 -preset 6 -crf 26 -svtav1-params tune=0:film-grain=8:film-grain-denoise=0`.
  The decoder regenerates grain for almost no bits. It is new grain, not ours. The parameter
  runs 0 to 50; start at 8 **[unverified]**.
- **Platforms re-encode at a few Mbit/s**, where single-pixel grain turns to mush. Make grain
  for platform cuts coarser, about 2 pixels at 1080p.

### 1.9 Frame rates

**Default: 24/1 exactly.**

| Rate | Use | Samples per frame at 48 kHz |
|---|---|---|
| 24/1 | Default for film | 2000 |
| 24000/1001 (23.976) | Only to intercut with camera footage or deliver to broadcast | 2002 |
| 25/1 | PAL-region broadcast only | 1920 |
| 30/1 | Vertical social cuts, interface and motion-graphics pieces | 1600 |
| 60/1 | Fast motion where smoothness beats the film look | 800 |

- The 1000/1001 rates exist for television. Code-made film has no such constraint, and 23.976
  judders on a 60 Hz screen exactly as 24 does.
- 24 fps shows with an uneven 3:2 cadence at 60 Hz and evenly at 120 Hz. If judder matters more
  than the film look, render at 30 or 60.
- Never convert frame rate in ffmpeg; re-render. Keep a 180° shutter: exposure `1 / (2 · fps)`.
- Use 48 kHz. At 44.1 kHz a 24 fps frame is 1837.5 samples, which cannot stay aligned.

### 1.10 Audio in the container

- **Length:** exactly `frames · 48000 · den / num` samples of 24-bit, 48 kHz stereo. Pad with
  zeros or trim. Do not use `-shortest` to hide a mismatch.
- **MP4:** `-c:a aac -b:a 256k` for the web, `384k` for uploads, `-ar 48000 -ac 2` (AAC-LC).
- **MOV masters:** `-c:a pcm_s24le`. **AV1 files:** `-c:a libopus -b:a 160k`.

Encoder delay **[measured]** with an impulse at sample 48000:

| Case | Result |
|---|---|
| AAC in MP4, defaults | First packet at -1024 samples; an edit list skips it. Impulse decodes at 48000 exactly. Both streams start at 0 and last 2.000000 s. |
| AAC in MP4, `-use_editlist 0` | Audio 1024 samples late (21.3 ms) and video starts at 0.083 s. Never use. |
| `+negative_cts_offsets` | Video needs no edit. Audio keeps its 1024-sample edit. Still exact. |
| Opus in MP4 | 312 samples of pre-skip, handled. Exact. |
| PCM in MOV | No delay at all |

A player that ignores edit lists plays AAC 21 ms late. That is half a frame at 24 fps and below
what viewers notice **[unverified]**. YouTube asks for no edit lists, so use
`+negative_cts_offsets` there, or upload the MOV with PCM.

**Loudness.** Master to -14 LUFS integrated with true peak at or below -1 dBTP. Measure with
`ffmpeg -nostats -i film.mp4 -af ebur128=peak=true -f null -` and read `I:` and `Peak:`.
YouTube, Spotify and most social platforms turn down anything louder than about -14 LUFS. Apple
uses -16. Broadcast wants -23 LUFS (EBU R 128) or -24 LKFS (ATSC A/85). All **[unverified]**.
Reach the target in the mix; one-pass `loudnorm` on a finished score changes its dynamics.

### 1.11 HDR later, in brief

1. A second output transform that produces absolute light: the ACES 2.0 tonescale parameterised
   for a 1000-nit peak, with diffuse white near 203 nits.
2. Rec.709 to Rec.2020 primaries. Rows: (0.6274, 0.3293, 0.0433), (0.0691, 0.9195, 0.0114),
   (0.0164, 0.0880, 0.8956).
3. PQ encoding: `E' = ((c1 + c2·Y^m1) / (1 + c3·Y^m1))^m2`, with `Y = nits / 10000`,
   m1 0.1593017578125, m2 78.84375, c1 0.8359375, c2 18.8515625, c3 18.6875. Check: 100 nits
   gives 0.508, 1000 nits gives 0.752.
4. Ten bits end to end. The `rgb48le` pipe is enough. Convert with `out_color_matrix=bt2020nc`
   to `yuv420p10le`.
5. HEVC Main10 or AV1, tagged `bt2020`, `smpte2084`, `bt2020nc`, with mastering-display and
   MaxCLL and MaxFALL metadata through `-x265-params`. The kit can compute both light levels
   from its own frames.
6. A separate SDR version. YouTube derives one automatically and says it may not be ideal.

YouTube recommends VP9 profile 2, AV1 or HEVC for HDR, with Rec.2020, PQ or HLG, and 10 or 12
bits **[read]**. HLG needs no metadata and is the simpler first step. An agent cannot judge HDR
by eye, so the checks must be numeric.

### 1.12 Verification checklist

Run after every encode. Every command ran here **[measured]**.

1. **Stream facts.**
   `ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,profile,level,pix_fmt,color_range,color_space,color_transfer,color_primaries,chroma_location,r_frame_rate,avg_frame_rate,nb_frames,start_time,duration -of default=nw=1 f.mp4`
   Expect `High`, the level you set, `yuv420p`, `tv`, `bt709`, the intended transfer, `bt709`,
   `left`, both frame rates equal to the film rate, the right frame count, and
   `start_time=0.000000`. ProRes reports `color_range=unknown`; that is normal.
2. **Frame count.** Add `-count_frames` and read `nb_read_frames`.
3. **Clean decode.** `ffmpeg -v error -i f.mp4 -f null -` prints nothing.
4. **Fast start.** `ffprobe -v trace f.mp4 2>&1 | grep -o -E "type:'(moov|mdat)'" | head -2`
   lists `moov` first.
5. **Colour probe.** Send a patch frame through the same argument list. Decode one frame with
   `-f rawvideo -pix_fmt yuv420p -` and read the patch centres. Red must be Y 63, Cb 102,
   Cr 240. Y 81 means the BT.601 matrix was used.
6. **Range.**
   `ffmpeg -v error -i f.mp4 -vf "signalstats,metadata=mode=print:key=lavfi.signalstats.YMIN:file=-" -frames:v 24 -f null -`
   stays near 16 or above; `YMAX` near 235 or below. A code or two of overshoot is normal.
7. **Round trip.** Decode some frames with the mirror filter to `rgb48le` and compare with the
   same frames recomputed by the kit. Fail if the mean signed error of any channel exceeds half
   an 8-bit code. With ffmpeg alone, pipe the source in as a second input and use
   `-lavfi "[0:v]<mirror>,format=gbrp[a];[1:v]format=gbrp[b];[a][b]psnr"`.
8. **Audio facts.** `aac`, profile `LC`, 48000 Hz, 2 channels, `start_time=0.000000`, duration
   within 21.3 ms of the video duration.
9. **Loudness.** `ebur128=peak=true` reports -14 ± 1 LUFS and a peak at or below -1 dBFS.
10. **Sync, in test builds.** Render one white frame with a click at the same instant. Decode
    and confirm the click falls within that frame.

## 2. Why

**Tone mapping**

- The ACES documentation tabulates the 2.0 tonescale: at 100 nits, scene 0.18, 1.0 and 2.0 map
  to 10.000, 45.757 and 63.988 nits
  ([tone mapping](https://docs.acescentral.com/system-components/output-transforms/technical-details/tone-mapping/), read).
  My implementation reproduces all three exactly, which confirms the constants. The curve was
  developed in the
  [ACES Central tonescale thread](https://community.acescentral.com/t/output-transform-tone-scale/3498)
  (located).
- The author of PBR Neutral explains its goals in the
  [model-viewer article](https://modelviewer.dev/examples/tone-mapping) (read): faithful base
  colours below 0.8 linear, a 0.04 offset for dielectric Fresnel reflection, highlights that
  desaturate to white. It says ACES and AgX lose saturation that product colour cannot afford.
  Its constants match the code above.
- Blender made AgX its default view transform in 4.0
  ([release notes](https://wiki.blender.org/release_notes/4.0/color_management/), located) and
  later added PBR Neutral
  ([pull request](https://projects.blender.org/blender/blender/pulls/118936), located).
- The AgX constants are from memory of the widely copied minimal shader version. Consistency
  checks: the outset matrix inverts the inset to 3e-15, and the curve maps the log position of
  0.18 to 0.497 and the top of the range to 0.999. I could not re-read the original today.

**Tags and the Apple shift**

- The Academy Software Foundation guidelines tested browsers with each transfer tag in 2022
  ([web colour preservation](https://academysoftwarefoundation.github.io/EncodingGuidelines/WebColorPreservation.html), read).
  sRGB was the most reliable. `bt709` followed the camera curve (about 1.95) on macOS but was
  treated as sRGB by Chrome on Windows. `gamma22` failed on macOS. The page also warns that from
  ffmpeg 7.1 `-colorspace` and `-color_range` convert pixels.
- [CineD's article](https://www.cined.com/quicktime-gamma-shift-bug-what-is-it-and-how-to-combat-it/)
  (read) gives the mechanism: ColorSync linearises Rec.709 with the inverse of 1.96 and then
  applies the display profile, so the contrast a 2.4 display would add is lost. It says this is
  specific to macOS.
- YouTube states its tag handling on its
  [upload settings page](https://support.google.com/youtube/answer/1722171) (read). The
  split-tag rule follows: local files tell colour-managed players the truth, and platform files
  give the platform nothing to convert.

**Conversion, banding, grain, audio.** These rest on the measurements in section 1. Background,
all located but not read today:
[FFmpeg colourspace wiki](https://trac.ffmpeg.org/wiki/colorspace),
[ASWF colour preservation](https://academysoftwarefoundation.github.io/EncodingGuidelines/ColorPreservation.html),
[Apple on AAC priming](https://developer.apple.com/documentation/quicktime-file-format/appendix_g_audio_priming_handling_encoder_delay_in_aac.md).

**Platforms.** [YouTube SDR](https://support.google.com/youtube/answer/1722171),
[YouTube HDR](https://support.google.com/youtube/answer/7126552),
[Vimeo](https://help.vimeo.com/hc/en-us/articles/12426043233169) and
[X](https://docs.x.com/x-api/media/quickstart/best-practices) were read today; none carries a
revision date. [Instagram's Reels page](https://help.instagram.com/1038071743007909) and
[Spotify's loudness page](https://support.spotify.com/is-en/artists/article/loudness-normalization/)
were located but not read.

## 3. Reference implementations and reading

| What | Licence | Use it for |
|---|---|---|
| [ACES 2.0 output transform documentation](https://docs.acescentral.com/system-components/output-transforms/) | Academy licence, permissive [unverified] | The tonescale table and design notes |
| [Blender AgX configuration](https://github.com/EaryChow/AgX) | Check before copying | The production AgX and its looks |
| [darktable AgX kernel](https://sources.debian.org/src/darktable/5.4.1-1/data/kernels/agx.cl) | GPL-3; read, do not copy | A parametric AgX with adjustable toe and shoulder |
| [Khronos PBR Neutral article](https://modelviewer.dev/examples/tone-mapping) | Apache-2.0 | Specification and rationale |
| [A closer look at tone mapping](https://therealmjp.github.io/posts/a-closer-look-at-tone-mapping) | Article | Context for the Hill fit |
| [ASWF encoding guidelines](https://academysoftwarefoundation.github.io/EncodingGuidelines/WebColorPreservation.html) | Open ASWF project | The best public test of ffmpeg colour flags against browsers |

All code in this note is our own, written from the formulas. The encoders are GPL (x264, x265)
and BSD (SVT-AV1); we call them as programs, so nothing links into the kit.

## 4. Open questions and traps

**Traps**

1. **Tags do not convert.** In ffmpeg 6.1 `-colorspace bt709` labels the file and leaves BT.601
   pixels in place. From 7.1 the same options also convert. Keep the explicit `scale` filter and
   re-run the colour probe after any ffmpeg upgrade.
2. **`-preset slow` at 1080p silently produces level 5.0.** Set `-level:v`.
3. **`-use_editlist 0` desynchronises the file** by two video frames and 21 ms of audio.
4. **Per-frame dither is wasted bits** in 8-bit H.264. Solve banding with bit depth.
5. **AgX look order.** Some shader ports take luma before the power **[unverified]**. That lands
   grey near 0.097 instead of 0.125. Ours follows the CDL order.
6. **The sRGB curve on a pure 2.2 panel** shows deep shadows darker than intended: scene 0.005
   displays at 43% of its intended light, 0.01 at 63%. Keep story detail above display-linear
   0.01.
7. **`sws_dither=ed` changed nothing** in the 16-to-8-bit path. Use `zscale` with
   `dither=error_diffusion` if the best 8-bit result matters and the build has zimg.

**Open questions worth a test**

1. What do Chrome and Safari do in late 2026 with 1-1-1 and 1-13-1 on macOS, Windows, iOS and
   Android? The public tests are from 2022. Check a grey-patch clip in both taggings on real
   devices.
2. What exactly does YouTube do when it converts an sRGB transfer? Upload both taggings and
   compare the downloaded streams numerically.
3. Does uploading 1440p or 2160p still earn a better bitrate ladder on YouTube than 1080p?
   Widely reported, unverified.
4. Do the banding and grain numbers hold on real frames? They come from synthetic ramps and
   grain. Repeat on a dark shot before fixing CRF values.
5. Is a port of the full ACES 2.0 transform worth it once HDR starts? It would give matching SDR
   and HDR pictures, which AgX does not define.
6. The Instagram and TikTok figures, loudness targets, ProRes data rates and the SVT-AV1 grain
   starting value are from memory. Confirm against the official pages.
