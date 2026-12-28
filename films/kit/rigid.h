// Leonardo film kit · rigid.h
// Rigid bodies, destruction and particles: walls and towers knocked down, things that fall and
// settle, debris and dust.
//
// The kit's rule is that any frame can be computed on its own, so a simulation is run once (in
// Film::build), every step is recorded into a Bake, and a frame looks its poses up by time:
//
//   lk::rigid::World w;
//   w.add_ground(0);
//   lk::rigid::WallSpec spec;  spec.bricks = 12;  spec.rows = 8;
//   lk::rigid::Group wall = lk::rigid::wall(w, spec);
//   int ball = w.add_sphere(0.4f, {0, 1.2f, -6}, 3000);
//   w[ball].vel = {0, 0, 12};
//   lk::rigid::Bake bake = w.simulate(5.0);          // once
//   lk::rigid::add_objects(scene, bake, lk::rigid::Dress());
//   lk::rigid::apply(scene, bake, t);                // every frame, any t, in any order
//
// The solver follows the "soft step" recipe of Catto's Solver2D study (box2d.org, 2024): small steps
// in place of many iterations (the 1/240 s step is the substep), warm starting from a contact cache,
// a gentle push-out speed in place of position projection, and a relax pass after the positions
// move that takes the push-out speed back out so no energy is added. Contacts are rigid by default
// (no spring sag in a tall stack); set Settings::soft for Box2D's compliant contact. Two sweeps a
// step cannot hold a tall thin wall by themselves, so a shock pass steadies bodies that are at rest
// (see shock_pass and Settings::shock_speed), and structures from the builders start asleep.
// Single-threaded, float maths, no hash containers: the same inputs give the same bytes.
#pragma once

#include "core.h"
#include "scene.h"

namespace lk {
namespace rigid {

enum class Shape : int32_t { Box = 0, Sphere = 1, Plane = 2 };
enum class Motion : int32_t { Static = 0, Kinematic = 1, Dynamic = 2 };

// Where a body is: position of its centre and its rotation.
struct Pose {
  Vec3 p{0, 0, 0};
  Quat q{};
};
inline bool same_pose(const Pose& a, const Pose& b) { return std::memcmp(&a, &b, sizeof(Pose)) == 0; }

struct Body {
  Shape shape = Shape::Box;
  Motion motion = Motion::Dynamic;
  Vec3 half{0.5f, 0.5f, 0.5f};  // Box: half sizes. Sphere: x is the radius. Plane: unused.
  Vec3 pos{0, 0, 0};            // centre. Plane: any point on it.
  Quat rot{};                   // Plane: its normal is the rotated +Y axis.
  Vec3 vel{0, 0, 0};            // metres per second
  Vec3 ang{0, 0, 0};            // radians per second, world axes
  float density = 1000;         // kilograms per cubic metre
  float friction = 0.6f;        // a pair uses sqrt(a * b)
  float restitution = 0;        // a pair uses the larger
  int tag = 0;                  // free for the film; stored in the bake
  std::function<Pose(double)> path;  // Kinematic: where the body is at time t

  // Filled in by the world at every step.
  float mass = 0, inv_mass = 0;
  Vec3 inertia{0, 0, 0}, inv_inertia{0, 0, 0};  // about the body's own axes
  Vec3 ax[3];                   // the body's axes in the world
  Vec3 iw[3];                   // rows of the inverse inertia in the world
  Vec3 vint{0, 0, 0}, wint{0, 0, 0};  // velocity the last position update used
  Pose next;                    // Kinematic: pose at the end of the step
  Aabb box;
  float infl = 0;               // how far the box is grown: contact margin plus this step's travel
  float sleep_time = 0;
  bool asleep = false;
  bool touched = false;         // has a contact this step
  bool quiet = false;           // was slower than Settings::shock_speed when this step began

  float radius() const { return shape == Shape::Sphere ? half.x : length(half); }
};

struct Settings {
  float dt = 1.0f / 240.0f;
  Vec3 gravity{0, -9.81f, 0};
  int iterations = 2;            // solver sweeps with push-out per step
  int relax_iterations = 1;      // sweeps after the positions move, without push-out
  int settle_iterations = 60;    // rehearsals of the very first step, so a wall starts loaded
  bool shock = true;             // a bottom-up pass each step that holds tall stacks up (see shock_pass)
  int shock_iterations = 4;      // sweeps over each body's supports in that pass
  int shock_relax_iterations = 2;  // the same, in the second pass after the positions move
  float shock_speed = 0.1f;      // the pass leaves alone any body, or support, that began the step faster than
                                 // this, m/s: about what gravity adds in two and a half steps
  float contact_hertz = 60;      // push-out stiffness; capped at a quarter of the step rate
  float contact_damping = 10;    // damping ratio of the push-out
  bool soft = false;             // true: compliant contact as in Box2D 3 (a tall stack sags a little)
  float slop = 0.0005f;          // penetration left uncorrected, metres
  float margin = 0.002f;         // contacts are made this far before touching
  float max_pushout = 2.0f;      // fastest speed at which overlap is pushed apart, m/s
  float restitution_speed = 0.5f;  // no bounce below this closing speed
  float linear_damping = 0;      // per second
  float angular_damping = 0;     // per second; a little (0.2) stops balls rolling for ever
  bool sleeping = true;
  float sleep_speed = 0.03f;     // a body slower than this for sleep_seconds may sleep
  float sleep_seconds = 0.5f;
  float event_min_speed = 0.3f;  // contact events are recorded for impacts faster than this
};

// A recorded impact, for sound and effects.
struct ContactEvent {
  float time = 0;
  Vec3 point{0, 0, 0};
  Vec3 normal{0, 1, 0};  // from body a toward body b
  int32_t a = -1, b = -1;
  float impulse = 0;     // newton seconds along the normal, summed over the contact
  float speed = 0;       // closing speed, m/s
};

// A run of bodies added together.
struct Group {
  int first = 0, count = 0;
  int end() const { return first + count; }
};

namespace detail {

struct Manifold {
  Vec3 n{0, 1, 0};  // from A to B
  int count = 0;
  Vec3 p[4];
  float sep[4] = {0, 0, 0, 0};
};

// Keeps the four points that span the contact patch best: the deepest, the one farthest from it,
// and the two farthest to either side of that line.
inline int reduce4(Vec3* p, float* s, int n, Vec3 normal) {
  if (n <= 4) return n;
  int i0 = 0;
  for (int i = 1; i < n; ++i) if (s[i] < s[i0]) i0 = i;
  int i1 = i0 == 0 ? 1 : 0;
  float best = -1;
  for (int i = 0; i < n; ++i) { float d = length2(p[i] - p[i0]); if (i != i0 && d > best) { best = d; i1 = i; } }
  int i2 = -1, i3 = -1;
  float amax = 0, amin = 0;
  for (int i = 0; i < n; ++i) {
    if (i == i0 || i == i1) continue;
    float a = dot(cross(p[i1] - p[i0], p[i] - p[i0]), normal);
    if (a > amax) { amax = a; i2 = i; }
    if (a < amin) { amin = a; i3 = i; }
  }
  int keep[4] = {i0, i1, i2, i3};
  Vec3 q[4]; float t[4]; int m = 0;
  for (int k = 0; k < 4; ++k) if (keep[k] >= 0) { q[m] = p[keep[k]]; t[m] = s[keep[k]]; ++m; }
  for (int k = 0; k < m; ++k) { p[k] = q[k]; s[k] = t[k]; }
  return m;
}

// Box against box by separating axes: the six face normals and the nine edge pairs. A face
// contact is the other box's facing side clipped to this face; an edge contact is one point.
inline void box_box(const Body& A, const Body& B, float spec, Manifold& m) {
  const Vec3* a = A.ax; const Vec3* b = B.ax;
  const float tol = 1e-4f;  // an edge or the second box's face must be this much better to be chosen
  Vec3 d = B.pos - A.pos;
  float R[3][3], AR[3][3];
  for (int i = 0; i < 3; ++i)
    for (int j = 0; j < 3; ++j) { R[i][j] = dot(a[i], b[j]); AR[i][j] = std::fabs(R[i][j]) + 1e-6f; }
  float tA[3] = {dot(d, a[0]), dot(d, a[1]), dot(d, a[2])};
  float tB[3] = {dot(d, b[0]), dot(d, b[1]), dot(d, b[2])};
  float bestA = -INF, bestB = -INF, bestE = -INF;
  int axisA = 0, axisB = 0, ei = -1, ej = -1;
  for (int i = 0; i < 3; ++i) {
    float s = std::fabs(tA[i]) - (A.half[i] + B.half[0] * AR[i][0] + B.half[1] * AR[i][1] + B.half[2] * AR[i][2]);
    if (s > spec) return;
    if (s > bestA) { bestA = s; axisA = i; }
  }
  for (int j = 0; j < 3; ++j) {
    float s = std::fabs(tB[j]) - (B.half[j] + A.half[0] * AR[0][j] + A.half[1] * AR[1][j] + A.half[2] * AR[2][j]);
    if (s > spec) return;
    if (s > bestB) { bestB = s; axisB = j; }
  }
  for (int i = 0; i < 3; ++i)
    for (int j = 0; j < 3; ++j) {
      float l2 = 1.0f - R[i][j] * R[i][j];
      if (l2 < 1e-3f) continue;  // edges nearly parallel: the face axes already cover this
      int i1 = (i + 1) % 3, i2 = (i + 2) % 3, j1 = (j + 1) % 3, j2 = (j + 2) % 3;
      float ra = A.half[i1] * AR[i2][j] + A.half[i2] * AR[i1][j];
      float rb = B.half[j1] * AR[i][j2] + B.half[j2] * AR[i][j1];
      float s = (std::fabs(tA[i2] * R[i1][j] - tA[i1] * R[i2][j]) - ra - rb) / std::sqrt(l2);
      if (s > spec) return;
      if (s > bestE) { bestE = s; ei = i; ej = j; }
    }
  if (ei >= 0 && bestE > std::max(bestA, bestB) + tol) {
    Vec3 L = normalize(cross(a[ei], b[ej]));
    if (dot(L, d) < 0) L = -L;
    Vec3 pA = A.pos, pB = B.pos;
    for (int k = 0; k < 3; ++k) {
      if (k != ei) pA += a[k] * (A.half[k] * (dot(L, a[k]) > 0 ? 1.0f : -1.0f));
      if (k != ej) pB -= b[k] * (B.half[k] * (dot(L, b[k]) > 0 ? 1.0f : -1.0f));
    }
    Vec3 r = pA - pB;
    float ab = R[ei][ej], ar = dot(a[ei], r), br = dot(b[ej], r), den = 1.0f - ab * ab;
    float s = clampf((ab * br - ar) / den, -A.half[ei], A.half[ei]);
    float t = clampf((br - ab * ar) / den, -B.half[ej], B.half[ej]);
    Vec3 qA = pA + a[ei] * s, qB = pB + b[ej] * t;
    m.n = L; m.count = 1; m.p[0] = (qA + qB) * 0.5f; m.sep[0] = dot(L, qB - qA);
    return;
  }
  bool refA = !(bestB > bestA + tol);
  const Body& Rb = refA ? A : B;
  const Body& Ib = refA ? B : A;
  int ri = refA ? axisA : axisB;
  Vec3 n = Rb.ax[ri];
  if (dot(n, refA ? d : -d) < 0) n = -n;  // out of the reference face, toward the other box
  int ii = 0;
  float most = -1;
  for (int k = 0; k < 3; ++k) { float c = std::fabs(dot(n, Ib.ax[k])); if (c > most) { most = c; ii = k; } }
  Vec3 fn = Ib.ax[ii];
  if (dot(fn, n) > 0) fn = -fn;
  int u = (ii + 1) % 3, v = (ii + 2) % 3;
  Vec3 fc = Ib.pos + fn * Ib.half[ii], eu = Ib.ax[u] * Ib.half[u], ev = Ib.ax[v] * Ib.half[v];
  Vec3 poly[12] = {fc - eu - ev, fc + eu - ev, fc + eu + ev, fc - eu + ev};
  int np = 4;
  int r1 = (ri + 1) % 3, r2 = (ri + 2) % 3;
  for (int side = 0; side < 4 && np > 0; ++side) {
    Vec3 pn = (side < 2 ? Rb.ax[r1] : Rb.ax[r2]) * ((side & 1) ? -1.0f : 1.0f);
    // The face is taken a hair larger than it is, so a box stacked squarely on its twin keeps all
    // four corners instead of losing an edge to rounding.
    float lim = (side < 2 ? Rb.half[r1] : Rb.half[r2]) + 1e-4f;
    Vec3 out[12];
    int no = 0;
    for (int k = 0; k < np; ++k) {
      Vec3 p0 = poly[k], p1 = poly[(k + 1) % np];
      float d0 = dot(pn, p0 - Rb.pos) - lim, d1 = dot(pn, p1 - Rb.pos) - lim;
      if (d0 <= 0 && no < 12) out[no++] = p0;
      if (((d0 < 0 && d1 > 0) || (d0 > 0 && d1 < 0)) && no < 12) out[no++] = p0 + (p1 - p0) * (d0 / (d0 - d1));
    }
    np = no;
    for (int k = 0; k < np; ++k) poly[k] = out[k];
  }
  Vec3 cp[12]; float cs[12]; int nc = 0;
  for (int k = 0; k < np; ++k) {
    float sep = dot(n, poly[k] - Rb.pos) - Rb.half[ri];
    if (sep < spec) { cp[nc] = poly[k] - n * (sep * 0.5f); cs[nc] = sep; ++nc; }
  }
  nc = reduce4(cp, cs, nc, n);
  m.n = refA ? n : -n;
  m.count = nc;
  for (int k = 0; k < nc; ++k) { m.p[k] = cp[k]; m.sep[k] = cs[k]; }
}

// Sphere B against box A.
inline void box_sphere(const Body& A, const Body& B, float spec, Manifold& m) {
  Vec3 d = B.pos - A.pos;
  Vec3 c(dot(d, A.ax[0]), dot(d, A.ax[1]), dot(d, A.ax[2]));
  Vec3 q(clampf(c.x, -A.half.x, A.half.x), clampf(c.y, -A.half.y, A.half.y), clampf(c.z, -A.half.z, A.half.z));
  Vec3 diff = c - q;
  float dist2 = length2(diff), r = B.half.x;
  Vec3 nl; float sep;
  if (dist2 > 1e-12f) {
    float dist = std::sqrt(dist2);
    sep = dist - r;
    if (sep > spec) return;
    nl = diff / dist;
  } else {  // the centre is inside the box: leave through the nearest face
    int k = 0; float least = INF;
    for (int i = 0; i < 3; ++i) { float e = A.half[i] - std::fabs(c[i]); if (e < least) { least = e; k = i; } }
    nl = Vec3(0); nl[k] = c[k] < 0 ? -1.0f : 1.0f;
    q[k] = nl[k] * A.half[k];
    sep = -least - r;
  }
  Vec3 n = A.ax[0] * nl.x + A.ax[1] * nl.y + A.ax[2] * nl.z;
  Vec3 on_box = A.pos + A.ax[0] * q.x + A.ax[1] * q.y + A.ax[2] * q.z;
  m.n = n; m.count = 1; m.p[0] = on_box + n * (sep * 0.5f); m.sep[0] = sep;
}

inline void sphere_sphere(const Body& A, const Body& B, float spec, Manifold& m) {
  Vec3 d = B.pos - A.pos;
  float dist = length(d), sep = dist - A.half.x - B.half.x;
  if (sep > spec) return;
  Vec3 n = dist > 1e-9f ? d / dist : Vec3(0, 1, 0);
  m.n = n; m.count = 1; m.p[0] = A.pos + n * (A.half.x + sep * 0.5f); m.sep[0] = sep;
}

// Body B against plane A.
inline void plane_body(const Body& A, const Body& B, float spec, Manifold& m) {
  Vec3 n = A.ax[1];
  m.n = n;
  if (B.shape == Shape::Sphere) {
    float sep = dot(B.pos - A.pos, n) - B.half.x;
    if (sep > spec) return;
    m.count = 1; m.p[0] = B.pos - n * (B.half.x + sep * 0.5f); m.sep[0] = sep;
    return;
  }
  Vec3 cp[8]; float cs[8]; int nc = 0;
  for (int i = 0; i < 8; ++i) {
    Vec3 c = B.pos + B.ax[0] * (i & 1 ? B.half.x : -B.half.x) + B.ax[1] * (i & 2 ? B.half.y : -B.half.y) +
             B.ax[2] * (i & 4 ? B.half.z : -B.half.z);
    float sep = dot(c - A.pos, n);
    if (sep < spec) { cp[nc] = c - n * (sep * 0.5f); cs[nc] = sep; ++nc; }
  }
  nc = reduce4(cp, cs, nc, n);
  m.count = nc;
  for (int k = 0; k < nc; ++k) { m.p[k] = cp[k]; m.sep[k] = cs[k]; }
}

// Contact between any two bodies, normal from A to B.
inline void collide(const Body& A, const Body& B, float spec, Manifold& m) {
  m.count = 0;
  if (A.shape == Shape::Plane && B.shape == Shape::Plane) return;
  if (A.shape == Shape::Plane) { plane_body(A, B, spec, m); return; }
  if (B.shape == Shape::Plane) { plane_body(B, A, spec, m); m.n = -m.n; return; }
  if (A.shape == Shape::Box && B.shape == Shape::Box) { box_box(A, B, spec, m); return; }
  if (A.shape == Shape::Box) { box_sphere(A, B, spec, m); return; }
  if (B.shape == Shape::Box) { box_sphere(B, A, spec, m); m.n = -m.n; return; }
  sphere_sphere(A, B, spec, m);
}

struct CPoint {
  Vec3 p;                      // where the contact is, in the world, at the start of the step
  Vec3 rA, rB;                 // from each body's centre to the contact
  Vec3 aN, bN, aT1, bT1, aT2, bT2;  // each body's turning response to a unit impulse along n, t1, t2
  float mN = 0, mT1 = 0, mT2 = 0;   // effective mass along each direction
  float sep = 0;               // gap at the start of the step, negative when overlapping
  float vn0 = 0;               // closing speed before the solve (negative when closing)
  float jn = 0, jt1 = 0, jt2 = 0;   // impulses so far this step
  float jmax = 0;
  // What the shock pass added on top, on the upper body only. Kept apart from jn and jt and thrown
  // away at the end of the step, so that it never reaches the warm start of the next one.
  float sn = 0, st1 = 0, st2 = 0;
  Vec3 jt{0, 0, 0};            // friction impulse as a world vector, carried to the next step
  bool fresh = true;           // had no counterpart in the previous step
};

struct Contact {
  uint64_t key = 0;
  int a = 0, b = 0;
  Vec3 n, t1, t2;
  float mu = 0, rest = 0;
  int count = 0;
  bool active = false;         // solved this step
  // The middle of the contact patch, solved first so that the load is shared evenly by the points.
  Vec3 rAc, rBc, aC, bC;
  float mC = 0, sepC = 0;
  int upper = -1;              // the body that rests on the other through this contact, or -1
  float height = 0;            // of the lowest contact point, for ordering
  CPoint pt[4];
};

struct Action {
  double time = 0;
  int kind = 0;                // 0 impulse at the centre, 1 impulse at a point, 2 explosion
  int body = -1;
  Vec3 a{0, 0, 0}, b{0, 0, 0};
  float radius = 0, speed = 0, lift = 0;
  bool done = false;
};

inline void hash_bytes(uint64_t& h, const void* data, size_t n) {
  const uint8_t* p = (const uint8_t*)data;
  for (size_t i = 0; i < n; ++i) { h ^= p[i]; h *= 1099511628211ULL; }
}
template <class T> inline void hash_value(uint64_t& h, const T& v) { hash_bytes(h, &v, sizeof(T)); }
inline void hash_vec(uint64_t& h, Vec3 v) { hash_value(h, v.x); hash_value(h, v.y); hash_value(h, v.z); }

}  // namespace detail

inline void setup_mass(Body& b) {
  if (b.motion != Motion::Dynamic || b.shape == Shape::Plane) {
    b.mass = 0; b.inv_mass = 0; b.inertia = Vec3(0); b.inv_inertia = Vec3(0);
    return;
  }
  if (b.shape == Shape::Sphere) {
    float r = b.half.x;
    b.mass = b.density * (4.0f / 3.0f) * PI * r * r * r;
    b.inertia = Vec3(0.4f * b.mass * r * r);
  } else {
    Vec3 h = b.half;
    b.mass = b.density * 8.0f * h.x * h.y * h.z;
    b.inertia = Vec3(h.y * h.y + h.z * h.z, h.x * h.x + h.z * h.z, h.x * h.x + h.y * h.y) * (b.mass / 3.0f);
  }
  b.inv_mass = b.mass > 0 ? 1.0f / b.mass : 0.0f;
  b.inv_inertia = Vec3(b.inertia.x > 0 ? 1.0f / b.inertia.x : 0.0f, b.inertia.y > 0 ? 1.0f / b.inertia.y : 0.0f,
                       b.inertia.z > 0 ? 1.0f / b.inertia.z : 0.0f);
}
inline void refresh_axes(Body& b) {
  b.ax[0] = rotate(b.rot, Vec3(1, 0, 0)); b.ax[1] = rotate(b.rot, Vec3(0, 1, 0)); b.ax[2] = rotate(b.rot, Vec3(0, 0, 1));
  for (int r = 0; r < 3; ++r) {
    Vec3 row(0);
    for (int k = 0; k < 3; ++k) row += b.ax[k] * (b.inv_inertia[k] * b.ax[k][r]);
    b.iw[r] = row;
  }
}
// Angular momentum about the centre and kinetic energy of a body, from its current state.
inline Vec3 angular_momentum(Body b) {
  setup_mass(b); refresh_axes(b);
  Vec3 L(0);
  for (int k = 0; k < 3; ++k) L += b.ax[k] * (b.inertia[k] * dot(b.ax[k], b.ang));
  return L;
}
inline float kinetic_energy(Body b) {
  setup_mass(b);
  return 0.5f * b.mass * length2(b.vel) + 0.5f * dot(b.ang, angular_momentum(b));
}

// Every pose of every body at every step, stored only when it changed, and the impacts.
struct Bake {
  struct Info {
    int32_t shape = 0, motion = 0;
    Vec3 half{0, 0, 0};
    int32_t tag = 0;
  };
  float dt = 1.0f / 240.0f;
  int steps = 0;
  uint64_t fingerprint = 0;                     // of the world that made it; see World::fingerprint
  std::vector<Info> info;                       // per body
  std::vector<std::vector<uint32_t>> key_step;  // per body: the steps at which its pose changed
  std::vector<std::vector<Pose>> key_pose;      // per body: the pose from that step on
  std::vector<ContactEvent> events;             // in time order
  std::vector<int> object;                      // per body: its scene object, or -1 (set by add_objects)

