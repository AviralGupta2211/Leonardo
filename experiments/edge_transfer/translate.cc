// Fractional crop of associated linear RGBA. Pixel (i,j) spans [i,i+1] x [j,j+1].
// Build only from the local source via the matching wrapper. No file or host API.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

namespace {
using Four = std::array<double, 4>;
using Patch = std::array<std::array<double, 3>, 3>;

// CDF of the sum of two independent uniforms on [0,a] and [0,b].
// This is the area on one side of an inclined line through a rectangle,
// divided by rectangle area. The high-coverage branch is its complement.
double area(double a, double b, double z) {
    if (z <= 0) return 0;
    if (z >= a+b) return 1;
    if (a > b) std::swap(a,b);
    const double u = std::min(z, a+b-z);
    const double v = u < a ? (0.5*u/a)*(u/b) : (u-0.5*a)/b;
    return z <= 0.5*(a+b) ? v : 1-v;
}

double depth(double a, double b, double fraction) {
    if (a > b) std::swap(a,b);
    const double q = std::min(fraction, 1-fraction);
    const double d = q*b < 0.5*a ? std::sqrt(2*a*b*q) : b*q + 0.5*a;
    return fraction <= 0.5 ? d : a+b-d;
}

struct Cut {
    double x=0, y=0, d=0, loss=1;

    void trial(double nx, double ny, const Patch& p) {
        const double norm=std::abs(nx)+std::abs(ny);
        if (norm<1e-9) return;
        nx/=norm;
        ny/=norm;
        const double a=std::abs(nx), b=std::abs(ny);
        const double top=depth(a,b,p[1][1]);
        double err=0;
        for (int j=0;j<3;++j) {
            for (int i=0;i<3;++i) {
                if (i==1 && j==1) continue;
                const double diff=area(a,b,top+nx*(i-1)+ny*(j-1))-p[j][i];
                err+=diff*diff;
            }
        }
        if (err < loss) *this={nx,ny,top,err};
    }

