// Concatenated after lathe_geometry.metal. All transport is in scene linear RGB.
constant float3 sky = float3(0.065f,0.085f,0.115f);
constant float epsilonRay = 0.00008f;

inline float3 trilinear(device const uchar4* data, float3 rgb) {
    float3 p = min(log2(1.0f + 512.0f * max(rgb,0.0f))*4.0f,64.0f);
    uint3 j = min(uint3(p),63u);
    float3 f = p - float3(j);
    uint k = j.x + 65u*j.y + 4225u*j.z;
    float3 c = float3(0.0f);
    for (uint b=0;b<2;++b) for(uint g=0;g<2;++g) {
        uint i=k+b*4225u+g*65u;
        float3 a=float3(data[i].xyz), z=float3(data[i+1].xyz);
        c+=mix(a,z,f.x)*(b?f.z:1-f.z)*(g?f.y:1-f.y);
    }
    return c;
}

inline uint hash32(uint x) {
    x ^= x >> 16; x *= 0x7feb352du;
    x ^= x >> 15; x *= 0x846ca68bu;
    return x ^ (x >> 16);
}
inline float rand01(uint x) {
    return float(hash32(x) >> 8) * (1.0f/16777216.0f);
}
inline float2 sample2(uint key, uint s) {
    return fract(float2(rand01(key),rand01(key+153u))+
                 float(s)*float2(0.754877666f,0.569840291f));
}
inline float3 radial(float3 axis, float phi) {
    float3 u = normalize(cross(axis, abs(axis.z)<0.95f?float3(0,0,1):float3(0,1,0)));
    return cos(phi)*u + sin(phi)*cross(axis,u);
}
inline float fifth(float x) {
    float a=x*x;
    return x*a*a;
}

// Integral of a^2/(pi*(a^2+|x|^2)^2) over a disk of radius r whose
// center is d from the origin. The angular mapping to a planar lobe is
// approximate. Rationalize the tail to avoid loss near zero.
inline float diskLobe(float r2, float d2, float a2) {
    float u = r2 - d2 - a2;
    float v = 4.0f*r2*a2;
    float t = sqrt(u*u+v);
    return u<0 ? 0.5f*v/(t*(t-u)) : 0.5f*(1.0f+u/t);
}

inline float roughness(float4 material, float3 local) {
    float rough=material.x;
    if(material.y==0) return rough;
    if(material.y==2) {
        int3 p=int3(floor(local*145.0f));
        float noise=rand01(uint(p.x)*10007u+uint(p.y)*104729u+uint(p.z));
        return rough+0.05f*(noise-0.5f);
    }
    return max(0.10f,rough+0.025f*sin(length(local.xy)*(material.y==3?1040.0f:400.0f)));
}

template<bool tree>
inline float3 shade(uint4 counts, uint mode, uint key, uint s, float3 o, float3 ray,
                    device const float4* edges, device const float4* materials,
                    device const float4* shot, device const Body* bodies, device const Node* nodes) {
    float3 radiance=0, throughput=1;
    for(uint depth=0;depth<2;++depth) {
        Hit hit = lathe_geometry::trace<false,tree>(bodies,edges,counts.x,o,ray,epsilonRay,5000.0f,nodes);
        if(depth==0) {
            float3 emissive=0;
            bool light=false;
            for(uint l=0;l<counts.w;++l) {
                float4 sphere=shot[2+2*l];
                float3 q=sphere.xyz-o;
                float z=dot(ray,q);
                float disc=sphere.w*sphere.w-dot(q-z*ray,q-z*ray);
                if(z>0 && disc>0 && z-sqrt(disc)<hit.t) {
                    hit.t=z-sqrt(disc);
                    emissive=shot[3+2*l].xyz;
                    light=true;
                }
            }
            if(light) return emissive;
        }
        if(hit.id<0) return radiance+throughput*sky;
        uint m=bodies[hit.id].info.z;
        float4 base=materials[2*m];
        float rough=roughness(materials[2*m+1],hit.local);
        float alpha=rough*rough;
        float3 n=hit.normal;
        if(dot(n,ray)>0) n=-n;
        float3 p=fma(ray,float3(hit.t),o)+n*epsilonRay;
        float nv=saturate(-dot(n,ray));
        float3 mirror=reflect(ray,n);
        float3 f0=mix(float3(0.04f),base.xyz,base.w);
        float3 fresnel=mix(f0,float3(1.0f-rough*0.6f),fifth(1.0f-nv));
        float3 kd=base.xyz*(1-base.w)*(1-fresnel);
        float3 brdf=kd*sky;
        for(uint l=0;l<counts.w;++l) {
            float4 sphere=shot[2+2*l];
            float3 q=sphere.xyz-p;
            float d=length(q);
            float3 axis=q/d;
            float r=min(0.99999f,sphere.w/d);
            float nl=dot(n,axis);
            if(nl<=-r) continue;
            float2 uv=sample2(key+l*15991u+depth*397u,s);
            float3 side=radial(axis,uv.y*6.2831853f);
            float sinT=r*sqrt(uv.x);
            float3 lightRay=sqrt(1.0f-sinT*sinT)*axis+sinT*side;
            float limit=d*sqrt(1.0f-sinT*sinT)-sphere.w*sqrt(1.0f-uv.x);
            if(dot(lightRay,n)<=0) continue;
            if(lathe_geometry::trace<true,tree>(bodies,edges,counts.x,p,lightRay,epsilonRay,limit,nodes).id>=0)
                continue;
            float r2=r*r;
            float dist2=dot(axis-mirror,axis-mirror);
            float width2=4.0f*alpha*alpha;
            float spec=diskLobe(r2,dist2,width2);
            float3 energy=shot[3+2*l].xyz;
            brdf+=energy*(kd*r2*dot(n,lightRay)+fresnel*spec);
        }
        radiance+=throughput*brdf;
        if(mode==0 || depth==1) return radiance+throughput*fresnel*sky;
        throughput*=fresnel;
        o=p;
        ray=normalize(mirror);
        if(mode>=2) {
            float2 uv=sample2(key+319u,s);
            float a=alpha*sqrt(uv.x/max(1.0e-6f,1-uv.x));
            float3 h=normalize(n+a*radial(n,6.2831853f*uv.y));
            ray=normalize(reflect(reflect(mirror,n),h));
            if(dot(ray,n)<=0) return radiance;
        }
    }
    return radiance;
}
