#include "tilt_flux.h"
#include "tilt_rays.h"
#include "irradiance_oracle.h"
#include <cassert>
#include <limits>
#include <random>

using namespace tilt;
static bool close(double a,double b,double limit=3e-12) {
    return std::abs(a-b)<=limit;
}

int main() {
    Quad source{{0,0,3},{1,0,0},{0,1,0}};
    Scene open{{0,0,0},{0,0,1},source,{}};
    Shot control{{-1,-1,1,1},3,{}};
    const double value=exact_irradiance(control,0,0);
    assert(close(flux(open),value));
    Scene s=open;
    s.normal={0,0,-1};
    assert(flux(s)==0);
    s.normal={1,0,0};
    assert(flux(s)>0 && close(flux(s),rays::midpoint(s,256),1e-6));
    s=open;
    s.blocks.push_back({{0,0,1},{.4,0,0},{0,.4,0}});
    assert(close(flux(s),0));
    s.blocks[0].c.x=.4;
    assert(close(flux(s),value/2));
    s.blocks.resize(4,s.blocks[0]);
    assert(close(flux(s),value/2));
    std::swap(s.light.u,s.light.v);
    std::swap(s.blocks[2].u,s.blocks[2].v);
    assert(close(flux(s),value/2));
    std::mt19937 rng(4519);
    auto random=[&](){return std::generate_canonical<double,48>(rng)*2-1;};
    for(int i=0;i<300;++i) {
        Scene p=open;
        p.point={random(),random(),0};
        Shot target=control;
        for(int k=0;k<i%5;++k) {
            double x=random(),y=random(),hx=.2+.1*random(),hy=.3+.2*random();
            double z=1.5+.9*random();
            p.blocks.push_back({{x,y,z},{hx,0,0},{0,hy,0}});
            target.blocks.push_back({{x-hx,y-hy,x+hx,y+hy},z});
        }
        assert(close(flux(p),exact_irradiance(target,p.point.x,p.point.y)));
        std::reverse(p.blocks.begin(),p.blocks.end());
        assert(close(flux(p),exact_irradiance(target,p.point.x,p.point.y)));
    }
    auto invalid=[](Scene bad){
        try { (void)flux(bad); } catch(const std::invalid_argument&) {return;}
        throw std::runtime_error("bad scene accepted");
    };
    Scene bad=open; bad.light.u=bad.light.v; invalid(bad);
    bad=open; bad.light.c.z=0; invalid(bad);
    bad=open; bad.normal.x=1; invalid(bad);
    bad=open; bad.light.v.z=std::numeric_limits<double>::quiet_NaN();invalid(bad);
    bad=s; bad.blocks[0].u.z=2.3; invalid(bad);
    s.blocks.push_back(s.blocks[0]); invalid(s);
}
