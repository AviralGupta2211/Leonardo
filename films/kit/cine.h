// Leonardo film kit · cine.h
// What a camera crew and a gaffer carry in their heads, as functions.
//
// A film written in C++ tends to place its cameras by guessing coordinates. This header lets the
// film say what it wants in a film maker's words and get numbers that are right:
//
//   framing   frame(subject, {MediumCloseUp, left third, 30 degrees round, a little above}, lens)
//   moves     dolly, truck, crane, push_in, push_in_on, pan, tilt, arc, dolly_zoom, rack_focus, whip_pan, handheld
//   focus     depth of field, hyperfocal distance, the f-stop for a wanted background blur, EV
//   motion    the fastest pan that does not judder, motion blur in pixels, frames per beat
//   light     three-point rig, rim, overhead soft box, product sweep, practicals, sun and sky presets
//
// Everything is a pure function of its inputs. Nothing keeps state, so any frame can be computed
// on its own. Angles are radians except where a crew would say degrees or stops; lens values are
// millimetres and f-stops, as on the lens barrel.
//
// Conventions shared with anim.h: azimuth 0 is +Z and grows toward +X (as lk::orbit); elevation is
// up from the horizon. Film coordinates are (0, 0) at the top-left and (1, 1) at the bottom-right,
// as Camera::project returns them.
#pragma once

#include "anim.h"
#include "core.h"
#include "scene.h"
#include "sketch.h"

namespace lk {
namespace cine {

// Pass AUTO where a number is optional and the preset should decide.
constexpr float AUTO = -1.0e30f;
inline bool is_auto(float v) { return v < -1.0e29f; }

// Turn a vector about +Y. Positive angles take +Z toward +X: counter-clockwise seen from above.
inline Vec3 turn_y(Vec3 v, float a) {
  float c = std::cos(a), s = std::sin(a);
  return {v.x * c + v.z * s, v.y, -v.x * s + v.z * c};
}
// Unit vector at an azimuth and elevation, and back again.
inline Vec3 dir_from_angles(float azimuth, float elevation) {
  float ce = std::cos(elevation);
  return {std::sin(azimuth) * ce, std::sin(elevation), std::cos(azimuth) * ce};
}
inline float azimuth_of(Vec3 d) { return std::atan2(d.x, d.z); }
inline float elevation_of(Vec3 d) { return std::asin(clampf(normalize(d).y, -1.0f, 1.0f)); }

// A lens to hand to the solvers: a Camera whose position does not matter yet.
inline Camera lens(float focal_mm, float fstop = 0, float sensor_mm = 36) {
  Camera c;
  c.focal_mm = focal_mm; c.fstop = fstop; c.sensor_mm = sensor_mm;
  return c;
}

// ---------------------------------------------------------------------------------------------
// Subjects and shot sizes
// ---------------------------------------------------------------------------------------------
// Where the landmarks of a standing adult sit, as fractions of height from the floor. Rounded from
// the usual anthropometric proportions (eyes 0.936, shoulders 0.818, hips 0.53, knees 0.285).
namespace body {
constexpr float eyes = 0.936f, chin = 0.870f, shoulders = 0.818f, chest = 0.720f, waist = 0.560f,
                thigh = 0.330f, knees = 0.285f;
}

// What the camera is asked to look at.
struct Subject {
  Vec3 base{0, 0, 0};    // the point on the ground under its centre
  float height = 1.75f;  // metres
  float width = 0.5f;    // widest horizontal extent, metres
  Vec3 facing{0, 0, 1};  // the way it looks; a camera at azimuth 0 stands in front of it
  bool person = true;    // true: frame by head, eyes and waist. false: frame around the centre
  Aabb bounds;           // the thing's true box when it is known; empty otherwise