  int bodies() const { return (int)info.size(); }
  double duration() const { return (double)steps * dt; }
  Shape shape(int body) const { return (Shape)info[(size_t)body].shape; }
  Motion motion(int body) const { return (Motion)info[(size_t)body].motion; }

  const Pose& at_step(int body, int step) const {
    const std::vector<uint32_t>& ks = key_step[(size_t)body];
    size_t i = (size_t)(std::upper_bound(ks.begin(), ks.end(), (uint32_t)std::max(step, 0)) - ks.begin());
    return key_pose[(size_t)body][i > 0 ? i - 1 : 0];
  }
  // The pose at any time, interpolated between the two steps around it. Time is clamped to the bake.
  Pose sample(int body, double t) const {
    double s = std::min(std::max(t / (double)dt, 0.0), (double)steps);
    int i0 = std::min((int)s, steps);
    float f = (float)(s - (double)i0);
    const Pose& a = at_step(body, i0);
    if (f <= 0 || i0 >= steps) return a;
    const Pose& b = at_step(body, i0 + 1);
    if (same_pose(a, b)) return a;
    Pose r;
    r.p = lerp(a.p, b.p, f);
    r.q = slerp(a.q, b.q, f);
    return r;
  }
  Mat4 pose(int body, double t) const {
    Pose p = sample(body, t);
    Mat4 m = Mat4::rotate(p.q);
    m.m[0][3] = p.p.x; m.m[1][3] = p.p.y; m.m[2][3] = p.p.z;
    return m;
  }
  Vec3 position(int body, double t) const { return sample(body, t).p; }
  // Velocity of the centre at time t, from the two steps around it.
  Vec3 velocity(int body, double t) const {
    int i0 = clampi((int)(t / (double)dt), 0, std::max(steps - 1, 0));
    return (at_step(body, i0 + 1).p - at_step(body, i0).p) / dt;
  }
  bool moving(int body) const { return key_step[(size_t)body].size() > 1; }

  // A binary file, little-endian. Returns false if the file cannot be written.
  bool save(const std::string& path) const {
    FILE* f = std::fopen(path.c_str(), "wb");
    if (!f) return false;
    bool ok = true;
    auto put = [&](const void* p, size_t n) { if (n > 0 && std::fwrite(p, 1, n, f) != n) ok = false; };
    const char magic[8] = {'L', 'K', 'R', 'B', '0', '0', '0', '1'};
    int32_t nb = (int32_t)info.size(), ne = (int32_t)events.size(), ns = steps;
    put(magic, 8); put(&fingerprint, 8); put(&dt, 4); put(&ns, 4); put(&nb, 4); put(&ne, 4);
    for (int i = 0; i < nb; ++i) {
      int32_t nk = (int32_t)key_step[(size_t)i].size();
      put(&info[(size_t)i], sizeof(Info)); put(&nk, 4);
      put(key_step[(size_t)i].data(), (size_t)nk * sizeof(uint32_t));
      put(key_pose[(size_t)i].data(), (size_t)nk * sizeof(Pose));
    }
    put(events.data(), events.size() * sizeof(ContactEvent));
    if (std::fclose(f) != 0) ok = false;
    return ok;
  }
  // Returns false, leaving the bake empty, if the file is missing, damaged or of another version.
  bool load(const std::string& path) {
    *this = Bake();
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) return false;
    bool ok = true;
    auto get = [&](void* p, size_t n) { if (n > 0 && std::fread(p, 1, n, f) != n) ok = false; };
    char magic[8];
    int32_t nb = 0, ne = 0, ns = 0;
    get(magic, 8); get(&fingerprint, 8); get(&dt, 4); get(&ns, 4); get(&nb, 4); get(&ne, 4);
    ok = ok && std::memcmp(magic, "LKRB0001", 8) == 0 && nb >= 0 && ne >= 0 && ns >= 0 && nb < (1 << 24);
    if (ok) {
      steps = ns;
      info.resize((size_t)nb); key_step.resize((size_t)nb); key_pose.resize((size_t)nb);
      for (int i = 0; i < nb && ok; ++i) {
        int32_t nk = 0;
        get(&info[(size_t)i], sizeof(Info)); get(&nk, 4);
        if (!ok || nk < 1 || nk > ns + 1) { ok = false; break; }
        key_step[(size_t)i].resize((size_t)nk); key_pose[(size_t)i].resize((size_t)nk);
        get(key_step[(size_t)i].data(), (size_t)nk * sizeof(uint32_t));
        get(key_pose[(size_t)i].data(), (size_t)nk * sizeof(Pose));
      }
      if (ok && ne < (1 << 26)) { events.resize((size_t)ne); get(events.data(), (size_t)ne * sizeof(ContactEvent)); }
      object.assign((size_t)nb, -1);
    }
    std::fclose(f);
    if (!ok) *this = Bake();
    return ok;
  }
};

struct World {
  Settings cfg;
  std::vector<Body> bodies;
  std::vector<ContactEvent> events;  // every impact so far
  int steps = 0;
  double time = 0;
  int kit = kit_revision;  // which kit simulates: part of the fingerprint, so that a bake written by another is made again

  Body& operator[](int i) { return bodies[(size_t)i]; }
  const Body& operator[](int i) const { return bodies[(size_t)i]; }
  int size() const { return (int)bodies.size(); }

  int add(const Body& b) { bodies.push_back(b); return (int)bodies.size() - 1; }
  int add_box(Vec3 half, Vec3 pos, Quat rot = Quat(), float density = 1000) {
    Body b; b.shape = Shape::Box; b.half = half; b.pos = pos; b.rot = rot; b.density = density;
    return add(b);
  }
  int add_sphere(float radius, Vec3 pos, float density = 1000) {
    Body b; b.shape = Shape::Sphere; b.half = Vec3(radius); b.pos = pos; b.density = density;
    return add(b);
  }
  int add_static_box(Vec3 half, Vec3 pos, Quat rot = Quat()) {
    int i = add_box(half, pos, rot);
    bodies[(size_t)i].motion = Motion::Static;
    return i;
  }
  // An endless static plane through `point` facing `normal`.
  int add_plane(Vec3 point, Vec3 normal) {
    Body b; b.shape = Shape::Plane; b.motion = Motion::Static; b.pos = point;
    b.rot = Quat::from_to(Vec3(0, 1, 0), normalize(normal));
    return add(b);
  }
  int add_ground(float y = 0) { return add_plane(Vec3(0, y, 0), Vec3(0, 1, 0)); }
  // A body that goes exactly where `path` says and pushes whatever it meets: a wrecking ball, a pusher.
  int add_kinematic_box(Vec3 half, std::function<Pose(double)> path) {
    Body b; b.shape = Shape::Box; b.motion = Motion::Kinematic; b.half = half; b.path = std::move(path);
    Pose p = b.path(0); b.pos = p.p; b.rot = normalize(p.q);
    return add(b);
  }
  int add_kinematic_sphere(float radius, std::function<Pose(double)> path) {
    Body b; b.shape = Shape::Sphere; b.motion = Motion::Kinematic; b.half = Vec3(radius); b.path = std::move(path);
    Pose p = b.path(0); b.pos = p.p; b.rot = normalize(p.q);
    return add(b);
  }

  // A push at a given time: newton seconds through the body's centre, or at a world point.
  void impulse_at(double t, int body, Vec3 impulse) {
    detail::Action a; a.time = t; a.kind = 0; a.body = body; a.a = impulse; actions.push_back(a);
  }
  void impulse_at(double t, int body, Vec3 impulse, Vec3 world_point) {
    detail::Action a; a.time = t; a.kind = 1; a.body = body; a.a = impulse; a.b = world_point; actions.push_back(a);
  }
  // A blast at a given time. Every dynamic body within `radius` is thrown outward: `speed` m/s at
  // the centre, falling to nothing at the edge, whatever its mass. `lift` tilts the throw upward.
  void explode(double t, Vec3 centre, float radius, float speed, float lift = 0.3f) {
    detail::Action a; a.time = t; a.kind = 2; a.a = centre; a.radius = radius; a.speed = speed; a.lift = lift;
    actions.push_back(a);
  }

  // A number that changes when anything that decides the result changes: bodies, settings,
  // scheduled pushes, and kinematic paths sampled over `seconds`. Stored in the bake.
  uint64_t fingerprint(double seconds) const {
    uint64_t h = 1469598103934665603ULL;
    detail::hash_value(h, kit);  // a bake written by another kit is simulated again (core.h)
    detail::hash_value(h, seconds);
    detail::hash_value(h, cfg.dt); detail::hash_vec(h, cfg.gravity); detail::hash_value(h, cfg.iterations);
    detail::hash_value(h, cfg.relax_iterations); detail::hash_value(h, cfg.settle_iterations); detail::hash_value(h, (int)cfg.shock); detail::hash_value(h, cfg.shock_iterations); detail::hash_value(h, cfg.shock_speed); detail::hash_value(h, cfg.shock_relax_iterations);
    detail::hash_value(h, cfg.contact_hertz); detail::hash_value(h, cfg.contact_damping);
    detail::hash_value(h, (int)cfg.soft); detail::hash_value(h, cfg.slop); detail::hash_value(h, cfg.margin);
    detail::hash_value(h, cfg.max_pushout); detail::hash_value(h, cfg.restitution_speed);
    detail::hash_value(h, cfg.linear_damping); detail::hash_value(h, cfg.angular_damping);
    detail::hash_value(h, (int)cfg.sleeping); detail::hash_value(h, cfg.sleep_speed);
    detail::hash_value(h, cfg.sleep_seconds); detail::hash_value(h, cfg.event_min_speed);
    for (const Body& b : bodies) {
      detail::hash_value(h, (int)b.shape); detail::hash_value(h, (int)b.motion);
      detail::hash_vec(h, b.half); detail::hash_vec(h, b.pos); detail::hash_value(h, b.rot);
      detail::hash_vec(h, b.vel); detail::hash_vec(h, b.ang);
      detail::hash_value(h, b.density); detail::hash_value(h, b.friction); detail::hash_value(h, b.restitution);
      detail::hash_value(h, (int)b.asleep);
      if (b.motion == Motion::Kinematic && b.path)
        for (int k = 0; k <= 32; ++k) { Pose p = b.path(seconds * k / 32.0); detail::hash_value(h, p); }
    }
    for (const detail::Action& a : actions) {
      detail::hash_value(h, a.time); detail::hash_value(h, a.kind); detail::hash_value(h, a.body);
      detail::hash_vec(h, a.a); detail::hash_vec(h, a.b);
      detail::hash_value(h, a.radius); detail::hash_value(h, a.speed); detail::hash_value(h, a.lift);
    }
    return h;
  }

