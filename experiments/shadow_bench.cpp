// All three algorithms produce linear visibility, sampled at pixel centres.
// Build without fast-math. Run in one thread for every method.
#include "shadow_area.h"
#include "shadow_oracle.h"
#include "shadow_scene.h"
#include <chrono>
#include <iomanip>
#include <iostream>
#include <random>
#include <string>

using Clock = std::chrono::steady_clock;
using Field = std::vector<double>;

static void sweep(const Shot& s, Rect view, int w, int h, Field& out) {
    shadow::check(s, view, w, h);
    out.resize(static_cast<size_t>(w)*h);
    for (int j = 0; j < h; ++j) {
        double y = shadow::center(view.y0, view.y1, j, h);
        for (int i = 0; i < w; ++i)
            out[j*w+i] = exact_visibility(s, shadow::center(view.x0, view.x1, i, w), y);
    }
}

// Stronger two-blocker control. Compute the closed form independently at every
// pixel, precomputing slopes and sharing vertical clips along each scanline.
static void pairwise_control(const Shot& s, Rect view, int w, int h, Field& out) {
    shadow::check(s, view, w, h);
    if (s.blocks.size() != 2) throw std::invalid_argument("Expected two blockers");
    out.resize(static_cast<size_t>(w)*h);
    const auto& light = s.light;
    double sa = s.height / s.blocks[0].z, sb = s.height / s.blocks[1].z;
    auto a = s.blocks[0].bounds, b = s.blocks[1].bounds;
    double area = (light.x1-light.x0)*(light.y1-light.y0);
    for (int j = 0; j < h; ++j) {
        double y = shadow::center(view.y0, view.y1, j, h);
        double ay = std::max(light.y0, y+(a.y0-y)*sa), by = std::max(light.y0, y+(b.y0-y)*sb);
        double ay1 = std::min(light.y1, y+(a.y1-y)*sa), by1 = std::min(light.y1, y+(b.y1-y)*sb);
        double ya = std::max(0., ay1-ay), yb = std::max(0., by1-by);
        double yab = std::max(0., std::min(ay1, by1)-std::max(ay, by));
        for (int i = 0; i < w; ++i) {
            double x = shadow::center(view.x0, view.x1, i, w);
            double ax = std::max(light.x0, x+(a.x0-x)*sa);
            double bx = std::max(light.x0, x+(b.x0-x)*sb);
            double ax1 = std::min(light.x1, x+(a.x1-x)*sa);
            double bx1 = std::min(light.x1, x+(b.x1-x)*sb);
            double xa = std::max(0., ax1-ax), xb = std::max(0., bx1-bx);
            double xab = std::max(0., std::min(ax1, bx1)-std::max(ax, bx));
            out[j*w+i] = std::clamp(1.0-(xa*ya+xb*yb-xab*yab)/area, 0., 1.);
        }
    }
}

static double difference(const Field& a, const Field& b) {
    if (a.size()!=b.size()) throw std::runtime_error("Field mismatch");
    double peak = 0;
    for (size_t i = 0; i < a.size(); ++i) {
        if (!std::isfinite(a[i]) || !std::isfinite(b[i]))
            throw std::runtime_error("Nonfinite visibility");
        peak = std::max(peak, std::abs(a[i]-b[i]));
    }
    return peak;
}

