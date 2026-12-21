// Transform a slice by t = z/sqrt(w^2+z^2), z = x-center.
// In the local elliptical GGX approximation the marginal density is
// (w^2+z^2)^(-3/2), i.e. flat in t. The conditional has power -2,
// leaving sqrt(1-t^2). The three inner nodes match this semicircle on
// [-1,1] as well as constant and quadratic moments. For clipped intervals
// retain the true Jacobian and always evaluate the original BSDF.
inline void glintNodes(float2 bounds,float center,float width,bool fine,bool inner,
                       thread float3& x,thread float3& weights) {
    float3 nodes=float3(-0.577350269f,0.577350269f,0);
    float3 mass=float3(0.5f,0.5f,0);
    if(fine) {
        float a=inner?0.833005889f:0.774596669f;
        float b=inner?0.240188719f:0.277777778f;
        nodes=float3(-a,a,0);
        mass=float3(b,b,1-2*b);
    }
    // Only the node distribution has a finite aspect range.
    float w=clamp(width,0.001f,4.0f);
    float2 d=bounds-center;
    float2 ends=d*rsqrt(w*w+d*d);
    float span=ends.y-ends.x;
    float3 t=0.5f*((ends.x+ends.y)+span*nodes);
    float3 inv=rsqrt(1.0f-t*t);
    x=center+w*t*inv;
    weights=span*w*mass*inv*inv*inv;
}

inline float3 glintLamp(thread const Finish& mat,thread const Lamp& a,
                        float3 origin,float3 ng) {
    float3 d=a.p.xyz-origin;
    float facing=dot(d,a.normal());
    if(facing<=0) return 0;
    // Integrate the longer side conditionally, independent of camera motion.
    bool swapAxes=a.v.w>a.u.w;
    float3 u=swapAxes?a.v.xyz*a.v.w:a.u.xyz*a.u.w;
    float3 v=swapAxes?a.u.xyz*a.u.w:a.v.xyz*a.v.w;
    float2 full=float2(-0.5f,0.5f);
    float nsU=dot(u,mat.n),ngU=dot(u,ng);
    float2 rows=signalClip(full,dot(d,mat.n)+0.5f*abs(nsU),dot(v,mat.n));
    rows=signalClip(rows,dot(d,ng)+0.5f*abs(ngU),dot(v,ng));
    if(rows.y<=rows.x) return 0;

    // At the center, q = |d|^2 |v_view+wi|^2 times the GGX denominator
    // before squaring. Small q relative to the lamp's squared radius means
    // a narrow peak may intersect it. This decision uses no light draws.
    float distance=length(d);
    float3 h=d+distance*mat.v;
    float hn=dot(h,mat.n);
    float3 ht=h-hn*mat.n;
    float q=dot(ht,ht)+(mat.a*hn)*(mat.a*hn);
    bool fine=q<0.5625f*(a.u.w*a.u.w+a.v.w*a.v.w);

    float3 r=reflect(-mat.v,mat.n);
    float nv=max(mat.nv,0.03f);
    float4 l=signalAxis(r,mat.n,nv,d);
    float4 s=signalAxis(r,mat.n,nv,u),t=signalAxis(r,mat.n,nv,v);
    float radius=2*mat.a*nv*distance;
    float floor2=radius*radius+1.e-12f;
    float ss=max(dot(s,s),1.e-12f);
    float4 b=t-s*(dot(s,t)/ss),c=l-s*(dot(s,l)/ss);
    float bb=max(dot(b,b),1.e-12f);
    float cy=clamp(-dot(c,b)/bb,rows.x,rows.y);
    float4 dy=c+cy*b;
    // The usual marginal assumes an infinite horizontal strip. Include
    // the squared miss beyond either end to avoid concentrating all rows
    // at the projection of a highlight outside the finite rectangle.
    float excess=max(0.0f,abs(dot(l+cy*t,s)/ss)-0.5f);
    float wy=sqrt((floor2+dot(dy,dy)+ss*excess*excess)/bb);
    bool fineY=fine && wy<0.75f*(rows.y-rows.x);
    float3 y,yw;
    glintNodes(rows,cy,wy,fineY,false,y,yw);
    float3 integral=0;
    for(uint j=0;j<(fineY?3u:2u);++j) {
        float3 base=d+y[j]*v;
        float2 cols=signalClip(full,dot(base,mat.n),nsU);
        cols=signalClip(cols,dot(base,ng),ngU);
        if(cols.y<=cols.x) continue;
        float4 row=l+y[j]*t;
        float cx=clamp(-dot(row,s)/ss,cols.x,cols.y);
        float4 dx=row+cx*s;
        float wx=sqrt((floor2+dot(dx,dx))/ss);
        float3 x,xw;
        glintNodes(cols,cx,wx,fine,true,x,xw);
        for(uint i=0;i<(fine?3u:2u);++i) {
            float3 delta=base+x[i]*u;
            float inv=rsqrt(dot(delta,delta));
            integral+=response(mat,delta*inv).xyz*(yw[j]*xw[i]*inv*inv*inv);
        }
    }
    return integral*a.color*(a.p.w*facing/pi);
}