  static Subject person_at(Vec3 feet, float height = 1.75f, Vec3 facing = Vec3(0, 0, 1)) {
    Subject s;
    s.base = feet; s.height = height; s.width = 0.28f * height; s.facing = facing; s.person = true;
    return s;
  }
  // A thing given by a point on the ground and a height.
  static Subject object_at(Vec3 base, float height, float width = 0, Vec3 facing = Vec3(0, 0, 1)) {
    Subject s;
    s.base = base; s.height = height; s.width = width > 0 ? width : height; s.facing = facing; s.person = false;
    return s;
  }
  // A thing given by its bounding box.
  static Subject from_box(const Aabb& b, Vec3 facing = Vec3(0, 0, 1)) {
    Subject s;
    Vec3 c = b.centre(), e = b.size();
    s.base = Vec3(c.x, b.lo.y, c.z);
    s.height = std::max(1e-4f, e.y);
    s.width = std::max(1e-4f, std::sqrt(e.x * e.x + e.z * e.z));  // the diagonal: safe from any side
    s.facing = facing; s.person = false; s.bounds = b;
    return s;
  }
  Vec3 at(float fraction) const { return base + Vec3(0, height * fraction, 0); }
  Vec3 top() const { return at(1.0f); }
  Vec3 centre() const { return at(0.5f); }
  // The point the eye goes to: the eyes of a person, the middle of a thing.
  Vec3 eyes() const { return at(person ? body::eyes : 0.5f); }
  Aabb box() const {
    if (!bounds.empty()) return bounds;
    Aabb b;
    b.grow(base - Vec3(width * 0.5f, 0, width * 0.5f));
    b.grow(base + Vec3(width * 0.5f, height, width * 0.5f));
    return b;
  }
};

// World-space box of one object in a scene, and a subject made from it.
inline Aabb world_box(const Scene& sc, int object) {
  Aabb b;
  if (object < 0 || (size_t)object >= sc.objects.size()) return b;
  const Object& o = sc.objects[(size_t)object];
  if (o.mesh < 0 || (size_t)o.mesh >= sc.meshes.size()) return b;
  return xf_aabb(o.xf, sc.meshes[(size_t)o.mesh]->bounds());
}
inline Subject subject_of(const Scene& sc, const std::string& name, Vec3 facing = Vec3(0, 0, 1)) {
  return Subject::from_box(world_box(sc, sc.find(name)), facing);
}

// The named shot sizes, loosest to tightest.
enum class ShotSize { ExtremeWide, Wide, Full, MediumWide, Medium, MediumCloseUp, CloseUp, BigCloseUp, ExtremeCloseUp };
constexpr int shot_size_count = 9;

// A size says which part of the subject the frame is fitted to and where its two ends land.
struct SizeSpec {
  const char* name;
  const char* abbr;
  float lo, hi;       // the part of the subject, as fractions of its height from the ground
  float top, bottom;  // where `hi` and `lo` land on screen: 0 is the top edge, 1 the bottom edge
};
// People: the frame line cuts the body where the name says, with the usual headroom.
//   ExtremeWide     figure 12% of frame height, feet near the lower third
//   Wide            figure 40% of frame height (long shot)
//   Full            head to toe with 8% headroom and 6% under the feet
//   MediumWide      cut at mid thigh (cowboy, American, three-quarter shot)
//   Medium          cut just below the waist
//   MediumCloseUp   cut at the chest
//   CloseUp         cut just below the shoulders, 5% headroom
//   BigCloseUp      forehead to chin; the frame crops the top of the head (choker)
//   ExtremeCloseUp  the eyes
inline SizeSpec size_spec(ShotSize s) {
  switch (s) {
    case ShotSize::ExtremeWide: return {"extreme wide", "EWS", 0.0f, 1.0f, 0.56f, 0.68f};
    case ShotSize::Wide: return {"wide", "WS", 0.0f, 1.0f, 0.30f, 0.70f};
    case ShotSize::Full: return {"full", "FS", 0.0f, 1.0f, 0.08f, 0.94f};
    case ShotSize::MediumWide: return {"medium wide", "MWS", body::thigh, 1.0f, 0.08f, 1.0f};
    case ShotSize::Medium: return {"medium", "MS", body::waist, 1.0f, 0.08f, 1.0f};
    case ShotSize::MediumCloseUp: return {"medium close-up", "MCU", body::chest, 1.0f, 0.07f, 1.0f};
    case ShotSize::CloseUp: return {"close-up", "CU", 0.80f, 1.0f, 0.05f, 1.0f};
    case ShotSize::BigCloseUp: return {"big close-up", "BCU", 0.86f, 0.985f, 0.0f, 1.0f};
    default: return {"extreme close-up", "ECU", 0.91f, 0.96f, 0.0f, 1.0f};
  }
}
inline const char* size_name(ShotSize s) { return size_spec(s).name; }
// Height of the frame at the subject, in subject heights. Below 1 the frame cuts the subject.
//   EWS 8.33, WS 2.5, FS 1.16, MWS 0.73, MS 0.48, MCU 0.30, CU 0.21, BCU 0.125, ECU 0.05
inline float frame_heights(ShotSize s) {
  SizeSpec p = size_spec(s);
  return (p.hi - p.lo) / (p.bottom - p.top);
}
// The subject's whole height on screen as a fraction of frame height (above 1 when it is cut).
inline float screen_height(ShotSize s) { return 1.0f / frame_heights(s); }

// A request for a shot, in the words a director would use.
struct Framing {
  ShotSize size = ShotSize::Medium;
  float screen_x = 0.5f;    // where the subject stands across the frame: 0 left edge, 1 right edge
  float azimuth = 0;        // camera position round the subject from its front; positive toward screen right
                            // of a frontal view (the subject's left). PI/2 is a profile, PI is from behind
  float elevation = 0;      // camera above the subject's eye line (positive looks down), limited to 60 degrees
  float headroom = AUTO;    // gap between the top of the subject and the top of the frame, as a
                            // fraction of frame height. AUTO uses the size's own. Negative crops the head
  float roll = 0;           // dutch angle
  float scale = 1;          // 1.2 is 20% looser than the named size, 0.85 a little tighter
  float pivot = AUTO;       // the height, as a fraction of the subject, that azimuth and elevation are
                            // measured from. AUTO: the eyes of a person, the middle of a thing
};

// Rule of thirds: screen positions of the two vertical lines.
constexpr float left_third = 1.0f / 3.0f, right_third = 2.0f / 3.0f;

// Lead room (looking room, nose room): put the subject off-centre, away from the way it looks,
// so the empty part of the frame is in front of it. `azimuth` is the Framing azimuth.
// A profile (PI/2) lands on a third line when amount is 1/6.
inline float lead_x(float azimuth, float amount = 1.0f / 6.0f) { return 0.5f + amount * std::sin(azimuth); }
// The same for a subject moving or looking along `heading` (world space) as seen by a camera that exists already.
inline float lead_x(const Camera& cam, Vec3 heading, float amount = 1.0f / 6.0f) {
  Vec3 r, u, f;
  cam.basis(r, u, f);
  return 0.5f - amount * dot(normalize(heading), r);
}

namespace detail {

struct Ruler {
  float y_bot, y_top;  // two heights on the subject's vertical axis, metres above its base
  float y_anchor;      // the height on that axis whose place on screen is fixed
  float sy_anchor;     // where the anchor lands: 0 is the top edge of the frame, 1 the bottom
  float sy_span;       // how much of the frame height the two ends are apart
};

// The ruler for a subject, size and headroom, seen from `elevation`. `aspect` matters for things
// wider than they are tall.
inline Ruler ruler_for(const Subject& s, const Framing& f, float aspect, float elevation) {
  SizeSpec p = size_spec(f.size);
  float scale = std::max(0.05f, f.scale);
  Ruler r;
  if (s.person) {
    // A person is hung from the top of the framed part: headroom is what the eye checks first.
    float lo = p.lo, top = p.top, bottom = p.bottom;
    if (p.lo > 0) {
      lo = p.hi - (p.hi - p.lo) * scale;
      if (lo < 0) {  // loosened until the whole figure shows
        bottom = top + (bottom - top) * p.hi / ((p.hi - p.lo) * scale);
        lo = 0;
      }
    } else {
      bottom = top + (bottom - top) / scale;
    }
    if (!is_auto(f.headroom) && p.hi >= 1.0f) { bottom += f.headroom - top; top = f.headroom; }
    r.y_bot = lo * s.height; r.y_top = p.hi * s.height;
    r.y_anchor = r.y_top; r.sy_anchor = top; r.sy_span = bottom - top;
  } else {
    // A thing is framed about its middle. Its size is what it covers seen from this height: its own
    // height foreshortened plus its footprint tipped into view, or its width if that fills the frame first.
    float ce = std::cos(elevation), se = std::fabs(std::sin(elevation));
    float extent = std::max(s.height * ce + s.width * se, s.width / std::max(0.1f, aspect));
    float span = frame_heights(f.size) * scale * extent / std::max(0.2f, ce);  // metres of upright ruler across the frame
    r.y_bot = s.height * 0.5f - span * 0.5f; r.y_top = s.height * 0.5f + span * 0.5f;
    r.y_anchor = s.height * 0.5f; r.sy_anchor = 0.5f; r.sy_span = 1.0f;
    if (!is_auto(f.headroom)) r.sy_anchor += f.headroom - (0.5f - 0.5f * s.height / span);
  }
  return r;
}

// Places the camera on the ray from `pivot` along `toward_cam`, turned and set back so that the
// ruler's anchor lands at (screen_x, sy_anchor) and its two ends are sy_span apart.
//
// With the direction from camera to anchor known, the tilt and pan that put the anchor at a given
// film position have a closed form, and so does the depth that gives the ruler its size. That
// direction depends slightly on the distance, so the two are repeated until they agree.
inline Camera solve(Vec3 foot, const Ruler& rl, Vec3 pivot, Vec3 toward_cam, float screen_x, float roll, Camera cam,
                    float aspect) {
  Vec3 A = foot + Vec3(0, rl.y_anchor, 0);
  float p = rl.y_top - rl.y_anchor, q = rl.y_bot - rl.y_anchor;  // the ruler's ends, measured from the anchor
  float L = std::max(1e-5f, p - q);
  float half_w = cam.sensor_mm / (2.0f * cam.focal_mm), half_h = half_w / aspect;
  // Film offsets of the anchor in the rolled frame, then in the level frame the solve works in.
  float txr = (2.0f * (screen_x + cam.shift.x) - 1.0f) * half_w;
  float tyr = (1.0f - 2.0f * (rl.sy_anchor + cam.shift.y)) * half_h;
  float cr = std::cos(roll), sr = std::sin(roll);
  float tx = txr * cr - tyr * sr, ty = txr * sr + tyr * cr;
  float K = 2.0f * half_h * std::max(1e-5f, rl.sy_span);
  float k = 1.0f / std::sqrt(1.0f + tx * tx + ty * ty), m = std::sqrt(1.0f + ty * ty), alpha = std::atan(ty);
  Vec3 w = normalize(toward_cam);
  if (length2(w) == 0) w = Vec3(0, 0, 1);
  // Tilt, then pan, that put the direction D (camera to anchor) at film offset (tx, ty); and the
  // depth of the anchor at which the ruler's ends are K apart on the film. With the camera looking
  // along F, a point y metres up the ruler is at depth z + y sin(phi) and at film height
  // (z ty + y cos(phi)) / depth, which makes the size condition a quadratic in z.
  auto aim = [&](Vec3 C, Vec3& F) {
    Vec3 D = normalize(A - C);
    float phi = std::asin(clampf(D.y / (k * m), -1.0f, 1.0f)) - alpha;
    float sp = std::sin(phi), g = std::cos(phi) - ty * sp;
    float th = std::atan2(D.z, D.x) - std::atan2(tx, g);
    F = Vec3(std::cos(phi) * std::cos(th), sp, std::cos(phi) * std::sin(th));
    float a1 = K * sp * (p + q) - L * g;
    float z = (-a1 + safe_sqrt(a1 * a1 - 4.0f * K * K * p * q * sp * sp)) / (2.0f * K);
    return std::max(1e-4f, z);
  };
  float t = L / K;
  Vec3 F(0, 0, -1);
  float z = t;
  for (int it = 0; it < 40; ++it) {
    z = aim(pivot + w * t, F);
    float d = z / k;
    // Slide the camera along its ray until it is that far from the anchor.
    Vec3 e = A - pivot;
    float b = dot(e, w);
    float t_new = b + safe_sqrt(b * b - dot(e, e) + d * d);
    bool done = std::fabs(t_new - t) <= 1e-6f * std::max(1.0f, t);
    t = t_new;
    if (done && it > 0) break;
  }
  // One last aim from the final position, so the anchor is exactly where asked.
  Vec3 C = pivot + w * t;
  z = aim(C, F);
  cam.pos = C;
  cam.up = Vec3(0, 1, 0);
  cam.roll = roll;
  float zf = dot(pivot - C, F);  // focus on the pivot: the eyes of a person
  cam.target = C + F * (zf > 1e-3f ? zf : z);
  cam.focus = 0;
  return cam;
}

}  // namespace detail

// ---------------------------------------------------------------------------------------------
// Measuring a frame
// ---------------------------------------------------------------------------------------------
// The picture areas that survive cropping and overscan, as a share of the frame in each direction
// (SMPTE ST 2046-1 for 16:9: action 93%, titles 90%. The older RP 218 used 90% and 80%).
constexpr float action_safe = 0.93f, title_safe = 0.90f;

struct ScreenBox {
  Vec2 lo{0, 0}, hi{0, 0};  // outline on the film; may reach outside 0..1
  float in_frame = 0;       // share of the outline's area inside the frame
  float in_action = 0;      // share inside the action-safe area
  float in_title = 0;       // share inside the title-safe area
  bool in_front = false;    // false when all of it is behind the camera
  float width() const { return hi.x - lo.x; }
  float height() const { return hi.y - lo.y; }
  Vec2 centre() const { return (lo + hi) * 0.5f; }
};

namespace detail {
inline float overlap1(float a0, float a1, float b0, float b1) {
  if (a1 - a0 < 1e-7f) return (a0 >= b0 && a0 <= b1) ? 1.0f : 0.0f;
  return std::max(0.0f, std::min(a1, b1) - std::max(a0, b0)) / (a1 - a0);
}
inline float share_inside(Vec2 lo, Vec2 hi, float safe) {
  float m = (1.0f - safe) * 0.5f;
  return overlap1(lo.x, hi.x, m, 1.0f - m) * overlap1(lo.y, hi.y, m, 1.0f - m);
}
}  // namespace detail

// Where a box lands on screen and how much of it is in the picture. Uses Camera::project on the
// box's edges, cut at the camera plane so a box that straddles the camera still gives an answer.
inline ScreenBox screen_box(const Camera& cam, const Aabb& box, float aspect) {
  ScreenBox out;
  if (box.empty()) return out;
  Vec3 r, u, f;
  cam.basis(r, u, f);
  const float near_z = 1e-3f;
  Vec3 c[8];
  float z[8];
  for (int i = 0; i < 8; ++i) {
    c[i] = Vec3(i & 1 ? box.hi.x : box.lo.x, i & 2 ? box.hi.y : box.lo.y, i & 4 ? box.hi.z : box.lo.z);
    z[i] = dot(c[i] - cam.pos, f);
  }
  out.lo = Vec2(INF, INF); out.hi = Vec2(-INF, -INF);
  auto put = [&](Vec3 p) {
    Vec2 s;
    if (!cam.project(p, aspect, s)) return;
    out.lo = Vec2(std::min(out.lo.x, s.x), std::min(out.lo.y, s.y));
    out.hi = Vec2(std::max(out.hi.x, s.x), std::max(out.hi.y, s.y));
    out.in_front = true;
  };
  for (int i = 0; i < 8; ++i)
    for (int b = 0; b < 3; ++b) {
      int j = i | (1 << b);
      if (j == i) continue;
      if (z[i] < near_z && z[j] < near_z) continue;
      Vec3 p = c[i], q = c[j];
      if (z[i] < near_z) p = lerp(c[i], c[j], (near_z - z[i]) / (z[j] - z[i]));
      if (z[j] < near_z) q = lerp(c[j], c[i], (near_z - z[j]) / (z[i] - z[j]));
      put(p); put(q);
    }
  if (!out.in_front) { out.lo = out.hi = Vec2(0, 0); return out; }
  out.in_frame = detail::share_inside(out.lo, out.hi, 1.0f);
  out.in_action = detail::share_inside(out.lo, out.hi, action_safe);
  out.in_title = detail::share_inside(out.lo, out.hi, title_safe);
  return out;
}
inline ScreenBox screen_box(const Camera& cam, const Subject& s, float aspect) { return screen_box(cam, s.box(), aspect); }

// The plain projection of a subject's vertical axis: the distance down the screen between its top
// and its base, as a fraction of frame height. 0 if either end is behind the camera. In a tight
// shot the base is far outside the picture and deeper than the head, so this is less than the size
// the picture shows; measured_height is the one to compare with screen_height().
inline float projected_height(const Camera& cam, const Subject& s, float aspect) {
  Vec2 a, b;
  if (!cam.project(s.top(), aspect, a) || !cam.project(s.base, aspect, b)) return 0;
  return std::fabs(b.y - a.y);
}

// Height on screen of a subject's whole vertical axis, base to top, as a fraction of frame height,
// at the size the picture shows it. When the frame cuts the subject, the stretch of the axis
// between the top and bottom edges of the frame is measured and scaled up to the whole height, so
// a medium close-up reads 3.32, the figure screen_height() gives for it, whatever the camera's
// tilt. When the whole axis is in the frame this is its projection. Measured in a level frame, so
// a dutch angle does not shorten it. 0 if all of the axis is behind the camera.
inline float measured_height(const Camera& cam, const Subject& s, float aspect) {
  Vec3 r, u, f;
  cam.basis(r, u, f);
  float half_h = cam.sensor_mm / (2.0f * cam.focal_mm * aspect);
  Vec3 e0 = s.base - cam.pos, e1 = s.top() - cam.pos;
  // Along the axis, point(t) = base + t (top - base), depth and the film numerators are linear in t.
  float z0 = dot(e0, f), z1 = dot(e1, f);
  float y0 = dot(e0, u), y1 = dot(e1, u);                     // upward on the film, in the frame as it is rolled
  Vec3 level_up = u * std::cos(cam.roll) + r * std::sin(cam.roll);
  float l0 = dot(e0, level_up), l1 = dot(e1, level_up);       // upward in a level frame
  // Keeps the part of [ta, tb] on which g, linear from g0 at the base to g1 at the top, is not negative.
  float ta = 0, tb = 1;
  auto keep = [&](float g0, float g1) {
    if (g0 < 0 && g1 < 0) tb = ta - 1;
    else if (g0 < 0) ta = std::max(ta, g0 / (g0 - g1));
    else if (g1 < 0) tb = std::min(tb, g0 / (g0 - g1));
  };
  const float near_z = 1e-3f;
  keep(z0 - near_z, z1 - near_z);
  if (tb <= ta) return 0;
  float front_a = ta, front_b = tb;
  // Film height is y / z: at most `top` to be under the top edge, at least -`bottom` to be over the bottom edge.
  float top = half_h * (1.0f - 2.0f * cam.shift.y), bottom = half_h * (1.0f + 2.0f * cam.shift.y);
  keep(z0 * top - y0, z1 * top - y1);
  keep(y0 + z0 * bottom, y1 + z1 * bottom);
  if (tb - ta < 1e-5f) { ta = front_a; tb = front_b; }        // none of it is in the frame: measure what is in front
  auto film_y = [&](float t) { return (l0 + (l1 - l0) * t) / (z0 + (z1 - z0) * t); };
  return std::fabs(film_y(tb) - film_y(ta)) / (2.0f * half_h * (tb - ta));
}

namespace detail {
inline Camera frame_dir(const Subject& s, const Framing& f, Vec3 toward_cam, const Camera& lens_, float aspect) {
  Ruler r = ruler_for(s, f, aspect, elevation_of(toward_cam));
  Vec3 pivot = s.at(is_auto(f.pivot) ? (s.person ? body::eyes : 0.5f) : f.pivot);
  Camera cam = solve(s.base, r, pivot, toward_cam, f.screen_x, f.roll, lens_, aspect);
  if (s.person || frame_heights(f.size) < 1.0f) return cam;
  // A whole thing (full, wide, extreme wide) is fitted by its outline, because a wide lens close to
  // a big object swells its near corner. The larger side of the outline, as a share of the frame,
  // is brought to the size's own share, and the outline is centred where asked.
  float want = screen_height(f.size) / std::max(0.05f, f.scale);
  float half = 0.5f * (r.y_top - r.y_bot), sx = f.screen_x;
  for (int it = 0; it < 10; ++it) {
    ScreenBox b = screen_box(cam, s.box(), aspect);
    float got = std::max(b.height(), b.width());
    if (!b.in_front || got <= 0) break;
    float gain = got / want;
    float cy = is_auto(f.headroom) ? 0.5f : f.headroom + 0.5f * b.height() / gain;
    half *= gain;
    r.y_bot = r.y_anchor - half; r.y_top = r.y_anchor + half;
    r.sy_anchor = cy - (b.centre().y - r.sy_anchor) / gain;
    sx = f.screen_x - (b.centre().x - sx) / gain;
    cam = solve(s.base, r, pivot, toward_cam, sx, f.roll, lens_, aspect);
    if (std::fabs(gain - 1.0f) < 1e-4f && it > 1) break;
  }
  return cam;
}
}  // namespace detail

// The camera for a framing request. `lens_` supplies focal length, sensor, f-stop and shift; the
// result has its position, target and roll set, and focuses on the subject's eyes (or middle).
//   Camera cam = cine::frame(Subject::person_at({0, 0, 0}),
//                            {ShotSize::MediumCloseUp, cine::left_third, radians(30), radians(8)}, cine::lens(50, 2.8f));
inline Camera frame(const Subject& s, const Framing& f, const Camera& lens_, float aspect = 16.0f / 9.0f) {
  float az = azimuth_of(s.facing) + f.azimuth;
  float el = clampf(f.elevation, -radians(60.0f), radians(60.0f));
  return detail::frame_dir(s, f, dir_from_angles(az, el), lens_, aspect);
}
inline Camera frame(const Subject& s, const Framing& f, float focal_mm, float aspect = 16.0f / 9.0f) {
  return frame(s, f, lens(focal_mm), aspect);
}

// ---------------------------------------------------------------------------------------------
// Two subjects: the line of action, over-the-shoulder, two-shot
// ---------------------------------------------------------------------------------------------
// The 180-degree rule: draw a line through two people who face each other. Every camera position
// for the scene stays on one side of it, so each keeps the same side of the screen from shot to shot.
// +1 when `p` is to the right of the line from a to b (seen from above, walking from a to b), else -1.
inline int side_of_line(Vec3 p, Vec3 a, Vec3 b) {
  Vec3 l = b - a, c = p - a;
  return l.x * c.z - l.z * c.x >= 0 ? 1 : -1;
}
inline bool same_side(const Camera& c1, const Camera& c2, const Subject& a, const Subject& b) {
  return side_of_line(c1.pos, a.base, b.base) == side_of_line(c2.pos, a.base, b.base);
}

struct OverShoulder {
  ShotSize size = ShotSize::MediumCloseUp;  // size of the far subject, the one whose face we see
  int side = 1;           // +1: camera to the right of the line from near to far, near shoulder at frame left
  float far_x = AUTO;     // where the far subject stands on screen. AUTO: 0.60 for side +1, 0.40 for side -1
  float near_x = AUTO;    // where the near subject's head lands. AUTO: 0.14 for side +1, 0.86 for side -1
  float back = 0.7f;      // least distance from the camera to the near subject's head, metres
  bool fit_lens = true;   // lengthen the lens when the given one would put the camera in front of the near subject
  float lift = 0.05f;     // camera height above the near subject's eyes, metres
};

// Over the shoulder of the near subject, looking at the far one. The lens in the result may be longer than the one
// given (see fit_lens). For the reverse angle swap the subjects and negate `side`; or use reverse_pair.
inline Camera over_shoulder(const Subject& near_s, const Subject& far_s, const OverShoulder& o, const Camera& lens_,
                            float aspect = 16.0f / 9.0f) {
  int side = o.side >= 0 ? 1 : -1;
  float far_x = is_auto(o.far_x) ? 0.5f + 0.10f * (float)side : o.far_x;
  float near_x = is_auto(o.near_x) ? 0.5f - 0.36f * (float)side : o.near_x;
  Vec3 head_n = near_s.eyes(), eye_f = far_s.eyes();
  Vec3 to_near(head_n.x - eye_f.x, 0, head_n.z - eye_f.z);
  float gap = length(to_near);
  to_near = gap > 0 ? to_near / gap : Vec3(0, 0, 1);
  Camera ln = lens_;
  Framing fr;
  fr.size = o.size; fr.screen_x = far_x;
  float el = std::atan2(head_n.y + o.lift - eye_f.y, gap + o.back);
  Camera cam = ln;
  for (int pass = 0; pass < 4; ++pass) {
    // Turning the camera's position round the far subject slides the near head across the frame.
    // Find the angle that puts it at near_x.
    auto at_angle = [&](float a) {
      Vec3 dir = turn_y(to_near, (float)side * a);
      dir = normalize(Vec3(dir.x * std::cos(el), std::sin(el), dir.z * std::cos(el)));
      return detail::frame_dir(far_s, fr, dir, ln, aspect);
    };
    auto miss = [&](float a) {
      Vec2 s;
      Camera c = at_angle(a);
      if (!c.project(head_n, aspect, s)) return 1.0f;
      return (s.x - near_x) * (float)side;  // positive: the near head is still too close to the middle
    };
    float a0 = 0, a1 = radians(70.0f);
    for (int i = 0; i < 28; ++i) {
      float am = 0.5f * (a0 + a1);
      if (miss(am) > 0) a0 = am; else a1 = am;
    }
    cam = at_angle(0.5f * (a0 + a1));
    float behind = distance(cam.pos, head_n);
    float reach = distance(cam.pos, eye_f);
    bool in_front = dot(cam.pos - head_n, to_near) < 0;
    if (!o.fit_lens || (!in_front && behind >= o.back * 0.98f)) break;
    // The camera's distance from the far subject grows in step with focal length.
    float want = in_front ? gap + o.back : reach + (o.back - behind);
    ln.focal_mm *= clampf(want / std::max(1e-3f, reach), 1.02f, 4.0f);
  }
  return cam;
}

struct CameraPair { Camera a, b; };
// Shot and reverse shot of two people talking: over b's shoulder onto a, and over a's onto b, both
// on the same side of the line so their eyelines meet across the cut.
inline CameraPair reverse_pair(const Subject& a, const Subject& b, OverShoulder o, const Camera& lens_,
                               float aspect = 16.0f / 9.0f) {
  CameraPair p;
  p.b = over_shoulder(a, b, o, lens_, aspect);  // sees b
  o.side = -o.side;
  if (!is_auto(o.far_x)) o.far_x = 1.0f - o.far_x;
  if (!is_auto(o.near_x)) o.near_x = 1.0f - o.near_x;
  p.a = over_shoulder(b, a, o, lens_, aspect);  // sees a
  return p;
}

struct TwoShot {
  ShotSize size = ShotSize::Medium;
  int side = 1;           // +1: camera to the right of the line from a to b, so a is at screen left
  float angle = 0;        // turn away from square-on, radians; positive swings the camera toward b's end
  float elevation = 0;
  float spread = 0.36f;   // most of the frame width allowed between the two; the shot is loosened to fit
};
// Both subjects in one frame, seen from the side of the line between them.
inline Camera two_shot(const Subject& a, const Subject& b, const TwoShot& o, const Camera& lens_,
                       float aspect = 16.0f / 9.0f) {
  int side = o.side >= 0 ? 1 : -1;
  Vec3 l(b.base.x - a.base.x, 0, b.base.z - a.base.z);
  l = length2(l) > 0 ? normalize(l) : Vec3(0, 0, 1);
  Vec3 right = cross(l, Vec3(0, 1, 0)) * (float)side;
  Subject mid = Subject::person_at((a.base + b.base) * 0.5f, std::max(a.height, b.height));
  mid.person = a.person && b.person;
  mid.width = distance(a.base, b.base) + 0.5f * (a.width + b.width);
  Vec3 dir = turn_y(right, (float)side * o.angle);
  float el = clampf(o.elevation, -radians(60.0f), radians(60.0f));
  dir = normalize(Vec3(dir.x * std::cos(el), std::sin(el), dir.z * std::cos(el)));
  Framing fr;
  fr.size = o.size;
  Camera cam = detail::frame_dir(mid, fr, dir, lens_, aspect);
  for (int it = 0; it < 6; ++it) {
    Vec2 sa, sb;
    if (!cam.project(a.eyes(), aspect, sa) || !cam.project(b.eyes(), aspect, sb)) { fr.scale *= 1.5f; }
    else {
      float sep = std::fabs(sb.x - sa.x);
      if (sep <= o.spread * 1.002f) break;
      fr.scale *= sep / o.spread;
    }
    cam = detail::frame_dir(mid, fr, dir, lens_, aspect);
  }
  return cam;
}

// ---------------------------------------------------------------------------------------------
// Camera moves. Each is a function of progress u in [0, 1] and an easing from anim.h; each returns
// the start camera at u = 0. Distances are metres, angles radians.
// ---------------------------------------------------------------------------------------------
namespace detail {
// Level axes of the rig: forward along the ground, right, and the camera's own up.
inline void rig_axes(const Camera& c, Vec3& fwd, Vec3& ground_fwd, Vec3& right, Vec3& up) {
  fwd = normalize(c.target - c.pos);
  if (length2(fwd) == 0) fwd = Vec3(0, 0, -1);
  up = normalize(c.up);
  if (length2(up) == 0) up = Vec3(0, 1, 0);
  right = cross(fwd, up);
  if (length2(right) < 1e-10f) right = cross(fwd, Vec3(0, 0, 1));
  right = normalize(right);
  ground_fwd = fwd - up * dot(fwd, up);
  ground_fwd = length2(ground_fwd) > 1e-8f ? normalize(ground_fwd) : fwd;
}
inline Camera shifted(Camera c, Vec3 by) { c.pos += by; c.target += by; return c; }
}  // namespace detail

// Dolly: the whole rig rolls forward along the ground (back for a negative distance). The view
// direction and the focus distance stay as they are.
inline Camera dolly(const Camera& cam, float metres, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 f, g, r, up;
  detail::rig_axes(cam, f, g, r, up);
  return detail::shifted(cam, g * (metres * k));
}
// Truck: the rig slides sideways, to the camera's right for a positive distance.
inline Camera truck(const Camera& cam, float metres, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 f, g, r, up;
  detail::rig_axes(cam, f, g, r, up);
  return detail::shifted(cam, r * (metres * k));
}
// Crane: the camera rises (or sinks). With hold_target it keeps looking at its target, tilting as it
// goes, as a crane shot does; without, the whole view rises with it (a pedestal move).
inline Camera crane(const Camera& cam, float metres, float u, EaseFn e = ease::smooth, bool hold_target = true) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 f, g, r, up;
  detail::rig_axes(cam, f, g, r, up);
  Camera c = cam;
  c.pos += up * (metres * k);
  if (!hold_target) c.target += up * (metres * k);
  return c;
}
// Push in: straight at the target, which stays put and stays in focus. Stops 5 cm short of it.
// The move is along the lens axis, as a dolly on a straight track makes it, so only what is at the
// centre of the frame stays where it was; for a subject composed off centre use push_in_on.
inline Camera push_in(const Camera& cam, float metres, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 d = cam.target - cam.pos;
  float len = length(d);
  if (len <= 0) return cam;
  float go = std::min(metres * k, len - 0.05f);
  Camera c = cam;
  c.pos += d * (go / len);
  if (cam.focus > 0) c.focus = std::max(0.01f, cam.focus - go);
  return c;
}
inline Camera pull_out(const Camera& cam, float metres, float u, EaseFn e = ease::smooth) {
  return push_in(cam, -metres, u, e);
}
// Push in on a point: straight at `point`, wherever it is in the frame, holding it at the same place
// on screen. push_in travels along the lens axis, and as the camera nears, everything off that axis
// slides outward, so a subject framed on a third drifts toward the edge of the frame. Here the
// camera travels along its line of sight to the point and does not turn, which keeps the point
// exactly where it was while the rest of the picture grows around it. The target comes nearer by
// as much as the point does in depth, so a camera focused at the point's depth stays so. Stops
// 5 cm short of the point.
//   cam = cine::push_in_on(start, who.eyes(), 0.4f, (float)f.u);
inline Camera push_in_on(const Camera& cam, Vec3 point, float metres, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 d = point - cam.pos, view = cam.target - cam.pos;
  float len = length(d), view_len = length(view);
  if (len <= 0 || view_len <= 0) return cam;
  float go = std::min(metres * k, len - 0.05f);
  Vec3 by = d * (go / len), fwd = view / view_len;
  float nearer = dot(by, fwd);
  Camera c = cam;
  c.pos = cam.pos + by;
  c.target = c.pos + fwd * std::max(0.05f, view_len - nearer);
  if (cam.focus > 0) c.focus = std::max(0.01f, cam.focus - nearer);
  return c;
}
// The same on a subject: its eyes if it is a person, its middle if it is a thing.
inline Camera push_in_on(const Camera& cam, const Subject& s, float metres, float u, EaseFn e = ease::smooth) {
  return push_in_on(cam, s.eyes(), metres, u, e);
}
inline Camera pull_out_from(const Camera& cam, Vec3 point, float metres, float u, EaseFn e = ease::smooth) {
  return push_in_on(cam, point, -metres, u, e);
}
inline Camera pull_out_from(const Camera& cam, const Subject& s, float metres, float u, EaseFn e = ease::smooth) {
  return push_in_on(cam, s.eyes(), -metres, u, e);
}
// Pan: the camera turns about its own position, to the right for a positive angle.
inline Camera pan(const Camera& cam, float angle, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 f, g, r, up;
  detail::rig_axes(cam, f, g, r, up);
  Camera c = cam;
  c.target = cam.pos + rotate(Quat::axis_angle(up, -angle * k), cam.target - cam.pos);
  return c;
}
// Tilt: the camera nods about its own position, upward for a positive angle. Stops 1 degree short
// of straight up or down, where the camera's sense of "up" would flip.
inline Camera tilt(const Camera& cam, float angle, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 f, g, r, up;
  detail::rig_axes(cam, f, g, r, up);
  float el0 = std::asin(clampf(dot(f, up), -1.0f, 1.0f));
  float el1 = clampf(el0 + angle * k, -radians(89.0f), radians(89.0f));
  Camera c = cam;
  c.target = cam.pos + rotate(Quat::axis_angle(r, el1 - el0), cam.target - cam.pos);
  return c;
}
// Whip pan: a pan fast enough to smear. The default easing leaves both ends still, which is what
// lets two whips be cut together in the middle of the blur.
inline Camera whip_pan(const Camera& cam, float angle, float u, EaseFn e = ease::in_out_expo) {
  return pan(cam, angle, u, e);
}
// Arc: the camera travels round a vertical axis through `centre`, keeping its framing of it.
// A positive angle carries the camera to its own right (counter-clockwise seen from above).
inline Camera arc(const Camera& cam, Vec3 centre, float angle, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 up = normalize(cam.up);
  if (length2(up) == 0) up = Vec3(0, 1, 0);
  Quat q = Quat::axis_angle(up, angle * k);
  Camera c = cam;
  c.pos = centre + rotate(q, cam.pos - centre);
  c.target = centre + rotate(q, cam.target - centre);
  return c;
}
// Zoom: the focal length changes and nothing else. Eased in ratio, so the picture grows at an even rate.
inline Camera zoom(const Camera& cam, float to_focal_mm, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Camera c = cam;
  c.focal_mm = cam.focal_mm * std::pow(to_focal_mm / cam.focal_mm, k);
  return c;
}
// Dolly zoom (the vertigo effect): the lens changes while the camera moves along its axis so that
// whatever stands at the target keeps its size and the background swells or shrinks behind it.
// Size on film is focal length over distance, so the distance is kept in step with the lens.
inline Camera dolly_zoom(const Camera& cam, float to_focal_mm, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 d = cam.target - cam.pos;
  float d0 = length(d);
  if (d0 <= 0) return cam;
  Camera c = cam;
  c.focal_mm = lerp(cam.focal_mm, to_focal_mm, k);
  float d1 = d0 * c.focal_mm / cam.focal_mm;
  c.pos = cam.target - d * (d1 / d0);
  if (cam.focus > 0) c.focus = cam.focus + (d1 - d0);
  return c;
}
// The same, holding the on-screen height of a given subject exactly, whatever the tilt and
// wherever it stands in frame. The camera slides along its own axis; the distance is found by
// bisection on the height Camera::project reports.
inline Camera dolly_zoom(const Camera& cam, const Subject& s, float to_focal_mm, float u, EaseFn e = ease::smooth,
                         float aspect = 16.0f / 9.0f) {
  float k = e ? e(u) : u;
  if (k == 0) return cam;
  Vec3 d = cam.target - cam.pos;
  float d0 = length(d);
  float want = measured_height(cam, s, aspect);
  if (d0 <= 0 || want <= 0) return dolly_zoom(cam, to_focal_mm, u, e);
  Vec3 f = d / d0;
  Camera c = cam;
  c.focal_mm = lerp(cam.focal_mm, to_focal_mm, k);
  float guess = d0 * c.focal_mm / cam.focal_mm, lo = guess * 0.25f, hi = guess * 4.0f;
  for (int i = 0; i < 48; ++i) {
    float mid = 0.5f * (lo + hi);
    c.pos = cam.target - f * mid;
    float got = measured_height(c, s, aspect);
    if (got <= 0 || got > want) lo = mid; else hi = mid;  // too big or too close: back off
  }
  float d1 = 0.5f * (lo + hi);
  c.pos = cam.target - f * d1;
  if (cam.focus > 0) c.focus = cam.focus + (d1 - d0);
  return c;
}
// Rack focus: focus travels from one distance to another. It moves evenly in 1/distance, as a
// focus ring does, so the blur changes at a steady rate.
inline Camera rack_focus(const Camera& cam, float from_m, float to_m, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  Camera c = cam;
  from_m = std::max(1e-3f, from_m); to_m = std::max(1e-3f, to_m);
  c.focus = k == 0 ? from_m : (k == 1 ? to_m : 1.0f / lerp(1.0f / from_m, 1.0f / to_m, k));
  return c;
}
// Any move from one set-up to another: position, target, lens and focus all travel together.
// Returns exactly `a` at the start and exactly `b` at the end.
inline Camera blend(const Camera& a, const Camera& b, float u, EaseFn e = ease::smooth) {
  float k = e ? e(u) : u;
  if (k == 0) return a;
  if (k == 1) return b;
  Camera c = lerp(a, b, k);
  c.sensor_mm = lerp(a.sensor_mm, b.sensor_mm, k);
  c.shutter_deg = lerp(a.shutter_deg, b.shutter_deg, k);
  return c;
}

// ---------------------------------------------------------------------------------------------
// Hand-held motion
// ---------------------------------------------------------------------------------------------
// How the camera is held. LockedOff does not move at all.
enum class Hold { LockedOff, Tripod, Shoulder, Running };

// The size of the wander. Every number is the most the camera can move, not an average; the usual
// excursion is about a quarter of it.
struct ShakeSpec {
  float pan_deg = 0, tilt_deg = 0, roll_deg = 0;  // slow wander of the aim
  float sway_m = 0, bob_m = 0, surge_m = 0;       // slow wander of the body: sideways, up and down, fore and aft
  float tremor = 0;        // share of the wander carried by the 8 to 12 Hz tremor of muscle
  float step_hz = 0;       // footfalls per second; 0 when standing
  float step_bob_m = 0;    // rise and fall with each footfall
  float step_sway_m = 0;   // side to side, once per two footfalls
  float step_tilt_deg = 0; // nod with each footfall
  float step_roll_deg = 0; // lean, once per two footfalls
  // The most each can ever be: x pan, y tilt, z roll in radians; x right, y up, z forward in metres.
  Vec3 max_rot() const {
    return Vec3(radians(pan_deg), radians(tilt_deg + 1.3f * step_tilt_deg), radians(roll_deg + 1.3f * step_roll_deg));
  }
  Vec3 max_pos() const { return Vec3(sway_m + 1.3f * step_sway_m, bob_m + 1.3f * step_bob_m, surge_m); }
};
inline ShakeSpec shake_spec(Hold h) {
  ShakeSpec s;
  switch (h) {
    case Hold::LockedOff: break;
    case Hold::Tripod:  // a hand on the pan bar, wind on the body
      s.pan_deg = 0.03f; s.tilt_deg = 0.02f; s.roll_deg = 0.005f; s.tremor = 0.10f;
      break;
    case Hold::Shoulder:  // standing operator, camera on the shoulder
      s.pan_deg = 0.9f; s.tilt_deg = 0.7f; s.roll_deg = 0.5f;
      s.sway_m = 0.012f; s.bob_m = 0.010f; s.surge_m = 0.008f; s.tremor = 0.06f;
      break;
    case Hold::Running:  // operator running with the camera: about 170 steps a minute
      s.pan_deg = 2.5f; s.tilt_deg = 2.0f; s.roll_deg = 1.8f;
      s.sway_m = 0.030f; s.bob_m = 0.020f; s.surge_m = 0.030f; s.tremor = 0.05f;
      s.step_hz = 2.8f; s.step_bob_m = 0.045f; s.step_sway_m = 0.025f; s.step_tilt_deg = 0.8f; s.step_roll_deg = 0.6f;
      break;
  }
  return s;
}

namespace detail {
// Smooth noise in [-1, 1], zero at whole numbers, about one wiggle per unit: the same curve as
// lk::noise1, but it splits the whole and fractional parts in double precision so an hour into a
// film it is as smooth as in the first second.
inline float noise_t(double x, uint32_t seed) {
  double fl = std::floor(x);
  float f = (float)(x - fl);
  uint32_t i = (uint32_t)(int64_t)fl;
  float u = f * f * f * (f * (f * 6 - 15) + 10);
  float g0 = hash01(i, seed) * 2 - 1, g1 = hash01(i + 1u, seed) * 2 - 1;
  return 2.0f * lerp(g0 * f, g1 * (f - 1), u);
}
// The spectrum of an unsteady hand: most of the movement is slow drift below 2 Hz, falling by half
// for each doubling of frequency, with a small bump of muscle tremor near 10 Hz. Stays within [-1, 1].
inline float wander(double t, float tremor, uint32_t seed) {
  static const float freq[5] = {0.31f, 0.67f, 1.3f, 2.7f, 5.1f};
  float sum = 0, norm = 0, amp = 1;
  for (int b = 0; b < 5; ++b) {
    sum += amp * noise_t(t * freq[b] + 17.0 * b, seed + 31u * (uint32_t)b);
    norm += amp;
    amp *= 0.5f;
  }
  float slow = sum / norm;
  float fast = noise_t(t * 9.7 + 5.0, seed + 977u);
  return slow * (1.0f - tremor) + fast * tremor;
}
}  // namespace detail

struct ShakeSample {
  Vec3 rot;  // x pan (right positive), y tilt (up positive), z roll, radians
  Vec3 pos;  // x right, y up, z forward, metres
};
// The offsets at time t (seconds). A pure function of t and the seed: continuous, bounded by
// ShakeSpec::max_rot and max_pos, and zero on average.
inline ShakeSample handheld_offsets(double t, const ShakeSpec& s, uint32_t seed = 0) {
  ShakeSample o;
  uint32_t k = hash_combine(seed, 0x51ed270bU);
  o.rot.x = radians(s.pan_deg) * detail::wander(t, s.tremor, k + 1);
  o.rot.y = radians(s.tilt_deg) * detail::wander(t, s.tremor, k + 2);
  o.rot.z = radians(s.roll_deg) * detail::wander(t, s.tremor, k + 3);
  o.pos.x = s.sway_m * detail::wander(t, s.tremor * 0.5f, k + 4);
  o.pos.y = s.bob_m * detail::wander(t, s.tremor * 0.5f, k + 5);
  o.pos.z = s.surge_m * detail::wander(t, s.tremor * 0.5f, k + 6);
  if (s.step_hz > 0) {
    // Footfalls: the body rises and falls once a step and rocks side to side once every two.
    // Each stride is a little different, so the size breathes by up to 30%.
    double ph = TAU * (double)s.step_hz * t + (double)hash01(k, 7) * TAU;
    float var_a = 1.0f + 0.3f * detail::noise_t(t * 0.45, k + 8), var_b = 1.0f + 0.3f * detail::noise_t(t * 0.37, k + 9);
    float s1 = (float)std::sin(ph), s1lag = (float)std::sin(ph - 0.9), s2 = (float)std::sin(ph * 0.5);
    o.pos.y += s.step_bob_m * var_a * s1;
    o.pos.x += s.step_sway_m * var_b * s2;
    o.rot.y += radians(s.step_tilt_deg) * var_a * s1lag;
    o.rot.z += radians(s.step_roll_deg) * var_b * s2;
  }
  return o;
}
// The camera as held by a person at time t. `amount` scales the whole effect (ease it in with
// ease::smooth(span(t, t0, t1))). The aim wanders about the camera's own position and the body
// drifts with it, so near things slide against far ones as they do in real hand-held footage.
inline Camera handheld(const Camera& cam, double t, const ShakeSpec& spec, uint32_t seed = 0, float amount = 1.0f) {
  ShakeSample o = handheld_offsets(t, spec, seed);
  if (amount == 0 || (o.rot == Vec3(0) && o.pos == Vec3(0))) return cam;
  Vec3 f, g, r, up;
  detail::rig_axes(cam, f, g, r, up);
  Camera c = cam;
  Vec3 view = cam.target - cam.pos;
  view = rotate(Quat::axis_angle(up, -o.rot.x * amount), view);
  view = rotate(Quat::axis_angle(r, o.rot.y * amount), view);
  Vec3 move = (r * o.pos.x + up * o.pos.y + f * o.pos.z) * amount;
  c.pos = cam.pos + move;
  c.target = c.pos + view;
  c.roll = cam.roll + o.rot.z * amount;
  return c;
}
inline Camera handheld(const Camera& cam, double t, Hold hold = Hold::Shoulder, uint32_t seed = 0, float amount = 1.0f) {
  return handheld(cam, t, shake_spec(hold), seed, amount);
}

// ---------------------------------------------------------------------------------------------
// Focus
// ---------------------------------------------------------------------------------------------
// The largest blur spot on the sensor that still reads as sharp. Sensor width / 1200 gives the
// figures printed in depth-of-field tables: 0.030 mm for full frame, 0.020 mm for APS-C.
inline float coc_mm(float sensor_mm = 36) { return sensor_mm / 1200.0f; }
// Focus here and everything from half this distance to infinity is acceptably sharp. Metres.
inline float hyperfocal_m(float focal_mm, float fstop, float coc = 0.030f) {
  return (focal_mm * focal_mm / (fstop * coc) + focal_mm) * 0.001f;
}
struct DofLimits {
  float near_m = 0, far_m = INF;
  float depth() const { return far_m - near_m; }
};
// Nearest and farthest distances that are acceptably sharp when focused at focus_m.
// far_m is INF at and beyond the hyperfocal distance.
inline DofLimits dof_limits(float focal_mm, float fstop, float focus_m, float coc = 0.030f) {
  DofLimits d;
  if (fstop <= 0) return d;  // a pinhole: everything is sharp
  double f = focal_mm, s = (double)focus_m * 1000.0;
  double H = f * f / ((double)fstop * coc) + f;
  d.near_m = (float)(s * (H - f) / (H + s - 2.0 * f) * 0.001);
  d.far_m = s < H ? (float)(s * (H - f) / (H - s) * 0.001) : INF;
  return d;
}
inline DofLimits dof_limits(const Camera& cam) {
  return dof_limits(cam.focal_mm, cam.fstop, cam.focus_distance(), coc_mm(cam.sensor_mm));
}
// Diameter on the sensor, in millimetres, of the blur of a point at subject_m when the lens is
// focused at focus_m (thin lens). The classic formula of photography.
inline float blur_mm(float focal_mm, float fstop, float focus_m, float subject_m) {
  if (fstop <= 0 || subject_m <= 0) return 0;
  double f = focal_mm, s = (double)focus_m * 1000.0, x = (double)subject_m * 1000.0;
  return (float)(f * f * std::fabs(x - s) / ((double)fstop * x * (s - f)));
}
// Blur of a point at depth_m in a picture from this camera, as a fraction of the frame width.
// This follows Camera::ray, whose lens does not breathe: it is the formula above with the focus
// distance in place of (focus distance - focal length), which differs by focal / focus, 2% at 3 m on a 50.
// Multiply by the picture width for pixels.
inline float blur_frac(const Camera& cam, float depth_m) {
  if (cam.fstop <= 0 || depth_m <= 0) return 0;
  float s = cam.focus_distance();
  float aperture_m = cam.focal_mm * 0.001f / cam.fstop;
  return aperture_m * std::fabs(depth_m - s) / (depth_m * s) * cam.focal_mm / cam.sensor_mm;
}
// The f-stop that blurs a point at background_m to `frac` of the frame width with this camera's
// lens and focus. background_m may be INF. 0.01 is a soft background, 0.03 is thoroughly melted.
inline float fstop_for_blur(const Camera& cam, float background_m, float frac) {
  float s = cam.focus_distance();
  float rel = std::isinf(background_m) ? 1.0f / s : std::fabs(background_m - s) / (background_m * s);
  return cam.focal_mm * 0.001f * rel * cam.focal_mm / (cam.sensor_mm * std::max(1e-9f, frac));
}
// The f-stop that keeps everything from near_m to far_m acceptably sharp, and where to focus for it.
inline float fstop_to_hold(float focal_mm, float near_m, float far_m, float coc, float* focus_m = nullptr) {
  double n = (double)near_m * 1000.0, fa = (double)far_m * 1000.0, f = focal_mm;
  double s = std::isinf(far_m) ? 2.0 * n : 2.0 * n * fa / (n + fa);  // the harmonic mean
  if (focus_m) *focus_m = (float)(s * 0.001);
  double H = std::isinf(far_m) ? 2.0 * n : 2.0 * n * fa / std::max(1e-9, fa - n);  // hyperfocal distance needed, roughly
  return (float)(f * f / (std::max(1e-9, H - f) * coc));
}
// Depth of a point along the view axis: the number Camera::focus wants.
inline float focus_depth(const Camera& cam, Vec3 point) {
  Vec3 r, u, f;
  cam.basis(r, u, f);
  return std::max(1e-3f, dot(point - cam.pos, f));
}
// Focus on a point, a box (its middle) or a named object.
inline Camera focus_on(Camera cam, Vec3 point) { cam.focus = focus_depth(cam, point); return cam; }
inline Camera focus_on(Camera cam, const Aabb& box) { return focus_on(cam, box.centre()); }
inline Camera focus_on(Camera cam, const Scene& sc, const std::string& name) {
  Aabb b = world_box(sc, sc.find(name));
  return b.empty() ? cam : focus_on(cam, b);
}
// Rack focus from one point in the scene to another.
inline Camera rack_focus(const Camera& cam, Vec3 from, Vec3 to, float u, EaseFn e = ease::smooth) {
  return rack_focus(cam, focus_depth(cam, from), focus_depth(cam, to), u, e);
}

// ---------------------------------------------------------------------------------------------
// Exposure
// ---------------------------------------------------------------------------------------------
// How long each frame is exposed. 24 fps at 180 degrees is 1/48 s.
inline float shutter_seconds(float fps = 24, float shutter_deg = 180) { return shutter_deg / (360.0f * fps); }
// Exposure value of the camera settings alone: log2(N^2 / t). One more is one stop less light.
inline float ev(float fstop, float seconds) { return std::log2(fstop * fstop / seconds); }
// Exposure value referred to ISO 100: the light level those settings suit. f/16 at 1/100 s and
// ISO 100 (the sunny-16 rule) is 14.6; a bright room is about 7; a moonlit night about -2.
inline float ev100(float fstop, float seconds, float iso = 100) { return ev(fstop, seconds) - std::log2(iso / 100.0f); }
// Stops between two settings: positive when b lets in less light than a.
inline float stops_between(float fstop_a, float fstop_b) { return 2.0f * std::log2(fstop_b / fstop_a); }
inline float stops_to_gain(float stops) { return std::pow(2.0f, stops); }

// How far to move exposure, in stops, so the mid tones of a linear picture land on `target`
// (0.18 is mid grey). The mid tone is the log-average luminance, the key of the picture, taken
// between the 2nd and 98th percentiles so that a lamp in shot or a black doorway does not drag it.
// Positive means the picture is dark: multiply it, or the lights, by stops_to_gain(result).
inline float exposure_compensation(const Image& linear, float target = 0.18f, float trim = 0.02f) {
  if (linear.empty() || linear.w <= 0 || linear.h <= 0) return 0;
  size_t n = (size_t)linear.w * (size_t)linear.h;
  size_t step = std::max<size_t>(1, n / 250000);
  std::vector<float> lum;
  lum.reserve(n / step + 1);
  for (size_t i = 0; i < n; i += step) {
    const float* p = &linear.d[i * (size_t)linear.c];
    float y = linear.c >= 3 ? luminance(Vec3(p[0], p[1], p[2])) : p[0];
    if (std::isfinite(y)) lum.push_back(std::max(y, 0.0f));
  }
  if (lum.empty()) return 0;
  std::sort(lum.begin(), lum.end());
  size_t a = (size_t)(clampf(trim, 0.0f, 0.45f) * (float)(lum.size() - 1));
  size_t b = lum.size() - 1 - a;
  double sum = 0;
  for (size_t i = a; i <= b; ++i) sum += std::log((double)std::max(lum[i], 1e-5f));
  double key = std::exp(sum / (double)(b - a + 1));
  if (key <= 1.5e-5) return 0;  // a black frame says nothing about exposure
  return (float)std::log2((double)target / key);
}

// ---------------------------------------------------------------------------------------------
// Motion at 24 frames a second
// ---------------------------------------------------------------------------------------------
// The seven-second rule: at 24 fps with a 180 degree shutter, pan no faster than one picture
// width every seven seconds. Faster than that, each frame lands more than about 0.6% of the width
// from the last; half of that gap is smeared by the shutter and half is a jump, and an eye
// following the scene across the screen sees the jumps as judder. The limit is a distance per
// frame, so it scales with frame rate. Radians per second.
inline float max_pan_speed(const Camera& lens_, float fps = 24, float cross_seconds = 7) {
  return lens_.hfov() * fps / (24.0f * cross_seconds);
}
// The least time a pan through `angle` should take.
inline float min_pan_seconds(float angle, const Camera& lens_, float fps = 24, float cross_seconds = 7) {
  return std::fabs(angle) / max_pan_speed(lens_, fps, cross_seconds);
}
// Seconds for a fixed point of the scene to cross the frame at this pan speed (radians per second).
inline float pan_cross_seconds(float speed, const Camera& lens_) {
  return speed != 0 ? lens_.hfov() / std::fabs(speed) : INF;
}
// Smooth: within the rule. Whip: so fast (the frame crossed in under a third of a second) that the
// picture is all smear and nothing can be followed, which is fine. Judder: the zone between, to avoid
// unless the camera is following a subject that stays put in frame.
enum class PanFeel { Smooth, Judder, Whip };
inline PanFeel judge_pan(float speed, const Camera& lens_, float fps = 24) {
  float t = pan_cross_seconds(speed, lens_) * fps / 24.0f;
  return t >= 7.0f ? PanFeel::Smooth : (t <= 0.34f ? PanFeel::Whip : PanFeel::Judder);
}
// Pixels the picture slides per frame at the centre of the frame for a pan speed in radians per second.
inline float pan_px_per_frame(float speed, const Camera& lens_, int width_px, float fps = 24) {
  return std::fabs(speed) / fps * lens_.focal_mm / lens_.sensor_mm * (float)width_px;
}
// Length of the motion-blur streak, in pixels, of something crossing the screen at px_per_second.
// A 180 degree shutter is open for half of each frame, so the streak is half the distance moved per frame.
inline float motion_blur_px(float px_per_second, float shutter_deg = 180, float fps = 24) {
  return std::fabs(px_per_second) * shutter_seconds(fps, shutter_deg);
}
// Frames in one beat of music. 120 bpm at 24 fps is 12.
inline float frames_per_beat(float bpm, float fps = 24) { return fps * 60.0f / bpm; }
// The frame on which a beat falls. Rounds each beat's own time, so the cuts never drift off the music.
inline int beat_frame(float beat, float bpm, float fps = 24) { return (int)std::lround((double)beat * fps * 60.0 / bpm); }
// The nearest tempo whose beats are a whole number of frames (at 24 fps: 60, 72, 80, 90, 96, 120, 144, 160, 180).
inline float snap_bpm(float bpm, float fps = 24) {
  float n = std::max(1.0f, std::round(frames_per_beat(bpm, fps)));
  return fps * 60.0f / n;
}

// ---------------------------------------------------------------------------------------------
// Colour temperature and light arithmetic
// ---------------------------------------------------------------------------------------------
// Colour temperatures a crew quotes, in kelvin.
namespace kelvins {
constexpr float candle = 1900, sodium = 2100, bulb = 2700, warm_led = 3000, tungsten = 3200, sunrise = 3000,
                golden_hour = 3500, moon = 4100, fluorescent = 4200, daylight = 5600, flash = 5500, d65 = 6504,
                overcast = 6800, shade = 7500, blue_sky = 10000;
}
// The colour of a light of temperature `kelvin` as seen by a camera balanced for `white_kelvin`,
// scaled so its luminance is exactly 1. Changing the temperature of a light therefore changes its
// colour and never its exposure. A daylight-balanced camera (5600) sees tungsten as orange and
// open shade as blue.
inline Vec3 kelvin(float kelvin_, float white_kelvin = kelvins::daylight) {
  Vec3 c = blackbody(kelvin_), w = blackbody(white_kelvin);
  c = Vec3(c.x / std::max(w.x, 1e-4f), c.y / std::max(w.y, 1e-4f), c.z / std::max(w.z, 1e-4f));
  float y = luminance(c);
  return y > 0 ? c / y : Vec3(1);
}

// In the kit's exposure convention a white surface that faces the key light should render as 1.0.
// A diffuse white surface shows irradiance / PI, so the key's irradiance is PI times the level wanted.
inline float key_irradiance(float level = 1.0f) { return PI * level; }

namespace detail {
// Irradiance at p (unit normal n) from a flat polygon of unit radiance: Lambert's formula, after
// cutting away the part of the polygon below the surface's horizon.
inline float polygon_irradiance(Vec3 p, Vec3 n, const Vec3* v, int count) {
  Vec3 poly[80];
  int m = 0;
  for (int i = 0; i < count && m < 78; ++i) {
    Vec3 a = v[i] - p, b = v[(i + 1) % count] - p;
    float da = dot(a, n), db = dot(b, n);
    if (da >= 0) poly[m++] = a;
    if ((da > 0 && db < 0) || (da < 0 && db > 0)) poly[m++] = a + (b - a) * (da / (da - db));
  }
  if (m < 3) return 0;
  float sum = 0;
  for (int i = 0; i < m; ++i) {
    Vec3 a = normalize(poly[i]), b = normalize(poly[(i + 1) % m]);
    Vec3 c = cross(a, b);
    float len = length(c);
    if (len < 1e-9f) continue;
    sum += std::atan2(len, dot(a, b)) * dot(c, n) / len;
  }
  return std::fabs(sum) * 0.5f;
}
}  // namespace detail

// Light arriving at point p on a surface with unit normal n from one light, ignoring shadows:
// irradiance per colour channel. Exact for suns, points and quads; a disk is treated as a
// 32-sided polygon of the same area; a spot fades smoothly between its inner and outer cone.
inline Vec3 irradiance(const Light& l, Vec3 p, Vec3 n) {
  if (!l.on) return Vec3(0);
  switch (l.kind) {
    case Light::Sun: return l.color * (l.intensity * std::max(0.0f, dot(n, -l.dir)));
    case Light::Point:
    case Light::Spot: {
      Vec3 d = l.pos - p;
      float d2 = std::max(1e-8f, length2(d));
      Vec3 w = d / std::sqrt(d2);
      float e = l.intensity * std::max(0.0f, dot(n, w)) / d2;
      if (l.kind == Light::Spot)
        e *= smoothstep(std::cos(l.cone_outer), std::cos(std::min(l.cone_inner, l.cone_outer - 1e-4f)), dot(-w, l.dir));
      return l.color * e;
    }
    case Light::Quad: {
      if (dot(p - l.pos, l.dir) <= 0) return Vec3(0);
      Vec3 v[4] = {l.pos - l.u - l.v, l.pos + l.u - l.v, l.pos + l.u + l.v, l.pos - l.u + l.v};
      return l.color * (l.intensity * detail::polygon_irradiance(p, n, v, 4));
    }
    case Light::Disk: {
      if (dot(p - l.pos, l.dir) <= 0) return Vec3(0);
      const int N = 32;
      Onb b(normalize(l.dir));
      float rr = l.radius * std::sqrt(TAU / ((float)N * std::sin(TAU / (float)N)));
      Vec3 v[N];
      for (int i = 0; i < N; ++i) {
        float a = TAU * (float)i / (float)N;
        v[i] = l.pos + (b.t * std::cos(a) + b.b * std::sin(a)) * rr;
      }
      return l.color * (l.intensity * detail::polygon_irradiance(p, n, v, N));
    }
  }
  return Vec3(0);
}
// The same, summed over every light in a scene.
inline Vec3 irradiance(const Scene& sc, Vec3 p, Vec3 n) {
  Vec3 e(0);
  for (const Light& l : sc.lights) e += irradiance(l, p, n);
  return e;
}
// Light from the sky on a surface with unit normal n, with nothing in the way. The sky is read
// through sketch::sky_color, the reference for what each kind of Sky looks like.
inline Vec3 sky_irradiance(const Sky& sky, Vec3 n) {
  Onb b(normalize(n));
  Vec3 sum(0);
  const int A = 24, B = 48;
  for (int i = 0; i < A; ++i)
    for (int j = 0; j < B; ++j)
      sum += sketch::sky_color(sky, b.to_world(sample_cosine_hemisphere(Vec2(((float)i + 0.5f) / A, ((float)j + 0.5f) / B))));
  return sum * (PI / (float)(A * B));
}
// Sets a light's strength so that it delivers `wanted` irradiance (luminance-weighted) at p on a
// surface that faces it. Works for every kind of light.
inline void set_irradiance(Light& l, Vec3 p, float wanted) {
  Vec3 n = l.kind == Light::Sun ? -l.dir : normalize(l.pos - p);
  l.intensity = 1;
  float got = luminance(irradiance(l, p, n));
  l.intensity = got > 1e-12f ? wanted / got : 0;
}

// ---------------------------------------------------------------------------------------------
// Lighting rigs. Each adds lights to the scene, placed relative to the subject and the camera,
// and returns their indices in Scene::lights.
// ---------------------------------------------------------------------------------------------
namespace detail {
// Direction from the subject at `angle` round from the camera (positive toward camera right) and `height` up.
inline Vec3 light_dir(const Subject& s, const Camera& cam, float angle, float height) {
  Vec3 c(cam.pos.x - s.base.x, 0, cam.pos.z - s.base.z);
  c = length2(c) > 1e-10f ? normalize(c) : Vec3(0, 0, 1);
  Vec3 h = turn_y(c, angle);
  return normalize(Vec3(h.x * std::cos(height), std::sin(height), h.z * std::cos(height)));
}
}  // namespace detail

// Three-point lighting: a key to one side of the camera and above, a softer fill near the camera
// on the other side, and a back light behind the subject that lifts it off the background.
struct ThreePoint {
  int key_side = 1;                     // +1: key on camera right, -1: camera left
  float key_angle = radians(40.0f);     // round from the camera; 30 to 45 degrees is the classic key
  float key_height = radians(35.0f);    // above the subject's eye line
  float fill_angle = radians(25.0f);    // on the other side from the key
  float fill_height = radians(5.0f);
  float back_angle = radians(150.0f);   // behind the subject, on the fill's side
  float back_height = radians(45.0f);
  float ratio_stops = 2;    // key over fill, in stops of irradiance at the subject: 1 is 2:1 (bright, comedy),
                            // 2 is 4:1 (drama), 3 is 8:1 (low key, noir)
  float back_stops = 0;     // back light over key, in stops; +1 gives a hot hair light
  float distance = AUTO;    // of each light from the subject. AUTO: 2.2 subject heights, at least 1.5 m
  float key_size = AUTO;    // side of the key's square soft box. AUTO: 0.5 subject heights
  float fill_size = AUTO;   // AUTO: 1.0 subject heights; a fill is large and soft
  float key_kelvin = kelvins::daylight, fill_kelvin = kelvins::daylight, back_kelvin = kelvins::daylight;
  float white_kelvin = kelvins::daylight;  // what the camera is balanced for
  float level = 1;          // what a white surface facing the key renders as
};
struct ThreePointIds { int key = -1, fill = -1, back = -1; };
inline ThreePointIds three_point(Scene& sc, const Subject& s, const Camera& cam, const ThreePoint& o = ThreePoint()) {
  Vec3 aim = s.eyes();
  float dist = is_auto(o.distance) ? std::max(1.5f, 2.2f * s.height) : o.distance;
  float ks = is_auto(o.key_size) ? 0.5f * s.height : o.key_size;
  float fs = is_auto(o.fill_size) ? 1.0f * s.height : o.fill_size;
  float side = o.key_side >= 0 ? 1.0f : -1.0f;
  float e_key = key_irradiance(o.level);
  ThreePointIds ids;

  Light key = Light::quad(aim + detail::light_dir(s, cam, side * o.key_angle, o.key_height) * dist, aim, ks, ks,
                          kelvin(o.key_kelvin, o.white_kelvin), 1);
  key.name = "key";
  set_irradiance(key, aim, e_key);
  ids.key = sc.add_light(key);

  Light fill = Light::quad(aim + detail::light_dir(s, cam, -side * o.fill_angle, o.fill_height) * dist, aim, fs, fs,
                           kelvin(o.fill_kelvin, o.white_kelvin), 1);
  fill.name = "fill";
  set_irradiance(fill, aim, e_key * std::pow(2.0f, -o.ratio_stops));
  ids.fill = sc.add_light(fill);

  Vec3 bpos = aim + detail::light_dir(s, cam, -side * o.back_angle, o.back_height) * dist;
  Light back = Light::spot(bpos, aim, kelvin(o.back_kelvin, o.white_kelvin), 1, radians(18.0f), radians(28.0f), 0.08f);
  back.name = "back";
  set_irradiance(back, aim, e_key * std::pow(2.0f, o.back_stops));
  ids.back = sc.add_light(back);
  return ids;
}

// Rim light: a hard light from behind and to one side that draws a bright edge round the subject.
// stops is its strength over the key level; a rim reads best a stop or so hot.
inline int rim_light(Scene& sc, const Subject& s, const Camera& cam, int side = 1, float stops = 1,
                     float kelvin_ = kelvins::daylight, float level = 1, float white_kelvin = kelvins::daylight) {
  Vec3 aim = s.at(s.person ? 0.85f : 0.6f);
  float dist = std::max(1.5f, 2.5f * s.height);
  Vec3 pos = aim + detail::light_dir(s, cam, (side >= 0 ? 1.0f : -1.0f) * radians(155.0f), radians(30.0f)) * dist;
  Light l = Light::spot(pos, aim, kelvin(kelvin_, white_kelvin), 1, radians(15.0f), radians(25.0f), 0.04f);
  l.name = "rim";
  set_irradiance(l, aim, key_irradiance(level) * std::pow(2.0f, stops));
  return sc.add_light(l);
}

// A large soft box hung over the subject, facing down: the wrap-around top light of car and
// product photography. size is the side of the square (AUTO: three subject widths, at least the
// subject's height); gap is its height above the top of the subject (AUTO: 0.6 subject heights).
inline int overhead_softbox(Scene& sc, const Subject& s, float size = AUTO, float gap = AUTO, float level = 1,
                            float kelvin_ = kelvins::daylight, float white_kelvin = kelvins::daylight) {
  float sz = is_auto(size) ? std::max(3.0f * s.width, s.height) : size;
  float g = is_auto(gap) ? 0.6f * s.height : gap;
  Vec3 top = s.top();
  Light l = Light::quad(top + Vec3(0, g, 0), top, sz, sz, kelvin(kelvin_, white_kelvin), 1);
  l.name = "overhead";
  set_irradiance(l, top, key_irradiance(level));
  return sc.add_light(l);
}

// A seamless backdrop (a sweep, cove or cyclorama): a floor that curves up into a wall with no
// visible join. The floor is y = 0 from z = +front back to the curve; the wall stands at z = -back
// and rises to `height`; x runs from -width/2 to +width/2. The lit side faces +Y and +Z.
inline Mesh sweep_mesh(float width, float front, float back, float height, float radius, int curve_segments = 16,
                       int width_segments = 8) {
  Mesh m;
  radius = clampf(radius, 1e-3f, std::min(height, front + back));
  curve_segments = std::max(2, curve_segments);
  width_segments = std::max(1, width_segments);
  // The profile in (z, y) with its normal, from the front edge of the floor to the top of the wall.
  struct Pt { float z, y, nz, ny, run; };
  std::vector<Pt> prof;
  prof.push_back({front, 0, 0, 1, 0});
  for (int i = 0; i <= curve_segments; ++i) {
    float a = (PI / 2) * (float)i / (float)curve_segments;
    prof.push_back({-back + radius - radius * std::sin(a), radius - radius * std::cos(a), std::sin(a), std::cos(a), 0});
  }
  prof.push_back({-back, height, 1, 0, 0});
  for (size_t i = 1; i < prof.size(); ++i)
    prof[i].run = prof[i - 1].run + std::sqrt(sqr(prof[i].z - prof[i - 1].z) + sqr(prof[i].y - prof[i - 1].y));
  float total = std::max(1e-6f, prof.back().run);
  int cols = width_segments + 1;
  for (const Pt& q : prof)
    for (int j = 0; j < cols; ++j) {
      float u = (float)j / (float)width_segments;
      m.p.push_back({(u - 0.5f) * width, q.y, q.z});
      m.n.push_back({0, q.ny, q.nz});
      m.uv.push_back({u, q.run / total});
    }
  for (size_t i = 0; i + 1 < prof.size(); ++i)
    for (int j = 0; j < width_segments; ++j) {
      uint32_t a = (uint32_t)(i * (size_t)cols) + (uint32_t)j, b = a + 1, c = a + (uint32_t)cols, d = c + 1;
      m.idx.insert(m.idx.end(), {a, b, c, b, d, c});
    }
  return m;
}

// A product shot: a seamless sweep under and behind the subject, turned to face the camera, a big
// overhead soft box as the key, and a wide fill beside the camera two stops under.
struct ProductShot {
  Vec3 backdrop{0.82f, 0.82f, 0.82f};  // colour of the sweep
  float fill_stops = 2;                 // key over fill
  float level = 1;
  float kelvin_ = kelvins::daylight;
  float scale = 1;                      // multiplies the size of the sweep
};
struct ProductIds { int sweep = -1, key = -1, fill = -1; };
inline ProductIds product_shot(Scene& sc, const Subject& s, const Camera& cam, const ProductShot& o = ProductShot()) {
  ProductIds ids;
  float e = std::max(s.height, s.width) * o.scale;
  Vec3 c(cam.pos.x - s.base.x, 0, cam.pos.z - s.base.z);
  float cam_dist = length(c);
  float yaw = cam_dist > 1e-5f ? std::atan2(c.x, c.z) : 0.0f;
  // Deep enough in front to pass under the camera, wide and tall enough to fill the frame behind.
  float front = std::max(4.0f * e, cam_dist * 1.3f), back = 3.0f * e;
  float width = std::max(10.0f * e, 2.5f * (cam_dist + back)), height = std::max(6.0f * e, cam.pos.y - s.base.y + 3.0f * e);
  Material paper = Material::diffuse(o.backdrop, 0.9f);
  paper.name = "sweep";
  ids.sweep = sc.add("sweep", sweep_mesh(width, front, back, height, 1.5f * e), paper,
                     Mat4::translate(s.base) * Mat4::rotate_y(yaw));
  ids.key = overhead_softbox(sc, s, std::max(4.0f * s.width, 2.0f * s.height), 1.0f * s.height, o.level, o.kelvin_);
  Vec3 aim = s.centre();
  float fs = 2.0f * e;
  Light fill = Light::quad(aim + detail::light_dir(s, cam, radians(-30.0f), radians(15.0f)) * (3.0f * e + 0.5f), aim, fs, fs,
                           kelvin(o.kelvin_), 1);
  fill.name = "product fill";
  set_irradiance(fill, aim, key_irradiance(o.level) * std::pow(2.0f, -o.fill_stops));
  ids.fill = sc.add_light(fill);
  return ids;
}

// Practicals: lamps that appear in the picture and are meant to look as if they light it.
enum class Practical { Candle, Fire, Bulb, WarmLed, Tungsten, Fluorescent, Screen, Sodium, Moonbeam };
struct PracticalSpec {
  const char* name;
  float kelvin_;   // colour temperature
  float reach_m;   // distance at which a white surface facing it renders as 1.0
  float radius_m;  // size of the source, for the softness of its shadows
  bool flickers;
};
inline PracticalSpec practical_spec(Practical k) {
  switch (k) {
    case Practical::Candle: return {"candle", 1900, 0.30f, 0.01f, true};
    case Practical::Fire: return {"fire", 2000, 1.2f, 0.20f, true};
    case Practical::Bulb: return {"bulb", 2700, 0.9f, 0.03f, false};
    case Practical::WarmLed: return {"warm led", 3000, 1.0f, 0.04f, false};
    case Practical::Tungsten: return {"tungsten", 3200, 1.6f, 0.06f, false};
    case Practical::Fluorescent: return {"fluorescent", 4200, 1.4f, 0.30f, false};
    case Practical::Screen: return {"screen", 6500, 0.6f, 0.25f, false};
    case Practical::Sodium: return {"sodium street lamp", 2100, 4.0f, 0.15f, false};
    default: return {"moonbeam", 4100, 3.0f, 0.10f, false};
  }
}
// A point light for a practical at `pos`. stops brightens or dims it; white_kelvin is the camera's balance.
inline Light practical(Practical k, Vec3 pos, float stops = 0, float white_kelvin = kelvins::daylight) {
  PracticalSpec p = practical_spec(k);
  Light l = Light::point(pos, kelvin(p.kelvin_, white_kelvin), PI * p.reach_m * p.reach_m * std::pow(2.0f, stops), p.radius_m);
  l.name = p.name;
  l.visible = true;
  return l;
}
// Brightness of a flame at time t: multiply a candle's or a fire's intensity by this. Stays within
// 1 +/- depth, slow swells with quick flutters on top; a function of time alone.
inline float flicker(double t, uint32_t seed = 0, float depth = 0.3f) {
  float slow = detail::noise_t(t * 1.7, seed + 11u), mid = detail::noise_t(t * 5.3, seed + 12u),
        fast = detail::noise_t(t * 13.0, seed + 13u);
  return 1.0f + depth * (0.5f * slow + 0.33f * mid + 0.17f * fast);
}

// ---------------------------------------------------------------------------------------------
// Sun and sky
// ---------------------------------------------------------------------------------------------
enum class TimeOfDay { Noon, GoldenHour, BlueHour, Overcast, Moonlight };

// Everything a time of day sets. Radiances are in the kit's units, where a white surface facing
// the key renders as 1.0.
struct SunSky {
  const char* name = "";
  float elevation = 0, azimuth = 0;  // where the sun (or moon) is; azimuth 0 is +Z, growing toward +X
  float kelvin_ = 5600;       // colour of the direct light
  float angular_radius = 0.00465f;  // softness of its shadows, radians
  bool sun_is_key = true;     // false: the sky is the key and the direct light is only a faint lean
  float direct_share = 0;     // when the sky is the key: share of the key level given by the direct light
  Vec3 zenith, horizon, ground;  // sky colours, radiance
  float turbidity = 3;
  float visibility_m = 40000; // how far one can see; fog density is 3.9 / this
  Vec3 fog_color{1, 1, 1};
  float fog_falloff = 0.0008f;  // per metre of height
  float fog_anisotropy = 0.6f;
  float mood_stops = 0;       // how far below the convention this time of day is usually printed
};

// The presets. Elevation and azimuth are those of the sun or moon; pass AUTO for the usual ones.
//   Noon        sun at 60 degrees, 5600 K, hard shadows, blue sky about a quarter of the light
//   GoldenHour  sun at 6 degrees, 3500 K, long shadows, warm horizon, deep blue overhead
//   BlueHour    sun 5 degrees under the horizon: no sun, a soft blue sky, a faint lean from the afterglow
//   Overcast    no sun: a bright grey dome, 6800 K, three times brighter overhead than at the horizon
//   Moonlight   moon at 40 degrees. Real moonlight is 4100 K; the cinema convention is blue, 8000 K
inline SunSky sun_sky_preset(TimeOfDay tod, float elevation = AUTO, float azimuth = AUTO) {
  SunSky p;
  switch (tod) {
    case TimeOfDay::Noon:
      p.name = "noon"; p.elevation = radians(60.0f); p.kelvin_ = 5600;
      p.zenith = Vec3(0.045f, 0.10f, 0.28f); p.horizon = Vec3(0.26f, 0.33f, 0.44f); p.ground = Vec3(0.10f, 0.09f, 0.08f);
      p.turbidity = 2.5f; p.visibility_m = 40000; p.fog_color = Vec3(0.85f, 0.92f, 1.0f);
      break;
    case TimeOfDay::GoldenHour:
      p.name = "golden hour"; p.elevation = radians(6.0f); p.kelvin_ = kelvins::golden_hour;
      p.zenith = Vec3(0.035f, 0.065f, 0.17f); p.horizon = Vec3(0.42f, 0.25f, 0.13f); p.ground = Vec3(0.06f, 0.045f, 0.035f);
      p.turbidity = 4; p.visibility_m = 12000; p.fog_color = Vec3(1.0f, 0.85f, 0.65f); p.fog_anisotropy = 0.75f;
      p.angular_radius = 0.006f;
      break;
    case TimeOfDay::BlueHour:
      p.name = "blue hour"; p.elevation = radians(-5.0f); p.kelvin_ = 12000;
      p.sun_is_key = false; p.direct_share = 0.20f; p.angular_radius = 0.35f;
      p.zenith = Vec3(0.035f, 0.07f, 0.21f); p.horizon = Vec3(0.20f, 0.16f, 0.26f); p.ground = Vec3(0.03f, 0.035f, 0.05f);
      p.turbidity = 3; p.visibility_m = 8000; p.fog_color = Vec3(0.70f, 0.80f, 1.0f); p.mood_stops = -1;
      break;
    case TimeOfDay::Overcast:
      p.name = "overcast"; p.elevation = radians(50.0f); p.kelvin_ = kelvins::overcast;
      p.sun_is_key = false; p.direct_share = 0.15f; p.angular_radius = 0.5f;
      p.zenith = Vec3(0.36f, 0.38f, 0.41f); p.horizon = Vec3(0.125f, 0.13f, 0.14f); p.ground = Vec3(0.07f, 0.07f, 0.07f);
      p.turbidity = 8; p.visibility_m = 5000; p.fog_color = Vec3(0.92f, 0.94f, 0.97f); p.fog_anisotropy = 0.3f;
      p.mood_stops = -0.5f;
      break;
    case TimeOfDay::Moonlight:
      p.name = "moonlight"; p.elevation = radians(40.0f); p.kelvin_ = 8000;
      p.zenith = Vec3(0.010f, 0.016f, 0.040f); p.horizon = Vec3(0.020f, 0.028f, 0.050f); p.ground = Vec3(0.008f, 0.010f, 0.015f);
      p.turbidity = 2.5f; p.visibility_m = 6000; p.fog_color = Vec3(0.60f, 0.72f, 1.0f); p.fog_anisotropy = 0.5f;
      p.angular_radius = 0.0045f; p.mood_stops = -2;
      break;
  }
  if (!is_auto(elevation)) p.elevation = elevation;
  p.azimuth = is_auto(azimuth) ? radians(35.0f) : azimuth;
  return p;
}

struct SunSkyIds {
  int sun = -1;          // index of the direct light in Scene::lights
  float mood_stops = 0;  // the preset's usual printing offset, for the look to apply if it wants a darker night
};
// Sets the sky and the fog and adds the direct light, scaled so that a white surface facing the
// key renders as `level`: sun plus sky on a surface that faces the sun, or the sky plus its faint
// lean on a surface that faces up when the sky is the key.
// world_scale stretches the haze: 1 for a life-size exterior, 0.01 for a table-top miniature
// that should still have depth, 0 for no fog at all.
inline SunSkyIds apply_sun_sky(Scene& sc, const SunSky& p, float level = 1.0f, float world_scale = 1.0f) {
  SunSkyIds ids;
  ids.mood_stops = p.mood_stops;
  Vec3 to_sun = dir_from_angles(p.azimuth, p.elevation);
  Sky sky;
  sky.kind = Sky::Gradient;
  sky.zenith = p.zenith; sky.horizon = p.horizon; sky.ground = p.ground;
  sky.sun_dir = to_sun; sky.turbidity = p.turbidity; sky.strength = 1;
  Light sun;
  float e_key = key_irradiance(level);
  if (p.sun_is_key) {
    // The sun makes up whatever the sky does not already give a surface that faces it.
    sky.strength = level;
    float from_sky = luminance(sky_irradiance(sky, to_sun));
    sun = Light::sun(-to_sun, kelvin(p.kelvin_), std::max(0.25f * e_key, e_key - from_sky), p.angular_radius);
  } else {
    // The afterglow or the bright patch of cloud leans the light a little; it comes from above the horizon.
    Vec3 to_glow = dir_from_angles(p.azimuth, std::max(p.elevation, radians(20.0f)));
    Vec3 up(0, 1, 0);
    float e_direct = p.direct_share * e_key / std::max(0.2f, dot(up, to_glow));
    float from_sky = luminance(sky_irradiance(sky, up));
    sky.strength = from_sky > 0 ? (e_key - e_direct * dot(up, to_glow)) / from_sky : 1.0f;
    sun = Light::sun(-to_glow, kelvin(p.kelvin_), e_direct, p.angular_radius);
  }
  sun.name = p.name;
  sc.sky = sky;
  Fog fog;
  if (world_scale > 0) {
    fog.density = 3.912f / (p.visibility_m * world_scale);
    fog.color = p.fog_color;
    fog.height_falloff = p.fog_falloff / world_scale;
    fog.base_height = 0;
    fog.anisotropy = p.fog_anisotropy;
  }
  sc.fog = fog;
  ids.sun = sc.add_light(sun);
  return ids;
}
// One call for a time of day.
//   cine::sun_sky(scene, cine::TimeOfDay::GoldenHour, radians(8), radians(120));
inline SunSkyIds sun_sky(Scene& sc, TimeOfDay tod, float elevation = AUTO, float azimuth = AUTO, float level = 1.0f,
                         float world_scale = 1.0f) {
  return apply_sun_sky(sc, sun_sky_preset(tod, elevation, azimuth), level, world_scale);
}
// What a white card renders as under a scene's lights and sky, with nothing shadowing it:
// (lights + sky) / PI, per channel. Face it at the key to check the exposure convention.
inline Vec3 white_card(const Scene& sc, Vec3 p, Vec3 n) {
  return (irradiance(sc, p, n) + sky_irradiance(sc.sky, n)) * INV_PI;
}

}  // namespace cine
}  // namespace lk