static void exercise() {
    Rect view{-2,-1,2,1};
    Shot s{{-1,-1,1,1}, 2., {}};
    Field a,b;
    auto test = [&](double expected) {
        shadow::integrate(s,view,1,1,a);
        if (std::abs(a[0]-expected)>1e-12 || std::abs(exact_visibility(s,0,0)-expected)>1e-12)
            throw std::runtime_error("Closed-form example failed");
    };
    test(1);
    s.blocks.push_back({{-0.5,-1,0,1},1});
    test(0.5);
    s.blocks.push_back(s.blocks[0]);
    test(0.5);
    s.blocks.push_back({{-1,0,1,0.5},1});
    test(0.25);
    s.blocks.push_back({{-1,-1,1,1},0.4});
    test(0);
    std::mt19937 rng(42);
    std::uniform_real_distribution<double> u(0,1);
    for (int trial = 0; trial < 210; ++trial) {
        s.blocks.clear();
        for (int k = 0; k < trial%7; ++k) {
            Rect shape = rect(u(rng)-0.5, u(rng)-0.5, 0.02+u(rng)*0.5, 0.02+u(rng)*0.5);
            s.blocks.push_back({shape, 0.05+1.9*u(rng)});
        }
        shadow::integrate(s,view,47,29,a);
        sweep(s,view,47,29,b);
        if (difference(a,b)>1e-11) throw std::runtime_error("Random union mismatch");
        if (s.blocks.size()==2) {
            pairwise_control(s,view,47,29,b);
            if (difference(a,b)>1e-11) throw std::runtime_error("Pair mismatch");
        }
    }
    for (auto z : {0.,2.,-1.}) {
        s.blocks = {{{0,0,1,1},z}};
        try { shadow::integrate(s,view,10,10,a); }
        catch (const std::invalid_argument&) { continue; }
        throw std::runtime_error("Bad height accepted");
    }
    s.blocks.assign(7,Block{view,1});
    try { shadow::integrate(s,view,10,10,a); }
    catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("Too many blockers accepted");
}

static int run(int w, int h, int frames, int track) {
    Field result[3];
    double seconds[3] = {}, error = 0, probe_error = 0;
    size_t probes = 0;
    auto methods = std::vector{shadow::integrate,sweep};
    if (!track) methods.push_back(pairwise_control);
    std::cout << std::setprecision(14);
    for (int f = 0; f < frames; ++f) {
        Rect view;
        auto shot = setup(track, (f+0.5)/frames, view);
        // Rotate method order each frame. All output buffers start empty.
        for (size_t k = 0; k < methods.size(); ++k) {
            size_t m = (k+f)%methods.size();
            auto start = Clock::now();
            methods[m](shot,view,w,h,result[m]);
            seconds[m] += std::chrono::duration<double>(Clock::now()-start).count();
        }
        for (size_t m = 1; m < methods.size(); ++m)
            error = std::max(error,difference(result[0],result[m]));
        // Stratified screen locations checked against direct ray segments.
        for (int j = 0; j < 4; ++j) for (int i = 0; i < 7; ++i) {
            int x = (2*i+1)*w/14, y = (2*j+1)*h/8;
            double ref = ray_visibility(shot,shadow::center(view.x0,view.x1,x,w),
                                        shadow::center(view.y0,view.y1,y,h),128);
            probe_error = std::max(probe_error,std::abs(result[0][y*w+x]-ref));
            ++probes;
        }
    }
    std::cout << "{\"width\":" << w << ",\"height\":" << h << ",\"frames\":" << frames
              << ",\"track\":" << track << ",\"axis_s\":" << seconds[0]
              << ",\"sweep_s\":" << seconds[1];
    if (!track) std::cout << ",\"pair_s\":" << seconds[2];
    std::cout << ",\"max_abs_error\":" << error << ",\"rays_per_probe\":16384"
              << ",\"probe_count\":" << probes << ",\"max_ray_difference\":" << probe_error
              << "}\n";
    return error <= 1e-11 && probe_error <= 0.04 ? 0 : 1;
}

int main(int argc,char** argv) {
    try {
        if (argc == 2 && std::string(argv[1])=="--test") {
            exercise();
            return 0;
        }
        if (argc != 5) throw std::invalid_argument("width height frames track");
        int w = std::stoi(argv[1]), h = std::stoi(argv[2]);
        int frames = std::stoi(argv[3]), track = std::stoi(argv[4]);
        if (frames < 1 || frames > 96 || track < 0 || track > 1)
            throw std::invalid_argument("Invalid count or track");
        return run(w,h,frames,track);
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 2;
    }
}
