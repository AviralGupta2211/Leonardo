"""Cuts, frame boundaries and crossfades on local takes with no subjects or detectors."""

import json
import sys
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import match
import media
import sound
import splice


def two_shots(tmp_path: Path, fps: float, lengths: tuple[int, int] | None = None) -> Path:
    first, second = lengths or (round(2 * fps), round(2 * fps))
    shots = [{"index": 1, "id": "a", "start": 0, "frames": first},
             {"index": 2, "id": "b", "start": first, "frames": second}]
    timeline = {"name": "two", "fps": fps, "frames": first + second, "width": 160, "height": 90,
                "shots": shots}
    (tmp_path / "timeline.json").write_text(json.dumps(timeline))
    return tmp_path


@pytest.fixture
def draft(tmp_path):
    return two_shots(tmp_path, 24)


def take(path: Path, cut: int | None, frames: int = 96, fps: float = 24) -> Path:
    """Two different still backgrounds, or the first held for the entire take."""
    rng = np.random.default_rng(158)
    pictures = rng.integers(32, 224, (2, 9, 16, 3), dtype=np.uint8)
    pictures = pictures.repeat(10, axis=1).repeat(10, axis=2)
    with media.Writer(path, 160, 90, fps) as writer:
        for i in range(frames):
            writer.write(pictures[1 if cut is not None and i >= cut else 0])
    return path


def test_a_missing_cut_cannot_be_trimmed_or_kept(draft, capsys):
    film = take(draft / "uncut.mp4", None)
    out = draft / "ranked"
    code = match.main([str(draft), "--takes", str(film), "--out", str(out), "--json"])
    ranked = json.loads(capsys.readouterr().out)["shots"][1]
    report = json.loads((out / "take-1-uncut/match.json").read_text())
    assert report["cuts"][0]["how"] == "missing"
    assert ranked["action"] == "redo"
    assert ranked["ranking"][0]["fails"] == ["cut.in"]
    assert report["shots"][1]["action"] == "redo"
    assert code == media.EXIT_FAULT


def test_a_found_cut_can_be_trimmed_but_a_short_shot_still_fails(draft):
    early = take(draft / "early.mp4", 30)
    missing = take(draft / "uncut.mp4", None)
    first, second = match.compare_takes(draft, [missing, early])["shots"]
    assert first["ranking"][1]["fails"] == ["length"]
    assert second["use"] == str(early)
    assert second["ranking"][1]["fails"] == ["cut.in"]
    assert second["in"] == 1.25
    assert second["action"] == "keep"
    assert second["frames"] == 48


def test_every_take_missing_the_cut_calls_for_a_new_request(draft):
    films = [take(draft / "a.mp4", None), take(draft / "b.mp4", None, 120, 30)]
    second = match.compare_takes(draft, films)["shots"][1]
    assert second["every_take_fails"] == ["cut.in"]
    assert second["action"] == "respec"


@pytest.mark.parametrize(("target", "fps", "cut", "total", "first", "end"), [
    (24, 30, 61, 118, 49, 94),  # rounding duration separately would request frame 94
    (24, 30, 59, 117, 47, 94),  # rounding duration separately would lose frame 93
    (24, 48, 93, 190, 47, 95),  # the fps filter still shows the previous shot at frame 46
    (24, 48, 97, 192, 49, 96),  # the first shot is capped even with a late half-frame cut
    (24, 48, 100, 193, 50, 96),  # splice.read_edit caps the file at round(96.5)
    (30, 60, 123, 240, 62, 120),  # 123 / 60 * 30 falls just below the exact 61.5
    (24, 24, 48, 96, 48, 96),
])
def test_ranked_edit_uses_the_two_source_boundaries(tmp_path, target, fps, cut, total, first, end):
    draft = two_shots(tmp_path, target)
    film = take(draft / "take.mp4", cut, total, fps)
    out = draft / "ranked"
    second = match.compare_takes(draft, [film], out=out)["shots"][1]
    assert second["action"] == "keep"
    assert second["frames"] == end - first
    edit, shots = splice.read_edit(out / "edit.json", draft, media.Draft.open(draft))
    assert shots[0].frames == min(2 * target, first)
    assert (shots[1].first, shots[1].frames) == (first, end - first)
    conformed = splice.conform(shots[1], edit, None, out)
    assert media.probe(conformed).frames == end - first
    expected = media.frame_at(film, (cut + 0.5) / fps)
    actual = media.frame_at(conformed, 0)
    assert np.abs(actual.astype(int) - expected).mean() < 10


