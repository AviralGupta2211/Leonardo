// check.h - expectations a shot must meet, evaluated on the numbers a film run measured.
//
// An agent that writes a film cannot trust its own impression of a frame. The film driver measures
// every frame it renders and leaves `timeline.json` and one `metrics-shot-NN.jsonl` per shot in the
// output folder. This module reads those files, compares them with expectations written down before
// rendering, and says pass or fail with the measured value, the limit, the first offending frame and,
// where it can be computed, what to change. It needs no renderer: only json.h and the files.
//
//   lk::check::Expect ex;
//   ex.film().shots(3).seconds(4.0, 6.0);
//   ex.shot(2).object("car").height(0.20, 0.40);          // share of frame height, on all frames
//   ex.shot("tower").object("tower").in_safe_area();       // by shot name
//   ex.all().exposure().no_clipping(0.01).no_flicker();    // every shot
//   ex.shot(3).object("ball").moves_right();
//   ex.shot(3).object("hero.*").height(0.5, 0.8);          // every object whose name matches, as one
//   ex.all().camera().step_max(0.05).above_ground();       // metres between frames; stays above y = 0
//   ex.cut(1, 2).keeps_direction("car");
//   lk::check::Report rep = lk::check::evaluate(ex, "renders/demo/preview");
//   rep.print();
//   return rep.exit_code();
//
// Screen positions and sizes are fractions of the frame: x runs 0 (left) to 1 (right), y runs 0 (top)
// to 1 (bottom). Shots are numbered from 1, as in the shot list and `--shot`.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <functional>
#include <limits>
#include <map>
#include <string>
#include <utility>
#include <vector>

#include "json.h"

namespace lk {
namespace check {

constexpr double NaN = std::numeric_limits<double>::quiet_NaN();
constexpr double Inf = std::numeric_limits<double>::infinity();

namespace detail {

inline std::string sf(const char* fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  va_list ap2;
  va_copy(ap2, ap);
  int n = std::vsnprintf(nullptr, 0, fmt, ap);
  va_end(ap);
  std::string s(n > 0 ? (size_t)n : 0, '\0');
  if (n > 0) std::vsnprintf(&s[0], (size_t)n + 1, fmt, ap2);
  va_end(ap2);
  return s;
}

// A number for people: about three significant digits, no exponent, no trailing zeros.
inline std::string num(double v) {
  if (std::isnan(v)) return "-";
  if (std::isinf(v)) return v > 0 ? "inf" : "-inf";
  double a = std::fabs(v);
  std::string s = a >= 100 ? sf("%.0f", v) : a >= 10 ? sf("%.1f", v) : a >= 1 ? sf("%.2f", v) : a >= 0.01 ? sf("%.3f", v) : sf("%.5f", v);
  if (s.find('.') != std::string::npos) {
    while (s.back() == '0') s.pop_back();
    if (s.back() == '.') s.pop_back();
  }
  return s == "-0" ? "0" : s;
}

inline bool readable(const std::string& path) {
  FILE* f = std::fopen(path.c_str(), "rb");
  if (!f) return false;
  std::fclose(f);
  return true;
}

inline std::string base_name(const std::string& p) {
  size_t end = p.find_last_not_of('/');
  if (end == std::string::npos) return "";
  size_t k = p.find_last_of('/', end);
  return p.substr(k == std::string::npos ? 0 : k + 1, end - (k == std::string::npos ? 0 : k + 1) + 1);
}

// Object names as patterns: `*` stands for any run of characters and `?` for any one character.
inline bool is_wild(const std::string& name) { return name.find_first_of("*?") != std::string::npos; }
inline bool wild_match(const std::string& pattern, const std::string& text) {
  size_t p = 0, i = 0, star = std::string::npos, mark = 0;
  while (i < text.size()) {
    if (p < pattern.size() && (pattern[p] == '?' || pattern[p] == text[i])) { ++p; ++i; }
    else if (p < pattern.size() && pattern[p] == '*') { star = p++; mark = i; }
    else if (star != std::string::npos) { p = star + 1; i = ++mark; }
    else return false;
  }
  while (p < pattern.size() && pattern[p] == '*') ++p;
  return p == pattern.size();
}

// Display luma back to linear light, ignoring the look's tone curve. Only for rough exposure advice.
inline double to_linear(double v) {
  v = std::max(0.0, std::min(1.0, v));
  return v <= 0.04045 ? v / 12.92 : std::pow((v + 0.055) / 1.055, 2.4);
}

}  // namespace detail

// ---------------------------------------------------------------------------------------------
// What a film run left behind
// ---------------------------------------------------------------------------------------------
// A bounding box on screen, as fractions of the frame, origin top-left.
struct Box {
  double x0 = 0, y0 = 0, x1 = 0, y1 = 0;
  double width() const { return x1 - x0; }
  double height() const { return y1 - y0; }
  double cx() const { return 0.5 * (x0 + x1); }
  double cy() const { return 0.5 * (y0 + y1); }
  // Distance from the box to the nearest frame edge; 0 when it touches one.
  double clearance() const { return std::min(std::min(x0, y0), std::min(1.0 - x1, 1.0 - y1)); }
};

// One named object on one frame. An object that covers no pixel has no entry at all.
struct Seen {
  double area = 0;    // visible pixels as a share of the frame; hidden parts do not count
  Box box;            // around the visible pixels
  double dist = NaN;  // metres from the camera to the centre of its bounds; NaN where the driver did not record it
  int parts = 1;      // how many objects this stands for: more than one for a name with a wildcard
};

struct FrameRow {
  bool present = false;  // false: the file had no line for this frame
  int frame = 0;         // frame number in the film
  int local = 0;         // frame number in the shot
  double story = NaN, render_s = NaN;
  double luma_mean = NaN, luma_p01 = NaN, luma_p50 = NaN, luma_p99 = NaN;  // display values 0..1
  double clip_low = NaN, clip_high = NaN;                                  // share of pixels at the limits
  // Nearest surface in the frame, metres along the ray from the camera: -1 when the frame shows no
  // surface at all (only sky), NaN when the file is from a driver that did not record it.
  double depth_min = NaN;
  bool has_cam = false;
  double pos[3] = {0, 0, 0}, target[3] = {0, 0, 0};
  double focal_mm = NaN, fstop = NaN, focus = NaN;
  double sensor_mm = NaN;  // NaN in older files; 36 is assumed where an angle is needed
  double roll = NaN;       // radians, positive tips the horizon clockwise; NaN in older files, taken as level
  std::map<std::string, Seen> objects;
  mutable std::map<std::string, Seen> groups;  // what find() has already worked out for names with a wildcard

  // The object of that name on this frame, or null when it covers no pixel. A name that no object
  // has and that holds `*` (any run of characters) or `?` (any one character) stands for every
  // object it matches, measured as one: "hero.*" is the whole of a mannequin called hero. The
  // answer is kept in `groups`, so do not judge one loaded Run from two threads at once.
  const Seen* find(const std::string& name) const {
    auto it = objects.find(name);
    if (it != objects.end()) return &it->second;
    if (!detail::is_wild(name)) return nullptr;
    auto g = groups.find(name);
    if (g == groups.end()) g = groups.emplace(name, together(name)).first;
    return g->second.parts > 0 ? &g->second : nullptr;
  }
  // Every object whose name matches the pattern, as one: the box around all their boxes, their
  // areas added (no pixel belongs to two objects), and the mean of their distances weighted by
  // area. `parts` is how many matched; 0 means none did.
  Seen together(const std::string& pattern) const {
    Seen all;
    all.parts = 0;
    double weight = 0, sum = 0, plain = 0;
    int with_dist = 0;
    for (const auto& kv : objects) {
      if (!detail::wild_match(pattern, kv.first)) continue;
      const Seen& o = kv.second;
      if (all.parts == 0) all.box = o.box;
      else {
        all.box.x0 = std::min(all.box.x0, o.box.x0); all.box.y0 = std::min(all.box.y0, o.box.y0);
        all.box.x1 = std::max(all.box.x1, o.box.x1); all.box.y1 = std::max(all.box.y1, o.box.y1);
      }
      all.area += o.area;
      ++all.parts;
      if (std::isfinite(o.dist)) {
        weight += o.area; sum += o.area * o.dist; plain += o.dist;
        ++with_dist;
      }
    }
    if (with_dist > 0) all.dist = weight > 0 ? sum / weight : plain / with_dist;
    return all;
  }
  double target_distance() const {
    double d = 0;
    for (int k = 0; k < 3; ++k) d += (target[k] - pos[k]) * (target[k] - pos[k]);
    return std::sqrt(d);
  }
};

struct ShotData {
  int index = 0;  // from 1
  std::string name, note;
  int start = 0, end = 0, frames = 0;  // film frame numbers, end inclusive
  double start_seconds = 0, seconds = 0, lens_mm = NaN, story_start = 0, speed = 1;
  std::string metrics_path;
  std::vector<FrameRow> rows;  // one per frame of the shot when `measured`
  bool measured = false;       // every frame has a valid line
  std::string problem;         // why not, when !measured
  int repeated = 0;            // lines that replaced an earlier line for the same frame

  std::string label() const { return detail::sf("%d %s", index, name.c_str()); }
  // Names of every object measured anywhere in the shot.
  std::vector<std::string> names() const {
    std::map<std::string, int> all;
    for (const FrameRow& r : rows)
      for (const auto& kv : r.objects) all[kv.first] = 1;
    std::vector<std::string> out;
    for (const auto& kv : all) out.push_back(kv.first);
    return out;
  }
};

// Everything read from one output folder.
struct Run {
  std::string dir, name;
  std::string mode;  // "guide", "preview", "final", or empty when it cannot be told
  double fps = 24;
  int width = 0, height = 0, frames = 0;
  // The size the frames were measured at: a preview renders smaller than the film and is enlarged.
  // The film's own size when the timeline does not say.
  int render_width = 0, render_height = 0;
  double seconds = 0;
  std::vector<ShotData> shots;
  std::vector<int> cuts;
  std::vector<std::string> errors;    // the folder cannot be checked at all
  std::vector<std::string> warnings;  // worth knowing, not fatal

  bool ok() const { return errors.empty(); }
  double aspect() const { return height > 0 ? (double)width / height : 16.0 / 9.0; }
  // One measured pixel as a share of the frame width or height; 0 when the size is unknown.
  double pixel_x() const { return render_width > 0 ? 1.0 / render_width : 0.0; }
  double pixel_y() const { return render_height > 0 ? 1.0 / render_height : 0.0; }
  const ShotData* shot(int number) const {
    return number >= 1 && number <= (int)shots.size() ? &shots[(size_t)number - 1] : nullptr;
  }
};

namespace detail {

inline bool vec3(const Json& j, double* out) {
  if (!j.is_array() || j.size() != 3) return false;
  for (int k = 0; k < 3; ++k) {
    if (!j[k].is_number()) return false;
    out[k] = j[k].number();
  }
  return true;
}

// Reads one shot's measurements and checks them against the timeline. Fills s.problem on failure.
inline void load_metrics(ShotData& s) {
  std::vector<Json> lines;
  std::string err;
  if (!readable(s.metrics_path)) {
    s.problem = "no measurements: " + s.metrics_path +
                " is missing (render the shot as video; --frame and --stills measure nothing)";
    return;
  }
  if (!Json::load_lines(s.metrics_path, lines, &err)) {
    s.problem = s.metrics_path + " " + err + " (a broken line usually means the render was interrupted; render the shot again)";
    return;
  }
  if (lines.empty()) {
    s.problem = s.metrics_path + " is empty (render the shot again)";
    return;
  }
  s.rows.assign((size_t)s.frames, FrameRow());
  int line_no = 0;
  for (const Json& j : lines) {
    ++line_no;
    std::string where = sf("%s line %d", s.metrics_path.c_str(), line_no);
    if (!j.is_object() || !j["local"].is_number() || !j["frame"].is_number()) {
      s.problem = where + " is not a frame record (it needs \"frame\" and \"local\")";
      return;
    }
    int local = j["local"].integer(), frame = j["frame"].integer();
    const char* stale = "the measurements do not match the timeline, so they are from an older version of the film; render the shot again";
    if (j["shot"].is_number() && j["shot"].integer() != s.index) {
      s.problem = sf("%s is for shot %d, not shot %d: %s", where.c_str(), j["shot"].integer(), s.index, stale);
      return;
    }
    if (local < 0 || local >= s.frames) {
      s.problem = sf("%s is frame %d of the shot, but the timeline gives the shot %d frames: %s", where.c_str(), local, s.frames, stale);
      return;
    }
    if (frame != s.start + local) {
      s.problem = sf("%s says film frame %d, but the timeline puts frame %d of this shot at film frame %d: %s", where.c_str(), frame, local,
                     s.start + local, stale);
      return;
    }
    FrameRow& r = s.rows[(size_t)local];
    if (r.present) ++s.repeated;  // a frame range rendered twice appends twice; the later line wins
    r = FrameRow();
    r.present = true;
    r.frame = frame;
    r.local = local;
    r.story = j["story"].number(NaN);
    r.render_s = j["render_s"].number(NaN);
    r.luma_mean = j["luma_mean"].number(NaN);
    r.luma_p01 = j["luma_p01"].number(NaN);
    r.luma_p50 = j["luma_p50"].number(NaN);
    r.luma_p99 = j["luma_p99"].number(NaN);
    r.clip_low = j["clip_low"].number(NaN);
    r.clip_high = j["clip_high"].number(NaN);
    r.depth_min = j["depth_min"].number(NaN);
    const Json& cam = j["cam"];
    r.has_cam = vec3(cam["pos"], r.pos) && vec3(cam["target"], r.target);
    r.focal_mm = cam["focal_mm"].number(NaN);
    r.fstop = cam["fstop"].number(NaN);
    r.focus = cam["focus"].number(NaN);
    r.sensor_mm = cam["sensor_mm"].number(NaN);
    r.roll = cam["roll"].number(NaN);
    for (const Json::Member& m : j["objects"].members()) {
      Seen o;
      o.area = m.second["area"].number(0);
      const Json& b = m.second["box"];
      if (!b.is_array() || b.size() != 4) {
        s.problem = where + ": object \"" + m.first + "\" has no box of four numbers";
        return;
      }
      o.box.x0 = b[0].number(); o.box.y0 = b[1].number(); o.box.x1 = b[2].number(); o.box.y1 = b[3].number();
      o.dist = m.second["dist"].number(NaN);
      r.objects[m.first] = o;
    }
  }
  int missing = 0, first = -1, last = -1;
  for (int i = 0; i < s.frames; ++i)
    if (!s.rows[(size_t)i].present) {
      ++missing;
      if (first < 0) first = i;
      last = i;
    }
  if (missing > 0) {
    s.problem = sf("%s has %d of the shot's %d frames; frame %d%s is missing (render the whole shot, or the missing --frames range)",
                   s.metrics_path.c_str(), s.frames - missing, s.frames, first,
                   missing > 1 ? sf(" to %d", last).c_str() : "");
    return;
  }
  s.measured = true;
}

}  // namespace detail

// Reads timeline.json and every metrics-shot-NN.jsonl in `dir`. Never aborts: a folder that cannot
// be checked comes back with `errors`, and a shot whose measurements are missing, broken or stale
// comes back with `measured == false` and the reason in `problem`.
inline Run load(const std::string& dir_in) {
  using detail::sf;
  Run run;
  std::string dir = dir_in;
  while (dir.size() > 1 && dir.back() == '/') dir.pop_back();
  run.dir = dir;
  std::string path = dir + "/timeline.json";
  Json t;
  std::string err;
  if (!detail::readable(path)) {
    std::string msg = "cannot read " + path + ": render the film first (the driver writes timeline.json when a run starts)";
    for (const char* mode : {"guide", "preview", "final"})
      if (detail::readable(dir + "/" + mode + "/timeline.json")) msg += sf("; there is one in %s/%s, pass that folder", dir.c_str(), mode);
    run.errors.push_back(msg);
    return run;
  }
  if (!Json::load(path, t, &err)) {
    run.errors.push_back(path + ": " + err);
    return run;
  }
  if (!t.is_object() || !t["shots"].is_array()) {
    run.errors.push_back(path + " is not a timeline: it has no \"shots\" list");
    return run;
  }
  run.name = t["name"].string("film");
  run.fps = t["fps"].number(0);
  run.width = t["width"].integer(0);
  run.height = t["height"].integer(0);
  run.render_width = t["render_width"].integer(run.width);
  run.render_height = t["render_height"].integer(run.height);
  if (run.render_width <= 0 || run.render_height <= 0) { run.render_width = run.width; run.render_height = run.height; }
  run.frames = t["frames"].integer(0);
  run.seconds = t["seconds"].number(0);
  run.mode = t["mode"].string("");
  if (run.mode.empty()) {
    // The driver writes into <out>/<mode>, so the folder name tells the mode.
    std::string b = detail::base_name(dir);
    if (b == "guide" || b == "preview" || b == "final") run.mode = b;
  }
  if (!(run.fps > 0)) run.errors.push_back(path + ": \"fps\" is missing or not positive");
  if (t["shots"].size() == 0) run.errors.push_back(path + ": the film has no shots");
  int next_start = 0, n = 0;
  for (const Json& js : t["shots"].elements()) {
    ++n;
    ShotData s;
    s.index = js["index"].integer(n);
    s.name = js["name"].string(sf("shot-%02d", n));
    s.note = js["note"].string("");
    s.frames = js["frames"].integer(0);
    s.start = js["start"].integer(next_start);
    s.end = js["end"].integer(s.start + s.frames - 1);
    s.seconds = js["seconds"].number(run.fps > 0 ? s.frames / run.fps : 0);
    s.start_seconds = js["start_seconds"].number(run.fps > 0 ? s.start / run.fps : 0);
    s.lens_mm = js["lens_mm"].number(NaN);
    s.story_start = js["story_start"].number(0);
    s.speed = js["speed"].number(1);
    s.metrics_path = dir + sf("/metrics-shot-%02d.jsonl", n);
    if (!js.is_object()) run.errors.push_back(sf("%s: shot %d is not an object", path.c_str(), n));
    else if (s.index != n) run.errors.push_back(sf("%s: shot %d has index %d", path.c_str(), n, s.index));
    else if (s.frames <= 0) run.errors.push_back(sf("%s: shot %d has no frames", path.c_str(), n));
    else if (s.start != next_start || s.end != s.start + s.frames - 1)
      run.errors.push_back(sf("%s: shot %d covers frames %d to %d but should start at %d and hold %d frames", path.c_str(), n, s.start, s.end,
                              next_start, s.frames));
    next_start = s.start + std::max(0, s.frames);
    run.shots.push_back(std::move(s));
  }
  if (run.ok() && run.frames != next_start)
    run.errors.push_back(sf("%s: \"frames\" is %d but the shots add up to %d", path.c_str(), run.frames, next_start));
  for (size_t i = 1; i < run.shots.size(); ++i) run.cuts.push_back(run.shots[i].start);
  if (!run.ok()) return run;
  if (run.fps > 0) run.seconds = run.frames / run.fps;
  for (ShotData& s : run.shots) {
    detail::load_metrics(s);
    if (!s.measured) run.warnings.push_back(sf("shot %d: %s", s.index, s.problem.c_str()));
    else if (s.repeated > 0)
      run.warnings.push_back(sf("shot %d: %d frames were measured more than once; the latest line is used", s.index, s.repeated));
  }
  return run;
}

// ---------------------------------------------------------------------------------------------
// Results
// ---------------------------------------------------------------------------------------------
enum class Status { Pass, Fail, Skip };
inline const char* status_name(Status s) { return s == Status::Pass ? "pass" : s == Status::Fail ? "fail" : "skip"; }

struct Result {
  int id = 0;  // position in the report, from 1
  Status status = Status::Pass;
  int shot = 0;           // shot number from 1; 0 for an expectation about the whole film
  int shot_b = 0;         // the second shot, for an expectation about a cut
  std::string shot_name;  // "2 chase", "film", "cut 1 > 2"
  std::string subject;    // an object's name, "camera", "exposure", "shot", "film"
  std::string what;       // the expectation in words
  std::string unit;
  double measured = NaN;        // the value that decided it: the worst one on failure
  double lo = -Inf, hi = Inf;   // the allowed range
  double seen_min = NaN, seen_max = NaN;  // range of the value over the frames looked at
  int frame = -1;         // first offending frame, as a film frame number (the N of --frame N); -1 if none
  int local = -1;         // the same frame counted within the shot
  int bad_frames = 0, frames = 0;  // frames that broke the expectation, and frames looked at
  std::string measured_text, limit_text;
  std::string note;       // what was seen, in words
  std::string hint;       // what to change, where that can be computed
  std::vector<std::pair<std::string, double>> fix;  // the numbers in the hint, for programs

