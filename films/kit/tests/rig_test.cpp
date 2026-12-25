// Checks for rig.h. Prints one line per check and returns non-zero if any fails.
#include "kit/rig.h"

#include <cstdio>

using namespace lk;
using namespace lk::rig;

static int failures = 0;

static void check(bool ok, const char* what, double value = -1, const char* unit = "") {
  if (value >= 0) std::printf("%s  %s (%.3g %s)\n", ok ? "ok  " : "FAIL", what, value, unit);
  else std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++failures;
}

// Folds a pose into a checksum so that two computations can be compared bit for bit.
static uint32_t pose_hash(const Pose& p, uint32_t h = 17) {
  auto mix = [&](float f) {
    uint32_t u;
    std::memcpy(&u, &f, 4);
    h = hash_combine(h, u);
  };
  mix(p.root.t.x); mix(p.root.t.y); mix(p.root.t.z);
  mix(p.root.r.x); mix(p.root.r.y); mix(p.root.r.z); mix(p.root.r.w);
  for (const Quat& q : p.rot) { mix(q.x); mix(q.y); mix(q.z); mix(q.w); }
  for (const Vec3& v : p.pos) { mix(v.x); mix(v.y); mix(v.z); }
  return h;
}

// Largest distance a pinned edge of a sole moves while it is pinned, over `cycles` of a gait.
// Also reports the lowest point any sole reaches, the worst miss between the ankle and where the
// gait wanted it during stance, and whether a knee ever bent backward.
struct WalkReport { double slide = 0, lowest = 1e9, ankle_miss = 0, knee_back = 0; int planted = 0; };
static WalkReport walk_report(const Mannequin& m, const Path& path, const Gait& g, double cycles, int per_cycle) {
  WalkReport r;
  struct Pin { int step = -1000000; Vec3 at; };
  Pin heel[2], toe[2];
  int n = (int)(cycles * per_cycle);
  for (int i = 0; i <= n; ++i) {
    double d = 0.37 + (double)i / per_cycle * g.stride();
    Pose p = locomote(m, path, d, g);
    World w = fk(m.skel, p);
    Vec3 fwd = rotate(p.root.r, Vec3(0, 0, 1));
    for (int side = 0; side < 2; ++side) {
      FootPose f = foot_pose(m, path, g, side, d);
      Vec3 hp = m.heel_point(w, side), tp = m.toe_point(w, side);
      r.lowest = std::min(r.lowest, (double)std::min(hp.y, tp.y) - f.ground);
      Vec3 hip = w.p[(size_t)m.thigh[side]], knee = w.p[(size_t)m.shin[side]], ankle = w.p[(size_t)m.foot[side]];
      r.knee_back = std::max(r.knee_back, (double)-dot(knee - (hip + ankle) * 0.5f, fwd));
      if (f.stance) r.ankle_miss = std::max(r.ankle_miss, (double)distance(ankle, f.ankle));
      if (f.stance && f.heel_down) {
        if (heel[side].step != f.step) { heel[side].step = f.step; heel[side].at = hp; }
        r.slide = std::max(r.slide, (double)distance(hp, heel[side].at));
        ++r.planted;
      }
      if (f.stance && f.toe_down) {
        if (toe[side].step != f.step) { toe[side].step = f.step; toe[side].at = tp; }
        r.slide = std::max(r.slide, (double)distance(tp, toe[side].at));
        ++r.planted;
      }
    }
  }
  return r;
}

static const char* kBvh =
    "HIERARCHY\n"
    "ROOT Hips\n{\n  OFFSET 0 0 0\n  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation\n"
    "  JOINT Spine\n  {\n    OFFSET 0 10 0\n    CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "    JOINT Head\n    {\n      OFFSET 0 20 0\n      CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "      End Site\n      {\n        OFFSET 0 5 0\n      }\n    }\n"
    "    JOINT LeftArm\n    {\n      OFFSET 8 18 0\n      CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "      JOINT LeftForeArm\n      {\n        OFFSET 12 0 0\n        CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "        JOINT LeftHand\n        {\n          OFFSET 10 0 0\n          CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "          End Site\n          {\n            OFFSET 4 0 0\n          }\n        }\n      }\n    }\n"
    "    JOINT RightArm\n    {\n      OFFSET -8 18 0\n      CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "      JOINT RightForeArm\n      {\n        OFFSET -12 0 0\n        CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "        JOINT RightHand\n        {\n          OFFSET -10 0 0\n          CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "          End Site\n          {\n            OFFSET -4 0 0\n          }\n        }\n      }\n    }\n  }\n"
    "  JOINT LeftUpLeg\n  {\n    OFFSET 5 0 0\n    CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "    JOINT LeftLeg\n    {\n      OFFSET 0 -20 0\n      CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "      JOINT LeftFoot\n      {\n        OFFSET 0 -20 0\n        CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "        End Site\n        {\n          OFFSET 0 -3 6\n        }\n      }\n    }\n  }\n"
    "  JOINT RightUpLeg\n  {\n    OFFSET -5 0 0\n    CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "    JOINT RightLeg\n    {\n      OFFSET 0 -20 0\n      CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "      JOINT RightFoot\n      {\n        OFFSET 0 -20 0\n        CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "        End Site\n        {\n          OFFSET 0 -3 6\n        }\n      }\n    }\n  }\n}\n"
    "MOTION\nFrames: 3\nFrame Time: 0.04\n"
    // Hips pos + ZXY, Spine, Head, LeftArm, LeftForeArm, LeftHand, RightArm, RightForeArm, RightHand, 6 leg joints
    "0 43 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0\n"
    "0 43 100  0 0 90  90 0 0  0 0 0  0 0 0  0 0 90  0 0 0  0 0 0  0 0 0  0 0 0  0 -90 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0\n"
    "0 43 200  0 0 180  30 40 50  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0  0 0 0\n";

