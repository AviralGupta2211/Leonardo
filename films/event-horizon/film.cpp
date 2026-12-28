// event-horizon: a black hole and its accretion disk in four shots, ending on a title.
// Every pixel comes from kit/blackhole.h (curved light paths, not a screen warp), the look from
// kit/post.h, the title from kit/gfx2d.h's built-in font and every audio sample from kit/audio.h.
//
// Lengths are in Schwarzschild radii: the hole sits at the origin with rs = 1 m, its disk in the XZ
// plane. Build and run from the repository root:
//   g++ -std=c++17 -O3 -march=native -ffp-contract=off -pthread -I films films/event-horizon/film.cpp -o films/build/event-horizon
//   ./films/build/event-horizon --mode preview
#include "kit/anim.h"
#include "kit/audio.h"
#include "kit/blackhole.h"
#include "kit/film.h"
#include "kit/gfx2d.h"
#include "kit/post.h"

using namespace lk;
namespace au = lk::audio;
namespace g2 = lk::g2d;

// ---------------------------------------------------------------------------------------------
// The edit, in seconds. The score is cut to the same numbers.
// ---------------------------------------------------------------------------------------------
static const double kDrift = 4.25, kRise = 4.75, kSkim = 5.0, kTitle = 5.75;
static const double kCutRise = kDrift, kCutSkim = kDrift + kRise, kCutTitle = kDrift + kRise + kSkim;
static const double kTotal = kDrift + kRise + kSkim + kTitle;
static const double kTitleIn = 1.0;                    // seconds into the last shot at which the title begins
static const double kHit = kCutTitle + kTitleIn;       // the low hit lands on the first letters
static const double kFadeIn = 0.9, kFadeOut = 1.0;     // picture fades at the head and tail of the film

// ---------------------------------------------------------------------------------------------
// Camera
// ---------------------------------------------------------------------------------------------
// The camera rides a sphere of radius r around the hole (azimuth and elevation in degrees) and is
// aimed so that the hole sits off the centre of the frame by (ox, oy), given as tangents of the
// angle: +ox puts the hole right of centre, +oy above it. Every argument is a smooth function of
// shot time, so the move has no state and no wobble: a heavy craft on a slow, committed line.
static void aim(Camera& cam, float r, float az_deg, float el_deg, float ox, float oy) {
  cam.pos = orbit(Vec3(0), r, radians(az_deg), radians(el_deg));
  Vec3 fwd = normalize(-cam.pos);
  Vec3 right = normalize(cross(fwd, Vec3(0, 1, 0)));
  Vec3 up = cross(right, fwd);
  cam.target = (right * (-ox) + up * (-oy)) * r;
  cam.up = Vec3(0, 1, 0);
}

