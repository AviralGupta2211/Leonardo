// Leonardo film kit · io.h
// File formats: pictures in and out, environment maps, models in and out.
//
// Everything here is written against the published format descriptions with no library behind it,
// so a film can hand frames to a compositor (OpenEXR, Radiance HDR, PFM, 16-bit PNG) and bring in
// pictures and models (PNG, HDR, PFM, PPM, EXR, OBJ, PLY, STL, GLB) on any machine with a compiler.
//
// Two rules hold for every function in this file:
//   * A loader never aborts on bad input. It returns false and, if you pass `err`, a sentence that
//     names what is wrong ("PNG is truncated inside the IDAT chunk").
//   * Writers are deterministic: the same picture gives the same bytes on any number of threads.
//
// Names: writers are save_*, readers are load_*, so nothing here collides with core.h's write_png
// and write_pfm.
//
//   lk::Image tex;
//   std::string err;
//   if (!lk::io::load_image("wood.png", tex, &err)) std::fprintf(stderr, "%s\n", err.c_str());
//   lk::io::save_frame_exr("f0001.exr", frame);             // colour + albedo, normal, depth, id, motion
//   lk::io::load_sky("studio.hdr", scene.sky, &err);        // latitude-longitude panorama as the sky
//   lk::io::Model m;
//   if (lk::io::load_model("ship.obj", m, &err)) lk::io::add_model(scene, m, "ship", lk::io::fit(m.bounds(), 4.0f));
#pragma once

#include <cctype>
#include <map>
#include <unordered_map>

#include "json.h"
#include "scene.h"

#ifdef _WIN32
#define LK_IO_POPEN _popen
#define LK_IO_PCLOSE _pclose
#else
#define LK_IO_POPEN popen
#define LK_IO_PCLOSE pclose
#endif

namespace lk {
namespace io {

// ---------------------------------------------------------------------------------------------
// Bytes and files
// ---------------------------------------------------------------------------------------------
namespace detail {
inline bool fail(std::string* err, const std::string& msg) {
  if (err) *err = msg;
  return false;
}
inline uint16_t rd16le(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline uint16_t rd16be(const uint8_t* p) { return (uint16_t)((p[0] << 8) | p[1]); }
inline uint32_t rd32le(const uint8_t* p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
inline uint32_t rd32be(const uint8_t* p) {
  return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}
inline uint64_t rd64le(const uint8_t* p) { return (uint64_t)rd32le(p) | ((uint64_t)rd32le(p + 4) << 32); }
inline float rdf32le(const uint8_t* p) {
  uint32_t u = rd32le(p);
  float f;
  std::memcpy(&f, &u, 4);
  return f;
}
inline float rdf32be(const uint8_t* p) {
  uint32_t u = rd32be(p);
  float f;
  std::memcpy(&f, &u, 4);
  return f;
}
inline void put16le(std::vector<uint8_t>& v, uint32_t x) {
  v.push_back((uint8_t)x);
  v.push_back((uint8_t)(x >> 8));
}
inline void put32le(std::vector<uint8_t>& v, uint32_t x) {
  v.push_back((uint8_t)x); v.push_back((uint8_t)(x >> 8)); v.push_back((uint8_t)(x >> 16)); v.push_back((uint8_t)(x >> 24));
}
inline void put64le(std::vector<uint8_t>& v, uint64_t x) {
  put32le(v, (uint32_t)x);
  put32le(v, (uint32_t)(x >> 32));
}
inline void put32be(std::vector<uint8_t>& v, uint32_t x) {
  v.push_back((uint8_t)(x >> 24)); v.push_back((uint8_t)(x >> 16)); v.push_back((uint8_t)(x >> 8)); v.push_back((uint8_t)x);
}
inline void putf32le(std::vector<uint8_t>& v, float f) {
  uint32_t u;
  std::memcpy(&u, &f, 4);
  put32le(v, u);
}
inline void put_str(std::vector<uint8_t>& v, const std::string& s) { v.insert(v.end(), s.begin(), s.end()); }
// Quote a path for the shell.
inline std::string shq(const std::string& s) {
  std::string r = "'";
  for (char c : s) {
    if (c == '\'') r += "'\\''";
    else r += c;
  }
  return r + "'";
}
inline std::string lower(std::string s) {
  for (char& c : s) c = (char)std::tolower((unsigned char)c);
  return s;
}
inline std::string extension(const std::string& path) {
  size_t dot = path.find_last_of('.'), slash = path.find_last_of("/\\");
  if (dot == std::string::npos || (slash != std::string::npos && dot < slash)) return "";
  return lower(path.substr(dot + 1));
}
inline std::string folder(const std::string& path) {
  size_t slash = path.find_last_of("/\\");
  return slash == std::string::npos ? "" : path.substr(0, slash + 1);
}
}  // namespace detail

// Reads a whole file into memory.
inline bool read_file(const std::string& path, std::vector<uint8_t>& out, std::string* err = nullptr) {
  FILE* f = std::fopen(path.c_str(), "rb");
  if (!f) return detail::fail(err, "cannot open " + path);
  out.clear();
  std::vector<uint8_t> buf(1 << 16);
  size_t n;
  while ((n = std::fread(buf.data(), 1, buf.size(), f)) > 0) out.insert(out.end(), buf.begin(), buf.begin() + (long)n);
  bool ok = !std::ferror(f);
  std::fclose(f);
  if (!ok) return detail::fail(err, "cannot read " + path);
  return true;
}
inline bool write_file(const std::string& path, const uint8_t* p, size_t n, std::string* err = nullptr) {
  FILE* f = std::fopen(path.c_str(), "wb");
  if (!f) return detail::fail(err, "cannot create " + path);
  bool ok = n == 0 || std::fwrite(p, 1, n, f) == n;
  ok = std::fclose(f) == 0 && ok;
  if (!ok) return detail::fail(err, "cannot write all of " + path);
  return true;
}
inline bool write_file(const std::string& path, const std::vector<uint8_t>& v, std::string* err = nullptr) {
  return write_file(path, v.data(), v.size(), err);
}

// ---------------------------------------------------------------------------------------------
// Half floats (IEEE 754 binary16)
// ---------------------------------------------------------------------------------------------
// Rounds to the nearest half, ties to even, as the standard says: values of 65520 and above become
// infinity, values below 2^-25 become zero, the sign of zero and NaN survive.
inline uint16_t to_half(float f) {
  uint32_t x;
  std::memcpy(&x, &f, 4);
  uint32_t sign = (x >> 16) & 0x8000u, ax = x & 0x7fffffffu;
  if (ax >= 0x7f800000u) return (uint16_t)(sign | 0x7c00u | (ax > 0x7f800000u ? (0x200u | ((ax >> 13) & 0x3ffu)) : 0u));
  if (ax >= 0x477ff000u) return (uint16_t)(sign | 0x7c00u);
  if (ax >= 0x38800000u) {  // a normal half
    uint32_t m = ax - 0x38000000u, h = m >> 13, rem = m & 0x1fffu;
    if (rem > 0x1000u || (rem == 0x1000u && (h & 1u))) ++h;  // a carry into the exponent is the right answer
    return (uint16_t)(sign | h);
  }
  if (ax < 0x33000000u) return (uint16_t)sign;
  // A subnormal half: a whole number of steps of 2^-24.
  int e = (int)(ax >> 23);
  uint32_t man = (ax & 0x7fffffu) | 0x800000u;
  int shift = 126 - e;
  uint32_t h = man >> shift, rem = man & ((1u << shift) - 1u), halfway = 1u << (shift - 1);
  if (rem > halfway || (rem == halfway && (h & 1u))) ++h;
  return (uint16_t)(sign | h);
}
// Linear image storage saturates finite highlights. Keep genuine infinities (e.g. sky depth),
// NaNs and signed zero, and use the same nearest-even rounding as the IEEE converter above.
inline uint16_t to_half_clamped(float f) {
  return to_half(std::isfinite(f) ? clampf(f, -65504.0f, 65504.0f) : f);
}
inline float from_half(uint16_t h) {
  uint32_t sign = (uint32_t)(h & 0x8000u) << 16, e = (h >> 10) & 0x1fu, m = h & 0x3ffu, x;
  if (e == 0) {
    if (m == 0) x = sign;
    else {
      uint32_t s = 0;
      while (!(m & 0x400u)) { m <<= 1; ++s; }
      x = sign | ((113u - s) << 23) | ((m & 0x3ffu) << 13);
    }
  } else if (e == 31) x = sign | 0x7f800000u | (m << 13);
  else x = sign | ((e + 112u) << 23) | (m << 13);
  float f;
  std::memcpy(&f, &x, 4);
  return f;
}

// ---------------------------------------------------------------------------------------------
// Checksums, inflate and deflate (RFC 1950 and 1951)
// ---------------------------------------------------------------------------------------------
inline uint32_t crc32(const uint8_t* p, size_t n, uint32_t crc = 0) {
  struct Table {
    uint32_t t[256];
    Table() {
      for (uint32_t i = 0; i < 256; ++i) {
        uint32_t c = i;
        for (int k = 0; k < 8; ++k) c = c & 1 ? 0xedb88320U ^ (c >> 1) : c >> 1;
        t[i] = c;
      }
    }
  };
  static const Table table;
  crc = ~crc;
  for (size_t i = 0; i < n; ++i) crc = table.t[(crc ^ p[i]) & 255] ^ (crc >> 8);
  return ~crc;
}
inline uint32_t adler32(const uint8_t* p, size_t n) {
  uint32_t a = 1, b = 0;
  while (n > 0) {
    size_t k = std::min<size_t>(n, 5552);
    for (size_t i = 0; i < k; ++i) { a += p[i]; b += a; }
    a %= 65521; b %= 65521;
    p += k; n -= k;
  }
  return (b << 16) | a;
}

namespace detail {
struct BitReader {
  const uint8_t* p;
  size_t n;
  size_t pos = 0;
  uint64_t buf = 0;
  int cnt = 0;
  bool overrun = false;  // set when more bits were taken than the data holds
  BitReader(const uint8_t* p_, size_t n_) : p(p_), n(n_) {}
  uint32_t peek(int k) {
    while (cnt < k && pos < n) { buf |= (uint64_t)p[pos++] << cnt; cnt += 8; }
    return (uint32_t)(buf & ((1u << k) - 1u));
  }
  void drop(int k) {
    if (k > cnt) { overrun = true; buf = 0; cnt = 0; }
    else { buf >>= k; cnt -= k; }
  }
  uint32_t bits(int k) {
    if (k == 0) return 0;
    uint32_t v = peek(k);
    drop(k);
    return v;
  }
};

// A Huffman code as one flat table indexed by the next `bits` bits of the stream.
struct Huff {
  std::vector<uint16_t> tab;  // (symbol << 4) | code length; 0 marks a bit pattern no code uses
  int bits = 1;
  // Returns false when the lengths describe more codes than can exist.
  bool build(const uint8_t* len, int n) {
    int count[16] = {0};
    for (int i = 0; i < n; ++i) count[len[i] & 15]++;
    count[0] = 0;
    int maxb = 15;
    while (maxb > 1 && !count[maxb]) --maxb;
    bits = maxb;
    int left = 1;
    for (int b = 1; b <= 15; ++b) {
      left <<= 1;
      left -= count[b];
      if (left < 0) return false;
    }
    uint32_t next[16], code = 0;
    for (int b = 1; b <= 15; ++b) {
      code = (code + (uint32_t)count[b - 1]) << 1;
      next[b] = code;
    }
    tab.assign((size_t)1 << bits, 0);
    for (int s = 0; s < n; ++s) {
      int l = len[s] & 15;
      if (!l) continue;
      uint32_t c = next[l]++, r = 0;
      for (int i = 0; i < l; ++i) r |= ((c >> i) & 1u) << (l - 1 - i);  // codes arrive most significant bit first
      for (size_t k = r; k < tab.size(); k += (size_t)1 << l) tab[k] = (uint16_t)((s << 4) | l);
    }
    return true;
  }
  int decode(BitReader& br) const {
    uint16_t e = tab[br.peek(bits)];
    if (!e) return -1;
    br.drop(e & 15);
    return e >> 4;
  }
};

inline const uint16_t* len_base() {
  static const uint16_t t[29] = {3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258};
  return t;
}
inline const uint8_t* len_extra() {
  static const uint8_t t[29] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0};
  return t;
}
inline const uint16_t* dist_base() {
  static const uint16_t t[30] = {1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577};
  return t;
}
inline const uint8_t* dist_extra() {
  static const uint8_t t[30] = {0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13};
  return t;
}
}  // namespace detail

// Decodes a raw deflate stream, appending to `out`. Stops with an error rather than write more than
// max_out bytes. `used`, if given, receives the number of input bytes the stream occupied.
inline bool inflate(const uint8_t* src, size_t n, std::vector<uint8_t>& out, std::string* err = nullptr,
                    size_t max_out = (size_t)1 << 31, size_t* used = nullptr) {
  using namespace detail;
  BitReader br(src, n);
  const uint16_t* LB = len_base();
  const uint8_t* LE = len_extra();
  const uint16_t* DB = dist_base();
  const uint8_t* DE = dist_extra();
  Huff lit, dist;
  size_t start = out.size();
  for (;;) {
    uint32_t last = br.bits(1), type = br.bits(2);
    if (br.overrun) return fail(err, "compressed data ends early");
    if (type == 0) {
      br.drop(br.cnt & 7);
      uint32_t len = br.bits(16), nlen = br.bits(16);
      if (br.overrun) return fail(err, "compressed data ends early");
      if ((len ^ nlen) != 0xffffu) return fail(err, "compressed data is damaged (stored block length)");
      if (out.size() - start + len > max_out) return fail(err, "compressed data holds more than expected");
      // The bit buffer holds whole bytes here; empty it, then copy straight from the input.
      while (len > 0 && br.cnt > 0) { out.push_back((uint8_t)br.bits(8)); --len; }
      if (len > br.n - br.pos) return fail(err, "compressed data ends early");
      out.insert(out.end(), br.p + br.pos, br.p + br.pos + len);
      br.pos += len;
    } else if (type == 1 || type == 2) {
      uint8_t lens[320];
      if (type == 1) {
        for (int i = 0; i < 288; ++i) lens[i] = (uint8_t)(i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8);
        lit.build(lens, 288);
        for (int i = 0; i < 30; ++i) lens[i] = 5;
        dist.build(lens, 30);
      } else {
        int hlit = (int)br.bits(5) + 257, hdist = (int)br.bits(5) + 1, hclen = (int)br.bits(4) + 4;
        if (br.overrun) return fail(err, "compressed data ends early");
        if (hlit > 286 || hdist > 30) return fail(err, "compressed data is damaged (code counts)");
        static const uint8_t ORDER[19] = {16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15};
        uint8_t cl[19] = {0};
        for (int i = 0; i < hclen; ++i) cl[ORDER[i]] = (uint8_t)br.bits(3);
        Huff ch;
        if (!ch.build(cl, 19)) return fail(err, "compressed data is damaged (code lengths)");
        int i = 0;
        while (i < hlit + hdist) {
          int s = ch.decode(br);
          if (s < 0 || br.overrun) return fail(err, br.overrun ? "compressed data ends early" : "compressed data is damaged (code lengths)");
          if (s < 16) { lens[i++] = (uint8_t)s; continue; }
          int rep;
          uint8_t val = 0;
          if (s == 16) {
            if (i == 0) return fail(err, "compressed data is damaged (repeat with nothing before it)");
            val = lens[i - 1];
            rep = 3 + (int)br.bits(2);
          } else if (s == 17) rep = 3 + (int)br.bits(3);
          else rep = 11 + (int)br.bits(7);
          if (i + rep > hlit + hdist) return fail(err, "compressed data is damaged (too many code lengths)");
          while (rep-- > 0) lens[i++] = val;
        }
        if (lens[256] == 0) return fail(err, "compressed data is damaged (no end-of-block code)");
        if (!lit.build(lens, hlit) || !dist.build(lens + hlit, hdist)) return fail(err, "compressed data is damaged (code table)");
      }
      for (;;) {
        int s = lit.decode(br);
        if (br.overrun) return fail(err, "compressed data ends early");
        if (s < 0) return fail(err, "compressed data is damaged (unknown code)");
        if (s < 256) {
          if (out.size() - start >= max_out) return fail(err, "compressed data holds more than expected");
          out.push_back((uint8_t)s);
          continue;
        }
        if (s == 256) break;
        s -= 257;
        if (s >= 29) return fail(err, "compressed data is damaged (length code)");
        size_t len = (size_t)LB[s] + br.bits(LE[s]);
        int d = dist.decode(br);
        if (d < 0 || d >= 30) return fail(err, br.overrun ? "compressed data ends early" : "compressed data is damaged (distance code)");
        size_t back = (size_t)DB[d] + br.bits(DE[d]);
        if (br.overrun) return fail(err, "compressed data ends early");
        if (back > out.size() - start) return fail(err, "compressed data is damaged (reference before the start)");
        if (out.size() - start + len > max_out) return fail(err, "compressed data holds more than expected");
        size_t from = out.size() - back;
        out.resize(out.size() + len);
        uint8_t* o = out.data();
        for (size_t k = 0, to = out.size() - len; k < len; ++k) o[to + k] = o[from + k];
      }
    } else {
      return fail(err, "compressed data is damaged (block type)");
    }
    if (last) break;
  }
  if (used) *used = br.pos - (size_t)(br.cnt / 8);
  return true;
}

// Decodes a zlib stream (deflate with a two-byte header and an Adler-32 checksum).
inline bool zlib_decompress(const uint8_t* src, size_t n, std::vector<uint8_t>& out, std::string* err = nullptr,
                            size_t max_out = (size_t)1 << 31) {
  using detail::fail;
  if (n < 6) return fail(err, "compressed data ends early");
  if ((src[0] & 15) != 8 || ((src[0] << 8) | src[1]) % 31 != 0) return fail(err, "compressed data is damaged (zlib header)");
  if (src[1] & 0x20) return fail(err, "compressed data uses a preset dictionary, which is not supported");
  size_t used = 0, start = out.size();
  if (!inflate(src + 2, n - 2, out, err, max_out, &used)) return false;
  if (used + 6 > n) return fail(err, "compressed data ends before its checksum");
  if (detail::rd32be(src + 2 + used) != adler32(out.data() + start, out.size() - start))
    return fail(err, "compressed data is damaged (checksum does not match)");
  return true;
}

namespace detail {
struct BitWriter {
  std::vector<uint8_t>& out;
  uint64_t buf = 0;
  int cnt = 0;
  explicit BitWriter(std::vector<uint8_t>& o) : out(o) {}
  void put(uint32_t v, int k) {
    buf |= (uint64_t)v << cnt;
    cnt += k;
    while (cnt >= 8) { out.push_back((uint8_t)buf); buf >>= 8; cnt -= 8; }
  }
  // Huffman codes go out most significant bit first.
  void code(uint32_t c, int k) {
    uint32_t r = 0;
    for (int i = 0; i < k; ++i) r |= ((c >> i) & 1u) << (k - 1 - i);
    put(r, k);
  }
  void flush() {
    if (cnt > 0) { out.push_back((uint8_t)buf); buf = 0; cnt = 0; }
  }
};
// One literal or length symbol in the fixed Huffman code of RFC 1951 section 3.2.6.
inline void put_fixed(BitWriter& bw, int s) {
  if (s < 144) bw.code((uint32_t)(0x30 + s), 8);
  else if (s < 256) bw.code((uint32_t)(0x190 + s - 144), 9);
  else if (s < 280) bw.code((uint32_t)(s - 256), 7);
  else bw.code((uint32_t)(0xc0 + s - 280), 8);
}
// LZ77 with hash chains, written as a single block in the fixed Huffman code.
inline void deflate_fixed(const uint8_t* src, size_t n, std::vector<uint8_t>& out, int max_chain) {
  BitWriter bw(out);
  bw.put(1, 1);
  bw.put(1, 2);
  const uint16_t* LB = len_base();
  const uint8_t* LE = len_extra();
  const uint16_t* DB = dist_base();
  const uint8_t* DE = dist_extra();
  const int HB = 15;
  std::vector<int32_t> head((size_t)1 << HB, -1), prev((size_t)1 << 15, -1);
  auto hash = [&](size_t i) {
    uint32_t v = ((uint32_t)src[i] << 16) | ((uint32_t)src[i + 1] << 8) | src[i + 2];
    return (v * 0x9e3779b1u) >> (32 - HB);
  };
  size_t i = 0;
  while (i < n) {
    size_t best_len = 0, best_dist = 0;
    if (i + 3 <= n) {
      uint32_t h = hash(i);
      int32_t cand = head[h];
      size_t maxl = std::min<size_t>(258, n - i);
      for (int chain = 0; cand >= 0 && i - (size_t)cand <= 32768 && chain < max_chain; ++chain) {
        const uint8_t* a = src + cand;
        const uint8_t* b = src + i;
        if (a[best_len < maxl ? best_len : 0] == b[best_len < maxl ? best_len : 0]) {
          size_t l = 0;
          while (l < maxl && a[l] == b[l]) ++l;
          if (l > best_len) {
            best_len = l;
            best_dist = i - (size_t)cand;
            if (l == maxl) break;
          }
        }
        cand = prev[(size_t)cand & 32767];
      }
      prev[i & 32767] = head[h];
      head[h] = (int32_t)i;
    }
    if (best_len >= 3) {
      int s = 28;
      while (LB[s] > best_len) --s;
      put_fixed(bw, 257 + s);
      if (LE[s]) bw.put((uint32_t)(best_len - LB[s]), LE[s]);
      int d = 29;
      while (DB[d] > best_dist) --d;
      bw.code((uint32_t)d, 5);
      if (DE[d]) bw.put((uint32_t)(best_dist - DB[d]), DE[d]);
      for (size_t k = 1; k < best_len; ++k) {
        size_t j = i + k;
        if (j + 3 <= n) {
          uint32_t h = hash(j);
          prev[j & 32767] = head[h];
          head[h] = (int32_t)j;
        }
      }
      i += best_len;
    } else {
      put_fixed(bw, src[i]);
      ++i;
    }
  }
  put_fixed(bw, 256);
  bw.flush();
}
}  // namespace detail

// Writes a zlib stream. level 0 stores the bytes as they are; 1 to 9 search for repeats with
// increasing effort and code them with deflate's fixed Huffman code. If that would come out larger
// than the stored form, the stored form is written, so the result is never more than a few bytes
// per 64 KB bigger than the input.
inline std::vector<uint8_t> zlib_compress(const uint8_t* p, size_t n, int level = 6) {
  std::vector<uint8_t> z;
  if (level > 0 && n > 0 && n < ((size_t)1 << 31)) {
    z.reserve(n / 2 + 64);
    z.push_back(0x78);
    z.push_back(0x9c);
    detail::deflate_fixed(p, n, z, level <= 1 ? 4 : level <= 6 ? 24 : 128);
    if (z.size() >= n + 2 + 5 * (n / 65535 + 1)) z.clear();
  }
  if (z.empty()) {
    z.reserve(n + 16 + 5 * (n / 65535 + 1));
    z.push_back(0x78);
    z.push_back(0x01);
    size_t pos = 0;
    do {
      size_t k = std::min<size_t>(65535, n - pos);
      z.push_back(pos + k == n ? 1 : 0);
      detail::put16le(z, (uint32_t)k);
      detail::put16le(z, (uint32_t)(~k & 0xffffu));
      z.insert(z.end(), p + pos, p + pos + k);
      pos += k;
    } while (pos < n);
  }
  detail::put32be(z, adler32(p, n));
  return z;
}

// ---------------------------------------------------------------------------------------------
// What a loader found
// ---------------------------------------------------------------------------------------------
struct ImageInfo {
  std::string format;    // "png", "exr", "hdr", "pfm", "pnm" or "ffmpeg"
  int w = 0, h = 0;
  int channels = 0;      // channels in the file
  int bits = 0;          // bits per sample in the file; 32 for float formats, 16 for half
  int maxval = 0;        // largest integer sample value, 0 for float formats
  bool encoded = false;  // samples are display-encoded (sRGB) rather than linear light
};

namespace detail {
// Pictures larger than this are refused, so that a damaged header cannot ask for all the memory.
inline bool size_ok(long long w, long long h) { return w >= 1 && h >= 1 && w <= (1 << 20) && h <= (1 << 20) && w * h <= (1LL << 28); }
}  // namespace detail

// ---------------------------------------------------------------------------------------------
// OpenEXR, scanline, single part
// ---------------------------------------------------------------------------------------------
enum class PixelType { Uint = 0, Half = 1, Float = 2 };       // numbered as in the file
enum class Compression { None = 0, Zips = 2, Zip = 3 };       // Zips: one row per block. Zip: 16 rows.

// One channel of a picture that is about to be written: `stride` floats from one pixel to the next.
struct Plane {
  std::string name;
  const float* data = nullptr;
  int stride = 1;
  PixelType type = PixelType::Half;
};

struct ExrChannel {
  std::string name;
  PixelType type = PixelType::Half;
  std::vector<float> v;  // w * h values, top row first
};

// An EXR file in memory: any number of named channels of one size.
struct ExrFile {
  int w = 0, h = 0;
  Compression compression = Compression::Zip;
  std::vector<ExrChannel> channels;