  // Advance the world by one time step.
  void step() {
    const float h = cfg.dt, inv_h = 1.0f / h;
    const int n = (int)bodies.size();
    const Vec3 g = cfg.gravity;

    for (int i = 0; i < n; ++i) {
      Body& b = bodies[(size_t)i];
      setup_mass(b);
      if (!cfg.sleeping) b.asleep = false;  // with sleeping off, a structure built asleep is simulated from the start
      if (b.motion == Motion::Kinematic && b.path) {
        Pose p0 = b.path(time), p1 = b.path(time + (double)h);
        p0.q = normalize(p0.q); p1.q = normalize(p1.q);
        b.pos = p0.p; b.rot = p0.q; b.next = p1;
        b.vel = (p1.p - p0.p) * inv_h;
        Quat dq = p1.q * conjugate(p0.q);
        if (dq.w < 0) dq = Quat(-dq.x, -dq.y, -dq.z, -dq.w);
        Vec3 axis(dq.x, dq.y, dq.z);
        float s = length(axis);
        b.ang = s > 1e-9f ? axis * (2.0f * std::atan2(s, dq.w) / s * inv_h) : Vec3(0);
      } else if (b.motion != Motion::Dynamic) {
        b.vel = Vec3(0); b.ang = Vec3(0);
      }
      refresh_axes(b);
      b.touched = false;
      b.quiet = b.motion != Motion::Dynamic || length2(b.vel) + length2(b.ang) * sqr(b.radius()) < sqr(cfg.shock_speed);
    }
    for (size_t k = 0; k < actions.size(); ++k) {
      detail::Action& a = actions[k];
      if (!a.done && a.time < time + 0.5 * (double)h) { apply_action(a, (uint32_t)k); a.done = true; }
    }

    // Bounds, grown by the contact margin and by how far the body can travel in this step.
    Vec3 mean(0), var(0);
    int solid = 0;
    for (int i = 0; i < n; ++i) {
      Body& b = bodies[(size_t)i];
      b.infl = 0.5f * cfg.margin + h * (length(b.vel) + length(b.ang) * b.radius());
      if (b.shape == Shape::Plane) continue;
      Vec3 e = b.shape == Shape::Sphere ? Vec3(b.half.x)
                                        : vabs(b.ax[0]) * b.half.x + vabs(b.ax[1]) * b.half.y + vabs(b.ax[2]) * b.half.z;
      e = e + Vec3(b.infl);
      b.box.lo = b.pos - e; b.box.hi = b.pos + e;
      mean += b.pos; ++solid;
    }
    if (solid > 0) mean = mean / (float)solid;
    for (int i = 0; i < n; ++i)
      if (bodies[(size_t)i].shape != Shape::Plane) { Vec3 d = bodies[(size_t)i].pos - mean; var += d * d; }

    // Broad phase: sort the boxes along the axis the bodies are most spread over, then sweep.
    int axis = var.x >= var.y ? (var.x >= var.z ? 0 : 2) : (var.y >= var.z ? 1 : 2);
    order.clear(); pairs.clear();
    for (int i = 0; i < n; ++i) if (bodies[(size_t)i].shape != Shape::Plane) order.push_back(i);
    std::sort(order.begin(), order.end(), [&](int x, int y) {
      float lx = bodies[(size_t)x].box.lo[axis], ly = bodies[(size_t)y].box.lo[axis];
      return lx < ly || (lx == ly && x < y);
    });
    for (size_t x = 0; x < order.size(); ++x) {
      const Body& A = bodies[(size_t)order[x]];
      float hi = A.box.hi[axis];
      for (size_t y = x + 1; y < order.size(); ++y) {
        const Body& B = bodies[(size_t)order[y]];
        if (B.box.lo[axis] > hi) break;
        if (A.motion != Motion::Dynamic && B.motion != Motion::Dynamic) continue;
        if (A.box.lo.x > B.box.hi.x || B.box.lo.x > A.box.hi.x || A.box.lo.y > B.box.hi.y || B.box.lo.y > A.box.hi.y ||
            A.box.lo.z > B.box.hi.z || B.box.lo.z > A.box.hi.z) continue;
        uint32_t lo = (uint32_t)std::min(order[x], order[y]), hi2 = (uint32_t)std::max(order[x], order[y]);
        pairs.push_back(((uint64_t)lo << 32) | hi2);
      }
    }
    for (int p = 0; p < n; ++p) {
      const Body& P = bodies[(size_t)p];
      if (P.shape != Shape::Plane) continue;
      Vec3 pn = P.ax[1];
      for (int i = 0; i < n; ++i) {
        const Body& B = bodies[(size_t)i];
        if (B.shape == Shape::Plane || B.motion != Motion::Dynamic) continue;
        Vec3 c = (B.box.lo + B.box.hi) * 0.5f, e = (B.box.hi - B.box.lo) * 0.5f;
        if (dot(c - P.pos, pn) - dot(e, vabs(pn)) > P.infl) continue;
        pairs.push_back(((uint64_t)(uint32_t)std::min(p, i) << 32) | (uint32_t)std::max(p, i));
      }
    }
    std::sort(pairs.begin(), pairs.end());

    // Narrow phase. Both lists are in key order, so last step's contact for a pair is found by
    // walking them together. A pair that is asleep keeps its old contact untouched.
    scratch.clear();
    size_t oi = 0;
    const float match2 = sqr(0.02f);
    for (uint64_t key : pairs) {
      while (oi < contacts.size() && contacts[oi].key < key) ++oi;
      const detail::Contact* old = (oi < contacts.size() && contacts[oi].key == key) ? &contacts[oi] : nullptr;
      int ia = (int)(key >> 32), ib = (int)(key & 0xffffffffu);
      const Body& A = bodies[(size_t)ia];
      const Body& B = bodies[(size_t)ib];
      bool actA = A.motion == Motion::Kinematic || (A.motion == Motion::Dynamic && !A.asleep);
      bool actB = B.motion == Motion::Kinematic || (B.motion == Motion::Dynamic && !B.asleep);
      if (!actA && !actB && old) { scratch.push_back(*old); continue; }
      detail::Manifold m;
      detail::collide(A, B, A.infl + B.infl, m);
      scratch.emplace_back();
      detail::Contact& c = scratch.back();
      c.key = key; c.a = ia; c.b = ib; c.count = m.count;
      if (m.count == 0) continue;
      c.n = m.n;
      Onb basis(m.n);
      c.t1 = basis.t; c.t2 = basis.b;
      c.mu = std::sqrt(std::max(0.0f, A.friction * B.friction));
      c.rest = std::max(A.restitution, B.restitution);
      bool used[4] = {false, false, false, false};
      for (int k = 0; k < m.count; ++k) {
        detail::CPoint& q = c.pt[k];
        q.p = m.p[k]; q.sep = m.sep[k];
        if (!old) continue;
        int best = -1;
        float bd = match2;
        for (int j = 0; j < old->count; ++j) {
          float d2 = length2(old->pt[j].p - q.p);
          if (!used[j] && d2 < bd) { bd = d2; best = j; }
        }
        if (best >= 0) {
          used[best] = true;
          q.jn = old->pt[best].jn;
          q.jt1 = dot(old->pt[best].jt, c.t1); q.jt2 = dot(old->pt[best].jt, c.t2);
          q.fresh = false;
        }
      }
    }
    contacts.swap(scratch);

    // Islands: bodies joined by contacts wake together and sleep together.
    parent.resize((size_t)n); flag.assign((size_t)n, 0);
    for (int i = 0; i < n; ++i) parent[(size_t)i] = i;
    for (const detail::Contact& c : contacts) {
      if (c.count == 0) continue;
      Body& A = bodies[(size_t)c.a];
      Body& B = bodies[(size_t)c.b];
      A.touched = true; B.touched = true;
      if (A.motion == Motion::Dynamic && B.motion == Motion::Dynamic) parent[(size_t)find(c.a)] = find(c.b);
    }
    for (const detail::Contact& c : contacts) {
      if (c.count == 0) continue;
      const Body& A = bodies[(size_t)c.a];
      const Body& B = bodies[(size_t)c.b];
      bool movA = A.motion == Motion::Kinematic && (length2(A.vel) > 0 || length2(A.ang) > 0);
      bool movB = B.motion == Motion::Kinematic && (length2(B.vel) > 0 || length2(B.ang) > 0);
      if (movA && B.motion == Motion::Dynamic) flag[(size_t)find(c.b)] |= 3;
      if (movB && A.motion == Motion::Dynamic) flag[(size_t)find(c.a)] |= 3;
    }
    for (int i = 0; i < n; ++i)
      if (bodies[(size_t)i].motion == Motion::Dynamic && !bodies[(size_t)i].asleep) flag[(size_t)find(i)] |= 1;
    for (int i = 0; i < n; ++i) {
      Body& b = bodies[(size_t)i];
      if (b.motion == Motion::Dynamic && b.asleep && (flag[(size_t)find(i)] & 1)) { b.asleep = false; b.sleep_time = 0; }
    }

    // A structure that was built asleep takes part in the very first solve all the same, so that its
    // contacts are already carrying its weight on the day something wakes it. It is put back to
    // sleep, unmoved, straight after that solve.
    nap.assign((size_t)n, 0);
    bool napping = false;
    if (steps == 0 && cfg.settle_iterations > 0)
      for (int i = 0; i < n; ++i) {
        Body& b = bodies[(size_t)i];
        if (b.motion == Motion::Dynamic && b.asleep) { nap[(size_t)i] = 1; b.asleep = false; napping = true; }
      }

    // Prepare the contacts that will be solved.
    const Vec3 up = length2(g) > 0 ? normalize(-g) : Vec3(0, 1, 0);
    for (detail::Contact& c : contacts) {
      Body& A = bodies[(size_t)c.a];
      Body& B = bodies[(size_t)c.b];
      c.active = c.count > 0 && ((A.motion == Motion::Dynamic && !A.asleep) || (B.motion == Motion::Dynamic && !B.asleep));
      if (!c.active) continue;
      Vec3 gA = A.motion == Motion::Dynamic ? g : Vec3(0), gB = B.motion == Motion::Dynamic ? g : Vec3(0);
      float gn = dot(gB - gA, c.n);
      {
        // Which body rests on the other, if the contact is flat enough to carry weight.
        float nu = dot(c.n, up);
        c.upper = -1;
        if (nu > 0.7f && B.motion == Motion::Dynamic) c.upper = c.b;
        if (nu < -0.7f && A.motion == Motion::Dynamic) c.upper = c.a;
        c.height = INF;
        for (int k = 0; k < c.count; ++k) c.height = std::min(c.height, dot(c.pt[k].p, up));
      }
      {
        Vec3 mid(0);
        c.sepC = 0;
        for (int k = 0; k < c.count; ++k) { mid += c.pt[k].p; c.sepC += c.pt[k].sep; }
        mid = mid / (float)c.count; c.sepC /= (float)c.count;
        c.rAc = mid - A.pos; c.rBc = mid - B.pos;
        Vec3 ca = cross(c.rAc, c.n), cb = cross(c.rBc, c.n);
        c.aC = Vec3(dot(A.iw[0], ca), dot(A.iw[1], ca), dot(A.iw[2], ca));
        c.bC = Vec3(dot(B.iw[0], cb), dot(B.iw[1], cb), dot(B.iw[2], cb));
        float kk = A.inv_mass + B.inv_mass + dot(ca, c.aC) + dot(cb, c.bC);
        c.mC = kk > 0 ? 1.0f / kk : 0.0f;
      }
      for (int k = 0; k < c.count; ++k) {
        detail::CPoint& q = c.pt[k];
        q.rA = q.p - A.pos; q.rB = q.p - B.pos;
        const Vec3 dir[3] = {c.n, c.t1, c.t2};
        Vec3* ra[3] = {&q.aN, &q.aT1, &q.aT2};
        Vec3* rb[3] = {&q.bN, &q.bT1, &q.bT2};
        float* em[3] = {&q.mN, &q.mT1, &q.mT2};
        for (int d = 0; d < 3; ++d) {
          Vec3 ca = cross(q.rA, dir[d]), cb = cross(q.rB, dir[d]);
          *ra[d] = Vec3(dot(A.iw[0], ca), dot(A.iw[1], ca), dot(A.iw[2], ca));
          *rb[d] = Vec3(dot(B.iw[0], cb), dot(B.iw[1], cb), dot(B.iw[2], cb));
          float kk = A.inv_mass + B.inv_mass + dot(ca, *ra[d]) + dot(cb, *rb[d]);
          *em[d] = kk > 0 ? 1.0f / kk : 0.0f;
        }
        // One mass for both friction directions, so the friction impulse points against the slip.
        q.mT1 = q.mT2 = std::min(q.mT1, q.mT2);
        q.vn0 = dot(c.n, B.vel + cross(B.ang, q.rB) - A.vel - cross(A.ang, q.rA));
        // A body still falling toward the contact arrives faster than it is moving now.
        if (q.sep > 0 && q.vn0 < 0 && gn < 0) q.vn0 = -std::sqrt(q.vn0 * q.vn0 - 2.0f * gn * q.sep);
        q.jmax = 0;
        q.sn = q.st1 = q.st2 = 0;
      }
    }

    // Gravity.
    float lin_keep = 1.0f / (1.0f + h * cfg.linear_damping), ang_keep = 1.0f / (1.0f + h * cfg.angular_damping);
    for (int i = 0; i < n; ++i) {
      Body& b = bodies[(size_t)i];
      if (b.motion != Motion::Dynamic || b.asleep) continue;
      b.vel = (b.vel + g * h) * lin_keep;
      b.ang = b.ang * ang_keep;
    }
    // Push-out strength, from the soft constraint formulas of Solver2D.
    float hertz = std::min(cfg.contact_hertz, 0.25f * inv_h), omega = TAU * hertz;
    float a1 = 2.0f * cfg.contact_damping + h * omega, a2 = h * omega * a1, a3 = 1.0f / (1.0f + a2);
    push_rate = omega / a1;
    mass_scale = cfg.soft ? a2 * a3 : 1.0f;
    impulse_scale = cfg.soft ? a3 : 0.0f;

    // For the shock pass: for every body the contacts it rests on, and the bodies from the lowest up.
    support_first.assign((size_t)n + 2, 0); support_order.clear();
    if (cfg.shock) {
      for (const detail::Contact& c : contacts) if (c.active && c.upper >= 0) ++support_first[(size_t)c.upper + 2];
      for (int i = 0; i < n; ++i) support_first[(size_t)i + 2] += support_first[(size_t)i + 1];
      support_list.resize((size_t)support_first[(size_t)n + 1]);
      support_height.assign((size_t)n, INF);
      for (size_t i = 0; i < contacts.size(); ++i) {
        const detail::Contact& c = contacts[i];
        if (!c.active || c.upper < 0) continue;
        support_list[(size_t)support_first[(size_t)c.upper + 1]++] = (int)i;
        support_height[(size_t)c.upper] = std::min(support_height[(size_t)c.upper], c.height);
      }
      for (int i = 0; i < n; ++i) if (support_first[(size_t)i + 1] > support_first[(size_t)i]) support_order.push_back(i);
      std::sort(support_order.begin(), support_order.end(), [&](int x, int y) {
        float hx = support_height[(size_t)x], hy = support_height[(size_t)y];
        return hx < hy || (hx == hy && x < y);
      });
    }
    // On the very first step the solve is rehearsed: solve, keep the impulses, put the velocities
    // back, and go again. Each round loads the contacts one layer further down, so a wall built at
    // rest starts with every contact already carrying its share and nothing settles on screen.
    int rounds = steps == 0 ? cfg.settle_iterations : 0;
    for (int round = 0; round <= rounds; ++round) {
      if (round < rounds) {
        saved.resize((size_t)n * 2);
        for (int i = 0; i < n; ++i) { saved[(size_t)i * 2] = bodies[(size_t)i].vel; saved[(size_t)i * 2 + 1] = bodies[(size_t)i].ang; }
      }
      if (round > 0)
        for (detail::Contact& c : contacts)
          for (int k = 0; k < c.count; ++k) c.pt[k].sn = c.pt[k].st1 = c.pt[k].st2 = 0;
      warm_start();
      for (int it = 0; it < cfg.iterations; ++it) sweep(true, (it & 1) != 0);
      if (cfg.shock) shock_pass(true);
      if (round < rounds)
        for (int i = 0; i < n; ++i) { bodies[(size_t)i].vel = saved[(size_t)i * 2]; bodies[(size_t)i].ang = saved[(size_t)i * 2 + 1]; }
    }
    if (napping) {
      for (int i = 0; i < n; ++i)
        if (nap[(size_t)i]) { Body& b = bodies[(size_t)i]; b.asleep = true; b.vel = Vec3(0); b.ang = Vec3(0); }
      for (detail::Contact& c : contacts) {
        const Body& A = bodies[(size_t)c.a];
        const Body& B = bodies[(size_t)c.b];
        c.active = c.count > 0 && ((A.motion == Motion::Dynamic && !A.asleep) || (B.motion == Motion::Dynamic && !B.asleep));
      }
    }

    // Move. A body touching nothing follows the exact parabola. Rotation keeps angular momentum:
    // the spin is re-derived from it after the turn, which is what makes a tumbling box precess.
    for (int i = 0; i < n; ++i) {
      Body& b = bodies[(size_t)i];
      if (b.motion == Motion::Kinematic) {
        b.vint = b.vel; b.wint = b.ang;
        if (b.path) { b.pos = b.next.p; b.rot = b.next.q; }
        continue;
      }
      if (b.motion != Motion::Dynamic || b.asleep) { b.vint = Vec3(0); b.wint = Vec3(0); continue; }
      b.vint = b.vel; b.wint = b.ang;
      b.pos += b.vel * h;
      if (!b.touched) b.pos -= g * (0.5f * h * h);
      if (length2(b.ang) > 1e-14f) {
        Vec3 L(0);
        for (int k = 0; k < 3; ++k) L += b.ax[k] * (b.inertia[k] * dot(b.ax[k], b.ang));
        Vec3 tq = cross(L, b.ang);
        Vec3 alpha(dot(b.iw[0], tq), dot(b.iw[1], tq), dot(b.iw[2], tq));
        Vec3 wm = b.ang + alpha * (0.5f * h);
        float turn = length(wm) * h;
        if (turn > 0) b.rot = normalize(Quat::axis_angle(wm, turn) * b.rot);
        refresh_axes(b);
        b.ang = Vec3(dot(b.iw[0], L), dot(b.iw[1], L), dot(b.iw[2], L));
      }
    }

    for (int it = 0; it < cfg.relax_iterations; ++it) sweep(false, (it & 1) == 0);
    if (cfg.shock) shock_pass(false);

    // Bounce, from the closing speed each point had before the solve.
    for (detail::Contact& c : contacts) {
      if (!c.active || c.rest <= 0) continue;
      Body& A = bodies[(size_t)c.a];
      Body& B = bodies[(size_t)c.b];
      for (int k = 0; k < c.count; ++k) {
        detail::CPoint& q = c.pt[k];
        if (q.vn0 > -cfg.restitution_speed || q.jmax <= 0) continue;
        float vn = dot(c.n, B.vel + cross(B.ang, q.rB) - A.vel - cross(A.ang, q.rA));
        float jn = std::max(q.jn - q.mN * (vn + c.rest * q.vn0), 0.0f), dj = jn - q.jn;
        q.jn = jn;
        Vec3 P = c.n * dj;
        A.vel -= P * A.inv_mass; A.ang -= q.aN * dj;
        B.vel += P * B.inv_mass; B.ang += q.bN * dj;
      }
    }

    // Keep the friction impulse as a world vector for the next step, and note the impacts.
    for (detail::Contact& c : contacts) {
      if (!c.active) continue;
      float total = 0, closing = 0;
      int at = -1;
      for (int k = 0; k < c.count; ++k) {
        detail::CPoint& q = c.pt[k];
        q.jt = c.t1 * q.jt1 + c.t2 * q.jt2;
        total += q.jn + q.sn;
        if (q.fresh && q.jmax > 0 && -q.vn0 > closing) { closing = -q.vn0; at = k; }
      }
      // A contact that was only expected, and whose impulse the relax pass took back, is no impact.
      if (at >= 0 && closing >= cfg.event_min_speed && total > 0) {
        ContactEvent e;
        e.time = (float)(time + (double)h); e.point = c.pt[at].p; e.normal = c.n;
        e.a = c.a; e.b = c.b; e.impulse = total; e.speed = closing;
        events.push_back(e);
      }
    }

    // Sleep: an island whose every body has been slow for long enough stops being simulated.
    if (cfg.sleeping) {
      for (int i = 0; i < n; ++i) {
        Body& b = bodies[(size_t)i];
        if (b.motion != Motion::Dynamic || b.asleep) continue;
        float speed2 = length2(b.vel) + length2(b.ang) * sqr(b.radius());
        b.sleep_time = speed2 < sqr(cfg.sleep_speed) ? b.sleep_time + h : 0.0f;
        if (b.sleep_time < cfg.sleep_seconds) flag[(size_t)find(i)] |= 2;
      }
      for (int i = 0; i < n; ++i) {
        Body& b = bodies[(size_t)i];
        if (b.motion != Motion::Dynamic || b.asleep || (flag[(size_t)find(i)] & 2)) continue;
        b.asleep = true; b.vel = Vec3(0); b.ang = Vec3(0);
      }
    }
    ++steps;
    time = (double)steps * (double)h;
  }

