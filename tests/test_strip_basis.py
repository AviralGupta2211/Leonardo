"""Host regressions for the locked product shot. No renderer or NumPy required."""

import hashlib
import json
import math
import sys
from array import array
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from leonardo.studio import strip_basis
from leonardo.studio.strip_basis import synthesize, weights


def test_standalone_import_without_worker_dependencies(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(strip_basis.__file__).parent))
    for module in ("bpy", "numpy", "strip_basis"):
        monkeypatch.setitem(sys.modules, module, None)
    del sys.modules["strip_basis"]
    import strip_basis as standalone

    assert standalone.weights(1) == weights(1)


def test_gaussian_conserves_power_and_moves_right_through_all_frames():
    previous = -1
    for frame in range(1, 97):
        powers = weights(frame)
        assert isinstance(powers, tuple) and len(powers) == 7
        assert all(type(p) is float and math.isfinite(p) and p > 0 for p in powers)
        assert math.fsum(powers) == pytest.approx(1, abs=3e-16)
        assert math.fsum(13.7 * p for p in powers) == pytest.approx(13.7, abs=4e-15)
        assert powers == pytest.approx(weights(97 - frame)[::-1], rel=2e-14, abs=0)
        center = 6 * ((frame - 1) / 95)
        for j in range(6):
            ratio = math.exp((center - j - 0.5) / 0.82**2)
            assert powers[j + 1] / powers[j] == pytest.approx(ratio, rel=2e-14)
        position = math.fsum((0.058 + 0.015 * (j - 3)) * p for j, p in enumerate(powers))
        assert position > previous
        previous = position


@pytest.mark.parametrize("frame", [False, True, 0, -1, 97, 1.0, "42", None, math.nan, math.inf])
def test_invalid_frames(frame):
    with pytest.raises(ValueError, match="frame"):
        weights(frame)


class Block:
    animation_data = None
    material_slots = ()

    def __init__(self, **fields):
        vars(self).update(fields)

    def animation_data_clear(self):
        self.animation_data = None


@pytest.fixture
def shot(tmp_path):
    (tmp_path / "frames").mkdir()
    action = NS(fcurves=[NS(data_path="energy")])
    keys = NS(action=action, drivers=[], nla_tracks=[])
    strips = [Block(data=Block(type="AREA", animation_data=keys)) for _ in range(7)]
    camera = Block(data=Block(type="ORTHO"))
    base = Block(data=Block(type="AREA", energy=1.75))
    render = NS(
        engine="CYCLES",
        fps=24,
        fps_base=1,
        resolution_percentage=100,
        resolution_x=640,
        resolution_y=360,
        use_border=False,
        use_motion_blur=False,
        image_settings=NS(linear_colorspace_settings=NS()),
    )
    scene = Block(
        name="Product",
        frame_start=1,
        frame_end=96,
        frame_step=1,
        render=render,
        camera=camera,
        objects=[camera, base, *strips],
        world=Block(),
        use_nodes=False,
        view_settings=NS(view_transform="AgX"),
        frame_set=lambda f: setattr(scene, "frame", f),
    )
    return NS(root=tmp_path, scene=scene, strips=strips, base=base)


@pytest.mark.parametrize("energy", [False, True, 0, -1, math.nan, math.inf, -math.inf, "3", None])
def test_bad_energy_before_worker_imports(shot, energy):
    with pytest.raises(ValueError, match="energy"):
        synthesize(shot.scene, shot.strips, energy, shot.root)


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s.strips.pop(),
        lambda s: setattr(s.strips[1], "data", s.strips[0].data),
        lambda s: setattr(s.strips[0].data, "type", "POINT"),
        lambda s: s.scene.objects.pop(),
        lambda s: setattr(s.scene, "frame_end", 95),
        lambda s: setattr(s.scene.render, "fps", 25),
        lambda s: setattr(s.scene.render, "resolution_x", 641),
        lambda s: setattr(s.scene.render, "use_motion_blur", True),
        lambda s: setattr(s.scene, "use_nodes", True),
        lambda s: setattr(s.scene.camera.data, "type", "PERSP"),
        lambda s: setattr(s.scene.camera, "animation_data", object()),
        lambda s: setattr(s.scene.camera.data, "animation_data", object()),
        lambda s: setattr(s.scene.world, "node_tree", NS(animation_data=object())),
        lambda s: setattr(s.base.data, "animation_data", object()),
        lambda s: setattr(s.strips[0].data, "node_tree", Block(animation_data=object())),
        lambda s: s.scene.objects.append(Block(data=Block(shape_keys=Block(animation_data=1)))),
        lambda s: s.strips[0].data.animation_data.action.fcurves.append(NS(data_path="color")),
    ],
)
def test_invalid_basis_rejected_before_clearing_keys(shot, change):
    change(shot)
    with pytest.raises(ValueError):
        synthesize(shot.scene, shot.strips, 2, shot.root)
    assert shot.strips[0].data.animation_data
    assert not (shot.root / "basis").exists()


@pytest.mark.parametrize("folder", ["frames", "basis"])
def test_never_overwrite_a_previous_take(shot, folder):
    target = shot.root / folder
    target.mkdir(exist_ok=True)
    original = target / "prior"
    original.write_bytes(b"previous")
    with pytest.raises(FileExistsError):
        synthesize(shot.scene, shot.strips, 2, shot.root)
    assert original.read_bytes() == b"previous"
    assert shot.strips[0].data.animation_data


# One synthetic HDR pixel. Include signed values and an invariant alpha.
FILL = (0.25, 1.5, -0.125, 1.0)
RESPONSE = [(j / 4, (6 - j) ** 2 / 10, (-1) ** j / 8, 0) for j in range(7)]


