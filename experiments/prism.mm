// clang++ -std=c++17 -O3 -fobjc-arc experiments/prism.mm -framework Foundation -framework Metal -o prism
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <simd/simd.h>

#include <algorithm>
#include <array>
#include <iomanip>
#include <sstream>
#include "halo_cpu.h"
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
using Pose = std::array<float, 192>;
static_assert(sizeof(Pose) == 768 && sizeof(simd_uint4) == 16);

uint32_t number(const char* text, uint32_t low, uint32_t high) {
    uint32_t value;
    const char* end = text + std::strlen(text);
    auto parsed = std::from_chars(text, end, value);
    if (parsed.ec != std::errc{} || parsed.ptr != end || value < low || value > high)
        throw std::invalid_argument("Invalid numeric argument");
    return value;
}

void material(const float* p) {
    for (int c = 0; c < 3; ++c)
        if (p[c] < 0 || p[c+3] < 0 || p[c] + p[c+3] > 1)
            throw std::invalid_argument("Invalid reflectance");
}

double distance(const float* a, const float* b) {
    return std::hypot(double(a[0])-b[0], double(a[1])-b[1], double(a[2])-b[2]);
}

// halo_scene.payload: eye, target, vfov, floor, counts, then packed spheres and lights.
void validate(const Pose& p) {
    for (float v : p)
        if (!std::isfinite(v)) throw std::invalid_argument("Nonfinite pose");
    if (p[2] <= 0 || (p[0] == p[3] && p[1] == p[4]) || p[6] <= 0 || p[6] >= 150)
        throw std::invalid_argument("Invalid camera");
    material(p.data()+7);
    if (p[13] < 1 || p[13] > 12 || p[14] < 1 || p[14] > 4 ||
        p[13] != std::trunc(p[13]) || p[14] != std::trunc(p[14]))
        throw std::invalid_argument("Invalid sphere counts");
    const int objects = int(p[13]), lights = int(p[14]);
    const float* bodies[16];
    const float* next = p.data()+15;
    for (int i = 0; i < objects + lights; ++i) {
        const float* b = bodies[i] = next;
        const double r = b[3];
        if (r <= 0 || b[2] < r || distance(p.data(), b) <= r)
            throw std::invalid_argument("Invalid sphere");
        for (int j = 0; j < i; ++j)
            if (distance(bodies[j], b) <= r + bodies[j][3])
                throw std::invalid_argument("Overlapping spheres");
        if (i < objects) {
            material(b+4);
            next += 10;
        } else {
            for (int c = 4; c < 7; ++c)
                if (b[c] < 0 || b[c] > 1e5f) throw std::invalid_argument("Invalid emission");
            next += 7;
        }
    }
    for (; next != p.data()+p.size(); ++next)
        if (*next != 0) throw std::invalid_argument("Nonzero pose padding");
}

// Drain and check the whole batch before producing output. Never allocate from
// an unchecked frame count or submit a partial batch to Metal.
struct Frame {
    Pose gpu;
    halo_cpu::Scene cpu;
};

std::vector<Frame> readPoses(uint32_t frames, int w, int h) {
    std::vector<Frame> poses;
    std::array<double,192> raw;
    for (uint32_t i = 0; i < frames; ++i) {
        if (std::fread(raw.data(), 1, sizeof raw, stdin) != sizeof raw)
            throw std::runtime_error("Incomplete pose input");
        Pose gpu;
        for (size_t j = 0; j < raw.size(); ++j) {
            if (!std::isfinite(raw[j]) || std::abs(raw[j]) > 1.e12)
                throw std::invalid_argument("Bad coordinate");
            gpu[j] = float(raw[j]);
        }
        validate(gpu);
        if (raw[13]!=gpu[13] || raw[14]!=gpu[14]) throw std::invalid_argument("Nonintegral counts");
        const size_t used = 15 + size_t(gpu[13])*10 + size_t(gpu[14])*7;
        std::ostringstream text;
        text << std::setprecision(17);
        for (size_t j = 0; j < used; ++j) text << raw[j] << ' ';
        for (size_t j = used; j < raw.size(); ++j)
            if (raw[j] != 0.0) throw std::invalid_argument("Nonzero padding");
        std::istringstream stream(text.str());
        poses.push_back(Frame{gpu,halo_cpu::Scene(w,h,stream)});
    }
    if (std::fgetc(stdin) != EOF || std::ferror(stdin))
        throw std::runtime_error("Extra input or read failure");
    return poses;
}

