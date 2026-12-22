// Heuristic for ranking 16x16 tiles of denoised sRGB previews.
// All distances are in code values, as in the target SSIM.
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <memory>

namespace {
using Byte = unsigned char;
constexpr int W = 1920, H = 1080, X = W/16, Y = (H+15)/16;
constexpr int S = W/2, T = H/2;
constexpr float C1 = 2.55f*2.55f, C2 = 7.65f*7.65f;

struct Workspace {
    Byte full[W*H], now[S*T], old[S*T];
    float score[Y][X];
};

void luma(const Byte* rgb, Byte* dst) {
    for (int i=0; i<W*H; ++i)
        dst[i] = (77*rgb[3*i] + 150*rgb[3*i+1] + 29*rgb[3*i+2] + 128) >> 8;
}

void reduce(const Byte* src, Byte* dst) {
    for (int y=0; y<H; y+=2) {
        for (int x=0; x<W; x+=2)
            dst[x/2] = (src[x]+src[x+1]+src[x+W]+src[x+W+1]+2) >> 2;
        src += W*2;
        dst += S;
    }
}

struct Moments { float mean, var, activity; };

// A ramp has very little curvature. The mean absolute Laplacian
// favors widespread texture, and its RMS keeps sparse glints visible.
// Keep the stencil inside the tile so neighboring edges cannot
// create spurious energy in an otherwise constant block.
template<int N, int pitch, int step=1>
Moments measure(const Byte* base, int h) {
    int sum=0, sq=0, mag=0, energy=0;
    for (int y=0; y<h; ++y) {
        const Byte* p = base+y*pitch;
        const Byte* top = y<step ? p : p-step*pitch;
        const Byte* bot = y+step>=h ? p : p+step*pitch;
        for (int x=0; x<N; ++x) {
            int v = p[x];
            int a = x<step ? v : p[x-step];
            int b = x+step>=N ? v : p[x+step];
            int d = 4*v-a-b-top[x]-bot[x];
            sum += v;
            sq += v*v;
            mag += std::abs(d);
            energy += d*d;
        }
    }
    float inv = 1.f/(N*h), m = sum*inv;
    float act = (0.64f*mag*inv + 0.36f*std::sqrt(energy*inv))*0.25f;
    // Attenuate sub-code fluctuations from RGB and luma rounding.
    act *= act/(act+0.22f);
    return {m, std::max(0.f, sq*inv-m*m), act};
}

struct Shift { int dx,dy; };

// Match 2x2 box averages. Adjacent tiles supply candidates for
// large coherent camera motion. The search also starts at zero so
// it can reset at object boundaries. Sample two rows per four for cost.
Shift match(const Byte* a, const Byte* prev, int x, int y, int h,
            Shift left, Shift up) {
    Shift best{0,0};
    int cost = 1<<30;
    auto test = [&](int dx, int dy) {
        if (unsigned(x+dx)>unsigned(S-8) || unsigned(y+dy)>unsigned(T-h)) return;
        const Byte* b = prev+(y+dy)*S+x+dx;
        int e=0;
        for (int j=0; j<h; j+=2) {
            int k = (j+(j/2)%2)*S;
            for (int i=0; i<8; ++i) {
                int d = a[k+i]-b[k+i];
                e += d*d;
            }
        }
        if (e<cost) { cost=e; best={dx,dy}; }
    };
    test(0,0);
    if (cost==0) return best;
    if (left.dx || left.dy) test(left.dx,left.dy);
    if (up.dx!=left.dx || up.dy!=left.dy) test(up.dx,up.dy);
    for (int r=8; r>0 && cost; r/=2) {
        int u=best.dx, v=best.dy;
        test(u-r,v); test(u+r,v); test(u,v-r); test(u,v+r);
        if (r<=2) {
            test(u-r,v-r); test(u+r,v-r); test(u-r,v+r); test(u+r,v+r);
        }
    }
    return best;
}

struct Change { float bias, scatter; };

// Estimate and discount the remaining fractional translation.
// Regress the difference on centered horizontal and vertical
// derivatives of the two-frame average (linearized brightness
// constancy). Ridge regularization stabilizes nearly flat regions.
Change difference(const Byte* current, const Byte* previous, int h) {
    int sd=0,sx=0,sy=0,dd=0,xx=0,yy=0,xy=0,xd=0,yd=0;
    for (int j=0; j<h; ++j) {
        const Byte* a=current+j*S;
        const Byte* b=previous+j*S;
        int t = j==0 ? 0 : -S, u = j+1==h ? 0 : S;
        for (int i=0; i<8; ++i) {
            int l = i==0 ? 0 : i-1, r = i==7 ? 7 : i+1;
            int x = a[r]+b[r]-a[l]-b[l];
            int y = a[u+i]+b[u+i]-a[t+i]-b[t+i];
            int d = a[i]-b[i];
            sd+=d; sx+=x; sy+=y;
            dd+=d*d; xx+=x*x; yy+=y*y; xy+=x*y; xd+=x*d; yd+=y*d;
        }
    }
    float n=8.f*h, inv=1.f/n;
    float mx=sx*inv, my=sy*inv, md=sd*inv;
    float vx=xx*inv-mx*mx+16.f, vy=yy*inv-my*my+16.f;
    float c=xy*inv-mx*my, q=xd*inv-mx*md, r=yd*inv-my*md;
    float det=vx*vy-c*c;
    // Gradients above are four times the central difference.
    float fx=std::clamp((q*vy-r*c)/det,-0.18f,0.18f);
    float fy=std::clamp((r*vx-q*c)/det,-0.18f,0.18f);
    float residual=dd*inv-md*md-0.90f*(fx*q+fy*r);
    return {std::abs(md-fx*mx-fy*my),std::sqrt(std::max(0.f,residual))};
}

// For an error with bias b and centered variance e, SSIM is
// (1-b^2/(mu1^2+mu2^2+C1))*(1-e/(var1+var2+C2)).
// Use the observed variance for both images. Work in RMS units,
// with a little extra floor for quantization and a noisy reference.
float block(const Workspace& w, int x, int y, Shift& up, Shift left,
            bool temporal) {
    int h=std::min(16,H-y);
    const Byte* a=w.now+(y/2)*S+x/2;
    Moments p=measure<16,W>(w.full+y*W+x,h);
    Moments m=measure<8,S>(a,h/2);
    Moments c=measure<8,S,2>(a,h/2);
    float denom=std::sqrt(2*p.var+C2+18.f);
    float contrast=std::sqrt(p.var);
    // The fine band responds to undersampling and thin geometry.
    // Broader bands also capture correlated denoising errors.
    // Partially relax contrast masking: complex glossy geometry
    // can change between renderers even when local contrast is high.
    float spatial=(1.40f*p.activity+0.94f*m.activity+0.53f*c.activity
                  +0.055f*contrast)/(0.78f*denom+2.f);
    float score=spatial;
    if (temporal) {
        up=match(a,w.old,x/2,y/2,h/2,left,up);
        const Byte* b=w.old+(y/2+up.dy)*S+x/2+up.dx;
        Change d=difference(a,b,h/2);
        // Motion, occlusion and relighting can all be unrelated
        // to sample error. Bound their influence on the ranking.
        float t=d.scatter/denom;
        float l=d.bias/std::sqrt(2*p.mean*p.mean+C1+64.f);
        // A large residual in a nearly uniform current patch is
        // especially ambiguous (e.g. newly uncovered background).
        float support=0.50f+0.50f*contrast/(contrast+2.f);
        score+=support*(0.95f*t/(1.f+1.8f*t)+0.35f*l/(1.f+2.5f*l));
    }
    return score;
}
} // namespace

extern "C" void estimate(const unsigned char* current,
                         const unsigned char* previous, float* risk) {
    std::unique_ptr<Workspace> w(new Workspace);
    if (previous) {
        luma(previous,w->full);
        reduce(w->full,w->old);
    }
    luma(current,w->full);
    reduce(w->full,w->now);
    Shift up[X]{};
    for (int j=0; j<Y; ++j) {
        Shift left{};
        for (int i=0; i<X; ++i) {
            w->score[j][i]=block(*w,i*16,j*16,up[i],left,previous!=nullptr);
            left=up[i];
        }
    }
    // Modest spatial prior for neighboring tiles on the same
    // surface, including flat tiles with little direct evidence.
    for (int j=0; j<Y; ++j) {
        for (int i=0; i<X; ++i) {
            float s=w->score[j][i];
            float neighbors=w->score[j][std::max(i-1,0)]+w->score[j][std::min(i+1,X-1)]
                           +w->score[std::max(j-1,0)][i]+w->score[std::min(j+1,Y-1)][i];
            risk[j*X+i]=0.84f*s+0.04f*neighbors;
        }
    }
}