  const ExrChannel* find(const std::string& name) const {
    for (const ExrChannel& c : channels)
      if (c.name == name) return &c;
    return nullptr;
  }
  // Adds one channel per name from the image's channels, in order: add(img, {"R", "G", "B"}).
  void add(const Image& img, const std::vector<std::string>& names, PixelType type = PixelType::Half) {
    if (channels.empty()) { w = img.w; h = img.h; }
    for (size_t k = 0; k < names.size() && (int)k < img.c; ++k) {
      ExrChannel c;
      c.name = names[k];
      c.type = type;
      c.v.resize((size_t)img.w * img.h);
      for (size_t i = 0; i < c.v.size(); ++i) c.v[i] = img.d[i * (size_t)img.c + k];
      channels.push_back(std::move(c));
    }
  }
  // Gathers named channels into one image. Returns false if any is missing; those are left at `missing`.
  bool get(const std::vector<std::string>& names, Image& img, float missing = 0) const {
    img.resize(w, h, (int)names.size(), missing);
    bool all = true;
    for (size_t k = 0; k < names.size(); ++k) {
      const ExrChannel* c = find(names[k]);
      if (!c || c->v.size() != (size_t)w * h) { all = false; continue; }
      for (size_t i = 0; i < c->v.size(); ++i) img.d[i * names.size() + k] = c->v[i];
    }
    return all;
  }
};

namespace detail {
// OpenEXR's ZIP blocks are not deflated as they are. The bytes are first split into two halves
// (even positions, then odd), which puts the slowly changing high bytes of each sample together,
// and then each byte is replaced by its difference from the one before.
inline void exr_zip_filter(const uint8_t* raw, size_t n, std::vector<uint8_t>& tmp) {
  tmp.resize(n);
  uint8_t* t1 = tmp.data();
  uint8_t* t2 = tmp.data() + (n + 1) / 2;
  for (size_t i = 0; i < n; ++i) {
    if (i & 1) *t2++ = raw[i];
    else *t1++ = raw[i];
  }
  for (size_t i = n; i-- > 1;) tmp[i] = (uint8_t)(tmp[i] - tmp[i - 1] + 128);
}
inline void exr_zip_unfilter(std::vector<uint8_t>& tmp, uint8_t* raw) {
  size_t n = tmp.size();
  for (size_t i = 1; i < n; ++i) tmp[i] = (uint8_t)(tmp[i - 1] + tmp[i] - 128);
  const uint8_t* t1 = tmp.data();
  const uint8_t* t2 = tmp.data() + (n + 1) / 2;
  for (size_t i = 0; i < n; ++i) raw[i] = (i & 1) ? *t2++ : *t1++;
}
inline void exr_attr(std::vector<uint8_t>& out, const char* name, const char* type, const std::vector<uint8_t>& data) {
  put_str(out, name); out.push_back(0);
  put_str(out, type); out.push_back(0);
  put32le(out, (uint32_t)data.size());
  out.insert(out.end(), data.begin(), data.end());
}
inline int exr_sample_bytes(PixelType t) { return t == PixelType::Half ? 2 : 4; }
}  // namespace detail

// Writes named channels to a scanline EXR. Channels are stored in alphabetical order, as the format
// requires. Half channels keep finite values finite: anything beyond the largest half (65504) is
// stored as that limit, while a true infinity (the depth of the sky) stays infinite.
inline bool save_exr(const std::string& path, int w, int h, std::vector<Plane> planes,
                     Compression comp = Compression::Zip, std::string* err = nullptr) {
  using namespace detail;
  if (w <= 0 || h <= 0 || planes.empty()) return fail(err, "cannot write " + path + ": the picture is empty");
  std::sort(planes.begin(), planes.end(), [](const Plane& a, const Plane& b) { return a.name < b.name; });
  bool long_names = false;
  for (size_t i = 0; i < planes.size(); ++i) {
    const Plane& p = planes[i];
    if (p.name.empty() || p.name.size() > 255 || !p.data) return fail(err, "cannot write " + path + ": a channel has no name or no data");
    if (i > 0 && planes[i - 1].name == p.name) return fail(err, "cannot write " + path + ": two channels are named '" + p.name + "'");
    if (p.name.size() > 31) long_names = true;
  }
  std::vector<uint8_t> head = {0x76, 0x2f, 0x31, 0x01};
  put32le(head, 2u | (long_names ? 0x400u : 0u));
  std::vector<uint8_t> a;
  size_t line_bytes = 0;
  for (const Plane& p : planes) {
    put_str(a, p.name); a.push_back(0);
    put32le(a, (uint32_t)p.type);
    a.push_back(0); a.push_back(0); a.push_back(0); a.push_back(0);  // pLinear and three reserved bytes
    put32le(a, 1); put32le(a, 1);                                    // no subsampling
    line_bytes += (size_t)w * (size_t)exr_sample_bytes(p.type);
  }
  a.push_back(0);
  exr_attr(head, "channels", "chlist", a);
  exr_attr(head, "compression", "compression", {(uint8_t)comp});
  a.clear();
  put32le(a, 0); put32le(a, 0); put32le(a, (uint32_t)(w - 1)); put32le(a, (uint32_t)(h - 1));
  exr_attr(head, "dataWindow", "box2i", a);
  exr_attr(head, "displayWindow", "box2i", a);
  exr_attr(head, "lineOrder", "lineOrder", {0});
  a.clear(); putf32le(a, 1.0f);
  exr_attr(head, "pixelAspectRatio", "float", a);
  a.clear(); putf32le(a, 0.0f); putf32le(a, 0.0f);
  exr_attr(head, "screenWindowCenter", "v2f", a);
  a.clear(); putf32le(a, 1.0f);
  exr_attr(head, "screenWindowWidth", "float", a);
  head.push_back(0);

  int rows_per = comp == Compression::Zip ? 16 : 1;
  int nblocks = (h + rows_per - 1) / rows_per;
  std::vector<std::vector<uint8_t>> block((size_t)nblocks);
  parallel_for(0, nblocks, [&](int b, int) {
    int y0 = b * rows_per, y1 = std::min(h, y0 + rows_per);
    std::vector<uint8_t> raw((size_t)(y1 - y0) * line_bytes);
    uint8_t* o = raw.data();
    for (int y = y0; y < y1; ++y)
      for (const Plane& p : planes) {
        const float* s = p.data + (size_t)y * w * p.stride;
        if (p.type == PixelType::Half) {
          for (int x = 0; x < w; ++x, s += p.stride, o += 2) {
            uint16_t hv = to_half_clamped(*s);
            o[0] = (uint8_t)hv; o[1] = (uint8_t)(hv >> 8);
          }
        } else {
          for (int x = 0; x < w; ++x, s += p.stride, o += 4) {
            uint32_t u;
            if (p.type == PixelType::Float) std::memcpy(&u, s, 4);
            else u = *s > 0 ? (*s >= 4294967040.0f ? 0xffffffffu : (uint32_t)(*s + 0.5f)) : 0u;
            o[0] = (uint8_t)u; o[1] = (uint8_t)(u >> 8); o[2] = (uint8_t)(u >> 16); o[3] = (uint8_t)(u >> 24);
          }
        }
      }
    std::vector<uint8_t>& out = block[(size_t)b];
    put32le(out, (uint32_t)y0);
    if (comp != Compression::None) {
      std::vector<uint8_t> tmp;
      exr_zip_filter(raw.data(), raw.size(), tmp);
      std::vector<uint8_t> z = zlib_compress(tmp.data(), tmp.size());
      // A block that does not shrink is stored raw; readers tell the two apart by the size.
      if (z.size() < raw.size()) {
        put32le(out, (uint32_t)z.size());
        out.insert(out.end(), z.begin(), z.end());
        return;
      }
    }
    put32le(out, (uint32_t)raw.size());
    out.insert(out.end(), raw.begin(), raw.end());
  });
  uint64_t off = head.size() + 8ull * (uint64_t)nblocks;
  for (const std::vector<uint8_t>& b : block) { put64le(head, off); off += b.size(); }
  FILE* f = std::fopen(path.c_str(), "wb");
  if (!f) return fail(err, "cannot create " + path);
  bool ok = std::fwrite(head.data(), 1, head.size(), f) == head.size();
  for (const std::vector<uint8_t>& b : block) ok = ok && std::fwrite(b.data(), 1, b.size(), f) == b.size();
  ok = std::fclose(f) == 0 && ok;
  if (!ok) return fail(err, "cannot write all of " + path);
  return true;
}

inline bool save_exr(const std::string& path, const ExrFile& x, std::string* err = nullptr) {
  std::vector<Plane> planes;
  for (const ExrChannel& c : x.channels) {
    if (c.v.size() != (size_t)x.w * x.h) return detail::fail(err, "cannot write " + path + ": channel '" + c.name + "' has the wrong size");
    planes.push_back({c.name, c.v.data(), 1, c.type});
  }
  return save_exr(path, x.w, x.h, std::move(planes), x.compression, err);
}

// Writes an image as Y (one channel), R G B (three) or R G B A (four).
inline bool save_exr(const std::string& path, const Image& img, PixelType type = PixelType::Half,
                     Compression comp = Compression::Zip, std::string* err = nullptr) {
  if (img.empty()) return detail::fail(err, "cannot write " + path + ": the picture is empty");
  static const char* RGBA[4] = {"R", "G", "B", "A"};
  std::vector<Plane> planes;
  if (img.c < 3) planes.push_back({"Y", img.d.data(), img.c, type});
  else
    for (int k = 0; k < std::min(img.c, 4); ++k) planes.push_back({RGBA[k], img.d.data() + k, img.c, type});
  return save_exr(path, img.w, img.h, std::move(planes), comp, err);
}

inline bool decode_exr(const uint8_t* p, size_t n, ExrFile& out, std::string* err = nullptr) {
  using namespace detail;
  if (n < 8 || rd32le(p) != 0x01312f76u) return fail(err, "not an OpenEXR file (bad signature)");
  uint32_t version = rd32le(p + 4);
  if ((version & 0xff) != 2) return fail(err, strf("EXR version %u is not supported", version & 0xff));
  if (version & 0x200u) return fail(err, "tiled EXR is not supported (scanline files are)");
  if (version & 0x1800u) return fail(err, "deep and multi-part EXR are not supported (single-part scanline files are)");
  size_t pos = 8;
  auto cstr = [&](std::string& s) {
    s.clear();
    while (pos < n && p[pos] && s.size() < 256) s += (char)p[pos++];
    if (pos >= n || p[pos]) return false;
    ++pos;
    return true;
  };
  struct Chan { std::string name; int type; };
  std::vector<Chan> chans;
  int comp = -1, xmin = 0, ymin = 0, xmax = -1, ymax = -1;
  bool have_window = false, have_channels = false;
  for (;;) {
    std::string name, type;
    if (!cstr(name)) return fail(err, "EXR header is truncated or damaged");
    if (name.empty()) break;
    if (!cstr(type) || n - pos < 4) return fail(err, "EXR header is truncated in attribute '" + name + "'");
    size_t size = rd32le(p + pos);
    pos += 4;
    if (size > n - pos) return fail(err, "EXR header is truncated in attribute '" + name + "'");
    const uint8_t* a = p + pos;
    if (name == "channels") {
      size_t q = 0;
      have_channels = true;
      while (q < size && a[q]) {
        Chan c;
        while (q < size && a[q]) c.name += (char)a[q++];
        if (size - q < 17) return fail(err, "EXR channel list is damaged");
        ++q;
        c.type = (int)rd32le(a + q);
        uint32_t xs = rd32le(a + q + 8), ys = rd32le(a + q + 12);
        q += 16;
        if (c.type < 0 || c.type > 2) return fail(err, "EXR channel '" + c.name + "' has an unknown pixel type");
        if (xs != 1 || ys != 1) return fail(err, "EXR channel '" + c.name + "' is subsampled, which is not supported");
        chans.push_back(c);
      }
    } else if (name == "compression" && size >= 1) {
      comp = a[0];
    } else if (name == "dataWindow" && size >= 16) {
      xmin = (int)rd32le(a); ymin = (int)rd32le(a + 4); xmax = (int)rd32le(a + 8); ymax = (int)rd32le(a + 12);
      have_window = true;
    }
    pos += size;
  }
  if (!have_channels || chans.empty()) return fail(err, "EXR has no channels");
  if (!have_window) return fail(err, "EXR has no data window");
  if (comp != 0 && comp != 2 && comp != 3) {
    static const char* NAMES[10] = {"none", "RLE", "ZIPS", "ZIP", "PIZ", "PXR24", "B44", "B44A", "DWAA", "DWAB"};
    return fail(err, strf("EXR compression %s is not supported (uncompressed, ZIP and ZIPS are)",
                          comp >= 0 && comp < 10 ? NAMES[comp] : "of an unknown kind"));
  }
  long long w = (long long)xmax - xmin + 1, h = (long long)ymax - ymin + 1;
  if (!size_ok(w, h) || chans.size() > 1024) return fail(err, strf("EXR data window %lld x %lld is not usable", w, h));
  size_t line_bytes = 0;
  for (const Chan& c : chans) line_bytes += (size_t)w * (size_t)(c.type == 1 ? 2 : 4);
  int rows_per = comp == 3 ? 16 : 1;
  size_t nblocks = (size_t)((h + rows_per - 1) / rows_per);
  // Deflate cannot shrink data by more than about 1032 times, so a file far too small for its
  // stated size is refused before any memory is set aside for it.
  if (n - pos < 8 * nblocks || (line_bytes * (size_t)h) / 1040 > n)
    return fail(err, "EXR is truncated: the file is too small for the picture its header describes");
  out = ExrFile();
  out.w = (int)w; out.h = (int)h;
  out.compression = comp == 0 ? Compression::None : comp == 2 ? Compression::Zips : Compression::Zip;
  out.channels.resize(chans.size());
  for (size_t i = 0; i < chans.size(); ++i) {
    out.channels[i].name = chans[i].name;
    out.channels[i].type = (PixelType)chans[i].type;
    out.channels[i].v.assign((size_t)w * (size_t)h, 0.0f);
  }
  const uint8_t* table = p + pos;
  size_t data_start = pos + 8 * nblocks;
  std::vector<std::string> berr(nblocks);
  std::vector<int> row_of(nblocks, -1);
  parallel_for(0, (int)nblocks, [&](int bi, int) {
    std::string& e = berr[(size_t)bi];
    uint64_t off = rd64le(table + 8 * (size_t)bi);
    if (off < data_start || off > n - 8) { e = strf("EXR is truncated or damaged: scanline block %d lies outside the file", bi); return; }
    long long y = (int32_t)rd32le(p + off);
    size_t size = rd32le(p + off + 4);
    if (size > n - off - 8) { e = strf("EXR is truncated inside the scanline block at row %lld", y); return; }
    if (y < ymin || y > ymax || (y - ymin) % rows_per != 0) { e = strf("EXR is damaged: a scanline block claims row %lld", y); return; }
    int y0 = (int)(y - ymin), rows = (int)std::min<long long>(rows_per, h - y0);
    size_t expect = (size_t)rows * line_bytes;
    std::vector<uint8_t> raw;
    const uint8_t* src = p + off + 8;
    if (size > expect) { e = strf("EXR is damaged: the scanline block at row %lld is larger than its rows", y); return; }
    if (size < expect) {
      if (comp == 0) { e = strf("EXR is damaged: the scanline block at row %lld is too short", y); return; }
      std::vector<uint8_t> tmp;
      tmp.reserve(expect);
      std::string ze;
      if (!zlib_decompress(src, size, tmp, &ze, expect) || tmp.size() != expect) {
        e = strf("EXR scanline block at row %lld: %s", y, ze.empty() ? "it unpacks to the wrong size" : ze.c_str());
        return;
      }
      raw.resize(expect);
      exr_zip_unfilter(tmp, raw.data());
      src = raw.data();
    }
    for (int r = 0; r < rows; ++r)
      for (size_t ci = 0; ci < chans.size(); ++ci) {
        float* o = out.channels[ci].v.data() + (size_t)(y0 + r) * (size_t)w;
        if (chans[ci].type == 1) {
          for (long long x = 0; x < w; ++x, src += 2) o[x] = from_half(rd16le(src));
        } else if (chans[ci].type == 2) {
          for (long long x = 0; x < w; ++x, src += 4) o[x] = rdf32le(src);
        } else {
          for (long long x = 0; x < w; ++x, src += 4) o[x] = (float)rd32le(src);
        }
      }
    row_of[(size_t)bi] = y0;
  });
  std::vector<char> seen(nblocks, 0);
  for (size_t i = 0; i < nblocks; ++i) {
    if (!berr[i].empty()) return fail(err, berr[i]);
    seen[(size_t)(row_of[i] / rows_per)] = 1;
  }
  for (size_t i = 0; i < nblocks; ++i)
    if (!seen[i]) return fail(err, strf("EXR is damaged: rows from %d are missing", (int)i * rows_per));
  return true;
}

inline bool load_exr(const std::string& path, ExrFile& out, std::string* err = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_exr(bytes.data(), bytes.size(), out, &e)) return detail::fail(err, path + ": " + e);
  return true;
}

namespace detail {
// Picks the picture out of an EXR: R G B (A), or Y, or failing those the first channel.
inline bool exr_to_image(const ExrFile& x, Image& img, std::string* err) {
  if (x.find("R") && x.find("G") && x.find("B")) {
    if (x.find("A")) x.get({"R", "G", "B", "A"}, img);
    else x.get({"R", "G", "B"}, img);
    return true;
  }
  if (x.find("Y")) { x.get({"Y"}, img); return true; }
  if (x.channels.empty()) return fail(err, "EXR has no channels");
  x.get({x.channels[0].name}, img);
  return true;
}
}  // namespace detail

inline bool load_exr(const std::string& path, Image& img, std::string* err = nullptr) {
  ExrFile x;
  if (!load_exr(path, x, err)) return false;
  return detail::exr_to_image(x, img, err);
}

// A whole Frame in one file. Colour is R G B; albedo is albedo.R albedo.G albedo.B; the normal is
// N.X N.Y N.Z; depth is Z; the object id is id; motion is motion.X motion.Y. `type` sets the
// precision of colour, albedo, normal and motion. Depth and id are always 32-bit floats, because a
// half cannot hold a distance or count past 2048 exactly. Buffers that are empty are left out.
inline bool save_frame_exr(const std::string& path, const Frame& f, std::string* err = nullptr,
                           PixelType type = PixelType::Half, Compression comp = Compression::Zip) {
  if (f.color.empty() || f.color.c < 3) return detail::fail(err, "cannot write " + path + ": the frame has no colour");
  int w = f.color.w, h = f.color.h;
  std::vector<Plane> planes;
  auto add = [&](const Image& img, std::initializer_list<const char*> names, PixelType t) {
    if (img.empty() || img.w != w || img.h != h) return;
    int k = 0;
    for (const char* nm : names) {
      if (k < img.c) planes.push_back({nm, img.d.data() + k, img.c, t});
      ++k;
    }
  };
  add(f.color, {"R", "G", "B"}, type);
  add(f.albedo, {"albedo.R", "albedo.G", "albedo.B"}, type);
  add(f.normal, {"N.X", "N.Y", "N.Z"}, type);
  add(f.depth, {"Z"}, PixelType::Float);
  add(f.id, {"id"}, PixelType::Float);
  add(f.motion, {"motion.X", "motion.Y"}, type);
  return save_exr(path, w, h, std::move(planes), comp, err);
}

// Reads a file written by save_frame_exr. Buffers the file lacks keep the values Frame::alloc gives
// them; half_a and half_b are set to the colour.
inline bool load_frame_exr(const std::string& path, Frame& f, std::string* err = nullptr) {
  ExrFile x;
  if (!load_exr(path, x, err)) return false;
  if (!x.find("R") || !x.find("G") || !x.find("B")) return detail::fail(err, path + ": EXR has no R, G, B channels");
  f.alloc(x.w, x.h);
  x.get({"R", "G", "B"}, f.color);
  f.half_a = f.color;
  f.half_b = f.color;
  if (x.find("albedo.R")) x.get({"albedo.R", "albedo.G", "albedo.B"}, f.albedo);
  if (x.find("N.X")) x.get({"N.X", "N.Y", "N.Z"}, f.normal);
  if (x.find("Z")) x.get({"Z"}, f.depth, INF);
  if (x.find("id")) x.get({"id"}, f.id);
  if (x.find("motion.X")) x.get({"motion.X", "motion.Y"}, f.motion);
  return true;
}

// ---------------------------------------------------------------------------------------------
// Radiance HDR (RGBE)
// ---------------------------------------------------------------------------------------------
// Shared-exponent pixels: 8 bits each for red, green and blue and one exponent for all three.
// The largest channel keeps about 1 part in 256; the others share its exponent.
inline void to_rgbe(Vec3 c, uint8_t out[4]) {
  float r = c.x > 0 && std::isfinite(c.x) ? c.x : 0, g = c.y > 0 && std::isfinite(c.y) ? c.y : 0, b = c.z > 0 && std::isfinite(c.z) ? c.z : 0;
  float v = std::max(r, std::max(g, b));
  if (v < 1e-32f) { out[0] = out[1] = out[2] = out[3] = 0; return; }
  int e;
  float m = std::frexp(v, &e);
  // Rounding can push the largest channel to 256; move to the next exponent when it does.
  if ((int)(m * 256.0f + 0.5f) > 255) { m *= 0.5f; ++e; }
  float s = std::ldexp(1.0f, 8 - e);
  out[0] = (uint8_t)std::min(255, (int)(r * s + 0.5f));
  out[1] = (uint8_t)std::min(255, (int)(g * s + 0.5f));
  out[2] = (uint8_t)std::min(255, (int)(b * s + 0.5f));
  out[3] = (uint8_t)clampi(e + 128, 0, 255);
  (void)m;
}
inline Vec3 from_rgbe(const uint8_t p[4]) {
  if (p[3] == 0) return Vec3(0);
  float f = std::ldexp(1.0f, (int)p[3] - 136);
  return Vec3(p[0] * f, p[1] * f, p[2] * f);
}

inline bool save_hdr(const std::string& path, const Image& img, std::string* err = nullptr) {
  using namespace detail;
  if (img.empty() || img.w <= 0 || img.h <= 0) return fail(err, "cannot write " + path + ": the picture is empty");
  std::vector<uint8_t> out;
  put_str(out, strf("#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y %d +X %d\n", img.h, img.w));
  int w = img.w;
  std::vector<uint8_t> row((size_t)w * 4), comp((size_t)w);
  for (int y = 0; y < img.h; ++y) {
    for (int x = 0; x < w; ++x) {
      const float* s = img.px(x, y);
      to_rgbe(img.c >= 3 ? Vec3(s[0], s[1], s[2]) : Vec3(s[0]), &row[(size_t)x * 4]);
    }
    if (w < 8 || w > 32767) {  // too narrow or too wide for run-length coding: flat pixels
      out.insert(out.end(), row.begin(), row.end());
      continue;
    }
    out.push_back(2); out.push_back(2); out.push_back((uint8_t)(w >> 8)); out.push_back((uint8_t)(w & 255));
    for (int k = 0; k < 4; ++k) {
      for (int x = 0; x < w; ++x) comp[(size_t)x] = row[(size_t)x * 4 + (size_t)k];
      int x = 0;
      while (x < w) {
        // Find the next run of four or more equal bytes; everything before it goes out as it is.
        int rs = x, rl = 0;
        while (rs < w) {
          rl = 1;
          while (rs + rl < w && rl < 127 && comp[(size_t)(rs + rl)] == comp[(size_t)rs]) ++rl;
          if (rl >= 4) break;
          rs += rl;
        }
        while (x < rs) {
          int k2 = std::min(128, rs - x);
          out.push_back((uint8_t)k2);
          out.insert(out.end(), comp.begin() + x, comp.begin() + x + k2);
          x += k2;
        }
        if (rs < w) {
          out.push_back((uint8_t)(128 + rl));
          out.push_back(comp[(size_t)rs]);
          x += rl;
        }
      }
    }
  }
  return write_file(path, out, err);
}

inline bool decode_hdr(const uint8_t* p, size_t n, Image& img, std::string* err = nullptr) {
  using namespace detail;
  if (n < 2 || p[0] != '#' || p[1] != '?') return fail(err, "not a Radiance HDR file (it does not start with #?)");
  size_t pos = 0;
  auto line = [&](std::string& s) {
    s.clear();
    if (pos >= n) return false;
    while (pos < n && p[pos] != '\n') {
      if (s.size() < 4096) s += (char)p[pos];
      ++pos;
    }
    if (pos >= n) return false;
    ++pos;
    if (!s.empty() && s.back() == '\r') s.pop_back();
    return true;
  };
  std::string s;
  bool xyz = false, have_format = false;
  float exposure = 1;
  for (;;) {
    if (!line(s)) return fail(err, "HDR header is truncated");
    if (s.empty()) break;
    if (s.compare(0, 7, "FORMAT=") == 0) {
      have_format = true;
      if (s == "FORMAT=32-bit_rle_xyze") xyz = true;
      else if (s != "FORMAT=32-bit_rle_rgbe") return fail(err, "HDR format '" + s.substr(7) + "' is not supported");
    } else if (s.compare(0, 9, "EXPOSURE=") == 0) {
      float e = (float)std::atof(s.c_str() + 9);
      if (e > 0 && std::isfinite(e)) exposure *= e;
    }
  }
  (void)have_format;
  if (!line(s)) return fail(err, "HDR is truncated: no resolution line");
  char a1 = 0, s1 = 0, a2 = 0, s2 = 0;
  long n1 = 0, n2 = 0;
  if (std::sscanf(s.c_str(), "%c%c %ld %c%c %ld", &s1, &a1, &n1, &s2, &a2, &n2) != 6 || (s1 != '-' && s1 != '+') || (s2 != '-' && s2 != '+'))
    return fail(err, "HDR resolution line is not understood: '" + s + "'");
  if (a1 != 'Y' || a2 != 'X') return fail(err, "HDR with rotated axes ('" + s + "') is not supported");
  if (!size_ok(n2, n1)) return fail(err, strf("HDR size %ld x %ld is not usable", n2, n1));
  int w = (int)n2, h = (int)n1;
  if ((size_t)h > n - pos) return fail(err, "HDR is truncated: the file is too small for the picture its header describes");
  img.resize(w, h, 3);
  std::vector<uint8_t> row((size_t)w * 4);
  for (int j = 0; j < h; ++j) {
    if (n - pos < 4) return fail(err, strf("HDR is truncated at row %d of %d", j, h));
    if (p[pos] == 2 && p[pos + 1] == 2 && !(p[pos + 2] & 0x80) && w >= 8 && w <= 32767) {
      if (((p[pos + 2] << 8) | p[pos + 3]) != w) return fail(err, strf("HDR is damaged: row %d has the wrong length", j));
      pos += 4;
      for (int k = 0; k < 4; ++k) {
        int x = 0;
        while (x < w) {
          if (n - pos < 2) return fail(err, strf("HDR is truncated at row %d of %d", j, h));
          int c = p[pos++];
          if (c > 128) {
            c -= 128;
            if (x + c > w) return fail(err, strf("HDR is damaged: a run overflows row %d", j));
            uint8_t v = p[pos++];
            while (c-- > 0) row[(size_t)(x++) * 4 + (size_t)k] = v;
          } else {
            if (c == 0 || x + c > w) return fail(err, strf("HDR is damaged: a run overflows row %d", j));
            if (n - pos < (size_t)c) return fail(err, strf("HDR is truncated at row %d of %d", j, h));
            while (c-- > 0) row[(size_t)(x++) * 4 + (size_t)k] = p[pos++];
          }
        }
      }
    } else {
      // Flat pixels, with the old run marker: (1, 1, 1, count) repeats the pixel before it.
      int x = 0, shift = 0;
      while (x < w) {
        if (n - pos < 4) return fail(err, strf("HDR is truncated at row %d of %d", j, h));
        const uint8_t* q = p + pos;
        pos += 4;
        if (q[0] == 1 && q[1] == 1 && q[2] == 1 && x > 0 && shift <= 16) {
          long count = (long)q[3] << shift;
          if (x + count > w) return fail(err, strf("HDR is damaged: a run overflows row %d", j));
          for (long i = 0; i < count; ++i, ++x) std::memcpy(&row[(size_t)x * 4], &row[(size_t)(x - 1) * 4], 4);
          shift += 8;
        } else {
          std::memcpy(&row[(size_t)x * 4], q, 4);
          ++x;
          shift = 0;
        }
      }
    }
    int y = s1 == '-' ? j : h - 1 - j;
    for (int i = 0; i < w; ++i) {
      Vec3 c = from_rgbe(&row[(size_t)i * 4]) / exposure;
      if (xyz) c = Vec3(3.2406f * c.x - 1.5372f * c.y - 0.4986f * c.z, -0.9689f * c.x + 1.8758f * c.y + 0.0415f * c.z,
                        0.0557f * c.x - 0.2040f * c.y + 1.0570f * c.z);
      img.set(s2 == '+' ? i : w - 1 - i, y, c);
    }
  }
  return true;
}
inline bool load_hdr(const std::string& path, Image& img, std::string* err = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_hdr(bytes.data(), bytes.size(), img, &e)) return detail::fail(err, path + ": " + e);
  return true;
}

// ---------------------------------------------------------------------------------------------
// PFM and PPM
// ---------------------------------------------------------------------------------------------
// Float image without loss, little-endian. One channel is written as Pf; anything else as PF with
// the first three channels (a missing third is zero).
inline bool save_pfm(const std::string& path, const Image& img, std::string* err = nullptr) {
  using namespace detail;
  if (img.empty() || img.w <= 0 || img.h <= 0) return fail(err, "cannot write " + path + ": the picture is empty");
  int ch = img.c == 1 ? 1 : 3;
  std::vector<uint8_t> out;
  out.reserve((size_t)img.w * img.h * ch * 4 + 32);
  put_str(out, strf("%s\n%d %d\n-1.0\n", ch == 3 ? "PF" : "Pf", img.w, img.h));
  for (int y = img.h - 1; y >= 0; --y)  // the bottom row comes first
    for (int x = 0; x < img.w; ++x)
      for (int k = 0; k < ch; ++k) putf32le(out, k < img.c ? img.at(x, y, k) : 0.0f);
  return write_file(path, out, err);
}

namespace detail {
// Reads the next whitespace-separated token of a PNM or PFM header, skipping # comments.
inline bool pnm_token(const uint8_t* p, size_t n, size_t& pos, std::string& tok) {
  tok.clear();
  for (;;) {
    while (pos < n && std::isspace(p[pos])) ++pos;
    if (pos < n && p[pos] == '#') {
      while (pos < n && p[pos] != '\n') ++pos;
      continue;
    }
    break;
  }
  while (pos < n && !std::isspace(p[pos]) && tok.size() < 32) tok += (char)p[pos++];
  return !tok.empty();
}
}  // namespace detail

inline bool decode_pfm(const uint8_t* p, size_t n, Image& img, std::string* err = nullptr) {
  using namespace detail;
  if (n < 3 || p[0] != 'P' || (p[1] != 'F' && p[1] != 'f')) return fail(err, "not a PFM file (it does not start with PF or Pf)");
  int ch = p[1] == 'F' ? 3 : 1;
  size_t pos = 2;
  std::string tw, th, ts;
  if (!pnm_token(p, n, pos, tw) || !pnm_token(p, n, pos, th) || !pnm_token(p, n, pos, ts)) return fail(err, "PFM header is truncated");
  long w = std::atol(tw.c_str()), h = std::atol(th.c_str());
  double scale = std::atof(ts.c_str());
  if (!size_ok(w, h)) return fail(err, "PFM size '" + tw + " x " + th + "' is not usable");
  if (scale == 0 || !std::isfinite(scale)) return fail(err, "PFM scale '" + ts + "' is not a number");
  if (pos >= n) return fail(err, "PFM is truncated: no pixel data");
  ++pos;  // the single whitespace byte that ends the header
  size_t need = (size_t)w * (size_t)h * (size_t)ch * 4;
  if (n - pos < need) return fail(err, strf("PFM is truncated: it holds %zu of %zu bytes of pixels", n - pos, need));
  img.resize((int)w, (int)h, ch);
  bool little = scale < 0;
  const uint8_t* s = p + pos;
  for (long y = h - 1; y >= 0; --y) {
    float* o = img.px(0, (int)y);
    for (long i = 0; i < w * ch; ++i, s += 4) o[i] = little ? rdf32le(s) : rdf32be(s);
  }
  return true;
}
inline bool load_pfm(const std::string& path, Image& img, std::string* err = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_pfm(bytes.data(), bytes.size(), img, &e)) return detail::fail(err, path + ": " + e);
  return true;
}