int main() {
  // --- forward kinematics -------------------------------------------------------------------
  {
    Skeleton s;
    int a = s.add("a", -1, Vec3(0)), b = s.add("b", a, Vec3(1, 0, 0)), c = s.add("c", b, Vec3(1, 0, 0));
    Pose p(s);
    p.rot[(size_t)a] = roll_quat(PI / 2);
    p.rot[(size_t)b] = roll_quat(-PI / 2);
    World w = fk(s, p);
    check(distance(w.p[(size_t)b], Vec3(0, 1, 0)) < 1e-6f && distance(w.p[(size_t)c], Vec3(1, 1, 0)) < 1e-6f,
          "fk: a bent two-link chain ends at the analytic point", distance(w.p[(size_t)c], Vec3(1, 1, 0)), "m");
    // Three links of length 1, 0.5, 0.25 each turned 30 degrees: the end is a sum of rotated links.
    Skeleton t;
    int j0 = t.add("0", -1, Vec3(0)), j1 = t.add("1", j0, Vec3(1, 0, 0)), j2 = t.add("2", j1, Vec3(0.5f, 0, 0)), j3 = t.add("3", j2, Vec3(0.25f, 0, 0));
    Pose q(t);
    float th = radians(30);
    q.rot[(size_t)j0] = q.rot[(size_t)j1] = q.rot[(size_t)j2] = roll_quat(th);
    q.root.t = Vec3(2, 1, -3);
    q.root.r = yaw_quat(PI / 2);
    Vec3 local(std::cos(th) + 0.5f * std::cos(2 * th) + 0.25f * std::cos(3 * th), std::sin(th) + 0.5f * std::sin(2 * th) + 0.25f * std::sin(3 * th), 0);
    Vec3 expect = Vec3(2, 1, -3) + Vec3(0, local.y, -local.x);  // a quarter turn about +Y takes +X to -Z
    World wq = fk(t, q);
    check(distance(wq.p[(size_t)j3], expect) < 2e-6f, "fk: three turned links under a placed root", distance(wq.p[(size_t)j3], expect), "m");
    std::vector<Mat4> mats = world_matrices(t, q);
    Vec3 jp;
    Quat jq;
    joint_frame(t, q, j3, jp, jq);
    check(distance(mats[(size_t)j3].translation(), expect) < 2e-6f && distance(jp, wq.p[(size_t)j3]) < 1e-6f &&
              distance(xf_point(mats[(size_t)j2], Vec3(0.25f, 0, 0)), expect) < 3e-6f,
          "fk: matrices, joint_frame and fk agree");
    Pose half = blend(Pose(s), p, 0.5f);
    World wh = fk(s, half);
    check(distance(wh.p[(size_t)b], Vec3(std::cos(PI / 4), std::sin(PI / 4), 0)) < 1e-6f, "blend: halfway between two poses is half the turn");
    std::vector<float> wts = subtree_weights(s, b);
    Pose masked = blend(Pose(s), p, wts);
    check(wts[(size_t)a] == 0 && wts[(size_t)c] == 1 && masked.rot[(size_t)a].w == 1 && std::fabs(masked.rot[(size_t)b].z - p.rot[(size_t)b].z) < 1e-6f,
          "blend: per-joint weights take a subtree from the second pose");
    q.root.s = Vec3(2);
    check(distance(fk(t, q).p[(size_t)j3], Vec3(2, 1, -3) + Vec3(0, local.y, -local.x) * 2.0f) < 4e-6f, "fk: uniform root scale scales the figure");
  }

  // --- two-bone IK --------------------------------------------------------------------------
  {
    Rng rng(7);
    double worst_end = 0, worst_len = 0;
    for (int i = 0; i < 2000; ++i) {
      float l1 = rng.range(0.2f, 0.6f), l2 = rng.range(0.2f, 0.6f);
      Vec3 root(rng.range(-2, 2), rng.range(0, 2), rng.range(-2, 2));
      float d = rng.range(std::fabs(l1 - l2) + 1e-3f, l1 + l2 - 1e-4f);
      Vec3 target = root + sample_sphere(rng.v2()) * d;
      TwoBone r = two_bone(root, target, l1, l2, sample_sphere(rng.v2()));
      worst_end = std::max(worst_end, (double)distance(r.end, target));
      worst_len = std::max(worst_len, (double)std::fabs(distance(root, r.mid) - l1));
      worst_len = std::max(worst_len, (double)std::fabs(distance(r.mid, r.end) - l2));
      if (!r.reached) worst_end = 1;
    }
    check(worst_end < 1e-4, "two-bone: 2000 reachable targets reached within 0.1 mm", worst_end * 1000, "mm");
    check(worst_len < 1e-5, "two-bone: bone lengths preserved", worst_len * 1000, "mm");

    Vec3 root(0, 1, 0), far(3, 1, 4);
    TwoBone r = two_bone(root, far, 0.4f, 0.3f, Vec3(0, 0, 1));
    Vec3 dir = normalize(far - root);
    check(!r.reached && distance(r.end, root + dir * 0.7f) < 1e-6f && distance(r.mid, root + dir * 0.4f) < 1e-6f,
          "two-bone: an unreachable target leaves the limb straight toward it");
    // Moving the target out through the limit must not make the limb jump.
    double jump = 0;
    Vec3 prev_mid = two_bone(root, root + dir * 0.69f, 0.4f, 0.3f, Vec3(0, 1, 0)).mid;
    for (int i = 1; i <= 200; ++i) {
      Vec3 mid = two_bone(root, root + dir * (0.69f + 0.0001f * i), 0.4f, 0.3f, Vec3(0, 1, 0)).mid;
      jump = std::max(jump, (double)distance(mid, prev_mid));
      prev_mid = mid;
    }
    check(jump < 0.012, "two-bone: no snap as the target passes out of reach", jump * 1000, "mm per 0.1 mm step");
    TwoBone soft = two_bone(root, root + dir * 0.7f, 0.4f, 0.3f, Vec3(0, 1, 0), 0.05f);
    check(distance(soft.end, root) < 0.7f - 1e-3f && distance(soft.end, root) > 0.66f, "two-bone: the soft limit eases the last stretch");
    TwoBone on_root = two_bone(root, root, 0.4f, 0.3f, Vec3(0, 0, 1));
    TwoBone no_pole = two_bone(root, root + Vec3(0.3f, 0.2f, 0), 0.4f, 0.3f, Vec3(0));
    TwoBone along = two_bone(root, root + Vec3(0, 0, 0.5f), 0.4f, 0.3f, Vec3(0, 0, 1));
    TwoBone near = two_bone(root, root + Vec3(0, 0.01f, 0), 0.4f, 0.3f, Vec3(0, 0, 1));
    bool sane = true;
    for (const TwoBone* t : {&on_root, &no_pole, &along, &near})
      sane = sane && is_finite(t->mid) && is_finite(t->end) && is_finite(t->axis) && std::fabs(distance(root, t->mid) - 0.4f) < 1e-5f &&
             std::fabs(distance(t->mid, t->end) - 0.3f) < 1e-5f;
    check(sane, "two-bone: target on the root, no pole, pole along the limb, target too near: finite, lengths kept");
    check(distance(along.end, root + Vec3(0, 0, 0.5f)) < 1e-6f && !near.reached && std::fabs(distance(near.end, root) - 0.1f) < 1e-6f,
          "two-bone: degenerate pole still reaches; too-near target folds to the shortest length");

    // On a skeleton: the palm of a mannequin arrives at the point and the knee bends forward.
    Mannequin m;
    Pose p = stand(m, Vec3(1, 0, 2), 0.7f);
    Vec3 point = Vec3(1, 0, 2) + rotate(yaw_quat(0.7f), Vec3(0.25f, 1.25f, 0.4f));
    bool got = reach(m, p, Left, point);
    World w = fk(m.skel, p);
    check(got && distance(m.palm_point(w, Left), point) < 1e-4f, "reach: the palm arrives at a reachable point", distance(m.palm_point(w, Left), point) * 1000, "mm");
    check(std::fabs(distance(w.p[(size_t)m.upper_arm[Left]], w.p[(size_t)m.forearm[Left]]) - m.upper_arm_len) < 1e-5f &&
              std::fabs(distance(w.p[(size_t)m.forearm[Left]], w.p[(size_t)m.hand[Left]]) - m.forearm_len) < 1e-5f,
          "reach: arm bone lengths preserved");
    Vec3 far_point = Vec3(1, 0, 2) + rotate(yaw_quat(0.7f), Vec3(-0.5f, 1.4f, 3.0f));
    Pose pf = stand(m, Vec3(1, 0, 2), 0.7f);
    bool got_far = reach(m, pf, Right, far_point);
    World wf = fk(m.skel, pf);
    Vec3 sh = wf.p[(size_t)m.upper_arm[Right]];
    float straight = dot(normalize(m.palm_point(wf, Right) - sh), normalize(far_point - sh));
    check(!got_far && straight > 0.9999f && std::fabs(distance(m.palm_point(wf, Right), sh) - m.arm_length()) < 1e-4f,
          "reach: a point out of reach gets a straight arm pointing at it");
    Pose pl = stand(m);
    Vec3 lookat(2.0f, 2.2f, 3.0f);
    look_at(m, pl, lookat);
    World wl = fk(m.skel, pl);
    float aimed = dot(m.look_dir(wl), normalize(lookat - m.eye_point(wl)));
    check(aimed > 0.995f, "look_at: the head faces the point", degrees(safe_acos(aimed)), "deg off");
    Pose pa = stand(m);
    aim_ik(m.skel, pa, m.head, Vec3(0, 0, 1), Vec3(-3, 1, 1));
    World wa = fk(m.skel, pa);
    check(dot(m.look_dir(wa), normalize(Vec3(-3, 1, 1) - wa.p[(size_t)m.head])) > 0.99999f, "aim: a joint axis points at the target");
  }

  // --- FABRIK -------------------------------------------------------------------------------
  {
    std::vector<Vec3> p = {{0, 0, 0}, {0, 0.5f, 0}, {0.3f, 0.9f, 0}, {0.3f, 1.3f, 0.2f}, {0.6f, 1.5f, 0.2f}, {0.6f, 1.9f, 0.4f}};
    std::vector<float> len;
    for (size_t i = 0; i + 1 < p.size(); ++i) len.push_back(distance(p[i], p[i + 1]));
    Vec3 target(0.9f, 0.6f, -0.7f);
    ChainResult r = fabrik(p, target, 1e-5f, 64);
    double worst = 0;
    for (size_t i = 0; i + 1 < p.size(); ++i) worst = std::max(worst, (double)std::fabs(distance(p[i], p[i + 1]) - len[i]));
    check(r.reached && distance(p.back(), target) < 1e-4f && length(p[0]) == 0, "fabrik: converges on a reachable target", r.iterations, "iterations");
    check(worst < 1e-5, "fabrik: segment lengths preserved", worst * 1000, "mm");
    std::vector<Vec3> line = {{0, 0, 0}, {0, 1, 0}, {0, 2, 0}, {0, 3, 0}};
    ChainResult rl = fabrik(line, Vec3(0, 1.5f, 0), 1e-4f, 200);
    check(rl.reached, "fabrik: a straight chain folds to a target on its own line", rl.iterations, "iterations");
    std::vector<Vec3> out = {{0, 0, 0}, {0, 1, 0}, {1, 1, 0}};
    ChainResult ro = fabrik(out, Vec3(10, 0, 0));
    check(!ro.reached && distance(out[2], Vec3(2, 0, 0)) < 1e-6f && std::fabs(ro.error - 8) < 1e-5f, "fabrik: out of reach lies straight toward the target");
    Skeleton s;
    std::vector<int> chain;
    for (int i = 0; i < 6; ++i) chain.push_back(s.add("t" + std::to_string(i), i - 1, i == 0 ? Vec3(0, 1, 0) : Vec3(0, 0, -0.3f)));
    Pose tail(s);
    Vec3 tip_target(0.5f, 1.4f, -0.8f);
    ChainResult rc = chain_ik(s, tail, chain, tip_target, 1e-5f, 64);
    check(rc.reached && distance(fk(s, tail).p[5], tip_target) < 1e-4f, "chain_ik: a six-joint tail's tip reaches the target", distance(fk(s, tail).p[5], tip_target) * 1000, "mm");
  }

  // --- mannequin proportions ----------------------------------------------------------------
  {
    double worst = 0, worst_top = 0, worst_sole = 0;
    for (float h : {1.75f, 1.2f, 2.0f}) {
      Mannequin m(h);
      worst = std::max(worst, (double)std::fabs(m.ankle_h + m.shin_len + m.thigh_len + m.torso_len + m.neck_len + m.head_len - h));
      World w = fk(m.skel, stand(m));
      worst_top = std::max(worst_top, (double)std::fabs(m.head_top(w).y - h));
      for (int side = 0; side < 2; ++side) worst_sole = std::max({worst_sole, (double)std::fabs(m.heel_point(w, side).y), (double)std::fabs(m.toe_point(w, side).y)});
    }
    check(worst < 1e-5, "mannequin: segment lengths add up to the height at 1.75, 1.2 and 2.0 m", worst * 1000, "mm");
    check(worst_top < 1e-5 && worst_sole < 1e-5, "mannequin: standing, the head top is at the height and the soles at zero", worst_top * 1000, "mm");
    Mannequin m;
    Scene scene;
    m.add_to(scene, "hero", key::red());
    Vec3 hi(-INF), lo(INF);
    for (const Figure::Part& p : m.parts) {
      Aabb b = xf_aabb(scene.objects[(size_t)p.object].xf, scene.meshes[(size_t)scene.objects[(size_t)p.object].mesh]->bounds());
      hi = vmax(hi, b.hi);
      lo = vmin(lo, b.lo);
    }
    check(m.parts.size() == 17 && scene.find("hero.head") >= 0 && scene.find("hero.upper_arm.L") >= 0 && scene.find("hero.foot.R") >= 0,
          "mannequin: 17 named parts in the scene");
    check(std::fabs(hi.y - 1.75f) < 2e-3f && std::fabs(lo.y) < 1e-4f, "mannequin: the built body spans ground to height", hi.y, "m top");
    check(scene["hero.head"].guide_color == key::skin() && scene["hero.chest"].guide_color == key::red(), "mannequin: head in the skin key, body in the character key");
    Pose seated = sit(m, Vec3(0), 0, 0.45f);
    World ws = fk(m.skel, seated);
    check(std::fabs(ws.p[(size_t)m.foot[Left]].y - m.ankle_h) < 1e-4f && ws.p[(size_t)m.shin[Left]].z > 0.3f && ws.p[(size_t)m.shin[Left]].y > 0.4f,
          "sit: feet flat on the ground, knees forward and up");
  }

  // --- walking and running ------------------------------------------------------------------
  {
    Mannequin m;
    Path straight = Path::line(Vec3(3, 0, -2), Vec3(3, 0, 5));
    Path curved({{0, 0, 0}, {0, 0, 4}, {3, 0, 7}, {8, 0, 7}, {11, 0, 3}});
    for (float speed : {0.8f, 1.4f, 2.0f}) {
      Gait g = walk_gait(m, speed);
      WalkReport r = walk_report(m, straight, g, 3, 240);
      WalkReport c = walk_report(m, curved, g, 3, 240);
      double slide = std::max(r.slide, c.slide);
      check(slide < 0.01 && r.planted > 500, strf("walk %.1f m/s: a planted foot stays put, straight and curved path", speed).c_str(), slide * 1000, "mm");
      check(std::max(r.ankle_miss, c.ankle_miss) < 1e-3, strf("walk %.1f m/s: the leg reaches its planted foot", speed).c_str(),
            std::max(r.ankle_miss, c.ankle_miss) * 1000, "mm");
      check(std::min(r.lowest, c.lowest) > -1e-3 && std::max(r.knee_back, c.knee_back) < 1e-3,
            strf("walk %.1f m/s: soles stay on or above the ground, knees bend forward", speed).c_str(), std::min(r.lowest, c.lowest) * 1000, "mm lowest");
      Pose p0 = walk_cycle(m, 2.0, g), p1 = walk_cycle(m, 3.0, g);
      double covered = distance(p1.root.t, p0.root.t);
      check(std::fabs(covered - g.stride()) < 1e-4, strf("walk %.1f m/s: one cycle covers one stride", speed).c_str(), covered, "m");
      double worst = 0;
      for (size_t j = 0; j < p0.rot.size(); ++j)
        worst = std::max(worst, 1.0 - std::fabs((double)(p0.rot[j].x * p1.rot[j].x + p0.rot[j].y * p1.rot[j].y + p0.rot[j].z * p1.rot[j].z + p0.rot[j].w * p1.rot[j].w)));
      check(worst < 1e-5, strf("walk %.1f m/s: the pose repeats after one cycle", speed).c_str());
      // walk_along: after stride / speed seconds the body is one stride further on.
      double T = g.stride() / speed;
      Pose a = walk_along(m, straight, speed, 1.3), b = walk_along(m, straight, speed, 1.3 + T);
      check(std::fabs(distance(a.root.t, b.root.t) - g.stride()) < 1e-4 && std::fabs(b.root.t.z - a.root.t.z - g.stride()) < 1e-4,
            strf("walk_along %.1f m/s: distance per cycle equals stride length", speed).c_str(), distance(a.root.t, b.root.t), "m");
    }
    for (float speed : {3.5f, 6.0f}) {
      Gait g = run_gait(m, speed);
      WalkReport r = walk_report(m, straight, g, 3, 240);
      check(r.slide < 0.01 && r.planted > 200 && r.lowest > -1e-3 && r.knee_back < 1e-3,
            strf("run %.1f m/s: planted feet stay put, soles above ground, knees forward", speed).c_str(), r.slide * 1000, "mm");
    }
    // The left foot is planted from phase 0; the right from 0.5; and there is a flight phase in a run.
    Gait g = walk_gait(m, 1.4f);
    FootPose l0 = foot_pose(m, straight, g, Left, 0.05 * g.stride()), r0 = foot_pose(m, straight, g, Right, 0.3 * g.stride());
    Gait gr = run_gait(m, 4.0f);
    FootPose fl = foot_pose(m, straight, gr, Left, 0.45 * gr.stride()), fr = foot_pose(m, straight, gr, Right, 0.45 * gr.stride());
    check(l0.stance && !r0.stance && !fl.stance && !fr.stance, "gait: left stance from phase 0, right foot swinging at 0.3, both feet off the ground in a run");
    // Arms swing against the legs: at left heel strike the right hand is in front of the left.
    World w = fk(m.skel, walk_cycle(m, 0.0, g));
    check(w.p[(size_t)m.foot[Left]].z > w.p[(size_t)m.foot[Right]].z && w.p[(size_t)m.hand[Right]].z > w.p[(size_t)m.hand[Left]].z + 0.1f,
          "gait: the arm opposite the leading leg swings forward");
    Pose on_curve = walk_along(m, curved, 1.4f, 5.0);
    check(distance(on_curve.root.t, curved.pos(7.0)) < 1e-5f && std::fabs(wrap_pi(heading_of(rotate(on_curve.root.r, Vec3(0, 0, 1))) - curved.heading(7.0))) < 1e-4f,
          "walk_along: position and heading come from the path at speed * t");
  }

  // --- paths --------------------------------------------------------------------------------
  {
    Path circle = Path::circle(Vec3(0), 10.0f);
    double worst_r = 0, worst_step = 0;
    for (int i = 0; i < 200; ++i) {
      double d = circle.length() * i / 200.0;
      worst_r = std::max(worst_r, (double)std::fabs(length(circle.pos(d)) - 10.0f));
      worst_step = std::max(worst_step, std::fabs((double)distance(circle.pos(d), circle.pos(d + 0.25)) - 0.25));
    }
    check(worst_r < 0.02 && std::fabs(circle.length() - TAU * 10) < 0.05, "path: a circle through 24 points stays within 2 cm of round", worst_r * 1000, "mm");
    check(worst_step < 1e-3, "path: equal steps in distance are equal steps in space", worst_step * 1000, "mm in 250");
    check(std::fabs(circle.curvature(5.0, 2.0f) - 0.1f) < 2e-3f, "path: curvature of a 10 m left-hand circle is +0.1", circle.curvature(5.0, 2.0f), "1/m");
    Path line = Path::line(Vec3(1, 0, 1), Vec3(1, 0, 3));
    check(distance(line.pos(-2), Vec3(1, 0, -1)) < 1e-6f && distance(line.pos(7), Vec3(1, 0, 8)) < 1e-6f && line.curvature(1) == 0,
          "path: a line is exact and carries on past both ends");
  }

  // --- vehicle ------------------------------------------------------------------------------
  {
    Vehicle car;
    Scene scene;
    car.add_to(scene, "car", key::blue());
    float R = car.spec.wheel_radius;
    Path road = Path::line(Vec3(0), Vec3(0, 0, 100));
    double worst = 0;
    for (double d : {0.0, 1.0, 7.3, 55.5, 99.0}) {
      VehicleState s = car.state_at(road, d);
      worst = std::max(worst, std::fabs((double)s.spin - d / R));
      Vec3 up = xf_dir(s.wheel[2], Vec3(0, 1, 0));  // a rear wheel: no steering in the way
      worst = std::max(worst, (double)std::fabs(wrap_pi(std::atan2(up.z, up.y) - (float)std::fmod(d / R, (double)TAU))));
    }
    check(worst < 1e-4, "vehicle: wheel rotation equals distance over radius, in the state and in the wheel matrix", worst, "rad");
    VehicleState s0 = car.state_at(road, 10.0);
    check(distance(s0.pos, Vec3(0, 0, 10)) < 1e-5f && std::fabs(s0.wheel[0].translation().y - R) < 1e-6f && s0.steer[0] == 0 && s0.roll == 0,
          "vehicle: on a straight road it sits on the path with wheels on the ground and no steer or roll");
    Path ring = Path::circle(Vec3(0), 20.0f);
    VehicleState st = car.state_at(ring, 30.0, 12.0f, 0);
    float expect_in = std::atan(car.spec.wheelbase / (20.0f - 0.5f * car.spec.track)), expect_out = std::atan(car.spec.wheelbase / (20.0f + 0.5f * car.spec.track));
    check(std::fabs(st.steer[0] - expect_in) < 4e-3f && std::fabs(st.steer[1] - expect_out) < 4e-3f && st.steer[0] > st.steer[1],
          "vehicle: steering follows curvature, inner wheel turned more", degrees(st.steer[0]), "deg inner");
    check(std::fabs(st.lateral_accel - 144.0f / 20.0f) < 0.15f && st.roll > 0.05f && xf_dir(st.body, Vec3(0, 1, 0)).y < 1 &&
              dot(xf_dir(st.body, Vec3(0, 1, 0)), xf_dir(st.chassis, Vec3(1, 0, 0))) < -0.05f,
          "vehicle: the body rolls away from the turn in proportion to v^2 / r", degrees(st.roll), "deg");
    auto accelerate = [](double t) { return 1.5 * t * t; };  // 3 m/s^2 from rest
    VehicleState sa = car.state(road, accelerate, 2.0);
    auto brake = [](double t) { return 20.0 * t - 2.5 * t * t; };  // 5 m/s^2 of braking
    VehicleState sb = car.state(road, brake, 1.0);
    check(std::fabs(sa.speed - 6.0f) < 1e-3f && std::fabs(sa.accel - 3.0f) < 1e-2f && sa.pitch < -0.01f && std::fabs(sb.accel + 5.0f) < 1e-2f && sb.pitch > 0.02f,
          "vehicle: speed and acceleration by finite differences; squat under power, dive under braking", sa.accel, "m/s^2");
    VehicleState again = car.state(road, accelerate, 2.0);
    check(again.body == sa.body && again.wheel[1] == sa.wheel[1] && scene.find("car.wheel.RR") >= 0 && scene.find("car.body") >= 0,
          "vehicle: the same time gives the same matrices; parts are named");
  }

  // --- secondary motion ---------------------------------------------------------------------
  {
    auto constant = [](double) { return 3.25f; };
    check(std::fabs(springy(constant, 1.0) - 3.25f) < 1e-5f && std::fabs(lagged(constant, 1.0, 0.2f) - 3.25f) < 1e-5f, "springy: a constant stays a constant");
    auto step = [](double t) { return t >= 0 ? 1.0f : 0.0f; };
    double worst = 0, peak = 0;
    for (int i = 1; i <= 60; ++i) {
      double t = i * 0.02;
      float v = springy(step, t, 2.0f, 0.3f, 2000);
      worst = std::max(worst, (double)std::fabs(v - ease::spring((float)t, 2.0f, 0.3f)));
      peak = std::max(peak, (double)v);
    }
    check(worst < 0.01 && peak > 1.2, "springy: a step gives the damped spring's closed-form response, overshoot included", peak, "peak");
    auto ramp = [](double t) { return (float)t; };
    check(std::fabs(lagged(ramp, 5.0, 0.3f, 200) - 4.7f) < 0.01f, "lagged: a ramp is followed 'lag' seconds behind", lagged(ramp, 5.0, 0.3f, 200), "at t=5");
    auto mover = [](double t) { return Vec3((float)t, 0, 0) * 2.0f; };
    Vec3 tipv = springy(mover, 3.0, 1.5f, 0.5f);
    check(tipv.x < 6.0f && tipv.x > 5.5f && tipv.y == 0, "springy: works on vectors and trails a steady mover");
  }

  // --- BVH ----------------------------------------------------------------------------------
  {
    Bvh bvh;
    bool ok = bvh.parse(kBvh, 0.01f);
    check(ok && bvh.frames == 3 && bvh.channels == 48 && bvh.skel.size() == 20 && std::fabs(bvh.frame_time - 0.04) < 1e-12 && bvh.skel.find("Head.end") >= 0,
          ok ? "bvh: parses hierarchy, end sites, channels and frames" : bvh.error.c_str());
    if (ok) {
      int head = bvh.skel.find("Head"), hand = bvh.skel.find("LeftHand"), tip = bvh.skel.find("Head.end"), rfoot = bvh.skel.find("RightFoot");
      World w0 = fk(bvh.skel, bvh.frame(0));
      check(distance(w0.p[(size_t)head], Vec3(0, 0.73f, 0)) < 1e-6f && distance(w0.p[(size_t)hand], Vec3(0.30f, 0.71f, 0)) < 1e-6f &&
                distance(w0.p[(size_t)tip], Vec3(0, 0.78f, 0)) < 1e-6f && distance(w0.p[(size_t)rfoot], Vec3(-0.05f, 0.03f, 0)) < 1e-6f,
            "bvh: frame 0 reproduces the rest joint positions");
      // Frame 1: hips at z = 1 m turned 90 degrees about Y; spine turned 90 about Z; left forearm 90
      // about Y; left upper leg -90 about X. Each position below is worked out by hand from the offsets.
      World w1 = fk(bvh.skel, bvh.frame(1));
      Vec3 e_head(0, 0.53f, 1.2f);       // spine at (0, .53, 1); its +Y now points along world +Z
      Vec3 e_hand(-0.10f, 0.73f, 1.18f); // elbow at (0, .73, 1.18), straight above the shoulder; the forearm points along world -X
      Vec3 e_lfoot(0.40f, 0.43f, 0.95f); // left hip at (0, .43, .95); thigh and shin point along world +X
      Vec3 e_rfoot(0, 0.03f, 1.05f);     // the right leg still hangs straight down
      int lfoot = bvh.skel.find("LeftFoot");
      check(distance(w1.p[(size_t)head], e_head) < 2e-6f && distance(w1.p[(size_t)hand], e_hand) < 2e-6f,
            "bvh: frame 1 reproduces hand-computed joint positions", distance(w1.p[(size_t)hand], e_hand) * 1000, "mm");
      check(distance(w1.p[(size_t)lfoot], e_lfoot) < 2e-6f && distance(w1.p[(size_t)rfoot], e_rfoot) < 2e-6f,
            "bvh: leg rotation about X lands where expected", distance(w1.p[(size_t)lfoot], e_lfoot) * 1000, "mm");
      // Frame 2: channel order. Spine is Z 30, X 40, Y 50, composed in that order.
      World w2 = fk(bvh.skel, bvh.frame(2));
      Quat hipq = yaw_quat(PI), spq = roll_quat(radians(30)) * pitch_quat(radians(40)) * yaw_quat(radians(50));
      Vec3 e2 = Vec3(0, 0.53f, 2.0f) + rotate(hipq * spq, Vec3(0, 0.20f, 0));
      check(distance(w2.p[(size_t)head], e2) < 2e-6f, "bvh: rotations compose in channel order");
      World wm = fk(bvh.skel, bvh.sample(0.02));
      check(std::fabs(wm.p[0].z - 0.5f) < 1e-6f && std::fabs(heading_of(rotate(wm.q[0], Vec3(0, 0, 1))) - PI / 4) < 1e-5f,
            "bvh: sampling between frames interpolates position and rotation");
      check(pose_hash(bvh.sample(-1)) == pose_hash(bvh.frame(0)) && pose_hash(bvh.sample(99)) == pose_hash(bvh.frame(2)) &&
                pose_hash(bvh.sample(0.12, true)) == pose_hash(bvh.frame(0)),
            "bvh: time is clamped, or wraps when looping");
      const char* path = "/tmp/lk_rig_test.bvh";
      FILE* f = std::fopen(path, "w");
      if (f) { std::fputs(kBvh, f); std::fclose(f); }
      Bvh disk;
      check(f && Bvh::load(path, disk, 0.01f) && disk.data == bvh.data && pose_hash(disk.frame(1)) == pose_hash(bvh.frame(1)), "bvh: loads the same motion from a file");
      std::remove(path);
      Bvh bad;
      check(!bad.parse("HIERARCHY\nROOT a\n{\n OFFSET 0 0\n}") && !bad.error.empty() && !Bvh::load("/nonexistent/x.bvh", bad) && !bad.error.empty(),
            "bvh: malformed text and missing files are refused with a message");

      BvhMap map = map_bvh(bvh.skel);
      check(map.usable() && map.hips == 0 && map.head == head && map.hand[Left] == hand && map.foot[Right] == rfoot && map.chest == bvh.skel.find("Spine"),
            "bvh: common joint names map onto the mannequin");
      Skeleton other;
      for (const char* nm : {"mixamorig:Hips", "mixamorig:LeftUpLeg", "lfemur", "Bip01 R Thigh", "rShldr", "forearm.L"}) other.add(nm, -1, Vec3(0));
      BvhMap mo = map_bvh(other);
      check(mo.hips == 0 && mo.thigh[Left] == 1 && mo.arm[Right] == 4 && mo.forearm[Left] == 5, "bvh: prefixes, case and side letters are understood");
      // Retarget frame 0 (a T pose facing +Z): the mannequin's arms go out level, its legs hang.
      Mannequin m;
      Pose rp = retarget(bvh, bvh.frame(0), m);
      World wr = fk(m.skel, rp);
      Vec3 arm = normalize(wr.p[(size_t)m.hand[Left]] - wr.p[(size_t)m.upper_arm[Left]]);
      check(arm.x > 0.9999f && std::fabs(wr.p[(size_t)m.hips].y - m.hip_height()) < 1e-4f && std::fabs(wr.p[(size_t)m.foot[Left]].y - m.ankle_h) < 1e-4f &&
                m.look_dir(wr).z > 0.999f,
            "retarget: a T pose comes across with arms level, hips at the mannequin's own height, facing forward");
      Pose rp1 = retarget(bvh, bvh.frame(1), m);
      World wr1 = fk(m.skel, rp1);
      Vec3 up_arm = normalize(wr1.p[(size_t)m.forearm[Left]] - wr1.p[(size_t)m.upper_arm[Left]]);
      Vec3 fore = normalize(wr1.p[(size_t)m.hand[Left]] - wr1.p[(size_t)m.forearm[Left]]);
      Vec3 thigh = normalize(wr1.p[(size_t)m.shin[Left]] - wr1.p[(size_t)m.thigh[Left]]);
      Vec3 hang = normalize(wr1.p[(size_t)m.foot[Right]] - wr1.p[(size_t)m.thigh[Right]]);
      check(up_arm.y > 0.999f && fore.x < -0.999f && thigh.x > 0.999f && hang.y < -0.999f && rotate(rp1.rot[(size_t)m.hips], Vec3(0, 0, 1)).x > 0.999f,
            "retarget: limb directions and the facing of the hips follow the capture");
    }
  }

  // --- determinism --------------------------------------------------------------------------
  {
    Mannequin m;
    Path curved({{0, 0, 0}, {0, 0, 4}, {3, 0, 7}, {8, 0, 7}});
    auto run_all = [&]() {
      uint32_t h = 1;
      for (int i = 0; i < 60; ++i) {
        Pose p = walk_along(m, curved, 1.4f, i * 0.173);
        look_at(m, p, Vec3(2, 1.5f, 3));
        reach(m, p, Right, Vec3(1, 1.2f, 2), 0.5f);
        h = pose_hash(p, h);
        h = pose_hash(run_along(m, curved, 4.0f, i * 0.11), h);
      }
      return h;
    };
    uint32_t a = run_all();
    // Asking for frames in another order must not change any of them.
    Pose late = walk_along(m, curved, 1.4f, 9.0), early = walk_along(m, curved, 1.4f, 0.5);
    uint32_t b = run_all();
    check(a == b && pose_hash(late) == pose_hash(walk_along(m, curved, 1.4f, 9.0)) && pose_hash(early) == pose_hash(walk_along(m, curved, 1.4f, 0.5)),
          strf("repeat runs give identical poses (checksum %08x)", a).c_str());
  }

  std::printf("%s\n", failures ? "rig: FAILED" : "rig: all checks passed");
  return failures ? 1 : 0;
}
