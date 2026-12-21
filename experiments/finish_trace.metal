// Linear film and guides for a persistent external denoiser. Three planes of RGB32F.
kernel void finish_trace(
    constant uint4& counts [[buffer(0)]], constant uint4& spec [[buffer(1)]],
    constant uint4& offset [[buffer(2)]], device const float4* edges [[buffer(3)]],
    device const float4* materials [[buffer(4)]], device const uchar4* lut [[buffer(5)]],
    device const float4* shot [[buffer(6)]], device const Body* bodies [[buffer(7)]],
    device const Node* nodes [[buffer(8)]], device packed_float3* output [[buffer(9)]],
    uint2 index [[thread_position_in_grid]]) {
    index.y+=offset.x;
    uint id=index.y*spec.x+index.x;
    uint size=spec.x*spec.y;
    uint key=hash32(id+offset.y*2097143u);
    float3 eye=shot[0].xyz;
    float3 axis=normalize(shot[1].xyz-eye);
    float3 right=normalize(cross(axis,float3(0,0,1))),up=cross(right,axis);
    float scale=2.0f*tan(shot[0].w*0.00872664626f)/float(spec.y);
    float3 color=0,albedo=0,normal=0;
    // Predict the transport regime from a 2 x 2 stratified primary footprint.
    // All probes are also charged to the unguided baseline.
    bool indirect=false;
    for(uint i=0;i<4;++i) {
        float2 p=float2(index)+float2(0.25f)+0.5f*float2(i%2,i/2);
        float2 ij=(p-0.5f*float2(spec.xy))*scale;
        float3 ray=normalize(axis+ij.x*right-ij.y*up);
        Hit hit=closest(bodies,edges,counts.x,eye,ray,epsilonRay,5000,nodes);
        if(hit.id<0) continue;
        uint m=2*bodies[hit.id].info.z;
        float4 base=materials[m];
        float3 n=hit.normal;
        if(dot(ray,n)>0) n=-n;
        albedo+=base.xyz;
        normal+=float3(dot(n,right),dot(n,up),-dot(n,axis));
        float3 pWorld=fma(ray,float3(hit.t),eye);
        // Contact and cavity proxies, independent of any reference image.
        // The large support surface receives the cheaper rule away from the assembly.
        float nv=-dot(ray,n);
        if(bodies[hit.id].bounds.x<10.0f || nv<0.4f || length(pWorld.xy)<3.15f)
            indirect=true;
    }
    for(uint s=0;s<spec.z;++s) {
        float2 jitter=spec.z==1?float2(0.5f):sample2(key+3917u,s);
        float2 ij=(float2(index)+jitter-0.5f*float2(spec.xy))*scale;
        float3 dir=normalize(axis+ij.x*right-ij.y*up);
        if(spec.w==4 || (spec.w==6 && indirect))
            color+=lathe_path::path<true>(counts,key,s,eye,dir,edges,materials,shot,bodies,nodes);
        else
            color+=shade<true>(counts,2,key,s,eye,dir,edges,materials,shot,bodies,nodes);
    }
    output[id]=packed_float3(color/float(spec.z));
    output[id+size]=packed_float3(0.25f*albedo);
    output[id+size*2]=packed_float3(0.25f*normal);
}
