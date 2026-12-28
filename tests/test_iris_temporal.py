"""Original deterministic controls. No production frames or optional imports at collection."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest


@pytest.fixture(scope="module")
def film():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    from experiments.iris import temporal

    threads = cv2.getNumThreads()
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    yield temporal, np
    cv2.setNumThreads(threads)


@pytest.fixture
def pan(film):
    """A scrolling texture under a broad travelling light and a gradual exposure lift."""
    t, np = film
    texture = np.random.default_rng(241).uniform(28, 125, (64, 128, 3))
    x = np.arange(96)[None, :, None]

    def run(edits=None):
        def source(frame):
            n = frame
            if edits == "holds" and frame in (6, 15):
                n -= 1
            shift = n + 3 if edits == "jitter" and frame == 12 else n
            light = n * 0.4 + 12 * np.exp(-(((x - n * 3) / 14) ** 2))
            data = texture[:, shift : shift + 96] + light
            if edits == "pops" and frame == 5:
                data += 26
            if edits == "pops" and frame == 16:
                data[27:38, 52:63, 0] += 100
            raw = (data * 257).astype(np.uint16).repeat(4, 0).repeat(4, 1)
            if edits == "holds" and frame == 15:
                raw += 8
            return raw

        return t._shot(1, 21, source, hashlib.sha256())

    return run


def test_motion_and_light_sweep_vs_jitter(pan):
    clean = pan()
    worst = clean["residual"][0]
    assert not clean["weak_tracking"]
    assert worst["motion_p90_px"] == pytest.approx(4, abs=0.5)
    assert worst["residual"] < clean["freeze"][0]["change"] * 0.1
    assert abs(clean["exposure_pop"][0]["pop_y"]) < 1
    jitter = pan("jitter")["residual"][0]
    assert jitter["frame"] == 12 and jitter["residual"] > 10 * worst["residual"]


def test_rank_exposure_and_local_colour_flash(pan):
    shot = pan("pops")
    pop = shot["exposure_pop"][0]
    assert pop["frame"] == 5 and pop["pop_y"] == pytest.approx(26, abs=1)
    assert {p["frame"] for p in shot["exposure_step"][:2]} == {5, 6}
    flash = shot["local"][0]
    assert flash["frame"] == 16 and flash["patch"] > 90
    x, y, w, h = flash["xywh"]
    assert 208 <= x <= 252 - w and 108 <= y <= 152 - h and w == h == 36


def test_exact_and_near_hold_rank_ahead_of_motion(pan):
    shot = pan("holds")
    assert shot["exact_repeats"] == [6]
    assert [p["frame"] for p in shot["freeze"][:2]] == [6, 15]
    assert shot["freeze"][1]["change_ratio"] < 0.01


@pytest.mark.parametrize("cut", [61, 65, (61, 130, 208, 277)])
def test_cut_isolation_and_exclusive_report(film, tmp_path, monkeypatch, cut):
    t, np = film
    starts = [1, *cut] if isinstance(cut, tuple) else [1, cut, 133, 205, 277]
    seen = []

    def load(path):
        f = int(path.stem)
        seen.append(f)
        i = sum(f >= a for a in starts) - 1
        # Huge real cuts, constant slow lift within each shot.
        return np.full(
            (48, 64, 3), (25, 190, 50, 171, 39)[i] * 257 + 64 * (f - starts[i]), np.uint16
        )

    monkeypatch.setattr(t, "_read", load)
    with TemporaryDirectory(dir=tmp_path) as folder:
        for f in range(1, 361):
            (Path(folder) / f"{f:04}.png").touch()
        out = tmp_path / "report.json"
        value = ",".join(map(str, cut)) if isinstance(cut, tuple) else str(cut)
        args = [folder, str(out)] + (["--cut", value] if cut != 61 else [])
        t.main(args)
        with pytest.raises(FileExistsError):
            t.main(args)
    assert seen == list(range(1, 361))
    shots = json.loads(out.read_text())["shots"]
    assert [s["first"] for s in shots] == starts
    assert [s["last"] for s in shots] == [a - 1 for a in starts[1:]] + [360]
    for shot in shots:
        assert not shot["exact_repeats"]
        assert abs(shot["exposure_step"][0]["step_y"]) < 0.26
        assert abs(shot["exposure_pop"][0]["pop_y"]) < 0.001
        assert all(shot["first"] < p["frame"] < shot["last"] for p in shot["local"])


def test_strict_rgb16_input_and_incomplete_set(film, tmp_path):
    t, np = film
    with TemporaryDirectory(dir=tmp_path) as folder:
        path = Path(folder) / "0001.png"
        pixels = np.full((1080, 1920, 3), [43, 257, 65531], np.uint16)
        assert t.cv2.imwrite(str(path), pixels)
        assert np.array_equal(t._read(path), pixels)
        with pytest.raises(ValueError, match="0360"):
            t.scan(path.parent)
        assert t.cv2.imwrite(str(path), pixels.astype(np.uint8))
        with pytest.raises(ValueError, match="RGB16"):
            t._read(path)


def test_local_noise_against_rotating_ribs(film):
    t, np = film
    y, x = np.mgrid[-128:128, -192:192]
    r, theta = np.hypot(x, y), np.arctan2(y, x)
    ring = (r > 50) & (r < 116)
    noise = np.random.default_rng(156).choice([-27, 27], size=(10, 10)).repeat(4, 0).repeat(4, 1)

    def source(f):
        ribs = 35 * np.cos(28 * (theta + 0.019 * f))
        image = np.where(ring, 104 + ribs, 23)
        if f == 9:
            image[108:148, 252:292] += noise
        return np.repeat((image * 257).astype(np.uint16)[:, :, None], 3, axis=2)

    result = t._shot(1, 17, source, hashlib.sha256())
    hit, runner_up = result["local"][:2]
    assert hit["frame"] == 9 and hit["patch"] > 2 * runner_up["patch"]
    x0, y0, w, h = hit["xywh"]
    assert 252 <= x0 + w / 2 < 292 and 108 <= y0 + h / 2 < 148


def test_no_match_is_reported_as_weak_tracking(film):
    t, np = film

    def source(f):
        return np.full((64, 64, 3), 10000 * f, np.uint16)

    shot = t._shot(1, 5, source, hashlib.sha256())
    assert shot["weak_tracking"] == [2, 3, 4]
    assert shot["residual"] == shot["local"] == []
    assert shot["exposure_step"][0]["step_y"] > 38


def test_occlusion_does_not_hide_a_supported_patch(film):
    t, np = film
    before = np.full((64, 96, 3), 30, np.float32)
    middle, after = before.copy(), before.copy()
    # A bright transient on a tiny island with occluded surroundings cannot
    # displace a weaker flash supported by both neighbours across a full patch.
    after[:, :42] = 180
    after[6:11, 8:13] = 30
    middle[6:11, 8:13] = 245
    middle[35:44, 56:65] = 60
    grid = np.indices((64, 96), dtype=np.float32)[::-1].transpose(1, 2, 0)
    hit = t._residual(before, middle, after, grid)
    assert hit["xywh"] == [224, 140, 36, 36] and hit["patch_support"] == 1
