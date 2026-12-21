            // Relay's unoccluded direct contribution and signed primary detail.
            // The MIS weight still describes the original proposal. Only the
            // binary visibility query is sampled, jointly for both terms.
            float3 k=a.intensity()*(weight(pdf,r.w)/pdf);
            float3 direct=T*r.xyz*k;
            float3 detail=0;

            // Bound every channel of the raw, smooth and signed estimates.
            // A bright nominal finish can coexist with a weak detailed one.
            float3 bound=abs(direct);
            if(measure && !vetoIndirect) {
                detail=(r.xyz-response(smoothSurface,wi).xyz)*k;
                bound=max(bound,max(abs(detail),abs(direct-detail)));
            }
            float energy=max(bound.x,max(bound.y,bound.z));
            float probability=clamp(energy*vetoScale,0.0625f,1.0f);
            if(vetoUniform) probability=0.75f;
            if((vetoIndirect && !depth) || !all(isfinite(direct)) || !all(isfinite(detail)))
                probability=1.0f;

            // Rotate one uniform integer around a circle for this vertex.
            // Intervals have exactly tickets/65536 inclusion probability.
            // No interval length depends on any previous acceptance or hit.
            uint tickets=uint(ceil(probability*65536.0f));
            bool query=vetoPhase<tickets;
            vetoPhase=(vetoPhase-tickets)&65535u;
            float gain=0.5f;
            if(query) {
                bool blocked=shadow.intersect(ray(origin,wi,offset,d),scene,0xff).type!=intersection_type::none;
                if(blocked && (!vetoMidpoint || tickets==65536u)) continue;
                float invP=65536.0f/float(tickets);
                gain=vetoMidpoint ? 0.5f+(blocked ? -0.5f : 0.5f)*invP : invP;
            } else if(!vetoMidpoint) {
                continue;
            }
            L+=direct*gain;
            // Indirect always queries primary visibility. As in Relay, defer
            // the extra BRDF evaluation until the primary sample is visible.
            if(vetoIndirect && measure) detail=(r.xyz-response(smoothSurface,wi).xyz)*k;
            if(measure) albedo+=detail*gain;