  // Run for `seconds` and record every step. Call once, in Film::build.
  Bake simulate(double seconds) {
    Bake bake;
    bake.dt = cfg.dt;
    bake.fingerprint = fingerprint(seconds);
    int n = (int)bodies.size();
    bake.info.resize((size_t)n); bake.key_step.resize((size_t)n); bake.key_pose.resize((size_t)n);
    bake.object.assign((size_t)n, -1);
    for (int i = 0; i < n; ++i) {
      const Body& b = bodies[(size_t)i];
      Bake::Info& in = bake.info[(size_t)i];
      in.shape = (int32_t)b.shape; in.motion = (int32_t)b.motion; in.half = b.half; in.tag = b.tag;
      Pose p; p.p = b.pos; p.q = b.rot;
      if (b.motion == Motion::Kinematic && b.path) { p = b.path(time); p.q = normalize(p.q); }
      bake.key_step[(size_t)i].push_back(0); bake.key_pose[(size_t)i].push_back(p);
    }
    size_t first_event = events.size();
    double t0 = time;
    int total = std::max(0, (int)std::ceil(seconds / (double)cfg.dt - 1e-6));
    for (int s = 1; s <= total; ++s) {
      step();
      for (int i = 0; i < n; ++i) {
        const Body& b = bodies[(size_t)i];
        Pose p; p.p = b.pos; p.q = b.rot;
        if (!same_pose(p, bake.key_pose[(size_t)i].back())) {
          bake.key_step[(size_t)i].push_back((uint32_t)s); bake.key_pose[(size_t)i].push_back(p);
        }
      }
    }
    bake.steps = total;
    bake.events.assign(events.begin() + (long)first_event, events.end());
    for (ContactEvent& e : bake.events) e.time -= (float)t0;
    return bake;
  }

 private:
  std::vector<detail::Contact> contacts, scratch;
  std::vector<detail::Action> actions;
  std::vector<uint64_t> pairs;
  std::vector<int> order, parent, support_first, support_list, support_order, shock_use;
  std::vector<uint8_t> flag, nap;
  std::vector<Vec3> saved;
  std::vector<float> support_height;
  float push_rate = 0, mass_scale = 1, impulse_scale = 0;

  int find(int i) {
    while (parent[(size_t)i] != i) { parent[(size_t)i] = parent[(size_t)parent[(size_t)i]]; i = parent[(size_t)i]; }
    return i;
  }

  void apply_action(const detail::Action& a, uint32_t index) {
    if (a.kind == 2) {
      for (size_t i = 0; i < bodies.size(); ++i) {
        Body& b = bodies[i];
        if (b.motion != Motion::Dynamic) continue;
        Vec3 d = b.pos - a.a;
        float dist = std::max(0.0f, length(d) - 0.5f * b.radius());
        if (dist >= a.radius) continue;
        float fall = sqr(1.0f - dist / a.radius);
        Vec3 dir = normalize(normalize(d) + Vec3(0, a.lift, 0));
        if (length2(dir) == 0) dir = Vec3(0, 1, 0);
        b.vel += dir * (a.speed * fall);
        // A blast never pushes squarely, so give each piece a spin of its own.
        Vec3 spin = sample_sphere(Vec2(hash01((uint32_t)i, index, 1), hash01((uint32_t)i, index, 2)));
        b.ang += spin * (0.5f * a.speed * fall / std::max(b.radius(), 1e-3f));
        b.asleep = false; b.sleep_time = 0;
      }
      return;
    }
    if (a.body < 0 || a.body >= (int)bodies.size()) return;
    Body& b = bodies[(size_t)a.body];
    if (b.motion != Motion::Dynamic) return;
    b.vel += a.a * b.inv_mass;
    if (a.kind == 1) {
      Vec3 tq = cross(a.b - b.pos, a.a);
      b.ang += Vec3(dot(b.iw[0], tq), dot(b.iw[1], tq), dot(b.iw[2], tq));
    }
    b.asleep = false; b.sleep_time = 0;
  }

  // Last step's impulses as the first guess.
  void warm_start() {
    for (detail::Contact& c : contacts) {
      if (!c.active) continue;
      Body& A = bodies[(size_t)c.a];
      Body& B = bodies[(size_t)c.b];
      for (int k = 0; k < c.count; ++k) {
        detail::CPoint& q = c.pt[k];
        Vec3 P = c.n * q.jn + c.t1 * q.jt1 + c.t2 * q.jt2;
        A.vel -= P * A.inv_mass; A.ang -= q.aN * q.jn + q.aT1 * q.jt1 + q.aT2 * q.jt2;
        B.vel += P * B.inv_mass; B.ang += q.bN * q.jn + q.bT1 * q.jt1 + q.bT2 * q.jt2;
      }
    }
  }

  // The normal part of one contact: first the whole patch through its middle, so that the load is
  // shared evenly by the points and a box standing squarely gets no spurious tilt from the order of
  // solving, then each point. fa and fb are 1, or 0 for a body that is held still.
  void solve_normal(detail::Contact& c, bool push, float fa, float fb, bool reverse) {
    const float h = cfg.dt, inv_h = 1.0f / h;
    Body& A = bodies[(size_t)c.a];
    Body& B = bodies[(size_t)c.b];
    Vec3 vA = A.vel, wA = A.ang, vB = B.vel, wB = B.ang;
    const float imA = A.inv_mass * fa, imB = B.inv_mass * fb;
    const bool one_sided = fa == 0 || fb == 0;
    // A held body counts as standing still, not merely as heavy: otherwise whatever lies on it would
    // copy its leftover speed at no cost, and a tall wall would be swung about by its lowest bricks.
    if (fa == 0 && A.motion == Motion::Dynamic) { vA = Vec3(0); wA = Vec3(0); }
    if (fb == 0 && B.motion == Motion::Dynamic) { vB = Vec3(0); wB = Vec3(0); }
    if (c.count > 1) {
      float vn = dot(vB + cross(wB, c.rBc) - vA - cross(wA, c.rAc), c.n);
      float s = c.sepC;
      if (!push) s += h * dot(c.n, B.vint + cross(B.wint, c.rBc) - A.vint - cross(A.wint, c.rAc));
      float bias = 0, ms = 1, is = 0, sum = 0, least = INF;
      for (int k = 0; k < c.count; ++k) { sum += c.pt[k].jn; least = std::min(least, c.pt[k].jn); }
      if (s > 0) bias = s * inv_h;
      else if (push) {
        bias = std::max(push_rate * std::min(0.0f, s + cfg.slop), -cfg.max_pushout);
        ms = mass_scale; is = impulse_scale;
      }
      float mass = c.mC;
      if (one_sided) {
        float kk = imA + imB + fa * dot(cross(c.rAc, c.n), c.aC) + fb * dot(cross(c.rBc, c.n), c.bC);
        mass = kk > 0 ? 1.0f / kk : 0.0f;
      }
      float dj = std::max(-mass * ms * (vn + bias) - is * sum, -least * (float)c.count);
      float each = dj / (float)c.count;
      for (int k = 0; k < c.count; ++k) { c.pt[k].jn += each; if (c.pt[k].jn > c.pt[k].jmax) c.pt[k].jmax = c.pt[k].jn; }
      Vec3 P = c.n * dj;
      vA -= P * imA; wA -= c.aC * (dj * fa);
      vB += P * imB; wB += c.bC * (dj * fb);
    }
    for (int kk = 0; kk < c.count; ++kk) {
      detail::CPoint& q = c.pt[reverse ? c.count - 1 - kk : kk];
      float vn = dot(vB + cross(wB, q.rB) - vA - cross(wA, q.rA), c.n);
      float s = q.sep;
      if (!push) s += h * dot(c.n, B.vint + cross(B.wint, q.rB) - A.vint - cross(A.wint, q.rA));
      float bias = 0, ms = 1, is = 0;
      if (s > 0) bias = s * inv_h;  // not touching yet: let it close exactly this gap
      else if (push) {
        bias = std::max(push_rate * std::min(0.0f, s + cfg.slop), -cfg.max_pushout);
        ms = mass_scale; is = impulse_scale;
      }
      float mass = q.mN;
      if (one_sided) {
        float k2 = imA + imB + fa * dot(cross(q.rA, c.n), q.aN) + fb * dot(cross(q.rB, c.n), q.bN);
        mass = k2 > 0 ? 1.0f / k2 : 0.0f;
      }
      float jn = std::max(q.jn - mass * ms * (vn + bias) - is * q.jn, 0.0f), dj = jn - q.jn;
      q.jn = jn;
      if (jn > q.jmax) q.jmax = jn;
      Vec3 P = c.n * dj;
      vA -= P * imA; wA -= q.aN * (dj * fa);
      vB += P * imB; wB += q.bN * (dj * fb);
    }
    if (fa != 0) { A.vel = vA; A.ang = wA; }
    if (fb != 0) { B.vel = vB; B.ang = wB; }
  }

