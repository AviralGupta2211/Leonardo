"""Build a private Relay-compatible worker and calibrated Fusion kernel on macOS.

    python -m experiments.fusion_build output/alloy output/fusion --hero output/forge/hero

No render or device creation. The optional hero supplies links to audited inputs.
See fusion.md for the iteration selector and the Alloy paired control.
"""

import argparse
import subprocess
from hashlib import sha256
from pathlib import Path

from . import alloy_transfer, fusion_shader
from .halo_run import digest, write
from .lathe_schema import require

HERE = Path(__file__).resolve().parent
OIDN = Path.home() / "Applications/Blender.app/Contents/Resources/lib/libOpenImageDenoise.dylib"
RELAY = "b23db3033017ee619336ec02e4fd6465206767ad3cd86e46f5326bd8803a4f5c"
PROFILES = ("raw", "color", "guided", "albedo", "grid", "grid-clean")

# Shared imports use the very same command queue. Only the explicit buffer
# variant needs a CPU fence before touching film.contents. Both check trace
# completion before emitting any bytes. Unfiltered frames stay a single command.
_EXECUTE = """        auto tracing = command;
        if (iterations) {
            [tracing commit];
#if !FUSION_COPY
            denoiser.execute();
#endif
            [tracing waitUntilCompleted];
            if (tracing.status != MTLCommandBufferStatusCompleted || tracing.error)
                metalError("Trace dispatch failed", tracing.error);
#if FUSION_COPY
            denoiser.execute(film.contents, filtered.contents);
#endif
            command = [queue commandBuffer];
            require(command != nil, "Cannot create display command buffer");
        }

"""


def worker(transfer: str = "shared") -> bytes:
    """Splice OIDN into Relay, preserving input validation, output and timing schema."""
    require(transfer in ("shared", "copy"), "Unknown OIDN transfer")
    raw = (HERE / "relay.mm").read_bytes()
    require(sha256(raw).hexdigest() == RELAY, "Unexpected relay.mm revision")
    text = raw.decode()

    def sub(old, new):
        nonlocal text
        require(text.count(old) == 1, f"Unexpected Relay anchor {old!r}")
        text = text.replace(old, new)

    sub(
        '#include "alloy_accel.h"',
        f'#include "alloy_accel.h"\n#define FUSION_COPY {int(transfer == "copy")}\n'
        '#include "fusion_oidn.h"',
    )
    sub('@"alloy_trace"', '@"fusion_trace"')
    sub('    auto filter = makePipeline(device, library, @"relay_filter");\n', "")
    sub("                                 filter.maxTotalThreadsPerThreadgroup,\n", "")
    sub(
        "    id<MTLBuffer> temp[2] = {sharedBuffer(device, planeBytes), "
        "sharedBuffer(device, planeBytes)};",
        """    auto filtered = sharedBuffer(device, planeBytes);
    fusion::Denoiser denoiser(w, h, iterations, (__bridge void*)queue,
                              (__bridge void*)film, (__bridge void*)filtered);""",
    )
    sub(
        "[encoder setBuffer:film offset:0 atIndex:7];",
        """[encoder setBuffer:film offset:0 atIndex:7];
        [encoder setBytes:&iterations length:sizeof(iterations) atIndex:8];""",
    )
    start = text.index("        // temp[0] is bound")
    end = text.index("        encoder = beginKernel(command, display);", start)
    sub(text[start:end], _EXECUTE)
    sub("temp[iterations % 2]", "filtered")
    # Elapsed GPU timeline span, including queue gaps, from trace through display.
    sub("command.GPUEndTime - command.GPUStartTime", "command.GPUEndTime - tracing.GPUStartTime")
    return text.encode()


def choose_transfer(symbols, requested):
    """Resolve at build time so the worker digest identifies the transfer policy."""
    require(requested in ("auto", "copy", "shared"), "Unknown OIDN transfer")
    imports = {"_oidnNewMetalDevice", "_oidnNewSharedBufferFromMetal"}
    available = imports.issubset(symbols)
    require(requested != "shared" or available, "OIDN Metal import symbols unavailable")
    return "shared" if available and requested != "copy" else "copy"


def build(alloy: Path, dest: Path, *, hero=None, oidn=OIDN, transfer="auto"):
    """Create a new root containing relay and kernels/fusion.metal. Never overwrite."""
    library = oidn.expanduser().resolve(strict=True)
    # The build driver may be running under Rosetta. Never dlopen an arm64
    # library in the driver or let the driver select the worker architecture.
    symbols = subprocess.check_output(["xcrun", "nm", "-arch", "arm64", "-gUj", library], text=True)
    transfer = choose_transfer(symbols.splitlines(), transfer)
    native = worker(transfer)
    metal = fusion_shader.source(alloy_transfer.build(alloy))
    links = {}
    if hero is not None:
        for name in ("design", "exportoriginal", "exportedit"):
            folder = (hero / name).resolve(strict=True)
            require(folder.is_dir(), f"Not a Forge input directory: {folder}")
            links[name] = folder

    dest.mkdir(mode=0o700)
    kernels = dest / "kernels"
    kernels.mkdir()
    shader = kernels / "fusion.metal"
    with shader.open("xb") as out:
        out.write(metal)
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
            "-x",
            "objective-c++",
            "-",
            "-x",
            "none",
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
        input=native,
        check=True,
    )
    for name, folder in links.items():
        (dest / name).symlink_to(folder, target_is_directory=True)
    info = {
        "transfer": transfer,
        "profiles": list(PROFILES),
        "oidn": str(library),
        "sha256": {
            "relay": digest(binary),
            "fusion.metal": digest(shader),
            "generated.mm": sha256(native).hexdigest(),
            "fusion_oidn.h": digest(HERE / "fusion_oidn.h"),
            "alloy_accel.h": digest(HERE / "alloy_accel.h"),
            **{
                path.name: digest(path)
                for path in (library, *library.parent.glob("libOpenImageDenoise_*.dylib"))
            },
        },
    }
    write(dest / "fusion-build.json", info)
    return info


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("alloy", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--hero", type=Path)
    p.add_argument("--oidn", type=Path, default=OIDN)
    p.add_argument("--transfer", choices=("auto", "shared", "copy"), default="auto")
    args = p.parse_args(argv)
    info = build(**vars(args))
    print(args.dest / "relay", info["transfer"], info["sha256"]["relay"])


if __name__ == "__main__":
    main()
