// endgame - the last move of a chess game, as a tabletop macro film.
// Smoked glass against turned brass on polished marble; one soft box, one warm rim light.
//
//   g++ -std=c++17 -O3 -march=native -ffp-contract=off -pthread -I films films/endgame/film.cpp -o films/build/endgame
#include "kit/kit.h"

// Film grain of the look; a define so a test build can switch it off to measure shimmer.
#ifndef ENDGAME_GRAIN
#define ENDGAME_GRAIN 0.010f
#endif

using namespace lk;
namespace au = lk::audio;

namespace {

constexpr float S = 0.055f;    // one square, metres
constexpr float MM = 0.001f;
constexpr float LIFT = 0.00015f;  // pieces stand a hair above the stone, so no two surfaces coincide
constexpr double T1 = 3.25, T2 = 3.25, T3 = 3.5;  // shot lengths, seconds
constexpr double FILM = T1 + T2 + T3;

// Story times of the events the picture and the sound share.
constexpr double SLIDE_0 = T1 + 0.30, SLIDE_1 = T1 + 1.85;  // the queen's move
constexpr double RACK_0 = T1 + 1.95, RACK_1 = T1 + 2.75;    // focus goes from the king to the queen
constexpr double FALL_0 = T1 + T2 + 0.50;                   // the king starts to lean

// Centre of a square: file 0..7 is a..h, rank 0..7 is 1..8. The cameras sit beyond rank 8.
Vec3 sq(int file, int rank) { return Vec3(((float)file - 3.5f) * S, 0, (3.5f - (float)rank) * S); }

const Vec3 KING_POS = sq(6, 7);     // g8
const Vec3 QUEEN_FROM = sq(4, 3);   // e4
const Vec3 QUEEN_TO = sq(4, 7);     // e8, mate on the back rank
constexpr float KING_R = 19.0f * MM;
constexpr float KING_YAW = 0.30f;
const Vec3 FALL_DIR = normalize(Vec3(0.985f, 0, -0.174f));  // toward the corner and a little toward the lens

// ---------------------------------------------------------------------------------------------
// Turned profiles. Points are (radius, height) in millimetres from the centre of the base to the
// top. Corner cutting rounds every corner, so no edge on a piece is sharp.
// ---------------------------------------------------------------------------------------------
using Prof = std::vector<Vec2>;

Prof turned(const Prof& mm, int rounds = 3) {
  Prof a = mm;
  for (int r = 0; r < rounds; ++r) {
    Prof b;
    b.reserve(a.size() * 2 + 2);
    b.push_back(a.front());
    for (size_t i = 0; i + 1 < a.size(); ++i) {
      b.push_back(lerp(a[i], a[i + 1], 0.25f));
      b.push_back(lerp(a[i], a[i + 1], 0.75f));
    }
    b.push_back(a.back());
    a.swap(b);
  }
  for (Vec2& p : a) p = Vec2(std::max(0.0f, p.x), p.y) * MM;
  return a;
}

const Prof& king_prof() {
  static const Prof p = turned({
      {0, 0}, {18, 0}, {19, 1}, {19, 4}, {17.5f, 6}, {15, 6.8f}, {16, 9}, {14.5f, 11.5f}, {11, 13.5f},
      {8.2f, 22}, {6.6f, 36}, {6.2f, 48}, {6.6f, 56},
      {10.5f, 58.5f}, {11.2f, 60.5f}, {9, 62.5f},
      {7.2f, 64}, {8.6f, 66}, {7.6f, 68},
      {8, 70}, {10.5f, 78}, {12.5f, 84}, {12.8f, 86.5f}, {11, 88},
      {7, 89.6f}, {4, 91}, {2.1f, 92.2f}, {1.5f, 94}, {1.5f, 102.5f}, {1.1f, 103.6f}, {0, 103.8f}});
  return p;
}
Prof queen_prof() {
  return turned({
      {0, 0}, {17, 0}, {18, 1}, {18, 4}, {16.5f, 6}, {14.2f, 6.8f}, {15.2f, 9}, {13.8f, 11.2f}, {10.4f, 13},
      {7.6f, 21}, {6, 34}, {5.6f, 45}, {6, 52},
      {9.8f, 54.5f}, {10.4f, 56.3f}, {8.4f, 58},
      {6.6f, 59.5f}, {7.8f, 61.3f}, {6.9f, 63},
      {7.2f, 65}, {9, 71}, {11.2f, 76.5f}, {12, 78.5f}, {11, 79.8f},
      {8.6f, 79.4f}, {6.6f, 80.6f}, {5.6f, 82.4f}, {3.4f, 84}, {2.3f, 84.8f}, {3, 86.2f}, {3, 87.8f}, {1.8f, 89.2f}, {0, 89.5f}});
}
Prof bishop_prof() {
  return turned({
      {0, 0}, {15, 0}, {16, 1}, {16, 3.6f}, {14.6f, 5.4f}, {12.6f, 6.1f}, {13.5f, 8}, {12.2f, 10}, {9.2f, 11.6f},
      {6.6f, 19}, {5.2f, 30}, {4.9f, 38}, {5.3f, 43},
      {8.6f, 45.2f}, {9.1f, 46.8f}, {7.2f, 48.2f},
      {5.6f, 49.5f}, {7.6f, 54}, {8.2f, 58}, {7.2f, 62.5f}, {4.6f, 66.5f}, {2.6f, 68.3f},
      {2, 69}, {2.7f, 70.5f}, {2.4f, 72}, {1.2f, 73}, {0, 73.2f}});
}
Prof rook_prof() {
  return turned({
      {0, 0}, {15, 0}, {16, 1}, {16, 3.6f}, {14.6f, 5.4f}, {12.8f, 6.1f}, {13.6f, 8}, {12.4f, 10}, {10.4f, 11.6f},
      {9, 20}, {8.6f, 30}, {8.8f, 37},
      {11.4f, 39}, {11.8f, 40.6f}, {10.6f, 42},
      {11.6f, 43.5f}, {12.6f, 45}, {12.6f, 51}, {11.8f, 52}, {10.2f, 52}, {9.6f, 51}, {9.6f, 48.5f}, {0, 48.5f}});
}
Prof pawn_prof() {
  return turned({
      {0, 0}, {13, 0}, {14, 1}, {14, 3.2f}, {12.8f, 4.8f}, {11, 5.4f}, {11.8f, 7}, {10.6f, 8.8f}, {8, 10.2f},
      {5.6f, 16}, {4.4f, 24}, {4.2f, 28},
      {7.2f, 29.8f}, {7.6f, 31.2f}, {5.8f, 32.4f},
      {4.4f, 33.2f}, {6.6f, 35.5f}, {7.6f, 38.8f}, {7, 42.5f}, {4.8f, 45.3f}, {2.2f, 46.6f}, {0, 46.8f}});
}

// A slab with a flat top at y = 0, rounded corners in plan (rc) and a rounded top edge (re).
// Normals are exact, so the top stays flat and the edge catches a clean line of light.
Mesh rounded_slab(float hx, float hz, float thick, float rc, float re, int cs = 5, int bs = 4) {
  Mesh m;
  const int M = 4 * (cs + 1);
  m.p.push_back(Vec3(0, 0, 0));
  m.n.push_back(Vec3(0, 1, 0));
  auto ring = [&](float inset, float y, float a) {
    for (int c = 0; c < 4; ++c) {
      float sx = (c == 0 || c == 3) ? 1.0f : -1.0f, sz = c < 2 ? 1.0f : -1.0f;
      Vec3 cc(sx * (hx - rc), y, sz * (hz - rc));
      for (int i = 0; i <= cs; ++i) {
        float ph = (PI / 2) * ((float)c + (float)i / (float)cs);
        Vec3 d(std::cos(ph), 0, std::sin(ph));
        m.p.push_back(cc + d * (rc - inset));
        m.n.push_back(normalize(Vec3(d.x * std::sin(a), std::cos(a), d.z * std::sin(a))));
      }
    }
  };
  for (int k = 0; k <= bs; ++k) {
    float a = (PI / 2) * (float)k / (float)bs;
    ring(re * (1 - std::sin(a)), -re * (1 - std::cos(a)), a);
  }
  ring(0, -thick, PI / 2);
  for (int j = 0; j < M; ++j) m.idx.insert(m.idx.end(), {0u, (uint32_t)(1 + (j + 1) % M), (uint32_t)(1 + j)});
  for (int r = 0; r <= bs; ++r)
    for (int j = 0; j < M; ++j) {
      uint32_t a = (uint32_t)(1 + r * M + j), b = (uint32_t)(1 + r * M + (j + 1) % M), c = a + (uint32_t)M, d = b + (uint32_t)M;
      m.idx.insert(m.idx.end(), {a, b, c, b, d, c});
    }
  return m;
}

// Brass as it comes off a lathe: fine rings round the axis that vary the gloss and tilt the normal.
Material turned_brass(Vec3 color, float rough, uint32_t seed) {
  Material m = Material::metal(color, rough);
  m.name = "turned-brass";
  return proc::tex::finish(m, 0.004f, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint;
    Vec3 q(c.po.x * 0.03f, c.po.y, c.po.z * 0.03f);
    noise::N3 n = proc::tex::fbm(q, 0.0011f, 5, fp, seed, 0.75f);
    float lost = 1.0f - proc::tex::keep(0.0003f, fp);
    s.base_color = color * (1.0f + 0.10f * n.v);
    s.roughness = saturate(rough * (1.0f + 0.55f * n.v) + 0.05f * lost);
    s.normal = proc::tex::bump(s.normal, Vec3(0, n.d.y, 0) * 0.000035f);
  });
}

