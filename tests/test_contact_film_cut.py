"""Synthetic timeline, WAV, PNG and publication controls. No Blender or project data."""

import importlib
import os
import struct
import wave
import zlib
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
cut = importlib.import_module("experiments.contact_film.cut")
delivery = importlib.import_module("experiments.iris.delivery")


@pytest.mark.parametrize("macro", [None, 1, 2, 28, 141, 142])
def test_each_live_frame_exactly_once_and_insert_precedes_macro(macro):
    expected = [f"//Live/{i:04}.png" for i in range(1, 143)]
    if macro is not None:
        expected[macro - 1 : macro - 1] = [f"//Insert/{i:04}.png" for i in range(1, 75)]
    assembled = []
    for _, folder, first, start, length in cut.clips(macro):
        assert start == len(assembled) + 1 and length > 0
        assembled.extend(f"//{folder}/{n:04}.png" for n in range(first, first + length))
    assert assembled == expected
    assert [cut.source_at(i, macro) for i in range(1, len(expected) + 1)] == expected


@pytest.mark.parametrize("macro", [True, -1, 0, 143, 2.5])
def test_reject_non_live_macro(macro):
    with pytest.raises(ValueError, match="Live frame"):
        cut.clips(macro)


def _png(depth=16, kind=2):
    def chunk(tag, payload):
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 2, depth, kind, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(2 * (1 + 4 * 6))))
        + chunk(b"IEND", b"")
    )


def _wav(path, values, rate=48000):
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, rate, 0, "NONE", "none"))
        out.writeframes(values.astype("<i2").tobytes())


@pytest.fixture
def project(tmp_path, monkeypatch):
    for key, value in {"WIDTH": 4, "HEIGHT": 2, "LIVE": 3, "INSERT": 2}.items():
        monkeypatch.setattr(cut, key, value)
    root = tmp_path.resolve() / "Cut folder"
    for folder, count in (("Live", 3), ("Insert", 2)):
        directory = root / folder
        directory.mkdir(parents=True)
        for index in range(1, count + 1):
            (directory / f"{index:04}.png").write_bytes(_png())
    stems = root / "Audio/Stems"
    stems.mkdir(parents=True)
    mix = np.zeros((10000, 2), dtype=np.int32)
    for i, name in enumerate((*cut.STEMS, "cam")):
        track = np.zeros_like(mix)
        track[i * 1500] = (123 + i, -501 - i)
        mix += track
        _wav(stems / f"{name}.wav", track)
    _wav(root / "Audio/Mix.wav", mix)
    return root


def _read(root):
    return cut.inputs(root, 5, (*cut.STEMS, "cam"))


def test_stereo_exact_sum_and_no_modular_overflow(project):
    assert _read(project).reshape(-1, 2)[7500].tolist() == [128, -506]
    # Wrapping int16 addition would accept this tampered mix.
    values = np.zeros((10000, 2), dtype=np.int32)
    values[0] = (16384, -16384)
    for name in (*cut.STEMS, "cam"):
        _wav(project / f"Audio/Stems/{name}.wav", values)
    _wav(project / "Audio/Mix.wav", 6 * values)
    with pytest.raises(ValueError, match="stem sum"):
        _read(project)


@pytest.mark.parametrize("frames,rate", [(9999, 48000), (10001, 48000), (10000, 44100)])
def test_each_stem_must_use_the_picture_clock(project, frames, rate):
    _wav(project / "Audio/Stems/cam.wav", np.zeros((frames, 2)), rate)
    with pytest.raises(ValueError, match="PCM16 clock"):
        _read(project)


@pytest.mark.parametrize("payload", [_png(8), _png(kind=6), _png()[:-1]])
def test_every_image_header_and_end_checked(project, payload):
    (project / "Live/0002.png").write_bytes(payload)
    with pytest.raises(ValueError, match="PNG"):
        _read(project)


@pytest.mark.parametrize("extra", [True, False])
def test_reject_sequence_holes_and_extra_frames(project, extra):
    if extra:
        (project / "Insert/0003.png").write_bytes(_png())
    else:
        (project / "Insert/0002.png").unlink()
    with pytest.raises(ValueError, match="frame set"):
        _read(project)


