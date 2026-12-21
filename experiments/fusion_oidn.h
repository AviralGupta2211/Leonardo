#pragma once

#include <cstddef>
#include <memory>
#include <stdexcept>
#include <string>

// Small OIDN 2.x C ABI subset, as in lathe_oidn.py. Blender ships the dynamic
// libraries without the SDK headers. The Metal arguments are borrowed ObjC
// objects, passed with __bridge. Relay keeps them alive throughout the batch.
namespace fusion {
struct Device;
struct Buffer;
struct Filter;
extern "C" {
Device* oidnNewMetalDevice(void* const* queues, int count);
Buffer* oidnNewSharedBufferFromMetal(Device*, void* mtlBuffer);
Device* oidnNewDevice(int type);
int oidnGetDeviceError(Device*, const char** message);
void oidnCommitDevice(Device*);
void oidnReleaseDevice(Device*);
Buffer* oidnNewBuffer(Device*, size_t size);
void oidnWriteBuffer(Buffer*, size_t offset, size_t size, const void*);
void oidnReadBuffer(Buffer*, size_t offset, size_t size, void*);
void oidnReleaseBuffer(Buffer*);
Filter* oidnNewFilter(Device*, const char* type);
void oidnSetFilterImage(Filter*, const char* name, Buffer*, int format, size_t width,
                        size_t height, size_t offset, size_t pixelStride, size_t rowStride);
void oidnSetFilterBool(Filter*, const char* name, bool value);
void oidnCommitFilter(Filter*);
void oidnExecuteFilter(Filter*);
void oidnReleaseFilter(Filter*);
}

// Members unwind in reverse order, including on a failed setup. There is one
// device and one committed filter for the whole shot. Plane 1 is never bound.
class Denoiser {
    template<auto release>
    struct Drop {
        template<class T> void operator()(T* p) const { release(p); }
    };
    using Image = std::unique_ptr<Buffer, Drop<oidnReleaseBuffer>>;
    std::unique_ptr<Device, Drop<oidnReleaseDevice>> device;
    Image color, output;
#if FUSION_COPY
    Image albedo, normal;
    const size_t bytes;
#endif
    std::unique_ptr<Filter, Drop<oidnReleaseFilter>> filter;

    void check(const char* operation, bool valid = true) const {
        const char* message = nullptr;
        int code = oidnGetDeviceError(device.get(), &message);
        if (code || !valid)
            throw std::runtime_error(std::string("OIDN ") + operation + " (" +
                                     std::to_string(code) + "): " +
                                     (message ? message : "null handle"));
    }

public:
    Denoiser(unsigned w, unsigned h, unsigned profile, void* queue, void* film, void* result)
#if FUSION_COPY
        : bytes(size_t(w) * h * 12)
#endif
    {
        if (profile == 0) return;
        if (profile > 5) throw std::invalid_argument("Invalid Fusion profile");
        bool useAlbedo = profile >= 2;
        bool useNormal = useAlbedo && profile != 3;
#if FUSION_COPY
        (void)queue; (void)film; (void)result;
        constexpr int metal = 5;
        device.reset(oidnNewDevice(metal));
#else
        device.reset(oidnNewMetalDevice(&queue, 1));
#endif
        check("create Metal device", bool(device));
        oidnCommitDevice(device.get());
        check("commit device");
        filter.reset(oidnNewFilter(device.get(), "RT"));
        check("create RT filter", bool(filter));

        auto bind = [&](const char* name, Image& buffer, size_t offset = 0) {
#if FUSION_COPY
            buffer.reset(oidnNewBuffer(device.get(), bytes));
            check(name, bool(buffer));
#endif
            constexpr int float3 = 3;
            oidnSetFilterImage(filter.get(), name, buffer.get(), float3, w, h, offset, 0, 0);
            check(name);
        };
#if FUSION_COPY
        bind("color", color);
        if (useAlbedo) bind("albedo", albedo);
        if (useNormal) bind("normal", normal);
#else
        const size_t bytes = size_t(w) * h * 12;
        color.reset(oidnNewSharedBufferFromMetal(device.get(), film));
        check("import film", bool(color));
        output.reset(oidnNewSharedBufferFromMetal(device.get(), result));
        check("import output", bool(output));
        bind("color", color);
        if (useAlbedo) bind("albedo", color, 3 * bytes);
        if (useNormal) bind("normal", color, 2 * bytes);
#endif
        bind("output", output);
        oidnSetFilterBool(filter.get(), "hdr", true);
        check("set HDR");
        if (profile == 5) {
            oidnSetFilterBool(filter.get(), "cleanAux", true);
            check("set cleanAux");
        }
        oidnCommitFilter(filter.get());
        check("commit filter");
    }

    // The shared build executes on the trace queue. The synchronous OIDN call
    // completes all writes before Relay submits display or recycles the film.
#if FUSION_COPY
    void execute(const void* film, void* result) {
        auto data = static_cast<const unsigned char*>(film);
        auto upload = [&](const Image& buffer, size_t plane) {
            if (!buffer) return;
            oidnWriteBuffer(buffer.get(), 0, bytes, data + plane * bytes);
            check("upload");
        };
        upload(color, 0);
        upload(albedo, 3);
        upload(normal, 2);
#else
    void execute() {
#endif
        oidnExecuteFilter(filter.get());
        check("execute");
#if FUSION_COPY
        oidnReadBuffer(output.get(), 0, bytes, result);
        check("read output");
#endif
    }
};
} // namespace fusion