// ---------------------------------------------------------------------------------------------
// Work-around for a fault in the kit's disk (see README, "Kit bugs")
// ---------------------------------------------------------------------------------------------
// Rays that run almost parallel to the disk plane meet it far outside the disk, where one pixel
// covers so much of the plane that the kit's footprint filter still finds a trace of disk in it,
// and lights it with a Doppler gain worked out for the disk's rim. Seen from far away that is a
// one-pixel blue line along the plane's horizon on the approaching side; seen from inside the plane
// it is a hairline right across the frame. Nothing but sky can be out there. So the frame is
// rendered without the disk, the disk is rendered only in a window around the hole (the same
// camera with a longer lens and a lens shift, which is exactly a crop), and the window is laid in
// out to `outer_deg` from the hole, blended from `inner_deg`. Both angles must lie outside the
// disk's image, where the two passes agree.
static void render_disk_in_window(const bh::Config& hole, const RenderJob& job, Frame& frame, float inner_deg, float outer_deg) {
  bh::Config sky = hole;
  sky.disk.on = false;
  bh::render(sky, job, frame);
  const int W = job.width, H = job.height;
  const float aspect = (float)W / (float)H;
  const float half_w = job.cam.sensor_mm / (2.0f * job.cam.focal_mm), half_h = half_w / aspect;
  Vec3 right, up, fwd;
  job.cam.basis(right, up, fwd);
  const Vec3 to_hole = normalize(hole.center - job.cam.pos);
  const float cx = (dot(to_hole, right) / dot(to_hole, fwd) / half_w + 1.0f) * 0.5f * (float)W;
  const float cy = (1.0f - dot(to_hole, up) / dot(to_hole, fwd) / half_h) * 0.5f * (float)H;
  const float rad = std::tan(radians(outer_deg + 0.6f)) / (2.0f * half_w / (float)W) + 4.0f;
  const int x0 = clampi((int)std::floor(cx - rad), 0, W - 2), x1 = clampi((int)std::ceil(cx + rad), x0 + 2, W);
  const int y0 = clampi((int)std::floor(cy - rad), 0, H - 2), y1 = clampi((int)std::ceil(cy + rad), y0 + 2, H);
  const int w = x1 - x0, h = y1 - y0;
  RenderJob win = job;
  win.width = w;
  win.height = h;
  for (Camera* c : {&win.cam, &win.cam_end}) {
    c->focal_mm = c->focal_mm * (float)W / (float)w;
    c->shift = Vec2(0.5f + (float)(2 * x0 - W) / (float)(2 * w), 0.5f + (float)(2 * y0 - H) / (float)(2 * h));
  }
  Frame near;
  bh::render(hole, win, near);
  const float c0 = std::cos(radians(inner_deg)), c1 = std::cos(radians(outer_deg));
  parallel_for(0, h, [&](int j, int) {
    for (int i = 0; i < w; ++i) {
      int x = x0 + i, y = y0 + j;
      Vec3 d = job.cam.ray(((float)x + 0.5f) / (float)W, ((float)y + 0.5f) / (float)H, aspect).d;
      float k = 1.0f - ease::smooth((c0 - dot(d, to_hole)) / (c0 - c1));  // 1 at the hole, 0 beyond outer_deg
      if (k <= 0) continue;
      frame.color.set(x, y, lerp(frame.color.rgb(x, y), near.color.rgb(i, j), k));
      frame.half_a.set(x, y, lerp(frame.half_a.rgb(x, y), near.half_a.rgb(i, j), k));
      frame.half_b.set(x, y, lerp(frame.half_b.rgb(x, y), near.half_b.rgb(i, j), k));
      frame.albedo.set(x, y, lerp(frame.albedo.rgb(x, y), near.albedo.rgb(i, j), k));
      if (k > 0.5f) {
        frame.id.at(x, y) = near.id.at(i, j);
        frame.depth.at(x, y) = near.depth.at(i, j);
        frame.normal.set(x, y, near.normal.rgb(i, j));
      }
    }
  }, 8);
  frame.rays += near.rays;
}

// ---------------------------------------------------------------------------------------------
// Grain and title, applied after the kit's look so the title sits under the same grain as the picture
// ---------------------------------------------------------------------------------------------
// The grain of post.h's grade_frame, lifted out so it can run after the title is laid in.
static void add_grain(Image& img, float amount, float size, float chroma, uint32_t seed, uint32_t frame) {
  if (amount <= 0) return;
  const Image noise = post::grain_field(img.w, img.h, size * (float)img.h / 1080.0f, seed, frame);
  const float cm = saturate(chroma), mono = (1.0f - cm) / std::sqrt(3.0f);
  const float k0 = amount / std::sqrt(sqr(1.0f - cm) + cm * cm + 2.0f * cm * (1.0f - cm) / std::sqrt(3.0f));
  parallel_for(0, img.h, [&](int y, int) {
    float* p = img.px(0, y);
    const float* g = noise.px(0, y);
    for (int x = 0; x < img.w; ++x, p += 3, g += 3) {
      float l = saturate(luminance(Vec3(p[0], p[1], p[2])));
      float k = k0 * (0.25f + 3.0f * l * (1.0f - l));  // full at mid grey, a quarter at black and white
      float shared = (g[0] + g[1] + g[2]) * mono;
      for (int c = 0; c < 3; ++c) p[c] = saturate(p[c] + k * (shared + cm * g[c]));
    }
  }, 16);
}

