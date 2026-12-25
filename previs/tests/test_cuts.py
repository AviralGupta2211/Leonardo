"""Cuts on clips made here, so every cut time is known. No network, no weights."""

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import cuts
import media

W, H, FPS = 320, 180, 24


def world(seed: int, width: int = 1600, height: int = 360) -> np.ndarray:
    """A wide painted backdrop: soft clouds of colour with hard-edged blocks on them."""
    rng = np.random.default_rng(seed)
    base = cv2.resize(rng.uniform(20, 235, (5, 16, 3)).astype(np.float32), (width, height),
                      interpolation=cv2.INTER_CUBIC)
    for _ in range(50):
        x, y = rng.integers(0, width), rng.integers(0, height)
        w, h = rng.integers(10, 90, 2)
        base[y:y + h, x:x + w] = rng.uniform(0, 255, 3)
    return np.clip(base, 0, 255).astype(np.uint8)


def shot(seed: int, frames: int, *, speed: float = 0.02, start: float = 0.0) -> list[np.ndarray]:
    """A window sliding over one backdrop. Speed is in picture widths per second."""
    backdrop = world(seed)
    out = []
    for k in range(frames):
        x = 100 + (start + speed * k / FPS) * W
        out.append(cv2.getRectSubPix(backdrop, (W, H), (x + W / 2, 180)))
    return out


def dissolve(a: list, b: list, frames: int) -> list[np.ndarray]:
    part = [cv2.addWeighted(a[k - frames], 1 - s, b[k], s, 0)
            for k, s in enumerate(np.linspace(0, 1, frames + 2)[1:-1])]
    return [*a[:-frames], *part, *b[frames:]]


def save(path: Path, frames: list, fps: float = FPS) -> Path:
    with media.Writer(path, W, H, fps, crf=23) as out:
        for frame in frames:
            out.write(frame)
    return path


def times(found: list[cuts.Cut]) -> list[float]:
    return [cut.at for cut in found]


def test_hard_cuts_are_found_on_the_exact_frame(tmp_path):
    lengths = [30, 12, 48, 9, 26]
    frames = [f for k, n in enumerate(lengths) for f in shot(k, n, speed=0.05 * k)]
    sig = cuts.signal(save(tmp_path / "a.mp4", frames))
    found = cuts.find(sig)
    assert times(found) == pytest.approx(np.cumsum(lengths)[:-1] / FPS, abs=1e-6)
    assert {cut.kind for cut in found} == {"hard"}
    assert len(sig.times) == len(sig.score) == len(sig.ratio) == len(sig.still) == sum(lengths)
    assert sig.score[0] == sig.ratio[0] == 0
    assert not sig.still[0]
    assert sig.score.max() <= 100
    assert min(cut.strength for cut in found) > 3.5


def test_one_long_moving_shot_has_no_cut(tmp_path):
    slow = shot(3, 40, speed=0.1)
    whip = shot(3, 12, speed=2.5, start=0.17)
    after = shot(3, 40, speed=0.1, start=0.17 + 12 * 2.5 / FPS)
    assert cuts.find(save(tmp_path / "pan.mp4", shot(5, 72, speed=1.0))) == []
    assert cuts.find(save(tmp_path / "whip.mp4", slow + whip + after)) == []


@pytest.mark.parametrize("odd", [1, 2])
def test_a_flash_is_not_a_cut(tmp_path, odd):
    frames = shot(1, 60)
    for k in range(30, 30 + odd):
        frames[k] = np.clip(frames[k] * 0.3 + 170, 0, 255).astype(np.uint8)
    assert cuts.find(save(tmp_path / "flash.mp4", frames)) == []


def test_a_light_change_and_a_caption_are_not_cuts(tmp_path):
    frames = shot(2, 72)
    for k in range(24, 72):
        frames[k] = (frames[k] * 0.55).astype(np.uint8)
    for k in range(48, 72):
        frames[k][130:165, 60:260] = 250
    assert cuts.find(save(tmp_path / "light.mp4", frames)) == []


