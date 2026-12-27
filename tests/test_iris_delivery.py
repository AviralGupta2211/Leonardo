"""Small, CPU-only Iris controls with 16-bit RGB inputs and original stereo transients."""

import json
import shutil
import struct
import wave
import zlib

import pytest

from experiments.iris import delivery

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="requires FFmpeg"
)
SIZE = (96, 64)
COUNT = 7


def _chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


@pytest.fixture
def sources(tmp_path):
    np = pytest.importorskip("numpy")
    frames = tmp_path / "frames"
    frames.mkdir()
    w, h = SIZE
    header = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0))
    y, x = np.indices((h, w))
    for index, shift in enumerate([0, 0, 1, 24, 24, 48, 70], 1):
        rgb = np.stack((x * 396 + shift * 310, y * 640, 48000 - x * 250), axis=2)
        rgb[16:36, shift : shift + 14] = [57000, 18000, 5000]
        if index == 5:
            rgb += 768  # A sub-2% change that easily clears a basic PSNR check if reversed.
        raw = b"".join(b"\0" + row.tobytes() for row in rgb.astype(">u2"))
        (frames / f"{index:04d}.png").write_bytes(
            header + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
        )
    mix = tmp_path / "mix.wav"
    pcm = np.zeros((COUNT * 2000, 2), dtype="<i2")
    pcm[2400:2850] = np.random.default_rng(241).integers(-11500, 11500, size=(450, 2))
    pcm[10100:10108, 0] = 15000
    with wave.open(str(mix), "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", ""))
        wav.writeframes(pcm.tobytes())
    return frames, mix, tmp_path / "show"


def _deliver(sources):
    return delivery.deliver(*sources, count=COUNT, size=SIZE)


def _verify(sources):
    return delivery.verify(*sources, count=COUNT, size=SIZE)


def test_roundtrip(sources):
    frames, mix, show = sources
    originals = [p.read_bytes() for p in sorted(frames.iterdir())] + [mix.read_bytes()]
    result = _deliver(sources)
    assert {p.name for p in show.iterdir()} == {"Iris.mp4", "Master.mov", "delivery.json"}
    assert json.loads((show / "delivery.json").read_text()) == result
    assert result["samples_per_channel"] == 14000
    assert result["files"]["Master.mov"]["pcm_exact"]
    offsets = result["files"]["Iris.mp4"]["onset_offsets_samples"]
    assert offsets.keys() == {"2400", "10100"}
    assert max(map(abs, offsets.values())) < 100
    assert all(row["psnr"]["min_y_db"] > 40 for row in result["files"].values())
    (show / "delivery.json").write_text("bogus")
    assert _verify(sources) == result
    assert (show / "delivery.json").read_text() == "bogus"
    assert originals == [p.read_bytes() for p in sorted(frames.iterdir())] + [mix.read_bytes()]


def test_no_replacement_or_linked_output(sources):
    frames, mix, show = sources
    for target in (frames, mix, show.parent / "missing"):
        show.symlink_to(target)
        with pytest.raises(FileExistsError):
            _deliver(sources)
        show.unlink()
    show.symlink_to(show.parent, target_is_directory=True)
    with pytest.raises(ValueError, match="Linked"):
        _deliver((frames, mix, show / "via-link"))
    show.unlink()
    show.mkdir()
    with pytest.raises(FileExistsError):
        _deliver(sources)
    assert not list(show.iterdir())
    with pytest.raises(ValueError):
        _deliver((frames, mix, frames / "nested"))


def test_refuse_incomplete_or_wrong_depth_sources(sources):
    frames, mix, show = sources
    last = frames / "0007.png"
    original = last.read_bytes()
    last.unlink()
    with pytest.raises(ValueError, match="sequence"):
        _deliver(sources)
    last.write_bytes(original[:24] + b"\x08" + original[25:])
    with pytest.raises(ValueError, match="RGB16"):
        _deliver(sources)
    last.write_bytes(original)
    mix.write_bytes(mix.read_bytes()[:-4])
    with pytest.raises(ValueError, match="mix"):
        _deliver(sources)
    assert not show.exists()


def test_failed_check_does_not_publish(sources, monkeypatch):
    frames, mix, show = sources

    def fail(*args, **kwargs):
        assert not show.exists()
        raise ValueError("test failure after encoding")

    monkeypatch.setattr(delivery, "verify", fail)
    with pytest.raises(ValueError, match="after encoding"):
        _deliver(sources)
    assert set(show.parent.iterdir()) == {frames, mix}


def test_refuse_wrong_order_and_audio_despite_previous_receipt(sources):
    frames, mix, show = sources
    _deliver(sources)
    first, last = frames / "0001.png", frames / "0007.png"
    original = first.read_bytes()
    first.write_bytes(last.read_bytes())
    with pytest.raises(ValueError, match="fidelity|replay"):
        _verify(sources)
    first.write_bytes(original)
    a, b = frames / "0004.png", frames / "0005.png"
    left, right = a.read_bytes(), b.read_bytes()
    a.write_bytes(right)
    b.write_bytes(left)
    with pytest.raises(ValueError, match="replay"):
        _verify(sources)
    a.write_bytes(left)
    b.write_bytes(right)
    samples = mix.read_bytes()
    mix.write_bytes(samples[:44] + b"\0" * 4 + samples[44:-4])
    with pytest.raises(ValueError, match="replay|PCM"):
        _verify(sources)
    mix.write_bytes(samples)
    master = show / "Master.mov"
    master.write_bytes(master.read_bytes()[:-100])
    with pytest.raises(ValueError):
        _verify(sources)


def test_subframe_pts_audio_edit_list_and_movie_timescale(sources):
    _deliver(sources)
    movie = sources[2] / "Iris.mp4"
    original = movie.read_bytes()
    # Leave both coded streams and delivery.json intact. Move an interior picture 1/16 frame.
    pts = original.index(b"ctts") + 24
    for offset, value in (
        (pts, struct.unpack_from(">I", original, pts)[0] + 125),
        (original.index(b"mvhd") + 16, 24000),
        (original.rindex(b"elst") + 12, COUNT * 2000 - 1),
        (original.rindex(b"elst") + 16, 1025),
    ):
        changed = bytearray(original)
        struct.pack_into(">I", changed, offset, value)
        movie.write_bytes(changed)
        with pytest.raises(ValueError):
            _verify(sources)


def test_exclusive_publication_even_if_destination_appears(sources, monkeypatch):
    _, _, show = sources

    def competing_writer(*args, **kwargs):
        show.mkdir()
        return {}

    monkeypatch.setattr(delivery, "verify", competing_writer)
    with pytest.raises(FileExistsError):
        _deliver(sources)
    assert not list(show.iterdir())


def test_full_clock_with_holds_at_low_resolution(sources):
    frames, mix, show = sources
    for n in range(COUNT + 1, 361):
        shutil.copyfile(frames / f"{n % COUNT + 1:04d}.png", frames / f"{n:04d}.png")
    with wave.open(str(mix), "rb") as wav:
        sample = wav.readframes(COUNT * 2000)
    with wave.open(str(mix), "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", ""))
        wav.writeframes((sample * 52)[: 720000 * 4])
    result = delivery.deliver(frames, mix, show, size=SIZE)
    assert result["frames"] == 360
    assert result["samples_per_channel"] == 720000
