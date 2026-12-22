"""CPU-only source, integration, counter and probe replay tests."""

from itertools import product
from math import floor

import pytest
from PIL import Image

from experiments import alloy_transfer, fusion_shader, quota_record, signal_record
from experiments import lumen4_record as record
from experiments import lumen4_shader as shader
from experiments.halo_run import digest, write


@pytest.fixture(scope="module")
def table():
    return alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode()


def test_only_light_changes_with_same_public_entry_points(table):
    original = fusion_shader.source(table)
    assert shader.source(table, "identity") == original
    net, focus = (shader.source(table, variant) for variant in ("net", "focus"))
    assert net.replace(b"lumenSplit=false", b"lumenSplit=true") == focus
    for program in (original, net, focus):
        diagnostic = shader.instrument(program)
        assert b"counts." not in program
        assert diagnostic.count(b"counts.x++") == diagnostic.count(b"counts.y++") == 1
        assert diagnostic.count(b"counts.w++") == 1
        assert (b"counts.z+=part" in diagnostic) == (program != original)
        assert b"uchar3 bytes=uchar3(work);" in diagnostic
        for data in (program, diagnostic):
            assert data.count(b"shadow.intersect(") == data.count(b"closest.intersect(") == 1
            assert data.count(b"kernel void ") == 2
            for kernel in (b"fusion_trace", b"relay_display"):
                assert (
                    data.split(kernel)[1].split(b"{")[0] == original.split(kernel)[1].split(b"{")[0]
                )
            # Preserve all BSDF choices, light-hit MIS, matrix and camera operations.
            for start, end in (
                (b"float limit=hit.", b"guide+=base.xyz;"),
                (b"bool glossy=pairSample", b"kernel void fusion_trace"),
                (b"float2 sample=pairSample(key,s,0)", b"color+=trace"),
            ):
                assert (
                    data.split(start)[1].split(end)[0].removesuffix(b"counts.w++;\n            ")
                    == original.split(start)[1].split(end)[0]
                )
    with pytest.raises(ValueError, match="variant"):
        shader.source(table, "unknown")
    with pytest.raises(ValueError, match="intersection sites"):
        shader.instrument(focus + b"shadow.intersect(")
    with pytest.raises(ValueError, match="anchor"):
        shader.instrument(net.replace(b"guide+=base.xyz;", b""))


@pytest.mark.parametrize("spp", (2, 8))
def test_shifted_lattice_projects_once_per_stratum(spp):
    # Any subset of refined hits keeps its own shift and half weights. With
    # stable geometry across the pixel, the union is a full 2N-point rule.
    light = shader.LIGHT.read_text()
    assert "(spp==2u ? 3.0f : 5.0f)*stride" in light
    assert "fract(uv+0.5f*stepUV)" in light and "gain*=refine ? 0.5f : 1.0f" in light
    assert light.index("refine=along") < light.index("if(dot(delta")
    for n, step, shift in product((spp, spp * 2), (1, 3 if spp == 2 else 5), (0, 0.03, 0.91)):
        strata = {floor(((shift + i * step / n) % 1) * n) for i in range(n)}
        assert strata == set(range(n))


def test_rotating_visibility_correction_including_signed_detail():
    # Enumerate all phases for two correlated queries with different energies.
    light = shader.LIGHT.read_text()
    assert "phase=(phase-tickets)&65535u;" in light
    assert "gain+=(blocked ? -32768.0f : 32768.0f)/float(tickets)" in light
    points = [(4096, True, -0.002), (17401, False, -0.011), (65536, False, 0.9)]
    total = 0
    for phase in range(65536):
        for tickets, blocked, coefficient in points:
            gain = 0.5
            if phase < tickets:
                gain += (-32768 if blocked else 32768) / tickets
            phase = (phase - tickets) & 65535
            total += coefficient * gain
    assert total / 65536 == pytest.approx(0.889)


def test_packed_counters_include_misses_and_blockers():
    # Maximum eight-sample path plus one empty pixel.
    assert shader.totals(bytes([128, 32, 160, 0, 8, 0]), 8, 2, "focus") == {
        "primary": 16,
        "primary_hits": 8,
        "closest": 40,
        "shadow": 128,
        "refinement_shadow": 32,
        "total": 168,
    }
    for hits in range(9):
        pixel = bytes([hits, 8 + 64 * (hits & 3), 64 * (hits >> 2)])
        assert shader.totals(pixel, 8, 2, "net")["primary_hits"] == hits
    for pixel in ([1, 2, 0], [0, 3, 0], [9, 68, 0], [0, 1, 0], [1, 66, 1], [0, 194, 0], [0, 7, 0]):
        with pytest.raises(ValueError, match="Invalid ray"):
            shader.totals(bytes(pixel), 2, 1, "identity")
    with pytest.raises(ValueError, match="budget"):
        shader.totals(bytes(3), 16, 2, "focus")


