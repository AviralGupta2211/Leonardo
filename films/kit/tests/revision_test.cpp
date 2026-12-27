// Leonardo film kit · revision_test.cpp
// What a saved pass, clip or bake is depends on code as well as on settings. Two kinds of number
// say which code: lk::kit_revision and lk::kit_look_revision (core.h) for the kit, and
// film.scene_revision and film.grade_revision for a film's own source. They are part of the
// identity of every saved file, so that a file written by other code is made again and never
// taken for current. A number only helps if somebody raises it. This test is the moment to decide:
// it fails while the kit's headers differ from the ones kit/REVISION was written for, or a film's
// source from the one its own REVISION was written for, and prints the line to record once that
// is decided.
//
//   kit/REVISION       <kit_revision> <kit_look_revision> <hash of kit/*.h>
//   <film>/REVISION    <scene_revision> <grade_revision> <hash of the film's *.cpp and *.h>
//
// A revision the film does not declare is written as a dash. Prints one line per check and returns
// non-zero if any fails.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include "kit/core.h"

namespace fs = std::filesystem;

// FNV-1a over the name and bytes of every file in `dir` with one of the extensions, in name
// order. Carriage returns are left out, so a checkout with other line endings reads the same.
static std::string hash_sources(const std::string& dir, const std::vector<std::string>& extensions, int* count = nullptr) {
  std::vector<std::string> names;
  for (const auto& e : fs::directory_iterator(dir))
    if (e.is_regular_file() && std::find(extensions.begin(), extensions.end(), e.path().extension().string()) != extensions.end())
      names.push_back(e.path().filename().string());
  std::sort(names.begin(), names.end());
  uint64_t h = 1469598103934665603ULL;
  auto eat = [&h](unsigned char c) { h = (h ^ c) * 1099511628211ULL; };
  for (const std::string& name : names) {
    for (char c : name) eat((unsigned char)c);
    eat(0);
    std::ifstream in(dir + "/" + name, std::ios::binary);
    char c;
    while (in.get(c))
      if (c != '\r') eat((unsigned char)c);
    eat(0);
  }
  if (count) *count = (int)names.size();
  char text[32];
  std::snprintf(text, sizeof text, "%016llx", (unsigned long long)h);
  return text;
}

// The revision a film's source declares, as in `film.scene_revision = "3";`. A dash when it
// declares none. Blanks would break the record's three words, so they are written as underscores.
static std::string declared(const std::string& source, const std::string& member) {
  const std::string lead = member + " = \"";
  const size_t at = source.find(lead);
  if (at == std::string::npos) return "-";
  const size_t from = at + lead.size(), to = source.find('"', from);
  std::string value = to == std::string::npos ? "" : source.substr(from, to - from);
  std::replace(value.begin(), value.end(), ' ', '_');
  return value.empty() ? "-" : value;
}

int main() {
  const std::string root = fs::is_directory("films/kit") ? "films" : ".";
  const std::string kit = root + "/kit";
  int fail = 0;
  auto check = [&fail](bool ok, const std::string& name, const std::string& detail) {
    std::printf("%s %s  %s\n", ok ? "ok  " : "FAIL", name.c_str(), detail.c_str());
    if (!ok) ++fail;
    return ok;
  };

  // The kit.
  int headers = 0;
  const std::string now = hash_sources(kit, {".h"}, &headers);
  int recorded_revision = -1, recorded_look = -1;
  std::string recorded;
  {
    std::ifstream rec(kit + "/REVISION");
    rec >> recorded_revision >> recorded_look >> recorded;
  }
  check(headers >= 19, "the kit's headers are found", std::to_string(headers) + " in " + kit);
  bool kit_ok = check(recorded_revision == lk::kit_revision && recorded_look == lk::kit_look_revision, "kit/REVISION names the two revisions in core.h",
                      "recorded " + std::to_string(recorded_revision) + " and " + std::to_string(recorded_look) + ", core.h says " +
                          std::to_string(lk::kit_revision) + " and " + std::to_string(lk::kit_look_revision));
  kit_ok = check(recorded == now, "the headers are the ones kit/REVISION was written for", "recorded " + recorded + ", now " + now) && kit_ok;
  if (!kit_ok)
    std::printf(
        "\nThe kit's headers have changed since kit/REVISION was written. Decide first:\n"
        "  Can a rendered, denoised or simulated number differ now? Then raise lk::kit_revision in\n"
        "  kit/core.h. Every film then makes its saved passes, clips and bakes again.\n"
        "  Can only the picture made from a saved pass differ (grade, lens effects, overlays, encode)?\n"
        "  Then raise lk::kit_look_revision. Clips are graded again from their saved passes.\n"
        "  Neither (comments, sound, checks, file formats that still read the same)? Leave both.\n"
        "Run this test again after a change to core.h, and put the line the last run prints into\n"
        "%s/REVISION:\n\n%d %d %s\n\n",
        kit.c_str(), lk::kit_revision, lk::kit_look_revision, now.c_str());

  // Every film: a folder beside the kit that holds a film.cpp.
  std::vector<std::string> films;
  for (const auto& e : fs::directory_iterator(root))
    if (e.is_directory() && fs::is_regular_file(e.path() / "film.cpp")) films.push_back(e.path().filename().string());
  std::sort(films.begin(), films.end());
  check(!films.empty(), "films are found beside the kit", std::to_string(films.size()) + " in " + root);
  bool told = false;
  for (const std::string& name : films) {
    const std::string dir = root + "/" + name;
    std::stringstream source;
    source << std::ifstream(dir + "/film.cpp", std::ios::binary).rdbuf();
    const std::string scene = declared(source.str(), "scene_revision"), grade = declared(source.str(), "grade_revision");
    const std::string hash = hash_sources(dir, {".cpp", ".h"});
    std::string was_scene, was_grade, was_hash;
    {
      std::ifstream rec(dir + "/REVISION");
      rec >> was_scene >> was_grade >> was_hash;
    }
    const bool ok = was_scene == scene && was_grade == grade && was_hash == hash;
    check(ok, name + ": the source is the one " + name + "/REVISION was written for",
          ok ? "scene " + scene + ", grade " + grade : "recorded " + (was_hash.empty() ? std::string("nothing") : was_scene + " " + was_grade + " " + was_hash));
    if (ok) continue;
    if (!told)
      std::printf(
          "\nA film's source has changed since its REVISION was written. Decide first:\n"
          "  Can a rendered frame differ now? Then raise film.scene_revision in its film.cpp. Its\n"
          "  saved passes are rendered again.\n"
          "  Can only the look differ (the grade, a title, the lens effects)? Then raise\n"
          "  film.grade_revision. Its clips are graded again from their saved passes.\n"
          "  Neither (comments, sound, checks)? Leave both.\n"
          "Run this test again after that, and put the line the last run prints into the file:\n\n");
    told = true;
    std::printf("  %s/REVISION:  %s %s %s\n\n", dir.c_str(), scene.c_str(), grade.c_str(), hash.c_str());
  }
  std::printf("%s: %d failed\n", fail ? "FAILED" : "all passed", fail);
  return fail ? 1 : 0;
}
