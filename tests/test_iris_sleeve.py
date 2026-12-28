"""Reference integrals and rejection cases for the diagnostic sleeve exposure."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

from experiments.iris import sleeve


def strip():
    y, x = np.mgrid[0:301:10, 0:1920:20]
    samples = np.ones((3, *x.shape, 6), dtype=np.float32)
    for pose, dx in zip(samples, (-20, 0, 20), strict=True):
        pose[..., 0], pose[..., 1] = x + dx, y
    return samples


def integrated(width):
    signal = np.cos(np.arange(1920) * 2 * np.pi / 20)
    return np.rint(32000 + 10000 * np.sinc(width) * signal).astype(np.uint16)


def plate():
    image = np.empty((1080, 1920, 3), dtype=np.uint16)
    image[:] = integrated(0.42)[None, :, None]
    return image


def test_translation_recovers_box_integral():
    image = plate()
    output, metrics = sleeve.combine(image, strip(), 85)
    assert metrics["rms_px"] < 1e-4
    # Bilinear lookup has a 1/32-pixel phase grid.
    np.testing.assert_allclose(output[160, 70:1850, 0], integrated(0.84)[70:1850], atol=56)
    assert np.array_equal(output[300:], image[300:])
    assert np.array_equal(output[:, -3:], image[:, -3:])
    assert np.array_equal(image[0, :, 0], integrated(0.42))


def test_exposure_fades_and_ends_exactly():
    image, poses = plate(), strip()
    for frame in (71, 108):
        output, metrics = sleeve.combine(image, poses, frame)
        assert metrics["weighted_area_px"] == 0
        assert np.array_equal(image, output)
    start, early = sleeve.combine(image, poses, 72)
    full, middle = sleeve.combine(image, poses, 78)
    assert 0 < early["weighted_area_px"] < middle["weighted_area_px"]
    assert full[160, 500, 1] < start[160, 500, 1] < image[160, 500, 1]


@pytest.mark.parametrize("fault", ["visibility", "rank", "residual", "area"])
def test_unsupported_motion_rejected(fault):
    poses = strip()
    if fault == "visibility":
        poses[2, ..., 5] = 0
    if fault == "rank":
        poses[..., 1] = 1
    if fault == "residual":
        poses[2, ::2, ..., 0] += 25
    if fault == "area":
        poses[..., 1] += 320
    with pytest.raises(ValueError, match="insufficient|unreliable"):
        sleeve.field(poses)


@pytest.mark.parametrize("frame", [70, 109])
def test_fails_closed_on_wrong_plate(frame):
    with pytest.raises(ValueError, match="plate"):
        sleeve.combine(plate(), strip(), frame)
    with pytest.raises(ValueError, match="plate"):
        sleeve.combine(plate().astype(np.uint8), strip(), 75)


def test_never_replaces_output_or_an_owner(tmp_path):
    root = tmp_path / "Source"
    root.mkdir()
    dest = tmp_path / "Output"
    dest.symlink_to(tmp_path / "Missing")
    for path in (dest, root / "Inside"):
        with pytest.raises(ValueError, match="external"):
            sleeve.generate(root, "unused", tmp_path, "unused", path)
    assert dest.is_symlink() and not list(root.iterdir())


def test_phase_wrap_is_counted_only_across_observed_pairs(monkeypatch):
    from experiments.iris import sleeve_take

    def focus(_):
        return {"frames_bgr16_le_sha256": "abc", "result": {"ok": True}, "errors": {}}

    def motion(_):
        values = (0.49, -0.44, None, 0.34, -0.16, None, -0.26)
        return {
            "frames_bgr16_le_sha256": "abc",
            "pairs": [{"frame": f, "cycles": x} for f, x in enumerate(values, 66)],
        }

    monkeypatch.setattr(sleeve_take.focus_check, "run", focus)
    monkeypatch.setattr(sleeve_take.phase, "run", motion)
    sample = sleeve_take.inspect(None)
    assert sample["ambiguous"] == 2 and sample["jumps"] == [67] and sample["pairs"] == 7
    monkeypatch.setattr(sleeve_take.phase, "run", lambda _: {"frames_bgr16_le_sha256": "bad"})
    with pytest.raises(ValueError, match="picture drift"):
        sleeve_take.inspect(None)


@pytest.mark.parametrize("damage", [None, "source", "prediction", "bottom", "first", "take"])
def test_trial_binds_replacements_and_limits_changes(tmp_path, monkeypatch, damage):
    import hashlib

    from experiments.iris import sleeve_take
    from experiments.iris.finish import sha

    def read(path):
        return np.frombuffer(path.read_bytes(), np.uint8)

    monkeypatch.setattr(sleeve_take, "_read", read)
    pair, shot, out = (tmp_path / name for name in ("Pair", "Shot", "Assembled"))
    src, rep = pair / "Retimed/Pictures", shot / "Pictures"
    for p in (src, rep, out):
        p.mkdir(parents=True)
    digest = hashlib.sha256()
    replacements = {}
    for i in range(1, 73):
        image = src / f"{i:04}.png"
        image.write_bytes(bytes([i]) * 303)
        digest.update(sha(image).encode("ascii"))
        frame = i + 60
        if frame in sleeve.PULL:
            data = bytearray(image.read_bytes())
            if frame not in (71, 108) or (frame == 71 and damage == "first"):
                data[12] += 1
            if frame == 90 and damage == "bottom":
                data[300] += 1
            patch = rep / f"{frame:04}.png"
            patch.write_bytes(data)
            replacements[str(frame)] = {"input": sha(image), "output": sha(patch)}

    if damage == "source":
        (src / "0031.png").write_bytes(b"stale")
    if damage == "prediction":
        (rep / "0091.png").write_bytes(b"new")
    if damage == "take":
        (src / "0003.png").write_bytes(b"changed")
    proof = {
        "alternate": {"scene": "a"},
        "deliveries": {"Retimed": {"pictures_sha256": digest.hexdigest()}},
    }
    args = pair, proof, shot, {"frames": replacements, "scene": "a"}, out
    if damage:
        with pytest.raises(ValueError, match="different|outside"):
            sleeve_take.assemble(*args)
    else:
        sleeve_take.assemble(*args)
        assert len(list(out.iterdir())) == 72
        assert (out / "0031.png").read_bytes() == (rep / "0091.png").read_bytes()
        assert (out / "0004.png").read_bytes() == (src / "0004.png").read_bytes()
