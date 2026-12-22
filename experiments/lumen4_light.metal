        // One random torus translation per pixel and lamp. Interleave a second
        // lattice only where the reflected cone can meet a large emitter.
        uint dim=1+8*depth;
        uint phase=scramble(key^(0xb57a21cdu+13u*s+depth))>>16;
        float3 mirror=reflect(dir,ns);
        float stride=1.0f/float(spp);
        float2 stepUV=float2(stride,(spp==2u ? 3.0f : 5.0f)*stride);
        for(uint j=0;j<4;++j) {
            Lamp a=lamp(shot,j);
            float2 uv;
            bool refine=false;
            if(depth==0u) {
                uint h=scramble(127u+dim+j);
                uv=fract(float2(randomValue(key^h),randomValue(key^(h+1u)))+float(s)*stepUV);
                if(lumenSplit && rough<0.36f) {
                    float3 center=a.p.xyz-origin;
                    float along=dot(center,mirror);
                    float d2=dot(center,center);
                    float radius2=0.25f*(a.u.w*a.u.w+a.v.w*a.v.w);
                    float cone2=4.0f*mat.a*mat.a*d2;
                    refine=along>0 && radius2>cone2 && d2-along*along<radius2+cone2;
                }
            } else {
                uv=pairSample(key,s,dim+j);
            }
            // Decide multiplicity before looking at either point. A point
            // below the horizon contributes zero with its original weight.
            for(uint part=0;part<(refine ? 2u : 1u);++part) {
                float2 sample=(part==0u ? uv : fract(uv+0.5f*stepUV))-0.5f;
                float3 delta=a.p.xyz+a.u.xyz*(a.u.w*sample.x)+a.v.xyz*(a.v.w*sample.y)-origin;
                if(dot(delta,a.normal())<=0 || dot(delta,ng)<=0 || dot(delta,ns)<=0) continue;
                float d=length(delta);
                float3 wi=delta/d;
                float pdf=a.pdf(wi,d*d);
                float4 r=response(mat,wi);
                float3 k=a.intensity()*(weight(pdf,r.w)/pdf);
                float3 direct=T*r.xyz*k;
                float3 detail=0;
                float3 bound=abs(direct);
                if(measure) {
                    detail=(r.xyz-response(smoothSurface,wi).xyz)*k;
                    // Signed relief bypasses the denoiser. Protect both planes.
                    bound=max(bound,max(abs(direct-detail),4.0f*abs(detail)));
                }
                float energy=max(bound.x,max(bound.y,bound.z));
                float probability=clamp(energy*(depth==0u ? 64.0f : 32.0f),0.0625f,1.0f);
                uint tickets=uint(ceil(probability*65536.0f));
                bool query=phase<tickets;
                phase=(phase-tickets)&65535u;
                // Correct the midpoint prediction for the shared binary visibility.
                float gain=0.5f;
                if(query) {
                    bool blocked=shadow.intersect(ray(origin,wi,offset,d),scene,0xff).type!=intersection_type::none;
                    if(blocked && tickets==65536u) continue;
                    gain+=(blocked ? -32768.0f : 32768.0f)/float(tickets);
                }
                gain*=refine ? 0.5f : 1.0f;
                L+=direct*gain;
                if(measure) albedo+=detail*gain;
            }
        }