// ---------------------------------------------------------------------------------------------
// The king's fall, simulated once: a slow push to the tipping angle, then an inverted pendulum,
// then two or three rebounds off the stone.
// ---------------------------------------------------------------------------------------------
struct Fall {
  static constexpr double DT = 1.0 / 960.0;
  std::vector<float> theta;        // tilt in radians, one entry per DT from FALL_0
  std::vector<double> hit_time;    // story time of each impact
  std::vector<float> hit_speed;    // angular speed at each impact, radians per second
  float rest = 0;                  // tilt at which the crown touches down
};

// Height of the lowest point of the king when it is tilted by th about its base rim.
float king_lowest(float th) {
  float best = 1e9f, c = std::cos(th), s = std::sin(th);
  for (const Vec2& q : king_prof()) best = std::min(best, q.y * c + (KING_R - q.x) * s);
  return best;
}

const Fall& fall() {
  static const Fall f = [] {
    Fall F;
    F.rest = radians(100.0f);
    for (float a = radians(90.0f); a < radians(120.0f); a += radians(0.02f)) {
      float best = 1e9f, by = 0, c = std::cos(a), s = std::sin(a);
      for (const Vec2& q : king_prof()) {
        float h = q.y * c + (KING_R - q.x) * s;
        if (h < best) { best = h; by = q.y; }
      }
      if (by > 0.03f) { F.rest = a; break; }
    }
    const double lean = 0.80, k = 60.0, tip = radians(27.0f), push = tip + radians(2.0f);
    double th = 0, om = 0;
    bool done = false;
    int n = (int)(2.9 / Fall::DT);
    for (int i = 0; i < n; ++i) {
      double t = i * Fall::DT;
      if (t < lean) {
        double u = t / lean;
        th = push * u * u;
        om = 2 * push * u / lean;
      } else if (!done) {
        om += k * std::sin(th - tip) * Fall::DT;
        th += om * Fall::DT;
        if (th >= F.rest) {
          th = F.rest;
          if (om > 0.5) {
            F.hit_time.push_back(FALL_0 + t);
            F.hit_speed.push_back((float)om);
            om = -0.33 * om;
          } else {
            om = 0;
            done = true;
          }
        }
      }
      F.theta.push_back((float)th);
    }
    return F;
  }();
  return f;
}

