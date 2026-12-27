"""Decode the Iris stems independently of the synthesis and its timeline constants."""

import json
import shutil
import subprocess
import wave

import pytest


@pytest.fixture(scope="module")
def take(tmp_path_factory):
    np = pytest.importorskip("numpy")
    from experiments.iris.foley import make_audio

    root = tmp_path_factory.mktemp("iris") / "sound"
    info = make_audio(root)
    assert json.loads((root / "sound.json").read_text()) == info
    assert info["mix"] == "Mix.wav"
    assert 3 <= len(info["stems"]) <= 5
    assert {p.name for p in root.iterdir()} == {"sound.json", "Mix.wav", *info["stems"]}
    tracks = {}
    for name in ["Mix.wav", *info["stems"]]:
        with wave.open(str(root / name), "rb") as wav:
            assert wav.getparams()[:5] == (2, 2, 48_000, 720_000, "NONE")
            pcm = np.frombuffer(wav.readframes(720_000), dtype="<i2").reshape(720_000, 2)
        tracks[name] = pcm.astype(np.int32)
    return root, info, tracks


def test_editable_stereo_mix(take):
    import numpy as np

    _, info, tracks = take
    mix = tracks["Mix.wav"]
    assert np.array_equal(mix, sum(tracks[name] for name in info["stems"]))
    for samples in tracks.values():
        assert 0 < np.max(np.abs(samples)) < 27_000
        assert not np.array_equal(samples[:, 0], samples[:, 1])
        assert np.max(np.abs(samples.mean(axis=0))) < 1
    assert not mix[:100].any() and not mix[-100:].any()
    assert mix[:4800].std() < mix[48_000:72_000].std() / 10
    assert mix[-4800:].std() < mix[-96_000:-72_000].std() / 10


def test_onsets_in_stems_and_final_mix(take):
    import numpy as np

    _, info, tracks = take
    mix = tracks["Mix.wav"]
    frames = {"rotor": 71, "latch": 108, "close": 168, "open": 192, "lock": 249}
    assert [(e["name"], e["frame"]) for e in info["events"]] == list(frames.items())
    attack = {}
    for event in info["events"]:
        name = event["name"]
        n = (frames[name] - 1) * 2000
        assert event["sample"] == n
        stem = tracks[event["stem"]]
        assert not stem[n - 2000 : n].any()
        assert np.all(np.abs(stem[n]) > 2000)
        # The strongest edge within a frame either way must land on the mark in both ears.
        edges = np.abs(np.diff(mix[n - 2001 : n + 2000], axis=0))
        assert np.all(edges.argmax(axis=0) == 2000)
        attack[name] = mix[n : n + 2000].std()
        assert attack[name] > 4 * mix[n - 2000 : n].std()
    assert attack["lock"] > attack["latch"] > attack["close"] > attack["open"] > attack["rotor"]


def test_refuse_existing_and_replay(take, tmp_path):
    from experiments.iris.foley import make_audio

    root, info, _ = take
    empty = tmp_path / "empty"
    empty.mkdir()
    existing = tmp_path / "approved"
    existing.mkdir()
    sentinel = existing / "Mix.wav"
    sentinel.write_bytes(b"approved take")
    alias = tmp_path / "alias"
    alias.symlink_to(existing, target_is_directory=True)
    for occupied in (root, empty, existing, alias, sentinel):
        with pytest.raises(FileExistsError):
            make_audio(occupied)
    assert not list(empty.iterdir())
    assert list(existing.iterdir()) == [sentinel]
    assert sentinel.read_bytes() == b"approved take"
    other = tmp_path / "replay"
    assert make_audio(other) == info
    for path in root.iterdir():
        assert path.read_bytes() == (other / path.name).read_bytes()


def test_delivery_levels(take):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg needed for true peak and integrated loudness")
    root, _, _ = take
    result = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-nostats",
            "-i",
            str(root / "Mix.wav"),
            "-af",
            "loudnorm=I=-19:TP=-1.5:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    meter = json.loads(result.stderr[result.stderr.rindex("{") : result.stderr.rindex("}") + 1])
    assert -20 <= float(meter["input_i"]) <= -18
    assert float(meter["input_tp"]) <= -1.5
