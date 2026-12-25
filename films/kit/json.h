// json.h - a small JSON reader and writer.
//
// Used for timelines, per-frame measurements, shot plans and settings files. Values are held in a
// plain tree. Reading never aborts: a missing key or a value of the wrong kind returns the default
// you pass, so a film can read an optional settings file in a few lines.
//
//   lk::Json j;
//   std::string err;
//   if (!lk::Json::load("renders/demo/preview/timeline.json", j, &err)) { ... }
//   double fps = j["fps"].number(24);
//   for (const lk::Json& s : j["shots"].elements()) puts(s["name"].string().c_str());
//
//   lk::Json out = lk::Json::object();
//   out.set("name", "demo").set("frames", 240);
//   out.save("demo.json");
#pragma once

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

namespace lk {

class Json {
 public:
  enum class Type { Null, Bool, Number, String, Array, Object };
  using Member = std::pair<std::string, Json>;

  Json() = default;
  Json(std::nullptr_t) {}
  Json(bool b) : type_(Type::Bool), num_(b ? 1 : 0) {}
  Json(double v) : type_(Type::Number), num_(v) {}
  Json(float v) : type_(Type::Number), num_(v) {}
  Json(int v) : type_(Type::Number), num_(v) {}
  Json(long v) : type_(Type::Number), num_(double(v)) {}
  Json(long long v) : type_(Type::Number), num_(double(v)) {}
  Json(unsigned v) : type_(Type::Number), num_(v) {}
  Json(unsigned long v) : type_(Type::Number), num_(double(v)) {}
  Json(unsigned long long v) : type_(Type::Number), num_(double(v)) {}
  Json(const char* s) : type_(Type::String), str_(s ? s : "") {}
  Json(std::string s) : type_(Type::String), str_(std::move(s)) {}

  static Json array() { Json j; j.type_ = Type::Array; return j; }
  static Json object() { Json j; j.type_ = Type::Object; return j; }
  // An array of numbers, for vectors, colours and matrices.
  template <class It>
  static Json numbers(It first, It last) {
    Json j = array();
    for (; first != last; ++first) j.push(double(*first));
    return j;
  }

  Type type() const { return type_; }
  bool is_null() const { return type_ == Type::Null; }
  bool is_bool() const { return type_ == Type::Bool; }
  bool is_number() const { return type_ == Type::Number; }
  bool is_string() const { return type_ == Type::String; }
  bool is_array() const { return type_ == Type::Array; }
  bool is_object() const { return type_ == Type::Object; }

  // Values, with the default returned when this is not that kind of value.
  bool boolean(bool def = false) const {
    return type_ == Type::Bool || type_ == Type::Number ? num_ != 0 : def;
  }
  double number(double def = 0) const { return type_ == Type::Number ? num_ : def; }
  int integer(int def = 0) const { return type_ == Type::Number ? int(std::llround(num_)) : def; }
  const std::string& string() const {
    static const std::string empty;
    return type_ == Type::String ? str_ : empty;
  }
  std::string string(const std::string& def) const { return type_ == Type::String ? str_ : def; }

  // Number of elements in an array or members in an object, otherwise 0.
  size_t size() const {
    return type_ == Type::Array ? arr_.size() : type_ == Type::Object ? obj_.size() : 0;
  }
  // Array element, or a null value when out of range or not an array.
  const Json& operator[](size_t i) const {
    return type_ == Type::Array && i < arr_.size() ? arr_[i] : null_value();
  }
  const Json& operator[](int i) const { return i < 0 ? null_value() : (*this)[size_t(i)]; }
  // Object member, or a null value when missing or not an object.
  const Json& operator[](const std::string& key) const {
    if (type_ == Type::Object)
      for (const Member& m : obj_)
        if (m.first == key) return m.second;
    return null_value();
  }
  const Json& operator[](const char* key) const { return (*this)[std::string(key)]; }
  bool has(const std::string& key) const {
    if (type_ == Type::Object)
      for (const Member& m : obj_)
        if (m.first == key) return true;
    return false;
  }
  // Follows a path of keys and array positions separated by dots: at("shots.2.name").
  const Json& at(const std::string& path) const {
    const Json* j = this;
    size_t a = 0;
    while (a <= path.size()) {
      size_t b = path.find('.', a);
      if (b == std::string::npos) b = path.size();
      std::string part = path.substr(a, b - a);
      if (j->type_ == Type::Array) {
        char* end = nullptr;
        long i = std::strtol(part.c_str(), &end, 10);
        if (part.empty() || *end) return null_value();
        j = &(*j)[size_t(i < 0 ? j->arr_.size() : size_t(i))];
      } else {
        j = &(*j)[part];
      }
      a = b + 1;
    }
    return *j;
  }