float tilt_at(double story) {
  const Fall& F = fall();
  double s = (story - FALL_0) / Fall::DT;
  if (s <= 0) return 0;
  size_t i = (size_t)s;
  if (i + 1 >= F.theta.size()) return F.theta.back();
  return lerp(F.theta[i], F.theta[i + 1], (float)(s - (double)i));
}

Mat4 king_xf(double story) {
  float th = tilt_at(story);
  Vec3 axis = cross(Vec3(0, 1, 0), FALL_DIR);
  Vec3 pivot = KING_POS + FALL_DIR * KING_R;
  float lowest = th > 0 ? king_lowest(th) : 0.0f;
  return Mat4::translate(pivot + Vec3(0, LIFT - lowest, 0)) * Mat4::rotate(axis, th) * Mat4::translate(FALL_DIR * -KING_R) *
         Mat4::rotate_y(KING_YAW);
}

float slide_u(double story) { return ease::in_out_sine(span(story, SLIDE_0, SLIDE_1)); }
Mat4 queen_xf(double story) { return Mat4::translate(lerp(QUEEN_FROM, QUEEN_TO, slide_u(story)) + Vec3(0, LIFT, 0)); }

// The marble is the costliest shader in the frame and the board is flat, so each stone is drawn
// once into a texture of the board's top and looked up from there (a fifth off every frame).
Material baked_top(const Material& src, float half, int n) {
  auto img = std::make_shared<Image>(n, n, 4);
  parallel_for(0, n, [&](int y, int) {
    for (int x = 0; x < n; ++x) {
      ShadeCtx c;
      c.po = c.p = Vec3((((float)x + 0.5f) / (float)n * 2 - 1) * half, 0, (((float)y + 0.5f) / (float)n * 2 - 1) * half);
      c.ng = c.wo = Vec3(0, 1, 0);
      c.footprint = 2 * half / (float)n;
      Surface sf = proc::tex::eval(src, c, Vec3(0, 1, 0));
      float* p = img->px(x, y);
      p[0] = sf.base_color.x; p[1] = sf.base_color.y; p[2] = sf.base_color.z; p[3] = sf.roughness;
    }
  }, 8);
  Material m = src;
  m.shader = [img, half, n](const ShadeCtx& c, Surface& sf) {
    float fx = clampf((c.po.x / half * 0.5f + 0.5f) * (float)n - 0.5f, 0.0f, (float)n - 1.001f);
    float fy = clampf((c.po.z / half * 0.5f + 0.5f) * (float)n - 0.5f, 0.0f, (float)n - 1.001f);
    int x = (int)fx, y = (int)fy;
    float u = fx - (float)x, v = fy - (float)y;
    const float *a = img->px(x, y), *b = img->px(x + 1, y), *d = img->px(x, y + 1), *e = img->px(x + 1, y + 1);
    float o[4];
    for (int k = 0; k < 4; ++k) o[k] = lerp(lerp(a[k], b[k], u), lerp(d[k], e[k], u), v);
    sf.base_color = Vec3(o[0], o[1], o[2]);
    sf.roughness = o[3];
  };
  return m;
}

