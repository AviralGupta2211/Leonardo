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
    (24, 48, 100, 193, 50, 97),  # FFmpeg emits frame 96 at an exact 96.5-frame end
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
    assert_timestamps(joined, rate, sum(s.frames for s in shots))
    return colours(joined)


def assert_timestamps(path: Path, rate: Fraction, frames: int) -> None:
    """A decoder must see an unbroken cadence even across single-picture shots."""
    data = json.loads(media.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "json", "-show_entries",
        "stream=time_base,duration_ts,avg_frame_rate:packet=pts,dts", str(path),
    ]).stdout)
    stream, packets = data["streams"][0], data["packets"]
    tick = Fraction(stream["time_base"]) * rate
    assert sorted(p["pts"] * tick for p in packets) == list(range(frames))
    assert [(p["dts"] - packets[0]["dts"]) * tick for p in packets] == list(range(frames))
    assert stream["duration_ts"] * tick == frames
    assert Fraction(stream["avg_frame_rate"]) == rate


def test_half_frame_end_preserves_the_only_frame_after_the_cut(tmp_path, capsys):
    draft = two_shots(tmp_path, 24, (24, 1))
    film = colour_take(draft / "half.mp4", "48", (47, 2))
    expected = "r" * 24 + "g"
    assert colours(film, Fraction(24)) == expected
    assert media.probe(film).frames_at(24) == len(expected)

    out = draft / "ranked"
    code = match.main([str(draft), "--takes", str(film), "--out", str(out), "--json"])
    assert code == media.EXIT_OK
    assert json.loads(capsys.readouterr().out)["shots"][1]["frames"] == 1
    edit, shots = splice.read_edit(out / "edit.json", draft, media.Draft.open(draft))
    assert [(s.first, s.frames) for s in shots] == [(0, 24), (24, 1)]
    assert joined_colours(shots, edit, out, Fraction(24)) == expected
    assert splice.soundtrack(edit, shots, draft)[0].shape == (50_000, 2)


@pytest.mark.parametrize("lengths", [(1, 24), (1, 1)])
def test_single_frame_opening_survives_ranking_sheets_and_join(tmp_path, lengths):
    draft = two_shots(tmp_path, 24, lengths)
    film = colour_take(tmp_path / "opening.mp4", "24", lengths)
    out = draft / "ranked"
    first, second = match.compare_takes(draft, [film], out=out)["shots"]
    assert [first["frames"], second["frames"]] == list(lengths)
    assert first["ranking"][0]["film_s"] == [0, 1 / 24]
    assert second["in"] == 1 / 24
    for i in (1, 2):
        assert (out / f"take-1-opening/shot-{i:02d}.jpg").is_file()
    edit, shots = splice.read_edit(out / "edit.json", draft, media.Draft.open(draft))
    expected = "r" + "g" * lengths[1]
    assert joined_colours(shots, edit, out, Fraction(24)) == expected
    joined = out / "joined.mp4"
    assert media.probe(joined).frames_at(24) == len(expected)
    assert colours(joined, Fraction(24)) == expected


def test_legacy_opening_needs_a_regular_presentation_grid(tmp_path, monkeypatch):
    # A B-frame join with one opening picture can lose the next shot's two frames of
    # decode delay from the reported duration, even with every presentation time intact.
    path = tmp_path / "old.mp4"
    path.touch()
    stream = {"codec_type": "video", "width": 160, "height": 90, "codec_name": "h264",
              "time_base": "1/24000", "duration_ts": 23000, "avg_frame_rate": "600/23",
              "r_frame_rate": "24/1", "nb_read_packets": "25", "has_b_frames": 2}
    pts = [0, 1000, 5000, 3000, 2000, 4000, *range(6000, 25000, 1000)]

    def probe(command):
        result = ({"packets": [{"pts": t} for t in pts]} if "packet=pts" in command
                  else {"streams": [stream]})
        return SimpleNamespace(stdout=json.dumps(result))

    monkeypatch.setattr(media, "run", probe)
    clip = media.probe(path)
    assert clip.rate == 24 and clip.frames_at(24) == 25 and clip.frames_at(30) == 31
    pts[10] += 100
    assert media.probe(path).rate == Fraction(600, 23)


