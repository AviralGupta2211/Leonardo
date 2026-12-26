// Tests for kit/io.h. Run from the repository root:
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -I films films/kit/tests/io_test.cpp -o films/build/tests/io_test
//   films/build/tests/io_test
// One line per check, starting "ok" or "FAIL". Files go to renders/_scratch/io/test (or /tmp).
#include "kit/io.h"
#include "kit/sketch.h"

using namespace lk;

static int g_fail = 0, g_checks = 0;
static void check(bool ok, const char* fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  std::printf("%s ", ok ? "ok  " : "FAIL");
  std::vprintf(fmt, ap);
  std::printf("\n");
  va_end(ap);
  ++g_checks;
  if (!ok) ++g_fail;
}
static std::string g_dir;
static std::string P(const char* name) { return g_dir + "/" + name; }

static Image random_image(int w, int h, int c, uint32_t seed, float lo, float hi) {
  Image img(w, h, c);
  Rng rng(seed);
  for (float& v : img.d) v = rng.range(lo, hi);
  return img;
}
static bool same_bits(const Image& a, const Image& b) {
  return a.w == b.w && a.h == b.h && a.c == b.c && std::memcmp(a.d.data(), b.d.data(), a.d.size() * sizeof(float)) == 0;
}
static double max_diff(const Image& a, const Image& b) {
  if (a.w != b.w || a.h != b.h || a.c != b.c) return 1e30;
  double m = 0;
  for (size_t i = 0; i < a.d.size(); ++i) {
    if (a.d[i] == b.d[i]) continue;
    m = std::max(m, (double)std::fabs(a.d[i] - b.d[i]));
  }
  return m;
}
static bool ff_raw(const std::string& in, const char* pix, std::vector<uint8_t>& out) {
  return io::read_pipe("ffmpeg -v error -nostdin -i '" + in + "' -frames:v 1 -f rawvideo -pix_fmt " + pix + " - 2>/dev/null", out) && !out.empty();
}
static std::vector<uint8_t> slurp(const std::string& path) {
  std::vector<uint8_t> b;
  io::read_file(path, b);
  return b;
}

// --- half floats --------------------------------------------------------------------------------
static void test_half() {
  int bad = 0, nan_bad = 0;
  for (uint32_t h = 0; h < 65536; ++h) {
    float f = io::from_half((uint16_t)h);
    uint16_t back = io::to_half(f);
    bool is_nan = ((h >> 10) & 31) == 31 && (h & 1023);
    if (is_nan) nan_bad += !(f != f) || ((back >> 10) & 31) != 31 || !(back & 1023) || (back & 0x8000) != (h & 0x8000);
    else bad += back != h;
  }
  check(bad == 0, "half: all 63488 non-NaN halves survive half -> float -> half exactly (%d differ)", bad);
  check(nan_bad == 0, "half: all NaN halves stay NaN with their sign (%d wrong)", nan_bad);
  check(io::from_half(0x3c00) == 1.0f && io::from_half(0xc000) == -2.0f && io::from_half(0x7bff) == 65504.0f &&
        io::from_half(0x0001) == std::ldexp(1.0f, -24) && io::from_half(0x0400) == std::ldexp(1.0f, -14),
        "half: known values 1, -2, 65504, 2^-24, 2^-14 decode exactly");
  check(io::to_half(65504.0f) == 0x7bff && io::to_half(65519.996f) == 0x7bff && io::to_half(65520.0f) == 0x7c00 &&
        io::to_half(1e10f) == 0x7c00 && io::to_half(-1e10f) == 0xfc00 && io::to_half(INF) == 0x7c00 && io::to_half(-INF) == 0xfc00,
        "half: upper limit (65504 stays, below 65520 rounds down, 65520 and above become infinity)");
  float tiny = std::ldexp(1.0f, -25);
  check(io::to_half(std::ldexp(1.0f, -24)) == 1 && io::to_half(tiny) == 0 && io::to_half(std::nextafter(tiny, 1.0f)) == 1 &&
        io::to_half(std::ldexp(1.5f, -24)) == 2 && io::to_half(std::ldexp(2.5f, -24)) == 2 && io::to_half(std::ldexp(1.0f, -26)) == 0,
        "half: lower limit (2^-24 is the smallest, ties go to even, below 2^-25 is zero)");
  check(io::to_half(-0.0f) == 0x8000 && io::to_half(0.0f) == 0 && std::signbit(io::from_half(0x8000)), "half: the sign of zero survives");
  float e = std::ldexp(1.0f, -11);
  check(io::to_half(1.0f + e) == 0x3c00 && io::to_half(1.0f + 3 * e) == 0x3c02 && io::to_half(std::nextafter(1.0f + e, 2.0f)) == 0x3c01 &&
        io::to_half(std::nextafter(2.0f, 0.0f)) == 0x4000,
        "half: rounding is to nearest, ties to even, and carries into the exponent");
  // Against a slow reference: the result must be the closest half there is.
  Rng rng(7);
  int worse = 0;
  for (int i = 0; i < 200000; ++i) {
    float f = std::ldexp(rng.range(-2.0f, 2.0f), rng.below(44) - 27);
    uint16_t h = io::to_half(f);
    if (std::fabs(f) >= 65520.0f) { worse += (h & 0x7fff) != 0x7c00; continue; }  // past the largest half: infinity is right
    double d = std::fabs((double)io::from_half(h) - f);
    uint16_t lo = (uint16_t)(h - 1), hi = (uint16_t)(h + 1);
    if ((h & 0x7fff) != 0 && std::fabs((double)io::from_half(lo) - f) < d) ++worse;
    if ((h & 0x7fff) != 0x7bff && std::isfinite(io::from_half(hi)) && std::fabs((double)io::from_half(hi) - f) < d) ++worse;
  }
  check(worse == 0, "half: 200000 random floats all land on the nearest half (%d did not)", worse);
}

// --- deflate ------------------------------------------------------------------------------------
static void test_zlib() {
  Rng rng(11);
  std::vector<std::vector<uint8_t>> inputs;
  inputs.push_back({});
  inputs.push_back({42});
  std::vector<uint8_t> noise(70000), text, runs(200000, 7);
  for (uint8_t& b : noise) b = (uint8_t)rng.below(256);
  for (int i = 0; i < 30000; ++i) { const char* w[4] = {"frame ", "shot ", "camera ", "light "}; const char* s = w[rng.below(4)]; text.insert(text.end(), s, s + std::strlen(s)); }
  for (int i = 0; i < 2000; ++i) runs[(size_t)rng.below((int)runs.size())] = (uint8_t)rng.below(256);
  inputs.push_back(noise); inputs.push_back(text); inputs.push_back(runs);
  bool all = true;
  for (const auto& in : inputs)
    for (int level : {0, 1, 6, 9}) {
      std::vector<uint8_t> z = io::zlib_compress(in.data(), in.size(), level), back;
      std::string err;
      if (!io::zlib_decompress(z.data(), z.size(), back, &err) || back != in) { all = false; std::printf("     level %d size %zu: %s\n", level, in.size(), err.c_str()); }
    }
  check(all, "zlib: empty, one byte, noise, text and runs survive compress -> decompress at levels 0, 1, 6, 9");
  size_t zt = io::zlib_compress(text.data(), text.size()).size(), zn = io::zlib_compress(noise.data(), noise.size()).size();
  check(zt < text.size() / 3, "zlib: repetitive text shrinks to %.0f%% of its size", 100.0 * (double)zt / (double)text.size());
  check(zn <= noise.size() + 64, "zlib: noise does not grow by more than a few bytes (%zu -> %zu)", noise.size(), zn);
  // Damage: every truncation and 400 single-byte changes must be refused, never crash, never lie.
  std::vector<uint8_t> z = io::zlib_compress(text.data(), text.size());
  int accepted_wrong = 0, refused = 0, tried = 0;
  for (size_t cut = 0; cut < z.size(); cut += 1 + z.size() / 97) {
    std::vector<uint8_t> back;
    ++tried;
    if (io::zlib_decompress(z.data(), cut, back)) ++accepted_wrong; else ++refused;
  }
  for (int i = 0; i < 400; ++i) {
    std::vector<uint8_t> zz = z, back;
    zz[(size_t)rng.below((int)zz.size())] ^= (uint8_t)(1 + rng.below(255));
    ++tried;
    if (io::zlib_decompress(zz.data(), zz.size(), back)) accepted_wrong += back != text; else ++refused;
  }
  check(accepted_wrong == 0, "zlib: %d truncated or altered streams, %d refused, none decoded to wrong data", tried, refused);
}

