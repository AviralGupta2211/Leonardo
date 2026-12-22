// CPU primary visibility for the rigid, opaque alloy_extract.py format.
// Inputs are validated by anchor_motion.py. No current RGB enters this library.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace {
struct Vec {
    double x, y, z;
    Vec operator+(Vec b) const { return {x+b.x,y+b.y,z+b.z}; }
    Vec operator-(Vec b) const { return {x-b.x,y-b.y,z-b.z}; }
    Vec operator*(double s) const { return {x*s,y*s,z*s}; }
};
double dot(Vec a, Vec b) { return a.x*b.x + a.y*b.y + a.z*b.z; }
Vec cross(Vec a, Vec b) {
    return {a.y*b.z-a.z*b.y, a.z*b.x-a.x*b.z, a.x*b.y-a.y*b.x};
}
Vec unit(Vec a) { return a * (1.0/std::sqrt(std::max(dot(a,a),1e-30))); }
struct XYZ {
    float x,y,z;
    Vec get() const { return {x,y,z}; }
    static XYZ pack(Vec p) { return {float(p.x),float(p.y),float(p.z)}; }
};
static_assert(sizeof(XYZ) == 12 && sizeof(int) == 4);
Vec read(const double* p) { return {p[0],p[1],p[2]}; }

struct Pose {
    Vec x,y,z,t;
    Vec rotate(Vec p) const { return x*p.x + y*p.y + z*p.z; }
    Vec world(Vec p) const { return rotate(p)+t; }
};
struct Frame {
    Vec eye, forward, right, up;
    double focal;
    std::vector<Pose> pose;

    void update(int w, int count, const double* data) {
        eye=read(data);
        focal=w/(2*data[3]);
        forward=read(data+4);
        right=read(data+8);
        up=read(data+12);
        pose.resize(count);
        for (int i=0; i<count; ++i) {
            auto p=data+16+12*i;
            pose[i]={read(p),read(p+3),read(p+6),read(p+9)};
        }
    }
    Vec camera(Vec p) const {
        Vec d=p-eye;
        return {dot(d,right),-dot(d,up),dot(d,forward)};
    }
};

struct Triangle {
    XYZ points[3], normals[3], face;
    float material[6];
    int object;
};
struct Hit {
    XYZ point, normal; // Object space, perspective correct.
    float depth;
    int triangle;
    bool interior;
};
struct Vertex { Vec cam, point, normal; };
struct Screen { double x,y,iz; };
struct Buffer {
    Frame frame{};  // Even the first swap moves the camera before update().
    std::vector<Hit> hits;
};

enum Reason : uint8_t {
    Miss, Outside, Object, Material, Depth, Normal, Edge, Risk, Quiet
};
constexpr double near_z=1e-3;

struct Pass {
    int w,h,objects;
    std::vector<Triangle> mesh;
    Buffer now{}, old{};

    Pass(int width, int height, int count, const int* ends, const char* raw)
        : w(width), h(height), objects(count), mesh(ends[count-1]) {
        now.hits.resize(w*h);
        old.hits.resize(w*h);
        int obj=0;
        for (int i=0; i<int(mesh.size()); ++i,raw+=128) {
            if (i==ends[obj]) ++obj;
            Triangle& t=mesh[i];
            t.object=obj;
            for (int k=0; k<3; ++k) {
                std::memcpy(&t.points[k],raw+k*16,12);
                std::memcpy(&t.normals[k],raw+48+k*16,12);
            }
            std::memcpy(t.material,raw+96,24);
            Vec a=t.points[0].get();
            t.face=XYZ::pack(unit(cross(t.points[1].get()-a,t.points[2].get()-a)));
        }
    }

    // Screen coordinates put (0,0) at the first pixel center.
    Screen project(const Frame& f, Vec v) const {
        double iz=1/v.z;
        return {(w-1)*.5+v.x*f.focal*iz,(h-1)*.5+v.y*f.focal*iz,iz};
    }