@pytest.mark.parametrize("length", [8, 24])
def test_a_dissolve_is_one_soft_cut_at_its_middle(tmp_path, length):
    frames = dissolve(shot(6, 50), shot(7, 50), length)
    found = cuts.find(save(tmp_path / "mix.mp4", frames))
    assert [cut.kind for cut in found] == ["soft"]
    assert found[0].at == pytest.approx((50 - length / 2) / FPS, abs=0.09)


def test_a_dip_to_black_is_one_cut_and_fades_at_the_ends_are_none(tmp_path):
    fade = np.linspace(0, 1, 10)
    a, b = shot(8, 40), shot(9, 40)
    for frames in (a, b):
        for k, s in enumerate(fade):
            frames[k] = (frames[k] * s).astype(np.uint8)
            frames[-1 - k] = (frames[-1 - k] * s).astype(np.uint8)
    sig = cuts.signal(save(tmp_path / "dip.mp4", a + b))
    found = cuts.find(sig)
    assert len(found) == 1
    assert found[0].at == pytest.approx(40 / FPS, abs=0.09)
    assert sig.black[0]
    assert sig.black[-1]
    assert not sig.black[20]


def test_film_inside_a_30_fps_file_gives_the_same_seconds(tmp_path):
    film = shot(10, 48, speed=0.3) + shot(11, 48, speed=0.3)
    index = (np.arange(120) * 24 // 30).astype(int)  # every fourth picture is shown twice
    sig = cuts.signal(save(tmp_path / "pulldown.mp4", [film[k] for k in index], fps=30))
    assert sig.fps == 30
    assert sig.still.sum() == pytest.approx(24, abs=1)
    assert times(cuts.find(sig)) == pytest.approx([2.0], abs=1 / 60)


def test_uneven_frames_keep_the_true_seconds(tmp_path):
    """A phone writes fewer frames when little happens: here ten a second at first, then thirty."""
    master = save(tmp_path / "even.mp4", shot(16, 60, speed=0.2) + shot(17, 75, speed=0.2), fps=30)
    media.run([*media.FFMPEG, "-i", str(master), "-vf", "select='gte(t,1.5)+not(mod(n,3))'",
               "-fps_mode", "vfr", str(tmp_path / "uneven.mp4")])
    assert times(cuts.find(tmp_path / "uneven.mp4")) == pytest.approx([2.0], abs=0.05)


def test_close_cuts_and_short_ends(tmp_path):
    frames = shot(12, 4) + shot(13, 30) + shot(14, 8) + shot(15, 30)
    path = save(tmp_path / "short.mp4", frames)
    assert times(cuts.find(path)) == pytest.approx([34 / FPS, 42 / FPS])  # not the 4 frame start
    assert len(cuts.find(path, min_shot=0.1)) == 3
    assert len(cuts.find(path, min_shot=0.5)) == 1


def test_near_takes_a_second_look(tmp_path):
    """A jump inside one framing: the backdrop stays and one figure is suddenly elsewhere."""
    frames = [world(20)[90:270, 100:420].copy() for _ in range(60)]
    for k, frame in enumerate(frames):
        x = (60 if k < 30 else 95) + k // 6
        cv2.rectangle(frame, (x, 60), (x + 60, 180), (200, 40, 60), -1)
    sig = cuts.signal(save(tmp_path / "jump.mp4", frames))
    assert cuts.find(sig) == []
    cut = cuts.near(sig, 1.4)
    assert cut is not None
    assert cut.at == pytest.approx(30 / FPS, abs=1e-6)
    assert cuts.near(sig, 2.2, within=0.3) is None


def test_a_signal_made_by_hand_works_without_pictures():
    score = np.full(48, 1.0)
    score[[0, 20]] = 0, 30
    ratio = np.where(score > 10, 30.0, 1.0)
    nothing = np.zeros(48, bool)
    sig = cuts.Signal(np.arange(48) / 24, score, ratio, nothing, nothing, 24.0)
    assert cuts.find(sig) == [cuts.Cut(20 / 24, 30.0, "hard")]
    assert cuts.near(sig, 1.0) == cuts.Cut(20 / 24, 30.0, "hard")
    assert cuts.near(sig, 1.8, within=0.2) is None


def test_a_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(media.ToolError, match="no such file"):
        cuts.find(tmp_path / "nothing.mp4")
