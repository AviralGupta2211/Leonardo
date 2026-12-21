#include "tilt_moment.h"
#include "tilt_rays.h"
#include <cassert>
#include <cmath>
#include <utility>

using namespace tilt;

static bool close(double a,double b,double limit=3e-12) {
    return std::abs(a-b)<=limit;
}

// Sample the emitter directly. Sampler handles ray hits and the cosine
// times solid angle density, independently of the angular polygon clipping.
static void check_weighted(const Scene& s,double b,V a,V c,int side,double limit) {
    const rays::Sampler sample(s);
    const V centre=s.light.c-s.point;
    double linear=0,quadratic=0;
    for(int j=0;j<side;++j) {
        const double v=(j+.5)/side;
        for(int i=0;i<side;++i) {
            const double u=(i+.5)/side;
            const V r=unit(centre+s.light.u*(2*u-1)+s.light.v*(2*v-1));
            const double weight=sample(u,v);
            linear+=weight*(b+dot(a,r));
            quadratic+=weight*dot(a,r)*dot(c,r);
        }
    }
    const double count=double(side)*side;
    assert(close(affine(s,b,a),linear/count,limit));
    assert(close(product(s,a,c),quadratic/count,limit));

    // The trace integrates r.x^2 + r.y^2 + r.z^2 = 1 on every ray.
    double trace=0;
    for(V axis:{V{1,0,0},V{0,1,0},V{0,0,1}})
        trace+=product(s,axis,axis);
    assert(close(trace,flux(s)));
}

int main() {
    const V x{1,0,0},y{0,1,0},z{0,0,1};
    Scene face{{0,0,0},z,{z,x,y},{}};
    assert(close(affine(face,0,x),0));
    assert(close(affine(face,0,y),0));
    assert(close(product(face,x,y),0));
    assert(close(product(face,x,x),product(face,y,y)));

    // Sum r_i^2 over the face by pairing opposite receiver hemispheres.
    // The six cube faces share 4*pi equally.
    double area=0;
    for(V axis:{x,y,z}) {
        face.normal=axis;
        area+=affine(face,0,axis);
        face.normal=axis*(-1);
        area+=affine(face,0,face.normal);
    }
    assert(close(area,2*std::acos(-1.)/3));

    Scene s{{.3,-.25,.2},unit({1,-.4,-.04}),
            {{.55,-.1,3.1},{1.25,.18,.45},{-.22,1.05,-.3}},{}};
    const double b=-.35;
    const V a{1.1,-.8,.04};
    const V slope{-.3,.5,-.8};
    const double clear=affine(s,b,a);
    check_weighted(s,b,a,slope,512,3e-7);

    Scene grazing=s;
    grazing.normal=unit({1,-.4,-.36});
    assert(affine(grazing,.1,slope)<0);
    check_weighted(grazing,.1,slope,a,640,3e-7);

    // Overlapping tilted blockers cut the front-facing part of the source.
    s.blocks={{{.48,-.15,1.4},{.19,.04,.06},{-.05,.22,.02}},
              {{.7,-.33,1.75},{.22,-.06,-.04},{.05,.23,.08}}};
    const double visible=affine(s,b,a);
    assert(!close(visible,clear,1e-5));
    check_weighted(s,b,a,slope,1024,3e-6);
    assert(close(affine(s,1,{}),flux(s)));
    assert(close(visible,b*flux(s)+affine(s,0,a)));
    const double mixed=product(s,a,slope);
    assert(mixed<0);
    assert(close(product(s,slope,a),mixed));
    assert(close(product(s,a*(-1),slope),-mixed));

    std::swap(s.light.u,s.light.v);
    std::swap(s.blocks[0],s.blocks[1]);
    assert(close(affine(s,b,a),visible));
    assert(close(product(s,a,slope),mixed));
}
