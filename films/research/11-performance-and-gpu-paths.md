# 11. Performance and GPU paths

Research note for the film kit, 25 December 2026. Evidence is labelled:

- **[measured]**: run today on this container (4 vCPUs of a 2.1 GHz Xeon, g++ 13.3, clang 18.1) with a 360-line scratch path tracer of our own: 155,000 triangles, sun and sky, four bounces, one shadow ray per bounce. Other jobs used about one core, so thread figures are low.
- **[source]**: read this session in the linked page.
- **[unverified]**: from memory or an estimate. The shared web-fetch budget ran out part-way, so this label is frequent.

## 1. What to do

### 1.1 Order of attack

| # | Lever | Expected gain | Cost |
|---|---|---|---|
| 1 | Fewer samples: adaptive sampling plus denoising | 4 to 16× | a noise estimate, a denoiser |
| 2 | Do not render what does not change | 1.1 to 20×, by shot | cache keys, layers |
| 3 | Lighting at lower resolution | 1.8 to 3× | an upsampler |
| 4 | Wide BVH with SIMD leaves | 1.3 to 1.9× [measured] | about 300 lines |
| 5 | Dynamic tiles, no shared writes | 1.2 to 1.4× over naive threading [measured] | nothing |
| 6 | Compiler and flags | 1.05 to 1.2× [measured] | nothing |
| 7 | Rented CPU cores | linear | about $0.02 per vCPU-hour on spot |
| 8 | GPU backend | 70 to 300× over these 4 cores [estimate] | a second code path |

Budget every shot in rays first:

```text
rays_per_frame   = width * height * spp * rays_per_sample      rays_per_sample ≈ 2 * mean bounces (4 to 8 outdoors)
core_s_per_frame = rays_per_frame / T                          T = 2.5e6 rays/s per core as a planning value here
film_minute      = 1440 frames at 24 fps
```

Example: 1920×1080, 64 spp, 6 rays per sample: 0.8 billion rays, 320 core-seconds, 80 s per frame on 4 cores, **32 hours per film minute** (127 core-hours).

### 1.2 Compiler settings

Default for finals, for anything cached, compared or sent to other machines:

```bash
clang++ -std=c++17 -O3 -march=x86-64-v3 -ffp-contract=off -fno-math-errno -fno-trapping-math \
        -pthread -I. my-film/film.cpp -o build/my-film        # on ARM: drop -march
```

| Setting | Measured effect here | Decision |
|---|---|---|
| `-O3` over `-O2` | g++ +5 to 9%, clang 0% | use `-O3` |
| `-march=x86-64-v3` (AVX2, FMA) over baseline | scalar code 0%; explicit 8-wide code 2.1× (g++), 1.45× (clang) | required once the BVH is 8-wide |
| `-march=native` over v3 | 0 to +5% | local-only renders; never for a farm binary |
| `-mprefer-vector-width=512` | −3% to 0% | no. GCC already prefers 256-bit on this CPU |
| `-fno-math-errno -fno-trapping-math` | about 0%; bits unchanged once contraction is off | yes |
| all of `-ffast-math` | g++ +5 to 8%, clang +3 to 4% | no |
| `-flto` | 0%. A film is one translation unit | no |
| profile-guided (`-fprofile-generate`, `-fprofile-use`) | g++ 0%. Clang's profile runtime is not installed here | no |
| `-ffp-contract=off` | −1 to −5% | yes: it buys identical bits |
| clang 18 instead of g++ 13 | +12 to 21% scalar, +6 to 13% SIMD | build finals with clang; keep both compiling clean |

The pieces of `-ffast-math`:

| Flag | Lets the compiler | Verdict for a renderer |
|---|---|---|
| `-fno-math-errno` | inline `sqrt` and friends, skip `errno` | safe |
| `-fno-trapping-math` | assume no trap handlers | safe unless you debug with `feenableexcept` |
| `-fno-signed-zeros` | ignore the sign of zero | avoid: the slab test needs 1/−0 = −inf; no gain measured |
| `-freciprocal-math` | turn x/y into x·(1/y) | no gain measured; hoist `1/d` by hand |
| `-fassociative-math` | reorder sums, vectorise reductions | changes bits; no gain measured |
| `-ffinite-math-only` | assume no NaN or Inf | **never**. On both compilers `std::isnan`, `x != x`, `std::isinf` and `std::isfinite` fold to constants [measured]; the kit's `INF` depth for sky becomes undefined |
| `-funsafe-math-optimizations` at link | on x86 Linux, start-up code that flushes denormals to zero for the whole process | avoid |