// EVENT HORIZON and its smaller line on the lower third. t is seconds since the title began.
// The letters arrive from the middle outwards while the tracking opens by a hair for as long as
// the card is up, so the type is never quite still: it drifts like everything else in the film.
static void draw_title(Image& display, double t) {
  if (t <= 0) return;
  const float W = (float)display.w, H = (float)display.h;
  g2::Canvas cv(display.w, display.h);
  const g2::Color ink = g2::Color::display(0.97f, 0.94f, 0.89f);

  const float drift = ease::out_quad(span(t, 0.0, 5.0));
  g2::TextStyle ts(g2::Font::builtin(0.072f), 0.086f * H, lerp(0.44f, 0.50f, drift), g2::Align::Center);
  g2::TextLayout title = g2::layout_text("EVENT  HORIZON", ts);
  const Vec2 at(0.5f * W, 0.805f * H);
  const float mid = 0.5f * (float)(title.inked - 1);
  const float tol = cv.user_tolerance();
  // A soft halo first, as a lens would throw around bright type.
  g2::Path whole;
  float lit = 0;
  std::vector<float> alpha(title.glyphs.size(), 0.0f);
  for (size_t i = 0; i < title.glyphs.size(); ++i) {
    if (title.glyphs[i].ink < 0) continue;
    double delay = 0.055 * std::fabs((float)title.glyphs[i].ink - mid);
    alpha[i] = ease::smooth(span(t, delay, delay + 1.0));
    lit = std::max(lit, alpha[i]);
  }
  for (size_t i = 0; i < title.glyphs.size(); ++i)
    if (alpha[i] > 0.5f) whole.add(g2::glyph_path(title, i, tol));
  cv.save();
  cv.translate(at.x, at.y);
  cv.soft_shape(whole, ink.faded(0.18f * lit), 0.011f * H, Vec2(0, 0), g2::Blend::Add);
  for (size_t i = 0; i < title.glyphs.size(); ++i)
    if (alpha[i] > 0) cv.fill(g2::glyph_path(title, i, tol), ink.faded(alpha[i]));
  cv.restore();

  float sub_a = ease::smooth(span(t, 0.8, 1.6));
  if (sub_a > 0) {
    g2::TextStyle ss(g2::Font::builtin(0.085f), 0.034f * H, lerp(0.30f, 0.33f, drift), g2::Align::Center);
    g2::draw_text(cv, "every pixel computed in C++", Vec2(0.5f * W, 0.892f * H), ss, ink.faded(0.72f * sub_a));
  }
  g2::over(display, cv);
}

// ---------------------------------------------------------------------------------------------
// Sound: a deep drone that evolves, a swell into the close pass, a low hit on the title
// ---------------------------------------------------------------------------------------------
static void envelope(au::Buffer& b, const std::function<float(double)>& env) {
  for (size_t i = 0; i < b.size(); ++i) {
    float g = env((double)i / au::RATE_D);
    b.l[i] *= g;
    b.r[i] *= g;
  }
}