void repair(const halo_cpu::Scene& scene, size_t pixel, unsigned char* bytes) {
    int x = pixel % scene.w, y = pixel / scene.w;
    halo::V v{};
    for (int j=0; j<4; ++j) for (int i=0; i<4; ++i)
        v = v + scene.sample(x+(i+0.5)*0.25, y+(j+0.5)*0.25).color;
    bytes[3*pixel] = halo_cpu::encode(v.x/16);
    bytes[3*pixel+1] = halo_cpu::encode(v.y/16);
    bytes[3*pixel+2] = halo_cpu::encode(v.z/16);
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

id<MTLLibrary> compile(id<MTLDevice> device, NSString* directory) {
    NSString* cap = source(directory, @"prism_cap.metal");
    NSString* trace = source(directory, @"prism_trace.metal");
    NSString* shader = [NSString stringWithFormat:@"%@\n%@", cap, trace];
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

struct Buffers {
    id<MTLBuffer> centers, rgb, costs;

    Buffers(id<MTLDevice> device, size_t pixels) {
        centers = [device newBufferWithLength:pixels * sizeof(simd_float4)
                                     options:MTLResourceStorageModePrivate];
        rgb = [device newBufferWithLength:pixels * 3 options:MTLResourceStorageModeShared];
        costs = [device newBufferWithLength:pixels * sizeof(uint32_t)
                                   options:MTLResourceStorageModeShared];
        if (!centers || !rgb || !costs) throw std::runtime_error("Metal buffer allocation failed");
    }
};

void dispatch(id<MTLCommandBuffer> command, id<MTLComputePipelineState> state,
              const Pose& pose, simd_uint4 spec, const Buffers& buffers) {
    NSUInteger limit = state.maxTotalThreadsPerThreadgroup;
    if (!limit) throw std::runtime_error("Invalid Metal threadgroup limit");
    auto encoder = [command computeCommandEncoder];
    if (!encoder) throw std::runtime_error("Cannot create compute encoder");
    [encoder setComputePipelineState:state];
    [encoder setBytes:pose.data() length:sizeof pose atIndex:0];
    [encoder setBytes:&spec length:sizeof spec atIndex:1];
    [encoder setBuffer:buffers.centers offset:0 atIndex:2];
    [encoder setBuffer:buffers.rgb offset:0 atIndex:3];
    [encoder setBuffer:buffers.costs offset:0 atIndex:4];
    NSUInteger x = std::min<NSUInteger>(16, limit);
    NSUInteger y = std::min<NSUInteger>(8, limit / x);
    [encoder dispatchThreads:MTLSizeMake(spec.x, spec.y, 1)
       threadsPerThreadgroup:MTLSizeMake(x, y, 1)];
    [encoder endEncoding];
}

void writeFrame(const Buffers& buffers, uint32_t frame, NSString* device, uint64_t primary,
                double gpu, double wall, uint64_t repaired, double repairTime) {
    NSDictionary* report = @{@"frame": @(frame), @"device": device, @"primary": @(primary),
                             @"gpu_s": @(gpu), @"repaired": @(repaired), @"repair_s": @(repairTime), @"wall_s": @(wall)};
    NSData* line = [NSJSONSerialization dataWithJSONObject:report options:0 error:nil];
    if (!line) throw std::runtime_error("Cannot encode timing report");
    if (std::fwrite(buffers.rgb.contents, 1, buffers.rgb.length, stdout) != buffers.rgb.length ||
        std::fflush(stdout) != 0)
        throw std::runtime_error("Cannot write RGB frame");
    if (std::fwrite(line.bytes, 1, line.length, stderr) != line.length ||
        std::fputc('\n', stderr) == EOF || std::fflush(stderr) != 0)
        throw std::runtime_error("Cannot write timing report");
}

void run(int argc, char** argv) {
    if (argc != 6) throw std::invalid_argument("Usage: prism shader_dir width height grid frames");
    NSString* directory = [NSString stringWithUTF8String:argv[1]];
    if (!directory.length) throw std::invalid_argument("Invalid shader directory");
    uint32_t w = number(argv[2], 1, 3840), h = number(argv[3], 1, 2160);
    uint32_t grid = number(argv[4], 0, 12), frames = number(argv[5], 1, 96);
    const auto poses = readPoses(frames,w,h);

    auto device = MTLCreateSystemDefaultDevice();
    if (!device) throw std::runtime_error("Metal unavailable");
    auto queue = [device newCommandQueue];
    if (!queue) throw std::runtime_error("Cannot create command queue");
    auto library = compile(device, directory);
    auto center = pipeline(library, @"prism_center");
    auto resolve = pipeline(library, @"prism_resolve");
    const size_t pixels = size_t(w) * h;
    Buffers buffers(device, pixels);
    for (uint32_t i = 0; i < frames; ++i) {
        @autoreleasepool {
            const auto start = Clock::now();
            auto command = [queue commandBuffer];
            if (!command) throw std::runtime_error("Cannot create command buffer");
            simd_uint4 spec{w, h, grid, i};
            // Separate encoders and tracked device allocations order center writes
            // before all resolve reads, including across threadgroup boundaries.
            if (grid == 0 || grid >= 9) dispatch(command, center, poses[i].gpu, spec, buffers);
            dispatch(command, resolve, poses[i].gpu, spec, buffers);
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted)
                metalError("Metal command failed", command.error);
            double gpu = command.GPUEndTime - command.GPUStartTime;
            if (!std::isfinite(gpu) || gpu < 0) throw std::runtime_error("Invalid GPU timing");
            const auto* costs = static_cast<const uint32_t*>(buffers.costs.contents);
            uint64_t primary = 0, repaired = 0;
            const auto readback = Clock::now();
            auto* bytes = static_cast<unsigned char*>(buffers.rgb.contents);
            for (size_t j = 0; j < pixels; ++j) {
                primary += costs[j] & 0x7fffffffu;
                if (costs[j] >> 31) {
                    if (grid < 11) throw std::runtime_error("Unexpected CPU request");
                    repair(poses[i].cpu, j, bytes);
                    primary += 16;
                    ++repaired;
                }
            }
            double repairTime = std::chrono::duration<double>(Clock::now()-readback).count();
            double wall = std::chrono::duration<double>(Clock::now()-start).count();
            writeFrame(buffers, i+1, device.name, primary, gpu, wall, repaired, repairTime);
        }
    }
}
} // namespace

int main(int argc, char** argv) {
    @autoreleasepool {
        std::signal(SIGPIPE, SIG_IGN);
        try {
            run(argc, argv);
        } catch (const std::exception& e) {
            std::fprintf(stderr, "prism: %s\n", e.what());
            return 1;
        }
    }
    return 0;
}
