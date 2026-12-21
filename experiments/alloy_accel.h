#ifndef LEONARDO_ALLOY_ACCEL_H
#define LEONARDO_ALLOY_ACCEL_H

#import <Metal/Metal.h>
#include <simd/simd.h>

#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

// Submit each frame's tracing work on the same queue before the next pose.
class AlloyAccel {
    using Instance = MTLAccelerationStructureInstanceDescriptor;
    using Structure = id<MTLAccelerationStructure>;

    struct Build {
        Structure target;
        id<MTLBuffer> scratch;

        void encode(id<MTLCommandBuffer> command, MTLAccelerationStructureDescriptor *desc) const {
            auto encoder = [command accelerationStructureCommandEncoder];
            if (!encoder) throw std::runtime_error("Cannot create Metal acceleration structure encoder");
            [encoder buildAccelerationStructure:target descriptor:desc
                                  scratchBuffer:scratch scratchBufferOffset:0];
            [encoder endEncoding];
        }
    };

    id<MTLCommandQueue> queue_;
    MTLInstanceAccelerationStructureDescriptor *scene_;
    Build tlas_;
    bool ready_ = false;

    id<MTLBuffer> sharedBuffer(NSUInteger bytes) const {
        auto device = queue_.device;
        if (!bytes || bytes > device.maxBufferLength)
            throw std::runtime_error("Invalid Metal acceleration input buffer size");
        auto buffer = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
        if (!buffer || !buffer.contents)
            throw std::runtime_error("Cannot allocate shared Metal acceleration input buffer");
        return buffer;
    }

    Build allocate(MTLAccelerationStructureDescriptor *desc) const {
        auto device = queue_.device;
        auto sizes = [device accelerationStructureSizesWithDescriptor:desc];
        if (!sizes.accelerationStructureSize || sizes.buildScratchBufferSize > device.maxBufferLength)
            throw std::runtime_error("Invalid Metal acceleration structure build sizes");
        auto target = [device newAccelerationStructureWithSize:sizes.accelerationStructureSize];
        if (!target) throw std::runtime_error("Cannot allocate Metal acceleration structure");
        // Metal requires a non-null build buffer even when no scratch space is requested.
        NSUInteger bytes = sizes.buildScratchBufferSize;
        auto scratch = [device newBufferWithLength:(bytes ? bytes : 1)
                                           options:MTLResourceStorageModePrivate];
        if (!scratch) throw std::runtime_error("Cannot allocate Metal build scratch buffer");
        return {target, scratch};
    }

    id<MTLCommandBuffer> beginBuild() const {
        auto command = [queue_ commandBuffer];
        if (!command) throw std::runtime_error("Cannot create Metal build command buffer");
        return command;
    }

    static void finishBuild(id<MTLCommandBuffer> command, const char *operation) {
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted || command.error) {
            const char *detail = command.error.localizedDescription.UTF8String;
            throw std::runtime_error(std::string(operation) + (detail ? detail : "command did not complete"));
        }
    }

    Structure buildMesh(id<MTLCommandBuffer> command, const simd_float4 *records,
                        NSUInteger count) const {
        // Keep only a,b,c from each eight-float4 record. One non-indexed geometry
        // per BLAS makes primitive_id the triangle's local index in this mesh.
        constexpr NSUInteger triangleBytes = 3 * sizeof(simd_float4);
        auto vertices = sharedBuffer(count * triangleBytes);
        auto out = static_cast<unsigned char *>(vertices.contents);
        for (NSUInteger i = 0; i < count; ++i)
            std::memcpy(out + i * triangleBytes, records + i * 8, triangleBytes);

        auto geometry = [MTLAccelerationStructureTriangleGeometryDescriptor descriptor];
        geometry.vertexBuffer = vertices;
        geometry.vertexFormat = MTLAttributeFormatFloat3;
        geometry.vertexStride = sizeof(simd_float4);
        geometry.triangleCount = count;
        geometry.opaque = YES;
        auto mesh = [MTLPrimitiveAccelerationStructureDescriptor descriptor];
        mesh.geometryDescriptors = @[geometry];
        auto blas = allocate(mesh);
        blas.encode(command, mesh);
        return blas.target;
    }

public:
    AlloyAccel(id<MTLCommandQueue> queue, const std::vector<simd_float4>& triangles,
               const std::vector<uint32_t>& counts) : queue_(queue) {
        if (!queue_.device) throw std::runtime_error("Missing Metal command queue or device");
        if (!queue_.device.supportsRaytracing)
            throw std::runtime_error("Metal device does not support compute ray tracing");

        auto meshes = [NSMutableArray<id<MTLAccelerationStructure>> arrayWithCapacity:counts.size()];
        @autoreleasepool {
            auto command = beginBuild();
            NSUInteger offset = 0;
            for (uint32_t count : counts) {
                [meshes addObject:buildMesh(command, triangles.data() + 8 * offset, count)];
                offset += count;
            }
            finishBuild(command, "BLAS build failed: ");
        }

        scene_ = [MTLInstanceAccelerationStructureDescriptor descriptor];
        scene_.instancedAccelerationStructures = meshes;
        scene_.instanceCount = counts.size();
        scene_.instanceDescriptorStride = sizeof(Instance);
        scene_.instanceDescriptorBuffer = sharedBuffer(counts.size() * sizeof(Instance));
        tlas_ = allocate(scene_);
    }

    AlloyAccel(const AlloyAccel&) = delete;
    AlloyAccel& operator=(const AlloyAccel&) = delete;

    void pose(const std::vector<float>& matrices) {
        ready_ = false;
        auto out = static_cast<unsigned char *>(scene_.instanceDescriptorBuffer.contents);
        for (NSUInteger i = 0; i < scene_.instanceCount; ++i) {
            Instance instance{};
            // MTLPackedFloat4x3 stores X, Y, Z, translation as consecutive xyz columns.
            static_assert(sizeof(instance.transformationMatrix) == 12 * sizeof(float));
            std::memcpy(&instance.transformationMatrix, matrices.data() + 12 * i,
                        sizeof(instance.transformationMatrix));
            instance.mask = 0xff;
            instance.accelerationStructureIndex = static_cast<uint32_t>(i);
            std::memcpy(out + i * sizeof(Instance), &instance, sizeof(Instance));
        }
        auto command = beginBuild();
        tlas_.encode(command, scene_);
        finishBuild(command, "TLAS build failed: ");
        ready_ = true;
    }

    void bind(id<MTLComputeCommandEncoder> encoder, NSUInteger index) {
        if (!ready_) throw std::logic_error("AlloyAccel requires a successful pose before bind");
        if (!encoder || encoder.device != queue_.device)
            throw std::runtime_error("Missing or incompatible Metal compute encoder");
        [encoder setAccelerationStructure:tlas_.target atBufferIndex:index];
        for (Structure mesh in scene_.instancedAccelerationStructures)
            [encoder useResource:mesh usage:MTLResourceUsageRead];
    }
};

#endif
