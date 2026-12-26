// Leonardo film kit · rig.h
// Skeletons, inverse kinematics, mannequins and vehicles.
//
// Two uses. Grey-box motion guides: plain figures and vehicles in flat key colours that show a video
// model where things are and how they move. And stylised characters and machines that code animates
// well: robots, vehicles, creatures built from simple parts.
//
// Every pose here is a function of its arguments and nothing else. A walk is computed from the
// distance travelled, a vehicle's lean from the path around its position, a springy antenna by
// sampling the recent past of the motion that drives it. Any frame can be computed on its own.
//
// Conventions: +Y up, metres, radians. A figure faces +Z in its own space, so its left side is +X.
// Heading is an angle about +Y: 0 faces +Z, positive turns toward +X (to the left).
//
//   lk::rig::Mannequin hero(1.75f);
//   hero.add_to(scene, "hero", lk::rig::key::red());
//   lk::rig::Path path({{0, 0, 0}, {0, 0, 6}, {4, 0, 10}});
//   hero.apply(scene, lk::rig::walk_along(hero, path, 1.4f, t));
#pragma once

#include <cctype>

#include "anim.h"
#include "scene.h"

namespace lk {
namespace rig {

// ---------------------------------------------------------------------------------------------
// Small maths
// ---------------------------------------------------------------------------------------------
// The rotation whose matrix has the unit vectors x, y, z as its columns.
inline Quat quat_from_axes(Vec3 x, Vec3 y, Vec3 z) {
  float m00 = x.x, m10 = x.y, m20 = x.z, m01 = y.x, m11 = y.y, m21 = y.z, m02 = z.x, m12 = z.y, m22 = z.z;
  float tr = m00 + m11 + m22;
  Quat q;
  if (tr > 0) {
    float s = std::sqrt(tr + 1.0f) * 2;
    q = Quat((m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25f * s);
  } else if (m00 > m11 && m00 > m22) {
    float s = std::sqrt(1.0f + m00 - m11 - m22) * 2;
    q = Quat(0.25f * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s);
  } else if (m11 > m22) {
    float s = std::sqrt(1.0f + m11 - m00 - m22) * 2;
    q = Quat((m01 + m10) / s, 0.25f * s, (m12 + m21) / s, (m02 - m20) / s);
  } else {
    float s = std::sqrt(1.0f + m22 - m00 - m11) * 2;
    q = Quat((m02 + m20) / s, (m12 + m21) / s, 0.25f * s, (m10 - m01) / s);
  }
  return normalize(q);
}
// The unit vector made from the part of v that is at right angles to the unit vector dir. When v has
// no such part (it is zero or parallel to dir) the fallback is tried, then any perpendicular.
inline Vec3 perpendicular(Vec3 v, Vec3 dir, Vec3 fallback = Vec3(0, 1, 0)) {
  Vec3 p = v - dir * dot(v, dir);
  if (length2(p) <= 1e-10f * std::max(length2(v), 1e-20f)) {
    p = fallback - dir * dot(fallback, dir);
    if (length2(p) < 1e-6f) p = Onb(dir).t;
  }
  return normalize(p);
}
inline float wrap_pi(float a) {
  a = std::fmod(a + PI, TAU);
  if (a < 0) a += TAU;
  return a - PI;
}
inline Quat yaw_quat(float yaw) { return Quat::axis_angle(Vec3(0, 1, 0), yaw); }
inline Quat pitch_quat(float a) { return Quat::axis_angle(Vec3(1, 0, 0), a); }
inline Quat roll_quat(float a) { return Quat::axis_angle(Vec3(0, 0, 1), a); }
inline float heading_of(Vec3 dir) { return std::atan2(dir.x, dir.z); }
inline Vec3 heading_dir(float yaw) { return Vec3(std::sin(yaw), 0, std::cos(yaw)); }
// The horizontal unit vector under v, or +Z when v is vertical.
inline Vec3 flat_dir(Vec3 v) {
  Vec3 f(v.x, 0, v.z);
  return length2(f) > 1e-12f ? normalize(f) : Vec3(0, 0, 1);
}
// A fraction w of the rotation q.
inline Quat partial(Quat q, float w) { return slerp(Quat(), q, w); }
// q with its angle capped.
inline Quat limit_angle(Quat q, float max_angle) {
  if (q.w < 0) q = Quat(-q.x, -q.y, -q.z, -q.w);
  float ang = 2 * safe_acos(q.w);
  if (ang <= max_angle || ang < 1e-6f) return q;
  return slerp(Quat(), q, max_angle / ang);
}

// ---------------------------------------------------------------------------------------------
// Skeleton, pose, forward kinematics
// ---------------------------------------------------------------------------------------------
struct Joint {
  std::string name;
  int parent = -1;  // index of the parent joint, -1 for a root. A parent always comes before its children.
  Vec3 pos;         // rest position in the parent's frame
  Quat rot;         // rest rotation in the parent's frame
};

struct Skeleton {
  std::vector<Joint> joints;
  int size() const { return (int)joints.size(); }
  int add(const std::string& name, int parent, Vec3 pos, Quat rot = Quat()) {
    Joint j;
    j.name = name;
    j.parent = parent < (int)joints.size() ? parent : -1;
    j.pos = pos;
    j.rot = rot;
    joints.push_back(std::move(j));
    return (int)joints.size() - 1;
  }
  int find(const std::string& name) const {
    for (size_t i = 0; i < joints.size(); ++i)
      if (joints[i].name == name) return (int)i;
    return -1;
  }
};

// A pose: where the whole figure stands, and how each joint is turned away from its rest rotation.
// `pos` moves a joint away from its rest position in its parent's frame; it is zero for almost every
// joint (the hips use it to bob and sway, motion capture uses it for the root).
struct Pose {
  Transform root;         // placement of the figure in the world; only uniform scale (s.x) is used
  std::vector<Quat> rot;  // one per joint, applied after the rest rotation
  std::vector<Vec3> pos;  // one per joint, added to the rest position
  Pose() = default;
  explicit Pose(int joints) : rot((size_t)joints), pos((size_t)joints) {}
  explicit Pose(const Skeleton& s) : Pose(s.size()) {}
};

// Mix two poses of the same skeleton. u = 0 gives a, u = 1 gives b.
inline Pose blend(const Pose& a, const Pose& b, float u) {
  Pose r = a;
  r.root = lerp(a.root, b.root, u);
  for (size_t i = 0; i < std::min(a.rot.size(), b.rot.size()); ++i) r.rot[i] = normalize(slerp(a.rot[i], b.rot[i], u));
  for (size_t i = 0; i < std::min(a.pos.size(), b.pos.size()); ++i) r.pos[i] = lerp(a.pos[i], b.pos[i], u);
  return r;
}
// The same with one weight per joint, for example the arms from one pose and the legs from another.
inline Pose blend(const Pose& a, const Pose& b, const std::vector<float>& weight, float root_weight = 0) {
  Pose r = a;
  r.root = lerp(a.root, b.root, root_weight);
  for (size_t i = 0; i < std::min(a.rot.size(), b.rot.size()); ++i) {
    float u = i < weight.size() ? weight[i] : 0.0f;
    r.rot[i] = normalize(slerp(a.rot[i], b.rot[i], u));
    if (i < a.pos.size() && i < b.pos.size()) r.pos[i] = lerp(a.pos[i], b.pos[i], u);
  }
  return r;
}
// Weights that are w on a joint and everything below it and 0 elsewhere.
inline std::vector<float> subtree_weights(const Skeleton& s, int joint, float w = 1) {
  std::vector<float> out((size_t)s.size(), 0.0f);
  for (int j = 0; j < s.size(); ++j)
    for (int k = j; k >= 0; k = s.joints[(size_t)k].parent)
      if (k == joint) { out[(size_t)j] = w; break; }
  return out;
}

// Joints in the world: position and rotation of each, and the figure's uniform scale.
struct World {
  std::vector<Vec3> p;
  std::vector<Quat> q;
  float scale = 1;
  Mat4 matrix(int j) const { return Mat4::trs(p[(size_t)j], q[(size_t)j], Vec3(scale)); }
};

// Forward kinematics. A joint's frame is its parent's frame, moved by the rest position and turned
// by the rest rotation and then the pose rotation.
inline World fk(const Skeleton& s, const Pose& pose) {
  World w;
  size_t n = s.joints.size();
  w.p.resize(n);
  w.q.resize(n);
  w.scale = pose.root.s.x;
  for (size_t j = 0; j < n; ++j) {
    const Joint& jt = s.joints[j];
    Vec3 pp = jt.parent < 0 ? pose.root.t : w.p[(size_t)jt.parent];
    Quat pq = jt.parent < 0 ? pose.root.r : w.q[(size_t)jt.parent];
    Vec3 off = j < pose.pos.size() ? jt.pos + pose.pos[j] : jt.pos;
    w.p[j] = pp + rotate(pq, off * w.scale);
    w.q[j] = normalize(pq * jt.rot * (j < pose.rot.size() ? pose.rot[j] : Quat()));
  }
  return w;
}
inline std::vector<Mat4> world_matrices(const Skeleton& s, const Pose& pose) {
  World w = fk(s, pose);
  std::vector<Mat4> m(w.p.size());
  for (size_t j = 0; j < m.size(); ++j) m[j] = w.matrix((int)j);
  return m;
}
// One joint's world position and rotation, found by walking up to the root. j = -1 gives the
// figure's own placement.
inline void joint_frame(const Skeleton& s, const Pose& pose, int j, Vec3& p, Quat& q) {
  int chain[96];
  int n = 0;
  for (int k = j; k >= 0 && n < 96; k = s.joints[(size_t)k].parent) chain[n++] = k;
  p = pose.root.t;
  q = pose.root.r;
  for (int i = n - 1; i >= 0; --i) {
    size_t k = (size_t)chain[i];
    const Joint& jt = s.joints[k];
    Vec3 off = k < pose.pos.size() ? jt.pos + pose.pos[k] : jt.pos;
    p = p + rotate(q, off * pose.root.s.x);
    q = normalize(q * jt.rot * (k < pose.rot.size() ? pose.rot[k] : Quat()));
  }
}
// Change joint j's pose rotation so that its world rotation becomes `world`.
inline void set_world_rot(const Skeleton& s, Pose& pose, int j, Quat world) {
  Vec3 pp;
  Quat pq;
  joint_frame(s, pose, s.joints[(size_t)j].parent, pp, pq);
  pose.rot[(size_t)j] = normalize(conjugate(pq * s.joints[(size_t)j].rot) * world);
}
// A joint's rotation in the figure's own space when every pose rotation is identity.
inline Quat rest_world_rot(const Skeleton& s, int j) {
  Quat q;
  for (int k = j; k >= 0; k = s.joints[(size_t)k].parent) q = s.joints[(size_t)k].rot * q;
  return normalize(q);
}

// ---------------------------------------------------------------------------------------------
// Inverse kinematics
// ---------------------------------------------------------------------------------------------
struct TwoBone {
  Vec3 mid, end;         // solved positions of the middle joint (knee, elbow) and the end
  Vec3 axis;             // the hinge axis: unit normal of the plane the limb bends in
  bool reached = false;  // false when the target was too far or too near and the end stops short
};

// Analytic two-bone solve. The limb starts at `root`, has bone lengths l1 and l2 and bends toward
// the pole direction. A target beyond reach leaves the limb straight and pointing at it; one closer
// than |l1 - l2| leaves it folded; neither produces a jump. `soft` (a fraction of the full length,
// for example 0.03) eases the last stretch so the middle joint does not lock abruptly.
inline TwoBone two_bone(Vec3 root, Vec3 target, float l1, float l2, Vec3 pole, float soft = 0) {
  TwoBone r;
  Vec3 to = target - root;
  double d = length(to);
  double lmax = (double)l1 + l2, lmin = std::fabs((double)l1 - l2);
  Vec3 np = length2(pole) > 0 ? normalize(pole) : Vec3(0, 0, 1);
  // With the target on the root there is no direction to it; fold the limb at right angles to the pole.
  Vec3 dir = d > 1e-7 * std::max(1.0, lmax) ? to / (float)d : Onb(np).t;
  double dc = d;
  if (soft > 0) {
    double zone = soft * lmax, start = lmax - zone;
    if (d > start) dc = start + zone * (1.0 - std::exp(-(d - start) / zone));
  }
  dc = std::min(std::max(dc, lmin), lmax);
  r.reached = std::fabs(dc - d) <= 1e-6 * std::max(1.0, lmax);
  // x: how far along the root-to-target line the middle joint sits; h: how far off it.
  double x = dc > 1e-9 ? ((double)l1 * l1 - (double)l2 * l2 + dc * dc) / (2.0 * dc) : 0.0;
  double h = std::sqrt(std::max(0.0, (double)l1 * l1 - x * x));
  Vec3 side = perpendicular(np, dir);
  r.mid = root + dir * (float)x + side * (float)h;
  r.end = root + dir * (float)dc;
  r.axis = normalize(cross(dir, side));
  return r;
}

// Two-bone IK on a skeleton: turns `upper` and `lower` so that the end of the limb reaches `target`.
// The end is joint `end` (a child of `lower`) moved by `end_offset` in the lower joint's frame, so a
// palm or a tool tip can be the thing that reaches. `bend_local` is the direction, in the upper
// joint's own rest frame, that the middle joint moves toward when the limb bends (+Z for a knee of a
// figure facing +Z). Leave it null to take it from the pole, which keeps the limb untwisted when the
// pole is where the rest pose would bend.
inline TwoBone two_bone_ik(const Skeleton& s, Pose& pose, int upper, int lower, int end, Vec3 target, Vec3 pole,
                           Vec3 end_offset = Vec3(0), float soft = 0, const Vec3* bend_local = nullptr) {
  Vec3 pp;
  Quat pq;
  joint_frame(s, pose, s.joints[(size_t)upper].parent, pp, pq);
  float sc = pose.root.s.x;
  Vec3 a = pp + rotate(pq, (s.joints[(size_t)upper].pos + pose.pos[(size_t)upper]) * sc);
  Vec3 v1 = s.joints[(size_t)lower].pos + pose.pos[(size_t)lower];
  Vec3 v2 = s.joints[(size_t)end].pos + pose.pos[(size_t)end] + end_offset;
  TwoBone r = two_bone(a, target, length(v1) * sc, length(v2) * sc, pole, soft);
  Vec3 u1 = normalize(v1), u2 = normalize(v2);
  Quat base = pq * s.joints[(size_t)upper].rot;
  Vec3 bl = bend_local ? *bend_local : rotate(conjugate(rest_world_rot(s, upper)), pole);
  // The hinge axis as each bone sees it at rest. Both bones are turned so that it lands on r.axis.
  Vec3 h1 = normalize(cross(u1, perpendicular(bl, u1, Vec3(0, 0, 1))));
  Vec3 h2 = perpendicular(rotate(conjugate(s.joints[(size_t)lower].rot), h1), u2, Vec3(1, 0, 0));
  Vec3 d1 = normalize(r.mid - a), d2 = normalize(r.end - r.mid);
  if (length2(d1) == 0) d1 = perpendicular(pole, r.axis);
  if (length2(d2) == 0) d2 = d1;
  Quat w1 = quat_from_axes(r.axis, d1, cross(r.axis, d1)) * conjugate(quat_from_axes(h1, u1, cross(h1, u1)));
  Quat w2 = quat_from_axes(r.axis, d2, cross(r.axis, d2)) * conjugate(quat_from_axes(h2, u2, cross(h2, u2)));
  pose.rot[(size_t)upper] = normalize(conjugate(base) * w1);
  pose.rot[(size_t)lower] = normalize(conjugate(w1 * s.joints[(size_t)lower].rot) * w2);
  return r;
}

// Aim constraint: turns joint j by the smallest rotation that points its `local_axis` at a world
// point. weight 0..1 does part of the turn; max_angle caps it.
inline void aim_ik(const Skeleton& s, Pose& pose, int j, Vec3 local_axis, Vec3 target, float weight = 1, float max_angle = PI) {
  Vec3 p;
  Quat q;
  joint_frame(s, pose, j, p, q);
  Vec3 want = target - p;
  if (length2(want) < 1e-14f || length2(local_axis) == 0) return;
  Vec3 cur = rotate(q, normalize(local_axis));
  Quat turn = partial(limit_angle(Quat::from_to(cur, normalize(want)), max_angle), saturate(weight));
  set_world_rot(s, pose, j, turn * q);
}

struct ChainResult {
  int iterations = 0;
  float error = 0;       // distance left between the tip and the target
  bool reached = false;
};

// FABRIK (Aristidou and Lasenby 2011) on a list of points. p[0] stays where it is, the distances
// between neighbours are kept, and the last point is pulled to the target. A target out of reach
// lays the chain out straight toward it.
inline ChainResult fabrik(std::vector<Vec3>& p, Vec3 target, float tolerance = 1e-4f, int max_iterations = 32) {
  ChainResult r;
  int n = (int)p.size();
  if (n < 2) return r;
  std::vector<float> len((size_t)n - 1);
  float total = 0;
  for (int i = 0; i + 1 < n; ++i) {
    len[(size_t)i] = distance(p[(size_t)i], p[(size_t)i + 1]);
    total += len[(size_t)i];
  }
  Vec3 root = p[0];
  float d = distance(root, target);
  if (d >= total) {
    Vec3 dir = d > 1e-9f ? (target - root) / d : Vec3(0, 1, 0);
    for (int i = 0; i + 1 < n; ++i) p[(size_t)i + 1] = p[(size_t)i] + dir * len[(size_t)i];
    r.error = d - total;
    r.reached = r.error <= tolerance;
    return r;
  }
  // A chain lying exactly on the line to the target cannot fold by itself. Bow it a little first;
  // the passes below restore the lengths.
  Vec3 axis = d > 1e-6f * total ? (target - root) / d : normalize(p[(size_t)n - 1] - root);
  if (length2(axis) == 0) axis = Vec3(0, 1, 0);
  bool straight = true;
  for (int i = 1; i < n; ++i) {
    Vec3 v = p[(size_t)i] - root;
    if (length(v - axis * dot(v, axis)) > 1e-4f * total) straight = false;
  }
  if (straight) {
    Vec3 side = Onb(axis).t;
    for (int i = 1; i < n - 1; ++i) p[(size_t)i] += side * (0.02f * total * std::sin(PI * (float)i / (float)(n - 1)));
  }
  auto toward = [](Vec3 from, Vec3 to, Vec3 fallback) {
    Vec3 v = to - from;
    float l = length(v);
    return l > 1e-12f ? v / l : fallback;
  };
  for (int it = 0; it < max_iterations; ++it) {
    r.error = distance(p[(size_t)n - 1], target);
    if (r.error <= tolerance) break;
    p[(size_t)n - 1] = target;
    for (int i = n - 2; i >= 0; --i) p[(size_t)i] = p[(size_t)i + 1] + toward(p[(size_t)i + 1], p[(size_t)i], axis) * len[(size_t)i];
    p[0] = root;
    for (int i = 0; i + 1 < n; ++i) p[(size_t)i + 1] = p[(size_t)i] + toward(p[(size_t)i], p[(size_t)i + 1], axis) * len[(size_t)i];
    r.iterations = it + 1;
  }
  r.error = distance(p[(size_t)n - 1], target);
  r.reached = r.error <= tolerance;
  return r;
}

// FABRIK on a skeleton. `chain` lists joints from the base to the tip, each the parent of the next.
// Every joint but the tip is turned; the tip joint ends up at the target when it is within reach.
inline ChainResult chain_ik(const Skeleton& s, Pose& pose, const std::vector<int>& chain, Vec3 target, float tolerance = 1e-4f,
                            int max_iterations = 32) {
  size_t n = chain.size();
  if (n < 2) return ChainResult();
  World w = fk(s, pose);
  std::vector<Vec3> p(n);
  for (size_t i = 0; i < n; ++i) p[i] = w.p[(size_t)chain[i]];
  ChainResult r = fabrik(p, target, tolerance, max_iterations);
  for (size_t i = 0; i + 1 < n; ++i) {
    Vec3 jp, cp;
    Quat jq, cq;
    joint_frame(s, pose, chain[i], jp, jq);
    joint_frame(s, pose, chain[i + 1], cp, cq);
    Vec3 cur = normalize(cp - jp), want = normalize(p[i + 1] - p[i]);
    if (length2(cur) == 0 || length2(want) == 0) continue;
    set_world_rot(s, pose, chain[i], Quat::from_to(cur, want) * jq);
  }
  return r;
}

// ---------------------------------------------------------------------------------------------
// Paths
// ---------------------------------------------------------------------------------------------
// A smooth curve through a list of points, addressed by distance travelled in metres. Two points
// make an exact straight line. An open path carries on straight beyond both ends, so a walker never
// runs out of road; a closed path wraps.
class Path {
 public:
  Path() = default;
  explicit Path(std::vector<Vec3> points, bool closed = false, int samples_per_span = 16) : pts_(std::move(points)), closed_(closed) {
    if (pts_.empty()) pts_.push_back(Vec3(0));
    if (pts_.size() == 1) pts_.push_back(pts_[0] + Vec3(0, 0, 1));
    if (pts_.size() < 3) closed_ = false;
    per_ = std::max(2, samples_per_span);
    spans_ = closed_ ? (int)pts_.size() : (int)pts_.size() - 1;
    line_ = pts_.size() == 2;
    cum_.assign((size_t)(spans_ * per_ + 1), 0.0);
    for (int k = 0; k < spans_ * per_; ++k) {
      int span = k / per_;
      double t0 = (double)(k % per_) / per_, t1 = (double)(k % per_ + 1) / per_;
      cum_[(size_t)k + 1] = cum_[(size_t)k] + span_length(span, t0, t1);
    }
    if (line_) cum_.back() = distance(pts_[0], pts_[1]);
  }
  static Path line(Vec3 from, Vec3 to) { return Path({from, to}); }
  // A level circle. Starts at heading `start_heading` from the centre and turns left (or right).
  static Path circle(Vec3 centre, float radius, float start_angle = 0, bool turn_left = true, int points = 24) {
    std::vector<Vec3> p;
    for (int i = 0; i < points; ++i) {
      float a = start_angle + (turn_left ? 1.0f : -1.0f) * TAU * (float)i / (float)points;
      p.push_back(centre + Vec3(std::cos(a), 0, -std::sin(a)) * radius);
    }
    return Path(p, true);
  }
  float length() const { return (float)cum_.back(); }
  bool closed() const { return closed_; }
  Vec3 pos(double d) const {
    Vec3 tan;
    return at(d, tan);
  }
  // Unit direction of travel.
  Vec3 tangent(double d) const {
    Vec3 tan;
    at(d, tan);
    return tan;
  }
  float heading(double d) const { return heading_of(tangent(d)); }
  // Signed curvature in 1/m about +Y, averaged over `window` metres: positive where the path turns left.
  float curvature(double d, float window = 1.0f) const {
    if (line_) return 0;
    double h = 0.5 * std::max(window, 1e-3f);
    return wrap_pi(heading(d + h) - heading(d - h)) / (float)(2 * h);
  }

 private:
  std::vector<Vec3> pts_;
  bool closed_ = false, line_ = true;
  int per_ = 16, spans_ = 1;
  std::vector<double> cum_;  // distance travelled at each sample of the curve

  Vec3 pt(int i) const {
    int n = (int)pts_.size();
    if (closed_) return pts_[(size_t)(((i % n) + n) % n)];
    return pts_[(size_t)clampi(i, 0, n - 1)];
  }
  // Catmull-Rom position and derivative on one span.
  Vec3 eval(int span, float t, Vec3* deriv) const {
    Vec3 p0 = pt(span - 1), p1 = pt(span), p2 = pt(span + 1), p3 = pt(span + 2);
    float t2 = t * t, t3 = t2 * t;
    if (deriv)
      *deriv = p0 * (-1.5f * t2 + 2 * t - 0.5f) + p1 * (4.5f * t2 - 5 * t) + p2 * (-4.5f * t2 + 4 * t + 0.5f) + p3 * (1.5f * t2 - t);
    return p0 * (-0.5f * t3 + t2 - 0.5f * t) + p1 * (1.5f * t3 - 2.5f * t2 + 1.0f) + p2 * (-1.5f * t3 + 2.0f * t2 + 0.5f * t) +
           p3 * (0.5f * t3 - 0.5f * t2);
  }
  // Length of the curve between two parameters of one span, by three-point Gauss quadrature of the speed.
  double span_length(int span, double t0, double t1) const {
    const double x[3] = {-0.7745966692414834, 0.0, 0.7745966692414834}, w[3] = {5.0 / 9.0, 8.0 / 9.0, 5.0 / 9.0};
    double h = 0.5 * (t1 - t0), m = 0.5 * (t0 + t1), sum = 0;
    for (int k = 0; k < 3; ++k) {
      Vec3 dv;
      eval(span, (float)(m + h * x[k]), &dv);
      sum += w[k] * lk::length(dv);
    }
    return sum * h;
  }
  Vec3 at(double d, Vec3& tan) const {
    double len = cum_.back();
    if (line_) {
      Vec3 dir = len > 0 ? (pts_[1] - pts_[0]) / (float)len : Vec3(0, 0, 1);
      tan = dir;
      return pts_[0] + dir * (float)d;
    }
    if (closed_ && len > 0) {
      d = std::fmod(d, len);
      if (d < 0) d += len;
    }
    if (d <= 0 || d >= len) {  // beyond an end of an open path: carry on straight
      Vec3 dv;
      Vec3 p = d <= 0 ? eval(0, 0.0f, &dv) : eval(spans_ - 1, 1.0f, &dv);
      tan = length2(dv) > 0 ? normalize(dv) : Vec3(0, 0, 1);
      return p + tan * (float)(d <= 0 ? d : d - len);
    }
    size_t k = (size_t)(std::upper_bound(cum_.begin(), cum_.end(), d) - cum_.begin()) - 1;
    k = std::min(k, cum_.size() - 2);
    int span = (int)k / per_;
    double t0 = (double)((int)k % per_) / per_, seg = cum_[k + 1] - cum_[k];
    double t = t0 + (seg > 0 ? (d - cum_[k]) / seg : 0.0) / per_;
    // Two Newton steps turn the table's estimate into the parameter at exactly this distance.
    Vec3 dv;
    for (int it = 0; it < 2; ++it) {
      eval(span, (float)t, &dv);
      double speed = lk::length(dv);
      if (speed < 1e-9) break;
      t -= (cum_[k] + span_length(span, t0, t) - d) / speed;
      t = std::min(std::max(t, t0), t0 + 1.0 / per_);
    }
    Vec3 p = eval(span, (float)t, &dv);
    tan = length2(dv) > 0 ? normalize(dv) : Vec3(0, 0, 1);
    return p;
  }
};

// ---------------------------------------------------------------------------------------------
// Secondary motion without state
// ---------------------------------------------------------------------------------------------
// What a damped spring would do if it were dragged along by f: it lags, overshoots and settles.
// Nothing is remembered between frames. The answer is the weighted sum of f over its recent past,
// the weights being the spring's response to a single kick, so any frame can be asked for on its
// own. frequency is in cycles per second; damping 1 is critical (no overshoot), 0.3 is lively.
// f must return something that can be added and scaled (float, Vec3).
template <class F> inline auto springy(F&& f, double t, float frequency = 2.0f, float damping = 0.35f, int samples = 64) -> decltype(f(t)) {
  damping = clampf(damping, 0.05f, 1.0f);
  double w = TAU * (double)std::max(frequency, 1e-3f);
  double window = 7.0 / (damping * w);  // the response has died to a thousandth by then
  int n = std::max(8, samples + (samples & 1));
  double h = window / n, total = 0;
  double wd = w * std::sqrt(std::max(1e-9, 1.0 - (double)damping * damping));
  auto acc = f(t) * 0.0f;
  for (int i = 0; i <= n; ++i) {
    double tau = i * h;
    double resp = damping >= 1.0f ? w * w * tau * std::exp(-w * tau) : (w * w / wd) * std::exp(-damping * w * tau) * std::sin(wd * tau);
    double k = ((i == 0 || i == n) ? 1.0 : (i & 1) ? 4.0 : 2.0) * resp;  // Simpson's rule
    total += k;
    if (k != 0.0) acc = acc + f(t - tau) * (float)k;
  }
  return acc * (float)(1.0 / total);
}
// A plain lag with no overshoot: f smoothed over about `lag` seconds of its past.
template <class F> inline auto lagged(F&& f, double t, float lag, int samples = 24) -> decltype(f(t)) {
  if (lag <= 0) return f(t);
  int n = std::max(4, samples + (samples & 1));
  double h = 7.0 * lag / n, total = 0;
  auto acc = f(t) * 0.0f;
  for (int i = 0; i <= n; ++i) {
    double tau = i * h;
    double k = ((i == 0 || i == n) ? 1.0 : (i & 1) ? 4.0 : 2.0) * std::exp(-tau / lag);
    total += k;
    acc = acc + f(t - tau) * (float)k;
  }
  return acc * (float)(1.0 / total);
}

// ---------------------------------------------------------------------------------------------
// Figures: a skeleton with rigid parts hung on its joints
// ---------------------------------------------------------------------------------------------
// Key colours for guides, display-referred. One per character, kept through the whole film.
namespace key {
inline Vec3 skin() { return Vec3(0.94f, 0.72f, 0.58f); }
inline Vec3 red() { return Vec3(0.86f, 0.16f, 0.14f); }
inline Vec3 blue() { return Vec3(0.12f, 0.36f, 0.86f); }
inline Vec3 green() { return Vec3(0.13f, 0.66f, 0.25f); }
inline Vec3 yellow() { return Vec3(0.96f, 0.80f, 0.10f); }
inline Vec3 orange() { return Vec3(0.95f, 0.50f, 0.08f); }
inline Vec3 purple() { return Vec3(0.55f, 0.22f, 0.78f); }
inline Vec3 cyan() { return Vec3(0.10f, 0.72f, 0.80f); }
inline Vec3 tyre() { return Vec3(0.10f, 0.10f, 0.11f); }
inline Vec3 glass() { return Vec3(0.20f, 0.27f, 0.34f); }
}  // namespace key

// A skeleton plus the scene objects that ride on it. Use it directly for robots and creatures:
// add joints to `skel`, attach a mesh to each, then call apply() with a pose every frame.
struct Figure {
  struct Part {
    std::string name;  // full object name, "hero.upper_arm.L"
    int joint = 0;
    Mat4 local = Mat4::identity();  // the mesh in its joint's frame
    int object = -1;                // index into Scene::objects
  };
  std::string name;
  Skeleton skel;
  std::vector<Part> parts;

  // Adds one object that follows `joint`. key is the guide colour, display-referred.
  int attach(Scene& scene, const std::string& part_name, int joint, Mesh mesh, int material, const Mat4& local, Vec3 key_color) {
    Part p;
    p.name = part_name;
    p.joint = joint;
    p.local = local;
    p.object = scene.add(part_name, scene.add_mesh(std::move(mesh)), material);
    scene.objects[(size_t)p.object].guide_color = key_color;
    parts.push_back(p);
    return p.object;
  }
  // Moves every part to where the pose puts it.
  void apply(Scene& scene, const Pose& pose) const {
    World w = fk(skel, pose);
    for (const Part& p : parts) {
      if (p.object < 0 || (size_t)p.object >= scene.objects.size()) continue;
      Mat4 m = w.matrix(p.joint) * p.local;
      scene.objects[(size_t)p.object].xf = m;
      scene.objects[(size_t)p.object].xf_end = m;
    }
  }
};

enum Side { Left = 0, Right = 1 };
inline float side_sign(int side) { return side == Left ? 1.0f : -1.0f; }

// A humanoid sized from one height. Segment lengths are the standard fractions of stature from
// Drillis and Contini (1966), as tabulated by Winter: ankle 0.039, knee 0.285, hip 0.530,
// shoulder 0.818, chin 0.870; upper arm 0.186, forearm 0.146, hand 0.108; shoulders 0.259 wide,
// hip joints 0.191 apart, foot 0.152 long. The rest pose stands at the origin facing +Z with the
// arms hanging, and every rest rotation is identity.
struct Mannequin : Figure {
  float height = 1.75f;
  int hips = 0, spine = 0, chest = 0, neck = 0, head = 0;
  int upper_arm[2] = {0, 0}, forearm[2] = {0, 0}, hand[2] = {0, 0}, thigh[2] = {0, 0}, shin[2] = {0, 0}, foot[2] = {0, 0};
  // Segment lengths in metres. ankle_h + shin_len + thigh_len + torso_len + neck_len + head_len is the height.
  float ankle_h = 0, shin_len = 0, thigh_len = 0, torso_len = 0, neck_len = 0, head_len = 0;
  float upper_arm_len = 0, forearm_len = 0, hand_len = 0, hip_half = 0, shoulder_half = 0;
  float foot_len = 0, heel_back = 0, toe_fwd = 0, foot_half_w = 0;

  explicit Mannequin(float height_m = 1.75f) : height(height_m) {
    float H = height;
    ankle_h = 0.039f * H; shin_len = 0.246f * H; thigh_len = 0.245f * H;
    torso_len = 0.288f * H; neck_len = 0.052f * H; head_len = 0.130f * H;
    upper_arm_len = 0.186f * H; forearm_len = 0.146f * H; hand_len = 0.108f * H;
    hip_half = 0.0955f * H; shoulder_half = 0.1295f * H;
    foot_len = 0.152f * H; heel_back = 0.27f * foot_len; toe_fwd = foot_len - heel_back; foot_half_w = 0.0275f * H;
    float lower = 0.33f * torso_len, upper = torso_len - 2 * lower;
    hips = skel.add("hips", -1, Vec3(0, hip_height(), 0));
    spine = skel.add("spine", hips, Vec3(0, lower, 0));
    chest = skel.add("chest", spine, Vec3(0, lower, 0));
    neck = skel.add("neck", chest, Vec3(0, upper, 0));
    head = skel.add("head", neck, Vec3(0, neck_len, 0));
    for (int side = 0; side < 2; ++side) {
      float sg = side_sign(side);
      std::string sfx = side == Left ? ".L" : ".R";
      upper_arm[side] = skel.add("upper_arm" + sfx, chest, Vec3(sg * shoulder_half, upper, 0));
      forearm[side] = skel.add("forearm" + sfx, upper_arm[side], Vec3(0, -upper_arm_len, 0));
      hand[side] = skel.add("hand" + sfx, forearm[side], Vec3(0, -forearm_len, 0));
      thigh[side] = skel.add("thigh" + sfx, hips, Vec3(sg * hip_half, 0, 0));
      shin[side] = skel.add("shin" + sfx, thigh[side], Vec3(0, -thigh_len, 0));
      foot[side] = skel.add("foot" + sfx, shin[side], Vec3(0, -shin_len, 0));
    }
  }
  float leg_length() const { return thigh_len + shin_len; }
  float arm_length() const { return upper_arm_len + forearm_len + 0.5f * hand_len; }  // shoulder to palm
  float hip_height() const { return ankle_h + shin_len + thigh_len; }                 // standing, hip joints above the ground

  // Builds the body as separate objects named "<name>.head", "<name>.upper_arm.L" and so on: a
  // sphere for the head, boxes for hips, spine, chest, hands and feet, capsules for the neck and
  // limbs. In guide mode the head shows `skin` and everything else `color` (display-referred).
  void add_to(Scene& scene, const std::string& figure_name, Vec3 color, Vec3 skin = key::skin()) {
    name = figure_name;
    parts.clear();
    float H = height;
    int body = scene.add_material(name + ".body", Material::diffuse(srgb_decode(color)));
    int skin_mat = scene.add_material(name + ".skin", Material::diffuse(srgb_decode(skin)));
    auto T = [](float x, float y, float z) { return Mat4::translate(Vec3(x, y, z)); };
    attach(scene, name + ".hips", hips, shape::box(0.100f * H, 0.055f * H, 0.056f * H), body, T(0, 0.03f * H, 0), color);
    attach(scene, name + ".spine", spine, shape::box(0.085f * H, 0.060f * H, 0.050f * H), body, T(0, 0.035f * H, 0), color);
    attach(scene, name + ".chest", chest, shape::box(0.105f * H, 0.0675f * H, 0.060f * H), body, T(0, 0.0475f * H, 0), color);
    attach(scene, name + ".neck", neck, shape::capsule(0.028f * H, neck_len, 16, 4), body, T(0, 0.5f * neck_len, 0), color);
    attach(scene, name + ".head", head, shape::sphere(0.5f * head_len, 32, 16), skin_mat,
           T(0, 0.5f * head_len, 0) * Mat4::scale(Vec3(0.78f, 1.0f, 0.90f)), skin);
    for (int side = 0; side < 2; ++side) {
      std::string sfx = side == Left ? ".L" : ".R";
      attach(scene, name + ".upper_arm" + sfx, upper_arm[side], shape::capsule(0.027f * H, upper_arm_len, 16, 4), body,
             T(0, -0.5f * upper_arm_len, 0), color);
      attach(scene, name + ".forearm" + sfx, forearm[side], shape::capsule(0.022f * H, forearm_len, 16, 4), body,
             T(0, -0.5f * forearm_len, 0), color);
      attach(scene, name + ".hand" + sfx, hand[side], shape::box(0.013f * H, 0.5f * hand_len, 0.025f * H), body,
             T(0, -0.5f * hand_len, 0), color);
      attach(scene, name + ".thigh" + sfx, thigh[side], shape::capsule(0.043f * H, thigh_len, 16, 4), body, T(0, -0.5f * thigh_len, 0), color);
      attach(scene, name + ".shin" + sfx, shin[side], shape::capsule(0.031f * H, shin_len, 16, 4), body, T(0, -0.5f * shin_len, 0), color);
      float thick = 1.15f * ankle_h;
      attach(scene, name + ".foot" + sfx, foot[side], shape::box(foot_half_w, 0.5f * thick, 0.5f * foot_len), body,
             T(0, -ankle_h + 0.5f * thick, 0.5f * (toe_fwd - heel_back)), color);
    }
    apply(scene, Pose(skel));
  }

  // Points on the body in the world, from a forward-kinematics result.
  Vec3 heel_point(const World& w, int side) const { return w.p[(size_t)foot[side]] + rotate(w.q[(size_t)foot[side]], Vec3(0, -ankle_h, -heel_back) * w.scale); }
  Vec3 toe_point(const World& w, int side) const { return w.p[(size_t)foot[side]] + rotate(w.q[(size_t)foot[side]], Vec3(0, -ankle_h, toe_fwd) * w.scale); }
  Vec3 palm_point(const World& w, int side) const { return w.p[(size_t)hand[side]] + rotate(w.q[(size_t)hand[side]], Vec3(0, -0.5f * hand_len, 0) * w.scale); }
  Vec3 eye_point(const World& w) const { return w.p[(size_t)head] + rotate(w.q[(size_t)head], Vec3(0, 0.5f * head_len, 0) * w.scale); }
  Vec3 head_top(const World& w) const { return w.p[(size_t)head] + rotate(w.q[(size_t)head], Vec3(0, head_len, 0) * w.scale); }
  Vec3 look_dir(const World& w) const { return rotate(w.q[(size_t)head], Vec3(0, 0, 1)); }
};

// ---------------------------------------------------------------------------------------------
// Mannequin poses
// ---------------------------------------------------------------------------------------------
// Sets one leg from a world-space ankle position and foot rotation.
inline bool place_foot(const Mannequin& m, Pose& pose, int side, Vec3 ankle, Quat foot_rot, Vec3 knee_pole) {
  Vec3 bend(0, 0, 1);
  TwoBone r = two_bone_ik(m.skel, pose, m.thigh[side], m.shin[side], m.foot[side], ankle, knee_pole, Vec3(0), 0, &bend);
  set_world_rot(m.skel, pose, m.foot[side], foot_rot);
  return r.reached;
}

// Standing at `pos` (a point on the ground) facing `heading`, arms hanging a little clear of the body.
inline Pose stand(const Mannequin& m, Vec3 pos = Vec3(0), float heading = 0) {
  Pose p(m.skel);
  p.root.t = pos;
  p.root.r = yaw_quat(heading);
  for (int side = 0; side < 2; ++side) {
    p.rot[(size_t)m.upper_arm[side]] = roll_quat(side_sign(side) * 0.13f) * pitch_quat(0.04f);
    p.rot[(size_t)m.forearm[side]] = pitch_quat(-0.18f) * roll_quat(-side_sign(side) * 0.08f);
  }
  return p;
}

// Brings the palm of one hand to a world point. The trunk leans in when the point is far; a point
// out of reach leaves the arm straight toward it. weight 0..1 eases the reach in or out.
// Returns true when the palm arrives.
inline bool reach(const Mannequin& m, Pose& pose, int side, Vec3 point, float weight = 1) {
  weight = saturate(weight);
  if (weight <= 0) return false;
  Pose before = pose;
  Vec3 sp, cp;
  Quat sq, cq;
  joint_frame(m.skel, pose, m.upper_arm[side], sp, sq);
  float far = saturate((distance(sp, point) - 0.85f * m.arm_length()) / (0.6f * m.arm_length()));
  if (far > 0) {
    for (int j : {m.spine, m.chest}) {
      joint_frame(m.skel, pose, j, cp, cq);
      Vec3 to = normalize(point - cp);
      set_world_rot(m.skel, pose, j, partial(Quat::from_to(rotate(cq, Vec3(0, 1, 0)), to), 0.22f * far) * cq);
    }
  }
  joint_frame(m.skel, pose, m.chest, cp, cq);
  // Elbows hang down, back and a little out.
  Vec3 pole = rotate(cq, Vec3(side_sign(side) * 0.45f, -0.7f, -0.6f));
  Vec3 bend(0, 0, -1);
  TwoBone r = two_bone_ik(m.skel, pose, m.upper_arm[side], m.forearm[side], m.hand[side], point, pole,
                          Vec3(0, -0.5f * m.hand_len, 0), 0, &bend);
  pose.rot[(size_t)m.hand[side]] = Quat();
  if (weight < 1)
    for (int j : {m.spine, m.chest, m.upper_arm[side], m.forearm[side], m.hand[side]})
      pose.rot[(size_t)j] = normalize(slerp(before.rot[(size_t)j], pose.rot[(size_t)j], weight));
  return r.reached;
}

// Turns the head toward a world point, sharing the turn between neck and head. The turn is capped
// at about 80 degrees to either side and 50 up or down, so a point behind the figure does not
// wring its neck.
inline void look_at(const Mannequin& m, Pose& pose, Vec3 point, float weight = 1) {
  Vec3 np;
  Quat cq;
  joint_frame(m.skel, pose, m.chest, np, cq);
  np = np + rotate(cq, m.skel.joints[(size_t)m.neck].pos * pose.root.s.x);
  Vec3 eye = np + rotate(cq, Vec3(0, m.neck_len + 0.5f * m.head_len, 0) * pose.root.s.x);
  Vec3 d = rotate(conjugate(cq), point - eye);
  if (length2(d) < 1e-12f) return;
  d = normalize(d);
  float yaw = clampf(std::atan2(d.x, d.z), -1.4f, 1.4f);
  float pitch = clampf(std::asin(clampf(d.y, -1.0f, 1.0f)), -0.8f, 0.9f);
  Quat full = yaw_quat(yaw) * pitch_quat(-pitch);
  Quat nk = partial(full, 0.4f);
  weight = saturate(weight);
  pose.rot[(size_t)m.neck] = normalize(slerp(pose.rot[(size_t)m.neck], nk, weight));
  pose.rot[(size_t)m.head] = normalize(slerp(pose.rot[(size_t)m.head], conjugate(nk) * full, weight));
}

// Sitting on a seat `seat_height` above the ground at `pos` (the ground point under the hips),
// facing `heading`: thighs forward, feet flat on the ground, hands resting on the thighs.
inline Pose sit(const Mannequin& m, Vec3 pos = Vec3(0), float heading = 0, float seat_height = 0.45f) {
  Pose p(m.skel);
  float H = m.height;
  p.root.t = pos;
  p.root.r = yaw_quat(heading);
  float hip_y = seat_height + 0.043f * H;  // the thigh rests on the seat
  p.pos[(size_t)m.hips] = Vec3(0, hip_y - m.hip_height(), 0);
  p.rot[(size_t)m.hips] = pitch_quat(-0.10f);
  p.rot[(size_t)m.spine] = pitch_quat(0.05f);
  p.rot[(size_t)m.chest] = pitch_quat(0.03f);
  Vec3 fwd = heading_dir(heading), left = cross(Vec3(0, 1, 0), fwd);
  for (int side = 0; side < 2; ++side) {
    float sg = side_sign(side);
    Vec3 ankle = pos + left * (sg * (m.hip_half + 0.01f * H)) + fwd * (m.thigh_len + 0.03f * H) + Vec3(0, m.ankle_h, 0);
    place_foot(m, p, side, ankle, yaw_quat(heading + sg * 0.08f), fwd + Vec3(0, 0.6f, 0));
    Vec3 knee, tp;
    Quat kq, tq;
    joint_frame(m.skel, p, m.shin[side], knee, kq);
    joint_frame(m.skel, p, m.thigh[side], tp, tq);
    Vec3 rest_on = lerp(tp, knee, 0.72f) + Vec3(0, 0.05f * H, 0) + left * (sg * 0.01f * H);
    reach(m, p, side, rest_on);
  }
  return p;
}

// ---------------------------------------------------------------------------------------------
// Walking and running
// ---------------------------------------------------------------------------------------------
// The numbers that shape a gait. Build one with walk_gait or run_gait, then adjust.
struct Gait {
  float step = 0.75f;          // metres from one footfall to the next (the other foot's). A cycle covers two.
  float duty = 0.60f;          // share of the cycle each foot spends on the ground: above 0.5 walks, below runs
  float lead = 0.29f;          // share of the stance travel that happens before the hips pass over the foot
  float half_width = 0.08f;    // each foot's sideways distance from the path
  float toe_out = 0.10f;       // feet turned out, radians
  float foot_lift = 0.035f;    // extra ankle height in mid swing
  float strike_pitch = 0.30f;  // toes-up angle at heel strike
  float toe_off_pitch = 0.95f; // heel-up angle at toe-off
  float hip_high = 0.92f;      // hip joint height at the top and bottom of its bob
  float hip_low = 0.87f;
  float sway = 0.02f;          // sideways shift of the hips toward the standing leg
  float pelvis_yaw = 0.09f;    // hips turn with the leading leg
  float pelvis_list = 0.05f;   // hips drop on the swinging side
  float chest_yaw = 0.10f;     // shoulders turn against the hips
  float lean = 0.03f;          // forward lean of the trunk
  float arm_swing = 0.38f;     // shoulder swing either way
  float arm_out = 0.11f;       // arms held clear of the body
  float elbow = 0.22f;         // elbow bend held throughout
  float elbow_swing = 0.30f;   // extra bend as the arm comes forward
  bool run = false;            // true puts the lowest point of the bob at mid stance in place of double support
  float stride() const { return 2 * step; }
  float stance_travel() const { return 2 * step * duty; }  // how far the body moves while one foot is down
  float lead_distance() const { return lead * stance_travel(); }
};

// A walking gait for this body at this speed (m/s). Step length follows the roughly constant ratio
// of step length to cadence seen in adults, scaled by height: 0.78 m at 1.4 m/s for 1.75 m.
inline Gait walk_gait(const Mannequin& m, float speed) {
  Gait g;
  float H = m.height, L = m.leg_length();
  speed = std::max(speed, 0.05f);
  g.step = clampf(std::sqrt(0.247f * H * speed), 0.10f * H, 0.50f * H);
  g.duty = clampf(0.66f - 0.04f * speed * std::sqrt(1.75f / H), 0.54f, 0.68f);
  float size = g.step / (0.44f * H);  // 1 at an ordinary stride
  g.half_width = 0.045f * H;
  g.foot_lift = 0.02f * H;
  g.hip_high = m.ankle_h + 0.990f * L;
  float reach = 0.992f * L, ahead = g.lead_distance();
  g.hip_low = std::min(g.hip_high - 0.004f * H, m.ankle_h + safe_sqrt(reach * reach - ahead * ahead) - 0.007f * H);
  g.sway = 0.011f * H;
  g.pelvis_yaw = 0.09f * size;
  g.pelvis_list = 0.05f * std::min(size, 1.2f);
  g.chest_yaw = 0.10f * size;
  g.lean = 0.02f + 0.015f * speed;
  g.arm_swing = 0.40f * size;
  g.toe_off_pitch = 0.6f + 0.35f * std::min(size, 1.0f);
  g.strike_pitch = 0.30f * std::min(size, 1.0f);
  return g;
}
// A running gait: short ground contact, a flight phase, forward lean, bent arms.
inline Gait run_gait(const Mannequin& m, float speed) {
  Gait g;
  float H = m.height, L = m.leg_length();
  speed = std::max(speed, 1.0f);
  g.run = true;
  g.step = clampf((0.125f + 0.166f * speed * std::sqrt(1.75f / H)) * H, 0.35f * H, 1.35f * H);
  g.duty = clampf(0.44f - 0.025f * speed, 0.24f, 0.40f);
  g.lead = 0.36f;
  g.half_width = 0.025f * H;
  g.toe_out = 0.05f;
  g.foot_lift = 0.11f * H;
  g.strike_pitch = 0.12f;
  g.toe_off_pitch = 1.05f;
  g.hip_low = m.ankle_h + 0.87f * L;
  g.hip_high = m.ankle_h + 0.95f * L;
  g.sway = 0.006f * H;
  g.pelvis_yaw = 0.14f;
  g.pelvis_list = 0.06f;
  g.chest_yaw = 0.16f;
  g.lean = clampf(0.10f + 0.02f * speed, 0.1f, 0.28f);
  g.arm_swing = 0.65f;
  g.arm_out = 0.14f;
  g.elbow = 1.35f;
  g.elbow_swing = 0.25f;
  return g;
}

// Where one foot is: its ankle, its rotation, and which edge of the sole is pinned to the ground.
struct FootPose {
  Vec3 ankle;
  Quat rot;
  float yaw = 0, pitch = 0;  // pitch above zero lifts the toes, below zero lifts the heel
  float ground = 0;          // height of the ground under it
  bool stance = false;       // on the ground
  bool heel_down = false;    // the heel edge of the sole is fixed in the world
  bool toe_down = false;     // the toe edge of the sole is fixed in the world
  int step = 0;              // number of the footfall it stands on or has just left
};

namespace detail {
// Footfall n: where the ankle sits while that foot is flat on the ground, and the way the foot points.
// Even footfalls are the left foot's. Footfalls depend only on n, which is what keeps feet planted.
struct Footfall { Vec3 flat; float yaw = 0; };
inline Footfall footfall(const Mannequin& m, const Path& path, const Gait& g, int n) {
  double at = n * (double)g.step + g.lead_distance();
  Vec3 fwd = flat_dir(path.tangent(at));
  float sg = (n & 1) == 0 ? 1.0f : -1.0f;
  Footfall f;
  f.flat = path.pos(at) + cross(Vec3(0, 1, 0), fwd) * (sg * g.half_width) + Vec3(0, m.ankle_h, 0);
  f.yaw = heading_of(fwd) + sg * g.toe_out;
  return f;
}
// The foot of a footfall pitched about its heel edge or its toe edge. The chosen edge stays where
// it is when the foot is flat.
inline FootPose pivot(const Mannequin& m, const Footfall& f, float pitch, bool about_toe) {
  Quat yq = yaw_quat(f.yaw);
  Vec3 edge = about_toe ? Vec3(0, -m.ankle_h, m.toe_fwd) : Vec3(0, -m.ankle_h, -m.heel_back);
  FootPose fp;
  fp.yaw = f.yaw;
  fp.pitch = pitch;
  fp.rot = yq * pitch_quat(-pitch);
  fp.ankle = f.flat + rotate(yq, edge) - rotate(fp.rot, edge);
  fp.ground = f.flat.y - m.ankle_h;
  fp.stance = true;
  return fp;
}
// Which footfall a foot is on (or has last left) when the body has travelled d, and how far the
// body has come since that foot touched down.
inline int current_step(const Gait& g, int side, double d, double& since) {
  int n = side + 2 * (int)std::floor((d / g.step - side) / 2.0);
  since = d - n * (double)g.step;
  return n;
}
// Foot pitch through stance from timing alone: down from the heel strike, flat, then the heel
// peeling up toward toe-off.
inline float stance_pitch(const Gait& g, float since) {
  float st = g.stance_travel();
  float strike = std::min(0.14f * g.step, 0.3f * st);
  if (since < strike) return g.strike_pitch * (1.0f - ease::smooth(since / strike));
  float peel = 0.5f * st;
  if (since > peel) return -g.toe_off_pitch * std::pow(ease::smooth((since - peel) / (st - peel)), 1.4f);
  return 0;
}
// A foot in stance on footfall n. Given the hip joint, the heel rises as far as the leg needs to
// reach it once the hips have moved on past the foot, which is what a real heel does.
inline FootPose stance(const Mannequin& m, const Path& path, const Gait& g, int n, float since, const Vec3* hip) {
  Footfall f = footfall(m, path, g, n);
  float p = stance_pitch(g, since);
  FootPose fp;
  if (p > 0) {
    fp = pivot(m, f, p, false);
    fp.heel_down = true;
  } else {
    fp = pivot(m, f, p, true);
    fp.toe_down = true;
    fp.heel_down = p == 0;
    float reach = 0.995f * m.leg_length();
    if (hip && distance(*hip, fp.ankle) > reach && dot(*hip - fp.ankle, heading_dir(f.yaw)) > 0) {
      float lo = -p, hi = 1.35f;
      if (distance(*hip, pivot(m, f, -hi, true).ankle) <= reach) {
        for (int it = 0; it < 22; ++it) {
          float mid = 0.5f * (lo + hi);
          if (distance(*hip, pivot(m, f, -mid, true).ankle) > reach) lo = mid;
          else hi = mid;
        }
      }
      fp = pivot(m, f, -hi, true);
      fp.toe_down = true;
    }
  }
  fp.step = n;
  return fp;
}

// The hips at body distance d: placement on the path, bob, sway, turn and list.
struct Hips {
  Vec3 ground;       // the path point under the figure
  float heading = 0;
  Vec3 local_pos;    // hip joint centre in the figure's frame
  Quat local_rot;
  Vec3 joint[2];     // the two hip joints in the world
};
inline Hips hips_at(const Mannequin& m, const Path& path, const Gait& g, double d) {
  double phase = d / g.stride();
  float ph = (float)(phase - std::floor(phase));
  float c = std::cos(TAU * ph), s = std::sin(TAU * ph);
  Hips h;
  h.ground = path.pos(d);
  h.heading = heading_of(flat_dir(path.tangent(d)));
  Quat hq = yaw_quat(h.heading);
  // The left foot lands at phase 0, so the left hip is forward then (a negative turn about +Y).
  h.local_rot = yaw_quat(-g.pelvis_yaw * c) * roll_quat(g.pelvis_list * s) * pitch_quat(0.4f * g.lean);
  float low_at = g.run ? 0.5f * g.duty : 0.5f * (g.duty - 0.5f);
  float y = 0.5f * (g.hip_high + g.hip_low) - 0.5f * (g.hip_high - g.hip_low) * std::cos(2 * TAU * (ph - low_at));
  h.local_pos = Vec3(g.sway * s, y, 0);
  for (int side = 0; side < 2; ++side)
    h.joint[side] = h.ground + rotate(hq, h.local_pos + rotate(h.local_rot, Vec3(side_sign(side) * m.hip_half, 0, 0)));
  // Safety net: a leg that has just landed cannot lift its heel to gain reach, so if the hips are
  // too high for it they come down. A sensible gait never triggers this.
  float drop = 0, reach = 0.997f * m.leg_length();
  for (int side = 0; side < 2; ++side) {
    double since;
    int n = current_step(g, side, d, since);
    if (since > g.stance_travel()) continue;
    FootPose fp = stance(m, path, g, n, (float)since, nullptr);
    Vec3 v = h.joint[side] - fp.ankle;
    if (dot(v, heading_dir(fp.yaw)) > 0 || length(v) <= reach) continue;
    float horiz2 = v.x * v.x + v.z * v.z;
    drop = std::max(drop, v.y - safe_sqrt(reach * reach - horiz2));
  }
  if (drop > 0) {
    h.local_pos.y -= drop;
    h.joint[0].y -= drop;
    h.joint[1].y -= drop;
  }
  return h;
}
}  // namespace detail

// One foot at body distance d along the path: planted through stance, carried through swing from
// the pose it left the ground in to the pose it will land in.
inline FootPose foot_pose(const Mannequin& m, const Path& path, const Gait& g, int side, double d) {
  double since;
  int n = detail::current_step(g, side, d, since);
  float st = g.stance_travel();
  if (since <= st) {
    detail::Hips h = detail::hips_at(m, path, g, d);
    return detail::stance(m, path, g, n, (float)since, &h.joint[side]);
  }
  detail::Hips h = detail::hips_at(m, path, g, n * (double)g.step + st);
  FootPose a = detail::stance(m, path, g, n, st, &h.joint[side]);
  FootPose b = detail::stance(m, path, g, n + 2, 0.0f, nullptr);
  float u = saturate((float)((since - st) / std::max(1e-6f, g.stride() - st)));
  float w = ease::smooth(u);
  FootPose f;
  f.step = n;
  f.yaw = a.yaw + wrap_pi(b.yaw - a.yaw) * w;
  f.pitch = lerp(a.pitch, b.pitch, ease::smooth(u / 0.8f));
  f.rot = yaw_quat(f.yaw) * pitch_quat(-f.pitch);
  f.ground = lerp(a.ground, b.ground, w);
  f.ankle = lerp(a.ankle, b.ankle, w);
  f.ankle.y += g.foot_lift * std::sin(PI * u);
  // Keep every corner of the sole above the ground while the foot levels out.
  float sp = std::sin(f.pitch);
  f.ankle.y = std::max(f.ankle.y, f.ground + m.ankle_h * std::cos(f.pitch) + std::max(-m.toe_fwd * sp, m.heel_back * sp));
  return f;
}

// The whole body after travelling `distance` metres along the path in this gait. Phase is
// distance / stride, so the stride always matches the ground covered and planted feet stay put.
// The left foot lands at whole phases, the right at halves.
inline Pose locomote(const Mannequin& m, const Path& path, double distance, const Gait& g) {
  Pose p(m.skel);
  detail::Hips h = detail::hips_at(m, path, g, distance);
  double phase = distance / g.stride();
  float ph = (float)(phase - std::floor(phase));
  float c = std::cos(TAU * ph), s = std::sin(TAU * ph);
  p.root.t = h.ground;
  p.root.r = yaw_quat(h.heading);
  p.pos[(size_t)m.hips] = h.local_pos - m.skel.joints[(size_t)m.hips].pos;
  p.rot[(size_t)m.hips] = h.local_rot;
  // Shoulders turn against the hips and stay nearly level; the head keeps looking down the path.
  Quat chest_q = yaw_quat(g.chest_yaw * c) * roll_quat(-0.4f * g.pelvis_list * s) * pitch_quat(g.lean);
  Quat rel = conjugate(h.local_rot) * chest_q;
  p.rot[(size_t)m.spine] = partial(rel, 0.5f);
  p.rot[(size_t)m.chest] = normalize(conjugate(p.rot[(size_t)m.spine]) * rel);
  Quat rel_head = conjugate(chest_q) * pitch_quat(0.3f * g.lean);
  p.rot[(size_t)m.neck] = partial(rel_head, 0.5f);
  p.rot[(size_t)m.head] = normalize(conjugate(p.rot[(size_t)m.neck]) * rel_head);
  for (int side = 0; side < 2; ++side) {
    float sg = side_sign(side);
    // An arm swings forward with the opposite leg. A positive turn about +X takes a hanging arm back.
    float back = sg * c;
    p.rot[(size_t)m.upper_arm[side]] = roll_quat(sg * g.arm_out) * pitch_quat(g.arm_swing * (back - 0.12f) - (g.run ? 0.15f : 0.0f));
    p.rot[(size_t)m.forearm[side]] = pitch_quat(-(g.elbow + g.elbow_swing * 0.5f * (1.0f - back)));
    FootPose f = foot_pose(m, path, g, side, distance);
    Vec3 pole = heading_dir(h.heading) * 0.6f + heading_dir(f.yaw) * 0.4f;
    place_foot(m, p, side, f.ankle, f.rot, pole);
  }
  return p;
}

// Walk cycle driven by a phase: 0 is left heel strike, 0.5 right heel strike, 1 the next left. The
// figure advances phase * stride along +Z from `start`, so the feet stay planted. To show a cycle
// on the spot, set pose.root.t afterwards: the whole pose hangs off the root.
inline Pose walk_cycle(const Mannequin& m, double phase, const Gait& g, Vec3 start = Vec3(0), float heading = 0) {
  return locomote(m, Path::line(start, start + heading_dir(heading)), phase * g.stride(), g);
}
inline Pose walk_cycle(const Mannequin& m, double phase, float speed = 1.4f) { return walk_cycle(m, phase, walk_gait(m, speed)); }
inline Pose run_cycle(const Mannequin& m, double phase, float speed = 3.5f) { return walk_cycle(m, phase, run_gait(m, speed)); }

// Walking along a path at a steady speed: position, heading and phase all come from speed * t.
inline Pose walk_along(const Mannequin& m, const Path& path, float speed, double t) {
  return locomote(m, path, (double)speed * t, walk_gait(m, std::fabs(speed)));
}
inline Pose run_along(const Mannequin& m, const Path& path, float speed, double t) {
  return locomote(m, path, (double)speed * t, run_gait(m, std::fabs(speed)));
}

// ---------------------------------------------------------------------------------------------
// Vehicles
// ---------------------------------------------------------------------------------------------
struct VehicleSpec {
  float length = 4.4f, width = 1.8f, height = 1.45f;
  float wheelbase = 2.7f, track = 1.55f;
  float wheel_radius = 0.33f, wheel_width = 0.24f;
  float clearance = 0.20f;     // ground to the underside of the body
  float roll_per_g = 0.10f;    // body roll in radians per g of sideways acceleration (stylised: a road car is nearer 0.07)
  float pitch_per_g = 0.06f;   // dive under braking and squat under power, radians per g
  float max_lean = 0.14f;      // cap on roll and pitch
  float max_steer = 0.62f;     // cap on the front wheels' steering angle
};

// Everything about a vehicle at one instant.
struct VehicleState {
  Vec3 pos;                  // on the ground midway between the axles
  Vec3 forward{0, 0, 1};
  float heading = 0;
  float distance = 0;        // metres travelled along the path
  float speed = 0, accel = 0;        // along the path, m/s and m/s^2
  float curvature = 0;       // 1/m, positive turning left
  float lateral_accel = 0;   // speed^2 * curvature, positive toward the left
  float steer[2] = {0, 0};   // front left, front right steering angles, positive to the left
  float spin = 0;            // wheel rotation in radians: distance / wheel radius
  float roll = 0, pitch = 0; // body roll (positive leans right) and pitch (positive nose down)
  Mat4 chassis = Mat4::identity();  // ground frame at pos: +Z forward, +X left, +Y up
  Mat4 body = Mat4::identity();     // chassis with roll and pitch
  Mat4 wheel[4];                    // front left, front right, rear left, rear right
};

// A car-like vehicle: a body, a cabin and four wheels as separate objects named "<name>.body",
// "<name>.cabin", "<name>.wheel.FL", ".FR", ".RL", ".RR".
struct Vehicle {
  VehicleSpec spec;
  std::string name;
  int body_obj = -1, cabin_obj = -1, wheel_obj[4] = {-1, -1, -1, -1};

  Vehicle() = default;
  explicit Vehicle(const VehicleSpec& s) : spec(s) {}

  void add_to(Scene& scene, const std::string& vehicle_name, Vec3 color, Vec3 wheel_color = key::tyre(), Vec3 cabin_color = key::glass()) {
    name = vehicle_name;
    const VehicleSpec& v = spec;
    int paint = scene.add_material(name + ".paint", Material::plastic(srgb_decode(color), 0.35f));
    int glass = scene.add_material(name + ".glass", Material::plastic(srgb_decode(cabin_color), 0.15f));
    int rubber = scene.add_material(name + ".tyre", Material::diffuse(srgb_decode(wheel_color)));
    // The body is a narrow hull between the wheels with a full-width deck above them, so the whole
    // of each wheel shows from the side and its spin and steering can be read.
    float arch = 2 * v.wheel_radius + 0.04f;                                     // underside of the deck
    float deck = std::max(arch + 0.12f, v.clearance + 0.5f * (v.height - v.clearance));  // top of the deck
    float hull_half = std::max(0.2f, 0.5f * (v.track - v.wheel_width) - 0.05f);
    Mesh lower = shape::box(hull_half, 0.5f * (arch - v.clearance) + 0.01f, 0.5f * v.length);
    lower.transform(Mat4::translate(Vec3(0, 0.5f * (arch + v.clearance) + 0.01f, 0)));
    lower.append(shape::box(0.5f * v.width, 0.5f * (deck - arch), 0.5f * v.length), Mat4::translate(Vec3(0, 0.5f * (deck + arch), 0)));
    body_obj = scene.add(name + ".body", scene.add_mesh(std::move(lower)), paint);
    // The cabin sits behind the middle, leaving a long bonnet: that is what tells front from back in a guide.
    Mesh cab = shape::box(0.44f * v.width, 0.5f * (v.height - deck), 0.23f * v.length);
    cab.transform(Mat4::translate(Vec3(0, 0.5f * (v.height + deck), -0.09f * v.length)));
    cabin_obj = scene.add(name + ".cabin", scene.add_mesh(std::move(cab)), glass);
    // A wheel is a cylinder about its axle (X) with a bar across each face, so its spin can be seen.
    Mesh wheel = shape::cylinder(v.wheel_radius, v.wheel_width, 28);
    wheel.transform(Mat4::rotate_z(PI / 2));
    wheel.append(shape::box(0.5f * v.wheel_width + 0.012f, 0.72f * v.wheel_radius, 0.16f * v.wheel_radius));
    int wm = scene.add_mesh(std::move(wheel));
    const char* tag[4] = {".wheel.FL", ".wheel.FR", ".wheel.RL", ".wheel.RR"};
    for (int i = 0; i < 4; ++i) wheel_obj[i] = scene.add(name + tag[i], wm, rubber);
    scene.objects[(size_t)body_obj].guide_color = color;
    scene.objects[(size_t)cabin_obj].guide_color = cabin_color;
    for (int i = 0; i < 4; ++i) scene.objects[(size_t)wheel_obj[i]].guide_color = wheel_color;
    apply(scene, state_at(Path::line(Vec3(0), Vec3(0, 0, 1)), 0.0));
  }

  // The vehicle `distance` metres along the path, moving at `speed` with acceleration `accel`.
  // The axles sit on the path, so the body cuts corners as a real one does. Steering follows the
  // path's curvature (Ackermann: the inner wheel turns more), the wheels turn by distance / radius,
  // and the body rolls away from the turn and pitches against the acceleration.
  VehicleState state_at(const Path& path, double distance, float speed = 0, float accel = 0) const {
    const VehicleSpec& v = spec;
    VehicleState s;
    double half = 0.5 * v.wheelbase;
    Vec3 rear = path.pos(distance - half), front = path.pos(distance + half);
    s.forward = normalize(front - rear);
    if (length2(s.forward) == 0) s.forward = path.tangent(distance);
    s.pos = (rear + front) * 0.5f;
    s.heading = heading_of(s.forward);
    s.distance = (float)distance;
    s.speed = speed;
    s.accel = accel;
    s.curvature = path.curvature(distance, v.wheelbase);
    s.lateral_accel = speed * speed * s.curvature;
    s.spin = (float)(distance / v.wheel_radius);
    for (int i = 0; i < 2; ++i) {
      float x = (i == 0 ? 0.5f : -0.5f) * v.track;
      float inner = std::max(0.25f, 1.0f - s.curvature * x);
      s.steer[i] = clampf(std::atan(v.wheelbase * s.curvature / inner), -v.max_steer, v.max_steer);
    }
    const float g = 9.81f;
    s.roll = clampf(v.roll_per_g * s.lateral_accel / g, -v.max_lean, v.max_lean);
    s.pitch = clampf(-v.pitch_per_g * accel / g, -v.max_lean, v.max_lean);
    Vec3 left = normalize(cross(Vec3(0, 1, 0), s.forward));
    if (length2(left) == 0) left = Vec3(1, 0, 0);
    s.chassis = Mat4::frame(left, cross(s.forward, left), s.forward, s.pos);
    // The body turns about a point at axle height; the wheels stay on the ground.
    Mat4 up = Mat4::translate(Vec3(0, v.wheel_radius, 0)), down = Mat4::translate(Vec3(0, -v.wheel_radius, 0));
    s.body = s.chassis * up * Mat4::rotate_z(s.roll) * Mat4::rotate_x(s.pitch) * down;
    double turn = std::fmod(distance / v.wheel_radius, (double)TAU);  // wrapped before it loses precision
    for (int i = 0; i < 4; ++i) {
      bool is_front = i < 2;
      Vec3 at((i % 2 == 0 ? 0.5f : -0.5f) * v.track, v.wheel_radius, (is_front ? 0.5f : -0.5f) * v.wheelbase);
      s.wheel[i] = s.chassis * Mat4::translate(at) * Mat4::rotate_y(is_front ? s.steer[i] : 0.0f) * Mat4::rotate_x((float)turn);
    }
    return s;
  }

  // The vehicle at time t when `distance_at(time)` says how far it has gone. Speed and acceleration
  // are finite differences of that function over `window` seconds, so nothing is stored.
  template <class F> VehicleState state(const Path& path, F&& distance_at, double t, double window = 0.1) const {
    double d0 = distance_at(t - window), d1 = distance_at(t), d2 = distance_at(t + window);
    return state_at(path, d1, (float)((d2 - d0) / (2 * window)), (float)((d2 - 2 * d1 + d0) / (window * window)));
  }

  void apply(Scene& scene, const VehicleState& s) const {
    auto set = [&](int obj, const Mat4& m) {
      if (obj < 0 || (size_t)obj >= scene.objects.size()) return;
      scene.objects[(size_t)obj].xf = m;
      scene.objects[(size_t)obj].xf_end = m;
    };
    set(body_obj, s.body);
    set(cabin_obj, s.body);
    for (int i = 0; i < 4; ++i) set(wheel_obj[i], s.wheel[i]);
  }
};

// A vehicle driven along a path at a steady speed.
inline VehicleState drive(const Vehicle& v, const Path& path, float speed, double t) { return v.state_at(path, (double)speed * t, speed, 0); }

// ---------------------------------------------------------------------------------------------
// BVH motion capture (the Biovision text format)
// ---------------------------------------------------------------------------------------------
// A skeleton and its recorded motion. End sites become joints named "<parent>.end". Offsets and
// positions are multiplied by `scale` when read (0.01 for a file in centimetres). A joint with
// position channels takes its position from them in place of its offset. Rotations compose in the
// order the channels are listed, as the format says.
struct Bvh {
  struct Channels {
    int first = 0, count = 0;
    unsigned char kind[6] = {0, 0, 0, 0, 0, 0};  // 0..2: X, Y, Z position; 3..5: X, Y, Z rotation
  };
  Skeleton skel;
  std::vector<Channels> chans;  // one per joint
  int channels = 0, frames = 0;
  double frame_time = 1.0 / 30.0;
  float scale = 1;
  std::vector<float> data;      // frames * channels values, as written in the file
  std::string error;

  double duration() const { return frames > 1 ? (frames - 1) * frame_time : 0.0; }

  bool parse(const std::string& text, float unit_scale = 1) {
    *this = Bvh();
    scale = unit_scale;
    std::vector<std::string> tok;
    for (size_t i = 0; i < text.size();) {
      while (i < text.size() && std::isspace((unsigned char)text[i])) ++i;
      size_t b = i;
      while (i < text.size() && !std::isspace((unsigned char)text[i])) ++i;
      if (i > b) tok.push_back(text.substr(b, i - b));
    }
    size_t k = 0;
    auto fail = [&](const std::string& why) { error = why; return false; };
    auto number = [&](double& v) {
      if (k >= tok.size()) return false;
      char* e = nullptr;
      v = std::strtod(tok[k].c_str(), &e);
      if (e == tok[k].c_str()) return false;
      ++k;
      return true;
    };
    if (k >= tok.size() || tok[k] != "HIERARCHY") return fail("bvh: missing HIERARCHY");
    ++k;
    std::vector<int> stack;
    int open = -1;  // a joint whose "{" has not been read yet
    bool motion = false;
    while (k < tok.size()) {
      const std::string t = tok[k++];
      if (t == "ROOT" || t == "JOINT" || t == "End") {
        if (k >= tok.size()) return fail("bvh: joint without a name");
        std::string nm = tok[k++];
        int parent = stack.empty() ? -1 : stack.back();
        if (t == "End") nm = (parent >= 0 ? skel.joints[(size_t)parent].name : std::string("root")) + ".end";
        open = skel.add(nm, parent, Vec3(0));
        chans.push_back(Channels());
      } else if (t == "{") {
        if (open < 0) return fail("bvh: unexpected {");
        stack.push_back(open);
        open = -1;
      } else if (t == "}") {
        if (stack.empty()) return fail("bvh: unexpected }");
        stack.pop_back();
      } else if (t == "OFFSET") {
        double x, y, z;
        if (stack.empty() || !number(x) || !number(y) || !number(z)) return fail("bvh: bad OFFSET");
        skel.joints[(size_t)stack.back()].pos = Vec3((float)x, (float)y, (float)z) * scale;
      } else if (t == "CHANNELS") {
        double n;
        if (stack.empty() || !number(n) || n < 0 || n > 6) return fail("bvh: bad CHANNELS");
        Channels& c = chans[(size_t)stack.back()];
        c.first = channels;
        c.count = (int)n;
        for (int i = 0; i < c.count; ++i) {
          if (k >= tok.size()) return fail("bvh: CHANNELS cut short");
          const std::string& cn = tok[k++];
          int axis = cn.empty() ? -1 : std::toupper((unsigned char)cn[0]) - 'X';
          bool is_pos = cn.find("position") != std::string::npos, is_rot = cn.find("rotation") != std::string::npos;
          if (axis < 0 || axis > 2 || is_pos == is_rot) return fail("bvh: unknown channel " + cn);
          c.kind[i] = (unsigned char)(axis + (is_rot ? 3 : 0));
        }
        channels += c.count;
      } else if (t == "MOTION") {
        motion = true;
        break;
      } else {
        return fail("bvh: unexpected '" + t + "' in the hierarchy");
      }
    }
    if (!motion || !stack.empty() || skel.size() == 0) return fail("bvh: the hierarchy is incomplete");
    double v = 0;
    if (k >= tok.size() || tok[k] != "Frames:") return fail("bvh: missing Frames:");
    ++k;
    if (!number(v) || v < 0) return fail("bvh: bad frame count");
    frames = (int)v;
    if (k + 1 >= tok.size() || tok[k] != "Frame" || tok[k + 1] != "Time:") return fail("bvh: missing Frame Time:");
    k += 2;
    if (!number(v) || v <= 0) return fail("bvh: bad frame time");
    frame_time = v;
    data.reserve((size_t)frames * (size_t)channels);
    while (data.size() < (size_t)frames * (size_t)channels && number(v)) data.push_back((float)v);
    if (data.size() != (size_t)frames * (size_t)channels) return fail("bvh: the motion data is cut short");
    return true;
  }
  static bool load(const std::string& path, Bvh& out, float unit_scale = 1) {
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) {
      out = Bvh();
      out.error = "bvh: cannot open " + path;
      return false;
    }
    std::string text;
    char buf[65536];
    size_t n;
    while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) text.append(buf, n);
    std::fclose(f);
    return out.parse(text, unit_scale);
  }

