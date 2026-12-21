// c++ -O2 -std=c++17 tilt_texture.cpp -o tilt_texture
// No arguments runs the public study. --test uses small grids and fewer trials.
#include "tilt.h"
#include "tilt_flux.h"
#include "tilt_moment.h"
#include "tilt_rays.h"
#include "tilt_track.h"

#include <chrono>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <random>
#include <string>

namespace {
using tilt::Scene;
using tilt::V;
using Clock = std::chrono::steady_clock;

struct Settings {
    int poses, repeats, fine;
};

struct Texture {
    const char* name;
    const char* formula;
    double (*value)(double, double);
};

const Texture textures[] = {
    {"constant", "1", [](double, double) { return 1.; }},
    {"smooth", "0.2 + 1.6*u*v", [](double u, double v) { return .2 + 1.6*u*v; }},
    // Narrow bright stripes deliberately make centre samples unreliable.
    {"stripes", "2.5 if frac(3.17*u + 0.83*v + 0.06) < 0.12 else 0.02",
     [](double u, double v) {
         double x = 3.17*u + .83*v + .06;
         return x - std::floor(x) < .12 ? 2.5 : .02;
     }}
};

// Independent midpoint reference. Solve t*d = c + a*u + b*v by scalar
// triple products, testing |a|, |b| <= 1 without dividing by the determinant.
struct Panel {
    V n, a, b;
    double offset;