  const std::vector<Json>& elements() const {
    static const std::vector<Json> none;
    return type_ == Type::Array ? arr_ : none;
  }
  // Object members in the order they were written.
  const std::vector<Member>& members() const {
    static const std::vector<Member> none;
    return type_ == Type::Object ? obj_ : none;
  }
  // An array of numbers as floats; `n` > 0 requires exactly that many.
  std::vector<float> floats(size_t n = 0) const {
    std::vector<float> v;
    if (type_ != Type::Array || (n && arr_.size() != n)) return v;
    v.reserve(arr_.size());
    for (const Json& e : arr_) v.push_back(float(e.number()));
    return v;
  }

  // Building. `set` turns a null value into an object and `push` turns one into an array.
  Json& set(const std::string& key, Json v) {
    if (type_ != Type::Object) { *this = object(); }
    for (Member& m : obj_)
      if (m.first == key) { m.second = std::move(v); return *this; }
    obj_.emplace_back(key, std::move(v));
    return *this;
  }
  Json& push(Json v) {
    if (type_ != Type::Array) { *this = array(); }
    arr_.push_back(std::move(v));
    return *this;
  }
  // Member for writing; created as null when missing.
  Json& member(const std::string& key) {
    if (type_ != Type::Object) { *this = object(); }
    for (Member& m : obj_)
      if (m.first == key) return m.second;
    obj_.emplace_back(key, Json());
    return obj_.back().second;
  }

  // Text. `indent` < 0 writes one line; otherwise that many spaces per level.
  std::string dump(int indent = -1) const {
    std::string out;
    write(out, indent, 0);
    return out;
  }

  static bool parse(const std::string& text, Json& out, std::string* error = nullptr) {
    Parser p{text.data(), text.data() + text.size(), text.data(), {}};
    Json v;
    p.skip_space();
    if (!p.value(v, 0)) return fail(p, error);
    p.skip_space();
    if (p.at != p.end) { p.err = "unexpected text after the value"; return fail(p, error); }
    out = std::move(v);
    return true;
  }
  static bool load(const std::string& path, Json& out, std::string* error = nullptr) {
    std::string text;
    if (!read_text(path, text)) {
      if (error) *error = "cannot read " + path;
      return false;
    }
    return parse(text, out, error);
  }
  bool save(const std::string& path, int indent = 2) const {
    FILE* f = std::fopen(path.c_str(), "wb");
    if (!f) return false;
    std::string text = dump(indent);
    text += '\n';
    bool ok = std::fwrite(text.data(), 1, text.size(), f) == text.size();
    return std::fclose(f) == 0 && ok;
  }
  // One value per line (JSON Lines). Blank lines are skipped; a bad line stops the read and
  // reports its line number.
  static bool parse_lines(const std::string& text, std::vector<Json>& out,
                          std::string* error = nullptr) {
    size_t a = 0;
    int line = 1;
    while (a < text.size()) {
      size_t b = text.find('\n', a);
      if (b == std::string::npos) b = text.size();
      std::string row = text.substr(a, b - a);
      if (row.find_first_not_of(" \t\r") != std::string::npos) {
        Json v;
        std::string err;
        if (!parse(row, v, &err)) {
          if (error) *error = "line " + std::to_string(line) + ": " + err;
          return false;
        }
        out.push_back(std::move(v));
      }
      a = b + 1;
      ++line;
    }
    return true;
  }
  static bool load_lines(const std::string& path, std::vector<Json>& out,
                         std::string* error = nullptr) {
    std::string text;
    if (!read_text(path, text)) {
      if (error) *error = "cannot read " + path;
      return false;
    }
    return parse_lines(text, out, error);
  }

  static bool read_text(const std::string& path, std::string& text) {
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) return false;
    char buf[65536];
    size_t n;
    text.clear();
    while ((n = std::fread(buf, 1, sizeof buf, f)) > 0) text.append(buf, n);
    bool ok = !std::ferror(f);
    std::fclose(f);
    return ok;
  }