    double covered(double x0,double x1,double y0,double y1) const {
        const double u=std::abs(x), v=std::abs(y);
        const double w=x1-x0, h=y1-y0;
        if (w<=0 || h<=0) return 0;
        const double start=u*(x>0 ? 1-x1 : x0)+v*(y>0 ? 1-y1 : y0);
        return w*h*area(w*u,h*v,d-start);
    }
};

Cut line(const float* cell, int stride) {
    Patch a{};
    double row[3]{}, col[3]{};
    for (int j=0;j<3;++j) {
        for(int i=0;i<3;++i) {
            const double v=cell[stride*(j-1)+4*(i-1)+3];
            a[j][i]=v;
            row[j]+=v;
            col[i]+=v;
        }
    }
    Cut c;
    const double dx=col[2]-col[0],dy=row[2]-row[0];
    if (std::max(std::abs(dx),std::abs(dy))<0.6) return c;
    // Differences of three neighbouring column or row sums predict the
    // line slope exactly when the adjoining strips contain the full edge.
    for(int j=0;j<2;++j) {
        c.trial(col[j+1]-col[j],std::copysign(1.,dy),a);
        c.trial(std::copysign(1.,dx),row[j+1]-row[j],a);
    }
    c.trial(dx*0.5,std::copysign(1.,dy),a);
    c.trial(std::copysign(1.,dx),dy*0.5,a);
    c.trial(dx+a[1][2]-a[1][0],dy+a[2][1]-a[0][1],a);
    return c;
}

// A source pixel feeds exactly four destination pixels. Reuse the same
// partition for every associated colour channel, without unpremultiplying
// the whole image or sharpening a flat or ambiguous patch.
Four share(const float* cell, int stride, double u, double v, const Four& linear) {
    const double alpha=cell[3];
    if (alpha <= 1e-7 || alpha >= 1.-1e-7) return linear;
    const Cut c=line(cell,stride);
    // Fade back to the rectangle overlap weights from 2% to 12% RMS
    // neighbourhood error. Adjoining edges may be soft or unresolved.
    const double trust=std::clamp((0.12-std::sqrt(c.loss/8.))/0.10,0.,1.);
    if (trust<=0) return linear;
    Four w={c.covered(0,u,0,v),c.covered(u,1,0,v),
            c.covered(0,u,v,1),c.covered(u,1,v,1)};
    const double mass=w[0]+w[1]+w[2]+w[3];
    if (!(mass>0)) return linear;
    for(int i=0;i<4;++i) w[i]=linear[i]+trust*(w[i]/mass-linear[i]);
    return w;
}

void add(float* dst, const float* src, double fraction) {
    for(int i=0;i<4;++i) dst[i]+=static_cast<float>(src[i]*fraction);
}

void distribute(const float* in, int stride, int w, int h, double u, double v,
                bool sharp, float* out) {
    const Four linear={u*v,(1-u)*v,u*(1-v),(1-u)*(1-v)};
    std::fill_n(out,4*w*h,0.f);
    for(int j=0;j<=h;++j) {
        for(int i=0;i<=w;++i) {
            const float* pixel=in+j*stride+4*i;
            if (pixel[3]==0) continue;
            const Four weights=sharp ? share(pixel,stride,u,v,linear) : linear;
            const int index=4*(j*w+i);
            if(i && j) add(out+(index-4*w-4),pixel,weights[0]);
            if(i<w && j) add(out+(index-4*w),pixel,weights[1]);
            if(i && j<h) add(out+(index-4),pixel,weights[2]);
            if(i<w && j<h) add(out+index,pixel,weights[3]);
        }
    }
}

// Catmull-Rom and Lanczos-3 controls. Report ringing before clipping.
double sinc(double x) {
    if (std::abs(x)<1e-10) return 1;
    if (x==std::round(x)) return 0;
    const double p=x*3.14159265358979323846;
    return std::sin(p)/p;
}

template<int R> std::array<double,2*R> kernel(double u) {
    std::array<double,2*R> weights{};
    double sum=0;
    for (int i=0;i<2*R;++i) {
        const double x=std::abs(i-(R-1)-u);
        double weight;
        if constexpr (R==3) weight=sinc(x)*sinc(x/3.);
        else if (x<1) weight=1+x*x*(1.5*x-2.5);
        else weight=-0.5*(x-1)*(x-2)*(x-2);
        weights[i]=weight;
        sum+=weight;
    }
    for(double& a:weights) a/=sum;
    return weights;
}

template<int R> void taps(const float* in,int stride,int w,int h,double u,double v,
                          float* out) {
    const auto x=kernel<R>(u),y=kernel<R>(v);
    for(int j=0;j<h;++j) {
        for(int i=0;i<w;++i) {
            Four sums{};
            for(int b=0;b<2*R;++b) {
                for(int a=0;a<2*R;++a) {
                    const float* q=in+((j+b-R+1)*stride+4*(i+a-R+1));
                    const double t=x[a]*y[b];
                    for(int k=0;k<4;++k) sums[k]+=t*q[k];
                }
            }
            for(int k=0;k<4;++k) *out++=static_cast<float>(sums[k]);
        }
    }
}

bool dimensions(int w, int h) {
    return w>0 && h>0 && static_cast<std::int64_t>(w)*h<=16777216;
}
} // namespace

// A tightly packed, distinct pair of arrays. Python checks the dtype,
// storage, sample domain and sizes. Reject out-of-range crops here too.
extern "C" int translate_rgba(const float* source, int sw, int sh, double left, double top,
                              int w, int h, int method, float* out) {
    if (!source || !out || !dimensions(sw,sh) || !dimensions(w,h) ||
        !std::isfinite(left) || !std::isfinite(top) ||
        left<0 || top<0 || left>sw-w || top>sh-h || method<0 || method>4) return 1;
    const int x=static_cast<int>(left),y=static_cast<int>(top);
    const double u=left-x,v=top-y;
    const int stride=4*sw;
    const float* in=source+y*stride+4*x;
    if (method==0 || (u==0 && v==0)) {
        const float* start=in+(v>=0.5 ? stride : 0)+(u>=0.5 ? 4 : 0);
        for(int j=0;j<h;++j) std::copy_n(start+j*stride,4*w,out+4*j*w);
        return 0;
    }
    const int guard=method==4 ? 2 : (method==1 ? 0 : 1);
    if (x<guard || y<guard || sw-w-x<=guard || sh-h-y<=guard) return 2;
    if (method<=2) distribute(in,stride,w,h,u,v,method==2,out);
    else if (method==3) taps<2>(in,stride,w,h,u,v,out);
    else taps<3>(in,stride,w,h,u,v,out);
    return 0;
}