// PGM and PPM, text (P2, P3) and binary (P5, P6), 8 or 16 bits. Values come back as 0..1, as stored.
inline bool decode_pnm(const uint8_t* p, size_t n, Image& img, std::string* err = nullptr, ImageInfo* info = nullptr) {
  using namespace detail;
  if (n < 3 || p[0] != 'P' || (p[1] != '2' && p[1] != '3' && p[1] != '5' && p[1] != '6'))
    return fail(err, "not a PGM or PPM file (P2, P3, P5 and P6 are read)");
  int kind = p[1] - '0', ch = (kind == 3 || kind == 6) ? 3 : 1;
  size_t pos = 2;
  std::string tw, th, tm;
  if (!pnm_token(p, n, pos, tw) || !pnm_token(p, n, pos, th) || !pnm_token(p, n, pos, tm)) return fail(err, "PPM header is truncated");
  long w = std::atol(tw.c_str()), h = std::atol(th.c_str()), maxv = std::atol(tm.c_str());
  if (!size_ok(w, h)) return fail(err, "PPM size '" + tw + " x " + th + "' is not usable");
  if (maxv < 1 || maxv > 65535) return fail(err, "PPM maximum value '" + tm + "' is out of range");
  size_t count = (size_t)w * (size_t)h * (size_t)ch;
  float inv = 1.0f / (float)maxv;
  if (kind >= 5) {
    if (pos >= n) return fail(err, "PPM is truncated: no pixel data");
    ++pos;
    size_t bps = maxv > 255 ? 2 : 1;
    if (n - pos < count * bps) return fail(err, strf("PPM is truncated: it holds %zu of %zu bytes of pixels", n - pos, count * bps));
    img.resize((int)w, (int)h, ch);
    const uint8_t* s = p + pos;
    if (bps == 1) for (size_t i = 0; i < count; ++i) img.d[i] = (float)s[i] * inv;
    else for (size_t i = 0; i < count; ++i) img.d[i] = (float)rd16be(s + 2 * i) * inv;
  } else {
    if (count > n) return fail(err, "PPM is truncated: fewer numbers than pixels");
    img.resize((int)w, (int)h, ch);
    std::string tok;
    for (size_t i = 0; i < count; ++i) {
      if (!pnm_token(p, n, pos, tok)) return fail(err, strf("PPM is truncated: it holds %zu of %zu numbers", i, count));
      img.d[i] = (float)clampi(std::atoi(tok.c_str()), 0, (int)maxv) * inv;
    }
  }
  if (info) {
    info->format = "pnm"; info->w = (int)w; info->h = (int)h; info->channels = ch;
    info->bits = maxv > 255 ? 16 : 8; info->maxval = (int)maxv; info->encoded = true;
  }
  return true;
}
inline bool load_pnm(const std::string& path, Image& img, std::string* err = nullptr, ImageInfo* info = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_pnm(bytes.data(), bytes.size(), img, &e, info)) return detail::fail(err, path + ": " + e);
  return true;
}

