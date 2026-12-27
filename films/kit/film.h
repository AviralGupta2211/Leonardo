// Leonardo film kit · film.h
// A film is a list of shots. This file turns that list into frames, files and measurements:
// the shot table, the command line, the frame loop with motion blur, the encoder, the frame cache,
// and the per-frame numbers that let a film be checked without looking at it.
//
//   lk::Film film("salt-run", 1920, 1080, 24);
//   film.build = [](lk::Scene& s) { ... meshes, materials, lights ... };
//   film.animate = [](const lk::FrameCtx& f, lk::Scene& s) { ... move things for story time f.story ... };
//   film.shot("01-dive", 2.5, [](const lk::FrameCtx& f, lk::Scene& s, lk::Camera& cam) { ... }).lens(24);
//   return lk::run(film, argc, argv);   // from kit.h, which plugs in the renderer and the look
#pragma once

#include <cctype>
#include <cerrno>
#include <charconv>
#include <climits>
#include <deque>
#include <filesystem>
#include <map>
#include <set>
#include <sys/stat.h>
#include <sys/types.h>

#include "anim.h"
#include "io.h"
#include "scene.h"
#include "temporal.h"

#ifdef _WIN32
#include <direct.h>
#include <process.h>
#define LK_POPEN _popen
#define LK_PCLOSE _pclose
#define LK_MKDIR(p) _mkdir(p)
#else
#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>
#define LK_POPEN popen
#define LK_PCLOSE pclose
#define LK_MKDIR(p) mkdir(p, 0755)
extern "C" {
extern char** environ;  // the process's environment, for Film::revise_from_env
}
#endif

namespace lk {

// ---------------------------------------------------------------------------------------------
// Files and processes
// ---------------------------------------------------------------------------------------------
inline bool file_exists(const std::string& p) {
  struct stat st;
  return stat(p.c_str(), &st) == 0;
}
inline long long file_size(const std::string& p) {
  struct stat st;
  return stat(p.c_str(), &st) == 0 ? (long long)st.st_size : -1;
}
inline void make_dirs(const std::string& path) {
  std::string cur;
  for (size_t i = 0; i <= path.size(); ++i) {
    if (i == path.size() || path[i] == '/') {
      if (!cur.empty() && cur != "." && !file_exists(cur)) LK_MKDIR(cur.c_str());
    }
    if (i < path.size()) cur += path[i];
  }
}
inline std::string dir_of(const std::string& p) {
  size_t k = p.find_last_of('/');
  return k == std::string::npos ? "." : p.substr(0, k);
}
inline std::string base_of(const std::string& p) {
  size_t k = p.find_last_of('/');
  return k == std::string::npos ? p : p.substr(k + 1);
}
// Quote a string for the shell.
inline std::string sh(const std::string& s) {
  std::string r = "'";
  for (char c : s) {
    if (c == '\'') r += "'\\''";
    else r += c;
  }
  return r + "'";
}
inline int run_cmd(const std::string& cmd) { return std::system(cmd.c_str()); }
inline bool have_ffmpeg() {
  static int ok = -1;
  if (ok < 0) ok = run_cmd("ffmpeg -version > /dev/null 2>&1") == 0 ? 1 : 0;
  return ok == 1;
}
inline std::string json_escape(const std::string& s) {
  std::string r;
  for (char c : s) {
    if (c == '"' || c == '\\') { r += '\\'; r += c; }
    else if (c == '\n') r += "\\n";
    else if ((unsigned char)c < 0x20) r += ' ';
    else r += c;
  }
  return r;
}

// ---------------------------------------------------------------------------------------------
// Encoding
// ---------------------------------------------------------------------------------------------
struct Encode {
  std::string codec = "libx264";
  int crf = 16;                    // lower is better and bigger; 14 to 18 is the useful range for H.264 masters
  std::string preset = "medium";
  std::string pix_fmt = "yuv420p"; // 8-bit 4:2:0, plays everywhere
  std::string extra;               // extra ffmpeg output options
};

inline std::string fps_string(double fps) {
  if (std::fabs(fps - 23.976) < 0.01) return "24000/1001";
  if (std::fabs(fps - 29.97) < 0.01) return "30000/1001";
  if (std::fabs(fps - 59.94) < 0.01) return "60000/1001";
  if (std::fabs(fps - std::round(fps)) < 1e-9) return strf("%d", (int)std::round(fps));
  return strf("%.6f", fps);
}

// Display-encoded float image to 8-bit, with triangular dither of one code value so that smooth
// gradients do not band. The dither pattern depends only on (seed, pixel), so frames are repeatable.
inline std::vector<uint8_t> quantize_rgb8(const Image& display, uint32_t seed, bool dither = true) {
  std::vector<uint8_t> out((size_t)display.w * display.h * 3);
  parallel_for(0, display.h, [&](int y, int) {
    for (int x = 0; x < display.w; ++x) {
      const float* p = display.px(x, y);
      for (int k = 0; k < 3; ++k) {
        float v = display.c >= 3 ? p[k] : p[0];
        if (!std::isfinite(v)) v = 0;
        v = saturate(v) * 255.0f;
        if (dither) {
          uint32_t h = hash4(seed, (uint32_t)x, (uint32_t)y, (uint32_t)k);
          v += u01(h) + u01(hash32(h ^ 0x5bd1e995U)) - 1.0f;
        }
        out[((size_t)y * display.w + x) * 3 + k] = (uint8_t)clampf(std::floor(v + 0.5f), 0.0f, 255.0f);
      }
    }
  }, 16);
  return out;
}

// Sends frames to ffmpeg over a pipe. The stream is tagged BT.709, limited range, and the conversion
// from RGB uses the BT.709 matrix explicitly (ffmpeg would otherwise pick BT.601).
class VideoWriter {
 public:
  ~VideoWriter() { close(); }
  bool open(const std::string& path, int w, int h, double fps, const Encode& e = Encode()) {
    close();
    w_ = w; h_ = h; path_ = path;
    if (!have_ffmpeg()) { std::fprintf(stderr, "lk: ffmpeg not found, cannot write %s\n", path.c_str()); return false; }
    make_dirs(dir_of(path));
    // FFmpeg 9.1 can drop output-only primaries and transfer tags on a raw RGB pipe.
    // Set them on the filtered frames as well, including when re-encoding cached passes.
    std::string cmd = strf(
        "ffmpeg -hide_banner -loglevel error -y -f rawvideo -pix_fmt rgb24 "
        "-s %dx%d -framerate %s -i - -an "
        "-vf scale=in_range=full:out_range=tv:out_color_matrix=bt709:"
        "flags=accurate_rnd+full_chroma_int,format=%s,"
        "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709 "
        "-c:v %s -preset %s -crf %d -colorspace bt709 -color_primaries bt709 "
        "-color_trc bt709 -color_range tv "
        "-movflags +faststart %s %s",
        w, h, fps_string(fps).c_str(), e.pix_fmt.c_str(), e.codec.c_str(), e.preset.c_str(),
        e.crf, e.extra.c_str(), sh(path).c_str());
    pipe_ = LK_POPEN(cmd.c_str(), "w");
    return pipe_ != nullptr;
  }
  bool write_rgb8(const uint8_t* rgb) {
    if (!pipe_) return false;
    size_t n = (size_t)w_ * h_ * 3;
    ++frames_;
    return std::fwrite(rgb, 1, n, pipe_) == n;
  }
  // display holds display-encoded values in [0, 1] at exactly the writer's size.
  bool write(const Image& display, uint32_t seed, bool dither = true) {
    if (display.w != w_ || display.h != h_) { std::fprintf(stderr, "lk: frame is %dx%d, writer is %dx%d\n", display.w, display.h, w_, h_); return false; }
    std::vector<uint8_t> bytes = quantize_rgb8(display, seed, dither);
    return write_rgb8(bytes.data());
  }
  bool close() {
    if (!pipe_) return true;
    int rc = LK_PCLOSE(pipe_);
    pipe_ = nullptr;
    return rc == 0;
  }
  int frames() const { return frames_; }

