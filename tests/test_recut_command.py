"""Tiny 24 fps production. The second camera has four frames of overlap."""

import hashlib
import json
import shutil
import struct
import sys
import wave

import pytest
from PIL import Image

from leonardo import cli

pytest.importorskip("numpy")
pytest.importorskip("cv2")


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def seal(root):
    manifest = root / "Manifest.json"
    files = {
        p.relative_to(root).as_posix(): sha(p)
        for p in root.rglob("*")
        if p.is_file() and p != manifest
    }
    manifest.write_text(json.dumps(files))
    return sha(manifest)


@pytest.fixture
def package(tmp_path):
    root = tmp_path.resolve() / "Test 4% reel"
    (root / "Sound").mkdir(parents=True)
    with wave.open(str(root / "Sound/Mix.wav"), "wb") as f:
        f.setparams((2, 2, 48000, 0, "NONE", ""))
        f.writeframes(b"\0" * 8_000 + b"\x05\x01\x04\x02" * 22000)
    clips = []
    for i, a, b in [(1, 1, 8), (2, 5, 12)]:
        folder = f"Shots/{i:02}"
        (root / folder).mkdir(parents=True)
        clips.append({"name": f"View {i}", "folder": folder, "first": a, "last": b})
        for frame in range(a, b + 1):
            path = root / folder / f"{frame:04}.png"
            Image.new("RGB", (64, 36), (i * 78, frame * 10, 42)).save(path)
    plan = {
        "film": "Counter",
        "size": [64, 36],
        "fps": 24,
        "frames": 12,
        "cuts": [1, 6],
        "revised": [1, 8],
        "shots": clips,
        "audio": ["Mix.wav"],
        "title": None,
    }
    (root / "Plan.json").write_text(json.dumps(plan))
    return root, seal(root)


@pytest.fixture
def execute(monkeypatch, capsys):
    def call(package, *args, refuse=False):
        root, h = package
        monkeypatch.setattr(
            sys, "argv", ["leonardo", "recut", str(root), "--sha256", h, *map(str, args)]
        )
        with pytest.raises(SystemExit) as exc:
            cli.main()
        output = capsys.readouterr()
        assert exc.value.code == (2 if refuse else 0), output.err
        if refuse:
            assert "error:" in output.err
            return output.err
        return json.loads(output.out)

    return call


@pytest.mark.parametrize("order", [("locked", "loose"), ("loose", "locked")])
def test_directions_never_replace_each_other(package, execute, order):
    root, _ = package
    paths = {k: root.parent / f"{k}.json" for k in order}
    paths["locked"].write_text('{"lock":[6]}')
    paths["loose"].write_text('{"start":[[2,7]]}')
    dest = root.parent / "dropped-lock"
    result = execute(
        package,
        "--direction",
        paths[order[0]],
        "--repair",
        f"--direction={paths[order[1]]}",
        "--out",
        dest,
        refuse=True,
    )
    assert "--direction may be supplied only once" in result and not dest.exists()


@pytest.mark.parametrize(
    "args",
    [
        ["--sha256", "a" * 64],
        ["--out", "A", "--out", "B"],
        ["--undo", "A", "a", "--undo", "B", "b"],
        ["--verify", "A", "a", "--verify", "B", "b"],
    ],
)
def test_single_use_flags(package, execute, args):
    assert "only once" in execute(package, *args, refuse=True)


def test_case_alias_keeps_source_intact(package, execute):
    root, _ = package
    alias = root.with_name(root.name.swapcase())
    if alias.exists() and not alias.samefile(root):
        pytest.skip("An unrelated path occupies the case alias")
    target = alias / "Shots/01/New"
    execute(package, "--out", target, refuse=True)
    assert not target.exists()
    assert execute(package)["changed_frames"] == 0


