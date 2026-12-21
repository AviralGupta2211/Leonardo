// Camera coordinates with the image plane at -1. A millimetre in a tilted
// part can span many depth bins. Use both local tangent planes to test support.
inline float3 viewRay(uint2 q, uint2 size) {
    float2 s=(float2(q)+0.5f-0.5f*float2(size))*(36.0f/(59.0f*float(size.x)));
    return float3(s.x,-s.y,-1.0f);
}

inline float3 compand(float3 v) { return sqrt(max(v,0.0f)+0.005f); }

kernel void relay_filter(device const packed_float3* film [[buffer(0)]],
    device const packed_float3* previous [[buffer(1)]],
    device packed_float3* filtered [[buffer(2)]],
    constant uint4& spec [[buffer(3)]], constant uint& stepIndex [[buffer(4)]],
    uint2 pixel [[thread_position_in_grid]]) {
    if(any(pixel>=spec.xy)) return;
    uint p=pixel.x+spec.x*pixel.y,n=spec.x*spec.y;
    float3 center=stepIndex?float3(previous[p]):float3(film[p]);
    float3 g=film[3*n+p],a=film[2*n+p];
    float3 position=viewRay(pixel,spec.xy)*g.x;
    float3 c=compand(center);
    float3 sum=4*center;
    float total=4;
    int h=1<<stepIndex;
    float levels=float(stepIndex);
    float rangeWeight=(0.55f+0.31f*float(spec.z))*(0.7f+1.9f*levels);
    float lateral=0.001f+g.x*(0.5f+0.15f*h)/float(spec.x);
    for(int j=-1;j<=1;j++) for(int i=-1;i<=1;i++) {
        if(!(i||j)) continue;
        uint2 q=uint2(int2(pixel)+h*int2(i,j));
        if(any(q>=spec.xy)) continue;
        uint k=q.x+spec.x*q.y;
        float3 v=stepIndex?float3(previous[k]):float3(film[k]);
        float3 f=film[3*n+k],b=film[2*n+k];
        float3 d=viewRay(q,spec.xy)*f.x-position;
        float3 dn=a-b,df=g-f;
        float pad=(abs(dot(d,a))+abs(dot(d,b)))/lateral;
        float discontinuity=pad*pad+39.0f*dot(dn,dn)+90*df.y*df.y+44*df.z*df.z;
        float3 chroma=c-compand(v);
        float range=dot(chroma,chroma)*rangeWeight;
        float spatial=i*j==0?2.0f:1.0f;
        float w=spatial/(1+discontinuity+range);
        total+=w;
        sum+=w*v;
    }
    filtered[p]=packed_float3(sum/total);
}

inline uchar3 relayAgX(float3 rgb,device const uchar4* lut) {
    float3 f=4.0f*log2(1.0f+512.0f*clamp(rgb,0.0f,127.998046875f));
    uint3 xyz=min(uint3(f),uint3(63u));
    uint start=xyz.x+65u*xyz.y+4225u*xyz.z;
    float3 w=f-float3(xyz);
    float3 value=0;
    for(uint j=0;j<4;j++) {
        uint k=start+(j&1)*65+(j>>1)*4225;
        float a=(j&1?w.y:1-w.y)*(j&2?w.z:1-w.z);
        value+=a*mix(float3(lut[k].xyz),float3(lut[k+1].xyz),w.x);
    }
    return uchar3(clamp(value+0.5f,0.0f,255.0f));
}

kernel void relay_display(device const packed_float3* film [[buffer(0)]],
    device const packed_float3* filtered [[buffer(1)]],
    device const uchar4* lut [[buffer(2)]], constant uint4& spec [[buffer(3)]],
    constant uint& iterations [[buffer(4)]], device uchar* out [[buffer(5)]],
    device atomic_uint* errors [[buffer(6)]], uint2 pixel [[thread_position_in_grid]]) {
    if(any(pixel>=spec.xy)) return;
    uint p=pixel.x+pixel.y*spec.x,n=spec.x*spec.y;
    float3 base=iterations ? float3(filtered[p]):float3(film[p]);
    float3 signedDetail=film[n+p];
    float3 rgb=base+signedDetail;
    if(!all(isfinite(rgb))||!all(isfinite(float3(film[2*n+p])))||
       !all(isfinite(float3(film[3*n+p])))||!all(isfinite(float3(film[p])))) {
        atomic_fetch_or_explicit(errors,1u,memory_order_relaxed);
        return;
    }
    uchar3 bytes=relayAgX(rgb,lut);
    out[3*p]=bytes.r; out[3*p+1]=bytes.g; out[3*p+2]=bytes.b;
}
