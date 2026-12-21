"""Exercise Relay's stream and receipt with an in-memory native renderer stand-in."""

import io
import json
import struct
from contextlib import nullcontext
from threading import Event
from types import SimpleNamespace

import pytest
from PIL import Image

from experiments import relay_run as relay
from experiments.halo_run import digest, write
from experiments.lathe_record import read


@pytest.fixture
def shot(tmp_path):
    design = tmp_path / "design"
    export = tmp_path / "exportoriginal"
    finish = tmp_path / "finish"
    dest = tmp_path / "frames"
    for folder in (design, export, finish):
        folder.mkdir()
    project = design / "original.blend"
    plan = design / "original.json"
    measured = design / "original-report.measured.json"
    report = design / "original-report.json"
    shader = tmp_path / "trace.metal"
    triangles = export / "tri.bin"
    project.write_bytes(b"project")
    plan.write_bytes(b"{}")
    measured.write_bytes(b"{}\n")
    triangles.write_bytes(bytes(range(128)))
    shader.write_bytes(b"shader")
    (tmp_path / "relay").write_bytes(b"native")
    write(
        report,
        {
            "passed": True,
            "frames_checked": 96,
            "blend_sha256": digest(project),
            "plan_sha256": digest(plan),
            "measured_sha256": digest(measured),
        },
    )
    write(
        export / "scene.json",
        {
            "project": digest(project),
            "triangles": digest(triangles),
            "objects": [{"offset": 0, "count": 1}],
            "sky": [0, 0, 0],
            "frames": [
                {"frame": i, "transforms": [[i] * 12], "camera": [0] * 16, "lights": [[1] * 16] * 4}
                for i in range(1, 97)
            ],
        },
    )
    lut = Image.new("RGB", (65 * 65, 65), (10, 20, 30))
    lut.putpixel((0, 1), (1, 2, 3))
    lut.save(finish / "agx.png")
    cli = [str(tmp_path), "original", str(dest), str(finish), str(shader)]
    return SimpleNamespace(
        root=tmp_path,
        dest=dest,
        finish=finish,
        shader=shader,
        report=report,
        cli=cli,
        args=[*cli, "--iterations", "5", "--height", "360", "--samples", "11", "--mode", "3"],
    )


def renderer(monkeypatch, selected=(1, 48, 96)):
    rows = [
        {
            "index": i,
            "device": "Mock",
            "wall_s": 1e-6,
            "gpu_s": 4e-7,
            "pose_s": 1e-7,
            "setup_s": 1e-6,
        }
        for i in range(1, len(selected) + 1)
    ]
    rgb = b"".join(bytes((f, 20, 30)) * (640 * 360) for f in selected)
    stub = SimpleNamespace(rows=rows, rgb=rgb, status=0)

    def launch(command, *, stdin, stdout, stderr):
        assert stdout == relay.subprocess.PIPE
        stub.command = command
        stub.packet = stdin.read()
        for row in stub.rows:
            stderr.write(json.dumps(row).encode() + b"\n")
        return nullcontext(SimpleNamespace(pid=32, stdout=io.BytesIO(stub.rgb)))

    cost = SimpleNamespace(ru_utime=0.002, ru_stime=0.001, ru_maxrss=512)
    monkeypatch.setattr(relay.subprocess, "Popen", launch)
    monkeypatch.setattr(relay.os, "wait4", lambda pid, flags: (pid, stub.status, cost))
    return stub


