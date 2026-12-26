// Checks for check.h. Renders a tiny three-shot film with the sketch renderer into a temporary
// folder, then states expectations whose outcome is known from the scene's geometry: some must
// pass, some must fail on a known frame, and a suggested fix is applied and rendered again to see
// that it works. Loader checks use folders written by hand and then damaged.
//
// Prints one line per check and returns non-zero if any fails. `--show` also prints the report
// table to stderr and keeps the folder.
#include "kit/check.h"
#include "kit/film.h"
#include "kit/sketch.h"

#include <filesystem>
#include <fstream>
#include <unistd.h>

namespace fs = std::filesystem;
using lk::check::Expect;
using lk::check::Report;
using lk::check::Result;
using lk::check::Status;

static int failures = 0;

static void check(bool ok, const std::string& what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what.c_str());
  if (!ok) ++failures;
}
static bool near(double a, double b, double tol) { return std::fabs(a - b) <= tol; }

// What the second render changes to apply a suggested fix.
struct Setup {
  float lens1 = 35;      // lens of shot 1
  float dist1 = 8;       // camera distance from the origin along z in shot 1
  float pan1 = 0;        // degrees the camera of shot 1 is panned to the right
  bool jump = false;     // the camera of shot 2 jumps 2 m sideways at its frame 6
};

// Three shots of 12 frames at 160x90. A ball of radius 0.5 rolls along +x on the ground and a tower
// stands behind it on the left.
//   1 wide:    locked camera on +z, ball rolls from x = -2 to 0, so it moves right on screen.
//   2 push:    camera pushes in from z = 7 to 4 (0.27 m per frame), ball rolls from -0.5 to 1.
//   3 reverse: camera on -z, so the ball rolling +x now moves left on screen; the lens zooms 1 mm
//              per frame; frame 6 of the shot is black.
static void make_film(lk::Film& film, Setup su) {
  film.render = lk::sketch::render;
  film.preview_q.scale = 1;
  film.preview_q.spp = 1;
  film.preview_q.motion_blur = false;
  film.build = [](lk::Scene& s) {
    s.add("ground", lk::shape::plane(60, 60), lk::Material::diffuse(lk::Vec3(0.45f)));
    s.add("ball", lk::shape::sphere(0.5f, 32, 16), lk::Material::diffuse(lk::Vec3(0.8f, 0.2f, 0.1f)));
    s.add("tower", lk::shape::box(0.3f, 1.0f, 0.3f), lk::Material::diffuse(lk::Vec3(0.2f, 0.3f, 0.8f)),
          lk::Mat4::translate(lk::Vec3(-2.5f, 1.0f, -3.0f)));
    s.add_light(lk::Light::sun(lk::Vec3(-0.4f, -1.0f, -0.5f), lk::Vec3(1), 3.0f));
  };
  film.animate = [](const lk::FrameCtx&, lk::Scene& s) {
    s.sky.strength = 1;
    s.lights[0].intensity = 3;
  };
  film.shot("wide", 0.5, [su](const lk::FrameCtx& f, lk::Scene& s, lk::Camera& cam) {
    s["ball"].xf = lk::Mat4::translate(lk::Vec3(-2.0f + 2.0f * (float)f.u, 0.5f, 0));
    cam.pos = lk::Vec3(0, 1.5f, su.dist1);
    // Panning right turns the view about +Y by a negative angle.
    cam.target = cam.pos + lk::xf_dir(lk::Mat4::rotate_y(-lk::radians(su.pan1)), lk::Vec3(0, 0.8f, 0) - cam.pos);
  }).lens(su.lens1).describe("locked wide, ball rolls in from the left");
  film.shot("push", 0.5, [su](const lk::FrameCtx& f, lk::Scene& s, lk::Camera& cam) {
    s["ball"].xf = lk::Mat4::translate(lk::Vec3(-0.5f + 1.5f * (float)f.u, 0.5f, 0));
    cam.pos = lk::Vec3(su.jump && f.local >= 6 ? 2.0f : 0.0f, 1.2f, 7.0f - 3.0f * (float)f.u);
    cam.target = lk::Vec3(0, 0.5f, 0);
  }).lens(35).describe("push in");
  film.shot("reverse", 0.5, [](const lk::FrameCtx& f, lk::Scene& s, lk::Camera& cam) {
    s["ball"].xf = lk::Mat4::translate(lk::Vec3(-1.0f + 2.0f * (float)f.u, 0.5f, 0));
    cam.pos = lk::Vec3(0, 1.5f, -8.0f);
    cam.target = lk::Vec3(0, 0.8f, 0);
    cam.focal_mm = 35.0f + (float)f.local;
    if (f.local == 6) {
      s.sky.strength = 0;
      s.lights[0].intensity = 0;
    }
  }).lens(35).describe("from the far side");
}

// Writes the files the driver would write, from geometry alone: each named object's box is the
// projection of its bounding box, and luma is a constant. Used when ffmpeg is missing, and as the
// well-formed folder that the loader checks then damage.
static void write_by_hand(lk::Film& film, const std::string& dir, int width = 160, int height = 90) {
  film.width = width;
  film.height = height;
  film.layout();
  film.write_timeline(dir);
  float aspect = (float)width / (float)height;
  for (size_t si = 0; si < film.shots.size(); ++si) {
    std::ofstream out(dir + lk::strf("/metrics-shot-%02d.jsonl", (int)si + 1));
    for (int local = 0; local < film.shots[si].frames; ++local) {
      lk::Camera cam = film.evaluate((int)si, local, 0.0, lk::Mode::Preview);
      lk::FrameCtx f = film.ctx((int)si, local, 0.0, lk::Mode::Preview);
      bool black = film.scene.sky.strength == 0;
      out << lk::strf("{\"frame\": %d, \"shot\": %d, \"local\": %d, \"story\": %.5f, \"render_s\": 0.001, \"luma_mean\": %.4f, \"luma_p01\": %.4f, "
                      "\"luma_p50\": %.4f, \"luma_p99\": %.4f, \"clip_low\": %.5f, \"clip_high\": %.5f, "
                      "\"cam\": {\"pos\": [%.4f, %.4f, %.4f], \"target\": [%.4f, %.4f, %.4f], \"focal_mm\": %.3f, \"fstop\": %.2f, \"focus\": %.3f}, \"objects\": {",
                      f.frame, f.shot + 1, f.local, f.story, black ? 0.0 : 0.5, black ? 0.0 : 0.2, black ? 0.0 : 0.5, black ? 0.0 : 0.8, black ? 1.0 : 0.0,
                      0.0, cam.pos.x, cam.pos.y, cam.pos.z, cam.target.x, cam.target.y, cam.target.z, cam.focal_mm, cam.fstop, cam.focus_distance());
      bool first = true;
      for (const lk::Object& o : film.scene.objects) {
        if (o.name == "ground") continue;
        lk::Aabb b = film.scene.meshes[(size_t)o.mesh]->bounds();
        double x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
        bool front = true;
        for (int k = 0; k < 8; ++k) {
          lk::Vec3 p = lk::xf_point(o.xf, lk::Vec3(k & 1 ? b.hi.x : b.lo.x, k & 2 ? b.hi.y : b.lo.y, k & 4 ? b.hi.z : b.lo.z));
          lk::Vec2 s;
          front = cam.project(p, aspect, s) && front;
          x0 = std::min<double>(x0, s.x); y0 = std::min<double>(y0, s.y);
          x1 = std::max<double>(x1, s.x); y1 = std::max<double>(y1, s.y);
        }
        x0 = std::max(0.0, x0); y0 = std::max(0.0, y0); x1 = std::min(1.0, x1); y1 = std::min(1.0, y1);
        if (!front || x1 <= x0 || y1 <= y0) continue;
        // A ball fills pi/4 of its box.
        double area = (x1 - x0) * (y1 - y0) * (o.name == "ball" ? 0.785 : 1.0);
        out << lk::strf("%s\"%s\": {\"area\": %.5f, \"box\": [%.4f, %.4f, %.4f, %.4f]}", first ? "" : ", ", o.name.c_str(), area, x0, y0, x1, y1);
        first = false;
      }
      out << "}}\n";
    }
  }
}

// One frame record written by hand in the driver's current format, with the fields added after the
// first version: depth_min, cam.sensor_mm, cam.roll and each object's dist (left out when negative).
struct HandObj { const char* name; double x0, y0, x1, y1, area, dist; };
static std::string hand_row(int frame, int shot, int local, const lk::Camera& cam, double depth_min, double luma, const std::vector<HandObj>& objs) {
  std::string s = lk::strf("{\"frame\": %d, \"shot\": %d, \"local\": %d, \"story\": 0, \"render_s\": 0.001, \"luma_mean\": %.4f, \"luma_p01\": %.4f, "
                           "\"luma_p50\": %.4f, \"luma_p99\": %.4f, \"clip_low\": %.5f, \"clip_high\": 0, \"depth_min\": %.4f, "
                           "\"cam\": {\"pos\": [%.6f, %.6f, %.6f], \"target\": [%.6f, %.6f, %.6f], \"focal_mm\": %.3f, \"sensor_mm\": %.3f, "
                           "\"roll\": %.5f, \"fstop\": 0, \"focus\": 1}, \"objects\": {",
                           frame, shot, local, luma, luma * 0.4, luma, luma * 1.6, luma > 0 ? 0.0 : 1.0, depth_min, cam.pos.x, cam.pos.y, cam.pos.z,
                           cam.target.x, cam.target.y, cam.target.z, cam.focal_mm, cam.sensor_mm, cam.roll);
  bool first = true;
  for (const HandObj& o : objs) {
    s += lk::strf("%s\"%s\": {\"area\": %.5f, \"box\": [%.4f, %.4f, %.4f, %.4f]", first ? "" : ", ", o.name, o.area, o.x0, o.y0, o.x1, o.y1);
    if (o.dist >= 0) s += lk::strf(", \"dist\": %.4f", o.dist);
    s += "}";
    first = false;
  }
  return s + "}}\n";
}