 private:
  FILE* pipe_ = nullptr;
  int w_ = 0, h_ = 0, frames_ = 0;
  std::string path_;
};

// Joins clips that were encoded with the same settings, without re-encoding.
inline bool concat_videos(const std::vector<std::string>& parts, const std::string& out) {
  if (parts.empty() || out.empty()) return false;
  std::string list = out + ".txt";
  FILE* f = std::fopen(list.c_str(), "wx");
  if (!f) return false;
  for (const std::string& p : parts) {
    // Paths in a concat list are relative to the list file.
    std::string rel = dir_of(p) == dir_of(out) ? base_of(p) : p;
    std::fprintf(f, "file '%s'\n", rel.c_str());
  }
  bool ok = !std::ferror(f);
  if (std::fclose(f) || !ok) {
    std::remove(list.c_str());
    return false;
  }
  int rc = run_cmd("ffmpeg -hide_banner -loglevel error -y -xerror -abort_on empty_output_stream "
                   "-f concat -safe 0 -i " + sh(list) + " -c copy -movflags +faststart " + sh(out));
  std::remove(list.c_str());
  return rc == 0;
}
// Puts a WAV under a picture. The picture is copied untouched; the sound becomes AAC.
inline bool mux_audio(const std::string& video, const std::string& wav, const std::string& out,
                      int kbps = 256) {
  // A header-only WAV can otherwise yield exit 0 and an MP4 with no audio stream.
  return run_cmd(strf("ffmpeg -hide_banner -loglevel error -y -xerror "
                      "-abort_on empty_output_stream -i %s -i %s -map 0:v:0 -map 1:a:0 "
                      "-c:v copy -c:a aac -b:a %dk -movflags +faststart %s",
                      sh(video).c_str(), sh(wav).c_str(), kbps, sh(out).c_str())) == 0;
}

// ---------------------------------------------------------------------------------------------
// Linear frame cache (half float), so a shot can be re-graded and re-encoded without rendering again
// ---------------------------------------------------------------------------------------------
inline uint16_t float_to_half(float f) { return io::to_half_clamped(f); }
inline float half_to_float(uint16_t h) { return io::from_half(h); }

namespace film_detail {

// On local macOS/Linux filesystems the mode directory is a stable lock inode. Hold
// this only for the read/merge, assembly and commit, never while rendering frames.
class OutputLock {
#ifndef _WIN32
  int fd_ = -1;
#endif
 public:
  explicit OutputLock(const std::string& dir) {
#ifndef _WIN32
    fd_ = open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd_ < 0) return;
    while (flock(fd_, LOCK_EX) != 0) {
      if (errno == EINTR) continue;
      close(fd_);
      fd_ = -1;
      break;
    }
#else
    (void)dir;  // Single writer only on Windows.
#endif
  }
  OutputLock(const OutputLock&) = delete;
  OutputLock& operator=(const OutputLock&) = delete;
  ~OutputLock() {
#ifndef _WIN32
    if (fd_ >= 0) close(fd_);
#endif
  }
  bool ok() const {
#ifndef _WIN32
    return fd_ >= 0;
#else
    return true;
#endif
  }
};

// Publish only complete files. The previous file survives a short write or a failed rename.
struct PendingFile {
  std::string path, tmp, backup;
  explicit PendingFile(const std::string& p, const char* suffix = ".part")
      : path(p) {
#ifdef _WIN32
    tmp = p + "." + std::to_string(_getpid()) + suffix;
#else
    // Reserve a fresh sibling even for multiple workers sharing a process. Keep
    // the real media extension so FFmpeg can select its output format.
    tmp = dir_of(p) + "/.lk-XXXXXX" + suffix;
    int fd = mkstemps(tmp.data(), (int)std::strlen(suffix));
    if (fd == -1) tmp.clear();
    else close(fd);
#endif
  }
  PendingFile(const PendingFile&) = delete;
  PendingFile& operator=(const PendingFile&) = delete;
  ~PendingFile() {
    if (!tmp.empty()) std::remove(tmp.c_str());
    if (!backup.empty()) std::remove(backup.c_str());
  }
  bool prepare() {
    namespace fs = std::filesystem;
    std::error_code ec;
    if (!fs::is_regular_file(fs::symlink_status(tmp, ec)) || file_size(tmp) <= 0) return false;
    auto status = fs::symlink_status(path, ec);
    if (status.type() == fs::file_type::not_found) return true;
    if (!fs::is_regular_file(status)) return false;
    // Pin the original inode without taking its public name out of service.
    std::string old = tmp + ".previous";
    fs::create_hard_link(path, old, ec);
    if (ec) return false;
    backup = old;
    return true;
  }
  bool publish() {
    if (std::rename(tmp.c_str(), path.c_str()) != 0) return false;
    tmp.clear();
    return true;
  }
  void restore() {
    // Only remove a newly installed file that had no predecessor.
    int rc = backup.empty() ? std::remove(path.c_str())
                            : std::rename(backup.c_str(), path.c_str());
    if (rc != 0)
      std::fprintf(stderr, "lk: could not restore %s (backup: %s)\n", path.c_str(),
                   backup.c_str());
    backup.clear();  // Never unlink the recovery copy after a failed restore.
  }
};

// A failed run must leave the previous set of derived files together.
class Publication {
  std::deque<PendingFile> files_;
  bool prepared_ = false;
 public:
  const std::string& stage(const std::string& path, const char* suffix = ".part") {
    prepared_ = false;
    return files_.emplace_back(path, suffix).tmp;
  }
  bool prepare() {
    std::set<std::string> destinations;
    for (auto& file : files_) {
      if (!destinations.insert(file.path).second || !file.prepare()) {
        std::fprintf(stderr, "lk: cannot prepare %s for publication\n", file.path.c_str());
        return false;
      }
    }
    prepared_ = true;
    return true;
  }
  // Call only after pinning all predecessors with prepare().
  bool install() {
    if (!prepared_) return false;
    prepared_ = false;
    size_t installed = 0;
    for (auto& file : files_) {
      if (!file.publish()) {
        std::fprintf(stderr, "lk: cannot publish %s\n", file.path.c_str());
        while (installed > 0) files_[--installed].restore();
        return false;
      }
      ++installed;
    }
    return true;
  }
  bool commit() { return prepare() && install(); }
};

// A matching filename alone says nothing about a clip's settings or whether an encode
// finished. Bind the completion record to both the video and its measurement file.
inline std::string fingerprint(const std::string& path) {
  FILE* f = std::fopen(path.c_str(), "rb");
  if (!f) return "";
  uint8_t buf[65536];
  uint32_t crc = 0;
  long long bytes = 0;
  while (size_t n = std::fread(buf, 1, sizeof(buf), f)) {
    crc = io::crc32(buf, n, crc);
    bytes += (long long)n;
  }
  bool ok = !std::ferror(f) && bytes > 0;
  std::fclose(f);
  return ok ? strf("%lld-%08x", bytes, (unsigned)crc) : "";
}

struct Clip {
  std::string video, metrics, stamp, key_id;
  Json files;
  std::string partial_rows;
  Clip(Publication& batch, const std::string& path, const std::string& rows, const Json& k)
      : video(batch.stage(path, ".part.mp4")), metrics(batch.stage(rows)),
        stamp(batch.stage(path + ".json")), key_id(signature(k.dump())) {}

  // Revision strings and encoder options can contain private paths. Only the
  // change detector belongs beside the clip, never the command or its arguments.
  static std::string signature(const std::string& text) {
    uint32_t crc = io::crc32((const uint8_t*)text.data(), text.size());
    return strf("%zu-%08x", text.size(), (unsigned)crc);
  }
  // An append for a disjoint range must not invalidate the first worker's stamp.
  // Like check.h, use the last measurement for each local frame.
  static std::string range_signature(const std::string& path, int lo, int hi) {
    std::vector<Json> rows;
    if (!Json::load_lines(path, rows)) return "";
    std::map<int, const Json*> latest;
    for (const auto& row : rows) {
      int local = row["local"].integer(-1);
      if (lo <= local && local < hi) latest[local] = &row;
    }
    if ((int)latest.size() != hi - lo) return "";
    std::string text;
    for (const auto& item : latest) text += item.second->dump() + "\n";
    return signature(text);
  }
  static bool matches(const std::string& path, const std::string& rows, const Json& key,
                      Json* files = nullptr) {
    Json j;
    if (!Json::load(path + ".json", j)) return false;
    // Older records stored the full key.
    bool legacy = j["key"].is_object();
    if (legacy ? j["key"].dump() != key.dump() : j["key"].string() != signature(key.dump()))
      return false;
    if (j["video"].string().empty() || j["video"].string() != fingerprint(path)) return false;
    const int lo = key["lo"].integer(), hi = key["hi"].integer();
    bool range = !legacy && (lo != 0 || hi != key["pass"]["frames"].integer());
    auto measured = range ? range_signature(rows, lo, hi) : fingerprint(rows);
    if (measured.empty() || measured != j["metrics"].string()) return false;
    if (files) *files = Json::object().set("video", j["video"]).set("metrics", j["metrics"]);
    return true;
  }

  bool finish(const std::string& rows) {
    if (!io::write_file(metrics, (const uint8_t*)rows.data(), rows.size())) return false;
    auto v = fingerprint(video);
    auto m = partial_rows.empty() ? fingerprint(metrics) : signature(partial_rows);
    if (v.empty() || m.empty()) return false;
    files = Json::object().set("video", v).set("metrics", m);
    Json j = files;
    return j.set("key", key_id).save(stamp);
  }
  // Range renders append to the shared shot log. Read its latest contents only
  // after taking OutputLock, so a peer finishing during our render cannot be lost.
  bool merge(const std::string& path) {
    std::string rows;
    if (file_exists(path) && !Json::read_text(path, rows)) return false;
    if (!rows.empty() && rows.back() != '\n') rows += '\n';
    rows += partial_rows;
    return finish(rows);
  }
};

// LKF1 remains the interchange format for plain linear passes. Driver-generated LKF2 adds
// a JSON record and a checksum so the source measurements travel with the exact same pixels.
constexpr int32_t lkf1 = 0x31464b4c, lkf2 = 0x32464b4c;
constexpr size_t max_record = 16 * 1024 * 1024;
inline bool valid_image(int w, int h, int c) {
  return io::detail::size_ok(w, h) && c > 0 && c <= 4;
}
inline uint32_t frame_crc(const int32_t (&header)[4], const std::vector<uint16_t>& data,
                          const std::string& record) {
  uint32_t crc = io::crc32((const uint8_t*)header, sizeof(header));
  crc = io::crc32((const uint8_t*)data.data(), data.size() * sizeof(uint16_t), crc);
  return io::crc32((const uint8_t*)record.data(), record.size(), crc);
}

inline bool write_pass(const std::string& tmp, const Image& img, const Json* meta) {
  if (!valid_image(img.w, img.h, img.c) || img.d.size() != (size_t)img.w * img.h * img.c)
    return false;
  const std::string record = meta ? meta->dump() : "";
  if (record.size() > max_record) return false;
  std::vector<uint16_t> buf(img.d.size());
  std::transform(img.d.begin(), img.d.end(), buf.begin(), float_to_half);
  FILE* f = std::fopen(tmp.c_str(), "wb");
  if (!f) return false;
  int32_t head[4] = {meta ? lkf2 : lkf1, img.w, img.h, img.c};
  bool ok = std::fwrite(head, sizeof(head), 1, f) == 1 &&
            std::fwrite(buf.data(), sizeof(uint16_t), buf.size(), f) == buf.size();
  if (ok && meta) {
    uint32_t crc = frame_crc(head, buf, record);
    ok = std::fwrite(record.data(), 1, record.size(), f) == record.size() &&
         std::fwrite(&crc, sizeof(crc), 1, f) == 1;
  }
  return std::fclose(f) == 0 && ok;
}

inline bool save_pass(const std::string& path, const Image& img, const Json* meta,
                      Publication* batch = nullptr) {
  if (batch) return write_pass(batch->stage(path), img, meta);
  PendingFile pending(path);
  return write_pass(pending.tmp, img, meta) && pending.publish();
}

inline bool load_pass(const std::string& path, Image& img, Json& meta, int w, int h) {
  struct Close {
    void operator()(FILE* fp) const { std::fclose(fp); }
  };
  using File = std::unique_ptr<FILE, Close>;
  File f(std::fopen(path.c_str(), "rb"));
  int32_t head[4];
  if (!f || std::fread(head, sizeof(head), 1, f.get()) != 1 ||
      (head[0] != lkf1 && head[0] != lkf2) || !valid_image(head[1], head[2], head[3]))
    return false;
  if (w && (head[1] != w || head[2] != h || head[3] != 3)) return false;
  // Validate sizes before allocating, including for a short or interrupted legacy cache.
  const size_t count = (size_t)head[1] * head[2] * head[3];
  const long long extra = file_size(path) - (long long)sizeof(head) - 2LL * (long long)count;
  if (head[0] == lkf1 ? extra != 0 : extra <= 4 || extra > (long long)max_record + 4)
    return false;
  std::vector<uint16_t> buf(count);
  if (std::fread(buf.data(), sizeof(uint16_t), count, f.get()) != count) return false;
  Json parsed;
  if (head[0] == lkf2) {
    std::string record((size_t)extra - 4, '\0');
    uint32_t crc;
    if (std::fread(record.data(), 1, record.size(), f.get()) != record.size() ||
        std::fread(&crc, sizeof(crc), 1, f.get()) != 1 || crc != frame_crc(head, buf, record) ||
        !Json::parse(record, parsed) || !parsed.is_object()) return false;
  }
  if (std::fgetc(f.get()) != EOF || std::ferror(f.get())) return false;
  img.resize(head[1], head[2], head[3]);
  std::transform(buf.begin(), buf.end(), img.d.begin(), half_to_float);
  meta = std::move(parsed);
  return true;
}
}  // namespace film_detail

