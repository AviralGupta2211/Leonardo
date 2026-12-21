// One pending first-surface group per pixel, in thread-local registers.
// Share only the unblocked integral. All path samples, including shadows
// and blocked/visible MIS evidence, still use their own surface.
struct GlintGroup {
    float3 raySum,normalSum,face;
    float4 base;
    float roughSum,lo,hi;
    uint objId,count;
};

inline float3 glintEvaluate(thread const GlintGroup& g,device const float4* shot) {
    float inv=1.0f/float(g.count);
    float3 origin=shot[0].xyz+(g.raySum*inv+offset*g.face);
    float3 n=normalize(g.normalSum),v=-normalize(g.raySum);
    float rough=g.roughSum*inv;
    float3 f0=mix(float3(0.04f),g.base.xyz,g.base.w);
    float3 kd=0.96f*(1-g.base.w)*g.base.xyz;
    // Only response.xyz is integrated. The mixture PDF in .w is unused.
    Finish mat={n,v,f0,kd,saturate(dot(n,v)),rough*rough,0.0f};
    float3 light=0;
    for(uint i=0;i<4;++i) {
        Lamp area=lamp(shot,i);
        light+=glintLamp(mat,area,origin,g.face);
    }
    return float(g.count)*light;
}

inline void glintPush(thread GlintGroup& g,device const float4* shot,thread float3& predicted,
                      uint obj,float4 base,float3 eyeRay,float3 n,float3 ng,float rough,float nv) {
    if(g.count>0u) {
        float inv=1.0f/float(g.count);
        float3 dp=eyeRay-g.raySum*inv;
        float3 dn=n-g.normalSum*inv;
        float3 dg=ng-g.face;
        float lo=min(rough,g.lo),hi=max(rough,g.hi);
        // Guard against separate layers and bevels, even with one material.
        // The angular tolerance scales with the narrowest GGX slope width.
        float angle=0.14f*lo*lo;
        bool merge=obj==g.objId && all(base==g.base) && hi<=1.12f*lo &&
            dot(dg,dg)<=1.e-6f && dot(dn,dn)<=angle*angle &&
            abs(dot(dp,ng))<=2.e-5f && dot(dp,dp)<=4.e-6f*dot(eyeRay,eyeRay) &&
            nv>=0.10f && -dot(g.normalSum*inv,g.raySum)>=0.10f*length(g.raySum);
        if(merge) {
            g.raySum+=eyeRay;
            g.normalSum+=n;
            g.roughSum+=rough;
            g.lo=lo;
            g.hi=hi;
            g.count++;
            return;
        }
        // Emit every incompatible group with its own sample multiplicity,
        // including a single thin, bright facet in the middle of a pixel.
        predicted+=glintEvaluate(g,shot);
    }
    g=GlintGroup{eyeRay,n,ng,base,rough,rough,rough,obj,1u};
}
