// Binary interface shared with lathe_run.py. Only accepts a complete bounded batch.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <simd/simd.h>
#include <algorithm>
#include <charconv>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <vector>

namespace {
using Clock = std::chrono::steady_clock;
using U = simd_uint4;
using F = simd_float4;
struct Body { F center, q, bounds; U info; };
struct Node { F low, high; U info; };
static_assert(sizeof(Body)==64 && sizeof(Node)==48);
uint32_t number(const char* text, uint32_t low, uint32_t high) {
    uint32_t value;
    const char* end = text + std::strlen(text);
    auto parsed = std::from_chars(text, end, value);
    if (parsed.ec != std::errc{} || parsed.ptr != end || value < low || value > high)
        throw std::invalid_argument("Invalid numeric argument");
    return value;
}


NSString* source(NSString* directory, NSString* file) {
    NSString* path = [directory stringByAppendingPathComponent:file];
    NSString* text = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:nil];
    if (!text.length) throw std::runtime_error("Missing or invalid Metal source");
    return text;
}

[[noreturn]] void metalError(const char* operation, NSError* error) {
    const char* reason = error.localizedDescription.UTF8String;
    throw std::runtime_error(reason ? reason : operation);
}

id<MTLLibrary> compile(id<MTLDevice> device, NSString* directory, bool guided) {
    NSString* cap = source(directory, @"lathe_geometry.metal");
    NSString* trace = source(directory, @"lathe_shade.metal");
    NSString* path = source(directory, @"lathe_path.metal");
    NSString* pixel = source(directory, @"lathe_pixel.metal");
    NSString* shader = [NSString stringWithFormat:@"%@\n%@\n%@\n%@", cap, trace, path, pixel];
    if (guided) shader = [shader stringByAppendingFormat:@"\n%@",source(directory,@"finish_trace.metal")];
    MTLCompileOptions* options = [MTLCompileOptions new];
    options.languageVersion = MTLLanguageVersion2_4;
    options.fastMathEnabled = NO;
    NSError* error = nil;
    auto library = [device newLibraryWithSource:shader options:options error:&error];
    if (!library) metalError("Metal compile failed", error);
    return library;
}

id<MTLComputePipelineState> pipeline(id<MTLLibrary> library, NSString* name) {
    auto function = [library newFunctionWithName:name];
    if (!function) throw std::runtime_error("Missing Metal kernel");
    NSError* error = nil;
    auto state = [library.device newComputePipelineStateWithFunction:function error:&error];
    if (!state) metalError("Pipeline failed", error);
    return state;
}


void require(bool test, const char* message) {
    if (!test) throw std::invalid_argument(message);
}

template<class T>
std::vector<T> readArray(size_t n) {
    std::vector<T> v(n);
    require(std::fread(v.data(),sizeof(T),n,stdin)==n, "Truncated input");
    return v;
}

void finite(F v) {
    for (int i=0; i<4; ++i)
        require(std::isfinite(v[i]) && std::abs(v[i]) <= 1e6f, "Invalid coordinate");
}

struct Frame {
    std::vector<F> shot;
    std::vector<Body> bodies;
    std::vector<Node> nodes;

    Frame(U counts, bool useBVH) : shot(readArray<F>(2+2*counts.w)),
        bodies(readArray<Body>(counts.x)),
        nodes(useBVH ? readArray<Node>(2*counts.x-1) : std::vector<Node>(1)) {
        for (auto v : shot) finite(v);
        for (auto b : bodies) {
            finite(b.center); finite(b.q); finite(b.bounds);
            require(b.info.x < counts.y && b.info.y >= 3 && b.info.y <= 96 &&
                    b.info.y <= counts.y-b.info.x && b.info.z < counts.z, "Invalid profile");
        }
        if (useBVH) for (size_t j=0; j<nodes.size(); ++j) {
            auto n = nodes[j];
            finite(n.low); finite(n.high);
            require(n.info.x>j && n.info.x<=nodes.size() &&
                (n.info.y==UINT32_MAX || n.info.y<counts.x), "Invalid BVH node");
        }
    }
};

template<class T>
id<MTLBuffer> upload(id<MTLDevice> device, const std::vector<T>& values) {
    auto b = [device newBufferWithBytes:values.data() length:values.size()*sizeof(T)
                                options:MTLResourceStorageModeShared];
    require(b!=nil, "Cannot allocate input buffer");
    return b;
}

