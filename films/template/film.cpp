// template - the smallest complete film: copy this folder, rename it, and change it.
// A red ball rolls across a stone court at golden hour and stops in front of a brass slab.
//
//   make -C films film NAME=template
//   ./films/build/template --list                       the shot list, before anything is rendered
//   ./films/build/template --mode guide                 flat key colours, the motion guide
//   ./films/build/template --stills 2                   two full-quality stills per shot
//   ./films/build/template --mode preview --check       quarter size with sound, then judge the expectations
//   ./films/build/template --mode final                 the film
#include "kit/kit.h"

using namespace lk;
namespace au = lk::audio;

namespace {

// 1. The shot list comes first: lengths in seconds, and the story times picture and sound share.
constexpr double T1 = 2.5, T2 = 2.5, T3 = 3.0;
constexpr double FILM = T1 + T2 + T3;
constexpr double STOP = T1 + T2 + 1.6;  // the ball comes to rest

constexpr float BALL_R = 0.40f;
constexpr float X0 = -7.0f, X1 = 1.35f;  // the ball's path along x, metres
const Vec3 SLAB(2.3f, 0.8f, 0.0f);       // centre of the slab

// 2. Motion is a function of story time, so any frame can be computed on its own.
float ball_x(double t) { return lerp(X0, X1, ease::out_quad(span(t, 0.0, STOP))); }
Mat4 ball_xf(double t) {
  float x = ball_x(t);
  return Mat4::translate({x, BALL_R, 0}) * Mat4::rotate_z(-(x - X0) / BALL_R);  // rolls without slipping
}
Vec3 ball_at(double t) { return Vec3(ball_x(t), BALL_R, 0); }

// 3. The world, built once. Sizes in metres, +Y up. Every object the checks or the guide should
// know about gets a name and a guide colour.
void build(Scene& s) {
  int court = s.add("court", shape::plane(60, 60), Material::diffuse(Vec3(0.36f, 0.35f, 0.33f), 0.9f));
  s.objects[(size_t)court].guide_color = Vec3(0.42f, 0.42f, 0.40f);

  int ball = s.add("ball", shape::sphere(BALL_R), Material::plastic(Vec3(0.75f, 0.06f, 0.04f), 0.25f), ball_xf(0));
  s.objects[(size_t)ball].guide_color = Vec3(1, 0, 0);

  int slab = s.add("slab", shape::box(0.12f, 0.8f, 0.9f), Material::metal(Vec3(0.95f, 0.64f, 0.34f), 0.12f),
                   Mat4::translate(SLAB) * Mat4::rotate_y(radians(-25.0f)));
  s.objects[(size_t)slab].guide_color = Vec3(1, 0.8f, 0);

  Material stone = Material::diffuse(Vec3(0.74f, 0.70f, 0.64f), 0.85f);
  for (int i = 0; i < 5; ++i) {
    int c = s.add("column", shape::cylinder(0.32f, 4.2f), stone, Mat4::translate({-6.0f + 3.0f * (float)i, 2.1f, -3.2f}));
    s.objects[(size_t)c].guide_color = Vec3(0.2f, 0.4f, 1);
  }
  // One call sets the sky, the haze and a sun scaled so a white card facing it renders as 1.0.
  cine::sun_sky(s, cine::TimeOfDay::GoldenHour, radians(9.0f), radians(215.0f));
}

// 4. Sound is synthesized from the same story times. It must be exactly as long as the picture.
bool score(const std::string& wav) {
  au::Mixer mix(FILM);
  mix.add("air", au::wind(FILM, 300, 0.35f, 1), 0, -16);
  mix.add("air", au::drone(FILM, 55, 0.25f, 2), 0, -14);
  // The roll: a low rumble whose level follows the ball's speed.
  au::Buffer roll = au::rumble(STOP, 70, 0.4f, 3);
  for (size_t i = 0; i < roll.size(); ++i) {
    double t = (double)i / au::RATE_D;
    float speed = (ball_x(t + 0.01) - ball_x(t)) / 0.01f;  // m/s
    float k = saturate(speed / 3.0f);
    roll.l[i] *= k;
    roll.r[i] *= k;
  }
  mix.add("fx", roll, 0, -6);
  mix.add("bell", au::bell(3.5, 660, 0.35f, 4), STOP, -6, 0.2f);  // the stop
  mix.add("bell", au::bell(3.0, 990, 0.30f, 5), STOP + 0.5, -12, -0.2f);
  mix.send("bell", -8).send("fx", -16);
  mix.fade(0.3, 0.8);
  bool ok = mix.render(wav);
  std::printf("[score] %s\n", mix.summary().c_str());
  return ok;
}

}  // namespace