// ---------------------------------------------------------------------------------------------
// The set
// ---------------------------------------------------------------------------------------------
void build(Scene& s) {
  // Materials.
  Material glass = Material::glass(1.52f, 0.0f, Vec3(3e-6f, 2e-5f, 1e-4f));
  glass.base_color = Vec3(0.86f, 0.90f, 0.95f);
  glass.name = "smoked-glass";
  int m_glass = s.add_material(glass);
  const Vec3 brass(0.87f, 0.61f, 0.23f);
  int m_brass = s.add_material(turned_brass(brass, 0.21f, 7));
  int m_inlay = s.add_material("polished-brass", Material::metal(brass, 0.07f));
  Material light_stone = proc::worn(proc::marble(srgb(0.86f, 0.83f, 0.76f), srgb(0.47f, 0.43f, 0.38f), 0.06f, 0.09f, 3), 0.25f, 0.25f, 5);
  Material dark_stone = proc::worn(proc::marble(srgb(0.045f, 0.060f, 0.058f), srgb(0.50f, 0.52f, 0.47f), 0.085f, 0.06f, 11), 0.25f, 0.25f, 9);
  light_stone = baked_top(light_stone, 4 * S + 0.004f, 1024);
  dark_stone = baked_top(dark_stone, 4 * S + 0.004f, 1024);
  light_stone.name = "light-marble";
  dark_stone.name = "dark-marble";
  int m_light = s.add_material(light_stone), m_dark = s.add_material(dark_stone);
  Material walnut = proc::wood(srgb(0.21f, 0.115f, 0.06f), srgb(0.07f, 0.038f, 0.022f), 0.006f, 0.46f, 4);
  walnut.specular = 0.20f;
  walnut.name = "walnut";
  int m_wood = s.add_material(walnut);
  int m_grout = s.add_material("grout", Material::diffuse(Vec3(0.012f), 0.9f));
  int m_table = s.add_material("table", Material::diffuse(srgb(0.085f, 0.075f, 0.07f), 0.75f));

  // The board: 64 separate tiles with rounded edges, a brass inlay, a walnut frame.
  const float B = 4 * S;
  Mesh tile = rounded_slab(S * 0.5f - 0.00025f, S * 0.5f - 0.00025f, 0.006f, 0.0012f, 0.0006f);
  Mesh light, dark;
  for (int file = 0; file < 8; ++file)
    for (int rank = 0; rank < 8; ++rank) ((file + rank) % 2 ? light : dark).append(tile, Mat4::translate(sq(file, rank)));
  s.add("tiles-light", s.add_mesh(std::move(light)), m_light);
  s.add("tiles-dark", s.add_mesh(std::move(dark)), m_dark);
  s.add("grout", shape::box(B + 0.003f, 0.0045f, B + 0.003f), s.materials[(size_t)m_grout], Mat4::translate(Vec3(0, -0.0090f, 0)));
  const float i0 = B + 0.0003f, iw = 0.0025f, f0 = i0 + iw + 0.0003f, fw = 0.042f;
  int inlay_long = s.add_mesh(rounded_slab(i0 + iw, iw * 0.5f, 0.006f, 0.0006f, 0.0005f));
  int inlay_short = s.add_mesh(rounded_slab(i0 - 0.0002f, iw * 0.5f, 0.006f, 0.0006f, 0.0005f));
  int frame_long = s.add_mesh(rounded_slab(f0 + fw, fw * 0.5f, 0.014f, 0.004f, 0.0025f, 8, 6));
  int frame_short = s.add_mesh(rounded_slab(f0 - 0.0002f, fw * 0.5f, 0.014f, 0.004f, 0.0025f, 8, 6));
  for (int k = 0; k < 2; ++k) {
    float sg = k ? 1.0f : -1.0f;
    s.add("inlay", inlay_long, m_inlay, Mat4::translate(Vec3(0, 0, sg * (i0 + iw * 0.5f))));
    s.add("inlay", inlay_short, m_inlay, Mat4::translate(Vec3(sg * (i0 + iw * 0.5f), 0, 0)) * Mat4::rotate_y(PI / 2));
    s.add("frame", frame_long, m_wood, Mat4::translate(Vec3(0, 0, sg * (f0 + fw * 0.5f))));
    s.add("frame", frame_short, m_wood, Mat4::translate(Vec3(sg * (f0 + fw * 0.5f), 0, 0)) * Mat4::rotate_y(PI / 2));
  }
  s.add("table", shape::plane(8, 8), s.materials[(size_t)m_table], Mat4::translate(Vec3(0, -0.014f, 0)));

  // The pieces.
  const int seg = 96;
  Mesh king = shape::lathe(king_prof(), seg);
  king.append(shape::capsule(1.35f * MM, 6.4f * MM, 24, 6), Mat4::translate(Vec3(0, 99.6f * MM, 0)) * Mat4::rotate_z(PI / 2));
  int k_mesh = s.add_mesh(std::move(king)), q_mesh = s.add_mesh(shape::lathe(queen_prof(), seg));
  int b_mesh = s.add_mesh(shape::lathe(bishop_prof(), seg)), r_mesh = s.add_mesh(shape::lathe(rook_prof(), seg));
  int p_mesh = s.add_mesh(shape::lathe(pawn_prof(), 72));
  auto put = [&](const char* name, int mesh, int mat, int file, int rank) {
    return s.add(name, mesh, mat, Mat4::translate(sq(file, rank) + Vec3(0, LIFT, 0)));
  };
  // Glass (the side that loses): king g8 behind its pawns, and what is left.
  s.add("king", k_mesh, m_glass, king_xf(0));
  put("glass-pawn", p_mesh, m_glass, 5, 6);
  put("glass-pawn", p_mesh, m_glass, 6, 6);
  put("glass-pawn", p_mesh, m_glass, 7, 6);
  put("glass-pawn", p_mesh, m_glass, 2, 6);
  put("glass-pawn", p_mesh, m_glass, 0, 5);
  put("glass-bishop", b_mesh, m_glass, 1, 6);
  put("glass-rook", r_mesh, m_glass, 2, 1);
  // Brass: the queen that mates on e8, backed by the rook on e1.
  s.add("queen", q_mesh, m_brass, queen_xf(0));
  put("brass-king", k_mesh, m_brass, 6, 0);
  put("brass-rook", r_mesh, m_brass, 4, 0);
  put("brass-bishop", b_mesh, m_brass, 1, 2);
  put("brass-pawn", p_mesh, m_brass, 5, 1);
  put("brass-pawn", p_mesh, m_brass, 7, 1);
  put("brass-pawn", p_mesh, m_brass, 2, 2);
  put("brass-pawn", p_mesh, m_brass, 0, 3);

  // Light: one large soft box above and behind the board, one small warm rim light.
  Vec3 aim = KING_POS + Vec3(-0.05f, 0.03f, 0.03f);
  Light box = Light::quad(Vec3(-0.22f, 0.62f, 0.50f), aim, 1.30f, 0.80f, cine::kelvin(6000), 1);
  box.name = "softbox";
  cine::set_irradiance(box, aim, cine::key_irradiance(1.15f));
  s.add_light(box);
  Light rim = Light::quad(Vec3(-0.50f, 0.20f, 0.10f), aim + Vec3(0, 0.02f, 0), 0.07f, 0.50f, cine::kelvin(2900), 1);
  rim.name = "rim";
  cine::set_irradiance(rim, aim, cine::key_irradiance(0.7f));
  s.add_light(rim);
  // Small lamps far across the room, there to melt into ovals. They are one mesh whose shader
  // emits, so the renderer shows and reflects them but never spends light samples on them.
  {
    Mesh lamps;
    std::vector<Vec3> glow;
    for (int i = 0; i < 20; ++i) {
      Rng r = rng_for(0xe6d9u, (uint32_t)i);
      float az = radians(lerp(-24.0f, 78.0f, ((float)i + r.f()) / 20.0f)), dist = lerp(1.5f, 3.0f, r.f());
      Vec3 pos = KING_POS + Vec3(-std::sin(az), 0, std::cos(az)) * dist;
      pos.y = lerp(0.03f, 0.34f, r.f());
      float radius = lerp(0.010f, 0.022f, r.f()), radiance = lerp(0.9f, 7.5f, sqr(r.f()) * r.f());
      glow.push_back(cine::kelvin(lerp(2100.0f, 3600.0f, r.f())) * radiance);
      Mesh ball = shape::sphere(radius, 24, 12);
      for (Vec2& t : ball.uv) t = Vec2((float)i + 0.5f, 0);
      lamps.append(ball, Mat4::translate(pos));
    }
    Material m;
    m.name = "lamps";
    m.base_color = Vec3(0);
    m.specular = 0;
    m.shader = [glow](const ShadeCtx& c, Surface& sf) { sf.emission = glow[(size_t)clampi((int)c.uv.x, 0, (int)glow.size() - 1)]; };
    int id = s.add("lamps", std::move(lamps), m);
    s.objects[(size_t)id].casts_shadow = false;
  }
  // The room: almost black, with a faint warm glow low on the far side so glass has an edge to draw.
  s.sky.kind = Sky::Custom;
  s.sky.strength = 1;
  s.sky.fn = [](Vec3 d) {
    float band = std::exp(-sqr((d.y - 0.02f) / 0.12f));
    Vec3 flat = normalize(Vec3(d.x, 0, d.z) + Vec3(0, 0, 1e-6f));
    float side = 0.5f + 0.5f * dot(flat, normalize(Vec3(-0.45f, 0, 0.89f)));
    return Vec3(0.0035f, 0.0050f, 0.0085f) * (0.4f + 0.6f * saturate(d.y + 0.4f)) + Vec3(0.015f, 0.0085f, 0.0045f) * (band * side * side * side);
  };
}