// --- EXR ----------------------------------------------------------------------------------------
static void test_exr(bool ffmpeg) {
  Image img = random_image(67, 41, 3, 21, -3.0f, 40.0f);
  img.at(5, 5, 0) = 0; img.at(6, 5, 1) = 1e-7f; img.at(7, 5, 2) = 30000.0f; img.at(8, 5, 0) = -0.0f;
  std::string err;
  bool exact = true, okw = true;
  for (io::Compression c : {io::Compression::None, io::Compression::Zips, io::Compression::Zip}) {
    Image back;
    okw = okw && io::save_exr(P("f.exr"), img, io::PixelType::Float, c, &err) && io::load_exr(P("f.exr"), back, &err);
    exact = exact && same_bits(img, back);
  }
  check(okw && exact, "exr: float RGB reads back bit for bit, uncompressed, ZIPS and ZIP %s", err.c_str());
  Image back;
  io::save_exr(P("h.exr"), img, io::PixelType::Half, io::Compression::Zip, &err);
  bool okh = io::load_exr(P("h.exr"), back, &err);
  int wrong = 0;
  double rel = 0;
  for (size_t i = 0; okh && i < img.d.size(); ++i) {
    wrong += back.d[i] != io::from_half(io::to_half(img.d[i]));
    if (std::fabs(img.d[i]) > 1e-4f) rel = std::max(rel, (double)std::fabs(back.d[i] - img.d[i]) / std::fabs(img.d[i]));
  }
  check(okh && wrong == 0 && rel <= 1.0 / 2048, "exr: half RGB reads back as the nearest half of every value (worst relative error %.2e, limit 4.9e-4)", rel);
  Image big(1, 1, 3);
  big.set(0, 0, Vec3(1e9f, -1e9f, INF));
  io::save_exr(P("big.exr"), big, io::PixelType::Half, io::Compression::None);
  io::load_exr(P("big.exr"), back);
  check(back.at(0, 0, 0) == 65504.0f && back.at(0, 0, 1) == -65504.0f && back.at(0, 0, 2) == INF,
        "exr: half keeps huge finite values finite (65504) and a true infinity infinite");
  // A smooth picture must shrink under ZIP.
  Image smooth(128, 64, 3);
  for (int y = 0; y < 64; ++y)
    for (int x = 0; x < 128; ++x) smooth.set(x, y, Vec3(x / 127.0f, y / 63.0f, 0.25f));
  io::save_exr(P("s0.exr"), smooth, io::PixelType::Half, io::Compression::None);
  io::save_exr(P("s1.exr"), smooth, io::PixelType::Half, io::Compression::Zip);
  size_t s0 = slurp(P("s0.exr")).size(), s1 = slurp(P("s1.exr")).size();
  Image sb;
  io::load_exr(P("s1.exr"), sb);
  check(s1 < s0 * 6 / 10 && max_diff(sb, smooth) < 5e-4, "exr: ZIP stores a smooth half picture in %.0f%% of the uncompressed size", 100.0 * (double)s1 / (double)s0);

  // A whole frame.
  Frame f;
  f.alloc(53, 31);
  Rng rng(5);
  for (float& v : f.color.d) v = rng.range(0.0f, 8.0f);
  for (float& v : f.albedo.d) v = rng.f();
  for (int i = 0; i < f.w * f.h; ++i) {
    Vec3 nn = normalize(sample_sphere(rng.v2()));
    f.normal.d[(size_t)i * 3] = nn.x; f.normal.d[(size_t)i * 3 + 1] = nn.y; f.normal.d[(size_t)i * 3 + 2] = nn.z;
    f.depth.d[(size_t)i] = rng.f() < 0.2f ? INF : rng.range(0.1f, 5000.0f);
    f.id.d[(size_t)i] = (float)rng.below(70000);
    f.motion.d[(size_t)i * 2] = rng.range(-40.0f, 40.0f); f.motion.d[(size_t)i * 2 + 1] = rng.range(-40.0f, 40.0f);
  }
  Frame g;
  bool okf = io::save_frame_exr(P("frame32.exr"), f, &err, io::PixelType::Float) && io::load_frame_exr(P("frame32.exr"), g, &err);
  check(okf && same_bits(f.color, g.color) && same_bits(f.albedo, g.albedo) && same_bits(f.normal, g.normal) &&
        same_bits(f.depth, g.depth) && same_bits(f.id, g.id) && same_bits(f.motion, g.motion),
        "exr: a whole Frame (colour, albedo, normal, depth, id, motion) reads back bit for bit as float %s", err.c_str());
  io::ExrFile x;
  okf = io::save_frame_exr(P("frame16.exr"), f, &err) && io::load_exr(P("frame16.exr"), x, &err);
  std::string names;
  for (const io::ExrChannel& c : x.channels) names += c.name + " ";
  check(okf && names == "B G N.X N.Y N.Z R Z albedo.B albedo.G albedo.R id motion.X motion.Y ",
        "exr: frame channels carry the usual names, in the alphabetical order the format wants (%s)", names.c_str());
  okf = io::load_frame_exr(P("frame16.exr"), g, &err);
  double cd = 0;
  for (size_t i = 0; okf && i < f.color.d.size(); ++i) cd = std::max(cd, (double)std::fabs(g.color.d[i] - f.color.d[i]) / std::max(1e-3f, f.color.d[i]));
  check(okf && cd <= 1.0 / 2048 && same_bits(f.depth, g.depth) && same_bits(f.id, g.id) && max_diff(f.normal, g.normal) < 3e-4 && max_diff(f.motion, g.motion) <= 40.0 / 2048,
        "exr: a half Frame keeps colour to half precision (%.1e) and depth and id exactly", cd);

  // Damage.
  std::vector<uint8_t> good = slurp(P("frame16.exr"));
  int refused = 0, tried = 0;
  std::string first;
  for (size_t cut = 0; cut < good.size(); cut += 1 + good.size() / 61) {
    io::ExrFile t;
    std::string e;
    ++tried;
    if (!io::decode_exr(good.data(), cut, t, &e)) { ++refused; if (cut > 400 && first.empty()) first = e; }
  }
  check(refused == tried, "exr: all %d truncated files are refused (\"%s\")", tried, first.c_str());
  Rng r2(9);
  int crashed_or_lied = 0, ref2 = 0;
  std::vector<uint8_t> packed = slurp(P("s1.exr"));
  for (int i = 0; i < 300; ++i) {
    std::vector<uint8_t> b = packed;
    size_t at = (size_t)r2.below((int)b.size());
    b[at] ^= (uint8_t)(1 + r2.below(255));
    io::ExrFile t;
    std::string e;
    if (!io::decode_exr(b.data(), b.size(), t, &e)) { ++ref2; crashed_or_lied += e.empty(); }
  }
  check(crashed_or_lied == 0 && ref2 > 250, "exr: 300 ZIP files with one byte changed: %d refused with a reason, none crashed", ref2);
  std::vector<uint8_t> junk(good.begin(), good.begin() + 8);
  junk.resize(4000, 0x41);
  io::ExrFile t;
  std::string e;
  bool junk_refused = !io::decode_exr(junk.data(), junk.size(), t, &e);
  check(junk_refused && !e.empty(), "exr: a header of junk is refused (\"%s\")", e.c_str());

  if (!ffmpeg) { std::printf("skip exr: ffmpeg not found, so its EXR decoder was not compared\n"); return; }
  std::vector<uint8_t> raw;
  struct Case { const char* file; const Image* ref; bool half; };
  io::save_exr(P("ff32.exr"), img, io::PixelType::Float, io::Compression::Zip);
  Case cases[3] = {{"h.exr", &img, true}, {"ff32.exr", &img, false}, {"frame16.exr", &f.color, true}};
  for (const Case& c : cases) {
    // Keep the decoder's native planar GBR output. Forcing gbrpf32le when the decoder
    // emits gbrpf16le can route through a clamping scaler (HDR white becomes 1.0).
    if (!ff_raw(P(c.file), "+", raw)) {
      check(false, "exr: ffmpeg could not decode %s without conversion", c.file);
      continue;
    }
    const Image& ref = *c.ref;
    size_t npx = (size_t)ref.w * ref.h;
    bool native_half = c.half && raw.size() == npx * 6;
    if (!native_half && raw.size() != npx * 12) {
      check(false, "exr: unexpected output length for %s (%zu bytes)", c.file, raw.size());
      continue;
    }
    int diff = 0;
    for (size_t i = 0; i < npx; ++i) {
      static const int PLANE[3] = {2, 0, 1};  // ffmpeg's planes are G, B, R
      for (int ch = 0; ch < 3; ++ch) {
        float want = ref.d[i * 3 + (size_t)ch];
        size_t at = (size_t)PLANE[ch] * npx + i;
        if (native_half) {
          uint16_t bits = io::to_half(want);
          if (std::memcmp(&bits, &raw[at * 2], 2) != 0) ++diff;
        } else {
          // Older decoders expand half channels directly to full precision.
          if (c.half) want = io::from_half(io::to_half(want));
          if (std::memcmp(&want, &raw[at * 4], 4) != 0) ++diff;
        }
      }
    }
    check(diff == 0, "exr: ffmpeg decodes %s to exactly the values written (%d differ)", c.file, diff);
    // Exercise the actual fallback for codecs our built-in EXR reader cannot open.
    Image fallback, want = ref;
    if (c.half)
      for (float& value : want.d) value = io::from_half(io::to_half(value));
    std::string why;
    bool loaded = io::load_with_ffmpeg(P(c.file), fallback, &why, true);
    check(loaded && same_bits(want, fallback),
          "exr: external float loader preserves signed zero and HDR radiance in %s %s", c.file, why.c_str());
  }
}