A firefly guard that survives any flag set:

```cpp
inline bool bad_float(float x) {            // true for NaN and for ±Inf
  uint32_t u; std::memcpy(&u, &x, 4);
  return (u & 0x7f800000u) == 0x7f800000u;
}
```

Identical results across machines, in order of importance:

1. `-ffp-contract=off`. With it, 13 builds here (g++ and clang, `-O2` and `-O3`, baseline, v3 and native, static and dynamic, 1 and 4 threads) produced one image hash. Without it, 14 builds produced five [measured]. Fused multiply-add is the whole difference.
2. No fast-math flag except the two safe ones.
3. One maths library. `sqrt`, `+ − × ÷` are exact everywhere; `sin`, `cos`, `exp`, `log`, `pow`, `atan2` are not, and differ between glibc versions and between glibc and Apple [unverified]. For a farm, ship one statically linked binary (`-static` kept the hash). For x86 against ARM, either write those six functions in the kit or compare with a tolerance: at most one 8-bit code value after the grade.
4. Counter-based randomness (`rng_for`), sums in sample order per pixel, no float reductions across threads. The kit already does this.

### 1.3 Data layout and SIMD

- Store triangles as `p0, e1, e2`. In leaves, store packets of W triangles as nine vectors so one test covers W triangles.
- Build a binary tree (binned surface-area heuristic, 16 bins), then collapse it to W children per node with child boxes in structure-of-arrays form. **W = 8 when `__AVX2__` is defined, otherwise 4.**
- Trace one ray at a time. Sort the hit children and push the far ones.
- No ray packets and no ray streams. They double primary-ray speed and do nothing for bounced rays, which are five sixths of the work.
- Write SIMD with GCC and Clang vector extensions, which both compilers accept on x86-64 and ARM, with one `#if` for the mask. This satisfies the rule about plain fallbacks.

```cpp
#if defined(__SSE2__)
#include <immintrin.h>
#endif
#if defined(__AVX2__)
#define LK_W 8
#else
#define LK_W 4
#endif
typedef float   vf __attribute__((vector_size(4 * LK_W)));
typedef int32_t vi __attribute__((vector_size(4 * LK_W)));
inline vf vsplat(float x) { vf r; for (int i = 0; i < LK_W; ++i) r[i] = x; return r; }
inline vf vmin(vf a, vf b) { return a < b ? a : b; }
inline vf vmax(vf a, vf b) { return a > b ? a : b; }
inline unsigned vmask(vi m) {                       // one bit per lane
#if LK_W == 8
  return (unsigned)_mm256_movemask_ps((__m256)m);
#elif defined(__SSE2__)
  return (unsigned)_mm_movemask_ps((__m128)m);
#else
  unsigned r = 0; for (int i = 0; i < LK_W; ++i) r |= (unsigned)(m[i] & 1) << i; return r;
#endif
}
// W child boxes against one ray; inv = 1/direction, tn receives the entry distances
inline unsigned hit_boxes(const vf mn[3], const vf mx[3], const float o[3], const float inv[3], float tmax, vf& tn) {
  vf tf = vsplat(tmax); tn = vsplat(0.0f);
  for (int a = 0; a < 3; ++a) {
    vf t1 = (mn[a] - o[a]) * inv[a], t2 = (mx[a] - o[a]) * inv[a];
    tn = vmax(tn, vmin(t1, t2)); tf = vmin(tf, vmax(t1, t2));
  }
  return vmask((vi)(tn <= tf));
}
```

Keep these functions `inline`; never pass 8-wide types through a real call when AVX is off (the calling convention changes). The snippet compiles clean and matches a scalar test on both compilers [measured].