// ---------------------------------------------------------------------------------------------
// PNG
// ---------------------------------------------------------------------------------------------
namespace detail {
inline int paeth(int a, int b, int c) {
  int p = a + b - c, pa = std::abs(p - a), pb = std::abs(p - b), pc = std::abs(p - c);
  return pa <= pb && pa <= pc ? a : (pb <= pc ? b : c);
}
inline void png_chunk(std::vector<uint8_t>& out, const char* tag, const std::vector<uint8_t>& data) {
  put32be(out, (uint32_t)data.size());
  size_t start = out.size();
  out.insert(out.end(), tag, tag + 4);
  out.insert(out.end(), data.begin(), data.end());
  put32be(out, crc32(&out[start], out.size() - start));
}
}  // namespace detail

// Writes an 8- or 16-bit PNG, compressed. One channel is grey, two are grey and alpha, three are
// RGB, four are RGBA. encode=true applies the sRGB curve to the colour channels of scene-linear
// data and marks the file sRGB; encode=false stores the values as they are and marks the file as
// linear (gamma 1.0), which load_image honours. Alpha is never curved.
inline bool save_png(const std::string& path, const Image& img, int bits = 16, bool encode = true,
                     std::string* err = nullptr, int level = 6) {
  using namespace detail;
  if (img.empty() || img.w <= 0 || img.h <= 0) return fail(err, "cannot write " + path + ": the picture is empty");
  if (bits != 8 && bits != 16) return fail(err, "cannot write " + path + ": PNG is written with 8 or 16 bits");
  int c = std::min(img.c, 4), bps = bits / 8, bpp = c * bps;
  size_t rowbytes = (size_t)img.w * (size_t)bpp;
  std::vector<uint8_t> raw;
  raw.reserve((size_t)img.h * (rowbytes + 1));
  std::vector<uint8_t> cur(rowbytes), prev(rowbytes, 0), cand(rowbytes), best(rowbytes);
  for (int y = 0; y < img.h; ++y) {
    uint8_t* o = cur.data();
    for (int x = 0; x < img.w; ++x) {
      const float* s = img.px(x, y);
      for (int k = 0; k < c; ++k) {
        float v = s[k];
        if (!(v == v)) v = 0;
        bool alpha = (c == 2 && k == 1) || (c == 4 && k == 3);
        v = encode && !alpha ? srgb_encode(v) : saturate(v);
        if (bits == 16) {
          uint32_t q = (uint32_t)(v * 65535.0f + 0.5f);
          *o++ = (uint8_t)(q >> 8);
          *o++ = (uint8_t)q;
        } else {
          *o++ = (uint8_t)(v * 255.0f + 0.5f);
        }
      }
    }
    // Try the five row filters and keep the one whose output is smallest in size, which is the
    // usual guess at what will compress best.
    long best_cost = -1;
    int best_ft = 0;
    for (int ft = 0; ft < 5; ++ft) {
      long cost = 0;
      for (size_t i = 0; i < rowbytes; ++i) {
        int a = i >= (size_t)bpp ? cur[i - (size_t)bpp] : 0, b = prev[i], cc = i >= (size_t)bpp ? prev[i - (size_t)bpp] : 0;
        int pred = ft == 0 ? 0 : ft == 1 ? a : ft == 2 ? b : ft == 3 ? (a + b) >> 1 : paeth(a, b, cc);
        uint8_t v = (uint8_t)(cur[i] - pred);
        cand[i] = v;
        cost += v < 128 ? v : 256 - v;
      }
      if (best_cost < 0 || cost < best_cost) { best_cost = cost; best_ft = ft; best.swap(cand); }
    }
    raw.push_back((uint8_t)best_ft);
    raw.insert(raw.end(), best.begin(), best.end());
    prev.swap(cur);
  }
  std::vector<uint8_t> out = {0x89, 'P', 'N', 'G', 0x0d, 0x0a, 0x1a, 0x0a};
  std::vector<uint8_t> ihdr;
  put32be(ihdr, (uint32_t)img.w);
  put32be(ihdr, (uint32_t)img.h);
  ihdr.push_back((uint8_t)bits);
  ihdr.push_back((uint8_t)(c == 1 ? 0 : c == 2 ? 4 : c == 3 ? 2 : 6));
  ihdr.push_back(0); ihdr.push_back(0); ihdr.push_back(0);
  png_chunk(out, "IHDR", ihdr);
  if (encode) png_chunk(out, "sRGB", {0});
  else { std::vector<uint8_t> g; put32be(g, 100000); png_chunk(out, "gAMA", g); }
  png_chunk(out, "IDAT", zlib_compress(raw.data(), raw.size(), level));
  png_chunk(out, "IEND", {});
  return write_file(path, out, err);
}
inline bool save_png16(const std::string& path, const Image& img, bool encode = true, std::string* err = nullptr) {
  return save_png(path, img, 16, encode, err);
}

// Decodes a PNG: 1 to 16 bits, grey, grey with alpha, RGB, RGBA and palette, plain or interlaced.
// Values come back as 0..1 exactly as stored (no sRGB conversion); see load_image for that.
inline bool decode_png(const uint8_t* p, size_t n, Image& img, std::string* err = nullptr, ImageInfo* info = nullptr) {
  using namespace detail;
  static const uint8_t SIG[8] = {0x89, 'P', 'N', 'G', 0x0d, 0x0a, 0x1a, 0x0a};
  if (n < 8 || std::memcmp(p, SIG, 8) != 0) return fail(err, "not a PNG file (bad signature)");
  size_t pos = 8;
  long long w = 0, h = 0;
  int depth = 0, ctype = 0, interlace = 0;
  bool have_ihdr = false, done = false, gamma_one = false, srgb_chunk = false;
  std::vector<uint8_t> idat, plte, trns;
  while (!done) {
    if (n - pos < 12) return fail(err, have_ihdr ? "PNG is truncated: it ends before the IEND chunk" : "PNG is truncated: it has no IHDR chunk");
    size_t len = rd32be(p + pos);
    const uint8_t* tag = p + pos + 4;
    std::string name;
    for (int i = 0; i < 4; ++i) name += std::isalpha(tag[i]) ? (char)tag[i] : '?';
    if (len > n - pos - 12) return fail(err, "PNG is truncated inside the " + name + " chunk");
    const uint8_t* data = tag + 4;
    if (crc32(tag, len + 4) != rd32be(data + len)) return fail(err, "PNG is damaged: the " + name + " chunk fails its checksum");
    if (!have_ihdr && name != "IHDR") return fail(err, "PNG is damaged: the first chunk is " + name + ", not IHDR");
    if (name == "IHDR") {
      if (len != 13) return fail(err, "PNG is damaged: IHDR has the wrong length");
      w = rd32be(data); h = rd32be(data + 4);
      depth = data[8]; ctype = data[9]; interlace = data[12];
      if (data[10] != 0 || data[11] != 0) return fail(err, "PNG uses an unknown compression or filter method");
      have_ihdr = true;
    } else if (name == "PLTE") plte.assign(data, data + len);
    else if (name == "tRNS") trns.assign(data, data + len);
    else if (name == "IDAT") idat.insert(idat.end(), data, data + len);
    else if (name == "gAMA" && len == 4) gamma_one = rd32be(data) == 100000;
    else if (name == "sRGB") srgb_chunk = true;
    else if (name == "IEND") done = true;
    pos += 12 + len;
  }
  if (!size_ok(w, h)) return fail(err, strf("PNG size %lld x %lld is not usable", w, h));
  bool depth_ok = ctype == 0 ? (depth == 1 || depth == 2 || depth == 4 || depth == 8 || depth == 16)
                : ctype == 3 ? (depth == 1 || depth == 2 || depth == 4 || depth == 8)
                : (ctype == 2 || ctype == 4 || ctype == 6) ? (depth == 8 || depth == 16) : false;
  if (!depth_ok) return fail(err, strf("PNG is damaged: colour type %d with %d bits is not a valid combination", ctype, depth));
  if (interlace > 1) return fail(err, "PNG uses an unknown interlace method");
  if (idat.empty()) return fail(err, "PNG has no pixel data (no IDAT chunk)");
  if (ctype == 3 && (plte.empty() || plte.size() % 3 != 0 || plte.size() > 768)) return fail(err, "PNG is damaged: palette image with a missing or malformed PLTE chunk");
  int in_c = ctype == 0 ? 1 : ctype == 2 ? 3 : ctype == 3 ? 1 : ctype == 4 ? 2 : 4;
  int pixel_bits = in_c * depth;
  size_t bpp = (size_t)std::max(1, pixel_bits / 8);
  // An interlaced file holds seven smaller pictures (Adam7), each filtered on its own.
  static const int PX0[7] = {0, 4, 0, 2, 0, 1, 0}, PY0[7] = {0, 0, 4, 0, 2, 0, 1}, PDX[7] = {8, 8, 4, 4, 2, 2, 1}, PDY[7] = {8, 8, 8, 4, 4, 2, 2};
  int passes = interlace ? 7 : 1;
  size_t expect = 0;
  for (int k = 0; k < passes; ++k) {
    long long pw = interlace ? (w - PX0[k] + PDX[k] - 1) / PDX[k] : w, ph = interlace ? (h - PY0[k] + PDY[k] - 1) / PDY[k] : h;
    if (pw > 0 && ph > 0) expect += (size_t)ph * (1 + ((size_t)pw * (size_t)pixel_bits + 7) / 8);
  }
  std::vector<uint8_t> raw;
  raw.reserve(expect);
  std::string ze;
  if (!zlib_decompress(idat.data(), idat.size(), raw, &ze, expect)) return fail(err, "PNG pixel data: " + ze);
  if (raw.size() < expect) return fail(err, strf("PNG pixel data ends early: %zu of %zu bytes", raw.size(), expect));
  int out_c = ctype == 0 ? 1 : ctype == 4 ? 2 : ctype == 2 ? 3 : ctype == 6 ? 4 : (trns.empty() ? 3 : 4);
  img.resize((int)w, (int)h, out_c);
  float inv = 1.0f / (float)((1 << depth) - 1);
  size_t at = 0;
  for (int k = 0; k < passes; ++k) {
    long long pw = interlace ? (w - PX0[k] + PDX[k] - 1) / PDX[k] : w, ph = interlace ? (h - PY0[k] + PDY[k] - 1) / PDY[k] : h;
    if (pw <= 0 || ph <= 0) continue;
    size_t rowbytes = ((size_t)pw * (size_t)pixel_bits + 7) / 8;
    int x0 = interlace ? PX0[k] : 0, y0 = interlace ? PY0[k] : 0, dx = interlace ? PDX[k] : 1, dy = interlace ? PDY[k] : 1;
    for (long long y = 0; y < ph; ++y) {
      uint8_t* row = raw.data() + at;
      at += rowbytes + 1;
      int ft = row[0];
      uint8_t* cur = row + 1;
      const uint8_t* up = y > 0 ? cur - (rowbytes + 1) : nullptr;
      switch (ft) {
        case 0: break;
        case 1: for (size_t i = bpp; i < rowbytes; ++i) cur[i] = (uint8_t)(cur[i] + cur[i - bpp]); break;
        case 2: if (up) for (size_t i = 0; i < rowbytes; ++i) cur[i] = (uint8_t)(cur[i] + up[i]); break;
        case 3:
          for (size_t i = 0; i < rowbytes; ++i) {
            int a = i >= bpp ? cur[i - bpp] : 0, b = up ? up[i] : 0;
            cur[i] = (uint8_t)(cur[i] + ((a + b) >> 1));
          }
          break;
        case 4:
          for (size_t i = 0; i < rowbytes; ++i) {
            int a = i >= bpp ? cur[i - bpp] : 0, b = up ? up[i] : 0, c = (up && i >= bpp) ? up[i - bpp] : 0;
            cur[i] = (uint8_t)(cur[i] + paeth(a, b, c));
          }
          break;
        default: return fail(err, strf("PNG is damaged: row %lld uses unknown filter %d", y, ft));
      }
      int oy = y0 + (int)y * dy;
      for (long long x = 0; x < pw; ++x) {
        float* o = img.px(x0 + (int)x * dx, oy);
        if (ctype == 3 || depth < 8) {
          size_t bit = (size_t)x * (size_t)depth;
          int v = (cur[bit >> 3] >> (8 - depth - (int)(bit & 7))) & ((1 << depth) - 1);
          if (ctype == 3) {
            bool in = (size_t)v * 3 + 2 < plte.size();
            for (int q = 0; q < 3; ++q) o[q] = in ? (float)plte[(size_t)v * 3 + (size_t)q] * (1.0f / 255.0f) : 0.0f;
            if (out_c == 4) o[3] = (size_t)v < trns.size() ? (float)trns[(size_t)v] * (1.0f / 255.0f) : 1.0f;
          } else {
            o[0] = (float)v * inv;
          }
        } else if (depth == 8) {
          const uint8_t* s = cur + (size_t)x * (size_t)in_c;
          for (int q = 0; q < in_c; ++q) o[q] = (float)s[q] * (1.0f / 255.0f);
        } else {
          const uint8_t* s = cur + (size_t)x * (size_t)in_c * 2;
          for (int q = 0; q < in_c; ++q) o[q] = (float)rd16be(s + 2 * q) * (1.0f / 65535.0f);
        }
      }
    }
  }
  if (info) {
    info->format = "png"; info->w = (int)w; info->h = (int)h; info->channels = out_c;
    info->bits = depth; info->maxval = ctype == 3 ? 255 : (1 << depth) - 1;
    info->encoded = !(gamma_one && !srgb_chunk);
  }
  return true;
}
inline bool load_png(const std::string& path, Image& img, std::string* err = nullptr, ImageInfo* info = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_png(bytes.data(), bytes.size(), img, &e, info)) return detail::fail(err, path + ": " + e);
  return true;
}

