// Leonardo film kit · audio.h
// The soundtrack, every sample computed here: oscillators and noise, envelopes, filters, effects,
// voices for film sound design, music helpers, a mixer with a mastering chain, a loudness meter to
// ITU-R BS.1770, sound placed from simulation events, and WAV files.
//
//   namespace au = lk::audio;
//   au::Mixer mix(film_seconds);
//   mix.add("fx", au::boom(3.0, 45, 0.5f, 7), 2.0, -3.0f);       // a boom at 2.0 s of film time, 3 dB down
//   mix.send("fx", -12.0f);                                       // some of it into the reverb
//   film.score = [&](const std::string& wav) { return mix.render(wav); };
//
// Everything is stereo float at 48 kHz. Nothing reads the clock; a seed decides every random choice,
// so the same program writes the same bytes on any machine and any number of threads.
#pragma once

#include <cctype>
#include <map>

#include "anim.h"
#include "scene.h"

namespace lk {
namespace audio {

constexpr int RATE = 48000;
constexpr double RATE_D = 48000.0;
constexpr double PI_D = 3.14159265358979323846;
constexpr double TAU_D = 6.28318530717958647692;

inline float db_to_gain(float db) { return std::pow(10.0f, db * 0.05f); }
inline float gain_to_db(float g) { return g > 1e-10f ? 20.0f * std::log10(g) : -200.0f; }
// Seconds to a whole number of samples.
inline long to_samples(double seconds) { return (long)std::llround(seconds * RATE_D); }
// Amplitude of a decay that falls 60 dB in t60 seconds.
inline double exp_decay(double t, double t60) { return std::exp(-6.907755278982137 * t / std::max(1e-6, t60)); }
// Equal-power pan for a mono source: -1 left, 0 centre, +1 right. Each side is 3 dB down at the centre.
inline void pan_gains(float pan, float& gl, float& gr) {
  float a = (clampf(pan, -1.0f, 1.0f) + 1.0f) * (PI * 0.25f);
  gl = std::cos(a);
  gr = std::sin(a);
}

using Mono = std::vector<float>;

// ---------------------------------------------------------------------------------------------
// The stereo buffer
// ---------------------------------------------------------------------------------------------
struct Buffer {
  std::vector<float> l, r;
  int rate = RATE;  // only a file that was read can differ from 48000; nothing here resamples
  Buffer() = default;
  explicit Buffer(size_t frames) : l(frames, 0.0f), r(frames, 0.0f) {}
  static Buffer seconds(double s) { return Buffer((size_t)std::max(0L, to_samples(s))); }
  // A mono signal placed in the stereo field. At the centre both sides carry it at full level.
  static Buffer from_mono(const Mono& m, float pan = 0.0f) {
    Buffer b(m.size());
    float gl = 1, gr = 1;
    if (pan != 0.0f) { pan_gains(pan, gl, gr); gl *= 1.41421356f; gr *= 1.41421356f; }
    for (size_t i = 0; i < m.size(); ++i) { b.l[i] = m[i] * gl; b.r[i] = m[i] * gr; }
    return b;
  }
  size_t size() const { return l.size(); }
  bool empty() const { return l.empty(); }
  double duration() const { return (double)l.size() / (double)rate; }
  void resize(size_t n) { l.resize(n, 0.0f); r.resize(n, 0.0f); }
  Buffer& gain(float g) {
    for (float& v : l) v *= g;
    for (float& v : r) v *= g;
    return *this;
  }
  Buffer& gain_db(float db) { return gain(db_to_gain(db)); }
  // Largest sample magnitude.
  float peak() const {
    float p = 0;
    for (float v : l) p = std::max(p, std::fabs(v));
    for (float v : r) p = std::max(p, std::fabs(v));
    return p;
  }
  double rms() const {
    double s = 0;
    for (float v : l) s += (double)v * v;
    for (float v : r) s += (double)v * v;
    return l.empty() ? 0.0 : std::sqrt(s / (2.0 * (double)l.size()));
  }
  // The larger of the two channels' mean values: a constant offset that should be near zero.
  double dc() const {
    double a = 0, b = 0;
    for (float v : l) a += v;
    for (float v : r) b += v;
    return l.empty() ? 0.0 : std::max(std::fabs(a), std::fabs(b)) / (double)l.size();
  }
  // Adds src starting at a time in seconds. Panning a stereo source narrows it toward the side it moves to.
  Buffer& mix(const Buffer& src, double at_seconds = 0.0, float g = 1.0f, float pan = 0.0f, bool grow = true) {
    long start = to_samples(at_seconds), n = (long)src.size();
    if (grow && start + n > (long)size()) resize((size_t)(start + n));
    float gl = g, gr = g, w = 1.0f;
    if (pan != 0.0f) {
      pan_gains(pan, gl, gr);
      gl *= 1.41421356f * g; gr *= 1.41421356f * g;
      w = 1.0f - std::fabs(clampf(pan, -1.0f, 1.0f));
    }
    long i0 = std::max(0L, -start), i1 = std::min(n, (long)size() - start);
    for (long i = i0; i < i1; ++i) {
      float a = src.l[(size_t)i], b = src.r[(size_t)i];
      float m = 0.5f * (a + b), s = 0.5f * (a - b) * w;
      l[(size_t)(start + i)] += (m + s) * gl;
      r[(size_t)(start + i)] += (m - s) * gr;
    }
    return *this;
  }
};

// Raised-cosine fades. Every voice ends with these so nothing starts or stops with a click.
inline void fade_in(Buffer& b, double seconds) {
  size_t n = std::min(b.size(), (size_t)std::max(0L, to_samples(seconds)));
  for (size_t i = 0; i < n; ++i) {
    float w = 0.5f - 0.5f * std::cos(PI * ((float)i + 0.5f) / (float)n);
    b.l[i] *= w; b.r[i] *= w;
  }
}
inline void fade_out(Buffer& b, double seconds) {
  size_t n = std::min(b.size(), (size_t)std::max(0L, to_samples(seconds))), N = b.size();
  for (size_t i = 0; i < n; ++i) {
    float w = 0.5f - 0.5f * std::cos(PI * ((float)i + 0.5f) / (float)n);
    b.l[N - 1 - i] *= w; b.r[N - 1 - i] *= w;
  }
}
inline void fade_edges(Buffer& b, double in_seconds, double out_seconds) {
  fade_in(b, in_seconds);
  fade_out(b, out_seconds);
}
// Side signal scaled by width: 0 is mono, 1 leaves the buffer alone, 1.5 is wider.
inline void stereo_width(Buffer& b, float width) {
  for (size_t i = 0; i < b.size(); ++i) {
    float m = 0.5f * (b.l[i] + b.r[i]), s = 0.5f * (b.l[i] - b.r[i]) * width;
    b.l[i] = m + s; b.r[i] = m - s;
  }
}

// ---------------------------------------------------------------------------------------------
// WAV files
// ---------------------------------------------------------------------------------------------
// bits: 16 or 24 for integer PCM, 32 for float. Integer output gets triangular (TPDF) dither of one
// step unless dither is false; the dither depends only on (seed, sample, channel).
inline std::vector<uint8_t> encode_wav(const Buffer& b, int bits = 24, bool dither = true, uint32_t seed = 1) {
  if (bits != 16 && bits != 24 && bits != 32) bits = 24;
  const int bytes = bits / 8;
  const size_t n = b.size();
  const uint32_t data_bytes = (uint32_t)(n * 2 * (size_t)bytes);
  std::vector<uint8_t> out;
  out.reserve(44 + (size_t)data_bytes);
  auto put = [&](uint32_t x, int k) { for (int i = 0; i < k; ++i) out.push_back((uint8_t)(x >> (8 * i))); };
  auto tag = [&](const char* s) { out.insert(out.end(), s, s + 4); };
  tag("RIFF"); put(36 + data_bytes, 4); tag("WAVE");
  tag("fmt "); put(16, 4); put(bits == 32 ? 3 : 1, 2); put(2, 2); put((uint32_t)b.rate, 4);
  put((uint32_t)(b.rate * 2 * bytes), 4); put((uint32_t)(2 * bytes), 2); put((uint32_t)bits, 2);
  tag("data"); put(data_bytes, 4);
  const double scale = bits == 16 ? 32768.0 : 8388608.0;
  for (size_t i = 0; i < n; ++i)
    for (int ch = 0; ch < 2; ++ch) {
      float v = ch ? b.r[i] : b.l[i];
      if (!std::isfinite(v)) v = 0;
      if (bits == 32) {
        uint32_t x;
        std::memcpy(&x, &v, 4);
        put(x, 4);
        continue;
      }
      double x = (double)v * scale;
      if (dither) {
        uint32_t h = hash4(seed, (uint32_t)i, (uint32_t)ch, (uint32_t)((uint64_t)i >> 32));
        x += (double)u01(h) + (double)u01(hash32(h ^ 0x5bd1e995U)) - 1.0;
      }
      double q = std::floor(x + 0.5);
      q = q < -scale ? -scale : (q > scale - 1 ? scale - 1 : q);
      put((uint32_t)(int32_t)q, bytes);
    }
  return out;
}
inline bool write_wav(const std::string& path, const Buffer& b, int bits = 24, bool dither = true, uint32_t seed = 1) {
  std::vector<uint8_t> bytes = encode_wav(b, bits, dither, seed);
  FILE* f = std::fopen(path.c_str(), "wb");
  if (!f) return false;
  bool ok = std::fwrite(bytes.data(), 1, bytes.size(), f) == bytes.size();
  return std::fclose(f) == 0 && ok;
}
// Reads PCM of 8 to 32 bits or 32-bit float, mono or stereo (mono fills both sides; channels beyond
// two are dropped). The sample rate is reported in out.rate and never converted.
inline bool decode_wav(const std::vector<uint8_t>& d, Buffer& out) {
  auto u16 = [&](size_t p) { return (uint32_t)d[p] | ((uint32_t)d[p + 1] << 8); };
  auto u32 = [&](size_t p) { return (uint32_t)d[p] | ((uint32_t)d[p + 1] << 8) | ((uint32_t)d[p + 2] << 16) | ((uint32_t)d[p + 3] << 24); };
  if (d.size() < 12 || std::memcmp(d.data(), "RIFF", 4) != 0 || std::memcmp(d.data() + 8, "WAVE", 4) != 0) return false;
  size_t p = 12, data_at = 0, data_n = 0;
  uint32_t fmt = 0, ch = 0, bits = 0, rate = 0;
  while (p + 8 <= d.size()) {
    size_t n = u32(p + 4);
    if (std::memcmp(&d[p], "fmt ", 4) == 0 && n >= 16 && p + 8 + n <= d.size()) {
      fmt = u16(p + 8); ch = u16(p + 10); rate = u32(p + 12); bits = u16(p + 22);
      if (fmt == 0xfffe && n >= 26) fmt = u16(p + 8 + 24);  // extensible: the real format starts the GUID
    } else if (std::memcmp(&d[p], "data", 4) == 0) {
      data_at = p + 8;
      data_n = std::min(n, d.size() - data_at);
      break;
    }
    p += 8 + n + (n & 1);
  }
  const size_t bytes = bits / 8;
  if (!data_at || ch < 1 || (fmt != 1 && fmt != 3) || bytes < 1 || bytes > 4 || (fmt == 3 && bits != 32)) return false;
  const size_t frames = data_n / (bytes * ch);
  out = Buffer(frames);
  out.rate = (int)rate;
  const double full = (double)(1ULL << (bits - 1));
  for (size_t i = 0; i < frames; ++i)
    for (size_t c = 0; c < std::min<size_t>(ch, 2); ++c) {
      const uint8_t* q = &d[data_at + (i * ch + c) * bytes];
      float v;
      if (fmt == 3) {
        uint32_t x = (uint32_t)q[0] | ((uint32_t)q[1] << 8) | ((uint32_t)q[2] << 16) | ((uint32_t)q[3] << 24);
        std::memcpy(&v, &x, 4);
      } else if (bytes == 1) {
        v = (float)(((int)q[0] - 128) / 128.0);
      } else {
        int64_t x = 0;
        for (size_t k = 0; k < bytes; ++k) x |= (int64_t)q[k] << (8 * k);
        if (x >= (1LL << (bits - 1))) x -= 1LL << bits;
        v = (float)((double)x / full);
      }
      (c == 0 ? out.l : out.r)[i] = v;
    }
  if (ch == 1) out.r = out.l;
  return true;
}
inline bool read_wav(const std::string& path, Buffer& out) {
  FILE* f = std::fopen(path.c_str(), "rb");
  if (!f) return false;
  std::vector<uint8_t> d;
  uint8_t chunk[65536];
  size_t k;
  while ((k = std::fread(chunk, 1, sizeof(chunk), f)) > 0) d.insert(d.end(), chunk, chunk + k);
  std::fclose(f);
  return decode_wav(d, out);
}

// ---------------------------------------------------------------------------------------------
// Sources
// ---------------------------------------------------------------------------------------------
enum class Wave { Sine, Saw, Square, Triangle };

// The correction that turns a hard step into a band-limited one (two-sample polyBLEP). t is the
// phase in [0, 1), dt the phase step per sample.
inline double poly_blep(double t, double dt) {
  if (t < dt) { t /= dt; return t + t - t * t - 1.0; }
  if (t > 1.0 - dt) { t = (t - 1.0) / dt; return t * t + t + t + 1.0; }
  return 0.0;
}

namespace detail {
// A half-band low-pass, 63 taps, for halving the sample rate: every second tap but the centre is
// zero, so only 16 distinct values are kept. Kaiser-windowed sinc.
struct HalfBand {
  enum { PAIRS = 16 };
  double c[PAIRS];
  HalfBand() {
    auto bessel = [](double x) {
      double s = 1, t = 1;
      for (int k = 1; k < 48; ++k) { t *= (x / (2.0 * k)) * (x / (2.0 * k)); s += t; }
      return s;
    };
    double sum = 0;
    for (int j = 0; j < PAIRS; ++j) {
      double n = 2 * j + 1, w = n / (2.0 * PAIRS);
      c[j] = ((j & 1) ? -1.0 : 1.0) / (PI_D * n) * bessel(8.0 * std::sqrt(1.0 - w * w)) / bessel(8.0);
      sum += c[j];
    }
    for (int j = 0; j < PAIRS; ++j) c[j] *= 0.25 / sum;  // unity gain at DC with the centre tap of 0.5
  }
};
inline const HalfBand& half_band() {
  static const HalfBand h;
  return h;
}
}  // namespace detail

// An oscillator whose frequency may change every sample. Saw and square are corrected at their
// steps (polyBLEP) and the triangle at its corners, then, to push what aliasing is left out of
// hearing, the shape is made at twice the sample rate and brought down through a half-band filter.
// That filter delays saw, square and triangle by 15.5 samples; the sine is exact and undelayed.
struct Osc {
  Wave wave = Wave::Sine;
  double phase = 0;          // turns, in [0, 1)
  double pulse_width = 0.5;  // square only
  bool band_limited = true;  // false gives the naive shape, kept for comparison
  double hist[64];
  int pos = 0;
  Osc() { std::fill(hist, hist + 64, 0.0); }
  explicit Osc(Wave w, double start_phase = 0) : wave(w), phase(start_phase - std::floor(start_phase)) { std::fill(hist, hist + 64, 0.0); }
  // The waveform at phase t when the phase advances dt per step.
  double shape(double t, double dt) const {
    double y = 0;
    switch (wave) {
      case Wave::Sine: y = std::sin(TAU_D * t); break;
      case Wave::Saw:
        y = 2.0 * t - 1.0;
        if (band_limited) y -= poly_blep(t, dt);
        break;
      case Wave::Square: {
        y = (t < pulse_width ? 1.0 : -1.0) - (2.0 * pulse_width - 1.0);
        if (band_limited) {
          double t2 = t + 1.0 - pulse_width;
          if (t2 >= 1.0) t2 -= 1.0;
          y += poly_blep(t, dt) - poly_blep(t2, dt);
        }
        break;
      }
      case Wave::Triangle: {
        y = 1.0 - 4.0 * std::fabs(t - 0.5);
        if (band_limited && dt > 0) {
          // Each corner is rounded by the integral of the step correction (polyBLAMP).
          double d = t < dt ? t / dt : (t > 1.0 - dt ? (1.0 - t) / dt : 1.0);
          double e = std::fabs(t - 0.5) / dt;
          if (d < 1.0) y += 8.0 * dt * (1 - d) * (1 - d) * (1 - d) / 6.0;
          if (e < 1.0) y -= 8.0 * dt * (1 - e) * (1 - e) * (1 - e) / 6.0;
        }
        break;
      }
    }
    return y;
  }
  float tick(double hz) {
    const double dt = std::min(0.49, std::max(0.0, hz / RATE_D));
    if (wave == Wave::Sine || !band_limited) {
      double y = shape(phase, dt);
      phase += dt;
      if (phase >= 1.0) phase -= 1.0;
      return (float)y;
    }
    for (int k = 0; k < 2; ++k) {
      hist[pos] = shape(phase, dt * 0.5);
      pos = (pos + 1) & 63;
      phase += dt * 0.5;
      if (phase >= 1.0) phase -= 1.0;
    }
    const detail::HalfBand& h = detail::half_band();
    const int mid = pos - 32;  // the newest sample is at pos - 1; the filter is centred 31 behind it
    double acc = 0.5 * hist[mid & 63];
    for (int j = 0; j < detail::HalfBand::PAIRS; ++j) acc += h.c[j] * (hist[(mid - (2 * j + 1)) & 63] + hist[(mid + (2 * j + 1)) & 63]);
    return (float)acc;
  }
};
inline Mono oscillator(Wave w, double hz, double seconds, double phase = 0, bool band_limited = true) {
  Mono m((size_t)std::max(0L, to_samples(seconds)));
  Osc o(w, phase);
  o.band_limited = band_limited;
  for (float& v : m) v = o.tick(hz);
  return m;
}
inline Mono sine(double hz, double seconds, double phase = 0) { return oscillator(Wave::Sine, hz, seconds, phase); }
inline Mono saw(double hz, double seconds, double phase = 0) { return oscillator(Wave::Saw, hz, seconds, phase); }
inline Mono square(double hz, double seconds, double phase = 0) { return oscillator(Wave::Square, hz, seconds, phase); }
inline Mono triangle(double hz, double seconds, double phase = 0) { return oscillator(Wave::Triangle, hz, seconds, phase); }

enum class NoiseColor { White, Pink, Brown };

// Seeded noise. White is uniform in [-1, 1). Pink falls 3 dB per octave (Paul Kellet's filter bank)
// and brown 6 dB per octave above about 20 Hz; both are scaled to peak near 1.
struct Noise {
  Rng rng;
  NoiseColor color = NoiseColor::White;
  double b[7] = {0, 0, 0, 0, 0, 0, 0};
  double acc = 0;
  explicit Noise(uint32_t seed, NoiseColor c = NoiseColor::White) : rng(rng_for(seed, 0x6e6f6973U)), color(c) {}
  float white() { return rng.f() * 2.0f - 1.0f; }
  float tick() {
    double w = white();
    if (color == NoiseColor::White) return (float)w;
    if (color == NoiseColor::Brown) {
      acc = 0.99738 * acc + 0.04 * w;
      return (float)acc;
    }
    b[0] = 0.99886 * b[0] + w * 0.0555179;
    b[1] = 0.99332 * b[1] + w * 0.0750759;
    b[2] = 0.96900 * b[2] + w * 0.1538520;
    b[3] = 0.86650 * b[3] + w * 0.3104856;
    b[4] = 0.55000 * b[4] + w * 0.5329522;
    b[5] = -0.7616 * b[5] - w * 0.0168980;
    double p = b[0] + b[1] + b[2] + b[3] + b[4] + b[5] + b[6] + w * 0.5362;
    b[6] = w * 0.115926;
    return (float)(p * 0.16);
  }
};
inline Mono noise(NoiseColor c, double seconds, uint32_t seed) {
  Mono m((size_t)std::max(0L, to_samples(seconds)));
  Noise n(seed, c);
  for (float& v : m) v = n.tick();
  return m;
}
inline Mono white_noise(double seconds, uint32_t seed) { return noise(NoiseColor::White, seconds, seed); }
inline Mono pink_noise(double seconds, uint32_t seed) { return noise(NoiseColor::Pink, seconds, seed); }
inline Mono brown_noise(double seconds, uint32_t seed) { return noise(NoiseColor::Brown, seconds, seed); }

// ---------------------------------------------------------------------------------------------
// Envelopes
// ---------------------------------------------------------------------------------------------
// Attack, decay, sustain, release. Times in seconds, sustain as a level. The attack is linear; decay
// and release are exponential curves that land exactly on their targets.
struct Adsr {
  double a = 0.01, d = 0.15, s = 0.7, r = 0.25;
  Adsr() = default;
  Adsr(double attack, double decay, double sustain, double release) : a(attack), d(decay), s(sustain), r(release) {}
  static double curve(double x) {  // 1 at x = 0, 0 at x = 1
    const double e = std::exp(-5.0);
    return x >= 1 ? 0.0 : (std::exp(-5.0 * x) - e) / (1.0 - e);
  }
  double held_level(double t) const {
    if (t < a) return a > 0 ? t / a : 1.0;
    if (t < a + d) return s + (1.0 - s) * curve((t - a) / d);
    return s;
  }
  // Level at time t for a note released after `held` seconds.
  double at(double t, double held) const {
    if (t < 0) return 0;
    if (t <= held) return held_level(t);
    return r > 0 ? held_level(held) * curve((t - held) / r) : 0.0;
  }
  double total(double held) const { return held + r; }
  void apply(Mono& m, double held) const {
    for (size_t i = 0; i < m.size(); ++i) m[i] *= (float)at((double)i / RATE_D, held);
  }
  void apply(Buffer& b, double held) const {
    for (size_t i = 0; i < b.size(); ++i) {
      float e = (float)at((double)i / RATE_D, held);
      b.l[i] *= e; b.r[i] *= e;
    }
  }
};

// ---------------------------------------------------------------------------------------------
// Filters
// ---------------------------------------------------------------------------------------------
// A second-order section with the coefficients of Robert Bristow-Johnson's Audio EQ Cookbook.
// State is double precision so that filters at a few tens of hertz stay exact.
struct Biquad {
  double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
  double z1 = 0, z2 = 0;
  Biquad() = default;
  Biquad(double b0_, double b1_, double b2_, double a1_, double a2_) : b0(b0_), b1(b1_), b2(b2_), a1(a1_), a2(a2_) {}
  double tick(double x) {
    double y = b0 * x + z1;
    z1 = b1 * x - a1 * y + z2;
    z2 = b2 * x - a2 * y;
    return y;
  }
  void reset() { z1 = z2 = 0; }
  void run(Mono& m) { for (float& v : m) v = (float)tick(v); }
  // Gain of the filter at a frequency, from its transfer function.
  double magnitude(double hz) const {
    double w = TAU_D * hz / RATE_D, c1 = std::cos(w), s1 = std::sin(w), c2 = std::cos(2 * w), s2 = std::sin(2 * w);
    double nr = b0 + b1 * c1 + b2 * c2, ni = -(b1 * s1 + b2 * s2), dr = 1 + a1 * c1 + a2 * c2, di = -(a1 * s1 + a2 * s2);
    return std::sqrt((nr * nr + ni * ni) / (dr * dr + di * di));
  }
  enum Kind { LP, HP, BP, Notch, Peak, LowShelf, HighShelf, AllPass };
  static Biquad design(Kind kind, double hz, double q, double gain_db = 0) {
    hz = std::min(0.49 * RATE_D, std::max(1.0, hz));
    q = std::max(0.01, q);
    double w0 = TAU_D * hz / RATE_D, cw = std::cos(w0), sw = std::sin(w0), alpha = sw / (2.0 * q);
    double A = std::pow(10.0, gain_db / 40.0), sa = 2.0 * std::sqrt(A) * alpha;
    double b0 = 1, b1 = 0, b2 = 0, a0 = 1, a1 = 0, a2 = 0;
    switch (kind) {
      case LP: b0 = (1 - cw) / 2; b1 = 1 - cw; b2 = b0; a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha; break;
      case HP: b0 = (1 + cw) / 2; b1 = -(1 + cw); b2 = b0; a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha; break;
      case BP: b0 = alpha; b1 = 0; b2 = -alpha; a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha; break;
      case Notch: b0 = 1; b1 = -2 * cw; b2 = 1; a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha; break;
      case AllPass: b0 = 1 - alpha; b1 = -2 * cw; b2 = 1 + alpha; a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha; break;
      case Peak: b0 = 1 + alpha * A; b1 = -2 * cw; b2 = 1 - alpha * A; a0 = 1 + alpha / A; a1 = -2 * cw; a2 = 1 - alpha / A; break;
      case LowShelf:
        b0 = A * ((A + 1) - (A - 1) * cw + sa); b1 = 2 * A * ((A - 1) - (A + 1) * cw); b2 = A * ((A + 1) - (A - 1) * cw - sa);
        a0 = (A + 1) + (A - 1) * cw + sa; a1 = -2 * ((A - 1) + (A + 1) * cw); a2 = (A + 1) + (A - 1) * cw - sa;
        break;
      case HighShelf:
        b0 = A * ((A + 1) + (A - 1) * cw + sa); b1 = -2 * A * ((A - 1) + (A + 1) * cw); b2 = A * ((A + 1) + (A - 1) * cw - sa);
        a0 = (A + 1) - (A - 1) * cw + sa; a1 = 2 * ((A - 1) - (A + 1) * cw); a2 = (A + 1) - (A - 1) * cw - sa;
        break;
    }
    return Biquad(b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0);
  }
  // q = 0.7071 is the flattest (Butterworth) response for the low- and high-pass and the shelves.
  static Biquad lowpass(double hz, double q = 0.70710678) { return design(LP, hz, q); }
  static Biquad highpass(double hz, double q = 0.70710678) { return design(HP, hz, q); }
  static Biquad bandpass(double hz, double q = 1.0) { return design(BP, hz, q); }  // gain 1 at hz
  static Biquad notch(double hz, double q = 4.0) { return design(Notch, hz, q); }
  static Biquad allpass(double hz, double q = 0.70710678) { return design(AllPass, hz, q); }
  static Biquad peaking(double hz, double gain_db, double q = 1.0) { return design(Peak, hz, q, gain_db); }
  static Biquad low_shelf(double hz, double gain_db, double q = 0.70710678) { return design(LowShelf, hz, q, gain_db); }
  static Biquad high_shelf(double hz, double gain_db, double q = 0.70710678) { return design(HighShelf, hz, q, gain_db); }
};
// Runs a filter over both channels, each with its own fresh state.
inline void filter(Buffer& b, const Biquad& f) {
  Biquad fl = f, fr = f;
  fl.reset(); fr.reset();
  for (size_t i = 0; i < b.size(); ++i) { b.l[i] = (float)fl.tick(b.l[i]); b.r[i] = (float)fr.tick(b.r[i]); }
}

// A state-variable filter (Andrew Simper's trapezoidal form). It gives low, band and high outputs at
// once and stays stable while its frequency is swept every sample. `band` peaks at q; multiply it
// by 1/q for a band-pass with gain 1.
struct Svf {
  double g = 0, k = 1, a1 = 0, a2 = 0, a3 = 0, ic1 = 0, ic2 = 0;
  double low = 0, band = 0, high = 0;
  Svf() { set(1000, 0.7071); }
  Svf(double hz, double q) { set(hz, q); }
  void set(double hz, double q) {
    g = std::tan(PI_D * std::min(0.45 * RATE_D, std::max(5.0, hz)) / RATE_D);
    k = 1.0 / std::max(0.05, q);
    a1 = 1.0 / (1.0 + g * (g + k)); a2 = g * a1; a3 = g * a2;
  }
  void tick(double x) {
    double v3 = x - ic2, v1 = a1 * ic1 + a2 * v3, v2 = ic2 + a2 * ic1 + a3 * v3;
    ic1 = 2 * v1 - ic1; ic2 = 2 * v2 - ic2;
    low = v2; band = v1; high = x - k * v1 - v2;
  }
  double notch() const { return low + high; }
};
struct OnePole {
  double a = 1, y = 0;
  explicit OnePole(double hz = 1000) { set(hz); }
  void set(double hz) { a = 1.0 - std::exp(-TAU_D * std::max(0.0, hz) / RATE_D); }
  double lp(double x) { y += a * (x - y); return y; }
  double hp(double x) { return x - lp(x); }
};
// Removes a constant offset and nothing audible.
struct DcBlocker {
  double r, x1 = 0, y1 = 0;
  explicit DcBlocker(double hz = 10) : r(1.0 - TAU_D * hz / RATE_D) {}
  double tick(double x) {
    double y = x - x1 + r * y1;
    x1 = x; y1 = y;
    return y;
  }
};

// ---------------------------------------------------------------------------------------------
// Loudness to ITU-R BS.1770 and true peak
// ---------------------------------------------------------------------------------------------
namespace detail {
// Three of the four phases of a 4x interpolator: a Kaiser-windowed sinc, 32 input samples wide.
// The fourth phase is the samples themselves.
struct TpFilter {
  enum { HALF = 16 };
  float c[3][2 * HALF];
  TpFilter() {
    const double beta = 8.0;
    auto bessel = [](double x) {
      double s = 1, t = 1;
      for (int k = 1; k < 48; ++k) { t *= (x / (2.0 * k)) * (x / (2.0 * k)); s += t; }
      return s;
    };
    for (int ph = 1; ph <= 3; ++ph) {
      double d = ph / 4.0, sum = 0, tmp[2 * HALF];
      for (int j = 0; j < 2 * HALF; ++j) {
        double u = (double)(j - (HALF - 1)) - d, w = u / HALF;
        double win = bessel(beta * std::sqrt(std::max(0.0, 1.0 - w * w))) / bessel(beta);
        tmp[j] = (std::fabs(u) < 1e-12 ? 1.0 : std::sin(PI_D * u) / (PI_D * u)) * win;
        sum += tmp[j];
      }
      for (int j = 0; j < 2 * HALF; ++j) c[ph - 1][j] = (float)(tmp[j] / sum);
    }
  }
};
inline const TpFilter& tp_filter() {
  static const TpFilter f;
  return f;
}
}  // namespace detail

// For every sample, the largest magnitude the waveform reaches between it and the next one on either
// channel, found by interpolating to four times the sample rate.
inline std::vector<float> true_peak_envelope(const Buffer& b) {
  const int H = detail::TpFilter::HALF;
  const detail::TpFilter& f = detail::tp_filter();
  const size_t n = b.size();
  std::vector<float> env(n, 0.0f);
  if (n == 0) return env;
  std::vector<float> pad[2];
  for (int ch = 0; ch < 2; ++ch) {
    pad[ch].assign(n + 2 * (size_t)H, 0.0f);
    std::copy((ch ? b.r : b.l).begin(), (ch ? b.r : b.l).end(), pad[ch].begin() + (H - 1));
  }
  const int blocks = (int)((n + 8191) / 8192);
  parallel_for(0, blocks, [&](int blk, int) {
    size_t i0 = (size_t)blk * 8192, i1 = std::min(n, i0 + 8192);
    for (size_t i = i0; i < i1; ++i) {
      float m = 0;
      for (int ch = 0; ch < 2; ++ch) {
        const float* x = &pad[ch][i];  // x[j] is sample i + j - (H - 1)
        m = std::max(m, std::fabs(x[H - 1]));
        for (int ph = 0; ph < 3; ++ph) {
          float acc = 0;
          for (int j = 0; j < 2 * H; ++j) acc += x[j] * f.c[ph][j];
          m = std::max(m, std::fabs(acc));
        }
      }
      env[i] = m;
    }
  }, 4);
  return env;
}
// True peak as a linear value; 1.0 is full scale.
inline float true_peak(const Buffer& b) {
  float m = 0;
  for (float v : true_peak_envelope(b)) m = std::max(m, v);
  return m;
}
inline double true_peak_db(const Buffer& b) {
  float m = true_peak(b);
  return m > 0 ? 20.0 * std::log10((double)m) : -std::numeric_limits<double>::infinity();
}

struct Loudness {
  double integrated = -std::numeric_limits<double>::infinity();      // LUFS, gated, whole programme
  double short_term_max = -std::numeric_limits<double>::infinity();  // LUFS, loudest 3 s window
  double momentary_max = -std::numeric_limits<double>::infinity();   // LUFS, loudest 400 ms window
  double range = 0;                                                  // LU, EBU Tech 3342 loudness range
  double true_peak_db = -std::numeric_limits<double>::infinity();    // dBTP
  double sample_peak_db = -std::numeric_limits<double>::infinity();  // dBFS
};

// Measures a 48 kHz stereo buffer. K-weighting uses the two filters tabulated in BS.1770 (a high
// shelf, then the RLB high-pass); loudness is -0.691 + 10 log10 of the summed mean squares; gating
// uses 400 ms blocks with 75% overlap, an absolute gate at -70 LKFS and a relative gate 10 LU below
// the level of the blocks that pass the absolute gate.
inline Loudness measure_loudness(const Buffer& b, bool with_true_peak = true) {
  Loudness out;
  const double ninf = -std::numeric_limits<double>::infinity();
  Biquad sl(1.53512485958697, -2.69169618940638, 1.19839281085285, -1.69065929318241, 0.73248077421585), sr = sl;
  Biquad hl(1.0, -2.0, 1.0, -1.99004745483398, 0.99007225036621), hr = hl;
  const size_t hop = 4800, nsub = b.size() / hop;  // 100 ms steps
  std::vector<double> e(nsub, 0.0);
  double whole = 0;
  for (size_t i = 0; i < b.size(); ++i) {
    double yl = hl.tick(sl.tick(b.l[i])), yr = hr.tick(sr.tick(b.r[i]));
    double p = yl * yl + yr * yr;
    whole += p;
    if (i / hop < nsub) e[i / hop] += p;
  }
  auto lufs = [&](double mean_square) { return mean_square > 0 ? -0.691 + 10.0 * std::log10(mean_square) : ninf; };
  // Momentary blocks and the two gates.
  std::vector<double> z;
  for (size_t j = 0; j + 4 <= nsub; ++j) z.push_back((e[j] + e[j + 1] + e[j + 2] + e[j + 3]) / (4.0 * hop));
  double sum = 0;
  size_t cnt = 0;
  for (double v : z) {
    out.momentary_max = std::max(out.momentary_max, lufs(v));
    if (lufs(v) > -70.0) { sum += v; ++cnt; }
  }
  if (cnt > 0) {
    double rel = lufs(sum / (double)cnt) - 10.0;
    sum = 0; cnt = 0;
    for (double v : z)
      if (lufs(v) > -70.0 && lufs(v) > rel) { sum += v; ++cnt; }
    if (cnt > 0) out.integrated = lufs(sum / (double)cnt);
  }
  // Short-term loudness: 3 s windows every 100 ms. A buffer shorter than 3 s counts as one window.
  std::vector<double> st;
  for (size_t j = 0; j + 30 <= nsub; ++j) {
    double s = 0;
    for (size_t k = 0; k < 30; ++k) s += e[j + k];
    st.push_back(s / (30.0 * hop));
  }
  if (st.empty() && b.size() > 0) st.push_back(whole / (double)b.size());
  for (double v : st) out.short_term_max = std::max(out.short_term_max, lufs(v));
  // Loudness range: spread between the 10th and 95th percentiles of the gated short-term values.
  sum = 0; cnt = 0;
  for (double v : st)
    if (lufs(v) > -70.0) { sum += v; ++cnt; }
  if (cnt > 0) {
    double rel = lufs(sum / (double)cnt) - 20.0;
    std::vector<double> g;
    for (double v : st)
      if (lufs(v) > -70.0 && lufs(v) > rel) g.push_back(lufs(v));
    std::sort(g.begin(), g.end());
    if (g.size() > 1) {
      auto pct = [&](double p) { return g[(size_t)std::llround(p * (double)(g.size() - 1))]; };
      out.range = pct(0.95) - pct(0.10);
    }
  }
  float sp = b.peak();
  out.sample_peak_db = sp > 0 ? 20.0 * std::log10((double)sp) : ninf;
  if (with_true_peak) out.true_peak_db = true_peak_db(b);
  return out;
}
inline double integrated_lufs(const Buffer& b) { return measure_loudness(b, false).integrated; }

// ---------------------------------------------------------------------------------------------
// Effects
// ---------------------------------------------------------------------------------------------
struct DelayParams {
  double time = 0.375;        // seconds between echoes
  float feedback = 0.45f;     // how much of each echo feeds the next
  float mix = 0.35f;          // echo level against the dry signal
  float lowpass_hz = 4000;    // each repeat loses highs
  float highpass_hz = 200;    // and lows
  bool ping_pong = true;      // echoes alternate left and right
};
// Echoes with a filter in the feedback path. The result is longer than the input by the echo tail.
inline Buffer delay(const Buffer& in, const DelayParams& p = DelayParams()) {
  const size_t d = (size_t)std::max(1L, to_samples(p.time));
  const float fb = clampf(p.feedback, 0.0f, 0.95f);
  double repeats = fb > 0.001f ? std::log(0.001) / std::log((double)fb) : 1.0;
  const size_t tail = (size_t)std::min((double)d * (repeats + 1.0), 20.0 * RATE_D);
  Buffer out(in.size() + tail);
  std::vector<float> dl(d, 0.0f), dr(d, 0.0f);
  OnePole lpl(p.lowpass_hz), lpr(p.lowpass_hz), hpl(p.highpass_hz), hpr(p.highpass_hz);
  size_t w = 0;
  for (size_t i = 0; i < out.size(); ++i) {
    float xl = i < in.size() ? in.l[i] : 0.0f, xr = i < in.size() ? in.r[i] : 0.0f;
    float el = dl[w], er = dr[w];
    float fl = (float)hpl.hp(lpl.lp(el)) * fb, fr = (float)hpr.hp(lpr.lp(er)) * fb;
    if (p.ping_pong) { dl[w] = 0.5f * (xl + xr) + fr; dr[w] = fl; }
    else { dl[w] = xl + fl; dr[w] = xr + fr; }
    w = (w + 1) % d;
    out.l[i] = xl + p.mix * el;
    out.r[i] = xr + p.mix * er;
  }
  fade_out(out, std::min(0.05, (double)tail / RATE_D));
  return out;
}

struct ChorusParams {
  float rate_hz = 0.5f;    // speed of the slow pitch wobble
  float depth_ms = 2.5f;   // how far each voice's delay swings
  float delay_ms = 14.0f;  // centre delay
  float mix = 0.5f;        // 0 dry, 1 only the chorus voices
  int voices = 3;
};
// Copies of the signal on slowly swinging delays, different on each side: width and movement.
inline void chorus(Buffer& b, const ChorusParams& p = ChorusParams()) {
  const Buffer dry = b;
  const long n = (long)b.size();
  const int V = clampi(p.voices, 1, 8);
  auto tap = [n](const std::vector<float>& x, double pos) -> float {
    long i1 = (long)std::floor(pos);
    if (i1 < 1 || i1 + 2 >= n) return 0.0f;
    float t = (float)(pos - (double)i1), x0 = x[(size_t)(i1 - 1)], x1 = x[(size_t)i1], x2 = x[(size_t)(i1 + 1)], x3 = x[(size_t)(i1 + 2)];
    float c1 = 0.5f * (x2 - x0), c2 = x0 - 2.5f * x1 + 2.0f * x2 - 0.5f * x3, c3 = 0.5f * (x3 - x0) + 1.5f * (x1 - x2);
    return ((c3 * t + c2) * t + c1) * t + x1;
  };
  const float wet = p.mix / std::sqrt((float)V), keep = 1.0f - p.mix;
  for (int ch = 0; ch < 2; ++ch) {
    const std::vector<float>& x = ch ? dry.r : dry.l;
    std::vector<float>& y = ch ? b.r : b.l;
    for (long i = 0; i < n; ++i) {
      double acc = 0;
      for (int v = 0; v < V; ++v) {
        double ph = TAU_D * ((double)p.rate_hz * (1.0 + 0.17 * v) * (double)i / RATE_D + (double)v / V + 0.25 * ch);
        acc += tap(x, (double)i - ((double)p.delay_ms + (double)p.depth_ms * std::sin(ph)) * (RATE_D / 1000.0));
      }
      y[(size_t)i] = keep * x[(size_t)i] + wet * (float)acc;
    }
  }
}

struct ReverbParams {
  float decay = 2.2f;       // seconds for the tail to fall 60 dB, at low and middle frequencies
  float size = 1.0f;        // scales the room: 0.5 a small room, 1 a hall, 1.6 a cathedral
  float damp_hz = 5000;     // above this the tail dies faster, as it does in air
  float hf_ratio = 0.4f;    // decay time above damp_hz as a fraction of `decay`
  float predelay = 0.02f;   // seconds before the reverb starts
  float diffusion = 0.65f;  // smearing of the input before it enters the tank (0 to 0.8)
  float low_cut_hz = 120;   // lows are kept out of the reverb so the mix stays clear
  float mod = 1.0f;         // slow movement of some delays, which hides metallic ringing; 0 turns it off
  uint32_t seed = 1;
};
// A feedback delay network: sixteen delay lines of unrelated lengths feeding each other through a
// Hadamard matrix, each with a shelving loss set so the tail falls 60 dB in `decay` seconds.
// Returns the reverb alone (no dry signal), longer than the input by `tail` seconds; a negative
// tail picks one long enough for the decay. Steady noise comes out about as loud as it went in.
inline Buffer reverb(const Buffer& in, const ReverbParams& p = ReverbParams(), double tail = -1.0) {
  enum { N = 16 };
  const double decay = std::max(0.05, (double)p.decay), hf = clampf(p.hf_ratio, 0.05f, 1.0f);
  if (tail < 0) tail = decay * 1.15 + p.predelay + 0.25;
  const long n_in = (long)in.size(), n = n_in + std::max(0L, to_samples(tail));
  Buffer out((size_t)n);
  auto is_prime = [](int v) {
    for (int k = 2; k * k <= v; ++k)
      if (v % k == 0) return false;
    return v > 1;
  };
  int len[N];
  std::vector<float> line[N];
  size_t w[N];
  float glo[N], sb0[N], sb1[N], sa1[N], sx[N], sy[N];
  const double K = std::tan(PI_D * clampf(p.damp_hz, 200.0f, 20000.0f) / RATE_D);
  double mean_g2 = 0;
  for (int i = 0; i < N; ++i) {
    // Lengths spread evenly in pitch from 31 to 103 ms and moved to distinct primes, so echoes never line up.
    double ms = 31.0 * std::pow(103.0 / 31.0, ((double)i + 0.4 * hash01(p.seed, (uint32_t)i, 0x72657662U)) / (N - 0.6)) * std::max(0.1f, p.size);
    int L = std::max(67, (int)(ms * RATE_D / 1000.0));
    for (bool again = true; again;) {
      while (!is_prime(L)) ++L;
      again = false;
      for (int k = 0; k < i; ++k)
        if (len[k] == L) { ++L; again = true; }
    }
    len[i] = L;
    double g_lo = std::pow(10.0, -3.0 * L / (RATE_D * decay)), g_hi = std::pow(10.0, -3.0 * L / (RATE_D * decay * hf));
    double gamma = g_hi / g_lo, sg = std::sqrt(gamma), den = 1.0 + sg * K;
    sb0[i] = (float)((gamma + sg * K) / den); sb1[i] = (float)((sg * K - gamma) / den); sa1[i] = (float)((sg * K - 1.0) / den);
    glo[i] = (float)g_lo;
    mean_g2 += g_lo * g_lo / N;
    line[i].assign((size_t)L + 16, 0.0f);
    w[i] = 0; sx[i] = 0; sy[i] = 0;
  }
  const float norm = (float)std::sqrt((1.0 - mean_g2) / 2.0);
  struct Ap {
    std::vector<float> buf;
    size_t i = 0;
    float tick(float x, float g) {
      float d = buf[i], v = x + g * d;
      buf[i] = v;
      i = (i + 1) % buf.size();
      return d - g * v;
    }
  };
  static const int ap_len[2][4] = {{229, 173, 611, 449}, {241, 181, 631, 463}};
  Ap ap[2][4];
  for (int c = 0; c < 2; ++c)
    for (int k = 0; k < 4; ++k) ap[c][k].buf.assign((size_t)ap_len[c][k], 0.0f);
  const float dg = clampf(p.diffusion, 0.0f, 0.8f), depth = 6.0f * clampf(p.mod, 0.0f, 2.0f);
  Biquad hpl = Biquad::highpass(std::max(10.0f, p.low_cut_hz)), hpr = hpl;
  const long pre = std::max(0L, to_samples(p.predelay));
  for (long t = 0; t < n; ++t) {
    long src = t - pre;
    float xl = 0, xr = 0;
    if (src >= 0 && src < n_in) { xl = in.l[(size_t)src]; xr = in.r[(size_t)src]; }
    xl = (float)hpl.tick(xl); xr = (float)hpr.tick(xr);
    for (int k = 0; k < 4; ++k) { xl = ap[0][k].tick(xl, dg); xr = ap[1][k].tick(xr, dg); }
    float o[N], f[N], yl = 0, yr = 0;
    for (int i = 0; i < N; ++i) {
      const size_t sz = line[i].size();
      if (depth > 0 && (i & 3) == 0) {
        double m = depth * std::sin(TAU_D * (0.31 + 0.11 * i) * (double)t / RATE_D + i);
        double rp = (double)w[i] - len[i] - m;
        if (rp < 0) rp += (double)sz;
        size_t i0 = (size_t)rp;
        float fr = (float)(rp - (double)i0);
        i0 %= sz;
        o[i] = line[i][i0] * (1.0f - fr) + line[i][(i0 + 1) % sz] * fr;
      } else {
        o[i] = line[i][(w[i] + sz - (size_t)len[i]) % sz];
      }
      // The two outputs read the lines with different sign patterns, which makes them unalike.
      yl += (i & 4) ? -o[i] : o[i];
      yr += (i & 8) ? -o[i] : o[i];
      float y = sb0[i] * o[i] + sb1[i] * sx[i] - sa1[i] * sy[i];
      sx[i] = o[i]; sy[i] = y;
      f[i] = y * glo[i];
    }
    out.l[(size_t)t] = yl * norm;
    out.r[(size_t)t] = yr * norm;
    for (int h = 1; h < N; h <<= 1)
      for (int i = 0; i < N; i += h << 1)
        for (int j = i; j < i + h; ++j) {
          float a = f[j], c = f[j + h];
          f[j] = a + c; f[j + h] = a - c;
        }
    for (int i = 0; i < N; ++i) {
      line[i][w[i]] = 0.25f * (f[i] + ((i & 1) ? -xl : xl) + ((i & 2) ? -xr : xr));
      w[i] = (w[i] + 1) % line[i].size();
    }
  }
  fade_out(out, std::min(0.5, 0.3 * tail));
  return out;
}

// Soft clipping with tanh. drive_db pushes the signal into the curve; a full-scale peak stays at
// full scale, quieter material comes up and gains harmonics. mix blends with the clean signal.
inline void saturation(Buffer& b, float drive_db = 6.0f, float mix = 1.0f) {
  const float d = std::max(0.01f, db_to_gain(drive_db)), k = 1.0f / std::tanh(d);
  for (size_t i = 0; i < b.size(); ++i) {
    b.l[i] += mix * (std::tanh(d * b.l[i]) * k - b.l[i]);
    b.r[i] += mix * (std::tanh(d * b.r[i]) * k - b.r[i]);
  }
}

struct CompressorParams {
  float threshold_db = -18;
  float ratio = 3;
  float attack = 0.010f;   // seconds
  float release = 0.150f;  // seconds
  float knee_db = 6;
  float makeup_db = 0;
};
// A feed-forward compressor, both channels moved together. With `key` the level is read from that
// buffer in place of the signal itself (sidechain): music ducking under an impact, for one.
// Returns the largest gain reduction in dB.
inline float compress(Buffer& b, const CompressorParams& p = CompressorParams(), const Buffer* key = nullptr) {
  const Buffer& k = key ? *key : b;
  const double att = std::exp(-1.0 / (std::max(1e-4, (double)p.attack) * RATE_D));
  const double rel = std::exp(-1.0 / (std::max(1e-3, (double)p.release) * RATE_D));
  const double slope = 1.0 - 1.0 / std::max(1.0, (double)p.ratio), knee = std::max(0.0, (double)p.knee_db);
  const float makeup = db_to_gain(p.makeup_db);
  double gr = 0, max_gr = 0;
  for (size_t i = 0; i < b.size(); ++i) {
    float lvl = i < k.size() ? std::max(std::fabs(k.l[i]), std::fabs(k.r[i])) : 0.0f;
    double over = (lvl > 1e-9f ? 20.0 * std::log10((double)lvl) : -180.0) - p.threshold_db, want;
    if (2 * over <= -knee) want = 0;
    else if (2 * over < knee) want = slope * (over + knee / 2) * (over + knee / 2) / (2 * knee);
    else want = slope * over;
    gr = want + (gr - want) * (want > gr ? att : rel);
    max_gr = std::max(max_gr, gr);
    float g = (float)std::pow(10.0, -gr / 20.0) * makeup;
    b.l[i] *= g; b.r[i] *= g;
  }
  return (float)max_gr;
}

// A limiter that sees the waveform between the samples. The gain needed at each sample is found
// from the 4x-oversampled peak, spread over `lookahead_ms` either side so the gain is already down
// when a peak arrives, then let go over `release_ms`. The result is checked and, if the true peak
// still reads above the ceiling, trimmed, so the ceiling always holds. Returns the largest gain
// reduction in dB.
inline float limit(Buffer& b, float ceiling_db = -1.0f, float lookahead_ms = 5.0f, float release_ms = 80.0f) {
  const long n = (long)b.size();
  if (n == 0) return 0;
  const float ceiling = db_to_gain(ceiling_db), aim = ceiling * 0.992f;
  std::vector<float> env = true_peak_envelope(b);
  float worst = 0;
  for (float v : env) worst = std::max(worst, v);
  float max_red = 0;
  if (worst > aim) {
    const long h = std::max(1L, to_samples(lookahead_ms / 1000.0));
    std::vector<float> req((size_t)n), mn((size_t)n);
    for (long i = 0; i < n; ++i) req[(size_t)i] = env[(size_t)i] > aim ? aim / env[(size_t)i] : 1.0f;
    // Smallest required gain within h samples either side (a sliding minimum).
    std::vector<long> dq((size_t)n);
    long head = 0, tail = 0, next = 0;
    for (long i = 0; i < n; ++i) {
      for (; next < n && next <= i + h; ++next) {
        while (tail > head && req[(size_t)dq[(size_t)(tail - 1)]] >= req[(size_t)next]) --tail;
        dq[(size_t)tail++] = next;
      }
      while (dq[(size_t)head] < i - h) ++head;
      mn[(size_t)i] = req[(size_t)dq[(size_t)head]];
    }
    // Recover slowly after each dip; the gain never rises above what is required.
    const double kr = 1.0 - std::exp(-1.0 / (std::max(1.0, (double)release_ms) * 0.001 * RATE_D));
    double g = 1.0;
    for (long i = 0; i < n; ++i) {
      g += (1.0 - g) * kr;
      if (g > mn[(size_t)i]) g = mn[(size_t)i];
      mn[(size_t)i] = (float)g;
    }
    // A moving average over the same window rounds the corners. Every value averaged is at most
    // the gain required at the centre, so the smoothed gain is too.
    std::vector<double> cum((size_t)n + 1, 0.0);
    for (long i = 0; i < n; ++i) cum[(size_t)i + 1] = cum[(size_t)i] + mn[(size_t)i];
    for (long i = 0; i < n; ++i) {
      long a = std::max(0L, i - h), c = std::min(n - 1, i + h);
      float gain = (float)((cum[(size_t)c + 1] - cum[(size_t)a]) / (double)(c - a + 1));
      gain = std::min(gain, req[(size_t)i]);
      max_red = std::max(max_red, 1.0f - gain);
      b.l[(size_t)i] *= gain; b.r[(size_t)i] *= gain;
    }
  }
  float tp = true_peak(b);
  if (tp > ceiling) b.gain(ceiling / tp * 0.9995f);
  return max_red > 0 ? -gain_to_db(1.0f - max_red) : 0.0f;
}

// ---------------------------------------------------------------------------------------------
// Music helpers
// ---------------------------------------------------------------------------------------------
// MIDI note number to frequency: 69 is the A at 440 Hz, 60 is middle C.
inline double midi_hz(double note) { return 440.0 * std::pow(2.0, (note - 69.0) / 12.0); }
inline double hz_midi(double hz) { return 69.0 + 12.0 * std::log2(std::max(1e-9, hz) / 440.0); }
// "C4" is 60, "F#3" is 54, "Bb2" is 46. Returns -1 for text that is not a note.
inline int note_number(const std::string& name) {
  static const int base[7] = {9, 11, 0, 2, 4, 5, 7};  // A B C D E F G
  if (name.empty()) return -1;
  int c = std::toupper((unsigned char)name[0]);
  if (c < 'A' || c > 'G') return -1;
  int n = base[c - 'A'];
  size_t i = 1;
  for (; i < name.size() && (name[i] == '#' || name[i] == 'b'); ++i) n += name[i] == '#' ? 1 : -1;
  if (i >= name.size()) return -1;
  return n + 12 * (std::atoi(name.c_str() + i) + 1);
}

enum class Scale { Major, Minor, HarmonicMinor, Dorian, Phrygian, Lydian, Mixolydian, PentatonicMajor, PentatonicMinor, Blues, WholeTone, Chromatic };
// Semitones above the root for each step of a scale.
inline const std::vector<int>& scale_steps(Scale s) {
  static const std::vector<int> t[12] = {
      {0, 2, 4, 5, 7, 9, 11}, {0, 2, 3, 5, 7, 8, 10}, {0, 2, 3, 5, 7, 8, 11}, {0, 2, 3, 5, 7, 9, 10}, {0, 1, 3, 5, 7, 8, 10},
      {0, 2, 4, 6, 7, 9, 11}, {0, 2, 4, 5, 7, 9, 10}, {0, 2, 4, 7, 9},          {0, 3, 5, 7, 10},        {0, 3, 5, 6, 7, 10},
      {0, 2, 4, 6, 8, 10},    {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11}};
  return t[(int)s];
}
// The note on a scale degree. Degree 0 is the root, the scale's length is the octave, negatives go down.
inline int degree(int root, Scale s, int deg) {
  const std::vector<int>& st = scale_steps(s);
  int n = (int)st.size(), oct = deg >= 0 ? deg / n : -((-deg + n - 1) / n);
  return root + 12 * oct + st[(size_t)(deg - oct * n)];
}
enum class Chord { Major, Minor, Dim, Aug, Sus2, Sus4, Maj7, Min7, Dom7, Add9, Min9, Power };
// The notes of a chord on a root. Each inversion moves the lowest note up an octave.
inline std::vector<int> chord(int root, Chord c, int inversion = 0) {
  static const std::vector<int> t[12] = {{0, 4, 7}, {0, 3, 7}, {0, 3, 6}, {0, 4, 8},     {0, 2, 7},         {0, 5, 7},
                                         {0, 4, 7, 11}, {0, 3, 7, 10}, {0, 4, 7, 10}, {0, 4, 7, 14}, {0, 3, 7, 10, 14}, {0, 7, 12}};
  std::vector<int> v = t[(int)c];
  for (int& x : v) x += root;
  for (int k = 0; k < inversion && !v.empty(); ++k) {
    v.push_back(v.front() + 12);
    v.erase(v.begin());
  }
  return v;
}
// A chord built inside a scale by stacking thirds on a degree: count 3 is a triad, 4 a seventh.
inline std::vector<int> scale_chord(int root, Scale s, int deg, int count = 3) {
  std::vector<int> v;
  for (int k = 0; k < count; ++k) v.push_back(degree(root, s, deg + 2 * k));
  return v;
}

// Musical time tied to film time. With fps 24 and 120 BPM a beat lasts 12 frames, so a cut placed
// on a multiple of 12 frames lands on the beat.
struct Tempo {
  double bpm = 120, fps = 24;
  int beats_per_bar = 4;
  double offset = 0;  // film seconds at which beat 0 falls
  Tempo() = default;
  Tempo(double bpm_, double fps_ = 24, int beats_per_bar_ = 4, double offset_ = 0) : bpm(bpm_), fps(fps_), beats_per_bar(beats_per_bar_), offset(offset_) {}
  // The tempo at which one beat is exactly this many frames.
  static Tempo from_frames(double frames_per_beat, double fps_ = 24, int beats_per_bar_ = 4) {
    return Tempo(60.0 * fps_ / frames_per_beat, fps_, beats_per_bar_);
  }
  // The tempo nearest to `want_bpm` whose beat is a whole number of frames.
  static Tempo locked(double want_bpm, double fps_ = 24, int beats_per_bar_ = 4) {
    return from_frames(std::max(1.0, std::round(60.0 * fps_ / want_bpm)), fps_, beats_per_bar_);
  }
  double beat_seconds() const { return 60.0 / bpm; }
  double frames_per_beat() const { return fps * 60.0 / bpm; }
  bool frame_locked() const { return std::fabs(frames_per_beat() - std::round(frames_per_beat())) < 1e-9; }
  double time(double beat) const { return offset + beat * 60.0 / bpm; }                 // film seconds of a beat
  double bar_time(int bar, double beat = 0) const { return time(bar * beats_per_bar + beat); }
  double beat_at(double seconds) const { return (seconds - offset) * bpm / 60.0; }
  int frame(double beat) const { return (int)std::llround(time(beat) * fps); }        // film frame of a beat
  double beat_of_frame(int f) const { return beat_at((double)f / fps); }
  // The frame of the grid line nearest to a frame; grid_beats 1 snaps to beats, 4 to bars of four, 0.5 to eighths.
  int snap_frame(int f, double grid_beats = 1.0) const { return frame(std::round(beat_of_frame(f) / grid_beats) * grid_beats); }
  // Every frame below total_frames on which a grid line falls: the places a cut can go.
  std::vector<int> grid_frames(int total_frames, double grid_beats = 1.0) const {
    std::vector<int> v;
    for (int k = (int)std::ceil(beat_at(0.0) / grid_beats - 1e-9);; ++k) {
      int f = frame(k * grid_beats);
      if (f >= total_frames) break;
      if (f >= 0) v.push_back(f);
    }
    return v;
  }
};

// Every voice is a function of duration in seconds, pitch in hertz, brightness 0 to 1 and a seed.
using VoiceFn = std::function<Buffer(double dur, float hz, float bright, uint32_t seed)>;

struct Note {
  double beat = 0, beats = 1;
  int midi = 60;
  float vel = 0.8f;
};
// Notes on a beat grid.
struct Pattern {
  std::vector<Note> notes;
  Pattern& note(double beat, double beats, int midi, float vel = 0.8f) {
    notes.push_back(Note{beat, beats, midi, vel});
    return *this;
  }
  Pattern& chord(double beat, double beats, const std::vector<int>& midis, float vel = 0.8f) {
    for (int m : midis) note(beat, beats, m, vel);
    return *this;
  }
  // Steps through the given notes in order, one every `step` beats, `count` times.
  Pattern& arp(double beat, double step, int count, const std::vector<int>& midis, float vel = 0.8f, double gate = 1.0) {
    for (int k = 0; k < count && !midis.empty(); ++k) note(beat + k * step, step * gate, midis[(size_t)k % midis.size()], vel);
    return *this;
  }
  // Appends `times` more copies of what is there now, each `every_beats` later than the last.
  Pattern& repeat(double every_beats, int times) {
    size_t n0 = notes.size();
    for (int k = 1; k <= times; ++k)
      for (size_t i = 0; i < n0; ++i) {
        Note c = notes[i];
        c.beat += every_beats * k;
        notes.push_back(c);
      }
    return *this;
  }
  Pattern& transpose(int semitones) {
    for (Note& x : notes) x.midi += semitones;
    return *this;
  }
  double end_beat() const {
    double e = 0;
    for (const Note& x : notes) e = std::max(e, x.beat + x.beats);
    return e;
  }
};
struct SeqParams {
  float bright = 0.5f;         // brightness of a note at velocity 1
  float vel_to_bright = 0.3f;  // softer notes are this much duller
  double release = 0.3;        // seconds a note may ring past its length
  double swing = 0;            // delays every second half-beat by this fraction of a half-beat
  float gain_db = 0;
  uint32_t seed = 1;
  bool vary = false;           // true gives each note its own seed
};
// Plays a pattern with a voice. The buffer is laid out in film time, so add it to the mixer at 0.
inline Buffer sequence(const Pattern& pat, const Tempo& tempo, const VoiceFn& voice, const SeqParams& sp = SeqParams()) {
  Buffer out;
  std::map<std::string, Buffer> cache;
  const float g0 = db_to_gain(sp.gain_db);
  for (size_t i = 0; i < pat.notes.size(); ++i) {
    const Note& nt = pat.notes[i];
    double beat = nt.beat;
    double half = beat * 2.0, fr = half - std::floor(half);
    if (sp.swing > 0 && fr < 1e-6 && ((long)std::floor(half) & 1)) beat += 0.5 * sp.swing;
    double dur = nt.beats * tempo.beat_seconds() + sp.release;
    float bright = saturate(sp.bright - sp.vel_to_bright * (1.0f - nt.vel));
    uint32_t seed = sp.vary ? hash4(sp.seed, (uint32_t)i, 0x736571U) : sp.seed;
    std::string key = strf("%d/%.6f/%.4f/%u", nt.midi, dur, bright, seed);
    auto it = cache.find(key);
    if (it == cache.end()) it = cache.emplace(key, voice(dur, (float)midi_hz(nt.midi), bright, seed)).first;
    double at = tempo.time(beat);
    if (at < 0) continue;
    out.mix(it->second, at, nt.vel * g0);
  }
  return out;
}

// ---------------------------------------------------------------------------------------------
// Voices for sound design
// ---------------------------------------------------------------------------------------------
namespace detail {
// One ringing mode of a struck object: a sine that dies away.
struct Partial {
  double hz, amp, t60;
  float pan;
};
// Adds each partial as amp * sin(2 pi hz t) falling 60 dB in t60 seconds. A sine starts from zero,
// so the onset has no step.
inline void add_partials(Buffer& out, const std::vector<Partial>& ps, double at = 0) {
  const size_t n = out.size(), start = (size_t)std::max(0L, to_samples(at));
  for (const Partial& p : ps) {
    if (p.hz <= 0 || p.hz >= 0.45 * RATE_D || p.amp == 0 || start >= n) continue;
    double w = TAU_D * p.hz / RATE_D, r = std::pow(10.0, -3.0 / (std::max(1e-3, p.t60) * RATE_D));
    double cw = std::cos(w) * r, sw = std::sin(w) * r, c = 1, s = 0;
    float gl, gr;
    pan_gains(p.pan, gl, gr);
    gl *= (float)(p.amp * 1.41421356); gr *= (float)(p.amp * 1.41421356);
    size_t stop = std::min(n, start + (size_t)(std::max(1e-3, p.t60) * RATE_D * (100.0 / 60.0)) + 1);  // 100 dB down
    for (size_t i = start; i < stop; ++i) {
      out.l[i] += gl * (float)s; out.r[i] += gr * (float)s;
      double c2 = c * cw - s * sw;
      s = s * cw + c * sw;
      c = c2;
    }
  }
}
// Takes out anything below hearing, fades both ends and sets the peak, so every voice arrives at
// a known level without clicks or offset.
inline void finish(Buffer& b, double in_seconds, double out_seconds, float peak = 0.8f) {
  filter(b, Biquad::highpass(18));  // noise-built voices drift below hearing; that only wastes headroom
  fade_edges(b, in_seconds, out_seconds);
  float pk = b.peak();
  if (pk > 1e-9f) b.gain(peak / pk);
}
inline double smooth01(double x) {
  x = x < 0 ? 0 : (x > 1 ? 1 : x);
  return x * x * (3 - 2 * x);
}
inline size_t frames_for(double dur) { return (size_t)std::max(64L, to_samples(dur)); }
}  // namespace detail

enum class Solid { Wood, Metal, Stone, Glass };

// Something hard being struck, by modal synthesis: a set of ringing modes whose spacing, lifetime
// and balance belong to the material, plus the noise of the contact and the push of a heavy body.
// dur caps the ring; hz is the lowest mode (wood 90-400, metal 150-1200, stone 200-600, glass
// 900-4000); brightness is how hard the contact is.
inline Buffer impact(double dur, float hz, float bright, uint32_t seed, Solid solid = Solid::Wood) {
  Rng rng = rng_for(seed, 0x696d70U, (uint32_t)solid);
  bright = saturate(bright);
  double ring = 0.3, damp = 1.0, tilt = 0.5, thump = 0.5, crack = 0.3, crack_hz = 2000, crack_len = 0.006;
  bool twins = false;
  std::vector<double> ratios;
  switch (solid) {
    case Solid::Wood:  // a bar's modes plus a few of the body, all short-lived: a knock
      ring = 0.32; damp = 1.1; tilt = 0.7; thump = 0.55; crack = 0.35; crack_hz = 1800; crack_len = 0.006;
      ratios = {1.0, 2.76, 5.40, 8.93, 13.34, 18.64};
      for (int k = 0; k < 5; ++k) ratios.push_back(1.3 * std::pow(7.0, (double)rng.f()));
      break;
    case Solid::Metal:  // many unrelated modes in close pairs that ring for seconds and beat
      ring = 3.2; damp = 0.55; tilt = 0.25; thump = 0.2; crack = 0.25; crack_hz = 5000; crack_len = 0.004; twins = true;
      for (int k = 0; k < 22; ++k) ratios.push_back((1.0 + 0.58 * k + 0.085 * k * k) * (1.0 + 0.05 * ((double)rng.f() - 0.5)));
      break;
    case Solid::Stone:  // a dense cluster that is gone in a tenth of a second, under a loud clack
      ring = 0.09; damp = 0.35; tilt = 0.1; thump = 0.8; crack = 0.9; crack_hz = 3200; crack_len = 0.012;
      for (int k = 0; k < 16; ++k) ratios.push_back(std::pow(11.0, (double)rng.f()));
      break;
    case Solid::Glass:  // a few pure, widely spaced modes: a clink
      ring = 1.3; damp = 0.8; tilt = 0.35; thump = 0.0; crack = 0.3; crack_hz = 7000; crack_len = 0.003; twins = true;
      for (double r0 : {1.0, 2.32, 4.25, 6.63, 9.38, 12.5}) ratios.push_back(r0 * (1.0 + 0.02 * ((double)rng.f() - 0.5)));
      break;
  }
  const double T0 = std::min(ring, std::max(0.02, dur * 0.9));
  const double fc = 350.0 * std::pow(2.0, bright * 5.5);  // a harder contact excites higher modes
  std::vector<detail::Partial> ps;
  for (double r0 : ratios) {
    double f = hz * r0;
    if (f > 20000) continue;
    double amp = std::pow(r0, -tilt) / (1.0 + (f / fc) * (f / fc)) * (0.6 + 0.8 * (double)rng.f());
    double t60 = std::max(0.004, T0 * std::pow(r0, -damp));
    float pan = (rng.f() * 2 - 1) * 0.5f;
    ps.push_back({f, amp, t60, pan});
    if (twins) ps.push_back({f * (1.002 + 0.006 * (double)rng.f()), amp * 0.6, t60 * 0.9, -pan});
  }
  Buffer out(detail::frames_for(std::min(dur, T0 * 1.15 + 0.1)));
  detail::add_partials(out, ps);
  float pk = out.peak();
  if (pk > 1e-9f) out.gain(1.0f / pk);
  Noise nl(hash4(seed, 11)), nr(hash4(seed, 12));
  const double ch = crack_hz * (0.6 + 0.8 * bright), cg = crack * (0.3 + 0.7 * bright);
  Svf cl(ch, 0.8), cr(ch, 0.8);
  const double f_th = std::min(120.0, std::max(40.0, hz * 0.5));
  double ph = 0;
  for (size_t i = 0; i < out.size(); ++i) {
    double t = (double)i / RATE_D;
    if (t > 0.5) break;
    cl.tick(nl.tick()); cr.tick(nr.tick());
    double ce = exp_decay(t, crack_len * 3) * std::min(1.0, t / 0.0002) * cg * 1.6;
    ph += f_th * (1.0 + 1.8 * std::exp(-t / 0.012)) / RATE_D;
    double th = std::sin(TAU_D * ph) * exp_decay(t, 0.16) * thump * 0.9;
    out.l[i] += (float)(cl.band * ce + th);
    out.r[i] += (float)(cr.band * ce + th);
  }
  detail::finish(out, 0.0002, std::min(0.03, dur * 0.2));
  return out;
}
// impact() for one material, in the shape the sequencer and the event placer take.
inline VoiceFn impact_of(Solid solid) {
  return [solid](double dur, float hz, float bright, uint32_t seed) { return impact(dur, hz, bright, seed, solid); };
}

// The low hit under a title or an explosion: a sub that drops in pitch as it lands, a body of
// filtered noise that closes down, and a crack on top. hz is where the sub comes to rest (35-60).
inline Buffer boom(double dur, float hz, float bright, uint32_t seed) {
  bright = saturate(bright);
  Buffer out(detail::frames_for(dur));
  Noise nl(hash4(seed, 1), NoiseColor::Brown), nr(hash4(seed, 2), NoiseColor::Brown), nc(hash4(seed, 3), NoiseColor::Brown);
  Noise wl(hash4(seed, 4)), wr(hash4(seed, 5));
  const double crack_hz = 1200 + 2800 * bright, crack_t60 = 0.05 + 0.05 * bright;
  Svf bl, br, cl(crack_hz, 0.9), cr(crack_hz, 0.9);
  double ph = 0;
  for (size_t i = 0; i < out.size(); ++i) {
    double t = (double)i / RATE_D, att = std::min(1.0, t / 0.004);
    ph += hz * (1.0 + 2.2 * std::exp(-t / 0.045)) / RATE_D;
    double sub = (std::sin(TAU_D * ph) + 0.25 * std::sin(2 * TAU_D * ph) * std::exp(-t / (0.1 * dur))) * exp_decay(t, 0.85 * dur) * att;
    if ((i & 31) == 0) {
      double fc = 90 + (300 + 1500 * bright) * std::exp(-t / (0.12 * dur));
      bl.set(fc, 0.7); br.set(fc, 0.7);
    }
    double common = nc.tick();
    bl.tick(0.7 * common + 0.5 * nl.tick()); br.tick(0.7 * common + 0.5 * nr.tick());
    double be = exp_decay(t, 0.5 * dur) * att * 2.2;
    cl.tick(wl.tick()); cr.tick(wr.tick());
    double ce = exp_decay(t, crack_t60) * std::min(1.0, t / 0.0005) * (0.25 + 0.6 * bright);
    out.l[i] = (float)std::tanh(1.4 * (sub + bl.low * be + cl.band * ce));
    out.r[i] = (float)std::tanh(1.4 * (sub + br.low * be + cr.band * ce));
  }
  detail::finish(out, 0.0005, std::min(0.25, 0.2 * dur));
  return out;
}

// A sine that falls from hz to a third of it and fades: the floor dropping away. Mono, as sub
// bass should be. Brightness adds harmonics so it still reads on small speakers.
inline Buffer sub_drop(double dur, float hz, float bright, uint32_t seed) {
  Buffer out(detail::frames_for(dur));
  const double d = 1.0 + 3.0 * saturate(bright), k = 1.0 / std::tanh(d);
  double ph = 0;
  for (size_t i = 0; i < out.size(); ++i) {
    double t = (double)i / RATE_D, u = t / dur;
    double f = hz * (0.3 + 0.7 * std::exp(-3.5 * u)) * (1.0 + 0.008 * noise1((float)(t * 2.5), seed));
    ph += f / RATE_D;
    double env = std::min(1.0, t / 0.015) * std::pow(std::max(0.0, 1.0 - u), 0.7);
    out.l[i] = out.r[i] = (float)(std::tanh(d * std::sin(TAU_D * ph) * env) * k);
  }
  detail::finish(out, 0.002, std::min(0.1, 0.2 * dur));
  return out;
}

// Something passing close and fast: a band of noise that sweeps up and back while it crosses from
// one side to the other. hz sets the band (300-600), brightness how high the sweep reaches.
inline Buffer whoosh(double dur, float hz, float bright, uint32_t seed) {
  Buffer out(detail::frames_for(dur));
  Noise pl(hash4(seed, 1), NoiseColor::Pink), pr(hash4(seed, 2), NoiseColor::Pink), bn(hash4(seed, 3), NoiseColor::Brown);
  Svf f1l, f1r, f2l, f2r;
  OnePole air(140);
  const double dir = (hash32(seed) & 1) ? 1.0 : -1.0, f_lo = hz * 0.4, f_hi = hz * std::pow(2.0, 1.0 + 3.2 * saturate(bright));
  const double n = (double)out.size();
  for (size_t i = 0; i < out.size(); ++i) {
    double u = ((double)i + 0.5) / n, c = 0.58, wd = u < c ? 0.26 : 0.17, a = std::exp(-sqr((u - c) / wd));
    if ((i & 15) == 0) {
      double fc = f_lo * std::pow(f_hi / f_lo, std::pow(a, 0.6));
      f1l.set(fc, 1.3); f1r.set(fc, 1.3);
      f2l.set(std::min(18000.0, fc * 2.7), 2.2); f2r.set(std::min(18000.0, fc * 2.7), 2.2);
    }
    double xl = pl.tick(), xr = pr.tick(), low = air.lp(bn.tick()) * 1.5;
    f1l.tick(xl); f1r.tick(xr); f2l.tick(xl); f2r.tick(xr);
    float gl, gr;
    pan_gains((float)(dir * (-0.75 + 1.5 * detail::smooth01(u))), gl, gr);
    out.l[i] = (float)((f1l.band / 1.3 + 0.35 * f2l.band / 2.2 + low) * a) * gl;
    out.r[i] = (float)((f1r.band / 1.3 + 0.35 * f2r.band / 2.2 + low) * a) * gr;
  }
  detail::finish(out, 0.02, 0.04);
  return out;
}

// Tension that climbs to a cut: detuned saws gliding up an octave from hz, noise sweeping upward,
// a tremolo that speeds up, all growing until they stop dead at the end. Put the hit right after.
inline Buffer riser(double dur, float hz, float bright, uint32_t seed) {
  bright = saturate(bright);
  Buffer out(detail::frames_for(dur));
  static const double cents[5] = {-13, -6, 0, 7, 12};
  Osc saws[2][5];
  for (int c = 0; c < 2; ++c)
    for (int v = 0; v < 5; ++v) saws[c][v] = Osc(Wave::Saw, hash01(seed, (uint32_t)c, (uint32_t)v, 0x72697365U));
  double det[2][5];
  for (int c = 0; c < 2; ++c)
    for (int v = 0; v < 5; ++v) det[c][v] = std::pow(2.0, (cents[v] + (c ? 3.0 : -3.0)) / 1200.0);
  Noise wn[2] = {Noise(hash4(seed, 1)), Noise(hash4(seed, 2))};
  Svf nf[2], tf[2];
  double trem_ph = 0;
  const double n = (double)out.size();
  for (size_t i = 0; i < out.size(); ++i) {
    double u = (double)i / n, a = std::pow(u, 2.2), pitch = hz * std::pow(2.0, std::pow(u, 1.5));
    if ((i & 15) == 0)
      for (int c = 0; c < 2; ++c) {
        nf[c].set(250.0 * std::pow(30.0 + 50.0 * bright, u), 1.0 + 3.0 * u);
        tf[c].set(std::min(18000.0, pitch * std::pow(2.0, 1.5 + 4.0 * u * (0.3 + 0.7 * bright))), 1.2);
      }
    trem_ph += 4.0 * std::pow(4.0, u) / RATE_D;
    double trem = 1.0 - 0.35 * u * (0.5 - 0.5 * std::cos(TAU_D * trem_ph));
    for (int c = 0; c < 2; ++c) {
      double s = 0;
      for (int v = 0; v < 5; ++v) s += saws[c][v].tick(pitch * det[c][v]);
      tf[c].tick(s * 0.2);
      nf[c].tick(wn[c].tick());
      (c ? out.r : out.l)[i] = (float)((0.7 * tf[c].low + 0.9 * nf[c].band * nf[c].k) * a * trem);
    }
  }
  detail::finish(out, 0.05, 0.008);
  return out;
}

// A dark held tone that breathes: detuned saws on the root, fifth and octaves over a sine an octave
// down, through a filter that drifts. hz is the root (40-110). Fades in and out slowly.
inline Buffer drone(double dur, float hz, float bright, uint32_t seed) {
  Buffer out(detail::frames_for(dur));
  static const double ratio[6] = {1, 1, 2, 1.5, 0.5, 3}, level[6] = {1, 0.8, 0.45, 0.3, 0.9, 0.15};
  Osc o[2][6];
  double det[2][6];
  for (int c = 0; c < 2; ++c)
    for (int v = 0; v < 6; ++v) {
      o[c][v] = Osc(v == 4 ? Wave::Sine : Wave::Saw, hash01(seed, (uint32_t)c, (uint32_t)v, 0x64726eU));
      det[c][v] = std::pow(2.0, (v == 4 ? 0.0 : 18.0 * (hash01(seed, (uint32_t)c, (uint32_t)v, 0x646574U) - 0.5)) / 1200.0);
    }
  Noise air[2] = {Noise(hash4(seed, 1), NoiseColor::Pink), Noise(hash4(seed, 2), NoiseColor::Pink)};
  Svf f[2];
  double swell = 0.75, swell_s = 0.75;
  for (size_t i = 0; i < out.size(); ++i) {
    double t = (double)i / RATE_D;
    if ((i & 63) == 0) {
      double cutoff = hz * (2.0 + 7.0 * saturate(bright)) * std::pow(2.0, 0.6 * fbm1((float)(t * 0.13 + 5.0), 3, seed));
      f[0].set(cutoff, 1.4); f[1].set(cutoff * 1.04, 1.4);
      swell = 0.75 + 0.25 * fbm1((float)(t * 0.21 + 40.0), 2, seed + 9);
    }
    swell_s += 0.002 * (swell - swell_s);
    for (int c = 0; c < 2; ++c) {
      double s = 0;
      for (int v = 0; v < 6; ++v) s += level[v] * o[c][v].tick(hz * ratio[v] * det[c][v]);
      f[c].tick(s * 0.3 + air[c].tick() * 0.04);
      (c ? out.r : out.l)[i] = (float)(f[c].low * swell_s);
    }
  }
  double fd = std::min(2.5, 0.25 * dur);
  detail::finish(out, fd, fd);
  return out;
}

// A soft sustained note for chords: seven detuned saws a side over a quiet sine an octave down,
// a filter that opens with the swell, and a little chorus.
inline Buffer pad(double dur, float hz, float bright, uint32_t seed) {
  Buffer out(detail::frames_for(dur));
  Osc o[2][7], sub[2];
  double det[2][7];
  for (int c = 0; c < 2; ++c) {
    for (int v = 0; v < 7; ++v) {
      o[c][v] = Osc(Wave::Saw, hash01(seed, (uint32_t)c, (uint32_t)v, 0x706164U));
      det[c][v] = std::pow(2.0, ((v - 3) / 3.0 * 15.0 + 4.0 * (hash01(seed, (uint32_t)c, (uint32_t)v, 0x70646574U) - 0.5)) / 1200.0);
    }
    sub[c] = Osc(Wave::Sine, 0.25 * c);
  }
  Svf f[2];
  const double attack = std::min(0.35 * dur, 0.9), release = std::min(0.45 * dur, 1.5);
  for (size_t i = 0; i < out.size(); ++i) {
    double t = (double)i / RATE_D;
    double e = detail::smooth01(t / attack) * detail::smooth01((dur - t) / release);
    if ((i & 31) == 0) {
      double cutoff = hz * (1.2 + (1.5 + 8.0 * saturate(bright)) * e) * (1.0 + 0.08 * fbm1((float)(t * 0.4), 2, seed));
      f[0].set(cutoff, 0.9); f[1].set(cutoff, 0.9);
    }
    for (int c = 0; c < 2; ++c) {
      double s = 0;
      for (int v = 0; v < 7; ++v) s += o[c][v].tick(hz * det[c][v]);
      f[c].tick(s * 0.378 + 0.5 * sub[c].tick(hz * 0.5));
      (c ? out.r : out.l)[i] = (float)(f[c].low * e);
    }
  }
  ChorusParams cp;
  cp.rate_hz = 0.35f; cp.depth_ms = 2.0f; cp.delay_ms = 11.0f; cp.mix = 0.35f; cp.voices = 2;
  chorus(out, cp);
  detail::finish(out, 0.01, 0.02);
  return out;
}

// A plucked string (Karplus-Strong): a burst of noise going round a delay line one period long,
// losing highs on every trip. An allpass tunes the loop to the exact pitch; two strings a hair
// apart, one a side, give it width. dur is the time the note takes to die.
inline Buffer pluck(double dur, float hz, float bright, uint32_t seed) {
  bright = saturate(bright);
  Buffer out(detail::frames_for(dur));
  const double S = 0.5 - 0.4 * bright;  // loop filter blend: 0.5 dulls fastest
  for (int c = 0; c < 2; ++c) {
    const double f0 = std::min(8000.0, std::max(20.0, (double)hz)) * std::pow(2.0, (c ? 1.5 : -1.5) / 1200.0);
    const double period = RATE_D / f0, want = period - S;
    const int L = std::max(2, (int)std::floor(want - 0.1));
    const double frac = want - L, C = (1.0 - frac) / (1.0 + frac);
    const double w0 = TAU_D / period, mag = std::sqrt((1 - S) * (1 - S) + S * S + 2 * S * (1 - S) * std::cos(w0));
    const double rho = std::min(1.0, std::pow(10.0, -3.0 * period / (RATE_D * std::max(0.05, dur * 0.9))) / mag);
    std::vector<double> line((size_t)L);
    Noise nz(hash4(seed, (uint32_t)c, 0x706c75U));
    // The pick: noise with its top taken off twice over, so the attack is a pluck and not a click.
    OnePole pick(500.0 + 9000.0 * bright * bright), pick2(500.0 + 9000.0 * bright * bright);
    for (int i = 0; i < 64; ++i) pick2.lp(pick.lp(nz.tick()));
    double mean = 0;
    for (double& v : line) { v = pick2.lp(pick.lp(nz.tick())); mean += v / L; }
    for (double& v : line) v -= mean;
    // Plucking away from the end of the string removes the harmonics that have a node there.
    const int comb = std::max(1, (int)(0.18 * L));
    std::vector<double> shaped = line;
    for (int i = 0; i < L; ++i) shaped[(size_t)i] = line[(size_t)i] - 0.7 * line[(size_t)((i + L - comb) % L)];
    line = shaped;
    double prev = 0, ax = 0, ay = 0;
    size_t w = 0;
    std::vector<float>& mine = c ? out.r : out.l;
    std::vector<float>& other = c ? out.l : out.r;
    for (size_t i = 0; i < out.size(); ++i) {
      double o = line[w], fl = (1 - S) * o + S * prev;
      prev = o;
      double ap = C * fl + ax - C * ay;
      ax = fl; ay = ap;
      line[w] = rho * ap;
      w = (w + 1) % (size_t)L;
      mine[i] += (float)(0.8 * o);
      other[i] += (float)(0.2 * o);
    }
  }
  detail::finish(out, 0.0003, std::min(0.05, 0.2 * dur));
  return out;
}

// A bell by additive synthesis, after Jean-Claude Risset's recipe: eleven partials at the ratios
// of a real bell, the two lowest doubled a hertz or two apart so the tone beats, each with its own
// lifetime. hz is the pitch you hear; dur is how long the hum lasts.
inline Buffer bell(double dur, float hz, float bright, uint32_t seed) {
  static const double ratio[11] = {0.56, 0.56, 0.92, 0.92, 1.19, 1.7, 2.0, 2.74, 3.0, 3.76, 4.07};
  static const double beat[11] = {0, 1.0, 0, 1.7, 0, 0, 0, 0, 0, 0, 0};
  static const double amp[11] = {1, 0.67, 1, 1.8, 2.67, 1.67, 1.46, 1.33, 1.33, 1, 1.33};
  static const double life[11] = {1, 0.9, 0.65, 0.55, 0.325, 0.35, 0.25, 0.2, 0.15, 0.1, 0.075};
  Buffer out(detail::frames_for(dur));
  Rng rng = rng_for(seed, 0x62656c6cU);
  std::vector<detail::Partial> ps;
  for (int k = 0; k < 11; ++k) {
    double tilt = std::pow(ratio[k] / 1.19, 2.4 * (saturate(bright) - 0.5));
    ps.push_back({hz * ratio[k] + beat[k], amp[k] * tilt, std::max(0.02, dur * life[k]), (rng.f() * 2 - 1) * 0.35f});
  }
  detail::add_partials(out, ps);
  detail::finish(out, 0.0003, std::min(0.05, 0.2 * dur));
  return out;
}

// The ground shaking: brown noise held below a low cut-off, swelling unevenly, over a sub tone
// that wanders around hz (30-60). Brightness lets more of the roar through.
inline Buffer rumble(double dur, float hz, float bright, uint32_t seed) {
  Buffer out(detail::frames_for(dur));
  Noise nl(hash4(seed, 1), NoiseColor::Brown), nr(hash4(seed, 2), NoiseColor::Brown), nc(hash4(seed, 3), NoiseColor::Brown);
  const double fc = hz * (1.6 + 2.4 * saturate(bright));
  Biquad a1 = Biquad::lowpass(fc), a2 = a1, b1 = a1, b2 = a1;
  double ph = 0, amp = 0.6, amp_s = 0.6, wob = 1, sub = 0.5, sub_s = 0.5;
  for (size_t i = 0; i < out.size(); ++i) {
    double t = (double)i / RATE_D;
    if ((i & 63) == 0) {
      amp = 0.55 + 0.45 * fbm1((float)(t * 1.1), 3, seed);
      wob = 1.0 + 0.07 * fbm1((float)(t * 0.6 + 9.0), 2, seed + 5);
      sub = 0.5 + 0.5 * fbm1((float)(t * 0.35 + 3.0), 2, seed + 7);
    }
    amp_s += 0.002 * (amp - amp_s);
    sub_s += 0.002 * (sub - sub_s);
    double c = nc.tick();
    double yl = a2.tick(a1.tick(0.8 * c + 0.45 * nl.tick())), yr = b2.tick(b1.tick(0.8 * c + 0.45 * nr.tick()));
    ph += hz * wob / RATE_D;
    double s = std::sin(TAU_D * ph) * 0.35 * sub_s;
    out.l[i] = (float)((yl * 3.0 + s) * amp_s);
    out.r[i] = (float)((yr * 3.0 + s) * amp_s);
  }
  double fd = std::min(1.5, 0.15 * dur);
  detail::finish(out, fd, fd);
  return out;
}

// Wind: three bands of noise whose pitch and strength rise and fall in gusts, different on each
// side. hz is the lowest band (250-500); brightness adds the thin whistle on top.
inline Buffer wind(double dur, float hz, float bright, uint32_t seed) {
  Buffer out(detail::frames_for(dur));
  static const double base[3] = {1.0, 2.3, 5.1}, q[3] = {1.2, 2.5, 5.0};
  const double level[3] = {1.0, 0.55, 0.2 + 0.5 * saturate(bright)};
  Noise nz[2] = {Noise(hash4(seed, 1), NoiseColor::Pink), Noise(hash4(seed, 2), NoiseColor::Pink)};
  Svf f[2][3];
  double g = 0.3, g_s = 0.3;
  for (size_t i = 0; i < out.size(); ++i) {
    double t = (double)i / RATE_D;
    if ((i & 31) == 0) {
      double gust = 0.5 + 0.5 * fbm1((float)(t * 0.17 + 2.0), 3, seed);
      g = 0.2 + 0.8 * std::pow(gust, 1.6);
      for (int c = 0; c < 2; ++c)
        for (int k = 0; k < 3; ++k)
          f[c][k].set(hz * base[k] * std::pow(2.0, 0.9 * fbm1((float)(t * (0.22 + 0.07 * k) + 11.0 * k + 3.0 * c), 3, seed + (uint32_t)k) + 0.6 * (gust - 0.5)), q[k]);
    }
    g_s += 0.001 * (g - g_s);
    for (int c = 0; c < 2; ++c) {
      double x = nz[c].tick(), s = 0;
      for (int k = 0; k < 3; ++k) {
        f[c][k].tick(x);
        s += level[k] * f[c][k].band / q[k];
      }
      (c ? out.r : out.l)[i] = (float)(s * g_s);
    }
  }
  double fd = std::min(1.5, 0.15 * dur);
  detail::finish(out, fd, fd);
  return out;
}

// Rain: a bed of hiss, a soft patter, and single drops, each a tiny ping at its own pitch and
// place. Brightness is how heavy the rain is; hz moves the pitch of the drops (1000 is neutral).
inline Buffer rain(double dur, float hz, float bright, uint32_t seed) {
  bright = saturate(bright);
  Buffer out(detail::frames_for(dur));
  Rng rng = rng_for(seed, 0x7261696eU);
  const long drops = (long)(dur * (150.0 + 900.0 * bright));
  std::vector<detail::Partial> one(1);
  for (long k = 0; k < drops; ++k) {
    double at = (double)rng.f() * dur, a = (double)rng.f();
    one[0] = {1200.0 * std::pow(7.5, (double)rng.f()) * hz / 1000.0, 0.02 + 0.3 * a * a * a, 0.004 + 0.014 * (double)rng.f(), rng.f() * 2 - 1};
    detail::add_partials(out, one, at);
  }
  Noise hl(hash4(seed, 1)), hr(hash4(seed, 2)), bl(hash4(seed, 3), NoiseColor::Brown), br(hash4(seed, 4), NoiseColor::Brown);
  Biquad hpl = Biquad::highpass(1800), hpr = hpl, lpl = Biquad::lowpass(7000 + 4000 * bright), lpr = lpl;
  Biquad pl = Biquad::bandpass(320, 0.8), pr = pl;
  double amp = 1, amp_s = 1;
  for (size_t i = 0; i < out.size(); ++i) {
    if ((i & 63) == 0) amp = 0.85 + 0.15 * fbm1((float)((double)i / RATE_D * 0.7), 2, seed);
    amp_s += 0.002 * (amp - amp_s);
    double hiss = 0.05 + 0.06 * bright;
    out.l[i] += (float)((lpl.tick(hpl.tick(hl.tick())) * hiss + pl.tick(bl.tick()) * 0.25) * amp_s);
    out.r[i] += (float)((lpr.tick(hpr.tick(hr.tick())) * hiss + pr.tick(br.tick()) * 0.25) * amp_s);
  }
  double fd = std::min(1.0, 0.1 * dur);
  detail::finish(out, fd, fd);
  return out;
}

// Running water: many bubbles, each a short sine that chirps upward as it dies (the sound of air
// trapped under water), over a bed of soft noise. Brightness is how lively the stream is.
inline Buffer water(double dur, float hz, float bright, uint32_t seed) {
  bright = saturate(bright);
  Buffer out(detail::frames_for(dur));
  Rng rng = rng_for(seed, 0x77617472U);
  const long bubbles = (long)(dur * (60.0 + 260.0 * bright));
  const long n = (long)out.size();
  for (long k = 0; k < bubbles; ++k) {
    long start = (long)((double)rng.f() * (double)n);
    double f0 = 350.0 * std::pow(7.0, (double)rng.f()) * hz / 1000.0, a = (double)rng.f(), amp = 0.05 + 0.5 * a * a;
    double t60 = 0.09 * std::pow(1000.0 / f0, 0.6) + 0.01, rise = 20.0 + 100.0 * (double)rng.f(), ph = 0;
    float gl, gr;
    pan_gains(rng.f() * 2 - 1, gl, gr);
    long len = std::min(n - start, to_samples(t60 * 1.5));
    for (long i = 0; i < len; ++i) {
      double t = (double)i / RATE_D;
      ph += f0 * (1.0 + rise * t) / RATE_D;
      float s = (float)(std::sin(TAU_D * ph) * exp_decay(t, t60) * amp * std::min(1.0, t / 0.001));
      out.l[(size_t)(start + i)] += s * gl;
      out.r[(size_t)(start + i)] += s * gr;
    }
  }
  Noise bl(hash4(seed, 1), NoiseColor::Pink), br(hash4(seed, 2), NoiseColor::Pink);
  Biquad l1 = Biquad::bandpass(900.0 * hz / 1000.0, 0.6), r1 = l1;
  for (size_t i = 0; i < out.size(); ++i) {
    out.l[i] += (float)(l1.tick(bl.tick()) * 0.25);
    out.r[i] += (float)(r1.tick(br.tick()) * 0.25);
  }
  double fd = std::min(1.0, 0.1 * dur);
  detail::finish(out, fd, fd);
  return out;
}

// A tick: a clock, a switch, a counter. A few high modes that are gone in a few hundredths of a
// second under a click. hz is the lowest mode (1500-4000).
inline Buffer tick(double dur, float hz, float bright, uint32_t seed) {
  bright = saturate(bright);
  const double len = std::min(std::max(0.02, dur), 0.15), k = len / 0.06;
  Buffer out(detail::frames_for(len));
  Rng rng = rng_for(seed, 0x7469636bU);
  std::vector<detail::Partial> ps;
  static const double ratio[4] = {1.0, 2.31, 3.87, 5.2}, life[4] = {0.03, 0.018, 0.011, 0.007};
  for (int m = 0; m < 4; ++m)
    ps.push_back({hz * ratio[m] * (1.0 + 0.02 * ((double)rng.f() - 0.5)), std::pow(0.3 + 0.7 * bright, m), life[m] * k, (rng.f() * 2 - 1) * 0.2f});
  detail::add_partials(out, ps);
  Noise nz(hash4(seed, 1));
  Biquad hp = Biquad::highpass(3000);
  for (size_t i = 0; i < out.size() && i < 480; ++i) {
    double t = (double)i / RATE_D;
    float c = (float)(hp.tick(nz.tick()) * exp_decay(t, 0.003) * std::min(1.0, t / 0.0001) * (0.3 + 0.9 * bright));
    out.l[i] += c; out.r[i] += c;
  }
  detail::finish(out, 0.0001, std::min(0.01, 0.3 * len), 0.6f);
  return out;
}

// ---------------------------------------------------------------------------------------------
// Mastering and the mixer
// ---------------------------------------------------------------------------------------------
struct MasterParams {
  float highpass_hz = 25;        // removes rumble no speaker plays; 0 turns it off
  bool compress = false;         // gentle compression of the whole mix
  CompressorParams comp{-16, 2, 0.030f, 0.250f, 6, 0};
  bool normalize = true;         // bring the integrated loudness to target_lufs
  float target_lufs = -14;       // what web video platforms play at
  float ceiling_db = -1;         // true-peak ceiling in dBTP
  float max_gain_db = 30;        // normalising never boosts by more than this
  double fade_in = 0, fade_out = 0;  // seconds
};
struct MasterReport {
  Loudness before, after;
  float gain_db = 0;            // gain applied ahead of the limiter
  float limiter_db = 0;         // largest gain reduction by the limiter
  float compressor_db = 0;      // largest gain reduction by the bus compressor
};
// The last stage: high-pass, optional compression, fades, loudness to target, true-peak limit.
// Limiting lowers loudness a little, so the gain is corrected and the limiter run again until the
// result is within 0.05 LU of the target or four passes have been made.
inline MasterReport master(Buffer& b, const MasterParams& p = MasterParams()) {
  MasterReport rep;
  if (p.highpass_hz > 0) filter(b, Biquad::highpass(p.highpass_hz));
  if (p.compress) rep.compressor_db = compress(b, p.comp);
  if (p.fade_in > 0) fade_in(b, p.fade_in);
  if (p.fade_out > 0) fade_out(b, p.fade_out);
  rep.before = measure_loudness(b, false);
  if (p.normalize && std::isfinite(rep.before.integrated)) {
    const Buffer pre = b;
    double gain_db = std::min((double)p.max_gain_db, p.target_lufs - rep.before.integrated);
    for (int pass = 0; pass < 4; ++pass) {
      b = pre;
      b.gain(db_to_gain((float)gain_db));
      rep.limiter_db = limit(b, p.ceiling_db);
      double err = p.target_lufs - integrated_lufs(b);
      if (std::fabs(err) < 0.05 || pass == 3 || (err > 0 && gain_db >= p.max_gain_db)) break;
      gain_db = std::min((double)p.max_gain_db, gain_db + err);
    }
    rep.gain_db = (float)gain_db;
  } else {
    rep.limiter_db = limit(b, p.ceiling_db);
  }
  rep.after = measure_loudness(b, true);
  return rep;
}

// Named tracks, a shared reverb, and the master chain.
class Mixer {
 public:
  struct Strip {
    std::string name;
    Buffer buf;
    float gain_db = 0;
    float send_db = -200;  // level into the reverb; -200 is off
    bool mute = false;
  };
  struct Duck {
    std::string track, by;
    float depth_db, threshold_db;
  };
  double seconds = 0;          // length of the mix; 0 fits whatever was added plus the reverb tail
  MasterParams master;
  ReverbParams reverb;
  float reverb_return_db = 0;  // level of the reverb in the mix
  MasterReport report;         // filled by mixdown() and render()
  std::vector<Strip> strips;
  std::vector<Duck> ducks;