// --- HDR, PFM -----------------------------------------------------------------------------------
static void test_hdr_pfm(bool ffmpeg) {
  std::string err;
  for (int w : {7, 64, 301}) {
    Image img = random_image(w, 19, 3, 31 + (uint32_t)w, 0.0f, 1.0f);
    for (int y = 0; y < img.h; ++y)
      for (int x = 0; x < w; ++x) {
        Vec3 c = img.rgb(x, y) * std::pow(10.0f, (float)(y % 7) - 3.0f);
        if (x > w / 3 && x < w / 2) c = Vec3(0.25f, 0.5f, 1.0f);  // a flat stretch, so runs are written
        if (x == 2) c = Vec3(0);
        img.set(x, y, c);
      }
    Image back;
    bool ok = io::save_hdr(P("a.hdr"), img, &err) && io::load_hdr(P("a.hdr"), back, &err);
    double worst = 0;
    bool zero_ok = true;
    for (int y = 0; ok && y < img.h; ++y)
      for (int x = 0; x < w; ++x) {
        Vec3 a = img.rgb(x, y), b = back.rgb(x, y);
        float m = max_comp(a);
        if (m == 0) { zero_ok = zero_ok && b == Vec3(0); continue; }
        worst = std::max(worst, (double)max_comp(vabs(a - b)) / m);
      }
    check(ok && zero_ok && worst <= 1.0 / 256, "hdr: width %d reads back within RGBE precision (worst error %.4f of the largest channel, limit 0.0039) %s", w, worst, err.c_str());
    if (w == 64) {
      std::vector<uint8_t> good = slurp(P("a.hdr"));
      check(good.size() < (size_t)w * 19 * 4, "hdr: run-length coding is used (%zu bytes for %d flat)", good.size(), w * 19 * 4);
      int refused = 0, tried = 0;
      for (size_t cut = 0; cut + 1 < good.size(); cut += 1 + good.size() / 53) { Image t; ++tried; refused += !io::decode_hdr(good.data(), cut, t); }
      check(refused == tried, "hdr: all %d truncated files are refused", tried);
      Rng r(3);
      int reasons = 0, ref = 0;
      for (int i = 0; i < 300; ++i) {
        std::vector<uint8_t> b = good;
        b[(size_t)r.below((int)b.size())] ^= (uint8_t)(1 + r.below(255));
        Image t;
        std::string e;
        if (!io::decode_hdr(b.data(), b.size(), t, &e)) { ++ref; reasons += !e.empty(); }
      }
      check(reasons == ref, "hdr: 300 files with one byte changed never crash (%d refused, each with a reason)", ref);
      std::vector<uint8_t> raw;
      if (!ffmpeg) std::printf("skip hdr: ffmpeg not found\n");
      else if (!ff_raw(P("a.hdr"), "gbrpf32le", raw) || raw.size() != (size_t)w * 19 * 12) std::printf("skip hdr: this ffmpeg cannot decode Radiance HDR\n");
      else {
        size_t npx = (size_t)w * 19;
        int diff = 0;
        static const int PLANE[3] = {2, 0, 1};
        for (size_t i = 0; i < npx; ++i)
          for (int ch = 0; ch < 3; ++ch) {
            float got;
            std::memcpy(&got, &raw[((size_t)PLANE[ch] * npx + i) * 4], 4);
            diff += got != back.d[i * 3 + (size_t)ch];
          }
        check(diff == 0, "hdr: ffmpeg decodes our file to the same values as our reader (%d differ)", diff);
      }
    }
  }
  uint8_t e4[4];
  io::to_rgbe(Vec3(0.999f, 0.999f, 0.999f), e4);
  Vec3 near1 = io::from_rgbe(e4);
  check(std::fabs(near1.x - 0.999f) < 0.004f, "hdr: a value that rounds up to the next exponent is still close (0.999 -> %.4f)", near1.x);

  Image a = random_image(33, 17, 3, 41, -5.0f, 5.0f), g1 = random_image(9, 4, 1, 42, -1.0f, 1.0f), back;
  bool ok = io::save_pfm(P("a.pfm"), a, &err) && io::load_pfm(P("a.pfm"), back, &err);
  check(ok && same_bits(a, back), "pfm: RGB reads back bit for bit %s", err.c_str());
  ok = io::save_pfm(P("g.pfm"), g1, &err) && io::load_pfm(P("g.pfm"), back, &err);
  check(ok && same_bits(g1, back), "pfm: one channel reads back bit for bit");
  ok = write_pfm(P("core.pfm"), a) && io::load_pfm(P("core.pfm"), back, &err);
  check(ok && same_bits(a, back), "pfm: a file from core.h's write_pfm reads back bit for bit");
  std::vector<uint8_t> be;
  io::detail::put_str(be, "PF\n2 1\n1.0\n");
  for (float v : {1.5f, -2.0f, 0.25f, 3.0f, 4.0f, 5.0f}) { uint32_t u; std::memcpy(&u, &v, 4); io::detail::put32be(be, u); }
  ok = io::decode_pfm(be.data(), be.size(), back, &err);
  check(ok && back.w == 2 && back.rgb(0, 0) == Vec3(1.5f, -2.0f, 0.25f) && back.rgb(1, 0) == Vec3(3, 4, 5), "pfm: a big-endian file is read");
  std::vector<uint8_t> good = slurp(P("a.pfm"));
  int refused = 0, tried = 0;
  std::string msg;
  for (size_t cut = 0; cut < good.size(); cut += 1 + good.size() / 41) { Image t; ++tried; refused += !io::decode_pfm(good.data(), cut, t, &msg); }
  check(refused == tried, "pfm: all %d truncated files are refused (\"%s\")", tried, msg.c_str());
}

// --- PNG ----------------------------------------------------------------------------------------
static std::vector<uint8_t> interlaced_png(const Image& img) {
  static const int X0[7] = {0, 4, 0, 2, 0, 1, 0}, Y0[7] = {0, 0, 4, 0, 2, 0, 1}, DX[7] = {8, 8, 4, 4, 2, 2, 1}, DY[7] = {8, 8, 8, 4, 4, 2, 2};
  std::vector<uint8_t> raw;
  for (int k = 0; k < 7; ++k)
    for (int y = Y0[k], row = 0; y < img.h && X0[k] < img.w; y += DY[k], ++row) {
      std::vector<uint8_t> line;
      for (int x = X0[k]; x < img.w; x += DX[k])
        for (int c = 0; c < 3; ++c) line.push_back((uint8_t)std::lround(img.at(x, y, c) * 255.0f));
      int ft = row % 2;  // alternate no filter and the Sub filter
      raw.push_back((uint8_t)ft);
      for (size_t i = 0; i < line.size(); ++i) raw.push_back((uint8_t)(ft == 1 && i >= 3 ? line[i] - line[i - 3] : line[i]));
    }
  std::vector<uint8_t> out = {0x89, 'P', 'N', 'G', 0x0d, 0x0a, 0x1a, 0x0a}, ihdr;
  io::detail::put32be(ihdr, (uint32_t)img.w);
  io::detail::put32be(ihdr, (uint32_t)img.h);
  ihdr.insert(ihdr.end(), {8, 2, 0, 0, 1});
  io::detail::png_chunk(out, "IHDR", ihdr);
  io::detail::png_chunk(out, "IDAT", io::zlib_compress(raw.data(), raw.size()));
  io::detail::png_chunk(out, "IEND", {});
  return out;
}