inline bool write_lkf(const std::string& path, const Image& img) {
  return film_detail::save_pass(path, img, nullptr);
}
inline bool read_lkf(const std::string& path, Image& img) {
  Json meta;
  return film_detail::load_pass(path, img, meta, 0, 0);
}

// Average blocks of pixels down to a smaller size. Used when a frame is rendered larger than the output.
inline Image box_resize(const Image& src, int w, int h) {
  if (src.w == w && src.h == h) return src;
  Image out(w, h, src.c);
  parallel_for(0, h, [&](int y, int) {
    float y0 = (float)y * src.h / h, y1 = (float)(y + 1) * src.h / h;
    for (int x = 0; x < w; ++x) {
      float x0 = (float)x * src.w / w, x1 = (float)(x + 1) * src.w / w;
      float wsum = 0;
      std::vector<float> acc((size_t)src.c, 0.0f);
      for (int sy = (int)y0; sy < std::min(src.h, (int)std::ceil(y1)); ++sy) {
        float wy = std::min(y1, (float)sy + 1) - std::max(y0, (float)sy);
        for (int sx = (int)x0; sx < std::min(src.w, (int)std::ceil(x1)); ++sx) {
          float wx = std::min(x1, (float)sx + 1) - std::max(x0, (float)sx);
          float wgt = std::max(0.0f, wx) * std::max(0.0f, wy);
          const float* p = src.px(sx, sy);
          for (int k = 0; k < src.c; ++k) acc[(size_t)k] += p[k] * wgt;
          wsum += wgt;
        }
      }
      float* o = out.px(x, y);
      for (int k = 0; k < src.c; ++k) o[k] = wsum > 0 ? acc[(size_t)k] / wsum : 0.0f;
    }
  }, 8);
  return out;
}

// ---------------------------------------------------------------------------------------------
// Shots
// ---------------------------------------------------------------------------------------------
// Everything a film needs to know about the instant being drawn.
struct FrameCtx {
  int frame = 0;        // frame number in the film, from 0
  int shot = 0;         // shot number, from 0
  int local = 0;        // frame number within the shot, from 0
  int shot_frames = 1;  // frames in this shot
  double fps = 24;
  double t = 0;         // seconds since the shot began
  double u = 0;         // progress through the shot: 0 on its first frame, 1 on its last
  double story = 0;     // story time in seconds: where the world's clock stands
  double film_time = 0; // seconds since the film began
  Mode mode = Mode::Preview;
  // The driver evaluates the scene twice per frame when motion blur is on: first at the instant
  // the shutter closes, to learn where everything ends up, then at the instant it opens. This is
  // true during the first of those. Transforms and the camera must be set in both passes; work the
  // renderer only sees from the second pass, such as rebuilding a large mesh, can be skipped here.
  bool shutter_close = false;
  bool guide() const { return mode == Mode::Guide; }
};

using DirectFn = std::function<void(const FrameCtx&, Scene&, Camera&)>;

struct Shot {
  std::string name;
  std::string note;         // what the camera does and what happens, as it would read in a shot list
  double seconds = 2;
  float lens_mm = 35;
  double speed = 1;         // story seconds per film second; 0.5 is half-speed slow motion
  double story_start = 0;   // story time on the shot's first frame
  bool story_set = false;   // false: carry on from where the previous shot's story time ended
  float shutter_deg = -1;   // negative: use the film's shutter angle
  DirectFn direct;          // places the camera, and may change the scene for this shot only
  // Filled in by Film::layout().
  int frames = 0;
  int start = 0;

  Shot& lens(float mm) { lens_mm = mm; return *this; }
  Shot& describe(const std::string& text) { note = text; return *this; }
  Shot& story(double start_seconds) { story_start = start_seconds; story_set = true; return *this; }
  Shot& rate(double story_seconds_per_second) { speed = story_seconds_per_second; return *this; }
  Shot& shutter(float degrees_open) { shutter_deg = degrees_open; return *this; }
};

struct PostCtx {
  FrameCtx f;
  Mode mode = Mode::Preview;
  Quality q;
  int out_w = 0, out_h = 0;  // size of the finished frame
  uint32_t seed = 1;
  Camera cam;
};
// Cleans the noise out of frame.color in place, using the other buffers as guides.
using DenoiseFn = std::function<void(const PostCtx&, Frame&)>;
// The look: scene-linear frame.color in, display-encoded RGB in [0, 1] out, sized out_w by out_h
// (the frame may be smaller when the mode renders at a reduced scale, and the grade enlarges it).
// When a shot is re-graded from the cache only frame.color is filled, so a grade must cope with the
// other buffers being empty.
using GradeFn = std::function<void(const PostCtx&, const Frame&, Image& display)>;

// A plain fallback look: exposure, a filmic curve (Narkowicz's ACES fit) and the sRGB encoding.
inline void basic_grade(const PostCtx&, const Frame& frame, Image& display) {
  display.resize(frame.color.w, frame.color.h, 3);
  parallel_for(0, frame.color.h, [&](int y, int) {
    for (int x = 0; x < frame.color.w; ++x) {
      Vec3 c = vmax(frame.color.rgb(x, y), Vec3(0));
      auto curve = [](float v) { return saturate((v * (2.51f * v + 0.03f)) / (v * (2.43f * v + 0.59f) + 0.14f)); };
      display.set(x, y, srgb_encode(Vec3(curve(c.x), curve(c.y), curve(c.z))));
    }
  }, 16);
}

// ---------------------------------------------------------------------------------------------
// Measurements
// ---------------------------------------------------------------------------------------------
struct ObjectStat {
  long px = 0;
  int x0 = INT_MAX, y0 = INT_MAX, x1 = -1, y1 = -1;
};
struct FrameStats {
  double luma_mean = 0, luma_p01 = 0, luma_p50 = 0, luma_p99 = 0;  // of the display image, 0..1
  double clip_low = 0, clip_high = 0;                               // fraction of pixels at the limits
  std::map<int, ObjectStat> objects;                                // by index into Scene::objects
  int w = 0, h = 0;
};
inline FrameStats measure(const Frame& frame, const Image& display) {
  FrameStats s;
  s.w = display.w; s.h = display.h;
  long hist[256] = {0};
  double sum = 0;
  long n = (long)display.w * display.h, lo = 0, hi = 0;
  for (int y = 0; y < display.h; ++y)
    for (int x = 0; x < display.w; ++x) {
      float l = saturate(luminance(display.rgb(x, y)));
      sum += l;
      int b = clampi((int)(l * 255.0f + 0.5f), 0, 255);
      hist[b]++;
      if (b <= 1) ++lo;
      if (b >= 254) ++hi;
    }
  if (n > 0) {
    s.luma_mean = sum / (double)n;
    s.clip_low = (double)lo / (double)n;
    s.clip_high = (double)hi / (double)n;
    long acc = 0;
    bool d1 = false, d50 = false, d99 = false;
    for (int b = 0; b < 256; ++b) {
      acc += hist[b];
      if (!d1 && acc >= n / 100) { s.luma_p01 = b / 255.0; d1 = true; }
      if (!d50 && acc >= n / 2) { s.luma_p50 = b / 255.0; d50 = true; }
      if (!d99 && acc >= n - n / 100) { s.luma_p99 = b / 255.0; d99 = true; }
    }
  }
  if (!frame.id.empty())
    for (int y = 0; y < frame.id.h; ++y)
      for (int x = 0; x < frame.id.w; ++x) {
        int id = (int)frame.id.at(x, y) - 1;
        if (id < 0) continue;
        ObjectStat& o = s.objects[id];
        o.px++;
        o.x0 = std::min(o.x0, x); o.y0 = std::min(o.y0, y);
        o.x1 = std::max(o.x1, x); o.y1 = std::max(o.y1, y);
      }
  return s;
}

// ---------------------------------------------------------------------------------------------
// The film
// ---------------------------------------------------------------------------------------------
struct Options {
  Mode mode = Mode::Preview;
  std::vector<int> shots;       // shot indices to render; empty means all
  int frame_lo = -1, frame_hi = -1;  // film frame range [lo, hi), or -1
  int still = -1;               // render this one film frame to a PNG
  std::string still_path;
  int stills = 0;               // render this many evenly spaced stills per shot instead of video
  std::string aov;              // with a still: also write this buffer (albedo, normal, depth, id, motion)
  std::string out;              // output folder; default renders/<film name>
  int width = 0, height = 0;    // override the film's size
  float scale = 0;              // override the mode's scale
  int spp = 0;                  // override the mode's samples per pixel
  int threads = 0;
  uint32_t seed = 0;
  int crf = -1;
  int temporal = -1;             // override the film's temporal radius; 0 switches the step off
  bool list = false, help = false, resume = false, regrade = false, keep_cache = false, no_cache = false;
  bool no_audio = false, quiet = false;
  bool seed_set = false;  // distinguish --seed 0 from an unspecified override
};

