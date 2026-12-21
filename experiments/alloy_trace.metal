// Rigid triangle instance study. Area light normalization is evaluated in scene units.
#include <metal_stdlib>
#include <metal_raytracing>
using namespace metal;
using namespace raytracing;

constant float pi=3.14159265359f;
constant float offset=0.000012f;

uint scramble(uint x) {
    x^=x>>16; x*=0x7feb352du; x^=x>>15; x*=0x846ca68bu;
    return x^(x>>16);
}
float randomValue(uint x) { return float(scramble(x)>>8)*(1.0f/16777216.0f); }
float2 pairSample(uint key,uint sample,uint dimension) {
    uint k=scramble(dimension+127u);
    float2 base=float2(randomValue(key^k),randomValue(key^(k+1)));
    // Permute and reflect each separately shifted two-dimensional lattice.
    float2 step=float2(0.754877666f,0.569840296f);
    if (k&1) step=step.yx;
    if (k&2) step.x=-step.x;
    return fract(base+step*float(sample^(k&7)));
}

struct Finish { float3 n,v,f0,kd; float nv,a,prob; };

float3 azimuth(float3 n,float phi) {
    float3 t=normalize(cross(n,abs(n.z)<0.8f ? float3(0,0,1) : float3(1,0,0)));
    return cos(phi)*t+sin(phi)*cross(n,t);
}

float fifth(float x) { return x*x*x*x*x; }
float weight(float a,float b) { return a*a/max(1.0e-28f,a*a+b*b); }

float3 sampleRay(thread const Finish& m,float2 u,bool glossy) {
    if(!glossy) return azimuth(m.n,2*pi*u.y)*sqrt(u.x)+m.n*sqrt(1-u.x);
    float3 v=normalize(m.a*(m.v-m.n*m.nv)+m.n*m.nv);
    float3 t=cross(m.n,v);
    t=dot(t,t)<1.0e-10f?azimuth(m.n,0):normalize(t);
    float x=sqrt(u.x)*cos(2*pi*u.y);
    float y=mix(sqrt(max(0.0f,1-x*x)),sqrt(u.x)*sin(2*pi*u.y),0.5f*(1+dot(m.n,v)));
    float3 h=t*x+cross(v,t)*y+v*sqrt(max(0.0f,1-x*x-y*y));
    h=normalize(m.a*(h-m.n*dot(h,m.n))+m.n*max(0.0f,dot(h,m.n)));
    return normalize(reflect(-m.v,h));
}

float4 response(thread const Finish& m,float3 wi) {
    float nl=dot(m.n,wi);
    if(nl<=0) return float4(0);
    float3 h=normalize(m.v+wi);
    float nh=saturate(dot(h,m.n)), a2=m.a*m.a;
    float q=1-nh*nh*(1-a2);
    float D=a2/(pi*q*q);
    float lv=sqrt(a2+(1-a2)*m.nv*m.nv),ll=sqrt(a2+(1-a2)*nl*nl);
    float3 F=mix(m.f0,float3(1),fifth(1-saturate(dot(h,wi))));
    float3 spec=F*(0.5f*D*nl/max(1e-16f,nl*lv+m.nv*ll));
    float pdf=mix(nl/pi,D/(2*(m.nv+lv)),m.prob);
    return float4(spec+m.kd*(nl/pi),pdf);
}

struct Lamp {
    float4 p,u,v;
    float3 color;
    float3 normal() const { return cross(u.xyz,v.xyz); }
    float area() const {return u.w*v.w;}
    float3 intensity() const {return color*(p.w/(pi*area()));}
    float pdf(float3 dir,float d2) const {
        return d2/(area()*max(1e-7f,dot(dir,normal())));
    }
    bool covers(float3 o,float3 dir,float limit,thread float& d) const {
        float cosL=dot(dir,normal());
        if (cosL<1e-6f) return false;
        d=dot(p.xyz-o,normal())/cosL;
        if(d<=0 || d>=limit) return false;
        float3 e=o+d*dir-p.xyz;
        return 2*abs(dot(e,u.xyz))<u.w && 2*abs(dot(e,v.xyz))<v.w;
    }
};

inline Lamp lamp(device const float4* shot,uint i) {
    device const float4* a=shot+4*i+4;
    return Lamp{a[0],a[1],a[2],a[3].xyz};
}