static bool write_score(const std::string& wav) {
  const double T = kTotal;
  au::Mixer mix(T);
  // Two shapes shared by several voices. `open` is the long arc of the film: quiet in the wide
  // shot, fuller from the rise on. `breath` is the held breath before the hit: everything pulls
  // back over the last half second before the title, so the hit lands in near silence.
  auto open = [](double t) { return 0.55f + 0.45f * ease::smooth(span(t, kCutRise - 1.0, kCutSkim)); };
  auto breath = [](double t) { return 1.0f - ease::smooth(span(t, kCutTitle - 0.7, kHit - 0.08)); };

  // The bed: a dark drone on D1 for the whole film, back at two thirds of its level under the title.
  au::Buffer bed = au::drone(T + 1.0, 36.71f, 0.30f, 11);
  envelope(bed, [&](double t) { return open(t) * (0.18f + 0.82f * breath(t) + 0.50f * ease::smooth(span(t, kHit, kHit + 1.5))); });
  mix.add("bed", bed, 0.0, -5.0f);

  // Sub-bass: two sines a third of a hertz apart, so the floor beats once every three seconds,
  // and a fifth that only comes up with the swell. Mono, as sub-bass should be.
  au::Buffer sub = au::Buffer::seconds(T);
  for (size_t i = 0; i < sub.size(); ++i) {
    double t = (double)i / au::RATE_D;
    double swell = ease::smooth(span(t, kCutSkim - 3.0, kCutSkim + 1.2)) * (1.0f - ease::smooth(span(t, kCutSkim + 3.2, kCutTitle + 0.2)));
    double s = 0.60 * std::sin(au::TAU_D * 36.71 * t) + 0.40 * std::sin(au::TAU_D * 37.04 * t + 1.0) + 0.45 * swell * std::sin(au::TAU_D * 55.0 * t);
    double env = ease::smooth(span(t, 0.0, 3.5)) * (0.55 + 0.45 * swell) * (0.12 + 0.88 * breath(t) + 0.45 * ease::smooth(span(t, kHit, kHit + 1.0)));
    sub.l[i] = sub.r[i] = (float)(0.7 * s * env);
  }
  mix.add("sub", sub, 0.0, -9.0f);

  // A second voice an octave up enters with the rise: the picture opens, so the sound does.
  au::Buffer air = au::drone(T - kCutRise + 1.5, 73.42f, 0.22f, 23);
  envelope(air, [&](double t) { return ease::smooth(span(t, 0.0, 3.5)) * (0.25f + 0.75f * breath(t + kCutRise - 0.5)); });
  mix.add("air", air, kCutRise - 0.5, -11.0f);

  // The swell into the close pass: a brighter drone on the fifth and a rumble, both rising from
  // two and a half seconds before the cut, cresting in the pass and gone before the title.
  auto crest = [](double t) { return ease::in_quad(span(t, 0.0, 3.6)) * (1.0f - ease::smooth(span(t, 5.2, 7.5))); };
  au::Buffer swell = au::drone(8.6, 55.0f, 0.50f, 31);
  envelope(swell, crest);
  mix.add("swell", swell, kCutSkim - 2.6, -3.5f);
  au::Buffer rum = au::rumble(8.6, 42.0f, 0.35f, 41);
  envelope(rum, crest);
  mix.add("rumble", rum, kCutSkim - 2.6, -5.0f);

  // The hit: a boom and a falling sub under the first letters, into a very long, dark reverb.
  // The boom's crack is filtered off (two low-passes, 24 dB an octave above 600 Hz): this is a
  // weight landing, not a strike.
  au::Buffer boom = au::boom(6.0, 36.0f, 0.10f, 51);
  au::filter(boom, au::Biquad::lowpass(600));
  au::filter(boom, au::Biquad::lowpass(600));
  mix.add("hit", boom, kHit, -2.0f);
  mix.add("hit", au::sub_drop(4.5, 58.0f, 0.20f, 52), kHit, -6.5f);
  // What the hit leaves behind: an open fifth, held low under the title.
  au::Buffer tone = au::pad(T - kHit + 0.5, 73.42f, 0.12f, 61);
  tone.mix(au::pad(T - kHit + 0.5, 110.0f, 0.10f, 62), 0.0, 0.6f);
  envelope(tone, [](double t) { return ease::smooth(span(t, 0.0, 1.2)); });
  mix.add("tone", tone, kHit, -11.0f);

  mix.send("hit", -4.0f).send("tone", -6.0f).send("swell", -12.0f).send("air", -10.0f);
  mix.reverb.decay = 7.5f;
  mix.reverb.size = 1.6f;
  mix.reverb.damp_hz = 2200;
  mix.reverb.hf_ratio = 0.3f;
  mix.reverb.predelay = 0.04f;
  mix.reverb.low_cut_hz = 70;
  mix.reverb_return_db = -1.0f;
  mix.fade(1.2, 1.3);
  bool ok = mix.render(wav);
  std::printf("[score] %s\n", mix.summary().c_str());
  return ok;
}

