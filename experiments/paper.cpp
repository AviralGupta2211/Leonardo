// Original parallel-plane paper study. One space-delimited frame per line.
// Output is tightly packed RGB24. See paper_scene.py for the input grammar.
#include "irradiance_modes.h"
#include "irradiance_oracle.h"
#include <array>
#include <chrono>
#include <iostream>
#include <iomanip>
#include <map>
#include <sstream>
#include <string>

namespace paper {
using Clock = std::chrono::steady_clock;
using RGB = std::array<unsigned char,3>;
constexpr double pi = 3.141592653589793;
constexpr int levels = 4096;
constexpr int limit = 2*levels;
using Ramp = std::vector<RGB>;

struct Cost {
    int frames = 0;
    double setup = 0, light = 0, paint = 0, write = 0;
    Clock::time_point last = Clock::now();
    void lap(double& bin) {
        auto now = Clock::now();
        bin += std::chrono::duration<double>(now-last).count();
        last = now;
    }
    void report() const {
        std::cerr << std::setprecision(12) << "{\"frames\":" << frames
                  << ",\"setup_s\":" << setup << ",\"light_s\":" << light
                  << ",\"paint_s\":" << paint << ",\"write_s\":" << write << "}\n";
    }
};

void require(bool ok) {
    if (!ok) throw std::invalid_argument("Invalid paper frame or dimensions");
}

template<class T> T read(std::istream& input, T lo, T hi) {
    T value{};
    require((input >> value) && value>=lo && value<=hi);
    return value;
}

struct Plane {
    Rect bounds;
    double z;
    RGB color;
    int pattern;
};

struct Scene {
    double x,y,z;
    Rect light;
    double height,energy;
    std::vector<Plane> layers;
};

Scene parse(const std::string& line) {
    std::istringstream input(line);
    auto pos = [&](){return read(input,-1000.,1000.);};
    auto size = [&](){return read(input,1.e-5,1000.);};
    auto color = [&](){
        RGB rgb{};
        for(auto& c:rgb) c=static_cast<unsigned char>(read(input,0,255));
        return rgb;
    };
    auto box = [](double x,double y,double w,double h){
        return Rect{x-w*.5,y-h*.5,x+w*.5,y+h*.5};
    };
    Scene s{};
    s.x=pos(); s.y=pos(); s.z=size();
    double x=pos(),y=pos();
    s.height=size();
    double w=size(),h=size();
    s.light=box(x,y,w,h);
    s.energy=read(input,0.,1000.);
    s.layers.push_back({{},0,color(),0});
    int count=read(input,0,6);
    for(int i=0;i<count;++i) {
        x=pos(); y=pos();
        double z=size();
        require(z>s.layers.back().z && z<s.height && z<s.z);
        w=size(); h=size();
        s.layers.push_back({box(x,y,w,h),z,color(),read(input,0,5)});
    }
    input>>std::ws;
    require(input.eof());
    return s;
}

double decode(double v) {
    v/=255;
    return v<=.04045 ? v/12.92 : std::pow((v+.055)/1.055,2.4);
}
unsigned char encode(double v) {
    v=std::min(v,1.);
    return static_cast<unsigned char>(255*(v<=.0031308 ? 12.92*v : 1.055*std::pow(v,1/2.4)-.055)+.5);
}

// Table per ink, shared across a sequence. No render result is retained.
struct Palette {
    std::map<RGB,Ramp> tables;
    const RGB* get(RGB rgb) {
        if (tables.size()>128) throw std::invalid_argument("Too many inks");
        Ramp& table=tables[rgb];
        if (table.empty()) {
            table.resize(limit+1);
            for(int c=0;c<3;++c) {
                double linear=decode(rgb[c]);
                for (int n=0;n<=limit;++n) table[n][c]=encode(linear*n/levels);
            }
        }
        return table.data();
    }
};

inline RGB blend(RGB a,RGB b,double f) {
    if(f<=0) return a;
    if(f>=1) return b;
    for(int c=0;c<3;++c) a[c]=static_cast<unsigned char>(a[c]+(b[c]-a[c])*f+.5);
    return a;
}

struct Screen {
    double x0,y0,x1,y1;
    int first,top,width,height;
    Rect window;
};

Screen project(const Scene& s,const Plane& p,int w,int h) {
    double unit=.8*(s.z-p.z)/w;
    double x=s.x-.5*unit*w,y=s.y-.5*unit*h;
    double a=0,b=0,c=w,d=h;
    if(p.z>0) {
        a=(p.bounds.x0-x)/unit; b=(p.bounds.y0-y)/unit;
        c=(p.bounds.x1-x)/unit; d=(p.bounds.y1-y)/unit;
        require(a>=-1e-8 && b>=-1e-8 && c<=w+1e-8 && d<=h+1e-8);
    }
    int l=std::max(0,int(std::floor(a))), r=std::min(w,int(std::ceil(c)));
    int t=std::max(0,int(std::floor(b))), u=std::min(h,int(std::ceil(d)));
    require(l<r && t<u);
    return {a,b,c,d,l,t,r-l,u-t,{x+l*unit,y+t*unit,x+r*unit,y+u*unit}};
}

// Screen-printed inks. All distances are in projected pixel units.
// A one-pixel ramp integrates smooth edges to first order in screen space.
struct Print {
    const RGB *base,*red,*gold,*teal,*navy,*ivory;
    double w,h;
    Print(Palette& inks,RGB color,const Screen& v):
        base(inks.get(color)),red(inks.get({226,74,39})),gold(inks.get({245,184,53})),
        teal(inks.get({33,112,113})),navy(inks.get({15,48,65})),
        ivory(inks.get({247,233,201})),w(v.x1-v.x0),h(v.y1-v.y0) {}
    RGB at(int pattern,double x,double y,int n) const {
        auto band=[](double x,double period,double radius){
            return radius+.5-std::abs(x-period*std::floor(x/period+.5));
        };
        RGB ink=base[n];
        if(pattern==1) {
            if(y<h*.12 || y>h*.88)
                return blend(ink,ivory[n],.55*std::clamp(band(x,w*.012,.48),0.,1.));
        } else if(pattern==2) {
            double dx=x-.5*w,dy=y-.36*h;
            double radius=std::sqrt(dx*dx+dy*dy);
            if(radius<.425*w) return blend(ink,gold[n],band(radius,w*.068,w*.012));
            if(y>h*.68 && y<h*.89 && x>.18*w && x<.82*w)
                return blend(ink,ivory[n],band(y,h*.021,.52));
        } else if(pattern==3) {
            double dx=x-.53*w,dy=y-.427*h;
            double r=std::sqrt(dx*dx+dy*dy);
            ink=blend(ink,gold[n],.353*w+.5-r);
            ink=blend(ink,red[n],.313*w+.5-r);
            // Descending bands of mountains and sea.
            double ridge=.66*h-.28*w+.85*std::abs(x-.24*w);
            ink=blend(ink,teal[n],y-ridge+.5);
            ridge=.68*h-.24*w+.58*std::abs(x-.84*w);
            ink=blend(ink,navy[n],y-ridge+.5);
            if(y>h*.742) {
                ink=teal[n];
                double u=y-h*.742;
                if(std::abs(dx)<.19*w-.48*u) ink=gold[n];
                ink=blend(ink,navy[n],band(u,h*.031,h*.009));
            }
        } else if(pattern==4) {
            double dx=x-.47*w;
            if(y<h*.44) {
                if(std::abs(dx)<.32*w && y>h*.09)
                    ink=blend(ink,ivory[n],band(dx,w*.075,w*.011));
            } else {
                double dy=y-.87*h;
                double r=std::sqrt(dx*dx+dy*dy);
                if(r<.835*w && dy<=0) ink=blend(ink,gold[n],band(r,w*.085,w*.017));
            }
        } else if(pattern==5) {
            ink=blend(ink,ivory[n],band(y+.5*x,h*.08,h*.02));
        }
        return ink;
    }
};

class Renderer {
    Palette palette;
    std::vector<RGB> pixels;
    std::vector<double> field;
    int w,h;
    bool series;

