// Relay reads an Alloy batch followed by one raw 65^3 RGBA8 LUT and emits RGB24.
#import <Foundation/Foundation.h>
#include "alloy_accel.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using Clock = std::chrono::steady_clock;
using Shot = std::array<simd_float4, 21>;
static_assert(sizeof(float) == 4 && sizeof(simd_float4) == 16 && sizeof(simd_uint4) == 16);
static_assert(sizeof(Shot) == 21 * 16);

double elapsed(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

template<class T>
void readExact(T* data, size_t count) {
    require(std::fread(data, sizeof(T), count, stdin) == count, "Truncated batch");
}

void checkFinite(simd_float4 v) {
    for (int i = 0; i < 4; ++i)
        require(std::isfinite(v[i]), "Nonfinite triangle or shot data");
}

struct Frame {
    std::vector<float> matrices;
    Shot shot;

    explicit Frame(size_t objects) : matrices(12 * objects) {
        readExact(matrices.data(), matrices.size());
        for (float value : matrices)
            require(std::isfinite(value), "Nonfinite transform");
        // X, Y, Z and translation are packed columns. Allow float roundoff
        // around the proper rotations exported by alloy_extract.py.
        for (size_t i = 0; i < matrices.size(); i += 12) {
            const float* m = matrices.data() + i;
            simd_float3 x{m[0], m[1], m[2]}, y{m[3], m[4], m[5]}, z{m[6], m[7], m[8]};
            require(std::abs(simd_length(x) - 1) < 1e-4f &&
                    std::abs(simd_length(y) - 1) < 1e-4f &&
                    std::abs(simd_dot(x, y)) < 1e-4f &&
                    simd_distance(simd_cross(x, y), z) < 1e-4f, "Nonrigid transform");
        }
        readExact(shot.data(), shot.size());
        for (auto value : shot) checkFinite(value);
        require(shot.back().w == 0, "Invalid sky padding");
    }
};

[[noreturn]] void metalError(const char* operation, NSError* error) {
    const char* detail = error.localizedDescription.UTF8String;
    if (detail) throw std::runtime_error(std::string(operation) + ": " + detail);
    throw std::runtime_error(operation);
}

id<MTLLibrary> makeLibrary(id<MTLDevice> device, const char* filename) {
    NSString* path = [NSString stringWithUTF8String:filename];
    require(path.length, "Invalid shader path");
    NSError* error = nil;
    NSString* source = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding
                                                   error:&error];
    if (!source.length) metalError("Cannot read Metal source", error);
    auto options = [MTLCompileOptions new];
    options.languageVersion = MTLLanguageVersion3_0;
    options.fastMathEnabled = NO;
    auto library = [device newLibraryWithSource:source options:options error:&error];
    if (!library) metalError("Metal compilation failed", error);
    return library;
}

id<MTLComputePipelineState> makePipeline(id<MTLDevice> device, id<MTLLibrary> library,
                                         NSString* name) {
    auto kernel = [library newFunctionWithName:name];
    if (!kernel) throw std::runtime_error(std::string("Missing kernel: ") + name.UTF8String);
    NSError* error = nil;
    auto state = [device newComputePipelineStateWithFunction:kernel error:&error];
    if (!state) metalError("Cannot create compute pipeline", error);
    return state;
}

id<MTLComputeCommandEncoder> beginKernel(id<MTLCommandBuffer> command,
                                         id<MTLComputePipelineState> state) {
    auto encoder = [command computeCommandEncoder];
    require(encoder != nil, "Cannot create compute encoder");
    [encoder setComputePipelineState:state];
    return encoder;
}

id<MTLBuffer> sharedBuffer(id<MTLDevice> device, size_t bytes, const void* data = nullptr) {
    require(bytes && bytes <= device.maxBufferLength, "Invalid Metal buffer size");
    auto buffer = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
    require(buffer && buffer.contents && buffer.length >= bytes, "Cannot allocate Metal buffer");
    if (data) std::memcpy(buffer.contents, data, bytes);
    return buffer;
}