  // Friction at every point of one contact, limited by the friction coefficient times the normal
  // impulse there. fa and fb are 1, or 0 for a body that is held still.
  void solve_friction(detail::Contact& c, float fa, float fb) {
    Body& A = bodies[(size_t)c.a];
    Body& B = bodies[(size_t)c.b];
    Vec3 vA = A.vel, wA = A.ang, vB = B.vel, wB = B.ang;
    const float imA = A.inv_mass * fa, imB = B.inv_mass * fb;
    const bool one_sided = fa == 0 || fb == 0;
    // A held body counts as standing still, not merely as heavy: otherwise whatever lies on it would
    // copy its leftover speed at no cost, and a tall wall would be swung about by its lowest bricks.
    if (fa == 0 && A.motion == Motion::Dynamic) { vA = Vec3(0); wA = Vec3(0); }
    if (fb == 0 && B.motion == Motion::Dynamic) { vB = Vec3(0); wB = Vec3(0); }
    for (int k = 0; k < c.count; ++k) {
      detail::CPoint& q = c.pt[k];
      Vec3 dv = vB + cross(wB, q.rB) - vA - cross(wA, q.rA);
      float mass = q.mT1;
      if (one_sided) {
        float k1 = imA + imB + fa * dot(cross(q.rA, c.t1), q.aT1) + fb * dot(cross(q.rB, c.t1), q.bT1);
        float k2 = imA + imB + fa * dot(cross(q.rA, c.t2), q.aT2) + fb * dot(cross(q.rB, c.t2), q.bT2);
        float kk = std::max(k1, k2);
        mass = kk > 0 ? 1.0f / kk : 0.0f;
      }
      // The limit holds for the friction of the sweeps and of the shock pass together (st1, st2 and
      // sn are whichever of the two is not being solved now), so a sliding body is never braked twice.
      float j1 = q.st1 + q.jt1 - mass * dot(dv, c.t1), j2 = q.st2 + q.jt2 - mass * dot(dv, c.t2);
      float limit = c.mu * (q.jn + q.sn), len2 = j1 * j1 + j2 * j2;
      if (len2 > limit * limit) { float s = limit / std::sqrt(len2); j1 *= s; j2 *= s; }
      j1 -= q.st1; j2 -= q.st2;
      float d1 = j1 - q.jt1, d2 = j2 - q.jt2;
      q.jt1 = j1; q.jt2 = j2;
      Vec3 P = c.t1 * d1 + c.t2 * d2;
      vA -= P * imA; wA -= (q.aT1 * d1 + q.aT2 * d2) * fa;
      vB += P * imB; wB += (q.bT1 * d1 + q.bT2 * d2) * fb;
    }
    if (fa != 0) { A.vel = vA; A.ang = wA; }
    if (fb != 0) { B.vel = vB; B.ang = wB; }
  }

  // One pass over every contact: friction first, then the normal, which matters more.
  void sweep(bool push, bool backward) {
    const int nc = (int)contacts.size();
    for (int ci = 0; ci < nc; ++ci) {
      detail::Contact& c = contacts[(size_t)(backward ? nc - 1 - ci : ci)];
      if (!c.active) continue;
      solve_friction(c, 1, 1);
      solve_normal(c, push, 1, 1, backward);
    }
  }

  // What holds tall walls up: shock propagation (Guendelman, Bridson and Fedkiw 2003). Bodies are
  // visited from the lowest upward. Each is brought to rest on whatever is under it, with those
  // supports held still; they were visited earlier, so they are already at rest, and one pass
  // settles a stack however tall it is. The ordinary sweeps before this share momentum properly
  // between the bodies; this pass only removes the closing speed they left over.
  void shock_pass(bool push) {
    for (int bi : support_order) {
      const Body& body = bodies[(size_t)bi];
      // Only what is nearly at rest is steadied. A body that arrives at speed, or one that lies on
      // something moving, is left to the sweeps, which share momentum between the two properly;
      // holding a moving support still would hand its speed to whatever is on it, whatever it weighs.
      if (body.asleep || !body.quiet) continue;
      int first = support_first[(size_t)bi], last = support_first[(size_t)bi + 1];
      shock_use.clear();
      for (int k = first; k < last; ++k) {
        detail::Contact& c = contacts[(size_t)support_list[(size_t)k]];
        const Body& under = bodies[(size_t)(c.b == bi ? c.a : c.b)];
        if (c.active && under.quiet) shock_use.push_back(support_list[(size_t)k]);
      }
      for (int ci : shock_use) swap_shock(contacts[(size_t)ci]);
      const float r2 = sqr(body.radius());
      const int rounds = push ? cfg.shock_iterations : cfg.shock_relax_iterations;
      for (int it = 0; it < rounds; ++it) {
        Vec3 v0 = body.vel, w0 = body.ang;
        for (int ci : shock_use) {
          detail::Contact& c = contacts[(size_t)ci];
          bool b_rests = c.b == bi;
          solve_friction(c, b_rests ? 0.0f : 1.0f, b_rests ? 1.0f : 0.0f);
          solve_normal(c, push, b_rests ? 0.0f : 1.0f, b_rests ? 1.0f : 0.0f, (it & 1) != 0);
        }
        // Once a round changes the body's speed by less than 0.02 mm/s it has nothing left to do.
        if (length2(body.vel - v0) + length2(body.ang - w0) * r2 < sqr(2e-5f)) break;
      }
      for (int ci : shock_use) swap_shock(contacts[(size_t)ci]);
    }
  }
  // The shock pass pushes on one body only, so its impulses are not a pair of equal and opposite
  // ones. They are kept in their own sums (sn, st1, st2), swapped in for the pass and out after it.
  // Were they added to jn and jt, the next warm start would apply them to both bodies, and that
  // feedback grows: it is what made a ten-box stack creep and a tall wall fly apart.
  static void swap_shock(detail::Contact& c) {
    for (int k = 0; k < c.count; ++k) {
      detail::CPoint& q = c.pt[k];
      std::swap(q.jn, q.sn); std::swap(q.jt1, q.st1); std::swap(q.jt2, q.st2);
    }
  }
};

// Simulate, or read the result from `path` if a bake of this exact world is already there.
inline Bake bake_cached(World& w, double seconds, const std::string& path) {
  Bake b;
  if (b.load(path) && b.fingerprint == w.fingerprint(seconds) && b.bodies() == w.size()) return b;
  b = w.simulate(seconds);
  b.save(path);
  return b;
}

// ---------------------------------------------------------------------------------------------
// Builders. Sizes are full sizes: x along the row, y up, z through the wall.
// ---------------------------------------------------------------------------------------------
struct WallSpec {
  Vec3 origin{0, 0, 0};          // middle of the wall's foot
  float yaw = 0;                 // turn about +Y; at 0 the wall runs along X
  int bricks = 10, rows = 8;
  Vec3 brick{0.4f, 0.2f, 0.2f};
  float gap = 0.003f;            // between bricks along a row; keep it above Settings::margin
  bool flush_ends = true;        // half bricks finish every other row, so the ends are straight;
                                 // false leaves those rows one brick short, stepped in at both ends
  float density = 1800, friction = 0.7f, restitution = 0.05f;
};

inline int add_brick(World& w, Vec3 half, Vec3 pos, Quat rot, float density, float friction, float restitution) {
  int i = w.add_box(half, pos, rot, density);
  w[i].friction = friction; w[i].restitution = restitution;
  return i;
}
// The wall, tower, pyramid and domino builders leave their bodies asleep: a structure built at rest
// stays exactly where it was put, at no cost, until something awake touches it or a push or blast
// reaches it. wake() starts it at once instead; rest() puts a group to sleep.
inline void wake(World& w, Group g) {
  for (int i = g.first; i < g.end(); ++i) { w[i].asleep = false; w[i].sleep_time = 0; }
}
inline void rest(World& w, Group g) {
  for (int i = g.first; i < g.end(); ++i)
    if (w[i].motion == Motion::Dynamic) { w[i].asleep = true; w[i].vel = Vec3(0); w[i].ang = Vec3(0); }
}

// A wall in running bond: every row is shifted half a brick from the one below.
inline Group wall(World& w, const WallSpec& s) {
  Group gr; gr.first = w.size();
  Quat rot = Quat::axis_angle(Vec3(0, 1, 0), s.yaw);
  Vec3 along = rotate(rot, Vec3(1, 0, 0));
  float pitch = s.brick.x + s.gap, width = s.bricks * s.brick.x + (s.bricks - 1) * s.gap;
  Vec3 half = s.brick * 0.5f;
  for (int r = 0; r < s.rows; ++r) {
    Vec3 base = s.origin + Vec3(0, half.y + r * s.brick.y, 0);
    if (r % 2 == 0) {
      for (int i = 0; i < s.bricks; ++i)
        add_brick(w, half, base + along * (-0.5f * width + half.x + i * pitch), rot, s.density, s.friction, s.restitution);
    } else if (s.flush_ends) {
      float lh = 0.5f * (s.brick.x - s.gap);
      Vec3 hh(0.5f * lh, half.y, half.z);
      add_brick(w, hh, base + along * (-0.5f * width + 0.5f * lh), rot, s.density, s.friction, s.restitution);
      for (int i = 0; i + 1 < s.bricks; ++i)
        add_brick(w, half, base + along * (-0.5f * width + lh + s.gap + half.x + i * pitch), rot, s.density, s.friction, s.restitution);
      add_brick(w, hh, base + along * (0.5f * width - 0.5f * lh), rot, s.density, s.friction, s.restitution);
    } else {
      for (int i = 0; i + 1 < s.bricks; ++i)
        add_brick(w, half, base + along * (-0.5f * width + half.x + 0.5f * pitch + i * pitch), rot, s.density, s.friction, s.restitution);
    }
  }
  gr.count = w.size() - gr.first;
  rest(w, gr);
  return gr;
}

// A round tower: rings of `per_ring` bricks, each ring turned half a brick from the one below.
// The radius follows from the brick length. `centre` is the middle of the foot.
inline Group tower(World& w, Vec3 centre, int per_ring, int rings, Vec3 brick = Vec3(0.4f, 0.2f, 0.2f),
                   float density = 1800, float friction = 0.7f, float gap = 0.004f) {
  Group gr; gr.first = w.size();
  per_ring = std::max(per_ring, 3);
  float inner = (brick.x + gap) / (2.0f * std::tan(PI / (float)per_ring)), radius = inner + 0.5f * brick.z;
  for (int r = 0; r < rings; ++r)
    for (int i = 0; i < per_ring; ++i) {
      float a = TAU * ((float)i + (r % 2 ? 0.5f : 0.0f)) / (float)per_ring;
      Vec3 pos = centre + Vec3(std::cos(a) * radius, 0.5f * brick.y + r * brick.y, std::sin(a) * radius);
      add_brick(w, brick * 0.5f, pos, Quat::axis_angle(Vec3(0, 1, 0), -(a + PI * 0.5f)), density, friction, 0.05f);
    }
  gr.count = w.size() - gr.first;
  rest(w, gr);
  return gr;
}

// A pyramid of boxes. Flat (a triangle of rows along X) or square (layers that shrink by one each way).
inline Group pyramid(World& w, Vec3 centre, int base, Vec3 box = Vec3(0.3f), bool square = false,
                     float density = 1000, float friction = 0.6f, float gap = 0.004f) {
  Group gr; gr.first = w.size();
  Vec3 half = box * 0.5f;
  for (int r = 0; r < base; ++r) {
    int m = base - r;
    for (int j = 0; j < (square ? m : 1); ++j)
      for (int i = 0; i < m; ++i) {
        Vec3 pos = centre + Vec3((i - 0.5f * (m - 1)) * (box.x + gap), half.y + r * box.y,
                                 square ? (j - 0.5f * (m - 1)) * (box.z + gap) : 0.0f);
        add_brick(w, half, pos, Quat(), density, friction, 0.05f);
      }
  }
  gr.count = w.size() - gr.first;
  rest(w, gr);
  return gr;
}

// Dominoes standing in a line from `start` along `dir`. size is (thickness, height, width).
// Tip the first one with World::impulse_at near its top.
inline Group dominoes(World& w, Vec3 start, Vec3 dir, int count, Vec3 size = Vec3(0.012f, 0.1f, 0.05f),
                      float spacing = 0.055f, float density = 900, float friction = 0.5f) {
  Group gr; gr.first = w.size();
  dir = normalize(Vec3(dir.x, 0, dir.z));
  if (length2(dir) == 0) dir = Vec3(1, 0, 0);
  Quat rot = Quat::axis_angle(Vec3(0, 1, 0), std::atan2(-dir.z, dir.x));
  for (int i = 0; i < count; ++i)
    add_brick(w, size * 0.5f, start + dir * (spacing * i) + Vec3(0, 0.5f * size.y, 0), rot, density, friction, 0.0f);
  gr.count = w.size() - gr.first;
  rest(w, gr);
  return gr;
}

// A loose heap: `count` boxes of random size and rotation, set out in the air above `centre` in
// layers `spread` metres wide so that none overlap, ready to fall and settle.
inline Group pile(World& w, Vec3 centre, int count, float min_half, float max_half, uint32_t seed, float spread = 1.0f,
                  float density = 1000, float friction = 0.6f) {
  Group gr; gr.first = w.size();
  float cell = 3.6f * max_half;
  int side = std::max(1, (int)(spread / cell));
  Rng rng = rng_for(seed, 0x51de);
  for (int i = 0; i < count; ++i) {
    int layer = i / (side * side), k = i % (side * side);
    Vec3 pos = centre + Vec3(((k % side) - 0.5f * (side - 1)) * cell, (layer + 0.5f) * cell, ((k / side) - 0.5f * (side - 1)) * cell);
    Vec3 half(rng.range(min_half, max_half), rng.range(min_half, max_half), rng.range(min_half, max_half));
    Quat rot = Quat::axis_angle(sample_sphere(rng.v2()), rng.range(0.0f, TAU));
    add_brick(w, half, pos, rot, density, friction, 0.1f);
  }
  gr.count = w.size() - gr.first;
  return gr;
}

// ---------------------------------------------------------------------------------------------
// Scene glue
// ---------------------------------------------------------------------------------------------
// How a run of bodies should look. Objects are named "<prefix>.0007" by body number within the run.
struct Dress {
  std::string prefix = "rb";
  std::vector<int> materials;      // material numbers; a body takes one by its number, so a wall can vary
  std::vector<Vec3> guide_colors;  // guide colours, display-referred; chosen the same way
  bool vary = true;                // true: spread the choices at random (fixed by seed); false: in turn
  uint32_t seed = 1;
  int sphere_segments = 32;
};

// Adds one object per body of the group to the scene (planes have none) and remembers which in
// the bake, so apply() can move them. Bodies of the same shape and size share a mesh.
inline void add_objects(Scene& scene, Bake& bake, Group group, const Dress& dress) {
  struct Made { int shape; Vec3 half; int mesh; };
  std::vector<Made> made;
  int fallback = -1;
  if ((int)bake.object.size() != bake.bodies()) bake.object.assign((size_t)bake.bodies(), -1);
  for (int i = group.first; i < group.end() && i < bake.bodies(); ++i) {
    const Bake::Info& in = bake.info[(size_t)i];
    if (in.shape == (int32_t)Shape::Plane) continue;
    int mesh = -1;
    for (const Made& m : made) if (m.shape == in.shape && m.half == in.half) { mesh = m.mesh; break; }
    if (mesh < 0) {
      mesh = scene.add_mesh(in.shape == (int32_t)Shape::Sphere
                                ? shape::sphere(in.half.x, dress.sphere_segments, dress.sphere_segments / 2)
                                : shape::box(in.half));
      made.push_back({in.shape, in.half, mesh});
    }
    int k = i - group.first;
    uint32_t pick = dress.vary ? hash4(dress.seed, (uint32_t)k) : (uint32_t)k;
    int material;
    if (!dress.materials.empty()) material = dress.materials[pick % dress.materials.size()];
    else {
      if (fallback < 0) fallback = scene.add_material(Material::diffuse(Vec3(0.6f, 0.6f, 0.6f)));
      material = fallback;
    }
    int ob = scene.add(strf("%s.%04d", dress.prefix.c_str(), k), mesh, material, bake.pose(i, 0));
    if (!dress.guide_colors.empty()) scene.objects[(size_t)ob].guide_color = dress.guide_colors[pick % dress.guide_colors.size()];
    scene.objects[(size_t)ob].tag = in.tag;
    bake.object[(size_t)i] = ob;
  }
}
inline void add_objects(Scene& scene, Bake& bake, const Dress& dress) {
  Group all; all.first = 0; all.count = bake.bodies();
  add_objects(scene, bake, all, dress);
}

// Moves every object added by add_objects to where its body is at time t. The film driver calls
// the scene twice per frame and fills xf_end itself, so this sets xf only.
inline void apply(Scene& scene, const Bake& bake, double t) {
  for (int i = 0; i < bake.bodies() && i < (int)bake.object.size(); ++i) {
    int ob = bake.object[(size_t)i];
    if (ob >= 0 && ob < (int)scene.objects.size()) scene.objects[(size_t)ob].xf = bake.pose(i, t);
  }
}

// ---------------------------------------------------------------------------------------------
// Particles: dust, chips, sparks. Each particle's whole flight is worked out when it is added
// (arcs under gravity and air drag, joined at each bounce), so its state at any time is a formula.
// ---------------------------------------------------------------------------------------------
struct Particles {
  struct Arc { float t; Vec3 p, v; };  // from time t the particle flies from p with velocity v
  struct P {
    float t0 = 0, life = 1, size = 0.02f;
    uint32_t seed = 0;
    int first = 0, arcs = 0;
    bool rests = false;                // the last arc is the particle lying still
  };
  Vec3 gravity{0, -9.81f, 0};
  float drag = 0.5f;          // air drag per second: speed decays as exp(-drag * t)
  bool ground = true;
  float ground_y = 0;
  float bounce = 0.35f;       // fraction of vertical speed kept at each bounce
  float grip = 0.6f;          // fraction of sideways speed kept at each bounce
  int max_bounces = 3;
  std::vector<P> parts;
  std::vector<Arc> arcs;

