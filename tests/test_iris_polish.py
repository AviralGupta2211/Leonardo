"""Test isolation of the aperture relight and a sample-addressed mix change."""

import hashlib
import json
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

from experiments.iris import balance, candidate, finish, flag, flag_take, foley, linked, polish


def test_receiver_partition():
    def obj(name, kind="MESH"):
        return SimpleNamespace(name=name, type=kind)

    group = SimpleNamespace(
        objects=[
            obj("Crown"),
            obj("Crown.001"),
            obj("Crown.002"),
            obj("Crown trim"),
            obj("Blade"),
            obj("Camera", "CAMERA"),
        ]
    )
    glass, solid = linked.groups(group)
    assert glass == {"Crown", "Crown.001", "Crown.002"} and solid == {"Blade", "Crown trim"}
    group.objects.pop(0)
    with pytest.raises(ValueError, match="crowns"):
        linked.groups(group)


def test_silent_window_or_crossing_rejected():
    samples = np.zeros((720000, 2), dtype=np.int32)
    with pytest.raises(ValueError, match="isolated"):
        balance.reduce_level("Mount.wav", samples)
    samples[419999:420002] = 1500
    with pytest.raises(ValueError, match="isolated"):
        balance.reduce_level("Mount.wav", samples)


def test_write_and_read_mix(tmp_path):
    source, target = tmp_path / "Source", tmp_path / "Changed"
    foley.make_audio(source)
    approved = finish.sha(source / "Mix.wav")
    data = balance.mix(source, approved, target)
    assert data["sample_frames_changed"] > 0 and data["peak"] < 32767
    assert finish.sha(source / "Mix.wav") == approved
    for name in ("Air.wav", "Blades.wav", "Focus.wav", "sound.json"):
        assert finish.sha(source / name) == finish.sha(target / name)
    a = finish.pcm(source / "Contacts.wav")
    b = finish.pcm(target / "Contacts.wav")
    assert np.array_equal(b[238000:496000], a[238000:496000])
    assert np.array_equal(b[214000], np.rint(a[214000] * 10 ** (-2 / 20)))
    assert np.array_equal(b[496000], np.rint(a[496000] * 10 ** (-4 / 20)))
    assert np.array_equal(
        finish.pcm(target / "Mix.wav"), sum(finish.pcm(target / s) for s in foley._STEMS)
    )
    with pytest.raises(ValueError, match="fresh"):
        balance.mix(source, approved, target)
    with pytest.raises(ValueError, match="different mix"):
        balance.mix(source, "wrong", tmp_path / "Other")
    with pytest.raises(ValueError, match="fresh"):
        balance.mix(source, approved, source / "Inside")
    with (source / "Mix.wav").open("r+b") as file:
        file.seek(-4, 2)
        file.write(b"test")
    with pytest.raises(ValueError, match="sum"):
        balance.mix(source, finish.sha(source / "Mix.wav"), tmp_path / "New")
    assert not (tmp_path / "New").exists()


def test_aperture_wav_uses_shot_three(tmp_path):
    src, dst = tmp_path / "Mix.wav", tmp_path / "Part.wav"
    seq = np.arange(1440000).reshape(-1, 2).astype("<i2")
    foley._write(src, (seq.astype(np.int32) % 30001) - 15000)
    src_samples = finish.pcm(src).astype("<i2")
    checksum = flag_take.mix_trim(src, dst)
    fragment = src_samples[264000:408000]
    assert checksum == hashlib.sha256(fragment.tobytes()).hexdigest()
    with wave.open(str(dst), "rb") as cut:
        assert cut.getnframes() == 144000
    assert np.array_equal(finish.pcm(dst), fragment)


def test_alternate_confined_to_light_pass(tmp_path, monkeypatch):
    def fake_plate(path, *_):
        return np.array([int(path.stem)], dtype=np.uint16)

    monkeypatch.setattr(finish, "decoded", fake_plate)
    original = [hashlib.sha256(fake_plate(Path(str(f)))).hexdigest() for f in finish.FRAMES]
    digest = candidate._digest(original)
    after = original.copy()
    for f in flag.AFFECTED:
        after[f - 1] = "new"
    assert polish.difference(tmp_path, digest, after) == list(flag.AFFECTED)
    with pytest.raises(ValueError, match="stale"):
        polish.difference(tmp_path, "stale", after)
    after[147] = "wrong"
    with pytest.raises(ValueError, match="pilot"):
        polish.difference(tmp_path, digest, after)
    with pytest.raises(ValueError, match="pilot"):
        polish.difference(tmp_path, digest, original)


def test_light_trial_frame_numbers(tmp_path):
    control, patch = {}, {}
    for f in flag_take.SHOT:
        original = tmp_path / f"{f}.txt"
        original.write_text(str(f))
        control[f] = (original, finish.sha(original), 1)
        if f in flag.AFFECTED:
            altered = tmp_path / f"{f}.new"
            altered.write_text(f"+{f}")
            patch[f] = (altered, finish.sha(altered), 1)
    items = flag_take.sequence(tmp_path / "Clip", control, patch)
    assert len(items) == 72
    for f, file in items.items():
        assert file.name == f"{f - 132:04}.png"
        assert file.read_text() == (f"+{f}" if f in flag.AFFECTED else str(f))
    patch[168][0].write_text("drift")
    with pytest.raises(ValueError, match="drift"):
        flag_take.sequence(tmp_path / "Other", control, patch)


@pytest.mark.parametrize("fault", ["wrong", "owner", "failed", "incomplete", "good"])
def test_pins_and_trial_required(tmp_path, monkeypatch, fault):
    a, b = tmp_path / "report.json", tmp_path / "proof.json"
    a.write_text(
        json.dumps(
            {
                "sources_preserved": True,
                "alternate": {"owner": "abc"},
                "media": "m",
                "picture_files": "p",
                "project": "j",
            }
        )
    )
    b.write_text(
        json.dumps(
            {
                "pilot": {"met_target": True, "owner": "abc" if fault != "owner" else "other"},
                "aperture_ok": fault != "failed",
                "exposures": len(flag.AFFECTED),
                "offset_pictures": {
                    str(f): "xyz" for f in flag.AFFECTED if not (fault == "incomplete" and f == 151)
                },
                "control_pictures": {str(f): "src" for f in flag_take.SHOT},
            }
        )
    )
    monkeypatch.setattr(polish.edit, "media", lambda _: (None, None, "m"))
    monkeypatch.setattr(finish, "picture_digest", lambda _: "p")
    monkeypatch.setattr(polish, "sha", lambda x: "j" if x.suffix == ".blend" else finish.sha(x))
    args = tmp_path, finish.sha(a), tmp_path, finish.sha(b) if fault != "wrong" else "bad"
    if fault == "good":
        assert polish.inputs(*args)[1]["aperture_ok"]
    else:
        with pytest.raises(ValueError, match="input|pin|compatible|incomplete"):
            polish.inputs(*args)
