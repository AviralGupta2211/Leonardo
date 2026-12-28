"""Motion exchange controls. No USD reader or host required."""

import importlib
import json
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
samples = importlib.import_module("experiments.shutter_exchange.samples")
exchange = importlib.import_module("experiments.shutter_exchange.exchange")
kinetic = importlib.import_module("experiments.shutter_exchange.kinetic")
owner = importlib.import_module("experiments.shutter_exchange.owner")
report = importlib.import_module("experiments.shutter_exchange.report")


def test_guard_grid():
    train, test = samples.grid()
    assert (len(train), len(test)) == (797, 796)
    assert (train[:-1] < test).all() and (test < train[1:]).all()
    assert samples.inside_exposure(test).sum() == 336
    for rate in (1, 2, 4, 8, 16, 32):
        keys = samples.fixed(train, rate)
        assert keys[0] == 0 and keys[-1] == len(train) - 1
        assert set(samples.CENTRES).issubset(train[keys])
        assert len(keys) == 3 + int(23 * rate) + 2 * int(0.21 * rate)
    for illegal in (True, 0, 1.0, 3, 33):
        with pytest.raises(ValueError, match="rate"):
            samples.fixed(train, illegal)


def test_pose_conditioning():
    x, r, f = kinetic.sample(samples.CENTRES)
    r0 = r.copy()
    r[:, 0, :3] *= 1 + 1e-7
    before = r.copy()
    points, rotation, lens = samples.rigid_trial((x, r, f))
    assert np.allclose(rotation, r0, rtol=0, atol=1e-12)
    assert np.array_equal(r, before)
    assert points is x and lens is f
    for bad in (-1.0, 1.0002):
        r[3, 0, :3] = r0[3, 0, :3] * bad
        with pytest.raises(ValueError, match="nonrigid"):
            samples.rigid_trial((x, r, f))


def test_poses_need_their_own_gate():
    train, test = samples.grid()
    batch = kinetic.sample(train)
    guards = samples.optical_guards(train, *batch[1:])
    assert len(guards) > len(samples.fixed(train, 1))
    r, f = samples.at(train[guards], samples.take(batch[1:], guards), train)
    assert np.linalg.norm(r[:, :3, 3] - batch[1][:, :3, 3], axis=1).max() <= 25e-6
    assert np.max(abs(f - batch[2])) < 0.015
    good = {
        "in_view": 1,
        "pixel": 1.0,
        "world_um": 65.0,
        "camera_m": 5e-5,
        "basis": 0.0005,
        "lens_mm": 0.03,
    }
    assert samples.passes(good)
    for k, value in good.items():
        assert not samples.passes({**good, k: 0 if k == "in_view" else value * 1.0001})
        assert not samples.passes({**good, k: np.nan})
    assert np.array_equal(samples.direction(batch, True)[2], batch[2].astype(float) * 1.025)
    assert samples.direction(batch, False) is batch
    assert not np.intersect1d(train[guards], test).size


@pytest.mark.parametrize(
    "suffix,extra",
    [
        (".usdc", b""),
        (".usda", b"@asset@"),
        (".usda", b"<link>"),
        (".usda", b"\\"),
        (".usda", b"\x00"),
        (".usda", b" " * 1048576 + b"\xe0"),
    ],
)
def test_generated_text_guard(tmp_path, suffix, extra):
    path = tmp_path / ("motion" + suffix)
    path.write_bytes(b"#usda 1.0\n" + extra)
    with pytest.raises(ValueError):
        exchange.contained(path)


def test_faces():
    face = np.array([[0, 2, 1], [1, 2, 3]], dtype=np.int32)
    owner.topology(face, 4)
    for bad in (
        face[:1],
        face.astype(float),
        face[:, 0],
        face[:, ::2],
        face - 1,
        face[:, [0, 0, 2]],
    ):
        with pytest.raises(ValueError):
            owner.topology(bad, 4)