| Approach | Throughput per core | Evidence |
|---|---|---|
| Scalar binary BVH | 2.0 to 2.5 Mrays/s paths, 3.8 to 4.8 primary | [measured] |
| 4-wide nodes and leaves (SSE2, NEON) | 2.9 to 3.3 paths | [measured] |
| 8-wide nodes and leaves, AVX2 | 3.8 to 4.4 paths, 5.3 to 5.9 primary | [measured] |
| 8-wide source compiled without `-march` | 1.9 with g++: slower than scalar | [measured] |
| Tuned library kernels, single rays | 2 to 3 with full shading, 3.5 to 13 primary, by scene | Embree paper, 4-core 3.5 GHz, totals divided by 4 [source] |
| Packets on primary rays | 7 to 28, by scene | same [source] |
| Packets on path-traced rays | 1.0× single rays | same [source] |
| GPU, software BVH in a compute kernel | up to 5,000 on a laptop RTX 5080, simple scene | tinybvh README claim [source] |

Other choices:

- `std::experimental::simd` compiles and runs here on both compilers with libstdc++ [measured], but Apple's standard library support is partial [unverified] and C++26 `std::simd` only reached GCC's library in 2026. Not for a C++17 kit.
- Raw intrinsics only behind the `#if` above. ISPC is a second compiler in the build: no.
- AVX-512: use nothing wider than 8. A 16-wide tree needs bigger nodes and special ordering code.
- Auto-vectorisation works on straight-line loops over arrays: grading, tone curve, filters, the denoiser, resampling, and black-hole integration written across pixels. It does not work on tree traversal, branchy shading, or loops calling `exp` or `pow`. Check with `-fopt-info-vec-missed` (g++) or `-Rpass-missed=loop-vectorize` (clang).

### 1.4 Threading

- **Dynamic tiles from one atomic counter**, which `lk::parallel_for` already is. Use 32×32 pixels (16 for previews, up to 64). Measured: dynamic tiles 10.75 Mrays/s, dynamic scanlines 10.81, one static band per thread 8.79. Keep at least 64 tiles per thread.
- Work stealing: not needed for a flat loop; add it only if parallel loops become nested.
- False sharing: per-thread counters updated per ray cost 12% when adjacent (9.72 against 11.06 Mrays/s) [measured]. Keep per-thread state in `struct alignas(64)` (128 on Apple Silicon [unverified]), accumulate in locals, write once per tile. No `std::atomic`, `shared_ptr` copy, `std::function` or allocation inside the ray loop.
- Pool or spawn: starting and joining 4 threads costs 115 µs [measured]. Spawning per call is fine up to about a hundred parallel loops per frame. A simulation calling it thousands of times per step needs a persistent pool.
- Thread count: `min(cores, cores not in use)`. Read `/proc/loadavg` first. Today 4 threads gave 2.65× while other jobs ran and 3.4× when quiet.
- NUMA: one node here. On a rented two-socket machine run one process per node with `numactl --cpunodebind=N --membind=N`.
- Frames at once or threads in a frame: measure the serial share s of a frame (scene evaluation twice, BVH build, pipe to the encoder). Speed-up on T threads is `1 / (s + (1 − s)/T)`. If s > 0.1, run `cores` single-threaded processes over disjoint `--frames A:B` ranges; that needs simulations cached on disk first.
- Memory: `Frame` holds 19 floats per pixel, 76 bytes, **158 MB at 1080p**; plan 250 MB per process with scratch. Geometry costs about 100 bytes per triangle with BVH and attributes. Check `processes × (0.25 GB + 100 B × triangles) < 12 GB`.

### 1.5 Profiling without a GUI

On this container `perf` is not installed and the virtual machine exposes no CPU counters (no `cpu` entry in `/sys/bus/event_source/devices`), so cycles, instructions and cache misses are unavailable even with `perf`. `gprof` and `valgrind` are installed.

1. Built-in numbers first. Per frame, write seconds per stage (animate, build, trace, denoise, grade, encode), rays, and Mrays/s per core to the metrics file. `steady_clock::now()` costs 28 ns [measured]: time tiles and stages, never rays.
2. `g++ -O3 -pg -static`, one thread, suspects marked `__attribute__((noinline))`, then `gprof -b -p ./film gmon.out`.
3. `valgrind --tool=callgrind ./film --frame N --res 240x135 --spp 2 --threads 1`. Slow, but its counts repeat exactly: good for before-and-after tests.
4. Where counters exist: build with `-g -fno-omit-frame-pointer`, then `perf record -F 999 -g ./film …`, `perf report --no-children`, and `perf stat -e task-clock,cycles,instructions,cache-misses,branch-misses`.