    void light(const Shot& s,const Screen& screen) {
        int nx=screen.width,ny=screen.height;
        Rect v=screen.window;
        if(series) {
            modes::integrate(s,v,nx,ny,field);
            return;
        }
        shadow::check(s,v,nx,ny);
        field.resize(nx*ny);
        for(int j=0;j<ny;++j) {
            double y=shadow::center(v.y0,v.y1,j,ny);
            for(int i=0;i<nx;++i) {
                double x=shadow::center(v.x0,v.x1,i,nx);
                field[j*nx+i]=exact_irradiance(s,x,y);
            }
        }
    }

    void paint(const Plane& p,const Screen& v,double energy) {
        Print inks(palette,p.color,v);
        double scale=levels*energy/pi;
        double fill=levels*.34+.5;
        for(int j=0;j<v.height;++j) {
            auto out=pixels.data()+(j+v.top)*w+v.first;
            auto row=field.data()+v.width*j;
            // The ground fills the frame and has just one ink.
            if(p.z==0) {
                for(int i=0;i<v.width;++i)
                    out[i]=inks.base[int(std::clamp(fill+scale*row[i],0.,double(limit)))];
                continue;
            }
            double y=j+v.top;
            double dy=std::min(y+1,v.y1)-std::max(y,v.y0);
            for(int i=0;i<v.width;++i) {
                double x=i+v.first;
                double dx=std::min(x+1,v.x1)-std::max(x,v.x0);
                int n=int(std::clamp(fill+scale*row[i],0.,double(limit)));
                RGB ink=inks.at(p.pattern,x+.5-v.x0,y+.5-v.y0,n);
                out[i]=blend(out[i],ink,dx*dy);
            }
        }
    }
public:
    Renderer(int width,int height,bool approximate):
        pixels(width*height),w(width),h(height),series(approximate) {}
    void frame(const Scene& scene,Cost& time) {
        for(const Plane& p:scene.layers) {
            Screen v=project(scene,p,w,h);
            Shot s{scene.light,scene.height-p.z,{}};
            for(const Plane& b:scene.layers)
                if(b.z>p.z) s.blocks.push_back({b.bounds,b.z-p.z});
            time.lap(time.setup);
            light(s,v);
            time.lap(time.light);
            paint(p,v,scene.energy);
            time.lap(time.paint);
        }
        static_assert(sizeof(RGB)==3);
        std::cout.write(reinterpret_cast<const char*>(pixels.data()),3*w*h);
        require(std::cout.good());
        ++time.frames;
        time.lap(time.write);
    }
};

int dimension(const std::string& arg) {
    size_t chars=0;
    int n=std::stoi(arg,&chars);
    require(chars==arg.size() && n>0 && n<=4096);
    return n;
}
} // namespace paper

#ifndef LEONARDO_PAPER_LIBRARY
int main(int argc,char** argv) try {
    using namespace paper;
    Cost timing;
    require(argc==4);
    std::string mode=argv[1];
    require(mode=="exact" || mode=="series");
    int w=dimension(argv[2]),h=dimension(argv[3]);
    require(w*9==h*16);
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    Renderer renderer(w,h,mode=="series");
    std::string line;
    while(std::getline(std::cin,line)) renderer.frame(parse(line),timing);
    require(timing.frames>0 && std::cin.eof());
    std::cout.flush();
    require(std::cout.good());
    timing.lap(timing.write);
    timing.report();
    return 0;
} catch(const std::exception& e) {
    std::cerr << e.what() << "\n";
    return 1;
}
#endif