def test_release_and_sample_pins(tmp_path):
    tmp_path = tmp_path.resolve()
    a = tmp_path / "Adaptive"
    a.mkdir()
    file = a / "Returned.npz"
    _, times = samples.grid()
    x, r, lens = kinetic.sample(times)
    np.savez(file, times=times, points=x, poses=r, lenses=lens)
    row = samples.score(times, (x, r, lens), (x, r, lens))
    doc = {
        "source": None,
        "case": "ribbon",
        "frames": 24,
        "shutter": [-0.21, 0.21],
        "gates": dict.fromkeys(report.GATES, True),
        "host": {"returned": owner.digest(file), "base": {"withheld": row}},
    }
    receipt = tmp_path / "Result.json"

    def seal():
        receipt.write_text(json.dumps(doc))
        return owner.digest(receipt)

    original = seal()
    clock, actual, _ = report.reopened(tmp_path, original)
    assert np.array_equal(clock, times) and np.array_equal(actual[0], x)
    doc["source"] = "not public"
    seal()
    with pytest.raises(ValueError, match="changed result"):
        report.reopened(tmp_path, original)
    with pytest.raises(ValueError, match="public ribbon"):
        report.reopened(tmp_path, seal())
    doc["source"] = None
    doc["gates"]["exact_undo"] = False
    with pytest.raises(ValueError, match="failed transfer"):
        report.reopened(tmp_path, seal())
    doc["gates"]["exact_undo"] = True
    row["pixel"] = 1
    with pytest.raises(ValueError, match="observation mismatch"):
        report.report(tmp_path, seal())
    file.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="changed samples"):
        report.reopened(tmp_path, seal())
    file.unlink()
    with pytest.raises(FileNotFoundError):
        report.reopened(tmp_path, seal())


def test_no_links(tmp_path):
    tmp_path = tmp_path.resolve()
    f = tmp_path / "source"
    f.write_bytes(b"test")
    link = tmp_path / "copy"
    link.symlink_to(f)
    with pytest.raises(ValueError, match="physical"):
        owner.digest(link)
    (tmp_path / "duplicate").hardlink_to(f)
    with pytest.raises(ValueError, match="physical"):
        owner.digest(f)


def clock():
    return SimpleNamespace(
        unit_settings=SimpleNamespace(scale_length=1.0),
        render=SimpleNamespace(
            frame_map_old=100,
            frame_map_new=100,
            use_motion_blur=True,
            motion_blur_position="CENTER",
            motion_blur_shutter=np.float32(0.42),
        ),
        cycles=SimpleNamespace(rolling_shutter_type="NONE"),
    )


@pytest.mark.parametrize(
    "area,field,bad",
    [
        ("unit_settings", "scale_length", 0.01),
        ("unit_settings", "scale_length", 1.001),
        ("unit_settings", "scale_length", np.nan),
        ("render", "motion_blur_position", "START"),
        ("render", "motion_blur_position", "END"),
        ("render", "motion_blur_shutter", 0.5),
        ("render", "use_motion_blur", False),
        ("render", "frame_map_new", 101),
        ("cycles", "rolling_shutter_type", "TOP"),
    ],
)
def test_units_and_shutter_on_both_sides(monkeypatch, tmp_path, area, field, bad):
    host = importlib.import_module("experiments.shutter_exchange.host")
    scene = clock()
    owner.check_space_time(scene)
    setattr(getattr(scene, area), field, bad)
    error = "metre scale" if area == "unit_settings" else "centred global"
    with pytest.raises(ValueError, match=error):
        host.check_scene(None, scene, None)
    # Never parse a scene. Stop at the owner's metadata check.
    import sys

    src = tmp_path.resolve() / "Scene.blend"
    src.write_bytes(b"double")
    mock = SimpleNamespace(
        context=SimpleNamespace(scene=scene),
        ops=SimpleNamespace(wm=SimpleNamespace(open_mainfile=lambda **_: {"FINISHED"})),
    )
    monkeypatch.setitem(sys.modules, "bpy", mock)
    with pytest.raises(ValueError, match=error):
        owner.produce(samples.CENTRES, src, owner.digest(src))


def test_recheck_after_seeking(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace())
    scene = clock()

    def seek(*_, **kwargs):
        scene.render.motion_blur_position = "END"

    scene.frame_set = seek
    obj = SimpleNamespace(data=SimpleNamespace(vertices=[None] * 3))
    with pytest.raises(ValueError, match="centred global"):
        owner.read(scene, obj, None, np.array([[0, 1, 2]], dtype=np.int32), [1.2])