def test_roll_reopen_and_undo(package, execute):
    root, h = package
    out = root.parent / "Recut"
    decision = root.parent / "direction.json"
    decision.write_text('{"cue":[[2,14370]],"lock":[4,11]}')
    dry = execute(package, "--direction", decision)
    assert dry["dry_run"] and dry["starts"] == [1, 8]
    assert dry["cue_offsets_samples"] == [[2, -370]]
    result = execute(package, "--direction", decision, "--out", out)
    assert result["changed"] == [[6, 7, 2, 1]]
    assert result["plate_copies"] == 12
    key = result["receipt"]
    assert execute(package, "--verify", out, key)["verified"] == key
    assert execute(package, "--verify", out, "1" * 64, refuse=True)
    assert execute(package, "--out", out, refuse=True)
    undo = root.parent / "Undo"
    back = execute(package, "--undo", out / "Recut.json", key, "--out", undo)
    assert back["starts"] == [1, 6] and back["changed"] == [[6, 7, 1, 2]]
    for frame in range(1, 13):
        picture = f"{frame:04}.png"
        chosen = root / ("Shots/01" if frame < 6 else "Shots/02") / picture
        approved = sha(chosen)
        assert sha(undo / "Pictures" / picture) == approved
        assert (sha(out / "Pictures" / picture) != approved) == (6 <= frame <= 7)
    assert sha(undo / "Mix.wav") == sha(out / "Mix.wav") == sha(root / "Sound/Mix.wav")
    assert sha(root / "Manifest.json") == h
    for target in (out / "Restored", out / "Pictures" / "Nested"):
        execute(package, "--undo", out / "Recut.json", key, "--out", target, refuse=True)
        assert not target.exists()
    assert execute(package, "--verify", out, key)["verified"] == key
    (out / "Pictures/0001.png").write_bytes(b"damage")
    assert "Picture changed" in execute(package, "--verify", out, key, refuse=True)


@pytest.mark.parametrize("entry", ["Shots/01/0001.png", "Sound/Mix.wav"])
def test_swap_after_preflight_is_detected_before_use(package, execute, monkeypatch, entry):
    from leonardo.recut import solve

    root, _ = package
    original = solve.solve

    def interrupted(*args):
        result = original(*args)
        (root / entry).write_bytes(b"changed while the editor was open")
        return result

    monkeypatch.setattr(solve, "solve", interrupted)
    out = root.parent / "interrupted"
    execute(package, "--out", out, "--review", refuse=True)
    assert not (out / "Review.mp4").exists() and not (out / "Recut.json").exists()


def test_repair_only_when_asked(package, execute):
    root, _ = package
    Image.new("RGB", (64, 36)).save(root / "Shots/02/0006.png")
    shutil.copyfile(root / "Shots/01/0005.png", root / "Shots/01/0007.png")
    new = (root, seal(root))
    assert execute(new)["starts"] == [1, 6]
    fix = execute(new, "--repair")
    assert fix["findings"] == [{"shot": 2, "frame": 6, "kind": "black"}]
    assert fix["starts"] == [1, 7]
    assert execute(new, "--repair", "--allow", 2, 6, 6)["starts"] == [1, 6]
    instruction = root.parent / "keep.json"
    instruction.write_text('{"lock":[6]}')
    failed = root.parent / "failed"
    execute(new, "--repair", "--direction", instruction, "--out", failed, refuse=True)
    assert not failed.exists()


def test_refuse_to_write_over_sources_or_omit_a_condition(package, execute):
    root, _ = package
    execute(package, "--out", root / "nested", refuse=True)
    assert not (root / "nested").exists()
    request = root.parent / "duplicate.json"
    request.write_text('{"start":[[2,5]],"start":[]}')
    assert "Duplicate" in execute(package, "--direction", request, refuse=True)
    assert execute(package, "--review", refuse=True)
    assert execute(package, "--allow", 1, 1, 3, refuse=True)


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg"
)
@pytest.mark.parametrize("cues", [False, True])
def test_review_movie_round_trip(package, execute, cues):
    if cues:
        wav = package[0] / "Sound/Mix.wav"
        data = wav.read_bytes()
        point = struct.pack("<II4sIII", 1, 0, b"data", 0, 0, 6000)
        chunk = struct.pack("<4sII", b"cue ", 28, 1) + point
        name = b"REEL_MARKER\x00"
        label = struct.pack("<4sII", b"labl", 4 + len(name), 1) + name
        chunk += struct.pack("<4sI4s", b"LIST", 4 + len(label), b"adtl") + label
        wav.write_bytes(b"RIFF" + struct.pack("<I", len(data) + len(chunk) - 8) + data[8:] + chunk)
        package = (package[0], seal(package[0]))
    out = package[0].parent / "New 2% reel"
    receipt = execute(package, "--out", out, "--review")
    assert (out / "Review.mp4").stat().st_size > 0
    if cues:
        assert name in (out / "Mix.wav").read_bytes()
        assert name not in (out / "Review.mp4").read_bytes()
    key = receipt["receipt"]
    assert execute(package, "--verify", out, key)["verified"] == key
    (out / "Review.mp4").write_bytes(b"altered")
    assert "Review changed" in execute(package, "--verify", out, key, refuse=True)