  int size() const { return (int)parts.size(); }

  Vec3 arc_pos(const Arc& a, float tau) const {
    if (drag < 1e-4f) return a.p + a.v * tau + gravity * (0.5f * tau * tau);
    Vec3 vt = gravity / drag;
    return a.p + vt * tau + (a.v - vt) * ((1.0f - std::exp(-drag * tau)) / drag);
  }
  Vec3 arc_vel(const Arc& a, float tau) const {
    if (drag < 1e-4f) return a.v + gravity * tau;
    Vec3 vt = gravity / drag;
    return vt + (a.v - vt) * std::exp(-drag * tau);
  }

  // Add one particle born at time t. Set gravity, drag and the ground before adding.
  void add(double t, Vec3 p, Vec3 v, float life, float size_, uint32_t seed) {
    P part;
    part.t0 = (float)t; part.life = life; part.size = size_; part.seed = seed; part.first = (int)arcs.size();
    Arc a{(float)t, p, v};
    float floor_y = ground_y + 0.5f * size_, end = (float)t + life;
    for (int b = 0;; ++b) {
      arcs.push_back(a);
      if (!ground || gravity.y >= 0 || a.t >= end) break;
      // Find when this arc reaches the floor: step forward until it is below, then halve the bracket.
      float lo = 0, hi = 0.02f, limit = end - a.t;
      while (hi < limit && arc_pos(a, hi).y > floor_y) { lo = hi; hi *= 2; }
      if (arc_pos(a, std::min(hi, limit)).y > floor_y) break;  // still in the air when it dies
      hi = std::min(hi, limit);
      for (int k = 0; k < 30; ++k) { float mid = 0.5f * (lo + hi); (arc_pos(a, mid).y > floor_y ? lo : hi) = mid; }
      Vec3 hp = arc_pos(a, hi), hv = arc_vel(a, hi);
      hp.y = floor_y;
      Arc nx{a.t + hi, hp, Vec3(hv.x * grip, -hv.y * bounce, hv.z * grip)};
      if (b >= max_bounces || nx.v.y < 0.25f) {
        nx.v = Vec3(0);
        arcs.push_back(nx);
        part.rests = true;
        break;
      }
      a = nx;
    }
    part.arcs = (int)arcs.size() - part.first;
    parts.push_back(part);
  }

  bool alive(int i, double t) const {
    const P& p = parts[(size_t)i];
    return t >= (double)p.t0 && t <= (double)p.t0 + (double)p.life;
  }
  // Position and velocity at time t. Returns false if the particle is not alive then.
  bool state(int i, double t, Vec3& pos, Vec3& vel) const {
    if (!alive(i, t)) return false;
    const P& p = parts[(size_t)i];
    int k = p.arcs - 1;
    while (k > 0 && (double)arcs[(size_t)(p.first + k)].t > t) --k;
    const Arc& a = arcs[(size_t)(p.first + k)];
    if (p.rests && k == p.arcs - 1) { pos = a.p; vel = Vec3(0); return true; }
    float tau = (float)(t - (double)a.t);
    pos = arc_pos(a, tau); vel = arc_vel(a, tau);
    return true;
  }
  // Size at time t: grows quickly at birth and shrinks away over the last fifth of its life.
  float scale(int i, double t) const {
    const P& p = parts[(size_t)i];
    float u = (float)((t - (double)p.t0) / (double)std::max(p.life, 1e-6f));
    if (u < 0 || u > 1) return 0;
    return p.size * smoothstep(0.0f, 0.04f, u) * (1.0f - smoothstep(0.8f, 1.0f, u));
  }
  // Object-to-world matrix of particle i at time t: a unit shape scaled, tumbling while it flies.
  Mat4 matrix(int i, double t) const {
    Vec3 pos, vel;
    if (!state(i, t, pos, vel)) return Mat4::scale(0.0f);
    const P& p = parts[(size_t)i];
    double flying = p.rests ? std::min(t, (double)arcs[(size_t)(p.first + p.arcs - 1)].t) : t;
    Vec3 axis = sample_sphere(Vec2(hash01(p.seed, 1), hash01(p.seed, 2)));
    float angle = TAU * hash01(p.seed, 3) + (2.0f + 10.0f * hash01(p.seed, 4)) * (float)(flying - (double)p.t0);
    return Mat4::trs(pos, Quat::axis_angle(axis, angle), Vec3(scale(i, t)));
  }
};

struct EmitStyle {
  float speed_min = 1, speed_max = 3;        // m/s
  float spread = 0.6f;                       // half angle of the cone around the direction, radians
  float life_min = 1, life_max = 2;          // seconds
  float size_min = 0.01f, size_max = 0.03f;  // metres
  float jitter = 0;                          // random offset of the birth place, metres
};

// `count` particles from one place at one time, thrown in a cone around `dir`.
inline void emit_burst(Particles& ps, double t, Vec3 pos, Vec3 dir, int count, const EmitStyle& st, uint32_t seed) {
  Onb frame(length2(dir) > 0 ? normalize(dir) : Vec3(0, 1, 0));
  for (int i = 0; i < count; ++i) {
    Rng r = rng_for(seed, (uint32_t)i, 0x9a7);
    Vec3 d = frame.to_world(sample_cone(r.v2(), std::cos(st.spread)));
    Vec3 off = sample_sphere(r.v2()) * (st.jitter * r.f());
    float speed = r.range(st.speed_min, st.speed_max), life = r.range(st.life_min, st.life_max);
    ps.add(t, pos + off, d * speed, life, r.range(st.size_min, st.size_max), hash4(seed, (uint32_t)i, 7));
  }
}
// A steady source: `rate` particles per second between t0 and t1, born anywhere in `region`,
// moving along `dir` within the style's cone.
inline void emit_region(Particles& ps, double t0, double t1, float rate, const Aabb& region, Vec3 dir, const EmitStyle& st,
                        uint32_t seed) {
  int count = (int)std::max(0.0, (t1 - t0) * (double)rate);
  Onb frame(length2(dir) > 0 ? normalize(dir) : Vec3(0, 1, 0));
  for (int i = 0; i < count; ++i) {
    Rng r = rng_for(seed, (uint32_t)i, 0x4e6);
    double t = t0 + (t1 - t0) * ((double)i + (double)r.f()) / (double)count;
    Vec3 u = r.v3();
    Vec3 pos = region.lo + (region.hi - region.lo) * u;
    Vec3 d = frame.to_world(sample_cone(r.v2(), std::cos(st.spread)));
    float speed = r.range(st.speed_min, st.speed_max), life = r.range(st.life_min, st.life_max);
    ps.add(t, pos, d * speed, life, r.range(st.size_min, st.size_max), hash4(seed, (uint32_t)i, 8));
  }
}
// Dust and chips from impacts: each event harder than `min_impulse` throws up particles, more for a
// harder hit (`per_impulse` particles per newton second, at most `max_each`), faster for a faster one.
inline void emit_from_events(Particles& ps, const std::vector<ContactEvent>& events, float per_impulse, int max_each,
                             const EmitStyle& st, uint32_t seed, float min_impulse = 0) {
  for (size_t e = 0; e < events.size(); ++e) {
    const ContactEvent& ev = events[e];
    if (ev.impulse < min_impulse) continue;
    int count = std::min(max_each, (int)(ev.impulse * per_impulse));
    EmitStyle s = st;
    float k = clampf(ev.speed / 3.0f, 0.3f, 2.0f);
    s.speed_min *= k; s.speed_max *= k;
    emit_burst(ps, ev.time, ev.point + Vec3(0, st.size_max, 0), Vec3(0, 1, 0), count, s, hash4(seed, (uint32_t)e, 3));
  }
}

// All live particles at time t as one mesh of small cubes (or four-sided chips), ready to render.
inline Mesh particles_mesh(const Particles& ps, double t, bool chips = false) {
  Mesh unit = chips ? shape::cone(0.6f, 0.0f, 1.0f, 3, true) : shape::box(Vec3(0.5f));
  Mesh out;
  for (int i = 0; i < ps.size(); ++i) {
    if (!ps.alive(i, t) || ps.scale(i, t) <= 0) continue;
    Mat4 M = ps.matrix(i, t);
    Mat4 R = Mat4::rotate(Quat());
    float s = ps.scale(i, t);
    for (int r = 0; r < 3; ++r) for (int c = 0; c < 3; ++c) R.m[r][c] = M.m[r][c] / s;
    uint32_t base = (uint32_t)out.p.size();
    for (const Vec3& v : unit.p) out.p.push_back(xf_point(M, v));
    for (const Vec3& v : unit.n) out.n.push_back(xf_dir(R, v));
    for (uint32_t k : unit.idx) out.idx.push_back(base + k);
  }
  return out;
}
// One object that holds every particle. Returns its object number.
inline int add_particles_mesh(Scene& scene, const std::string& name, int material) {
  return scene.add(name, scene.add_mesh(Mesh()), material);
}
// Rebuilds that object's mesh for time t. The mesh version rises so cached acceleration data is rebuilt.
inline void apply_particles_mesh(Scene& scene, int object, const Particles& ps, double t, bool chips = false) {
  Mesh& m = *scene.meshes[(size_t)scene.objects[(size_t)object].mesh];
  uint64_t version = m.version;
  m = particles_mesh(ps, t, chips);
  m.version = version + 1;
}
// One small object per particle instead, all sharing a unit cube. These get motion blur from the
// film driver, which a rebuilt mesh does not. Returns the group of scene objects.
inline Group add_particle_objects(Scene& scene, const Particles& ps, int material, const std::string& prefix = "p",
                                  Vec3 guide_color = Vec3(-1, -1, -1)) {
  Group gr; gr.first = (int)scene.objects.size(); gr.count = ps.size();
  int mesh = scene.add_mesh(shape::box(Vec3(0.5f)));
  for (int i = 0; i < ps.size(); ++i) {
    int ob = scene.add(strf("%s.%05d", prefix.c_str(), i), mesh, material, Mat4::scale(0.0f));
    scene.objects[(size_t)ob].guide_color = guide_color;
    scene.objects[(size_t)ob].visible = false;
  }
  return gr;
}
inline void apply_particle_objects(Scene& scene, Group objects, const Particles& ps, double t) {
  for (int i = 0; i < objects.count && i < ps.size(); ++i) {
    Object& ob = scene.objects[(size_t)(objects.first + i)];
    ob.visible = ps.alive(i, t) && ps.scale(i, t) > 0;
    if (ob.visible) ob.xf = ps.matrix(i, t);
  }
}


// ---------------------------------------------------------------------------------------------
// Masonry: a structure that is bonded until it fails, built of bodies that can break into pieces.
//
// The builders above make dry-stacked walls: every brick is loose from the first step, so a blow
// spills them like toy blocks. Mortar is different. A mortared wall is one solid until a joint
// fails, and then only what the failure frees can move. Masonry models that on top of a World:
//
//   lk::rigid::Masonry wall;                        // settings in wall.spec
//   int u = wall.add_unit(w, half, centre);         // a brick, or a block of several: fixed in place
//   wall.add_piece(w, u, piece_half, local_centre); // optional: what the unit becomes if it breaks
//   wall.units[u].anchor = true;                    // optional: this unit never comes loose
//   wall.bond(w);                                   // mortar every pair of touching faces
//   wall.bonds[k].strength *= 0.2f;                 // optional: a joint that is already cracked
//   lk::rigid::Bake bake = wall.simulate(w, 6.0);   // or wall.bake_cached(w, 6.0, "cache/wall.bake")
//   lk::Mat4 d = wall.motion(bake, u, piece, t);    // carries the standing unit to where it is at t
//
// A unit is a fixed body until one of three things frees it:
//   a blow     a kinematic body (the striker) touches it, and everything in line behind it; the
//              shock of the first touch breaks the joints around, weak ones farther out than
//              strong ones, and what that leaves unattached is thrown outward a little
//   a cut      its last unbroken path of joints to the ground or to an anchor is gone
//   gravity    too little of its underside rests on units that are themselves carried: it hangs on
//              its remaining joints for a moment and then lets go, alone or (spec.clump) with the
//              clump of sound work it is part of
// A freed unit is an ordinary dynamic body. If it has pieces and is then hit hard enough, it is
// taken away and its pieces take its place, moving as it moved. Pieces wait far off until then.
// Everything is decided by the spec's seed: the same inputs give the same bytes.
// ---------------------------------------------------------------------------------------------
namespace detail {
// Smooth noise in [-1, 1] with one bump per unit: lays out the patches of good and poor mortar.
inline float patch_noise(Vec3 p, uint32_t seed) {
  Vec3 f(std::floor(p.x), std::floor(p.y), std::floor(p.z));
  int ix = (int)f.x, iy = (int)f.y, iz = (int)f.z;
  Vec3 t = p - f;
  t = t * t * (Vec3(3.0f) - t * 2.0f);
  float v = 0;
  for (int k = 0; k < 8; ++k) {
    int dx = k & 1, dy = (k >> 1) & 1, dz = (k >> 2) & 1;
    float wt = (dx ? t.x : 1 - t.x) * (dy ? t.y : 1 - t.y) * (dz ? t.z : 1 - t.z);
    v += wt * (2.0f * hash01((uint32_t)(ix + dx), (uint32_t)(iy + dy), (uint32_t)(iz + dz), seed) - 1.0f);
  }
  return v;
}
}  // namespace detail

// World::simulate with a call before every step. `before(world)` may free bodies, move them or
// change their kind; it must not add or remove any.
template <class F> inline Bake simulate_each(World& w, double seconds, F&& before) {
  Bake bake;
  bake.dt = w.cfg.dt;
  bake.fingerprint = w.fingerprint(seconds);
  int n = w.size();
  bake.info.resize((size_t)n); bake.key_step.resize((size_t)n); bake.key_pose.resize((size_t)n);
  bake.object.assign((size_t)n, -1);
  for (int i = 0; i < n; ++i) {
    const Body& b = w[i];
    Bake::Info& in = bake.info[(size_t)i];
    in.shape = (int32_t)b.shape; in.motion = (int32_t)b.motion; in.half = b.half; in.tag = b.tag;
    Pose p; p.p = b.pos; p.q = b.rot;
    if (b.motion == Motion::Kinematic && b.path) { p = b.path(w.time); p.q = normalize(p.q); }
    bake.key_step[(size_t)i].push_back(0); bake.key_pose[(size_t)i].push_back(p);
  }
  size_t first_event = w.events.size();
  double t0 = w.time;
  int total = std::max(0, (int)std::ceil(seconds / (double)w.cfg.dt - 1e-6));
  for (int s = 1; s <= total; ++s) {
    before(w);
    w.step();
    for (int i = 0; i < n; ++i) {
      const Body& b = w[i];
      Pose p; p.p = b.pos; p.q = b.rot;
      if (!same_pose(p, bake.key_pose[(size_t)i].back())) {
        bake.key_step[(size_t)i].push_back((uint32_t)s); bake.key_pose[(size_t)i].push_back(p);
      }
    }
  }
  bake.steps = total;
  bake.events.assign(w.events.begin() + (long)first_event, w.events.end());
  for (ContactEvent& e : bake.events) e.time -= (float)t0;
  return bake;
}

struct MasonrySpec {
  Quat frame{};                  // the structure's own axes; units are boxes that lie along them (any quarter turn)
  float ground_y = 0;            // a unit that stands on this height is founded: it needs nothing under it
  float join = 0.006f;           // faces nearer than this are mortared together, metres
  uint32_t seed = 1;
  // Mortar. Strength is relative; 1 is the average joint.
  float spread = 0.5f;           // how far one joint may differ from the next: 0 none, 1 from nothing to double
  float patch = 0.7f;            // metres across one patch of better or poorer mortar
  float patch_depth = 0.6f;      // how much a patch changes the strength of its joints
  // A blow.
  float strike_speed = 1.0f;     // a kinematic body slower than this passes through fixed units without harm, m/s
  float punch_depth = 0.25f;     // what lies within this distance behind a struck unit, along the blow, is freed with it
  float shock_radius = 1.0f;     // average joints fail within this distance of the first touch, metres...
  float shock_speed = 8.0f;      // ...for a blow at this speed; the distance grows in proportion
  float bulge = 0.25f;           // units the shock leaves unattached start with this share of the striker's
                                 // speed where it struck, falling to none at the edge of the shock
  // Gravity.
  float support_lo = 0.25f;      // the share of its underside a unit needs to have carried lies between these
  float support_hi = 0.7f;       // two, by patch: in running bond a brick over a gap has half
  float hang_seconds = 0.35f;    // an uncarried unit still joined to its neighbours hangs for about this long
  float hang_forever = 0.05f;    // share of such units whose joint to a carried neighbour holds for good
  float loosen = 0;              // metres taken off each upright side of a unit as it comes loose, and off its
                                 // pieces as they part: the room its lost mortar leaves. Without it a row of
                                 // loose bricks over a gap wedges between its neighbours and stands
  float topple = 0;              // m/s: units freed by a cut or by gravity after a blow start with about this
                                 // speed the way the blow went, so what stood over a hole falls out of the
                                 // wall and does not wedge in it as a row of loose bricks
  float clump = 0;               // metres across one clump of sound work. When a hanging unit lets go, the units
                                 // of its clump that are joined to it and are not carried either let go in the
                                 // same step and with the same push, so what overhangs comes away several courses
                                 // at a time and parts where it lands. 0: every unit lets go on its own
  // Breaking.
  float break_lo = 3.5f;         // each unit with pieces breaks at an impact speed of its own between
  float break_hi = 9.0f;         // these two, m/s
  float scatter = 0.6f;          // m/s at which the pieces of a broken unit part
  float strike_break = 0.5f;     // share of the units with pieces that break at once when the striker itself hits them
  // Where pieces wait before their unit breaks, and where a broken unit goes: a row of places, one
  // per body, far from the action. Run it along the structure's length so the broad phase is not misled.
  Vec3 park{0, 0, 4000.0f};
  Vec3 park_step{0, 0, 3.0f};
};

struct Masonry {
  enum State : uint8_t { Fixed = 0, Loose = 1, Broken = 2 };
  enum Cause : uint8_t { None = 0, Struck = 1, Shaken = 2, Cut = 3, Hung = 4 };
  struct Unit {
    int body = -1;
    int first_piece = 0, pieces = 0;  // its pieces are pieces[first_piece .. first_piece + pieces)
    bool anchor = false;         // never comes loose, and carries whatever is joined to it
    Pose rest;                   // where it stands
    Vec3 lo, hi;                 // its box along the structure's axes (set by bond)
    // Set by bond() from the spec; change them afterwards to overrule it.
    float need = 0.5f;           // share of the underside that must rest on carried units
    float tough = 6.0f;          // impact speed that breaks it into its pieces, m/s
    float delay = 0.3f;          // how long it hangs once nothing carries it, seconds
    float scatter = 1.0f;        // multiplies MasonrySpec::scatter for this unit's pieces
    bool holds = false;          // its joints hold it up for good, as long as one is to a carried unit
    // State while simulating.
    uint8_t state = Fixed, cause = None;
    bool founded = false, carried = true, held = false;
    double hang_at = -1;         // when it lets go, or -1
    double release_time = -1, break_time = -1;
  };
  struct Piece {
    int unit = -1, body = -1;
    Pose local;                  // in the unit's own frame
    Pose rest;                   // in the world, while the unit stands
  };
  struct Bond {
    int a = -1, b = -1;          // units; for a bed joint a is the lower
    int axis = 0;                // structure axis the joint faces along: 1 is a bed joint
    float area = 0;              // square metres
    float strength = 1;          // relative
    Vec3 at{0, 0, 0};            // its middle, structure axes
    bool broken = false;
  };
  struct Blow {
    double time = 0;
    Vec3 point{0, 0, 0};         // world
    Vec3 velocity{0, 0, 0};      // of the striker
    int striker = -1;
  };