@pytest.mark.parametrize(
    "relative",
    [
        ".",
        "Audio",
        "Audio/Stems",
        "Insert",
        "Live/0001.png",
        "Audio/Mix.wav",
        "Audio/Stems/skin.wav",
    ],
)
def test_no_linked_inputs(project, relative):
    path = project / relative
    target = path.rename(project.parent / "elsewhere")
    path.symlink_to(target, target_is_directory=target.is_dir())
    with pytest.raises(ValueError, match="unsafe root|linked"):
        _read(project)


def test_hardlinks_are_rejected(project):
    os.link(project / "Audio/Stems/latch.wav", project.parent / "alias")
    with pytest.raises(ValueError, match="linked"):
        _read(project)


def test_native_float_proof_uses_sample_zero_both_channels_and_last_sample():
    reference = np.array([999, -100, 10000, -22120, 0, 1], dtype="<i2")
    values = reference.astype("<f4") / 32767
    payload = np.concatenate((values, np.ones(64, dtype="<f4"))).tobytes()
    riff = (
        b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 3, 2, 48000, 384000, 8, 32)
        + b"JUNK\1\0\0\0!\0data"
        + struct.pack("<I", len(payload))
        + payload
    )
    actual = cut.float_wave(b"RIFF" + struct.pack("<I", len(riff)) + riff)
    report = cut.compare_audio(actual, reference)
    assert report["pcm16_matches"] and report["extra_samples_per_channel"] == 32
    for altered in (np.roll(values, 2), values * 0.995, values.reshape(-1, 2)[:, ::-1].ravel()):
        assert not cut.compare_audio(altered, reference)["pcm16_matches"]
    values[-1] = 0
    assert not cut.compare_audio(values, reference)["pcm16_matches"]
    for changed in (values[:-2], np.append(actual, [0, 0]), np.append(values, 0)):
        with pytest.raises(ValueError, match="duration"):
            cut.compare_audio(changed, reference)


def _background():
    filepaths = SimpleNamespace(use_scripts_auto_execute=False)
    return SimpleNamespace(
        context=SimpleNamespace(preferences=SimpleNamespace(filepaths=filepaths))
    )


def test_bad_pin_and_existing_output_stop_before_blender(project):
    path = project / "Cut.blend"
    path.write_bytes(b"sentinel")
    with pytest.raises(ValueError, match="SHA256"):
        cut.run(_background(), project, 2, "0" * 64, delivery._publish)
    with pytest.raises(FileExistsError):
        cut.run(_background(), project, 2, None, delivery._publish)
    assert path.read_bytes() == b"sentinel"
    assert not list(project.glob(".cut-*"))


def test_no_clobber_if_destination_appears_during_verification(project, monkeypatch):
    path = project / "Cut.blend"
    monkeypatch.setattr(cut, "assemble", lambda bpy, stage, *args: stage.write_bytes(b"edit"))
    monkeypatch.setattr(cut, "reopen", lambda bpy, stage, pin: path.write_bytes(b"racer"))
    monkeypatch.setattr(cut, "check_edit", lambda *args: False)
    monkeypatch.setattr(cut, "mixdown", lambda *args: {"pcm16_matches": True})
    monkeypatch.setattr(cut, "probe_picture", lambda *args: [])
    with pytest.raises(FileExistsError):
        cut.run(_background(), project, 2, None, delivery._publish)
    assert path.read_bytes() == b"racer"
    assert not list(project.glob(".cut-*"))


@pytest.mark.parametrize(
    "change",
    [
        {"frame_offset_end": 1},
        {"frame_start": 2},
        {"frame_final_end": 216},
        {"mute": True},
        {"retiming_keys": [1]},
        {"modifiers": [1]},
        {"channel": 3},
    ],
)
def test_native_strip_must_remain_untrimmed_and_editable(change):
    strip = SimpleNamespace(
        type="SOUND",
        channel=2,
        mute=False,
        frame_start=1,
        frame_duration=216,
        frame_final_start=1,
        frame_final_end=217,
        frame_offset_start=0,
        frame_offset_end=0,
        animation_offset_start=0,
        animation_offset_end=0,
        modifiers=[],
        retiming_keys=[],
        lock=False,
    )
    cut.check_strip(strip, "SOUND", 2, 1, 216)
    vars(strip).update(change)
    with pytest.raises(ValueError, match="strip"):
        cut.check_strip(strip, "SOUND", 2, 1, 216)