  static std::string quote(const std::string& s) {
    std::string out = "\"";
    for (unsigned char c : s) {
      switch (c) {
        case '"': out += "\\\""; break;
        case '\\': out += "\\\\"; break;
        case '\n': out += "\\n"; break;
        case '\r': out += "\\r"; break;
        case '\t': out += "\\t"; break;
        case '\b': out += "\\b"; break;
        case '\f': out += "\\f"; break;
        default:
          if (c < 0x20) {
            char buf[8];
            std::snprintf(buf, sizeof buf, "\\u%04x", c);
            out += buf;
          } else {
            out += char(c);
          }
      }
    }
    out += '"';
    return out;
  }

  // Shortest text that reads back as the same double. NaN and infinity have no JSON form and
  // are written as null.
  static std::string number_text(double v) {
    if (!std::isfinite(v)) return "null";
    if (v == std::floor(v) && std::fabs(v) < 1e15) {
      char buf[32];
      std::snprintf(buf, sizeof buf, "%.0f", v);
      return std::strcmp(buf, "-0") == 0 ? "0" : buf;
    }
    char buf[40];
    for (int digits = 6; digits <= 17; ++digits) {
      std::snprintf(buf, sizeof buf, "%.*g", digits, v);
      if (std::strtod(buf, nullptr) == v) break;
    }
    return buf;
  }

 private:
  Type type_ = Type::Null;
  double num_ = 0;
  std::string str_;
  std::vector<Json> arr_;
  std::vector<Member> obj_;

  static const Json& null_value() {
    static const Json n;
    return n;
  }

  void write(std::string& out, int indent, int depth) const {
    auto newline = [&](int d) {
      if (indent < 0) return;
      out += '\n';
      out.append(size_t(indent) * size_t(d), ' ');
    };
    switch (type_) {
      case Type::Null: out += "null"; break;
      case Type::Bool: out += num_ != 0 ? "true" : "false"; break;
      case Type::Number: out += number_text(num_); break;
      case Type::String: out += quote(str_); break;
      case Type::Array: {
        if (arr_.empty()) { out += "[]"; break; }
        // Arrays of plain values stay on one line so vectors and matrices read well.
        bool flat = true;
        for (const Json& e : arr_)
          if (e.type_ == Type::Array || e.type_ == Type::Object) { flat = false; break; }
        out += '[';
        for (size_t i = 0; i < arr_.size(); ++i) {
          if (i) out += flat || indent < 0 ? (indent < 0 ? "," : ", ") : ",";
          if (!flat) newline(depth + 1);
          arr_[i].write(out, indent, depth + 1);
        }
        if (!flat) newline(depth);
        out += ']';
        break;
      }
      case Type::Object: {
        if (obj_.empty()) { out += "{}"; break; }
        out += '{';
        for (size_t i = 0; i < obj_.size(); ++i) {
          if (i) out += ',';
          newline(depth + 1);
          out += quote(obj_[i].first);
          out += indent < 0 ? ":" : ": ";
          obj_[i].second.write(out, indent, depth + 1);
        }
        newline(depth);
        out += '}';
        break;
      }
    }
  }

  struct Parser {
    const char* at;
    const char* end;
    const char* begin;
    std::string err;

