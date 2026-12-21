"""CPU-only generator, binding, fallback and input contract checks for Fusion."""

import shutil
import subprocess
from pathlib import Path

import pytest

from experiments import alloy_transfer, fusion_build, fusion_film, fusion_shader, relay_shader
from experiments.halo_run import write
from experiments.lathe_record import read

HERE = Path(__file__).resolve().parent
IMPORTS = ["_oidnNewMetalDevice", "_oidnNewSharedBufferFromMetal"]


@pytest.mark.parametrize(
    "field", ["quality", "probes", "cycles8_png_sha256", "gpu_s", "receipt_sha256"]
)
def test_deny_movie_score_injection(tmp_path, field):
    movie = dict.fromkeys((*fusion_film.MOVIE_FIELDS, "worker", "frames", field))
    write(tmp_path / "result.json", movie)
    with pytest.raises(ValueError, match="Unexpected movie fields"):
        fusion_film.check(tmp_path, tmp_path, tmp_path, "original", tmp_path, {}, ())


@pytest.mark.parametrize("key", ["agx.png", "scene.json", "original-report.json"])
def test_require_archived_film_inputs(tmp_path, monkeypatch, key):
    frames = list(range(1, 97))
    code = {"scene.json": "scene", "agx.png": "display", "original-report.json": "audit"}
    base = tmp_path / "hero"
    (base / "rapidoriginal").mkdir(parents=True)
    (base / "kernels").mkdir()
    for name in ("relay", "kernels/joint.metal"):
        file = base / name
        file.write_bytes(b"reference")
        code[file.name] = fusion_film.digest(file)
    write(
        base / "rapidoriginal/result.json",
        {
            "project": "p",
            "triangles": "t",
            "backend": "relay",
            "code": code,
            "frames": frames,
            "size": [1920, 1080],
            "samples": 2,
            "mode": 1,
            "seed": 37,
            "iterations": 4,
        },
    )
    scene = {
        "project": "p",
        "triangles": "t",
        "frames": [{"frame": i, "camera": [0, 0, 0, 36 / 118]} for i in frames],
    }
    code[key] = "different"
    movie = dict.fromkeys((*fusion_film.MOVIE_FIELDS, "worker", "frames"))
    movie["code"] = code
    write(tmp_path / "result.json", movie)
    monkeypatch.setattr(fusion_film.relay_run, "inputs", lambda *_: (scene, code))
    with pytest.raises(ValueError, match="Mismatched " + key):
        fusion_film.check(base, tmp_path, tmp_path, "original", tmp_path, {}, ())


@pytest.fixture(scope="module")
def calibrated():
    return alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode()


def test_relief_and_agx_preserved(calibrated):
    original = relay_shader.source(calibrated, "tangent")
    metal = fusion_shader.source(calibrated)
    assert metal.count(b"kernel void ") == 2
    assert b"kernel void fusion_trace(" in metal and b"relay_filter" not in metal
    assert metal.startswith(original.split(b"float3 trace(")[0])
    display = original[original.index(b"inline uchar3 relayAgX(") :]
    assert metal.endswith(display) and b"float3 rgb=base+signedDetail;" in display
    assert b"film[p]=packed_float3((color-albedo)*inv);" in metal
    assert b"film[n+p]=packed_float3(albedo*inv);" in metal
    assert b"if(measure) albedo+=(r.xyz-response(smoothSurface,wi).xyz)*k;" in metal
    assert b"if(depth==1) albedo+=priorDelta*k;" in metal
    assert b"guide+=base.xyz;" in metal
    assert b"film[2*n+p]=packed_float3(normal*guideInv);" in metal
    assert b"film[3*n+p]=packed_float3(guide*guideInv);" in metal
    assert b"constant uint& profile [[buffer(8)]]" in metal
    assert metal.index(b"if(guidesOnly) return") < metal.index(b"shadow.intersect(")
    extra = metal.split(b"if(profile>=4u)")[1].split(b"film[2*n+p]")[0]
    assert b"unused,normal,guide,true" in extra and b"guideInv=0.25f;" in extra
    assert b"albedo" not in extra and b"color" not in extra