  bool failed() const { return status == Status::Fail; }
  double fix_value(const std::string& key, double def = NaN) const {
    for (const auto& kv : fix)
      if (kv.first == key) return kv.second;
    return def;
  }
};

struct Options {
  // Shots rendered by the run being checked, numbered from 1; empty means the whole film. A shot that
  // is not listed is still checked when its measurements are usable, and skipped when they are not.
  std::vector<int> shots;
  bool skip_unmeasured = false;  // skip, rather than fail, every shot without usable measurements
  bool print = true;             // print the table
  bool only_failures = false;    // leave passed rows out of the printed table
  bool write_reports = true;     // write check.json and check.md into the folder
  FILE* out = nullptr;           // where the table goes; null means stdout
  std::string program = "./film";  // how the film is started, for the commands in the Markdown report
};

struct Report {
  std::string dir, film, mode;
  double fps = 0;
  int width = 0, height = 0, frames = 0, shots = 0;
  int render_width = 0, render_height = 0;  // the size the frames were measured at
  std::vector<Result> results;
  std::vector<std::string> errors, warnings;
  std::string program = "./film";

  int count(Status s) const {
    int n = 0;
    for (const Result& r : results) n += r.status == s ? 1 : 0;
    return n;
  }
  int passed() const { return count(Status::Pass); }
  int failed() const { return count(Status::Fail); }
  int skipped() const { return count(Status::Skip); }
  bool ok() const { return errors.empty() && failed() == 0; }
  // 0 when every expectation held, 3 otherwise. The driver itself uses 1 and 2 for render and usage errors.
  int exit_code() const { return ok() ? 0 : 3; }

  std::vector<const Result*> failures() const {
    std::vector<const Result*> out;
    for (const Result& r : results)
      if (r.failed()) out.push_back(&r);
    return out;
  }
  // First result whose subject and expectation text contain the given words; null if none.
  const Result* find(const std::string& subject, const std::string& what_part, int shot = -1) const {
    for (const Result& r : results)
      if ((subject.empty() || r.subject == subject) && r.what.find(what_part) != std::string::npos && (shot < 0 || r.shot == shot)) return &r;
    return nullptr;
  }

  std::string summary() const {
    if (!errors.empty()) return "check: cannot check " + dir + ": " + errors[0];
    return detail::sf("check: %s: %d of %d expectations failed (%d passed, %d skipped)", failed() ? "FAILED" : "ok", failed(),
                      (int)results.size(), passed(), skipped());
  }

  // A table for a terminal: one line per expectation, and under each failure what was seen and what to change.
  std::string table(bool only_failures = false) const {
    using detail::sf;
    std::string out = sf("check: %s%s%s  %d shots, %d frames, %s fps  %s\n", film.c_str(), mode.empty() ? "" : " ", mode.c_str(), shots, frames,
                         detail::num(fps).c_str(), dir.c_str());
    for (const std::string& e : errors) out += "error: " + e + "\n";
    size_t w_shot = 4, w_what = 11, w_meas = 8, w_lim = 5;
    for (const Result& r : results) {
      w_shot = std::max(w_shot, r.shot_name.size());
      w_what = std::max(w_what, r.subject.size() + 2 + r.what.size());
      w_meas = std::max(w_meas, r.measured_text.size());
      w_lim = std::max(w_lim, r.limit_text.size());
    }
    w_shot = std::min<size_t>(w_shot, 24); w_what = std::min<size_t>(w_what, 70);
    if (!results.empty())
      out += sf("      %-*s  %-*s  %-*s  %-*s  %s\n", (int)w_shot, "shot", (int)w_what, "expectation", (int)w_meas, "measured", (int)w_lim, "limit",
                "first bad frame");
    for (const Result& r : results) {
      if (only_failures && r.status == Status::Pass) continue;
      std::string what = r.subject + ": " + r.what;
      std::string frame = r.frame >= 0 ? sf("%d (shot frame %d)", r.frame, r.local) : std::string("-");
      if (r.failed() && r.frames > 1 && r.bad_frames > 0) frame += sf(", %d of %d frames", r.bad_frames, r.frames);
      out += sf("%-4s  %-*s  %-*s  %-*s  %-*s  %s\n", r.status == Status::Pass ? "ok" : r.status == Status::Fail ? "FAIL" : "skip", (int)w_shot,
                r.shot_name.c_str(), (int)w_what, what.c_str(), (int)w_meas, r.measured_text.c_str(), (int)w_lim, r.limit_text.c_str(),
                frame.c_str());
      if (r.status != Status::Pass && !r.note.empty()) out += "        " + r.note + "\n";
      if (r.failed() && !r.hint.empty()) out += "        -> " + r.hint + "\n";
    }
    for (const std::string& w : warnings) out += "note: " + w + "\n";
    out += summary() + "\n";
    return out;
  }
  void print(FILE* f = stdout, bool only_failures = false) const {
    std::string t = table(only_failures);
    std::fwrite(t.data(), 1, t.size(), f);
    std::fflush(f);
  }

  Json json() const {
    Json j = Json::object();
    j.set("film", film).set("dir", dir).set("mode", mode).set("fps", fps).set("width", width).set("height", height);
    j.set("render_width", render_width).set("render_height", render_height);
    j.set("frames", frames).set("shots", shots).set("ok", ok());
    j.set("passed", passed()).set("failed", failed()).set("skipped", skipped());
    Json errs = Json::array(), warns = Json::array(), rows = Json::array();
    for (const std::string& e : errors) errs.push(e);
    for (const std::string& w : warnings) warns.push(w);
    for (const Result& r : results) {
      Json o = Json::object();
      o.set("id", r.id).set("status", status_name(r.status)).set("shot", r.shot);
      if (r.shot_b > 0) o.set("shot_b", r.shot_b);
      o.set("shot_name", r.shot_name).set("subject", r.subject).set("expectation", r.what).set("unit", r.unit);
      o.set("measured", r.measured).set("limit_lo", std::isfinite(r.lo) ? Json(r.lo) : Json()).set("limit_hi", std::isfinite(r.hi) ? Json(r.hi) : Json());
      o.set("seen_min", r.seen_min).set("seen_max", r.seen_max);
      o.set("frame", r.frame >= 0 ? Json(r.frame) : Json()).set("shot_frame", r.local >= 0 ? Json(r.local) : Json());
      o.set("bad_frames", r.bad_frames).set("frames", r.frames);
      o.set("measured_text", r.measured_text).set("limit_text", r.limit_text).set("note", r.note).set("hint", r.hint);
      Json fix = Json::object();
      for (const auto& kv : r.fix) fix.set(kv.first, kv.second);
      o.set("fix", fix);
      rows.push(o);
    }
    j.set("errors", errs).set("warnings", warns).set("results", rows);
    return j;
  }
  bool save_json(const std::string& path) const { return json().save(path); }

