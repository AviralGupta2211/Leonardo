// Private storage inside Relay's four 12-byte planes and two single-plane
// ping-pong buffers. Keep zero-pass radiance and forward depth in float.
struct SignalFilm {
    packed_float3 raw, guide;
    packed_half3 normal, predicted, direct, blocked;
};
struct SignalPair {
    packed_half3 transfer, indirect;
};
static_assert(sizeof(SignalFilm)==48, "Relay film stride");
static_assert(sizeof(SignalPair)==12, "Relay pass stride");

// Intersect an interval with the half space intercept+slope*x > 0.
// Clipping before integration avoids popping individual bright nodes at
// grazing angles. Empty intervals are rejected by the caller.
inline float2 signalClip(float2 bounds,float intercept,float slope) {
    if(slope>0) bounds.x=max(bounds.x,-intercept/slope);
    else if(slope<0) bounds.y=min(bounds.y,-intercept/slope);
    else if(intercept<=0) bounds.y=bounds.x;
    return bounds;
}

// Gauss-Legendre on [0,1] after a change of variables. For a quadratic
// A*(x-c)^2 + b, x=c+sqrt(b/A)*tan(t) concentrates evaluations near the
// minimum. Integrate over the actual rectangle, including off-lamp peaks.
inline void signalNodes(float2 bounds,float center,float width,thread float4& x,thread float4& w) {
    float lo=atan((bounds.x-center)/width),hi=atan((bounds.y-center)/width);
    float4 t=lo+(hi-lo)*float4(0.069431844f,0.330009478f,0.669990522f,0.930568156f);
    float4 u=tan(t);
    x=center+width*u;
    w=(hi-lo)*width*(1.0f+u*u)*float4(0.173927423f,0.326072577f,0.326072577f,0.173927423f);
}

// Near the mirror direction r, the GGX denominator in lamp coordinates
// is proportional to |(n x r).d|^2 + nv^2 |r x d|^2 + (2 alpha nv |d|)^2.
// Use this ellipse ONLY to distribute nodes. At each node evaluate Alloy's
// actual BSDF and the area-to-solid-angle Jacobian inside both hemispheres.
inline float4 signalAxis(float3 r,float3 n,float nv,float3 d) {
    float3 z=cross(r,d);
    return float4(nv*z,dot(n,z));
}

inline float3 signalLamp(thread const Finish& mat,thread const Lamp& a,
                         float3 origin,float3 ng) {
    float3 d=a.p.xyz-origin;
    float3 u=a.u.xyz*a.u.w,v=a.v.xyz*a.v.w;
    float facing=dot(d,a.normal());
    if(facing<=0) return 0;
    float2 full=float2(-0.5f,0.5f);
    float nsU=dot(u,mat.n),ngU=dot(u,ng);
    // Keep a row if either end can be lit. Clip the actual horizontal
    // segment against both normals below, before placing its four nodes.
    float2 rows=signalClip(full,dot(d,mat.n)+0.5f*abs(nsU),dot(v,mat.n));
    rows=signalClip(rows,dot(d,ng)+0.5f*abs(ngU),dot(v,ng));
    if(rows.y<=rows.x) return 0;

    float3 r=reflect(-mat.v,mat.n);
    float nv=max(mat.nv,0.03f);
    float4 l=signalAxis(r,mat.n,nv,d);
    float4 s=signalAxis(r,mat.n,nv,u),t=signalAxis(r,mat.n,nv,v);
    float radius=2*mat.a*nv*length(d);
    float floor2=radius*radius+1.e-12f;
    // Eliminate the horizontal variable for the vertical marginal.
    float ss=max(dot(s,s),1.e-12f);
    float4 b=t-s*(dot(s,t)/ss),c=l-s*(dot(s,l)/ss);
    float bb=max(dot(b,b),1.e-12f);
    float cy=clamp(-dot(c,b)/bb,rows.x,rows.y);
    float4 dy=c+cy*b;
    float wy=sqrt((floor2+dot(dy,dy))/bb);
    float4 y,yw;
    signalNodes(rows,cy,clamp(wy,0.01f,4.0f),y,yw);
    float3 integral=0;
    for(uint j=0;j<4;++j) {
        float3 base=d+y[j]*v;
        float2 cols=signalClip(full,dot(base,mat.n),nsU);
        cols=signalClip(cols,dot(base,ng),ngU);
        if(cols.y<=cols.x) continue;
        float4 row=l+y[j]*t;
        float cx=clamp(-dot(row,s)/ss,cols.x,cols.y);
        float4 dx=row+cx*s;
        float wx=sqrt((floor2+dot(dx,dx))/ss);
        float4 x,xw;
        signalNodes(cols,cx,clamp(wx,0.01f,4.0f),x,xw);
        for(uint i=0;i<4;++i) {
            float3 delta=base+x[i]*u;
            float inv=rsqrt(dot(delta,delta));
            float3 wi=delta*inv;
            integral+=response(mat,wi).xyz*(yw[j]*xw[i]*inv*inv*inv);
        }
    }
    // intensity * area = color * power / pi.
    return integral*a.color*(a.p.w*facing/pi);
}
