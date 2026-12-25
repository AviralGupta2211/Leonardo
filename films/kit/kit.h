// kit.h - the whole film kit in one include, and lk::run.
//
// A film is one program:
//
//   #include "kit/kit.h"
//   int main(int argc, char** argv) {
//     lk::Film film("my-film", 1920, 1080, 24);
//     film.build = [](lk::Scene& s) { ... };
//     film.shot("01-wide", 4.0, [](const lk::FrameCtx& f, lk::Scene& s, lk::Camera& cam) { ... });
//     return lk::run(film, argc, argv);
//   }
//
// lk::run fills in whatever the film left unset: the path tracer as the renderer, the denoiser,
// and a default look. Set film.render, film.denoise or film.grade before calling it to replace
// any of them, or pass a lk::Look to lk::run to keep the standard grade with your own settings.
#pragma once

#include "anim.h"
#include "audio.h"
#include "blackhole.h"
#include "check.h"
#include "cine.h"
#include "core.h"
#include "film.h"
#include "fluid.h"
#include "gfx2d.h"
#include "io.h"
#include "json.h"
#include "post.h"
#include "proc.h"
#include "render.h"
#include "rig.h"
#include "rigid.h"
#include "scene.h"
#include "sketch.h"

namespace lk {

// The standard grade with the given look. Use it to build film.grade when the look changes from
// shot to shot:
//   film.grade = [=](const PostCtx& c, const Frame& f, Image& d) {
//     grade_frame(c.f.shot == 2 ? night : day, c, f, d);
//   };
inline GradeFn grade_with(const Look& look) {
  return [look](const PostCtx& c, const Frame& f, Image& display) { grade_frame(look, c, f, display); };
}

// Runs a film with the kit's renderer, denoiser and look wherever the film did not set its own.
inline int run(Film& film, const Look& look, int argc, char** argv) {
  if (!film.render) film.render = [](const RenderJob& job, Frame& out) { render_frame(job, out); };
  if (!film.denoise) film.denoise = [](const PostCtx& c, Frame& f) { denoise_frame(c, f); };
  if (!film.grade) film.grade = grade_with(look);
  return film.run(argc, argv);
}

inline int run(Film& film, int argc, char** argv) { return run(film, Look(), argc, argv); }

}  // namespace lk
