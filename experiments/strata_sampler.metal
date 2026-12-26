// Overload Fusion's scalar-key sampler only for the selected dimensions at four spp.
inline uint2 strataKey(uint2 pixel,uint width,uint seed) {
    uint pitch=(width>>1u)+(width&1u);
    uint tile=(pixel.x>>1u)+pitch*(pixel.y>>1u);
    uint lane=(pixel.x&1u)|((pixel.y&1u)<<1u);
    return uint2(scramble(tile^scramble(seed^0xa511e9b3u)),lane);
}

inline float2 pairSample(uint2 key,uint sample,uint dimension) {
    // Disjoint counters per dimension: tile 0, lane orders 4..7, jitter 8..39.
    uint stream=key.x+(dimension<<6u);
    uint lane=key.y;
    uint bits=scramble(stream);
    uint order=scramble(stream+4u+lane);

    // Two different nonzero columns over GF(2), followed by a two-bit translation.
    uint u=1u+(((order>>3u)*3u)>>29u);
    uint v=(u==1u ? 2u : 1u)^(u*((order>>2u)&1u));
    uint q=(order&3u)^(u*(sample&1u))^(v*(sample>>1u));
    uint a=q&1u,b=q>>1u;

    // Given (rx,ry), the high bits recover (a,b) and the low bits recover the lane.
    uint rx=2u*a+(b^((lane^bits)&1u));
    uint ry=2u*b+(a^(((lane^bits)>>1u)&1u));
    // Transpose the lane for Y so both 8x2 and 2x8 partitions also have one point per cell.
    uint transposed=(lane>>1u)|((lane&1u)<<1u);
    uint ix=4u*rx+(lane^((bits>>2u)&3u));
    uint iy=4u*ry+(transposed^((bits>>4u)&3u));

    // Assemble integers first. Even the largest numerator, 2^24-1, is exact in float.
    uint j=stream+8u+8u*lane+2u*sample;
    uint x=(ix<<20u)|(scramble(j)>>12u);
    uint y=(iy<<20u)|(scramble(j+1u)>>12u);
    return float2(x,y)*(1.0f/16777216.0f);
}