// ---------------------------------------------------------------------------------------------
// Out-of-focus areas are the noisy part of every frame: sixteen lens samples cannot fill a blur
// disc sixty pixels across. They are also the part that has no fine detail left, so after the
// kit's denoiser each pixel is averaged over a small ellipse that is a fixed share of its own
// circle of confusion. A sample only counts if its own blur reaches the pixel, so nothing sharp
// bleeds into the blur and whatever is in focus is not touched at all.
// ---------------------------------------------------------------------------------------------
void defocus_smooth(const PostCtx& c, Frame& f) {
  const Camera& cam = c.cam;
  if (!(cam.fstop > 0) || !c.q.depth_of_field || f.depth.empty()) return;
  const int w = f.w, h = f.h;
  const float fd = cam.focus_distance(), ap = cam.focal_mm * 0.001f / cam.fstop;
  const float half_w = cam.sensor_mm / (2.0f * cam.focal_mm), half_h = half_w * (float)h / (float)w;
  const float r_max = 0.012f * (float)w, sq = std::max(1.0f, cam.squeeze);
  Image rad(w, h, 1);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      float px = (2.0f * ((float)x + 0.5f) / (float)w - 1.0f) * half_w, py = (1.0f - 2.0f * ((float)y + 0.5f) / (float)h) * half_h;
      float d = f.depth.at(x, y);
      float z = std::isfinite(d) ? d / std::sqrt(1.0f + px * px + py * py) : 1.0e6f;
      float coc = 0.5f * ap * std::fabs(z - fd) / (z * fd) * cam.focal_mm / cam.sensor_mm * (float)w;  // blur radius, pixels
      // Pieces on the board get a wide average; the lamps across the room keep their crisp rims.
      float share = lerp(0.50f, 0.22f, smoothstep(1.0f, 1.6f, z));
      rad.at(x, y) = std::min(r_max, std::max(0.0f, share * (coc - 1.5f)));
    }
  }, 16);
  // Never let the average reach a sharp pixel: the radius grows from zero with the distance to
  // the nearest pixel that is in focus (two-pass chamfer distance), so there is no seam at the
  // outline of a sharp piece, and the streak of a moving one is not cut along its still outline.
  {
    Image dist(w, h, 1);
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) dist.at(x, y) = rad.at(x, y) < 0.5f ? 0.0f : 1.0e4f;
    auto relax = [&](int x, int y, int dx, int dy, float c) {
      int xx = x + dx, yy = y + dy;
      if (xx < 0 || yy < 0 || xx >= w || yy >= h) return;
      dist.at(x, y) = std::min(dist.at(x, y), dist.at(xx, yy) + c);
    };
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) { relax(x, y, -1, 0, 1); relax(x, y, 0, -1, 1); relax(x, y, -1, -1, 1.414f); relax(x, y, 1, -1, 1.414f); }
    for (int y = h - 1; y >= 0; --y)
      for (int x = w - 1; x >= 0; --x) { relax(x, y, 1, 0, 1); relax(x, y, 0, 1, 1); relax(x, y, 1, 1, 1.414f); relax(x, y, -1, 1, 1.414f); }
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) rad.at(x, y) = std::min(rad.at(x, y), 0.7f * std::max(0.0f, dist.at(x, y) - 1.0f));
  }
  const int N = 40;
  Vec2 tap[N];
  for (int i = 0; i < N; ++i) {
    float r = std::sqrt(((float)i + 0.5f) / (float)N), a = 2.39996323f * (float)i;
    tap[i] = Vec2(r * std::cos(a), r * std::sin(a));
  }
  for (int pass = 0; pass < 2; ++pass) {
    Image src = f.color;
    float turn = pass ? 1.2f : 0.0f, ct = std::cos(turn), st = std::sin(turn);
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        float r = rad.at(x, y);
        if (r < 0.5f) continue;
        Vec3 sum = src.rgb(x, y);
        float wsum = 1;
        for (int i = 0; i < N; ++i) {
          Vec2 t(tap[i].x * ct - tap[i].y * st, tap[i].x * st + tap[i].y * ct);
          int xx = x + (int)std::lround(t.x * r / sq), yy = y + (int)std::lround(t.y * r);
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
          float reach = rad.at(xx, yy), dist = r * std::sqrt(((float)i + 0.5f) / (float)N);
          float wgt = saturate((reach - 0.6f * dist) / (0.25f * r + 1e-3f));
          if (wgt <= 0) continue;
          sum += src.rgb(xx, yy) * wgt;
          wsum += wgt;
        }
        f.color.set(x, y, sum / wsum);
      }
    }, 8);
  }
}

