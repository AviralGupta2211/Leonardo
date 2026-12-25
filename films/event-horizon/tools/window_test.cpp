// Checks the crop used by film.cpp's render_disk_in_window: a window rendered with a longer lens and
// a lens shift must show the same picture as the same pixels of the full frame.
//   g++ -std=c++17 -O2 -pthread -I films films/event-horizon/tools/window_test.cpp -o films/build/eh-window-test
#include "kit/anim.h"
#include "kit/blackhole.h"
using namespace lk;

int main() {
  set_threads(2);
  bh::Config hole;
  RenderJob job;
  job.width = 480; job.height = 201; job.q.spp = 9; job.mode = Mode::Final; job.time = 1.0;
  job.cam.pos = orbit(Vec3(0), 60.0f, radians(-4.0f), radians(8.0f));
  job.cam.target = Vec3(-6.0f, -1.0f, 0.0f);
  job.cam.focal_mm = 35;
  job.cam_end = job.cam;
  Frame full;
  bh::render(hole, job, full);
  const int W = job.width, H = job.height, x0 = 211, y0 = 37, w = 190, h = 131;
  RenderJob win = job;
  win.width = w; win.height = h;
  for (Camera* c : {&win.cam, &win.cam_end}) {
    c->focal_mm = c->focal_mm * (float)W / (float)w;
    c->shift = Vec2(0.5f + (float)(2 * x0 - W) / (float)(2 * w), 0.5f + (float)(2 * y0 - H) / (float)(2 * h));
  }
  Frame part;
  bh::render(hole, win, part);
  // Mean absolute difference with the window laid at its place, and one pixel off in x and in y.
  auto diff = [&](int dx, int dy) {
    double sum = 0; long n = 0;
    for (int j = 2; j < h - 2; ++j)
      for (int i = 2; i < w - 2; ++i) {
        Vec3 a = part.color.rgb(i, j), b = full.color.rgb(x0 + i + dx, y0 + j + dy);
        auto tm = [](float v) { return v / (1 + v); };
        sum += std::fabs(tm(a.x) - tm(b.x)) + std::fabs(tm(a.y) - tm(b.y)) + std::fabs(tm(a.z) - tm(b.z));
        ++n;
      }
    return sum / (double)n;
  };
  double d0 = diff(0, 0), dx1 = diff(1, 0), dxm = diff(-1, 0), dy1 = diff(0, 1), dym = diff(0, -1);
  std::printf("aligned %.5f   shifted x+1 %.5f  x-1 %.5f  y+1 %.5f  y-1 %.5f\n", d0, dx1, dxm, dy1, dym);
  bool ok = d0 < 0.25 * std::min(std::min(dx1, dxm), std::min(dy1, dym));
  std::printf("%s: the window matches the full frame\n", ok ? "ok" : "FAIL");
  return ok ? 0 : 1;
}