def test_autoexec_and_linked_project_rejected_before_open(project):
    path = project / "Cut.blend"
    path.write_bytes(b"placeholder")
    pin = cut.digest(path)
    bpy = _background()
    bpy.context.preferences.filepaths.use_scripts_auto_execute = True
    with pytest.raises(ValueError, match="autoexec"):
        cut.reopen(bpy, path, pin)
    path.symlink_to(path.rename(project.parent / "alias"))
    with pytest.raises(ValueError, match="linked"):
        cut.reopen(_background(), path, pin)


@pytest.mark.parametrize("failure", ["timing", "levels"])
def test_retry_only_on_creation_then_read_only_verification(project, monkeypatch, failure):
    attempts = []

    def assemble(bpy, path, shots, count, stems, master):
        attempts.append(master)
        assert not path.exists()
        path.write_bytes(b"master" if master else b"stems")

    def mixdown(*args):
        # Probe scratch files must stay outside any published release.
        assert args[1].parent == (project.parent if (project / "Cut.blend").exists() else project)
        if len(attempts) == 1 and failure == "timing":
            raise cut.NativeMixError("short")
        return {"pcm16_matches": len(attempts) == 2}

    def reopen(bpy, path, pin):
        assert cut.digest(path) == pin

    monkeypatch.setattr(cut, "assemble", assemble)
    monkeypatch.setattr(cut, "reopen", reopen)
    monkeypatch.setattr(cut, "check_edit", lambda *args: attempts[-1])
    monkeypatch.setattr(cut, "mixdown", mixdown)
    monkeypatch.setattr(cut, "probe_picture", lambda *args: [])
    report = cut.run(_background(), project, 2, None, delivery._publish)
    assert attempts == [False, True] and report["audible"] == "master"
    path = project / "Cut.blend"
    assert path.read_bytes() == b"master"
    pin = report["sha256"]
    assert cut.run(_background(), project, 2, pin, None) == report
    monkeypatch.setattr(cut, "mixdown", lambda *args: {"pcm16_matches": False})
    with pytest.raises(ValueError, match="native mix"):
        cut.run(_background(), project, 2, pin, None)
    assert attempts == [False, True] and cut.digest(path) == pin


@pytest.mark.parametrize(
    "attr,change",
    [
        ("directory", "//../Live/"),
        ("blend_alpha", 0.5),
        ("use_reverse_frames", True),
        ("use_proxy", True),
        ("use_flip_y", True),
        ("color_multiply", 0.99),
        ("colorspace_settings", SimpleNamespace(name="sRGB")),
        ("elements", [SimpleNamespace(filename="0002.png")]),
    ],
)
def test_original_image_geometry_source_and_interpretation(attr, change):
    strip = SimpleNamespace(
        directory="//Live/",
        elements=[SimpleNamespace(filename="0001.png")],
        colorspace_settings=SimpleNamespace(name="Non-Color"),
        alpha_mode="STRAIGHT",
        blend_type="REPLACE",
        blend_alpha=1,
        color_multiply=1,
        color_saturation=1,
        transform=SimpleNamespace(scale_x=1, scale_y=1, offset_x=0, offset_y=0, rotation=0),
        crop=SimpleNamespace(min_x=0, max_x=0, min_y=0, max_y=0),
        use_proxy=False,
        use_reverse_frames=False,
        use_flip_x=False,
        use_flip_y=False,
        use_deinterlace=False,
        use_multiview=False,
        strobe=0,
        multiply_alpha=False,
    )
    cut.check_picture(strip, "Live", 1, 1)
    setattr(strip, attr, change)
    with pytest.raises(ValueError, match="image"):
        cut.check_picture(strip, "Live", 1, 1)
