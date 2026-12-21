// Inserted after Relay's calibrated trace(). One lane owns each output pixel.
// Relay dispatches 16 x 8 groups on M3 Pro. With 32 consecutive lanes,
// XOR 1,16,17 are the other three pixels of a 2 x 2 square. XOR 8 pairs
// two separate squares. Neither member of that pair votes on its own count.
inline float quotaRisk(float3 color, float3 normal, float3 guide, uint width) {
    float light=sqrt(max(0.0f,dot(color,float3(0.3f,0.6f,0.1f))));
    float gloss=guide.x>0 ? saturate((0.46f-guide.y)*4.0f)*saturate(0.3f+2*guide.z) : 0;
    float4 v=float4(guide.x,guide.z,gloss,light);
    float4 a=simd_shuffle_xor(v,1);
    float4 b=simd_shuffle_xor(v,16);
    float4 c=simd_shuffle_xor(v,17);
    float4 lo=min(a,min(b,c)),hi=max(a,max(b,c));

    // Mean normals lose length across creases and mixed coverage. Do not
    // assign a large score to empty sky, whose guide and normal are zero.
    float3 m=(simd_shuffle_xor(normal,1)+simd_shuffle_xor(normal,16)
              +simd_shuffle_xor(normal,17))*(1.0f/3.0f);
    float coverage=(float(a.x>0)+float(b.x>0)+float(c.x>0))*(1.0f/3.0f);
    float bend=saturate(12.0f*(coverage-dot(m,m)));
    float depth=(hi.x-lo.x)*float(width)/max(hi.x,0.001f);
    float edge=max(bend,max(saturate((depth-2)*0.25f),saturate(3*(hi.y-lo.y))));
    float contrast=(hi.w-lo.w)/(hi.w+lo.w+0.2f);
    float shine=(a.z+b.z+c.z)*(1.0f/3.0f);
    // Heuristic variance proxy. Companding and saturation limit the influence
    // of a single bright path without clipping anything in the output film.
    return 1+8*edge+4*contrast*contrast+shine*(2+3*saturate(hi.w-0.5f));
}

inline float3 quotaCollect(float3 value, bool send, bool receive) {
    // Always shuffle, including in lanes that will discard the peer result.
    float3 incoming=simd_shuffle_xor(value,8);
    return (send ? float3(0) : value)+(receive ? incoming : float3(0));
}

inline uint quotaTrace(instance_acceleration_structure scene, device const float4* tri,
        device const uint* prefix, device const packed_float3* matrices,
        device const float4* shot, uint4 spec, uint seed, uint2 pixel,
        thread float3& color, thread float3& albedo, thread float3& normal, thread float3& guide) {
    // One packet is about a quarter of the budget, leaving at least one pilot.
    uint packet=(spec.z+2u)/4u;
    uint pilots=spec.z-packet;
    bool route=simd_sum(1u)==32u && packet>0u;
    bool send=false,receive=false;
    uint advance=0;
    uint2 target=pixel;
    uint key=scramble(pixel.x+spec.x*pixel.y+seed*2147483u);
    for(uint i=0;i<spec.z;++i) {
        if(route && i==pilots) {
            float inv=1.0f/float(pilots);
            float mine=quotaRisk(color*inv,normal*inv,guide*inv,spec.x);
            float peer=simd_shuffle_xor(mine,8);
            // Under variance V/n, moving k paths from low to high pays when
            // Vhigh*(n-k) > Vlow*(n+k). Strong relaxes that margin.
            float threshold=float(spec.z+(quotaStrong ? 0u : packet));
            bool give=peer*float(pilots)>mine*threshold;
            bool want=mine*float(pilots)>peer*threshold;
            // The uniform control swaps both packets on a disparity. This
            // keeps the predictor and routing live while preserving n each.
            send=give || (quotaUniform && want);
            receive=simd_shuffle_xor(uint(send),8)!=0u;
            uint2 other=simd_shuffle_xor(pixel,8);
            target=send ? other : pixel;
            key=scramble(target.x+spec.x*target.y+seed*2147483u);
            // Only a one-way transfer needs the recipient's next indices.
            advance=send && !receive ? packet : 0u;
        }
        uint s=i+advance;
        float2 sample=pairSample(key,s,0);
        float2 q=(float2(target)+sample-0.5f*float2(spec.xy))*(2*shot[0].w/float(spec.x));
        float3 dir=normalize(shot[1].xyz+q.x*shot[2].xyz-q.y*shot[3].xyz);
        float3 detail=0,nrm=0,g=0;
        float3 rgb=trace(scene,tri,prefix,matrices,shot,shot[0].xyz,dir,key,s,spec.w,detail,nrm,g);
        if(route && i>=pilots) {
            rgb=quotaCollect(rgb,send,receive);
            detail=quotaCollect(detail,send,receive);
            nrm=quotaCollect(nrm,send,receive);
            g=quotaCollect(g,send,receive);
        }
        color+=rgb;
        albedo+=detail;
        normal+=nrm;
        guide+=g;
    }
    return spec.z+uint(receive)*packet-uint(send)*packet;
}
