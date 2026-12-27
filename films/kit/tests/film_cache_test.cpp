// The half converter, raw-pass reader, and driver use the same public paths as a film.
#include "kit/audio.h"
#include "kit/check.h"
#include "kit/film.h"

#include <filesystem>
#include <stdexcept>
#include <sys/wait.h>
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

lk::Json delivery(const std::string& dir) {
  lk::Json timeline;
  expect(lk::Json::load(dir + "/timeline.json", timeline), "read delivery timeline");
  expect(timeline["delivery"]["complete"].is_bool(), "explicit delivery state");
  return timeline["delivery"];
}

std::map<std::string, std::string> snapshot(const std::string& dir) {
  std::map<std::string, std::string> files;
  for (const auto& entry : fs::recursive_directory_iterator(dir)) {
    if (entry.is_regular_file()) files[entry.path().string()] = read(entry.path().string());
  }
  return files;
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
  const auto old_master = read(master), old_shot = read(clip);
  d.brightness = 0.5f;
  o.shots = {0};
  o.seed = 12;
  expect(d.run(o) == 0 && d.renders == 2 && read(clip) != old_shot &&
             read(master) == old_master && !delivery(dir)["complete"].boolean(),
         "retain the last master but withdraw it after an incompatible shot change");
  o.shots = {1};
  expect(d.run(o) == 0 && d.renders == 2 && read(master) != old_master,
         "join one live and one staged clip once both match");
  auto joined = delivery(dir);
  expect(joined["complete"].boolean() && joined["shots"].size() == 2 &&
             joined["video"].string() == lk::film_detail::fingerprint(master) &&
             joined["shots"][0]["video"].string() == lk::film_detail::fingerprint(clip) &&
             joined["shots"][0]["metrics"].string() == lk::film_detail::fingerprint(metrics),
         "bind the new delivery to the master, clips and measurements");
  std::puts("ok  resume, cache integrity, regrade, geometry, and assembly");
}

// A film made by another kit keeps its files, and none of them counts as current. The older kit
// is stood in for by its revision number; everything else about the two films is the same.
void builds(const std::string& root) {
  Demo d;
  lk::Options o;
  o.out = root + "/builds";
  o.mode = lk::Mode::Final;
  o.quiet = true;
  const std::string dir = d.film.out_dir(o);
  const std::string master = d.film.film_file(o);
  d.film.kit = lk::kit_revision - 1;
  expect(d.run(o) == 0 && d.renders == 4 && delivery(dir)["complete"].boolean(),
         "a complete film from the older kit");
  const std::string old_master = read(master), old_timeline = read(dir + "/timeline.json");
  d.film.kit = lk::kit_revision;
  o.regrade = true;
  expect(d.run(o) != 0 && !d.renders && read(master) == old_master &&
             read(dir + "/timeline.json") == old_timeline,
         "passes saved by the older kit cannot be graded as the current film");
  o.regrade = false;
  o.resume = true;
  o.shots = {0};
  expect(d.run(o) == 0 && d.renders == 2 && read(master) == old_master &&
             !delivery(dir)["complete"].boolean(),
         "one shot rendered again beside a shot from the older kit is not a complete film");
  o.shots.clear();
  expect(d.run(o) == 0 && d.renders == 2 && delivery(dir)["complete"].boolean(),
         "resume renders what the older kit left, and only that");
  expect(d.run(o) == 0 && !d.renders, "and then has nothing left to do");

  // A film that reads the environment makes what it read part of what its files are.
  setenv("LKDEMO_DUST", "3", 1);
  setenv("LKDEMO_AIR", "1", 1);
  setenv("LKDEMO_EV", "0.5", 1);
  setenv("LKOTHER_X", "9", 1);
  Demo e;
  e.film.scene_revision = "7";
  e.film.grade_revision = "2";
  e.film.revise_from_env("LKDEMO_", {"LKDEMO_EV"});
  expect(e.film.scene_revision == "7 LKDEMO_AIR=1 LKDEMO_DUST=3" && e.film.grade_revision == "2 LKDEMO_EV=0.5",
         "set variables join the revisions in name order: " + e.film.scene_revision + " | " + e.film.grade_revision);
  for (const char* v : {"LKDEMO_DUST", "LKDEMO_AIR", "LKDEMO_EV", "LKOTHER_X"}) unsetenv(v);
  Demo plain;
  plain.film.scene_revision = "7";
  plain.film.revise_from_env("LKDEMO_", {"LKDEMO_EV"});
  expect(plain.film.scene_revision == "7" && plain.film.grade_revision.empty(), "and nothing is added when none is set");
  std::puts("ok  files from another kit revision are never taken for current");
}

