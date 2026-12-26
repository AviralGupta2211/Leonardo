// Tests for gfx2d.h: coverage, winding, strokes, paints, compositing, type and determinism.
#include "kit/gfx2d.h"

using namespace lk;
using namespace lk::g2d;

static int fails = 0;
static void check(bool ok, const char* fmt, ...) {
  char buf[512];
  va_list ap;
  va_start(ap, fmt);
  std::vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", buf);
  if (!ok) ++fails;
}
// Given constants, a compiler works srgb_encode out by itself, and the last bit can differ from what
// the kit computes while the test runs. So a colour that has to match bit for bit is loaded first.
static Vec3 encoded_at_run_time(Vec3 linear) {
  volatile float r = linear.x, g = linear.y, b = linear.z;
  return srgb_encode(Vec3(r, g, b));
}
static double alpha_sum(const Canvas& c) {
  double s = 0;
  for (int y = 0; y < c.h; ++y)
    for (int x = 0; x < c.w; ++x) s += c.alpha(x, y);
  return s;
}
static uint32_t canvas_hash(const Canvas& c) { return lk::detail::crc32((const uint8_t*)c.pixel(0, 0), (size_t)c.w * c.h * 4 * sizeof(float)); }
static const Color white(1, 1, 1, 1);

// A busy picture that uses every part of the module, for the repeatability test.
static uint32_t busy_picture(int threads) {
  set_threads(threads);
  Canvas c(320, 180);
  c.fill_rect(0, 0, 320, 180, Paint::linear(Vec2(0, 0), Vec2(320, 180), Color::hex(0x10203a), Color::hex(0x7a3b12)));
  TitleCard k;
  k.title = "Salt Run"; k.subtitle = "CHAPTER ONE"; k.glow = 0.6f;
  title_card(c, k, 1.1, 4.0);
  LowerThird lt;
  lt.title = "Ada Verne"; lt.subtitle = "PILOT";
  lower_third(c, lt, 0.5, 3.0);
  Path star;
  star.star(260, 50, 5, 30, 13, 0.2f);
  c.soft_shape(star, Color(0, 0, 0, 0.7f), 4, Vec2(3, 3));
  c.fill(star, Paint::radial(Vec2(260, 50), 30, Color::hex(0xfff2b0), Color::hex(0xd9822b)));
  StrokeStyle dash(2.5f, Cap::Round, Join::Round);
  dash.dash = {8, 5};
  c.stroke(Path().circle(60, 50, 30), white, dash);
  Image tile(8, 8, 3);
  for (int i = 0; i < 64; ++i) tile.set(i % 8, i / 8, Vec3((i % 8) / 7.0f, (i / 8) / 7.0f, 0.5f));
  c.draw_image(tile, Affine::translate(150, 20) * Affine::rotate(0.3f) * Affine::scale(5), 0.8f);
  Slate s;
  s.shot = "03-dive"; s.frame = 123; s.total_frames = 600;
  review_slate(c, s);
  return canvas_hash(c);
}

