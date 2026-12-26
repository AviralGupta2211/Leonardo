"""Exercise the native packet, capture replay and history diagnostic entirely on CPU."""

import json
import struct
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image

from experiments import alloy_transfer, fusion_shader, lobe_control, lobe_run, lobe_shader
from experiments.halo_run import digest, write
from experiments.lathe_record import read


@pytest.fixture
def fusion(tmp_path, monkeypatch):
    path = tmp_path / "build/fusion.metal"
    path.parent.mkdir()
    program = fusion_shader.source(alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode())
    path.write_bytes(program)
    monkeypatch.setattr(lobe_shader, "FUSION", digest(path))
    return program


def test_history_is_applied_only_after_lamp_and_sky_arrivals(fusion):
    source = lobe_shader.source
    assert source(fusion, "deep") == source(fusion, "full") == fusion
    assert source(fusion, "two") == source(fusion, "budget")
    words = [source(fusion, "word", w) for w in range(8)]
    # Independent pin from both native control sets, omitting only the private ring table.
    pin = sha256()
    for program in [source(fusion, "identity"), source(fusion, "budget"), *words]:
        prefix, rest = program.split(b"constant half ringTable[16384]={\n")
        pin.update(prefix + rest.split(b"\n};\n", 1)[1])
    assert pin.hexdigest() == "2e2cfa1543ce227e3fe029b075d2ff5c09dc0f21a757799d456313303a8d1b5f"
    for trace in [source(fusion, "two"), *words]:
        cut = trace.index(b"if(all(T==0.0f))")
        assert trace.index(b"L+=T*k;") < trace.index(b"return L+T*shot") < cut
        assert cut < trace.index(b"L+=T*r.xyz*k;") < trace.index(b"T*=r.xyz/r.w;")
    for arm, word in [("word", True), ("word", -1), ("word", 8), ("budget", 1)]:
        with pytest.raises(ValueError):
            source(fusion, arm, word)


@pytest.mark.parametrize("arm,word,mode,capture", [("word", 5, 3, True), ("two", 0, 2, False)])
def test_packet_and_corruption(tmp_path, monkeypatch, fusion, arm, word, mode, capture):
    root = Path(__file__).resolve().parents[1] / "evidence"
    sample = read(root / "167-lobes/lobe-study.json")["runs"][0]["receipt"]
    relay = lobe_run.relay_run
    build, dest = tmp_path / "build", tmp_path / "trial"
    hero = build / "hero"
    design, export = hero / "design", hero / "exportoriginal"
    design.mkdir(parents=True)
    export.mkdir()
    (design / "original.blend").write_bytes(b"fixture")
    project = digest(design / "original.blend")
    audit = {"blend_sha256": project, "passed": True, "frames_checked": 96}
    write(design / "original-report.json", audit)
    (export / "tri.bin").write_bytes(bytes(128))
    pose = {"camera": [0] * 16, "transforms": [[0] * 12], "lights": [[0] * 16] * 4}
    scene = {
        "project": project,
        "triangles": digest(export / "tri.bin"),
        "sky": [0] * 3,
        "objects": [{"offset": 0, "count": 1}],
        "frames": [{"frame": f, **pose} for f in range(1, 97)],
    }
    write(export / "scene.json", scene)
    Image.new("RGB", (65**2, 65)).save(tmp_path / "agx.png")
    (hero / "relay").write_bytes(b"fixture")
    (build / "continuation.mm").write_bytes(lobe_run.continuation_native.worker())
    meta = read(root / "160-transport/build.json")
    meta["sha256"].update({"relay": digest(hero / "relay"), "fusion.metal": lobe_shader.FUSION})
    write(build / "build.json", meta)
    monkeypatch.setattr(lobe_run.continuation_verify, "pinned", lambda *_: None)
    monkeypatch.setattr(lobe_run, "perf_counter", iter([0, 1, 6]).__next__)

    def render(command, inp, log, folder, size, chosen):
        assert command == [hero / "relay", dest / "trace.metal", "2"] + ([dest] if capture else [])
        assert struct.unpack("<8I", inp.read(32)) == (640, 360, 1, 1, 1, 8, mode, 271)
        assert chosen == [48] and size == (640, 360)
        w = relay.save_frame(folder, 48, size, bytes(640 * 360 * 3))
        w["worker"] = sample["writes"][0]["worker"]
        if capture:
            (folder / "probe-1.f32").write_bytes(bytes(640 * 360 * 24))
        return [w], sample["worker"]

    monkeypatch.setattr(relay, "render", render)
    args = (tmp_path, tmp_path, "trial")
    config = {"policy": arm, "word": word, "capture": capture}
    config.update(seed=271, samples=8, selected="48", height=360)
    receipt = lobe_run.run(*args, **config)
    assert lobe_run.receipt(*args, **config) == receipt
    w = receipt["writes"][0]
    for obj, key, value in (
        (receipt, "size", [640.0, 360]),
        (receipt, "frames", [48.0]),
        (w, "frame", 48.0),
        (w["worker"], "index", True),
    ):
        saved = obj[key]
        obj[key] = value
        (dest / "result.json").write_text(json.dumps(receipt))
        with pytest.raises(ValueError):
            lobe_run.receipt(*args, **config)
        obj[key] = saved
    (dest / "result.json").write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="condition"):
        lobe_run.receipt(*args, **{**config, "seed": 37})
    probe = dest / "probe-1.f32"
    for path in [dest / "trace.metal", dest / "frame_0048.png", hero / "relay", probe]:
        blob = path.read_bytes() if path.exists() else b""
        path.write_bytes(b"!" + blob[1:])
        with pytest.raises(ValueError):
            lobe_run.receipt(*args, **config)
        path.write_bytes(blob)


def test_word_mean_signed_detail_and_float32_boundary():
    np = pytest.importorskip("numpy")

    def planes(x):
        return np.array([[x, 0, 1024 * x], [-1, 0.5, 3]], dtype="<f4")

    # D=(1,2,4), G=(1,1,1). Only words 1, 2 and 4 can shade after three scatters.
    deep, compact = planes(2 * 3 * 5), planes(1 + 2 + 4)
    words = [planes(8 * x) for x in (0, 1, 2, 0, 4, 0, 0, 0)]
    compare = lobe_control.compare
    assert compare(deep, deep.copy(), compact, words)["changed_channels"] == 2
    compact[0, 1] = 32 * 2**-23
    assert compare(deep, deep, compact, words)["max_scaled"] == 32 * 2**-23
    compact[0, 1] = 33 * 2**-23
    with pytest.raises(ValueError, match="Aggregate"):
        compare(deep, deep, compact, words)
    compact[0, 1] = 0
    for plane, index, value in [(1, 0, 1), (0, 1, np.nan), (0, 2, 0)]:
        damaged = words[1].copy()
        damaged[plane, index] = value
        with pytest.raises(ValueError):
            compare(deep, deep, compact, [words[0], damaged, *words[2:]])
