"""Decode the actual prints independently of the renderer. No device or Blender required."""

import hashlib
import importlib
import json
import shutil
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
audio = importlib.import_module("experiments.after_rain.acoustics")


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    folder = tmp_path_factory.mktemp("air") / "original"
    return folder, audio.write(folder)


def _read(path):
    with wave.open(str(path), "rb") as wav:
        assert wav.getparams()[:5] == (2, 2, 48_000, 480_000, "NONE")
        return np.frombuffer(wav.readframes(480_000), "<i2").reshape(480_000, 2).astype("i")


def _check(folder, score):
    assert json.loads((folder / "score.json").read_text()) == score
    for path, digest in score["sha256"].items():
        assert hashlib.sha256((folder / path).read_bytes()).hexdigest() == digest
    tracks = {key: _read(folder / path) for key, path in score["stems"].items()}
    master = _read(folder / "Mix.wav")
    np.testing.assert_array_equal(master, sum(tracks.values()))
    return tracks, master


def test_print_balance_and_cues(original):
    folder, score = original
    tracks, master = _check(folder, score)
    assert set(tracks) == {"canopy", "drops", "pass", "reveal", "pushes", "recovery"}
    assert -22 <= score["levels"]["mix"]["integrated_lufs_estimate"] <= -19
    assert 0.2 < np.corrcoef(master.T)[0, 1] < 0.95
    for track in [master, *tracks.values()]:
        assert 0 < abs(track).max() < 26_000
        assert abs(track.mean(axis=0)).max() < 0.5
        assert not track[:480].any() and not track[-2000:].any()
    # Read energy in delivered frames. The three wing pushes should recede.
    peaks = []
    for cue in score["cues"]:
        first, accent, last = cue["frames"]
        assert cue["accent_sample"] == (accent - 1) * 2000
        assert (cue["start_sample"], cue["stop_sample"]) == ((first - 1) * 2000, last * 2000)
        part = tracks[cue["stem"]][cue["start_sample"] : cue["stop_sample"]]
        energy = np.square(part, dtype=float).reshape(-1, 4000).mean(axis=1)
        assert cue["highest_rms_frame"] == first + energy.argmax()
        assert energy.max() > 0 and abs(first + energy.argmax() - accent) <= 3
        if cue["stem"] == "pushes":
            peaks.append(energy.max())
    assert len(peaks) == 3 and peaks[0] > peaks[1] > peaks[2]
    assert not tracks["pushes"][230 * 2000 :].any()


def test_move_brush_independently(original):
    source, info = original
    dest = source.with_name("later")
    moved = audio.write(dest, timings={"pass": (74, 86, 98)})
    tracks, _ = _check(dest, moved)
    brush = _read(source / info["stems"]["pass"])
    np.testing.assert_array_equal(tracks["pass"], np.roll(brush, 8000, axis=0))
    changed = {p for p, digest in info["sha256"].items() if moved["sha256"][p] != digest}
    assert changed == {"Stems/pass.wav", "Mix.wav"}


def test_gain_and_exact_undo_after_relocation(original, tmp_path):
    owner, info = original
    source = shutil.copytree(owner, tmp_path / "moved")
    dest = tmp_path / "quieter"
    result = audio.remix(source, dest, {"drops": -4.5})
    tracks, _ = _check(dest, result)
    drops = _read(source / "Stems/drops.wav")
    np.testing.assert_array_equal(tracks["drops"], np.rint(drops * 10 ** (-4.5 / 20)))
    changed = {p for p, digest in info["sha256"].items() if result["sha256"][p] != digest}
    assert changed == {"Stems/drops.wav", "Mix.wav"}
    undo = tmp_path / "undo"
    restored = audio.remix(source, undo, {})
    assert restored["sha256"] == info["sha256"]
    _check(undo, restored)
    _check(source, info)
    with pytest.raises(ValueError):
        audio.remix(dest, tmp_path / "chained", {})


def test_invalid_edits_and_existing_output(original):
    source, _ = original
    dest = source.with_name("invalid")
    for frames in [(0, 2, 3), (2, 2, 3), (True, 2, 3), (2, 4, 241), (182, 186, 191)]:
        with pytest.raises(ValueError):
            audio.write(dest, timings={"push_2": frames})
    for gains in ({"unknown": 1}, {"drops": False}, {"drops": float("nan")}, {"pushes": 12}):
        with pytest.raises(ValueError):
            audio.remix(source, dest, gains)
    # All stems individually fit the reserve here. Their sum does not.
    with pytest.raises(ValueError, match="headroom"):
        audio.remix(source, dest, {"pushes": 3.6, "canopy": 4.9, "recovery": 3})
    assert not dest.exists()
    dest.mkdir()
    with pytest.raises(FileExistsError):
        audio.write(dest)
    with pytest.raises(FileExistsError):
        audio.remix(source, dest, {})
    assert not list(dest.iterdir())


def test_untrusted_or_partial_source(original, tmp_path):
    owner, _ = original
    source = shutil.copytree(owner, tmp_path / "copy")
    dest = tmp_path / "rejected"
    with pytest.raises(ValueError, match="sibling"):
        audio.remix(source, source / "nested", {})
    with pytest.raises(ValueError, match="sibling"):
        audio.remix(source, source / "child/../../alias", {})
    assert not (source / "child").exists()
    score = source / "score.json"
    data = score.read_bytes()
    score.write_bytes(data.replace(b"Stems/pass.wav", b"../outside.wav"))
    with pytest.raises(ValueError):
        audio.remix(source, dest, {})
    score.write_bytes(data)
    stem = source / "Stems/pass.wav"
    pcm = stem.read_bytes()
    stem.write_bytes(pcm[:-1] + b"\x01")
    with pytest.raises(ValueError):
        audio.remix(source, dest, {})
    stem.write_bytes(pcm[:-1])
    with pytest.raises(ValueError):
        audio.remix(source, dest, {})
    stem.unlink()
    stem.symlink_to(owner / "Stems/pass.wav")
    with pytest.raises(ValueError):
        audio.remix(source, dest, {})
    assert not dest.exists()


def test_interrupted_publish_unwinds(original, monkeypatch):
    source, _ = original
    dest = source.with_name("interrupted")
    real_open = Path.open

    def fail_master(path, *args, **kwargs):
        if path == dest / "Mix.wav":
            raise OSError("interrupted")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_master)
    with pytest.raises(OSError, match="interrupted"):
        audio.remix(source, dest, {})
    assert not dest.exists()