  MasonrySpec spec;
  std::vector<Unit> units;
  std::vector<Piece> pieces;
  std::vector<Bond> bonds;
  std::vector<Blow> blows;          // every first touch of a striker, in time order
  std::vector<int> unit_of;         // per world body: the unit it is, or -1
  std::vector<int> piece_of;        // per world body: the piece it is, or -1
  std::vector<int> move_step, break_step;  // per unit, after read(): the bake step it first moved at and broke at, or -1
  int released = 0, broken = 0;     // counts so far

  // A unit: a box fixed in place until the structure fails around it. Returns its number.
  int add_unit(World& w, Vec3 half, Vec3 pos, Quat rot = Quat(), float density = 1800, float friction = 0.7f,
               float restitution = 0.05f) {
    int b = w.add_box(half, pos, rot, density);
    w[b].motion = Motion::Static; w[b].friction = friction; w[b].restitution = restitution;
    Unit u;
    u.body = b; u.rest.p = pos; u.rest.q = normalize(rot); u.first_piece = (int)pieces.size();
    units.push_back(u);
    return (int)units.size() - 1;
  }
  // A piece of the unit added last: a box given in the unit's own frame. Add all of a unit's
  // pieces before the next unit. Pieces should fill the unit without overlapping one another.
  int add_piece(World& w, int unit, Vec3 half, Vec3 local_pos, Quat local_rot = Quat()) {
    if (unit != (int)units.size() - 1) {
      std::fprintf(stderr, "lk: Masonry::add_piece wants the pieces of a unit before the next unit is added\n");
      std::abort();
    }
    Unit& u = units[(size_t)unit];
    float density = w[u.body].density, friction = w[u.body].friction, restitution = w[u.body].restitution;
    int b = w.add_box(half, spec.park + spec.park_step * (float)pieces.size(), Quat(), density);
    w[b].motion = Motion::Static; w[b].friction = friction; w[b].restitution = restitution;
    Piece p;
    p.unit = unit; p.body = b; p.local.p = local_pos; p.local.q = normalize(local_rot);
    p.rest.p = u.rest.p + rotate(u.rest.q, local_pos); p.rest.q = normalize(u.rest.q * p.local.q);
    pieces.push_back(p);
    ++u.pieces;
    return (int)pieces.size() - 1;
  }

  // Mortars every pair of units whose faces touch and works out what each unit needs. Call once,
  // after the last unit and before simulating.
  void bond(World& w) {
    const Quat inv = conjugate(normalize(spec.frame));
    const int n = (int)units.size();
    unit_of.assign((size_t)w.size(), -1); piece_of.assign((size_t)w.size(), -1);
    for (size_t k = 0; k < pieces.size(); ++k) piece_of[(size_t)pieces[k].body] = (int)k;
    const float cell = 1.0f / std::max(spec.patch, 1e-3f);
    for (int i = 0; i < n; ++i) {
      Unit& u = units[(size_t)i];
      const Body& b = w[u.body];
      unit_of[(size_t)u.body] = i;
      Vec3 c = rotate(inv, b.pos), e(0);
      for (int k = 0; k < 3; ++k) {
        Vec3 axis(0);
        axis[k] = 1;
        e += vabs(rotate(inv, rotate(b.rot, axis))) * b.half[k];
      }
      u.lo = c - e; u.hi = c + e;
      u.founded = u.lo.y <= spec.ground_y + spec.join;
      float n1 = smoothstep(-0.45f, 0.45f, detail::patch_noise(c * cell, spec.seed + 11u));
      u.need = lerp(spec.support_lo, spec.support_hi, saturate(n1 + 0.3f * (hash01(spec.seed, (uint32_t)i, 21u) - 0.5f)));
      u.tough = lerp(spec.break_lo, spec.break_hi, hash01(spec.seed, (uint32_t)i, 22u));
      float n2 = smoothstep(-0.45f, 0.45f, detail::patch_noise(c * (cell * 1.7f) + Vec3(31.7f, 5.1f, 13.3f), spec.seed + 12u));
      u.delay = spec.hang_seconds * (0.1f + 2.4f * n2 * n2);
      u.holds = hash01(spec.seed, (uint32_t)i, 23u) < spec.hang_forever;
    }
    // Clumps: each unit belongs to the nearest of a scatter of points, one to a cell of the clump's size.
    clump_id.clear();
    if (spec.clump > 0) {
      clump_id.resize((size_t)n);
      for (int i = 0; i < n; ++i) {
        Vec3 c = (units[(size_t)i].lo + units[(size_t)i].hi) * (0.5f / spec.clump);
        int cx = (int)std::floor(c.x), cy = (int)std::floor(c.y), cz = (int)std::floor(c.z);
        float best = 1e30f;
        for (int k = 0; k < 27; ++k) {
          int x = cx + k % 3 - 1, y = cy + (k / 3) % 3 - 1, z = cz + k / 9 - 1;
          Vec3 at((float)x + hash01((uint32_t)x, (uint32_t)y, (uint32_t)z, spec.seed + 51u),
                  (float)y + hash01((uint32_t)x, (uint32_t)y, (uint32_t)z, spec.seed + 52u),
                  (float)z + hash01((uint32_t)x, (uint32_t)y, (uint32_t)z, spec.seed + 53u));
          float d = length2(at - c);
          if (d < best) { best = d; clump_id[(size_t)i] = (uint32_t)(x * 73856093) ^ (uint32_t)(y * 19349663) ^ (uint32_t)(z * 83492791); }
        }
      }
    }
    // Sweep along the structure's first axis for pairs that touch on a face.
    std::vector<int> order((size_t)n);
    for (int i = 0; i < n; ++i) order[(size_t)i] = i;
    std::sort(order.begin(), order.end(), [&](int x, int y) {
      float lx = units[(size_t)x].lo.x, ly = units[(size_t)y].lo.x;
      return lx < ly || (lx == ly && x < y);
    });
    bonds.clear();
    const float j = spec.join;
    for (int x = 0; x < n; ++x) {
      const Unit& A = units[(size_t)order[(size_t)x]];
      for (int y = x + 1; y < n; ++y) {
        const Unit& B = units[(size_t)order[(size_t)y]];
        if (B.lo.x > A.hi.x + j) break;
        if (A.anchor && B.anchor) continue;
        for (int k = 0; k < 3; ++k) {
          bool a_over = std::fabs(A.lo[k] - B.hi[k]) <= j, b_over = std::fabs(B.lo[k] - A.hi[k]) <= j;
          if (!a_over && !b_over) continue;
          int k1 = (k + 1) % 3, k2 = (k + 2) % 3;
          float o1 = std::min(A.hi[k1], B.hi[k1]) - std::max(A.lo[k1], B.lo[k1]);
          float o2 = std::min(A.hi[k2], B.hi[k2]) - std::max(A.lo[k2], B.lo[k2]);
          if (o1 <= 2 * j || o2 <= 2 * j) continue;
          Bond bd;
          bd.a = order[(size_t)(a_over ? y : x)]; bd.b = order[(size_t)(a_over ? x : y)];  // a is on the low side
          bd.axis = k; bd.area = o1 * o2;
          bd.at[k] = a_over ? A.lo[k] : A.hi[k];
          bd.at[k1] = 0.5f * (std::min(A.hi[k1], B.hi[k1]) + std::max(A.lo[k1], B.lo[k1]));
          bd.at[k2] = 0.5f * (std::min(A.hi[k2], B.hi[k2]) + std::max(A.lo[k2], B.lo[k2]));
          uint32_t id = (uint32_t)bonds.size();
          float s = 1.0f + spec.spread * (2.0f * hash01(spec.seed, id, 24u) - 1.0f);
          s *= 1.0f + spec.patch_depth * detail::patch_noise(bd.at * cell + Vec3(7.3f, 19.1f, 3.7f), spec.seed + 13u);
          bd.strength = std::max(s, 0.05f);
          bonds.push_back(bd);
          break;
        }
      }
    }
    adj_first.assign((size_t)n + 1, 0);
    for (const Bond& b : bonds) { ++adj_first[(size_t)b.a + 1]; ++adj_first[(size_t)b.b + 1]; }
    for (int i = 0; i < n; ++i) adj_first[(size_t)i + 1] += adj_first[(size_t)i];
    adj.resize(bonds.size() * 2);
    std::vector<int> fill(adj_first.begin(), adj_first.end() - 1);
    for (size_t i = 0; i < bonds.size(); ++i) {
      adj[(size_t)fill[(size_t)bonds[i].a]++] = (int)i;
      adj[(size_t)fill[(size_t)bonds[i].b]++] = (int)i;
    }
    by_height = order;
    std::sort(by_height.begin(), by_height.end(), [&](int x, int y) {
      float lx = units[(size_t)x].lo.y, ly = units[(size_t)y].lo.y;
      return lx < ly || (lx == ly && x < y);
    });
    touch_time.assign((size_t)w.size(), -1e9);
    seen_events = w.events.size();
    dirty = true;
  }

  // Call before every World::step (simulate does).
  void step(World& w) {
    const double t = w.time;
    const float h = w.cfg.dt;
    const Quat frame = normalize(spec.frame), inv = conjugate(frame);
    // 1. A loose unit that has just been hit hard enough becomes its pieces.
    for (; seen_events < w.events.size(); ++seen_events) {
      const ContactEvent e = w.events[seen_events];
      for (int side = 0; side < 2; ++side) {
        int body = side ? e.b : e.a, other = side ? e.a : e.b;
        if (body < 0 || body >= (int)unit_of.size() || other < 0 || other >= w.size()) continue;
        int ui = unit_of[(size_t)body];
        if (ui < 0) continue;
        const Unit& u = units[(size_t)ui];
        if (u.state != Loose || u.pieces == 0 || e.speed < u.tough) continue;
        const Body& me = w[body];
        const Body& it = w[other];
        if (it.motion == Motion::Dynamic && it.mass < 0.3f * me.mass) continue;  // a chip does not break a block
        if (e.impulse < 0.3f * me.mass * e.speed) continue;                       // a glancing touch does not either
        shatter(w, ui, t);
      }
    }
    // 2. Strikers free what they are about to touch, and what stands in line behind it.
    for (int k = 0; k < w.size(); ++k) {
      if (w[k].motion != Motion::Kinematic || !w[k].path) continue;
      Vec3 p0 = w[k].pos, p1 = w[k].path(t + (double)h).p;
      Vec3 vel = (p1 - p0) / h;
      float speed = length(vel);
      if (speed < spec.strike_speed) continue;
      float r = (w[k].shape == Shape::Sphere ? w[k].half.x : length(w[k].half)) + spec.join;
      Vec3 c = rotate(inv, p1), dir = rotate(inv, vel / speed);
      bool touched = false;
      Vec3 where(0);
      for (size_t i = 0; i < units.size() && !touched; ++i) {
        const Unit& u = units[i];
        if (u.state != Fixed || u.anchor) continue;
        Vec3 q = vmin(vmax(c, u.lo), u.hi);
        if (length2(q - c) <= r * r) { touched = true; where = q; }
      }
      if (!touched) continue;
      if (t - touch_time[(size_t)k] > 0.25) {
        Blow b;
        b.time = t; b.point = rotate(frame, where); b.velocity = vel; b.striker = k;
        blows.push_back(b);
        shock(where, vel, t, h);
      }
      touch_time[(size_t)k] = t;
      for (size_t i = 0; i < units.size(); ++i) {
        const Unit& u = units[i];
        if (u.state != Fixed || u.anchor) continue;
        // Nearest approach of the unit's box to the path the striker's centre takes through the structure.
        Vec3 mid = (u.lo + u.hi) * 0.5f;
        float along = clampf(dot(mid - c, dir), 0.0f, spec.punch_depth);
        Vec3 on = c + dir * along, q = vmin(vmax(on, u.lo), u.hi);
        if (length2(q - on) > r * r) continue;
        release(w, (int)i, Struck, t);
        // The striker's own blow breaks some of what it lands on there and then.
        Vec3 qc = vmin(vmax(c, u.lo), u.hi);
        if (u.pieces > 0 && length2(qc - c) <= r * r && hash01(spec.seed, (uint32_t)i, 45u) < spec.strike_break)
          shatter(w, (int)i, t);
      }
    }
    // 3. What the failures have cut off comes loose; what has too little under it starts to hang.
    if (dirty) { dirty = false; survey(w, t); }
    // 4. What has hung long enough lets go, unless its joints are of the kind that hold.
    for (size_t i = 0; i < units.size(); ++i) {
      Unit& u = units[i];
      if (u.state != Fixed || u.hang_at < 0 || t < u.hang_at) continue;
      bool keep = false;
      if (u.holds)
        for (int a = adj_first[i]; a < adj_first[i + 1] && !keep; ++a) {
          const Bond& b = bonds[(size_t)adj[(size_t)a]];
          const Unit& o = units[(size_t)(b.a == (int)i ? b.b : b.a)];
          keep = !b.broken && o.state == Fixed && o.carried;
        }
      if (keep) { u.held = true; u.hang_at = -1; dirty = true; }
      else {
        gather((int)i);
        for (int g : group) release(w, g, Hung, t);
      }
    }
  }

