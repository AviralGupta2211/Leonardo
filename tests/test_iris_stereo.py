"""Independent stereo export and replay with small original pictures and unpitched effects."""

import json
import shutil
import wave

import pytest

from experiments.iris import delivery


@pytest.mark.parametrize(
    "name",
    [
        "",
        "Review.MP4",
        "Master.mov",
        "x/Review.mp4",
        "../Iris.mp4",
        "file:Review.mp4",
        "/tmp/Review.mp4",
        "Review.mp4\n",
        "-i",
        "missing.mp4",
        None,
        True,
        ("Review.mp4",),
    ],
)
@pytest.mark.parametrize("method", [delivery.verify, delivery.deliver])
def test_only_local_names(tmp_path, name, method):
    with pytest.raises(ValueError, match="review filename"):
        method(None, None, tmp_path / "new", review=name)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("profile", ["anything", "", "-ac 1", "default ", None, True, []])
def test_no_caller_options(tmp_path, profile):
    for f in (delivery.verify, delivery.deliver):
        with pytest.raises(ValueError, match="AAC profile"):
            f(None, None, tmp_path / "new", aac=profile)
    assert not list(tmp_path.iterdir())


def test_default_options_remain_exact():
    flags = "-c:v libx264 -crf 8 -x264-params annexb=0 -c:a aac"
    assert delivery._settings("Iris.mp4") == ("yuv420p", flags + " -b:a 256k")
    assert delivery._settings("Review.mp4", "independent") == (
        "yuv420p",
        flags + " -b:a 384k -aac_ms 0 -aac_is 0",
    )
    assert delivery._settings("Master.mov") == delivery._settings("Master.mov", "independent")


@pytest.fixture
def source(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("needs FFmpeg")
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    frames = tmp_path / "moving"
    frames.mkdir()
    y, x = np.indices((64, 96))
    for f in range(1, 13):
        image = np.stack((5000 + 400 * x, 31000 + 100 * y, 21000 + 2000 * f + 120 * x), axis=2)
        assert cv2.imwrite(str(frames / f"{f:04}.png"), image.astype("uint16"))
    mix = tmp_path / "wide.wav"
    pcm = np.random.default_rng(710).integers(-8600, 8600, (12000 * 2, 2), dtype="<i2")
    with wave.open(str(mix), "wb") as audio:
        audio.setparams((2, 2, 48000, 0, "NONE", ""))
        audio.writeframes(pcm.tobytes())
    return frames, mix


def stream(movie):
    return delivery._ff(
        *delivery._input(movie, "mov"), "-map", "0:v:0", "-c", "copy", *delivery._HASH
    )


def test_requested_codec_and_basename_control_replay(tmp_path, source):
    size = {"count": 12, "size": (96, 64)}
    profile = {"review": "After Rain.mp4", "aac": "independent"}
    a, b = tmp_path / "direct", tmp_path / "independent"
    default = delivery.deliver(*source, a, **size)
    other = delivery.deliver(*source, b, **size, **profile)
    assert "aac_profile" not in default
    assert other["aac_profile"] == "independent"
    movie = b / profile["review"]
    assert (a / "Master.mov").read_bytes() == (b / "Master.mov").read_bytes()
    assert movie.read_bytes() != (a / "Iris.mp4").read_bytes()
    assert stream(movie) == stream(a / "Iris.mp4")
    assert json.loads((b / "delivery.json").read_bytes()) == other
    # A stale or misleading receipt cannot choose the replay profile.
    shutil.copyfile(a / "delivery.json", b / "delivery.json")
    assert delivery.verify(*source, b, **size, **profile) == other
    with pytest.raises(ValueError, match="movie set"):
        delivery.verify(*source, b, **size)
    with pytest.raises(ValueError, match="stream replay mismatch"):
        delivery.verify(*source, b, **size, review=profile["review"])
    # And substitutes cannot pass by reusing the correct filename.
    shutil.copyfile(a / "Iris.mp4", movie)
    with pytest.raises(ValueError, match="stream replay mismatch"):
        delivery.verify(*source, b, **size, **profile)
    (b / "unexpected.Mov").touch()
    with pytest.raises(ValueError, match="movie set"):
        delivery.verify(*source, b, **size, **profile)
    with pytest.raises(FileExistsError):
        delivery.deliver(*source, b, **size, **profile)


def test_cancel_staged_delivery(tmp_path, source, monkeypatch):
    original = delivery._encode

    def interrupt(*args, **kw):
        if args[2].name == "Master.mov":
            raise InterruptedError
        return original(*args, **kw)

    monkeypatch.setattr(delivery, "_encode", interrupt)
    with pytest.raises(InterruptedError):
        delivery.deliver(
            *source,
            tmp_path / "edit",
            aac="independent",
            review="Review.mp4",
            count=12,
            size=(96, 64),
        )
    assert set(tmp_path.iterdir()) == set(source)
