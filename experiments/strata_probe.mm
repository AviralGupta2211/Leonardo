// Dispatch all four diagnostic programs on one queue. Only packed specs and float2
// samples go to stdout. A failed command never produces a successful batch.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <simd/simd.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <vector>

namespace {
constexpr size_t policies = 4;
constexpr size_t stride = 4 * sizeof(simd_float2);
static_assert(sizeof(simd_uint4) == 16 && stride == 32);

void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

id<MTLComputePipelineState> pipeline(id<MTLDevice> device, const char* filename) {
    NSString* path = [NSString stringWithUTF8String:filename];
    require(path.length, "Invalid shader path");
    NSError* error = nil;
    NSString* source = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding
                                                   error:&error];
    require(source.length, "Cannot read diagnostic shader");
    auto options = [MTLCompileOptions new];
    options.languageVersion = MTLLanguageVersion3_0;
    options.fastMathEnabled = NO;
    auto library = [device newLibraryWithSource:source options:options error:&error];
    require(library != nil, "Cannot compile diagnostic shader");
    auto fn = [library newFunctionWithName:@"strata_probe"];
    require(fn != nil, "Missing strata_probe kernel");
    auto state = [device newComputePipelineStateWithFunction:fn error:&error];
    require(state != nil, "Cannot create diagnostic pipeline");
    return state;
}

void run(char** files) {
    uint32_t count;
    require(std::fread(&count, sizeof(count), 1, stdin) == 1 && count && count <= 512,
            "Invalid dispatch count");
    std::vector<simd_uint4> specs(count);
    require(std::fread(specs.data(), sizeof(simd_uint4), count, stdin) == count &&
            std::fgetc(stdin) == EOF && !std::ferror(stdin), "Malformed probe batch");
    size_t total = 0, largest = 0;
    for (auto spec : specs) {
        const size_t n = size_t(spec.x) * spec.y;
        require(n && n <= 4096 && spec.w < 32 && n <= 100000 - total, "Invalid probe grid");
        total += n;
        largest = std::max(largest, n);
    }

    auto device = MTLCreateSystemDefaultDevice();
    require(device != nil, "Metal unavailable");
    auto queue = [device newCommandQueue];
    require(queue != nil, "Cannot create Metal queue");
    id<MTLComputePipelineState> states[policies];
    id<MTLBuffer> outputs[policies];
    NSUInteger limit = 128;
    for (size_t i = 0; i < policies; ++i) {
        states[i] = pipeline(device, files[i]);
        limit = std::min(limit, states[i].maxTotalThreadsPerThreadgroup);
        outputs[i] = [device newBufferWithLength:largest * stride
                                         options:MTLResourceStorageModeShared];
        require(outputs[i].contents != nullptr, "Cannot allocate probe buffer");
    }
    require(limit > 0, "Invalid threadgroup limit");
    const auto x = std::min<NSUInteger>(16, limit);
    const auto group = MTLSizeMake(x, std::min<NSUInteger>(8, limit / x), 1);
    for (auto spec : specs) @autoreleasepool {
        const size_t bytes = size_t(spec.x) * spec.y * stride;
        auto command = [queue commandBuffer];
        auto enc = [command computeCommandEncoder];
        require(enc != nil, "Cannot create probe encoder");
        for (size_t i = 0; i < policies; ++i) {
            // Unwritten coordinates must fail the host's finite-value check.
            std::memset(outputs[i].contents, 0xff, bytes);
            [enc setComputePipelineState:states[i]];
            [enc setBytes:&spec length:sizeof(spec) atIndex:0];
            [enc setBuffer:outputs[i] offset:0 atIndex:1];
            [enc dispatchThreads:MTLSizeMake(spec.x, spec.y, 1) threadsPerThreadgroup:group];
        }
        [enc endEncoding];
        [command commit];
        [command waitUntilCompleted];
        require(command.status == MTLCommandBufferStatusCompleted && !command.error,
                "Probe dispatch failed");
        require(std::fwrite(&spec, sizeof(spec), 1, stdout) == 1, "Cannot write probe spec");
        for (auto output : outputs)
            require(std::fwrite(output.contents, 1, bytes, stdout) == bytes, "Short probe write");
    }
    require(std::fflush(stdout) == 0, "Cannot flush probe batch");
}
} // namespace

int main(int argc, char** argv) {
    @autoreleasepool {
        try {
            require(argc == 5, "Expected original, camera, light and joint shaders");
            run(argv + 1);
        } catch (const std::exception& e) {
            std::fprintf(stderr, "strata_probe: %s\n", e.what());
            return 1;
        }
    }
    return 0;
}