def colour_take(path: Path, rate: str, lengths: tuple[int, ...]) -> Path:
    """Write textured red, green and optional blue runs at an explicit FFmpeg input rate."""
    rng = np.random.default_rng(158)
    pictures = rng.integers(16, 144, (3, 9, 16, 3), dtype=np.uint8)
    for i in range(3):
        pictures[i, ..., i] += 104
    pictures = pictures.repeat(10, axis=1).repeat(10, axis=2)
    data = b"".join(pictures[i].tobytes() * n for i, n in enumerate(lengths))
    media.run([*media.FFMPEG, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "160x90",
               "-r", rate, "-i", "-", "-c:v", "libx264", *media.BT709, str(path)], data=data)
    return path


def colours(path: Path, fps: Fraction | None = None) -> str:
    """Identify every decoded frame by its dominant channel, without trusting packet counts."""
    return "".join("rgb"[frame.mean(axis=(0, 1)).argmax()]
                   for frame in media.read_frames(path, fps=fps))


def joined_colours(shots: list[splice.Shot], edit: dict, out: Path, rate: Fraction) -> str:
    parts = [splice.conform(s, edit, None, out) for s in shots]
    joined = out / "joined.mp4"
    splice.join(parts, joined)
    assert media.probe(joined).rate == rate
    return colours(joined)


def test_fractional_writer_and_exact_half_frame_file_limit(tmp_path):
    # In binary floats, 251 / (60000 / 1001) * (30000 / 1001) falls just below 125.5.
    rate = 30000 / 1001
    film = take(tmp_path / "take.mp4", None, 251, 60000 / 1001)
    clip = media.probe(film)
    assert clip.rate == Fraction(60000, 1001)
    assert clip.frames_at(rate) == sum(1 for _ in media.read_frames(film, fps=rate)) == 126
    assert clip.edit_range(249, 251, rate) == (125, 126)


@pytest.mark.parametrize(("saved_fps", "first", "frames"), [
    (29.97, 60, 59),  # literal 29.97 leaves only 119 frames
    (30000 / 1001, 60, 60),  # exact NTSC has 120
    (24, 48, 48),  # the cut itself moves at a different edit rate
])
def test_reranking_uses_saved_edit_rate(tmp_path, monkeypatch, saved_fps, first, frames):
    draft = two_shots(tmp_path, 30000 / 1001, (60, 60))
    film = draft / "take.mp4"
    rate = Fraction(60000, 1001)
    clip = media.Clip(film, 160, 90, float(rate), 239, float(239 / rate), False, 0, "h264", {},
                      stream_rate=rate)
    take = SimpleNamespace(path=film, clip=clip, fps=clip.fps, count=clip.frames,
                           seconds=clip.seconds, bars=(0, 0, 1, 1), shape=(160, 90),
                           signal=[match.cuts.Cut(float(120 / rate), 1, "hard")])

    def timing_only(span, take, rows, clocks, sound, video, ends):
        return match.timing(span, rows, clocks, take, ends[0]), [], []

    monkeypatch.setattr(media, "probe", lambda path: clip)
    monkeypatch.setattr(media, "audio_samples", lambda *args, **kwargs: [])
    monkeypatch.setattr(match, "Take", lambda path: take)
    monkeypatch.setattr(match.cuts, "find", lambda signal: signal)
    monkeypatch.setattr(match, "check_shot", timing_only)
    monkeypatch.setattr(match, "write", lambda *args: None)

    path = draft / "edit.json"
    path.write_text(json.dumps({
        "format": "previs-edit/1", "film": "two", "fps": saved_fps, "label": "hand edit",
        "shots": [{"shot": 1, "take": film.name, "from_frame": 0, "frames": first},
                  {"shot": 2, "take": film.name, "from_frame": first, "frames": frames}],
    }))
    plan = media.Draft.open(draft)
    splice.read_edit(path, draft, plan)  # The input edit is valid before re-ranking.
    ranked = match.compare_takes(draft, [film], out=draft)
    edit, shots = splice.read_edit(path, draft, plan)
    assert edit["fps"] == saved_fps and edit["label"] == "hand edit"
    assert [(s.first, s.frames) for s in shots] == [(0, first), (first, frames)]
    assert [s["frames"] for s in ranked["shots"]] == [first, frames]

    # Re-ranking just shot one must keep the other shot in both files.
    take.signal = []
    match.compare_takes(draft, [film], shots=(1, 1), out=draft)
    assert json.loads(path.read_text())["shots"][1:] == edit["shots"][1:]
    assert json.loads((draft / "takes.json").read_text())["shots"][1:] == ranked["shots"][1:]