// ---------------------------------------------------------------------------------------------
// Any other format, through the ffmpeg program
// ---------------------------------------------------------------------------------------------
// Runs a command and collects everything it prints.
inline bool read_pipe(const std::string& cmd, std::vector<uint8_t>& out) {
  out.clear();
  FILE* f = LK_IO_POPEN(cmd.c_str(), "r");
  if (!f) return false;
  std::vector<uint8_t> buf(1 << 16);
  size_t n;
  while ((n = std::fread(buf.data(), 1, buf.size(), f)) > 0) out.insert(out.end(), buf.begin(), buf.begin() + (long)n);
  return LK_IO_PCLOSE(f) == 0;
}
inline bool have_ffmpeg() {
  static const bool ok = std::system("ffmpeg -version > /dev/null 2>&1") == 0;
  return ok;
}
// Newer EXR decoders can emit half channels. Automatic conversion to float32
// via a scaler can clamp to [0,1]. Read native channels and widen them here.
inline bool load_external_exr(const std::string& path, Image& img, std::string* err, ImageInfo* info) {
  using namespace detail;
  std::vector<uint8_t> data;
  if (!read_pipe("ffprobe -v error -select_streams v:0 -show_entries stream=width,height,pix_fmt "
                 "-of csv=p=0 -i " + shq(path) + " 2>/dev/null", data))
    return fail(err, path + ": ffprobe is needed to verify the native EXR format");
  int w = 0, h = 0;
  char format[32] = {};
  std::string description(data.begin(), data.end());
  if (std::sscanf(description.c_str(), "%8d,%8d,%31[a-z0-9]", &w, &h, format) != 3 || !size_ok(w, h))
    return fail(err, path + ": unusable EXR dimensions or pixel format");
  const std::string fmt(format);
  const bool grey = fmt == "grayf16le" || fmt == "grayf32le";
  const bool alpha = fmt == "gbrapf16le" || fmt == "gbrapf32le";
  if (!grey && !alpha && fmt != "gbrpf16le" && fmt != "gbrpf32le")
    return fail(err, path + ": unsupported native EXR pixel format " + fmt);
  const size_t bytes = fmt.find("16le") != std::string::npos ? 2 : 4;
  const size_t pixels = (size_t)w * h;
  // '+' prohibits an implicit format conversion, including after a decoder change.
  if (!read_pipe("ffmpeg -v error -nostdin -noautorotate -i " + shq(path) +
                 " -map 0:v:0 -frames:v 1 -f rawvideo -pix_fmt +" + fmt + " - 2>/dev/null", data)
      || data.size() != pixels * bytes * (grey ? 1 : alpha ? 4 : 3))
    return fail(err, path + ": unexpected native EXR output");
  Image out(w, h, 3);
  for (size_t i = 0; i < pixels; ++i) {
    for (size_t c = 0; c < 3; ++c) {
      const size_t plane = grey ? 0 : (c + 2) % 3;  // planar GBR(A) to RGB
      const uint8_t* p = data.data() + bytes * (plane * pixels + i);
      out.d[3 * i + c] = bytes == 2 ? from_half(rd16le(p)) : rdf32le(p);
    }
  }
  img = std::move(out);
  if (info) {
    info->format = "ffmpeg"; info->w = w; info->h = h; info->channels = 3;
    info->bits = (int)bytes * 8; info->maxval = 0; info->encoded = false;
  }
  return true;
}
// Decodes the first picture of any file ffmpeg understands (JPEG, TIFF, WebP, a video, ...).
// as_float=false asks for 16-bit RGB, which suits display-encoded pictures; as_float=true asks for
// 32-bit float RGB, which keeps values above 1 from formats such as EXR.
inline bool load_with_ffmpeg(const std::string& path, Image& img, std::string* err = nullptr, bool as_float = false,
                             ImageInfo* info = nullptr) {
  using namespace detail;
  FILE* probe = std::fopen(path.c_str(), "rb");
  if (!probe) return fail(err, "cannot open " + path);
  uint8_t signature[4];
  bool exr = as_float && std::fread(signature, 1, 4, probe) == 4 && rd32le(signature) == 0x01312f76u;
  std::fclose(probe);
  if (!have_ffmpeg()) return fail(err, path + ": not a format this kit reads itself, and ffmpeg is not installed to decode it");
  if (exr) return load_external_exr(path, img, err, info);
  std::string cmd = "ffmpeg -v error -nostdin -i " + shq(path) + " -frames:v 1 -f image2pipe " +
                    (as_float ? "-c:v pfm -pix_fmt gbrpf32le" : "-c:v ppm -pix_fmt rgb48be") + " - 2>/dev/null";
  std::vector<uint8_t> bytes;
  bool ran = read_pipe(cmd, bytes);
  if (!ran || bytes.empty()) return fail(err, path + ": ffmpeg could not decode it as a picture");
  std::string e;
  bool ok = as_float ? decode_pfm(bytes.data(), bytes.size(), img, &e) : decode_pnm(bytes.data(), bytes.size(), img, &e, info);
  if (!ok) return fail(err, path + ": ffmpeg's output was not understood (" + e + ")");
  if (info) {
    info->format = "ffmpeg"; info->w = img.w; info->h = img.h; info->channels = img.c;
    if (as_float) { info->bits = 32; info->maxval = 0; info->encoded = false; }
  }
  return true;
}

// ---------------------------------------------------------------------------------------------
// load_image: one call for any picture
// ---------------------------------------------------------------------------------------------
enum class Transfer {
  Auto,    // integer formats are taken as sRGB-encoded and converted to linear; float formats are left alone
  Srgb,    // always convert from the sRGB curve to linear
  Linear,  // never convert: the stored numbers are the answer (data such as heights, masks, normal maps)
};
struct LoadOptions {
  Transfer transfer = Transfer::Auto;
  int channels = 3;      // 3: RGB (grey is repeated, alpha dropped). 4: RGBA. 1: luminance. 0: as the file has it.
  bool ffmpeg = true;    // allow the ffmpeg fallback for formats this file does not read itself
};

namespace detail {
// Converts the colour channels of a 0..1 image from the sRGB curve to linear light.
inline void srgb_to_linear(Image& img, int maxval) {
  int alpha = img.c == 2 ? 1 : img.c == 4 ? 3 : -1;
  if (maxval > 0 && 65535 % maxval == 0) {
    // Every stored value is a multiple of 1/65535, so a table gives the exact answer quickly.
    std::vector<float> lut(65536);
    int step = 65535 / maxval;
    for (int i = 0; i <= maxval; ++i) lut[(size_t)(i * step)] = srgb_decode((float)i / (float)maxval);
    parallel_for(0, img.h, [&](int y, int) {
      float* o = img.px(0, y);
      for (int i = 0; i < img.w * img.c; ++i)
        if (i % img.c != alpha) o[i] = lut[(size_t)clampi((int)(o[i] * 65535.0f + 0.5f), 0, 65535)];
    }, 16);
    return;
  }
  parallel_for(0, img.h, [&](int y, int) {
    float* o = img.px(0, y);
    for (int i = 0; i < img.w * img.c; ++i)
      if (i % img.c != alpha) o[i] = srgb_decode(o[i]);
  }, 16);
}
inline Image with_channels(const Image& src, int want) {
  if (want <= 0 || want == src.c || src.empty()) return src;
  Image out(src.w, src.h, want);
  bool src_alpha = src.c == 2 || src.c == 4;
  int src_colour = src.c >= 3 ? 3 : 1;
  for (size_t i = 0, npx = (size_t)src.w * src.h; i < npx; ++i) {
    const float* s = &src.d[i * (size_t)src.c];
    float* o = &out.d[i * (size_t)want];
    Vec3 rgb = src_colour == 3 ? Vec3(s[0], s[1], s[2]) : Vec3(s[0]);
    float a = src_alpha ? s[src.c - 1] : 1.0f;
    if (want == 1) o[0] = src_colour == 3 ? luminance(rgb) : s[0];
    else if (want == 2) { o[0] = src_colour == 3 ? luminance(rgb) : s[0]; o[1] = a; }
    else {
      o[0] = rgb.x; o[1] = rgb.y; o[2] = rgb.z;
      for (int k = 3; k < want; ++k) o[k] = a;
    }
  }
  return out;
}
}  // namespace detail

// Loads a picture of any kind, choosing the reader by the file's first bytes, not its name.
// The result is scene-linear float data ready to use as a texture or a sky.
inline bool load_image(const std::string& path, Image& img, std::string* err = nullptr,
                       const LoadOptions& opt = LoadOptions(), ImageInfo* info = nullptr) {
  using namespace detail;
  std::vector<uint8_t> b;
  if (!read_file(path, b, err)) return false;
  if (b.empty()) return fail(err, path + ": the file is empty");
  const uint8_t* p = b.data();
  size_t n = b.size();
  ImageInfo fi;
  Image raw;
  std::string e;
  bool ok = false, known = true;
  if (n >= 4 && p[0] == 0x89 && p[1] == 'P' && p[2] == 'N' && p[3] == 'G') {
    ok = decode_png(p, n, raw, &e, &fi);
  } else if (n >= 4 && rd32le(p) == 0x01312f76u) {
    ExrFile x;
    ok = decode_exr(p, n, x, &e) && exr_to_image(x, raw, &e);
    fi.format = "exr"; fi.bits = 32;
    // Other EXR flavours (tiles, PIZ, DWA) go to ffmpeg as floats, so nothing above 1 is lost.
    if (!ok && opt.ffmpeg && e.find("not supported") != std::string::npos && have_ffmpeg()) {
      std::string e2;
      if (load_with_ffmpeg(path, raw, &e2, true, &fi)) ok = true;
      else e += " (" + e2 + ")";
    }
  } else if (n >= 2 && p[0] == '#' && p[1] == '?') {
    ok = decode_hdr(p, n, raw, &e);
    fi.format = "hdr"; fi.bits = 32;
  } else if (n >= 3 && p[0] == 'P' && (p[1] == 'F' || p[1] == 'f') && std::isspace(p[2])) {
    ok = decode_pfm(p, n, raw, &e);
    fi.format = "pfm"; fi.bits = 32;
  } else if (n >= 3 && p[0] == 'P' && (p[1] == '2' || p[1] == '3' || p[1] == '5' || p[1] == '6') && std::isspace(p[2])) {
    ok = decode_pnm(p, n, raw, &e, &fi);
  } else {
    known = false;
    if (!opt.ffmpeg) return fail(err, path + ": not a PNG, EXR, HDR, PFM or PPM file, and the ffmpeg fallback is turned off");
    b.clear();
    b.shrink_to_fit();
    if (!load_with_ffmpeg(path, raw, err, false, &fi)) return false;
    ok = true;
  }
  if (!ok) return fail(err, known ? path + ": " + e : e);
  fi.w = raw.w; fi.h = raw.h;
  if (fi.channels == 0) fi.channels = raw.c;
  bool decode = opt.transfer == Transfer::Srgb || (opt.transfer == Transfer::Auto && fi.encoded);
  if (decode) srgb_to_linear(raw, fi.maxval);
  img = opt.channels > 0 && opt.channels != raw.c ? with_channels(raw, opt.channels) : std::move(raw);
  if (info) *info = fi;
  return true;
}

// The short form: returns an empty image and prints the reason if the file cannot be read.
inline Image load_image(const std::string& path) {
  Image img;
  std::string err;
  if (!load_image(path, img, &err)) {
    std::fprintf(stderr, "lk::io: %s\n", err.c_str());
    return Image();
  }
  return img;
}

// ---------------------------------------------------------------------------------------------
// Environment maps
// ---------------------------------------------------------------------------------------------
// The mapping between a direction and a place in a latitude-longitude panorama, as scene.h's
// Sky::Map is read by the renderers: u runs 0..1 around +Y, v runs 0 (straight up) to 1 (down).
inline Vec2 sky_uv(Vec3 dir, float rotation = 0) {
  float phi = std::atan2(dir.z, dir.x) + rotation;
  return Vec2(fract(phi / TAU + 0.5f), safe_acos(dir.y) * INV_PI);
}
inline Vec3 sky_dir(float u, float v, float rotation = 0) {
  float phi = (u - 0.5f) * TAU - rotation, th = v * PI, st = std::sin(th);
  return Vec3(st * std::cos(phi), std::cos(th), st * std::sin(phi));
}
// Paints a panorama from a function of direction (radiance arriving from `dir`).
inline Image panorama(int w, int h, const std::function<Vec3(Vec3 dir)>& fn) {
  Image img(w, h, 3);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) img.set(x, y, fn(sky_dir(((float)x + 0.5f) / (float)w, ((float)y + 0.5f) / (float)h)));
  }, 4);
  return img;
}
// Makes a panorama the sky.
inline void set_sky_map(Sky& sky, Image img, float strength = 1, float rotation = 0) {
  sky.kind = Sky::Map;
  sky.map = std::make_shared<Image>(std::move(img));
  sky.strength = strength;
  sky.map_rotation = rotation;
}
// Loads a latitude-longitude panorama (HDR, EXR, PFM, or any picture) as the sky.
inline bool load_sky(const std::string& path, Sky& sky, std::string* err = nullptr, float strength = 1, float rotation = 0) {
  Image img;
  if (!load_image(path, img, err)) return false;
  for (float& v : img.d)
    if (!(v >= 0) || !std::isfinite(v)) v = 0;  // a sky must not hand the renderer negative or infinite light
  set_sky_map(sky, std::move(img), strength, rotation);
  return true;
}
// Turns the sky about +Y by `radians` (counter-clockwise seen from above), and scales its light.
inline void rotate_sky(Sky& sky, float radians) { sky.map_rotation += radians; }
inline void scale_sky(Sky& sky, float factor) { sky.strength *= factor; }

struct SkyPeak {
  bool found = false;
  Vec3 dir{0, 1, 0};         // unit vector from the scene toward the brightest part of the sky
  Vec3 radiance{0, 0, 0};    // radiance there, Sky::strength included
  Vec3 irradiance{0, 0, 0};  // what the bright patch delivers to a surface that faces it
  float angular_radius = 0;  // radius of a disc with the patch's solid angle, radians
  float share = 0;           // the patch's part of all the light the sky gives, 0..1
};

// Finds the brightest direction of a Map sky, so a Sun light can be lined up with the sun in the
// picture. The patch is every pixel within 20 degrees of the peak that is at least half as bright;
// `dir` is the patch's centre of light, which is steadier than the single hottest pixel.
inline SkyPeak brightest_direction(const Sky& sky) {
  SkyPeak pk;
  if (sky.kind != Sky::Map || !sky.map || sky.map->empty() || sky.map->c < 3) {
    if (sky.kind == Sky::Physical && length2(sky.sun_dir) > 0) pk.dir = normalize(sky.sun_dir);
    return pk;
  }
  const Image& m = *sky.map;
  int w = m.w, h = m.h;
  // Luminance, smoothed over 3 x 3 pixels so one stray hot pixel does not win.
  std::vector<float> lum((size_t)w * h);
  for (size_t i = 0; i < lum.size(); ++i) lum[i] = luminance(Vec3(m.d[i * (size_t)m.c], m.d[i * (size_t)m.c + 1], m.d[i * (size_t)m.c + 2]));
  float best = -1;
  int bx = 0, by = 0;
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      float s = 0;
      for (int j = -1; j <= 1; ++j)
        for (int i = -1; i <= 1; ++i) s += lum[(size_t)clampi(y + j, 0, h - 1) * w + (size_t)((x + i + w) % w)];
      if (s > best) { best = s; bx = x; by = y; }
    }
  if (!(best > 0)) return pk;
  float peak = lum[(size_t)by * w + bx];
  for (int j = -1; j <= 1; ++j)
    for (int i = -1; i <= 1; ++i) peak = std::max(peak, lum[(size_t)clampi(by + j, 0, h - 1) * w + (size_t)((bx + i + w) % w)]);
  Vec3 centre = sky_dir(((float)bx + 0.5f) / (float)w, ((float)by + 0.5f) / (float)h);
  float cos_window = std::cos(radians(20.0f));
  int rows = (int)std::ceil(20.0f / 180.0f * (float)h) + 1;
  double dx = 0, dy = 0, dz = 0, er = 0, eg = 0, eb = 0, omega = 0, total = 0;
  for (int y = 0; y < h; ++y) {
    float th = ((float)y + 0.5f) / (float)h * PI;
    double d_omega = std::sin(th) * (PI / (float)h) * (TAU / (float)w);
    bool near = y >= by - rows && y <= by + rows;
    for (int x = 0; x < w; ++x) {
      float l = lum[(size_t)y * w + x];
      total += l * d_omega;
      if (!near || l < 0.5f * peak) continue;
      Vec3 d = sky_dir(((float)x + 0.5f) / (float)w, ((float)y + 0.5f) / (float)h);
      if (dot(d, centre) < cos_window) continue;
      Vec3 c = m.rgb(x, y);
      dx += d.x * l * d_omega; dy += d.y * l * d_omega; dz += d.z * l * d_omega;
      er += c.x * d_omega; eg += c.y * d_omega; eb += c.z * d_omega;
      omega += d_omega;
    }
  }
  Vec3 mean((float)dx, (float)dy, (float)dz);
  // The map is stored unrotated; turn the answer the way the sky is turned.
  Vec3 local = length2(mean) > 0 ? normalize(mean) : centre;
  Vec2 uv = sky_uv(local);
  pk.dir = sky_dir(uv.x, uv.y, sky.map_rotation);
  pk.radiance = m.rgb(bx, by) * sky.strength;
  pk.irradiance = Vec3((float)er, (float)eg, (float)eb) * sky.strength;
  pk.angular_radius = safe_acos(1.0f - (float)(omega / TAU));
  double patch = luminance(Vec3((float)er, (float)eg, (float)eb));
  pk.share = total > 0 ? (float)(patch / total) : 0.0f;
  pk.found = true;
  return pk;
}

// A Sun light that stands where the sky's bright patch is and delivers the same light.
inline Light sun_from_sky(const Sky& sky, float gain = 1) {
  SkyPeak pk = brightest_direction(sky);
  float m = max_comp(pk.irradiance);
  Light l = Light::sun(-pk.dir, m > 0 ? pk.irradiance / m : Vec3(1), m * gain, std::max(pk.angular_radius, 0.00465f));
  l.name = "sky sun";
  return l;
}
// Turns the sky so that its brightest direction has the same compass bearing as `toward`.
inline void turn_sky_to(Sky& sky, Vec3 toward) {
  SkyPeak pk = brightest_direction(sky);
  if (!pk.found) return;
  sky.map_rotation += std::atan2(pk.dir.z, pk.dir.x) - std::atan2(toward.z, toward.x);
}
// Limits the luminance of a sky map. Use it to take the sun out of a panorama once a Sun light
// stands in for it, so the sun is not counted twice. The sky gets its own copy of the map.
inline void clamp_sky(Sky& sky, float max_luminance) {
  if (!sky.map || sky.map->c < 3) return;
  auto img = std::make_shared<Image>(*sky.map);
  for (size_t i = 0, npx = (size_t)img->w * img->h; i < npx; ++i) {
    float* p = &img->d[i * (size_t)img->c];
    float l = luminance(Vec3(p[0], p[1], p[2]));
    if (l > max_luminance) { float s = max_luminance / l; p[0] *= s; p[1] *= s; p[2] *= s; }
  }
  sky.map = img;
}

// ---------------------------------------------------------------------------------------------
// Models
// ---------------------------------------------------------------------------------------------
struct ModelPart {
  std::string name;
  Mesh mesh;
  int material = -1;  // index into Model::materials, or -1 for none
};
// A model as it came from a file: one mesh per group and material.
struct Model {
  std::vector<ModelPart> parts;
  std::vector<Material> materials;
  std::vector<std::string> textures;  // per material: the base colour picture the file names, or empty

  int tris() const {
    int n = 0;
    for (const ModelPart& p : parts) n += p.mesh.tris();
    return n;
  }
  Aabb bounds() const {
    Aabb b;
    for (const ModelPart& p : parts) b.grow(p.mesh.bounds());
    return b;
  }
  // All parts as one mesh.
  Mesh merged() const {
    Mesh m;
    for (const ModelPart& p : parts) m.append(p.mesh);
    return m;
  }
};

// Surface area of a mesh.
inline double mesh_area(const Mesh& m) {
  double a = 0;
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) a += 0.5 * (double)length(cross(m.p[m.idx[i + 1]] - m.p[m.idx[i]], m.p[m.idx[i + 2]] - m.p[m.idx[i]]));
  return a;
}
inline double model_area(const Model& m) {
  double a = 0;
  for (const ModelPart& p : m.parts) a += mesh_area(p.mesh);
  return a;
}

