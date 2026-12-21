// Apple Silicon harness. Binary stdout is consumed by flux_render.py.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <simd/simd.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <iomanip>
#include <iostream>
#include "flux_native.h"
#include "flux_scene.h"

namespace {
using Sample=flux_scene::Sample;
using Clock=std::chrono::steady_clock;
double elapsed(Clock::time_point t) {
    return std::chrono::duration<double>(Clock::now()-t).count();
}

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

template<class T>
void send(const T* src,size_t n) {
    check(std::fwrite(src,sizeof(T),n,stdout)==n,"short write");
}

NSString* readShader(NSString* folder, NSString* name) {
    NSString* path=[folder stringByAppendingPathComponent:name];
    NSString* text=[NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:nil];
    check(text.length>0,"missing Metal source");
    return text;
}

int run(int argc, const char* argv[]) {
    check(argc==5,"expected: experiments_dir height frame method");
    std::string method=argv[4];
    check(method=="original" || method=="focus","unknown method");
    int h=std::stoi(argv[2]), frame=std::stoi(argv[3]);
    check((h==0 && frame==0) || ((h==360 || h==1080) && frame>=1 && frame<=96),
          "unknown preset");
    const int w=h*16/9, stride=h==1080 ? 257 : 1;
    const int count=h>0 ? w*h : 240;
    auto start=Clock::now();
    auto gpu=MTLCreateSystemDefaultDevice();
    check(gpu!=nil,"Metal unavailable");
    auto folder=[NSString stringWithUTF8String:argv[1]];
    auto filename=method=="focus"?@"flux_focus.metal":@"flux_eval.metal";
    auto shader=[NSString stringWithFormat:@"%@\n%@",readShader(folder,filename),
                 readShader(folder,@"flux_kernel.metal")];
    auto options=[MTLCompileOptions new];
    options.languageVersion=MTLLanguageVersion2_4;
    options.fastMathEnabled=NO;
    NSError* err=nil;
    auto lib=[gpu newLibraryWithSource:shader options:options error:&err];
    if (!lib) throw std::runtime_error(err.localizedDescription.UTF8String);
    auto function=[lib newFunctionWithName:@"flux_kernel"];
    check(function!=nil,"kernel missing");
    auto pipeline=[gpu newComputePipelineStateWithFunction:function error:&err];
    if (!pipeline) throw std::runtime_error(err.localizedDescription.UTF8String);
    auto queue=[gpu newCommandQueue];
    auto in=[gpu newBufferWithLength:sizeof(simd_float4)*2*count options:MTLResourceStorageModeShared];
    auto out=[gpu newBufferWithLength:sizeof(float)*count options:MTLResourceStorageModeShared];
    check(queue && in && out,"Metal resources");
    std::cerr << std::setprecision(16) << "{\"device\":\"" << gpu.name.UTF8String
              << "\",\"method\":\"" << method << "\",\"setup_s\":" << elapsed(start);
    start=Clock::now();
    auto rays=static_cast<simd_float4*>(in.contents);
    std::vector<simd_float4> colors(count);
    std::vector<double> native(count,-1);
    const int samples=(count+stride-1)/stride;
    std::vector<Sample> selected(samples);
    for (int i=0;i<count;++i) {
        Sample p{};
        if (h) {
            p=flux_scene::pixel(((i%w)+0.5)/w,((i/w)+0.5)/h,(frame-1)/95.0);
        } else {
            std::array<double,8> row{};
            check(std::fread(row.data(),sizeof(double),8,stdin)==8,"expected case");
            p={{row[0],row[1],row[2]},{row[3],row[4],row[5]},row[6],row[7],{1,1,1},true};
        }
        if (i%stride==0) selected[i/stride]=p;
        for (int j=0;j<3;j++) {
            rays[2*i][j]=p.v[j];
            rays[2*i+1][j]=p.axis[j];
            colors[i][j]=p.color[j];
        }
        rays[2*i].w=p.radius;
        rays[2*i+1].w=p.hit ? p.rough : -1;
        colors[i].w=p.hit ? 1 : 0;
    }
    check(h || std::fgetc(stdin)==EOF,"extra cases");
    std::cerr << ",\"projection_s\":" << elapsed(start);
    start=Clock::now();
    // Same input doubles as the independent angular reference, before packing.
    for (int j=0;j<samples;++j) {
        const Sample& p=selected[j];
        native[j*stride]=p.hit ? flux_native::evaluate(p.v,p.axis,p.radius,p.rough) : 0;
    }
    std::cerr << ",\"native_s\":" << elapsed(start) << ",\"stride\":" << stride
              << ",\"arms\":[";
    send(colors.data(),count);
    send(native.data(),count);
    bool first=true;
    for (unsigned mode : {0u,2u,4u,8u,16u,1u}) {
        std::cerr << (first ? "" : ",") << "{\"mode\":" << mode << ",\"seconds\":[";
        first=false;
        std::vector<float> baseline(count);
        for (int j=0;j<6;++j) @autoreleasepool {
            start=Clock::now();
            auto cmd=[queue commandBuffer];
            auto e=[cmd computeCommandEncoder];
            [e setComputePipelineState:pipeline];
            [e setBuffer:in offset:0 atIndex:0];
            [e setBuffer:out offset:0 atIndex:1];
            [e setBytes:&mode length:sizeof(mode) atIndex:2];
            [e dispatchThreads:MTLSizeMake(count,1,1)
                threadsPerThreadgroup:MTLSizeMake(std::min<NSUInteger>(pipeline.maxTotalThreadsPerThreadgroup,128),1,1)];
            [e endEncoding];
            [cmd commit];
            [cmd waitUntilCompleted];
            double wall=elapsed(start);
            check(cmd.status==MTLCommandBufferStatusCompleted,"dispatch failed");
            if (j) {
                check(!std::memcmp(out.contents,baseline.data(),count*sizeof(float)),"unstable output");
                std::cerr << (j>1 ? "," : "") << "[" << wall << ","
                          << cmd.GPUEndTime-cmd.GPUStartTime << "]";
            } else std::memcpy(baseline.data(),out.contents,count*sizeof(float));
        }
        send(baseline.data(),count);
        std::cerr << "]}";
    }
    std::cerr << "]}\n";
    check(std::fflush(stdout)==0,"flush failed");
    return 0;
}
}

int main(int argc, const char* argv[]) {
    @autoreleasepool {
        try {return run(argc,argv);}
        catch(const std::exception& e) {std::cerr << e.what() << '\n';return 1;}
    }
}