  // A report an agent can act on: the verdict, each failure with its numbers and the command that shows
  // the offending frame, then every expectation in one table.
  std::string markdown() const {
    using detail::sf;
    auto cell = [](std::string s) {
      for (char& c : s)
        if (c == '|') c = '/';
      return s.empty() ? std::string("-") : s;
    };
    std::string md = "# Check report: " + film + (mode.empty() ? "" : " (" + mode + ")") + "\n\n";
    md += sf("`%s`: %d shots, %d frames, %s fps, %dx%d", dir.c_str(), shots, frames, detail::num(fps).c_str(), width, height);
    if (render_width > 0 && (render_width != width || render_height != height)) md += sf(", measured at %dx%d", render_width, render_height);
    md += "\n\n";
    if (!errors.empty()) {
      md += "**The folder could not be checked.**\n\n";
      for (const std::string& e : errors) md += "- " + e + "\n";
      return md;
    }
    md += sf("**%s: %d of %d expectations failed**, %d passed, %d skipped.\n", failed() ? "FAILED" : "PASSED", failed(), (int)results.size(),
             passed(), skipped());
    if (failed() > 0) {
      md += "\n## Failures\n";
      for (const Result& r : results) {
        if (!r.failed()) continue;
        md += sf("\n### %d. %s%s%s: %s\n\n", r.id, r.shot_name.c_str(), r.subject == r.shot_name ? "" : ", ", r.subject == r.shot_name ? "" : r.subject.c_str(),
                 r.what.c_str());
        md += "- measured: " + cell(r.measured_text) + (r.unit.empty() ? "" : " (" + r.unit + ")") + "\n";
        md += "- limit: " + cell(r.limit_text) + "\n";
        if (r.frame >= 0) {
          md += sf("- first offending frame: film frame %d (frame %d of the shot)", r.frame, r.local);
          if (r.frames > 1 && r.bad_frames > 0) md += sf("; %d of %d frames offend", r.bad_frames, r.frames);
          md += sf("\n- look at it: `%s --frame %d --png check-f%05d.png`\n", program.c_str(), r.frame, r.frame);
        }
        if (!r.note.empty()) md += "- seen: " + r.note + "\n";
        if (!r.hint.empty()) md += "- change: " + r.hint + "\n";
        if (r.shot > 0) md += sf("- then render it again: `%s --shot %d --check`\n", program.c_str(), r.shot);
      }
    }
    md += "\n## All expectations\n\n| # | Result | Shot | Subject | Expectation | Measured | Limit | First bad frame |\n|---|---|---|---|---|---|---|---|\n";
    for (const Result& r : results)
      md += sf("| %d | %s | %s | %s | %s | %s | %s | %s |\n", r.id, r.status == Status::Pass ? "pass" : r.status == Status::Fail ? "**FAIL**" : "skip",
               cell(r.shot_name).c_str(), cell(r.subject).c_str(), cell(r.what).c_str(), cell(r.measured_text).c_str(), cell(r.limit_text).c_str(),
               r.frame >= 0 ? sf("%d", r.frame).c_str() : "-");
    bool any_skip = false;
    for (const Result& r : results)
      if (r.status == Status::Skip) {
        if (!any_skip) md += "\n## Skipped\n\n";
        any_skip = true;
        md += sf("- %d. %s, %s: %s. %s\n", r.id, r.shot_name.c_str(), r.subject.c_str(), r.what.c_str(), r.note.c_str());
      }
    if (!warnings.empty()) {
      md += "\n## Notes from reading the folder\n\n";
      for (const std::string& w : warnings) md += "- " + w + "\n";
    }
    return md;
  }
  bool save_markdown(const std::string& path) const {
    FILE* f = std::fopen(path.c_str(), "wb");
    if (!f) return false;
    std::string md = markdown();
    bool good = std::fwrite(md.data(), 1, md.size(), f) == md.size();
    return std::fclose(f) == 0 && good;
  }
};

// ---------------------------------------------------------------------------------------------
// Rules: how one expectation is stored and evaluated
// ---------------------------------------------------------------------------------------------
// A shot named by number (from 1) or by name. A name matches exactly, or else as the only shot
// whose name contains it.
struct ShotRef {
  int number = 0;
  std::string name;
  ShotRef(int n) : number(n) {}
  ShotRef(const char* s) : name(s ? s : "") {}
  ShotRef(const std::string& s) : name(s) {}
  std::string words() const { return number > 0 ? detail::sf("shot %d", number) : "shot \"" + name + "\""; }
};

// Which frames of a shot an expectation looks at, and how many of them must meet it.
struct Window {
  enum Span { Whole, Progress, Seconds, Frames };
  enum Need { All, Any, Share };
  Span span = Whole;
  double a = 0, b = 1;  // limits of the span: progress 0..1, seconds, or shot frame numbers (negative counts from the end)
  Need need = All;
  double share = 1;     // with Share: this fraction of the frames must meet it
};

struct Ctx {
  const Run* run = nullptr;
  const ShotData* shot = nullptr;  // the shot under test; the first of the two for a cut
  const ShotData* next = nullptr;  // the second shot of a cut
};

// What one frame gave: a value, nothing to measure (an object that is not visible), a field the
// measurements lack, or a frame the measure does not apply to (the first frame, for a change).
enum class Got { Value, Missing, NoField, NotApplicable };
using FrameFn = std::function<Got(const Ctx&, int local, double& value)>;

struct Tally {
  int i0 = 0, i1 = -1;
  int considered = 0, good = 0, bad = 0, missing = 0, nofield = 0;
  int first_bad = -1, first_good = -1;
  int worst = -1, best = -1;         // furthest outside the range, and closest to (or deepest inside) it
  double worst_v = NaN, best_v = NaN, worst_excess = -Inf, best_excess = Inf;
  int min_at = -1, max_at = -1;
  double min = Inf, max = -Inf;
};
using HintFn = std::function<void(const Ctx&, const Tally&, Result&)>;

struct Rule {
  enum Scope { Film, Shot, AllShots, Cut, AllCuts };
  Scope scope = Shot;
  ShotRef a{0}, b{0};
  std::string subject;
  bool needs_rows = true;    // false: the timeline alone decides it
  bool needs_light = false;  // true: meaningless on guide frames, which show key colours
  std::string extra_hint;    // the author's own advice, added to a failure
  std::function<void(const Ctx&, Result&)> eval;
};

namespace detail {

inline void window_range(const Window& w, int n, double fps, int& i0, int& i1) {
  auto clampi = [n](double v) { return (int)std::max(0.0, std::min((double)(n - 1), std::floor(v + 0.5))); };
  auto from_end = [n](double v) { return v < 0 ? (double)n + v : v; };
  switch (w.span) {
    case Window::Progress: i0 = clampi(w.a * (n - 1)); i1 = clampi(w.b * (n - 1)); break;
    case Window::Seconds: i0 = clampi(w.a * fps); i1 = clampi(w.b * fps); break;
    case Window::Frames: i0 = clampi(from_end(w.a)); i1 = clampi(from_end(w.b)); break;
    default: i0 = 0; i1 = n - 1; break;
  }
  if (i1 < i0) std::swap(i0, i1);
}

inline std::string window_words(const Window& w) {
  bool point = w.span != Window::Whole && w.a == w.b;
  std::string span;
  switch (w.span) {
    case Window::Progress:
      if (point) span = w.a <= 0 ? "on the first frame" : w.a >= 1 ? "on the last frame" : sf("at %s%% of the shot", num(w.a * 100).c_str());
      else span = sf("from %s%% to %s%% of the shot", num(w.a * 100).c_str(), num(w.b * 100).c_str());
      break;
    case Window::Seconds:
      span = point ? sf("at %s s", num(w.a).c_str()) : sf("from %s s to %s s", num(w.a).c_str(), num(w.b).c_str());
      break;
    case Window::Frames:
      span = point ? sf("on shot frame %s", num(w.a).c_str()) : sf("on shot frames %s to %s", num(w.a).c_str(), num(w.b).c_str());
      break;
    default: break;
  }
  if (point) return span;
  if (w.need == Window::Any) return span.empty() ? "on at least one frame" : "at least once " + span;
  if (w.need == Window::Share) return sf("on at least %s%% of frames", num(w.share * 100).c_str()) + (span.empty() ? "" : " " + span);
  return span.empty() ? "on all frames" : span;
}

inline std::string range_text(double lo, double hi) {
  bool has_lo = std::isfinite(lo), has_hi = std::isfinite(hi);
  if (has_lo && has_hi) return lo == hi ? "= " + num(lo) : num(lo) + ".." + num(hi);
  if (has_lo) return ">= " + num(lo);
  if (has_hi) return "<= " + num(hi);
  return "any";
}

// How far a value is outside [lo, hi]; negative when inside, by its distance to the nearer limit.
inline double excess(double v, double lo, double hi) {
  if (v < lo) return lo - v;
  if (v > hi) return v - hi;
  double m = Inf;
  if (std::isfinite(lo)) m = std::min(m, v - lo);
  if (std::isfinite(hi)) m = std::min(m, hi - v);
  return std::isfinite(m) ? -m : -1e300;
}

inline Tally tally(const Ctx& c, const Window& w, const FrameFn& fn, double lo, double hi) {
  Tally t;
  window_range(w, (int)c.shot->rows.size(), c.run->fps, t.i0, t.i1);
  for (int i = t.i0; i <= t.i1; ++i) {
    double v = NaN;
    Got g = fn(c, i, v);
    if (g == Got::NotApplicable) continue;
    if (g == Got::NoField) { ++t.nofield; continue; }
    ++t.considered;
    if (g == Got::Missing) {
      ++t.missing; ++t.bad;
      if (t.first_bad < 0) t.first_bad = i;
      continue;
    }
    if (v < t.min) { t.min = v; t.min_at = i; }
    if (v > t.max) { t.max = v; t.max_at = i; }
    double e = excess(v, lo, hi);
    if (e > t.worst_excess) { t.worst_excess = e; t.worst = i; t.worst_v = v; }
    if (e < t.best_excess) { t.best_excess = e; t.best = i; t.best_v = v; }
    if (e > 0) {
      ++t.bad;
      if (t.first_bad < 0) t.first_bad = i;
    } else {
      ++t.good;
      if (t.first_good < 0) t.first_good = i;
    }
  }
  return t;
}

inline void point_at(const Ctx& c, int local, Result& r) {
  r.local = local;
  r.frame = local >= 0 ? c.shot->start + local : -1;
}

// Turns a tally into pass or fail, the measured value and the texts shown in the reports.
inline void settle(const Ctx& c, const Window& w, const Tally& t, double lo, double hi, const std::string& missing_word,
                   const std::string& field, Result& r) {
  r.lo = lo; r.hi = hi;
  r.limit_text = range_text(lo, hi);
  r.frames = t.considered;
  r.bad_frames = t.bad;
  if (t.min_at >= 0) { r.seen_min = t.min; r.seen_max = t.max; }
  if (t.nofield > 0 && t.considered == 0) {
    r.status = Status::Skip;
    r.note = "the measurements have no " + field + ", so this cannot be judged";
    r.measured_text = "-";
    return;
  }
  if (t.considered == 0) {
    r.status = Status::Pass;
    r.measured_text = "-";
    r.note = "the shot is too short for this to apply";
    return;
  }
  std::string seen = t.min_at < 0 ? missing_word : t.min == t.max ? num(t.min) : num(t.min) + ".." + num(t.max);
  bool point = t.i0 == t.i1;
  Window::Need need = point ? Window::All : w.need;
  if (need == Window::All) {
    r.status = t.bad == 0 ? Status::Pass : Status::Fail;
    if (r.status == Status::Pass) {
      r.measured = t.worst_v;
      r.measured_text = seen;
    } else {
      point_at(c, t.first_bad, r);
      r.measured = t.worst_v;
      r.measured_text = t.worst >= 0 && t.worst_excess > 0 ? num(t.worst_v) : missing_word;
      if (!point && t.min_at >= 0 && t.min == t.max) r.note = sf("%s on all %d frames measured", seen.c_str(), t.considered - t.missing);
      else if (!point && t.min_at >= 0) r.note = sf("range %s over %d frames; worst on shot frame %d", seen.c_str(), t.considered - t.missing, t.worst);
    }
    if (t.missing > 0) r.note += sf("%s%s on %d of %d frames", r.note.empty() ? "" : "; ", missing_word.c_str(), t.missing, t.considered);
  } else if (need == Window::Any) {
    r.status = t.good > 0 ? Status::Pass : Status::Fail;
    if (r.status == Status::Pass) {
      r.measured = t.best_v;
      r.measured_text = num(t.best_v);
      r.note = sf("met on %d of %d frames, first on shot frame %d", t.good, t.considered, t.first_good);
      r.bad_frames = 0;
    } else {
      point_at(c, t.best >= 0 ? t.best : t.i0, r);
      r.measured = t.best_v;
      r.measured_text = t.best >= 0 ? num(t.best_v) : missing_word;
      r.note = t.best >= 0 ? sf("no frame meets it; the closest is shot frame %d (range %s)", t.best, seen.c_str())
                           : sf("%s on every frame", missing_word.c_str());
    }
  } else {
    int needed = (int)std::ceil(w.share * t.considered - 1e-9);
    r.status = t.good >= needed ? Status::Pass : Status::Fail;
    r.measured = t.worst_v;
    r.measured_text = sf("%s%% of frames", num(100.0 * t.good / t.considered).c_str());
    r.note = sf("met on %d of %d frames, %d needed; range %s", t.good, t.considered, needed, seen.c_str());
    if (r.status == Status::Fail) point_at(c, t.first_bad, r);
  }
}

struct FramesRule {
  std::string what, unit;  // the measure in words; the window is added
  Window win;
  double lo = -Inf, hi = Inf;
  FrameFn fn;
  std::string missing_word = "not measured";
  std::string field = "that field";
  std::string limit_words;  // shown in place of the numeric range when set
  HintFn hint;
};

inline std::function<void(const Ctx&, Result&)> frames_eval(FramesRule fr) {
  return [fr](const Ctx& c, Result& r) {
    r.what = fr.what + " " + window_words(fr.win);
    r.unit = fr.unit;
    Tally t = tally(c, fr.win, fr.fn, fr.lo, fr.hi);
    settle(c, fr.win, t, fr.lo, fr.hi, fr.missing_word, fr.field, r);
    if (!fr.limit_words.empty()) r.limit_text = fr.limit_words;
    if (r.failed() && fr.hint) fr.hint(c, t, r);
  };
}

inline std::string join(const std::vector<std::string>& v, size_t limit = 10) {
  std::string s;
  for (size_t i = 0; i < v.size() && i < limit; ++i) s += (i ? ", " : "") + v[i];
  if (v.size() > limit) s += sf(", and %d more", (int)(v.size() - limit));
  return s;
}

// Advice for an object that was never seen where it was expected.
inline std::string unseen_hint(const Ctx& c, const std::string& name) {
  bool anywhere = false;
  for (const ShotData& s : c.run->shots)
    for (const FrameRow& r : s.rows)
      if (r.find(name)) { anywhere = true; break; }
  std::vector<std::string> names = c.shot->names();
  std::string here = names.empty() ? "no named object was measured in this shot" : "objects measured in this shot: " + join(names);
  if (!anywhere && is_wild(name))
    return "no object with a name like \"" + name + "\" was measured in any shot: check the pattern against Object::name (" + here + ")";
  if (!anywhere) {
    // A figure made of named parts ("hero.head", "hero.hips", ...) has no object called "hero".
    std::map<std::string, int> parts;
    for (const ShotData& s : c.run->shots)
      for (const std::string& n : s.names())
        if (n.size() > name.size() + 1 && n.compare(0, name.size(), name) == 0 && n[name.size()] == '.') parts[n] = 1;
    if (!parts.empty()) {
      std::vector<std::string> list;
      for (const auto& kv : parts) list.push_back(kv.first);
      return sf("no object is named \"%s\" itself, but %d %s named like \"%s.<part>\" (%s): write object(\"%s.*\") to measure them as one",
                name.c_str(), (int)list.size(), list.size() == 1 ? "is" : "are", name.c_str(), join(list, 4).c_str(), name.c_str());
    }
    return "no object named \"" + name + "\" was measured in any shot: check the spelling against Object::name (" + here + ")";
  }
  return "\"" + name + "\" covers no pixel here: it is outside the frame, hidden behind something, switched off, or smaller than a pixel (" + here + ")";
}

// Distance from the camera to an object: recorded if the driver wrote it, else the distance to the
// camera's target, which is right when the camera is aimed at the object.
inline double subject_distance(const FrameRow& row, const Seen* o, bool& assumed) {
  if (o && std::isfinite(o->dist) && o->dist > 0) { assumed = false; return o->dist; }
  assumed = true;
  return row.has_cam ? row.target_distance() : NaN;
}

// Words and numbers for "make it k times larger on screen", by moving the camera or changing the lens.
inline void scale_advice(const FrameRow& row, const Seen* o, double k, Result& r, const char* subject = "it") {
  if (!(k > 0) || !std::isfinite(k) || std::fabs(k - 1) < 1e-6) return;
  bool assumed = false;
  double d = subject_distance(row, o, assumed);
  std::string s;
  if (std::isfinite(d) && d > 0) {
    double nd = d / k;
    s = k > 1 ? sf("move the camera %s m closer to %s (from %s m to %s m)", num(d - nd).c_str(), subject, num(d).c_str(), num(nd).c_str())
              : sf("move the camera %s m further from %s (from %s m to %s m)", num(nd - d).c_str(), subject, num(d).c_str(), num(nd).c_str());
    r.fix.emplace_back("camera_distance_m", nd);
    r.fix.emplace_back("move_closer_m", d - nd);
  }
  if (std::isfinite(row.focal_mm) && row.focal_mm > 0) {
    s += sf("%suse a %s mm lens (now %s mm)", s.empty() ? "" : " or ", num(row.focal_mm * k).c_str(), num(row.focal_mm).c_str());
    r.fix.emplace_back("lens_mm", row.focal_mm * k);
  }
  r.fix.emplace_back("scale", k);
  if (s.empty()) s = sf("make it %s times as large on screen", num(k).c_str());
  r.hint += (r.hint.empty() ? "" : "; ") + s;
  if (assumed && std::isfinite(d)) r.hint += " (distances assume the camera is aimed at it)";
}

enum class Size { Height, Width, Area };
inline double size_of(const Seen* o, Size kind) {
  if (!o) return 0;
  return kind == Size::Height ? o->box.height() : kind == Size::Width ? o->box.width() : o->area;
}

// Finds the one change of scale that brings every frame's size into [lo, hi], if there is one.
inline HintFn size_hint(std::string name, Size kind, double lo, double hi) {
  return [name, kind, lo, hi](const Ctx& c, const Tally& t, Result& r) {
    const ShotData& s = *c.shot;
    double smin = Inf, smax = 0;
    int at_min = -1, at_max = -1;
    for (int i = t.i0; i <= t.i1; ++i) {
      double v = size_of(s.rows[(size_t)i].find(name), kind);
      if (v <= 0) continue;
      if (v < smin) { smin = v; at_min = i; }
      if (v > smax) { smax = v; at_max = i; }
    }
    if (at_min < 0) { r.hint = unseen_hint(c, name); return; }
    auto lin = [kind](double v) { return kind == Size::Area ? std::sqrt(std::max(0.0, v)) : v; };
    double klo = lo > 0 ? lin(lo) / lin(smin) : 0;              // the scale must be at least this
    double khi = std::isfinite(hi) ? lin(hi) / lin(smax) : Inf;  // and at most this
    if (klo > khi) {
      r.hint = sf("its size changes by a factor of %s within these frames, more than the range allows (%s): keep the camera's distance to it "
                  "steadier, or widen the range",
                  num(lin(smax) / lin(smin)).c_str(), lo > 0 ? num(lin(hi) / lin(lo)).c_str() : "-");
      return;
    }
    double k = 1;
    int at = at_min;
    if (klo > 1) { k = std::isfinite(khi) ? std::min(klo * 1.05, std::sqrt(klo * khi)) : klo * 1.05; at = at_min; }
    else if (khi < 1) { k = klo > 0 ? std::max(khi / 1.05, std::sqrt(klo * khi)) : khi / 1.05; at = at_max; }
    else return;  // sizes are fine where it is visible; the note already says where it is not
    const FrameRow& row = s.rows[(size_t)at];
    const Seen* o = row.find(name);
    scale_advice(row, o, k, r);
    if (k > 1 && o && o->box.clearance() < 5e-5)
      r.hint += sf("; on shot frame %d it is cut by the frame edge, so it is really larger than measured: reframe first", at);
    // A box edge sits on a pixel boundary, so a size moves in steps of one measured pixel.
    double px = kind == Size::Height ? c.run->pixel_y() : kind == Size::Width ? c.run->pixel_x() : 0;
    if (px > 0 && std::isfinite(hi) && hi - lo < 2 * px)
      r.hint += sf("; the range is %s wide and one pixel of this %dx%d render is %s, so a size can step over it: allow at least %s", num(hi - lo).c_str(),
                   c.run->render_width, c.run->render_height, num(px).c_str(), num(2 * px).c_str());
  };
}

// Advice for a box that leaves the allowed area: how far to turn the camera, or how much to pull back.
inline HintFn frame_hint(std::string name, double margin) {
  return [name, margin](const Ctx& c, const Tally& t, Result& r) {
    const ShotData& s = *c.shot;
    int at = t.worst >= 0 ? t.worst : -1;
    const Seen* o = at >= 0 ? s.rows[(size_t)at].find(name) : nullptr;
    if (!o) { r.hint = unseen_hint(c, name); return; }
    const FrameRow& row = s.rows[(size_t)at];
    const Box& b = o->box;
    double room = 1 - 2 * margin;
    bool touches = b.clearance() < 5e-5;
    if (b.width() > room || b.height() > room) {
      double k = std::min(room / std::max(1e-9, b.width()), room / std::max(1e-9, b.height())) * 0.97;
      r.hint = sf("on shot frame %d it spans %s x %s of the frame, more than the %s allowed", at, num(b.width()).c_str(), num(b.height()).c_str(),
                  num(room).c_str());
      scale_advice(row, o, k, r);
    } else {
      // Shift needed on screen: positive x moves the object right, positive y moves it down. An
      // edge on the frame border hides an unknown amount, so there the guess is the visible size.
      double m = std::max(margin, 5e-5);
      double sx = b.x0 < m ? m - b.x0 : b.x1 > 1 - m ? (1 - m) - b.x1 : 0;
      double sy = b.y0 < m ? m - b.y0 : b.y1 > 1 - m ? (1 - m) - b.y1 : 0;
      if (b.x0 < 5e-5 || b.x1 > 1 - 5e-5) sx = (sx > 0 ? 1 : -1) * std::min(b.width() + margin, room - b.width() + margin);
      if (b.y0 < 5e-5 || b.y1 > 1 - 5e-5) sy = (sy > 0 ? 1 : -1) * std::min(b.height() + margin, room - b.height() + margin);
      double sensor = std::isfinite(row.sensor_mm) ? row.sensor_mm : 36.0;
      std::string turn;
      if (std::isfinite(row.focal_mm) && row.focal_mm > 0) {
        const double deg = 180.0 / 3.14159265358979323846;
        // The shift on the film, to the right and upward, in the frame as it is and then in a level
        // frame: a pan and a tilt turn about level axes, whatever the camera's roll.
        double fx = sx * sensor / row.focal_mm, fy = -sy * sensor / (c.run->aspect() * row.focal_mm);
        double roll = std::isfinite(row.roll) ? row.roll : 0.0;
        double lx = fx * std::cos(roll) - fy * std::sin(roll), ly = fx * std::sin(roll) + fy * std::cos(roll);
        double pan = std::atan(std::fabs(lx)) * deg, tilt = std::atan(std::fabs(ly)) * deg;
        // Margins a little larger than needed, so the fix does not land exactly on the limit.
        if (lx != 0) {
          turn += sf("pan %s by about %s deg", lx > 0 ? "left" : "right", num(pan * 1.1 + 0.1).c_str());
          r.fix.emplace_back("pan_right_deg", (lx > 0 ? -1 : 1) * (pan * 1.1 + 0.1));
        }
        if (ly != 0) {
          turn += sf("%stilt %s by about %s deg", turn.empty() ? "" : " and ", ly < 0 ? "up" : "down", num(tilt * 1.1 + 0.1).c_str());
          r.fix.emplace_back("tilt_up_deg", (ly < 0 ? 1 : -1) * (tilt * 1.1 + 0.1));
        }
        if (std::fabs(roll) * deg > 0.5) turn += sf(" (the camera is rolled %s deg, which is allowed for)", num(roll * deg).c_str());
      }
      r.hint = sf("on shot frame %d its box is x %s..%s, y %s..%s%s", at, num(b.x0).c_str(), num(b.x1).c_str(), num(b.y0).c_str(), num(b.y1).c_str(),
                  touches ? " and is cut by the frame edge" : "");
      if (!turn.empty()) {
        r.hint += ": " + turn + (std::isfinite(row.sensor_mm) ? "" : " (36 mm sensor assumed)");
        if (touches) r.hint += "; how much of it lies outside the frame is not measured, so this is a first step: check again";
      }
    }
  };
}

inline FrameFn object_fn(std::string name, int which, double p0 = 0, double p1 = 0, std::string other = "") {
  // which: 0 height, 1 width, 2 area, 3 centre x, 4 centre y, 5 clearance to the frame edge,
  // 6 distance of the centre from (p0, p1), 7 centre x minus the other object's, 8 centre y minus the other's.
  return [name, which, p0, p1, other](const Ctx& c, int i, double& v) {
    const Seen* o = c.shot->rows[(size_t)i].find(name);
    if (which <= 2) {
      v = size_of(o, which == 0 ? Size::Height : which == 1 ? Size::Width : Size::Area);
      return Got::Value;
    }
    if (!o) return Got::Missing;
    if (which == 3) v = o->box.cx();
    else if (which == 4) v = o->box.cy();
    else if (which == 5) v = o->box.clearance();
    else if (which == 6) v = std::max(std::fabs(o->box.cx() - p0), std::fabs(o->box.cy() - p1));
    else {
      const Seen* q = c.shot->rows[(size_t)i].find(other);
      if (!q) return Got::Missing;
      v = which == 7 ? o->box.cx() - q->box.cx() : o->box.cy() - q->box.cy();
    }
    return Got::Value;
  };
}

// First and last frames in [i0, i1] on which the object is visible. False if there are fewer than two.
inline bool visible_span(const ShotData& s, const std::string& name, int i0, int i1, int& first, int& last) {
  first = last = -1;
  for (int i = i0; i <= i1 && i < (int)s.rows.size(); ++i)
    if (i >= 0 && s.rows[(size_t)i].find(name)) {
      if (first < 0) first = i;
      last = i;
    }
  return first >= 0 && last > first;
}

inline double sub3(const double* a, const double* b, int k) { return a[k] - b[k]; }

// The step in which a shot's camera positions are stored, in metres: 1e-4 in files from the first
// driver, which wrote four decimals, and 1e-6 since. Told from the numbers themselves.
inline double position_step(const ShotData& s) {
  for (const FrameRow& r : s.rows)
    for (int k = 0; r.has_cam && k < 3; ++k)
      if (std::fabs(r.pos[k] * 1e4 - std::round(r.pos[k] * 1e4)) > 1e-3) return 1e-6;
  return 1e-4;
}

// Camera measures. order 1: distance moved since the previous frame times `scale`; 2 and 3: the
// second and third differences, which are acceleration and jerk once scaled by fps^2 and fps^3.
inline FrameFn cam_motion_fn(int order, double scale_fps_power) {
  return [order, scale_fps_power](const Ctx& c, int i, double& v) {
    const std::vector<FrameRow>& rows = c.shot->rows;
    if (i < order) return Got::NotApplicable;
    for (int k = 0; k <= order; ++k)
      if (!rows[(size_t)(i - k)].has_cam) return Got::NoField;
    static const double w[4][4] = {{1, 0, 0, 0}, {1, -1, 0, 0}, {1, -2, 1, 0}, {1, -3, 3, -1}};
    double sum = 0;
    for (int axis = 0; axis < 3; ++axis) {
      double d = 0;
      for (int k = 0; k <= order; ++k) d += w[order][k] * rows[(size_t)(i - k)].pos[axis];
      sum += d * d;
    }
    v = std::sqrt(sum) * std::pow(c.run->fps, scale_fps_power);
    return Got::Value;
  };
}

inline bool view_dir(const FrameRow& r, double* d) {
  if (!r.has_cam) return false;
  double len = r.target_distance();
  if (!(len > 0)) return false;
  for (int k = 0; k < 3; ++k) d[k] = (r.target[k] - r.pos[k]) / len;
  return true;
}

// How far the camera went (metres, straight line) and how far its view turned (degrees) between two
// frames of a shot. False when either frame has no camera record.
inline bool camera_change(const ShotData& s, int i0, int i1, double& moved_m, double& turned_deg) {
  if (i0 < 0 || i1 < 0 || i0 >= (int)s.rows.size() || i1 >= (int)s.rows.size()) return false;
  const FrameRow& a = s.rows[(size_t)i0];
  const FrameRow& b = s.rows[(size_t)i1];
  double da[3], db[3];
  if (!view_dir(a, da) || !view_dir(b, db)) return false;
  double d2 = 0, dot = 0;
  for (int k = 0; k < 3; ++k) {
    d2 += (b.pos[k] - a.pos[k]) * (b.pos[k] - a.pos[k]);
    dot += da[k] * db[k];
  }
  moved_m = std::sqrt(d2);
  turned_deg = std::acos(std::max(-1.0, std::min(1.0, dot))) * 180.0 / 3.14159265358979323846;
  return true;
}

// Degrees per second the view direction turns (order 1), or degrees per second squared (order 2).
inline FrameFn cam_turn_fn(int order) {
  return [order](const Ctx& c, int i, double& v) {
    const std::vector<FrameRow>& rows = c.shot->rows;
    if (i < order) return Got::NotApplicable;
    double d[3][3];
    for (int k = 0; k <= order; ++k)
      if (!view_dir(rows[(size_t)(i - k)], d[k])) return Got::NoField;
    const double deg = 180.0 / 3.14159265358979323846;
    double sum = 0;
    for (int axis = 0; axis < 3; ++axis) {
      double e = order == 1 ? d[0][axis] - d[1][axis] : d[0][axis] - 2 * d[1][axis] + d[2][axis];
      sum += e * e;
    }
    // The chord between unit vectors; for the small turns between frames it equals the angle.
    double chord = std::sqrt(sum);
    v = (order == 1 ? 2 * std::asin(std::min(1.0, chord / 2)) : chord) * deg * std::pow(c.run->fps, order);
    return Got::Value;
  };
}

inline FrameFn cam_field_fn(int which, double p = 0) {
  // which: 0 height above p, 1 focal length, 2 change of focal length per second, 3 distance to target.
  return [which, p](const Ctx& c, int i, double& v) {
    const FrameRow& r = c.shot->rows[(size_t)i];
    if (which == 0 || which == 3) {
      if (!r.has_cam) return Got::NoField;
      v = which == 0 ? r.pos[1] - p : r.target_distance();
      return Got::Value;
    }
    if (!std::isfinite(r.focal_mm)) return Got::NoField;
    if (which == 1) { v = r.focal_mm; return Got::Value; }
    if (i < 1) return Got::NotApplicable;
    double before = c.shot->rows[(size_t)i - 1].focal_mm;
    if (!std::isfinite(before)) return Got::NoField;
    v = std::fabs(r.focal_mm - before) * c.run->fps;
    return Got::Value;
  };
}

inline double luma_field(const FrameRow& r, int which) {
  switch (which) {
    case 0: return r.luma_mean;
    case 1: return r.luma_p01;
    case 2: return r.luma_p50;
    case 3: return r.luma_p99;
    case 4: return r.clip_low;
    default: return r.clip_high;
  }
}
inline const char* luma_name(int which) {
  static const char* names[] = {"luma_mean", "luma_p01", "luma_p50", "luma_p99", "clip_low", "clip_high"};
  return names[which < 0 || which > 5 ? 0 : which];
}

// mode 0: the field itself. 1: its change since the previous frame. 2: how far the frame stands
// out from both of its neighbours in the same direction. That is zero on a fade and on a step that
// stays, and large on a one-frame pulse or an alternation, without blaming the frames beside it.
inline FrameFn luma_fn(int which, int mode) {
  return [which, mode](const Ctx& c, int i, double& v) {
    const std::vector<FrameRow>& rows = c.shot->rows;
    int n = (int)rows.size();
    double here = luma_field(rows[(size_t)i], which);
    if (!std::isfinite(here)) return Got::NoField;
    if (mode == 0) { v = here; return Got::Value; }
    if (i < 1 || (mode == 2 && i + 1 >= n)) return Got::NotApplicable;
    double before = luma_field(rows[(size_t)i - 1], which);
    if (!std::isfinite(before)) return Got::NoField;
    if (mode == 1) { v = std::fabs(here - before); return Got::Value; }
    double after = luma_field(rows[(size_t)i + 1], which);
    if (!std::isfinite(after)) return Got::NoField;
    double a = here - before, b = here - after;
    v = a * b > 0 ? std::min(std::fabs(a), std::fabs(b)) : 0.0;
    return Got::Value;
  };
}

// Rough exposure advice from a display value that should move to a target display value.
inline void exposure_advice(double from, double to, Result& r) {
  double a = to_linear(from), b = to_linear(to);
  if (!(a > 0) || !(b > 0)) {
    r.hint = from <= 0 ? "the frame is black there: check that a light or the sky is on and that nothing blocks the lens" : "";
    return;
  }
  double stops = std::log2(b / a);
  r.hint = sf("%s the exposure by about %s stops (light or exposure x%s); rough, because the look's tone curve is not known here",
              stops > 0 ? "raise" : "lower", num(std::fabs(stops)).c_str(), num(b / a).c_str());
  r.fix.emplace_back("exposure_stops", stops);
  r.fix.emplace_back("light_scale", b / a);
}

}  // namespace detail

// ---------------------------------------------------------------------------------------------
// Writing expectations
// ---------------------------------------------------------------------------------------------
class Expect;

// The frame selectors every per-frame expectation understands. A selector applies to the
// expectations that follow it in the chain, until another selector replaces it.
template <class Self> class Timed {
 public:
  Self& always() { win_ = Window(); return self(); }                    // on all frames (the default)
  Self& sometime() { win_.need = Window::Any; return self(); }          // on at least one frame
  Self& mostly(double share = 0.8) { win_.need = Window::Share; win_.share = share; return self(); }
  Self& at(double u) { return span(Window::Progress, u, u); }           // at progress u: 0 first frame, 1 last
  Self& at_start() { return at(0); }
  Self& at_end() { return at(1); }
  Self& at_seconds(double t) { return span(Window::Seconds, t, t); }    // seconds since the shot began
  Self& at_frame(int local) { return span(Window::Frames, local, local); }  // negative counts from the end
  Self& during(double u0, double u1) { return span(Window::Progress, u0, u1); }
  Self& during_seconds(double t0, double t1) { return span(Window::Seconds, t0, t1); }
  Self& during_frames(int first, int last) { return span(Window::Frames, first, last); }

 protected:
  Window win_;
  Self& self() { return static_cast<Self&>(*this); }
  Self& span(Window::Span s, double a, double b) {
    win_.span = s; win_.a = a; win_.b = b;
    return self();
  }
};

class Expect {
 public:
  class Film;
  class Shot;
  class Object;
  class Camera;
  class Exposure;
  class Cut;