def test_small_probe_capture_score_and_recheck(tmp_path, table, monkeypatch):
    frozen = tmp_path / "delivery/fusion1/build/kernels"
    frozen.mkdir(parents=True)
    (frozen / "fusion.metal").write_bytes(fusion_shader.source(table))
    dest = tmp_path / "run"
    argv = [str(tmp_path), str(dest), "--budget", "rapid"]
    size = (2, 1)
    calls = []
    info = {"sha256": {"relay": "test"}}

    def inputs(root, name, finish, path):
        scene = {"project": name, "triangles": "mesh"}
        return scene, {"relay": "test", path.name: digest(path)}

    def run(args):
        stage = args.dest.parent.name
        case = tuple(args.dest.name.split("-"))
        calls.append((stage, case))
        assert args.iterations == (2 if stage == "beauty" else 0)
        assert args.seed == 37 and args.frames == "1,48,96"
        assert (args.samples, args.mode) == (2, 1)
        args.dest.mkdir()
        writes = []
        scene, code = inputs(args.root, args.name, args.finish, args.shader)
        for i, frame in enumerate((1, 48, 96), 1):
            extra = int(case[-1] == "focus")
            # Deliberately make focus fail the local floor.
            color = (12 + 243 * extra,) * 3 if stage == "beauty" else (3 + extra, 131, extra)
            path = args.dest / f"frame_{frame:04d}.png"
            Image.new("RGB", size, color).save(path)
            worker = {
                "index": i,
                "device": "mock",
                "pose_s": 0.01,
                "setup_s": 1,
                "wall_s": 1,
                "gpu_s": 0.25 if stage == "beauty" else 0.75,
            }
            writes.append(
                {
                    "frame": frame,
                    "worker": worker,
                    "sha256": digest(path),
                    "display_png_s": 0.1,
                    "filter_s": 0.0,
                }
            )
        write(
            args.dest / "result.json",
            dict(
                **scene,
                backend="relay",
                size=list(size),
                seed=37,
                mode=1,
                samples=2,
                iterations=args.iterations,
                device="mock",
                frames=[1, 48, 96],
                writes=writes,
                code=code,
                setup_s=1,
                worker={"wall_s": 5},
                wall_s=7,
            ),
        )

    def references(root):
        assert len(calls) == 12
        pair = tuple(Image.new("RGB", size, (i,) * 3) for i in (12, 13))
        return {(shot, f): pair for shot in ("original", "edit") for f in (1, 48, 96)}, {}

    monkeypatch.setattr(record, "build", lambda root: table)
    monkeypatch.setattr(record.fusion_record, "verify_build", lambda *args: info)
    monkeypatch.setattr(record.witness_runs, "verify", lambda root: {})
    monkeypatch.setattr(record.relay_run, "inputs", inputs)
    monkeypatch.setattr(record.relay_run, "run", run)
    monkeypatch.setattr(quota_record, "aligned", lambda *args: None)
    monkeypatch.setattr(quota_record, "references", references)
    monkeypatch.setattr(quota_record, "SIZE", size)
    pinned = quota_record.pinned
    monkeypatch.setattr(quota_record, "pinned", lambda path, sha: pinned(path, sha, size))
    record.main([*argv, "--check"])
    assert not calls and not dest.exists()
    record.main([*argv, "--capture"])
    schedule = list(signal_record.schedules(("rapid",), shader.VARIANTS))
    assert calls == list(product(("beauty", "counts"), schedule))
    result = tmp_path / "score.json"
    record.main([*argv, "--score", str(result)])
    report = record.read(result)
    summary = report["summary"]["rapid"]
    assert summary["focus"]["gpu_s"] == 1.5
    assert summary["focus"]["spatial_failed_frames"] == {"a": 6, "b": 6}
    assert summary["identity"]["spatial_failed_frames"] == {"a": 0, "b": 0}
    assert summary["focus"]["increases_vs_identity"] == ["recurrent", "signed_mse", "rays"]
    assert summary["focus"]["rays"]["refinement_shadow"] == 12
    assert summary["focus"]["delta_vs_identity"]["recurrent"] == 6
    assert summary["identity"]["rays"]["closest"] == 36
    with pytest.raises(ValueError, match="fresh"):
        record.main([*argv, "--capture"])
    with pytest.raises(ValueError, match="fresh"):
        record.main([*argv, "--score", str(result)])
    path = dest / "counts/fusion-focus.metal"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="code"):
        record.main([*argv, "--score", str(tmp_path / "again.json")])