class Film {
 public:
  std::string name = "film";
  int width = 1920, height = 1080;
  double fps = 24;
  float shutter_deg = 180;
  uint32_t seed = 1;
  Scene scene;
  std::vector<Shot> shots;

  // Bump these when changing inputs the driver cannot inspect (callbacks, assets or looks): a
  // film sets scene_revision and raises it with any change to its source that can alter a rendered
  // frame, so that frames saved before are rendered again and never taken for current.
  // A grade-only revision invalidates encoded clips but keeps their linear passes reusable.
  std::string scene_revision, grade_revision;
  // The kit's own part of what a saved pass and an encoded clip are (core.h). Members so that a
  // test can stand in for a film built with another kit; a film leaves them alone.
  int kit = kit_revision, kit_look = kit_look_revision;
  // For a film that reads environment variables: call it once, after setting the two revisions and
  // before run(). Every variable that is set and whose name begins with `prefix` goes into the
  // scene revision with its value, in name order, so a run with one of them set saves passes of
  // its own and is never resumed as the film. The names in `grade_only` change the picture only
  // after the saved pass, and go into the grade revision.
  void revise_from_env(const std::string& prefix, const std::vector<std::string>& grade_only = {}) {
#ifdef _WIN32
    char** env = _environ;
#else
    char** env = environ;
#endif
    std::vector<std::string> scene_set, grade_set;
    for (; env && *env; ++env) {
      const std::string entry(*env);
      if (prefix.empty() || entry.compare(0, prefix.size(), prefix) != 0) continue;
      const std::string var = entry.substr(0, entry.find('='));
      const bool grade = std::find(grade_only.begin(), grade_only.end(), var) != grade_only.end();
      (grade ? grade_set : scene_set).push_back(entry);
    }
    std::sort(scene_set.begin(), scene_set.end());
    std::sort(grade_set.begin(), grade_set.end());
    for (const std::string& e : scene_set) scene_revision += " " + e;
    for (const std::string& e : grade_set) grade_revision += " " + e;
  }

  // Called once before the first frame: build meshes, materials, lights. Bake simulations here.
  std::function<void(Scene&)> build;
  // Called for every evaluated instant, before the shot's own function: move the world to story time.
  std::function<void(const FrameCtx&, Scene&)> animate;
  // Pluggable stages. kit.h fills in the standard renderer, denoiser and look when these are empty.
  RenderFn render;
  DenoiseFn denoise;
  GradeFn grade;
  // Optional. Writes the soundtrack for the whole film to the given WAV path and returns true.
  std::function<bool(const std::string& wav_path)> score;
  // Optional. Sees every finished frame; for custom dumps and checks.
  std::function<void(const FrameCtx&, const Frame&, const Image& display)> on_frame;

  Quality guide_q, preview_q, final_q;
  Encode encode;
  // With a radius above 0, a final frame also uses the samples its neighbours in time hold of the
  // same surfaces (temporal.h): radius 3 gives a still surface seven times the samples.
  temporal::Params temporal;

  Film(const std::string& name_, int w = 1920, int h = 1080, double fps_ = 24) : name(name_), width(w), height(h), fps(fps_) {
    guide_q.scale = 1; guide_q.spp = 4; guide_q.max_depth = 1; guide_q.motion_blur = false;
    guide_q.depth_of_field = false; guide_q.denoise = false;
    preview_q.scale = 0.25f; preview_q.spp = 8; preview_q.max_depth = 4;
    final_q.scale = 1; final_q.spp = 32; final_q.max_depth = 6;
  }

  // Add a shot. Use the returned reference straight away: .lens(24).describe("...").
  Shot& shot(const std::string& shot_name, double seconds, DirectFn direct) {
    Shot s;
    s.name = shot_name; s.seconds = seconds; s.direct = std::move(direct);
    shots.push_back(std::move(s));
    return shots.back();
  }

  // Works out each shot's frame range and story time.
  void layout() {
    int start = 0;
    double story = 0;
    for (Shot& s : shots) {
      s.frames = std::max(1, (int)std::llround(s.seconds * fps));
      s.start = start;
      start += s.frames;
      if (!s.story_set) s.story_start = story;
      story = s.story_start + (double)s.frames / fps * s.speed;
    }
  }
  // Counted from each shot's length, so it is right before layout() has run.
  int total_frames() const {
    int n = 0;
    for (const Shot& s : shots) n += std::max(1, (int)std::llround(s.seconds * fps));
    return n;
  }
  // Film frame numbers at which a new shot begins (the cuts).
  std::vector<int> cuts() const {
    std::vector<int> c;
    for (size_t i = 1; i < shots.size(); ++i) c.push_back(shots[i].start);
    return c;
  }
  int shot_of_frame(int frame) const {
    for (size_t i = 0; i < shots.size(); ++i)
      if (frame >= shots[i].start && frame < shots[i].start + shots[i].frames) return (int)i;
    return -1;
  }
  const Quality& quality(Mode m) const { return m == Mode::Guide ? guide_q : m == Mode::Preview ? preview_q : final_q; }

  FrameCtx ctx(int shot_i, int local, double sub_frame, Mode mode) const {
    const Shot& s = shots[(size_t)shot_i];
    FrameCtx c;
    c.shot = shot_i; c.local = local; c.shot_frames = s.frames; c.frame = s.start + local; c.fps = fps;
    c.t = ((double)local + sub_frame) / fps;
    c.u = s.frames > 1 ? ((double)local + sub_frame) / (double)(s.frames - 1) : 0.0;
    c.story = s.story_start + c.t * s.speed;
    c.film_time = ((double)c.frame + sub_frame) / fps;
    c.mode = mode;
    c.shutter_close = sub_frame > 0;
    return c;
  }

  // Moves the scene to one instant and returns the camera for it.
  Camera evaluate(int shot_i, int local, double sub_frame, Mode mode) {
    ensure_built();
    const Shot& s = shots[(size_t)shot_i];
    FrameCtx c = ctx(shot_i, local, sub_frame, mode);
    if (animate) animate(c, scene);
    Camera cam;
    cam.focal_mm = s.lens_mm;
    cam.shutter_deg = s.shutter_deg >= 0 ? s.shutter_deg : shutter_deg;
    if (s.direct) s.direct(c, scene, cam);
    return cam;
  }

  // Puts the scene where the renderer needs it for one frame: every Object::xf at shutter open and
  // every Object::xf_end at shutter close (the same place when nothing is blurred). Fills the job's
  // two cameras and its exposure time.
  void pose(int shot_i, int local, Mode mode, const Quality& q, RenderJob& job) {
    ensure_built();
    const Shot& s = shots[(size_t)shot_i];
    float sh_deg = s.shutter_deg >= 0 ? s.shutter_deg : shutter_deg;
    bool blur = q.motion_blur && mode != Mode::Guide && sh_deg > 0;
    std::vector<Mat4> end_xf;
    if (blur) {
      job.cam_end = evaluate(shot_i, local, sh_deg / 360.0, mode);
      end_xf.reserve(scene.objects.size());
      for (const Object& o : scene.objects) end_xf.push_back(o.xf);
    }
    job.cam = evaluate(shot_i, local, 0.0, mode);
    if (blur) {
      for (size_t i = 0; i < scene.objects.size(); ++i) scene.objects[i].xf_end = i < end_xf.size() ? end_xf[i] : scene.objects[i].xf;
      job.shutter_seconds = sh_deg / 360.0 / fps;
    } else {
      for (Object& o : scene.objects) o.xf_end = o.xf;
      job.cam_end = job.cam;
    }
  }

  // Renders one frame of one shot into `frame` (scene-linear, at the mode's render size).
  void render_frame(int shot_i, int local, Mode mode, const Quality& q, int out_w, int out_h, Frame& frame, Camera* cam_out = nullptr) {
    const Shot& s = shots[(size_t)shot_i];
    RenderJob job;
    pose(shot_i, local, mode, q, job);
    job.scene = &scene;
    // Even sizes only: 4:2:0 video needs them, and a scale such as 0.667 would otherwise give 1281.
    job.width = render_size(out_w, q.scale);
    job.height = render_size(out_h, q.scale);
    job.mode = mode;
    job.q = q;
    // Frames that share samples cannot share them inside a motion-blur streak (temporal.h), so
    // there the renderer draws as many as the frames around would have lent.
    if (mode == Mode::Final && temporal.radius > 0 && temporal.trail > 0 && q.streak <= 1) {
      job.q.streak = temporal.streak > 0 ? temporal.streak : (float)(2 * temporal.radius + 1);
      job.q.streak_px = temporal.trail;
    }
    job.seed = seed;
    job.frame = s.start + local;
    job.time = ctx(shot_i, local, 0.0, mode).story;
    frame.alloc(job.width, job.height);
    Timer timer;
    if (!render) { std::fprintf(stderr, "lk: film.render is not set (include kit.h and call lk::run)\n"); std::exit(2); }
    render(job, frame);
    frame.seconds = timer.seconds();
    if (cam_out) *cam_out = job.cam;
  }

