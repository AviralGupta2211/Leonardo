// Inspect the internal predictor without changing the timed binary.
#define main tilt_texture_main
#include "../experiments/tilt_texture.cpp"
#undef main
#include <cassert>

int main() {
    Scene s{{0,0,0},{0,0,1},{{0,0,4},{1,0,0},{0,2,0}},{}};
    for(int i=0;i<2;++i) {
        auto profile=angular_fit(s,textures[1],2).profile;
        // For the first orientation du=2*x, dv=y, denominator=z.
        // Interchanging emitter axes preserves this symmetric UV field.
        assert(profile.count==2);
        assert(std::abs(profile.intercept-.6)<1.e-13);
        assert(norm(profile.slope-V{3.2,1.6,0})<1.e-13);
        for(double x:{-.22,.13,.19}) for(double y:{-.26,.08}) {
            V r=tilt::unit({x,y,1});
            double expected=.6+.8*(2*r.x+r.y)*(2-r.z)+3.2*r.x*r.y;
            assert(std::abs(profile.at(r)-expected)<1.e-13);
        }
        std::swap(s.light.u,s.light.v);
    }
}