  // Expectations about the whole film: shot count, running time.
  Film film();
  // Expectations about one shot, by number from 1 or by name.
  Shot shot(ShotRef which);
  // Expectations that every shot must meet. Each shot gets its own line in the report.
  Shot all();
  // The cut from shot a to the shot after it, or between any two shots.
  Cut cut(ShotRef a);
  Cut cut(ShotRef a, ShotRef b);
  // Every cut between neighbouring shots.
  Cut cuts();

  // Adds the author's own advice to the expectation added last; shown when it fails.
  Expect& advise(const std::string& text) {
    if (!rules_.empty()) rules_.back().extra_hint = text;
    return *this;
  }
  const std::vector<Rule>& rules() const { return rules_; }
  size_t size() const { return rules_.size(); }
  void clear() { rules_.clear(); }
  void add(Rule r) { rules_.push_back(std::move(r)); }

 private:
  std::vector<Rule> rules_;
};

class Expect::Film {
 public:
  explicit Film(Expect* e) : e_(e) {}
  // Exactly n shots, or between lo and hi.
  Film& shots(int n) { return shots(n, n); }
  Film& shots(int lo, int hi) {
    return add("number of shots", "shots", lo, hi, [](const Run& run) { return (double)run.shots.size(); },
               [lo, hi](const Run& run, Result& r) {
                 int n = (int)run.shots.size();
                 r.hint = n < lo ? detail::sf("add %d shot%s", lo - n, lo - n == 1 ? "" : "s") : detail::sf("remove or merge %d shot%s", n - hi, n - hi == 1 ? "" : "s");
               });
  }
  // Running time in seconds between lo and hi.
  Film& seconds(double lo, double hi) {
    return add("running time", "s", lo, hi, [](const Run& run) { return run.seconds; }, [lo, hi](const Run& run, Result& r) {
      double d = run.seconds < lo ? lo - run.seconds : run.seconds - hi;
      int frames = (int)std::ceil(d * run.fps - 1e-9);
      r.hint = detail::sf("%s %s s (%d frames at %s fps) %s", run.seconds < lo ? "add" : "cut", detail::num(d).c_str(), frames,
                          detail::num(run.fps).c_str(), run.seconds < lo ? "to the shots" : "from the shots");
      r.fix.emplace_back("add_frames", run.seconds < lo ? frames : -frames);
    });
  }
  // Running time within `tolerance` seconds of `seconds`.
  Film& duration(double seconds_wanted, double tolerance = 0.05) { return seconds(seconds_wanted - tolerance, seconds_wanted + tolerance); }
  Film& fps(double wanted) {
    return add("frame rate", "fps", wanted, wanted, [](const Run& run) { return run.fps; }, nullptr, 1e-3);
  }
  Film& size(int w, int h) {
    add("frame width", "px", w, w, [](const Run& run) { return (double)run.width; }, nullptr);
    return add("frame height", "px", h, h, [](const Run& run) { return (double)run.height; }, nullptr);
  }