| Hot spot | Usual share | Fix |
|---|---|---|
| Traversal and triangle tests | 50 to 85% (82% in our scratch tracer [measured]) | section 1.3 |
| Procedural noise and textures | 0 to 50% | fewer octaves by pixel footprint, bake to arrays |
| BSDF evaluation and sampling | 5 to 25% | avoid `pow`, `acos`; precompute per hit |
| Random numbers | 2 to 8% | counter hash, no engine objects |
| Virtual calls, reference counts, allocation | should be 0 | tagged structs, indices |
| Per-frame BVH rebuild of static meshes | 0.3 s per million triangles on one thread [measured] | cache by `Mesh::version` |

### 1.6 Algorithmic savings

Savings here are estimates from general practice [unverified]; measure each on a real shot.

| Technique | Default | Saving | Limits |
|---|---|---|---|
| Adaptive sampling | on for finals; `noise_target` 0.02 (0.01 hero, 0.05 draft); `min_spp = max(16, spp/4)`; test every 8 samples; cap at 4× the fixed budget | 1.5 to 3× | estimate is unreliable below 16 samples; mark neighbours of unconverged pixels unconverged |
| Denoising with albedo and normal guides | always | 4 to 16× fewer samples | per-frame denoising flickers below about 32 spp |
| Temporal denoise window | frames f−1, f, f+1 from the cache, warped with `Frame::motion` | 2 to 3× more, and removes flicker | reject where depth or id disagree |
| Lower-resolution lighting | trace lighting at 0.5 scale, guides at full size, upsample `color / albedo` guided by normal and depth, multiply by albedo | about 3× | skip for glass, mirrors, heavy depth of field |
| Whole-frame scale | 0.75 scale then Lanczos in linear light | 1.8× | drafts, soft shots |
| Static acceleration structures | two levels: per-mesh tree cached by `version`, per-frame tree over objects | removes the build | deforming meshes rebuild |
| Baked diffuse bounce light | static set and lights: bake once in `Film::build` | 2 to 10× | biased; backgrounds only |
| Shutter | motion blur per object only above 0.5 pixel of travel | 1.2 to 2× on those objects | |
| Holds and twos | render once, repeat | 2× or more | a style choice |
| Level of detail | cut noise octaves by footprint first; geometric detail only above a million triangles | shading time, memory, build | ray cost grows with log(triangles) |
| Only what changed | locked camera: one clean plate at high spp, moving objects as a layer with shadow catcher | 3 to 20× | needs "affects background" flags |
| Passes | cache linear frames (done); add up to 4 light groups | relight and regrade for free | 25 MB per group at 1080p |

The noise estimate uses the two half images the kit already stores (Dammertz et al., the method Cycles follows):

```cpp
// a, b: the RGB means of the even and odd samples of one pixel. Returns relative error.
inline float pixel_error(const float a[3], const float b[3]) {
  float diff = std::fabs(a[0] - b[0]) + std::fabs(a[1] - b[1]) + std::fabs(a[2] - b[2]);
  float sum  = 0.5f * (a[0] + b[0] + a[1] + b[1] + a[2] + b[2]);   // R+G+B of the full mean
  return 0.5f * diff / (std::sqrt(sum) + 1e-4f);                   // stop when < noise_target
}
```

Noise falls with the square root of samples, so halving `noise_target` costs 4× in the pixels it affects. Keep a different seed per frame: a fixed seed leaves a static pattern after denoising.

### 1.7 Many processes and machines

- Unit of work: (shot, frame range). Chunk so set-up is under 5% of the chunk: `frames_per_chunk ≥ 20 × setup_s / frame_s`.
- Simulations: write each to a file keyed by a hash of its inputs, built once before the fan-out.
- Resumable: one cache file per frame, written to a temporary name then renamed; a frame is done when the file exists and its stored input hash matches. Encode from the cache as a separate step. A lost spot machine then costs one frame.
- Determinism: bit-identical frames are needed for `--resume` checks, unchanged-shot caching and tests, not for the eye. Use the recipe in 1.2 and one static binary.
- Cost: `dollars = core_hours × price`.