    bool blocks(V d) const {
        double det = dot(n, d);
        if (offset > 0 ? det <= offset : det >= offset) return false;
        return std::abs(dot(a, d)) <= std::abs(det) &&
               std::abs(dot(b, d)) <= std::abs(det);
    }
};

double midpoint(const Scene& scene, const Texture& texture, int side) {
    std::vector<Panel> panels;
    for (const auto& q : scene.blocks) {
        V c = q.c - scene.point, n = cross(q.u, q.v);
        panels.push_back({n, cross(c, q.v), cross(q.u, c), dot(n, c)});
    }
    const auto& light = scene.light;
    V n = cross(light.u, light.v);
    double area = 4 * norm(n);
    V axis = unit(n);
    double sum = 0;
    for (int j = 0; j < side; ++j) {
        double v = (j + .5) / side;
        double row = 0;
        for (int i = 0; i < side; ++i) {
            double u = (i + .5) / side;
            V d = light.c + light.u*(2*u-1) + light.v*(2*v-1) - scene.point;
            if (std::any_of(panels.begin(), panels.end(),
                            [d](const Panel& panel) { return panel.blocks(d); })) continue;
            V dir = unit(d);
            double receiver = std::max(0., dot(dir, scene.normal));
            row += texture.value(u,v) * receiver * std::abs(dot(dir,axis)) / dot(d,d);
        }
        sum += row;
    }
    return area * sum / (side * side);
}

struct Control {
    std::array<double, 4> q{};
    double integral = 0;
    tilt::angular::Moment profile{};
};

// Approximate a smooth UV texture by a low-degree angular polynomial.
// The signed difference always uses the original texture and exact direction.
Control angular_fit(const Scene& s,const Texture& texture,int degree) {
    Control control;
    const auto& l=s.light;
    V c=l.c-s.point;
    double det=dot(c,cross(l.u,l.v));
    if(std::abs(det)<1.e-10) throw std::domain_error("degenerate light");
    double scale=norm(c)/det;
    V du=cross(l.v,c)*(.5*scale),dv=cross(c,l.u)*(.5*scale);
    V denominator=cross(l.u,l.v)*scale;
    double ll=texture.value(.25,.25),lr=texture.value(.75,.25);
    double ul=texture.value(.25,.75),ur=texture.value(.75,.75);
    V gradient=du*((ur-ul)+(lr-ll))+dv*((ur-lr)+(ul-ll));
    auto& q=control.profile;
    q.intercept=texture.value(.5,.5);
    q.slope=gradient;
    if(degree==2) {
        // u - 1/2 = dot(du,r) / dot(denominator,r), similarly for v.
        // Approximate 1/d by 2-d in the gradient term, 1/d^2 by 1
        // in the mixed term. Only the prediction is approximate.
        q.slope=gradient*2;
        q.terms[0]={gradient,denominator*(-1)};
        q.terms[1]={du*(4*((ur-ul)-(lr-ll))),dv};
        q.count=2;
    }
    control.integral=tilt::integrate_profile(s,q);
    return control;
}

Control integrate(const Scene& s, const Texture& texture, int cells) {
    Control control;
    Scene patch = s;
    const auto& light = s.light;
    patch.light.u = light.u * (1. / cells);
    patch.light.v = light.v * (1. / cells);
    for (int j = 0; j < cells; ++j) {
        for (int i = 0; i < cells; ++i) {
            double u = (i + .5) / cells, v = (j + .5) / cells;
            patch.light.c = light.c + light.u*(2*u-1) + light.v*(2*v-1);
            double q = texture.value(u,v);
            control.q[j*cells+i] = q;
            // The smaller quad's flux already accounts for its area.
            control.integral += q * tilt::flux(patch);
        }
    }
    return control;
}

struct Method {
    const char* name;
    int side, cells;
    int degree=0;
};
constexpr Method methods[] = {
    {"ordinary", 8, 0}, {"dense", 16, 0}, {"center", 8, 1}, {"center_2x2", 8, 2},
    {"affine", 8, 1, 1}, {"quadratic", 8, 1, 2}, {"quadratic_16", 4, 1, 2}
};

double jitter(std::mt19937_64& rng) {
    return (rng() >> 11) * 0x1p-53;
}

// Every stratum lies in a single q cell. Its uniform draw estimates the
// stratum mean of (T-q)*weight. Equal areas give the full residual integral
// in expectation, including shadow and horizon cuts. Never clamp the sum.
double estimate(const Scene& s, const Texture& texture, Method method,
                const Control& control, std::mt19937_64& rng) {
    tilt::rays::Sampler weight(s);
    const int side = method.side, cells = method.cells;
    double sum = 0;
    for (int y = 0; y < side; ++y) {
        for (int x = 0; x < side; ++x) {
            double u = (x + jitter(rng)) / side;
            double v = (y + jitter(rng)) / side;
            double q = cells ? control.q[(y*cells/side)*cells + x*cells/side] : 0.;
            if(method.degree) {
                const auto& light=s.light;
                V ray=light.c-s.point+light.u*(2*u-1)+light.v*(2*v-1);
                q=control.profile.at(unit(ray));
            }
            sum += (texture.value(u,v) - q) * weight(u,v);
        }
    }
    return control.integral + sum / (side*side);
}

double elapsed(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

double trials(const std::vector<Scene>& scenes, const Texture& texture, Method method,
              int repeats, std::uint64_t seed, const std::vector<double>& reference,
              double ordinary_time) {
    const int poses = int(scenes.size()), count = poses * repeats;
    std::mt19937_64 rng(seed);
    std::vector<double> values(count);
    std::vector<Control> controls(count);
    // Time in batches to avoid a clock read around each short integral.
    double control_time = 0;
    if (method.cells) {
        auto start = Clock::now();
        for (int k = 0; k < count; ++k)
            controls[k] = method.degree
                ? angular_fit(scenes[k % poses], texture, method.degree)
                : integrate(scenes[k % poses], texture, method.cells);
        control_time = elapsed(start);
    }
    auto start = Clock::now();
    for (int k = 0; k < count; ++k)
        values[k] = estimate(scenes[k % poses], texture, method, controls[k], rng);
    double ray_time = elapsed(start);
    double total = control_time + ray_time;
    if (total <= 0) throw std::runtime_error("insufficient timer resolution");

    int negative = 0;
    double sum = 0, error = 0, squared = 0, peak = 0, within = 0;
    for (int i = 0; i < poses; ++i) {
        double mean = 0;
        for (int r = 0; r < repeats; ++r) {
            double value = values[r*poses+i], d = value - reference[i];
            if (!std::isfinite(value)) throw std::runtime_error("nonfinite estimate");
            negative += value < 0;
            sum += value;
            error += d;
            squared += d*d;
            peak = std::max(peak, std::abs(d));
            double delta = value - mean;
            mean += delta / (r+1);
            within += delta * (value - mean);
        }
    }
    // Variance across repeats at fixed pose excludes motion and grid error.
    double variance = within / (poses * (repeats-1));
    std::cout << '"' << method.name << "\":{\"seed\":" << seed
              << ",\"rays\":" << method.side*method.side
              << ",\"flux_calls\":" << method.cells*method.cells
              << ",\"degree\":" << method.degree
              << ",\"fit_samples\":" << (method.degree ? 5 : method.cells*method.cells)
              << ",\"mean\":" << sum/count << ",\"mean_error\":" << error/count
              << ",\"rmse\":" << std::sqrt(squared/count)
              << ",\"max_abs_error\":" << peak
              << ",\"within_pose_sd\":" << std::sqrt(variance)
              << ",\"mean_se\":" << std::sqrt(variance/count)
              << ",\"negative_count\":" << negative
              << ",\"minimum\":" << *std::min_element(values.begin(), values.end())
              << ",\"control_ns\":" << control_time*1e9/count
              << ",\"ray_ns\":" << ray_time*1e9/count
              << ",\"total_ns\":" << total*1e9/count
              << ",\"relative_to_ordinary\":" << (ordinary_time > 0 ? total/ordinary_time : 1.)
              << '}';
    return total;
}

void study(int track, int field, Settings config) {
    const Texture& texture = textures[field];
    std::vector<Scene> scenes;
    std::vector<double> reference;
    double sum = 0, gap2 = 0, peak = 0;
    for (int i = 0; i < config.poses; ++i) {
        scenes.push_back(tilt::make_scene(track, i, config.poses));
        const auto& scene = scenes.back();
        double fine = midpoint(scene, texture, config.fine);
        double gap = fine - midpoint(scene, texture, config.fine / 2);
        if (!std::isfinite(gap)) throw std::runtime_error("nonfinite reference");
        reference.push_back(fine);
        sum += fine;
        gap2 += gap*gap;
        peak = std::max(peak, std::abs(gap));
    }
    std::cout << "{\"track\":" << track << ",\"texture\":\"" << texture.name
              << "\",\"T\":\"" << texture.formula
              << "\",\"reference_mean\":" << sum/config.poses
              << ",\"grid_rms_gap\":" << std::sqrt(gap2/config.poses)
              << ",\"grid_max_gap\":" << peak << ",\"methods\":{";
    double baseline = 0;
    for (int m = 0; m < int(std::size(methods)); ++m) {
        if (m) std::cout << ',';
        auto seed = 540000 + track*100 + field*10 + m;
        double time = trials(scenes, texture, methods[m], config.repeats, seed, reference, baseline);
        if (!m) baseline = time;
    }
    std::cout << "}}";
}
} // namespace

int main(int argc, char** argv) try {
    bool test = argc == 2 && std::string(argv[1]) == "--test";
    if (argc != 1 && !test) throw std::invalid_argument("usage: tilt_texture [--test]");
    Settings config = test ? Settings{6, 24, 96} : Settings{32, 128, 384};
    std::cout << std::setprecision(16)
              << "{\"study\":\"tilt_texture\",\"mode\":\"" << (test ? "test" : "full")
              << "\",\"poses_per_track\":" << config.poses << ",\"repeats\":" << config.repeats
              << ",\"fine_side\":" << config.fine << ",\"coarse_side\":" << config.fine/2
              << ",\"tracks\":[\"development\",\"oblique_transfer\",\"grazing\"]"
              << ",\"sampling\":\"mt19937_64 per method and case, stratified over unit UV\""
              << ",\"control\":\"integrated constant, tiled or angular fit plus signed sampled residual\""
              << ",\"reference\":\"fine ray midpoints, fine-coarse gaps are diagnostics only\""
              << ",\"statistics\":\"pooled pose-trial errors vs fine grid, mean_se from within-pose variance\""
              << ",\"timing\":\"ns per pose per repeat, fresh controls and ray setup, excluding reference\""
              << ",\"cases\":[";
    for (int track = 0; track < 3; ++track) {
        for (int field = 0; field < 3; ++field) {
            if (track || field) std::cout << ',';
            study(track, field, config);
        }
    }
    std::cout << "]}\n";
    return 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