 private:
  Expect* e_;
  Film& add(const std::string& what, const std::string& unit, double lo, double hi, std::function<double(const Run&)> get,
            std::function<void(const Run&, Result&)> hint, double tol = 1e-9) {
    Rule rule;
    rule.scope = Rule::Film;
    rule.subject = "film";
    rule.needs_rows = false;
    rule.eval = [what, unit, lo, hi, get, hint, tol](const Ctx& c, Result& r) {
      r.what = what; r.unit = unit; r.lo = lo; r.hi = hi;
      r.limit_text = detail::range_text(lo, hi);
      r.measured = get(*c.run);
      r.measured_text = detail::num(r.measured);
      r.status = r.measured >= lo - tol && r.measured <= hi + tol ? Status::Pass : Status::Fail;
      if (r.failed() && hint) hint(*c.run, r);
    };
    e_->add(std::move(rule));
    return *this;
  }
};

class Expect::Object : public Timed<Expect::Object> {
 public:
  Object(Expect* e, Rule::Scope scope, ShotRef ref, std::string name) : e_(e), scope_(scope), ref_(std::move(ref)), name_(std::move(name)) {}

  // Height of its box as a share of the frame height. An object that is not visible measures 0.
  Object& height(double lo, double hi = Inf) { return size("height as a share of the frame", detail::Size::Height, lo, hi); }
  // Width of its box as a share of the frame width.
  Object& width(double lo, double hi = Inf) { return size("width as a share of the frame", detail::Size::Width, lo, hi); }
  // Its visible pixels as a share of the frame area.
  Object& area(double lo, double hi = Inf) { return size("area as a share of the frame", detail::Size::Area, lo, hi); }
  // Visible at all: at least `min_area` of the frame (the default is 0.02%, about 400 pixels at 1080p).
  Object& visible(double min_area = 0.0002) { return size("visible, area share", detail::Size::Area, min_area, Inf); }
  // Not in the picture: at most `max_area` of the frame, none by default.
  Object& absent(double max_area = 0) {
    std::string name = name_;
    detail::FramesRule fr;
    fr.what = "absent, area share"; fr.unit = "share of frame area"; fr.win = win_; fr.lo = 0; fr.hi = max_area;
    fr.fn = detail::object_fn(name_, 2);
    fr.hint = [name](const Ctx& c, const Tally& t, Result& r) {
      const Seen* o = t.worst >= 0 ? c.shot->rows[(size_t)t.worst].find(name) : nullptr;
      r.hint = "hide it for these frames (Object::visible = false in the shot's function) or move it out of view; do not fade it with transparency";
      if (o) r.hint = detail::sf("on shot frame %d it covers x %s..%s, y %s..%s: ", t.worst, detail::num(o->box.x0).c_str(), detail::num(o->box.x1).c_str(),
                                 detail::num(o->box.y0).c_str(), detail::num(o->box.y1).c_str()) + r.hint;
    };
    return push(fr);
  }
  // Metres from the camera to the centre of its bounds, between lo and hi. A frame on which it is
  // not visible fails; measurements without the distance (an older file, or an object that is not
  // a mesh) are skipped.
  Object& distance(double lo, double hi = Inf) {
    detail::FramesRule fr = base("distance from the camera", "m", lo, hi);
    std::string name = name_;
    fr.field = "distance for this object (objects.<name>.dist, which the driver writes for mesh objects: render the shot again if the file is older)";
    fr.fn = [name](const Ctx& c, int i, double& v) {
      const Seen* o = c.shot->rows[(size_t)i].find(name);
      if (!o) return Got::Missing;
      if (!std::isfinite(o->dist)) return Got::NoField;
      v = o->dist;
      return Got::Value;
    };
    fr.hint = [name, lo, hi](const Ctx& c, const Tally& t, Result& r) {
      if (t.worst < 0) { r.hint = detail::unseen_hint(c, name); return; }
      // Aim a little inside the limit that was broken, so the fix does not land exactly on it.
      double room = std::isfinite(lo) && std::isfinite(hi) ? 0.05 * (hi - lo) : 0.02 * std::fabs(t.worst_v < lo ? lo : hi);
      double want = t.worst_v < lo ? lo + room : hi - room;
      r.hint = detail::sf("on shot frame %d it is %s m from the camera: move the camera %s m %s it there (to %s m)", t.worst, detail::num(t.worst_v).c_str(),
                          detail::num(std::fabs(t.worst_v - want)).c_str(), want < t.worst_v ? "closer to" : "further from", detail::num(want).c_str());
      if (t.min_at >= 0 && t.max - t.min > hi - lo)
        r.hint += detail::sf("; its distance runs from %s to %s m in these frames, more than the range allows, so the camera also has to keep pace with it",
                             detail::num(t.min).c_str(), detail::num(t.max).c_str());
      r.fix.emplace_back("camera_distance_m", want);
      r.fix.emplace_back("move_closer_m", t.worst_v - want);
    };
    Rule rule = make_rule();
    rule.eval = detail::frames_eval(std::move(fr));
    e_->add(std::move(rule));
    return *this;
  }
  // Wholly inside the frame: its box keeps at least `margin` (a fraction of the frame) from every
  // edge. With margin 0 it must simply not touch an edge. An object that is not visible fails.
  Object& in_frame(double margin = 0) { return inside("inside the frame, gap to the nearest edge", margin); }
  // Inside the safe area: 5% in from every edge is the usual action-safe area, 10% is title-safe.
  Object& in_safe_area(double margin = 0.05) { return inside("inside the safe area, gap to the nearest frame edge", margin); }

  // Centre of its box, as fractions of the frame: x from the left, y from the top.
  Object& x(double lo, double hi) { return centre("centre x", 3, lo, hi); }
  Object& y(double lo, double hi) { return centre("centre y", 4, lo, hi); }
  // Centre within `tolerance` of (px, py) in both directions.
  Object& around(double px, double py, double tolerance = 0.1) {
    detail::FramesRule fr = base(detail::sf("centre within %s of (%s, %s), distance", detail::num(tolerance).c_str(), detail::num(px).c_str(), detail::num(py).c_str()),
                                 "share of frame", 0, tolerance);
    fr.fn = detail::object_fn(name_, 6, px, py);
    std::string name = name_;
    fr.hint = [name, px, py](const Ctx& c, const Tally& t, Result& r) {
      int at = t.worst >= 0 ? t.worst : t.first_bad;
      const Seen* o = at >= 0 ? c.shot->rows[(size_t)at].find(name) : nullptr;
      if (!o) { r.hint = detail::unseen_hint(c, name); return; }
      r.hint = detail::sf("on shot frame %d its centre is at (%s, %s); it should move %s by %s and %s by %s on screen", at, detail::num(o->box.cx()).c_str(),
                          detail::num(o->box.cy()).c_str(), px > o->box.cx() ? "right" : "left", detail::num(std::fabs(px - o->box.cx())).c_str(),
                          py > o->box.cy() ? "down" : "up", detail::num(std::fabs(py - o->box.cy())).c_str());
    };
    return push(fr);
  }
  // Where it is on the shot's first and last frame.
  Object& starts_near(double px, double py, double tolerance = 0.1) { return fixed_at(0, px, py, tolerance); }
  Object& ends_near(double px, double py, double tolerance = 0.1) { return fixed_at(1, px, py, tolerance); }
  // Its centre is left of, right of, above or below another object's by at least `gap`.
  Object& left_of(const std::string& other, double gap = 0) { return relative("left of " + other + ", x offset", other, 7, -Inf, -gap); }
  Object& right_of(const std::string& other, double gap = 0) { return relative("right of " + other + ", x offset", other, 7, gap, Inf); }
  Object& above(const std::string& other, double gap = 0) { return relative("above " + other + ", y offset", other, 8, -Inf, -gap); }
  Object& below(const std::string& other, double gap = 0) { return relative("below " + other + ", y offset", other, 8, gap, Inf); }

  // Direction of travel: its centre ends at least `min_travel` (a fraction of the frame) further that
  // way than it began, measured between the first and last frames on which it is visible.
  Object& moves_right(double min_travel = 0.05) { return moves("right", 0, +1, min_travel); }
  Object& moves_left(double min_travel = 0.05) { return moves("left", 0, -1, min_travel); }
  Object& moves_down(double min_travel = 0.05) { return moves("down", 1, +1, min_travel); }
  Object& moves_up(double min_travel = 0.05) { return moves("up", 1, -1, min_travel); }
  // Stays put: its centre never drifts further than `max_drift` from where it began.
  Object& still(double max_drift = 0.02) {
    std::string name = name_;
    Window win = win_;
    Rule rule = make_rule();
    rule.eval = [name, win, max_drift](const Ctx& c, Result& r) {
      using namespace detail;
      r.what = "stays still, largest drift of its centre " + window_words(win);
      r.unit = "share of frame"; r.lo = 0; r.hi = max_drift; r.limit_text = range_text(-Inf, max_drift);
      int i0, i1, first, last;
      window_range(win, (int)c.shot->rows.size(), c.run->fps, i0, i1);
      if (!visible_span(*c.shot, name, i0, i1, first, last) && first < 0) {
        r.status = Status::Fail; r.measured_text = "not visible"; r.hint = unseen_hint(c, name);
        return;
      }
      const Box& b0 = c.shot->rows[(size_t)first].find(name)->box;
      double worst = 0;
      int at = -1, bad = 0, firstbad = -1;
      for (int i = first; i <= std::max(first, last); ++i) {
        const Seen* o = c.shot->rows[(size_t)i].find(name);
        if (!o) continue;
        double d = std::max(std::fabs(o->box.cx() - b0.cx()), std::fabs(o->box.cy() - b0.cy()));
        if (d > worst) { worst = d; at = i; }
        if (d > max_drift) { ++bad; if (firstbad < 0) firstbad = i; }
      }
      r.measured = worst; r.measured_text = num(worst); r.frames = std::max(first, last) - first + 1; r.bad_frames = bad;
      r.status = bad ? Status::Fail : Status::Pass;
      if (bad) {
        point_at(c, firstbad, r);
        r.note = sf("drifts furthest on shot frame %d", at);
        r.hint = "hold the object and the camera still for these frames, or state the motion you want with moves_right() and the like";
      }
    };
    e_->add(std::move(rule));
    return *this;
  }
  // Screen size at the end against the start, as the ratio of linear size (the square root of its
  // area), between the first and last frames on which it is visible.
  Object& grows(double min_ratio = 1.1) { return resize("grows", +1, min_ratio); }
  Object& shrinks(double min_ratio = 1.1) { return resize("shrinks", -1, min_ratio); }

 private:
  Expect* e_;
  Rule::Scope scope_;
  ShotRef ref_;
  std::string name_;