    void fill(int id, const Vertex& a, const Vertex& b, const Vertex& c) {
        Screen p=project(now.frame,a.cam), q=project(now.frame,b.cam), r=project(now.frame,c.cam);
        const double bx=q.x-p.x, by=q.y-p.y, cx=r.x-p.x, cy=r.y-p.y;
        const double area=bx*cy-by*cx;
        if (std::abs(area)<1e-12) return;
        const double x0=std::max(0.,std::min({p.x,q.x,r.x}));
        const double y0=std::max(0.,std::min({p.y,q.y,r.y}));
        const double x1=std::min(double(w-1),std::max({p.x,q.x,r.x}));
        const double y1=std::min(double(h-1),std::max({p.y,q.y,r.y}));
        if (x0>x1 || y0>y1) return;
        const double inv=1/area;
        for (int y=int(std::ceil(y0)); y<=y1; ++y) {
            for (int x=int(std::ceil(x0)); x<=x1; ++x) {
                double v=((x-p.x)*cy-(y-p.y)*cx)*inv;
                double u=((y-p.y)*bx-(x-p.x)*by)*inv;
                double s=1-v-u;
                if (std::min({s,v,u}) < -1e-10) continue;
                s*=p.iz;
                v*=q.iz;
                u*=r.iz;
                double z=1/(s+v+u);
                Hit& hit=now.hits[y*w+x];
                if (hit.depth && float(z)>=hit.depth) continue;
                hit.depth=float(z);
                hit.triangle=id;
                hit.point=XYZ::pack((a.point*s+b.point*v+c.point*u)*z);
                hit.normal=XYZ::pack(unit(a.normal*s+b.normal*v+c.normal*u));
            }
        }
    }

    void raster(int id) {
        const auto& t=mesh[id];
        Vertex v[3], clipped[4];
        for (int j=0; j<3; ++j) {
            Vec p=t.points[j].get();
            v[j]={now.frame.camera(now.frame.pose[t.object].world(p)),p,t.normals[j].get()};
        }
        // The studio table crosses the eye plane. Clip in camera space first.
        int n=0;
        for (int j=0; j<3; ++j) {
            auto a=v[j], b=v[(j+1)%3];
            bool keep=a.cam.z>=near_z;
            if (keep) clipped[n++]=a;
            if (keep!=(b.cam.z>=near_z)) {
                double f=(near_z-a.cam.z)/(b.cam.z-a.cam.z);
                clipped[n++]={a.cam+(b.cam-a.cam)*f,a.point+(b.point-a.point)*f,
                              a.normal+(b.normal-a.normal)*f};
            }
        }
        for (int j=2; j<n; ++j) fill(id,clipped[0],clipped[j-1],clipped[j]);
    }

    // Measure separation from the target tangent plane in fractions of a pixel
    // at target depth. The distance cap also excludes near-grazing folds.
    Reason compatible(const Hit& a, const Hit& b, double pitch) const {
        if (!b.depth) return Depth;
        const auto& t=mesh[a.triangle];
        const auto& other=mesh[b.triangle];
        if (t.object!=other.object) return Object;
        if (a.triangle!=b.triangle && std::memcmp(t.material,other.material,sizeof(t.material)))
            return Material;
        Vec delta=b.point.get()-a.point.get();
        if (dot(delta,delta)>64*pitch*pitch || std::abs(dot(delta,t.face.get()))>.15*pitch)
            return Depth;
        if (dot(t.face.get(),other.face.get())<.98 || dot(a.normal.get(),b.normal.get())<.995)
            return Normal;
        return Quiet;
    }

    void render(const double* data) {
        std::swap(now,old);
        now.frame.update(w,objects,data);
        std::fill(now.hits.begin(),now.hits.end(),Hit{});
        for (int i=0; i<int(mesh.size()); ++i) raster(i);
        for (int y=1; y<h-1; ++y) for (int x=1; x<w-1; ++x) {
            Hit& a=now.hits[y*w+x];
            if (!a.depth) continue;
            const double pitch=a.depth/now.frame.focal;
            a.interior=true;
            for (int offset : {-w-1,-w,-w+1,-1,1,w-1,w,w+1}) {
                if (compatible(a,now.hits[y*w+x+offset],pitch)!=Quiet) {
                    a.interior=false;
                    break;
                }
            }
        }
    }