// The uniform scale and move that make a box `size` across its longest side, centred over the
// origin and (on_ground) resting on y = 0. Multiply further transforms on the left:
//   Mat4::translate(where) * Mat4::rotate_y(turn) * fit(model.bounds(), 4.0f)
inline Mat4 fit(const Aabb& b, float size, bool on_ground = true) {
  if (b.empty()) return Mat4::identity();
  float longest = max_comp(b.size());
  float s = longest > 0 && size > 0 ? size / longest : 1.0f;
  Vec3 c = b.centre();
  return Mat4::scale(s) * Mat4::translate(Vec3(-c.x, on_ground ? -b.lo.y : -c.y, -c.z));
}

// Adds a model to a scene. A model with one part becomes one object called `name`; otherwise each
// part becomes an object called name/part. Returns the indices of the new objects.
inline std::vector<int> add_model(Scene& scene, const Model& model, const std::string& name, const Mat4& xf = Mat4::identity()) {
  std::vector<int> objects, mat_index(model.materials.size(), -1);
  int fallback = -1;
  for (size_t i = 0; i < model.parts.size(); ++i) {
    const ModelPart& part = model.parts[i];
    if (part.mesh.idx.empty()) continue;
    int mat;
    if (part.material >= 0 && (size_t)part.material < model.materials.size()) {
      int& slot = mat_index[(size_t)part.material];
      if (slot < 0) slot = scene.add_material(model.materials[(size_t)part.material]);
      mat = slot;
    } else {
      if (fallback < 0) fallback = scene.add_material(name, Material::diffuse(Vec3(0.8f)));
      mat = fallback;
    }
    std::string obj = model.parts.size() == 1 ? name : name + "/" + (part.name.empty() ? strf("part%d", (int)i) : part.name);
    objects.push_back(scene.add(obj, scene.add_mesh(part.mesh), mat, xf));
  }
  return objects;
}

// The scene's meshes as a model in world space. `shutter` picks the instant between shutter open
// (0, Object::xf) and shutter close (1, Object::xf_end). Hidden objects are left out; implicit
// surfaces and volumes have no triangles and cannot be exported.
inline Model scene_model(const Scene& scene, float shutter = 0) {
  Model m;
  m.materials = scene.materials;
  m.textures.resize(m.materials.size());
  for (const Object& o : scene.objects) {
    if (!o.visible || o.mesh < 0 || (size_t)o.mesh >= scene.meshes.size() || !scene.meshes[(size_t)o.mesh]) continue;
    ModelPart part;
    part.name = o.name;
    part.mesh = *scene.meshes[(size_t)o.mesh];
    part.mesh.transform(shutter <= 0 ? o.xf : shutter >= 1 ? o.xf_end : lerp(o.xf, o.xf_end, shutter));
    part.material = o.material >= 0 && (size_t)o.material < m.materials.size() ? o.material : -1;
    m.parts.push_back(std::move(part));
  }
  return m;
}

namespace detail {
// Splits a polygon into triangles by clipping ears, so concave outlines come out right. `p` holds
// the corners in order; `out` receives corner numbers, three per triangle.
inline void triangulate(const std::vector<Vec3>& p, std::vector<int>& out) {
  int n = (int)p.size();
  out.clear();
  if (n < 3) return;
  if (n == 3) { out = {0, 1, 2}; return; }
  Vec3 nrm(0);
  for (int i = 0; i < n; ++i) {  // Newell's method: the normal of a polygon that need not be flat
    Vec3 a = p[(size_t)i], b = p[(size_t)((i + 1) % n)];
    nrm += Vec3((a.y - b.y) * (a.z + b.z), (a.z - b.z) * (a.x + b.x), (a.x - b.x) * (a.y + b.y));
  }
  if (!(length2(nrm) > 0) || n > 2048) {
    for (int i = 1; i + 1 < n; ++i) out.insert(out.end(), {0, i, i + 1});
    return;
  }
  Onb f(normalize(nrm));
  std::vector<Vec2> q((size_t)n);
  std::vector<int> v((size_t)n);
  for (int i = 0; i < n; ++i) { q[(size_t)i] = Vec2(dot(p[(size_t)i], f.t), dot(p[(size_t)i], f.b)); v[(size_t)i] = i; }
  auto cr = [](Vec2 a, Vec2 b, Vec2 c) { return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x); };
  while (v.size() > 3) {
    bool clipped = false;
    for (size_t i = 0; i < v.size() && !clipped; ++i) {
      int ia = v[(i + v.size() - 1) % v.size()], ib = v[i], ic = v[(i + 1) % v.size()];
      Vec2 a = q[(size_t)ia], b = q[(size_t)ib], c = q[(size_t)ic];
      if (cr(a, b, c) <= 0) continue;
      bool inside = false;
      for (int k : v) {
        if (k == ia || k == ib || k == ic) continue;
        Vec2 z = q[(size_t)k];
        if (cr(a, b, z) >= 0 && cr(b, c, z) >= 0 && cr(c, a, z) >= 0) { inside = true; break; }
      }
      if (inside) continue;
      out.insert(out.end(), {ia, ib, ic});
      v.erase(v.begin() + (long)i);
      clipped = true;
    }
    if (!clipped) {  // a degenerate outline: finish what is left as a fan
      for (size_t i = 1; i + 1 < v.size(); ++i) out.insert(out.end(), {v[0], v[i], v[i + 1]});
      return;
    }
  }
  out.insert(out.end(), {v[0], v[1], v[2]});
}

struct VKey {
  int v, t, n;
  bool operator==(const VKey& o) const { return v == o.v && t == o.t && n == o.n; }
};
struct VKeyHash {
  size_t operator()(const VKey& k) const { return (size_t)hash4((uint32_t)k.v, (uint32_t)k.t, (uint32_t)k.n); }
};
inline std::string trimmed(const std::string& s) {
  size_t a = s.find_first_not_of(" \t\r\n"), b = s.find_last_not_of(" \t\r\n");
  return a == std::string::npos ? "" : s.substr(a, b - a + 1);
}
// Reads up to `want` numbers from a text line; returns how many were there.
inline int numbers(const char* s, float* out, int want) {
  int got = 0;
  while (got < want) {
    char* end = nullptr;
    float v = std::strtof(s, &end);
    if (end == s) break;
    out[got++] = v;
    s = end;
  }
  return got;
}

// Wavefront MTL. Kd is the base colour, Ns (0..1000) becomes roughness the way Blender writes it,
// Ni is the index of refraction, d (or 1 - Tr) is opacity, Ke is emission. Pr and Pm, the common
// extension for roughness and metalness, are read too.
inline void parse_mtl(const std::string& text, const std::string& dir, Model& model) {
  size_t a = 0;
  Material* m = nullptr;
  while (a < text.size()) {
    size_t b = text.find('\n', a);
    if (b == std::string::npos) b = text.size();
    std::string ln = trimmed(text.substr(a, b - a));
    a = b + 1;
    size_t sp = ln.find_first_of(" \t");
    std::string key = ln.substr(0, sp), rest = sp == std::string::npos ? "" : trimmed(ln.substr(sp));
    if (key.empty() || key[0] == '#') continue;
    if (key == "newmtl") {
      Material nm;
      nm.name = rest;
      model.materials.push_back(nm);
      model.textures.resize(model.materials.size());
      m = &model.materials.back();
      continue;
    }
    if (!m) continue;
    float v[3] = {0, 0, 0};
    int k = numbers(rest.c_str(), v, 3);
    for (int i = 0; i < k; ++i)
      if (!std::isfinite(v[i])) k = 0;
    if (key == "Kd" && k >= 1) m->base_color = k >= 3 ? Vec3(v[0], v[1], v[2]) : Vec3(v[0]);
    else if (key == "Ke" && k >= 1) m->emission = k >= 3 ? Vec3(v[0], v[1], v[2]) : Vec3(v[0]);
    else if (key == "Ns" && k >= 1) m->roughness = 1.0f - std::sqrt(saturate(v[0] / 1000.0f));
    else if (key == "Ni" && k >= 1) m->ior = clampf(v[0], 1.0f, 4.0f);
    else if (key == "d" && k >= 1) m->opacity = saturate(v[0]);
    else if (key == "Tr" && k >= 1) m->opacity = saturate(1.0f - v[0]);
    else if (key == "Pr" && k >= 1) m->roughness = saturate(v[0]);
    else if (key == "Pm" && k >= 1) m->metallic = saturate(v[0]);
    else if (key == "map_Kd" && !rest.empty()) {
      size_t last = rest.find_last_of(" \t");  // options come first, the file name last
      model.textures[model.materials.size() - 1] = dir + (last == std::string::npos ? rest : rest.substr(last + 1));
    }
  }
}
}  // namespace detail

// Wavefront OBJ from text. Faces of any size are triangulated; indices may be negative (counted
// back from the latest vertex); every group (o or g) and material (usemtl) becomes its own part.
// Texture coordinates are flipped to the kit's convention (v = 0 is the top row of a picture).
// `read_mtl` is asked for the text of each mtllib the file names; pass nothing to skip materials.
inline bool parse_obj(const std::string& text, Model& model, std::string* err = nullptr,
                      const std::function<bool(const std::string& name, std::string& text)>& read_mtl = nullptr,
                      const std::string& dir = "") {
  using namespace detail;
  model = Model();
  std::vector<Vec3> P, N;
  std::vector<Vec2> T;
  struct Build {
    std::string group, mtl;
    Mesh mesh;
    std::unordered_map<VKey, uint32_t, VKeyHash> seen;
    size_t with_n = 0, with_t = 0;
  };
  std::vector<Build> builds;
  std::map<std::string, size_t> build_of;
  std::string group, mtl, ln;
  Build* cur = nullptr;
  std::vector<VKey> corners;
  std::vector<Vec3> poly;
  std::vector<int> tri;
  int line_no = 0;
  size_t a = 0;
  while (a < text.size()) {
    size_t b = text.find('\n', a);
    if (b == std::string::npos) b = text.size();
    ln.assign(text, a, b - a);
    a = b + 1;
    ++line_no;
    const char* s = ln.c_str();
    while (*s == ' ' || *s == '\t') ++s;
    if (*s == 0 || *s == '#' || *s == '\r') continue;
    const char* k = s;
    while (*s && *s != ' ' && *s != '\t' && *s != '\r') ++s;
    std::string key(k, s);
    float v[3] = {0, 0, 0};
    if (key == "v" || key == "vn") {
      if (numbers(s, v, 3) < 3) return fail(err, strf("OBJ line %d: '%s' needs three numbers", line_no, key.c_str()));
      if (!is_finite(Vec3(v[0], v[1], v[2]))) return fail(err, strf("OBJ line %d: a coordinate is not a finite number", line_no));
      (key == "v" ? P : N).push_back(Vec3(v[0], v[1], v[2]));
    } else if (key == "vt") {
      if (numbers(s, v, 2) < 1) return fail(err, strf("OBJ line %d: 'vt' needs at least one number", line_no));
      T.push_back(Vec2(v[0], 1.0f - v[1]));
    } else if (key == "f") {
      corners.clear();
      for (;;) {
        while (*s == ' ' || *s == '\t' || *s == '\r') ++s;
        if (*s == 0) break;
        VKey c{0, 0, 0};
        long idx[3] = {0, 0, 0};
        for (int part = 0; part < 3; ++part) {
          char* end = nullptr;
          idx[part] = std::strtol(s, &end, 10);
          bool got = end != s;
          s = end;
          if (part == 0 && !got) return fail(err, strf("OBJ line %d: a face corner is not a number", line_no));
          if (!got) idx[part] = 0;
          if (*s != '/') break;
          ++s;
        }
        while (*s && *s != ' ' && *s != '\t' && *s != '\r') ++s;
        long counts[3] = {(long)P.size(), (long)T.size(), (long)N.size()};
        int res[3];
        for (int part = 0; part < 3; ++part) {
          long i = idx[part];
          if (i < 0) i = counts[part] + i + 1;  // -1 is the latest one read
          if (i < 0 || i > counts[part] || (part == 0 && i == 0))
            return fail(err, strf("OBJ line %d: a face refers to %s %ld, but the file has %ld so far", line_no,
                                  part == 0 ? "vertex" : part == 1 ? "texture coordinate" : "normal", idx[part], counts[part]));
          res[part] = (int)i - 1;
        }
        c.v = res[0]; c.t = res[1]; c.n = res[2];
        corners.push_back(c);
      }
      if (corners.size() < 3) return fail(err, strf("OBJ line %d: a face needs at least three corners", line_no));
      if (!cur || cur->group != group || cur->mtl != mtl) {
        std::string id = group + '\n' + mtl;
        auto it = build_of.find(id);
        if (it == build_of.end()) {
          it = build_of.emplace(id, builds.size()).first;
          builds.emplace_back();
          builds.back().group = group;
          builds.back().mtl = mtl;
        }
        cur = &builds[it->second];
      }
      poly.clear();
      for (const VKey& c : corners) poly.push_back(P[(size_t)c.v]);
      triangulate(poly, tri);
      for (int ci : tri) {
        const VKey& c = corners[(size_t)ci];
        auto it = cur->seen.find(c);
        if (it == cur->seen.end()) {
          it = cur->seen.emplace(c, (uint32_t)cur->mesh.p.size()).first;
          cur->mesh.p.push_back(P[(size_t)c.v]);
          cur->mesh.n.push_back(c.n >= 0 ? N[(size_t)c.n] : Vec3(0));
          cur->mesh.uv.push_back(c.t >= 0 ? T[(size_t)c.t] : Vec2(0, 0));
          cur->with_n += c.n >= 0;
          cur->with_t += c.t >= 0;
        }
        cur->mesh.idx.push_back(it->second);
      }
    } else if (key == "o" || key == "g") {
      group = trimmed(s);
      cur = nullptr;
    } else if (key == "usemtl") {
      mtl = trimmed(s);
      cur = nullptr;
    } else if (key == "mtllib" && read_mtl) {
      std::string name = trimmed(s), mtext;
      if (read_mtl(name, mtext)) parse_mtl(mtext, dir, model);
    }
  }
  std::map<std::string, int> per_group;
  for (const Build& b : builds) per_group[b.group]++;
  for (Build& b : builds) {
    if (b.mesh.idx.empty()) continue;
    ModelPart part;
    // Normals and texture coordinates are kept only if every corner had them.
    if (b.with_n != b.mesh.p.size()) b.mesh.n.clear();
    else for (Vec3& nn : b.mesh.n) nn = length2(nn) > 0 ? normalize(nn) : Vec3(0, 1, 0);
    if (b.with_t == 0) b.mesh.uv.clear();
    part.name = b.group.empty() ? b.mtl : (per_group[b.group] > 1 && !b.mtl.empty() ? b.group + ":" + b.mtl : b.group);
    if (!b.mtl.empty()) {
      for (size_t i = 0; i < model.materials.size(); ++i)
        if (model.materials[i].name == b.mtl) part.material = (int)i;
      if (part.material < 0) {  // named but never defined: a plain material carrying the name
        Material m;
        m.name = b.mtl;
        model.materials.push_back(m);
        model.textures.resize(model.materials.size());
        part.material = (int)model.materials.size() - 1;
      }
    }
    part.mesh = std::move(b.mesh);
    model.parts.push_back(std::move(part));
  }
  if (model.parts.empty()) return fail(err, P.empty() ? "OBJ has no vertices and no faces" : "OBJ has vertices but no faces");
  return true;
}

inline bool load_obj(const std::string& path, Model& model, std::string* err = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string dir = detail::folder(path), e;
  auto read_mtl = [&](const std::string& name, std::string& text) {
    std::vector<uint8_t> mb;
    if (!read_file(dir + name, mb)) return false;
    text.assign(mb.begin(), mb.end());
    return true;
  };
  if (!parse_obj(std::string(bytes.begin(), bytes.end()), model, &e, read_mtl, dir)) return detail::fail(err, path + ": " + e);
  return true;
}

// Writes a model as OBJ, with a .mtl beside it when the model has materials. Numbers are written
// with nine digits, which is enough to read back the same floats.
inline bool save_obj(const std::string& path, const Model& model, std::string* err = nullptr) {
  using namespace detail;
  std::string out = "# written by the Leonardo film kit (lk::io)\n";
  std::vector<std::string> mat_name(model.materials.size());
  bool any_mat = false;
  for (const ModelPart& p : model.parts) any_mat = any_mat || (p.material >= 0 && (size_t)p.material < model.materials.size());
  std::string mtl_path = path;
  size_t dot = mtl_path.find_last_of('.'), slash = mtl_path.find_last_of("/\\");
  if (dot != std::string::npos && (slash == std::string::npos || dot > slash)) mtl_path.resize(dot);
  mtl_path += ".mtl";
  if (any_mat) {
    std::string mt = "# written by the Leonardo film kit (lk::io)\n";
    std::map<std::string, int> used;
    for (size_t i = 0; i < model.materials.size(); ++i) {
      const Material& m = model.materials[i];
      std::string nm = m.name;
      for (char& c : nm)
        if (std::isspace((unsigned char)c)) c = '_';
      if (nm.empty() || used.count(nm)) nm = strf("%s_%d", nm.empty() ? "material" : nm.c_str(), (int)i);
      used[nm] = 1;
      mat_name[i] = nm;
      float ns = sqr(1.0f - saturate(m.roughness)) * 1000.0f;
      mt += strf("\nnewmtl %s\nKd %.9g %.9g %.9g\nKe %.9g %.9g %.9g\nNs %.9g\nNi %.9g\nd %.9g\nPr %.9g\nPm %.9g\nillum 2\n", nm.c_str(),
                 m.base_color.x, m.base_color.y, m.base_color.z, m.emission.x, m.emission.y, m.emission.z, ns, m.ior, m.opacity,
                 m.roughness, m.metallic);
    }
    if (!write_file(mtl_path, (const uint8_t*)mt.data(), mt.size(), err)) return false;
    size_t s2 = mtl_path.find_last_of("/\\");
    out += "mtllib " + (s2 == std::string::npos ? mtl_path : mtl_path.substr(s2 + 1)) + "\n";
  }
  size_t voff = 0, toff = 0, noff = 0;
  int index = 0;
  for (const ModelPart& p : model.parts) {
    const Mesh& m = p.mesh;
    bool has_n = m.n.size() == m.p.size() && !m.n.empty(), has_t = m.uv.size() == m.p.size() && !m.uv.empty();
    out += "o " + (p.name.empty() ? strf("part%d", index) : p.name) + "\n";
    ++index;
    for (const Vec3& v : m.p) out += strf("v %.9g %.9g %.9g\n", v.x, v.y, v.z);
    if (has_t) for (const Vec2& t : m.uv) out += strf("vt %.9g %.9g\n", t.x, 1.0f - t.y);
    if (has_n) for (const Vec3& v : m.n) out += strf("vn %.9g %.9g %.9g\n", v.x, v.y, v.z);
    if (p.material >= 0 && (size_t)p.material < model.materials.size()) out += "usemtl " + mat_name[(size_t)p.material] + "\n";
    for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
      out += "f";
      for (int k = 0; k < 3; ++k) {
        size_t vi = m.idx[i + (size_t)k];
        if (has_t && has_n) out += strf(" %zu/%zu/%zu", voff + vi + 1, toff + vi + 1, noff + vi + 1);
        else if (has_t) out += strf(" %zu/%zu", voff + vi + 1, toff + vi + 1);
        else if (has_n) out += strf(" %zu//%zu", voff + vi + 1, noff + vi + 1);
        else out += strf(" %zu", voff + vi + 1);
      }
      out += "\n";
    }
    voff += m.p.size();
    if (has_t) toff += m.p.size();
    if (has_n) noff += m.p.size();
  }
  return write_file(path, (const uint8_t*)out.data(), out.size(), err);
}
inline bool save_obj(const std::string& path, const Mesh& mesh, std::string* err = nullptr, const std::string& name = "mesh") {
  Model m;
  m.parts.push_back({name, mesh, -1});
  return save_obj(path, m, err);
}
// The whole scene, in world space, at an instant of the shutter (0 open, 1 close).
inline bool save_obj(const std::string& path, const Scene& scene, float shutter = 0, std::string* err = nullptr) {
  return save_obj(path, scene_model(scene, shutter), err);
}

