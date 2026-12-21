// Tiny host-only OIDN stand-in. No Metal headers, devices, or native OIDN load.
#include "fusion_oidn.h"

#include <cassert>
#include <cstring>
#include <map>

namespace fusion {
constexpr size_t bytes = 2 * 3 * sizeof(float);
struct Device {};
struct Filter {};
struct Buffer {
    float data[6];
    float* ptr;
};

static float film[24], result[6];
static int queue, profile, live, buffers, commits, frames, error;
static bool hdr, clean, fail;
static std::map<std::string, float*> views;

extern "C" {
Device* oidnNewMetalDevice(void* const* queues, int count) {
    assert(!FUSION_COPY && count == 1 && *queues == &queue && !live);
    ++live;
    return new Device;
}
Device* oidnNewDevice(int type) {
    assert(FUSION_COPY && type == 5 && !live);
    ++live;
    return new Device;
}
void oidnCommitDevice(Device*) {}
void oidnReleaseDevice(Device* d) {
    assert(live == 1 && buffers == 0);
    --live;
    delete d;
}
int oidnGetDeviceError(Device*, const char** message) {
    *message = "injected";
    int code = error;
    error = 0;
    return code;
}
Buffer* oidnNewSharedBufferFromMetal(Device*, void* mtl) {
    assert(!FUSION_COPY && (mtl == film || mtl == result));
    ++buffers;
    return new Buffer{{}, static_cast<float*>(mtl)};
}
Buffer* oidnNewBuffer(Device*, size_t size) {
    assert(FUSION_COPY && size == bytes);
    ++buffers;
    auto b = new Buffer{};
    b->ptr = b->data;
    return b;
}
void oidnReleaseBuffer(Buffer* b) {
    assert(live == 1 && buffers > 0);
    --buffers;
    delete b;
}
void oidnWriteBuffer(Buffer* b, size_t offset, size_t size, const void* p) {
    assert(FUSION_COPY && !offset && size == bytes);
    assert(p == film || p == film + 12 || p == film + 18);
    std::memcpy(b->ptr, p, size);
}
void oidnReadBuffer(Buffer* b, size_t offset, size_t size, void* p) {
    assert(FUSION_COPY && !offset && size == bytes && p == result);
    std::memcpy(p, b->ptr, size);
}
Filter* oidnNewFilter(Device*, const char* type) {
    assert(live == 1 && std::string(type) == "RT");
    ++live;
    return new Filter;
}
void oidnSetFilterBool(Filter*, const char* name, bool value) {
    if (std::string(name) == "hdr") hdr = value;
    else {
        assert(std::string(name) == "cleanAux");
        clean = value;
    }
}
void oidnSetFilterImage(Filter*, const char* name, Buffer* b, int format, size_t w, size_t h,
                        size_t offset, size_t pixel, size_t row) {
    assert(format == 3 && w == 2 && h == 1 && !pixel && !row);
    assert(offset % bytes == 0 && (!FUSION_COPY || !offset));
    assert(views.emplace(name, b->ptr + offset / sizeof(float)).second);
}
void oidnCommitFilter(Filter*) {
    assert(!commits && hdr && clean == (profile == 5));
    ++commits;
    if (fail) error = 3;
}
void oidnExecuteFilter(Filter*) {
    assert(commits == 1 && live == 2);
    assert(views.count("albedo") == (profile >= 2));
    assert(views.count("normal") == (profile >= 2 && profile != 3));
    for (int i = 0; i < 6; ++i) {
        assert(views.at("color")[i] == film[i]);
        if (views.count("normal")) assert(views.at("normal")[i] == film[12 + i]);
        if (views.count("albedo")) assert(views.at("albedo")[i] == film[18 + i]);
        views.at("output")[i] = film[i] * 2;
    }
    ++frames;
}
void oidnReleaseFilter(Filter* f) {
    assert(live == 2 && buffers == (FUSION_COPY ? int(views.size()) : 2));
    --live;
    delete f;
}
}

void run() {
    hdr = clean = false;
    commits = frames = 0;
    views.clear();
    Denoiser rt(2, 1, profile, &queue, film, result);
    if (profile == 0) {
        assert(!live && !buffers && !commits && views.empty());
        return;
    }
    for (int frame = 0; frame < 2; ++frame) {
        for (int k = 0; k < 24; ++k) film[k] = 100 * frame + k - 10;
#if FUSION_COPY
        rt.execute(film, result);
#else
        rt.execute();
#endif
        for (int i = 0; i < 6; ++i) {
            assert(result[i] == 2 * (100 * frame + i - 10));
            assert(film[6 + i] == 100 * frame + i - 4);
        }
    }
    assert(frames == 2 && commits == 1);
}
} // namespace fusion

int main() {
    using namespace fusion;
    for (profile = 0; profile <= 5; ++profile) {
        run();
        assert(!live && !buffers);
    }
    profile = 2;
    fail = true;
    try {
        run();
        return 1;
    } catch (const std::runtime_error& e) {
        assert(std::string(e.what()).find("injected") != std::string::npos);
        assert(!live && !buffers && !frames);
    }
}