static void test_png(bool ffmpeg) {
  std::string err;
  // 16-bit, stored linear.
  for (int c : {1, 2, 3, 4}) {
    Image img = random_image(45, 27, c, 50 + (uint32_t)c, 0.0f, 1.0f), back;
    for (int x = 0; x < img.w; ++x) for (int k = 0; k < c; ++k) { img.at(x, 0, k) = (float)x / (float)(img.w - 1); img.at(x, 1, k) = x & 1 ? 1.0f : 0.0f; }
    io::ImageInfo info;
    bool ok = io::save_png16(P("p16.png"), img, false, &err) && io::load_png(P("p16.png"), back, &err, &info);
    double d = max_diff(img, back);
    check(ok && d <= 0.5 / 65535 + 1e-7 && info.bits == 16 && !info.encoded, "png: 16-bit with %d channel%s reads back within half a step (%.2e, limit 7.7e-6) %s", c, c > 1 ? "s" : "", d, err.c_str());
  }
  // 16-bit, sRGB-encoded scene-linear data through load_image.
  Image lin = random_image(40, 30, 3, 60, 0.0f, 1.0f), back;
  bool ok = io::save_png16(P("s16.png"), lin, true, &err) && io::load_image(P("s16.png"), back, &err);
  double worst = 0;
  for (size_t i = 0; ok && i < lin.d.size(); ++i) worst = std::max(worst, (double)std::fabs(lin.d[i] - back.d[i]));
  check(ok && worst < 2e-5, "png: scene-linear -> 16-bit sRGB -> load_image returns the linear values (worst %.1e)", worst);
  ok = io::save_png(P("s8.png"), lin, 8, true, &err) && io::load_image(P("s8.png"), back, &err);
  worst = 0;
  for (size_t i = 0; ok && i < lin.d.size(); ++i) worst = std::max(worst, (double)std::fabs(srgb_encode(lin.d[i]) - srgb_encode(back.d[i])));
  check(ok && worst <= 0.5 / 255 + 1e-5, "png: our compressed 8-bit writer reads back within half a step of the sRGB value (%.5f)", worst);

  // core.h's writer.
  write_png(P("core.png"), lin, true);
  std::vector<uint8_t> bytes8 = to_rgb8(lin, true);
  io::ImageInfo info;
  ok = io::load_png(P("core.png"), back, &err, &info);
  int diff = 0;
  for (size_t i = 0; ok && i < bytes8.size(); ++i) diff += back.d[i] != (float)bytes8[i] * (1.0f / 255.0f);
  check(ok && diff == 0 && info.bits == 8 && info.channels == 3 && info.encoded, "png: a file from core.h's write_png decodes to exactly its bytes (%d differ) %s", diff, err.c_str());
  Image auto_img, lin_img, rgba, grey, asis;
  io::LoadOptions o;
  ok = io::load_image(P("core.png"), auto_img, &err);
  o.transfer = io::Transfer::Linear; ok = ok && io::load_image(P("core.png"), lin_img, &err, o);
  diff = 0;
  for (size_t i = 0; ok && i < bytes8.size(); ++i) diff += auto_img.d[i] != srgb_decode((float)bytes8[i] / 255.0f) || lin_img.d[i] != (float)bytes8[i] * (1.0f / 255.0f);
  check(ok && diff == 0, "load_image: 8-bit sRGB becomes linear by default and is left alone when told Linear (%d differ)", diff);
  o = io::LoadOptions(); o.channels = 4; ok = io::load_image(P("core.png"), rgba, &err, o);
  o.channels = 1; ok = ok && io::load_image(P("core.png"), grey, &err, o);
  o.channels = 0; ok = ok && io::load_image(P("core.png"), asis, &err, o);
  check(ok && rgba.c == 4 && rgba.at(3, 3, 3) == 1.0f && rgba.at(3, 3, 1) == auto_img.at(3, 3, 1) && grey.c == 1 &&
        std::fabs(grey.at(3, 3) - luminance(auto_img.rgb(3, 3))) < 1e-6f && asis.c == 3,
        "load_image: channels can be asked for as RGBA (alpha 1), luminance, or as the file has them");

  // An interlaced file, built by hand.
  Image small(13, 11, 3);
  Rng rng(70);
  for (float& v : small.d) v = (float)rng.below(256) / 255.0f;
  std::vector<uint8_t> inter = interlaced_png(small);
  ok = io::decode_png(inter.data(), inter.size(), back, &err);
  check(ok && max_diff(small, back) < 1e-6, "png: an interlaced (Adam7) file decodes to the right pixels %s", err.c_str());

  // Damage.
  std::vector<uint8_t> good = slurp(P("s16.png"));
  int refused = 0, tried = 0;
  std::string msg;
  for (size_t cut = 0; cut < good.size(); cut += 1 + good.size() / 67) { Image t; ++tried; refused += !io::decode_png(good.data(), cut, t, cut > 100 ? &msg : nullptr); }
  check(refused == tried, "png: all %d truncated files are refused (\"%s\")", tried, msg.c_str());
  int ref = 0;
  for (int i = 0; i < 300; ++i) {
    std::vector<uint8_t> b = good;
    b[(size_t)rng.below((int)b.size())] ^= (uint8_t)(1 + rng.below(255));
    Image t;
    ref += !io::decode_png(b.data(), b.size(), t, &msg);
  }
  check(ref == 300, "png: all 300 files with one byte changed are refused (%d; \"%s\")", ref, msg.c_str());
  // Damage that gets past the chunk checksums: bad pixel data with correct checksums around it.
  int survived = 0;
  for (int i = 0; i < 200; ++i) {
    std::vector<uint8_t> rawz((size_t)(20 + rng.below(300)));
    for (uint8_t& b : rawz) b = (uint8_t)rng.below(256);
    if (i % 2) { rawz[0] = 0x78; rawz[1] = 0x9c; }
    std::vector<uint8_t> out(good.begin(), good.begin() + 8 + 25);  // signature and IHDR
    io::detail::png_chunk(out, "IDAT", rawz);
    io::detail::png_chunk(out, "IEND", {});
    Image t;
    survived += io::decode_png(out.data(), out.size(), t, &msg);
  }
  check(survived == 0, "png: 200 files with random pixel data behind valid checksums are refused (\"%s\")", msg.c_str());

  if (!ffmpeg) { std::printf("skip png: ffmpeg not found, so files from another encoder were not tried\n"); return; }
  struct Fmt { const char* pix; const char* raw; int ch; int bytes; };
  const Fmt fmts[] = {{"rgb24", "rgb24", 3, 1}, {"rgba", "rgba", 4, 1}, {"gray", "gray", 1, 1}, {"rgb48be", "rgb48be", 3, 2},
                      {"pal8", "rgb24", 3, 1}, {"gray16be", "gray16be", 1, 2}, {"rgba64be", "rgba64be", 4, 2}, {"ya8", "ya8", 2, 1}};
  std::string cmd = "ffmpeg -v error -nostdin -y -f lavfi -i testsrc2=size=64x48 ";
  for (const Fmt& f : fmts) cmd += std::string("-frames:v 1 -pred mixed -pix_fmt ") + f.pix + " '" + P((std::string("ff_") + f.pix + ".png").c_str()) + "' ";
  cmd += "-frames:v 1 -pix_fmt bgr24 '" + P("ff.bmp") + "' 2>/dev/null";
  if (std::system(cmd.c_str()) != 0) { std::printf("skip png: ffmpeg could not make the test pictures\n"); return; }
  for (const Fmt& f : fmts) {
    std::string file = P((std::string("ff_") + f.pix + ".png").c_str());
    std::vector<uint8_t> raw;
    Image mine;
    io::ImageInfo fi;
    bool okm = io::load_png(file, mine, &err, &fi);
    if (!ff_raw(file, f.raw, raw)) { std::printf("skip png: ffmpeg could not decode its own %s file\n", f.pix); continue; }
    int bad = 0;
    size_t npx = 64 * 48;
    if (!okm || mine.w != 64 || mine.h != 48 || mine.c < f.ch || raw.size() != npx * (size_t)f.ch * (size_t)f.bytes) bad = -1;
    for (size_t i = 0; bad == 0 && i < npx; ++i)
      for (int c = 0; c < f.ch; ++c) {
        size_t at = (i * (size_t)f.ch + (size_t)c) * (size_t)f.bytes;
        int want = f.bytes == 1 ? raw[at] : (raw[at] << 8) | raw[at + 1];
        int got = (int)std::lround(mine.d[i * (size_t)mine.c + (size_t)c] * (f.bytes == 1 ? 255.0f : 65535.0f));
        bad += want != got;
      }
    check(bad == 0, "png: ffmpeg's %s file (%d-bit, %d ch) decodes to the same values as ffmpeg's own decoder %s", f.pix, fi.bits, fi.channels, bad < 0 ? err.c_str() : "");
  }
  // Our writer, judged by ffmpeg's decoder.
  std::vector<uint8_t> raw;
  Image p16;
  io::load_png(P("s16.png"), p16);
  if (ff_raw(P("s16.png"), "rgb48be", raw) && raw.size() == p16.d.size() * 2) {
    int bad = 0;
    for (size_t i = 0; i < p16.d.size(); ++i) bad += ((raw[2 * i] << 8) | raw[2 * i + 1]) != (int)std::lround(p16.d[i] * 65535.0f);
    check(bad == 0, "png: ffmpeg decodes our compressed 16-bit file to the values we wrote (%d differ)", bad);
  } else std::printf("skip png: ffmpeg could not decode our 16-bit file\n");
  // The fallback: a format this kit does not read itself.
  Image bmp;
  o = io::LoadOptions();
  o.transfer = io::Transfer::Linear;
  ok = io::load_image(P("ff.bmp"), bmp, &err, o, &info);
  if (ok && ff_raw(P("ff.bmp"), "rgb48le", raw) && raw.size() == bmp.d.size() * 2) {
    int bad = 0;
    for (size_t i = 0; i < bmp.d.size(); ++i) bad += (raw[2 * i] | (raw[2 * i + 1] << 8)) != (int)std::lround(bmp.d[i] * 65535.0f);
    check(bad == 0 && info.format == "ffmpeg" && bmp.w == 64 && bmp.h == 48, "load_image: a BMP goes through ffmpeg and matches ffmpeg's raw decode (%d differ)", bad);
  } else check(false, "load_image: the ffmpeg fallback failed on a BMP: %s", err.c_str());
  std::vector<uint8_t> junk(5000, 0x5a);
  io::write_file(P("junk.bin"), junk);
  ok = io::load_image(P("junk.bin"), bmp, &err);
  check(!ok && !err.empty(), "load_image: junk is refused even with ffmpeg's help (\"%s\")", err.c_str());
}