def test_stream_and_receipt(shot, monkeypatch):
    stub = renderer(monkeypatch)
    save = relay.save_frame
    second_done = Event()

    def out_of_order(dest, frame, size, rgb):
        if frame == 1:
            assert second_done.wait(5)
        result = save(dest, frame, size, rgb)
        if frame == 48:
            second_done.set()
        return result

    monkeypatch.setattr(relay, "save_frame", out_of_order)
    relay.main(shot.args)
    assert stub.command == [shot.root / "relay", shot.shader, "5"]
    assert struct.unpack_from("<9I", stub.packet) == (640, 360, 3, 1, 1, 11, 3, 37, 1)
    assert stub.packet[36:164] == bytes(range(128))
    for i, frame in enumerate((1, 48, 96)):
        assert struct.unpack_from("<12f", stub.packet, 164 + i * 384) == (frame,) * 12
    with Image.open(shot.finish / "agx.png") as lut:
        assert stub.packet[164 + 3 * 384 :] == lut.convert("RGBA").tobytes()

    scene, code = relay.inputs(shot.root, "original", shot.finish, shot.shader)
    r = read(shot.dest / "result.json")
    assert r["code"] == code
    assert set(code) == {"agx.png", "relay", "trace.metal", "original-report.json", "scene.json"}
    assert (r["project"], r["triangles"]) == (scene["project"], scene["triangles"])
    assert (r["backend"], r["iterations"], r["mode"], r["seed"], r["samples"]) == (
        "relay",
        5,
        3,
        37,
        11,
    )
    assert r["device"] == "Mock" and r["size"] == [640, 360]
    assert r["worker"]["cpu_s"] == 0.003 and r["worker"]["peak_rss_bytes"] == 512
    assert 0 < r["worker"]["wall_s"] <= r["wall_s"] - r["setup_s"]
    assert [w["worker"] for w in r["writes"]] == stub.rows
    assert [w["frame"] for w in r["writes"]] == r["frames"] == [1, 48, 96]
    for w in r["writes"]:
        path = shot.dest / f"frame_{w['frame']:04d}.png"
        assert w["sha256"] == digest(path)
        assert w["filter_s"] == 0 and 0 <= w["display_png_s"] <= r["wall_s"]
        with Image.open(path) as image:
            assert image.mode == "RGB" and image.size == (640, 360)
            assert image.getpixel((639, 359)) == (w["frame"], 20, 30)


def test_raw_full_settings(shot, monkeypatch):
    args = {}
    monkeypatch.setattr(relay, "run", lambda a: args.update(vars(a)))
    relay.main([*shot.cli, "--iterations", "0", "--frames", "full"])
    assert args["height"] == 1080 and args["iterations"] == 0
    assert relay.frames(args["frames"]) == list(range(1, 97))


def test_overlapping_writes(shot, monkeypatch):
    renderer(monkeypatch)
    # Start, setup complete, native start, native exit, final PNG complete.
    ticks = iter([0, 0.1, 0.125, 1, 1.125])
    monkeypatch.setattr(relay, "perf_counter", lambda: next(ticks))

    def save(dest, frame, size, rgb):
        return {"frame": frame, "sha256": "a" * 64, "filter_s": 0.0, "display_png_s": 0.5}

    monkeypatch.setattr(relay, "save_frame", save)
    relay.main(shot.args)
    result = read(shot.dest / "result.json")
    assert result["worker"]["wall_s"] == 0.875
    assert result["wall_s"] == 1.125 < sum(w["display_png_s"] for w in result["writes"])


@pytest.mark.parametrize(
    "option,value",
    [
        ("iterations", "6"),
        ("height", "720"),
        ("samples", "0"),
        ("samples", "257"),
        ("mode", "4"),
        ("seed", "-1"),
        ("seed", "2147483648"),
        ("frames", "48,1"),
    ],
)
def test_settings(shot, option, value):
    with pytest.raises((ValueError, SystemExit)):
        relay.main([*shot.args, "--" + option, value])
    assert not shot.dest.exists()


@pytest.mark.parametrize("bad", ["audit", "blend", "plan", "measured", "triangles", "table"])
def test_reject_bad_inputs(shot, bad):
    if bad == "audit":
        audit = read(shot.report)
        audit["frames_checked"] = 95
        shot.report.write_text(json.dumps(audit))
    elif bad == "table":
        Image.new("RGB", (65, 65)).save(shot.finish / "agx.png")
    else:
        filename = {
            "blend": "design/original.blend",
            "plan": "design/original.json",
            "measured": "design/original-report.measured.json",
            "triangles": "exportoriginal/tri.bin",
        }[bad]
        (shot.root / filename).write_bytes(b"changed")
    with pytest.raises(ValueError):
        relay.main(shot.args)
    assert not shot.dest.exists()


@pytest.mark.parametrize("bad", ["short", "extra", "exit", "row", "timing", "changed", "png"])
def test_no_receipt_on_failure(shot, monkeypatch, bad):
    stub = renderer(monkeypatch, [96])
    if bad == "short":
        stub.rgb = stub.rgb[:-1]
    elif bad == "extra":
        stub.rgb += b"!"
    elif bad == "exit":
        stub.status = 256
    elif bad == "row":
        stub.rows[0]["index"] = 96
    elif bad == "timing":
        stub.rows[0]["pose_s"] = 1.0
    else:
        save = relay.save_frame

        def during_write(*args):
            if bad == "png":
                raise OSError("PNG failed")
            shot.shader.write_bytes(b"changed")
            return save(*args)

        monkeypatch.setattr(relay, "save_frame", during_write)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        relay.main([*shot.args, "--frames", "96", "--iterations", "0"])
    assert stub.command[-1] == "0"
    assert not (shot.dest / "result.json").exists()