  Rule make_rule() const {
    Rule rule;
    rule.scope = scope_; rule.a = ref_; rule.subject = name_;
    return rule;
  }
  detail::FramesRule base(const std::string& what, const std::string& unit, double lo, double hi) const {
    detail::FramesRule fr;
    fr.what = what; fr.unit = unit; fr.win = win_; fr.lo = lo; fr.hi = hi;
    fr.missing_word = "not visible"; fr.field = "objects";
    return fr;
  }
  Object& push(detail::FramesRule fr) {
    fr.missing_word = "not visible"; fr.field = "objects";
    Rule rule = make_rule();
    rule.eval = detail::frames_eval(std::move(fr));
    e_->add(std::move(rule));
    return *this;
  }
  Object& size(const std::string& what, detail::Size kind, double lo, double hi) {
    detail::FramesRule fr = base(what, kind == detail::Size::Height ? "share of frame height" : kind == detail::Size::Width ? "share of frame width" : "share of frame area", lo, hi);
    fr.fn = detail::object_fn(name_, kind == detail::Size::Height ? 0 : kind == detail::Size::Width ? 1 : 2);
    fr.hint = detail::size_hint(name_, kind, lo, hi);
    return push(fr);
  }
  Object& inside(const std::string& what, double margin) {
    // A box edge is written with four decimals, so an edge on the frame border reads exactly 0 or 1.
    detail::FramesRule fr = base(what, "share of frame", std::max(margin, 5e-5), Inf);
    if (margin <= 0) fr.limit_words = "> 0";
    fr.fn = detail::object_fn(name_, 5);
    fr.hint = detail::frame_hint(name_, margin);
    return push(fr);
  }
  Object& centre(const std::string& what, int which, double lo, double hi) {
    detail::FramesRule fr = base(what, which == 3 ? "share of frame width, from the left" : "share of frame height, from the top", lo, hi);
    fr.fn = detail::object_fn(name_, which);
    std::string name = name_;
    fr.hint = [name, which, lo, hi](const Ctx& c, const Tally& t, Result& r) {
      if (t.worst < 0) { r.hint = detail::unseen_hint(c, name); return; }
      double want = t.worst_v < lo ? lo : hi;
      const char* dir = which == 3 ? (want > t.worst_v ? "right" : "left") : (want > t.worst_v ? "down" : "up");
      r.hint = detail::sf("on shot frame %d it should sit %s further %s on screen: turn the camera the other way, or move the object", t.worst,
                          detail::num(std::fabs(want - t.worst_v)).c_str(), dir);
    };
    return push(fr);
  }
  Object& fixed_at(double u, double px, double py, double tolerance) {
    Window keep = win_;
    at(u);
    around(px, py, tolerance);
    win_ = keep;
    return *this;
  }
  Object& relative(const std::string& what, const std::string& other, int which, double lo, double hi) {
    detail::FramesRule fr = base(what, which == 7 ? "share of frame width" : "share of frame height", lo, hi);
    fr.fn = detail::object_fn(name_, which, 0, 0, other);
    return push(fr);
  }
  Object& moves(const char* dir, int axis, int sign, double min_travel) {
    std::string name = name_, word = dir;
    Window win = win_;
    Rule rule = make_rule();
    rule.eval = [name, word, win, axis, sign, min_travel](const Ctx& c, Result& r) {
      using namespace detail;
      r.what = "moves " + word + ", travel of its centre " + window_words(win);
      r.unit = axis == 0 ? "share of frame width" : "share of frame height";
      r.lo = min_travel; r.limit_text = range_text(min_travel, Inf);
      int i0, i1, first, last;
      window_range(win, (int)c.shot->rows.size(), c.run->fps, i0, i1);
      if (!visible_span(*c.shot, name, i0, i1, first, last)) {
        r.status = Status::Fail;
        r.measured_text = first < 0 ? "not visible" : "visible on one frame";
        r.hint = first < 0 ? unseen_hint(c, name) : "it has to be visible on at least two frames for its travel to be measured";
        point_at(c, i0, r);
        return;
      }
      auto pos = [&](int i) { const Box& b = c.shot->rows[(size_t)i].find(name)->box; return axis == 0 ? b.cx() : b.cy(); };
      double travel = sign * (pos(last) - pos(first));
      // Steps against the wanted direction, to say where a reversal begins.
      int against = 0, first_against = -1, prev = first;
      for (int i = first + 1; i <= last; ++i) {
        if (!c.shot->rows[(size_t)i].find(name)) continue;
        if (sign * (pos(i) - pos(prev)) < -0.002) { ++against; if (first_against < 0) first_against = i; }
        prev = i;
      }
      r.measured = travel; r.measured_text = num(travel); r.frames = last - first + 1; r.bad_frames = against;
      r.seen_min = pos(first); r.seen_max = pos(last);
      r.status = travel >= min_travel ? Status::Pass : Status::Fail;
      r.note = sf("centre %s goes from %s (shot frame %d) to %s (shot frame %d)", axis == 0 ? "x" : "y", num(pos(first)).c_str(), first,
                  num(pos(last)).c_str(), last);
      if (against > 0) r.note += sf("; %d steps go the other way, first at shot frame %d", against, first_against);
      if (r.failed()) {
        point_at(c, first_against >= 0 ? first_against : first, r);
        if (travel <= -0.01)
          r.hint = "it travels the opposite way on screen: the camera is on the other side of its path than intended, so mirror the camera across "
                   "the path or reverse the motion";
        else
          r.hint = sf("it travels only %s of the frame; it needs %s: let it cover more ground in the shot, bring the camera closer to its path, or "
                      "use a longer lens", num(travel).c_str(), num(min_travel).c_str());
      }
    };
    e_->add(std::move(rule));
    return *this;
  }
  Object& resize(const char* verb, int sign, double min_ratio) {
    std::string name = name_, word = verb;
    Window win = win_;
    Rule rule = make_rule();
    rule.eval = [name, word, win, sign, min_ratio](const Ctx& c, Result& r) {
      using namespace detail;
      r.what = word + ", ratio of screen size at the end to the start " + window_words(win);
      r.unit = "ratio of linear size";
      r.limit_text = sign > 0 ? range_text(min_ratio, Inf) : range_text(-Inf, 1 / min_ratio);
      r.lo = sign > 0 ? min_ratio : -Inf; r.hi = sign > 0 ? Inf : 1 / min_ratio;
      int i0, i1, first, last;
      window_range(win, (int)c.shot->rows.size(), c.run->fps, i0, i1);
      if (!visible_span(*c.shot, name, i0, i1, first, last)) {
        r.status = Status::Fail;
        r.measured_text = first < 0 ? "not visible" : "visible on one frame";
        r.hint = first < 0 ? unseen_hint(c, name) : "it has to be visible on at least two frames for its size to be compared";
        point_at(c, i0, r);
        return;
      }
      const FrameRow& ra = c.shot->rows[(size_t)first];
      const FrameRow& rb = c.shot->rows[(size_t)last];
      const Seen* a = ra.find(name);
      const Seen* b = rb.find(name);
      if (!(a->area > 0) || !(b->area > 0)) {
        r.status = Status::Fail; r.measured_text = "too small to measure";
        r.hint = "it covers less than a hundred-thousandth of the frame at one end of the shot";
        point_at(c, a->area > 0 ? last : first, r);
        return;
      }
      double ratio = std::sqrt(b->area / a->area);
      r.measured = ratio; r.measured_text = num(ratio); r.frames = last - first + 1;
      r.status = (sign > 0 ? ratio >= min_ratio : ratio <= 1 / min_ratio) ? Status::Pass : Status::Fail;
      r.note = sf("area share %s on shot frame %d, %s on shot frame %d", num(a->area).c_str(), first, num(b->area).c_str(), last);
      if (r.failed()) {
        point_at(c, last, r);
        // Scale the last frame so that the ratio is met with a little to spare.
        double want = sign > 0 ? min_ratio * 1.03 : 1 / (min_ratio * 1.03);
        r.hint = sf("on the last frame it is %s times its starting size and should be %s %s", num(ratio).c_str(), sign > 0 ? "at least" : "at most",
                    num(sign > 0 ? min_ratio : 1 / min_ratio).c_str());
        scale_advice(rb, b, want / ratio, r, "it by the end of the shot");
      }
    };
    e_->add(std::move(rule));
    return *this;
  }
};

class Expect::Camera : public Timed<Expect::Camera> {
 public:
  Camera(Expect* e, Rule::Scope scope, ShotRef ref) : e_(e), scope_(scope), ref_(std::move(ref)) {}

  // The camera moves no more than this many metres between one frame and the next.
  Camera& step_max(double metres) {
    return add("distance moved between frames", "m", 0, metres, detail::cam_motion_fn(1, 0), motion_hint("m per frame", 1));
  }
  // Limits on speed (m/s), acceleration (m/s^2) and jerk (m/s^3) of the camera position.
  Camera& speed_max(double m_per_s) { return add("speed", "m/s", 0, m_per_s, detail::cam_motion_fn(1, 1), motion_hint("m/s", 1)); }
  Camera& accel_max(double m_per_s2) { return add("acceleration", "m/s^2", 0, m_per_s2, detail::cam_motion_fn(2, 2), motion_hint("m/s^2", 2)); }
  Camera& jerk_max(double m_per_s3) { return add("jerk", "m/s^3", 0, m_per_s3, detail::cam_motion_fn(3, 3), motion_hint("m/s^3", 3)); }
  // Limits on how fast the view direction turns (pan and tilt together), and how fast that changes.
  Camera& turn_max(double deg_per_s) { return add("turn rate", "deg/s", 0, deg_per_s, detail::cam_turn_fn(1), turn_hint()); }
  Camera& turn_accel_max(double deg_per_s2) { return add("turn acceleration", "deg/s^2", 0, deg_per_s2, detail::cam_turn_fn(2), turn_hint()); }
  // Limit on how fast the focal length changes, in millimetres per second.
  Camera& lens_change_max(double mm_per_s) {
    return add("zoom rate", "mm of focal length per second", 0, mm_per_s, detail::cam_field_fn(2), [mm_per_s](const Ctx& c, const Tally& t, Result& r) {
      if (t.worst < 1) return;
      const std::vector<FrameRow>& rows = c.shot->rows;
      double total = std::fabs(rows.back().focal_mm - rows.front().focal_mm);
      r.hint = detail::sf("the lens goes from %s to %s mm between shot frames %d and %d", detail::num(rows[(size_t)t.worst - 1].focal_mm).c_str(),
                          detail::num(rows[(size_t)t.worst].focal_mm).c_str(), t.worst - 1, t.worst);
      if (mm_per_s > 0 && total > 0)
        r.hint += detail::sf("; the whole change of %s mm needs at least %s s at this limit, or cut instead of zooming", detail::num(total).c_str(),
                             detail::num(total / mm_per_s).c_str());
      else r.hint += "; keep Camera::focal_mm constant within the shot";
    });
  }
  // The focal length does not change within the shot.
  Camera& lens_fixed() { return lens_change_max(0.0005); }
  // The focal length stays between lo and hi millimetres.
  Camera& lens(double lo_mm, double hi_mm) { return add("focal length", "mm", lo_mm, hi_mm, detail::cam_field_fn(1), nullptr); }
  // The camera stays at least `clearance` metres above a flat ground at height `ground_y`.
  Camera& above_ground(double ground_y = 0, double clearance = 0.05) {
    return add(detail::sf("height above the ground at y = %s", detail::num(ground_y).c_str()), "m", clearance, Inf, detail::cam_field_fn(0, ground_y),
               [clearance](const Ctx&, const Tally& t, Result& r) {
                 if (t.worst < 0) return;
                 r.hint = detail::sf("raise the camera by %s m on shot frame %d, where it is lowest", detail::num(clearance - t.min).c_str(), t.min_at);
                 r.fix.emplace_back("raise_camera_m", clearance - t.min);
               });
  }
  // Nothing is nearer to the lens than this many metres: the nearest surface in the frame, along
  // its ray from the camera. Fails when the camera passes through a wall or something brushes the
  // lens. A frame that shows only sky is clear. Skipped for files without `depth_min`.
  Camera& clear_of(double metres) {
    return add("nearest surface to the lens", "m", metres, Inf,
               [](const Ctx& c, int i, double& v) {
                 const FrameRow& row = c.shot->rows[(size_t)i];
                 if (std::isnan(row.depth_min)) return Got::NoField;
                 v = row.depth_min < 0 ? Inf : row.depth_min;
                 return Got::Value;
               },
               [metres](const Ctx&, const Tally& t, Result& r) {
                 if (t.worst < 0) return;
                 double short_by = metres - t.min;
                 r.hint = detail::sf("on shot frame %d the nearest surface is %s m from the lens%s: move the camera at least %s m away from it there, or move "
                                     "what is in front of it; --frame with --aov depth shows what it is", t.min_at, detail::num(t.min).c_str(),
                                     t.min < 0.01 ? ", so the camera is inside an object or against it" : "", detail::num(short_by).c_str());
                 r.fix.emplace_back("move_away_m", short_by);
               },
               "depth_min (the nearest surface, which the driver writes now: render the shot again)");
  }
  // The camera's height (world y) stays between lo and hi metres.
  Camera& height(double lo, double hi) { return add("camera height", "m", lo, hi, detail::cam_field_fn(0, 0), nullptr); }
  // Distance from the camera to its target stays between lo and hi metres.
  Camera& distance(double lo, double hi) { return add("distance to its target", "m", lo, hi, detail::cam_field_fn(3), nullptr); }
  // The camera covers at least this many metres over the frames looked at ("every shot has a move").
  Camera& travels(double min_metres) { return path("travels, path length", min_metres, Inf); }
  // The camera covers no more than this many metres: a locked-off shot.
  Camera& locked(double max_metres = 0.001) { return path("locked off, path length", -Inf, max_metres); }

 private:
  Expect* e_;
  Rule::Scope scope_;
  ShotRef ref_;