// ---------------------------------------------------------------------------------------------
int main(int argc, char** argv) {
  // A review aid: `event-horizon --score out.wav` writes the soundtrack alone.
  if (argc == 3 && std::string(argv[1]) == "--score") return write_score(argv[2]) ? 0 : 1;
  Film film("event-horizon", 1920, 804, 24);
  // What a saved frame of this film is: raise it with any change to this file that can alter a
  // rendered frame, so that frames saved before are rendered again and never taken for current.
  film.scene_revision = "1";

  // The hole. The kit's defaults are already a film disk: 5,800 K at the inner edge cooling
  // outwards, with Doppler and redshift at 0.6 of their physical strength so the approaching side
  // is clearly brighter and whiter without the receding side going dark.
  bh::Config hole;
  hole.disk.relativity = 0.6f;
  hole.fps = (float)film.fps;
  // The sky. The pole of the galactic band is chosen so that the band crosses the frame behind the
  // hole on a rising diagonal in every shot (all four look roughly down -Z).
  hole.stars.band_normal = Vec3(-0.50f, 0.85f, -0.15f);
  hole.stars.band = 1.0f;
  film.render = [hole, &film](const RenderJob& job, Frame& frame) {
    int shot = film.shot_of_frame(job.frame);
    const float dist = length(job.cam.pos - hole.center);
    const float height = std::min(std::fabs(job.cam.pos.y - hole.center.y), std::fabs(job.cam_end.pos.y - hole.center.y));
    if (job.mode != Mode::Guide && shot == 0) {
      // The wide shot: the disk ends under five degrees from the hole.
      render_disk_in_window(hole, job, frame, 6.0f, 8.0f);
    } else if (job.mode != Mode::Guide && shot == 1 && height < 0.6f * hole.rs) {
      // The few frames of the rise in which the camera passes through the disk plane.
      float rim = degrees(std::asin(std::min(1.0f, hole.disk.r_out * hole.rs / dist)));
      render_disk_in_window(hole, job, frame, rim + 0.2f, rim + 0.8f);
    } else {
      bh::render(hole, job, frame);
    }
  };

  // The black hole renderer does not read the scene, but it writes object id 1 for the disk. One
  // empty object with a name makes the driver's per-frame measurements report where the disk is.
  film.build = [](Scene& s) {
    Object disk;
    disk.name = "disk";
    s.objects.push_back(disk);
  };

  // The black hole renderer is exact per sample and has no Monte Carlo noise worth cleaning, and
  // a denoiser would eat the stars: every mode runs without one.
  film.preview_q.denoise = false;
  film.preview_q.spp = 9;
  film.final_q.denoise = false;
  film.final_q.scale = 1.0f;
  film.final_q.spp = 9;  // a full 3 by 3 grid of samples in every pixel

  // 1. Wide. The hole is small, right of centre, among the stars. A steady radial drift in and a
  //    slow pan: constant speed, because a heavy craft that is already under way does not ease.
  film.shot("01-drift", kDrift, [](const FrameCtx& f, Scene&, Camera& cam) {
    float u = (float)f.u;
    aim(cam, lerp(190.0f, 142.0f, u), lerp(-5.0f, -2.0f, u), lerp(8.0f, 7.0f, u), lerp(0.20f, 0.11f, u), 0.02f);
  }).lens(35).describe("Very wide: the hole small among the stars, right of centre. Steady drift in from 190 to 142 rs with a slow pan.");

  // 2. The rise. From a degree and a half under the disk plane, through it, to nine and a half
  //    above: at the plane the picture is symmetric, then the far side unfolds over the shadow.
  film.shot("02-rise", kRise, [](const FrameCtx& f, Scene&, Camera& cam) {
    float u = (float)f.u;
    float e = lerp(u, ease::smoother(u), 0.55f);  // moving at the cut, quickest through the plane, still moving at the end
    // The kit's disk has no thickness, so at the instant the camera is in its plane the disk's edge
    // is thinner than a pixel and blinks out for one frame. The path steps over that instant: the
    // start is tuned so the crossing falls at frame 24.75 of the shot, while the shutter is closed,
    // and 0.045 degrees is added on whichever side of the plane the camera is. The two sides are
    // mirror images and the step is the size of one frame's travel, so nothing shows.
    float el = lerp(-1.534f, 9.5f, e);
    el += el >= 0 ? 0.045f : -0.045f;
    aim(cam, lerp(47.0f, 43.0f, u), lerp(9.0f, 13.0f, u), el, 0.0f, lerp(0.0f, -0.012f, u));
  }).lens(50).describe("Full view. The camera rises through the disk plane, -1.5 to +9.5 degrees, and the lensed far side unfolds over the shadow.");

  // 3. The close pass. A low arc over the outer disk against the flow, hole on the right third.
  film.shot("03-skim", kSkim, [](const FrameCtx& f, Scene&, Camera& cam) {
    float u = (float)f.u;
    float R = lerp(13.5f, 11.0f, u), h = lerp(1.7f, 1.2f, u);
    aim(cam, std::sqrt(R * R + h * h), lerp(12.0f, -8.0f, u), degrees(std::atan2(h, R)), 0.20f, 0.03f);
    cam.roll = radians(-6.0f);
  }).lens(21).describe("Close pass skimming the disk, 13.5 to 11 rs out and a rs and a half above it, against the flow. Photon ring sharp, approaching side brighter.");

  // 4. The pull back. Decelerating, never quite stopping, tilting down to leave the lower third for the title.
  film.shot("04-title", kTitle, [](const FrameCtx& f, Scene&, Camera& cam) {
    float u = (float)f.u;
    float e = 0.8f * ease::out_quad(u) + 0.2f * u;
    aim(cam, lerp(36.0f, 68.0f, e), lerp(-6.0f, -3.0f, u), lerp(8.0f, 10.0f, e), 0.0f, lerp(0.005f, 0.045f, e));
  }).lens(40).describe("Pull back from 36 to 68 rs, decelerating. EVENT HORIZON arrives on the lower third with the low hit.");

  // The look: a real lens in front of the hole. Bloom with no threshold (how glass behaves), a
  // little red halation, short cool anamorphic streaks off the hottest part of the disk, a touch of
  // chromatic aberration and vignette, a restrained grade, fine grain. Blacks are left alone.
  Look look;
  look.bloom = 0.10f;
  look.bloom_radius = 0.012f;
  look.halation = 0.12f;
  look.streaks = 0.12f;
  look.streak_tint = Vec3(0.55f, 0.72f, 1.0f);
  look.streak_length = 0.45f;
  look.streak_threshold = 2.5f;
  look.vignette = 0.22f;
  look.chromatic_aberration = 0.0012f;
  look.contrast = 1.05f;
  look.saturation = 0.95f;
  look.sharpen = 0.06f;
  look.grain = 0.016f;
  look.grain_size = 1.1f;
  // A review aid: EH_GRAIN=0 switches the grain off, so that consecutive frames can be compared
  // for shimmer in the picture itself.
  if (const char* g = std::getenv("EH_GRAIN")) look.grain = (float)std::atof(g);
  film.revise_from_env("EH_", {"EH_GRAIN"});  // a clip graded with another grain is not the film's
  // Exposure per shot, in stops: opened up for the wide shot, where the stars carry the frame, and
  // stopped down close to the disk, as a camera operator would.
  static const float shot_stops[4] = {0.35f, 0.0f, -0.9f, 0.0f};

  film.grade = [look, &film](const PostCtx& c, const Frame& f, Image& display) {
    Look l = look;
    l.exposure += shot_stops[clampi(c.f.shot, 0, 3)];
    l.grain = 0;  // added below, after the title
    grade_frame(l, c, f, display);
    if (c.mode == Mode::Guide) return;  // a guide never carries text or grain (the driver skips the grade anyway)
    if (c.f.shot == 3) draw_title(display, c.f.t - kTitleIn);
    add_grain(display, look.grain, look.grain_size, look.grain_chroma, c.seed, (uint32_t)c.f.frame);
    double end = (double)film.total_frames() / film.fps;
    float fade = std::max(1.0f - ease::smooth(span(c.f.film_time, 0.0, kFadeIn)), ease::smooth(span(c.f.film_time, end - kFadeOut, end - 1.0 / film.fps)));
    if (fade > 0)
      for (float& v : display.d) v *= 1.0f - fade;
  };

  film.score = write_score;
  return film.run(argc, argv);
}