// The kit's denoiser steers by the albedo, normal and depth of each pixel centre at shutter open.
// A piece that moves during the exposure no longer lines up with those guides, and its blurred
// outline comes out in ragged steps. Wherever something moves, and as far around it as it travels
// in the exposure, the undenoised samples are kept instead: grain in a moving streak is invisible.
void keep_moving_raw(const Image& raw, Frame& f) {
  if (f.motion.empty() || raw.w != f.w || raw.h != f.h) return;
  const int w = f.w, h = f.h;
  float most = 0;
  Image mask(w, h, 1);
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      const float* m = f.motion.px(x, y);
      float len = std::sqrt(m[0] * m[0] + m[1] * m[1]);
      if (len > 3.0f) { mask.at(x, y) = 1; most = std::max(most, len); }
    }
  if (most <= 0) return;
  const int R = std::min(96, (int)std::ceil(most) + 3), soft = 4;
  for (int pass = 0; pass < 4; ++pass) {  // grow by R (two passes of max), then feather (two of mean)
    Image src = mask;
    bool horizontal = (pass % 2) == 0, grow = pass < 2;
    int rr = grow ? R : soft;
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        float acc = 0;
        int n = 0;
        for (int k = -rr; k <= rr; ++k) {
          int xx = horizontal ? x + k : x, yy = horizontal ? y : y + k;
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
          float v = src.at(xx, yy);
          acc = grow ? std::max(acc, v) : acc + v;
          ++n;
        }
        mask.at(x, y) = grow ? acc : acc / (float)std::max(1, n);
      }
    }, 8);
  }
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      float k = mask.at(x, y);
      if (k > 0) f.color.set(x, y, lerp(f.color.rgb(x, y), raw.rgb(x, y), k));
    }
}