void failed_install(const std::string& root) {
  auto dir = root + "/rollback";
  fs::create_directory(dir);
  write(dir + "/first", "previous first");
  write(dir + "/last", "previous last");
  const auto before = snapshot(dir);
  {
    lk::film_detail::Publication batch;
    write(batch.stage(dir + "/first"), "replacement");
    write(batch.stage(dir + "/new"), "added");
    const std::string last = batch.stage(dir + "/last");
    write(last, "last replacement");
    expect(batch.prepare(), "all destinations initially writable");
    // Lose the last staged input after preflight, forcing a real rename error
    // after one replacement and one addition have already succeeded.
    fs::rename(last, root + "/held-input");
    expect(!batch.install(), "fail the final rename");
  }
  expect(snapshot(dir) == before, "restore only the files changed by this installation");
  {
    lk::film_detail::Publication batch;
    write(batch.stage(dir + "/first"), "shot");
    write(batch.stage(dir + "/first"), "master");
    expect(!batch.commit(), "do not overwrite one output with another at the same path");
  }
  expect(snapshot(dir) == before, "duplicate destinations preserve previous data");
  std::puts("ok  late rename rolls back replacements and additions");
}

void late_failures(const std::string& root) {
  Demo d;
  d.film.name = "Café";
  lk::Options o;
  o.out = root + "/late";
  o.mode = lk::Mode::Final;
  o.quiet = true;
  const std::string dir = d.film.out_dir(o);
  const std::string master = d.film.film_file(o), wav = dir + "/Caf--.wav";
  expect(master == dir + "/Caf---final.mp4", "replace each UTF-8 byte in a delivery name");
  const std::string secret = fs::absolute(root).string() + "/private-passlog";
  d.film.encode.extra = "-passlogfile " + lk::sh(secret);
  d.film.scene_revision = secret + "/scene";
  d.film.grade_revision = secret + "/grade";
  d.film.score = [](const std::string& path) {
    return lk::audio::write_wav(path, lk::audio::Buffer(8000));
  };
  expect(d.run(o) == 0 && delivery(dir)["audio"].boolean(), "publish a scored film");
  expect(delivery(dir)["wav"].string() == lk::film_detail::fingerprint(wav),
         "bind the delivery to the published WAV");
  expect(lk::run_cmd("ffmpeg -v error -nostdin -i " + lk::sh(master) +
                     " -map 0:a:0 -f null -") == 0, "the master contains decodable audio");
  for (const auto& path : {d.film.shot_file(o, 0) + ".json", d.film.shot_file(o, 1) + ".json",
                           dir + "/timeline.json"}) {
    const auto text = read(path);
    expect(text.find(secret) == std::string::npos && text.find("passlogfile") == std::string::npos,
           "no paths or encoder options in delivery metadata");
  }
  o.resume = true;
  expect(d.run(o) == 0 && !d.renders && !d.grades, "resume with identical private options");
  d.film.encode.extra = "-passlogfile " + lk::sh(secret + "-two");
  expect(d.run(o) == 0 && !d.renders && d.grades == 4, "private options still affect reuse");
  o.resume = false;
  o.regrade = true;
  o.stills = 1;
  expect(d.run(o) == 0 && d.grades == 2, "make reference stills");
  const auto good = snapshot(dir);
  const auto last = dir + "/cache/shot-02/f000003.lkf";
  fs::rename(last, root + "/held.lkf");
  const auto missing = snapshot(dir);
  d.brightness = 0.25f;
  expect(d.run(o) == 1 && d.grades == 1 && snapshot(dir) == missing,
         "a missing second still pass preserves both previous PNGs");
  fs::rename(root + "/held.lkf", last);
  expect(d.run(o) == 0 && read(dir + "/stills/shot-01-f00001.png") !=
             good.at(dir + "/stills/shot-01-f00001.png"), "the new look changes the first PNG");
  o.stills = 0;
  const auto before = snapshot(dir);

  // Let both real encoders finish, then fail only the concat command.
  const std::string shim = root + "/shim", exe = shim + "/ffmpeg";
  fs::create_directory(shim);
  write(exe, "#!/bin/sh\ncase \" $* \" in\n"
             "  *' -f concat '*) echo concat > \"$0.hit\"; exit 42;;\n"
             "esac\nPATH=${PATH#*:}\nexec ffmpeg \"$@\"\n");
  const std::string path = std::getenv("PATH");
  expect(chmod(exe.c_str(), 0700) == 0 && setenv("PATH", (shim + ":" + path).c_str(), 1) == 0,
         "install local concat failure");
  int rc = d.run(o);
  expect(setenv("PATH", path.c_str(), 1) == 0, "restore executable search path");
  expect(rc == 1 && d.grades == 4 && fs::exists(exe + ".hit") && snapshot(dir) == before,
         "late concat failure preserves the entire previous delivery");

  auto rejects = [&](auto score, const std::string& why) {
    d.film.score = score;
    expect(d.run(o) == 3 && d.grades == 4 && snapshot(dir) == before,
           why + " preserves the old audiovisual master, WAV and shot data");
  };
  rejects([](const std::string& path) {
    write(path, "partial score");
    return false;
  }, "a failed score");
  rejects([](const std::string&) { return true; }, "a missing WAV");
  rejects([](const std::string& path) {
    write(path, "invalid WAV");
    return true;
  }, "a failed mux");
  rejects([](const std::string& path) {
    return lk::audio::write_wav(path, lk::audio::Buffer(0));
  }, "a WAV header with no samples");

  // The last destination cannot be replaced. Even a populated directory must survive.
  const auto timeline = dir + "/timeline.json";
  fs::rename(timeline, root + "/previous.json");
  fs::create_directory(timeline);
  write(timeline + "/keep", "unrelated data");
  const auto blocked = snapshot(dir);
  o.no_audio = true;
  expect(d.run(o) == 1 && d.grades == 4 && snapshot(dir) == blocked,
         "failed final destination leaves all predecessors and unrelated data untouched");
  fs::rename(timeline, root + "/obstacle");
  fs::rename(root + "/previous.json", timeline);
  expect(d.run(o) == 0 && !delivery(dir)["audio"].boolean() && read(wav) == before.at(wav) &&
             read(master) != before.at(master), "explicit silent output keeps the old WAV");
  expect(delivery(dir)["wav"].is_null(), "the old WAV does not belong to the silent delivery");
  std::puts("ok  late failures, stills, audio, privacy and publication preflight");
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

void resume_handoff(const std::string& root, const std::string& program) {
  // Build both real generations once. The publisher can then swap them under
  // OutputLock at a precise point without relying on encoder timing.
  Demo d;
  lk::Options o;
  o.mode = lk::Mode::Final;
  o.quiet = true;
  o.out = root + "/seed1";
  expect(d.run(o) == 0, "make the original clips for resume");
  const auto original = d.film.out_dir(o);
  o.seed = 2;
  o.out = root + "/seed2";
  d.brightness = 0.5f;
  d.film.score = [](const std::string& wav) {
    return lk::audio::write_wav(wav, lk::audio::Buffer(8000));
  };
  expect(d.run(o) == 0, "make the newer scored delivery");
  const auto newer = d.film.out_dir(o);
  const auto winner = snapshot(newer);

  struct Selection { const char* option; const char* value; bool mixed; };
  for (auto test : {Selection{"--shot", "1", false}, {"--shot", "2", false},
                    {"--frames", "0-2", true}, {"--frames", "1-3", true},
                    {"--frames", "0-1", false}, {"--frames", "0", false}}) {
    const std::string label = std::string(test.option) + " " + test.value;
    const std::string out = root + "/" + label, dir = out + "/final";
    fs::create_directory(out);
    fs::copy(original, dir, fs::copy_options::recursive);
    if (label == "--frames 0") {
      Demo partial;
      expect(command(partial.film, {"demo", "--out", out, "--mode", "final", "--quiet",
                                    "--frames", "0"}) == 0, "make a resumable partial clip");
    }
    auto expected = snapshot(dir);
    pid_t worker;
    bool ready = false, published = false;
    {
      lk::film_detail::OutputLock lock(dir);
      expect(lock.ok(), "acquire publisher lock");
      lk::film_detail::Publication batch;
      for (const auto& [path, bytes] : winner) {
        const auto suffix = path.substr(newer.size());
        const auto target = dir + suffix;
        expected[target] = bytes;
        // The publisher already checkpointed its linear frames before taking the lock.
        if (suffix.find("/cache/") == 0) write(target, bytes);
        else write(batch.stage(target), bytes);
      }
      worker = fork();
      if (worker == 0) {
        execlp(program.c_str(), program.c_str(), "--resume-worker", out.c_str(), test.option,
               test.value, (char*)nullptr);
        _exit(127);
      }
      expect(worker > 0, "start resume worker");
      lk::Timer timer;
      std::string log;
      while (timer.seconds() < 15) {
        if (lk::Json::read_text(out + "/worker.log", log) &&
            log.find("verified, skipping") != std::string::npos &&
            (!test.mixed || log.find(" done:") != std::string::npos)) {
          ready = true;
          break;
        }
        usleep(10000);
      }
      published = batch.commit();
    }
    int status;
    pid_t finished;
    do { finished = waitpid(worker, &status, 0); } while (finished < 0 && errno == EINTR);
    expect(ready && published, label + " reached the handoff with a verified skip");
    expect(finished == worker && WIFEXITED(status) && WEXITSTATUS(status) == 1,
           label + " rejects the stale resume");
    expect(delivery(dir)["complete"].boolean() && snapshot(dir) == expected,
           label + " preserves the newer master, WAV, clips, metrics, stamps and caches");
  }
  // If the skipped first clip still matches, repairs to the second must commit.
  const auto pass = newer + "/cache/shot-02/f000003.lkf";
  write(d.film.shot_file(o, 1), "damaged clip");
  write(pass, "damaged frame");
  o.resume = true;
  lk::Image repaired;
  expect(d.run(o) == 0 && d.grades == 2 && d.renders == 1 && lk::read_lkf(pass, repaired) &&
             repaired.d.front() == 0.5f && delivery(newer)["complete"].boolean(),
         "a valid mixed resume publishes the repaired frame and joined film");
  // Only the first shot changes. A stale request that skips shot two must
  // leave the new timeline, including the lens, intact even if it starts later.
  d.film.shots[0].lens(50);
  expect(d.run(o) == 0 && d.renders == 2 && delivery(newer)["complete"].boolean(),
         "publish one new lens with the second shot unchanged");
  const auto revised = snapshot(newer);
  Demo stale;
  expect(command(stale.film, {"demo", "--out", o.out, "--mode", "final", "--quiet",
                              "--resume", "--seed", "2", "--shot", "2"}) == 0 &&
             !stale.renders && !stale.grades && snapshot(newer) == revised,
         "an unchanged skip cannot withdraw a complete generation");
  expect(fs::remove(d.film.film_file(o)) && d.run(o) == 0 && !d.renders && !d.grades &&
             fs::exists(d.film.film_file(o)) && delivery(newer)["complete"].boolean(),
         "compatible no-work resume can still rebuild a missing master");
  std::puts("ok  stale shot and frame-range resumes cannot withdraw a newer delivery");
}

int range_worker(const std::string& dir, const std::string& frame) {
  Demo d;
  // Both processes must finish measuring before either can publish. A read of the
  // old JSONL before rendering therefore sees exactly the same thing in both.
  const auto peer = dir + (frame == "0" ? "/ready-1" : "/ready-0");
  d.film.on_frame = [&](const lk::FrameCtx&, const lk::Frame&, const lk::Image&) {
    write(dir + "/ready-" + frame, "ready");
    for (int i = 0; i < 1500 && !fs::exists(peer); ++i) usleep(10000);
    expect(fs::exists(peer), "timed out waiting for the other range worker");
  };
  return command(d.film, {"demo", "--out", dir, "--quiet", "--frames", frame});
}

void concurrent_ranges(const std::string& root, const std::string& program) {
  const auto dir = root + "/workers", preview = dir + "/preview";
  fs::create_directory(dir);
  // macOS can serialize system() calls in one process. Start two independent
  // executables before waiting for either, as a real frame farm would.
  auto launch = [&](const char* frame) {
    pid_t pid = fork();
    if (pid == 0) {
      execlp(program.c_str(), program.c_str(), "--range-worker", dir.c_str(), frame,
             (char*)nullptr);
      _exit(127);
    }
    return pid;
  };
  auto succeeded = [](pid_t pid) {
    int status;
    if (pid < 0) return false;
    while (waitpid(pid, &status, 0) < 0)
      if (errno != EINTR) return false;
    return WIFEXITED(status) && WEXITSTATUS(status) == 0;
  };
  pid_t a = launch("0"), b = launch("1");
  bool first = succeeded(a), second = succeeded(b);
  expect(first && second, "two concurrent range workers both succeeded");
  auto log = rows(preview + "/metrics-shot-01.jsonl");
  expect(log.size() == 2, "both concurrent measurements survived");
  if (log[0]["frame"].integer() == 1) std::swap(log[0], log[1]);
  for (int i = 0; i < 2; ++i) {
    auto path = preview + lk::strf("/shot-01-f%05d-%05d.mp4", i, i);
    expect(lk::file_size(path) > 0 && lk::file_size(path + ".json") > 0 &&
               log[i]["frame"].integer(-1) == i && log[i]["local"].integer(-1) == i,
           "each worker kept its own clip, stamp and measurement");
  }
  expect(!delivery(preview)["complete"].boolean(), "ranges cannot claim a joined film");
  Demo d;
  auto resume = [&](const std::string& frame) {
    return command(d.film, {"demo", "--out", dir, "--quiet", "--resume", "--frames", frame});
  };
  expect(resume("0") == 0 && resume("1") == 0 && !d.renders && !d.grades,
         "both stamps still match after disjoint appends");
  const std::string metrics = preview + "/metrics-shot-01.jsonl";
  auto changed = log[0];
  changed.set("luma_mean", 0.99);
  write(metrics, read(metrics) + changed.dump() + "\n");
  expect(resume("1") == 0 && !d.renders && resume("0") == 0 && d.renders == 1,
         "changing a frame invalidates only its own range");
  expect(rows(metrics).back()["luma_mean"].number() == log[0]["luma_mean"].number(),
         "a repaired range supersedes its stale measurement");
  std::puts("ok  concurrent range workers retain both clips and both measurements");
}
}  // namespace

