// The half converter, raw-pass reader, and driver use the same public paths as a film.
#include "kit/check.h"
#include "kit/film.h"

#include <filesystem>
#include <stdexcept>
#include <unistd.h>

namespace fs = std::filesystem;

namespace {
int checks = 0;
void expect(bool ok, const std::string& what) {
  if (!ok) throw std::runtime_error(what);
  ++checks;
}

std::string read(const std::string& path) {
  std::string bytes;
  expect(lk::Json::read_text(path, bytes), "read " + path);
  return bytes;
}

void write(const std::string& path, const std::string& bytes) {
  expect(lk::io::write_file(path, (const uint8_t*)bytes.data(), bytes.size()), "write " + path);
}

std::vector<lk::Json> rows(const std::string& path) {
  std::vector<lk::Json> result;
  expect(lk::Json::load_lines(path, result), "load rows from " + path);
  return result;
}

void halves(const std::string& dir) {
  using lk::float_to_half;
  using lk::half_to_float;
  const float tiny = std::ldexp(1.0f, -25);
  const float large = std::numeric_limits<float>::max();
  expect(half_to_float(float_to_half(-1.9999f)) == -2, "negative exponent carry");
  expect(half_to_float(float_to_half(7.9999f)) == 8, "positive exponent carry");
  expect(float_to_half(0.0f) == 0 && float_to_half(-0.0f) == 0x8000, "signed zero");
  expect(float_to_half(tiny) == 0 && float_to_half(-tiny) == 0x8000, "ties to signed zero");
  expect(float_to_half(std::nextafter(tiny, 1.0f)) == 1, "just above underflow midpoint");
  expect(float_to_half(3 * tiny) == 2 && float_to_half(5 * tiny) == 2, "subnormal ties");
  expect(float_to_half(large) == 0x7bff && float_to_half(-65520.f) == 0xfbff,
         "finite overflow saturates in the cache");
  expect(lk::io::to_half(65520.f) == 0x7c00, "plain IEEE half still overflows to infinity");
  expect(float_to_half(lk::INF) == 0x7c00 && float_to_half(-lk::INF) == 0xfc00,
         "true infinities survive");
  expect(std::isnan(half_to_float(float_to_half(std::nanf("")))), "NaN stays NaN");

  // Build the exact value directly from the binary16 definition, independent of io.h.
  auto exact = [](int bits) {
    const int e = bits >> 10, m = bits & 1023;
    return e == 0 ? std::ldexp((float)m, -24) : std::ldexp((float)(1024 + m), e - 25);
  };
  for (int i = 0; i <= 0x7bff; ++i) {
    const float a = exact(i);
    for (int sign : {0, 0x8000}) {
      const float v = sign ? -a : a;
      expect(half_to_float(i | sign) == v && float_to_half(v) == (i | sign),
             "finite half round trip");
      if (i == 0x7bff) continue;
      const float mid = (a + exact(i + 1)) * 0.5f;
      const float tie = sign ? -mid : mid;
      expect(float_to_half(tie) == ((i + (i & 1)) | sign), "tie rounds to even");
      expect(float_to_half(std::nextafter(tie, 0.0f)) == (i | sign), "below midpoint");
      expect(float_to_half(std::nextafter(tie, sign ? -lk::INF : lk::INF)) ==
                 ((i + 1) | sign), "above midpoint");
    }
  }
  const std::string path = dir + "/linear.lkf";
  lk::Image in(2, 1, 3), out;
  in.d = {-1.9999f, 7.9999f, 5 * tiny, -large, -0.0f, lk::INF};
  expect(lk::write_lkf(path, in) && lk::read_lkf(path, out), "raw pass round trip");
  expect(out.d == std::vector<float>({-2, 8, 4 * tiny, -65504, 0, lk::INF}) &&
             std::signbit(out.d[4]), "raw pass preserves rounded values");
  const std::string original = read(path);
  in.d.pop_back();
  expect(!lk::write_lkf(path, in) && read(path) == original, "reject inconsistent pixel count");
  for (int bad : {-1, 0, INT_MAX}) {
    std::string data = original;
    std::memcpy(data.data() + 4, &bad, 4);
    write(path, data);
    expect(!lk::read_lkf(path, out) && out.w == 2 && out.d[0] == -2, "invalid header");
  }
  write(path, original.substr(0, original.size() - 1));
  expect(!lk::read_lkf(path, out), "short pass");
  write(path, original + "!");
  expect(!lk::read_lkf(path, out), "unexpected trailing data");
  std::puts("ok  all 63,488 finite half encodings, both signs of every midpoint, raw I/O");
}

struct Demo {
  lk::Film film{"cache", 32, 16, 24};
  int renders = 0, grades = 0;
  float brightness = 1;
  Demo() {
    film.preview_q.scale = 1;
    film.build = [](lk::Scene& scene) {
      scene.add("ball", lk::shape::sphere(1), lk::Material::diffuse(lk::Vec3(0.5f)));
    };
    film.shot("01-first", 2.0 / 24, {});
    film.shot("02-second", 2.0 / 24, {});
    film.render = [this](const lk::RenderJob& job, lk::Frame& frame) {
      ++renders;
      frame.color.fill(0.125f * (1 + job.frame));
      frame.depth.fill(2.0f + job.frame);
      frame.id.fill(1);
    };
    film.grade = [this](const lk::PostCtx&, const lk::Frame& f, lk::Image& display) {
      ++grades;
      display = f.color;
      for (float& v : display.d) v *= brightness;
    };
  }
  int run(lk::Options o) {
    renders = grades = 0;
    return film.run(o);
  }
};

int command(lk::Film& film, std::vector<std::string> args) {
  std::vector<char*> argv;
  for (auto& arg : args) argv.push_back(arg.data());
  argv.push_back(nullptr);
  return film.run((int)args.size(), argv.data());
}

void selections(const std::string& dir) {
  Demo d;
  const std::string out = dir + "/invalid";
  auto invalid = [&](std::vector<std::string> options) {
    std::vector<std::string> args = {"demo", "--out", out};
    args.insert(args.end(), options.begin(), options.end());
    expect(command(d.film, args) == 2, "reject " + options.front() + " " + options.back());
  };
  for (const char* frames : {"", "2:2", "3-0", "4", "1-4", "-1", "-1:2", "0:5", "1junk",
                             "2147483647", "0-2147483647", "18446744073709551616"})
    invalid({"--frames", frames});
  for (const char* shot : {"", "0", "3-4", "1-3", "2-1", "1,", ",2", "1,,2", "1-2147483647"})
    invalid({"--shot", shot});
  invalid({"--shot"});
  invalid({"--frame", "4"});
  invalid({"--frame", "-1"});
  invalid({"--frame", "oops"});
  invalid({"--seed", "4294967296"});
  invalid({"--stills", "0"});
  invalid({"--shot", "2", "--frames", "0:2"});
  invalid({"--shot", "1", "--frame", "3"});
  lk::Options o;
  o.out = out;
  o.shots = {-1};
  expect(d.run(o) == 2 && !fs::exists(out), "bad selections produce no files");
  expect(command(d.film, {"demo", "--out", dir, "--quiet", "--shot", "02-second",
                          "--frame", "3", "--seed", "0"}) == 0 && d.film.seed == 0,
         "named shot, final valid still, explicit seed zero");
  std::puts("ok  invalid frame and shot selections rejected before output");
}

void driver(const std::string& root) {
  Demo d;
  lk::Options o;
  o.out = root + "/driver";
  o.mode = lk::Mode::Final;
  o.quiet = true;
  const std::string dir = d.film.out_dir(o);
  const std::string metrics = dir + "/metrics-shot-01.jsonl";
  const std::string clip = d.film.shot_file(o, 0);
  const std::string master = d.film.film_file(o);
  const std::string first = dir + "/cache/shot-01/f000000.lkf";
  const std::string last = dir + "/cache/shot-02/f000003.lkf";

  expect(d.run(o) == 0 && d.renders == 4 && d.grades == 4, "render fresh film");
  expect(lk::file_size(master) > 0, "joined film");
  auto before = rows(metrics);
  expect(before.size() == 2 && before[0]["objects"]["ball"]["area"].number() == 1,
         "measured geometry");
  const std::string raw = read(first);
  lk::Image linear;
  expect(lk::read_lkf(first, linear) && linear.d.front() == 0.125f, "read driver cache");
  o.resume = true;
  expect(d.run(o) == 0 && !d.renders && !d.grades, "skip verified clips");
  o.resume = false;
  o.regrade = true;
  d.brightness = 1.5f;
  expect(d.run(o) == 0 && d.grades == 4 && !d.renders, "regrade without rendering");
  auto after = rows(metrics);
  expect(after.size() == 2 && after[0]["luma_mean"].number() > before[0]["luma_mean"].number(),
         "recompute exposure");
  for (size_t i = 0; i < after.size(); ++i)
    for (const char* k : {"objects", "depth_min", "cam", "story", "render_s"})
      expect(before[i][k].dump() == after[i][k].dump(), std::string("keep ") + k);
  lk::check::Expect ex;
  ex.all().object("ball").visible();
  auto report = lk::check::evaluate(ex, dir);
  expect(report.passed() == 2 && report.ok(), "real check reads both regraded shots");
  expect(raw == read(first), "raw passes are immutable on regrade");

  const std::string trusted = read(metrics), video = read(clip);
  const std::string timeline = read(dir + "/timeline.json");
  d.brightness = 0.25f;
  const std::string original = read(last);
  std::string corrupt = original;
  // Keep the payload length correct while changing its shape.
  std::swap_ranges(corrupt.begin() + 4, corrupt.begin() + 8, corrupt.begin() + 8);
  write(last, corrupt);
  expect(!lk::read_lkf(last, linear), "detect changed dimensions at the same byte count");
  write(last, raw);
  expect(d.run(o) != 0 && !d.renders && read(metrics) == trusted,
         "a valid cache from the wrong shot cannot substitute for the last frame");
  write(last, read(dir + "/cache/shot-02/f000002.lkf"));
  expect(d.run(o) != 0 && !d.renders && read(metrics) == trusted,
         "a valid cache from the wrong frame of this shot cannot be used either");
  corrupt = original;
  corrupt[16] ^= 1;
  write(last, corrupt);
  expect(!lk::read_lkf(last, linear), "detect same-length cache corruption");
  expect(d.run(o) != 0 && !d.renders, "reject corrupt final frame without rendering");
  expect(read(metrics) == trusted && read(clip) == video &&
             read(dir + "/timeline.json") == timeline,
         "a failed regrade leaves earlier shots and timeline intact");
  bool leftover = false;
  for (const auto& file : fs::recursive_directory_iterator(dir))
    leftover |= file.path().filename().string().find(".part") != std::string::npos;
  expect(!leftover, "clean staging");
  write(last, original);
  o.width = 64; o.height = 32;
  expect(d.run(o) != 0 && !d.renders && read(metrics) == trusted &&
             read(dir + "/timeline.json") == timeline, "wrong size cannot relabel old results");
  o.width = 32; o.height = 16;
  o.still = 0;
  expect(d.run(o) == 0 && !d.renders && d.grades == 1, "regrade a still from a raw pass");
  o.still = -1;
  o.regrade = false;
  o.resume = true;
  d.brightness = 1.5f;
  write(metrics, "truncated");
  expect(d.run(o) == 0 && d.grades == 2 && d.renders == 0 && read(metrics) == trusted,
         "resume restores source metrics without relying on the old JSONL");
  write(clip, std::string(video.size(), 'x'));
  expect(d.run(o) == 0 && d.grades == 2 && !d.renders, "reject damaged clip, reuse good frames");
  write(last, corrupt);
  d.film.grade_revision = "new grade";
  expect(d.run(o) == 0 && d.grades == 4 && d.renders == 1, "repair exactly one corrupt frame");
  o.crf = 22;
  expect(d.run(o) == 0 && d.grades == 4 && !d.renders, "encode changes keep linear passes");
  o.seed = 77;
  expect(d.run(o) == 0 && d.renders == 4, "seed invalidates clips and passes");
  o.width = 64; o.height = 32;
  expect(d.run(o) == 0 && d.renders == 4, "size invalidates old clips and passes");
  expect(lk::read_lkf(first, linear) && linear.w == 64 && linear.h == 32, "new render size");
  o.scale = 0.5f;
  expect(d.run(o) == 0 && d.renders == 4, "scale invalidates clips and passes");
  o.spp = 8;
  expect(d.run(o) == 0 && d.renders == 4, "spp invalidates clips and passes");
  d.film.shots[0].story(3);
  expect(d.run(o) == 0 && d.renders == 4, "story time includes carry into the second shot");
  d.film.scene_revision = "new scene";
  expect(d.run(o) == 0 && d.renders == 4, "explicit revision invalidates changed scene assets");
  fs::remove(master);
  o.shots = {0};
  o.seed = 12;
  expect(d.run(o) == 0 && d.renders == 2 && !fs::exists(master),
         "do not join with stale unselected clip");
  o.shots = {1};
  expect(d.run(o) == 0 && d.renders == 2 && fs::exists(master),
         "join once both shots match");
  std::puts("ok  resume, cache integrity, regrade, geometry, and assembly");
}

void raw_passes(const std::string& root) {
  Demo d;
  lk::Options o;
  o.out = root + "/raw";
  o.quiet = true;
  o.shots = {0};
  o.mode = lk::Mode::Preview;
  o.keep_cache = true;
  expect(d.run(o) == 0 && d.renders == 2, "preview --keep-cache");
  const std::string preview = d.film.out_dir(o);
  const std::string preview_frame = preview + "/cache/shot-01/f000000.lkf";
  const std::string saved = read(preview_frame);
  o.mode = lk::Mode::Final;
  o.regrade = true;
  const std::string dir = d.film.out_dir(o);
  const std::string cache = dir + "/cache/shot-01";
  const std::string frame = cache + "/f000000.lkf";
  expect(d.run(o) != 0 && !d.renders, "final never falls back to preview");
  fs::create_directories(cache);
  write(frame, saved);
  expect(d.run(o) != 0 && !d.grades, "a renamed preview pass fails final provenance");
  for (int i = 0; i < 2; ++i) {
    lk::Image img(32, 16, 3, 0.5f);
    expect(lk::write_lkf(cache + lk::strf("/f%06d.lkf", i), img), "write untagged raw pass");
  }
  expect(d.run(o) == 0 && d.grades == 2 && !d.renders, "explicit regrade from raw LKF1");
  expect(read(preview_frame) == saved, "final leaves preview alone");
  fs::remove(d.film.shot_file(o, 0));
  o.regrade = false; o.resume = true;
  expect(d.run(o) == 0 && d.renders == 2, "resume does not silently trust untagged raw passes");
  const std::string m = dir + "/metrics-shot-01.jsonl";
  auto old = rows(m);
  expect(lk::write_lkf(frame, lk::Image(32, 16, 3, 0.25f)), "replace one raw pass");
  o.regrade = true;
  expect(d.run(o) == 0 && !d.renders && rows(m)[0]["objects"].dump() == old[0]["objects"].dump(),
         "legacy pass retains trusted object data");
  expect(lk::write_lkf(frame, lk::Image(32, 16, 1)), "write monochrome image");
  expect(d.run(o) != 0 && !d.grades, "reject non-RGB regrade");
  std::puts("ok  mode separation and explicit untagged raw passes");
}

void ranges(const std::string& root) {
  Demo d;
  const std::string dir = root + "/ranges";
  expect(command(d.film, {"demo", "--out", dir, "--quiet", "--frames", "1-2"}) == 0 &&
             d.renders == 2, "inclusive range across a cut");
  expect(rows(dir + "/preview/metrics-shot-01.jsonl")[0]["frame"].number() == 1 &&
             rows(dir + "/preview/metrics-shot-02.jsonl")[0]["frame"].number() == 2,
         "film frame indices in both shots");
  expect(command(d.film, {"demo", "--out", dir, "--quiet", "--shot", "1-2",
                          "--frames", "3:4"}) == 0 && d.renders == 3,
         "exclusive end equal to film length");
  std::puts("ok  inclusive and half-open frame selection");
}
}  // namespace

int main() {
  lk::set_threads(1);
  const std::string build = fs::is_directory("films/kit") ? "films/build" : "build";
  fs::create_directories(build);
  std::string root = build + "/film-cache-XXXXXX";
  if (!mkdtemp(root.data())) return 1;
  try {
    halves(root);
    selections(root);
    if (lk::have_ffmpeg()) {
      driver(root);
      raw_passes(root);
      ranges(root);
    } else {
      std::puts("SKIP  video cache integration requires FFmpeg");
    }
    fs::remove_all(root);
  } catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL  %s (kept %s)\n", error.what(), root.c_str());
    return 1;
  }
  std::printf("film cache: %d checks passed\n", checks);
}
