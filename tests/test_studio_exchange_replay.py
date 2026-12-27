"""Protect owned work and exercise the sample-accurate fault with no private inputs."""

import hashlib
import json
import shutil
import struct
import wave

import pytest

from experiments.studio_exchange import replay


def test_untrusted_input_or_output_stops_before_blender(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "blender", lambda *a: pytest.fail("unexpected launch"))
    root = tmp_path / "owner"
    root.mkdir()
    (root / "Scene.blend").write_bytes(b"fixture")
    digest = hashlib.sha256(b"fixture").hexdigest()
    (root / "scene.json").write_text(json.dumps({"sha256": digest}))
    dest = tmp_path / "transfer"
    with pytest.raises(ValueError, match="identity"):
        replay.run("Iris", root, "0" * 64, dest, "blocked", approved_layers="0" * 64)
    assert not dest.exists()
    with pytest.raises(ValueError, match="outside"):
        replay.run("Iris", root, digest, root / "inside", "blocked", approved_layers="0" * 64)
    dest.mkdir()
    with pytest.raises(FileExistsError):
        replay.run("Iris", root, digest, dest, "blocked", approved_layers="0" * 64)
    assert not list(dest.iterdir())
    assert {p.name for p in root.iterdir()} == {"Scene.blend", "scene.json"}


def test_negative_roll_requires_a_picture_difference(tmp_path, monkeypatch):
    monkeypatch.setattr(replay.rehearse, "clocks", lambda *a: {"Original": [], "Revision": []})
    monkeypatch.setattr(replay.rehearse, "render", lambda *a: None)
    monkeypatch.setattr(replay.conform, "conform", lambda *a: {"passed": True})
    monkeypatch.setattr(replay, "late", lambda *a: {"passed": False, "max_rgb_error": 0})
    with pytest.raises(ValueError, match="wrong cut"):
        replay.editorial("Forge", tmp_path, tmp_path / "trial")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_delay_shifts_both_channels_exactly_once(tmp_path, monkeypatch):
    source = tmp_path / "original"
    source.mkdir()
    mix = source / "Mix.wav"
    attack = struct.pack("<hh", -9, 470)
    rest = struct.pack("<hh", 0, 0)
    with wave.open(str(mix), "wb") as stream:
        stream.setparams((2, 2, 48000, 0, "NONE", ""))
        stream.writeframes(rest * 20 + attack + rest * 719979)
    (source / "0001.png").write_bytes(b"unchanged")
    before = mix.read_bytes()

    def compare(film, name, handoff, shifted):
        assert (film, name) == ("Iris", "Original")
        assert (shifted / "0001.png").read_bytes() == b"unchanged"
        with wave.open(str(shifted / "Mix.wav"), "rb") as stream:
            assert stream.getparams()[:4] == (2, 2, 48000, 720000)
            assert stream.readframes(720000) == rest * 21 + attack + rest * 719978
        return "measured"

    monkeypatch.setattr(replay.conform, "conform", compare)
    assert replay.late("Iris", tmp_path, source) == "measured"
    assert mix.read_bytes() == before
    assert list(tmp_path.iterdir()) == [source]