  // The pose stored in one frame. The file's root motion is in the root joint's `pos`; the pose's
  // own root transform is left alone so the figure can be placed anywhere.
  Pose frame(int f) const {
    Pose p(skel);
    if (frames <= 0) return p;
    f = clampi(f, 0, frames - 1);
    const Vec3 axis[3] = {Vec3(1, 0, 0), Vec3(0, 1, 0), Vec3(0, 0, 1)};
    for (size_t j = 0; j < chans.size(); ++j) {
      const Channels& c = chans[j];
      Vec3 at(0);
      bool moved = false;
      Quat q;
      for (int i = 0; i < c.count; ++i) {
        float v = data[(size_t)f * (size_t)channels + (size_t)(c.first + i)];
        if (c.kind[i] < 3) { at[c.kind[i]] = v * scale; moved = true; }
        else q = q * Quat::axis_angle(axis[c.kind[i] - 3], radians(v));
      }
      p.rot[j] = normalize(q);
      if (moved) p.pos[j] = at - skel.joints[j].pos;
    }
    return p;
  }
  // The pose at any time, blended between the two nearest frames. With loop the motion repeats.
  Pose sample(double t, bool loop = false) const {
    if (frames <= 1) return frame(0);
    double f = t / frame_time;
    if (loop) {
      f = std::fmod(f, (double)frames);
      if (f < 0) f += frames;
    }
    f = std::min(std::max(f, 0.0), loop ? (double)frames : (double)(frames - 1));
    int i0 = std::min((int)f, frames - 1), i1 = loop ? (i0 + 1) % frames : std::min(i0 + 1, frames - 1);
    return blend(frame(i0), frame(i1), (float)(f - i0));
  }
};

// Which BVH joints play which part. -1 where nothing matched.
struct BvhMap {
  int hips = -1, chest = -1, neck = -1, head = -1;
  int arm[2] = {-1, -1}, forearm[2] = {-1, -1}, hand[2] = {-1, -1};
  int thigh[2] = {-1, -1}, shin[2] = {-1, -1}, foot[2] = {-1, -1}, toe[2] = {-1, -1};
  // Enough to drive a mannequin: hips and both legs and arms down to hands and feet.
  bool usable() const {
    bool ok = hips >= 0;
    for (int s = 0; s < 2; ++s) ok = ok && arm[s] >= 0 && forearm[s] >= 0 && hand[s] >= 0 && thigh[s] >= 0 && shin[s] >= 0 && foot[s] >= 0;
    return ok;
  }
};

// Best-effort matching of joint names against the spellings in common use (Mixamo and MotionBuilder,
// the CMU database, Poser and DAZ, Blender, 3ds Max Biped). Case, punctuation and namespace prefixes
// are ignored.
inline BvhMap map_bvh(const Skeleton& s) {
  std::vector<std::string> plain((size_t)s.size());
  for (int j = 0; j < s.size(); ++j) {
    std::string nm = s.joints[(size_t)j].name;
    size_t colon = nm.find_last_of(":|");
    if (colon != std::string::npos) nm = nm.substr(colon + 1);
    std::string out;
    for (char ch : nm)
      if (std::isalnum((unsigned char)ch)) out += (char)std::tolower((unsigned char)ch);
    for (const char* prefix : {"mixamorig", "bip01", "bip001", "character1", "skeleton"})
      if (out.size() > std::strlen(prefix) && out.compare(0, std::strlen(prefix), prefix) == 0) out = out.substr(std::strlen(prefix));
    plain[(size_t)j] = out;
  }
  auto find = [&](std::initializer_list<const char*> names) {
    for (const char* nm : names)
      for (int j = 0; j < s.size(); ++j)
        if (plain[(size_t)j] == nm) return j;
    return -1;
  };
  // Tries each base name with the side written as a word or a letter, before or after it.
  auto sided = [&](int side, std::initializer_list<const char*> bases) {
    const char* word = side == Left ? "left" : "right";
    const char* letter = side == Left ? "l" : "r";
    for (const char* b : bases) {
      std::string base(b);
      for (const std::string& cand : {word + base, letter + base, base + word, base + letter})
        for (int j = 0; j < s.size(); ++j)
          if (plain[(size_t)j] == cand) return j;
    }
    return -1;
  };
  BvhMap m;
  m.hips = find({"hips", "hip", "pelvis", "root"});
  m.chest = find({"chest", "upperchest", "spine2", "thorax", "spine3", "spine1", "spine", "abdomen", "lowerback"});
  m.neck = find({"neck", "neck1", "lowerneck", "upperneck"});
  m.head = find({"head"});
  for (int side = 0; side < 2; ++side) {
    m.arm[side] = sided(side, {"arm", "upperarm", "humerus", "shldr", "uparm", "shoulder"});
    m.forearm[side] = sided(side, {"forearm", "lowerarm", "radius", "elbow"});
    m.hand[side] = sided(side, {"hand", "wrist"});
    m.thigh[side] = sided(side, {"upleg", "upperleg", "thigh", "femur", "hip"});
    m.shin[side] = sided(side, {"leg", "lowerleg", "shin", "tibia", "calf", "knee"});
    m.foot[side] = sided(side, {"foot", "ankle"});
    m.toe[side] = sided(side, {"toebase", "toe", "toes", "ball"});
  }
  return m;
}

// Puts a motion-capture pose onto a mannequin. Limbs copy the directions of the source bones, the
// hips and chest are squared up from the hip and shoulder joints, and the hips' position is scaled
// by the ratio of standing hip heights, so the two skeletons need not share proportions or a rest
// pose. The capture's ground is taken to be y = 0. Its travel is kept in the hips; place the result
// with pose.root. Feet are not re-planted, so expect a little sliding when proportions differ.
// Returns the rest pose when the map is not usable.
inline Pose retarget(const Bvh& bvh, const Pose& src, const Mannequin& m, const BvhMap& map) {
  Pose out(m.skel);
  if (!map.usable()) return out;
  World w = fk(bvh.skel, src), rest = fk(bvh.skel, Pose(bvh.skel));
  auto P = [&](int j) { return w.p[(size_t)j]; };
  float lowest = INF;
  for (const Vec3& v : rest.p) lowest = std::min(lowest, v.y);
  float src_hip = rest.p[(size_t)map.hips].y - lowest;
  float k = src_hip > 1e-6f ? m.hip_height() / src_hip : 1.0f;
  int top = map.neck >= 0 ? map.neck : map.head;
  int mid = map.chest >= 0 ? map.chest : map.hips;
  // Hips: left from the hip joints, up toward the chest.
  Vec3 hx = normalize(P(map.thigh[Left]) - P(map.thigh[Right]));
  Vec3 hup = mid != map.hips ? P(mid) - P(map.hips) : (top >= 0 ? P(top) - P(map.hips) : Vec3(0, 1, 0));
  Vec3 hz = normalize(cross(hx, perpendicular(hup, hx)));
  Quat hips_q = quat_from_axes(hx, cross(hz, hx), hz);
  out.pos[(size_t)m.hips] = P(map.hips) * k - m.skel.joints[(size_t)m.hips].pos;
  out.rot[(size_t)m.hips] = hips_q;
  // Chest: left from the shoulders, up toward the neck.
  Vec3 cx = normalize(P(map.arm[Left]) - P(map.arm[Right]));
  Vec3 cup = top >= 0 ? P(top) - P(mid) : hup;
  Vec3 cz = normalize(cross(cx, perpendicular(cup, cx)));
  Quat chest_q = quat_from_axes(cx, cross(cz, cx), cz);
  Quat rel = conjugate(hips_q) * chest_q;
  out.rot[(size_t)m.spine] = partial(rel, 0.5f);
  out.rot[(size_t)m.chest] = normalize(conjugate(out.rot[(size_t)m.spine]) * rel);
  // Head: the source head's own turn, measured from a rest pose assumed upright, re-based on the
  // way the source figure faces at rest.
  if (map.head >= 0) {
    Vec3 rx = normalize(rest.p[(size_t)map.thigh[Left]] - rest.p[(size_t)map.thigh[Right]]);
    Vec3 rz = normalize(cross(rx, Vec3(0, 1, 0)));
    Quat facing = length2(rz) > 0 ? quat_from_axes(cross(Vec3(0, 1, 0), rz), Vec3(0, 1, 0), rz) : Quat();
    Quat rel_head = conjugate(chest_q) * (w.q[(size_t)map.head] * facing);
    out.rot[(size_t)m.neck] = partial(rel_head, 0.5f);
    out.rot[(size_t)m.head] = normalize(conjugate(out.rot[(size_t)m.neck]) * rel_head);
  }
  const Vec3 down(0, -1, 0);
  auto point = [&](int joint, Vec3 dir) {
    if (length2(dir) > 1e-12f) set_world_rot(m.skel, out, joint, Quat::from_to(down, normalize(dir)));
  };
  for (int side = 0; side < 2; ++side) {
    point(m.upper_arm[side], P(map.forearm[side]) - P(map.arm[side]));
    point(m.forearm[side], P(map.hand[side]) - P(map.forearm[side]));
    point(m.thigh[side], P(map.shin[side]) - P(map.thigh[side]));
    point(m.shin[side], P(map.foot[side]) - P(map.shin[side]));
    // Foot: heading and pitch from ankle to toe when there is a toe, otherwise level along the hips.
    float yaw = heading_of(hz), pitch = 0;
    if (map.toe[side] >= 0) {
      Vec3 d = normalize(P(map.toe[side]) - P(map.foot[side]));
      if (length2(d) > 0) {
        yaw = heading_of(flat_dir(d));
        pitch = std::asin(clampf(d.y, -1.0f, 1.0f)) + std::atan2(m.ankle_h, 0.7f * m.toe_fwd);
      }
    }
    set_world_rot(m.skel, out, m.foot[side], yaw_quat(yaw) * pitch_quat(-pitch));
  }
  return out;
}
inline Pose retarget(const Bvh& bvh, const Pose& src, const Mannequin& m) { return retarget(bvh, src, m, map_bvh(bvh.skel)); }

}  // namespace rig
}  // namespace lk