  // render_frame, and in final mode with temporal.radius above 0 also the frames around it in the
  // same shot, whose samples of the same surfaces are added (temporal.h). Rendered neighbours are
  // kept while the shot is walked in order, so a film costs one render per frame either way; a
  // single still costs 2 * radius + 1 renders. `frame` comes back unfiltered, as from render_frame.
  void render_with_neighbours(int shot_i, int local, Mode mode, const Quality& q, int out_w, int out_h, Frame& frame, Camera* cam_out = nullptr) {
    const int R = mode == Mode::Final ? std::max(0, temporal.radius) : 0;
    if (R == 0) {
      render_frame(shot_i, local, mode, q, out_w, out_h, frame, cam_out);
      return;
    }
    const Shot& s = shots[(size_t)shot_i];
    const int rw = render_size(out_w, q.scale), rh = render_size(out_h, q.scale);
    // Kept neighbours belong to one state of the film: what identifies a saved pass, at this
    // render size. When the scene revision, the seed, the shot or any setting that decides a
    // sample has changed since they were rendered, none of them is handed on.
    const std::string id = strf("%dx%d ", rw, rh) + pass_key(shot_i, mode, q).dump();
    if (near_id_ != id) {
      near_.clear();
      near_id_ = id;
    }
    const int lo = std::max(0, local - R), hi = std::min(s.frames - 1, local + R);
    for (auto it = near_.begin(); it != near_.end();)
      it = (it->first < lo || it->first > hi) ? near_.erase(it) : std::next(it);
    double seconds = 0;
    uint64_t rays = 0;
    for (int m = lo; m <= hi; ++m) {
      if (near_.count(m)) continue;
      std::unique_ptr<temporal::Source> src(new temporal::Source());
      render_frame(shot_i, m, mode, q, out_w, out_h, src->frame, &src->cam);
      src->xf.reserve(scene.objects.size());
      src->moving.reserve(scene.objects.size());
      for (const Object& o : scene.objects) {
        src->xf.push_back(o.xf);
        src->moving.push_back(o.xf == o.xf_end ? 0 : 1);
      }
      src->lens = q.depth_of_field;
      temporal::prepare(*src, temporal);
      seconds += src->frame.seconds;
      rays += src->frame.rays;
      near_[m] = std::move(src);
    }
    Timer timer;
    const temporal::Source& centre = *near_[local];
    std::vector<const temporal::Source*> others;
    for (const auto& kv : near_)
      if (kv.first != local) others.push_back(kv.second.get());
    temporal::accumulate(centre, others, temporal, frame);
    frame.seconds = seconds + timer.seconds();
    frame.rays = rays;
    if (cam_out) *cam_out = centre.cam;
    // The neighbours moved the scene; put it back at this frame, shutter open and shutter close,
    // for whoever measures it next.
    RenderJob here;
    pose(shot_i, local, mode, q, here);
  }

  // Denoise, grade and bring to the output size. Guide frames skip the look entirely.
  void finish_frame(const PostCtx& pc, Frame& frame, Image& display, bool do_denoise = true) {
    if (pc.mode == Mode::Guide) {
      Image enc(frame.color.w, frame.color.h, 3);
      for (int y = 0; y < enc.h; ++y)
        for (int x = 0; x < enc.w; ++x) enc.set(x, y, srgb_encode(frame.color.rgb(x, y)));
      display = box_resize(enc, pc.out_w, pc.out_h);
      return;
    }
    if (do_denoise && pc.q.denoise && denoise) denoise(pc, frame);
    Image graded;
    if (grade) grade(pc, frame, graded);
    else basic_grade(pc, frame, graded);
    display = box_resize(graded, pc.out_w, pc.out_h);
  }

  std::string out_dir(const Options& o) const { return (o.out.empty() ? "renders/" + name : o.out) + "/" + mode_name(o.mode); }
  std::string shot_file(const Options& o, int i) const { return out_dir(o) + strf("/shot-%02d-%s.mp4", i + 1, safe(shots[(size_t)i].name).c_str()); }
  std::string film_file(const Options& o) const { return out_dir(o) + "/" + safe(name) + "-" + mode_name(o.mode) + ".mp4"; }

  void print_shot_list(FILE* f = stdout) const {
    std::fprintf(f, "%s  %dx%d  %s fps  %d frames  %.2f s\n", name.c_str(), width, height, fps_string(fps).c_str(), total_frames(), total_frames() / fps);
    std::fprintf(f, "  #  frames        seconds  lens   name / note\n");
    for (size_t i = 0; i < shots.size(); ++i) {
      const Shot& s = shots[i];
      std::fprintf(f, " %2d  %4d-%-4d  %6.2f  %4.0fmm  %s%s%s\n", (int)i + 1, s.start, s.start + s.frames - 1, s.frames / fps,
                   s.lens_mm, s.name.c_str(), s.note.empty() ? "" : "  |  ", s.note.c_str());
    }
  }

  // Writes timeline.json and shotlist.md next to the renders.
  // `mode` and the render size say which run wrote the folder and what size its measurements refer to.
  bool write_timeline(const std::string& dir, const char* mode = "",
                      int render_w = 0, int render_h = 0) const {
    make_dirs(dir);
    film_detail::OutputLock lock(dir);
    film_detail::Publication batch;
    return lock.ok() && stage_timeline(batch, dir, mode, render_w, render_h, Json()) &&
           batch.commit();
  }

 private:
  bool stage_timeline(film_detail::Publication& batch, const std::string& dir, const char* mode,
                      int render_w, int render_h, const Json& delivery) const {
    const auto& list = batch.stage(dir + "/shotlist.md");
    const auto& timeline = batch.stage(dir + "/timeline.json");
    FILE* f = std::fopen(timeline.c_str(), "w");
    if (!f) return false;
    {
      std::fprintf(f, "{\n  \"name\": \"%s\",\n  \"mode\": \"%s\",\n  \"fps\": %.6f,\n  \"width\": %d,\n  \"height\": %d,\n  \"render_width\": %d,\n"
                      "  \"render_height\": %d,\n  \"frames\": %d,\n  \"seconds\": %.6f,\n  \"shots\": [\n",
                   json_escape(name).c_str(), mode, fps, width, height, render_w > 0 ? render_w : width, render_h > 0 ? render_h : height,
                   total_frames(), total_frames() / fps);
      for (size_t i = 0; i < shots.size(); ++i) {
        const Shot& s = shots[i];
        std::fprintf(f, "    {\"index\": %d, \"name\": \"%s\", \"start\": %d, \"end\": %d, \"frames\": %d, \"start_seconds\": %.6f, \"seconds\": %.6f, "
                        "\"lens_mm\": %.3f, \"story_start\": %.6f, \"speed\": %.6f, \"note\": \"%s\"}%s\n",
                     (int)i + 1, json_escape(s.name).c_str(), s.start, s.start + s.frames - 1, s.frames, s.start / fps, s.frames / fps,
                     s.lens_mm, s.story_start, s.speed, json_escape(s.note).c_str(), i + 1 < shots.size() ? "," : "");
      }
      std::fprintf(f, "  ],\n  \"cuts\": [");
      std::vector<int> c = cuts();
      for (size_t i = 0; i < c.size(); ++i) std::fprintf(f, "%s%d", i ? ", " : "", c[i]);
      std::fprintf(f, "]");
      if (!delivery.is_null())
        std::fprintf(f, ",\n  \"delivery\": %s", delivery.dump().c_str());
      std::fprintf(f, "\n}\n");
      bool ok = !std::ferror(f);
      if (std::fclose(f) || !ok) return false;
    }
    f = std::fopen(list.c_str(), "w");
    if (!f) return false;
    {
      std::fprintf(f, "# %s\n\n%dx%d, %s fps, %d frames, %.2f s\n\n| Shot | Frames | Time | Lens | Name | Camera and action |\n|---|---|---|---|---|---|\n",
                   name.c_str(), width, height, fps_string(fps).c_str(), total_frames(), total_frames() / fps);
      for (size_t i = 0; i < shots.size(); ++i) {
        const Shot& s = shots[i];
        std::fprintf(f, "| %d | %d-%d | %.2f-%.2f s | %.0f mm | %s | %s |\n", (int)i + 1, s.start, s.start + s.frames - 1, s.start / fps,
                     (s.start + s.frames) / fps, s.lens_mm, s.name.c_str(), s.note.c_str());
      }
      bool ok = !std::ferror(f);
      if (std::fclose(f) || !ok) return false;
    }
    return true;
  }

 public:
  static void usage(const char* argv0) {
    std::printf(
        "usage: %s [options]\n"
        "  --mode guide|preview|final   guide: clean flat colours for a motion guide. preview: small and quick. final: finished frames\n"
        "  --list                       print the shot list and stop\n"
        "  --shot 3 | 2,5-7 | name      render only these shots (numbered from 1 as in the shot list)\n"
        "  --frames A-B                 render only film frames A to B, both included (A:B leaves B out)\n"
        "  --frame N [--png FILE]       render one film frame to a PNG\n"
        "  --stills K                   render K evenly spaced stills per shot in place of video\n"
        "  --aov NAME                   with --frame: also write albedo, normal, depth, id or motion\n"
        "  --res WxH  --scale S  --spp N  --seed N  --threads N  --crf N\n"
        "  --temporal N                 final frames also use the samples of N frames on each side (0 is off)\n"
        "  --out DIR                    output folder (default renders/<film>)\n"
        "  --resume                     keep shots and frames that are already on disk\n"
        "  --regrade                    redo the look and the encode from cached frames, without rendering\n"
        "  --keep-cache | --no-cache    keep, or never write, the linear frame cache used by --resume and --regrade\n"
        "  --no-audio                   leave the soundtrack off\n",
        argv0);
  }

