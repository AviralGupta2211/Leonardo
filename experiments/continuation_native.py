"""Build an instrumented copy of the shared Fusion worker without changing the baseline.

Guided OIDN runs on the same queue as tracing and display. The reported reconstruction
span includes synchronization and queue gaps. Optional binary probes run separately.
"""

import argparse
import subprocess
from hashlib import sha256
from pathlib import Path

from . import alloy_transfer, fusion_build, fusion_shader
from .halo_run import digest, write
from .lathe_schema import require

HERE = Path(__file__).resolve().parent
FROZEN = "f5fffbe9f4dfdc10cd3e53727da78c3cd372218edb093da8879a7a948426bde1"
_CAPTURE = r"""
        const double traceTime = tracing.GPUEndTime - tracing.GPUStartTime;
        const double displayTime = command.GPUEndTime - command.GPUStartTime;
        const double between = command.GPUStartTime - tracing.GPUEndTime;
        require(traceTime > 0 && displayTime > 0 && between >= 0, "Invalid stage intervals");
        if (capturePath) {
            // Only the first two planes are needed to reconstruct the pre-OIDN raw estimator.
            // The signed detail pass is never bound as an OIDN output.
            const std::string raw = std::string(capturePath) + "/probe-" + std::to_string(i+1) + ".f32";
            auto file = std::fopen(raw.c_str(), "wbx");
            require(file != nullptr, "Probe already exists or cannot be written");
            const bool wrote = std::fwrite(film.contents, planeBytes, 2, file) == 2;
            require(std::fclose(file) == 0 && wrote, "Incomplete raw probe");
        }
        report(device.name, i + 1, elapsed(frameStart), gpu, pose, setup,
               traceTime, between, displayTime);"""


def worker():
    source = fusion_build.worker("shared")
    require(sha256(source).hexdigest() == FROZEN, "Unexpected Fusion worker")
    code = source.decode()

    def sub(old, new):
        nonlocal code
        require(code.count(old) == 1, "Unexpected capture anchor")
        code = code.replace(old, new)

    sub(
        "double pose, double setup) {",
        "double pose, double setup, double trace, double reconstruction, double display) {",
    )
    sub(
        '@"setup_s": @(setup)',
        """@"setup_s": @(setup),
                            @"trace_s": @(trace), @"reconstruction_span_s": @(reconstruction),
                            @"display_s": @(display)""",
    )
    sub(
        "void run(const char* filename, uint32_t iterations) {",
        "void run(const char* filename, uint32_t iterations, const char* capturePath) {",
    )
    sub("        report(device.name, i + 1, elapsed(frameStart), gpu, pose, setup);", _CAPTURE)
    sub(
        "argc == 3 && argv[2][0] >= '0' && argv[2][0] <= '5'",
        "(argc == 3 || argc == 4) && argv[2][0] == '2'",
    )
    sub("Usage: relay SHADER_PATH ITERATIONS (0..5)", "Usage: relay SHADER_PATH 2 [PROBE_DIR]")
    sub("run(argv[1], argv[2][0] - '0');", "run(argv[1], 2, argc == 4 ? argv[3] : nullptr);")
    return code.encode()


def build(output: Path, dest: Path, oidn: Path = fusion_build.OIDN):
    """Compile arm64 even if the Python process is running under translation."""
    output = output.resolve(strict=True)
    library = oidn.expanduser().resolve(strict=True)
    native = worker()
    metal = fusion_shader.source(alloy_transfer.build(output / "alloy"))
    dest.mkdir(mode=0o700)
    source_file = dest / "continuation.mm"
    source_file.write_bytes(native)
    binary = dest / "relay"
    (dest / "fusion.metal").write_bytes(metal)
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
            source_file,
            library,
            "-rpath",
            library.parent,
            "-framework",
            "Metal",
            "-framework",
            "Foundation",
            "-o",
            binary,
        ],
        check=True,
    )
    for name in ("hero", "fill"):
        scene = output / "forge" / name
        if name == "fill" and not scene.exists():
            continue
        root = dest / name
        root.mkdir()
        (root / "relay").symlink_to("../relay")
        for item in ("design", "exportoriginal", "exportedit"):
            (root / item).symlink_to((scene / item).resolve(strict=True), target_is_directory=True)

    paths = [
        binary,
        source_file,
        dest / "fusion.metal",
        HERE / "alloy_accel.h",
        HERE / "fusion_oidn.h",
        library,
        *sorted(library.parent.glob("libOpenImageDenoise_*.dylib")),
    ]
    write(
        dest / "build.json",
        {"sha256": {p.name: digest(p) for p in paths}, "transfer": "shared", "profile": 2},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--oidn", type=Path, default=fusion_build.OIDN)
    a = parser.parse_args()
    build(a.output, a.dest, a.oidn)
