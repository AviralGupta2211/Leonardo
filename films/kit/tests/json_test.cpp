// Checks for json.h. Prints one line per check and returns non-zero if any fails.
#include "kit/json.h"

#include <cstdio>

static int failures = 0;

static void check(bool ok, const char* what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++failures;
}

int main() {
  using lk::Json;
  std::string err;

  Json j;
  bool ok = Json::parse(
      R"({"name":"demo","fps":24,"cuts":[24,60,96],"nested":{"a":[1,{"b":true}],"s":"x\ny"},)"
      R"("neg":-1.5e-3,"none":null,"uni":"\u00e9\ud83d\ude00"})",
      j, &err);
  check(ok, "parses an object with every kind of value");
  check(j["name"].string() == "demo", "reads a string");
  check(j["fps"].integer() == 24, "reads an integer");
  check(j["cuts"].size() == 3 && j["cuts"][2].number() == 96, "reads an array");
  check(j["nested"]["a"][1]["b"].boolean(), "reads nested values");
  check(j.at("nested.a.1.b").boolean() && j.at("cuts.1").integer() == 60, "follows a dotted path");
  check(j["nested"]["s"].string() == "x\ny", "decodes escapes");
  check(j["neg"].number() == -1.5e-3, "reads a negative exponent number");
  check(j["none"].is_null() && j.has("none") && !j.has("absent"), "tells null from absent");
  check(j["uni"].string() == "\xC3\xA9\xF0\x9F\x98\x80", "decodes \\u escapes and surrogate pairs");
  check(j["absent"]["deeper"][3].number(7) == 7, "missing values return the default");
  check(j["name"].number(5) == 5 && j["fps"].string("d") == "d", "wrong kinds return the default");

  Json back;
  check(Json::parse(j.dump(), back, &err) && back.dump() == j.dump(), "one-line text round-trips");
  check(Json::parse(j.dump(2), back, &err) && back.dump() == j.dump(), "indented text round-trips");

  const double values[] = {0.1, 1.0 / 3.0, 1e-9, 123456789.125, 2.5e20, -0.0, 16777217.0, 5e-324};
  bool exact = true;
  for (double v : values) {
    Json n;
    exact = exact && Json::parse(Json::number_text(v), n) && n.number() == v;
  }
  check(exact, "numbers read back exactly");
  check(Json::number_text(0.1) == "0.1" && Json::number_text(24) == "24", "numbers print short");
  check(Json(std::nan("")).dump() == "null", "NaN is written as null");

  Json out = Json::object();
  out.set("a", 1).set("b", "two").set("a", 3);
  out.member("list").push(1.5).push(false).push(nullptr);
  check(out.dump() == R"({"a":3,"b":"two","list":[1.5,false,null]})", "builds and keeps order");
  check(Json::quote("q\"\\\x01") == "\"q\\\"\\\\\\u0001\"", "quotes control characters");

  const char* bad[] = {"", "{", "[1,]", "{\"a\" 1}", "\"open", "tru", "1 2", "{\"a\":1,}", "01x"};
  bool rejected = true;
  for (const char* b : bad) {
    Json x;
    std::string e;
    bool parsed = Json::parse(b, x, &e);
    if (parsed || e.empty()) rejected = false;
  }
  check(rejected, "rejects malformed text with a message");
  Json x;
  Json::parse("{\n  \"a\": [1, 2,\n  oops]\n}", x, &err);
  check(err.find("line 3") != std::string::npos, "reports the line of an error");

  std::vector<Json> rows;
  check(Json::parse_lines("{\"f\":0}\n\n{\"f\":1}\n", rows, &err) && rows.size() == 2 &&
            rows[1]["f"].integer() == 1,
        "reads JSON Lines");
  rows.clear();
  check(!Json::parse_lines("{\"f\":0}\n{bad}\n", rows, &err) && err.find("line 2") == 0,
        "reports the bad line in JSON Lines");

  float m[3] = {1, 2.5f, -3};
  Json arr = Json::numbers(m, m + 3);
  std::vector<float> f = arr.floats(3);
  check(f.size() == 3 && f[1] == 2.5f && arr.floats(4).empty(), "number arrays convert both ways");

  const char* path = "/tmp/lk_json_test.json";
  Json disk;
  check(j.save(path) && Json::load(path, disk, &err) && disk.dump() == j.dump(),
        "saves and loads a file");
  std::remove(path);

  std::printf("%s\n", failures ? "json: FAILED" : "json: all checks passed");
  return failures ? 1 : 0;
}