  bool parse(int argc, char** argv, Options& o) {
    for (int i = 1; i < argc; ++i) {
      std::string a = argv[i];
      auto next = [&]() -> std::string { return i + 1 < argc ? std::string(argv[++i]) : std::string(); };
      if (a == "--help" || a == "-h") o.help = true;
      else if (a == "--list") o.list = true;
      else if (a == "--mode") {
        std::string m = next();
        if (m == "guide") o.mode = Mode::Guide;
        else if (m == "preview") o.mode = Mode::Preview;
        else if (m == "final") o.mode = Mode::Final;
        else { std::fprintf(stderr, "lk: unknown mode '%s'\n", m.c_str()); return false; }
      } else if (a == "--shot" || a == "--shots") {
        if (!parse_shots(next(), o.shots)) return false;
      } else if (a == "--frames") {
        const std::string v = next();
        const size_t sep = v.find_first_of(":-");
        int lo, hi;
        if (!number(v.substr(0, sep), lo) ||
            (sep != std::string::npos && !number(v.substr(sep + 1), hi))) {
          std::fprintf(stderr, "lk: --frames wants A-B, A:B or one nonnegative number\n");
          return false;
        }
        if (sep == std::string::npos) hi = lo;
        if (sep == std::string::npos || v[sep] == '-') {
          if (hi == INT_MAX) return false;
          ++hi;
        }
        if (hi <= lo) {
          std::fprintf(stderr, "lk: --frames %s selects no frames\n", v.c_str());
          return false;
        }
        o.frame_lo = lo;
        o.frame_hi = hi;
      } else if (a == "--frame") {
        if (!number(next(), o.still)) {
          std::fprintf(stderr, "lk: --frame wants a nonnegative frame number\n");
          return false;
        }
      } else if (a == "--png") o.still_path = next();
      else if (a == "--stills") {
        if (!number(next(), o.stills) || o.stills == 0) {
          std::fprintf(stderr, "lk: --stills wants a positive count\n");
          return false;
        }
      } else if (a == "--aov") o.aov = next();
      else if (a == "--out") o.out = next();
      else if (a == "--res") {
        const std::string v = next();
        const size_t sep = v.find('x');
        if (sep == std::string::npos || !number(v.substr(0, sep), o.width) ||
            !number(v.substr(sep + 1), o.height) || o.width < 2 || o.height < 2) {
          std::fprintf(stderr, "lk: --res wants WxH, at least 2x2\n");
          return false;
        }
      } else if (a == "--scale") {
        const std::string v = next();
        char* end = nullptr;
        o.scale = std::strtof(v.c_str(), &end);
        if (*end || !std::isfinite(o.scale) || o.scale <= 0) return false;
      } else if (a == "--spp") {
        if (!number(next(), o.spp) || !o.spp) return false;
      } else if (a == "--threads") o.threads = std::atoi(next().c_str());
      else if (a == "--seed") {
        const std::string v = next();
        const char* end = v.data() + v.size();
        auto r = std::from_chars(v.data(), end, o.seed);
        if (r.ec != std::errc() || r.ptr != end) {
          std::fprintf(stderr, "lk: --seed wants an unsigned 32-bit number\n");
          return false;
        }
        o.seed_set = true;
      } else if (a == "--crf") o.crf = std::atoi(next().c_str());
      else if (a == "--temporal") {
        if (!number(next(), o.temporal) || o.temporal < 0 || o.temporal > 8) {
          std::fprintf(stderr, "lk: --temporal wants a number of frames from 0 to 8\n");
          return false;
        }
      }
      else if (a == "--resume") o.resume = true;
      else if (a == "--regrade") o.regrade = true;
      else if (a == "--keep-cache") o.keep_cache = true;
      else if (a == "--no-cache") o.no_cache = true;
      else if (a == "--no-audio") o.no_audio = true;
      else if (a == "--quiet") o.quiet = true;
      else { std::fprintf(stderr, "lk: unknown option '%s' (try --help)\n", a.c_str()); return false; }
    }
    return true;
  }

  int run(int argc, char** argv) {
    Options o;
    if (!parse(argc, argv, o)) return 2;
    if (o.help) { usage(argv[0]); return 0; }
    return run(o);
  }

  int run(Options o) {
    layout();
    if (shots.empty()) { std::fprintf(stderr, "lk: the film has no shots\n"); return 2; }
    if (!valid_selection(o)) {
      std::fprintf(stderr, "lk: invalid or empty selection (film frames 0..%d, shots 1..%zu)\n",
                   total_frames() - 1, shots.size());
      return 2;
    }
    if (o.regrade && !o.aov.empty()) {
      std::fprintf(stderr, "lk: --regrade has only linear RGB, no --aov buffers\n");
      return 2;
    }
    if (o.threads > 0) set_threads(o.threads);
    if (o.seed || o.seed_set) seed = o.seed;
    if (o.temporal >= 0) temporal.radius = o.temporal;
    if (o.width || o.height) {
      if (o.width < 2 || o.height < 2) return 2;
      width = o.width;
      height = o.height;
    }
    width &= ~1; height &= ~1;  // 4:2:0 video needs even sizes
    if (o.list) { print_shot_list(); return 0; }
    Quality q = quality(o.mode);
    if (o.scale > 0) q.scale = o.scale;
    if (o.spp > 0) q.spp = o.spp;
    if (!io::detail::size_ok(width, height) || !std::isfinite(q.scale) || q.scale <= 0 ||
        std::max(width, height) * q.scale > (1 << 20)) return 2;
    const int rw = render_size(width, q.scale), rh = render_size(height, q.scale);
    if (!io::detail::size_ok(rw, rh)) return 2;
    Encode enc = encode;
    if (o.crf >= 0) enc.crf = o.crf;
    if (o.mode == Mode::Preview && encode.preset == "medium") enc.preset = "veryfast";
    if (o.mode == Mode::Guide) enc.crf = std::min(enc.crf, 14);
    std::string dir = out_dir(o);
    make_dirs(dir);
    film_detail::Publication batch;
    auto publish_stills = [&]() {
      film_detail::OutputLock lock(dir);
      if (!lock.ok()) return 1;
      // A still must not relabel an existing video, including one just published by a peer.
      if (!file_exists(dir + "/timeline.json") &&
          !stage_timeline(batch, dir, mode_name(o.mode), rw, rh,
                          Json::object().set("complete", false))) return 1;
      return batch.commit() ? 0 : 1;
    };

    // One still.
    if (o.still >= 0) {
      int si = shot_of_frame(o.still);
      std::string path = o.still_path.empty() ? dir + strf("/still-f%05d.png", o.still) : o.still_path;
      if (!write_still(batch, si, o.still - shots[(size_t)si].start, o, q, path)) return 1;
      return publish_stills();
    }
    // Overlapping shot ranges must not stage the same output twice.
    std::vector<int> sel;
    std::vector<bool> selected(shots.size(), o.shots.empty());
    if (o.shots.empty()) {
      for (size_t i = 0; i < shots.size(); ++i) sel.push_back((int)i);
    } else {
      for (int si : o.shots) {
        if (!selected[(size_t)si]) sel.push_back(si);
        selected[(size_t)si] = true;
      }
    }
    // Evenly spaced stills per shot.
    if (o.stills > 0) {
      make_dirs(dir + "/stills");
      for (int si : sel) {
        const Shot& s = shots[(size_t)si];
        const int count = std::min(o.stills, s.frames);
        for (int k = 0; k < count; ++k) {
          int local = count == 1 ? s.frames / 2
                                 : (int)std::lround((double)k * (s.frames - 1) / (count - 1));
          auto path = dir + strf("/stills/shot-%02d-f%05d.png", si + 1, s.start + local);
          if (!write_still(batch, si, local, o, q, path)) return 1;
        }
      }
      return publish_stills();
    }

    Timer total;
    const bool ranged = o.frame_lo >= 0;
    const bool use_cache = (o.mode == Mode::Final || o.keep_cache) && !o.no_cache;
    auto metrics_path = [&](int si) { return dir + strf("/metrics-shot-%02d.jsonl", si + 1); };
    // Identify all dependencies before rendering, including a skip that follows
    // a cache miss in the requested order. The initial checks are provisional.
    struct Request {
      int index, lo, hi;
      std::string path;
      Json pass, key;
    };
    std::vector<Request> work, skipped;
    for (int si : sel) {
      const Shot& s = shots[(size_t)si];
      int lo = ranged ? std::max(0, o.frame_lo - s.start) : 0;
      int hi = ranged ? std::min(s.frames, o.frame_hi - s.start) : s.frames;
      if (lo >= hi) continue;
      bool whole = lo == 0 && hi == s.frames;
      std::string path = whole ? shot_file(o, si)
                               : dir + strf("/shot-%02d-f%05d-%05d.mp4", si + 1,
                                            s.start + lo, s.start + hi - 1);
      const Json pass = pass_key(si, o.mode, q);
      const Json key = clip_key(pass, enc, lo, hi);
      if (o.resume && !o.regrade && film_detail::Clip::matches(path, metrics_path(si), key)) {
        skipped.push_back({si, lo, hi, path, pass, key});
        if (!o.quiet)
          std::printf("[%s] shot %02d verified, skipping (%s)\n",
                      mode_name(o.mode), si + 1, path.c_str());
      } else {
        work.push_back({si, lo, hi, path, pass, key});
      }
    }

    // Linear frames normally checkpoint independently. When a run relies on
    // skipped clips, defer its cache writes too until those clips are verified.
    auto* cache_batch = skipped.empty() ? nullptr : &batch;
    std::vector<std::unique_ptr<film_detail::Clip>> pending(shots.size());
    for (const auto& [si, lo, hi, path, pass, key] : work) {
      const Shot& s = shots[(size_t)si];
      const bool whole = lo == 0 && hi == s.frames;
      const std::string mpath = metrics_path(si);
      std::string cache_dir = dir + strf("/cache/shot-%02d", si + 1);
      if (use_cache && !o.regrade) make_dirs(cache_dir);
      auto clip = std::make_unique<film_detail::Clip>(batch, path, mpath, key);
      std::string rows;
      std::vector<Json> previous;
      VideoWriter vw;
      if (clip->video.empty() || !vw.open(clip->video, width, height, fps, enc)) return 1;
      Timer shot_timer;
      double render_seconds = 0;
      for (int local = lo; local < hi; ++local) {
        Frame frame;
        Image display;
        PostCtx pc;
        pc.f = ctx(si, local, 0.0, o.mode);
        pc.mode = o.mode; pc.q = q; pc.out_w = width; pc.out_h = height;
        pc.seed = hash_combine(seed, (uint32_t)pc.f.frame);
        std::string cpath = cache_dir + strf("/f%06d.lkf", pc.f.frame);
        Json row;
        bool cached = (o.regrade || (o.resume && use_cache)) &&
                      restore(cpath, pass, pc.f, rw, rh, o.regrade, frame, row);
        if (cached && row.is_null()) {
          if (!legacy_metrics(mpath, pc.f, previous, row)) {
            std::fprintf(stderr, "lk: cannot reuse measurements in %s\n", mpath.c_str());
            return 1;
          }
        }
        if (cached) {
          pc.cam = evaluate(si, local, 0.0, o.mode);
        } else {
          if (o.regrade) {
            std::fprintf(stderr, "lk: --regrade needs a compatible, intact %s\n", cpath.c_str());
            return 1;
          }
          render_with_neighbours(si, local, o.mode, q, width, height, frame, &pc.cam);
          render_seconds += frame.seconds;
          if (o.mode != Mode::Guide && q.denoise && denoise) denoise(pc, frame);
        }
        finish_frame(pc, frame, display, false);
        FrameStats st = measure(frame, display);
        if (!cached) {
          row = source_metrics(pc.f, pc.cam, frame, st);
          if (use_cache) {
            Json meta = Json::object();
            meta.set("pass", pass).set("source", row);
            if (!film_detail::save_pass(cpath, frame.color, &meta, cache_batch)) {
              std::fprintf(stderr, "lk: could not save cache %s\n", cpath.c_str());
              return 1;
            }
          }
        }
        if (!vw.write(display, pc.seed, o.mode != Mode::Guide)) {
          std::fprintf(stderr, "lk: writing to ffmpeg failed\n");
          return 1;
        }
        row.set("luma_mean", st.luma_mean).set("luma_p01", st.luma_p01);
        row.set("luma_p50", st.luma_p50).set("luma_p99", st.luma_p99);
        row.set("clip_low", st.clip_low).set("clip_high", st.clip_high);
        rows += row.dump() + "\n";
        if (on_frame) on_frame(pc.f, frame, display);
        if (!o.quiet) {
          int done = local - lo + 1, left = hi - lo - done;
          double per = shot_timer.seconds() / done;
          std::printf("[%s] shot %02d %-18s frame %4d/%d (film %5d)  %6.2fs/frame  shot eta %s\n",
                      mode_name(o.mode), si + 1, s.name.c_str(), local + 1, s.frames,
                      s.start + local, per, eta(per * left).c_str());
          std::fflush(stdout);
        }
      }
      if (!vw.close() || (whole && !clip->finish(rows))) {
        std::fprintf(stderr, "lk: could not finish %s and its metrics\n", path.c_str());
        return 1;
      }
      if (!whole) clip->partial_rows = std::move(rows);
      pending[(size_t)si] = std::move(clip);
      if (!o.quiet)
        std::printf("[%s] shot %02d done: %d frames in %s (render %s) -> %s\n",
                    mode_name(o.mode), si + 1, hi - lo, eta(shot_timer.seconds()).c_str(),
                    eta(render_seconds).c_str(), path.c_str());
    }
    film_detail::OutputLock lock(dir);
    if (!lock.ok()) {
      std::fprintf(stderr, "lk: cannot lock %s for publication\n", dir.c_str());
      return 1;
    }
    // Check every skipped selection at its original bounds before merging any
    // rows, returning from a range, or deciding whether a master can be joined.
    std::vector<Json> verified(shots.size());
    for (const auto& request : skipped) {
      const int si = request.index;
      if (!film_detail::Clip::matches(request.path, metrics_path(si), request.key,
                                      &verified[(size_t)si])) {
        std::fprintf(stderr, "lk: resumed shot %d changed during rendering\n", si + 1);
        return 1;
      }
    }
    for (size_t i = 0; i < pending.size(); ++i) {
      if (!pending[i]) continue;
      if (!pending[i]->partial_rows.empty() && !pending[i]->merge(metrics_path((int)i))) {
        std::fprintf(stderr, "lk: cannot merge measurements for shot %zu\n", i + 1);
        return 1;
      }
    }

    // Only unselected shots still need checking for assembly.
    std::vector<std::string> parts;
    Json clips = Json::array();
    bool all = !ranged;
    for (size_t i = 0; all && i < shots.size(); ++i) {
      if (pending[i]) {
        parts.push_back(pending[i]->video);
        clips.push(pending[i]->files);
      } else {
        const std::string path = shot_file(o, (int)i);
        if (!selected[i]) {
          const Json key = clip_key(pass_key((int)i, o.mode, q), enc, 0, shots[i].frames);
          all = film_detail::Clip::matches(path, metrics_path((int)i), key, &verified[i]);
        }
        parts.push_back(path);
        clips.push(verified[i]);
      }
    }

    // A skip does not own an incompatible, unselected shot. In particular a
    // stale worker cannot replace a newer complete timeline with a partial one
    // when it did no work. Matching full sets may still rebuild the master.
    if (work.empty() && !all && file_exists(dir + "/timeline.json")) return 0;

    // A partial publication leaves any old movie on disk for recovery but
    // withdraws it from review. A complete one identifies exactly what was joined.
    Json delivery = Json::object();
    delivery.set("complete", all);
    const std::string out = film_file(o);
    if (all) {
      const bool with_audio = score && o.mode != Mode::Guide && !o.no_audio;
      const auto& movie = batch.stage(out, ".part.mp4");
      film_detail::PendingFile silent(out, ".silent.part.mp4");
      if (!concat_videos(parts, with_audio ? silent.tmp : movie)) {
        std::fprintf(stderr, "lk: joining the shots failed\n");
        return 1;
      }
      if (with_audio) {
        const auto& wav = batch.stage(dir + "/" + safe(name) + ".wav", ".part.wav");
        std::string soundtrack;
        if (!wav.empty() && score(wav)) soundtrack = film_detail::fingerprint(wav);
        if (soundtrack.empty() || !mux_audio(silent.tmp, wav, movie)) {
          std::fprintf(stderr, "lk: soundtrack failed, no new film published\n");
          return 3;
        }
        delivery.set("wav", soundtrack);
      }
      const auto video = film_detail::fingerprint(movie);
      if (video.empty()) return 1;
      delivery.set("video", video).set("audio", with_audio).set("shots", clips);
    }
    if (!stage_timeline(batch, dir, mode_name(o.mode), rw, rh, delivery) || !batch.commit()) {
      std::fprintf(stderr, "lk: could not publish the render in %s\n", dir.c_str());
      return 1;
    }
    if (!o.quiet && all) {
      std::printf("[%s] film: %s  (%d frames, %.2f s, made in %s)\n", mode_name(o.mode),
                  out.c_str(), total_frames(), total_frames() / fps, eta(total.seconds()).c_str());
    } else if (!o.quiet) {
      const auto reason = ranged ? "frame range rendered" : "some shots are still missing";
      std::printf("[%s] %s; the film is joined once every shot has been rendered whole\n",
                  mode_name(o.mode), reason);
    }
    return 0;
  }

