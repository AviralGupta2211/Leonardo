// The first pass pools numerator and denominator separately. A nearly
// weightless blocked event must not get an equal vote with a bright one.
// Subsequent passes diffuse the ratio, using the fixed unoccluded response
// as support (a dark pixel supplies little information about a bright lamp).
inline float3 signalScale(float3 predicted) {
    // A small pedestal in the transfer control avoids dividing by dark
    // quadrature tails. It cancels at display for a single observation.
    return signalSplit?float3(1):predicted+(signalTransfer?0.004f:0.0f);
}

struct SignalTap {
    float3 normal, guide, numerator, denominator, indirect, scale;
};

inline SignalTap signalRead(device const SignalFilm* film,device const SignalPair* previous,
                            uint p,uint stepIndex) {
    SignalFilm f=film[p];
    SignalTap tap;
    tap.normal=float3(half3(f.normal));
    tap.guide=f.guide;
    tap.scale=signalScale(float3(half3(f.predicted)));
    if(stepIndex) {
        tap.denominator=tap.scale;
        tap.numerator=tap.scale*float3(half3(previous[p].transfer));
        tap.indirect=float3(half3(previous[p].indirect));
    } else {
        tap.numerator=float3(half3(f.direct));
        tap.denominator=(signalSplit || signalTransfer)
            ?tap.scale:tap.numerator+float3(half3(f.blocked));
        tap.indirect=float3(f.raw)-tap.numerator;
    }
    return tap;
}

inline float3 signalRatio(float3 a,float3 b) {
    // Zero sampled support is unknown. Use zero if even the neighborhood
    // has no evidence. No clipping or shrinkage of positive glints.
    return a/select(b,float3(1),b==float3(0));
}

inline float signalDistance(float3 a,float3 b) {
    float3 x=sqrt(max(a,0.0f)+0.005f),y=sqrt(max(b,0.0f)+0.005f);
    float3 d=(x-y)/(x+y);
    return dot(d,d);
}

kernel void relay_filter(device const SignalFilm* film [[buffer(0)]],
    device const SignalPair* previous [[buffer(1)]],
    device SignalPair* filtered [[buffer(2)]],
    constant uint4& spec [[buffer(3)]], constant uint& stepIndex [[buffer(4)]],
    uint2 pixel [[thread_position_in_grid]]) {
    if(any(pixel>=spec.xy)) return;
    uint p=pixel.x+spec.x*pixel.y;
    SignalTap c=signalRead(film,previous,p,stepIndex);
    float3 g=c.guide,a=c.normal;
    float3 position=viewRay(pixel,spec.xy)*g.x;
    float3 num=4*c.numerator,den=4*c.denominator;
    float3 rest=2*c.indirect;
    float total=2;
    int h=1<<max(int(stepIndex)-1,0);
    float lateral=0.001f+g.x*(0.5f+0.15f*h)/float(spec.x);
    // Early passes should not select neighbors by noisy path color.
    // Later passes can discriminate edges in the reconstructed transport.
    float level=float(stepIndex);
    float range=(0.35f+0.15f*float(spec.z))*level*level;
    for(int j=-1;j<=1;j++) for(int i=-1;i<=1;i++) {
        if(!(i||j)) continue;
        uint2 q=uint2(int2(pixel)+h*int2(i,j));
        if(any(q>=spec.xy)) continue;
        SignalTap v=signalRead(film,previous,q.x+spec.x*q.y,stepIndex);
        float3 f=v.guide,b=v.normal;
        if((f.x==0)!=(g.x==0)) continue;
        float3 d=viewRay(q,spec.xy)*f.x-position;
        float pad=(abs(dot(d,a))+abs(dot(d,b)))/lateral;
        float3 dn=a-b,df=g-f;
        float material=df.z/(0.10f+g.z+f.z);
        float edge=0.14f*pad*pad+16*dot(dn,dn)+80*df.y*df.y+14*material*material;
        float spatial=i*j==0?2.0f:1.0f;
        float support=spatial/((1+edge)*(1+edge));

        // Indirect radiance includes unsampled sky directions, reflections
        // of other surfaces, and any additional bounces requested by Relay.
        float w=support/(1+range*signalDistance(c.indirect,v.indirect));
        total+=w;
        rest+=w*v.indirect;

        if(!signalLocal) {
            // Predicted radiance is independent of shadow and BSDF draws.
            // Limit sharing across different lobes without clipping energy.
            float mismatch=signalDistance(c.scale,v.scale);
            float weightD=support/((1+3*mismatch)*(1+3*mismatch));
            if(stepIndex) {
                weightD/=1+range*signalDistance(c.numerator,v.numerator);
            }
            num+=weightD*v.numerator;
            den+=weightD*v.denominator;
        }
    }
    filtered[p].transfer=packed_half3(half3(signalRatio(num,den)));
    filtered[p].indirect=packed_half3(half3(rest/total));
}
