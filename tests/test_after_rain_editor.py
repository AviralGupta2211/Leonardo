"""Offline edit controls. Set AFTER_RAIN_BLENDER to opt into a real Blender 4.5 round trip."""

import hashlib
import itertools
import json
import os
import wave
from pathlib import Path

import pytest

from experiments.after_rain import editor, vse

ROLL = (45, 109, 165)
RANGES = ((1, 53), (45, 109), (101, 173), (165, 241))


def test_every_independent_roll_has_frames_on_both_sides():
    for starts in itertools.product(range(45, 54), range(101, 110), range(165, 174)):
        *rows, title = vse.layout(starts)
        assert title[1:] == ("Overlays", 3, 209, 241, 209, 241)
        clock = []
        for i, (_, folder, lane, lo, hi, start, stop) in enumerate(rows):
            assert (folder, lane, lo, hi) == (f"Plates/{i + 1:02}", 1 + i % 2, *RANGES[i])
            assert lo <= start < stop <= hi
            clock.extend(range(start, stop))
        assert clock == list(range(1, 241))
        assert [row[-2] for row in rows] == [1, *starts]


@pytest.mark.parametrize(
    "bad",
    [
        (),
        (49, 105),
        [49, 105, 169],
        (49.0, 105, 169),
        (44, 105, 169),
        (49, 110, 169),
        (49, 105, 174),
    ],
)
def test_invalid_starts_rejected_before_io(tmp_path, bad):
    with pytest.raises(ValueError, match="three integer starts"):
        editor.make(tmp_path, bad, Path("unused"))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", ["Cut.blend", "Pictures"])
def test_no_overwrite_even_through_broken_link(tmp_path, name):
    target = tmp_path / name
    target.symlink_to(tmp_path / "absent")
    with pytest.raises(FileExistsError):
        editor.make(tmp_path, vse.STARTS, Path("unused"))
    assert target.is_symlink()


def _wave(path, samples, rate=48000):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", ""))
        wav.writeframes(samples.astype("<i2").tobytes())


def test_exact_stereo_and_tail(tmp_path):
    np = pytest.importorskip("numpy")
    path = tmp_path / "Editor.wav"
    samples = np.zeros((480000, 2), dtype=np.int32)
    samples[[0, 96000, -1]] = [(1, -2), (-32768, 32767), (-79, 91)]
    for pad in (0, 128, 1023):
        _wave(path, np.pad(samples, ((0, pad), (0, 0))))
        report = editor._sound(samples, path)
        assert report == {
            "max_pcm_delta": 0,
            "editor_silent_padding": pad,
            "pcm_sha256": hashlib.sha256(samples.astype("<i2").tobytes()).hexdigest(),
        }
    changed = samples.copy()
    changed[96000, 1] -= 1
    _wave(path, changed)
    with pytest.raises(ValueError, match="PCM delta 1 at sample 96000 on R"):
        editor._sound(samples, path)
    for invalid in (
        samples[1:],
        np.roll(samples, 1, axis=0),
        samples[:, ::-1],
        np.pad(samples, ((0, 1024), (0, 0))),
        np.vstack([samples, [0, 1]]),
    ):
        _wave(path, invalid)
        with pytest.raises(ValueError):
            editor._sound(samples, path)
    _wave(path, samples, 44100)
    with pytest.raises(ValueError, match="sound format"):
        editor._sound(samples, path)


def _fixture(root):
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    y, x = np.indices((180, 320), dtype=np.uint32)
    for n, (lo, hi) in enumerate(RANGES, 1):
        folder = root / "Plates" / f"{n:02}"
        folder.mkdir(parents=True)
        for f in range(lo, hi):
            # Spatial ramps, a unique clock and unmistakably different shots, in OpenCV order.
            bgr = np.dstack((257 * x + 17 * y + f, 317 * y + n * 11791, 257 * f + 3 * x))
            assert cv2.imwrite(str(folder / f"{f:04}.png"), bgr.astype(np.uint16))
        (folder / f"{lo:04}.json").write_text("{}")
    (root / "Overlays").mkdir()
    for f in range(209, 241):
        bgra = np.dstack((y + f, 2 * x, x + 3 * y, x + 5 * f))
        assert cv2.imwrite(str(root / "Overlays" / f"{f:04}.png"), bgra.astype(np.uint8))
    (root / "Audio").mkdir()
    samples = np.arange(960000, dtype=np.int32).reshape(-1, 2) * 71 % 40001 - 20000
    samples[-1024:] = 0
    _wave(root / "Audio/Mix.wav", samples)