// Two shots of 12 frames with a figure made of two named parts, as a mannequin is made of many.
//   1 pass:  locked camera; the robot walks from x = -3 to -1, so it moves right on screen.
//   2 track: the camera travels beside the robot from x = -1 to 1 and keeps it in the middle.
static void make_track(lk::Film& film) {
  film.render = lk::sketch::render;
  film.preview_q.scale = 1;
  film.preview_q.spp = 1;
  film.preview_q.motion_blur = false;
  film.build = [](lk::Scene& s) {
    s.add("ground", lk::shape::plane(60, 60), lk::Material::diffuse(lk::Vec3(0.45f)));
    s.add("robot.body", lk::shape::box(0.3f, 0.5f, 0.2f), lk::Material::diffuse(lk::Vec3(0.8f, 0.5f, 0.1f)));
    s.add("robot.head", lk::shape::sphere(0.25f, 24, 12), lk::Material::diffuse(lk::Vec3(0.9f, 0.8f, 0.2f)));
    s.add("post", lk::shape::box(0.1f, 1.0f, 0.1f), lk::Material::diffuse(lk::Vec3(0.2f, 0.3f, 0.8f)), lk::Mat4::translate(lk::Vec3(3.0f, 1.0f, -2.0f)));
    s.add_light(lk::Light::sun(lk::Vec3(-0.4f, -1.0f, -0.5f), lk::Vec3(1), 3.0f));
  };
  auto place = [](lk::Scene& s, float x) {
    s["robot.body"].xf = lk::Mat4::translate(lk::Vec3(x, 0.5f, 0));
    s["robot.head"].xf = lk::Mat4::translate(lk::Vec3(x, 1.25f, 0));
  };
  film.shot("pass", 0.5, [place](const lk::FrameCtx& f, lk::Scene& s, lk::Camera& cam) {
    place(s, -3.0f + 2.0f * (float)f.u);
    cam.pos = lk::Vec3(0, 1.2f, 9.0f);
    cam.target = lk::Vec3(0, 0.8f, 0);
  }).lens(35);
  film.shot("track", 0.5, [place](const lk::FrameCtx& f, lk::Scene& s, lk::Camera& cam) {
    float x = -1.0f + 2.0f * (float)f.u;
    place(s, x);
    cam.pos = lk::Vec3(x, 1.2f, 6.0f);
    cam.target = lk::Vec3(x, 0.8f, 0);
  }).lens(35);
}

static std::string slurp(const std::string& path) {
  std::string text;
  lk::Json::read_text(path, text);
  return text;
}
static void spit(const std::string& path, const std::string& text) {
  std::ofstream out(path, std::ios::binary);
  out << text;
}

// One result by shot, subject and a part of the expectation's words. A missing result comes back
// as a failed check and an empty record.
static Result res(const Report& rep, int shot, const std::string& subject, const std::string& part) {
  const Result* r = rep.find(subject, part, shot);
  if (!r) check(false, "result exists: shot " + std::to_string(shot) + " " + subject + " '" + part + "'");
  return r ? *r : Result();
}
static bool passed(const Result& r) { return r.status == Status::Pass; }

// The expectations for the three-shot film. Returns the list; `known_failures` is how many of the
// results must fail.
static Expect expectations() {
  Expect ex;
  ex.film().shots(3).seconds(1.4, 1.6).fps(24).size(160, 90);  // all pass
  ex.film().shots(4);                                           // fails
  ex.film().duration(2.0);                                      // fails: 1.5 s
  ex.all().seconds(0.4, 0.6);                                   // passes on each shot
  ex.shot(2).seconds(1.0);                                      // fails: 12 frames short
  ex.shot("push").frames(12, 12);                               // by name, passes
  ex.shot("nowhere").seconds(0.1);                              // fails: no such shot
  ex.shot(7).seconds(0.1);                                      // fails: no such shot

  // Shot 1: sizes, position, direction.
  ex.shot(1).object("ball").visible().height(0.15, 0.30).in_frame().in_safe_area(0.05).moves_right().at_start().x(0.15, 0.35).at_end().x(0.45, 0.55);
  ex.shot(1).object("ball").height(0.30, 0.45);                 // fails: too small, with a lens and a distance to try
  ex.shot(1).object("ball").moves_left();                       // fails: it moves right
  ex.shot(1).object("ball").x(0.45, 0.55);                      // fails from the first frame
  ex.shot(1).object("ball").sometime().x(0.45, 0.55);           // passes: true at the end
  ex.shot(1).object("ball").mostly(0.5).x(0.0, 0.49);           // passes on most frames
  ex.shot(1).object("ball").at(0.5).y(0.3, 0.9).at_frame(-1).width(0.05, 0.3).at_seconds(0.25).area(0.005, 0.1).around(0.38, 0.56, 0.05);
  ex.shot(1).object("ball").starts_near(0.25, 0.6, 0.12).ends_near(0.9, 0.1, 0.05);  // second fails
  ex.shot(1).object("ball").below("tower").at_end().right_of("tower").left_of("tower");  // the last fails
  ex.shot(1).object("tower").absent();                          // fails: it is in view
  ex.shot(1).object("tower").during_frames(5, 11).still().sometime().visible();
  ex.shot(1).object("tower").still();                           // fails: the ball rolls in front of it and changes its visible box
  ex.shot(1).object("ghost").absent();                          // passes: nothing by that name
  ex.shot(1).object("ghost").visible();                         // fails, and lists the names that exist
  ex.shot(1).camera().locked().lens_fixed().above_ground().height(1.4, 1.6).distance(7, 9);
  ex.shot(1).camera().travels(1.0);                             // fails: the camera is locked

  // Shot 2: the push in.
  ex.shot(2).object("ball").grows(1.3).moves_right(0.05);
  ex.shot(2).object("ball").shrinks();                          // fails
  ex.shot(2).object("ball").height(0.30, 0.35);                 // fails: its size changes too much for any one lens to fix
  ex.shot(2).camera().step_max(0.05);                           // fails from shot frame 1: 0.27 m per frame
  ex.shot(2).camera().speed_max(10).accel_max(1.0).jerk_max(50).turn_max(60).turn_accel_max(400).lens_fixed().travels(2.5);
  ex.shot(2).camera().above_ground(0, 2.0);                     // fails: 1.2 m up, 2 m asked
  ex.advise("the crane is only 2 m tall");

  // Shot 3: reversed side, zoom, one black frame.
  ex.shot(3).object("ball").moves_left();
  ex.shot(3).object("tower").in_frame();                        // fails: cut by the right edge
  ex.shot(3).camera().lens_change_max(10);                      // fails: 24 mm/s
  ex.shot(3).camera().lens(30, 50);
  ex.shot(3).exposure().no_black_frames();                      // fails on shot frame 6
  ex.shot(3).exposure().no_flicker(0.05);                       // fails on shot frame 6
  ex.shot(3).exposure().clip_low_max(0.5);                      // fails on shot frame 6
  ex.shot(3).exposure().step_max(0.1);                          // fails on shot frame 6
  ex.shot(3).exposure().during_frames(0, 5).no_black_frames().no_flicker(0.05);

  // Light on the shots without the black frame.
  ex.shot(1).exposure().median(0.05, 0.98).mean(0.05, 0.98).p01(0.0, 0.9).p99(0.1, 1.0).no_clipping(0.5).no_black_frames().no_blown_frames().no_flicker().step_max();
  ex.shot(2).exposure().median(0.0, 0.01);                      // fails: far brighter

  // A measure of the author's own: the ball never covers more of the frame than the tower in shot 1.
  ex.shot(1).measure("ball area over tower area", "ratio", 0, 1.6, [](const lk::check::FrameRow& r) {
    const lk::check::Seen* ball = r.find("ball");
    const lk::check::Seen* tower = r.find("tower");
    return ball && tower && tower->area > 0 ? ball->area / tower->area : lk::check::NaN;
  });

  // Cuts.
  ex.cut(1).keeps_direction("ball").keeps_sides("ball", "tower");
  ex.cut(2, 3).keeps_direction("ball");                         // fails: the camera crossed the line
  ex.cut("push").keeps_sides("ball", "tower");                  // fails for the same reason
  ex.cut(3).keeps_direction("ball");                            // fails: no cut follows the last shot
  return ex;
}