static void test_pnm_and_sniffing() {
  std::string err;
  Image img;
  io::ImageInfo info;
  std::string p3 = "P3\n# a comment\n2 2\n255\n255 0 0  0 255 0\n0 0 255  128 128 128\n";
  bool ok = io::decode_pnm((const uint8_t*)p3.data(), p3.size(), img, &err, &info);
  check(ok && img.w == 2 && img.h == 2 && img.rgb(0, 0) == Vec3(1, 0, 0) && img.rgb(1, 1) == Vec3(128 / 255.0f), "ppm: text P3 with a comment is read");
  std::vector<uint8_t> p6;
  io::detail::put_str(p6, "P6 3 1 65535\n");
  for (int v : {0, 65535, 258, 1, 2, 3, 40000, 50000, 60000}) { p6.push_back((uint8_t)(v >> 8)); p6.push_back((uint8_t)v); }
  ok = io::decode_pnm(p6.data(), p6.size(), img, &err, &info);
  check(ok && info.bits == 16 && img.rgb(0, 0) == Vec3(0, 1, 258 / 65535.0f) && img.at(2, 0, 2) == 60000 / 65535.0f, "ppm: binary 16-bit P6 is read");
  std::vector<uint8_t> p5;
  io::detail::put_str(p5, "P5\n4 1\n255\n");
  p5.insert(p5.end(), {0, 85, 170, 255});
  ok = io::decode_pnm(p5.data(), p5.size(), img, &err, &info);
  check(ok && img.c == 1 && img.at(1, 0) == 85 / 255.0f, "ppm: binary P5 grey is read");
  int refused = 0;
  for (size_t cut = 0; cut < p6.size(); ++cut) refused += !io::decode_pnm(p6.data(), cut, img, &err);
  check(refused == (int)p6.size(), "ppm: every truncation of a P6 file is refused (\"%s\")", err.c_str());
  // The reader is chosen by content: a PFM called .png is still read as a PFM.
  Image f = random_image(8, 8, 3, 90, 0.0f, 5.0f), back;
  io::save_pfm(P("really_pfm.png"), f);
  ok = io::load_image(P("really_pfm.png"), back, &err, io::LoadOptions(), &info);
  check(ok && info.format == "pfm" && same_bits(f, back), "load_image: the reader is picked by the file's first bytes, not its name");
  io::save_exr(P("pic.exr"), f, io::PixelType::Float);
  ok = io::load_image(P("pic.exr"), back, &err, io::LoadOptions(), &info);
  check(ok && info.format == "exr" && same_bits(f, back), "load_image: EXR is read and left linear");
  ok = io::load_image(P("does_not_exist.png"), back, &err);
  check(!ok && err.find("cannot open") != std::string::npos, "load_image: a missing file is reported (\"%s\")", err.c_str());
  io::write_file(P("empty.png"), std::vector<uint8_t>());
  ok = io::load_image(P("empty.png"), back, &err);
  check(!ok, "load_image: an empty file is refused (\"%s\")", err.c_str());
}

// --- sky ----------------------------------------------------------------------------------------
static void test_sky() {
  Rng rng(100);
  double worst = 0;
  for (int i = 0; i < 2000; ++i) {
    Vec3 d = sample_sphere(rng.v2());
    float rot = rng.range(-4.0f, 4.0f);
    Vec2 uv = io::sky_uv(d, rot);
    worst = std::max(worst, (double)length(io::sky_dir(uv.x, uv.y, rot) - d));
  }
  check(worst < 2e-3, "sky: direction -> panorama -> direction returns the direction (worst %.1e)", worst);
  Vec3 sun = normalize(Vec3(-0.5f, 0.55f, 0.67f));
  float sun_radius = radians(5.0f), sun_l = 800.0f;
  auto sky_fn = [&](Vec3 d) {
    Vec3 base = lerp(Vec3(0.6f, 0.7f, 0.9f), Vec3(0.1f, 0.2f, 0.6f), saturate(d.y)) * (d.y < 0 ? 0.2f : 1.0f);
    return dot(d, sun) > std::cos(sun_radius) ? Vec3(sun_l, sun_l * 0.9f, sun_l * 0.7f) : base;
  };
  Sky sky;
  io::set_sky_map(sky, io::panorama(1024, 512, sky_fn));
  // The renderer's own lookup (sketch.h) must see what the function painted.
  worst = 0;
  for (int i = 0; i < 2000; ++i) {
    Vec3 d = sample_sphere(rng.v2());
    if (std::fabs(dot(d, sun) - std::cos(sun_radius)) < 0.02f || std::fabs(d.y) < 0.02f || std::fabs(d.y) > 0.99f) continue;
    if (std::fabs(std::atan2(d.z, d.x)) > 3.1f) continue;  // the seam, where the lookup clamps and does not wrap
    worst = std::max(worst, (double)max_comp(vabs(sketch::sky_color(sky, d) - sky_fn(d))) / max_comp(sky_fn(d)));
  }
  check(sky.kind == Sky::Map && worst < 0.02, "sky: a painted panorama is seen the same way by the renderer's lookup (worst %.3f)", worst);
  io::SkyPeak pk = io::brightest_direction(sky);
  float off = degrees(safe_acos(dot(pk.dir, sun)));
  check(pk.found && off < 0.5f, "sky: the brightest direction is the sun (%.2f degrees off)", off);
  float omega = TAU * (1 - std::cos(sun_radius));
  check(std::fabs(pk.irradiance.x / (sun_l * omega) - 1) < 0.05f && std::fabs(degrees(pk.angular_radius) - 5.0f) < 0.3f,
        "sky: the sun patch's irradiance (%.2f, expected %.2f) and radius (%.2f degrees) are measured", pk.irradiance.x, sun_l * omega, degrees(pk.angular_radius));
  io::rotate_sky(sky, 0.7f);
  Vec3 turned = xf_dir(Mat4::rotate_y(0.7f), sun);
  io::SkyPeak pk2 = io::brightest_direction(sky);
  check(degrees(safe_acos(dot(pk2.dir, turned))) < 0.5f && sketch::sky_color(sky, turned).x > 0.9f * sun_l,
        "sky: rotate_sky turns the sun about +Y, and the renderer's lookup agrees");
  io::scale_sky(sky, 0.25f);
  io::SkyPeak pk3 = io::brightest_direction(sky);
  check(std::fabs(pk3.irradiance.x / pk2.irradiance.x - 0.25f) < 1e-4f && std::fabs(sketch::sky_color(sky, turned).x - 0.25f * sun_l) < 1.0f, "sky: scale_sky scales the light");
  io::turn_sky_to(sky, Vec3(1, 0, 1));
  io::SkyPeak pk4 = io::brightest_direction(sky);
  check(std::fabs(std::atan2(pk4.dir.z, pk4.dir.x) - PI / 4) < 0.01f && std::fabs(pk4.dir.y - sun.y) < 0.01f, "sky: turn_sky_to puts the sun on the bearing asked for");
  Light l = io::sun_from_sky(sky);
  check(l.kind == Light::Sun && dot(-l.dir, pk4.dir) > 0.9999f && std::fabs(l.intensity - max_comp(pk4.irradiance)) < 1e-3f, "sky: sun_from_sky gives a Sun light shining from that direction");
  // Through a file.
  std::string err;
  Sky sky2;
  bool ok = io::save_hdr(P("sky.hdr"), io::panorama(512, 256, sky_fn), &err) && io::load_sky(P("sky.hdr"), sky2, &err, 2.0f);
  io::SkyPeak pk5 = io::brightest_direction(sky2);
  check(ok && sky2.kind == Sky::Map && sky2.map && sky2.map->w == 512 && sky2.strength == 2.0f && degrees(safe_acos(dot(pk5.dir, sun))) < 0.7f,
        "sky: load_sky reads an HDR panorama and finds the same sun %s", err.c_str());
  io::clamp_sky(sky2, 2.0f);
  check(io::brightest_direction(sky2).radiance.x <= 2.0f * 2.0f * 1.5f, "sky: clamp_sky takes the sun out of the map");
}