@pytest.mark.parametrize("rate", [Fraction(24), Fraction(30000, 1001), Fraction("29.97")])
def test_single_frame_between_long_shots_keeps_exact_ticks_and_pictures(tmp_path, rate):
    film = colour_take(tmp_path / "three.mp4", str(rate), (24, 1, 24))
    edit = {"width": 160, "height": 90, "fps": float(rate), "label": "Test"}
    label = splice.find_label(edit, tmp_path, tmp_path)
    shots = [splice.Shot(i, film, start, length)
             for i, (start, length) in enumerate(((0, 24), (24, 1), (25, 24)), 1)]
    parts = [splice.conform(s, edit, label, tmp_path) for s in shots]
    joined = tmp_path / "joined.mp4"
    splice.join(parts, joined)
    assert_timestamps(joined, rate, 49)
    assert colours(joined) == colours(joined, rate) == "r" * 24 + "g" + "b" * 24
    assert splice.frame_hashes(joined) == [h for p in parts for h in splice.frame_hashes(p)]


def test_one_frame_shots_fit_the_crossfade_without_reflecting_speech(tmp_path, monkeypatch):
    n = sound.RATE // 24
    left, right = np.zeros((2, n, 2), np.float32)
    left[n // 2, 0] = right[n // 2, 1] = 1
    shots = [splice.Shot(1, tmp_path / "a.mp4", 0, 1, mirror=False),
             splice.Shot(2, tmp_path / "b.mp4", 0, 1, mirror=False)]
    monkeypatch.setattr(sound, "load", lambda path: left if path == shots[0].take else right)
    audio = splice.soundtrack({"fps": 24, "fade_out": 0}, shots, tmp_path)[0]
    assert audio.shape == (2 * n, 2)
    assert audio[n // 2, 0] > 0 and audio[n + n // 2, 1] > 0
    assert not audio[n:, 0].any() and not audio[:n, 1].any()


@pytest.mark.parametrize(("mirror", "message"), [
    (False, "runs on for 0.0 s, not 0.2 s"), (None, "played backwards"), (True, None),
])
def test_short_audio_notes_use_real_handles_before_padding(tmp_path, monkeypatch, mirror, message):
    # The take ends inside the last frame. With mirror off, even the end of the body is silent.
    source = np.zeros((6006, 2), np.float32)
    source[-101, 0] = source[-801, 1] = 1
    shots = [splice.Shot(1, tmp_path / "a.mp4", 0, 4, carry=0.2, mirror=mirror),
             splice.Shot(2, tmp_path / "b.mp4", 0, 8, mirror=False)]
    silence = np.zeros((12800, 2), np.float32)
    monkeypatch.setattr(sound, "load", lambda path: source if path == shots[0].take else silence)
    audio, _, notes = splice.soundtrack({"fps": 30, "fade_out": 0}, shots, tmp_path)
    assert audio.shape == (19200, 2)
    assert audio[5905, 0] > 0 and audio[5205, 1] > 0
    if mirror is False:
        assert not audio[6006:].any()
    else:
        assert audio[6105, 0] > 0 and audio[6805, 1] > 0
    if message:
        assert len(notes) == 1 and message in notes[0]
    else:
        assert not notes


@pytest.mark.parametrize("length", [7200, 9600])
def test_truncated_mov_cannot_replay_a_trimmed_pulse_in_the_final_aac(tmp_path, length):
    src = tmp_path / "short.mov"
    samples = np.zeros((length, 2), "<f4")
    samples[4500:4580, 0] = 0.75
    if length > 8000:
        samples[9120:9200, 1] = 0.5
    media.run([*media.FFMPEG, "-f", "lavfi", "-i", "color=red:s=160x90:r=24:d=0.333",
               "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "-",
               "-c:v", "libx264", "-c:a", "pcm_s16le", str(src)], data=samples.tobytes())
    assert media.probe(src).frames == 8
    np.testing.assert_array_equal(sound.load(src), samples)
    edit = {"format": "previs-edit/1", "film": "trim", "label": "Test", "fps": 24,
            "width": 160, "height": 90, "fade_out": 0,
            "shots": [{"shot": 1, "take": src.name, "from_frame": 4, "frames": 4}]}
    # The same pulse is audible when the first four frames are chosen.
    control = splice.soundtrack(edit, [splice.Shot(1, src, 0, 4)], tmp_path)[0]
    assert control[4500, 0] == 0.75
    path = tmp_path / "edit.json"
    path.write_text(json.dumps(edit))
    report = splice.splice(path, tmp_path, tmp_path / "out", say=lambda *_: None)
    film = tmp_path / "out" / "trim.mp4"
    decoded = sound.load(film)
    assert report["frames"] == 4 and media.probe(film).has_audio
    assert len(decoded) >= 8000
    if length > 8000:
        assert decoded[1120:1200, 1].max() > 0.1
        # Well beyond the AAC window of the selected pulse. A reflection would
        # replay the excluded left-channel pulse here, around sample 6600.
        assert not decoded[4800:].any()
    else:
        assert not decoded.any()
    missing = 16000 - max(8000, length)
    assert any(f"shot 1 is missing {missing}" in note for note in report["notes"])


@pytest.mark.parametrize("present", [-6406, -2400, 0, 1, 800, 801, 1601])
@pytest.mark.parametrize("mirror", [None, False, True])
def test_incomplete_body_never_uses_the_preceding_handle(
        tmp_path, monkeypatch, present, mirror):
    # Both neighbours are silent. Only the right channel belongs to the selected frame.
    # At 30000/1001, frame four spans [6406, 8008). Half a frame rounds up to 801.
    start, body = 6406, 1602
    source = np.zeros((start + present, 2), np.float32)
    source[:start, 0] = 1
    source[start:, 1] = 0.5
    quiet, take = tmp_path / "quiet.mov", tmp_path / "trim.mov"
    silence = np.zeros((9610, 2), np.float32)
    monkeypatch.setattr(sound, "load", lambda path: source if path == take else silence)
    shots = [splice.Shot(1, quiet, 0, 6), splice.Shot(2, take, 4, 1, carry=0.2, mirror=mirror),
             splice.Shot(3, quiet, 0, 6)]
    audio, _, notes = splice.soundtrack({"fps": 30000 / 1001}, shots, tmp_path)
    assert not audio[:, 0].any()
    selected = audio[len(silence):, 1]
    real = max(0, present)
    assert (selected[:real] > 0).all()
    if real < body // 2:
        assert not selected[real:].any()
        assert len(notes) == 1 and f"shot 2 is missing {body - real}" in notes[0]
        assert "No sound was carried" in notes[0] and "backwards" not in notes[0]
    elif mirror is False:
        assert not selected[real:].any()
        assert len(notes) == 1 and "runs on for 0.0 s" in notes[0]
    else:
        assert selected[real] > 0 and selected[body + 100] > 0
        assert len(notes) == (1 if mirror is None else 0)


def test_short_pieces_fit_both_sides_of_successive_fades():
    samples = np.zeros((400, 2), np.float32)
    samples[200] = 1
    one = sound.piece(samples, 0, 400, mirror=False)
    mixed = sound.lay([one, one, one])
    assert mixed.shape == (1200, 2)
    assert np.flatnonzero(mixed[:, 0]).tolist() == [200, 600, 1000]


@pytest.mark.parametrize(("body", "carry"), [(400, 10), (sound.RATE, 1)])
def test_overlong_authored_carry_still_fails(body, carry):
    samples = np.zeros((body, 2), np.float32)
    with pytest.raises(media.ToolError, match="too short to be carried"):
        sound.piece(samples, 0, body, carry=carry, mirror=True)


@pytest.mark.parametrize(("source", "length", "fps", "frames"), [
    ("24000/1001", 3, 30, 4),  # 6006 samples available, 6400 needed before the fade.
    ("48", 7, 24, 4),  # 7000 samples available, 8000 needed.
    ("120", 1, 120, 1),  # A whole take shorter than either crossfade handle.
])
def test_short_silent_rerank_keeps_audio_settings_and_fills_the_body(
        tmp_path, source, length, fps, frames):
    film = colour_take(tmp_path / "silent.mp4", source, (length,))
    timeline = {"name": "solo", "fps": 24 if length > 1 else fps,
                "width": 160, "height": 90, "frames": min(length, 4),
                "shots": [{"index": 1, "id": "a", "start": 0, "frames": min(length, 4)}]}
    (tmp_path / "timeline.json").write_text(json.dumps(timeline))
    plan = media.Draft.open(tmp_path)
    path = tmp_path / "edit.json"
    line = {"shot": 1, "take": film.name, "frames": max(1, frames - 1),
            "mirror": False, "carry": 0, "gain_db": -3, "note": "Keep the spoken ending"}
    saved = {"format": "previs-edit/1", "film": "solo", "fps": fps, "shots": [line],
             "note": "Authored edit", "fade_out": 0, "label": "Original label"}
    path.write_text(json.dumps(saved))
    before, old = splice.read_edit(path, tmp_path, plan)
    assert not splice.soundtrack(before, old, tmp_path)[0].any()
    chosen = match.compare_takes(tmp_path, [film], out=tmp_path)["shots"][0]
    assert chosen["frames"] == frames and chosen["action"] == "keep"
    line.update(take=str(film.resolve()), from_frame=0, frames=frames)
    assert json.loads(path.read_text()) == saved
    edit, shots = splice.read_edit(path, tmp_path, plan)
    assert colours(splice.conform(shots[0], edit, None, tmp_path)) == "r" * frames
    for mirror in (False, True):
        shots[0].mirror = mirror
        audio, _, notes = splice.soundtrack(edit, shots, tmp_path)
        assert audio.shape == (round(sound.RATE * frames / fps), 2)
        assert not audio.any() and not notes


@pytest.mark.parametrize(("fps", "bad", "good"), [
    ("120", (120, 2), (119, 6)),  # The empty cut has better timing.
    ("48", (47, 1), (47, 2)),  # Same cut, but the first take loses its only green frame.
])
def test_empty_cut_cannot_win_or_overwrite_a_readable_edit(tmp_path, capsys, fps, bad, good):
    draft = two_shots(tmp_path, 24, (24, 1))
    empty = colour_take(draft / "empty.mp4", fps, bad)
    usable = colour_take(draft / "usable.mp4", fps, good)
    assert colours(empty, Fraction(24)) == "r" * 24
    assert colours(usable, Fraction(24)) == "r" * 24 + "g"
    out = draft / "ranked"
    first, second = match.compare_takes(draft, [empty, usable], out=out)["shots"]
    assert first["use"] == str(empty)
    assert second["use"] == str(usable) and second["frames"] == 1
    assert [row["film"] for row in second["ranking"]] == [str(usable)]
    rejected = json.loads((out / "take-1-empty/match.json").read_text())["shots"][1]
    assert rejected["film_s"] == [bad[0] / int(fps), sum(bad) / int(fps)]
    assert rejected["action"] == "redo" and "no frames" in rejected["why"]
    edit, shots = splice.read_edit(out / "edit.json", draft, media.Draft.open(draft))
    assert [(s.first, s.frames) for s in shots] == [(0, 24), (24, 1)]
    assert joined_colours(shots, edit, out, Fraction(24)) == "r" * 24 + "g"
    files = [out / name for name in ("edit.json", "takes.json")]
    saved = [f.read_bytes() for f in files]
    code = match.main([str(draft), "--takes", str(empty), "--out", str(out), "--json"])
    assert code == media.EXIT_ERROR
    error = capsys.readouterr().err
    assert "shot 2" in error and "no frames" in error and "24 fps" in error
    assert [f.read_bytes() for f in files] == saved


def test_higher_edit_rate_uses_drafted_seconds_and_honours_explicit_lengths(tmp_path):
    draft = two_shots(tmp_path, 24, (24, 24))
    plan = media.Draft.open(draft)
    film = colour_take(draft / "fast.mp4", "60", (60, 60))
    path = draft / "edit.json"
    saved = {"format": "previs-edit/1", "film": "two", "fps": 30,
             "shots": [{"shot": 1, "take": film.name, "frames": 30},
                       {"shot": 2, "take": film.name, "from_frame": 30, "frames": 30}]}
    path.write_text(json.dumps(saved))
    expected = [(0, 30), (30, 30)]
    assert [(s.first, s.frames) for s in splice.read_edit(path, draft, plan)[1]] == expected
    ranked = match.compare_takes(draft, [film], out=draft)
    assert [s["frames"] for s in ranked["shots"]] == [30, 30]
    edit, shots = splice.read_edit(path, draft, plan)
    assert [(s.first, s.frames) for s in shots] == expected
    assert joined_colours(shots, edit, draft, Fraction(30)) == "r" * 30 + "g" * 30

    saved["shots"][0]["frames"] = 28
    del saved["shots"][1]["frames"]
    path.write_text(json.dumps(saved))
    assert [s.frames for s in splice.read_edit(path, draft, plan)[1]] == [28, 30]
    for invalid in (0, -1):
        saved["shots"][0]["frames"] = invalid
        path.write_text(json.dumps(saved))
        with pytest.raises(media.ToolError, match="shot 1 has no length"):
            splice.read_edit(path, draft, plan)


def test_no_source_frames_left_at_missing_cut(tmp_path):
    draft = two_shots(tmp_path, 24, (24, 1))
    film = colour_take(tmp_path / "short.mp4", "24", (24,))
    out = tmp_path / "ranked"
    with pytest.raises(media.ToolError, match="shot 2 has no frames"):
        match.compare_takes(draft, [film], out=out)
    report = json.loads((out / "take-1-short/match.json").read_text())
    second = report["shots"][1]
    assert second["film_s"] == [1, 1] and second["action"] == "redo"
    assert {c["name"] for c in second["checks"] if c["result"] == "fail"} == {
        "cut.in", "edit.frames"}
    assert not (out / "edit.json").exists()


def test_reranking_replaces_only_source_fields_and_keeps_audio_protection(tmp_path, monkeypatch):
    draft = two_shots(tmp_path, 24, (24, 24))
    first = take(draft / "first.mp4", None, 24)
    second = take(draft / "second.mp4", None, 24)
    settings = {"gain_db": -3, "carry": 0.2, "mirror": False, "note": "spoken ending"}
    saved = {"format": "previs-edit/1", "film": "two", "label": "custom", "fade_out": 0.1,
             "sound": [{"make": "wind", "note": "Brief room tone", "seconds": 0.1}],
             "shots": [{"shot": 1, "take": first.name, "frames": 24, **settings},
                       {"shot": 2, "take": second.name, "frames": 24, "mirror": True}]}
    path = draft / "edit.json"
    path.write_text(json.dumps(saved))
    n = sound.RATE
    left, right = np.zeros((2, n, 2), np.float32)
    left[-1 - n // 20, 0] = 1
    monkeypatch.setattr(sound, "load", lambda file: left if file == first else right)
    plan = media.Draft.open(draft)
    edit, shots = splice.read_edit(path, draft, plan)
    before = splice.soundtrack(edit, shots, draft)[0]
    assert before[:n].max() > 0 and not before[n:].any()
    assert before[n - 1 - n // 20, 0] > 0  # The voice itself, well after the brief bed.
    shots[0].mirror = True
    assert splice.soundtrack(edit, shots, draft)[0][n:].max() > 0

    match.compare_takes(draft, [first], shots=(1, 1), out=draft)
    updated = json.loads(path.read_text())
    saved["shots"][0].update(take=str(first.resolve()), from_frame=0)
    assert updated == saved
    edit, shots = splice.read_edit(path, draft, plan)
    np.testing.assert_array_equal(splice.soundtrack(edit, shots, draft)[0], before)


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


@pytest.mark.parametrize("extra", [-1, 0, 1, 300])
def test_complete_trim_uses_its_own_audio_for_carry_even_at_the_recording_end(tmp_path, extra):
    src, quiet = tmp_path / "source.mov", tmp_path / "quiet.mov"
    samples = np.zeros((10000 + extra, 2), "<f4")
    samples[4400:4480, 0], samples[9000:9080, 1] = 0.75, 0.5
    for file, duration, audio in [(src, "0.20833333", samples),
                                  (quiet, "0.5", np.zeros((24000, 2), "<f4"))]:
        media.run([*media.FFMPEG, "-f", "lavfi", "-i", f"color=red:s=160x90:r=24:d={duration}",
                   "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "-",
                   "-c:v", "libx264", "-c:a", "pcm_s16le", str(file)], data=audio.tobytes())
    np.testing.assert_array_equal(sound.load(src), samples)
    path = tmp_path / "edit.json"
    path.write_text(json.dumps({"format": "previs-edit/1", "film": "trim", "label": "Test",
                                "fps": 24, "width": 160, "height": 90,
                                "shots": [{"shot": 1, "take": src.name, "from_frame": 4,
                                           "frames": 1, "carry": 0.15},
                                          {"shot": 2, "take": quiet.name, "frames": 12}]}))
    edit, shots = splice.read_edit(path, tmp_path, None)
    mixed, _, _ = splice.soundtrack(edit, shots, tmp_path)
    assert not mixed[:, 0].any() and mixed[2000:, 1].max() > 0.1
    report = splice.splice(path, tmp_path, tmp_path / "out", say=lambda *_: None)
    decoded = sound.load(tmp_path / "out" / "trim.mp4")
    assert report["frames"] == 13 and decoded[:2000, 1].max() > 0.1
    # A reversed, excluded left pulse would peak near sample 7520.
    assert np.abs(decoded[7400:8400, 0]).max() < 0.02


@pytest.mark.parametrize("body", [1, 400, 1602, 2000, 6000])
@pytest.mark.parametrize("extra", [0, 1, 23])
def test_padding_never_draws_from_the_opposite_handle(body, extra):
    # Keep real handles intact. Each padding side may reflect the selected body
    # and its own handle, but no padding can borrow from the other side.
    head = round(sound.CROSS / 2 * sound.RATE)
    track = np.ones((head + body + extra, 2), np.float32)
    track[head:, 0] = 0
    out = sound.piece(track, head, body)
    assert out.sound[:head, 0].all()
    assert not out.sound[head:, 0].any()
    incoming = sound.piece(track[::-1], extra, body)
    assert incoming.sound[-head:, 0].all()
    assert not incoming.sound[:-head, 0].any()


@pytest.mark.parametrize("length", [1000, 1001, 1440, 1999, 2000])
@pytest.mark.parametrize("offset", [0, 8000])
def test_incoming_fade_reflects_only_recorded_samples_even_after_rounding(length, offset):
    # One 48 fps source frame can become a whole 24 fps output frame. Empty allocation
    # past the last recorded sample would insert a step halfway through this fade.
    source = np.zeros((offset + length, 2), np.float32)
    source[offset:, 0] = 0.5
    source[offset:, 1] = np.arange(length)
    incoming = sound.piece(source, offset, 2000, rounding=1000)
    # For a complete body with a genuine incoming handle, preserve that handle.
    expected = (source[offset - 2000:offset] if offset and length == 2000
                else np.pad(source[offset:], ((2000, 0), (0, 0)), mode="reflect")[:2000])
    np.testing.assert_array_equal(incoming.sound[incoming.head-2000:incoming.head], expected)
    silent = sound.piece(np.zeros((24000, 2), np.float32), 0, 24000, mirror=False)
    fade = sound.lay([silent, incoming])[22000:24000, 0]
    assert np.abs(np.diff(fade)).max() < 0.001