Camera lens_for(Camera cam, float focal, float fstop) {
  cam.focal_mm = focal; cam.fstop = fstop; cam.sensor_mm = 36; cam.squeeze = 1.8f;
  return cam;
}

// ---------------------------------------------------------------------------------------------
// Sound
// ---------------------------------------------------------------------------------------------
bool score(const std::string& wav) {
  au::Mixer mix(FILM);
  // Room tone: two unrelated noises, one a side, with the top and the bottom taken off.
  au::Buffer room((size_t)au::to_samples(FILM));
  room.l = au::pink_noise(FILM, 11);
  room.r = au::pink_noise(FILM, 12);
  au::filter(room, au::Biquad::lowpass(1400));
  au::filter(room, au::Biquad::highpass(70));
  mix.add("room", room, 0, -30);
  // A low pad: a fifth on A, joined by the ninth when the queen moves. It is kept dark, swells
  // toward the move and thins out before the king falls, so the glass lands in a quiet room.
  const Fall& F = fall();
  const double hit = F.hit_time.empty() ? FALL_0 + 1.2 : F.hit_time[0];
  {
    au::Buffer pad = au::pad(FILM, 110.0f, 0.22f, 3);
    pad.mix(au::pad(FILM, 164.81f, 0.20f, 4), 0, au::db_to_gain(-5));
    pad.mix(au::pad(FILM - SLIDE_0, 246.94f, 0.25f, 5), SLIDE_0, au::db_to_gain(-9));
    au::filter(pad, au::Biquad::lowpass(1500));
    for (size_t i = 0; i < pad.size(); ++i) {
      double t = (double)i / au::RATE_D;
      float k = lerp(0.5f, 1.0f, ease::smooth(span(t, 0.4, SLIDE_1))) * (1.0f - 0.62f * pulse(t, RACK_1, hit + 0.05, 0.9, 0.08));
      pad.l[i] *= k; pad.r[i] *= k;
    }
    mix.add("pad", pad, 0, -9);
  }
  // The queen crossing the stone: soft noise shaped by her speed, then a knock as she stops.
  {
    double dur = SLIDE_1 - SLIDE_0;
    au::Mono n = au::pink_noise(dur, 21);
    for (size_t i = 0; i < n.size(); ++i) {
      double u = (double)i / (double)n.size();
      n[i] *= (float)std::pow(std::sin(au::PI_D * u), 1.5);
    }
    au::Buffer slide = au::Buffer::from_mono(n);
    au::filter(slide, au::Biquad::bandpass(1300, 1.1));
    au::filter(slide, au::Biquad::lowpass(3200));
    au::filter(slide, au::Biquad::highpass(350));
    mix.add("fx", slide, SLIDE_0, -15, -0.25f);
    mix.add("fx", au::impact(0.35, 330, 0.30f, 31, au::Solid::Stone), SLIDE_1 - 0.02, -9, 0.15f);
  }
  // Two delicate tones: a bell as the queen arrives, a higher one as the focus finds her.
  mix.add("bell", au::bell(4.5, 880.0f, 0.35f, 41), SLIDE_1, -5, 0.2f);
  mix.add("bell", au::bell(3.5, 1318.5f, 0.30f, 42), RACK_0 + 0.25, -10, -0.25f);
  // The king: glass on stone at every impact, each quieter than the last.
  for (size_t i = 0; i < F.hit_time.size(); ++i) {
    float v = F.hit_speed[i] / std::max(1e-3f, F.hit_speed[0]);
    float db = 20.0f * std::log10(std::max(0.05f, v));
    mix.add("glass", au::impact(1.4, 1750.0f + 260.0f * (float)i, 0.55f, 51 + (uint32_t)i, au::Solid::Glass), F.hit_time[i], -5 + db, -0.3f);
    mix.add("fx", au::impact(0.4, 140.0f, 0.25f, 61 + (uint32_t)i, au::Solid::Wood), F.hit_time[i], -8 + db, -0.3f);
  }
  mix.add("bell", au::bell(3.0, 440.0f, 0.2f, 43), hit + 0.02, -10, 0.0f);
  mix.send("bell", -7).send("glass", -8).send("fx", -14).send("pad", -16);
  mix.reverb.decay = 2.6f;
  mix.reverb.size = 0.9f;
  mix.reverb.damp_hz = 6000;
  mix.reverb_return_db = -2;
  mix.fade(0.5, 0.9);
  bool ok = mix.render(wav);
  std::printf("[score] %s\n", mix.summary().c_str());
  return ok;
}

}  // namespace