| CPU capacity, late 2026 | On demand | Spot |
|---|---|---|
| AWS c8i.8xlarge, 32 vCPU, us-east-1 [source] | $1.4994/h, $0.047 per vCPU-hour | $0.53 to $0.71/h, $0.017 to $0.022 |
| AWS AMD and Graviton compute families [unverified] | $0.04 to $0.05 | $0.015 to $0.025 |
| Hetzner dedicated-vCPU cloud [unverified; raised April 2026] | $0.01 to $0.02 | none |

Two Intel vCPUs are one core; AMD and Graviton vCPUs are whole cores [unverified]. Spot was 36 to 47% of on-demand on the day read. Spot gives about two minutes of notice [unverified], so keep frames under two minutes or checkpoint sample batches.

### 1.8 Optional libraries

All stay behind `#ifdef LK_HAVE_…` with the kit's own code as the tested reference.

| Library | Buys | Licence | Build burden | Verdict |
|---|---|---|---|---|
| Open Image Denoise 2.5.1 | the largest single saving; runs on x86-64, ARM64, CUDA, Metal [source] | Apache-2.0 [source] | source needs CMake, ISPC 1.30+, TBB, Python, Git LFS [source]; use a prebuilt package | **adopt first**. Call its `oidnDenoise` tool on PFM files, the way ffmpeg is called, so nothing is linked (check its options first) |
| Embree 4 | perhaps 1.5 to 2× over our 8-wide tree, motion blur, curves | Apache-2.0 [source] | CMake, TBB; binaries for Linux and macOS | second, only when traversal is above 60% of a profile |
| NanoVDB | sparse volumes readable on CPU and GPU | Apache-2.0 | headers only | when a volume passes 256³ |
| OpenVDB 12+ | authoring sparse volumes | Apache-2.0 since 12.0 [source: headline] | TBB, Blosc; long build | no |
| Open Shading Language | run-time shader networks | BSD-3-Clause | LLVM, OpenImageIO | no: our shaders are C++ |
| OpenUSD and Hydra | scene exchange, renderer plug-in | its own Apache-style licence | very large | no |
| MaterialX | material graphs and shader generation | Apache-2.0 | moderate | take the OpenPBR parameter names, not the code |

Cells without a label are from memory [unverified].

### 1.9 GPU routes

| Route | Runs on | Hardware ray tracing | Verdict |
|---|---|---|---|
| Metal ray tracing | Apple only | yes on M3 and later; software before | **first GPU backend if films are made on a Mac**. C++ through Apple's metal-cpp headers; shaders are C++14-based |
| OptiX 9.1 with CUDA | NVIDIA only | yes | **backend for rented cards**. Kernels are C++, so headers are shared with the CPU path, as pbrt-v4 does |
| Vulkan ray tracing | NVIDIA, AMD, Intel on Linux and Windows | yes | only if AMD or Intel cards matter. Not on Macs: LunarG's January 2026 status report lists no ray tracing [source] |
| DirectX Raytracing | Windows | yes | no |
| WebGPU via Dawn or wgpu | Metal, Vulkan, D3D12 | not in the standard; wgpu has an experimental native extension | the one-code-base option, with a software BVH |
| Compute shader with software BVH | anything | no | fallback for M1 and M2; expect 2 to 3× below hardware |
| OpenCL | NVIDIA; deprecated on macOS | no | experiments only |
| SYCL | Intel, NVIDIA through plug-ins; no Apple GPU | Intel only | no |

Apart from the Vulkan-on-Apple line, this table is from memory [unverified]. Choose by where the film will render. A Mac on the desk: Metal. Rented NVIDIA: OptiX. Both: share the kernels.

Design:

1. `lk::Scene` is flattened to plain arrays (vertices, indices, instance transforms at shutter open and close, fixed-size material records, lights, textures) with indices and no pointers. Both back ends read the same bytes.
2. Hit, shade and sample code lives in headers written in a restricted subset: no virtual calls, no recursion, no `std::`, fixed-size stacks. They compile as C++ for the CPU, as CUDA for OptiX, and with a few macros as Metal shading language. pbrt-v4 is built this way [source], and so is Cycles [unverified].
3. The same counter-based random numbers on both, so the two paths trace the same paths.
4. `--device cpu|metal|optix`. CPU is the reference and the default.
5. Tests: (a) same seed, 16 spp: 99% of pixels within 1% relative; (b) 256 spp: every 64×64 block mean within 0.5%; (c) a white furnace on both. Bit equality is not expected.

Speed-up over these 4 cores, by ratio of Blender Open Data scores to an assumed 75 for this container [estimate]: RTX 3090 about 70× and RTX 4090 about 150× (scores from memory [unverified]); RTX 5090 about 210×, M5 Max about 110×, M3 Ultra about 95× (scores read this session [source]). Scene set-up, denoise, grade and encode stay on the CPU at about 0.5 to 3 s per frame [estimate], so end-to-end gains are nearer 30 to 80× until those move too.

### 1.10 Renting GPUs

Reference job: one film minute at 1080p, 64 spp, 32 hours on this container.

| Machine | Price per hour: market median / RunPod [source, week of 21 Dec 2026] | Assumed speed-up | Hours | Cost per film minute |
|---|---|---|---|---|
| This container | owned | 1× | 32 | 0 |
| Spot vCPUs | $0.017 to $0.022 each | | 127 vCPU-hours | $2.20 to $2.80 |
| On-demand vCPUs | $0.047 each | | 127 vCPU-hours | $6.00 |
| RTX 3090 | $0.22 / $0.50 | 70× | 0.45 | $0.10 to $0.23 |
| RTX 4090 | $0.45 / $0.89 | 150× | 0.21 | $0.10 to $0.19 |
| RTX 5090 | $0.67 / $1.39 | 210× | 0.15 | $0.10 to $0.21 |
| RTX 6000 Ada | $0.92 / $1.09 | 130× [unverified] | 0.25 | $0.23 to $0.27 |
| L40S | $1.66 / $1.09 | 120× [unverified] | 0.27 | $0.29 to $0.44 |
| A100 80 GB | $1.98 / $2.09 | 50 to 100× [unverified] | 0.3 to 0.6 | $0.60 to $1.30 |
| H100 | $3.86 / $2.89 to $4.39 | 50 to 100× [unverified] | 0.3 to 0.6 | $0.90 to $2.80 |

Rent RTX-class cards. A100, H100 and B200 ($8.50) are priced for machine learning and have no ray-tracing cores [unverified]. Add set-up time per session and the CPU-side overhead above.

### 1.11 Decision table

| Shot | Needed within the hour | Overnight on this box | With money or a GPU |
|---|---|---|---|
| Guide or blocking pass | CPU, primary rays, as is | same | same |
| Preview | 0.25 scale, 8 spp, denoise | same | same |
| Exterior, sun and sky, moving camera | 0.75 scale, 16 spp, denoise, temporal window | adaptive 16 to 128 spp, static trees cached | spot CPUs: $2 to $6 per film minute |
| Locked camera, small moving subject | clean plate plus layer | same at full quality | same |
| Interior lit by bounce or many lights | half-resolution lighting, baked bounce | above 10 s of film it does not fit | GPU, or 100 spot vCPUs |
| Smoke, cloud, fog with scattering | volume layer at half size | same, 64 spp | GPU |
| Water, glass, caustics | raise `min_spp` to 32, clamp indirect | 128 spp or more | GPU |
| Black hole, curved space | 8-wide across pixels, 0.5 scale | full size | first shader to port: no BVH needed |

## 2. Why