def test_unused_handle_integrity_and_input_errors(tmp_path):
    _fixture(tmp_path)
    cv2 = pytest.importorskip("cv2")
    rows = vse.layout(ROLL)
    signature = editor._sources(tmp_path, rows)
    assert signature == editor._sources(tmp_path, vse.layout(vse.STARTS))
    before = _snapshot(tmp_path)
    with pytest.raises(FileNotFoundError):
        editor.make(tmp_path, ROLL, tmp_path / "missing-blender")
    assert _snapshot(tmp_path) == before
    handle = tmp_path / "Plates/01/0052.png"
    good = handle.read_bytes()
    handle.write_bytes(handle.with_name("0051.png").read_bytes())
    assert editor._sources(tmp_path, rows) != signature
    # Retain the header and IEND chunk so only a real decode notices the lost image.
    handle.write_bytes(good[:33] + good[-12:])
    with pytest.raises(ValueError, match="bad raster"):
        editor.make(tmp_path, ROLL, Path("unused"))
    handle.write_bytes(good)
    bgr = cv2.imread(str(handle), cv2.IMREAD_UNCHANGED)
    assert cv2.imwrite(str(handle), bgr[:, :-2])
    with pytest.raises(ValueError, match="Wrong size"):
        editor.make(tmp_path, ROLL, Path("unused"))
    assert cv2.imwrite(str(handle), (bgr >> 8).astype("uint8"))
    with pytest.raises(ValueError, match="Expected RGB16"):
        editor.make(tmp_path, ROLL, Path("unused"))
    handle.write_bytes(good)
    layer = tmp_path / "Overlays/0209.png"
    title = layer.read_bytes()
    layer.write_bytes(good)
    with pytest.raises(ValueError, match="unexpected PNG"):
        editor.make(tmp_path, ROLL, Path("unused"))
    layer.write_bytes(title)
    extra = layer.with_name("0208.png")
    extra.write_bytes(title)
    with pytest.raises(ValueError, match="Wrong frame set"):
        editor.make(tmp_path, ROLL, Path("unused"))
    extra.unlink()
    mix = tmp_path / "Audio/Mix.wav"
    np = pytest.importorskip("numpy")
    _wave(mix, np.zeros((479999, 2), dtype="<i2"))
    with pytest.raises(ValueError, match="480000"):
        editor.make(tmp_path, ROLL, Path("unused"))
    assert not (tmp_path / "Pictures").exists() and not (tmp_path / "Cut.blend").exists()


def test_conform_and_independent_picture_faults(tmp_path):
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    _fixture(tmp_path)
    probes = tmp_path / "Native"
    probes.mkdir()
    expected, previews = [], []
    for f in range(1, 241):
        name = f"{f:04}.png"
        shot = 1 if f < 45 else 2 if f < 109 else 3 if f < 165 else 4
        src = tmp_path / "Plates" / f"{shot:02}" / name
        base = cv2.imread(str(src), cv2.IMREAD_UNCHANGED).astype("float64")
        if f >= 209:
            layer = cv2.imread(str(tmp_path / "Overlays" / name), cv2.IMREAD_UNCHANGED)
            weight = layer[:, :, 3:] / 255.0
            base = np.rint(base * (1 - weight) + layer[:, :, :3] * weight * 257)
        expected.append(hashlib.sha256(base[:, :, ::-1].astype("<u2").tobytes()).hexdigest())
        native = np.rint(base / 257).astype("uint8")
        native[7, 5, 0] ^= 1
        previews.append(hashlib.sha256(native[:, :, ::-1].tobytes()).hexdigest())
        assert cv2.imwrite(str(probes / name), native)
    args = tmp_path, ROLL, probes, (320, 180)
    assert editor._conform(*args, check=False) == {
        "lossless": expected,
        "preview": previews,
        "editor_rgb8_max_delta": 1,
    }
    disk = tmp_path / "Pictures/0001.png"
    good = disk.read_bytes()
    image = cv2.imread(str(disk), cv2.IMREAD_UNCHANGED)
    image[8, 9, 2] ^= 1
    assert cv2.imwrite(str(disk), image)
    with pytest.raises(ValueError, match=r"Lossless frame 1 differs by 1 at pixel \(9, 8\) in R"):
        editor._conform(*args, check=True)
    assert cv2.imwrite(str(disk), (image >> 8).astype("uint8"))
    with pytest.raises(ValueError, match="Expected RGB16 PNG"):
        editor._conform(*args, check=True)
    disk.write_bytes(good)
    first = probes / "0001.png"
    native = cv2.imread(str(first), cv2.IMREAD_UNCHANGED)
    native[0, 0, 2] += 2
    assert cv2.imwrite(str(first), native)
    with pytest.raises(ValueError, match="VSE frame 1 differs by 2"):
        editor._conform(*args, check=True)


def _snapshot(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.stat().st_size) for p in root.rglob("*")}


def test_relocate_real_editor(tmp_path):
    program = os.environ.get("AFTER_RAIN_BLENDER")
    if not program:
        pytest.skip("Set AFTER_RAIN_BLENDER to an installed Blender 4.5 binary")
    root = tmp_path / "stage"
    _fixture(root)
    before = _snapshot(root)
    result = editor.make(root, ROLL, Path(program))
    assert json.loads(json.dumps(result)) == result
    assert result["max_pcm_delta"] == 0 and 0 <= result["editor_silent_padding"] < 1024
    assert result["editor_rgb8_max_delta"] <= 1
    for key in ("preview", "lossless"):
        assert len(result[key]) == len(set(result[key])) == 240
    assert result["project"] == hashlib.sha256((root / "Cut.blend").read_bytes()).hexdigest()
    moved = root.rename(tmp_path / "Relocated package")
    snapshot = _snapshot(moved)
    assert before.items() <= snapshot.items()
    assert snapshot.keys() - before.keys() == {
        Path("Cut.blend"),
        Path("Pictures"),
        *(Path(f"Pictures/{i:04}.png") for i in range(1, 241)),
    }
    assert editor.make(moved, ROLL, Path(program), check=True) == result
    assert _snapshot(moved) == snapshot
    with pytest.raises(FileExistsError):
        editor.make(moved, vse.STARTS, Path(program))