// PLY (Stanford polygon format): text and binary, either byte order. Reads positions, normals
// (nx ny nz) and texture coordinates (s t, u v, or texture_u texture_v); faces of any size are
// triangulated; other elements and properties are skipped.
inline bool decode_ply(const uint8_t* p, size_t n, Model& model, std::string* err = nullptr) {
  using namespace detail;
  if (n < 4 || std::memcmp(p, "ply", 3) != 0 || (p[3] != '\n' && p[3] != '\r')) return fail(err, "not a PLY file (it does not start with 'ply')");
  struct Prop { std::string name; int type = 0; bool list = false; int count_type = 0; };
  struct Elem { std::string name; long long count = 0; std::vector<Prop> props; };
  // Types are numbered so that the size in bytes is SIZE[type]; 6 is float and 7 is double.
  static const int SIZE[8] = {1, 1, 2, 2, 4, 4, 4, 8};
  auto type_of = [](const std::string& t) {
    static const char* NAMES[8][2] = {{"char", "int8"}, {"uchar", "uint8"}, {"short", "int16"}, {"ushort", "uint16"},
                                      {"int", "int32"}, {"uint", "uint32"}, {"float", "float32"}, {"double", "float64"}};
    for (int i = 0; i < 8; ++i)
      if (t == NAMES[i][0] || t == NAMES[i][1]) return i;
    return -1;
  };
  std::vector<Elem> elems;
  int format = -1;  // 0 text, 1 little-endian, 2 big-endian
  size_t pos = 0;
  bool ended = false;
  while (pos < n && !ended) {
    size_t e = pos;
    while (e < n && p[e] != '\n') ++e;
    if (e >= n) break;
    std::string ln = trimmed(std::string((const char*)p + pos, e - pos));
    pos = e + 1;
    std::vector<std::string> tok;
    size_t a = 0;
    while (a < ln.size()) {
      size_t b = ln.find_first_of(" \t", a);
      if (b == std::string::npos) b = ln.size();
      if (b > a) tok.push_back(ln.substr(a, b - a));
      a = b + 1;
    }
    if (tok.empty() || tok[0] == "ply" || tok[0] == "comment" || tok[0] == "obj_info") continue;
    if (tok[0] == "end_header") { ended = true; break; }
    if (tok[0] == "format" && tok.size() >= 2) {
      format = tok[1] == "ascii" ? 0 : tok[1] == "binary_little_endian" ? 1 : tok[1] == "binary_big_endian" ? 2 : -1;
      if (format < 0) return fail(err, "PLY format '" + tok[1] + "' is not known");
    } else if (tok[0] == "element" && tok.size() >= 3) {
      Elem el;
      el.name = tok[1];
      el.count = std::atoll(tok[2].c_str());
      if (el.count < 0) return fail(err, "PLY header gives element '" + el.name + "' a negative count");
      elems.push_back(el);
    } else if (tok[0] == "property" && !elems.empty() && tok.size() >= 3) {
      Prop pr;
      if (tok[1] == "list") {
        if (tok.size() < 5) return fail(err, "PLY header has a malformed list property");
        pr.list = true;
        pr.count_type = type_of(tok[2]);
        pr.type = type_of(tok[3]);
        pr.name = tok[4];
        if (pr.count_type < 0 || pr.count_type > 5) return fail(err, "PLY list property '" + pr.name + "' has an unusable count type");
      } else {
        pr.type = type_of(tok[1]);
        pr.name = tok[2];
      }
      if (pr.type < 0) return fail(err, "PLY property '" + pr.name + "' has an unknown type");
      elems.back().props.push_back(pr);
    } else {
      return fail(err, "PLY header line is not understood: '" + ln + "'");
    }
  }
  if (!ended) return fail(err, "PLY header is truncated (no end_header line)");
  if (format < 0) return fail(err, "PLY header has no format line");
  // One reader for both encodings: the next value of the given type as a double.
  std::string text;
  const char* tp = nullptr;
  if (format == 0) {
    text.assign((const char*)p + pos, n - pos);
    tp = text.c_str();
  }
  bool short_read = false;
  auto next = [&](int type) -> double {
    if (format == 0) {
      char* end = nullptr;
      double v = std::strtod(tp, &end);
      if (end == tp) { short_read = true; return 0; }
      tp = end;
      return v;
    }
    size_t sz = (size_t)SIZE[type];
    if (n - pos < sz) { short_read = true; pos = n; return 0; }
    uint8_t b[8];
    for (size_t i = 0; i < sz; ++i) b[i] = format == 1 ? p[pos + i] : p[pos + sz - 1 - i];
    pos += sz;
    switch (type) {
      case 0: return (int8_t)b[0];
      case 1: return b[0];
      case 2: return (int16_t)rd16le(b);
      case 3: return rd16le(b);
      case 4: return (int32_t)rd32le(b);
      case 5: return rd32le(b);
      case 6: return rdf32le(b);
      default: { uint64_t u = rd64le(b); double d; std::memcpy(&d, &u, 8); return d; }
    }
  };
  Mesh mesh;
  bool have_n = false, have_t = false, have_faces = false;
  std::vector<Vec3> poly;
  std::vector<int> tri;
  std::vector<long long> face;
  for (const Elem& el : elems) {
    if (el.name == "vertex") {
      int ix = -1, iy = -1, iz = -1, inx = -1, iny = -1, inz = -1, iu = -1, iv = -1;
      for (size_t k = 0; k < el.props.size(); ++k) {
        const std::string& nm = el.props[k].name;
        if (el.props[k].list) continue;
        if (nm == "x") ix = (int)k; else if (nm == "y") iy = (int)k; else if (nm == "z") iz = (int)k;
        else if (nm == "nx") inx = (int)k; else if (nm == "ny") iny = (int)k; else if (nm == "nz") inz = (int)k;
        else if (nm == "s" || nm == "u" || nm == "texture_u") iu = (int)k;
        else if (nm == "t" || nm == "v" || nm == "texture_v") iv = (int)k;
      }
      if (ix < 0 || iy < 0 || iz < 0) return fail(err, "PLY vertices have no x, y, z properties");
      have_n = inx >= 0 && iny >= 0 && inz >= 0;
      have_t = iu >= 0 && iv >= 0;
      std::vector<double> row(el.props.size());
      for (long long i = 0; i < el.count; ++i) {
        for (size_t k = 0; k < el.props.size(); ++k) {
          const Prop& pr = el.props[k];
          if (pr.list) {
            long long c = (long long)next(pr.count_type);
            for (long long j = 0; j < c && !short_read; ++j) next(pr.type);
          } else {
            row[k] = next(pr.type);
          }
        }
        if (short_read) return fail(err, strf("PLY is truncated: it holds %lld of %lld vertices", i, el.count));
        Vec3 v((float)row[(size_t)ix], (float)row[(size_t)iy], (float)row[(size_t)iz]);
        if (!is_finite(v)) return fail(err, strf("PLY vertex %lld has a coordinate that is not a finite number", i));
        mesh.p.push_back(v);
        if (have_n) mesh.n.push_back(Vec3((float)row[(size_t)inx], (float)row[(size_t)iny], (float)row[(size_t)inz]));
        if (have_t) mesh.uv.push_back(Vec2((float)row[(size_t)iu], 1.0f - (float)row[(size_t)iv]));
      }
    } else {
      bool is_face = el.name == "face";
      int list_prop = -1;
      if (is_face)
        for (size_t k = 0; k < el.props.size(); ++k)
          if (el.props[k].list && (list_prop < 0 || el.props[k].name == "vertex_indices" || el.props[k].name == "vertex_index")) list_prop = (int)k;
      for (long long i = 0; i < el.count; ++i) {
        face.clear();
        for (size_t k = 0; k < el.props.size(); ++k) {
          const Prop& pr = el.props[k];
          if (!pr.list) { next(pr.type); continue; }
          long long c = (long long)next(pr.count_type);
          for (long long j = 0; j < c && !short_read; ++j) {
            double v = next(pr.type);
            if ((int)k == list_prop) face.push_back((long long)v);
          }
        }
        if (short_read) return fail(err, strf("PLY is truncated: it holds %lld of %lld '%s' elements", i, el.count, el.name.c_str()));
        if (!is_face || list_prop < 0) continue;
        have_faces = true;
        if (face.size() < 3) continue;
        poly.clear();
        for (long long vi : face) {
          if (vi < 0 || (size_t)vi >= mesh.p.size())
            return fail(err, strf("PLY face %lld refers to vertex %lld, but the file has %zu", i, vi, mesh.p.size()));
          poly.push_back(mesh.p[(size_t)vi]);
        }
        triangulate(poly, tri);
        for (int ci : tri) mesh.idx.push_back((uint32_t)face[(size_t)ci]);
      }
    }
  }
  if (mesh.p.empty()) return fail(err, "PLY has no vertices");
  if (!have_faces || mesh.idx.empty()) return fail(err, "PLY has no faces (a point cloud cannot be used as a mesh)");
  if (have_n) for (Vec3& nn : mesh.n) nn = length2(nn) > 0 ? normalize(nn) : Vec3(0, 1, 0);
  model = Model();
  model.parts.push_back({"mesh", std::move(mesh), -1});
  return true;
}
inline bool load_ply(const std::string& path, Model& model, std::string* err = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_ply(bytes.data(), bytes.size(), model, &e)) return detail::fail(err, path + ": " + e);
  return true;
}

// Writes a mesh as PLY: binary little-endian by default, text if binary is false. `colors`, if
// given, holds one scene-linear colour per vertex and is stored as 8-bit sRGB red green blue.
inline bool save_ply(const std::string& path, const Mesh& m, std::string* err = nullptr, bool binary = true,
                     const std::vector<Vec3>* colors = nullptr) {
  using namespace detail;
  bool has_n = m.n.size() == m.p.size() && !m.n.empty(), has_t = m.uv.size() == m.p.size() && !m.uv.empty();
  bool has_c = colors && colors->size() == m.p.size();
  std::vector<uint8_t> out;
  std::string head = strf("ply\nformat %s 1.0\ncomment written by the Leonardo film kit (lk::io)\nelement vertex %zu\n"
                          "property float x\nproperty float y\nproperty float z\n", binary ? "binary_little_endian" : "ascii", m.p.size());
  if (has_n) head += "property float nx\nproperty float ny\nproperty float nz\n";
  if (has_t) head += "property float s\nproperty float t\n";
  if (has_c) head += "property uchar red\nproperty uchar green\nproperty uchar blue\n";
  head += strf("element face %zu\nproperty list uchar int vertex_indices\nend_header\n", m.idx.size() / 3);
  put_str(out, head);
  for (size_t i = 0; i < m.p.size(); ++i) {
    float f[8];
    int k = 0;
    f[k++] = m.p[i].x; f[k++] = m.p[i].y; f[k++] = m.p[i].z;
    if (has_n) { f[k++] = m.n[i].x; f[k++] = m.n[i].y; f[k++] = m.n[i].z; }
    if (has_t) { f[k++] = m.uv[i].x; f[k++] = 1.0f - m.uv[i].y; }
    uint8_t c[3] = {0, 0, 0};
    if (has_c) {
      Vec3 e = srgb_encode((*colors)[i]);
      for (int q = 0; q < 3; ++q) c[q] = (uint8_t)(e[q] * 255.0f + 0.5f);
    }
    if (binary) {
      for (int q = 0; q < k; ++q) putf32le(out, f[q]);
      if (has_c) out.insert(out.end(), c, c + 3);
    } else {
      std::string ln;
      for (int q = 0; q < k; ++q) ln += strf(q ? " %.9g" : "%.9g", f[q]);
      if (has_c) ln += strf(" %d %d %d", c[0], c[1], c[2]);
      put_str(out, ln + "\n");
    }
  }
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    if (binary) {
      out.push_back(3);
      for (int q = 0; q < 3; ++q) put32le(out, m.idx[i + (size_t)q]);
    } else {
      put_str(out, strf("3 %u %u %u\n", m.idx[i], m.idx[i + 1], m.idx[i + 2]));
    }
  }
  return write_file(path, out, err);
}
// A model as one PLY, each vertex coloured with its part's base colour.
inline bool save_ply(const std::string& path, const Model& model, std::string* err = nullptr, bool binary = true) {
  Mesh all;
  std::vector<Vec3> colors;
  for (const ModelPart& p : model.parts) {
    if (p.mesh.p.empty()) continue;
    all.append(p.mesh);
    Vec3 c = p.material >= 0 && (size_t)p.material < model.materials.size() ? model.materials[(size_t)p.material].base_color : Vec3(0.8f);
    colors.resize(all.p.size(), c);
  }
  return save_ply(path, all, err, binary, &colors);
}
inline bool save_ply(const std::string& path, const Scene& scene, float shutter = 0, std::string* err = nullptr, bool binary = true) {
  return save_ply(path, scene_model(scene, shutter), err, binary);
}

// STL, binary and text. STL repeats every corner of every triangle; corners at exactly the same
// place are joined again here, so the mesh is indexed. It has no normals of its own and is shaded
// flat until you call compute_normals().
inline bool decode_stl(const uint8_t* p, size_t n, Model& model, std::string* err = nullptr) {
  using namespace detail;
  Mesh mesh;
  struct Key { uint32_t a, b, c; bool operator==(const Key& o) const { return a == o.a && b == o.b && c == o.c; } };
  struct KeyHash { size_t operator()(const Key& k) const { return (size_t)hash4(k.a, k.b, k.c); } };
  std::unordered_map<Key, uint32_t, KeyHash> seen;
  auto corner = [&](Vec3 v) {
    v = v + Vec3(0.0f);  // turns -0 into +0 so the two compare as one place
    Key k;
    std::memcpy(&k.a, &v.x, 4); std::memcpy(&k.b, &v.y, 4); std::memcpy(&k.c, &v.z, 4);
    auto it = seen.find(k);
    if (it == seen.end()) {
      it = seen.emplace(k, (uint32_t)mesh.p.size()).first;
      mesh.p.push_back(v);
    }
    mesh.idx.push_back(it->second);
  };
  bool solid = n >= 5 && std::memcmp(p, "solid", 5) == 0;
  uint64_t count = n >= 84 ? rd32le(p + 80) : 0;
  bool binary = n >= 84 && (84 + 50 * count == n || !solid);
  if (binary) {
    if (84 + 50 * count > n) return fail(err, strf("STL is truncated: its header promises %llu triangles, the file holds %llu",
                                                   (unsigned long long)count, (unsigned long long)((n - 84) / 50)));
    if (count == 0) return fail(err, "STL has no triangles");
    for (uint64_t i = 0; i < count; ++i) {
      const uint8_t* t = p + 84 + 50 * i + 12;
      for (int k = 0; k < 3; ++k) {
        Vec3 v(rdf32le(t + 12 * k), rdf32le(t + 12 * k + 4), rdf32le(t + 12 * k + 8));
        if (!is_finite(v)) return fail(err, strf("STL triangle %llu has a coordinate that is not a finite number", (unsigned long long)i));
        corner(v);
      }
    }
  } else {
    if (!solid) return fail(err, "not an STL file (neither 'solid' text nor a binary header)");
    std::string text((const char*)p, n);
    size_t pos = 0, verts = 0;
    bool closed = false;
    for (;;) {
      size_t a = text.find_first_not_of(" \t\r\n", pos);
      if (a == std::string::npos) break;
      size_t b = text.find_first_of(" \t\r\n", a);
      if (b == std::string::npos) b = text.size();
      pos = b;
      if (text.compare(a, b - a, "endsolid") == 0) closed = true;
      if (text.compare(a, b - a, "vertex") != 0) continue;
      float v[3];
      size_t e = text.find('\n', b);
      std::string rest = text.substr(b, e == std::string::npos ? std::string::npos : e - b);
      if (numbers(rest.c_str(), v, 3) < 3 || !is_finite(Vec3(v[0], v[1], v[2])))
        return fail(err, strf("STL is damaged: vertex %zu does not have three finite numbers", verts));
      corner(Vec3(v[0], v[1], v[2]));
      ++verts;
      pos = e == std::string::npos ? text.size() : e;
    }
    if (verts % 3 != 0) return fail(err, strf("STL is truncated: the last facet has %zu of 3 vertices", verts % 3));
    if (verts == 0) return fail(err, "STL has no triangles");
    if (!closed) return fail(err, "STL is truncated: it has no endsolid line");
  }
  model = Model();
  model.parts.push_back({"mesh", std::move(mesh), -1});
  return true;
}
inline bool load_stl(const std::string& path, Model& model, std::string* err = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_stl(bytes.data(), bytes.size(), model, &e)) return detail::fail(err, path + ": " + e);
  return true;
}
inline bool save_stl(const std::string& path, const Mesh& m, std::string* err = nullptr, bool binary = true) {
  using namespace detail;
  std::vector<uint8_t> out;
  if (binary) {
    std::string head = "binary STL written by the Leonardo film kit";
    head.resize(80, ' ');
    put_str(out, head);
    put32le(out, (uint32_t)(m.idx.size() / 3));
  } else {
    put_str(out, "solid mesh\n");
  }
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    Vec3 a = m.p[m.idx[i]], b = m.p[m.idx[i + 1]], c = m.p[m.idx[i + 2]], fn = normalize(cross(b - a, c - a));
    if (binary) {
      for (Vec3 v : {fn, a, b, c}) { putf32le(out, v.x); putf32le(out, v.y); putf32le(out, v.z); }
      out.push_back(0); out.push_back(0);
    } else {
      put_str(out, strf(" facet normal %.9g %.9g %.9g\n  outer loop\n", fn.x, fn.y, fn.z));
      for (Vec3 v : {a, b, c}) put_str(out, strf("   vertex %.9g %.9g %.9g\n", v.x, v.y, v.z));
      put_str(out, "  endloop\n endfacet\n");
    }
  }
  if (!binary) put_str(out, "endsolid mesh\n");
  return write_file(path, out, err);
}

