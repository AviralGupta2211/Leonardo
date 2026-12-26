"""Cuts, frame boundaries and crossfades on local takes with no subjects or detectors."""

import json
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import match
import media
import sound
import splice


def two_shots(tmp_path: Path, fps: int) -> Path:
    shots = [{"index": 1, "id": "a", "start": 0, "frames": 2 * fps},
             {"index": 2, "id": "b", "start": 2 * fps, "frames": 2 * fps}]
    timeline = {"name": "two", "fps": fps, "frames": 4 * fps, "width": 160, "height": 90,
                "shots": shots}
    (tmp_path / "timeline.json").write_text(json.dumps(timeline))
    return tmp_path


@pytest.fixture
def draft(tmp_path):
    return two_shots(tmp_path, 24)


def take(path: Path, cut: int | None, frames: int = 96, fps: int = 24) -> Path:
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