  Rule make_rule() const {
    Rule rule;
    rule.scope = scope_; rule.a = ref_; rule.subject = "camera";
    return rule;
  }
  Camera& add(const std::string& what, const std::string& unit, double lo, double hi, FrameFn fn, HintFn hint,
              const std::string& field = "camera record (cam.pos, cam.target, cam.focal_mm)") {
    detail::FramesRule fr;
    fr.what = what; fr.unit = unit; fr.win = win_; fr.lo = lo; fr.hi = hi; fr.fn = std::move(fn); fr.hint = std::move(hint);
    fr.missing_word = "no camera"; fr.field = field;
    Rule rule = make_rule();
    rule.eval = detail::frames_eval(std::move(fr));
    e_->add(std::move(rule));
    return *this;
  }
  // Tells a single jump from a move that is too fast throughout, and says how much longer it must take.
  static HintFn motion_hint(std::string unit, int order) {
    return [unit, order](const Ctx& c, const Tally& t, Result& r) {
      using namespace detail;
      if (t.worst < 1 || !(r.hi > 0)) {
        if (t.worst >= 1) r.hint = sf("the camera should not move here; it does at shot frame %d", t.worst);
        return;
      }
      const std::vector<FrameRow>& rows = c.shot->rows;
      double fps = c.run->fps;
      // Steps in metres per frame, to compare the worst frame with its neighbours.
      std::vector<double> steps;
      for (size_t i = 1; i < rows.size(); ++i) {
        double d = 0;
        for (int k = 0; k < 3; ++k) d += (rows[i].pos[k] - rows[i - 1].pos[k]) * (rows[i].pos[k] - rows[i - 1].pos[k]);
        steps.push_back(std::sqrt(d));
      }
      std::vector<double> sorted = steps;
      std::sort(sorted.begin(), sorted.end());
      double median = sorted.empty() ? 0 : sorted[sorted.size() / 2];
      double over = t.worst_v / r.hi;
      // Positions are written with a fixed number of decimals, which puts a floor under what differences can show.
      double step = position_step(*c.shot);
      double floor = (order == 1 ? 1.8 : order == 2 ? 3.5 : 7.0) * step * std::pow(fps, unit == "m per frame" ? 0 : order);
      // One step far larger than the rest is a break in the path, not a move that is too quick. The
      // step into frame j shows in the differences at frames j to j + order - 1.
      size_t big = 0;
      for (size_t i = 1; i < steps.size(); ++i)
        if (steps[i] > steps[big]) big = i;
      int jump = (int)big + 1;
      if (steps[big] > 4 * median + 1e-3 && jump <= t.worst && jump >= t.worst - (order - 1)) {
        r.hint = sf("the camera jumps %s m between shot frames %d and %d while a typical step in this shot is %s m: the position is not continuous "
                    "there (a key out of order, or a move that snaps to its end); if a cut is meant, make it a new shot",
                    num(steps[big]).c_str(), jump - 1, jump, num(median).c_str());
        r.fix.emplace_back("jump_at_shot_frame", jump);
      } else if (order == 1) {
        r.hint = sf("the move is %s times too fast at its peak (shot frame %d): give it %s times as long, or cover %s of the distance",
                    num(over).c_str(), t.worst, num(over).c_str(), num(1 / over).c_str());
        r.fix.emplace_back("stretch_move", over);
      } else {
        // Acceleration scales with 1/T^2 and jerk with 1/T^3 when the same path takes T times as long.
        double stretch = std::pow(over, 1.0 / order);
        bool at_edge = t.worst <= order || t.worst >= (int)rows.size() - 1;
        r.hint = sf("the peak is at shot frame %d%s: ease in and out of the move (lk::ease::smoother or in_out_cubic), or give it %s times as long",
                    t.worst, at_edge ? ", where the move starts or stops abruptly" : "", num(stretch).c_str());
        r.fix.emplace_back("stretch_move", stretch);
      }
      if (r.hi < floor) r.hint += sf("; note that camera positions are stored to %s mm, so values under about %s %s cannot be told from rounding",
                                     num(step * 1000).c_str(), num(floor).c_str(), unit.c_str());
    };
  }
  static HintFn turn_hint() {
    return [](const Ctx&, const Tally& t, Result& r) {
      if (t.worst < 1 || !(r.hi > 0)) return;
      r.hint = detail::sf("the view turns fastest at shot frame %d, %s times the limit: spread the pan or tilt over more frames, ease it, or move the "
                          "target more slowly", t.worst, detail::num(t.worst_v / r.hi).c_str());
    };
  }
  Camera& path(const std::string& what, double lo, double hi) {
    Window win = win_;
    Rule rule = make_rule();
    rule.eval = [what, win, lo, hi](const Ctx& c, Result& r) {
      using namespace detail;
      r.what = what + " " + window_words(win);
      r.unit = "m"; r.lo = lo; r.hi = hi; r.limit_text = range_text(lo, hi);
      int i0, i1;
      window_range(win, (int)c.shot->rows.size(), c.run->fps, i0, i1);
      double len = 0, biggest = 0;
      int at = -1;
      for (int i = i0 + 1; i <= i1; ++i) {
        const FrameRow& a = c.shot->rows[(size_t)i - 1];
        const FrameRow& b = c.shot->rows[(size_t)i];
        if (!a.has_cam || !b.has_cam) { r.status = Status::Skip; r.note = "the measurements have no camera record"; r.measured_text = "-"; return; }
        double d = 0;
        for (int k = 0; k < 3; ++k) d += sub3(b.pos, a.pos, k) * sub3(b.pos, a.pos, k);
        d = std::sqrt(d);
        len += d;
        if (d > biggest) { biggest = d; at = i; }
      }
      r.measured = len; r.measured_text = num(len); r.frames = i1 - i0 + 1;
      r.status = len >= lo && len <= hi ? Status::Pass : Status::Fail;
      if (r.failed() && len < lo) {
        point_at(c, i0, r);
        r.hint = sf("the camera covers %s m; add a move of at least %s m (a push in, a track or an orbit), or drop the expectation for a locked-off shot",
                    num(len).c_str(), num(lo - len).c_str());
      } else if (r.failed()) {
        point_at(c, at, r);
        r.hint = "the camera should be locked off: give Camera::pos one fixed value in this shot's function";
      }
    };
    e_->add(std::move(rule));
    return *this;
  }
};

class Expect::Exposure : public Timed<Expect::Exposure> {
 public:
  Exposure(Expect* e, Rule::Scope scope, ShotRef ref) : e_(e), scope_(scope), ref_(std::move(ref)) {}

  // Display luma, 0 black to 1 white: the median, the mean, and the 1st and 99th percentiles.
  Exposure& median(double lo, double hi) { return level("median luma", 2, lo, hi); }
  Exposure& mean(double lo, double hi) { return level("mean luma", 0, lo, hi); }
  Exposure& p01(double lo, double hi) { return level("1st percentile luma (shadows)", 1, lo, hi); }
  Exposure& p99(double lo, double hi) { return level("99th percentile luma (highlights)", 3, lo, hi); }
  // Share of pixels at white, and at black, kept under a limit.
  Exposure& clip_high_max(double share = 0.01) {
    return add("pixels clipped to white", "share of frame", 0, share, detail::luma_fn(5, 0), "clip_high", [](const Ctx&, const Tally& t, Result& r) {
      r.hint = detail::sf("%s%% of the frame is at white on shot frame %d: lower the key light or the exposure, or let the look roll highlights off; "
                          "how far cannot be told from clipped pixels, so step down a stop at a time",
                          detail::num(t.worst_v * 100).c_str(), t.worst);
    });
  }
  Exposure& clip_low_max(double share = 0.01) {
    return add("pixels crushed to black", "share of frame", 0, share, detail::luma_fn(4, 0), "clip_low", [](const Ctx&, const Tally& t, Result& r) {
      r.hint = detail::sf("%s%% of the frame is at black on shot frame %d: add fill light or sky light, or lift the exposure",
                          detail::num(t.worst_v * 100).c_str(), t.worst);
    });
  }
  // Nothing clips: both of the above with one limit.
  Exposure& no_clipping(double share = 0.01) { return clip_high_max(share).clip_low_max(share); }
  // No frame is black: the 99th percentile stays above `level`.
  Exposure& no_black_frames(double level = 0.06) {
    return add("no black frame, 99th percentile luma", "display value", level, Inf, detail::luma_fn(3, 0), "luma_p99",
               [](const Ctx& c, const Tally& t, Result& r) {
                 r.hint = detail::sf("shot frame %d is black (its 99th percentile luma is %s): ", t.worst, detail::num(t.worst_v).c_str());
                 double nearest = t.worst >= 0 ? c.shot->rows[(size_t)t.worst].depth_min : NaN;
                 if (nearest >= 0 && nearest < 0.05)
                   r.hint += detail::sf("the nearest surface is %s m from the lens, so the camera is inside an object or something covers the lens: move "
                                        "the camera clear of it", detail::num(nearest).c_str());
                 else if (nearest >= 0.05)
                   r.hint += detail::sf("nothing covers the lens (the nearest surface is %s m away), so check that the lights and sky are on",
                                        detail::num(nearest).c_str());
                 else if (nearest < 0)
                   r.hint += "the frame shows no surface at all, so check that the camera points at the scene and that the sky is on";
                 else
                   r.hint += "check that the lights and sky are on, that the camera is not inside an object, and that nothing covers the lens";
               });
  }
  // No frame is blown out: the median stays below `level`.
  Exposure& no_blown_frames(double level = 0.94) {
    return add("no blown-out frame, median luma", "display value", -Inf, level, detail::luma_fn(2, 0), "luma_p50",
               [level](const Ctx&, const Tally& t, Result& r) {
                 detail::exposure_advice(t.worst_v, std::min(level, 0.5), r);
                 r.hint = detail::sf("half of shot frame %d is brighter than %s; ", t.worst, detail::num(t.worst_v).c_str()) + r.hint;
               });
  }
  // Brightness does not flicker: no frame's mean luma stands out from both the frame before and the
  // frame after, in the same direction, by more than `limit`. A fade or a lasting change passes; a
  // one-frame pulse or an alternation fails.
  Exposure& no_flicker(double limit = 0.02) {
    return add("no flicker, mean luma standing out from both neighbours", "display value", 0, limit, detail::luma_fn(0, 2), "luma_mean",
               [](const Ctx& c, const Tally& t, Result& r) {
                 if (t.worst < 1) return;
                 const std::vector<FrameRow>& rows = c.shot->rows;
                 r.hint = detail::sf("mean luma goes %s, %s, %s over shot frames %d to %d: look for a light that switches, something that pops in front "
                                     "of the lens, or a sample count too low to hold steady", detail::num(rows[(size_t)t.worst - 1].luma_mean).c_str(),
                                     detail::num(rows[(size_t)t.worst].luma_mean).c_str(), detail::num(rows[(size_t)t.worst + 1].luma_mean).c_str(),
                                     t.worst - 1, t.worst + 1);
               });
  }
  // Mean luma changes by no more than `limit` from one frame to the next.
  Exposure& step_max(double limit = 0.05) {
    return add("change of mean luma between frames", "display value", 0, limit, detail::luma_fn(0, 1), "luma_mean", [](const Ctx& c, const Tally& t, Result& r) {
      if (t.worst < 1) return;
      r.hint = detail::sf("mean luma jumps from %s to %s between shot frames %d and %d: if that is a lighting change, spread it over more frames",
                          detail::num(c.shot->rows[(size_t)t.worst - 1].luma_mean).c_str(), detail::num(c.shot->rows[(size_t)t.worst].luma_mean).c_str(),
                          t.worst - 1, t.worst);
    });
  }

 private:
  Expect* e_;
  Rule::Scope scope_;
  ShotRef ref_;

  Exposure& add(const std::string& what, const std::string& unit, double lo, double hi, FrameFn fn, const std::string& field, HintFn hint) {
    detail::FramesRule fr;
    fr.what = what; fr.unit = unit; fr.win = win_; fr.lo = lo; fr.hi = hi; fr.fn = std::move(fn); fr.hint = std::move(hint);
    fr.field = field;
    Rule rule;
    rule.scope = scope_; rule.a = ref_; rule.subject = "exposure"; rule.needs_light = true;
    rule.eval = detail::frames_eval(std::move(fr));
    e_->add(std::move(rule));
    return *this;
  }
  Exposure& level(const std::string& what, int which, double lo, double hi) {
    return add(what, "display value", lo, hi, detail::luma_fn(which, 0), detail::luma_name(which), [lo, hi](const Ctx&, const Tally& t, Result& r) {
      if (t.worst < 0) return;
      // Aim a tenth of the way into the range from the limit that was broken.
      double room = std::isfinite(lo) && std::isfinite(hi) ? 0.1 * (hi - lo) : 0.02;
      detail::exposure_advice(t.worst_v, t.worst_v < lo ? lo + room : hi - room, r);
    });
  }
};

class Expect::Shot {
 public:
  Shot(Expect* e, Rule::Scope scope, ShotRef ref) : e_(e), scope_(scope), ref_(std::move(ref)) {}
  // A named object as the driver measured it: objects need a name, and objects that share one are
  // measured together. A name with `*` or `?` takes every object it matches as one thing, with the
  // box around all of them and their areas added: object("hero.*") is a whole mannequin, whose
  // parts are named hero.head, hero.hips and so on.
  Object object(const std::string& name) { return Object(e_, scope_, ref_, name); }
  Camera camera() { return Camera(e_, scope_, ref_); }
  Exposure exposure() { return Exposure(e_, scope_, ref_); }
  // The shot lasts between lo and hi seconds, or between lo and hi frames.
  Shot& seconds(double lo, double hi = Inf) { return length("length", "s", lo, hi, false); }
  Shot& frames(int lo, int hi) { return length("length in frames", "frames", lo, hi, true); }
  // Any number of your own taken from a frame's record, held between lo and hi. Return NaN for a
  // frame on which it cannot be measured; such a frame counts against the expectation.
  Shot& measure(const std::string& what, const std::string& unit, double lo, double hi, std::function<double(const FrameRow&)> get,
                Window window = Window()) {
    detail::FramesRule fr;
    fr.what = what; fr.unit = unit; fr.win = window; fr.lo = lo; fr.hi = hi;
    fr.fn = [get](const Ctx& c, int i, double& v) {
      v = get(c.shot->rows[(size_t)i]);
      return std::isnan(v) ? Got::Missing : Got::Value;
    };
    Rule rule;
    rule.scope = scope_; rule.a = ref_; rule.subject = "measure";
    rule.eval = detail::frames_eval(std::move(fr));
    e_->add(std::move(rule));
    return *this;
  }

 private:
  Expect* e_;
  Rule::Scope scope_;
  ShotRef ref_;
  Shot& length(const std::string& what, const std::string& unit, double lo, double hi, bool in_frames) {
    Rule rule;
    rule.scope = scope_; rule.a = ref_; rule.subject = "shot"; rule.needs_rows = false;
    rule.eval = [what, unit, lo, hi, in_frames](const Ctx& c, Result& r) {
      using namespace detail;
      const ShotData& s = *c.shot;
      double fps = c.run->fps;
      r.what = what; r.unit = unit; r.lo = lo; r.hi = hi; r.limit_text = range_text(lo, hi);
      r.measured = in_frames ? s.frames : s.frames / fps;
      r.measured_text = num(r.measured);
      r.status = r.measured >= lo - 1e-9 && r.measured <= hi + 1e-9 ? Status::Pass : Status::Fail;
      if (!r.failed()) return;
      bool is_short = r.measured < lo;
      double want = is_short ? lo : hi;
      int frames = in_frames ? (int)want : (int)(is_short ? std::ceil(want * fps - 1e-9) : std::floor(want * fps + 1e-9));
      int delta = frames - s.frames;
      r.note = sf("the shot holds %d frames, %s s", s.frames, num(s.frames / fps).c_str());
      r.hint = sf("%s %d frame%s (%s s): give the shot %s s in film.shot()", delta > 0 ? "add" : "cut", std::abs(delta), std::abs(delta) == 1 ? "" : "s",
                  num(std::abs(delta) / fps).c_str(), num(frames / fps).c_str());
      r.fix.emplace_back("add_frames", delta);
      r.fix.emplace_back("seconds", frames / fps);
    };
    e_->add(std::move(rule));
    return *this;
  }
};

class Expect::Cut {
 public:
  Cut(Expect* e, Rule::Scope scope, ShotRef a, ShotRef b) : e_(e), scope_(scope), a_(std::move(a)), b_(std::move(b)) {}