// --- models -------------------------------------------------------------------------------------
static bool same_box(const Aabb& a, const Aabb& b, float tol = 0) {
  return max_comp(vabs(a.lo - b.lo)) <= tol && max_comp(vabs(a.hi - b.hi)) <= tol;
}
static void test_models() {
  std::string err;
  Mesh m = shape::torus(1.0f, 0.35f, 28, 12);
  m.transform(Mat4::translate(Vec3(0.3f, 1.7f, -2.1f)) * Mat4::rotate(Vec3(1, 2, 3), 0.8f) * Mat4::scale(Vec3(1.3f, 0.7f, 1.0f)));
  double area = io::mesh_area(m);
  Aabb box = m.bounds();
  io::Model back;

  bool ok = io::save_obj(P("m.obj"), m, &err) && io::load_obj(P("m.obj"), back, &err);
  bool geo = ok && back.parts.size() == 1 && back.tris() == m.tris() && back.parts[0].mesh.p.size() == m.p.size() && same_box(back.bounds(), box) &&
             std::fabs(io::model_area(back) / area - 1) < 1e-6;
  double nd = 0, td = 0;
  // The reader numbers vertices in the order faces use them, so compare corner by corner.
  if (geo && back.parts[0].mesh.n.size() == m.n.size() && back.parts[0].mesh.uv.size() == m.uv.size())
    for (size_t i = 0; i < m.idx.size(); ++i) {
      const Mesh& b = back.parts[0].mesh;
      geo = geo && b.p[b.idx[i]] == m.p[m.idx[i]];
      nd = std::max(nd, (double)length(b.n[b.idx[i]] - m.n[m.idx[i]]));
      td = std::max(td, (double)length(b.uv[b.idx[i]] - m.uv[m.idx[i]]));
    }
  else nd = td = 1;
  check(geo && nd < 1e-6 && td < 1e-6, "obj: a mesh round-trips with the same %d triangles, %zu vertices, positions and bounds (exact) and area; normals and uv within %.0e %s",
        m.tris(), m.p.size(), std::max(nd, td), err.c_str());

  for (bool binary : {true, false}) {
    ok = io::save_ply(P("m.ply"), m, &err, binary) && io::load_ply(P("m.ply"), back, &err);
    bool same = ok && back.parts.size() == 1 && back.parts[0].mesh.idx == m.idx && back.parts[0].mesh.p.size() == m.p.size() &&
                std::memcmp(back.parts[0].mesh.p.data(), m.p.data(), m.p.size() * sizeof(Vec3)) == 0 && same_box(back.bounds(), box) &&
                io::model_area(back) == area && back.parts[0].mesh.n.size() == m.n.size() && back.parts[0].mesh.uv.size() == m.uv.size();
    check(same, "ply: %s round-trips with the same triangles, bit-exact positions, bounds and area %s", binary ? "binary" : "text", err.c_str());
  }
  for (bool binary : {true, false}) {
    ok = io::save_stl(P("m.stl"), m, &err, binary) && io::load_stl(P("m.stl"), back, &err);
    check(ok && back.tris() == m.tris() && same_box(back.bounds(), box) && std::fabs(io::model_area(back) / area - 1) < 1e-6 && back.parts[0].mesh.p.size() < m.p.size(),
          "stl: %s round-trips with the same %d triangles, bounds (exact) and area, corners joined (%zu vertices) %s", binary ? "binary" : "text", m.tris(),
          ok ? back.parts[0].mesh.p.size() : 0, err.c_str());
  }
  ok = io::load_model(P("m.stl"), back, &err) && back.tris() == m.tris() && io::load_model(P("m.ply"), back, &err) && io::load_model(P("m.obj"), back, &err);
  check(ok, "load_model: picks the reader for .stl, .ply and .obj %s", err.c_str());

  // OBJ features, from text.
  std::string obj =
      "mtllib scene.mtl\n"
      "v 0 0 0\nv 4 0 0\nv 4 1 0\nv 1 1 0\nv 1 3 0\nv 0 3 0\n"   // an L: concave at corner 4
      "vt 0 0\nvt 1 0\nvt 1 1\n"
      "vn 0 0 1\n"
      "g wall\nusemtl brick\n"
      "f 1/1/1 2/2/1 3/3/1 4/1/1 5/2/1 6/3/1\n"
      "o lamp\nusemtl glow\n"
      "v 10 0 0\nv 11 0 0\nv 11 1 0\nv 10 1 0\n"
      "f -4 -3 -2 -1\n"
      "usemtl brick\n"
      "f 7//1 8//1 9//1\n";
  std::string mtl = "newmtl brick\nKd 0.5 0.25 0.125\nNs 250\nNi 1.33\nd 0.75\nnewmtl glow\nKd 1 1 1\nKe 2 3 4\nNs 1000\n";
  io::Model mo;
  ok = io::parse_obj(obj, mo, &err, [&](const std::string& name, std::string& text) { text = mtl; return name == "scene.mtl"; });
  const io::ModelPart* wall = nullptr;
  const io::ModelPart* lamp = nullptr;
  const io::ModelPart* lamp_brick = nullptr;
  for (const io::ModelPart& p : mo.parts) {
    if (p.name == "wall") wall = &p;
    if (p.name == "lamp:glow") lamp = &p;
    if (p.name == "lamp:brick") lamp_brick = &p;
  }
  check(ok && mo.parts.size() == 3 && wall && lamp && lamp_brick, "obj: groups and usemtl split the file into parts (%zu) %s", mo.parts.size(), err.c_str());
  if (wall && lamp && lamp_brick) {
    check(wall->mesh.tris() == 4 && std::fabs(io::mesh_area(wall->mesh) - 6.0) < 1e-5, "obj: a concave six-corner face becomes 4 triangles covering its true area (%.4f, expected 6)", io::mesh_area(wall->mesh));
    bool ccw = true;
    for (size_t i = 0; i + 2 < wall->mesh.idx.size(); i += 3)
      ccw = ccw && cross(wall->mesh.p[wall->mesh.idx[i + 1]] - wall->mesh.p[wall->mesh.idx[i]], wall->mesh.p[wall->mesh.idx[i + 2]] - wall->mesh.p[wall->mesh.idx[i]]).z > 0;
    check(ccw && wall->mesh.n.size() == wall->mesh.p.size() && wall->mesh.uv.size() == wall->mesh.p.size() && wall->mesh.uv[0].y == 1.0f,
          "obj: triangles keep the face's winding; normals and flipped texture coordinates come through");
    check(lamp->mesh.tris() == 2 && same_box(lamp->mesh.bounds(), Aabb{Vec3(10, 0, 0), Vec3(11, 1, 0)}) && lamp->mesh.n.empty() && lamp_brick->mesh.tris() == 1 && lamp_brick->mesh.n.size() == 3,
          "obj: negative indices count back from the latest vertex; v, v/vt/vn and v//vn corners are read");
    const Material& brick = mo.materials[(size_t)wall->material];
    const Material& glow = mo.materials[(size_t)lamp->material];
    check(brick.name == "brick" && brick.base_color == Vec3(0.5f, 0.25f, 0.125f) && std::fabs(brick.roughness - 0.5f) < 1e-6f && brick.ior == 1.33f && brick.opacity == 0.75f &&
          glow.emission == Vec3(2, 3, 4) && glow.roughness == 0.0f,
          "mtl: Kd, Ns, Ni, d and Ke land on base colour, roughness, index, opacity and emission");
  }
  const char* bad_obj[] = {"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 4\n", "v 0 0 0\nv 1 0\nf 1 1 1\n", "v 0 0 0\nv 1 0 0\nv 0 1 0\n", "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2\n",
                           "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 -9\n", "v 0 0 nan\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", "f a b c\n", ""};
  int refused = 0;
  std::string msgs;
  for (const char* t : bad_obj) { io::Model x; std::string e; if (!io::parse_obj(t, x, &e) && !e.empty()) { ++refused; if (msgs.empty()) msgs = e; } }
  check(refused == 8, "obj: 8 broken files (index out of range, short vertex, no faces, ...) are refused (\"%s\")", msgs.c_str());
  std::vector<uint8_t> good = slurp(P("m.obj"));
  io::write_file(P("cut.obj"), good.data(), good.size() / 3);
  ok = io::load_obj(P("cut.obj"), back, &err);
  check(!ok, "obj: a file cut off before its faces is refused (\"%s\")", err.c_str());

  // PLY: other layouts, and damage.
  std::vector<uint8_t> be;
  io::detail::put_str(be, "ply\nformat binary_big_endian 1.0\ncomment by hand\nelement vertex 4\nproperty double x\nproperty double y\nproperty double z\nproperty uchar red\n"
                          "element face 1\nproperty uchar flag\nproperty list ushort uint vertex_index\nend_header\n");
  for (int i = 0; i < 4; ++i) {
    double c[3] = {i == 1 || i == 2 ? 2.0 : 0.0, i >= 2 ? 3.0 : 0.0, 0.5};
    for (double d : c) { uint64_t u; std::memcpy(&u, &d, 8); io::detail::put32be(be, (uint32_t)(u >> 32)); io::detail::put32be(be, (uint32_t)u); }
    be.push_back(200);
  }
  be.push_back(9); be.push_back(0); be.push_back(4);
  for (uint32_t i = 0; i < 4; ++i) io::detail::put32be(be, i);
  ok = io::decode_ply(be.data(), be.size(), back, &err);
  check(ok && back.tris() == 2 && std::fabs(io::model_area(back) - 6.0) < 1e-6 && same_box(back.bounds(), Aabb{Vec3(0, 0, 0.5f), Vec3(2, 3, 0.5f)}),
        "ply: big-endian doubles, extra properties and a quad face are read %s", err.c_str());
  io::save_ply(P("m.ply"), m, &err, true);
  good = slurp(P("m.ply"));
  int tried = 0;
  refused = 0;
  for (size_t cut = 0; cut + 1 < good.size(); cut += 1 + good.size() / 59) { io::Model x; ++tried; refused += !io::decode_ply(good.data(), cut, x, &err); }
  check(refused == tried, "ply: all %d truncated binary files are refused (\"%s\")", tried, err.c_str());
  io::save_ply(P("t.ply"), m, &err, false);
  std::vector<uint8_t> tgood = slurp(P("t.ply"));
  tried = refused = 0;
  for (size_t cut = 0; cut + 40 < tgood.size(); cut += 1 + tgood.size() / 59) { io::Model x; ++tried; refused += !io::decode_ply(tgood.data(), cut, x, &err); }
  check(refused == tried, "ply: all %d truncated text files are refused (\"%s\")", tried, err.c_str());
  Rng rng(200);
  int reasons = 0, ref = 0;
  for (int i = 0; i < 300; ++i) {
    std::vector<uint8_t> b = good;
    size_t at = i < 150 ? (size_t)rng.below(300) : (size_t)rng.below((int)b.size());
    b[at] ^= (uint8_t)(1 + rng.below(255));
    io::Model x;
    std::string e;
    if (!io::decode_ply(b.data(), b.size(), x, &e)) { ++ref; reasons += !e.empty(); }
  }
  check(reasons == ref && ref > 100, "ply: 300 files with one byte changed never crash (%d refused, each with a reason)", ref);
  std::vector<uint8_t> oob = good;
  for (int k = 0; k < 4; ++k) oob[oob.size() - 1 - (size_t)k] = 0x7f;  // the last face index
  ok = io::decode_ply(oob.data(), oob.size(), back, &err);
  check(!ok, "ply: a face that points past the vertices is refused (\"%s\")", err.c_str());

  // STL damage.
  io::save_stl(P("m.stl"), m, &err, true);
  good = slurp(P("m.stl"));
  tried = refused = 0;
  for (size_t cut = 0; cut + 1 < good.size(); cut += 1 + good.size() / 59) { io::Model x; ++tried; refused += !io::decode_stl(good.data(), cut, x, &err); }
  check(refused == tried, "stl: all %d truncated binary files are refused (\"%s\")", tried, err.c_str());
  io::save_stl(P("t.stl"), m, &err, false);
  tgood = slurp(P("t.stl"));
  tried = refused = 0;
  for (size_t cut = 0; cut + 2 < tgood.size(); cut += 1 + tgood.size() / 59) { io::Model x; ++tried; refused += !io::decode_stl(tgood.data(), cut, x, &err); }
  check(refused == tried, "stl: all %d truncated text files are refused (\"%s\")", tried, err.c_str());
  ref = 0;
  for (int i = 0; i < 300; ++i) {
    std::vector<uint8_t> b = i % 2 ? good : tgood;
    b[(size_t)rng.below((int)b.size())] ^= (uint8_t)(1 + rng.below(255));
    io::Model x;
    ref += !io::decode_stl(b.data(), b.size(), x);
  }
  check(true, "stl: 300 files with one byte changed never crash (%d refused)", ref);
  std::vector<uint8_t> junk(3000);
  for (uint8_t& b : junk) b = (uint8_t)rng.below(256);
  io::Model x;
  int jr = !io::decode_ply(junk.data(), junk.size(), x, &err);
  jr += !io::parse_obj(std::string(junk.begin(), junk.end()), x, &err);
  jr += !io::decode_stl(junk.data(), junk.size(), x, &err);
  jr += !io::decode_glb(junk.data(), junk.size(), x, &err);
  io::write_file(P("junk.xyz"), junk);
  jr += !io::load_model(P("junk.xyz"), x, &err);
  check(jr == 5, "models: random bytes are refused by every reader (\"%s\")", err.c_str());

  // GLB.
  io::Model gm;
  gm.materials = {Material::metal(Vec3(0.9f, 0.5f, 0.1f), 0.35f), Material::emissive(Vec3(3, 2, 1))};
  gm.materials[0].name = "gold"; gm.materials[1].name = "lamp";
  gm.parts.push_back({"ring", m, 0});
  gm.parts.push_back({"bulb", shape::sphere(0.4f, 12, 6), 1});
  ok = io::save_glb(P("m.glb"), gm, &err) && io::load_model(P("m.glb"), back, &err);
  bool gsame = ok && back.parts.size() == 2 && back.parts[0].name == "ring" && back.parts[0].mesh.idx == m.idx &&
               std::memcmp(back.parts[0].mesh.p.data(), m.p.data(), m.p.size() * sizeof(Vec3)) == 0 && back.parts[0].mesh.uv.size() == m.uv.size() &&
               back.parts[0].mesh.n.size() == m.n.size() && back.tris() == gm.tris() && same_box(back.bounds(), gm.bounds()) && back.materials.size() == 2;
  check(gsame && back.materials[0].metallic == 1.0f && back.materials[0].roughness == 0.35f && back.materials[0].base_color == Vec3(0.9f, 0.5f, 0.1f) &&
        max_comp(vabs(back.materials[1].emission - Vec3(3, 2, 1))) < 1e-6f,
        "glb: a model round-trips with bit-exact positions, the same triangles, and base colour, metallic, roughness and emission %s", err.c_str());
  // Node transforms, by hand: a triangle under a parent that moves it, a child that scales and turns it,
  // and a second node that places the same mesh with a matrix. 16-bit indices, interleaved vertices.
  {
    std::vector<uint8_t> bin;
    const float tri[3][3] = {{0, 0, 0}, {1, 0, 0}, {0, 1, 0}};
    for (int i = 0; i < 3; ++i) { for (int k = 0; k < 3; ++k) io::detail::putf32le(bin, tri[i][k]); io::detail::putf32le(bin, 99.0f); }  // 4 bytes of padding per vertex
    for (int i : {0, 1, 2}) io::detail::put16le(bin, (uint32_t)i);
    while (bin.size() % 4) bin.push_back(0);
    std::string js = "{\"asset\":{\"version\":\"2.0\"},\"scene\":0,\"scenes\":[{\"nodes\":[0,2]}],"
                     "\"nodes\":[{\"name\":\"parent\",\"translation\":[10,0,0],\"children\":[1]},"
                     "{\"name\":\"kid\",\"mesh\":0,\"scale\":[2,2,2],\"rotation\":[0,0,0.70710678,0.70710678]},"
                     "{\"name\":\"placed\",\"mesh\":0,\"matrix\":[1,0,0,0, 0,1,0,0, 0,0,-1,0, 0,5,0,1]}],"
                     "\"meshes\":[{\"primitives\":[{\"attributes\":{\"POSITION\":0},\"indices\":1,\"material\":0}]}],"
                     "\"materials\":[{\"name\":\"paint\",\"pbrMetallicRoughness\":{\"baseColorFactor\":[0.2,0.4,0.6,1],\"metallicFactor\":0.25,\"roughnessFactor\":0.75}}],"
                     "\"accessors\":[{\"bufferView\":0,\"componentType\":5126,\"count\":3,\"type\":\"VEC3\"},{\"bufferView\":1,\"componentType\":5123,\"count\":3,\"type\":\"SCALAR\"}],"
                     "\"bufferViews\":[{\"buffer\":0,\"byteOffset\":0,\"byteLength\":48,\"byteStride\":16},{\"buffer\":0,\"byteOffset\":48,\"byteLength\":6}],"
                     "\"buffers\":[{\"byteLength\":56}]}";
    while (js.size() % 4) js += ' ';
    std::vector<uint8_t> glb;
    io::detail::put32le(glb, 0x46546c67u); io::detail::put32le(glb, 2); io::detail::put32le(glb, (uint32_t)(28 + js.size() + bin.size()));
    io::detail::put32le(glb, (uint32_t)js.size()); io::detail::put32le(glb, 0x4e4f534au); io::detail::put_str(glb, js);
    io::detail::put32le(glb, (uint32_t)bin.size()); io::detail::put32le(glb, 0x004e4942u); glb.insert(glb.end(), bin.begin(), bin.end());
    io::Model g;
    ok = io::decode_glb(glb.data(), glb.size(), g, &err);
    // kid: scale 2, quarter turn about +Z, then +10 in x: (1,0,0) -> (10,2,0), (0,1,0) -> (8,0,0).
    bool kid = ok && g.parts.size() == 2 && g.parts[0].name == "kid" && same_box(g.parts[0].mesh.bounds(), Aabb{Vec3(8, 0, 0), Vec3(10, 2, 0)}, 1e-5f);
    // placed: mirrored in z and lifted 5; the mirror must not turn the face inside out.
    const Mesh* pm = ok && g.parts.size() == 2 ? &g.parts[1].mesh : nullptr;
    bool placed = pm && same_box(pm->bounds(), Aabb{Vec3(0, 5, 0), Vec3(1, 6, 0)}, 1e-6f) &&
                  cross(pm->p[pm->idx[1]] - pm->p[pm->idx[0]], pm->p[pm->idx[2]] - pm->p[pm->idx[0]]).z < 0;
    check(kid && placed && g.materials.size() == 1 && g.materials[0].base_color == Vec3(0.2f, 0.4f, 0.6f) && g.materials[0].metallic == 0.25f && g.materials[0].roughness == 0.75f,
          "glb: nested node transforms (translation, rotation, scale and matrix), 16-bit indices, strided vertices and material factors are read %s", err.c_str());
    tried = refused = 0;
    for (size_t cut = 0; cut + 1 < glb.size(); cut += 7) { io::Model x; ++tried; refused += !io::decode_glb(glb.data(), cut, x, &err); }
    check(refused == tried, "glb: all %d truncated files are refused (\"%s\")", tried, err.c_str());
    Rng gr(300);
    int gref = 0, greason = 0;
    for (int i = 0; i < 400; ++i) {
      std::vector<uint8_t> b = glb;
      b[(size_t)gr.below((int)b.size())] ^= (uint8_t)(1 + gr.below(255));
      io::Model x;
      std::string e;
      if (!io::decode_glb(b.data(), b.size(), x, &e)) { ++gref; greason += !e.empty(); }
    }
    check(gref == greason && gref > 100, "glb: 400 files with one byte changed never crash (%d refused, each with a reason)", gref);
  }

  // Into a scene, and back out.
  Scene scene;
  io::Model two;
  ok = io::parse_obj(obj, two, &err, [&](const std::string&, std::string& text) { text = mtl; return true; });
  std::vector<int> ids = io::add_model(scene, two, "set", io::fit(two.bounds(), 4.0f));
  Aabb world;
  for (int id : ids) world.grow(xf_aabb(scene.objects[(size_t)id].xf, scene.meshes[(size_t)scene.objects[(size_t)id].mesh]->bounds()));
  check(ok && ids.size() == 3 && scene.find("set/wall") >= 0 && scene.find("set/lamp:glow") >= 0 && scene.materials.size() == 2 &&
        std::fabs(max_comp(world.size()) - 4.0f) < 1e-5f && std::fabs(world.lo.y) < 1e-6f && std::fabs(world.centre().x) < 1e-5f && std::fabs(world.centre().z) < 1e-5f,
        "add_model: parts become named objects; fit() makes the model 4 m long, centred, standing on the ground");
  scene.add("ball", shape::sphere(0.5f, 16, 8), Material::metal(Vec3(0.9f, 0.6f, 0.2f), 0.3f), Mat4::translate(Vec3(0, 2, 0)));
  scene.objects.back().xf_end = Mat4::translate(Vec3(0, 3, 0));
  Aabb at_open = io::scene_model(scene, 0).bounds(), at_close = io::scene_model(scene, 1).bounds();
  check(std::fabs(at_open.hi.y - 2.5f) < 1e-5f && std::fabs(at_close.hi.y - 3.5f) < 1e-5f, "scene_model: geometry is taken at the shutter instant asked for");
  io::Model sm = io::scene_model(scene, 0), sback;
  ok = io::save_obj(P("scene.obj"), scene, 0, &err) && io::load_obj(P("scene.obj"), sback, &err);
  bool mats = false;
  for (const Material& mm : sback.materials)
    if (mm.metallic == 1.0f && std::fabs(mm.roughness - 0.3f) < 1e-6f && max_comp(vabs(mm.base_color - Vec3(0.9f, 0.6f, 0.2f))) < 1e-6f) mats = true;
  check(ok && sback.parts.size() == 4 && sback.tris() == sm.tris() && same_box(sback.bounds(), sm.bounds()) && mats,
        "obj: a whole scene is written in world space with its materials and reads back (%d triangles) %s", sm.tris(), err.c_str());
  ok = io::save_ply(P("scene.ply"), scene, 0, &err) && io::load_ply(P("scene.ply"), sback, &err);
  check(ok && sback.tris() == sm.tris() && same_box(sback.bounds(), sm.bounds()), "ply: a whole scene is written as one coloured mesh and reads back %s", err.c_str());
}

int main() {
  Timer timer;
  set_threads(2);
  g_dir = "renders/_scratch/io/test";
  if (std::system(("mkdir -p " + g_dir).c_str()) != 0) {
    g_dir = "/tmp/lk_io_test";
    if (std::system(("mkdir -p " + g_dir).c_str()) != 0) { std::printf("FAIL cannot make a folder for test files\n"); return 1; }
  }
  bool ffmpeg = io::have_ffmpeg();
  if (!ffmpeg) std::printf("skip note: ffmpeg was not found; the checks that compare with it are skipped\n");
  test_half();
  test_zlib();
  test_exr(ffmpeg);
  test_hdr_pfm(ffmpeg);
  test_png(ffmpeg);
  test_pnm_and_sniffing();
  test_sky();
  test_models();
  std::printf("%s: %d checks, %d failed, %.2f s\n", g_fail ? "FAILED" : "passed", g_checks, g_fail, timer.seconds());
  return g_fail ? 1 : 0;
}
