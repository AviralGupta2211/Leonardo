// Solid-color receiver pass. Resolve only plate boundaries in linear radiance.
#define LEONARDO_PAPER_LIBRARY
#include "paper.cpp"
#include "cards_boundary.h"

namespace paper {
class Film {
    int w,h;
    Palette cache;
    std::vector<RGB> output;
    std::vector<double> gain;
public:
    Film(int width,int height): w(width),h(height),output(w*h) {}
    void render(const Scene& scene, Cost& time) {
        std::vector<Screen> projected;
        for(const auto& p:scene.layers) {
            require(p.pattern==0);
            projected.push_back(project(scene,p,w,h));
        }
        const Rect& l=scene.light;
        double area=(l.x1-l.x0)*(l.y1-l.y0);
        for(size_t k=0;k<scene.layers.size();++k) {
            const Plane& p=scene.layers[k];
            const Screen& v=projected[k];
            Shot shot{l,scene.height-p.z,{}};
            // Bound the gain before using the original display lookup table.
            require(.34+area*scene.energy/(pi*shot.height*shot.height) <= 2);
            for(size_t n=k+1;n<scene.layers.size();++n) {
                const Plane& b=scene.layers[n];
                shot.blocks.push_back({b.bounds,b.z-p.z});
            }
            time.lap(time.setup);
            modes::integrate(shot,v.window,v.width,v.height,gain);
            time.lap(time.light);
            const RGB* ramp=cache.get(p.color);
            double scale=levels*scene.energy/pi;
            for(int j=0;j<v.height;++j) {
                auto* out=output.data()+(j+v.top)*w+v.first;
                const auto* light=gain.data()+j*v.width;
                for(int i=0;i<v.width;++i)
                    out[i]=ramp[int(std::clamp(levels*.34+.5+scale*light[i],0.,double(limit)))];
            }
            time.lap(time.paint);
        }

        // Every partial pixel intersects at least one projected boundary.
        // Re-resolve all visible layers there, including disjoint subpixels.
        auto edge=[&](int i,int j) {
            output[j*w+i]=edge_light::pixel(scene,projected,w,h,i,j);
        };
        for(size_t k=1;k<projected.size();++k) {
            const Screen& v=projected[k];
            int a=v.first,b=v.top,c=a+v.width-1,d=b+v.height-1;
            for(int x=a;x<=c;++x) {
                edge(x,b);
                if(d!=b) edge(x,d);
            }
            for(int y=b+1;y<d;++y) {
                edge(a,y);
                if(a!=c) edge(c,y);
            }
        }
        time.lap(time.paint);
        static_assert(sizeof(RGB)==3);
        std::cout.write(reinterpret_cast<const char*>(output.data()),3*w*h);
        require(std::cout.good());
        ++time.frames;
        time.lap(time.write);
    }
};
} // namespace paper

int main(int argc,char** argv) try {
    using namespace paper;
    Cost clock;
    require(argc==4 && std::string(argv[1])=="series");
    int w=dimension(argv[2]), h=dimension(argv[3]);
    require(w*9==h*16);
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    Film film(w,h);
    std::string line;
    while(std::getline(std::cin,line)) film.render(parse(line),clock);
    require(clock.frames>0 && std::cin.eof());
    std::cout.flush();
    require(std::cout.good());
    clock.lap(clock.write);
    clock.report();
    return 0;
} catch(const std::exception& e) {
    std::cerr<<e.what()<<"\n";
    return 1;
}