def direct(powers):
    return [
        base + math.fsum(p * row[c] for p, row in zip(powers, RESPONSE, strict=True))
        for c, base in enumerate(FILL)
    ]


@pytest.fixture
def worker(shot, monkeypatch):
    """Exercise the full file and buffer flow with one representative pixel."""
    state = NS(
        renders=[],
        outputs=[],
        removed=[],
        space="Linear Rec.709",
        is_float=True,
        channels=4,
        bad_source=False,
        bad_mix=False,
    )
    settings = shot.scene.render.image_settings

    def render(*, scene, write_still):
        assert scene == shot.scene.name and shot.scene.frame == 1 and write_still
        assert (settings.file_format, settings.color_depth, settings.color_mode) == (
            "OPEN_EXR",
            "32",
            "RGBA",
        )
        assert settings.exr_codec == "ZIP"
        assert settings.linear_colorspace_settings.name == "Linear Rec.709"
        assert all(s.data.animation_data is None for s in shot.strips)
        assert shot.base.data.energy == 1.75
        powers = [s.data.energy for s in shot.strips]
        state.renders.append(powers)
        values = direct(powers)
        if state.bad_source:
            values[2] = math.inf
        Path(shot.scene.render.filepath).write_bytes(array("f", values).tobytes())
        return {"FINISHED"}

    def load(path, *, check_existing):
        assert not check_existing
        values = array("f", Path(path).read_bytes())
        return NS(
            is_float=state.is_float,
            colorspace_settings=NS(name=state.space),
            size=(shot.scene.render.resolution_x, shot.scene.render.resolution_y),
            channels=state.channels,
            pixels=NS(foreach_get=lambda buf: buf.extend(values)),
        )

    def save(*, filepath, scene):
        assert scene is shot.scene and scene.view_settings.view_transform == "AgX"
        assert settings.color_management == "FOLLOW_SCENE"
        assert (settings.file_format, settings.color_mode, settings.color_depth) == (
            "PNG",
            "RGB",
            "8",
        )
        assert state.output.colorspace_settings.name == "Linear Rec.709"
        assert Path(filepath).name == f"frame_{len(state.outputs) + 1:04d}.png"
        state.outputs.append(tuple(state.mixed))
        Path(filepath).write_bytes(b"png")

    def new(name, width, height, *, alpha, float_buffer):
        assert alpha and float_buffer
        assert (width, height) == (shot.scene.render.resolution_x, shot.scene.render.resolution_y)
        state.output = NS(
            colorspace_settings=NS(),
            update=lambda: None,
            save_render=save,
            pixels=NS(foreach_set=lambda buf: setattr(state, "mixed", buf)),
        )
        return state.output

    def dot(powers, rows, *, out):
        out[:] = array(
            "f",
            (
                sum(p * x for p, x in zip(powers, col, strict=True))
                for col in zip(*rows, strict=True)
            ),
        )
        if state.bad_mix:
            out[0] = math.nan

    images = NS(load=load, new=new, remove=state.removed.append)
    bpy = NS(data=NS(images=images), ops=NS(render=NS(render=render)))
    numpy = NS(
        float32="f",
        bool_="b",
        dot=dot,
        asarray=lambda values, dtype: array(dtype, values),
        empty=lambda shape, dtype: (
            [array(dtype) for _ in range(shape[0])] if isinstance(shape, tuple) else array(dtype)
        ),
        isfinite=lambda values, out: NS(all=lambda: all(map(math.isfinite, values))),
    )

    def run(energy):
        with monkeypatch.context() as patch:
            patch.setitem(sys.modules, "bpy", bpy)
            patch.setitem(sys.modules, "numpy", numpy)
            return synthesize(shot.scene, shot.strips, energy, shot.root)

    state.run = run
    return state


@pytest.mark.parametrize("size", [(640, 360), (1280, 720)])
def test_reused_linear_pixels_match_direct_illumination_and_report(shot, worker, size):
    shot.scene.render.resolution_x, shot.scene.render.resolution_y = size
    report = worker.run(3.25)
    assert len(worker.renders) == report["basis_count"] == 7
    for j, powers in enumerate(worker.renders):
        assert powers == [3.25 if j == k else 0 for k in range(7)]
    assert len(worker.outputs) == report["frame_count"] == 96
    for frame, actual in enumerate(worker.outputs, 1):
        expected = direct([3.25 * w for w in weights(frame)])
        assert actual == pytest.approx(expected, rel=2e-7, abs=3e-8)
    assert len(worker.removed) == 8 and worker.removed[-1] is worker.output
    sources = sorted((shot.root / "basis").glob("*.exr"))
    assert len(sources) == 7
    assert report["source_sha256"] == {
        p.relative_to(shot.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sources
    }
    assert report["basis_bytes"] == 7 * 16
    assert report["frames_bytes"] == 96 * 3
    assert report["total_s"] == pytest.approx(report["basis_s"] + report["synthesis_s"])
    assert 0 <= report["basis_render_s"] <= report["basis_s"]
    assert json.loads(json.dumps(report, allow_nan=False)) == report


@pytest.mark.parametrize(
    "field, value, message",
    [
        ("space", "sRGB", "Linear Rec.709"),
        ("is_float", False, "float"),
        ("channels", 3, "channels"),
        ("bad_source", True, "Nonfinite EXR"),
        ("bad_mix", True, "Nonfinite linear"),
    ],
)
def test_bad_pixels_fail_before_display_and_release_images(shot, worker, field, value, message):
    setattr(worker, field, value)
    with pytest.raises(ValueError, match=message):
        worker.run(1)
    assert not worker.outputs and not any((shot.root / "frames").iterdir())
    assert len(worker.removed) == (8 if worker.bad_mix else 1)