float3 trace(instance_acceleration_structure scene,device const float4* tri,
             device const uint* prefix,device const packed_float3* matrices,
             device const float4* shot,float3 origin,float3 dir,uint key,uint s,uint mode,
             thread float3& albedo,thread float3& normal) {
    intersector<triangle_data,instancing> closest;
    closest.assume_geometry_type(geometry_type::triangle);
    intersector<triangle_data,instancing> shadow;
    shadow.assume_geometry_type(geometry_type::triangle);
    shadow.accept_any_intersection(true);
    float3 L=0,T=1;
    float prior=0;
    uint n=1+min(mode,3u);
    for(uint depth=0;depth<=n;depth++) {
        auto hit=closest.intersect(ray(origin,dir,offset,200.0f),scene,0xff);
        float limit=hit.type==intersection_type::none ? 200.0f : hit.distance;
        if(depth>0) {
            for(uint j=0;j<4;++j) {
                Lamp area=lamp(shot,j);
                float t;
                if(area.covers(origin,dir,limit,t)) {
                    L+=T*area.intensity()*weight(prior,area.pdf(dir,t*t));
                }
            }
        }
        if(hit.type==intersection_type::none) return L+T*shot[20].xyz;
        if(depth==n) break;
        uint obj=hit.instance_id;
        device const float4* p=tri+8*(prefix[obj]+hit.primitive_id);
        float2 b=hit.triangle_barycentric_coord;
        float3 u=p[3].xyz*(1-b.x-b.y)+p[4].xyz*b.x+p[5].xyz*b.y;
        float3 ng=normalize(cross(p[1].xyz-p[0].xyz,p[2].xyz-p[0].xyz));
        device const packed_float3* m=matrices+4*obj;
        float3x3 M=float3x3(float3(m[0]),float3(m[1]),float3(m[2]));
        ng=M*ng;
        if(dot(dir,ng)>0) ng=-ng;
        float3 ns=dot(u,u)>1e-8f ? normalize(M*u) : ng;
        if (dot(ns,ng)<0) ns=-ns;
        if (dot(ns,dir)>=-1e-5f) ns=ng;
        float4 base=p[6];
        float rough=p[7].x;
        if(p[7].y>0) {
            float2 q=p[0].xy*(1-b.x-b.y)+p[1].xy*b.x+p[2].xy*b.y;
            float t=length(q)*420;
            uint k=uint(t);
            float noise=mix(randomValue(k),randomValue(k+1),smoothstep(0.0f,1.0f,fract(t)));
            rough=clamp(rough+0.075f*(noise-0.5f),0.08f,1.0f);
        }
        if(!depth) {
            albedo+=base.xyz;
            normal+=float3(dot(ns,shot[2].xyz),dot(ns,shot[3].xyz),-dot(ns,shot[1].xyz));
        }
        float nv=saturate(-dot(dir,ns));
        float3 f0=mix(float3(0.04f),base.xyz,base.w);
        float3 kd=0.96f*(1-base.w)*base.xyz;
        float spec=mix(dot(f0,float3(1.0f/3)),1.0f,fifth(1-nv));
        Finish mat={ns,-dir,f0,kd,nv,rough*rough,clamp(spec/(spec+dot(kd,float3(1.0f/3))+1e-6f),0.08f,0.98f)};
        origin+=dir*limit+offset*ng;
        uint dim=1+8*depth;
        for(uint j=0;j<4;++j) {
            Lamp a=lamp(shot,j);
            float2 sample=pairSample(key,s,dim+j)-0.5f;
            float3 delta=a.p.xyz+a.u.xyz*(a.u.w*sample.x)+a.v.xyz*(a.v.w*sample.y)-origin;
            if(dot(delta,a.normal())<=0 || dot(delta,ng)<=0 || dot(delta,ns)<=0) continue;
            float d=length(delta);
            float3 wi=delta/d;
            float pdf=a.pdf(wi,d*d);
            float4 r=response(mat,wi);
            if(shadow.intersect(ray(origin,wi,offset,d),scene,0xff).type!=intersection_type::none)
                continue;
            L+=T*r.xyz*a.intensity()*(weight(pdf,r.w)/pdf);
        }
        bool glossy=pairSample(key,s,dim+6).x<mat.prob;
        dir=sampleRay(mat,pairSample(key,s,dim+5),glossy);
        if (dot(dir,ng)<=0) break;
        float4 r=response(mat,dir);
        if(r.w<=0) break;
        T*=r.xyz/r.w;
        prior=r.w;
    }
    return L;
}

kernel void alloy_trace(instance_acceleration_structure scene [[buffer(0)]],
         device const float4* tri [[buffer(1)]],device const uint* prefix [[buffer(2)]],
         device const packed_float3* matrices [[buffer(3)]],device const float4* shot [[buffer(4)]],
         constant uint4& spec [[buffer(5)]],constant uint& seed [[buffer(6)]],
         device packed_float3* film [[buffer(7)]],uint2 pixel [[thread_position_in_grid]]) {
    if(any(pixel>=spec.xy)) return;
    uint p=pixel.x+spec.x*pixel.y,n=spec.x*spec.y;
    uint key=scramble(p+seed*2147483u);
    float3 color=0,albedo=0,normal=0;
    for(uint s=0;s<spec.z;s++) {
        float2 sample=pairSample(key,s,0);
        float2 q=(float2(pixel)+sample-0.5f*float2(spec.xy))*(2*shot[0].w/float(spec.x));
        float3 dir=normalize(shot[1].xyz+q.x*shot[2].xyz-q.y*shot[3].xyz);
        color+=trace(scene,tri,prefix,matrices,shot,shot[0].xyz,dir,key,s,spec.w,albedo,normal);
    }
    float inv=1.0f/float(spec.z);
    film[p]=packed_float3(color*inv);
    film[n+p]=packed_float3(albedo*inv);
    film[2*n+p]=packed_float3(normal*inv);
}