 private:
  bool built_ = false;
  // Rendered neighbours of the frame in hand, by frame number inside the shot (render_with_neighbours).
  std::map<int, std::unique_ptr<temporal::Source>> near_;
  std::string near_id_;  // what they were rendered as: render size and pass_key
  static int render_size(int size, float scale) {
    return std::max(2, 2 * (int)std::lround(size * scale * 0.5));
  }
  Json pass_key(int si, Mode mode, const Quality& q) const {
    const Shot& s = shots[(size_t)si];
    Json key = Json::object();
    key.set("film", name).set("kit", kit).set("scene", scene_revision).set("mode", mode_name(mode));
    key.set("width", width).set("height", height).set("fps", fps).set("seed", seed);
    key.set("shot", si + 1).set("name", s.name).set("start", s.start).set("frames", s.frames);
    key.set("story", s.story_start).set("speed", s.speed).set("lens", s.lens_mm);
    key.set("shutter", s.shutter_deg >= 0 ? s.shutter_deg : shutter_deg);
    key.set("scale", q.scale).set("spp", q.spp).set("max_depth", q.max_depth);
    key.set("motion_blur", q.motion_blur).set("depth_of_field", q.depth_of_field);
    key.set("denoise", q.denoise && bool(denoise)).set("clamp", q.clamp_indirect);
    key.set("adaptive", q.adaptive).set("noise", q.noise_target).set("min_spp", q.min_spp);
    if (q.streak > 1) key.set("streak", q.streak).set("streak_px", q.streak_px);
    // Only when the step is on, so that passes saved before it existed stay usable.
    if (mode == Mode::Final && temporal.radius > 0) {
      key.set("temporal", temporal.radius).set("temporal_tolerance", temporal.tolerance);
      key.set("temporal_floor", temporal.floor).set("temporal_depth", temporal.depth_tolerance);
      key.set("temporal_trail", temporal.trail).set("temporal_streak", temporal.streak).set("temporal_smooth", temporal.smooth);
    }
    return key;
  }
  Json clip_key(const Json& pass, const Encode& enc, int lo, int hi) const {
    Json key = Json::object();
    key.set("pass", pass).set("lo", lo).set("hi", hi).set("look", kit_look).set("grade", grade_revision);
    key.set("codec", enc.codec).set("crf", enc.crf).set("preset", enc.preset);
    key.set("pix_fmt", enc.pix_fmt).set("extra", enc.extra).set("colour", "bt709-tv");
    return key;
  }

  static bool matches_frame(const Json& row, const FrameCtx& f) {
    return row["frame"].number(-1) == f.frame && row["shot"].number(-1) == f.shot + 1 &&
           row["local"].number(-1) == f.local &&
           std::fabs(row["story"].number(INF) - f.story) <= 0.0000051;
  }

  static bool restore(const std::string& path, const Json& pass, const FrameCtx& f,
                      int w, int h, bool allow_legacy, Frame& frame, Json& row) {
    Json meta;
    if (!film_detail::load_pass(path, frame.color, meta, w, h)) return false;
    if (meta.is_null()) {
      if (!allow_legacy) return false;
    } else {
      if (meta["pass"].dump() != pass.dump() || !matches_frame(meta["source"], f))
        return false;
      row = meta["source"];
      frame.seconds = row["render_s"].number();
    }
    frame.w = w;
    frame.h = h;
    return true;
  }

