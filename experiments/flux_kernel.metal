// Same incident domain for every arm. A negative roughness marks background.
kernel void flux_kernel(device const float4 *inputs [[buffer(0)]],
                        device float *result [[buffer(1)]],
                        constant uint &arm [[buffer(2)]],
                        uint i [[thread_position_in_grid]]) {
    float4 a=inputs[2*i], b=inputs[2*i+1];
    float3 v=a.xyz, axis=b.xyz;
    float r=a.w, rough=b.w;
    if (rough < 0 || axis.z <= -r) {
        result[i]=0;
        return;
    }
    if (arm==0) {
        float3 delta=axis-float3(-v.xy,v.z);
        float alpha=rough*rough;
        float width=4*alpha*alpha;
        float u=r*r-dot(delta,delta)-width;
        float h=4*r*r*width;
        float t=sqrt(u*u+h);
        result[i]=u<0 ? 0.5f*h/(t*(t-u)) : 0.5f*(1+u/t);
        return;
    }
    uint order=arm;
    if (arm==1) {
        // Smaller slopes, grazing views and horizon cuts benefit from
        // extra precision. No radiance, reference or temporal look-ahead.
        order=(v.z<0.12f || axis.z<r || rough<0.16f) ? 8 : 4;
    }
    result[i]=flux_eval(v,axis,r,rough,order);
}
