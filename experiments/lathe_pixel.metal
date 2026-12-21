template<bool tree>
inline void lathe_pixel(uint4 counts, uint4 spec, uint4 offset,
                       device const float4* edges, device const float4* materials,
                       device const uchar4* lut, device const float4* shot,
                       device const Body* bodies, device const Node* nodes,
                       device uchar* rgb, uint2 index) {
    index.y+=offset.x;
    uint id=index.y*spec.x+index.x;
    uint key=hash32(id+offset.y*2097143u);
    float3 eye=shot[0].xyz;
    float3 axis=normalize(shot[1].xyz-eye);
    float3 right=normalize(cross(axis,float3(0,0,1))),up=cross(right,axis);
    float scale=2.0f*tan(shot[0].w*0.00872664626f)/float(spec.y);
    float3 color=0;
    for(uint s=0;s<spec.z;++s) {
        float2 jitter=spec.z==1?float2(0.5f):sample2(key+3917u,s);
        float2 ij=(float2(index)+jitter-0.5f*float2(spec.xy))*scale;
        float3 dir=normalize(axis+ij.x*right-ij.y*up);
        if(spec.w==3)
            color+=lathe_path::path<tree>(counts,key,s,eye,dir,edges,materials,shot,bodies,nodes);
        else
            color+=shade<tree>(counts,spec.w,key,s,eye,dir,edges,materials,shot,bodies,nodes);
    }
    float3 mapped=trilinear(lut,color/float(spec.z));
    uchar3 bytes=uchar3(clamp(mapped+0.5f,0.0f,255.0f));
    rgb[id*3]=bytes.x; rgb[id*3+1]=bytes.y; rgb[id*3+2]=bytes.z;
}

kernel void lathe_tree(
    constant uint4& counts [[buffer(0)]], constant uint4& spec [[buffer(1)]],
    constant uint4& offset [[buffer(2)]], device const float4* edges [[buffer(3)]],
    device const float4* materials [[buffer(4)]], device const uchar4* lut [[buffer(5)]],
    device const float4* shot [[buffer(6)]], device const Body* bodies [[buffer(7)]],
    device const Node* nodes [[buffer(8)]], device uchar* rgb [[buffer(9)]],
    uint2 index [[thread_position_in_grid]]) {
    lathe_pixel<true>(counts,spec,offset,edges,materials,lut,shot,bodies,nodes,rgb,index);
}

kernel void lathe_linear(
    constant uint4& counts [[buffer(0)]], constant uint4& spec [[buffer(1)]],
    constant uint4& offset [[buffer(2)]], device const float4* edges [[buffer(3)]],
    device const float4* materials [[buffer(4)]], device const uchar4* lut [[buffer(5)]],
    device const float4* shot [[buffer(6)]], device const Body* bodies [[buffer(7)]],
    device const Node* nodes [[buffer(8)]], device uchar* rgb [[buffer(9)]],
    uint2 index [[thread_position_in_grid]]) {
    lathe_pixel<false>(counts,spec,offset,edges,materials,lut,shot,bodies,nodes,rgb,index);
}