  // Only an explicit --regrade can import an untagged LKF1. Never guess its geometry
  // from RGB or from another frame. Keep any matching measurements from the original run.
  static bool legacy_metrics(const std::string& path, const FrameCtx& f,
                             std::vector<Json>& previous, Json& row) {
    if (previous.empty() && file_exists(path) && !Json::load_lines(path, previous)) return false;
    for (auto it = previous.rbegin(); it != previous.rend(); ++it) {
      if ((*it)["local"].number(-1) != f.local) continue;
      if (!matches_frame(*it, f)) return false;
      row = *it;
      return true;
    }
    row = Json::object();
    row.set("frame", f.frame).set("shot", f.shot + 1).set("local", f.local).set("story", f.story);
    return true;
  }
  void ensure_built() {
    if (built_) return;
    built_ = true;
    if (build) build(scene);
  }
  static std::string safe(const std::string& s) {
    std::string r;
    for (unsigned char c : s)
      r += ((c < 128 && std::isalnum(c)) || c == '-' || c == '_') ? (char)c : '-';
    return r.empty() ? "x" : r;
  }
  static std::string eta(double seconds) {
    if (seconds < 90) return strf("%.0fs", seconds);
    if (seconds < 5400) return strf("%.1fm", seconds / 60);
    return strf("%.1fh", seconds / 3600);
  }
  static bool number(const std::string& text, int& value) {
    const char* end = text.data() + text.size();
    auto r = std::from_chars(text.data(), end, value);
    return r.ec == std::errc() && r.ptr == end && value >= 0 && text.front() != '-';
  }

  bool parse_shots(const std::string& spec, std::vector<int>& out) {
    size_t pos = 0;
    while (pos <= spec.size()) {
      size_t comma = spec.find(',', pos);
      std::string tok = spec.substr(pos, comma - pos);
      pos = comma == std::string::npos ? spec.size() + 1 : comma + 1;
      if (tok.empty()) {
        std::fprintf(stderr, "lk: --shot needs a nonempty selection\n");
        return false;
      }
      if (tok.find_first_not_of("0123456789-") == std::string::npos) {
        size_t dash = tok.find('-');
        int first, last;
        if (!number(tok.substr(0, dash), first) ||
            !number(dash == std::string::npos ? tok : tok.substr(dash + 1), last) ||
            first < 1 || last < first || (size_t)last > shots.size()) {
          std::fprintf(stderr, "lk: invalid shot selection '%s' (1..%zu)\n",
                       tok.c_str(), shots.size());
          return false;
        }
        for (int i = first - 1; i < last; ++i) out.push_back(i);
      } else {
        const size_t before = out.size();
        for (size_t i = 0; i < shots.size(); ++i)
          if (shots[i].name.find(tok) != std::string::npos) out.push_back((int)i);
        if (out.size() == before) {
          std::fprintf(stderr, "lk: no shot is named like '%s'\n", tok.c_str());
          return false;
        }
      }
    }
    return true;
  }

  bool valid_selection(const Options& o) const {
    const bool ranged = o.frame_lo != -1 || o.frame_hi != -1;
    const int total = total_frames();
    if (o.still < -1 || o.still >= total || o.stills < 0 ||
        (o.still >= 0) + (o.stills > 0) + ranged > 1 ||
        (ranged && (o.frame_lo < 0 || o.frame_hi <= o.frame_lo || o.frame_hi > total)))
      return false;
    bool selected = o.shots.empty();
    for (int i : o.shots) {
      if (i < 0 || (size_t)i >= shots.size()) return false;
      const Shot& s = shots[(size_t)i];
      if (ranged) selected |= o.frame_lo < s.start + s.frames && o.frame_hi > s.start;
      else selected |= o.still < 0 || shot_of_frame(o.still) == i;
    }
    return selected;
  }
  bool write_still(film_detail::Publication& batch, int si, int local, const Options& o,
                   const Quality& q, const std::string& path) {
    Frame frame;
    Image display;
    Camera cam;
    PostCtx pc;
    pc.f = ctx(si, local, 0.0, o.mode);
    if (o.regrade) {
      std::string pass = out_dir(o) + strf("/cache/shot-%02d/f%06d.lkf", si + 1, pc.f.frame);
      Json row;
      if (!restore(pass, pass_key(si, o.mode, q), pc.f, render_size(width, q.scale),
                   render_size(height, q.scale), true, frame, row)) {
        std::fprintf(stderr, "lk: --regrade needs a compatible, intact %s\n", pass.c_str());
        return false;
      }
      cam = evaluate(si, local, 0.0, o.mode);
    } else {
      render_with_neighbours(si, local, o.mode, q, width, height, frame, &cam);
    }
    pc.mode = o.mode; pc.q = q; pc.out_w = width; pc.out_h = height; pc.cam = cam;
    pc.seed = hash_combine(seed, (uint32_t)(shots[(size_t)si].start + local));
    Frame raw;
    if (!o.aov.empty()) raw = frame;
    finish_frame(pc, frame, display, !o.regrade);
    make_dirs(dir_of(path));
    std::vector<uint8_t> bytes = quantize_rgb8(display, pc.seed, o.mode != Mode::Guide);
    if (!write_png_rgb8(batch.stage(path), bytes.data(), display.w, display.h)) {
      std::fprintf(stderr, "lk: could not write %s\n", path.c_str());
      return false;
    }
    FrameStats st = measure(frame, display);
    if (!o.quiet)
      std::printf("[%s] still: shot %02d frame %d (film %d) %dx%d (rendered %dx%d) in %.2fs  %.1f M rays  luma mean %.3f p99 %.3f  -> %s\n",
                  mode_name(o.mode), si + 1, local, shots[(size_t)si].start + local, display.w, display.h, frame.w, frame.h, frame.seconds,
                  (double)frame.rays / 1e6, st.luma_mean, st.luma_p99, path.c_str());
    return o.aov.empty() || write_aov(batch, raw, o.aov, path);
  }
  // Writes a viewable picture of one of the frame's guide buffers next to the still.
  bool write_aov(film_detail::Publication& batch, const Frame& frame, const std::string& which,
                 const std::string& still_path) const {
    Image vis(frame.w, frame.h, 3);
    float dmax = 0;
    if (which == "depth")
      for (int y = 0; y < frame.h; ++y)
        for (int x = 0; x < frame.w; ++x) {
          float d = frame.depth.at(x, y);
          if (std::isfinite(d)) dmax = std::max(dmax, d);
        }
    for (int y = 0; y < frame.h; ++y)
      for (int x = 0; x < frame.w; ++x) {
        Vec3 c(0);
        if (which == "albedo") c = srgb_encode(frame.albedo.rgb(x, y));
        else if (which == "normal") c = frame.normal.rgb(x, y) * 0.5f + Vec3(0.5f);
        else if (which == "depth") { float d = frame.depth.at(x, y); c = Vec3(std::isfinite(d) && dmax > 0 ? 1.0f - d / dmax : 0.0f); }
        else if (which == "id") { int id = (int)frame.id.at(x, y); c = id > 0 ? hsv(hash01((uint32_t)id, 77u), 0.65f, 0.95f) : Vec3(0); }
        else if (which == "motion") { const float* m = frame.motion.px(x, y); c = Vec3(0.5f + m[0] * 0.05f, 0.5f + m[1] * 0.05f, 0.5f); }
        vis.set(x, y, c);
      }
    auto path = std::filesystem::path(still_path).replace_extension("." + which + ".png");
    return write_png(batch.stage(path.string()), vis, false);
  }
  // Store only measurements that come from the render. A grade can change every display
  // statistic, but it cannot recover the ID and depth buffers from linear RGB.
  Json source_metrics(const FrameCtx& f, const Camera& cam, const Frame& frame,
                      const FrameStats& st) const {
    Json row = Json::object();
    row.set("frame", f.frame).set("shot", f.shot + 1).set("local", f.local);
    row.set("story", f.story).set("render_s", frame.seconds);
    double depth_min = -1;
    for (float d : frame.depth.d)
      if (d > 0 && d < INF && (depth_min < 0 || d < depth_min)) depth_min = d;
    row.set("depth_min", depth_min);
    Json camera = Json::object();
    camera.set("pos", Json::array().push(cam.pos.x).push(cam.pos.y).push(cam.pos.z));
    camera.set("target", Json::array().push(cam.target.x).push(cam.target.y).push(cam.target.z));
    camera.set("focal_mm", cam.focal_mm).set("sensor_mm", cam.sensor_mm).set("roll", cam.roll);
    camera.set("fstop", cam.fstop).set("focus", cam.focus_distance());
    row.set("cam", camera);

    // Objects that share a name are reported together.
    std::map<std::string, ObjectStat> by_name;
    std::map<std::string, Aabb> world_box;
    for (const auto& kv : st.objects) {
      size_t id = (size_t)kv.first;
      std::string nm;
      if (id < scene.objects.size()) {
        const Object& ob = scene.objects[id];
        nm = ob.name;
        if (!nm.empty() && ob.mesh >= 0 && (size_t)ob.mesh < scene.meshes.size())
          world_box[nm].grow(xf_aabb(ob.xf, scene.meshes[(size_t)ob.mesh]->bounds()));
      } else if (id - scene.objects.size() < scene.implicits.size()) {
        nm = scene.implicits[id - scene.objects.size()].name;
      }
      if (nm.empty()) continue;
      ObjectStat& o = by_name[nm];
      o.px += kv.second.px;
      o.x0 = std::min(o.x0, kv.second.x0); o.y0 = std::min(o.y0, kv.second.y0);
      o.x1 = std::max(o.x1, kv.second.x1); o.y1 = std::max(o.y1, kv.second.y1);
    }
    Json objects = Json::object();
    const double fw = frame.id.w, fh = frame.id.h;
    for (const auto& kv : by_name) {
      const ObjectStat& o = kv.second;
      Json box = Json::array();
      box.push(o.x0 / fw).push(o.y0 / fh).push((o.x1 + 1) / fw).push((o.y1 + 1) / fh);
      Json item = Json::object();
      item.set("area", o.px / (fw * fh)).set("box", box);
      auto wb = world_box.find(kv.first);
      if (wb != world_box.end() && !wb->second.empty())
        item.set("dist", distance(cam.pos, wb->second.centre()));
      objects.set(kv.first, std::move(item));
    }
    row.set("objects", std::move(objects));
    return row;
  }
};

}  // namespace lk