  // Screen direction is kept: the object moves the same way, left or right, on both sides of the cut.
  // Measured over the last `window_s` seconds before the cut and the first `window_s` after it; it
  // must travel at least `min_travel` of the frame width in each.
  Cut& keeps_direction(const std::string& name, double min_travel = 0.01, double window_s = 0.5) {
    Rule rule = make_rule(name);
    rule.eval = [name, min_travel, window_s](const Ctx& c, Result& r) {
      using namespace detail;
      r.what = "keeps its screen direction across the cut";
      r.unit = "travel after the cut in the direction it had before, share of frame width";
      r.lo = min_travel; r.limit_text = "same way";
      const ShotData& a = *c.shot;
      const ShotData& b = *c.next;
      point_at(Ctx{c.run, &b, nullptr}, 0, r);
      int w = std::max(4, (int)std::lround(window_s * c.run->fps));
      int na = (int)a.rows.size(), nb = (int)b.rows.size();
      int fa, la, fb, lb;
      bool in_a = visible_span(a, name, std::max(0, na - w), na - 1, fa, la);
      bool in_b = visible_span(b, name, 0, std::min(nb, w) - 1, fb, lb);
      if (!in_a || !in_b) {
        const ShotData& miss = in_a ? b : a;
        r.status = Status::Fail;
        r.measured_text = "not visible";
        r.note = sf("\"%s\" is not visible on two frames %s in shot %d", name.c_str(), in_a ? "after the cut" : "before the cut", miss.index);
        r.hint = unseen_hint(Ctx{c.run, &miss, nullptr}, name);
        return;
      }
      double da = a.rows[(size_t)la].find(name)->box.cx() - a.rows[(size_t)fa].find(name)->box.cx();
      double db = b.rows[(size_t)lb].find(name)->box.cx() - b.rows[(size_t)fb].find(name)->box.cx();
      auto way = [](double d) { return d > 0 ? "right" : "left"; };
      r.note = sf("moves %s by %s before the cut (shot %d frames %d to %d) and %s by %s after it (shot %d frames %d to %d)", way(da),
                  num(std::fabs(da)).c_str(), a.index, fa, la, way(db), num(std::fabs(db)).c_str(), b.index, fb, lb);
      r.measured_text = std::string(way(da)) + " then " + way(db);
      if (std::fabs(da) < min_travel || std::fabs(db) < min_travel) {
        r.status = Status::Fail;
        r.measured = std::min(std::fabs(da), std::fabs(db));
        r.measured_text = "no clear motion";
        bool before = std::fabs(da) < min_travel, after = std::fabs(db) < min_travel;
        r.hint = sf("its direction cannot be read %s the cut: it travels less than %s of the frame width there",
                    before && after ? "on either side of" : before ? "before" : "after", num(min_travel).c_str());
        // A camera that travels or turns with the object holds it in place on screen. That is a
        // tracking shot, and what can be expected of it is that the object stays put.
        for (int side = 0; side < 2; ++side) {
          if (side == 0 ? !before : !after) continue;
          const ShotData& s = side == 0 ? a : b;
          double moved = 0, turned = 0;
          if (!camera_change(s, side == 0 ? fa : fb, side == 0 ? la : lb, moved, turned)) continue;
          if (moved < 0.02 && turned < 1.0) continue;
          std::string how = moved >= 0.02 ? sf("travels %s m", num(moved).c_str()) : sf("turns %s deg", num(turned).c_str());
          r.hint += sf("; in shot %d the camera is tracking it (the camera %s over shot frames %d to %d while \"%s\" stays where it is on screen), and a "
                       "tracked object has no screen direction to keep: say so with ex.shot(%d).object(\"%s\").still() and drop keeps_direction for "
                       "this cut", s.index, how.c_str(), side == 0 ? fa : fb, side == 0 ? la : lb, name.c_str(), s.index, name.c_str());
          r.fix.emplace_back("tracking_shot", s.index);
          r.fix.emplace_back(moved >= 0.02 ? "camera_travel_m" : "camera_turn_deg", moved >= 0.02 ? moved : turned);
        }
        return;
      }
      r.measured = db * (da > 0 ? 1 : -1);
      r.status = r.measured >= min_travel ? Status::Pass : Status::Fail;
      if (r.failed())
        r.hint = sf("the camera crossed the line of action: in shot %d put it on the same side of the path of \"%s\" as in shot %d (mirror its position "
                    "across the path), or place a head-on shot between the two", b.index, name.c_str(), a.index);
    };
    e_->add(std::move(rule));
    return *this;
  }
  // Two objects keep their sides: the first stays left of the second, or right of it, across the cut.
  Cut& keeps_sides(const std::string& first, const std::string& second) {
    Rule rule = make_rule(first + " and " + second);
    rule.eval = [first, second](const Ctx& c, Result& r) {
      using namespace detail;
      r.what = "keep their sides across the cut";
      r.unit = "offset in x after the cut in the sense it had before, share of frame width";
      r.lo = 0; r.limit_text = "same sides";
      const ShotData& a = *c.shot;
      const ShotData& b = *c.next;
      point_at(Ctx{c.run, &b, nullptr}, 0, r);
      // The last frame before the cut and the first after it on which both can be seen.
      auto both = [&](const ShotData& s, int i, double& off) {
        const Seen* p = s.rows[(size_t)i].find(first);
        const Seen* q = s.rows[(size_t)i].find(second);
        if (!p || !q) return false;
        off = p->box.cx() - q->box.cx();
        return true;
      };
      double oa = 0, ob = 0;
      int ia = (int)a.rows.size() - 1, ib = 0;
      while (ia >= 0 && !both(a, ia, oa)) --ia;
      while (ib < (int)b.rows.size() && !both(b, ib, ob)) ++ib;
      if (ia < 0 || ib >= (int)b.rows.size()) {
        r.status = Status::Fail; r.measured_text = "not both visible";
        r.note = sf("the two are never both visible in shot %d", ia < 0 ? a.index : b.index);
        return;
      }
      r.measured = ob * (oa > 0 ? 1 : -1);
      r.measured_text = sf("%s then %s", oa < 0 ? "left" : "right", ob < 0 ? "left" : "right");
      r.note = sf("\"%s\" is %s of \"%s\" on shot %d frame %d and %s of it on shot %d frame %d", first.c_str(), oa < 0 ? "left" : "right", second.c_str(),
                  a.index, ia, ob < 0 ? "left" : "right", b.index, ib);
      r.status = r.measured > 0 ? Status::Pass : Status::Fail;
      if (r.failed())
        r.hint = sf("the camera crossed the line between them: keep it on one side of the line from \"%s\" to \"%s\" in both shots", first.c_str(),
                    second.c_str());
    };
    e_->add(std::move(rule));
    return *this;
  }

 private:
  Expect* e_;
  Rule::Scope scope_;
  ShotRef a_, b_;
  Rule make_rule(const std::string& subject) const {
    Rule rule;
    rule.scope = scope_; rule.a = a_; rule.b = b_; rule.subject = subject;
    return rule;
  }
};

inline Expect::Film Expect::film() { return Film(this); }
inline Expect::Shot Expect::shot(ShotRef which) { return Shot(this, Rule::Shot, std::move(which)); }
inline Expect::Shot Expect::all() { return Shot(this, Rule::AllShots, ShotRef(0)); }
inline Expect::Cut Expect::cut(ShotRef a) { return Cut(this, Rule::Cut, std::move(a), ShotRef(0)); }
inline Expect::Cut Expect::cut(ShotRef a, ShotRef b) { return Cut(this, Rule::Cut, std::move(a), std::move(b)); }
inline Expect::Cut Expect::cuts() { return Cut(this, Rule::AllCuts, ShotRef(0), ShotRef(0)); }

// ---------------------------------------------------------------------------------------------
// Evaluation
// ---------------------------------------------------------------------------------------------
namespace detail {

// Shot number for a reference, or 0 with the reason in `why`.
inline int resolve(const Run& run, const ShotRef& ref, std::string& why) {
  int n = (int)run.shots.size();
  auto list = [&]() {
    std::vector<std::string> names;
    for (const ShotData& s : run.shots) names.push_back(s.label());
    return join(names, 12);
  };
  if (ref.number > 0 || ref.name.empty()) {
    if (ref.number >= 1 && ref.number <= n) return ref.number;
    why = sf("there is no shot %d: the film has %d (%s)", ref.number, n, list().c_str());
    return 0;
  }
  int found = 0, hits = 0;
  for (const ShotData& s : run.shots)
    if (s.name == ref.name) return s.index;
  for (const ShotData& s : run.shots)
    if (s.name.find(ref.name) != std::string::npos) { found = s.index; ++hits; }
  if (hits == 1) return found;
  why = hits == 0 ? sf("no shot is named like \"%s\" (%s)", ref.name.c_str(), list().c_str())
                  : sf("\"%s\" matches %d shots; use a longer name or the shot number (%s)", ref.name.c_str(), hits, list().c_str());
  return 0;
}

inline bool listed(const Options& opt, int shot) {
  return opt.shots.empty() || std::find(opt.shots.begin(), opt.shots.end(), shot) != opt.shots.end();
}

}  // namespace detail

// Judges every expectation against a loaded folder. Each expectation gives one result per shot it
// applies to, so `all()` gives one line per shot and `cuts()` one per cut.
inline Report evaluate(const Expect& ex, const Run& run, const Options& opt = Options()) {
  using detail::sf;
  Report rep;
  rep.dir = run.dir; rep.film = run.name; rep.mode = run.mode; rep.fps = run.fps;
  rep.width = run.width; rep.height = run.height; rep.frames = run.frames; rep.shots = (int)run.shots.size();
  rep.render_width = run.render_width; rep.render_height = run.render_height;
  rep.errors = run.errors; rep.warnings = run.warnings; rep.program = opt.program;
  if (!run.ok()) return rep;

  auto finish = [&](const Rule& rule, Result r) {
    r.subject = rule.subject;
    if (r.failed() && !rule.extra_hint.empty()) r.hint += (r.hint.empty() ? "" : "; ") + rule.extra_hint;
    if (r.measured_text.empty()) r.measured_text = std::isnan(r.measured) ? "-" : detail::num(r.measured);
    r.id = (int)rep.results.size() + 1;
    rep.results.push_back(std::move(r));
  };
  // True when the shot can be judged; otherwise fills r as a failure or a skip.
  auto usable = [&](const Rule& rule, const ShotData& s, Result& r) {
    if (rule.needs_light && run.mode == "guide") {
      r.status = Status::Skip;
      r.what = "exposure";
      r.note = "guide frames show key colours, not light; check exposure on a preview or final render";
      return false;
    }
    if (!rule.needs_rows || s.measured) return true;
    bool skip = opt.skip_unmeasured || !detail::listed(opt, s.index);
    r.status = skip ? Status::Skip : Status::Fail;
    r.what = "measured";
    r.measured_text = "no data";
    r.note = s.problem;
    if (!skip) r.hint = sf("render the shot again: %s --shot %d", opt.program.c_str(), s.index);
    return false;
  };
  auto one_shot = [&](const Rule& rule, const ShotData& s) {
    Result r;
    r.shot = s.index;
    r.shot_name = s.label();
    Ctx c{&run, &s, nullptr};
    if (usable(rule, s, r)) rule.eval(c, r);
    finish(rule, std::move(r));
  };
  auto one_cut = [&](const Rule& rule, const ShotData& a, const ShotData& b) {
    Result r;
    r.shot = a.index; r.shot_b = b.index;
    r.shot_name = sf("cut %d > %d", a.index, b.index);
    Ctx c{&run, &a, &b};
    if (usable(rule, a, r) && usable(rule, b, r)) rule.eval(c, r);
    finish(rule, std::move(r));
  };
  auto unknown = [&](const Rule& rule, const std::string& why, const std::string& name) {
    Result r;
    r.status = Status::Fail;
    r.shot_name = name;
    r.what = "refers to a shot of the film";
    r.measured_text = "no such shot";
    r.note = why;
    r.hint = "correct the shot number or name in the expectation, or add the shot";
    finish(rule, std::move(r));
  };

  for (const Rule& rule : ex.rules()) {
    if (!rule.eval) continue;
    std::string why;
    switch (rule.scope) {
      case Rule::Film: {
        Result r;
        r.shot_name = "film";
        Ctx c{&run, nullptr, nullptr};
        rule.eval(c, r);
        finish(rule, std::move(r));
        break;
      }
      case Rule::Shot: {
        int n = detail::resolve(run, rule.a, why);
        if (n == 0) unknown(rule, why, rule.a.words());
        else one_shot(rule, run.shots[(size_t)n - 1]);
        break;
      }
      case Rule::AllShots:
        for (const ShotData& s : run.shots) one_shot(rule, s);
        break;
      case Rule::Cut: {
        int a = detail::resolve(run, rule.a, why);
        if (a == 0) { unknown(rule, why, "cut after " + rule.a.words()); break; }
        int b = a + 1;
        if (rule.b.number > 0 || !rule.b.name.empty()) b = detail::resolve(run, rule.b, why);
        else if (b > (int)run.shots.size()) { b = 0; why = sf("shot %d is the last shot, so no cut follows it", a); }
        if (b == 0) { unknown(rule, why, sf("cut after shot %d", a)); break; }
        one_cut(rule, run.shots[(size_t)a - 1], run.shots[(size_t)b - 1]);
        break;
      }
      case Rule::AllCuts:
        for (size_t i = 0; i + 1 < run.shots.size(); ++i) one_cut(rule, run.shots[i], run.shots[i + 1]);
        break;
    }
  }
  return rep;
}

// Reads the folder, then judges.
inline Report evaluate(const Expect& ex, const std::string& dir, const Options& opt = Options()) { return evaluate(ex, load(dir), opt); }

// ---------------------------------------------------------------------------------------------
// Running the checks from a film program
// ---------------------------------------------------------------------------------------------
// The film's own list of expectations. A film fills it before it calls lk::run; the kit reads it
// when the command line has --check.
inline Expect& expect() {
  static Expect list;
  return list;
}

// Judges a folder, prints the table, writes check.json and check.md into it, and returns the exit
// code: 0 when every expectation held, 3 when one failed or the folder could not be read.
inline int run(const Expect& ex, const std::string& dir, const Options& opt = Options()) {
  Report rep = evaluate(ex, dir, opt);
  if (opt.print) rep.print(opt.out ? opt.out : stdout, opt.only_failures);
  if (opt.write_reports && detail::readable(rep.dir + "/timeline.json")) {
    bool wrote = rep.save_json(rep.dir + "/check.json") && rep.save_markdown(rep.dir + "/check.md");
    if (opt.print) {
      FILE* f = opt.out ? opt.out : stdout;
      if (wrote) std::fprintf(f, "check: report written to %s/check.md and check.json\n", rep.dir.c_str());
      else std::fprintf(f, "check: could not write the report into %s\n", rep.dir.c_str());
    }
  }
  return rep.exit_code();
}

// Removes `flag` from the argument list and says whether it was there. The film driver rejects
// options it does not know, so --check has to be taken out before the driver parses the rest.
inline bool take_flag(int& argc, char** argv, const char* flag = "--check") {
  bool found = false;
  int kept = 1;
  for (int i = 1; i < argc; ++i) {
    if (std::string(argv[i]) == flag) found = true;
    else argv[kept++] = argv[i];
  }
  if (found) {
    argc = kept;
    argv[kept] = nullptr;
  }
  return found;
}

// Checks what a run of `film` with driver options `o` just wrote. lk::run in kit.h calls it after
// film.run(o) has returned 0. FilmT is lk::Film and OptionsT is lk::Options; they are template
// parameters only so that this header does not have to include the film driver.
template <class FilmT, class OptionsT>
inline int after_run(const FilmT& film, const OptionsT& o, const Expect& ex = expect(), Options opt = Options()) {
  if (o.list || o.help || o.still >= 0 || o.stills > 0) return 0;  // these write no measurements
  for (int s : o.shots) opt.shots.push_back(s + 1);
  if (o.frame_lo >= 0) opt.skip_unmeasured = true;  // a frame range leaves shots partly measured
  return run(ex, film.out_dir(o), opt);
}

// A film's whole main() without kit.h: parses the command line, renders, and checks when --check
// was given. lk::run in kit.h does the same and is the usual way; this is for a program that
// includes only the driver and this header, and it leaves film.render and the rest as they are:
//   return lk::check::run_film(film, lk::Options(), argc, argv);
template <class FilmT, class OptionsT>
inline int run_film(FilmT& film, OptionsT o, int argc, char** argv, const Expect& ex = expect(), Options opt = Options()) {
  bool wanted = take_flag(argc, argv, "--check");
  if (!film.parse(argc, argv, o)) return 2;
  if (o.help) {
    FilmT::usage(argv[0]);
    std::printf("  --check                      after rendering, judge the film's expectations and write check.md and check.json\n");
    return 0;
  }
  if (argc > 0 && argv[0] && opt.program == "./film") opt.program = argv[0];
  int rc = film.run(o);
  if (rc != 0 || !wanted) return rc;
  return after_run(film, o, ex, opt);
}

}  // namespace check
}  // namespace lk