  explicit Mixer(double seconds_ = 0) : seconds(seconds_) {}
  Strip& track(const std::string& name) {
    for (Strip& s : strips)
      if (s.name == name) return s;
    strips.push_back(Strip());
    strips.back().name = name;
    return strips.back();
  }
  // Places a buffer on a track at a time in film seconds.
  Mixer& add(const std::string& name, const Buffer& b, double at_seconds, float gain_db = 0, float pan = 0) {
    track(name).buf.mix(b, at_seconds, db_to_gain(gain_db), pan);
    return *this;
  }
  Mixer& gain(const std::string& name, float db) { track(name).gain_db = db; return *this; }
  // How much of a track goes to the reverb, in dB relative to the track.
  Mixer& send(const std::string& name, float db) { track(name).send_db = db; return *this; }
  // Turns `name` down by up to depth_db while `by` is louder than threshold_db.
  Mixer& duck(const std::string& name, const std::string& by, float depth_db = 6, float threshold_db = -30) {
    ducks.push_back(Duck{name, by, depth_db, threshold_db});
    return *this;
  }
  Mixer& fade(double in_seconds, double out_seconds) { master.fade_in = in_seconds; master.fade_out = out_seconds; return *this; }

  // Mixes every track, adds the reverb and runs the master chain.
  Buffer mixdown() {
    size_t n = seconds > 0 ? (size_t)to_samples(seconds) : 0;
    bool any_send = false;
    for (const Strip& s : strips) {
      if (seconds <= 0) n = std::max(n, s.buf.size());
      any_send = any_send || (!s.mute && s.send_db > -120);
    }
    const double tail = any_send ? reverb.decay * 1.15 + reverb.predelay + 0.25 : 0.0;
    if (seconds <= 0) n += (size_t)to_samples(tail);
    // Ducking is worked out first, from the tracks as they were added.
    std::map<std::string, std::vector<float>> duck_gain;
    for (const Duck& d : ducks) {
      const Buffer& key = track(d.by).buf;
      std::vector<float>& g = duck_gain[d.track];
      if (g.size() < n) g.resize(n, 1.0f);
      const double att = std::exp(-1.0 / (0.010 * RATE_D)), rel = std::exp(-1.0 / (0.300 * RATE_D));
      const float kg = db_to_gain(track(d.by).gain_db);
      double env = 0;
      for (size_t i = 0; i < n; ++i) {
        double lvl = i < key.size() ? std::max(std::fabs(key.l[i]), std::fabs(key.r[i])) * kg : 0.0;
        env = lvl + (env - lvl) * (lvl > env ? att : rel);
        double over = (env > 1e-9 ? 20.0 * std::log10(env) : -180.0) - d.threshold_db;
        double amt = over <= 0 ? 0.0 : std::min(1.0, over / 12.0);
        g[i] *= db_to_gain((float)(-d.depth_db * amt));
      }
    }
    Buffer mix(n), bus(any_send ? n : 0);
    for (Strip& s : strips) {
      if (s.mute) continue;
      const float g = db_to_gain(s.gain_db), sg = s.send_db > -120 ? db_to_gain(s.send_db) : 0.0f;
      auto dg = duck_gain.find(s.name);
      const size_t m = std::min(n, s.buf.size());
      for (size_t i = 0; i < m; ++i) {
        float k = dg != duck_gain.end() ? g * dg->second[i] : g;
        mix.l[i] += s.buf.l[i] * k; mix.r[i] += s.buf.r[i] * k;
        if (sg > 0) { bus.l[i] += s.buf.l[i] * k * sg; bus.r[i] += s.buf.r[i] * k * sg; }
      }
    }
    if (any_send) {
      Buffer wet = reverb_fn(bus, reverb, tail);
      mix.mix(wet, 0.0, db_to_gain(reverb_return_db), 0.0f, false);
    }
    report = audio::master(mix, master);
    // A few milliseconds of fade at both ends, so a sound that is cut by the end of the film does not click.
    fade_edges(mix, 0.003, 0.010);
    return mix;
  }
  // Writes the finished soundtrack. bits: 16, 24 or 32 (float).
  bool render(const std::string& path, int bits = 24) { return write_wav(path, mixdown(), bits); }
  // One line for a log: loudness, peak and what the master chain did.
  std::string summary() const {
    return strf("%.1f LUFS integrated, %.1f LUFS short-term max, %.2f dBTP, gain %+.1f dB, limiter %.1f dB", report.after.integrated,
                report.after.short_term_max, report.after.true_peak_db, report.gain_db, report.limiter_db);
  }

