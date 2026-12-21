// An absolute test of the direct irradiance term. One thread, linear units.
#include "irradiance_modes.h"
#include "irradiance_oracle.h"
#include "shadow_scene.h"
#include <chrono>
#include <iomanip>
#include <iostream>
#include <random>
#include <string>

using Field = std::vector<double>;
using Clock = std::chrono::steady_clock;
using shadow::center;

static void check_error(double value, double exact) {
    if (!std::isfinite(value) || !std::isfinite(exact) || value < 0 || exact < 0
        || std::abs(value-exact) > modes::goal*exact + 2e-12)
        throw std::runtime_error("Irradiance error bound failed");
}

static void integrate_reference(const Shot& shot, Rect v, int w, int h, Field& out) {
    shadow::check(shot,v,w,h);
    out.resize(static_cast<size_t>(w)*h);
    for (int j=0;j<h;++j) {
        const double y=center(v.y0,v.y1,j,h);
        for (int i=0;i<w;++i)
            out[j*w+i]=exact_irradiance(shot,center(v.x0,v.x1,i,w),y);
    }
}

static void exercise() {
    Shot s{{-1,-1,1,1},1,{}};
    const Rect v{-0.4,-0.4,0.4,0.4};
    Field a,b;
    const double whole=2*std::sqrt(2.)*std::atan(1/std::sqrt(2.));
    auto fraction = [&](double f) {
        double exact=exact_irradiance(s,0,0);
        if (std::abs(exact-whole*f)>1.e-12) throw std::runtime_error("Flux oracle mismatch");
        modes::integrate(s,v,1,1,a);
        check_error(a[0],exact);
        if (std::abs(ray_irradiance(s,0,0,256)-exact)>5e-5)
            throw std::runtime_error("Ray oracle mismatch");
    };
    fraction(1);
    s.blocks.push_back({{-1,-1,0,1},0.5});
    fraction(0.5);
    s.blocks.push_back(s.blocks[0]);
    fraction(0.5);
    s.blocks.push_back({{-1,0,1,1},0.5});
    fraction(0.25);
    s.blocks.push_back({{-1,-1,1,1},0.8});
    fraction(0);
    s.blocks.assign(6,Block{{-1,-1,0,1},0.5});
    fraction(0.5);
    s.blocks[1].bounds={0,-1,1,1};
    fraction(0);
    if (modes::choose_rank(s,{-1,-1,1,1})!=17)
        throw std::runtime_error("Boundary rank changed");
    for (int exponent : {-300,0,300}) {
        const double scale=std::ldexp(1.,exponent);
        const Rect light{-scale,-scale,scale,scale};
        Shot rescaled{light,scale,{}};
        modes::integrate(rescaled,light,3,3,a);
        check_error(a[4],whole);
        if (std::abs(ray_irradiance(rescaled,0,0,256)-whole)>5.e-5)
            throw std::runtime_error("Ray estimate changed with units");
    }
    // A decreasing open sliver. Only an absolute tolerance makes sense near black.
    for (int shift : {20,35,50}) {
        const double slit=std::ldexp(1.,-shift);
        s.blocks.assign(6,Block{{-1,-1,(1-slit)/2,1},0.5});
        modes::integrate(s,v,1,1,a);
        // Integral over y at x=1 times slit width. Relative variation of
        // the kernel across this strip is less than 4*slit.
        const double mid=slit*(1./6+std::atan(1/std::sqrt(2.))/(2*std::sqrt(2.)));
        if (std::abs(a[0]-mid)>(modes::goal+4*slit)*mid+2e-12)
            throw std::runtime_error("Sliver outside mixed tolerance");
    }
    std::mt19937 rng(1342);
    std::uniform_real_distribution<double> u(0.,1.);
    for (int case_id=0;case_id<140;++case_id) {
        s.blocks.clear();
        for (int j=0;j<case_id%7;++j) {
            auto r=rect(u(rng)-0.5,u(rng)-0.5,u(rng)*0.4+0.01,u(rng)*0.4+0.01);
            s.blocks.push_back({r,0.01+0.98*u(rng)});
        }
        Rect r=rect(0,0,u(rng)*0.99+0.01,0.4);
        modes::integrate(s,r,29,17,a);
        integrate_reference(s,r,29,17,b);
        for (size_t i=0;i<a.size();++i) check_error(a[i],b[i]);
    }
    try { modes::integrate(s,{-3,-1,3,1},10,10,a); }
    catch (const std::domain_error&) { return; }
    throw std::runtime_error("Uncertified domain accepted");
}

static int run(int w,int h,int frames,int track) {
    double direct=0, fast=0, peak=0, ray_error=0, worst_bound_fraction=0;
    int lo=modes::cap, hi=0;
    Field a,b;
    for (int f=0;f<frames;++f) {
        Rect v;
        auto s=setup(track,(f+0.5)/frames,v);
        for (int j=0;j<2;++j) {
            auto t=Clock::now();
            if ((f+j)%2) {
                int rank=modes::integrate(s,v,w,h,a);
                fast+=std::chrono::duration<double>(Clock::now()-t).count();
                lo=std::min(lo,rank);
                hi=std::max(hi,rank);
            } else {
                integrate_reference(s,v,w,h,b);
                direct+=std::chrono::duration<double>(Clock::now()-t).count();
            }
        }
        for (size_t i=0;i<a.size();++i) {
            check_error(a[i],b[i]);
            double d=std::abs(a[i]-b[i]);
            peak=std::max(peak,d);
            worst_bound_fraction=std::max(worst_bound_fraction,d/(modes::goal*b[i]+2e-12));
        }
        for (int j=0;j<4;++j) for (int i=0;i<7;++i) {
            int x=(2*i+1)*w/14, y=(2*j+1)*h/8;
            double e=ray_irradiance(s,center(v.x0,v.x1,x,w),center(v.y0,v.y1,y,h),128);
            ray_error=std::max(ray_error,std::abs(e-b[y*w+x]));
        }
    }
    std::cout<<std::setprecision(14)
        <<"{\"width\":"<<w<<",\"height\":"<<h<<",\"frames\":"<<frames
        <<",\"track\":"<<track<<",\"min_rank\":"<<lo<<",\"max_rank\":"<<hi
        <<",\"edge_integral_s\":"<<direct<<",\"separable_s\":"<<fast
        <<",\"peak_abs_error\":"<<peak<<",\"worst_bound_fraction\":"<<worst_bound_fraction
        <<",\"max_direct_ray_gap\":"<<ray_error<<",\"ray_probes\":"<<frames*28<<"}\n";
    return ray_error < 0.01 ? 0 : 1;
}

int main(int argc,char** argv) {
    try {
        if (argc==2 && std::string(argv[1])=="--test") {
            exercise();
            return 0;
        }
        if (argc!=5) throw std::invalid_argument("width height frames track");
        int w=std::stoi(argv[1]), h=std::stoi(argv[2]);
        int frames=std::stoi(argv[3]), track=std::stoi(argv[4]);
        if (frames<1 || frames>96 || track<0 || track>1)
            throw std::invalid_argument("Invalid count or track");
        return run(w,h,frames,track);
    } catch (const std::exception& e) {
        std::cerr<<e.what()<<'\n';
        return 2;
    }
}