void report(NSString* device, uint32_t index, double wall, double gpu, double pose, double setup) {
    NSDictionary* stats = @{@"device": device, @"index": @(index), @"wall_s": @(wall),
                            @"gpu_s": @(gpu), @"pose_s": @(pose), @"setup_s": @(setup)};
    NSData* line = [NSJSONSerialization dataWithJSONObject:stats options:0 error:nil];
    require(line.length && std::fwrite(line.bytes, 1, line.length, stderr) == line.length &&
            std::fputc('\n', stderr) != EOF && std::fflush(stderr) == 0, "Timing write failed");
}

void run(const char* filename, uint32_t iterations) {
    uint32_t header[8];
    readExact(header, 8);
    const auto [w, h, frames, objects, total, spp, mode, seed] = header;
    require((h == 360 || h == 1080) && w == h * 16 / 9, "Invalid resolution");
    require(frames >= 1 && frames <= 96 && objects >= 1 && objects <= 256 &&
            total >= objects && total <= 2000000, "Invalid batch counts");
    require(spp >= 1 && spp <= 256 && mode <= 3 && seed <= 2147483647u, "Invalid trace settings");

    std::vector<uint32_t> counts(objects), offsets(objects);
    readExact(counts.data(), objects);
    uint32_t next = 0;
    for (size_t i = 0; i < objects; ++i) {
        require(counts[i] && counts[i] <= total - next, "Invalid object triangle count");
        offsets[i] = next;
        next += counts[i];
    }
    require(next == total, "Triangle counts do not sum to total");
    std::vector<simd_float4> triangles(size_t(total) * 8);
    readExact(triangles.data(), triangles.size());
    for (auto value : triangles) checkFinite(value);
    std::vector<Frame> batch;
    batch.reserve(frames);
    for (uint32_t i = 0; i < frames; ++i) batch.emplace_back(objects);
    std::vector<uint8_t> rgba(65 * 65 * 65 * 4);
    readExact(rgba.data(), rgba.size());
    require(std::fgetc(stdin) == EOF && !std::ferror(stdin), "Expected end of batch");

    auto start = Clock::now();
    auto device = MTLCreateSystemDefaultDevice();
    require(device && device.name.length && device.supportsRaytracing, "Metal ray tracing unavailable");
    auto queue = [device newCommandQueue];
    require(queue != nil, "Cannot create Metal queue");
    auto library = makeLibrary(device, filename);
    auto trace = makePipeline(device, library, @"alloy_trace");
    auto filter = makePipeline(device, library, @"relay_filter");
    auto display = makePipeline(device, library, @"relay_display");
    NSUInteger limit = std::min({trace.maxTotalThreadsPerThreadgroup,
                                 filter.maxTotalThreadsPerThreadgroup,
                                 display.maxTotalThreadsPerThreadgroup});
    NSUInteger x = std::min<NSUInteger>(16, limit);
    require(x > 0, "Invalid Metal threadgroup limit");
    NSUInteger y = std::min<NSUInteger>(8, limit / x);
    const MTLSize grid = MTLSizeMake(w, h, 1), group = MTLSizeMake(x, y, 1);
    const simd_uint4 settings{w, h, spp, mode};
    const size_t matrixBytes = batch.front().matrices.size() * sizeof(float);
    // Each packed_float3 plane has w*h pixels in row-major order.
    const size_t outputBytes = size_t(w) * h * 3;
    const size_t planeBytes = outputBytes * sizeof(float);
    auto records = sharedBuffer(device, triangles.size() * sizeof(simd_float4), triangles.data());
    auto bases = sharedBuffer(device, offsets.size() * sizeof(uint32_t), offsets.data());
    auto transforms = sharedBuffer(device, matrixBytes);
    auto shot = sharedBuffer(device, sizeof(Shot));
    auto film = sharedBuffer(device, 4 * planeBytes);
    id<MTLBuffer> temp[2] = {sharedBuffer(device, planeBytes), sharedBuffer(device, planeBytes)};
    auto lut = sharedBuffer(device, rgba.size(), rgba.data());
    auto output = sharedBuffer(device, outputBytes);
    auto errorFlag = sharedBuffer(device, sizeof(uint32_t));
    AlloyAccel accel(queue, triangles, counts);
    std::vector<simd_float4>().swap(triangles);
    const double setup = elapsed(start);

    for (uint32_t i = 0; i < frames; ++i) @autoreleasepool {
        auto frameStart = Clock::now();
        const Frame& frame = batch[i];
        std::memcpy(transforms.contents, frame.matrices.data(), matrixBytes);
        std::memcpy(shot.contents, frame.shot.data(), sizeof(Shot));
        auto poseStart = Clock::now();
        accel.pose(frame.matrices);
        double pose = elapsed(poseStart);

        std::memset(errorFlag.contents, 0, sizeof(uint32_t));
        auto command = [queue commandBuffer];
        require(command != nil, "Cannot create frame command buffer");
        auto encoder = beginKernel(command, trace);
        accel.bind(encoder, 0);
        [encoder setBuffer:records offset:0 atIndex:1];
        [encoder setBuffer:bases offset:0 atIndex:2];
        [encoder setBuffer:transforms offset:0 atIndex:3];
        [encoder setBuffer:shot offset:0 atIndex:4];
        [encoder setBytes:&settings length:sizeof(settings) atIndex:5];
        [encoder setBytes:&seed length:sizeof(seed) atIndex:6];
        [encoder setBuffer:film offset:0 atIndex:7];
        [encoder dispatchThreads:grid threadsPerThreadgroup:group];
        [encoder endEncoding];

        // temp[0] is bound but ignored on pass zero and for unfiltered display.
        for (uint32_t pass = 0; pass < iterations; ++pass) {
            encoder = beginKernel(command, filter);
            [encoder setBuffer:film offset:0 atIndex:0];
            [encoder setBuffer:temp[pass % 2] offset:0 atIndex:1];
            [encoder setBuffer:temp[(pass + 1) % 2] offset:0 atIndex:2];
            [encoder setBytes:&settings length:sizeof(settings) atIndex:3];
            [encoder setBytes:&pass length:sizeof(pass) atIndex:4];
            [encoder dispatchThreads:grid threadsPerThreadgroup:group];
            [encoder endEncoding];
        }

        encoder = beginKernel(command, display);
        [encoder setBuffer:film offset:0 atIndex:0];
        [encoder setBuffer:temp[iterations % 2] offset:0 atIndex:1];
        [encoder setBuffer:lut offset:0 atIndex:2];
        [encoder setBytes:&settings length:sizeof(settings) atIndex:3];
        [encoder setBytes:&iterations length:sizeof(iterations) atIndex:4];
        [encoder setBuffer:output offset:0 atIndex:5];
        [encoder setBuffer:errorFlag offset:0 atIndex:6];
        [encoder dispatchThreads:grid threadsPerThreadgroup:group];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted || command.error)
            metalError("Frame dispatch failed", command.error);
        double gpu = command.GPUEndTime - command.GPUStartTime;
        require(std::isfinite(gpu) && gpu >= 0, "Invalid GPU timing");

        uint32_t flag;
        std::memcpy(&flag, errorFlag.contents, sizeof(flag));
        if (flag) throw std::runtime_error("relay_display error flag " + std::to_string(flag) +
                                           " on frame " + std::to_string(i + 1));
        require(std::fwrite(output.contents, 1, outputBytes, stdout) == outputBytes &&
                std::fflush(stdout) == 0, "Frame write failed");
        report(device.name, i + 1, elapsed(frameStart), gpu, pose, setup);
    }
}
} // namespace

int main(int argc, char** argv) {
    @autoreleasepool {
        std::signal(SIGPIPE, SIG_IGN);
        try {
            require(argc == 3 && argv[2][0] >= '0' && argv[2][0] <= '5' && argv[2][1] == '\0',
                    "Usage: relay SHADER_PATH ITERATIONS (0..5)");
            run(argv[1], argv[2][0] - '0');
        } catch (const std::exception& e) {
            std::fprintf(stderr, "relay: %s\n", e.what());
            return 1;
        }
    }
    return 0;
}