// glTF 2.0 binary (.glb): static triangle meshes with their node transforms baked in, and each
// material's base colour, metallic and roughness factors (plus emission, opacity and, where the
// file has the extensions, transmission and index of refraction). glTF shares the kit's
// conventions (right-handed, +Y up, metres, counter-clockwise faces, texture v = 0 at the top),
// so nothing is flipped. Textures, skins, animation, cameras and external buffers are not read.
inline bool decode_glb(const uint8_t* p, size_t n, Model& model, std::string* err = nullptr) {
  using namespace detail;
  if (n < 12 || rd32le(p) != 0x46546c67u) return fail(err, "not a GLB file (bad signature)");
  if (rd32le(p + 4) != 2) return fail(err, strf("GLB version %u is not supported (2 is)", rd32le(p + 4)));
  size_t total = rd32le(p + 8);
  if (total > n) return fail(err, strf("GLB is truncated: its header says %zu bytes, the file holds %zu", total, n));
  std::string text;
  const uint8_t* bin = nullptr;
  size_t bin_n = 0, pos = 12;
  while (total - pos >= 8) {
    size_t len = rd32le(p + pos);
    uint32_t type = rd32le(p + pos + 4);
    pos += 8;
    if (len > total - pos) return fail(err, "GLB is truncated inside a chunk");
    if (type == 0x4e4f534au && text.empty()) text.assign((const char*)p + pos, len);
    else if (type == 0x004e4942u && !bin) { bin = p + pos; bin_n = len; }
    pos += std::min(total - pos, (len + 3) & ~(size_t)3);
  }
  if (text.empty()) return fail(err, "GLB has no JSON chunk");
  Json j;
  std::string je;
  if (!Json::parse(text, j, &je)) return fail(err, "GLB scene description is damaged: " + je);
  std::string why;
  // Reads accessor `ai` with `comps` numbers per element, as floats or (for indices) as integers.
  auto accessor = [&](int ai, int comps, std::vector<float>* fo, std::vector<uint32_t>* uo) {
    const Json& a = j["accessors"][ai];
    if (!a.is_object()) { why = strf("accessor %d does not exist", ai); return false; }
    const std::string& ty = a["type"].string();
    int have = ty == "SCALAR" ? 1 : ty == "VEC2" ? 2 : ty == "VEC3" ? 3 : ty == "VEC4" ? 4 : 0;
    int ct = a["componentType"].integer();
    size_t cs = ct == 5120 || ct == 5121 ? 1 : ct == 5122 || ct == 5123 ? 2 : ct == 5125 || ct == 5126 ? 4 : 0;
    if (have != comps || cs == 0) { why = strf("accessor %d has an unexpected type", ai); return false; }
    if (a.has("sparse")) { why = "sparse accessors are not supported"; return false; }
    const Json& bv = j["bufferViews"][a["bufferView"].integer(-1)];
    if (!bv.is_object()) { why = strf("accessor %d has no buffer view", ai); return false; }
    if (bv["buffer"].integer(0) != 0 || !bin) { why = "the data is in an external buffer, and only the embedded binary chunk is read"; return false; }
    double count_d = a["count"].number(0), off_d = bv["byteOffset"].number(0) + a["byteOffset"].number(0), stride_d = bv["byteStride"].number(0);
    if (!(count_d >= 0) || !(off_d >= 0) || !(stride_d >= 0) || count_d > 4e9 || off_d > 4e9 || stride_d > 255) { why = strf("accessor %d has impossible sizes", ai); return false; }
    size_t count = (size_t)count_d, off = (size_t)off_d, stride = (size_t)stride_d, row = (size_t)comps * cs;
    if (stride == 0) stride = row;
    if (stride < row || (count > 0 && (off > bin_n || (count - 1) * stride + row > bin_n - off))) {
      why = strf("accessor %d reaches past the end of the binary chunk (the file is truncated or damaged)", ai);
      return false;
    }
    bool norm = a["normalized"].boolean(false);
    if (fo) fo->resize(count * (size_t)comps);
    if (uo) uo->resize(count * (size_t)comps);
    for (size_t i = 0; i < count; ++i)
      for (int c = 0; c < comps; ++c) {
        const uint8_t* s = bin + off + i * stride + (size_t)c * cs;
        double v = 0;
        switch (ct) {
          case 5120: v = (int8_t)s[0]; if (norm) v = std::max(v / 127.0, -1.0); break;
          case 5121: v = s[0]; if (norm) v /= 255.0; break;
          case 5122: v = (int16_t)rd16le(s); if (norm) v = std::max(v / 32767.0, -1.0); break;
          case 5123: v = rd16le(s); if (norm) v /= 65535.0; break;
          case 5125: v = rd32le(s); break;
          default: v = rdf32le(s); break;
        }
        if (fo) (*fo)[i * (size_t)comps + (size_t)c] = (float)v;
        if (uo) (*uo)[i * (size_t)comps + (size_t)c] = ct == 5125 ? rd32le(s) : (uint32_t)v;
      }
    return true;
  };
  model = Model();
  for (const Json& m : j["materials"].elements()) {
    Material mat;
    mat.name = m["name"].string();
    const Json& pbr = m["pbrMetallicRoughness"];
    std::vector<float> bc = pbr["baseColorFactor"].floats(4), em = m["emissiveFactor"].floats(3);
    mat.base_color = bc.size() == 4 ? Vec3(bc[0], bc[1], bc[2]) : Vec3(1);
    if (bc.size() == 4 && m["alphaMode"].string() == "BLEND") mat.opacity = saturate(bc[3]);
    mat.metallic = saturate((float)pbr["metallicFactor"].number(1));
    mat.roughness = saturate((float)pbr["roughnessFactor"].number(1));
    if (em.size() == 3) mat.emission = Vec3(em[0], em[1], em[2]) * (float)m["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"].number(1);
    mat.transmission = saturate((float)m["extensions"]["KHR_materials_transmission"]["transmissionFactor"].number(0));
    mat.ior = clampf((float)m["extensions"]["KHR_materials_ior"]["ior"].number(1.5), 1.0f, 4.0f);
    mat.two_sided = m["doubleSided"].boolean(false);
    model.materials.push_back(mat);
  }
  model.textures.resize(model.materials.size());
  const std::vector<Json>& nodes = j["nodes"].elements();
  // Start from the nodes of the scene the file shows by default; without scenes, from every node
  // that is nobody's child.
  std::vector<int> roots;
  const Json& scene = j["scenes"][j["scene"].integer(0)];
  if (scene.is_object()) {
    for (const Json& r : scene["nodes"].elements()) roots.push_back(r.integer(-1));
  } else {
    std::vector<char> child(nodes.size(), 0);
    for (const Json& nd : nodes)
      for (const Json& c : nd["children"].elements())
        if (c.integer(-1) >= 0 && (size_t)c.integer(-1) < nodes.size()) child[(size_t)c.integer(-1)] = 1;
    for (size_t i = 0; i < nodes.size(); ++i)
      if (!child[i]) roots.push_back((int)i);
  }
  struct Visit { int node; Mat4 parent; };
  std::vector<Visit> stack;
  for (size_t i = roots.size(); i-- > 0;) stack.push_back({roots[i], Mat4::identity()});
  std::vector<char> seen(nodes.size(), 0);
  std::vector<float> pv, nv, tv;
  std::vector<uint32_t> iv;
  while (!stack.empty()) {
    Visit v = stack.back();
    stack.pop_back();
    if (v.node < 0 || (size_t)v.node >= nodes.size()) return fail(err, strf("GLB refers to node %d, which does not exist", v.node));
    if (seen[(size_t)v.node]) continue;  // a node has one parent; this also stops a file that loops
    seen[(size_t)v.node] = 1;
    const Json& nd = nodes[(size_t)v.node];
    Mat4 local = Mat4::identity();
    std::vector<float> mm = nd["matrix"].floats(16), t = nd["translation"].floats(3), r = nd["rotation"].floats(4), s = nd["scale"].floats(3);
    if (mm.size() == 16) {
      for (int a = 0; a < 4; ++a)
        for (int b = 0; b < 4; ++b) local.m[a][b] = mm[(size_t)(b * 4 + a)];  // glTF stores columns first
    } else {
      local = Mat4::trs(t.size() == 3 ? Vec3(t[0], t[1], t[2]) : Vec3(0), r.size() == 4 ? normalize(Quat(r[0], r[1], r[2], r[3])) : Quat(),
                        s.size() == 3 ? Vec3(s[0], s[1], s[2]) : Vec3(1));
    }
    Mat4 world = v.parent * local;
    const std::vector<Json>& kids = nd["children"].elements();
    for (size_t i = kids.size(); i-- > 0;) stack.push_back({kids[i].integer(-1), world});
    if (!nd.has("mesh")) continue;
    const Json& mesh = j["meshes"][nd["mesh"].integer(-1)];
    if (!mesh.is_object()) return fail(err, strf("GLB node %d refers to a mesh that does not exist", v.node));
    std::string base = !nd["name"].string().empty() ? nd["name"].string() : !mesh["name"].string().empty() ? mesh["name"].string() : strf("node%d", v.node);
    const std::vector<Json>& prims = mesh["primitives"].elements();
    for (size_t pi = 0; pi < prims.size(); ++pi) {
      const Json& pr = prims[pi];
      if (pr["mode"].integer(4) != 4) continue;  // points and lines are not surfaces
      const Json& at = pr["attributes"];
      ModelPart part;
      Mesh& out = part.mesh;
      if (!at.has("POSITION") || !accessor(at["POSITION"].integer(-1), 3, &pv, nullptr)) return fail(err, "GLB mesh '" + base + "': " + (why.empty() ? "no positions" : why));
      for (size_t i = 0; i + 2 < pv.size(); i += 3) out.p.push_back(Vec3(pv[i], pv[i + 1], pv[i + 2]));
      for (const Vec3& q : out.p)
        if (!is_finite(q)) return fail(err, "GLB mesh '" + base + "' has a coordinate that is not a finite number");
      if (at.has("NORMAL")) {
        if (!accessor(at["NORMAL"].integer(-1), 3, &nv, nullptr)) return fail(err, "GLB mesh '" + base + "': " + why);
        if (nv.size() == pv.size())
          for (size_t i = 0; i + 2 < nv.size(); i += 3) out.n.push_back(Vec3(nv[i], nv[i + 1], nv[i + 2]));
      }
      if (at.has("TEXCOORD_0")) {
        if (!accessor(at["TEXCOORD_0"].integer(-1), 2, &tv, nullptr)) return fail(err, "GLB mesh '" + base + "': " + why);
        if (tv.size() / 2 == out.p.size())
          for (size_t i = 0; i + 1 < tv.size(); i += 2) out.uv.push_back(Vec2(tv[i], tv[i + 1]));
      }
      if (pr.has("indices")) {
        if (!accessor(pr["indices"].integer(-1), 1, nullptr, &iv)) return fail(err, "GLB mesh '" + base + "': " + why);
        for (uint32_t ix : iv)
          if (ix >= out.p.size()) return fail(err, strf("GLB mesh '%s' has an index (%u) past its %zu vertices", base.c_str(), ix, out.p.size()));
        out.idx = iv;
      } else {
        for (uint32_t i = 0; i < out.p.size(); ++i) out.idx.push_back(i);
      }
      out.idx.resize(out.idx.size() / 3 * 3);
      if (out.idx.empty()) continue;
      out.transform(world);
      // A mirroring transform turns faces inside out; turn them back.
      Vec3 c0 = xf_dir(world, Vec3(1, 0, 0)), c1 = xf_dir(world, Vec3(0, 1, 0)), c2 = xf_dir(world, Vec3(0, 0, 1));
      if (dot(cross(c0, c1), c2) < 0)
        for (size_t i = 0; i + 2 < out.idx.size(); i += 3) std::swap(out.idx[i + 1], out.idx[i + 2]);
      int mi = pr["material"].integer(-1);
      part.material = mi >= 0 && (size_t)mi < model.materials.size() ? mi : -1;
      part.name = prims.size() > 1 ? base + ":" + (part.material >= 0 && !model.materials[(size_t)mi].name.empty() ? model.materials[(size_t)mi].name : strf("%d", (int)pi)) : base;
      model.parts.push_back(std::move(part));
    }
  }
  if (model.parts.empty()) return fail(err, "GLB has no triangle meshes in its scene");
  return true;
}
inline bool load_glb(const std::string& path, Model& model, std::string* err = nullptr) {
  std::vector<uint8_t> bytes;
  if (!read_file(path, bytes, err)) return false;
  std::string e;
  if (!decode_glb(bytes.data(), bytes.size(), model, &e)) return detail::fail(err, path + ": " + e);
  return true;
}

// Writes a model as GLB: one node and mesh per part, positions, normals, texture coordinates and
// 32-bit indices, and each material's base colour, metallic, roughness, emission and opacity.
inline bool save_glb(const std::string& path, const Model& model, std::string* err = nullptr) {
  using namespace detail;
  std::vector<uint8_t> bin;
  Json views = Json::array(), accs = Json::array(), meshes = Json::array(), nodes = Json::array(), roots = Json::array(), mats = Json::array();
  auto floats = [&](const float* f, size_t count, int comps, bool bounds) {
    size_t off = bin.size();
    for (size_t i = 0; i < count * (size_t)comps; ++i) putf32le(bin, f[i]);
    views.push(Json::object().set("buffer", 0).set("byteOffset", off).set("byteLength", bin.size() - off).set("target", 34962));
    Json a = Json::object();
    a.set("bufferView", views.size() - 1).set("componentType", 5126).set("count", count).set("type", comps == 3 ? "VEC3" : "VEC2");
    if (bounds) {  // glTF requires the bounds of positions
      Vec3 lo(INF), hi(-INF);
      for (size_t i = 0; i < count; ++i) { Vec3 q(f[i * 3], f[i * 3 + 1], f[i * 3 + 2]); lo = vmin(lo, q); hi = vmax(hi, q); }
      float l[3] = {lo.x, lo.y, lo.z}, h[3] = {hi.x, hi.y, hi.z};
      a.set("min", Json::numbers(l, l + 3)).set("max", Json::numbers(h, h + 3));
    }
    accs.push(a);
    return (int)accs.size() - 1;
  };
  for (size_t pi = 0; pi < model.parts.size(); ++pi) {
    const ModelPart& part = model.parts[pi];
    const Mesh& m = part.mesh;
    if (m.idx.size() < 3 || m.p.empty()) continue;
    Json attr = Json::object();
    attr.set("POSITION", floats(&m.p[0].x, m.p.size(), 3, true));
    if (m.n.size() == m.p.size()) attr.set("NORMAL", floats(&m.n[0].x, m.n.size(), 3, false));
    if (m.uv.size() == m.p.size()) attr.set("TEXCOORD_0", floats(&m.uv[0].x, m.uv.size(), 2, false));
    size_t off = bin.size();
    for (uint32_t i : m.idx) put32le(bin, i);
    views.push(Json::object().set("buffer", 0).set("byteOffset", off).set("byteLength", bin.size() - off).set("target", 34963));
    accs.push(Json::object().set("bufferView", views.size() - 1).set("componentType", 5125).set("count", m.idx.size()).set("type", "SCALAR"));
    Json prim = Json::object();
    prim.set("attributes", attr).set("indices", accs.size() - 1).set("mode", 4);
    if (part.material >= 0 && (size_t)part.material < model.materials.size()) prim.set("material", part.material);
    std::string name = part.name.empty() ? strf("part%d", (int)pi) : part.name;
    meshes.push(Json::object().set("name", name).set("primitives", Json::array().push(prim)));
    nodes.push(Json::object().set("name", name).set("mesh", meshes.size() - 1));
    roots.push(nodes.size() - 1);
  }
  if (meshes.size() == 0) return fail(err, "cannot write " + path + ": the model has no triangles");
  for (const Material& m : model.materials) {
    float bc[4] = {m.base_color.x, m.base_color.y, m.base_color.z, m.opacity};
    float strength = std::max(1.0f, max_comp(m.emission));
    float em[3] = {m.emission.x / strength, m.emission.y / strength, m.emission.z / strength};
    Json mat = Json::object();
    mat.set("name", m.name)
        .set("pbrMetallicRoughness", Json::object().set("baseColorFactor", Json::numbers(bc, bc + 4)).set("metallicFactor", m.metallic).set("roughnessFactor", m.roughness))
        .set("emissiveFactor", Json::numbers(em, em + 3))
        .set("doubleSided", m.two_sided);
    if (m.opacity < 1) mat.set("alphaMode", "BLEND");
    Json ext = Json::object();
    if (strength > 1) ext.set("KHR_materials_emissive_strength", Json::object().set("emissiveStrength", strength));
    if (m.transmission > 0) ext.set("KHR_materials_transmission", Json::object().set("transmissionFactor", m.transmission));
    if (m.ior != 1.5f) ext.set("KHR_materials_ior", Json::object().set("ior", m.ior));
    if (ext.size() > 0) mat.set("extensions", ext);
    mats.push(mat);
  }
  Json root = Json::object();
  root.set("asset", Json::object().set("version", "2.0").set("generator", "Leonardo film kit lk::io"));
  root.set("scene", 0).set("scenes", Json::array().push(Json::object().set("nodes", roots)));
  root.set("nodes", nodes).set("meshes", meshes);
  if (mats.size() > 0) root.set("materials", mats);
  root.set("accessors", accs).set("bufferViews", views).set("buffers", Json::array().push(Json::object().set("byteLength", bin.size())));
  std::string text = root.dump();
  while (text.size() % 4) text += ' ';
  while (bin.size() % 4) bin.push_back(0);
  std::vector<uint8_t> out;
  put32le(out, 0x46546c67u); put32le(out, 2); put32le(out, (uint32_t)(12 + 8 + text.size() + 8 + bin.size()));
  put32le(out, (uint32_t)text.size()); put32le(out, 0x4e4f534au);
  put_str(out, text);
  put32le(out, (uint32_t)bin.size()); put32le(out, 0x004e4942u);
  out.insert(out.end(), bin.begin(), bin.end());
  return write_file(path, out, err);
}
inline bool save_glb(const std::string& path, const Scene& scene, float shutter = 0, std::string* err = nullptr) {
  return save_glb(path, scene_model(scene, shutter), err);
}

// Loads a model of any kind this file reads, choosing by the file's contents and then its name.
inline bool load_model(const std::string& path, Model& model, std::string* err = nullptr) {
  std::vector<uint8_t> b;
  if (!read_file(path, b, err)) return false;
  if (b.empty()) return detail::fail(err, path + ": the file is empty");
  std::string ext = detail::extension(path), e;
  bool ok;
  if (b.size() >= 4 && std::memcmp(b.data(), "ply", 3) == 0) ok = decode_ply(b.data(), b.size(), model, &e);
  else if (b.size() >= 4 && std::memcmp(b.data(), "glTF", 4) == 0) ok = decode_glb(b.data(), b.size(), model, &e);
  else if (ext == "stl") ok = decode_stl(b.data(), b.size(), model, &e);
  else if (ext == "obj") return load_obj(path, model, err);
  else if (ext == "ply") ok = decode_ply(b.data(), b.size(), model, &e);
  else if (ext == "glb") ok = decode_glb(b.data(), b.size(), model, &e);
  else if (ext == "gltf") return detail::fail(err, path + ": glTF as separate text and binary files is not read; export it as one .glb");
  else return detail::fail(err, path + ": not a model format this kit reads (OBJ, PLY, STL and GLB are)");
  if (!ok) return detail::fail(err, path + ": " + e);
  return true;
}

}  // namespace io
}  // namespace lk
