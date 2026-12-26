"""Small local movies at the boundary between the finishing pass and the shared tools."""

import json
import sys
import wave
from fractions import Fraction
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import media
import polish
import sound
import splice

SIGNAL = (60, 36, 48, 48, 48, 24, 24, 48, 24, 36, 48, 60, 36, 36, 48, 72, 96)
NTSC = Fraction(30000, 1001)


def piece(path, rate, frames, *, reorder=True, ticks=24000):
    # Exercise the original polish writer options even after its encoder defaults change.
    options = ["-bf", "3" if reorder else "0", "-g", "48", "-sc_threshold", "0",
               "-x264-params", "open-gop=0:b-adapt=0", "-video_track_timescale", str(ticks)]
    with media.Writer(path, 64, 32, float(rate), extra=options) as writer:
        for n in range(frames):
            picture = np.full((32, 64, 3), (frames, 50, n * 2), np.uint8)
            picture[:, n % 56:n % 56 + 8] = 240
            writer.write(picture)
    return path


def check_clock(path, rate, count, *, reordered):
    # Packet PTS can be a perfect permutation even when decoded frames go backwards.
    info = json.loads(media.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "json", "-show_entries",
        "stream=time_base,duration_ts,avg_frame_rate:frame=pts,pict_type:packet=dts", str(path),
    ]).stdout)
    stream = info["streams"][0]
    units = Fraction(stream["time_base"]) * rate
    rows = info["packets_and_frames"]
    frames = [f for f in rows if f["type"] == "frame"]
    dts = [p["dts"] for p in rows if p["type"] == "packet"]
    assert any(f["pict_type"] == "B" for f in frames) == reordered
    assert [f["pts"] * units for f in frames] == list(range(count))
    assert [(t - dts[0]) * units for t in dts] == list(range(count))
    assert stream["duration_ts"] * units == count
    assert Fraction(stream["avg_frame_rate"]) == rate


@pytest.mark.parametrize(("rate", "lengths"), [
    (Fraction(24), SIGNAL), (NTSC, (12, 61)), (Fraction("29.97"), (1, 24, 1, 12)),
])
def test_reordered_join_keeps_every_presentation_time_and_picture(tmp_path, rate, lengths):
    parts = {n: piece(tmp_path / f"part {n}.mp4", rate, n) for n in set(lengths)}
    expected = {n: splice.frame_hashes(p) for n, p in parts.items()}
    result = tmp_path / "film.mp4"
    splice.join([parts[n] for n in lengths], result)
    check_clock(result, rate, sum(lengths), reordered=True)
    assert splice.frame_hashes(result) == [h for n in lengths for h in expected[n]]


@pytest.mark.parametrize("reorder", [False, True])
def test_one_frame_cuts_and_different_decode_delays(tmp_path, reorder):
    single = piece(tmp_path / "one.mp4", NTSC, 1, reorder=False, ticks=30000)
    long = piece(tmp_path / "long.mp4", NTSC, 24, reorder=reorder, ticks=30000)
    parts = [single, long, single, long, single]
    film = tmp_path / "silent.mp4"
    listing = film.with_suffix(".txt")
    listing.write_bytes(b"keep")
    splice.join(parts, film)
    check_clock(film, NTSC, 51, reordered=reorder)
    assert listing.read_bytes() == b"keep"


@pytest.mark.parametrize("problem", ["rate", "rounded", "rounded-single", "reordered"])
def test_incompatible_pieces_cannot_replace_a_good_join(tmp_path, problem):
    rounded = problem.startswith("rounded")
    frames = 1 if problem == "rounded-single" else 12
    first = piece(tmp_path / "a.mp4", NTSC if rounded else 24, frames)
    wrong = tmp_path / "b.mp4"
    if problem == "rate":
        piece(wrong, 30, 12)
    else:
        # Old cached NTSC pieces rounded to a 24 kHz clock. The old join instead gave
        # B frames sorted packet timestamps that fail only when read in display order.
        flags = (["-video_track_timescale", "24000"] if rounded else
                 ["-bsf:v", "setts=ts=N*1000:duration=1000"])
        media.run([*media.FFMPEG, "-i", str(first), "-c", "copy", *flags, str(wrong)])
    film = tmp_path / "film.mp4"
    film.write_bytes(first.read_bytes())
    with pytest.raises(media.ToolError, match="clock|rate"):
        splice.join([first, wrong] if problem == "rate" else [wrong], film)
    assert film.read_bytes() == first.read_bytes()


def test_readers_use_the_probed_movie_track(tmp_path):
    movie = tmp_path / "two.mov"
    media.run([*media.FFMPEG, "-f", "lavfi", "-i", "color=red:s=64x32:r=24:d=0.5",
               "-f", "lavfi", "-i", "color=blue:s=128x64:r=24:d=0.5",
               "-map", "0:v", "-map", "1:v", "-disposition:v:0", "0",
               "-disposition:v:1", "default", "-c:v", "libx264", str(movie)])
    clip = media.probe(movie)
    assert (clip.width, clip.height, clip.frames) == (64, 32, 12)
    frames = list(media.read_frames(movie))
    assert len(frames) == 12 and all(f.shape == (32, 64, 3) for f in frames)
    assert len(splice.frame_hashes(movie)) == clip.frames
    picks = list(media.pick_frames(movie, [0, 11], width=32))
    assert [n for n, _ in picks] == [0, 11]
    edit = {"fps": 24, "width": 64, "height": 32}
    cut = splice.conform(splice.Shot(1, movie, 2, 6), edit, None, tmp_path)
    for frame in [*frames, *(f for _, f in picks), *media.read_frames(cut)]:
        assert frame[..., 0].mean() > 240 and frame[..., 2].mean() < 10


@pytest.mark.parametrize("delay", [0, 24000])
def test_take_audio_keeps_the_movie_clock_before_trim(tmp_path, delay):
    pulse = np.zeros((48000, 2), "<f4")
    pulse[12000:12100, 0] = 0.75
    source = tmp_path / "pulse.wav"
    with wave.open(str(source), "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", ""))
        wav.writeframes((pulse * 32768).astype("<i2").tobytes())
    np.testing.assert_array_equal(sound.read(source), pulse)
    movie = tmp_path / "take.mov"
    media.run([*media.FFMPEG, "-f", "lavfi", "-i", "color=s=64x32:r=24:d=2",
               "-itsoffset", str(delay / 48000), "-i", str(source), "-map", "0:v:0",
               "-map", "1:a:0", "-c:v", "libx264", "-c:a", "copy", str(movie)])
    streams = json.loads(media.run(["ffprobe", "-v", "error", "-of", "json", "-show_entries",
                                    "stream=start_time", str(movie)]).stdout)["streams"]
    assert [float(s["start_time"]) for s in streams] == [0, delay / 48000]
    expected = np.pad(pulse, ((delay, 0), (0, 0)))
    np.testing.assert_array_equal(sound.read(movie), expected)
    np.testing.assert_array_equal(sound.load(movie), expected)
    layer = {"take": movie.name, "from": delay / 48000, "fade": [0, 0]}
    mixed = polish.layer(layer, tmp_path, tmp_path, len(pulse))
    np.testing.assert_allclose(mixed, pulse, atol=1e-6)