    // Raw bilinear warp is a deliberately unsafe control. It is also the
    // candidate color for the guarded policies, which only change the mask.
    Reason sample(int i, const uint8_t* rgb, uint8_t* dst, float* xy, uint8_t& moving,
                  const std::vector<bool>& motion) const {
        const Hit& a=now.hits[i];
        if (!a.depth) return Miss;
        const auto& tri=mesh[a.triangle];
        int obj=tri.object;
        moving=motion[obj];
        const auto& prev=old.frame.pose[obj];
        const auto& cur=now.frame.pose[obj];
        Vec p=prev.world(a.point.get());
        Vec cam=old.frame.camera(p);
        if (cam.z<near_z) return Outside;
        Screen s=project(old.frame,cam);
        if (!(s.x>=0 && s.x<w-1 && s.y>=0 && s.y<h-1)) return Outside;
        xy[0]=float(s.x);
        xy[1]=float(s.y);
        int x=int(s.x), y=int(s.y), j=y*w+x;
        double fx=s.x-x, fy=s.y-y;
        int contrast=0;
        for (int k=0; k<3; ++k) {
            auto src=rgb+3*j+k;
            int l=src[0], r=src[3], b=src[3*w], d=src[3*w+3];
            double top=l+fx*(r-l), bottom=b+fx*(d-b);
            dst[k]=uint8_t(top+fy*(bottom-top)+.5);
            contrast=std::max(contrast,std::max({l,r,b,d})-std::min({l,r,b,d}));
        }
        double pitch=cam.z/old.frame.focal;
        bool safe=a.interior;
        for (int offset : {0,1,w,w+1}) {
            const Hit& tap=old.hits[j+offset];
            Reason why=compatible(a,tap,pitch);
            if (why!=Quiet) return why;
            safe &= tap.interior;
        }
        if (!safe) return Edge;
        Vec n=a.normal.get(), n0=prev.rotate(n), n1=cur.rotate(n);
        Vec v0=unit(old.frame.eye-p), v1=unit(now.frame.eye-cur.world(a.point.get()));
        // Reject a change of side or grazing incidence on either pose.
        double side0=dot(prev.rotate(tri.face.get()),v0);
        double side1=dot(cur.rotate(tri.face.get()),v1);
        if (side0*side1<=0 || std::min(std::abs(side0),std::abs(side1))<.2) return Edge;
        if (dot(n0,n1)<.995) return Normal;
        // A surface can stay visible while a highlight sweeps over it.
        Vec r0=n0*(2*dot(n0,v0))-v0, r1=n1*(2*dot(n1,v1))-v1;
        double rough=tri.material[4];
        double limit=.01+.06*rough*rough;
        if (contrast>24 || dot(r0-r1,r0-r1)>limit*limit) return Risk;
        return Quiet;
    }

    void warp(const uint8_t* rgb, uint8_t* dst, uint8_t* why, uint8_t* moving,
              float* coords) const {
        std::vector<bool> motion(objects);
        for (int i=0; i<objects; ++i) {
            const auto& a=now.frame.pose[i];
            const auto& b=old.frame.pose[i];
            auto sq=[](Vec v){ return dot(v,v); };
            motion[i]=sq(a.t-b.t)+sq(a.x-b.x)+sq(a.y-b.y)+sq(a.z-b.z)>1e-12;
        }
        for (int i=0; i<w*h; ++i) {
            moving[i]=0;
            why[i]=sample(i,rgb,dst+3*i,coords+2*i,moving[i],motion);
        }
    }
};
} // namespace

extern "C" {
Pass* anchor_new(int w, int h, int objects, const int* ends, const char* bytes) {
    try { return new Pass(w,h,objects,ends,bytes); } catch (...) { return nullptr; }
}
void anchor_delete(Pass* pass) { delete pass; }
int anchor_render(Pass* pass, const double* data) {
    try { pass->render(data); return 1; } catch (...) { return 0; }
}
int anchor_warp(Pass* pass, const uint8_t* rgb, uint8_t* dst, uint8_t* why,
                uint8_t* moving, float* coords) {
    try { pass->warp(rgb,dst,why,moving,coords); return 1; } catch (...) { return 0; }
}
}