  // Runs the world for `seconds` with the masonry in charge of its units, recording every step.
  Bake simulate(World& w, double seconds) {
    if (unit_of.empty() && !units.empty()) bond(w);
    uint64_t print = w.fingerprint(seconds) ^ fingerprint();
    Bake bake = simulate_each(w, seconds, [this](World& world) { step(world); });
    bake.fingerprint = print;
    read(bake);
    return bake;
  }
  // The same, or the result read back from `path` if this exact world and masonry were baked there.
  Bake bake_cached(World& w, double seconds, const std::string& path) {
    if (unit_of.empty() && !units.empty()) bond(w);
    Bake b;
    if (b.load(path) && b.fingerprint == (w.fingerprint(seconds) ^ fingerprint()) && b.bodies() == w.size()) {
      read(b);
      return b;
    }
    b = simulate(w, seconds);
    b.save(path);
    return b;
  }
  // A number that changes with anything the masonry adds to the world's own fingerprint: its
  // spec, and its units and joints as they stand when it is asked, so before the simulation.
  // A joint broken beforehand or a unit set loose beforehand makes another bake.
  uint64_t fingerprint() const {
    uint64_t h = 1469598103934665603ULL;
    detail::hash_value(h, spec.frame); detail::hash_value(h, spec.ground_y); detail::hash_value(h, spec.join);
    detail::hash_value(h, spec.seed); detail::hash_value(h, spec.spread); detail::hash_value(h, spec.patch);
    detail::hash_value(h, spec.patch_depth); detail::hash_value(h, spec.strike_speed); detail::hash_value(h, spec.punch_depth);
    detail::hash_value(h, spec.shock_radius); detail::hash_value(h, spec.shock_speed); detail::hash_value(h, spec.bulge);
    detail::hash_value(h, spec.support_lo); detail::hash_value(h, spec.support_hi); detail::hash_value(h, spec.hang_seconds);
    detail::hash_value(h, spec.hang_forever); detail::hash_value(h, spec.break_lo); detail::hash_value(h, spec.break_hi);
    detail::hash_value(h, spec.scatter); detail::hash_value(h, spec.strike_break); detail::hash_value(h, spec.topple);
    detail::hash_value(h, spec.loosen); detail::hash_value(h, spec.clump);
    detail::hash_vec(h, spec.park); detail::hash_vec(h, spec.park_step);
    for (const Bond& b : bonds) {
      detail::hash_value(h, b.a); detail::hash_value(h, b.b); detail::hash_value(h, b.axis);
      detail::hash_value(h, b.area); detail::hash_value(h, b.strength); detail::hash_vec(h, b.at);
      detail::hash_value(h, (int)b.broken);
    }
    for (const Unit& u : units) {
      detail::hash_value(h, u.body); detail::hash_value(h, u.pieces); detail::hash_value(h, (int)u.anchor);
      detail::hash_value(h, u.need); detail::hash_value(h, u.tough); detail::hash_value(h, u.delay);
      detail::hash_value(h, u.scatter); detail::hash_value(h, (int)u.holds);
      detail::hash_value(h, (int)u.state); detail::hash_value(h, (int)u.founded);
      detail::hash_value(h, (int)u.carried); detail::hash_value(h, (int)u.held); detail::hash_value(h, u.hang_at);
    }
    for (const Piece& p : pieces) { detail::hash_value(h, p.body); detail::hash_value(h, p.local); }
    return h;
  }

  // Reads from a bake when each unit first moved and when it broke. simulate and bake_cached call it.
  void read(const Bake& bake) {
    move_step.assign(units.size(), -1); break_step.assign(units.size(), -1);
    for (size_t i = 0; i < units.size(); ++i) {
      const Unit& u = units[i];
      if (u.body >= bake.bodies()) continue;
      const std::vector<uint32_t>& ks = bake.key_step[(size_t)u.body];
      if (ks.size() > 1) move_step[i] = (int)ks[1] - 1;
      if (u.pieces > 0 && pieces[(size_t)u.first_piece].body < bake.bodies()) {
        const std::vector<uint32_t>& kp = bake.key_step[(size_t)pieces[(size_t)u.first_piece].body];
        if (kp.size() > 1) break_step[i] = (int)kp[1] - 1;
      }
    }
  }
  bool moves(int unit) const { return move_step[(size_t)unit] >= 0 || break_step[(size_t)unit] >= 0; }
  // Seconds into the bake at which the unit first moved, and at which it broke; negative if never.
  double moved_at(const Bake& bake, int unit) const { int s = move_step[(size_t)unit]; return s < 0 ? -1.0 : (double)s * bake.dt; }
  double broke_at(const Bake& bake, int unit) const { int s = break_step[(size_t)unit]; return s < 0 ? -1.0 : (double)s * bake.dt; }

  // The rigid movement that carries a point of the standing structure to where it is at time t,
  // for a point that belongs to `piece` of `unit` (the piece's place among the unit's own, from 0;
  // -1 for a unit without pieces). Until the unit breaks the point moves with the unit; from then
  // on with the piece. Multiply an object's standing transform by it: xf = motion(...) * rest_xf.
  Mat4 motion(const Bake& bake, int unit, int piece, double t) const {
    const Unit& u = units[(size_t)unit];
    int kb = break_step.empty() ? -1 : break_step[(size_t)unit];
    double s = std::min(std::max(t / (double)bake.dt, 0.0), (double)bake.steps);
    int i0 = std::min((int)s, bake.steps);
    Pose now, rest;
    if (kb < 0 || i0 < kb || piece < 0 || piece >= u.pieces) {
      now = kb >= 0 && i0 >= kb ? bake.at_step(u.body, kb) : bake.sample(u.body, t);
      rest = u.rest;
    } else {
      const Piece& pc = pieces[(size_t)(u.first_piece + piece)];
      rest = pc.rest;
      if (i0 > kb) now = bake.sample(pc.body, t);
      else {
        // The step in which the pieces took over: from where the unit held the piece to where the piece went.
        const Pose& up = bake.at_step(u.body, kb);
        const Pose& to = bake.at_step(pc.body, kb + 1);
        float f = (float)(s - (double)i0);
        now.p = lerp(up.p + rotate(up.q, pc.local.p), to.p, f);
        now.q = slerp(normalize(up.q * pc.local.q), to.q, f);
      }
    }
    Quat dq = normalize(now.q * conjugate(rest.q));
    Vec3 dp = now.p - rotate(dq, rest.p);
    Mat4 m = Mat4::rotate(dq);
    m.m[0][3] = dp.x; m.m[1][3] = dp.y; m.m[2][3] = dp.z;
    return m;
  }

 private:
  std::vector<int> adj_first, adj, by_height;
  std::vector<double> touch_time;
  std::vector<uint8_t> mark;
  std::vector<int> stack;
  size_t seen_events = 0;
  bool dirty = true;
  // The blow whose shock is still being handed out: units freed in the same step are thrown by it.
  Vec3 kick_at{0, 0, 0}, kick_vel{0, 0, 0};
  Vec3 blow_dir{0, 0, 0};  // world direction of the last blow, or zero before any
  float kick_radius = 0;
  double kick_until = -1;

  std::vector<uint32_t> clump_id;  // per unit, when spec.clump is set
  std::vector<int> group;
  std::vector<uint8_t> in_group;

  // Fills `group` with a unit and what lets go with it: the fixed units of its clump that unbroken
  // joints tie to it and that nothing carries either.
  void gather(int ui) {
    group.assign(1, ui);
    if (clump_id.empty()) return;
    in_group.assign(units.size(), 0);
    in_group[(size_t)ui] = 1;
    for (size_t h = 0; h < group.size(); ++h) {
      int i = group[h];
      for (int a = adj_first[(size_t)i]; a < adj_first[(size_t)i + 1]; ++a) {
        const Bond& b = bonds[(size_t)adj[(size_t)a]];
        if (b.broken) continue;
        int o = b.a == i ? b.b : b.a;
        const Unit& u = units[(size_t)o];
        if (in_group[(size_t)o] || u.state != Fixed || u.anchor || u.founded || u.held || u.holds || u.carried) continue;
        if (clump_id[(size_t)o] != clump_id[(size_t)ui]) continue;
        in_group[(size_t)o] = 1;
        group.push_back(o);
      }
    }
  }

  // Takes spec.loosen off each side of a box that is not its top or bottom as it stands.
  void slacken(Body& b) const {
    if (spec.loosen <= 0) return;
    for (int k = 0; k < 3; ++k) {
      Vec3 axis(0);
      axis[k] = 1;
      if (std::fabs(rotate(b.rot, axis).y) < 0.5f) b.half[k] = std::max(0.5f * b.half[k], b.half[k] - spec.loosen);
    }
  }
  void release(World& w, int ui, Cause why, double t) {
    Unit& u = units[(size_t)ui];
    if (u.state != Fixed || u.anchor) return;
    Body& b = w[u.body];
    b.motion = Motion::Dynamic; b.asleep = false; b.sleep_time = 0; b.vel = Vec3(0); b.ang = Vec3(0);
    if (why != Struck && t <= kick_until && kick_radius > 0) {
      Vec3 c = (u.lo + u.hi) * 0.5f;
      float fall = saturate(1.0f - length(c - kick_at) / kick_radius);
      float k = fall * std::sqrt(fall) * (0.7f + 0.6f * hash01(spec.seed, (uint32_t)ui, 41u));
      b.vel = kick_vel * k;
      Vec3 spin(hash01(spec.seed, (uint32_t)ui, 42u) - 0.5f, hash01(spec.seed, (uint32_t)ui, 43u) - 0.5f,
                hash01(spec.seed, (uint32_t)ui, 44u) - 0.5f);
      b.ang = spin * (2.0f * length(b.vel) / std::max(b.radius(), 0.02f));
      why = Shaken;
    } else if (why != Struck && spec.topple > 0 && length2(blow_dir) > 0) {
      // One push for a whole clump, and next to no spin, so it leaves the wall as one piece.
      const bool clumped = !clump_id.empty();
      float k = spec.topple * (0.4f + 1.2f * hash01(spec.seed, clumped ? clump_id[(size_t)ui] : (uint32_t)ui, clumped ? 50u : 46u));
      b.vel = blow_dir * k;
      Vec3 spin(hash01(spec.seed, (uint32_t)ui, 47u) - 0.5f, hash01(spec.seed, (uint32_t)ui, 48u) - 0.5f,
                hash01(spec.seed, (uint32_t)ui, 49u) - 0.5f);
      b.ang = spin * ((clumped ? 0.1f : 1.0f) * k / std::max(b.radius(), 0.02f));
    }
    slacken(b);
    u.state = Loose; u.cause = why; u.release_time = t; u.hang_at = -1; u.carried = false;
    for (int a = adj_first[(size_t)ui]; a < adj_first[(size_t)ui + 1]; ++a) bonds[(size_t)adj[(size_t)a]].broken = true;
    dirty = true;
    ++released;
  }

  void shatter(World& w, int ui, double t) {
    Unit& u = units[(size_t)ui];
    if (u.state != Loose || u.pieces == 0) return;
    Body& parent = w[u.body];
    const Vec3 pp = parent.pos, pv = parent.vel, pw = parent.ang;
    const Quat pq = parent.rot;
    for (int k = 0; k < u.pieces; ++k) {
      const Piece& pc = pieces[(size_t)(u.first_piece + k)];
      Body& c = w[pc.body];
      Vec3 r = rotate(pq, pc.local.p);
      uint32_t id = (uint32_t)pc.body;
      float kick = spec.scatter * u.scatter * (0.3f + 0.7f * hash01(spec.seed, id, 31u));
      c.pos = pp + r; c.rot = normalize(pq * pc.local.q);
      c.vel = pv + cross(pw, r) + (length2(r) > 0 ? normalize(r) : Vec3(0)) * kick;
      Vec3 spin(hash01(spec.seed, id, 32u) - 0.5f, hash01(spec.seed, id, 33u) - 0.5f, hash01(spec.seed, id, 34u) - 0.5f);
      c.ang = pw + spin * (kick / std::max(c.radius(), 0.02f));
      c.motion = Motion::Dynamic; c.asleep = false; c.sleep_time = 0;
      slacken(c);
    }
    parent.motion = Motion::Static; parent.asleep = false;
    parent.pos = spec.park - spec.park_step * (float)(ui + 1); parent.rot = Quat();
    parent.vel = Vec3(0); parent.ang = Vec3(0);
    u.state = Broken; u.break_time = t;
    ++broken;
  }

  // The shock of a first touch at `at` (structure axes): joints fail around it, weak ones farther out.
  void shock(Vec3 at, Vec3 vel, double t, float h) {
    float radius = spec.shock_radius * length(vel) / std::max(spec.shock_speed, 1e-3f);
    for (Bond& b : bonds)
      if (!b.broken && length(b.at - at) < radius / std::sqrt(b.strength)) b.broken = true;
    kick_at = at; kick_vel = vel * spec.bulge; kick_radius = 1.3f * radius; kick_until = t + 0.5 * (double)h;
    blow_dir = length2(vel) > 0 ? normalize(vel) : Vec3(0);
    dirty = true;
  }

  // Which fixed units are still joined to the ground, and which of those have enough under them.
  void survey(World& w, double t) {
    const size_t n = units.size();
    mark.assign(n, 0); stack.clear();
    for (size_t i = 0; i < n; ++i)
      if (units[i].state == Fixed && (units[i].anchor || units[i].founded)) { mark[i] = 1; stack.push_back((int)i); }
    while (!stack.empty()) {
      int i = stack.back();
      stack.pop_back();
      for (int a = adj_first[(size_t)i]; a < adj_first[(size_t)i + 1]; ++a) {
        const Bond& b = bonds[(size_t)adj[(size_t)a]];
        if (b.broken) continue;
        int o = b.a == i ? b.b : b.a;
        if (units[(size_t)o].state != Fixed || mark[(size_t)o]) continue;
        mark[(size_t)o] = 1;
        stack.push_back(o);
      }
    }
    for (size_t i = 0; i < n; ++i)
      if (units[i].state == Fixed && !mark[i]) release(w, (int)i, Cut, t);
    for (int i : by_height) {
      Unit& u = units[(size_t)i];
      if (u.state != Fixed) { u.carried = false; continue; }
      if (u.anchor || u.founded || u.held) { u.carried = true; continue; }
      float under = 0;
      for (int a = adj_first[(size_t)i]; a < adj_first[(size_t)i + 1]; ++a) {
        const Bond& b = bonds[(size_t)adj[(size_t)a]];
        if (b.axis != 1 || b.b != i) continue;
        const Unit& c = units[(size_t)b.a];
        if (c.state == Fixed && c.carried) under += b.area;
      }
      u.carried = under >= u.need * (u.hi.x - u.lo.x) * (u.hi.z - u.lo.z);
      if (!u.carried && u.hang_at < 0) u.hang_at = t + (double)u.delay;
    }
    dirty = false;
  }
};

}  // namespace rigid
}  // namespace lk
