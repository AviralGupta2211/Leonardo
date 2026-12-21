// Substitute for lathe_path after lathe_shade and flux_focus. Mode 0 strips
// the entire control. Modes 1/2/3 use F0, gated only by fixed vertex data.
#if !defined(BALANCE_MODE) || BALANCE_MODE < 0 || BALANCE_MODE > 3
#error "Expected BALANCE_MODE 0, 1, 2 or 3"
#endif
#if BALANCE_MODE && BALANCE_ORDER != 4 && BALANCE_ORDER != 8 && BALANCE_ORDER != 16
#error "Expected BALANCE_ORDER 4, 8 or 16"
#endif

namespace lathe_path {
constant float pi=3.14159265359f;

inline float powerWeight(float a,float b) {
    return a*a/max(1.0e-25f,a*a+b*b);
}
inline float2 samplePair(uint key,uint sampleId, uint dim) {
    // Randomly shifted stratification. Distinct slopes avoid reusing the same
    // direction for the camera, BRDF and each of the four lights.
    uint scramble = hash32(dim+17u);
    float2 slope = float2(rand01(scramble),rand01(scramble+1));
    return fract(float2(rand01(key+scramble),rand01(key-scramble))+float(sampleId)*slope);
}

struct Surface {
    float3 n, view, f0, diffuse;
    float nv, a, pSpec;
};

inline float3 sampleDirection(thread const Surface& surf,float2 u,bool spec) {
    float3 n=surf.n;
    if (!spec) return normalize(radial(n,2*pi*u.y)*sqrt(u.x)+n*sqrt(1.0f-u.x));
    // Visible GGX normal sampling in the stretched frame.
    float3 v=normalize(surf.a*(surf.view-n*surf.nv)+n*surf.nv);
    float3 t=cross(n,v);
    if(dot(t,t)<1.0e-10f) t=radial(n,0);
    else t=normalize(t);
    float3 b=cross(v,t);
    float x=sqrt(u.x)*cos(2*pi*u.y);
    float y=sqrt(u.x)*sin(2*pi*u.y);
    y=mix(sqrt(max(0.0f,1.0f-x*x)),y,0.5f*(1+dot(n,v)));
    float3 h=t*x+b*y+v*sqrt(max(0.0f,1-x*x-y*y));
    h=normalize(surf.a*(h-n*dot(h,n))+n*max(0.0f,dot(h,n)));
    return normalize(reflect(-surf.view,h));
}

#if BALANCE_MODE
// Separable Smith with unit Fresnel. Keep correlated Smith below for P.
inline float unitResponse(float pReflection,float nl,float lensL) {
    return pReflection*(2*nl/(nl+lensL));
}
#endif

// Return f(view, light)*cos(theta_light) and the mixture PDF.
#if BALANCE_MODE
inline float4 transport(thread const Surface& m, float3 dir, thread float& unit) {
    unit=0;
#else
inline float4 transport(thread const Surface& m, float3 dir) {
#endif
    float nl=dot(m.n,dir);
    if(nl<=0) return float4(0);
    float3 h=normalize(dir+m.view);
    float nh=saturate(dot(m.n,h));
    float a2=m.a*m.a;
    float den=(1-nh*nh)+nh*nh*a2;
    float D=a2/(pi*den*den);
    float lensV=sqrt(a2+(1-a2)*m.nv*m.nv);
    float lensL=sqrt(a2+(1-a2)*nl*nl);
    float pReflection=D/(2*(m.nv+lensV));
#if BALANCE_MODE
    unit=unitResponse(pReflection,nl,lensL);
#endif
    float fresnelWeight=fifth(1.0f-saturate(dot(dir,h)));
    float3 F=mix(m.f0,float3(1),fresnelWeight);
    float3 micro=F*(0.5f*D*nl/(nl*lensV+m.nv*lensL));
    float3 diffuse=m.diffuse*(nl/pi);
    return float4(micro+diffuse,mix(nl/pi,pReflection,m.pSpec));
}

inline float solidAngle(float r2) {
    return (2*pi*r2)/(1+sqrt(max(0.0f,1-r2)));
}

#if BALANCE_MODE
inline float4 transport(thread const Surface& m, float3 dir) {
    float unit;
    return transport(m,dir,unit);
}

inline float credit(thread const Surface& m,float3 axis,float r,float rough) {
    float3 x=radial(m.n,0), y=cross(m.n,x);
    float3 v=float3(dot(m.view,x),dot(m.view,y),m.nv);
    float3 a=float3(dot(axis,x),dot(axis,y),dot(axis,m.n));
    return flux_eval(v,a,r,rough,BALANCE_ORDER);
}

inline bool inCap(float3 axis,float r,float3 dir) {
    // Forward distance test retains small caps even if 1-r*r rounds to 1.
    float z=dot(axis,dir);
    float3 delta=axis-z*dir;
    return z>0 && dot(delta,delta)<r*r;
}

// Divide the power weight by the sampling density. This form extends
// w_B/p to zero at p=0. Both techniques use the full, unclipped cap area.
inline float debit(float unit,float pdf,float omega,bool fromBSDF) {
    float t=pdf*omega;
    return unit*omega*(fromBSDF?t:1.0f)/(1+t*t);
}
#endif

template<bool tree>
inline float3 path(uint4 counts, uint key, uint s, float3 o, float3 ray,
                   device const float4* edges, device const float4* materials,
                   device const float4* shot, device const Body* bodies, device const Node* nodes) {
    float3 radiance=0, weight=1;
    float prevPDF=0;
#if BALANCE_MODE
    #pragma clang loop unroll(disable)
#endif
    for (uint bounce=0;bounce<=4;++bounce) {
        Hit hit=lathe_geometry::trace<false,tree>(bodies,edges,counts.x,o,ray,epsilonRay,5000,nodes);
        float3 light=0;
        bool isLight=false;
        for (uint l=0;l<counts.w;++l) {
            float4 sphere=shot[2*l+2];
            float3 q=sphere.xyz-o;
            float z=dot(ray,q);
            float disc=sphere.w*sphere.w-dot(q-z*ray,q-z*ray);
            if(z<=0 || disc<=0 || z-sqrt(disc)>=hit.t) continue;
            hit.t=z-sqrt(disc);
            isLight=true;
            float omega=solidAngle(sphere.w*sphere.w/dot(q,q));
            light=shot[2*l+3].xyz*(bounce==0?1.0f:powerWeight(prevPDF*omega,1.0f));
        }
        if(isLight) return radiance+weight*light;
        if(hit.id<0) return radiance+weight*sky;
        if(bounce==4) break;
        uint id=2*bodies[hit.id].info.z;
        float4 base=materials[id];
        float rough=roughness(materials[id+1],hit.local);
        float3 n=hit.normal;
        if(dot(ray,n)>0) n=-n;
        float nv=saturate(-dot(n,ray));
        float3 f0=mix(float3(0.04f),base.xyz,base.w);
        float3 diffuse=base.xyz*(1-base.w)*0.96f;
        float spec=mix(dot(f0,float3(0.33333333f)),1.0f,fifth(1-nv));
        float pSpec=clamp(spec/(spec+dot(diffuse,float3(0.33333333f))+1e-8f),0.08f,0.98f);
        Surface surf={n,-ray,f0,diffuse,nv,rough*rough,pSpec};
        o=fma(ray,float3(hit.t),o)+n*epsilonRay;
        uint dim=12*bounce;
#if BALANCE_MODE
        // Lathe v1 has at most four lights. Remember the same gate for Y
        // even if X falls below the horizon or its shadow ray is blocked.
        uint enabled=0;
        #pragma clang loop unroll(disable)
#endif
        for (uint l=0;l<counts.w;++l) {
            float4 sphere=shot[2*l+2];
            float3 q=sphere.xyz-o;
            float d=length(q);
            float3 axis=q/d;
            float r=min(0.999999f,sphere.w/d);
            if(dot(n,axis)<=-r) continue;
            float omega=solidAngle(r*r);
#if BALANCE_MODE
            // Procedural finishes can move roughness outside flux's domain.
            bool use=bounce==0 && rough>=0.1f && rough<=1.0f;
#if BALANCE_MODE == 3
            // Avoid grazing views and low centers. A cheap planar GGX
            // overlap times mean view Fresnel estimates highlight strength.
            float3 miss=axis-reflect(-surf.view,n);
            use=use && nv>=0.35f && dot(n,axis)>=0.2f &&
                spec*diskLobe(r*r,dot(miss,miss),4*surf.a*surf.a)>=0.01f;
#endif
#if BALANCE_MODE >= 2
            if(use && lathe_geometry::trace<true,tree>(bodies,edges,counts.x,o,axis,
                    epsilonRay,d-sphere.w,nodes).id>=0) use=false;
#endif
            float3 gain=shot[2*l+3].xyz*f0;
            if(use) {
                enabled|=1u<<l;
                radiance+=gain*credit(surf,axis,r,rough);
            }
#endif
            float2 u=samplePair(key,s,dim+l);
            float z=1-u.x*(omega/(2*pi));
            float3 dir=normalize(z*axis+sqrt(max(0.0f,1-z*z))*radial(axis,u.y*2*pi));
            if(dot(dir,n)<=0) continue;
#if BALANCE_MODE
            float unit;
            float4 response=transport(surf,dir,unit);
            if(use) radiance-=gain*debit(unit,response.w,omega,false);
#else
            float4 response=transport(surf,dir);
#endif
            float limit=d*(z-sqrt(max(0.0f,r*r+z*z-1)));
            if(lathe_geometry::trace<true,tree>(bodies,edges,counts.x,o,dir,epsilonRay,limit,nodes).id>=0)
                continue;
            float balance=powerWeight(1.0f,response.w*omega);
            radiance+=weight*shot[2*l+3].xyz*response.xyz*(balance*omega);
        }
        float2 u=samplePair(key,s,dim+5);
        bool glossy=samplePair(key,s,dim+6).x<pSpec;
        ray=sampleDirection(surf,u,glossy);
#if BALANCE_MODE
        float unit;
        float4 b=transport(surf,ray,unit);
        // Test the one shared draw against all caps, irrespective of the next hit.
        if(enabled && dot(n,ray)>0) {
            for(uint l=0;l<counts.w;++l) {
                if(!(enabled & (1u<<l))) continue;
                float4 sphere=shot[2*l+2];
                float3 q=sphere.xyz-o;
                float d=length(q);
                float r=min(0.999999f,sphere.w/d);
                if(!inCap(q/d,r,ray)) continue;
                float omega=solidAngle(r*r);
                radiance-=shot[2*l+3].xyz*f0*debit(unit,b.w,omega,true);
            }
        }
#else
        float4 b=transport(surf,ray);
#endif
        if(b.w<=0 || !isfinite(b.w)) break;
        prevPDF=b.w;
        weight*=b.xyz/b.w;
        if(max(weight.x,max(weight.y,weight.z))<0.0001f) break;
    }
    return radiance;
}
} // namespace lathe_path