int main(int argc, char** argv) {
  // endgame --score-only out.wav   writes the soundtrack alone, for checking the mix
  if (argc == 3 && std::string(argv[1]) == "--score-only") return score(argv[2]) ? 0 : 1;
  Film film("endgame", 1920, 804, 24);
  // What a saved frame of this film is. Raise it with any change to this file that can alter a
  // rendered frame: frames saved before are then rendered again and never taken for current.
  film.scene_revision = "2";
  film.build = build;
  film.animate = [](const FrameCtx& f, Scene& s) {
    s["king"].xf = king_xf(f.story);
    s["queen"].xf = queen_xf(f.story);
  };

  const Vec3 king_mid = KING_POS + Vec3(0, 0.050f, 0);

  film.shot("01-quiet", T1, [=](const FrameCtx& f, Scene&, Camera& cam) {
        float u = (float)f.u;
        cam = lens_for(cam, 65, 2.4f);
        cam.pos = lerp(Vec3(0.250f, 0.088f, -0.790f), Vec3(0.205f, 0.080f, -0.755f), u);
        cam.target = Vec3(0.088f, 0.049f, -0.1925f);
        cam.focus = cine::focus_depth(cam, king_mid);
      })
      .lens(65)
      .describe("Close on the glass king, left third. Slow truck and push. Pawns, the far board and the lamps melt behind.");

  film.shot("02-the-move", T2, [=](const FrameCtx& f, Scene&, Camera& cam) {
        float u = (float)f.u;
        cam = lens_for(cam, 50, 2.2f);
        Vec3 t(0.0825f, 0.052f, -0.1925f);
        Vec3 away = normalize(Vec3(0.77f, 0, -0.63f));
        cam.pos = t + away * lerp(0.47f, 0.445f, u) + Vec3(0, 0.030f, 0);
        cam.target = t;
        float near_m = cine::focus_depth(cam, king_mid), far_m = cine::focus_depth(cam, QUEEN_TO + Vec3(0, 0.05f, 0));
        cam.focus = lerp(near_m, far_m, ease::smoother(span(f.story, RACK_0, RACK_1)));
      })
      .lens(50)
      .describe("Along the back rank. The brass queen glides in behind the glass king and stops; focus racks from king to queen.");

  film.shot("03-resign", T3, [=](const FrameCtx& f, Scene&, Camera& cam) {
        float u = (float)f.u;
        cam = lens_for(cam, 65, 2.4f);
        cam.pos = lerp(Vec3(0.095f, 0.086f, -0.835f), Vec3(0.105f, 0.080f, -0.790f), ease::out_quad(u));
        cam.target = Vec3(0.128f, 0.047f, -0.1925f);
        // Focus follows the king down: from its axis to the middle of where it comes to lie.
        Vec3 lying = KING_POS + FALL_DIR * 0.062f + Vec3(0, 0.016f, 0);
        float k = smoothstep(0.45f, 1.0f, tilt_at(f.story) / fall().rest);
        cam.focus = cine::focus_depth(cam, lerp(king_mid, lying, k));
      })
      .lens(65)
      .describe("King and queen on the same rank. The king is tipped, falls toward the corner, rocks and rests. Slow push-in.");

  film.preview_q.scale = 0.25f; film.preview_q.spp = 10; film.preview_q.max_depth = 8;
  // Full size, and every final frame also uses the samples of three frames on each side: about
  // seven times the light per pixel wherever the picture holds still, for the price of sixteen samples.
  film.final_q.scale = 1.0f; film.final_q.spp = 16; film.final_q.max_depth = 10;
  film.temporal.radius = 3;
  film.final_q.clamp_indirect = 8;

  Look look;
  look.exposure = 0.35f;
  look.temperature = 6200;
  look.contrast = 1.08f;
  look.bloom = 0.07f;
  look.halation = 0.15f;
  look.vignette = 0.30f;
  look.chromatic_aberration = 0.0012f;
  look.grain = ENDGAME_GRAIN;
  film.grade = [look](const PostCtx& c, const Frame& f, Image& d) {
    Look l = look;
    double t = c.f.film_time;
    // The picture comes up from half over eight frames and sinks to a fifth at the end. Neither end
    // is ever black, so the film can be cut into a reel without a dead frame.
    l.fade = std::max(0.55f * (1.0f - ease::smooth(span(t, 0.0, 0.33))), 0.80f * ease::smooth(span(t, FILM - 0.6, FILM - 1.0 / 24.0)));
    grade_frame(l, c, f, d);
  };
  film.score = score;
  // The seven frames in which the king falls fastest (190 to 195, 197) get three times the samples: its streak
  // is kept undenoised (see keep_moving_raw), so that is where the samples show.
  film.render = [](const RenderJob& job, Frame& out) {
    RenderJob j = job;
    if (job.mode == Mode::Final && std::fabs(tilt_at(job.time + 1.0 / 48.0) - tilt_at(job.time)) > 0.04f) j.q.spp *= 3;
    render_frame(j, out);
  };
  film.denoise = [](const PostCtx& c, Frame& f) {
    if (std::getenv("EG_STATS"))  // cost of a frame in rays, which does not depend on how busy the machine is
      std::printf("[stats] frame %d: %dx%d, %.1f M rays, %.2f s render, %.2f M rays/s\n", c.f.frame, f.w, f.h, (double)f.rays * 1e-6, f.seconds,
                  (double)f.rays * 1e-6 / std::max(1e-6, f.seconds));
    Image raw = f.color;
    denoise_frame(c, f);
    keep_moving_raw(raw, f);
    defocus_smooth(c, f);
  };
  return lk::run(film, look, argc, argv);
}