int main(int argc, char** argv) {
  lk::set_threads(1);
  if (argc == 5 && std::string(argv[1]) == "--resume-worker") {
    alarm(30);  // Bound a lock wait even if the handoff fails.
    if (!std::freopen((std::string(argv[2]) + "/worker.log").c_str(), "w", stdout)) return 2;
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    Demo d;
    return command(d.film, {"demo", "--out", argv[2], "--mode", "final", "--seed", "1",
                            "--resume", argv[3], argv[4]});
  }
  if (argc == 4 && std::string(argv[1]) == "--range-worker") {
    try {
      return range_worker(argv[2], argv[3]);
    } catch (const std::exception& error) {
      std::fprintf(stderr, "range worker: %s\n", error.what());
      return 1;
    }
  }
  const std::string build = fs::is_directory("films/kit") ? "films/build" : "build";
  fs::create_directories(build);
  std::string root = build + "/film-cache-XXXXXX";
  if (!mkdtemp(root.data())) return 1;
  try {
    halves(root);
    selections(root);
    failed_install(root);
    if (lk::have_ffmpeg()) {
      resume_handoff(root, argv[0]);
      driver(root);
      builds(root);
      late_failures(root);
      raw_passes(root);
      ranges(root);
      concurrent_ranges(root, argv[0]);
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