int main() {
  Timer timer;
  set_threads(2);

  {  // exact-area coverage: circle
    Canvas c(200, 200);
    float r = 61.3f;
    c.fill(Path().circle(100.37f, 99.61f, r), white);
    double area = alpha_sum(c), want = PI * r * r;
    check(std::fabs(area / want - 1) < 0.005, "circle area %.2f vs pi r^2 %.2f (%.3f%% off)", area, want, 100 * (area / want - 1));
    Canvas s(40, 40);
    s.fill(Path().circle(20.2f, 19.7f, 6.5f), white);
    area = alpha_sum(s); want = PI * 6.5 * 6.5;
    check(std::fabs(area / want - 1) < 0.005, "small circle area %.3f vs %.3f (%.3f%% off)", area, want, 100 * (area / want - 1));
  }
  {  // exact-area coverage: rectangle with fractional edges, pixel by pixel
    Canvas c(32, 24);
    float x0 = 3.25f, y0 = 2.5f, x1 = 20.75f, y1 = 17.125f;
    c.fill(Path().rect(x0, y0, x1 - x0, y1 - y0), white);
    double worst = 0;
    for (int y = 0; y < c.h; ++y)
      for (int x = 0; x < c.w; ++x) {
        double ox = std::max(0.0, std::min<double>(x + 1, x1) - std::max<double>(x, x0));
        double oy = std::max(0.0, std::min<double>(y + 1, y1) - std::max<double>(y, y0));
        worst = std::max(worst, std::fabs(ox * oy - c.alpha(x, y)));
      }
    check(worst < 1e-6, "fractional rectangle: worst pixel error %.2e", worst);
    check(std::fabs(alpha_sum(c) - (double)(x1 - x0) * (y1 - y0)) < 1e-4, "fractional rectangle: area %.5f", alpha_sum(c));
    Canvas t(32, 24);  // a triangle: area must be exact too, whatever its slopes
    t.fill(Path().move_to(2.3f, 1.7f).line_to(29.1f, 8.4f).line_to(11.6f, 21.9f).close(), white);
    double tri = 0.5 * std::fabs((29.1 - 2.3) * (21.9 - 1.7) - (11.6 - 2.3) * (8.4 - 1.7));
    check(std::fabs(alpha_sum(t) - tri) < 1e-3, "triangle area %.4f vs %.4f", alpha_sum(t), tri);
    Canvas e(20, 20);  // a shape that runs off every edge of the canvas
    e.fill(Path().circle(10, 10, 40), white);
    check(std::fabs(alpha_sum(e) - 400) < 1e-6, "shape larger than the canvas covers it all: %.6f", alpha_sum(e));
  }
  {  // winding
    auto ring = [](bool reverse_inner, FillRule rule) {
      Canvas c(40, 40);
      Path p;
      p.rect(4, 4, 32, 32);
      if (reverse_inner) p.move_to(12, 12).line_to(12, 28).line_to(28, 28).line_to(28, 12).close();
      else p.rect(12, 12, 16, 16);
      c.fill(p, white, rule);
      return std::make_pair(c.alpha(20, 20), c.alpha(7, 20));
    };
    auto a = ring(true, FillRule::NonZero), b = ring(false, FillRule::NonZero), e = ring(false, FillRule::EvenOdd);
    check(a.first == 0 && a.second == 1, "non-zero: a reversed inner contour leaves a hole (%.3f inside, %.3f on the ring)", a.first, a.second);
    check(b.first == 1 && b.second == 1, "non-zero: an inner contour of the same direction stays filled (%.3f)", b.first);
    check(e.first == 0 && e.second == 1, "even-odd: the inner contour is a hole either way (%.3f)", e.first);
  }
  {  // mirror symmetry
    auto shape = [](bool mirror) {
      Canvas c(128, 96);
      if (mirror) c.set_transform(Affine::translate(128, 0) * Affine::scale(-1, 1));
      Path p;
      p.star(40.3f, 44.1f, 7, 36, 15, 0.37f);
      p.move_to(70, 80).cubic_to(90, 10, 110, 95, 121.5f, 30.25f).quad_to(100, 60, 70, 80).close();
      c.fill(p, white);
      c.stroke(Path().move_to(8, 90).quad_to(60, 60, 120, 88), white, StrokeStyle(3.3f, Cap::Round, Join::Round));
      return c;
    };
    Canvas a = shape(false), b = shape(true);
    double worst = 0;
    for (int y = 0; y < a.h; ++y)
      for (int x = 0; x < a.w; ++x) worst = std::max(worst, (double)std::fabs(a.alpha(x, y) - b.alpha(a.w - 1 - x, y)));
    check(worst < 2e-4, "mirrored shape gives mirrored coverage: worst difference %.2e", worst);
  }
  {  // gradients
    Canvas c(64, 4);
    Color ca(0.9f, 0.2f, 0.1f, 1), cb(0.05f, 0.3f, 0.8f, 0.5f);
    c.fill_rect(0, 0, 64, 4, Paint::linear(Vec2(0.5f, 0), Vec2(63.5f, 0), ca, cb));
    const float* p0 = c.pixel(0, 1);
    const float* p1 = c.pixel(63, 1);
    const float* pm = c.pixel(32, 1);
    check(p0[0] == ca.r && p0[1] == ca.g && p0[2] == ca.b && p0[3] == 1, "linear gradient: first pixel is exactly the first colour");
    check(p1[0] == cb.r * cb.a && p1[1] == cb.g * cb.a && p1[2] == cb.b * cb.a && p1[3] == cb.a, "linear gradient: last pixel is exactly the last colour (premultiplied)");
    float tm = 32.0f / 63.0f;
    check(std::fabs(pm[3] - (1 - tm + cb.a * tm)) < 1e-6 && pm[0] < p0[0] && pm[0] > p1[0], "linear gradient: in between it interpolates (alpha %.4f)", pm[3]);
    Paint rad = Paint::radial(Vec2(10, 10), 8, ca, cb);
    Vec4 r0 = rad.at(Vec2(10, 10)), r1 = rad.at(Vec2(18, 10)), r2 = rad.at(Vec2(40, 40));
    check(r0.x == ca.r && r0.w == 1 && r1.x == cb.r * cb.a && r1.w == cb.a && r2.w == cb.a, "radial gradient: exact at the centre, at the radius and beyond");
    Paint three = Paint::linear(Vec2(0, 0), Vec2(10, 0), {{0, ca}, {0.5f, white}, {1, cb}});
    check(three.at(Vec2(5, 3)).y == 1 && three.at(Vec2(-4, 0)).x == ca.r, "gradient stops: the middle stop is hit exactly and the ends clamp");
  }
  {  // strokes
    Canvas c(120, 100);
    Vec2 a(10.3f, 12.7f), b(104.9f, 81.2f);
    float wdt = 5.5f;
    c.stroke(Path().move_to(a).line_to(b), white, StrokeStyle(wdt));
    double want = (double)length(b - a) * wdt, got = alpha_sum(c);
    check(std::fabs(got / want - 1) < 1e-4, "straight stroke area %.3f vs length x width %.3f", got, want);
    Canvas r(120, 100);
    r.stroke(Path().move_to(a).line_to(b), white, StrokeStyle(wdt, Cap::Round));
    double want_r = want + PI * 0.25 * wdt * wdt;
    check(std::fabs(alpha_sum(r) / want_r - 1) < 0.002, "round caps add a disc: %.3f vs %.3f", alpha_sum(r), want_r);
    Canvas q(120, 100);
    q.stroke(Path().move_to(a).line_to(b), white, StrokeStyle(wdt, Cap::Square));
    check(std::fabs(alpha_sum(q) / (want + wdt * wdt) - 1) < 1e-4, "square caps add a square: %.3f vs %.3f", alpha_sum(q), want + wdt * wdt);
    Canvas d(120, 100);
    StrokeStyle ds(wdt);
    ds.dash = {6, 4};
    d.stroke(Path().move_to(10, 50).line_to(110, 50), white, ds);
    check(std::fabs(alpha_sum(d) - 60 * wdt) < 1e-3, "dashes 6 on 4 off over 100 px cover 60 px of length: %.3f vs %.3f", alpha_sum(d), 60 * wdt);
    Canvas ring(120, 120);  // a stroked circle is an annulus: 2 pi R w
    ring.stroke(Path().circle(60, 60, 40), white, StrokeStyle(8, Cap::Butt, Join::Round));
    double want_ring = TAU * 40.0 * 8.0;
    check(std::fabs(alpha_sum(ring) / want_ring - 1) < 0.003, "stroked circle area %.2f vs 2 pi R w %.2f", alpha_sum(ring), want_ring);
    double peak = 0;
    for (int y = 0; y < 120; ++y) for (int x = 0; x < 120; ++x) peak = std::max(peak, (double)ring.alpha(x, y));
    check(peak <= 1.0 && ring.alpha(60, 60) == 0 && ring.alpha(100, 60) == 1, "stroked circle: solid on the line, empty inside, never above 1");
    Canvas m(60, 60);  // a mitered right angle is two rectangles: 33 x 6 and 6 x 32
    m.stroke(Path().move_to(10, 10).line_to(40, 10).line_to(40, 45), white, StrokeStyle(6, Cap::Butt, Join::Miter));
    check(std::fabs(alpha_sum(m) - 390) < 1e-3 && m.alpha(41, 8) == 1, "mitered corner: area %.4f vs 390, outer corner filled", alpha_sum(m));
    Canvas bv(60, 60);  // the same corner bevelled loses half of the 3 x 3 corner square
    bv.stroke(Path().move_to(10, 10).line_to(40, 10).line_to(40, 45), white, StrokeStyle(6, Cap::Butt, Join::Bevel));
    check(std::fabs(alpha_sum(bv) - 385.5) < 1e-3, "bevelled corner: area %.4f vs 385.5", alpha_sum(bv));
    Path wave;
    wave.move_to(0, 0).cubic_to(30, 40, 60, -40, 90, 0);
    float len = path_length2d(wave);
    check(std::fabs(path_length2d(trim_path(wave, 0.25f, 0.75f)) / len - 0.5f) < 1e-3, "trim_path keeps half the length (%.3f of %.3f)", path_length2d(trim_path(wave, 0.25f, 0.75f)), len);
  }
  {  // state: transform, clip, layers, blend, blur, images
    Affine m = Affine::translate(7, -3) * Affine::rotate(0.7f) * Affine::scale(2, 0.5f);
    Vec2 p = m.inverse().apply(m.apply(Vec2(3.5f, -8.25f)));
    check(std::fabs(p.x - 3.5f) < 1e-4 && std::fabs(p.y + 8.25f) < 1e-4, "affine inverse round trip (%.5f, %.5f)", p.x, p.y);
    Canvas c(40, 40);
    c.save();
    c.translate(10, 10);
    c.scale(2);
    c.fill_rect(1, 1, 5, 5, white);
    c.restore();
    check(std::fabs(alpha_sum(c) - 100) < 1e-5 && c.alpha(12, 12) == 1 && c.alpha(11, 11) == 0, "transform stack: a 5x5 square scaled by 2 covers 100 px");
    Canvas k(40, 40);
    k.save();
    k.clip(Path().circle(20, 20, 10));
    k.fill_rect(0, 0, 40, 40, white);
    k.restore();
    check(std::fabs(alpha_sum(k) / (PI * 100) - 1) < 0.005 && k.alpha(2, 2) == 0, "clip to a circle: %.2f px painted", alpha_sum(k));
    k.fill_rect(0, 0, 4, 4, white);
    check(k.alpha(2, 2) == 1, "restore lifts the clip");
    Canvas l(20, 20);
    l.clear(Color(0, 0, 1, 1));
    l.push_layer();
    l.fill_rect(0, 0, 20, 20, Color(1, 0, 0, 1));
    l.pop_layer(0.25f);
    check(std::fabs(l.pixel(5, 5)[0] - 0.25f) < 1e-6 && std::fabs(l.pixel(5, 5)[2] - 0.75f) < 1e-6 && l.pixel(5, 5)[3] == 1, "layer opacity 0.25 mixes a quarter of the layer");
    Canvas bm(4, 4);
    bm.clear(Color(0.5f, 0.25f, 1, 1));
    bm.set_blend(Blend::Multiply);
    bm.fill_rect(0, 0, 2, 4, Color(0.5f, 0.5f, 0.5f, 1));
    bm.set_blend(Blend::Screen);
    bm.fill_rect(2, 0, 1, 4, Color(0.5f, 0.5f, 0.5f, 1));
    bm.set_blend(Blend::Add);
    bm.fill_rect(3, 0, 1, 4, Color(0.5f, 0.5f, 0.5f, 1));
    check(bm.pixel(0, 0)[0] == 0.25f && bm.pixel(2, 0)[0] == 0.75f && bm.pixel(3, 0)[0] == 1.0f && bm.pixel(3, 0)[2] == 1.5f, "blend modes: multiply 0.25, screen 0.75, add 1.0 and 1.5");
    Canvas g(80, 80);
    g.push_layer();
    g.fill_rect(30, 30, 20, 20, white);
    double before = 400;
    g.blur(4);
    g.pop_layer();
    check(std::fabs(alpha_sum(g) / before - 1) < 1e-3 && g.alpha(40, 40) < 1 && g.alpha(27, 40) > 0.05f, "gaussian blur keeps the total (%.3f of %.0f) and spreads it", alpha_sum(g), before);
    double cx = 0, sum = 0;
    for (int y = 0; y < 80; ++y) for (int x = 0; x < 80; ++x) { cx += (x + 0.5) * g.alpha(x, y); sum += g.alpha(x, y); }
    check(std::fabs(cx / sum - 40) < 1e-3, "blur does not shift the picture (centre %.4f)", cx / sum);
    Image im(6, 5, 3);
    for (int y = 0; y < 5; ++y) for (int x = 0; x < 6; ++x) im.set(x, y, Vec3(x / 5.0f, y / 4.0f, 0.3f));
    Canvas ic(12, 10);
    ic.draw_image(im, Affine::translate(3, 2));
    bool same = true;
    for (int y = 0; y < 5; ++y) for (int x = 0; x < 6; ++x) same = same && ic.pixel(x + 3, y + 2)[0] == im.at(x, y, 0) && ic.pixel(x + 3, y + 2)[1] == im.at(x, y, 1) && ic.pixel(x + 3, y + 2)[3] == 1;
    check(same && ic.alpha(2, 2) == 0 && ic.alpha(9, 4) == 0, "an image drawn 1:1 lands pixel for pixel");
  }
  {  // compositing
    Image disp(16, 8, 3);
    for (int y = 0; y < 8; ++y) for (int x = 0; x < 16; ++x) disp.set(x, y, Vec3(x / 15.0f, y / 7.0f, 0.4f));
    Image orig = disp;
    Canvas c(16, 8);
    over(disp, c);
    check(std::memcmp(disp.d.data(), orig.d.data(), disp.d.size() * sizeof(float)) == 0, "over: a transparent canvas changes nothing (bit for bit)");
    Color col(0.25f, 0.5f, 0.75f, 1);
    c.clear(col);
    over(disp, c);
    const Vec3 encoded = encoded_at_run_time(Vec3(col.r, col.g, col.b));
    bool exact = true;
    for (int y = 0; y < 8; ++y) for (int x = 0; x < 16; ++x) exact = exact && disp.rgb(x, y) == encoded;
    check(exact, "over: an opaque canvas replaces the picture with its sRGB-encoded colour");
    disp = orig;
    c.clear(Color(1, 1, 1, 0.5f));
    over(disp, c);
    Vec3 want = srgb_encode(Vec3(0.5f) + srgb_decode(orig.rgb(5, 3)) * 0.5f);
    check(length(disp.rgb(5, 3) - want) < 1e-6, "over: half-transparent white is blended in linear light (%.4f vs %.4f)", disp.rgb(5, 3).x, want.x);
    Image lin(16, 8, 3, 2.0f), lin0 = lin;
    Canvas e(16, 8);
    over_linear(lin, e);
    check(lin.d == lin0.d, "over_linear: a transparent canvas changes nothing");
    e.clear(col);
    over_linear(lin, e, 1, Blend::Normal, 0.8f);
    check(lin.rgb(3, 3) == Vec3(col.r, col.g, col.b) * 0.8f, "over_linear: an opaque canvas replaces the frame, scaled to the chosen white");
  }
  {  // type: the built-in font
    Font f;
    TextStyle st(f, 50);
    std::string text = "AVATAR To Yo.";
    TextLayout L = layout_text(text, st);
    double sum = 0;
    int prev = -1, kerned = 0;
    for (char ch : text) {
      int g = f.glyph((uint8_t)ch);
      if (prev >= 0) { float k = f.kern(prev, g); sum += k * 50; if (k != 0) ++kerned; }
      sum += f.advance(g) * 50;
      prev = g;
    }
    check(std::fabs(L.width - sum) < 1e-3 && kerned >= 5, "built-in font: width %.3f equals advances plus kerning %.3f (%d kerned pairs)", L.width, sum, kerned);
    st.tracking = 0.1f;
    check(std::fabs(layout_text(text, st).width - (sum + 0.1 * 50 * (text.size() - 1))) < 1e-3, "tracking adds its space between glyphs only");
    bool all = true;
    for (int ch = 33; ch < 127; ++ch) if (ch != '`' && ch != '{' && ch != '}') all = all && f.glyph((uint32_t)ch) != 0;
    check(all && f.glyph(0x4e00) == 0, "built-in font covers printable ASCII (except ` { }) and reports what it lacks");
    bool tab = true;
    for (int ch = '0'; ch <= '9'; ++ch) tab = tab && f.advance(f.glyph((uint32_t)ch)) == f.advance(f.glyph('0'));
    check(tab, "built-in figures share one advance, so counters do not jitter");
    Canvas c(200, 80);
    draw_text(c, "H", Vec2(20, 60), TextStyle(f, 60), white);
    int top = 80, bottom = 0;
    for (int y = 0; y < 80; ++y) for (int x = 0; x < 200; ++x) if (c.alpha(x, y) > 0.5f) { top = std::min(top, y); bottom = std::max(bottom, y + 1); }
    check(std::abs((bottom - top) - (int)std::lround(f.cap_height() * 60)) <= 1, "built-in H is cap_height tall: %d px vs %.1f", bottom - top, f.cap_height() * 60);
    TextStyle wrap(f, 20);
    wrap.max_width = 120;
    TextLayout W = layout_text("one two three four five six seven", wrap);
    bool fits = W.lines.size() > 2;
    for (const TextLine& tl : W.lines) fits = fits && tl.width <= 120;
    check(fits, "wrapping: %d lines, none wider than the limit", (int)W.lines.size());
    wrap.align = Align::Center;
    TextLayout C = layout_text("centred\ntext", wrap);
    check(C.lines.size() == 2 && std::fabs(C.lines[0].x + 0.5f * C.lines[0].width) < 1e-4 && std::fabs(C.lines[1].y - 25) < 1e-4, "alignment and line height: centred lines sit about x = 0, 1.25 em apart");
    check(L.inked == 11 && L.glyphs[6].ink == -1 && !glyph_path(L, 0).empty() && glyph_path(L, 6).empty(), "per-glyph access: 11 inked glyphs, spaces carry no outline");
    check(utf8_decode("\xc2\xa9\xe2\x86\x92" "A").size() == 3 && utf8_decode("\xe2\x86\x92")[0] == 0x2192, "UTF-8 decoding");
  }
  {  // type: TrueType
    std::string path = find_font_file({"DejaVuSans"});
    if (path.empty()) {
      std::printf("ok   skip: DejaVuSans.ttf not found, TrueType checks not run\n");
    } else {
      Font f = Font::load(path);
      check(f.loaded() && f.units_per_em() == 2048, "TrueType: %s parsed, %g units per em", path.c_str(), f.units_per_em());
      int gA = f.glyph('A'), gV = f.glyph('V'), gO = f.glyph('O'), ge = f.glyph('e'), gE = f.glyph(0xe9);
      check(gA > 0 && gV > 0 && gE > 0 && f.glyph(0x10FFFF) == 0, "TrueType: character map finds A, V and e-acute and rejects U+10FFFF");
      check(std::fabs(f.advance(gA) - 1401.0f / 2048) < 1e-6 && f.kern(gA, gV) < 0, "TrueType: advance of A is %.4f em, kerning A-V is %.4f em", f.advance(gA), f.kern(gA, gV));
      check(std::fabs(f.cap_height() - 0.729f) < 0.01f && f.ascent() > 0.7f && f.descent() > 0.1f, "TrueType: cap height %.3f, ascent %.3f, descent %.3f", f.cap_height(), f.ascent(), f.descent());
      Canvas c(120, 120);
      c.fill(f.outline(gO, 100).transformed(Affine::translate(10, 100)), white);
      float adv = f.advance(gO) * 100;
      check(c.alpha((int)(10 + adv / 2), 64) == 0 && alpha_sum(c) > 1500 && alpha_sum(c) < 3500, "TrueType: O has an empty counter and %.0f px of ink at 100 px", alpha_sum(c));
      Canvas a(120, 140), b(120, 140);
      a.fill(f.outline(ge, 100).transformed(Affine::translate(10, 110)), white);
      b.fill(f.outline(gE, 100).transformed(Affine::translate(10, 110)), white);
      check(alpha_sum(b) > alpha_sum(a) + 100 && alpha_sum(b) < alpha_sum(a) + 800, "TrueType: composite e-acute is e plus an accent (%.0f vs %.0f px)", alpha_sum(b), alpha_sum(a));
      TextStyle st(f, 40);
      std::string text = "AVATAR Type";
      double sum = 0;
      int prev = -1;
      for (char ch : text) { int g = f.glyph((uint8_t)ch); if (prev >= 0) sum += f.kern(prev, g) * 40; sum += f.advance(g) * 40; prev = g; }
      st.kerning = false;
      float plain = text_width(text, st);
      st.kerning = true;
      check(std::fabs(text_width(text, st) - sum) < 1e-3 && plain > text_width(text, st), "TrueType: width %.3f equals advances plus kerning %.3f (%.3f unkerned)", text_width(text, st), sum, plain);
      check(!Font::load("/nonexistent/font.ttf").loaded() && Font::find({"NoSuchFontAnywhere", "DejaVuSans"}).loaded(), "font search falls through a missing name to the next one");
    }
  }
  {  // motion graphics
    check(count_string(1234567.891, 2) == "1,234,567.89" && count_string(-950, 0) == "-950" && count_string(999.6, 0) == "1,000", "count_string formats %s, %s and %s", count_string(1234567.891, 2).c_str(), count_string(-950, 0).c_str(), count_string(999.6, 0).c_str());
    check(count_value(0, 100, 0, 1, 3) == 0 && count_value(0, 100, 5, 1, 3) == 100, "count_value holds its ends");
    check(timecode(0, 24) == "00:00:00:00" && timecode(24 * 3725 + 7, 24) == "01:02:05:07", "timecode %s", timecode(24 * 3725 + 7, 24).c_str());
    TextLayout L = layout_text("REVEAL", TextStyle(Font(), 40));
    Reveal r;
    check(reveal_progress(0, 0, r) == 0 && reveal_progress(5, reveal_seconds(L, r), r) == 1 && reveal_progress(2, 0.3, r) > reveal_progress(3, 0.3, r), "reveal: glyphs arrive in order and all have arrived at reveal_seconds");
    Canvas a(160, 60), b(160, 60), z(160, 60);
    draw_reveal(a, L, Vec2(10, 45), white, reveal_seconds(L, r) + 1, r);
    draw_text(b, L, Vec2(10, 45), white);
    draw_reveal(z, L, Vec2(10, 45), white, 0, r);
    check(canvas_hash(a) == canvas_hash(b) && alpha_sum(z) == 0, "reveal: nothing at t = 0, exactly the plain text once finished");
    Canvas bar(100, 20);
    draw_bar(bar, 10, 5, 80, 10, 0.25f, white);
    check(std::fabs(alpha_sum(bar) - 200) < 1e-4, "draw_bar at 25%% covers a quarter");
    Canvas s(240, 135);
    FrameCtx fc;
    fc.mode = Mode::Guide;
    review_slate(s, fc, "01-dive");
    double guide_ink = alpha_sum(s);
    fc.mode = Mode::Preview;
    review_slate(s, fc, "01-dive");
    check(guide_ink == 0 && alpha_sum(s) > 100, "review slate draws nothing in guide mode and something otherwise");
    std::vector<Credit> rows = {{"DIRECTED BY", "Ada Verne"}, {"", ""}, {"CAST", ""}, {"", "Noor Idris"}};
    Canvas c0(480, 270), c1(480, 270);
    credits_roll(c0, rows, 0);
    credits_roll(c1, rows, 5.0);
    check(alpha_sum(c0) == 0 && alpha_sum(c1) > 150 && credits_seconds(rows) > 9, "credits start below the frame and roll in (%.0f px inked at 5 s)", alpha_sum(c1));
  }
  {  // repeatability
    uint32_t h1 = busy_picture(1), h2 = busy_picture(2), h3 = busy_picture(2), h4 = busy_picture(4);
    check(h1 == h2 && h2 == h3 && h3 == h4, "identical bytes on repeated runs and on 1, 2 and 4 threads (crc %08x)", h1);
    set_threads(2);
  }
  std::printf("%s: %d failed, %.2f s\n", fails ? "FAILED" : "all passed", fails, timer.seconds());
  return fails ? 1 : 0;
}