int main(int argc, char** argv) {
  Film film("template", 1920, 804, 24);  // 2.39:1 at 24 frames a second
  film.build = build;
  film.animate = [](const FrameCtx& f, Scene& s) { s["ball"].xf = ball_xf(f.story); };

  // 5. One function per shot: where the camera is for this frame. f.u runs 0..1 through the shot,
  // f.story is seconds since the film began. Solve a start position once and derive frames from it.
  film.shot("01-court", T1, [](const FrameCtx& f, Scene&, Camera& cam) {
        cam = cine::lens(28, 5.6f);
        cam.pos = Vec3(-1.5f, 1.5f, 11.0f);
        cam.target = Vec3(-1.5f, 1.3f, 0);
        cam = cine::push_in(cam, 1.2f, (float)f.u);
        cam = cine::focus_on(cam, ball_at(f.story));
      })
      .lens(28)
      .describe("Wide on the court. The ball rolls in from the left toward the slab. Slow push.");

  film.shot("02-roll", T2, [](const FrameCtx& f, Scene&, Camera& cam) {
        Vec3 b = ball_at(f.story);
        cam = cine::lens(50, 2.8f);
        cam.pos = b + Vec3(2.2f, 0.30f, 6.2f);  // the camera travels with the ball, a little ahead of it
        cam.target = b + Vec3(0.8f, 0.25f, 0);  // lead room: the ball sits left of centre, moving right
        cam = cine::focus_on(cam, b);
      })
      .lens(50)
      .describe("Tracking beside the ball at its own height, columns streaming behind. The ball leads into frame right.");

  film.shot("03-arrive", T3, [](const FrameCtx& f, Scene&, Camera& cam) {
        cam = cine::lens(50, 2.0f);
        cam.pos = Vec3(-3.4f, 0.60f, 5.8f);
        cam.target = Vec3(1.2f, 0.85f, 0);
        cam = cine::push_in(cam, 0.6f, (float)f.u);
        // Focus goes from the ball to the slab once the ball has stopped.
        cam = cine::rack_focus(cam, ball_at(f.story), SLAB, span(f.story, STOP + 0.2, STOP + 1.0));
      })
      .lens(50)
      .describe("Low, three-quarter on the slab. The ball rolls up to it and stops; focus moves from the ball to the brass.");

  // 6. What must be true of the picture, written down before rendering. --check judges it.
  auto& ex = check::expect();
  ex.film().shots(3).duration(FILM);
  ex.all().exposure().no_black_frames().no_clipping(0.02).no_flicker();
  ex.all().camera().above_ground(0, 0.2).speed_max(6);
  ex.shot(1).object("ball").visible().moves_right(0.1);
  ex.shot(2).object("ball").height(0.18, 0.45).x(0.25, 0.5).still(0.05);
  ex.shot(3).object("ball").in_frame().moves_right(0.03);
  ex.shot(3).object("slab").in_frame().height(0.45, 0.85);
  ex.shot(3).object("ball").left_of("slab");

  // 7. Quality per mode. Preview is for timing and framing; stills are for the look; final is last.
  film.preview_q.spp = 8;
  film.final_q.spp = 32;
  film.final_q.max_depth = 6;
  // What a saved frame of this film is. Raise it with any change to this file that can alter a
  // rendered frame: frames saved before are then rendered again and never taken for current.
  // (A change to the look below needs grade_revision instead, and no frame is rendered again.)
  film.scene_revision = "1";

  // 8. One look for the whole film.
  Look look;
  look.tone = post::Tone::AgX;
  look.exposure = 0.2f;
  look.temperature = 6000;
  look.contrast = 1.08f;
  look.bloom = 0.08f;
  look.halation = 0.2f;
  look.vignette = 0.28f;
  look.grain = 0.02f;

  film.score = score;
  return lk::run(film, look, argc, argv);
}