**Compiler flags.** Krister Walfridsson lists what each fast-math flag permits ([blog](https://kristerw.github.io/2021/10/19/fast-math)): finite-math deletes special-value handling, associative-math is what lets reductions vectorise, and linking with the flag enables flush-to-zero. Removed NaN tests are long-standing behaviour ([GCC bug 25975](https://gcc.gnu.org/bugzilla/show_bug.cgi?id=25975), [LLVM discussion](https://discourse.llvm.org/t/should-isnan-be-optimized-out-in-fast-math-mode/58888)); our test confirmed it on both compilers, and that the bit test survives. Contraction defaults are debated upstream ([GCC list](https://gcc.gnu.org/pipermail/gcc/2023-September/242497.html), [LLVM](https://discourse.llvm.org/t/fp-contraction-fma-on-by-default/64975)); our hashes show contraction is the only source of differences between compilers and instruction sets on one maths library. Link-time optimisation has nothing to do when the whole film is one translation unit. C++26 `std::simd` entered libstdc++ only in early 2026 ([commit](https://gcc.gnu.org/pipermail/libstdc++-cvs/2026q1/044515.html)).

**Measured single-thread throughput, Mrays/s, paths with four bounces.**

| Tree | g++ `-O3` | g++ v3 | clang `-O3` | clang v3 | clang native |
|---|---|---|---|---|---|
| Scalar binary | 2.09 | 2.05 | 2.33 | 2.36 | 2.46 |
| 4-wide nodes, scalar leaves | 2.43 | 2.36 | 2.42 | 2.50 | 2.55 |
| 4-wide nodes and leaves | 3.01 | 2.89 | 3.12 | 3.22 | 3.32 |
| 8-wide nodes, scalar leaves | 1.81 | 2.87 | | 2.90 | 2.92 |
| 8-wide nodes and leaves | 1.88 | 3.99 | 2.91 | 4.22 | 4.44 |

Wide nodes alone give 1.2 to 1.4×; the SIMD leaf test supplies the rest. The 4-wide version is fast at every instruction-set level, hence the fallback.

**Packets.** The Embree paper ([Wald et al. 2014](https://www.sci.utah.edu/~wald/Publications/2014/embree/embree.pdf)) reports, for a 4-core Haswell and three scenes, 14 to 52 Mrays/s with single rays and 27 to 113 with hybrid packets on primary rays, but 9 to 12 either way for full path tracing. It gives single-ray SIMD as about 2× scalar traversal, which matches our 1.9×, and builds at 5 to 7 million triangles per second with binned SAH. The tinybvh author lists a 4-wide layout as the fastest of his CPU layouts ([README](https://github.com/jbikker/tinybvh)); we measured 8-wide ahead by 1.3× with AVX2. Treat the two as close and measure. Wider units: [Fuetterling et al. 2017](https://diglib.eg.org/handle/10.1145/3105762-3105785).

**Threads.** Static bands lose because sky rows finish early. Four threads used 16% more CPU time than one for the same rays, so expect about 3.4× on an idle 4-core box, not 4×.

**Adaptive sampling.** Cycles follows [Dammertz et al. 2010](https://otik.uk.zcu.cz/handle/11025/10849): keep a second buffer with half the samples, compare, and stop a pixel when they agree, after a minimum sample count ([developer note](https://devtalk.blender.org/t/how-does-cycles-calculate-noise-levels/25866)). The constants in 1.6 follow our memory of the Cycles source (`film_adaptive_sampling_convergence_check`) and its default threshold of 0.01 [unverified].

**Temporal reuse.** [SVGF](https://cg.ivd.kit.edu/publications/2017/svgf/svgf_preprint.pdf) and [ReSTIR](https://cdn.pharr.org/ReSTIR.pdf) carry history from frame to frame, which breaks the kit's rule that any frame can be computed alone. A symmetric window over cached noisy frames keeps the rule. Open Image Denoise 3 with temporal denoising was announced in January 2026 ([CG Channel](https://www.cgchannel.com/2026/01/open-image-denoise-3-will-support-temporal-denoising/), headline only); whether it has shipped is [unverified].

**GPU.** pbrt-v4 rendered the Moana island 12.2× and 17.4× faster on one RTX A6000 than on a 32-core Threadripper 3970X, from one C++ code base, with scene set-up taking two thirds of the wall time at 256 spp ([Pharr 2021](https://pharr.org/matt/blog/2021/07/29/moana-rendered-on-the-gpu)). Scaled to 4 cores that is 100× or more for a 2021 card. Blender Open Data scores reported in September 2026: RTX 5090 about 16,000, M5 Ultra 15,350, RTX 5080 9,100, M5 Max 8,112, M3 Ultra 7,234 ([Notebookcheck](https://www.notebookcheck.net/M5-Ultra-vs-RTX-5090-80-core-M5-Ultra-GPU-crushes-RTX-5080-trails-5090-by-less-than-5.1404951.0.html)). Wavefront structure: [Laine et al. 2013](https://research.nvidia.com/publication/2013-07_megakernels-considered-harmful-wavefront-path-tracing-gpus), [pbrt chapter 15](https://pbr-book.org/4ed/Wavefront_Rendering_on_GPUs). Vulkan on Apple: [LunarG, January 2026](https://www.lunarg.com/?p=4048).

**Prices.** GPU medians from the [getdeploying index](https://getdeploying.com/gpu-price-index) for the week of 21 December 2026; list prices from [RunPod](https://www.runpod.io/gpu-cloud/pricing); c8i from the [Holori calculator](https://calculator.holori.com/aws/ec2/c8i.8xlarge).

## 3. Reference implementations and reading

| Item | Why read it | Licence |
|---|---|---|
| [tinybvh](https://github.com/jbikker/tinybvh) | single-header BVH with 4-wide, 8-wide and GPU layouts, plus OpenCL kernels. Closest to what the kit needs | MIT |
| [Embree](https://github.com/RenderKit/embree) and its [paper](https://www.sci.utah.edu/~wald/Publications/2014/embree/embree.pdf) | the reference for CPU kernels | Apache-2.0 |
| [pbrt-v4, chapter 15](https://pbr-book.org/4ed/Wavefront_Rendering_on_GPUs) | one code base for CPU and GPU | book free online; code Apache-2.0 [unverified] |
| [Compressed wide BVH, Ylitie et al. 2017](https://research.nvidia.com/sites/default/files/publications/ylitie2017hpg-paper.pdf) | the layout for software traversal on GPUs | paper |
| [Open Image Denoise](https://github.com/RenderKit/oidn) | denoiser with high, balanced and fast modes | Apache-2.0 |
| [Apple: accelerating ray tracing using Metal](https://developer.apple.com/tutorials/data/documentation/metal/accelerating-ray-tracing-using-metal.md) | the Mac route | sample code, Apple licence |
| [OptiX 9.1 documentation](https://raytracing-docs.nvidia.com/optix9/index.html) | the NVIDIA route | proprietary, free to use [unverified] |
| [Vulkan ray tracing guide](https://docs.vulkan.org/guide/latest/extensions/ray_tracing.html) | the cross-vendor route | CC-BY |
| [wgpu ray tracing notes](https://wgpu.rs/doc/src/wgpu/documentation/extensions/ray_tracing.rs.html) | state of ray queries outside the WebGPU standard | MIT or Apache-2.0 |
| [Blender Cycles sampling manual](https://docs.blender.org/manual/en/latest/render/cycles/render_settings/sampling.html) | production settings for noise threshold and denoising (not re-read this session) | CC-BY-SA |

Licences other than those of tinybvh, Embree and Open Image Denoise are from memory [unverified].

## 4. Open questions and traps

- **Re-measure on the real renderer.** Every measured figure comes from a scratch tracer with trivial shading on a shared box. Add a `--bench` mode that prints Mrays/s per core and the image hash, and rerun the flag table.
- **The 8-wide trap.** Eight-wide source built without `-march=x86-64-v3` ran slower than scalar code under g++. The architecture file's `-march=native` line is safe; its bare `-O2` test line is not. Hence the `#if`.
- **`-march=native` on a farm.** A binary built here uses AVX-512 and will crash on a machine without it. Farm binaries are v3.
- **ARM is untested.** The 4-wide path, 128-byte cache lines and bit equality with x86 all need a Mac.
- **Adaptive sampling against denoising.** Uneven sample counts give uneven noise, which denoisers smear. If blotches appear, raise `min_spp` before lowering `noise_target`.
- **The kit's `min_spp = 4` default is too low** for the half-buffer estimate. Sixteen is the floor.
- **GPU price is not the constraint.** At $0.10 to $0.25 per film minute the rental is negligible; writing and validating the second code path is the cost.
- **Unverified and worth checking before spending:** A100 and H100 speed-ups, AMD, Graviton and Hetzner prices, Embree's gain over our tree, Vulkan and WebGPU ray tracing on macOS.
- **Baked light and clean plates** must be built in `Film::build` or keyed by an input hash, never by render order.
