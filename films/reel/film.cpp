// reel - the two cards of the showcase reel: one before the films and one after them.
// The cards are type on a dark frame, drawn in Look::overlay so they carry the same grain as the
// films around them. evidence/80-cpp-films/reel.sh joins cards and films with dissolves.
//
//   make -C films film NAME=reel
//   ./films/build/reel --mode final
#include "kit/kit.h"

using namespace lk;
namespace au = lk::audio;
namespace g2 = lk::g2d;

namespace {
constexpr double OPEN = 2.5, CLOSE = 4.0;

bool score(const std::string& wav) {
  au::Mixer mix(OPEN + CLOSE);
  // Opening: a low tone that swells into the first film. Closing: the same tone and one soft bell.
  mix.add("bed", au::drone(OPEN, 55, 0.25f, 1), 0, -6);
  mix.add("bed", au::pad(OPEN, 110, 0.2f, 2), 0, -12);
  mix.add("bed", au::drone(CLOSE, 55, 0.25f, 3), OPEN, -8);
  mix.add("bell", au::bell(3.5, 440, 0.3f, 4), OPEN + 0.3, -10);
  mix.send("bell", -8).send("bed", -18);
  mix.master.target_lufs = -24;  // the cards sit well under the films, which are at -14
  mix.fade(0.4, 1.2);
  bool ok = mix.render(wav);
  std::printf("[score] %s\n", mix.summary().c_str());
  return ok;
}
}  // namespace

int main(int argc, char** argv) {
  Film film("reel", 1920, 804, 24);
  // What a saved frame of this film is: raise it with any change to this file that can alter a
  // rendered frame, so that frames saved before are rendered again and never taken for current.
  film.scene_revision = "1";
  film.build = [](Scene& s) {
    s.sky.kind = Sky::Uniform;
    s.sky.zenith = Vec3(0.012f, 0.011f, 0.010f);
  };
  auto still = [](const FrameCtx&, Scene&, Camera&) {};
  film.shot("01-open", OPEN, still).describe("Card: the name of the reel.");
  film.shot("02-close", CLOSE, still).describe("Card: how the films were made.");
  film.final_q.spp = 1;
  film.final_q.max_depth = 1;
  film.preview_q = film.final_q;
  film.preview_q.scale = 0.25f;
  film.denoise = [](const PostCtx&, Frame&) {};  // a flat frame has no noise to clean

  g2::TitleCard open;
  open.title = "LEONARDO";
  open.subtitle = "FOUR FILMS WRITTEN IN C++";
  open.title_size = 120;
  open.tracking = 0.42f;
  open.glow = 0.5f;

  g2::TitleCard close;
  close.title = "EVERY PIXEL AND EVERY SOUND IS CODE";
  close.subtitle = "C++17, FOUR CPU CORES, NO GPU, NO IMPORTED ASSETS";
  close.title_size = 62;
  close.tracking = 0.30f;
  close.sub_size = 30;
  close.rule = false;
  close.glow = 0.4f;

  Look look;
  look.vignette = 0.35f;
  look.bloom = 0.10f;
  look.grain = 0.02f;
  look.overlay = [open, close](const PostCtx& c, Image& display) {
    g2::Canvas cv(display.w, display.h);
    if (c.f.shot == 0) g2::title_card(cv, open, c.f.t, OPEN);
    else g2::title_card(cv, close, c.f.t, CLOSE);
    g2::over(display, cv);
  };
  film.score = score;
  return lk::run(film, look, argc, argv);
}
