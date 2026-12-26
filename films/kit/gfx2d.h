// Leonardo film kit · gfx2d.h
// 2D drawing, type and titles: a canvas of premultiplied linear RGBA, paths filled with exact-area
// anti-aliasing, strokes, gradients, layers, blur, a built-in vector font, a TrueType loader, text
// layout, compositing onto film frames, and motion-graphics helpers for titles and review overlays.
//
//   lk::g2d::Canvas c(display.w, display.h);
//   lk::g2d::TitleCard card;  card.title = "SALT RUN";  card.subtitle = "a film in C++";
//   lk::g2d::title_card(c, card, f.t, 4.0);
//   lk::g2d::over(display, c);          // display is the sRGB-encoded image a grade returns
//
// Overlays belong in a film's grade step. Guide mode never runs the grade, so a guide never carries
// text. Coordinates are pixels, origin top-left, y down, pixel centres at +0.5.
#pragma once

#include <filesystem>

#include "film.h"

namespace lk {
namespace g2d {

// ---------------------------------------------------------------------------------------------
// Colour and transforms
// ---------------------------------------------------------------------------------------------
// Straight (not premultiplied) scene-linear RGBA. The canvas stores it premultiplied.
struct Color {
  float r = 0, g = 0, b = 0, a = 1;
  constexpr Color() = default;
  constexpr Color(float r_, float g_, float b_, float a_ = 1) : r(r_), g(g_), b(b_), a(a_) {}
  Color(Vec3 linear, float a_ = 1) : r(linear.x), g(linear.y), b(linear.z), a(a_) {}
  // A colour picked by eye: display values 0..1.
  static Color display(float r, float g, float b, float a = 1) { return Color(lk::srgb(r, g, b), a); }
  // 0xRRGGBB as picked on a screen.
  static Color hex(uint32_t rgb, float a = 1) { return Color(lk::hex(rgb), a); }
  Color with_alpha(float a_) const { return {r, g, b, a_}; }
  Color faded(float k) const { return {r, g, b, a * k}; }
};

// A 2D affine map: x' = a x + c y + e, y' = b x + d y + f.
struct Affine {
  float a = 1, b = 0, c = 0, d = 1, e = 0, f = 0;
  static Affine translate(float x, float y) { Affine m; m.e = x; m.f = y; return m; }
  static Affine scale(float sx, float sy) { Affine m; m.a = sx; m.d = sy; return m; }
  static Affine scale(float s) { return scale(s, s); }
  // Positive angles turn clockwise on screen, because y points down.
  static Affine rotate(float radians) {
    Affine m;
    m.a = std::cos(radians); m.b = std::sin(radians); m.c = -m.b; m.d = m.a;
    return m;
  }
  static Affine skew_x(float radians) { Affine m; m.c = std::tan(radians); return m; }
  Vec2 apply(Vec2 p) const { return {a * p.x + c * p.y + e, b * p.x + d * p.y + f}; }
  Vec2 apply_dir(Vec2 v) const { return {a * v.x + c * v.y, b * v.x + d * v.y}; }
  float det() const { return a * d - b * c; }
  // How much lengths grow under this map (exact for rotations with uniform scale).
  float scale_factor() const { return std::sqrt(std::fabs(det())); }
  Affine inverse() const {
    float dt = det();
    if (dt == 0 || !std::isfinite(dt)) return Affine();
    float r = 1.0f / dt;
    Affine m;
    m.a = d * r; m.b = -b * r; m.c = -c * r; m.d = a * r;
    m.e = -(m.a * e + m.c * f); m.f = -(m.b * e + m.d * f);
    return m;
  }
};
// m * n applies n first, then m.
inline Affine operator*(const Affine& m, const Affine& n) {
  Affine r;
  r.a = m.a * n.a + m.c * n.b; r.b = m.b * n.a + m.d * n.b;
  r.c = m.a * n.c + m.c * n.d; r.d = m.b * n.c + m.d * n.d;
  r.e = m.a * n.e + m.c * n.f + m.e; r.f = m.b * n.e + m.d * n.f + m.f;
  return r;
}

// ---------------------------------------------------------------------------------------------
// Paths
// ---------------------------------------------------------------------------------------------
enum class Verb : uint8_t { Move, Line, Quad, Cubic, Close };

struct Path {
  std::vector<Verb> verbs;
  std::vector<Vec2> pts;

  bool empty() const { return verbs.empty(); }
  void clear() { verbs.clear(); pts.clear(); }
  Path& move_to(Vec2 p) { verbs.push_back(Verb::Move); pts.push_back(p); return *this; }
  Path& line_to(Vec2 p) { verbs.push_back(Verb::Line); pts.push_back(p); return *this; }
  Path& quad_to(Vec2 c, Vec2 p) { verbs.push_back(Verb::Quad); pts.push_back(c); pts.push_back(p); return *this; }
  Path& cubic_to(Vec2 c1, Vec2 c2, Vec2 p) {
    verbs.push_back(Verb::Cubic); pts.push_back(c1); pts.push_back(c2); pts.push_back(p);
    return *this;
  }
  Path& close() { if (!verbs.empty() && verbs.back() != Verb::Close) verbs.push_back(Verb::Close); return *this; }
  Path& move_to(float x, float y) { return move_to(Vec2(x, y)); }
  Path& line_to(float x, float y) { return line_to(Vec2(x, y)); }
  Path& quad_to(float cx, float cy, float x, float y) { return quad_to(Vec2(cx, cy), Vec2(x, y)); }
  Path& cubic_to(float ax, float ay, float bx, float by, float x, float y) { return cubic_to(Vec2(ax, ay), Vec2(bx, by), Vec2(x, y)); }

