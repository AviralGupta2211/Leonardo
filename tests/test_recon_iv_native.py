"""Check the generated Objective-C++ and Metal contract without compiling or dispatching."""

import re
from hashlib import sha256
from itertools import pairwise

import pytest

from experiments import alloy_transfer, continuation_native, fusion_shader
from experiments import recon_iv_native as native
from experiments.lathe_record import read


def test_only_append_reconstruction_to_the_frozen_fusion_program(monkeypatch):
    pins = read(native.HERE.parent / "evidence/160-transport/build.json")["sha256"]
    assert native.BASE == pins["continuation.mm"]
    assert native.BINDING == pins["fusion_oidn.h"]
    assert native.TRACE == pins["fusion.metal"]
    base = fusion_shader.source(alloy_transfer.source([0.25] * alloy_transfer.SIZE).encode())
    with pytest.raises(ValueError, match="baseline"):
        native.shader(base)
    monkeypatch.setattr(native, "TRACE", sha256(base).hexdigest())
    files = native.generated(base)
    assert files == {
        "fusion.metal": base,
        "reconstruct.metal": base + b"\n" + (native.HERE / "recon_iv_filter.metal").read_bytes(),
        "recon_iv.mm": native.worker(),
        "recon_iv_oidn.h": native.binding(),
    }
    with pytest.raises(ValueError, match="baseline"):
        native.shader(files["reconstruct.metal"])


def test_refuse_changed_sources_and_ambiguous_anchors(tmp_path, monkeypatch):
    monkeypatch.setattr(native, "HERE", tmp_path)
    (tmp_path / "fusion_oidn.h").write_bytes(b"changed")
    with pytest.raises(ValueError, match="interface"):
        native.binding()
    changed = continuation_native.worker() + b'\n#include "fusion_oidn.h"\n'
    monkeypatch.setattr(continuation_native, "worker", lambda: changed)
    with pytest.raises(ValueError, match="continuation"):
        native.worker()
    monkeypatch.setattr(native, "BASE", sha256(changed).hexdigest())
    with pytest.raises(ValueError, match="anchor"):
        native.worker()


def test_quality_zero_leaves_default_and_explicit_quality_is_read_back_before_commit():
    code = native.binding().decode()
    block = code.split("if (quality) {")[1].split("}", 1)[0]
    assert code.count('oidnSetFilterInt(filter.get(), "quality", quality);') == 1
    readback = block.index('oidnGetFilterInt(filter.get(), "quality")')
    assert block.index("oidnSetFilterInt") < readback < block.index("actual == quality")
    assert code.index("actual == quality") < code.index("oidnCommitFilter(filter.get())")
    assert 'bind("albedo", color, 3 * bytes)' in code and 'bind("normal", color, 2 * bytes)' in code


def test_trace_reduce_filter_resolve_display_share_one_queue_and_match_shader_slots():
    code = native.worker().decode()
    old = continuation_native.worker().decode()
    for start, end in [
        ("auto encoder = beginKernel", "auto tracing = command"),
        ("encoder = beginKernel(command, display)", "[command commit]"),
    ]:
        assert old.split(start)[1].split(end)[0] == code.split(start)[1].split(end)[0]
    assert "run(argv[1], 2, argv[2][0]-'0', argv[3][0]-'0'" in code
    assert code.count("newCommandQueue") == 1 and "denoiser(w/scale, h/scale" in code
    assert "variant ? sharedBuffer(device, planeBytes) : film" in code
    assert "variant ? sharedBuffer(device, planeBytes/4) : filtered" in code
    assert "smallFilm, (__bridge void*)lowFiltered, quality)" in code
    moments = [
        "[tracing commit]",
        "[reducing commit]",
        "denoiser.execute()",
        "[resolving commit]",
        "[command commit]",
        "[command waitUntilCompleted]",
        "if (capturePath)",
        "report(device.name",
    ]
    assert sorted(moments, key=code.index) == moments
    assert (
        code[code.index("[tracing commit]") : code.index("[command commit]")].count("if (variant)")
        == 2
    )
    for stage, slots in [
        ("reduce", "film smallFilm settings errorFlag"),
        ("resolve", "film smallFilm lowFiltered filtered settings variant errorFlag"),
    ]:
        body = code.split(f", {stage});")[1].split("[enc endEncoding]")[0]
        actual = re.findall(r"set(?:Buffer:|Bytes:&)(\w+) .*?atIndex:(\d+)", body)
        assert actual == [(slot, str(i)) for i, slot in enumerate(slots.split())]
        grid = "MTLSizeMake(w/2,h/2,1)" if stage == "reduce" else "grid"
        assert f"dispatchThreads:{grid} " in body


def test_dispatch_errors_and_raw_capture_guards_precede_success():
    code = native.worker().decode()
    checks = code[code.index("auto interval =") : code.index("report(device.name")]
    assert "cb.status != MTLCommandBufferStatusCompleted || cb.error" in checks
    assert "std::isfinite(seconds) && seconds > 0" in checks
    assert "between > reduction + resolution" in checks
    stages = ["tracing", "reducing", "resolving", "command"]
    assert re.findall(r"= interval\((\w+)\);", checks) == stages
    for first, second in pairwise(stages):
        assert f"{second}.GPUStartTime >= {first}.GPUEndTime" in checks
    full, reduced = checks.rsplit("if (variant)", 1)
    dumps = r'dump\("(\w+)", (\w+)\)'
    assert re.findall(dumps, full) == [("film", "film"), ("resolved", "filtered")]
    assert re.findall(dumps, reduced) == [("small", "smallFilm"), ("low", "lowFiltered")]
    for guard in ("std::isfinite(ptr[j])", '"wbx"', "== count", "std::fclose(file) == 0 && wrote"):
        assert guard in checks
