"""Build a separate Metal/OIDN worker. No changes to trace, calibration or display."""

import argparse
import subprocess
from hashlib import sha256
from pathlib import Path

from . import alloy_transfer, continuation_native, fusion_build, fusion_shader, recon_iv_filter
from .halo_run import digest, write
from .lathe_schema import require

HERE = Path(__file__).resolve().parent
BASE = "ba9aca5a21c6fc4f325197f98c4b40a64b0fba6fdf968edd66c8663916578084"
BINDING = "3165d802f97da9ca32b8382dc5a160d3fe21265f54c3a858c991beb533a21e09"
TRACE = "ea6d2dce7c16fb9c70dba08176609d778a9a6258f35a77ed351efcf758a6a812"


def _sub(code, old, replacement):
    require(code.count(old) == 1, "Unexpected native reconstruction anchor")
    return code.replace(old, replacement)


def binding():
    base = (HERE / "fusion_oidn.h").read_bytes()
    require(sha256(base).hexdigest() == BINDING, "Unexpected denoiser interface")
    code = _sub(
        base.decode(),
        "void oidnCommitFilter(Filter*);",
        """void oidnSetFilterInt(Filter*, const char*, int);
int oidnGetFilterInt(Filter*, const char*);
void oidnCommitFilter(Filter*);""",
    )
    code = _sub(
        code,
        "void* queue, void* film, void* result)",
        "void* queue, void* film, void* result, int quality)",
    )
    return _sub(
        code,
        "        oidnCommitFilter(filter.get());",
        """        if (quality) {
            oidnSetFilterInt(filter.get(), "quality", quality);
            check("set quality");
            int actual = oidnGetFilterInt(filter.get(), "quality");
            check("read quality", actual == quality);
        }
        oidnCommitFilter(filter.get());""",
    ).encode()


def worker():
    base = continuation_native.worker()
    require(sha256(base).hexdigest() == BASE, "Unexpected continuation worker")
    code = base.decode()

    def sub(old, replacement):
        nonlocal code
        code = _sub(code, old, replacement)

    sub('#include "fusion_oidn.h"', '#include "recon_iv_oidn.h"')
    sub(
        "double display) {",
        "double display, double reduce, double resolve, int quality, uint32_t variant) {",
    )
    sub(
        '@"display_s": @(display)',
        """@"display_s": @(display), @"reduce_s": @(reduce),
                            @"resolve_s": @(resolve), @"quality": @(quality),
                            @"variant": @(variant)""",
    )
    sub("const char* capturePath) {", "int quality, uint32_t variant, const char* capturePath) {")
    sub(
        "    NSUInteger limit = std::min({trace.maxTotalThreadsPerThreadgroup,",
        """    auto reduce = makePipeline(device, library, @"rv_reduce");
    auto resolve = makePipeline(device, library, @"rv_resolve");
    NSUInteger limit = std::min({trace.maxTotalThreadsPerThreadgroup,
                                 reduce.maxTotalThreadsPerThreadgroup,
                                 resolve.maxTotalThreadsPerThreadgroup,""",
    )
    left = code.index("    fusion::Denoiser denoiser(")
    right = code.index("    auto lut = ", left)
    sub(
        code[left:right],
        """    const auto scale = variant ? 2u : 1u;
    auto smallFilm = variant ? sharedBuffer(device, planeBytes) : film;
    auto lowFiltered = variant ? sharedBuffer(device, planeBytes/4) : filtered;
    fusion::Denoiser denoiser(w/scale, h/scale, iterations, (__bridge void*)queue,
                              (__bridge void*)smallFilm, (__bridge void*)lowFiltered, quality);
""",
    )
    left = code.index("        if (iterations) {", code.index("auto tracing = command;"))
    right = code.index("        encoder = beginKernel(command, display);", left)
    sub(code[left:right], (HERE / "recon_iv_stages.inc").read_text() + "\n")
    sub(continuation_native._CAPTURE, "\n" + (HERE / "recon_iv_capture.inc").read_text().rstrip())
    left = code.index("            require((argc == 3")
    right = code.index("        } catch", left)
    sub(
        code[left:right],
        r"""            require((argc == 4 || argc == 5) && std::strlen(argv[2]) == 1 &&
                    std::strchr("0456", argv[2][0]) && std::strlen(argv[3]) == 1 &&
                    std::strchr("0123", argv[3][0]),
                    "Usage: relay SHADER QUALITY VARIANT [PROBE_DIR]");
            run(argv[1], 2, argv[2][0]-'0', argv[3][0]-'0', argc == 5 ? argv[4] : nullptr);
""",
    )
    return code.encode()


def shader(base):
    require(sha256(base).hexdigest() == TRACE, "Unexpected baseline shader")
    return base + b"\n" + recon_iv_filter.source()


def generated(base):
    return {
        "recon_iv.mm": worker(),
        "recon_iv_oidn.h": binding(),
        "fusion.metal": base,
        "reconstruct.metal": shader(base),
    }


def build(output, dest, oidn=fusion_build.OIDN):
    output = output.resolve(strict=True)
    lib = oidn.expanduser().resolve(strict=True)
    sources = generated(fusion_shader.source(alloy_transfer.build(output / "alloy")))
    dest.mkdir(mode=0o700)
    for name, data in sources.items():
        (dest / name).write_bytes(data)
    binary = dest / "relay"
    subprocess.run(
        [
            "xcrun",
            "clang++",
            "-arch",
            "arm64",
            "-O3",
            "-std=c++17",
            "-fobjc-arc",
            "-mmacosx-version-min=13.0",
            "-I",
            HERE,
            dest / "recon_iv.mm",
            lib,
            "-rpath",
            lib.parent,
            "-framework",
            "Metal",
            "-framework",
            "Foundation",
            "-o",
            binary,
        ],
        check=True,
    )
    for scene in ("hero", "fill"):
        folder = dest / scene
        folder.mkdir()
        (folder / "relay").symlink_to("../relay")
        for item in ("design", "exportoriginal", "exportedit"):
            (folder / item).symlink_to(
                (output / "forge" / scene / item).resolve(strict=True), target_is_directory=True
            )
    paths = [
        binary,
        *(dest / name for name in sources),
        HERE / "alloy_accel.h",
        lib,
        *sorted(lib.parent.glob("libOpenImageDenoise_*.dylib")),
    ]
    write(
        dest / "build.json",
        {
            "schema": "reconstruction-build/1",
            "sha256": {p.name: digest(p) for p in paths},
            "transfer": "shared",
            "profile": 2,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--oidn", type=Path, default=fusion_build.OIDN)
    a = parser.parse_args()
    build(a.output, a.dest, a.oidn)