@pytest.mark.parametrize(("total", "green"), [(239, 60), (238, 59)])
def test_fractional_rate_conform_and_file_limit(tmp_path, total, green):
    rate = Fraction(30000, 1001)
    draft = two_shots(tmp_path, float(rate), (60, 60))
    film = colour_take(tmp_path / "take.mp4", "60000/1001", (120, total - 120))
    assert colours(film, rate) == "r" * 60 + "g" * green
    out = draft / "ranked"
    second = match.compare_takes(draft, [film], out=out)["shots"][1]
    assert second["frames"] == green
    if total == 239:
        assert second["action"] == "keep"
    path = out / "edit.json"
    edit, shots = splice.read_edit(path, draft, media.Draft.open(draft))
    assert [(s.first, s.frames) for s in shots] == [(0, 60), (60, green)]
    assert joined_colours(shots, edit, out, rate) == "r" * 60 + "g" * green

    if total == 239:
        assert colours(film, Fraction("29.97")) == "r" * 60 + "g" * 59
        path.write_text(json.dumps({**edit, "fps": 29.97}))
        with pytest.raises(media.ToolError, match="which has 119"):
            splice.read_edit(path, draft, media.Draft.open(draft))

    edit["shots"][1]["frames"] += 1
    path.write_text(json.dumps(edit))
    with pytest.raises(media.ToolError, match=f"which has {60 + green}"):
        splice.read_edit(path, draft, media.Draft.open(draft))


@pytest.mark.parametrize(("cut", "first"), [(24, 25), (25, 26)])
def test_checked_half_frame_before_unused_tail(tmp_path, cut, first):
    draft = two_shots(tmp_path, 25, (25, 38))
    film = colour_take(tmp_path / "take.mp4", "24", (cut, 60 - cut, 36))
    green = 63 - first
    assert colours(film, Fraction(25)) == "r" * first + "g" * green + "b" * 37
    out = draft / "ranked"
    second = match.compare_takes(draft, [film], out=out)["shots"][1]
    assert second["ranking"][0]["film_s"] == [cut / 24, 60 / 24]
    assert second["frames"] == green
    edit, shots = splice.read_edit(out / "edit.json", draft, media.Draft.open(draft))
    assert [(s.first, s.frames) for s in shots] == [(0, 25), (first, green)]
    assert joined_colours(shots, edit, out, Fraction(25)) == "r" * 25 + "g" * green


@pytest.mark.parametrize("carry", [0.0, sound.CROSS / 2, 0.8])
def test_no_reversed_audio_on_either_side_of_a_cut(carry):
    n = sound.RATE
    left, right = np.zeros((2, n, 2), np.float32)
    left[-1 - n // 20, 0] = right[n // 20, 1] = 1.0

    def mix(mirror):
        return sound.lay([sound.piece(left, 0, n, carry, mirror),
                          sound.piece(right, 0, n, mirror=mirror)])

    allowed, protected = mix(True), mix(False)
    assert allowed[n:, 0].max() > 0 and allowed[:n, 1].max() > 0
    assert protected.shape == (2 * n, 2)
    assert not protected[n:, 0].any() and not protected[:n, 1].any()
    assert protected[n - 1 - n // 20, 0] > 0 and protected[n + n // 20, 1] > 0


def test_real_audio_survives_even_when_only_part_of_the_crossfade_is_available():
    n, extra = sound.RATE, sound.RATE // 20
    left, right = np.zeros((2, n + extra, 2), np.float32)
    left[n + extra // 2, 0] = right[extra // 2, 1] = 1.0
    joined = sound.lay([sound.piece(left, 0, n, carry=0.8, mirror=False),
                        sound.piece(right, extra, n, mirror=False)])
    assert joined[n + extra // 2, 0] > 0 and joined[n - extra // 2, 1] > 0
    assert np.count_nonzero(joined) == 2