void run(int argc, char** argv) {
    require(argc==9, "Usage: lathe shader_dir width height samples frames bvh mode seed");
    NSString* directory = [NSString stringWithUTF8String:argv[1]];
    require(directory.length>0, "Missing sources");
    uint32_t w = number(argv[2], 1, 3840), h = number(argv[3], 1, 2160);
    uint32_t spp = number(argv[4], 1, 512), count = number(argv[5], 1, 96);
    uint32_t bvh = number(argv[6],0,1), mode=number(argv[7],0,6), seed=number(argv[8],0,65535);
    U counts = readArray<U>(1).front();
    require(counts.x>0 && counts.x<=128 && counts.y>=3 && counts.y<=counts.x*96 &&
            counts.z>0 && counts.z<=32 && counts.w>0 && counts.w<=4, "Invalid counts");
    auto profile = readArray<F>(counts.y);
    auto finish = readArray<F>(2*counts.z);
    auto table = readArray<uint32_t>(65*65*65);
    for(auto v:profile) finite(v);
    for(auto v:finish) finite(v);
    std::vector<Frame> frames;
    for (uint32_t i=0;i<count;++i) frames.emplace_back(counts,bvh!=0);
    require(std::fgetc(stdin)==EOF && !std::ferror(stdin),"Extra input");
    auto device=MTLCreateSystemDefaultDevice();
    require(device!=nil, "Metal unavailable");
    auto queue=[device newCommandQueue];
    require(queue!=nil, "Metal queue unavailable");
    const bool guided = mode>=4;
    require(!guided || bvh, "Linear transport requires a BVH");
    auto library=compile(device,directory,guided);
    auto state=pipeline(library,guided?@"finish_trace":(bvh?@"lathe_tree":@"lathe_linear"));
    auto edges=upload(device,profile);
    auto mat=upload(device,finish);
    auto lut=upload(device,table);
    auto rgb=[device newBufferWithLength:size_t(w)*h*(guided?36:3) options:MTLResourceStorageModeShared];
    require(rgb!=nil,"Cannot allocate RGB buffer");
    NSUInteger x=std::min<NSUInteger>(16,state.maxTotalThreadsPerThreadgroup);
    require(x>0,"Invalid group size");
    NSUInteger y=std::min<NSUInteger>(8,state.maxTotalThreadsPerThreadgroup/x);
    const U spec{w,h,spp,mode};
    for(uint32_t i=0;i<count;++i) @autoreleasepool {
        auto start=Clock::now();
        auto shot=upload(device,frames[i].shot);
        auto bodies=upload(device,frames[i].bodies);
        auto nodes=upload(device,frames[i].nodes);
        double gpu=0;
        // Split large grids to avoid oversize command buffers at reference rates.
        uint32_t rows=std::clamp(8000000u/(w*spp),1u,h);
        for(uint32_t first=0;first<h;first+=rows) @autoreleasepool {
            auto command=[queue commandBuffer];
            auto enc=[command computeCommandEncoder];
            require(enc!=nil,"Cannot create Metal encoder");
            U offset{first,seed,0,0};
            [enc setComputePipelineState:state];
            [enc setBytes:&counts length:sizeof counts atIndex:0];
            [enc setBytes:&spec length:sizeof spec atIndex:1];
            [enc setBytes:&offset length:sizeof offset atIndex:2];
            [enc setBuffer:edges offset:0 atIndex:3];
            [enc setBuffer:mat offset:0 atIndex:4];
            [enc setBuffer:lut offset:0 atIndex:5];
            [enc setBuffer:shot offset:0 atIndex:6];
            [enc setBuffer:bodies offset:0 atIndex:7];
            [enc setBuffer:nodes offset:0 atIndex:8];
            [enc setBuffer:rgb offset:0 atIndex:9];
            [enc dispatchThreads:MTLSizeMake(w,std::min(rows,h-first),1)
             threadsPerThreadgroup:MTLSizeMake(x,y,1)];
            [enc endEncoding];
            [command commit];
            [command waitUntilCompleted];
            if(command.status!=MTLCommandBufferStatusCompleted) metalError("GPU error",command.error);
            gpu+=command.GPUEndTime-command.GPUStartTime;
        }
        double wall=std::chrono::duration<double>(Clock::now()-start).count();
        NSDictionary* report=@{@"index": @(i+1),@"device":device.name,@"gpu_s":@(gpu),@"wall_s":@(wall)};
        NSData* line=[NSJSONSerialization dataWithJSONObject:report options:0 error:nil];
        require(line.length && std::fwrite(rgb.contents,1,rgb.length,stdout)==rgb.length &&
                std::fflush(stdout)==0,"Frame write failed");
        require(std::fwrite(line.bytes,1,line.length,stderr)==line.length &&
                std::fputc('\n',stderr)!=EOF && std::fflush(stderr)==0,"Timing write failed");
    }
}
} // namespace

int main(int argc, char** argv) {
    @autoreleasepool {
        std::signal(SIGPIPE, SIG_IGN);
        try {
            run(argc, argv);
        } catch (const std::exception& e) {
            std::fprintf(stderr, "lathe: %s\n", e.what());
            return 1;
        }
    }
    return 0;
}