int main(int argc, char** argv) {
  bool show = argc > 1 && std::string(argv[1]) == "--show";
  lk::set_threads(2);
  lk::Timer timer;
  std::string tmp = (fs::temp_directory_path() / ("lk_check_test_" + std::to_string((long)getpid()))).string();
  fs::remove_all(tmp);
  fs::create_directories(tmp);

  // ------------------------------------------------------------------ the film, rendered for real
  bool real = lk::have_ffmpeg();
  std::string folder = tmp + "/film/preview";
  Expect ex = expectations();
  int rc = -1;
  {
    lk::Film film("check-demo", 160, 90, 24);
    make_film(film, Setup());
    if (real) {
      std::string out = tmp + "/film";
      const char* args[] = {"check-demo", "--out", out.c_str(), "--quiet", "--threads", "2", "--check", nullptr};
      std::vector<char*> av;
      for (const char* a : args) av.push_back(const_cast<char*>(a));
      lk::check::Options opt;
      opt.print = false;
      rc = lk::check::run_film(film, lk::Options(), (int)av.size() - 1, av.data(), ex, opt);
      check(rc == 3, "run_film renders, honours --check and returns 3 because expectations fail (got " + std::to_string(rc) + ")");
    } else {
      std::printf("note: ffmpeg was not found, so the film is not rendered; the checks run on files written by hand from the same scene\n");
      fs::create_directories(folder);
      write_by_hand(film, folder);
      lk::check::Options opt;
      opt.print = false;
      rc = lk::check::run(ex, folder, opt);
      check(rc == 3, "run returns 3 because expectations fail");
    }
  }
  lk::check::Run run = lk::check::load(folder);
  check(run.ok() && run.shots.size() == 3 && run.frames == 36 && run.fps == 24 && run.width == 160 && run.mode == "preview",
        "loads the timeline: 3 shots, 36 frames, 24 fps, preview");
  bool all_measured = run.ok();
  for (const lk::check::ShotData& s : run.shots) all_measured = all_measured && s.measured && s.rows.size() == 12;
  check(all_measured && run.warnings.empty(), "every shot has 12 measured frames and nothing to warn about");
  check(run.ok() && run.shots[1].name == "push" && run.shots[1].start == 12 && run.shots[1].rows[3].frame == 15 && run.cuts.size() == 2 &&
            run.cuts[1] == 24,
        "shot table and cuts match the film");
  if (!all_measured) {
    for (const std::string& e : run.errors) std::printf("     %s\n", e.c_str());
    for (const std::string& w : run.warnings) std::printf("     %s\n", w.c_str());
    std::printf("check: FAILED (the film folder could not be read)\n");
    return 1;
  }
  const lk::check::FrameRow& r0 = run.shots[0].rows[0];
  check(r0.has_cam && near(r0.pos[2], 8, 1e-3) && near(r0.focal_mm, 35, 1e-3) && r0.find("ball") && r0.find("tower") && !r0.find("ghost"),
        "frame rows carry the camera and the named objects");
  // Geometry: a 1 m ball 8.03 m away through a 35 mm lens on a 20.25 mm tall frame.
  double expect_h = 2 * std::tan(std::asin(0.5 / std::sqrt(8.0 * 8.0 + 1.0 + 1.0))) * 35.0 / 20.25;
  check(near(r0.find("ball")->box.height(), expect_h, real ? 0.03 : 0.04),
        lk::strf("ball height on screen %.3f agrees with the pinhole value %.3f", r0.find("ball")->box.height(), expect_h));

  lk::check::Options named;
  named.program = "check-demo";  // what run_film took from argv[0]
  Report rep = lk::check::evaluate(ex, run, named);
  if (show) rep.print(stderr);

  // Film and shot lengths.
  check(passed(res(rep, 0, "film", "number of shots")) && res(rep, 0, "film", "number of shots").measured == 3, "film: 3 shots passes");
  check(passed(res(rep, 0, "film", "running time")) && near(res(rep, 0, "film", "running time").measured, 1.5, 1e-9), "film: 1.5 s lies in 1.4..1.6");
  check(passed(res(rep, 0, "film", "frame rate")) && passed(res(rep, 0, "film", "frame width")), "film: frame rate and size pass");
  int shots4 = 0, dur_fail = 0;
  for (const Result& r : rep.results) {
    if (r.subject == "film" && r.what == "number of shots" && r.failed() && r.hint == "add 1 shot") ++shots4;
    if (r.subject == "film" && r.what == "running time" && r.failed() && r.fix_value("add_frames") == 11) ++dur_fail;
  }
  check(shots4 == 1, "film: asking for 4 shots fails and says to add 1");
  check(dur_fail == 1, "film: asking for 2.0 s fails and says to add 11 frames");
  int len_ok = 0;
  for (const Result& r : rep.results) len_ok += r.subject == "shot" && r.what == "length" && passed(r) && near(r.measured, 0.5, 1e-9) ? 1 : 0;
  check(len_ok == 3, "all(): the length expectation gives one passing line per shot");
  {
    const Result* r = nullptr;
    for (const Result& q : rep.results)
      if (q.subject == "shot" && q.shot == 2 && q.failed()) r = &q;
    check(r && r->fix_value("add_frames") == 12 && near(r->fix_value("seconds"), 1.0, 1e-9), "shot 2: 1.0 s asked, fails, says to add 12 frames");
  }
  check(passed(res(rep, 2, "shot", "length in frames")), "a shot is found by name");
  int unknown = 0;
  for (const Result& r : rep.results) unknown += r.failed() && r.what == "refers to a shot of the film" ? 1 : 0;
  check(unknown == 3, "unknown shot names and numbers fail with the list of shots (3 cases)");

  // Shot 1, the ball.
  const Result& h = res(rep, 1, "ball", "height as a share of the frame on all frames");
  check(passed(h) && h.seen_min > 0.15 && h.seen_max < 0.30 && h.frame == -1, "shot 1: ball height within 0.15..0.30 on all frames");
  check(passed(res(rep, 1, "ball", "visible")) && passed(res(rep, 1, "ball", "inside the frame")) && passed(res(rep, 1, "ball", "inside the safe area")),
        "shot 1: ball is visible, inside the frame and inside the safe area");
  const Result& mr = res(rep, 1, "ball", "moves right");
  check(passed(mr) && near(mr.measured, 0.243, 0.03), lk::strf("shot 1: ball moves right by %.3f of the width (geometry says 0.243)", mr.measured));
  check(passed(res(rep, 1, "ball", "centre x on the first frame")) && passed(res(rep, 1, "ball", "centre x on the last frame")),
        "shot 1: ball starts on the left and ends in the middle");
  const Result& ml = res(rep, 1, "ball", "moves left");
  check(ml.failed() && ml.measured < -0.2 && ml.hint.find("opposite way") != std::string::npos, "shot 1: 'moves left' fails and says it travels the opposite way");
  const Result* xa = nullptr;
  const Result* xs = nullptr;
  const Result* xm = nullptr;
  for (const Result& r : rep.results) {
    if (r.shot != 1 || r.subject != "ball") continue;
    if (r.what == "centre x on all frames") xa = &r;
    if (r.what == "centre x on at least one frame") xs = &r;
    if (r.what == "centre x on at least 50% of frames") xm = &r;
  }
  check(xa && xa->failed() && xa->frame == 0 && xa->local == 0 && xa->bad_frames >= 8 && xa->frames == 12,
        "shot 1: centre x in 0.45..0.55 on all frames fails from frame 0");
  check(xs && passed(*xs) && xs->frame == -1, "shot 1: the same on at least one frame passes");
  check(xm && passed(*xm), "shot 1: 'mostly' passes when most frames meet it");
  check(passed(res(rep, 1, "ball", "centre y at 50% of the shot")) && passed(res(rep, 1, "ball", "width as a share of the frame on shot frame -1")) &&
            passed(res(rep, 1, "ball", "area as a share of the frame at 0.25 s")) && passed(res(rep, 1, "ball", "centre within 0.05 of (0.38, 0.56)")),
        "shot 1: expectations at a moment (progress, frame, seconds) pass");
  int near_pass = 0, near_fail = 0;
  for (const Result& r : rep.results)
    if (r.shot == 1 && r.subject == "ball" && r.what.find("centre within") == 0) (passed(r) ? near_pass : near_fail)++;
  check(near_pass == 2 && near_fail == 1, "shot 1: starts_near passes and a wrong ends_near fails");
  check(passed(res(rep, 1, "ball", "right of tower")) && passed(res(rep, 1, "ball", "below tower")) && res(rep, 1, "ball", "left of tower").failed(),
        "shot 1: ball ends right of the tower and stays below it; 'left of' fails");
  const Result& ta = res(rep, 1, "tower", "absent");
  check(ta.failed() && ta.frame == 0 && ta.bad_frames == 12 && ta.hint.find("Object::visible") != std::string::npos,
        "shot 1: 'tower absent' fails on all 12 frames and says how to hide it");
  check(passed(res(rep, 1, "tower", "centre on shot frames 5 to 11")) && res(rep, 1, "tower", "centre on shot frames 5 to 11").measured == 0 &&
            passed(res(rep, 1, "tower", "visible")),
        "shot 1: the tower stays exactly still once the ball has passed, and is seen");
  const Result& ts = res(rep, 1, "tower", "centre on all frames");
  check(ts.failed() && ts.measured > 0.02 && ts.measured < 0.06,
        lk::strf("shot 1: known limit, a box covers visible pixels only, so the ball crossing the still tower moves its box by %.3f", ts.measured));
  check(passed(res(rep, 1, "ghost", "absent")), "shot 1: an object that does not exist is absent");
  const Result& gv = res(rep, 1, "ghost", "visible");
  check(gv.failed() && gv.hint.find("no object named \"ghost\"") != std::string::npos && gv.hint.find("ball, ground, tower") != std::string::npos,
        "shot 1: 'ghost visible' fails and lists the names that were measured");
  check(passed(res(rep, 1, "camera", "locked off")) && passed(res(rep, 1, "camera", "zoom rate")) &&
            passed(res(rep, 1, "camera", "height above the ground")) && passed(res(rep, 1, "camera", "camera height")) &&
            passed(res(rep, 1, "camera", "distance to its target")),
        "shot 1: camera is locked, lens fixed, above ground, at the stated height and distance");
  const Result& tr = res(rep, 1, "camera", "travels");
  check(tr.failed() && tr.measured == 0 && tr.hint.find("add a move") != std::string::npos, "shot 1: 'camera travels 1 m' fails on a locked camera");

  // Shot 2, the push in.
  const Result& gr = res(rep, 2, "ball", "grows");
  check(passed(gr) && near(gr.measured, 7.0 / 4.0, 0.2), lk::strf("shot 2: ball grows %.2fx as the camera goes from 7 m to 4 m (about 1.75)", gr.measured));
  const Result& sh = res(rep, 2, "ball", "shrinks");
  check(sh.failed() && sh.fix_value("lens_mm") < 35, "shot 2: 'shrinks' fails and suggests a shorter lens at the end");
  check(passed(res(rep, 2, "ball", "moves right")), "shot 2: ball still moves right");
  const Result& vary = res(rep, 2, "ball", "height as a share");
  check(vary.failed() && vary.fix.empty() && vary.hint.find("its size changes by a factor of 1.7") != std::string::npos,
        "shot 2: a height range narrower than the push-in's change of size fails and says no single change can fix it");
  const Result& st = res(rep, 2, "camera", "distance moved between frames");
  check(st.failed() && st.frame == 13 && st.local == 1 && st.bad_frames == 11 && near(st.measured, 3.0 / 11.0, 2e-3) && st.hi == 0.05,
        lk::strf("shot 2: 5 cm step limit fails from film frame 13 with %.4f m per frame (3 m over 11 steps)", st.measured));
  check(near(st.fix_value("stretch_move"), (3.0 / 11.0) / 0.05, 0.1), "shot 2: the hint says to take 5.5 times as long");
  const Result& sp = res(rep, 2, "camera", "speed");
  check(passed(sp) && near(sp.seen_max, 24 * 3.0 / 11.0, 0.05), lk::strf("shot 2: speed %.2f m/s equals 24 x 3/11", sp.seen_max));
  check(passed(res(rep, 2, "camera", "acceleration")) && res(rep, 2, "camera", "acceleration").seen_max < 0.2 &&
            passed(res(rep, 2, "camera", "jerk")) && res(rep, 2, "camera", "jerk").seen_max < 12,
        "shot 2: a constant-speed move shows no acceleration or jerk beyond rounding");
  check(passed(res(rep, 2, "camera", "turn rate")) && passed(res(rep, 2, "camera", "turn acceleration")) && passed(res(rep, 2, "camera", "travels")),
        "shot 2: turn limits pass and the camera travels 3 m");
  const Result& ag = res(rep, 2, "camera", "height above the ground");
  check(ag.failed() && near(ag.fix_value("raise_camera_m"), 0.8, 1e-3) && ag.hint.find("the crane is only 2 m tall") != std::string::npos,
        "shot 2: 2 m clearance fails, says to raise the camera 0.8 m, and carries the author's advice");

  // Shot 3.
  check(passed(res(rep, 3, "ball", "moves left")), "shot 3: from the far side the ball moves left");
  const Result& tf = res(rep, 3, "tower", "inside the frame");
  check(tf.failed() && tf.frame == 24 && tf.fix_value("pan_right_deg") > 3 && tf.fix_value("pan_right_deg") < 12 &&
            tf.hint.find("pan right") != std::string::npos && tf.limit_text == "> 0",
        lk::strf("shot 3: the tower is cut by the right edge; the hint is to pan right, by %.1f deg as a first step", tf.fix_value("pan_right_deg")));
  const Result& lz = res(rep, 3, "camera", "zoom rate");
  check(lz.failed() && near(lz.measured, 24, 0.01) && lz.frame == 25, "shot 3: 1 mm per frame is 24 mm/s, over the 10 mm/s limit from frame 25");
  check(res(rep, 3, "camera", "focal length").seen_max == 46 && passed(res(rep, 3, "camera", "focal length")), "shot 3: lens stays in 30..50 mm");
  int black = 0, in_first_half = 0;
  for (const Result& r : rep.results) {
    if (r.shot != 3 || r.subject != "exposure") continue;
    if (r.what.find("shot frames 0 to 5") != std::string::npos) in_first_half += passed(r) ? 1 : 0;
    else if (r.failed() && r.frame == 30 && r.local == 6 && r.bad_frames >= 1) ++black;
  }
  check(black == 4, "shot 3: black frame, flicker, crushed blacks and luma step all fail on film frame 30 (got " + std::to_string(black) + " of 4)");
  check(in_first_half == 2, "shot 3: the same expectations over frames 0 to 5 pass");
  int light1 = 0;
  for (const Result& r : rep.results) light1 += r.shot == 1 && r.subject == "exposure" && passed(r) ? 1 : 0;
  check(light1 == 10, "shot 1: ten exposure expectations pass (got " + std::to_string(light1) + ")");
  const Result& md = res(rep, 2, "exposure", "median luma");
  check(md.failed() && md.fix_value("exposure_stops") < -3 && md.hint.find("lower the exposure") != std::string::npos,
        "shot 2: an absurdly dark median target fails and says to lower the exposure");

  const Result& own = res(rep, 1, "measure", "ball area over tower area");
  check(passed(own) && own.seen_min > 0.8 && own.seen_max < 1.6 && own.frames == 12,
        lk::strf("a measure of the author's own is judged like the built-in ones (ratio %.2f..%.2f)", own.seen_min, own.seen_max));

  // Cuts.
  int cut_ok = 0, cut_bad = 0, cut_none = 0;
  for (const Result& r : rep.results) {
    if (r.shot_name == "cut 1 > 2" && passed(r)) ++cut_ok;
    if (r.shot_name == "cut 2 > 3" && r.failed() && r.frame == 24 && r.hint.find("crossed the line") != std::string::npos) ++cut_bad;
    if (r.failed() && r.note.find("no cut follows") != std::string::npos) ++cut_none;
  }
  check(cut_ok == 2, "cut 1>2: screen direction and sides are kept");
  check(cut_bad == 2, "cut 2>3: direction and sides flip, both fail at film frame 24 and blame crossing the line");
  check(cut_none == 1, "a cut after the last shot is reported as an error in the expectation");

  // Totals and reports.
  int want_fail = 28;
  check(rep.failed() == want_fail && rep.skipped() == 0 && rep.passed() == (int)rep.results.size() - want_fail && !rep.ok() && rep.exit_code() == 3,
        lk::strf("totals: %d results, %d fail as designed, none skipped (got %d failed, %d skipped)", (int)rep.results.size(), want_fail, rep.failed(),
                 rep.skipped()));
  std::string table = rep.table();
  // The factor is measured from recorded camera positions, so allow for their rounding.
  double too_fast = 0;
  size_t move_at = table.find("-> the move is ");
  if (move_at != std::string::npos) too_fast = std::atof(table.c_str() + move_at + 15);
  check(table.find("FAIL  2 push") != std::string::npos && too_fast > 5.3 && too_fast < 5.6 && table.find("times too fast") != std::string::npos &&
            table.find("28 of " + std::to_string(rep.results.size()) + " expectations failed") != std::string::npos,
        "the table shows the failure, its hint and the totals");
  lk::Json cj;
  std::string err;
  bool json_ok = lk::Json::load(folder + "/check.json", cj, &err);
  check(json_ok && cj["failed"].integer() == want_fail && cj["results"].size() == rep.results.size() && !cj["ok"].boolean() &&
            cj["results"][st.id - 1]["frame"].integer() == 13 && near(cj["results"][st.id - 1]["measured"].number(), 3.0 / 11.0, 2e-3) &&
            cj["results"][st.id - 1]["limit_hi"].number() == 0.05 && cj["results"][st.id - 1]["fix"]["stretch_move"].number() > 5,
        "check.json was written by the run and holds status, measured value, limit, frame and fix");
  std::string md_text = slurp(folder + "/check.md");
  check(md_text.find("# Check report: check-demo (preview)") == 0 && md_text.find("**FAILED: 28 of") != std::string::npos &&
            md_text.find("--frame 13 --png check-f00013.png") != std::string::npos && md_text.find("| **FAIL** | 2 push | camera |") != std::string::npos &&
            md_text == rep.markdown() && slurp(folder + "/check.json") == rep.json().dump(2) + "\n",
        "check.md was written by the run: verdict, the command that shows the offending frame, and the full table");
  named.shots = {1};
  Report again = lk::check::evaluate(ex, lk::check::load(folder), named);
  check(again.json().dump() == rep.json().dump(), "evaluating twice gives the same bytes");

  // ------------------------------------------------------------------ apply a suggestion and render again
  {
    Expect one;
    one.shot(1).object("ball").height(0.30, 0.45);
    Report before = lk::check::evaluate(one, run);
    const Result& b = before.results[0];
    double lens = b.fix_value("lens_mm"), dist = b.fix_value("camera_distance_m");
    check(b.failed() && b.frame == 0 && lens > 45 && lens < 70 && dist > 4 && dist < 6.5 && b.hint.find("use a") != std::string::npos,
          lk::strf("too-small ball: fails from frame 0 and suggests a %.1f mm lens or a camera %.2f m away", lens, dist));
    for (int variant = 0; variant < 2; ++variant) {
      Setup su;
      // The camera sits at (0, 1.5, z) aimed at (0, 0.8, 0), so its distance to the target is sqrt(z^2 + 0.49).
      if (variant == 0) su.lens1 = (float)lens;
      else su.dist1 = (float)std::sqrt(std::max(0.0, dist * dist - 0.49));
      lk::Film film("check-fix", 160, 90, 24);
      make_film(film, su);
      std::string out = tmp + (variant == 0 ? "/fix-lens" : "/fix-move");
      if (real) {
        lk::Options o;
        o.out = out; o.quiet = true; o.threads = 2; o.shots = {0};
        check(film.run(o) == 0, variant == 0 ? "re-render shot 1 with the suggested lens" : "re-render shot 1 with the suggested camera distance");
        lk::check::Options opt;
        opt.shots = {1};
        opt.print = false;
        Report after = lk::check::evaluate(one, out + "/preview", opt);
        check(after.ok() && after.results.size() == 1 && passed(after.results[0]),
              lk::strf("after the fix the ball height is %s and the expectation passes", after.results.empty() ? "?" : after.results[0].measured_text.c_str()));
        // Only shot 1 was rendered: the other shots have no measurements and are skipped, not failed.
        Expect others;
        others.all().object("ball").visible();
        Report part = lk::check::evaluate(others, out + "/preview", opt);
        check(part.ok() && part.passed() == 1 && part.skipped() == 2, "shots that were not rendered in a partial run are skipped, not failed");
        lk::check::Options whole;
        whole.print = false;
        check(lk::check::evaluate(others, out + "/preview", whole).failed() == 2, "the same shots fail when the whole film was supposed to be there");
      } else {
        fs::create_directories(out + "/preview");
        write_by_hand(film, out + "/preview");
        Report after = lk::check::evaluate(one, out + "/preview");
        check(after.ok() && passed(after.results[0]), "after the fix the expectation passes (files written by hand)");
      }
    }
  }

  // A safe area the ball starts outside of: apply the suggested pan and render again.
  {
    Expect one;
    one.shot(1).object("ball").in_safe_area(0.25);
    Report before = lk::check::evaluate(one, run);
    double pan = before.results[0].fix_value("pan_right_deg");
    check(before.results[0].failed() && before.results[0].frame == 0 && pan < -2 && pan > -8 && before.results[0].hint.find("pan left") != std::string::npos,
          lk::strf("ball 0.19 from the left edge with 0.25 asked: fails from frame 0 and suggests panning left %.2f deg", -pan));
    Setup su;
    su.pan1 = (float)pan;
    lk::Film film("check-pan", 160, 90, 24);
    make_film(film, su);
    std::string out = tmp + "/fix-pan";
    if (real) {
      lk::Options o;
      o.out = out; o.quiet = true; o.threads = 2; o.shots = {0};
      film.run(o);
    } else {
      fs::create_directories(out + "/preview");
      write_by_hand(film, out + "/preview");
    }
    Report after = lk::check::evaluate(one, out + "/preview");
    check(after.results.size() == 1 && passed(after.results[0]) && after.results[0].seen_min >= 0.25,
          lk::strf("after the pan the ball keeps %s from every edge and the expectation passes", after.results.empty() ? "?" : after.results[0].measured_text.c_str()));
  }

  // A camera path with a break in it, from files written by hand.
  {
    Setup su;
    su.jump = true;
    lk::Film film("check-jump", 160, 90, 24);
    make_film(film, su);
    std::string out = tmp + "/jump/preview";
    fs::create_directories(out);
    write_by_hand(film, out);
    Expect one;
    one.shot(2).camera().step_max(0.5).accel_max(50).jerk_max(2000);
    one.shot(2).camera().during_frames(0, 5).step_max(0.5).accel_max(50);
    one.shot(2).camera().during_frames(8, 11).step_max(0.5).accel_max(50);
    Report j = lk::check::evaluate(one, out);
    bool named = j.results.size() == 7;
    for (int k = 0; named && k < 3; ++k)
      named = j.results[(size_t)k].failed() && j.results[(size_t)k].local == 6 && j.results[(size_t)k].frame == 18 &&
              j.results[(size_t)k].hint.find("the camera jumps 2.02 m between shot frames 5 and 6") != std::string::npos &&
              j.results[(size_t)k].fix_value("jump_at_shot_frame") == 6;
    check(named, "a 2 m break in the camera path fails the step, acceleration and jerk limits at film frame 18, and each hint names the jump");
    check(named && near(j.results[0].measured, std::sqrt(4.0 + 9.0 / 121.0), 1e-3) && j.results[0].bad_frames == 1 &&
              near(j.results[1].measured, 2.0 * 24 * 24, 2.0),
          "the jump measures 2.02 m in one step and 1152 m/s^2");
    check(named && j.passed() == 4, "the frames before and after the break pass the same limits");
  }

  // ------------------------------------------------------------------ the loader against damaged folders
  {
    std::string good = tmp + "/hand/guide";
    fs::create_directories(good);
    lk::Film film("by-hand", 160, 90, 24);
    make_film(film, Setup());
    write_by_hand(film, good);
    lk::check::Run hand = lk::check::load(good + "/");
    check(hand.ok() && hand.warnings.empty() && hand.mode == "guide" && hand.shots[2].measured && hand.shots[2].rows[11].find("ball"),
          "a folder written by hand loads, and its mode is read from the folder name");
    Expect light;
    light.all().exposure().no_black_frames();
    light.all().object("ball").visible();
    Report g = lk::check::evaluate(light, hand);
    check(g.skipped() == 3 && g.passed() == 3 && g.ok() && g.results[0].note.find("guide frames") != std::string::npos,
          "exposure expectations are skipped on guide frames, other expectations still run");
    if (real) {
      // The same scene, projected by hand and rendered: the two should agree to about a pixel.
      double worst = 0;
      for (int si = 0; si < 3; ++si)
        for (int i = 0; i < 12; ++i) {
          const lk::check::Seen* a = run.shots[(size_t)si].rows[(size_t)i].find("ball");
          const lk::check::Seen* b = hand.shots[(size_t)si].rows[(size_t)i].find("ball");
          if (!a || !b) { worst = 1; continue; }
          worst = std::max(worst, std::max(std::fabs(a->box.cx() - b->box.cx()), std::fabs(a->box.cy() - b->box.cy())));
        }
      check(worst < 0.03, lk::strf("rendered and projected ball centres agree on all 36 frames (worst difference %.4f of the frame)", worst));
    }

    auto copy_to = [&](const std::string& name) {
      std::string d = tmp + "/" + name + "/preview";
      fs::create_directories(d);
      for (const auto& e : fs::directory_iterator(good)) fs::copy_file(e.path(), d + "/" + e.path().filename().string(), fs::copy_options::overwrite_existing);
      return d;
    };
    Expect any;
    any.all().object("ball").visible();
    any.film().shots(3);

    lk::check::Run none = lk::check::load(tmp + "/no-such-folder");
    check(!none.ok() && none.errors[0].find("timeline.json") != std::string::npos && none.errors[0].find("render the film first") != std::string::npos,
          "a missing folder is an error that names timeline.json");
    lk::check::Run parent = lk::check::load(tmp + "/hand");
    check(!parent.ok() && parent.errors[0].find("/hand/guide, pass that folder") != std::string::npos, "the parent of a mode folder is an error that points at the mode folder");
    Report bad = lk::check::evaluate(any, tmp + "/no-such-folder");
    lk::check::Options silent;
    silent.print = false;
    check(!bad.ok() && bad.exit_code() == 3 && bad.results.empty() && bad.table().find("error: cannot read") != std::string::npos &&
              bad.markdown().find("could not be checked") != std::string::npos && lk::check::run(any, tmp + "/no-such-folder", silent) == 3,
          "checking a missing folder gives exit code 3 and says why in the table and the Markdown");

    std::string d = copy_to("broken-timeline");
    spit(d + "/timeline.json", "{\n  \"name\": \"x\",\n  \"shots\": [\n");
    lk::check::Run r1 = lk::check::load(d);
    check(!r1.ok() && r1.errors[0].find("timeline.json") != std::string::npos && r1.errors[0].find("line") != std::string::npos,
          "a cut-off timeline.json is an error with the line number");
    spit(d + "/timeline.json", "{\"name\": \"x\", \"fps\": 24}");
    check(!lk::check::load(d).ok() && lk::check::load(d).errors[0].find("no \"shots\" list") != std::string::npos, "a timeline without shots is an error");
    spit(d + "/timeline.json", "{\"name\": \"x\", \"fps\": 24, \"frames\": 30, \"shots\": [{\"index\": 1, \"name\": \"a\", \"start\": 0, \"end\": 11, \"frames\": 12}, "
                               "{\"index\": 2, \"name\": \"b\", \"start\": 14, \"end\": 25, \"frames\": 12}]}");
    lk::check::Run r2 = lk::check::load(d);
    check(!r2.ok() && r2.errors[0].find("shot 2 covers frames 14 to 25 but should start at 12") != std::string::npos, "a timeline whose shots do not join up is an error");
    spit(d + "/timeline.json", "{\"name\": \"x\", \"fps\": 0, \"frames\": 12, \"shots\": [{\"index\": 1, \"name\": \"a\", \"start\": 0, \"end\": 11, \"frames\": 12}]}");
    check(!lk::check::load(d).ok() && lk::check::load(d).errors[0].find("\"fps\"") != std::string::npos, "a timeline without a frame rate is an error");

    d = copy_to("missing-metrics");
    fs::remove(d + "/metrics-shot-02.jsonl");
    lk::check::Run r3 = lk::check::load(d);
    check(r3.ok() && r3.shots[0].measured && !r3.shots[1].measured && r3.shots[1].problem.find("metrics-shot-02.jsonl is missing") != std::string::npos &&
              r3.warnings.size() == 1,
          "a missing metrics file leaves the film loadable and marks that shot as not measured");
    Report m = lk::check::evaluate(any, r3);
    const Result& m2 = m.results[1];
    check(m.failed() == 1 && m.passed() == 3 && m2.failed() && m2.shot == 2 && m2.measured_text == "no data" && m2.hint.find("--shot 2") != std::string::npos,
          "expectations on the unmeasured shot fail with 'no data' and the command to render it; the rest still pass");
    lk::check::Options lenient;
    lenient.skip_unmeasured = true;
    check(lk::check::evaluate(any, r3, lenient).ok() && lk::check::evaluate(any, r3, lenient).skipped() == 1, "with skip_unmeasured the same shot is skipped");

    d = copy_to("broken-line");
    std::string text = slurp(d + "/metrics-shot-01.jsonl");
    spit(d + "/metrics-shot-01.jsonl", text.substr(0, text.size() - 40));
    lk::check::Run r4 = lk::check::load(d);
    check(r4.ok() && !r4.shots[0].measured && r4.shots[0].problem.find("line 12") != std::string::npos && r4.shots[0].problem.find("interrupted") != std::string::npos,
          "a metrics file cut off mid-line names line 12 and suggests an interrupted render");

    d = copy_to("short");
    text = slurp(d + "/metrics-shot-03.jsonl");
    size_t cut_at = 0;
    for (int k = 0; k < 5; ++k) cut_at = text.find('\n', cut_at) + 1;
    spit(d + "/metrics-shot-03.jsonl", text.substr(0, cut_at));
    lk::check::Run r5 = lk::check::load(d);
    check(!r5.shots[2].measured && r5.shots[2].problem.find("has 5 of the shot's 12 frames; frame 5 to 11 is missing") != std::string::npos,
          "a metrics file with 5 of 12 frames says which frames are missing");
    spit(d + "/metrics-shot-03.jsonl", text + text.substr(0, cut_at));
    lk::check::Run r6 = lk::check::load(d);
    check(r6.shots[2].measured && r6.shots[2].repeated == 5 && r6.warnings.size() == 1 && r6.warnings[0].find("more than once") != std::string::npos,
          "frames measured twice (an appended --frames run) load, with a note");
    spit(d + "/metrics-shot-03.jsonl", "");
    check(!lk::check::load(d).shots[2].measured && lk::check::load(d).shots[2].problem.find("is empty") != std::string::npos, "an empty metrics file is reported");

    d = copy_to("stale");
    // The film was shortened to 10 frames per shot after shot 2 was last rendered.
    lk::Film shorter("by-hand", 160, 90, 24);
    make_film(shorter, Setup());
    for (lk::Shot& s : shorter.shots) s.seconds = 10.0 / 24.0;
    shorter.layout();
    shorter.write_timeline(d);
    lk::check::Run r7 = lk::check::load(d);
    check(r7.ok() && !r7.shots[1].measured && r7.shots[1].problem.find("older version of the film") != std::string::npos &&
              r7.shots[1].problem.find("line 1 says film frame 12") != std::string::npos,
          "measurements that do not match the timeline are called stale, with the line that disagrees");
    check(!r7.shots[0].measured && r7.shots[0].problem.find("is frame 10 of the shot, but the timeline gives the shot 10 frames") != std::string::npos,
          "a metrics file with more frames than the shot is called stale");
    spit(d + "/metrics-shot-01.jsonl", "{\"frame\": 0, \"shot\": 2, \"local\": 0}\n");
    check(lk::check::load(d).shots[0].problem.find("is for shot 2, not shot 1") != std::string::npos, "a metrics file from another shot is rejected");
    spit(d + "/metrics-shot-01.jsonl", "[1, 2, 3]\n");
    check(lk::check::load(d).shots[0].problem.find("is not a frame record") != std::string::npos, "a line that is not a frame record is rejected");

    // Fields the driver does not write yet: absent ones are skipped, present ones are used.
    d = copy_to("fields");
    std::string rows;
    for (int i = 0; i < 12; ++i)
      rows += lk::strf("{\"frame\": %d, \"shot\": 1, \"local\": %d, \"objects\": {\"ball\": {\"area\": 0.01, \"box\": [0.45, 0.45, 0.55, 0.55], \"dist\": 20}}}\n", i, i);
    spit(d + "/metrics-shot-01.jsonl", rows);
    Expect bare;
    bare.shot(1).camera().step_max(0.05).above_ground();
    bare.shot(1).exposure().median(0.2, 0.8).no_flicker();
    bare.shot(1).object("ball").height(0.2, 0.4);
    Report br = lk::check::evaluate(bare, d);
    check(br.skipped() == 4 && br.failed() == 1 && br.results[0].note.find("no camera record") != std::string::npos &&
              br.results[2].note.find("no luma_p50") != std::string::npos,
          "rows without camera or luma fields skip those expectations and say which field is missing");
    check(near(br.results[4].fix_value("camera_distance_m"), 20 / (0.2 * 1.05 / 0.1), 1e-6) && br.results[4].hint.find("assume") == std::string::npos &&
              br.results[4].fix_value("lens_mm", -1) == -1,
          "a recorded object distance is used for the advice, and no lens is suggested when none was recorded");

    // ---------------------------------------------------------------- a figure made of named parts
    // Shot 1: a mannequin's parts under one prefix, a name that only starts the same way, and a
    // second figure. Shot 2: the camera travels with the figure; one frame has the lens inside an
    // object and one shows only sky. Shot 3 keeps its rows in the first format, without the new fields.
    d = copy_to("parts");
    {
      lk::Camera cam;
      cam.pos = lk::Vec3(0, 1.5f, 8); cam.target = lk::Vec3(0, 0.8f, 0); cam.focal_mm = 35;
      std::vector<HandObj> cast = {{"hero.head", 0.45, 0.10, 0.55, 0.25, 0.012, 4.0},  {"hero.chest", 0.40, 0.25, 0.60, 0.55, 0.050, 4.2},
                                   {"hero.foot.L", 0.42, 0.85, 0.50, 0.90, 0.003, 4.1}, {"hero.foot.R", 0.52, 0.86, 0.60, 0.90, 0.003, -1},
                                   {"heron", 0.80, 0.05, 0.95, 0.20, 0.020, 9.0},       {"villain.head", 0.10, 0.40, 0.20, 0.50, 0.008, 6.0}};
      std::string one, two;
      for (int i = 0; i < 12; ++i) {
        one += hand_row(i, 1, i, cam, 3.5, 0.5, cast);
        lk::Camera moving = cam;
        moving.pos.x = moving.target.x = 0.25f * (float)i;
        two += hand_row(12 + i, 2, i, moving, i == 6 ? 0.004 : i == 7 ? -1.0 : 2.0, i == 6 ? 0.0 : 0.5, cast);
      }
      spit(d + "/metrics-shot-01.jsonl", one);
      spit(d + "/metrics-shot-02.jsonl", two);
    }
    lk::check::Run parts = lk::check::load(d);
    const lk::check::Seen* whole = parts.ok() && parts.shots[0].measured ? parts.shots[0].rows[0].find("hero.*") : nullptr;
    check(whole && whole->parts == 4 && near(whole->box.x0, 0.40, 1e-9) && near(whole->box.y0, 0.10, 1e-9) && near(whole->box.x1, 0.60, 1e-9) &&
              near(whole->box.y1, 0.90, 1e-9) && near(whole->area, 0.068, 1e-9),
          "\"hero.*\" is the four parts of hero as one: the box around their boxes and their areas added; \"heron\" is not one of them");
    check(whole && near(whole->dist, (0.012 * 4.0 + 0.050 * 4.2 + 0.003 * 4.1) / 0.065, 1e-9),
          lk::strf("the distance of the whole is the mean of its parts' distances weighted by area (%.4f m); a part without one is left out", whole ? whole->dist : 0.0));
    check(parts.ok() && parts.shots[0].rows[0].find("hero") == nullptr && parts.shots[0].rows[0].find("nobody.*") == nullptr &&
              parts.shots[0].rows[0].find("heron") && parts.shots[0].rows[0].find("heron")->parts == 1,
          "a plain name still matches exactly, and a pattern that matches nothing is not seen");
    Expect pe;
    pe.shot(1).object("hero.*").height(0.79, 0.81).width(0.19, 0.21).area(0.067, 0.069).in_frame().x(0.49, 0.51).y(0.49, 0.51).still().distance(4.1, 4.2);
    pe.shot(1).object("hero.foot.?").width(0.17, 0.19);            // the two feet
    pe.shot(1).object("*.head").left_of("heron").above("hero.foot.*");
    pe.cut(1).keeps_sides("villain.*", "hero.*");
    pe.shot(1).object("hero").visible();                            // fails: says to write "hero.*"
    pe.shot(1).object("nobody.*").visible();                        // fails: nothing matches
    pe.shot(1).object("hero.*").height(0.90, 1.00);                 // fails: too small, and the advice uses the distance of the whole
    pe.shot(1).object("hero.*").distance(5.0, 6.0);                 // fails: 4.16 m
    pe.shot(1).object("hero.foot.R").distance(1.0, 9.0);            // skipped: that object has no distance
    pe.shot(3).object("ball").distance(1.0, 99.0);                  // skipped: the first format has none
    pe.shot(3).camera().clear_of(0.5);                              // skipped likewise
    pe.shot(1).camera().clear_of(3.0);
    pe.shot(2).camera().clear_of(0.5);                              // fails on shot frame 6
    pe.shot(2).exposure().no_black_frames();                        // fails on shot frame 6, and says why
    pe.cut(1).keeps_direction("hero.*");                            // fails: still on both sides, tracked after the cut
    Report pr = lk::check::evaluate(pe, parts);
    if (show) pr.print(stderr);
    const Result& ph = res(pr, 1, "hero.*", "height as a share");
    check(passed(ph) && near(ph.measured, 0.80, 1e-9) && passed(res(pr, 1, "hero.*", "width as a share")) && passed(res(pr, 1, "hero.*", "area as a share")) &&
              passed(res(pr, 1, "hero.*", "inside the frame")) && passed(res(pr, 1, "hero.*", "centre x")) && passed(res(pr, 1, "hero.*", "centre y")) &&
              passed(res(pr, 1, "hero.*", "stays still")),
          "a figure of many parts is checked as a whole: height 0.80, width, area, in frame, centre, still");
    check(passed(res(pr, 1, "hero.foot.?", "width as a share")) && near(res(pr, 1, "hero.foot.?", "width as a share").measured, 0.18, 1e-9) &&
              passed(res(pr, 1, "*.head", "left of heron")) && passed(res(pr, 1, "*.head", "above hero.foot.*")) && passed(res(pr, 1, "villain.* and hero.*", "keep their sides")),
          "'?' matches one character; patterns work for the other object of a comparison and across a cut");
    const Result& pn = res(pr, 1, "hero", "visible");
    check(pn.failed() && pn.hint.find("no object is named \"hero\" itself, but 4 are named like \"hero.<part>\"") != std::string::npos &&
              pn.hint.find("object(\"hero.*\")") != std::string::npos,
          "naming the figure itself fails and says to write object(\"hero.*\")");
    check(res(pr, 1, "nobody.*", "visible").failed() && res(pr, 1, "nobody.*", "visible").hint.find("no object with a name like \"nobody.*\"") != std::string::npos,
          "a pattern that matches nothing fails and says so");
    const Result& pb = res(pr, 1, "hero.*", "height as a share of the frame on all frames");
    const Result* small = nullptr;
    for (const Result& r : pr.results)
      if (r.shot == 1 && r.subject == "hero.*" && r.failed() && r.what.find("height") == 0) small = &r;
    double k_size = std::min(0.9 / 0.8 * 1.05, std::sqrt((0.9 / 0.8) * (1.0 / 0.8)));
    check(passed(pb) && small && near(small->fix_value("camera_distance_m"), whole->dist / k_size, 1e-6) && small->hint.find("assume") == std::string::npos &&
              small->hint.find("from 4.16 m") != std::string::npos,
          "a figure that is too small: the camera move is worked out from the figure's own distance, 4.16 m, not from the camera's target");

    // The distance of an object and the nearest surface.
    const Result& pd = res(pr, 1, "hero.*", "distance from the camera");
    const Result* far_r = nullptr;
    for (const Result& r : pr.results)
      if (r.shot == 1 && r.subject == "hero.*" && r.failed() && r.what.find("distance from the camera") == 0) far_r = &r;
    check(passed(pd) && near(pd.measured, whole->dist, 1e-9) && far_r && near(far_r->measured, whole->dist, 1e-9) &&
              near(far_r->fix_value("camera_distance_m"), 5.05, 1e-9) && near(far_r->fix_value("move_closer_m"), whole->dist - 5.05, 1e-9) &&
              far_r->hint.find("further from it") != std::string::npos,
          "object distance: 4.16 m lies in 4.1..4.2; asking for 5..6 fails and says to move the camera 0.89 m further away");
    int no_dist = 0;
    for (const Result& r : pr.results)
      no_dist += r.status == Status::Skip && (r.note.find("objects.<name>.dist") != std::string::npos || r.note.find("no depth_min") != std::string::npos) ? 1 : 0;
    check(no_dist == 3 && pr.skipped() == 3 && parts.shots[2].measured && std::isnan(parts.shots[2].rows[0].depth_min) &&
              std::isnan(parts.shots[2].rows[0].roll) && std::isnan(parts.shots[2].rows[0].find("ball")->dist),
          "rows in the first format still load; distance and clear_of are skipped there, with the missing field named");
    const Result& c1 = res(pr, 1, "camera", "nearest surface");
    const Result& c2 = res(pr, 2, "camera", "nearest surface");
    check(passed(c1) && near(c1.measured, 3.5, 1e-9) && c2.failed() && c2.local == 6 && c2.frame == 18 && c2.bad_frames == 1 && near(c2.measured, 0.004, 1e-9) &&
              near(c2.fix_value("move_away_m"), 0.496, 1e-9) && c2.hint.find("inside an object") != std::string::npos,
          "clear_of: 3.5 m clears 3 m; a surface 4 mm from the lens on one frame fails there, and the frame with only sky is clear");
    const Result& bk = res(pr, 2, "exposure", "no black frame");
    check(bk.failed() && bk.local == 6 && bk.hint.find("the nearest surface is 0.004 m from the lens") != std::string::npos,
          "a black frame with a surface against the lens is blamed on that, not on the lights");

    // A cut into a tracking shot.
    const Result& kd = res(pr, 1, "hero.*", "keeps its screen direction");
    check(kd.failed() && kd.measured_text == "no clear motion" && kd.hint.find("on either side of the cut") != std::string::npos &&
              kd.hint.find("in shot 2 the camera is tracking it") != std::string::npos && kd.hint.find("ex.shot(2).object(\"hero.*\").still()") != std::string::npos &&
              kd.hint.find("in shot 1 the camera") == std::string::npos && kd.fix_value("tracking_shot") == 2 && near(kd.fix_value("camera_travel_m"), 2.75, 1e-6),
          "keeps_direction into a shot whose camera travels 2.75 m with the object says the camera is tracking it and suggests still(); the locked shot gets no such remark");

    // A rolled camera with a Super 35 sensor: the pan and tilt suggested for an object outside the
    // safe area are applied to the camera, and the object lands where the advice aimed.
    {
      const double aspect = 160.0 / 90.0;
      lk::Camera cam;
      cam.pos = lk::Vec3(0, 1.5f, 8); cam.target = lk::Vec3(0, 0.8f, 0); cam.focal_mm = 35; cam.sensor_mm = 24.89f; cam.roll = 0.35f;
      lk::Vec3 lamp(2.4f, 1.6f, 0.0f);
      lk::Vec2 at;
      cam.project(lamp, (float)aspect, at);
      std::string rows;
      for (int i = 0; i < 12; ++i) rows += hand_row(i, 1, i, cam, 3.0, 0.5, {{"lamp", at.x - 0.02, at.y - 0.02, at.x + 0.02, at.y + 0.02, 0.001, 8.2}});
      d = copy_to("rolled");
      spit(d + "/metrics-shot-01.jsonl", rows);
      Expect re;
      re.shot(1).object("lamp").in_safe_area(0.1);
      Report rr = lk::check::evaluate(re, d);
      const Result& lr = rr.results[0];
      double pan = lr.fix_value("pan_right_deg", 0), tilt = lr.fix_value("tilt_up_deg", 0);
      lk::Vec3 view = lk::xf_dir(lk::Mat4::rotate_y(-lk::radians((float)pan)), cam.target - cam.pos);
      lk::Vec3 fwd = lk::normalize(view), right = lk::normalize(lk::cross(fwd, lk::Vec3(0, 1, 0))), up = lk::cross(right, fwd);
      lk::Camera turned = cam;
      turned.target = cam.pos + (fwd * std::cos(lk::radians((float)tilt)) + up * std::sin(lk::radians((float)tilt))) * lk::length(view);
      lk::Vec2 now;
      turned.project(lamp, (float)aspect, now);
      check(lr.failed() && at.x > 0.9 && std::fabs(at.y - 0.5) < 0.3 && pan > 1 && tilt != 0 && lr.hint.find("36 mm sensor assumed") == std::string::npos &&
                lr.hint.find("rolled 20.1 deg") != std::string::npos && now.x + 0.02 < 0.9 && now.x + 0.02 > 0.86 && std::fabs(now.y - at.y) < 0.012,
            lk::strf("rolled 20 deg on a 24.89 mm sensor: lamp at (%.3f, %.3f) is outside the safe area; pan %.2f and tilt %.2f deg put it at (%.3f, %.3f), "
                     "inside and at the same height", at.x, at.y, pan, tilt, now.x, now.y));
    }
  }

  // ------------------------------------------------------------------ the fields the driver records now, and a tracking shot rendered
  if (real) {
    // Shot 1 frame 0: camera at (0, 1.5, 8) aimed at (0, 0.8, 0), ball centre at (-2, 0.5, 0). The
    // nearest surface is the ground along the bottom edge of the frame.
    double pitch = std::atan(0.7 / 8.0), half_v = std::atan(36.0 / (2 * 35.0 * 160.0 / 90.0));
    double ground = 1.5 / std::sin(pitch + half_v);
    check(run.render_width == 160 && run.render_height == 90 && near(r0.sensor_mm, 36, 1e-6) && near(r0.roll, 0, 1e-6) &&
              near(r0.find("ball")->dist, std::sqrt(69.0), 2e-3) && near(r0.depth_min, ground, 0.08),
          lk::strf("the driver records render size, sensor, roll, the ball %.3f m away (geometry %.3f) and the nearest surface %.2f m away (ground at the "
                   "frame's bottom edge %.2f)", r0.find("ball")->dist, std::sqrt(69.0), r0.depth_min, ground));
    Expect fe;
    fe.shot(1).object("ball").distance(8.0, 8.4);    // it rolls from 8.31 m to 8.06 m
    fe.shot(1).object("ball").distance(8.2, 9.0);    // fails at the end of the shot
    fe.shot(1).camera().clear_of(3.5);
    fe.shot(1).camera().clear_of(5.0);               // fails: the ground is 4.2 m away at the bottom of the frame
    fe.shot(1).object("ball").height(0.30, 0.45);    // too small; the advice starts from the ball's own distance
    Report fr = lk::check::evaluate(fe, run);
    check(fr.results.size() == 5 && passed(fr.results[0]) && near(fr.results[0].seen_max, std::sqrt(69.0), 2e-3) && near(fr.results[0].seen_min, std::sqrt(65.0), 2e-3) &&
              fr.results[1].failed() && fr.results[1].local > 0 && passed(fr.results[2]) && fr.results[3].failed() &&
              near(fr.results[3].fix_value("move_away_m"), 5.0 - ground, 0.08) && fr.results[4].hint.find("assume") == std::string::npos,
          "on rendered frames: the ball's distance follows the geometry, clear_of measures the ground, and size advice no longer assumes the camera's aim");
  }
  {
    lk::Film film("check-track", 160, 90, 24);
    make_track(film);
    std::string out = tmp + "/track";
    if (real) {
      lk::Options o;
      o.out = out; o.quiet = true; o.threads = 2;
      check(film.run(o) == 0, "render the two-shot tracking film");
    } else {
      fs::create_directories(out + "/preview");
      write_by_hand(film, out + "/preview");
    }
    lk::check::Run tr_run = lk::check::load(out + "/preview");
    Expect te;
    te.shot(1).object("robot.*").height(0.2, 0.4).moves_right().in_frame();
    te.shot(2).object("robot.*").still().x(0.45, 0.55);
    te.shot(2).camera().travels(1.9);
    te.cut(1).keeps_direction("robot.*");            // fails: the camera tracks the robot after the cut
    te.cut(1).keeps_direction("robot");              // fails: no object has that name
    Report tr = lk::check::evaluate(te, tr_run);
    if (show) tr.print(stderr);
    bool loaded = tr_run.ok() && tr_run.shots.size() == 2 && tr_run.shots[0].measured && tr_run.shots[1].measured;
    const lk::check::Seen* body = loaded ? tr_run.shots[0].rows[0].find("robot.body") : nullptr;
    const lk::check::Seen* head = loaded ? tr_run.shots[0].rows[0].find("robot.head") : nullptr;
    const lk::check::Seen* robot = loaded ? tr_run.shots[0].rows[0].find("robot.*") : nullptr;
    // A 1.5 m figure about 9 m along the lens axis, through 35 mm on a 20.25 mm tall frame.
    check(body && head && robot && robot->parts == 2 && robot->box.y0 == head->box.y0 && robot->box.y1 == body->box.y1 &&
              near(robot->area, body->area + head->area, 1e-12) && near(robot->box.height(), 1.5 / 9.0 * 35.0 / 20.25, 0.03) &&
              robot->box.height() > body->box.height() + 0.05,
          lk::strf("a rendered figure of two parts measures %.3f of the frame height as a whole (pinhole %.3f); its body alone %.3f", robot ? robot->box.height() : 0.0,
                   1.5 / 9.0 * 35.0 / 20.25, body ? body->box.height() : 0.0));
    check(tr.results.size() == 8 && tr.passed() == 6, lk::strf("the whole robot is the right size, moves right, stays in frame, and holds still while tracked (%d of 6 pass)", tr.passed()));
    const Result& tk = tr.results.size() == 8 ? tr.results[6] : Result();
    check(tk.failed() && tk.measured_text == "no clear motion" && tk.hint.find("after the cut") != std::string::npos &&
              tk.hint.find("in shot 2 the camera is tracking it (the camera travels 2 m") != std::string::npos &&
              tk.hint.find("ex.shot(2).object(\"robot.*\").still()") != std::string::npos && tk.fix_value("tracking_shot") == 2,
          "keeps_direction into the tracking shot: the hint says the camera is tracking the robot and suggests still() for shot 2");
    const Result& tn = tr.results.size() == 8 ? tr.results[7] : Result();
    check(tn.failed() && tn.hint.find("object(\"robot.*\")") != std::string::npos, "keeps_direction on the figure's bare name says to write \"robot.*\"");
  }

  // ------------------------------------------------------------------ small pieces
  {
    const char* args[] = {"film", "--check", "--shot", "2", "--check", nullptr};
    std::vector<char*> av;
    for (const char* a : args) av.push_back(const_cast<char*>(a));
    int ac = 5;
    bool had = lk::check::take_flag(ac, av.data());
    check(had && ac == 3 && std::string(av[1]) == "--shot" && std::string(av[2]) == "2" && av[3] == nullptr && !lk::check::take_flag(ac, av.data()),
          "take_flag removes --check and keeps the other arguments in order");
    lk::check::expect().clear();
    lk::check::expect().shot(1).object("ball").visible();
    check(&lk::check::expect() == &lk::check::expect() && lk::check::expect().size() == 1, "expect() is one list for the whole program");
    lk::check::expect().clear();
    check(lk::check::detail::wild_match("hero.*", "hero.foot.L") && !lk::check::detail::wild_match("hero.*", "heron") &&
              lk::check::detail::wild_match("*.wheel.?L", "car.wheel.FL") && !lk::check::detail::wild_match("*.wheel.?L", "car.wheel.FR") &&
              lk::check::detail::wild_match("*", "") && !lk::check::detail::wild_match("a?c", "ac") && lk::check::detail::wild_match("a*b*c", "a-b-b-c"),
          "wildcards: * is any run of characters, ? is any one");
    check(lk::check::detail::num(0.2134) == "0.213" && lk::check::detail::num(12.34) == "12.3" && lk::check::detail::num(1234.5) == "1234" &&
              lk::check::detail::num(0.5) == "0.5" && lk::check::detail::num(3) == "3" && lk::check::detail::range_text(0.2, 0.4) == "0.2..0.4" &&
              lk::check::detail::range_text(0.2, lk::check::Inf) == ">= 0.2",
          "numbers and ranges print short");
  }

  double seconds = timer.seconds();
  if (show && real && argc > 2) {
    // Stills of the three shots, to look at: check_test --show <folder>
    for (int frame : {0, 11, 12, 23, 24, 35}) {
      lk::Film film("check-demo", 480, 270, 24);
      make_film(film, Setup());
      lk::Options o;
      o.out = tmp + "/stills"; o.quiet = true; o.threads = 2; o.still = frame;
      o.still_path = std::string(argv[2]) + lk::strf("/demo-f%02d.png", frame);
      film.run(o);
    }
  }
  if (show) std::fprintf(stderr, "kept %s\n", tmp.c_str());
  else fs::remove_all(tmp);
  check(seconds < 10, lk::strf("the whole test took %.2f s", seconds));
  std::printf("%s\n", failures ? "check: FAILED" : "check: all checks passed");
  return failures ? 1 : 0;
}
