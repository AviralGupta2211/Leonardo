// Apply the same display table used by Lathe after linear reconstruction.
// Build as a dynamic library. No dependencies on Python or Blender headers.
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <thread>
#include <vector>

extern "C" int display(const unsigned char* raw,size_t length,
                       const unsigned char* lut,size_t tableSize,
                       unsigned char* output,size_t outSize) {
    if(!raw || !lut || !output || tableSize!=65u*65u*65u*4u ||
       outSize==0 || outSize>3840u*2160u*3u || outSize%3 || length!=4*outSize) return -1;
    std::atomic<bool> error(false);
    auto convert = [&](size_t start,size_t end) {
        for(size_t p=start;p<end;++p) {
            float w[3];
            size_t origin=0, stride=1;
            for(int c=0;c<3;++c) {
                float v;
                std::memcpy(&v,raw+4*(p*3+c),4);
                if(!std::isfinite(v)) {error=true;return;}
                const float f=4.0f*std::log2(1.0f+512.0f*std::clamp(v,0.0f,127.998046875f));
                const int j=std::min(63,int(f));
                origin+=j*stride;
                stride*=65;
                w[c]=f-j;
            }
            float accum[3]={};
            for(int b=0;b<2;b++) for(int g=0;g<2;g++) {
                const auto* a=lut+4*(origin+b*4225+g*65);
                float scale=(b?w[2]:1-w[2])*(g?w[1]:1-w[1]);
                for(int c=0;c<3;c++) accum[c]+=scale*(a[c]+(a[c+4]-a[c])*w[0]);
            }
            for(int c=0;c<3;c++) output[3*p+c]=static_cast<unsigned char>(
                std::clamp(accum[c]+0.5f,0.0f,255.0f));
        }
    };
    const size_t count=outSize/3, n=std::min<size_t>(8,1+count/65536);
    std::vector<std::thread> jobs;
    try {
        for(size_t i=1;i<n;i++) jobs.emplace_back(convert,i*count/n,(i+1)*count/n);
        convert(0,count/n);
    } catch(...) {error=true;}
    for(auto& job:jobs) job.join();
    return error ? -2 : 0;
}