def test_reject_drift(calibrated, monkeypatch, tmp_path):
    with pytest.raises(ValueError, match="Unexpected calibrated Relay"):
        fusion_shader.source(calibrated.replace(b"float prior=0;", b"float prior=0; L=1;"))
    with pytest.raises(ValueError, match="Unexpected calibrated Relay"):
        fusion_shader.source((fusion_build.HERE / "alloy_trace.metal").read_bytes())
    raw = (fusion_build.HERE / "relay.mm").read_bytes()
    (tmp_path / "relay.mm").write_bytes(raw + b"\n")
    monkeypatch.setattr(fusion_build, "HERE", tmp_path)
    with pytest.raises(ValueError, match="revision"):
        fusion_build.worker()


def test_preserve_driver_and_timing_schema():
    raw = (fusion_build.HERE / "relay.mm").read_bytes()
    native = fusion_build.worker()
    assert native.replace(b"FUSION_COPY 0", b"FUSION_COPY 1") == fusion_build.worker("copy")
    assert raw[raw.index(b"void report(") : raw.index(b"    auto trace =")] in native
    assert native.endswith(raw[raw.index(b"        uint32_t flag;") :])
    assert b'@"fusion_trace"' in native and b"relay_filter" not in native
    assert b"[encoder setBytes:&iterations length:sizeof(iterations) atIndex:8];" in native
    assert b"[encoder setBuffer:filtered offset:0 atIndex:1];" in native
    order = [
        b"fusion::Denoiser denoiser(",
        b"const double setup",
        b"auto frameStart",
        b"beginKernel(command, trace)",
        b"[tracing commit]",
        b"denoiser.execute();",
        b"[tracing waitUntilCompleted]",
        b"denoiser.execute(film.contents, filtered.contents);",
        b"beginKernel(command, display)",
        b"command.GPUEndTime - tracing.GPUStartTime",
        b"std::fwrite(output.contents",
    ]
    assert [native.index(s) for s in order] == sorted(native.index(s) for s in order)


def test_import_policy():
    choose = fusion_build.choose_transfer
    assert choose(IMPORTS, "auto") == choose(IMPORTS, "shared") == "shared"
    assert choose(IMPORTS, "copy") == "copy"
    for symbol in IMPORTS:
        assert choose([symbol], "auto") == "copy"
        with pytest.raises(ValueError, match="unavailable"):
            choose([symbol], "shared")


def test_private_build(monkeypatch, tmp_path, calibrated):
    hero = tmp_path / "hero"
    root = tmp_path / "fusion"
    hero.mkdir()
    (hero / "relay").write_bytes(b"original")
    for name in ("design", "exportoriginal", "exportedit"):
        (hero / name).mkdir()
    library = tmp_path / "libOpenImageDenoise.dylib"
    library.write_bytes(b"mock")

    def compile_mock(command, *, input, check):
        assert check and command[:4] == ["xcrun", "clang++", "-arch", "arm64"]
        assert input == fusion_build.worker("shared")
        assert library in command and command[command.index("-rpath") + 1] == library.parent
        assert command[-1] == root / "relay"
        command[-1].write_bytes(b"binary")

    monkeypatch.setattr(alloy_transfer, "build", lambda _: calibrated)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "\n".join(IMPORTS))
    monkeypatch.setattr(subprocess, "run", compile_mock)
    info = fusion_build.build(tmp_path, root, hero=hero, oidn=library)
    assert info == read(root / "fusion-build.json")
    assert info["transfer"] == "shared"
    assert info["profiles"] == ["raw", "color", "guided", "albedo", "grid", "grid-clean"]
    assert (root / "kernels/fusion.metal").read_bytes() == fusion_shader.source(calibrated)
    for name in ("design", "exportoriginal", "exportedit"):
        assert (root / name).samefile(hero / name)
    for existing in (root, hero):
        with pytest.raises(FileExistsError):
            fusion_build.build(tmp_path, existing, oidn=library)
    assert (hero / "relay").read_bytes() == b"original"


@pytest.mark.parametrize("copy", [0, 1], ids=["shared", "copy"])
def test_native_bindings(tmp_path, copy):
    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("C++17 compiler unavailable")
    binary = tmp_path / "fake-oidn"
    subprocess.run(
        [
            compiler,
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            f"-DFUSION_COPY={copy}",
            "-I",
            fusion_build.HERE,
            HERE / "test_fusion_oidn.cpp",
            "-o",
            binary,
        ],
        check=True,
    )
    subprocess.run([binary], check=True, timeout=5)