    void skip_space() {
      while (at < end && (*at == ' ' || *at == '\t' || *at == '\n' || *at == '\r')) ++at;
    }
    bool literal(const char* word) {
      size_t n = std::strlen(word);
      if (size_t(end - at) >= n && std::memcmp(at, word, n) == 0) { at += n; return true; }
      return false;
    }
    static void utf8(std::string& s, uint32_t c) {
      if (c < 0x80) {
        s += char(c);
      } else if (c < 0x800) {
        s += char(0xC0 | (c >> 6));
        s += char(0x80 | (c & 0x3F));
      } else if (c < 0x10000) {
        s += char(0xE0 | (c >> 12));
        s += char(0x80 | ((c >> 6) & 0x3F));
        s += char(0x80 | (c & 0x3F));
      } else {
        s += char(0xF0 | (c >> 18));
        s += char(0x80 | ((c >> 12) & 0x3F));
        s += char(0x80 | ((c >> 6) & 0x3F));
        s += char(0x80 | (c & 0x3F));
      }
    }
    bool hex4(uint32_t& v) {
      if (end - at < 4) return false;
      v = 0;
      for (int i = 0; i < 4; ++i) {
        char c = *at++;
        v <<= 4;
        if (c >= '0' && c <= '9') v |= uint32_t(c - '0');
        else if (c >= 'a' && c <= 'f') v |= uint32_t(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') v |= uint32_t(c - 'A' + 10);
        else return false;
      }
      return true;
    }
    bool text(std::string& s) {
      ++at;  // opening quote
      while (at < end) {
        char c = *at++;
        if (c == '"') return true;
        if (c != '\\') { s += c; continue; }
        if (at >= end) break;
        char e = *at++;
        switch (e) {
          case '"': s += '"'; break;
          case '\\': s += '\\'; break;
          case '/': s += '/'; break;
          case 'b': s += '\b'; break;
          case 'f': s += '\f'; break;
          case 'n': s += '\n'; break;
          case 'r': s += '\r'; break;
          case 't': s += '\t'; break;
          case 'u': {
            uint32_t c1 = 0;
            if (!hex4(c1)) { err = "bad \\u escape"; return false; }
            if (c1 >= 0xD800 && c1 < 0xDC00 && end - at >= 6 && at[0] == '\\' && at[1] == 'u') {
              const char* keep = at;
              at += 2;
              uint32_t c2 = 0;
              if (hex4(c2) && c2 >= 0xDC00 && c2 < 0xE000) {
                c1 = 0x10000 + ((c1 - 0xD800) << 10) + (c2 - 0xDC00);
              } else {
                at = keep;
              }
            }
            utf8(s, c1);
            break;
          }
          default: err = "bad escape in string"; return false;
        }
      }
      err = "string has no closing quote";
      return false;
    }
    bool value(Json& out, int depth) {
      if (depth > 200) { err = "nested too deeply"; return false; }
      if (at >= end) { err = "unexpected end of text"; return false; }
      char c = *at;
      if (c == '{') {
        ++at;
        out = Json::object();
        skip_space();
        if (at < end && *at == '}') { ++at; return true; }
        for (;;) {
          skip_space();
          if (at >= end || *at != '"') { err = "expected a member name in quotes"; return false; }
          std::string key;
          if (!text(key)) return false;
          skip_space();
          if (at >= end || *at != ':') { err = "expected ':' after a member name"; return false; }
          ++at;
          skip_space();
          Json v;
          if (!value(v, depth + 1)) return false;
          out.obj_.emplace_back(std::move(key), std::move(v));
          skip_space();
          if (at < end && *at == ',') { ++at; continue; }
          if (at < end && *at == '}') { ++at; return true; }
          err = "expected ',' or '}' in an object";
          return false;
        }
      }
      if (c == '[') {
        ++at;
        out = Json::array();
        skip_space();
        if (at < end && *at == ']') { ++at; return true; }
        for (;;) {
          skip_space();
          Json v;
          if (!value(v, depth + 1)) return false;
          out.arr_.push_back(std::move(v));
          skip_space();
          if (at < end && *at == ',') { ++at; continue; }
          if (at < end && *at == ']') { ++at; return true; }
          err = "expected ',' or ']' in an array";
          return false;
        }
      }
      if (c == '"') {
        std::string s;
        if (!text(s)) return false;
        out = Json(std::move(s));
        return true;
      }
      if (literal("true")) { out = Json(true); return true; }
      if (literal("false")) { out = Json(false); return true; }
      if (literal("null")) { out = Json(); return true; }
      if (c == '-' || (c >= '0' && c <= '9')) {
        const char* a = at;
        if (*at == '-') ++at;
        while (at < end && ((*at >= '0' && *at <= '9') || *at == '.' || *at == 'e' || *at == 'E' ||
                            *at == '+' || *at == '-'))
          ++at;
        std::string tok(a, at);
        char* stop = nullptr;
        double v = std::strtod(tok.c_str(), &stop);
        if (stop == tok.c_str() || *stop) { err = "bad number"; return false; }
        out = Json(v);
        return true;
      }
      err = "unexpected character";
      return false;
    }
  };

  static bool fail(const Parser& p, std::string* error) {
    if (error) {
      int line = 1, col = 1;
      for (const char* c = p.begin; c < p.at && c < p.end; ++c) {
        if (*c == '\n') { ++line; col = 1; } else { ++col; }
      }
      *error = p.err + " at line " + std::to_string(line) + ", column " + std::to_string(col);
    }
    return false;
  }
};

}  // namespace lk