 private:
  static Buffer reverb_fn(const Buffer& in, const ReverbParams& p, double tail) { return audio::reverb(in, p, tail); }
};

// ---------------------------------------------------------------------------------------------
// Sound from events
// ---------------------------------------------------------------------------------------------
// Something that happened in the scene: a collision from the rigid-body simulation, a footstep.
struct Event {
  double time = 0;      // film seconds
  float strength = 1;   // impulse or energy, in whatever unit the simulation uses
  Vec3 pos;             // world position, metres
  float pitch = 1;      // multiplies the voice's pitch: 2 for a body half the size, 0.5 for one twice as big
  Event() = default;
  Event(double time_, float strength_, Vec3 pos_, float pitch_ = 1.0f) : time(time_), strength(strength_), pos(pos_), pitch(pitch_) {}
};
// Where the scene is heard from.
struct Listener {
  Vec3 pos{0, 1.6f, 0};
  Vec3 right{1, 0, 0};
  Vec3 forward{0, 0, -1};
  Listener() = default;
  explicit Listener(const Camera& cam) : pos(cam.pos) {
    Vec3 u;
    cam.basis(right, u, forward);
  }
};
struct EventParams {
  VoiceFn voice;               // what each event sounds like; empty means a wooden impact
  double dur = 0.6;            // length of each voice, seconds
  float hz = 180;              // pitch of an event of reference strength
  float bright = 0.55f;        // brightness of an event of reference strength heard up close
  float pitch_spread = 4;      // semitones of random variation, so repeats do not sound copied
  float ref_strength = 1;      // the strength that plays at gain_db
  float strength_curve = 0.5f; // level follows strength to this power
  float min_strength = 0.02f;  // events weaker than this fraction of ref_strength are dropped
  float max_gain_db = 9;       // the loudest an event may be above gain_db
  float gain_db = 0;
  float ref_distance = 2;      // metres at which an event plays at full level
  float rolloff = 1;           // 1 halves the level for each doubling of distance; 0 ignores distance
  float pan_width = 0.85f;     // how far to the side an event at the listener's side is placed
  bool delay = true;           // sound arrives late by distance over the speed of sound
  float speed_of_sound = 343;  // metres per second
  int variants = 8;            // distinct pitch-and-seed versions of the voice; 0 renders every event afresh
  int max_per_window = 4;      // at most this many events are kept in each window, the strongest first
  double window = 0.02;        // seconds
  uint32_t seed = 1;
};
// Places one voice per event, as heard by a listener who may move: louder and brighter for harder
// events, quieter and duller with distance, panned by direction, delayed by the speed of sound.
// The buffer is in film time; add it to the mixer at 0.
inline Buffer place_events(const std::vector<Event>& events, const std::function<Listener(double)>& listener_at, const EventParams& p = EventParams(),
                           double seconds = 0) {
  Buffer out(seconds > 0 ? (size_t)to_samples(seconds) : 0);
  const VoiceFn voice = p.voice ? p.voice : impact_of(Solid::Wood);
  // Thin out bursts: in each window keep only the strongest few.
  std::map<long, std::vector<size_t>> windows;
  for (size_t i = 0; i < events.size(); ++i)
    if (events[i].strength >= p.min_strength * p.ref_strength && events[i].time >= 0)
      windows[(long)std::floor(events[i].time / std::max(1e-4, p.window))].push_back(i);
  std::map<int, Buffer> cache;
  const float g0 = db_to_gain(p.gain_db), gmax = db_to_gain(p.max_gain_db);
  for (auto& kv : windows) {
    std::vector<size_t>& ids = kv.second;
    std::stable_sort(ids.begin(), ids.end(), [&](size_t a, size_t c) { return events[a].strength > events[c].strength; });
    if (p.max_per_window > 0 && (int)ids.size() > p.max_per_window) ids.resize((size_t)p.max_per_window);
    for (size_t id : ids) {
      const Event& e = events[id];
      const Listener ls = listener_at(e.time);
      Vec3 rel = e.pos - ls.pos;
      float dist = length(rel);
      Vec3 dir = dist > 1e-6f ? rel / dist : ls.forward;
      float s = e.strength / std::max(1e-9f, p.ref_strength);
      float gain = std::min(gmax, std::pow(s, p.strength_curve)) * g0;
      if (p.rolloff > 0) gain *= std::pow(std::max(1e-3f, p.ref_distance) / std::max(dist, p.ref_distance), p.rolloff);
      float pan = clampf(dot(dir, ls.right), -1.0f, 1.0f) * p.pan_width;
      // Harder hits are brighter; air and distance take the top off; behind the listener is duller still.
      float bright = p.bright * (0.55f + 0.45f * std::min(1.6f, std::sqrt(s))) / (1.0f + dist / 60.0f);
      if (dot(dir, ls.forward) < 0) bright *= 0.8f;
      const int steps = 6, bstep = clampi((int)std::lround(saturate(bright) * (steps - 1)), 0, steps - 1);
      const uint32_t h = hash4(p.seed, (uint32_t)id, 0x65766e74U);
      const int variant = p.variants > 0 ? (int)(h % (uint32_t)p.variants) : (int)id;
      // The event's own pitch is rounded to a semitone so that voices can be shared.
      const int own = clampi((int)std::lround(12.0f * std::log2(std::max(1e-3f, e.pitch))), -48, 48);
      const int key = (variant * steps + bstep) * 128 + own + 64;
      auto it = cache.find(key);
      if (it == cache.end()) {
        float semis = (hash01(p.seed, (uint32_t)variant, 0x70697463U) * 2 - 1) * p.pitch_spread + (float)own;
        Buffer v = voice(p.dur, p.hz * std::pow(2.0f, semis / 12.0f), (float)bstep / (steps - 1), hash4(p.seed, (uint32_t)variant, 0x766172U));
        it = cache.emplace(key, std::move(v)).first;
      }
      double at = e.time + (p.delay ? (double)dist / std::max(1.0f, p.speed_of_sound) : 0.0);
      out.mix(it->second, at, gain, pan, seconds <= 0);
      if (p.variants <= 0) cache.clear();
    }
  }
  return out;
}
inline Buffer place_events(const std::vector<Event>& events, const Listener& listener, const EventParams& p = EventParams(), double seconds = 0) {
  return place_events(events, [listener](double) { return listener; }, p, seconds);
}

}  // namespace audio
}  // namespace lk