  Path& line(float x0, float y0, float x1, float y1) { return move_to(x0, y0).line_to(x1, y1); }
  Path& rect(float x, float y, float w, float h) {
    return move_to(x, y).line_to(x + w, y).line_to(x + w, y + h).line_to(x, y + h).close();
  }
  // Part of an ellipse from angle a0 to a1 (radians, point = centre + (rx cos a, ry sin a), so angles
  // grow clockwise on screen). connect draws a line from the current point to the start of the arc.
  Path& arc(float cx, float cy, float rx, float ry, float a0, float a1, bool connect = false) {
    auto P = [&](float a) { return Vec2(cx + rx * std::cos(a), cy + ry * std::sin(a)); };
    auto T = [&](float a) { return Vec2(-rx * std::sin(a), ry * std::cos(a)); };
    int n = std::max(1, (int)std::ceil(std::fabs(a1 - a0) / (PI * 0.5f) - 1e-3f));
    float da = (a1 - a0) / (float)n, k = (4.0f / 3.0f) * std::tan(da * 0.25f);
    bool has_point = !verbs.empty() && verbs.back() != Verb::Close;
    if (connect && has_point) line_to(P(a0));
    else move_to(P(a0));
    for (int i = 0; i < n; ++i) {
      float t0 = a0 + da * (float)i, t1 = i + 1 == n ? a1 : t0 + da;
      cubic_to(P(t0) + T(t0) * k, P(t1) - T(t1) * k, P(t1));
    }
    return *this;
  }
  Path& ellipse(float cx, float cy, float rx, float ry) { return arc(cx, cy, rx, ry, 0, TAU).close(); }
  Path& circle(float cx, float cy, float r) { return ellipse(cx, cy, r, r); }
  Path& round_rect(float x, float y, float w, float h, float r) {
    r = std::max(0.0f, std::min(r, 0.5f * std::min(w, h)));
    if (r <= 0) return rect(x, y, w, h);
    move_to(x + r, y).line_to(x + w - r, y);
    arc(x + w - r, y + r, r, r, -PI * 0.5f, 0, true).line_to(x + w, y + h - r);
    arc(x + w - r, y + h - r, r, r, 0, PI * 0.5f, true).line_to(x + r, y + h);
    arc(x + r, y + h - r, r, r, PI * 0.5f, PI, true).line_to(x, y + r);
    arc(x + r, y + r, r, r, PI, PI * 1.5f, true);
    return close();
  }
  Path& polygon(const std::vector<Vec2>& p, bool closed = true) {
    for (size_t i = 0; i < p.size(); ++i) { if (i == 0) move_to(p[i]); else line_to(p[i]); }
    if (closed && !p.empty()) close();
    return *this;
  }
  // A star with `points` tips. rotation 0 puts the first tip straight up.
  Path& star(float cx, float cy, int points, float r_outer, float r_inner, float rotation = 0) {
    points = std::max(2, points);
    for (int i = 0; i < points * 2; ++i) {
      float a = rotation - PI * 0.5f + PI * (float)i / (float)points, r = i % 2 == 0 ? r_outer : r_inner;
      Vec2 p(cx + r * std::cos(a), cy + r * std::sin(a));
      if (i == 0) move_to(p); else line_to(p);
    }
    return close();
  }
  Path& add(const Path& o) {
    verbs.insert(verbs.end(), o.verbs.begin(), o.verbs.end());
    pts.insert(pts.end(), o.pts.begin(), o.pts.end());
    return *this;
  }
  Path& add(const Path& o, const Affine& m) {
    verbs.insert(verbs.end(), o.verbs.begin(), o.verbs.end());
    for (Vec2 p : o.pts) pts.push_back(m.apply(p));
    return *this;
  }
  Path transformed(const Affine& m) const { Path r; r.add(*this, m); return r; }
};

struct Polyline {
  std::vector<Vec2> p;
  bool closed = false;
};

// Turns curves into straight pieces that stay within `tol` of the true curve, after mapping by m.
inline std::vector<Polyline> flatten(const Path& path, const Affine& m = Affine(), float tol = 0.02f) {
  std::vector<Polyline> out;
  size_t pi = 0;
  Vec2 cur(0, 0), start(0, 0);
  bool open = false;
  tol = std::max(tol, 1e-4f);
  auto begin = [&](Vec2 p) { out.emplace_back(); out.back().p.push_back(p); open = true; start = p; cur = p; };
  for (Verb v : path.verbs) {
    if (v == Verb::Move) {
      begin(m.apply(path.pts[pi++]));
    } else if (v == Verb::Line) {
      Vec2 p = m.apply(path.pts[pi++]);
      if (!open) begin(cur);
      out.back().p.push_back(p);
      cur = p;
    } else if (v == Verb::Quad) {
      Vec2 c = m.apply(path.pts[pi]), p = m.apply(path.pts[pi + 1]);
      pi += 2;
      if (!open) begin(cur);
      float dd = length(cur - c * 2.0f + p);
      int n = clampi((int)std::ceil(std::sqrt(dd / (4.0f * tol))), 1, 400);
      for (int i = 1; i <= n; ++i) {
        float t = (float)i / (float)n, u = 1 - t;
        out.back().p.push_back(i == n ? p : cur * (u * u) + c * (2 * u * t) + p * (t * t));
      }
      cur = p;
    } else if (v == Verb::Cubic) {
      Vec2 c1 = m.apply(path.pts[pi]), c2 = m.apply(path.pts[pi + 1]), p = m.apply(path.pts[pi + 2]);
      pi += 3;
      if (!open) begin(cur);
      float dd = std::max(length(cur - c1 * 2.0f + c2), length(c1 - c2 * 2.0f + p));
      int n = clampi((int)std::ceil(std::sqrt(0.75f * dd / tol)), 1, 400);
      for (int i = 1; i <= n; ++i) {
        float t = (float)i / (float)n, u = 1 - t;
        out.back().p.push_back(i == n ? p : cur * (u * u * u) + c1 * (3 * u * u * t) + c2 * (3 * u * t * t) + p * (t * t * t));
      }
      cur = p;
    } else if (open) {
      out.back().closed = true;
      cur = start;
      open = false;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------------------------
// Strokes
// ---------------------------------------------------------------------------------------------
enum class Cap { Butt, Round, Square };
enum class Join { Miter, Round, Bevel };

struct StrokeStyle {
  float width = 1;
  Cap cap = Cap::Butt;
  Join join = Join::Miter;
  float miter_limit = 4;     // a miter longer than this many half-widths becomes a bevel
  std::vector<float> dash;   // on, off, on, off ... lengths; empty draws a solid line
  float dash_offset = 0;
  StrokeStyle() = default;
  StrokeStyle(float w, Cap c = Cap::Butt, Join j = Join::Miter) : width(w), cap(c), join(j) {}
};

namespace impl {
inline float cross2(Vec2 a, Vec2 b) { return a.x * b.y - a.y * b.x; }

// Adds one closed piece of a stroke. Every piece is given the same turning direction, so that
// overlapping pieces add up under the non-zero rule instead of cancelling.
inline void emit_piece(Path& out, std::vector<Vec2>& poly) {
  if (poly.size() < 3) return;
  double a = 0;
  for (size_t i = 0; i < poly.size(); ++i) {
    Vec2 u = poly[i], v = poly[(i + 1) % poly.size()];
    a += (double)u.x * v.y - (double)v.x * u.y;
  }
  if (a == 0) return;
  if (a > 0) std::reverse(poly.begin(), poly.end());
  out.move_to(poly[0]);
  for (size_t i = 1; i < poly.size(); ++i) out.line_to(poly[i]);
  out.close();
}

// Outline of one polyline. Segments are trimmed on the inside of each corner so that neighbours meet
// edge to edge; the outside of the corner gets a wedge (miter, round or bevel). Pieces that only
// touch give exact coverage, which is what keeps curved strokes smooth.
inline void stroke_polyline(const std::vector<Vec2>& in, bool closed, const StrokeStyle& st, float tol, Path& out) {
  float h = 0.5f * st.width;
  std::vector<Vec2> p;
  for (Vec2 q : in)
    if (p.empty() || length(q - p.back()) > 1e-6f) p.push_back(q);
  if (closed && p.size() > 1 && length(p.front() - p.back()) <= 1e-6f) p.pop_back();
  if (p.size() < 3) closed = false;
  size_t n = p.size();
  if (n == 0 || h <= 0) return;
  float step = 2.0f * std::acos(1.0f - std::min(0.5f, tol / h));
  step = clampf(step, 0.02f, PI / 4);
  std::vector<Vec2> poly;
  // Points on the circle around c, starting after c + v0 and turning by ang.
  auto arc = [&](Vec2 c, Vec2 v0, float ang) {
    int k = std::max(1, (int)std::ceil(std::fabs(ang) / step));
    for (int i = 1; i <= k; ++i) {
      float a = ang * (float)i / (float)k, cs = std::cos(a), sn = std::sin(a);
      poly.push_back(c + Vec2(v0.x * cs - v0.y * sn, v0.x * sn + v0.y * cs));
    }
  };
  if (n == 1) {  // a dot
    if (st.cap == Cap::Round) {
      poly.clear();
      poly.push_back(p[0] + Vec2(h, 0));
      arc(p[0], Vec2(h, 0), TAU);
      poly.pop_back();
      emit_piece(out, poly);
    } else if (st.cap == Cap::Square) {
      poly = {p[0] + Vec2(-h, -h), p[0] + Vec2(h, -h), p[0] + Vec2(h, h), p[0] + Vec2(-h, h)};
      emit_piece(out, poly);
    }
    return;
  }
  size_t nseg = closed ? n : n - 1;
  std::vector<Vec2> dir(nseg);
  std::vector<float> len(nseg);
  for (size_t i = 0; i < nseg; ++i) {
    Vec2 d = p[(i + 1) % n] - p[i];
    len[i] = length(d);
    dir[i] = d / len[i];
  }
  struct Corner { bool has = false; float side = 0, inset = 0; };
  std::vector<Corner> corner(n);
  for (size_t v = closed ? 0 : 1; v < (closed ? n : n - 1); ++v) {
    size_t a = (v + nseg - 1) % nseg, b = v % nseg;
    float cr = cross2(dir[a], dir[b]), dt = dot(dir[a], dir[b]), ang = std::atan2(cr, dt);
    Corner& c = corner[v];
    c.has = true;
    c.side = cr > 0 ? 1.0f : -1.0f;
    float inset = h * std::tan(std::fabs(ang) * 0.5f);
    if (std::fabs(ang) < 3.0f && inset <= 0.5f * std::min(len[a], len[b])) c.inset = inset;
    if (std::fabs(cr) < 1e-7f && dt > 0) continue;  // straight on: nothing to fill
    float s = -c.side;
    Vec2 n0 = perp(dir[a]) * (s * h), n1 = perp(dir[b]) * (s * h);
    poly.clear();
    poly.push_back(p[v]);
    poly.push_back(p[v] + n0);
    if (st.join == Join::Round) {
      arc(p[v], n0, ang);
    } else {
      float ch = std::cos(ang * 0.5f);
      if (st.join == Join::Miter && ch > 1e-3f && 1.0f / ch <= st.miter_limit) poly.push_back(p[v] + normalize(n0 + n1) * (h / ch));
      poly.push_back(p[v] + n1);
    }
    emit_piece(out, poly);
  }
  for (size_t i = 0; i < nseg; ++i) {
    Vec2 A = p[i], B = p[(i + 1) % n], d = dir[i], nn = perp(d) * h;
    Vec2 aL = A + nn, aR = A - nn, bL = B + nn, bR = B - nn;
    const Corner& ca = corner[i];
    const Corner& cb = corner[(i + 1) % n];
    if (ca.has && ca.inset > 0) { if (ca.side > 0) aL += d * ca.inset; else aR += d * ca.inset; }
    if (cb.has && cb.inset > 0) { if (cb.side > 0) bL -= d * cb.inset; else bR -= d * cb.inset; }
    poly = {aL, bL, B, bR, aR, A};
    emit_piece(out, poly);
  }
  if (!closed && st.cap != Cap::Butt) {
    Vec2 A = p[0], d0 = dir[0], n0 = perp(d0) * h, B = p[n - 1], d1 = dir[nseg - 1], n1 = perp(d1) * h;
    if (st.cap == Cap::Square) {
      poly = {A + n0, A - n0, A - n0 - d0 * h, A + n0 - d0 * h};
      emit_piece(out, poly);
      poly = {B - n1, B + n1, B + n1 + d1 * h, B - n1 + d1 * h};
      emit_piece(out, poly);
    } else {
      poly.clear(); poly.push_back(A + n0); arc(A, n0, PI);
      emit_piece(out, poly);
      poly.clear(); poly.push_back(B - n1); arc(B, -n1, PI);
      emit_piece(out, poly);
    }
  }
}

// Cuts a polyline into the "on" pieces of a dash pattern.
inline void dash_polyline(const std::vector<Vec2>& p, const std::vector<float>& pat, float offset, std::vector<std::vector<Vec2>>& out) {
  size_t np = pat.size();
  float total = 0;
  for (float v : pat) total += std::max(0.0f, v);
  if (np == 0 || total <= 0 || p.empty()) { out.push_back(p); return; }
  float period = total * (np % 2 ? 2.0f : 1.0f);
  float off = std::fmod(offset, period);
  if (off < 0) off += period;
  size_t idx = 0;
  while (off >= std::max(0.0f, pat[idx % np]) && idx < 4 * np + 4) { off -= std::max(0.0f, pat[idx % np]); ++idx; }
  float rem = std::max(1e-4f, pat[idx % np] - off);
  bool on = idx % 2 == 0;
  std::vector<Vec2> cur;
  if (on) cur.push_back(p[0]);
  for (size_t i = 0; i + 1 < p.size(); ++i) {
    Vec2 a = p[i], b = p[i + 1];
    float L = length(b - a), pos = 0;
    if (L <= 0) continue;
    while (L - pos > rem) {
      pos += rem;
      cur.push_back(a + (b - a) * (pos / L));
      if (on) { out.push_back(cur); cur.clear(); }
      on = !on;
      ++idx;
      rem = std::max(1e-4f, pat[idx % np]);
    }
    rem -= L - pos;
    if (on) cur.push_back(b);
  }
  if (on && !cur.empty()) out.push_back(cur);
}
}  // namespace impl

// The outline of a stroke as a path to fill, in the same coordinates as the path given.
inline Path stroke_path(const Path& path, const StrokeStyle& st, float tol = 0.02f) {
  Path out;
  if (!(st.width > 0)) return out;
  for (Polyline& pl : flatten(path, Affine(), tol)) {
    if (st.dash.empty()) { impl::stroke_polyline(pl.p, pl.closed, st, tol, out); continue; }
    if (pl.closed && !pl.p.empty()) pl.p.push_back(pl.p.front());
    std::vector<std::vector<Vec2>> pieces;
    impl::dash_polyline(pl.p, st.dash, st.dash_offset, pieces);
    for (const auto& piece : pieces) impl::stroke_polyline(piece, false, st, tol, out);
  }
  return out;
}

// Total length of a path.
inline float path_length2d(const Path& path, float tol = 0.02f) {
  double len = 0;
  for (Polyline& pl : flatten(path, Affine(), tol)) {
    if (pl.closed && !pl.p.empty()) pl.p.push_back(pl.p.front());
    for (size_t i = 0; i + 1 < pl.p.size(); ++i) len += length(pl.p[i + 1] - pl.p[i]);
  }
  return (float)len;
}
// The part of a path between fractions u0 and u1 of its length, as open lines. Stroke the result
// with u1 growing from 0 to 1 and the line draws itself on.
inline Path trim_path(const Path& path, float u0, float u1, float tol = 0.02f) {
  Path out;
  std::vector<Polyline> polys = flatten(path, Affine(), tol);
  double total = 0;
  for (Polyline& pl : polys) {
    if (pl.closed && !pl.p.empty()) pl.p.push_back(pl.p.front());
    for (size_t i = 0; i + 1 < pl.p.size(); ++i) total += length(pl.p[i + 1] - pl.p[i]);
  }
  u0 = saturate(u0); u1 = saturate(u1);
  if (total <= 0 || u1 <= u0) return out;
  double lo = u0 * total, hi = u1 * total, at = 0;
  for (const Polyline& pl : polys) {
    bool pen = false;
    for (size_t i = 0; i + 1 < pl.p.size(); ++i) {
      Vec2 a = pl.p[i], b = pl.p[i + 1];
      double L = length(b - a), s0 = std::max(lo, at), s1 = std::min(hi, at + L);
      if (L > 0 && s1 > s0) {
        Vec2 q0 = a + (b - a) * (float)((s0 - at) / L), q1 = s1 >= at + L ? b : a + (b - a) * (float)((s1 - at) / L);
        if (!pen) { out.move_to(q0); pen = true; }
        out.line_to(q1);
      } else {
        pen = false;
      }
      at += L;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------------------------
// Paints
// ---------------------------------------------------------------------------------------------
struct Stop {
  float t;
  Color c;
};

struct Paint {
  enum class Kind { Solid, Linear, Radial, Pattern };
  Kind kind = Kind::Solid;
  Color color;              // solid colour; for a pattern its alpha scales the image
  Vec2 p0, p1;              // linear: start and end. radial: p0 is the centre
  float radius = 1;         // radial: where the last stop sits
  std::vector<Stop> stops;  // sorted by t in 0..1
  const Image* image = nullptr;
  Affine image_inv;         // user space to image pixels
  bool image_display = false;

  Paint() = default;
  Paint(Color c) : color(c) {}
  Paint(Vec3 linear) : color(linear) {}
  static Paint linear(Vec2 a, Vec2 b, std::vector<Stop> s) {
    Paint p; p.kind = Kind::Linear; p.p0 = a; p.p1 = b; p.stops = std::move(s);
    return p;
  }
  static Paint linear(Vec2 a, Vec2 b, Color ca, Color cb) { return linear(a, b, {{0, ca}, {1, cb}}); }
  static Paint radial(Vec2 centre, float r, std::vector<Stop> s) {
    Paint p; p.kind = Kind::Radial; p.p0 = centre; p.radius = r; p.stops = std::move(s);
    return p;
  }
  static Paint radial(Vec2 centre, float r, Color inner, Color outer) { return radial(centre, r, {{0, inner}, {1, outer}}); }

  static Vec4 premul(Color c) { return {c.r * c.a, c.g * c.a, c.b * c.a, c.a}; }
  // Premultiplied colour of the gradient at parameter t. The ends are exact.
  Vec4 ramp(float t) const {
    if (stops.empty()) return premul(color);
    if (!(t > stops.front().t)) return premul(stops.front().c);
    if (t >= stops.back().t) return premul(stops.back().c);
    size_t i = 1;
    while (i + 1 < stops.size() && stops[i].t < t) ++i;
    const Stop& s0 = stops[i - 1];
    const Stop& s1 = stops[i];
    float u = s1.t > s0.t ? (t - s0.t) / (s1.t - s0.t) : 1.0f, v = 1 - u;
    Vec4 a = premul(s0.c), b = premul(s1.c);
    return {a.x * v + b.x * u, a.y * v + b.y * u, a.z * v + b.z * u, a.w * v + b.w * u};
  }
  // Premultiplied colour at a point in user space.
  Vec4 at(Vec2 p) const {
    if (kind == Kind::Solid) return premul(color);
    if (kind == Kind::Linear) {
      Vec2 d = p1 - p0;
      float dd = dot(d, d);
      return ramp(dd > 0 ? dot(p - p0, d) / dd : 0.0f);
    }
    if (kind == Kind::Radial) return ramp(radius > 0 ? length(p - p0) / radius : 0.0f);
    if (!image || image->empty()) return {0, 0, 0, 0};
    // Bilinear lookup with the edge clamped. Four channels are taken as premultiplied linear RGBA.
    Vec2 q = image_inv.apply(p);
    const Image& im = *image;
    float fx = clampf(q.x - 0.5f, 0.0f, (float)(im.w - 1)), fy = clampf(q.y - 0.5f, 0.0f, (float)(im.h - 1));
    int x0 = (int)fx, y0 = (int)fy, x1 = std::min(x0 + 1, im.w - 1), y1 = std::min(y0 + 1, im.h - 1);
    float tx = fx - (float)x0, ty = fy - (float)y0;
    auto texel = [&](int x, int y) {
      const float* s = im.px(x, y);
      Vec4 v = im.c >= 3 ? Vec4(s[0], s[1], s[2], im.c >= 4 ? s[3] : 1.0f) : Vec4(s[0], s[0], s[0], 1.0f);
      if (image_display) { v.x = srgb_decode(v.x); v.y = srgb_decode(v.y); v.z = srgb_decode(v.z); }
      return v;
    };
    Vec4 a = texel(x0, y0), b = texel(x1, y0), c = texel(x0, y1), d = texel(x1, y1);
    auto mix = [&](float va, float vb, float vc, float vd) { return lk::lerp(lk::lerp(va, vb, tx), lk::lerp(vc, vd, tx), ty) * color.a; };
    return {mix(a.x, b.x, c.x, d.x), mix(a.y, b.y, c.y, d.y), mix(a.z, b.z, c.z, d.z), mix(a.w, b.w, c.w, d.w)};
  }
};

// ---------------------------------------------------------------------------------------------
// The canvas
// ---------------------------------------------------------------------------------------------
enum class Blend { Normal, Add, Multiply, Screen };
enum class FillRule { NonZero, EvenOdd };

// Coverage values for a box of pixels. Outside the box the coverage is zero.
struct Mask {
  int x0 = 0, y0 = 0, w = 0, h = 0;
  std::vector<float> a;
};

namespace impl {
// Blends premultiplied source s onto premultiplied destination d.
inline void blend_px(float* d, float sr, float sg, float sb, float sa, Blend mode) {
  if (mode == Blend::Normal) {
    float k = 1 - sa;
    d[0] = sr + d[0] * k; d[1] = sg + d[1] * k; d[2] = sb + d[2] * k; d[3] = sa + d[3] * k;
  } else if (mode == Blend::Add) {
    d[0] += sr; d[1] += sg; d[2] += sb; d[3] = std::min(1.0f, d[3] + sa);
  } else if (mode == Blend::Multiply) {
    float k = 1 - sa, j = 1 - d[3];
    d[0] = sr * d[0] + sr * j + d[0] * k; d[1] = sg * d[1] + sg * j + d[1] * k; d[2] = sb * d[2] + sb * j + d[2] * k;
    d[3] = sa + d[3] * k;
  } else {
    d[0] = sr + d[0] - sr * d[0]; d[1] = sg + d[1] - sg * d[1]; d[2] = sb + d[2] - sb * d[2];
    d[3] = sa + d[3] * (1 - sa);
  }
}

// Signed-area accumulation, the method font rasterisers use. Each edge adds, to the pixels of every
// row it crosses, the exact area lying to its right; a running sum along the row then gives the
// winding-weighted coverage of each pixel.
struct Accum {
  int w = 0, h = 0, stride = 0;
  std::vector<double> acc;
  void reset(int w_, int h_) { w = w_; h = h_; stride = w + 2; acc.assign((size_t)stride * (size_t)h, 0.0); }
  // One edge with y0 < y1 and both x within [0, w].
  void scan(double x0, double y0, double x1, double y1, double sign) {
    double dxdy = (x1 - x0) / (y1 - y0);
    int ya = std::max(0, (int)std::floor(y0)), yb = std::min(h, (int)std::ceil(y1));
    for (int y = ya; y < yb; ++y) {
      double ty0 = std::max((double)y, y0), ty1 = std::min((double)y + 1.0, y1), dy = ty1 - ty0;
      if (dy <= 0) continue;
      double xa = x0 + dxdy * (ty0 - y0), xb = x0 + dxdy * (ty1 - y0);
      if (xa > xb) std::swap(xa, xb);
      xa = std::min((double)w, std::max(0.0, xa));
      xb = std::min((double)w, std::max(0.0, xb));
      double d = dy * sign;
      double* row = &acc[(size_t)y * (size_t)stride];
      double xaf = std::floor(xa), xbc = std::ceil(xb);
      int xi = (int)xaf, xe = (int)xbc;
      if (xe <= xi + 1) {
        double xm = 0.5 * (xa + xb) - xaf;
        row[xi] += d - d * xm;
        row[xi + 1] += d * xm;
      } else {
        double s = 1.0 / (xb - xa), x0f = xa - xaf, a0 = 0.5 * s * (1 - x0f) * (1 - x0f);
        double x1f = xb - xbc + 1, am = 0.5 * s * x1f * x1f;
        row[xi] += d * a0;
        if (xe == xi + 2) {
          row[xi + 1] += d * (1 - a0 - am);
        } else {
          double a1 = s * (1.5 - x0f);
          row[xi + 1] += d * (a1 - a0);
          for (int k = xi + 2; k < xe - 1; ++k) row[k] += d * s;
          double a2 = a1 + (double)(xe - xi - 3) * s;
          row[xe - 1] += d * (1 - a2 - am);
        }
        row[xe] += d * am;
      }
    }
  }
  // Any edge, in buffer coordinates. Parts left of the buffer are pushed onto its left side, where
  // they still cover every pixel of the row; parts right of it cover nothing and are dropped.
  void line(double ax, double ay, double bx, double by) {
    if (ay == by) return;
    double sign = 1;
    if (ay > by) { std::swap(ax, bx); std::swap(ay, by); sign = -1; }
    if (by <= 0 || ay >= (double)h) return;
    double dxdy = (bx - ax) / (by - ay);
    if (ay < 0) { ax -= ay * dxdy; ay = 0; }
    if (by > (double)h) { bx -= (by - (double)h) * dxdy; by = (double)h; }
    double W = (double)w, ts[4];
    int n = 0;
    ts[n++] = 0;
    if ((ax < 0) != (bx < 0)) ts[n++] = (0 - ax) / (bx - ax);
    if ((ax > W) != (bx > W)) ts[n++] = (W - ax) / (bx - ax);
    if (n == 3 && ts[1] > ts[2]) std::swap(ts[1], ts[2]);
    ts[n++] = 1;
    for (int i = 0; i + 1 < n; ++i) {
      double t0 = ts[i], t1 = ts[i + 1];
      if (t1 <= t0) continue;
      double sx0 = ax + (bx - ax) * t0, sy0 = ay + (by - ay) * t0, sx1 = ax + (bx - ax) * t1, sy1 = ay + (by - ay) * t1;
      if (sy1 <= sy0) continue;
      double mx = 0.5 * (sx0 + sx1);
      if (mx >= W) continue;
      if (mx <= 0) sx0 = sx1 = 0;
      scan(sx0, sy0, sx1, sy1, sign);
    }
  }
};
}  // namespace impl

// A picture being drawn: premultiplied scene-linear RGBA floats.
class Canvas {
 public:
  int w = 0, h = 0;

  Canvas() = default;
  Canvas(int w_, int h_) { resize(w_, h_); }
  void resize(int w_, int h_) {
    w = std::max(0, w_); h = std::max(0, h_);
    surf_.assign(1, Surface());
    surf_[0].d.assign((size_t)w * (size_t)h * 4, 0.0f);
    st_ = State();
    saved_.clear();
  }
  void clear(Color c = Color(0, 0, 0, 0)) {
    Vec4 v = Paint::premul(c);
    std::vector<float>& d = surf_.back().d;
    for (size_t i = 0; i + 3 < d.size(); i += 4) { d[i] = v.x; d[i + 1] = v.y; d[i + 2] = v.z; d[i + 3] = v.w; }
    surf_.back().touch(0, 0, w, h);
  }
  // Pixels per design pixel when a layout is drawn for a 1080-line frame. Sizes multiplied by this
  // keep their proportion at any frame size, which is what the title helpers do.
  float unit() const { return (float)h / 1080.0f; }
  // Premultiplied RGBA of the bottom surface.
  const float* pixel(int x, int y) const { return &surf_[0].d[((size_t)y * (size_t)w + (size_t)x) * 4]; }
  float alpha(int x, int y) const { return pixel(x, y)[3]; }
  // The box of pixels that drawing has reached so far; everything outside it is still empty.
  void drawn_box(int& x0, int& y0, int& x1, int& y1) const {
    const Surface& s = surf_[0];
    x0 = std::max(0, s.x0); y0 = std::max(0, s.y0); x1 = std::min(w, s.x1); y1 = std::min(h, s.y1);
    if (x1 <= x0 || y1 <= y0) x0 = y0 = x1 = y1 = 0;
  }
  // Four channels: premultiplied linear RGBA.
  Image to_image() const {
    Image im(w, h, 4);
    im.d = surf_[0].d;
    return im;
  }

  // Drawing state: transform, clip, opacity and blend mode. save() and restore() nest.
  void save() { saved_.push_back(st_); }
  void restore() { if (!saved_.empty()) { st_ = saved_.back(); saved_.pop_back(); } }
  const Affine& transform() const { return st_.m; }
  void set_transform(const Affine& m) { st_.m = m; }
  void concat(const Affine& m) { st_.m = st_.m * m; }
  void translate(float x, float y) { concat(Affine::translate(x, y)); }
  void scale(float sx, float sy) { concat(Affine::scale(sx, sy)); }
  void scale(float s) { concat(Affine::scale(s)); }
  void rotate(float radians) { concat(Affine::rotate(radians)); }
  void set_alpha(float a) { st_.alpha = a; }
  float alpha() const { return st_.alpha; }
  void set_blend(Blend b) { st_.blend = b; }
  // Curves are flattened to within this many pixels. The default is far below what the eye can see.
  void set_tolerance(float pixels) { tol_ = std::max(1e-3f, pixels); }
  // The same tolerance in user units under the current transform.
  float user_tolerance() const { return tol_ / std::max(1e-6f, st_.m.scale_factor()); }

  // Fills a path. Open sub-paths are closed for filling.
  void fill(const Path& path, const Paint& paint, FillRule rule = FillRule::NonZero) {
    Mask m;
    if (coverage(path, rule, m)) shade(m, paint);
  }
  void stroke(const Path& path, const Paint& paint, const StrokeStyle& style) {
    fill(stroke_path(path, style, user_tolerance()), paint);
  }
  void stroke(const Path& path, const Paint& paint, float width) { stroke(path, paint, StrokeStyle(width)); }
  void fill_rect(float x, float y, float rw, float rh, const Paint& paint) { Path p; p.rect(x, y, rw, rh); fill(p, paint); }

  // Restricts later drawing to the inside of a path, within the clip already set. restore() undoes it.
  void clip(const Path& path, FillRule rule = FillRule::NonZero) {
    auto m = std::make_shared<Mask>();
    coverage(path, rule, *m);
    st_.clip = m;
  }
  void clip_rect(float x, float y, float rw, float rh) { Path p; p.rect(x, y, rw, rh); clip(p); }

  // Layers: push_layer() starts a transparent sheet that receives all drawing; pop_layer() lays it
  // onto what is below with an opacity and a blend mode. blur() softens the sheet on top.
  void push_layer() {
    surf_.emplace_back();
    surf_.back().d.assign((size_t)w * (size_t)h * 4, 0.0f);
  }
  void pop_layer(float opacity = 1, Blend mode = Blend::Normal) {
    if (surf_.size() < 2) return;
    Surface top = std::move(surf_.back());
    surf_.pop_back();
    if (top.x1 <= top.x0 || top.y1 <= top.y0 || opacity <= 0) return;
    Surface& dst = surf_.back();
    parallel_for(top.y0, top.y1, [&](int y, int) {
      for (int x = top.x0; x < top.x1; ++x) {
        const float* s = &top.d[((size_t)y * (size_t)w + (size_t)x) * 4];
        if (s[3] <= 0 && s[0] == 0 && s[1] == 0 && s[2] == 0) continue;
        impl::blend_px(&dst.d[((size_t)y * (size_t)w + (size_t)x) * 4], s[0] * opacity, s[1] * opacity, s[2] * opacity, s[3] * opacity, mode);
      }
    }, 32);
    dst.touch(top.x0, top.y0, top.x1, top.y1);
  }
  // Gaussian blur of the top sheet. sigma is in user units and follows the current scale.
  void blur(float sigma) {
    Surface& s = surf_.back();
    float sg = sigma * st_.m.scale_factor();
    if (!(sg > 0.05f) || s.x1 <= s.x0 || s.y1 <= s.y0) return;
    int R = (int)std::ceil(sg * 3.0f);
    std::vector<float> k((size_t)R + 1);
    double sum = 0;
    for (int i = 0; i <= R; ++i) { k[(size_t)i] = std::exp(-0.5f * (float)(i * i) / (sg * sg)); sum += (i == 0 ? 1.0 : 2.0) * k[(size_t)i]; }
    for (float& v : k) v = (float)(v / sum);
    int sx0 = s.x0, sx1 = s.x1, sy0 = s.y0, sy1 = s.y1;  // where there is something to blur
    int bx0 = std::max(0, sx0 - R), bx1 = std::min(w, sx1 + R), by0 = std::max(0, sy0 - R), by1 = std::min(h, sy1 + R);
    int bw = bx1 - bx0;
    std::vector<float> tmp((size_t)bw * (size_t)(sy1 - sy0) * 4, 0.0f);
    parallel_for(sy0, sy1, [&](int y, int) {
      for (int x = bx0; x < bx1; ++x) {
        float acc[4] = {0, 0, 0, 0};
        for (int i = std::max(sx0, x - R); i < std::min(sx1, x + R + 1); ++i) {
          const float* p = &s.d[((size_t)y * (size_t)w + (size_t)i) * 4];
          float kw = k[(size_t)std::abs(i - x)];
          acc[0] += p[0] * kw; acc[1] += p[1] * kw; acc[2] += p[2] * kw; acc[3] += p[3] * kw;
        }
        float* o = &tmp[((size_t)(y - sy0) * (size_t)bw + (size_t)(x - bx0)) * 4];
        o[0] = acc[0]; o[1] = acc[1]; o[2] = acc[2]; o[3] = acc[3];
      }
    }, 8);
    parallel_for(by0, by1, [&](int y, int) {
      for (int x = bx0; x < bx1; ++x) {
        float acc[4] = {0, 0, 0, 0};
        for (int i = std::max(sy0, y - R); i < std::min(sy1, y + R + 1); ++i) {
          const float* p = &tmp[((size_t)(i - sy0) * (size_t)bw + (size_t)(x - bx0)) * 4];
          float kw = k[(size_t)std::abs(i - y)];
          acc[0] += p[0] * kw; acc[1] += p[1] * kw; acc[2] += p[2] * kw; acc[3] += p[3] * kw;
        }
        float* o = &s.d[((size_t)y * (size_t)w + (size_t)x) * 4];
        o[0] = acc[0]; o[1] = acc[1]; o[2] = acc[2]; o[3] = acc[3];
      }
    }, 8);
    s.touch(bx0, by0, bx1, by1);
  }
  // A soft copy of a shape underneath whatever is drawn next: a shadow (Normal) or a glow (Add).
  void soft_shape(const Path& path, Color color, float sigma, Vec2 offset = Vec2(0, 0), Blend mode = Blend::Normal) {
    push_layer();
    save();
    st_.m = Affine::translate(offset.x * st_.m.scale_factor(), offset.y * st_.m.scale_factor()) * st_.m;
    st_.alpha = 1;
    fill(path, color);
    restore();
    blur(sigma);
    pop_layer(st_.alpha, mode);
  }

  // Draws an image with its top-left pixel corner at the origin of m (image pixels to user space).
  // A 4-channel image is premultiplied linear RGBA; set display_encoded for sRGB-encoded pictures.
  void draw_image(const Image& img, const Affine& m = Affine(), float opacity = 1, bool display_encoded = false) {
    if (img.empty()) return;
    Paint p;
    p.kind = Paint::Kind::Pattern;
    p.image = &img;
    p.image_inv = m.inverse();
    p.image_display = display_encoded;
    p.color.a = opacity;
    Path r;
    r.rect(0, 0, (float)img.w, (float)img.h);
    fill(r.transformed(m), p);
  }

  // Coverage of a path under the current transform and clip. False when nothing is covered.
  bool coverage(const Path& path, FillRule rule, Mask& out) const {
    out = Mask();
    std::vector<Polyline> polys = flatten(path, st_.m, tol_);
    double minx = 1e30, miny = 1e30, maxx = -1e30, maxy = -1e30;
    for (const Polyline& pl : polys)
      for (Vec2 p : pl.p) {
        if (!std::isfinite(p.x) || !std::isfinite(p.y)) return false;
        minx = std::min(minx, (double)p.x); maxx = std::max(maxx, (double)p.x);
        miny = std::min(miny, (double)p.y); maxy = std::max(maxy, (double)p.y);
      }
    if (!(minx < maxx) || !(miny < maxy)) return false;
    int cx0 = 0, cy0 = 0, cx1 = w, cy1 = h;
    if (st_.clip) {
      cx0 = st_.clip->x0; cy0 = st_.clip->y0; cx1 = cx0 + st_.clip->w; cy1 = cy0 + st_.clip->h;
    }
    int x0 = (int)std::max((double)cx0, std::floor(minx)), x1 = (int)std::min((double)cx1, std::ceil(maxx));
    int y0 = (int)std::max((double)cy0, std::floor(miny)), y1 = (int)std::min((double)cy1, std::ceil(maxy));
    if (x1 <= x0 || y1 <= y0) return false;
    impl::Accum ac;
    ac.reset(x1 - x0, y1 - y0);
    for (const Polyline& pl : polys) {
      size_t n = pl.p.size();
      if (n < 2) continue;
      for (size_t i = 0; i < n; ++i) {
        Vec2 a = pl.p[i], b = pl.p[(i + 1) % n];
        ac.line((double)a.x - x0, (double)a.y - y0, (double)b.x - x0, (double)b.y - y0);
      }
    }
    out.x0 = x0; out.y0 = y0; out.w = x1 - x0; out.h = y1 - y0;
    out.a.resize((size_t)out.w * (size_t)out.h);
    const Mask* cl = st_.clip.get();
    for (int y = 0; y < out.h; ++y) {
      const double* row = &ac.acc[(size_t)y * (size_t)ac.stride];
      float* o = &out.a[(size_t)y * (size_t)out.w];
      const float* c = cl ? &cl->a[(size_t)(y + y0 - cl->y0) * (size_t)cl->w + (size_t)(x0 - cl->x0)] : nullptr;
      double s = 0;
      for (int x = 0; x < out.w; ++x) {
        s += row[x];
        double v = std::fabs(s);
        if (rule == FillRule::EvenOdd) { v = std::fmod(v, 2.0); if (v > 1) v = 2 - v; }
        else if (v > 1) v = 1;
        if (v < 1e-9) v = 0;
        o[x] = c ? (float)v * c[x] : (float)v;
      }
    }
    return true;
  }
  // Paints through a coverage mask with the current opacity and blend mode.
  void shade(const Mask& m, const Paint& paint) {
    if (m.w <= 0 || m.h <= 0) return;
    Surface& s = surf_.back();
    Affine inv = st_.m.inverse();
    bool solid = paint.kind == Paint::Kind::Solid;
    Vec4 sc = Paint::premul(paint.color);
    float alpha = st_.alpha;
    Blend mode = st_.blend;
    auto row = [&](int yy, int) {
      int y = m.y0 + yy;
      const float* cov = &m.a[(size_t)yy * (size_t)m.w];
      float* d = &s.d[((size_t)y * (size_t)w + (size_t)m.x0) * 4];
      for (int xx = 0; xx < m.w; ++xx, d += 4) {
        float k = cov[xx] * alpha;
        if (k <= 0) continue;
        Vec4 c = solid ? sc : paint.at(inv.apply(Vec2((float)(m.x0 + xx) + 0.5f, (float)y + 0.5f)));
        impl::blend_px(d, c.x * k, c.y * k, c.z * k, c.w * k, mode);
      }
    };
    if ((long)m.w * m.h >= 100000) parallel_for(0, m.h, row, 16);
    else for (int yy = 0; yy < m.h; ++yy) row(yy, 0);
    s.touch(m.x0, m.y0, m.x0 + m.w, m.y0 + m.h);
  }

 private:
  struct Surface {
    std::vector<float> d;
    int x0 = INT_MAX, y0 = INT_MAX, x1 = INT_MIN, y1 = INT_MIN;  // box that has been drawn into
    void touch(int ax0, int ay0, int ax1, int ay1) {
      x0 = std::min(x0, ax0); y0 = std::min(y0, ay0); x1 = std::max(x1, ax1); y1 = std::max(y1, ay1);
    }
  };
  struct State {
    Affine m;
    std::shared_ptr<const Mask> clip;
    float alpha = 1;
    Blend blend = Blend::Normal;
  };
  std::vector<Surface> surf_;
  State st_;
  std::vector<State> saved_;
  float tol_ = 0.02f;
};

// ---------------------------------------------------------------------------------------------
// Compositing onto film frames
// ---------------------------------------------------------------------------------------------
namespace impl {
inline Vec3 blend_rgb(Vec3 d, Vec3 s, float a, Blend mode) {
  if (mode == Blend::Normal) return s + d * (1 - a);
  if (mode == Blend::Add) return d + s;
  if (mode == Blend::Multiply) return s * d + d * (1 - a);
  return s + d - s * d;
}
}  // namespace impl

// Lays a canvas over a display image: sRGB-encoded RGB in [0, 1], which is what a grade returns.
// The picture is decoded, blended in linear light and encoded again. Pixels the canvas left empty
// are not touched at all.
inline void over(Image& display, const Canvas& c, float opacity = 1, Blend mode = Blend::Normal) {
  if (display.c < 3) return;
  int X0, Y0, W, H;
  c.drawn_box(X0, Y0, W, H);
  W = std::min(display.w, W); H = std::min(display.h, H);
  parallel_for(Y0, H, [&](int y, int) {
    for (int x = X0; x < W; ++x) {
      const float* s = c.pixel(x, y);
      if (s[3] <= 0 && s[0] == 0 && s[1] == 0 && s[2] == 0) continue;
      float* d = display.px(x, y);
      Vec3 out = impl::blend_rgb(srgb_decode(Vec3(d[0], d[1], d[2])), Vec3(s[0], s[1], s[2]) * opacity, s[3] * opacity, mode);
      out = srgb_encode(out);
      d[0] = out.x; d[1] = out.y; d[2] = out.z;
    }
  }, 16);
}
// The same for a scene-linear frame, before the look. `white` is the scene value that canvas white
// should take, so that titles can sit at a chosen exposure under the tone curve.
inline void over_linear(Image& frame, const Canvas& c, float opacity = 1, Blend mode = Blend::Normal, float white = 1) {
  if (frame.c < 3) return;
  int X0, Y0, W, H;
  c.drawn_box(X0, Y0, W, H);
  W = std::min(frame.w, W); H = std::min(frame.h, H);
  parallel_for(Y0, H, [&](int y, int) {
    for (int x = X0; x < W; ++x) {
      const float* s = c.pixel(x, y);
      if (s[3] <= 0 && s[0] == 0 && s[1] == 0 && s[2] == 0) continue;
      float* d = frame.px(x, y);
      Vec3 out = impl::blend_rgb(Vec3(d[0], d[1], d[2]), Vec3(s[0], s[1], s[2]) * (opacity * white), s[3] * opacity, mode);
      d[0] = out.x; d[1] = out.y; d[2] = out.z;
    }
  }, 16);
}
// A canvas alone as a display image over a background colour. For looking at a drawing.
inline Image flatten_to_display(const Canvas& c, Color background = Color(0, 0, 0, 1)) {
  Image out(c.w, c.h, 3);
  Vec3 bg = srgb_encode(Vec3(background.r, background.g, background.b));
  for (int y = 0; y < c.h; ++y)
    for (int x = 0; x < c.w; ++x) out.set(x, y, bg);
  over(out, c);
  return out;
}

// ---------------------------------------------------------------------------------------------
// Fonts
// ---------------------------------------------------------------------------------------------
namespace impl {
// The parts of a TrueType file that drawing text needs. Every read is checked against the file size,
// so a damaged file gives empty glyphs, not a crash.
struct Ttf {
  std::vector<uint8_t> d;
  uint32_t glyf = 0, loca = 0, hmtx = 0, cmap = 0, kern = 0;
  int cmap_format = 0, kern_pairs = 0, upem = 1000, glyphs = 0, hmetrics = 0, loca_long = 0;
  float ascent = 0.8f, descent = 0.2f, line_gap = 0.1f, cap = 0.7f, xh = 0.5f;

  uint32_t u8(size_t o) const { return o < d.size() ? d[o] : 0u; }
  uint32_t u16(size_t o) const { return o + 1 < d.size() ? ((uint32_t)d[o] << 8) | d[o + 1] : 0u; }
  int i16(size_t o) const { return (int16_t)u16(o); }
  uint32_t u32(size_t o) const { return (u16(o) << 16) | u16(o + 2); }
  uint32_t table(uint32_t dir, const char* tag, uint32_t* len = nullptr) const {
    uint32_t n = u16(dir + 4);
    for (uint32_t i = 0; i < n; ++i) {
      size_t rec = (size_t)dir + 12 + 16 * (size_t)i;
      if (rec + 16 > d.size()) break;
      if (std::memcmp(&d[rec], tag, 4) == 0) { if (len) *len = u32(rec + 12); return u32(rec + 8); }
    }
    return 0;
  }
  bool parse() {
    uint32_t dir = 0, tag = u32(0);
    if (tag == 0x74746366u) { dir = u32(12); tag = u32(dir); }  // a collection: take its first font
    if (tag != 0x00010000u && tag != 0x74727565u) return false; // 'OTTO' (CFF outlines) lands here
    uint32_t head = table(dir, "head"), maxp = table(dir, "maxp"), hhea = table(dir, "hhea"), os2len = 0;
    uint32_t os2 = table(dir, "OS/2", &os2len), cm = table(dir, "cmap"), kn = table(dir, "kern");
    glyf = table(dir, "glyf"); loca = table(dir, "loca"); hmtx = table(dir, "hmtx");
    if (!head || !maxp || !hhea || !glyf || !loca || !hmtx || !cm) return false;
    upem = (int)u16(head + 18);
    if (upem <= 0) return false;
    loca_long = i16(head + 50);
    glyphs = (int)u16(maxp + 4);
    hmetrics = (int)u16(hhea + 34);
    ascent = (float)i16(hhea + 4) / (float)upem;
    descent = -(float)i16(hhea + 6) / (float)upem;
    line_gap = (float)i16(hhea + 8) / (float)upem;
    // Character map: a 32-bit table (format 12) when there is one, otherwise the 16-bit format 4.
    uint32_t nt = u16(cm + 2);
    int best = 0;
    for (uint32_t i = 0; i < nt; ++i) {
      uint32_t pid = u16(cm + 4 + 8 * i), eid = u16(cm + 6 + 8 * i), off = cm + u32(cm + 8 + 8 * i), fmt = u16(off);
      int score = 0;
      if (fmt == 12 && ((pid == 3 && eid == 10) || pid == 0)) score = 4;
      else if (fmt == 4 && pid == 3 && eid == 1) score = 3;
      else if (fmt == 4 && pid == 0) score = 2;
      if (score > best) { best = score; cmap = off; cmap_format = (int)fmt; }
    }
    if (!best) return false;
    // Kerning: the first horizontal format 0 sub-table of a version 0 'kern' table.
    if (kn && u16(kn) == 0) {
      uint32_t ntab = u16(kn + 2), o = kn + 4;
      for (uint32_t i = 0; i < ntab && i < 16; ++i) {
        uint32_t len = u16(o + 2), cov = u16(o + 4);
        if ((cov >> 8) == 0 && (cov & 1) && !(cov & 6)) { kern = o + 14; kern_pairs = (int)u16(o + 6); break; }
        if (len == 0) break;
        o += len;
      }
    }
    if (os2 && os2len >= 90 && u16(os2) >= 2 && i16(os2 + 88) > 0) {
      cap = (float)i16(os2 + 88) / (float)upem;
      xh = (float)i16(os2 + 86) / (float)upem;
    } else {
      int gh = glyph('H'), gx = glyph('x');
      uint32_t oh = glyph_offset(gh), ox = glyph_offset(gx);
      cap = oh ? (float)i16(oh + 8) / (float)upem : 0.7f * ascent;
      xh = ox ? (float)i16(ox + 8) / (float)upem : 0.7f * cap;
    }
    return true;
  }
  int glyph(uint32_t cp) const {
    if (cmap_format == 12) {
      uint32_t n = u32(cmap + 12), lo = 0, hi = n;
      while (lo < hi) {
        uint32_t mid = (lo + hi) / 2, g = cmap + 16 + 12 * mid;
        if (cp > u32(g + 4)) lo = mid + 1;
        else if (cp < u32(g)) hi = mid;
        else return (int)(u32(g + 8) + (cp - u32(g)));
      }
      return 0;
    }
    if (cp > 0xffff) return 0;
    uint32_t segx2 = u16(cmap + 6), nseg = segx2 / 2, lo = 0, hi = nseg;
    while (lo < hi) {  // first segment whose end code is not below cp
      uint32_t mid = (lo + hi) / 2;
      if (u16(cmap + 14 + 2 * mid) < cp) lo = mid + 1; else hi = mid;
    }
    if (lo >= nseg) return 0;
    uint32_t start = u16(cmap + 16 + segx2 + 2 * lo), delta = u16(cmap + 16 + 2 * segx2 + 2 * lo);
    uint32_t ro_at = cmap + 16 + 3 * segx2 + 2 * lo, ro = u16(ro_at);
    if (cp < start) return 0;
    if (ro == 0) return (int)((cp + delta) & 0xffff);
    uint32_t g = u16(ro_at + ro + 2 * (cp - start));
    return g ? (int)((g + delta) & 0xffff) : 0;
  }
  // Where a glyph's data starts, or 0 for a glyph with no outline.
  uint32_t glyph_offset(int g) const {
    if (g < 0 || g >= glyphs) return 0;
    uint32_t a = loca_long ? u32(loca + 4 * (uint32_t)g) : 2 * u16(loca + 2 * (uint32_t)g);
    uint32_t b = loca_long ? u32(loca + 4 * (uint32_t)g + 4) : 2 * u16(loca + 2 * (uint32_t)g + 2);
    return b > a ? glyf + a : 0;
  }
  float advance(int g) const {
    if (g < 0 || g >= glyphs || hmetrics <= 0) return 0;
    return (float)u16(hmtx + 4 * (uint32_t)std::min(g, hmetrics - 1)) / (float)upem;
  }
  float kerning(int a, int b) const {
    uint32_t key = ((uint32_t)a << 16) | (uint32_t)b;
    int lo = 0, hi = kern_pairs;
    while (lo < hi) {
      int mid = (lo + hi) / 2;
      uint32_t k = u32(kern + 6 * (uint32_t)mid);
      if (k < key) lo = mid + 1;
      else if (k > key) hi = mid;
      else return (float)i16(kern + 6 * (uint32_t)mid + 4) / (float)upem;
    }
    return 0;
  }
  // Appends the outline of a glyph, mapped by m from font units. Composite glyphs recurse.
  void outline(int g, const Affine& m, Path& out, int depth = 0) const {
    uint32_t p = glyph_offset(g);
    if (!p || depth > 6) return;
    int nc = i16(p);
    if (nc < 0) {
      uint32_t q = p + 10;
      for (int guard = 0; guard < 64; ++guard) {
        uint32_t flags = u16(q), gi = u16(q + 2);
        q += 4;
        float dx = 0, dy = 0;
        if (flags & 1) { if (flags & 2) { dx = (float)i16(q); dy = (float)i16(q + 2); } q += 4; }
        else { if (flags & 2) { dx = (float)(int8_t)u8(q); dy = (float)(int8_t)u8(q + 1); } q += 2; }
        Affine cm;
        auto f214 = [&](uint32_t o) { return (float)i16(o) / 16384.0f; };
        if (flags & 0x08) { cm.a = cm.d = f214(q); q += 2; }
        else if (flags & 0x40) { cm.a = f214(q); cm.d = f214(q + 2); q += 4; }
        else if (flags & 0x80) { cm.a = f214(q); cm.b = f214(q + 2); cm.c = f214(q + 4); cm.d = f214(q + 6); q += 8; }
        cm.e = dx; cm.f = dy;
        outline((int)gi, m * cm, out, depth + 1);
        if (!(flags & 0x20)) break;
      }
      return;
    }
    if (nc == 0) return;
    uint32_t npts = u16(p + 10 + 2 * (uint32_t)(nc - 1)) + 1;
    uint32_t q = p + 10 + 2 * (uint32_t)nc;
    q += 2 + u16(q);  // skip the hinting program
    if (npts > 20000) return;
    std::vector<uint8_t> fl(npts);
    for (uint32_t i = 0; i < npts;) {
      uint8_t f = (uint8_t)u8(q++);
      fl[i++] = f;
      if (f & 8) { uint32_t rep = u8(q++); while (rep-- && i < npts) fl[i++] = f; }
    }
    std::vector<Vec2> pt(npts);
    int v = 0;
    for (uint32_t i = 0; i < npts; ++i) {
      if (fl[i] & 2) { int dv = (int)u8(q++); v += (fl[i] & 16) ? dv : -dv; }
      else if (!(fl[i] & 16)) { v += i16(q); q += 2; }
      pt[i].x = (float)v;
    }
    v = 0;
    for (uint32_t i = 0; i < npts; ++i) {
      if (fl[i] & 4) { int dv = (int)u8(q++); v += (fl[i] & 32) ? dv : -dv; }
      else if (!(fl[i] & 32)) { v += i16(q); q += 2; }
      pt[i].y = (float)v;
    }
    uint32_t first = 0;
    for (int c = 0; c < nc; ++c) {
      uint32_t last = u16(p + 10 + 2 * (uint32_t)c);
      if (last >= npts || last < first) break;
      uint32_t n = last - first + 1;
      if (n >= 2) {
        // Quadratic contours: two off-curve points in a row imply an on-curve point half way.
        auto P = [&](uint32_t k) { return pt[first + k % n]; };
        auto ON = [&](uint32_t k) { return (fl[first + k % n] & 1) != 0; };
        Vec2 start;
        uint32_t k0 = 0, count = n;
        if (ON(0)) { start = P(0); k0 = 1; count = n - 1; }
        else if (ON(n - 1)) { start = P(n - 1); k0 = 0; count = n - 1; }
        else { start = (P(n - 1) + P(0)) * 0.5f; }
        out.move_to(m.apply(start));
        Vec2 ctl;
        bool has = false;
        for (uint32_t j = 0; j < count; ++j) {
          Vec2 pp = P(k0 + j);
          if (ON(k0 + j)) {
            if (has) out.quad_to(m.apply(ctl), m.apply(pp)); else out.line_to(m.apply(pp));
            has = false;
          } else {
            if (has) out.quad_to(m.apply(ctl), m.apply((ctl + pp) * 0.5f));
            ctl = pp;
            has = true;
          }
        }
        if (has) out.quad_to(m.apply(ctl), m.apply(start));
        out.close();
      }
      first = last + 1;
    }
  }
};

// The built-in typeface: a geometric sans drawn as centre lines and stroked with a round pen.
// It covers ASCII (except ` { }), common punctuation and symbols, and the accented letters of
// western European languages.
// Units: cap height 100, x-height 70, ascender 104, descender -30, y up. Commands: M move, L line,
// Q quadratic (control, end), A arc as a new stroke and a arc continuing the stroke (centre, radii,
// from and to in degrees, anticlockwise positive), O whole ellipse, D dot, Z close.
struct Skel { uint32_t cp; float lsb, rsb; const char* d; };
inline const std::vector<Skel>& skeletons() {
  static const std::vector<Skel> t = {
      {' ', 0, 38, ""},
      {'A', 6, 6, "M 0 0 L 39 100 L 78 0 M 13.3 34 L 64.7 34"},
      {'B', 17, 9, "M 0 0 L 0 100 L 27 100 a 27 76 25 24 90 -90 L 0 52 M 27 52 a 29 26 27 26 90 -90 L 0 0"},
      {'C', 11, 8, "A 46 50 46 51.5 48 312"},
      {'D', 17, 11, "M 0 0 L 0 100 L 26 100 a 26 50 46 50 90 -90 Z"},
      {'E', 17, 8, "M 52 100 L 0 100 L 0 0 L 52 0 M 0 52 L 46 52"},
      {'F', 17, 6, "M 50 100 L 0 100 L 0 0 M 0 52 L 44 52"},
      {'G', 11, 13, "A 46 50 46 51.5 48 360 L 54 50"},
      {'H', 17, 17, "M 0 0 L 0 100 M 66 0 L 66 100 M 0 52 L 66 52"},
      {'I', 18, 18, "M 0 0 L 0 100"},
      {'J', 7, 17, "M 36 100 L 36 26 a 12 26 24 27.5 0 -150"},
      {'K', 17, 5, "M 0 0 L 0 100 M 58 100 L 0 38 M 18 57.2 L 62 0"},
      {'L', 17, 5, "M 0 100 L 0 0 L 48 0"},
      {'M', 17, 17, "M 0 0 L 0 100 L 42 22 L 84 100 L 84 0"},
      {'N', 17, 17, "M 0 0 L 0 100 L 68 0 L 68 100"},
      {'O', 11, 11, "O 47 50 47 51.5"},
      {'P', 17, 7, "M 0 0 L 0 100 L 27 100 a 27 73 27 27 90 -90 L 0 46"},
      {'Q', 11, 11, "O 47 50 47 51.5 M 60 22 L 92 -8"},
      {'R', 17, 6, "M 0 0 L 0 100 L 27 100 a 27 74 26 26 90 -90 L 0 48 M 27 48 L 56 0"},
      {'S', 9, 9, "A 26 75.75 23 25.75 35 270 a 26 24.25 26 25.75 90 -145"},
      {'T', 5, 5, "M 0 100 L 64 100 M 32 100 L 32 0"},
      {'U', 16, 16, "M 0 100 L 0 32 a 32 32 32 33.5 180 360 L 64 100"},
      {'V', 5, 5, "M 0 100 L 37 0 L 74 100"},
      {'W', 5, 5, "M 0 100 L 26 0 L 52 100 L 78 0 L 104 100"},
      {'X', 6, 6, "M 2 100 L 64 0 M 62 100 L 0 0"},
      {'Y', 5, 5, "M 0 100 L 33 46 L 66 100 M 33 46 L 33 0"},
      {'Z', 8, 8, "M 2 100 L 60 100 L 0 0 L 62 0"},
      {'a', 10, 15, "O 31 35 31 36.2 M 62 70 L 62 0"},
      {'b', 15, 10, "M 0 104 L 0 0 O 31 35 31 36.2"},
      {'c', 10, 6, "A 31 35 31 36.2 45 315"},
      {'d', 10, 15, "O 31 35 31 36.2 M 62 104 L 62 0"},
      {'e', 10, 9, "M 0 35 L 62 35 a 31 35 31 36.2 0 318"},
      {'f', 6, 2, "M 12 0 L 12 84 a 30 84 18 20 180 60 M 0 70 L 30 70"},
      {'g', 10, 15, "O 31 35 31 36.2 M 62 70 L 62 -6 a 34 -6 28 24 0 -150"},
      {'h', 15, 15, "M 0 104 L 0 0 M 0 44 a 25 44 25 27.2 180 0 L 50 0"},
      {'i', 15, 15, "M 0 0 L 0 70 D 0 96"},
      {'j', -9, 15, "M 14 70 L 14 -8 a -6 -8 20 22 0 -110 D 14 96"},
      {'k', 15, 4, "M 0 104 L 0 0 M 46 70 L 0 26 M 16 41.3 L 50 0"},
      {'l', 15, 15, "M 0 104 L 0 0"},
      {'m', 15, 15, "M 0 70 L 0 0 M 0 46 a 22 46 22 25.2 180 0 L 44 0 M 44 46 a 66 46 22 25.2 180 0 L 88 0"},
      {'n', 15, 15, "M 0 70 L 0 0 M 0 44 a 25 44 25 27.2 180 0 L 50 0"},
      {'o', 10, 10, "O 31 35 31 36.2"},
      {'p', 15, 10, "M 0 70 L 0 -30 O 31 35 31 36.2"},
      {'q', 10, 15, "O 31 35 31 36.2 M 62 70 L 62 -30"},
      {'r', 15, 3, "M 0 70 L 0 0 M 0 44 a 24 44 24 27.2 180 50"},
      {'s', 8, 8, "A 21 53.1 19 18.1 30 270 a 21 16.9 21 18.1 90 -150"},
      {'t', 5, 3, "M 12 96 L 12 18 a 30 18 18 19.2 180 290 M 0 70 L 30 70"},
      {'u', 15, 15, "M 0 70 L 0 26 a 25 26 25 27.2 180 360 M 50 70 L 50 0"},
      {'v', 5, 5, "M 0 70 L 28 0 L 56 70"},
      {'w', 5, 5, "M 0 70 L 21 0 L 42 70 L 63 0 L 84 70"},
      {'x', 6, 6, "M 0 70 L 50 0 M 50 70 L 0 0"},
      {'y', 5, 5, "M 0 70 L 28 0 M 56 70 L 16 -30"},
      {'z', 8, 8, "M 2 70 L 48 70 L 0 0 L 50 0"},
      {'0', 11, 11, "O 28 50 28 51.5"},
      {'1', 11, 11, "M 0 74 L 30 100 L 30 0"},
      {'2', 11, 11, "A 28 72 27 29.5 165 -45 L 0 0 L 56 0"},
      {'3', 11, 11, "A 27 76.25 24 25.25 150 -90 a 27 24.75 27 26.25 90 -150"},
      {'4', 11, 11, "M 44 0 L 44 100 L 0 30 L 60 30"},
      {'5', 11, 11, "M 52 100 L 9 100 L 4.55 51.9 a 26 31 28 32.5 140 -150"},
      {'6', 11, 11, "O 28 31 28 32.5 M 42 100 Q 1 72 0 31"},
      {'7', 11, 11, "M 0 100 L 56 100 L 20 0"},
      {'8', 11, 11, "O 28 76.5 23 25 O 28 25 28 26.5"},
      {'9', 11, 11, "O 28 69 28 32.5 M 14 0 Q 55 28 56 69"},
      {'.', 13, 13, "D 0 2"},
      {',', 12, 12, "M 6 3 L 0 -17"},
      {':', 14, 14, "D 0 2 D 0 62"},
      {';', 12, 12, "D 6 62 M 6 3 L 0 -17"},
      {'!', 16, 16, "M 0 100 L 0 28 D 0 2"},
      {'?', 9, 9, "A 24 75.5 24 26 160 -60 Q 24 44 24 28 D 24 2"},
      {'-', 9, 9, "M 0 38 L 30 38"},
      {0x2013, 8, 8, "M 0 38 L 52 38"},
      {0x2014, 6, 6, "M 0 38 L 100 38"},
      {'_', 2, 2, "M 0 -14 L 60 -14"},
      {'\'', 12, 12, "M 0 104 L 0 78"},
      {'"', 12, 12, "M 0 104 L 0 78 M 20 104 L 20 78"},
      {0x2019, 10, 10, "M 6 104 L 0 80"},
      {0x2018, 10, 10, "M 0 104 L 6 80"},
      {0x201C, 10, 10, "M 0 104 L 6 80 M 20 104 L 26 80"},
      {0x201D, 10, 10, "M 6 104 L 0 80 M 26 104 L 20 80"},
      {'(', 12, 8, "M 20 112 Q -8 42 20 -28"},
      {')', 8, 12, "M 0 112 Q 28 42 0 -28"},
      {'[', 14, 8, "M 18 112 L 0 112 L 0 -28 L 18 -28"},
      {']', 8, 14, "M 0 112 L 18 112 L 18 -28 L 0 -28"},
      {'/', 6, 6, "M 44 112 L 0 -20"},
      {'\\', 6, 6, "M 0 112 L 44 -20"},
      {'|', 16, 16, "M 0 112 L 0 -28"},
      {'+', 10, 10, "M 0 46 L 56 46 M 28 74 L 28 18"},
      {'=', 10, 10, "M 0 58 L 56 58 M 0 34 L 56 34"},
      {'<', 10, 10, "M 50 74 L 0 42 L 50 10"},
      {'>', 10, 10, "M 0 74 L 50 42 L 0 10"},
      {'*', 8, 8, "M 20 96 L 20 64 M 6.1 88 L 33.9 72 M 6.1 72 L 33.9 88"},
      {'#', 8, 8, "M 18 96 L 10 4 M 46 96 L 38 4 M 2 66 L 56 66 M 0 34 L 54 34"},
      {'%', 9, 9, "O 15 79 15 19 O 71 21 15 19 M 68 100 L 18 0"},
      {'&', 10, 6, "M 66 0 L 20 64 Q 8 82 20 95 Q 31 106 43 95 Q 54 82 36 62 L 14 42 Q -4 24 6 10 Q 18 -8 40 2 Q 56 12 64 44"},
      {'@', 10, 10, "O 50 40 20 22 M 70 62 L 70 30 Q 71 15 86 16 Q 96 17 98.9 20.8 a 50 40 52 56 -20 300"},
      {'$', 9, 9, "A 26 75.75 23 25.75 35 270 a 26 24.25 26 25.75 90 -145 M 26 114 L 26 -14"},
      {'~', 10, 10, "M 0 38 Q 13 54 27 42 Q 41 30 54 46"},
      {'^', 10, 10, "M 0 60 L 22 100 L 44 60"},
      {0x00A9, 10, 10, "O 50 50 50 51.5 A 50 50 24 26 50 310"},
      {0x00B7, 14, 14, "D 0 40"},
      {0x2022, 12, 12, "O 4 40 4 4"},
      {0x2026, 13, 13, "D 0 2 D 30 2 D 60 2"},
      {0x00B0, 8, 8, "O 13 87 13 13"},
      {0x00D7, 10, 10, "M 0 66 L 48 18 M 48 66 L 0 18"},
      {0x2192, 8, 8, "M 0 40 L 84 40 M 60 62 L 84 40 L 60 18"},
      {0x2190, 8, 8, "M 84 40 L 0 40 M 24 62 L 0 40 L 24 18"},
  };
  return t;
}

inline float parse_num(const char*& s) {
  while (*s == ' ') ++s;
  bool neg = false;
  if (*s == '-') { neg = true; ++s; }
  double v = 0;
  while (*s >= '0' && *s <= '9') v = v * 10 + (*s++ - '0');
  if (*s == '.') {
    ++s;
    double f = 0.1;
    while (*s >= '0' && *s <= '9') { v += (*s++ - '0') * f; f *= 0.1; }
  }
  return (float)(neg ? -v : v);
}
inline Path parse_skeleton(const char* s) {
  Path p;
  while (*s) {
    while (*s == ' ') ++s;
    char cmd = *s;
    if (!cmd) break;
    ++s;
    if (cmd == 'M') { float x = parse_num(s), y = parse_num(s); p.move_to(x, y); }
    else if (cmd == 'L') { float x = parse_num(s), y = parse_num(s); p.line_to(x, y); }
    else if (cmd == 'Q') { float cx = parse_num(s), cy = parse_num(s), x = parse_num(s), y = parse_num(s); p.quad_to(cx, cy, x, y); }
    else if (cmd == 'A' || cmd == 'a') {
      float cx = parse_num(s), cy = parse_num(s), rx = parse_num(s), ry = parse_num(s), a0 = parse_num(s), a1 = parse_num(s);
      p.arc(cx, cy, rx, ry, radians(a0), radians(a1), cmd == 'a');
    } else if (cmd == 'O') { float cx = parse_num(s), cy = parse_num(s), rx = parse_num(s), ry = parse_num(s); p.ellipse(cx, cy, rx, ry); }
    else if (cmd == 'D') { float x = parse_num(s), y = parse_num(s); p.circle(x, y, 2.0f); }
    else if (cmd == 'Z') p.close();
  }
  return p;
}

struct Builtin {
  std::vector<uint32_t> cps;   // glyph g (from 1) draws cps[g - 1]; glyph 0 is the missing-glyph box
  std::vector<Path> skel;      // by glyph, shifted so that x = 0 is the pen position
  std::vector<float> adv;      // by glyph, in skeleton units at the regular weight
  std::vector<std::pair<uint32_t, float>> kern;  // (left code << 16 | right code) sorted, skeleton units
};
inline const Builtin& builtin() {
  static const Builtin b = [] {
    Builtin r;
    auto add = [&](uint32_t cp, float lsb, float rsb, const char* d) {
      Path p = parse_skeleton(d);
      float lo = 1e9f, hi = -1e9f;
      for (const Polyline& pl : flatten(p, Affine(), 0.05f))
        for (Vec2 q : pl.p) { lo = std::min(lo, q.x); hi = std::max(hi, q.x); }
      if (lo > hi) lo = hi = 0;
      float adv = lsb + (hi - lo) + rsb, shift = lsb - lo;
      if (cp >= '0' && cp <= '9') {  // figures share one width so that counters do not jitter
        adv = 78;
        shift = 0.5f * (78 - (hi - lo)) - lo + (cp == '1' ? 4.0f : 0.0f);
      }
      r.cps.push_back(cp);
      r.skel.push_back(p.transformed(Affine::translate(shift, 0)));
      r.adv.push_back(adv);
    };
    r.skel.push_back(parse_skeleton("M 10 0 L 10 100 L 58 100 L 58 0 Z"));
    r.adv.push_back(68);
    for (const Skel& s : skeletons()) add(s.cp, s.lsb, s.rsb, s.d);
    r.cps.insert(r.cps.begin(), 0);  // keep cps aligned with glyph numbers
    // Accented letters are a base letter with a mark set above it (or below, for the cedilla).
    struct Accent { uint32_t cp; char base, mark; };
    static const Accent accents[] = {
        {0xE1, 'a', 'a'}, {0xE0, 'a', 'g'}, {0xE2, 'a', 'c'}, {0xE4, 'a', 'd'}, {0xE3, 'a', 't'}, {0xE5, 'a', 'r'}, {0xE9, 'e', 'a'},
        {0xE8, 'e', 'g'}, {0xEA, 'e', 'c'}, {0xEB, 'e', 'd'}, {0xED, 'i', 'a'}, {0xEC, 'i', 'g'}, {0xEE, 'i', 'c'}, {0xEF, 'i', 'd'},
        {0xF3, 'o', 'a'}, {0xF2, 'o', 'g'}, {0xF4, 'o', 'c'}, {0xF6, 'o', 'd'}, {0xF5, 'o', 't'}, {0xF8, 'o', 's'}, {0xFA, 'u', 'a'},
        {0xF9, 'u', 'g'}, {0xFB, 'u', 'c'}, {0xFC, 'u', 'd'}, {0xF1, 'n', 't'}, {0xE7, 'c', 'y'}, {0xFD, 'y', 'a'}, {0xFF, 'y', 'd'},
        {0x161, 's', 'v'}, {0x17E, 'z', 'v'}, {0x10D, 'c', 'v'}, {0xC1, 'A', 'a'}, {0xC0, 'A', 'g'}, {0xC2, 'A', 'c'}, {0xC4, 'A', 'd'},
        {0xC3, 'A', 't'}, {0xC5, 'A', 'r'}, {0xC9, 'E', 'a'}, {0xC8, 'E', 'g'}, {0xCA, 'E', 'c'}, {0xCB, 'E', 'd'}, {0xCD, 'I', 'a'},
        {0xCC, 'I', 'g'}, {0xCE, 'I', 'c'}, {0xCF, 'I', 'd'}, {0xD3, 'O', 'a'}, {0xD2, 'O', 'g'}, {0xD4, 'O', 'c'}, {0xD6, 'O', 'd'},
        {0xD5, 'O', 't'}, {0xD8, 'O', 's'}, {0xDA, 'U', 'a'}, {0xD9, 'U', 'g'}, {0xDB, 'U', 'c'}, {0xDC, 'U', 'd'}, {0xD1, 'N', 't'},
        {0xC7, 'C', 'y'}, {0x160, 'S', 'v'}, {0x17D, 'Z', 'v'}, {0x10C, 'C', 'v'}};
    for (const Accent& a : accents) {
      size_t g = 0;
      for (size_t i = 1; i < r.cps.size(); ++i)
        if (r.cps[i] == (uint32_t)a.base) g = i;
      if (!g) continue;
      bool lower = a.base >= 'a';
      Path base = r.skel[g];
      float lo = 1e9f, hi = -1e9f;
      for (const Polyline& pl : flatten(base, Affine(), 0.05f))
        for (Vec2 q : pl.p) { lo = std::min(lo, q.x); hi = std::max(hi, q.x); }
      float cx = 0.5f * (lo + hi), top = lower ? 70.0f : 100.0f;
      if (a.base == 'i') base = parse_skeleton("M 0 0 L 0 70").transformed(Affine::translate(cx, 0));  // no dot under a mark
      const char* m = a.mark == 'a' ? "M -5 0 L 9 15" : a.mark == 'g' ? "M 5 0 L -9 15" : a.mark == 'c' ? "M -13 0 L 0 13 L 13 0"
                    : a.mark == 'v' ? "M -13 13 L 0 0 L 13 13" : a.mark == 'd' ? "D -11 6 D 11 6" : a.mark == 't' ? "M -15 3 Q -8 14 0 7 Q 8 0 15 11"
                    : a.mark == 'r' ? "O 0 9 8 8" : a.mark == 'y' ? "M 1 -3 Q 12 -14 -5 -22" : "";
      if (a.mark == 's') base.move_to(lo + 0.1f * (hi - lo), -7).line_to(hi - 0.1f * (hi - lo), top + 7);
      else base.add(parse_skeleton(m), Affine::translate(cx, a.mark == 'y' ? 0.0f : top + 14));
      r.cps.push_back(a.cp);
      r.skel.push_back(base);
      r.adv.push_back(r.adv[g]);
    }
    const char* k =
        "AV-12 AW-8 AY-13 AT-11 VA-12 WA-8 YA-13 TA-11 LT-12 LV-11 LY-13 LW-7 PA-9 FA-8 To-11 Ta-11 Te-11 Tc-11 "
        "Ts-9 Tr-7 Tu-7 Ty-7 Tw-6 Tv-6 Vo-7 Va-7 Ve-7 Yo-11 Ya-11 Ye-11 Wo-4 Wa-4 We-4 AO-3 OA-3 AC-3 AG-3 AQ-3 "
        "DA-3 OV-3 VO-3 OY-4 YO-4 OT-3 TO-3 r.-8 r,-8 P.-13 P,-13 F.-11 F,-11 T.-9 T,-9 V.-11 V,-11 Y.-13 Y,-13 "
        "W.-7 W,-7 av-2 va-2 ov-2 vo-2 ev-2 ve-2 ay-2 oy-2 ey-2 KO-4 Ko-4 RT-3 RV-3 RY-4 fo-2 fa-2 fe-2 ko-2 "
        "ke-2 ya-2 yo-2 ye-2 wa-1 wo-1 we-1 LO-3 Av-6 Aw-4 Ay-6 ";
    while (*k) {
      while (*k == ' ') ++k;
      if (!k[0] || !k[1]) break;
      uint32_t key = ((uint32_t)(uint8_t)k[0] << 16) | (uint32_t)(uint8_t)k[1];
      k += 2;
      r.kern.emplace_back(key, parse_num(k));
    }
    std::sort(r.kern.begin(), r.kern.end());
    return r;
  }();
  return b;
}
inline constexpr float kSkelEm = 0.0066f;  // ems per skeleton unit: caps are 0.66 em between centre lines
}  // namespace impl

// A typeface: the built-in one, or a TrueType file. Cheap to copy. Metrics are in ems.
class Font {
 public:
  // The built-in sans at regular weight.
  Font() = default;
  // The built-in sans. weight is the pen width as a fraction of the cap height:
  // 0.065 light, 0.10 regular, 0.13 medium, 0.16 bold.
  static Font builtin(float weight = 0.10f) {
    Font f;
    f.weight_ = clampf(weight, 0.02f, 0.3f);
    return f;
  }
  // Loads a TrueType file (.ttf, or the first face of a .ttc). On failure, including OpenType
  // files with CFF outlines, the result is the built-in font and loaded() is false.
  static Font load(const std::string& path) {
    Font f;
    FILE* fp = std::fopen(path.c_str(), "rb");
    if (!fp) return f;
    auto t = std::make_shared<impl::Ttf>();
    uint8_t buf[65536];
    size_t n;
    while ((n = std::fread(buf, 1, sizeof(buf), fp)) > 0) t->d.insert(t->d.end(), buf, buf + n);
    std::fclose(fp);
    if (t->parse()) { f.ttf_ = t; f.file_ = path; }
    return f;
  }
  // The first of the given file names found in the usual font folders. See find_font_file.
  static Font find(const std::vector<std::string>& names);

  bool loaded() const { return ttf_ != nullptr; }
  bool is_builtin() const { return ttf_ == nullptr; }
  const std::string& file() const { return file_; }
  float weight() const { return weight_; }
  float units_per_em() const { return ttf_ ? (float)ttf_->upem : 1.0f / impl::kSkelEm; }
  float ascent() const { return ttf_ ? ttf_->ascent : 0.80f; }
  float descent() const { return ttf_ ? ttf_->descent : 0.24f; }
  float line_gap() const { return ttf_ ? ttf_->line_gap : 0.16f; }
  // Height of the capitals and of a lower-case x above the baseline.
  float cap_height() const { return ttf_ ? ttf_->cap : (100 + 100 * weight_) * impl::kSkelEm; }
  float x_height() const { return ttf_ ? ttf_->xh : (70 + 100 * weight_) * impl::kSkelEm; }

  // Glyph number for a Unicode character; 0 is the font's missing-glyph box.
  int glyph(uint32_t cp) const {
    if (ttf_) return ttf_->glyph(cp);
    const std::vector<uint32_t>& cps = impl::builtin().cps;
    for (size_t i = 1; i < cps.size(); ++i)
      if (cps[i] == cp) return (int)i;
    return 0;
  }
  // How far the pen moves after a glyph, in ems.
  float advance(int g) const {
    if (ttf_) return ttf_->advance(g);
    const impl::Builtin& b = impl::builtin();
    if (g < 0 || g >= (int)b.adv.size()) return 0;
    // Heavier pens need a little more room between letters, lighter ones a little less.
    return (b.adv[(size_t)g] + (b.cps[(size_t)g] == ' ' ? 0.0f : 0.7f * (100 * weight_ - 10))) * impl::kSkelEm;
  }
  // Adjustment between two glyphs, in ems. Negative pulls them together.
  float kern(int g0, int g1) const {
    if (ttf_) return ttf_->kerning(g0, g1);
    const impl::Builtin& b = impl::builtin();
    if (g0 <= 0 || g1 <= 0 || g0 >= (int)b.cps.size() || g1 >= (int)b.cps.size()) return 0;
    std::pair<uint32_t, float> key((b.cps[(size_t)g0] << 16) | b.cps[(size_t)g1], -1e9f);
    auto it = std::lower_bound(b.kern.begin(), b.kern.end(), key);
    return it != b.kern.end() && it->first == key.first ? it->second * impl::kSkelEm : 0.0f;
  }
  // Outline of a glyph at `size` pixels per em, y down, with the pen position at the origin and
  // the baseline on y = 0. tol is the flattening tolerance in pixels for the built-in font's pen.
  Path outline(int g, float size, float tol = 0.02f) const {
    Path out;
    if (ttf_) {
      float s = size / (float)ttf_->upem;
      ttf_->outline(g, Affine::scale(s, -s), out);
      return out;
    }
    const impl::Builtin& b = impl::builtin();
    if (g < 0 || g >= (int)b.skel.size()) return out;
    float s = size * impl::kSkelEm, w = 100 * weight_;
    Affine m = Affine::scale(s, -s) * Affine::translate(0.35f * (w - 10), 0);
    StrokeStyle st(w * s, Cap::Round, Join::Round);
    return stroke_path(b.skel[(size_t)g].transformed(m), st, tol);
  }

 private:
  std::shared_ptr<const impl::Ttf> ttf_;
  std::string file_;
  float weight_ = 0.10f;
};

// Looks for font files by name in the usual Linux and macOS font folders and returns the path of the
// first name that exists, or "" if none does. Names are file names with or without an extension
// ("DejaVuSans" or "DejaVuSans.ttf"), matched without regard to case, in order of preference.
inline std::string find_font_file(const std::vector<std::string>& names) {
  namespace fs = std::filesystem;
  std::vector<std::string> roots = {"/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts", "/System/Library/Fonts"};
  if (const char* home = std::getenv("HOME")) {
    roots.push_back(std::string(home) + "/.fonts");
    roots.push_back(std::string(home) + "/.local/share/fonts");
    roots.push_back(std::string(home) + "/Library/Fonts");
  }
  auto lower = [](std::string s) { for (char& ch : s) ch = (char)std::tolower((unsigned char)ch); return s; };
  std::vector<std::pair<std::string, std::string>> files;  // lower-case file name, full path
  for (const std::string& root : roots) {
    std::error_code ec;
    fs::recursive_directory_iterator it(root, fs::directory_options::skip_permission_denied, ec), end;
    for (; !ec && it != end; it.increment(ec)) {
      if (it.depth() > 6) it.disable_recursion_pending();
      std::error_code e2;
      if (!it->is_regular_file(e2)) continue;
      std::string ext = lower(it->path().extension().string());
      if (ext == ".ttf" || ext == ".ttc" || ext == ".otf") files.emplace_back(lower(it->path().filename().string()), it->path().string());
    }
  }
  std::sort(files.begin(), files.end());  // so the answer does not depend on directory order
  for (const std::string& want : names) {
    std::string w = lower(want);
    for (const auto& f : files) {
      const std::string& fn = f.first;
      if (fn == w || (fn.size() == w.size() + 4 && fn.compare(0, w.size(), w) == 0 && fn[w.size()] == '.')) return f.second;
    }
  }
  return "";
}
inline Font Font::find(const std::vector<std::string>& names) {
  for (const std::string& nm : names) {
    std::string p = find_font_file({nm});
    if (p.empty()) continue;
    Font f = load(p);
    if (f.loaded()) return f;
  }
  return Font();
}

// ---------------------------------------------------------------------------------------------
// Text layout
// ---------------------------------------------------------------------------------------------
enum class Align { Left, Center, Right };

struct TextStyle {
  Font font;
  float size = 48;           // pixels per em
  float tracking = 0;        // extra space after every glyph, in ems
  float line_height = 1.25f; // distance between baselines, in ems
  Align align = Align::Left; // which part of each line sits on the anchor's x
  float max_width = 0;       // wrap lines wider than this many pixels; 0 never wraps
  bool kerning = true;
  TextStyle() = default;
  TextStyle(const Font& f, float size_px, float tracking_em = 0, Align a = Align::Left) : font(f), size(size_px), tracking(tracking_em), align(a) {}
};

struct GlyphPos {
  uint32_t cp = 0;  // Unicode character
  int glyph = 0;    // glyph number in the font
  int line = 0;
  int ink = -1;     // position among the glyphs that leave a mark (spaces are -1); reveal order
  Vec2 pos;         // pen position relative to the anchor; y is the baseline
  float advance = 0;
};
struct TextLine {
  int first = 0, count = 0;
  float x = 0, y = 0, width = 0;
};
// Text made ready to draw. Positions are relative to an anchor: the first baseline is y = 0 and
// x = 0 is the left edge, centre or right edge of every line, as the alignment says.
struct TextLayout {
  Font font;
  float size = 0;
  std::vector<GlyphPos> glyphs;
  std::vector<TextLine> lines;
  float width = 0;   // widest line
  float height = 0;  // first baseline to last baseline
  int inked = 0;     // number of glyphs that leave a mark
  float cap() const { return font.cap_height() * size; }
  // Left edge of the block relative to the anchor.
  float left() const { float m = 0; for (const TextLine& l : lines) m = std::min(m, l.x); return m; }
};

inline std::vector<uint32_t> utf8_decode(const std::string& s) {
  std::vector<uint32_t> out;
  for (size_t i = 0; i < s.size();) {
    uint8_t c = (uint8_t)s[i];
    uint32_t cp = c;
    int extra = 0;
    if (c >= 0xf0) { cp = c & 0x07; extra = 3; }
    else if (c >= 0xe0) { cp = c & 0x0f; extra = 2; }
    else if (c >= 0xc0) { cp = c & 0x1f; extra = 1; }
    ++i;
    for (int k = 0; k < extra && i < s.size() && ((uint8_t)s[i] & 0xc0) == 0x80; ++k, ++i) cp = (cp << 6) | ((uint8_t)s[i] & 0x3f);
    out.push_back(cp);
  }
  return out;
}

namespace impl {
// Width of one line: advances plus kerning plus tracking between glyphs.
inline float line_width(const std::vector<uint32_t>& cps, const TextStyle& st) {
  float pen = 0;
  int prev = -1;
  for (size_t i = 0; i < cps.size(); ++i) {
    int g = st.font.glyph(cps[i]);
    if (prev >= 0) pen += ((st.kerning ? st.font.kern(prev, g) : 0.0f) + st.tracking) * st.size;
    pen += st.font.advance(g) * st.size;
    prev = g;
  }
  return pen;
}
}  // namespace impl

// Lays text out: UTF-8 in, glyph positions out. "\n" starts a new line.
inline TextLayout layout_text(const std::string& utf8, const TextStyle& st) {
  TextLayout L;
  L.font = st.font;
  L.size = st.size;
  std::vector<std::vector<uint32_t>> lines(1);
  for (uint32_t cp : utf8_decode(utf8)) {
    if (cp == '\n') lines.emplace_back();
    else if (cp != '\r') lines.back().push_back(cp == '\t' ? (uint32_t)' ' : cp);
  }
  if (st.max_width > 0) {  // greedy wrap at spaces
    std::vector<std::vector<uint32_t>> wrapped;
    for (const auto& para : lines) {
      std::vector<uint32_t> cur, word;
      auto flush_word = [&]() {
        if (word.empty()) return;
        std::vector<uint32_t> cand = cur;
        if (!cand.empty()) cand.push_back(' ');
        cand.insert(cand.end(), word.begin(), word.end());
        if (!cur.empty() && impl::line_width(cand, st) > st.max_width) { wrapped.push_back(cur); cur = word; }
        else cur = cand;
        word.clear();
      };
      for (uint32_t cp : para) { if (cp == ' ') flush_word(); else word.push_back(cp); }
      flush_word();
      wrapped.push_back(cur);
    }
    lines.swap(wrapped);
  }
  for (size_t li = 0; li < lines.size(); ++li) {
    TextLine tl;
    tl.first = (int)L.glyphs.size();
    tl.y = (float)li * st.line_height * st.size;
    float pen = 0;
    int prev = -1;
    for (uint32_t cp : lines[li]) {
      GlyphPos g;
      g.cp = cp;
      g.glyph = st.font.glyph(cp);
      g.line = (int)li;
      if (prev >= 0) pen += ((st.kerning ? st.font.kern(prev, g.glyph) : 0.0f) + st.tracking) * st.size;
      g.pos = Vec2(pen, tl.y);
      g.advance = st.font.advance(g.glyph) * st.size;
      if (cp != ' ' && cp != 0xa0) g.ink = L.inked++;
      pen += g.advance;
      prev = g.glyph;
      L.glyphs.push_back(g);
    }
    tl.count = (int)L.glyphs.size() - tl.first;
    tl.width = pen;
    tl.x = st.align == Align::Left ? 0.0f : st.align == Align::Center ? -0.5f * pen : -pen;
    for (int i = tl.first; i < tl.first + tl.count; ++i) L.glyphs[(size_t)i].pos.x += tl.x;
    L.width = std::max(L.width, pen);
    L.lines.push_back(tl);
  }
  L.height = L.lines.empty() ? 0.0f : L.lines.back().y;
  return L;
}
// Width in pixels of the widest line.
inline float text_width(const std::string& utf8, const TextStyle& st) { return layout_text(utf8, st).width; }

// Outline of one glyph of a layout, in the layout's coordinates. Move, scale or fade glyphs one by
// one by drawing these separately.
inline Path glyph_path(const TextLayout& L, size_t i, float tol = 0.02f) {
  const GlyphPos& g = L.glyphs[i];
  if (g.ink < 0) return Path();
  return L.font.outline(g.glyph, L.size, tol).transformed(Affine::translate(g.pos.x, g.pos.y));
}
// Outline of the whole text.
inline Path text_path(const TextLayout& L, float tol = 0.02f) {
  Path p;
  for (size_t i = 0; i < L.glyphs.size(); ++i) p.add(glyph_path(L, i, tol));
  return p;
}
// Draws a layout with its anchor at pos.
inline void draw_text(Canvas& c, const TextLayout& L, Vec2 pos, const Paint& paint) {
  c.save();
  c.translate(pos.x, pos.y);
  c.fill(text_path(L, c.user_tolerance()), paint);
  c.restore();
}
inline void draw_text(Canvas& c, const std::string& utf8, Vec2 pos, const TextStyle& st, const Paint& paint) {
  draw_text(c, layout_text(utf8, st), pos, paint);
}

// ---------------------------------------------------------------------------------------------
// Motion graphics. Everything is a function of time; nothing is remembered between frames.
// ---------------------------------------------------------------------------------------------
struct Reveal {
  float stagger = 0.035f;  // seconds between one glyph starting and the next
  float duration = 0.45f;  // seconds each glyph takes to arrive
  float rise = 0.22f;      // glyphs start this many ems low and travel up
  EaseFn easing = lk::ease::out_cubic;
};
// Seconds until every glyph of a layout has arrived.
inline double reveal_seconds(const TextLayout& L, const Reveal& r = Reveal()) {
  return (double)std::max(0, L.inked - 1) * r.stagger + r.duration;
}
// Progress 0..1 of the k-th inked glyph, t seconds after the reveal began.
inline float reveal_progress(int k, double t, const Reveal& r = Reveal()) {
  float u = span(t, (double)k * r.stagger, (double)k * r.stagger + r.duration);
  return r.easing ? r.easing(u) : u;
}
// Draws text whose glyphs fade and rise into place one after another.
inline void draw_reveal(Canvas& c, const TextLayout& L, Vec2 pos, Color color, double t, const Reveal& r = Reveal()) {
  Path settled;
  float tol = c.user_tolerance();
  for (size_t i = 0; i < L.glyphs.size(); ++i) {
    if (L.glyphs[i].ink < 0) continue;
    float e = reveal_progress(L.glyphs[i].ink, t, r);
    if (e <= 0) continue;
    if (e >= 1) { settled.add(glyph_path(L, i, tol)); continue; }
    c.save();
    c.translate(pos.x, pos.y + (1 - e) * r.rise * L.size);
    c.fill(glyph_path(L, i, tol), color.faded(saturate(e)));
    c.restore();
  }
  c.save();
  c.translate(pos.x, pos.y);
  c.fill(settled, color);
  c.restore();
}

// A number as text, with separators between thousands: count_string(12345.6, 1) is "12,345.6".
inline std::string count_string(double value, int decimals = 0, bool thousands = true) {
  std::string s = strf("%.*f", std::max(0, decimals), std::fabs(value));
  size_t dot = s.find('.'), end = dot == std::string::npos ? s.size() : dot;
  if (thousands)
    for (long i = (long)end - 3; i > 0; i -= 3) s.insert((size_t)i, ",");
  bool zero = s.find_first_not_of("0.,") == std::string::npos;
  return value < 0 && !zero ? "-" + s : s;
}
// The value of a counter that runs from `from` to `to` between times t0 and t1.
inline double count_value(double from, double to, double t, double t0, double t1, EaseFn e = lk::ease::out_cubic) {
  float u = span(t, t0, t1);
  return from + (to - from) * (double)(e ? e(u) : u);
}
// A bar that grows from its left end; u is 0..1.
inline void draw_bar(Canvas& c, float x, float y, float w, float h, float u, const Paint& paint, float radius = 0) {
  u = saturate(u);
  if (u <= 0 || w <= 0 || h <= 0) return;
  Path p;
  p.round_rect(x, y, w * u, h, std::min(radius, 0.5f * w * u));
  c.fill(p, paint);
}
// A line that draws itself: the first fraction u of the path, stroked.
inline void draw_on(Canvas& c, const Path& path, float u, const Paint& paint, const StrokeStyle& style) {
  if (u <= 0) return;
  c.stroke(trim_path(path, 0, u, c.user_tolerance()), paint, style);
}

// HH:MM:SS:FF for a frame number, counting whole frames (no drop-frame).
inline std::string timecode(int frame, double fps) {
  int base = std::max(1, (int)std::lround(fps));
  int f = std::max(0, frame), ff = f % base, s = f / base;
  return strf("%02d:%02d:%02d:%02d", s / 3600, (s / 60) % 60, s % 60, ff);
}

// A centred title with a subtitle under a short rule. Sizes are design pixels on a 1080-line frame
// and scale with the canvas.
struct TitleCard {
  std::string title, subtitle;
  Font font = Font::builtin(0.085f);
  Font sub_font = Font::builtin(0.10f);
  Color color = Color(1, 1, 1, 1);
  Color sub_color = Color(1, 1, 1, 0.74f);
  Color accent = Color(1, 1, 1, 0.55f);
  float title_size = 150, sub_size = 34;       // pixels per em at 1080p
  float tracking = 0.16f, sub_tracking = 0.42f; // ems
  float y = 0.5f;                               // vertical centre of the block, as a fraction of the height
  float max_width = 0.84f;                      // the title wraps beyond this fraction of the width
  bool rule = true;
  float glow = 0;                               // strength of a soft halo behind the title, 0 for none
};
// t is seconds since the card began and `seconds` how long it stays. With seconds <= 0 the card is
// drawn complete, for a still.
inline void title_card(Canvas& c, const TitleCard& k, double t = 0, double seconds = 0) {
  float u = c.unit(), W = (float)c.w, H = (float)c.h;
  bool still = seconds <= 0;
  float out = still ? 1.0f : 1.0f - lk::ease::smooth(span(t, seconds - 0.6, seconds));
  if (out <= 0) return;
  TextStyle ts(k.font, k.title_size * u, k.tracking, Align::Center);
  ts.max_width = k.max_width * W;
  ts.line_height = 1.12f;
  TextLayout title = layout_text(k.title, ts);
  TextLayout sub = layout_text(k.subtitle, TextStyle(k.sub_font, k.sub_size * u, k.sub_tracking, Align::Center));
  bool has_sub = sub.inked > 0;
  float gap = 0.34f * k.title_size * u, sub_gap = 0.30f * k.title_size * u;
  float block = title.cap() + title.height + (has_sub ? gap + sub_gap + sub.cap() : 0.0f);
  float top = k.y * H - 0.5f * block, base = top + title.cap(), rule_y = base + title.height + gap;
  float old_alpha = c.alpha();
  c.set_alpha(old_alpha * out);
  if (k.glow > 0) {
    Path tp = text_path(title, c.user_tolerance()).transformed(Affine::translate(0.5f * W, base));
    float a = still ? 1.0f : lk::ease::smooth(span(t, 0.2, 0.2 + reveal_seconds(title)));
    c.soft_shape(tp, k.color.faded(k.glow * a), 0.09f * k.title_size * u, Vec2(0, 0), Blend::Add);
  }
  if (still) draw_text(c, title, Vec2(0.5f * W, base), k.color);
  else draw_reveal(c, title, Vec2(0.5f * W, base), k.color, t - 0.2);
  if (has_sub) {
    double t1 = 0.2 + 0.6 * reveal_seconds(title);
    float ru = still ? 1.0f : lk::ease::out_cubic(span(t, t1, t1 + 0.7));
    if (k.rule && ru > 0) {
      float half = 0.5f * 0.62f * k.title_size * u * ru;
      Path r;
      r.line(0.5f * W - half, rule_y, 0.5f * W + half, rule_y);
      c.stroke(r, k.accent, StrokeStyle(std::max(1.0f, 2.0f * u), Cap::Round));
    }
    float su = still ? 1.0f : lk::ease::out_cubic(span(t, t1 + 0.25, t1 + 1.0));
    if (su > 0) {
      c.set_alpha(old_alpha * out * su);
      draw_text(c, sub, Vec2(0.5f * W, rule_y + sub_gap + sub.cap() + (1 - su) * 10 * u), k.sub_color);
    }
  }
  c.set_alpha(old_alpha);
}

// A name and a role at the lower left, beside an accent bar.
struct LowerThird {
  std::string title, subtitle;
  Font font = Font::builtin(0.11f);
  Font sub_font = Font::builtin(0.10f);
  Color color = Color(1, 1, 1, 1);
  Color sub_color = Color(1, 1, 1, 0.78f);
  Color accent = Color::hex(0xF2B544);
  Color plate = Color(0, 0, 0, 0.5f);       // soft dark band behind the text; alpha 0 for none
  float x = 0.075f, y = 0.815f;              // left edge and title baseline, as fractions of the frame
  float title_size = 60, sub_size = 30;      // pixels per em at 1080p
  float sub_tracking = 0.16f;
};
inline void lower_third(Canvas& c, const LowerThird& k, double t = 0, double seconds = 0) {
  float u = c.unit(), W = (float)c.w, H = (float)c.h;
  bool still = seconds <= 0;
  float out = still ? 1.0f : 1.0f - lk::ease::smooth(span(t, seconds - 0.45, seconds));
  if (out <= 0) return;
  TextLayout title = layout_text(k.title, TextStyle(k.font, k.title_size * u, 0.01f));
  TextLayout sub = layout_text(k.subtitle, TextStyle(k.sub_font, k.sub_size * u, k.sub_tracking));
  bool has_sub = sub.inked > 0;
  float x0 = k.x * W, base = k.y * H, bar_w = 5 * u, pad = 26 * u;
  float sub_base = base + 0.55f * k.title_size * u + sub.cap();
  float top = base - title.cap() - 20 * u, bottom = (has_sub ? sub_base : base) + 20 * u;
  float text_x = x0 + bar_w + pad, widest = std::max(title.width, sub.width);
  float old_alpha = c.alpha();
  float bar_u = still ? 1.0f : lk::ease::out_cubic(span(t, 0.0, 0.4));
  float title_u = still ? 1.0f : lk::ease::out_cubic(span(t, 0.15, 0.75));
  float sub_u = still ? 1.0f : lk::ease::out_cubic(span(t, 0.4, 1.0));
  if (k.plate.a > 0) {
    // The band starts at the bar and thins out to nothing on the right.
    float px0 = x0 + bar_w, px1 = text_x + widest + 260 * u;
    c.set_alpha(old_alpha * out * bar_u);
    c.fill_rect(px0, top, (px1 - px0) * bar_u, bottom - top,
                Paint::linear(Vec2(px0, 0), Vec2(px1, 0), {{0, k.plate}, {0.5f, k.plate.faded(0.75f)}, {1, k.plate.faded(0)}}));
  }
  c.set_alpha(old_alpha * out);
  float mid = 0.5f * (top + bottom), half = 0.5f * (bottom - top) * bar_u;
  if (half > 0) c.fill_rect(x0, mid - half, bar_w, 2 * half, k.accent);
  // The text slides out from behind the bar.
  c.save();
  c.clip_rect(x0 + bar_w, top - 40 * u, W - x0 - bar_w, bottom - top + 80 * u);
  if (title_u > 0) {
    c.set_alpha(old_alpha * out * saturate(title_u * 1.5f));
    draw_text(c, title, Vec2(text_x - (1 - title_u) * (title.width * 0.35f + pad), base), k.color);
  }
  if (has_sub && sub_u > 0) {
    c.set_alpha(old_alpha * out * sub_u);
    draw_text(c, sub, Vec2(text_x - (1 - sub_u) * pad, sub_base), k.sub_color);
  }
  c.restore();
  c.set_alpha(old_alpha);
}

// Rolling credits. A line with a role and a name is set in two columns about the centre; a name
// alone is centred; a role alone is a heading; an empty line is a gap.
struct Credit {
  std::string role, name;
};
struct CreditsStyle {
  Font font = Font::builtin(0.10f);
  Color color = Color(1, 1, 1, 1);
  Color role_color = Color(1, 1, 1, 0.62f);
  float size = 40, role_size = 25;  // pixels per em at 1080p
  float role_tracking = 0.2f;
  float line = 1.7f;                // row spacing in ems of `size`
  float speed = 110;                // design pixels per second
  float gutter = 22;                // space each side of the centre line, design pixels
  float edge_fade = 0.1f;           // rows fade over this fraction of the height at top and bottom
};
// Seconds for the whole roll to cross the frame.
inline double credits_seconds(const std::vector<Credit>& rows, const CreditsStyle& s = CreditsStyle()) {
  return (1080.0 + (double)(rows.size() + 1) * s.line * s.size) / std::max(1.0f, s.speed);
}
inline void credits_roll(Canvas& c, const std::vector<Credit>& rows, double t, const CreditsStyle& s = CreditsStyle()) {
  float u = c.unit(), W = (float)c.w, H = (float)c.h, row_h = s.line * s.size * u;
  float old_alpha = c.alpha();
  for (size_t i = 0; i < rows.size(); ++i) {
    float y = H + s.size * u + (float)i * row_h - (float)(t * s.speed) * u;
    if (y < -row_h || y > H + row_h) continue;
    float fade = s.edge_fade > 0 ? smoothstep(0, s.edge_fade * H, y - s.size * u * 0.5f) * smoothstep(0, s.edge_fade * H, H - y) : 1.0f;
    if (fade <= 0) continue;
    c.set_alpha(old_alpha * fade);
    const Credit& r = rows[i];
    if (!r.role.empty() && !r.name.empty()) {
      draw_text(c, r.role, Vec2(0.5f * W - s.gutter * u, y), TextStyle(s.font, s.role_size * u, s.role_tracking, Align::Right), s.role_color);
      draw_text(c, r.name, Vec2(0.5f * W + s.gutter * u, y), TextStyle(s.font, s.size * u, 0.01f, Align::Left), s.color);
    } else if (!r.name.empty()) {
      draw_text(c, r.name, Vec2(0.5f * W, y), TextStyle(s.font, s.size * u, 0.01f, Align::Center), s.color);
    } else if (!r.role.empty()) {
      draw_text(c, r.role, Vec2(0.5f * W, y), TextStyle(s.font, s.role_size * u, s.role_tracking, Align::Center), s.role_color);
    }
  }
  c.set_alpha(old_alpha);
}

// A review overlay: shot name, frame number and timecode burned in, with safe-area guides.
// For review copies only; a guide for a video model must stay free of text.
struct Slate {
  std::string shot;
  std::string note;      // bottom right, for a version or a date
  int frame = 0;
  int total_frames = 0;  // when known, the frame shows as 12 / 240
  double fps = 24;
  bool guides = true;    // action-safe (93%) and title-safe (90%) rectangles and a centre cross
  Color color = Color(1, 1, 1, 0.92f);
  float size = 30;       // pixels per em at 1080p
};
inline void review_slate(Canvas& c, const Slate& s) {
  float u = c.unit(), W = (float)c.w, H = (float)c.h;
  Font font = Font::builtin(0.105f);
  if (s.guides) {
    StrokeStyle thin(std::max(1.0f, 1.5f * u));
    StrokeStyle dashed = thin;
    dashed.dash = {10 * u, 8 * u};
    // One path per side, so that each fill touches a sliver of the frame and not all of it.
    auto box = [&](float inset, const StrokeStyle& st) {
      float x0 = inset * W, y0 = inset * H, x1 = W - x0, y1 = H - y0, e = 0.5f * thin.width;
      c.stroke(Path().line(x0 - e, y0, x1 + e, y0), s.color.faded(0.5f), st);
      c.stroke(Path().line(x0 - e, y1, x1 + e, y1), s.color.faded(0.5f), st);
      c.stroke(Path().line(x0, y0 + e, x0, y1 - e), s.color.faded(0.5f), st);
      c.stroke(Path().line(x1, y0 + e, x1, y1 - e), s.color.faded(0.5f), st);
    };
    box(0.035f, thin);
    box(0.05f, dashed);
    Path cross;
    cross.line(0.5f * W - 14 * u, 0.5f * H, 0.5f * W + 14 * u, 0.5f * H).line(0.5f * W, 0.5f * H - 14 * u, 0.5f * W, 0.5f * H + 14 * u);
    c.stroke(cross, s.color.faded(0.6f), thin);
    TextStyle tiny(font, 15 * u, 0.12f, Align::Center);
    draw_text(c, "ACTION 93%", Vec2(0.5f * W, 0.035f * H - 7 * u), tiny, s.color.faded(0.6f));
    draw_text(c, "TITLE 90%", Vec2(0.5f * W, 0.05f * H + 9 * u + tiny.font.cap_height() * tiny.size), tiny, s.color.faded(0.6f));
  }
  // Each label sits on a dark plate so that it reads over any picture.
  auto label = [&](const std::string& text, float x, float y, Align a) {
    if (text.empty()) return;
    TextLayout L = layout_text(text, TextStyle(font, s.size * u, 0.04f, a));
    float padx = 12 * u, pady = 9 * u, cap = L.cap();
    float lx = a == Align::Left ? x : a == Align::Right ? x - L.width : x - 0.5f * L.width;
    Path plate;
    plate.round_rect(lx - padx, y - cap - pady, L.width + 2 * padx, cap + 2 * pady, 6 * u);
    c.fill(plate, Color(0, 0, 0, 0.55f));
    draw_text(c, L, Vec2(x, y), s.color);
  };
  float mx = 0.05f * W + 16 * u, top = 0.05f * H + 20 * u + font.cap_height() * s.size * u, bottom = 0.95f * H - 22 * u;
  label(s.shot, mx, top, Align::Left);
  label(s.total_frames > 0 ? strf("%d / %d", s.frame, s.total_frames) : strf("F %04d", s.frame), W - mx, top, Align::Right);
  label(timecode(s.frame, s.fps), mx, bottom, Align::Left);
  label(s.note, W - mx, bottom, Align::Right);
}
// The same, filled in from the frame being rendered. Draws nothing in guide mode.
inline void review_slate(Canvas& c, const FrameCtx& f, const std::string& shot_name, const std::string& note = "") {
  if (f.guide()) return;
  Slate s;
  s.shot = shot_name; s.note = note; s.frame = f.frame; s.fps = f.fps;
  review_slate(c, s);
}

}  // namespace g2d
}  // namespace lk
