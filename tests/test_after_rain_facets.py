"""Independent synthetic controls for the evaluated wing diagnostic. No Blender required."""

import json
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture(scope="module")
def f():
    pytest.importorskip("numpy")
    from experiments.after_rain import facets

    return facets


@pytest.fixture
def square(f):
    import numpy as np

    base = np.array([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    return f.Sheet(base, np.array([[0, 1, 2], [0, 2, 3]]))


def test_shear_exposes_missing_diagonal_and_interior_direction(f, square):
    import numpy as np

    transform = np.array([[1.0, -0.2], [0.0, 1.0]])
    pose = square.base.copy()
    pose[:, :2] = pose[:, :2] @ transform.T
    stats, strain, principal = square.measure(pose)
    assert len(strain) == 5 and stats["edge"] == [0, 2]
    assert stats["strain"] == pytest.approx(np.sqrt(0.82) - 1)
    missing = square.missing(pose)
    assert missing["edge"] == [1, 3] and missing["split"] == [0, 2]
    assert missing["strain"] == pytest.approx(np.sqrt(1.22) - 1)
    assert missing["vertical"] == pytest.approx(0)
    flipped = f.Sheet(square.base, np.array([[3, 2, 1], [3, 1, 0]]))
    other = flipped.measure(pose)[0]
    assert other["edge"] == missing["edge"]
    assert other["strain"] == pytest.approx(missing["strain"])
    assert abs(stats["strain"]) < missing["strain"] < stats["principal"]
    assert principal == pytest.approx(np.linalg.svd(transform, compute_uv=False)[0] - 1)
    assert stats["area_rms"] == pytest.approx(0)
    assert stats["edge_rms"] == pytest.approx(np.sqrt(np.mean(strain**2)))


def test_control_removes_only_span_correction_without_mutation(square):
    import numpy as np

    pose = square.base @ np.array([[0.6, 0, 0.8], [0.0, 1, 0], [0, 0, 1]])
    before = pose.copy()
    naive = square.control(pose)
    np.testing.assert_array_equal(pose, before)
    np.testing.assert_array_equal(naive[:, 1:], pose[:, 1:])
    np.testing.assert_array_equal(naive[:, 0], square.base[:, 0])
    assert square.measure(pose)[0]["edge_rms"] == pytest.approx(0)
    assert square.measure(naive)[0]["strain"] == pytest.approx(np.hypot(1, 0.8) - 1)


def test_fold_with_unchanged_edge_lengths_and_no_normal_reversal(square):
    import numpy as np

    pose = square.base.copy()
    # Rotate each half 60 degrees around the shared diagonal.
    pose[[1, 3]] = [[0.75, 0.25, np.sqrt(3 / 8)], [0.25, 0.75, np.sqrt(3 / 8)]]
    stats, strain, _ = square.measure(pose)
    assert strain == pytest.approx(0)
    assert stats["folds"] == 1 and stats["reversed"] == stats["collapsed"] == 0


def test_reversal_and_collapse_survive_summary(f, square):
    import numpy as np

    mirror, flat = square.base.copy(), np.zeros_like(square.base)
    mirror[3] = mirror[1]
    rows = [dict(frame=i, **square.measure(p)[0]) for i, p in enumerate([mirror, flat])]
    result = f.summarize(rows)
    assert result["reversed"] == 1 and result["collapsed"] == 2
    assert result["area_min"] == 0 and result["peak"]["frame"] == 1
    assert result["edge_rms"] == pytest.approx(np.sqrt(0.5))
    assert result["principal_peak"]["principal"] == -1


def test_invalid_input_fails_closed(f, square):
    import numpy as np

    with pytest.raises(ValueError, match="base triangle"):
        f.Sheet(square.base * 0, square.triangles)
    with pytest.raises(ValueError, match="quad"):
        f.Sheet(square.base, square.triangles[:1])
    with pytest.raises(ValueError, match="evaluated"):
        square.measure(square.base * np.nan)
    with pytest.raises(ValueError, match="evaluated"):
        square.measure(square.base[:-1])


def test_pixel_scale_ranks_a_longer_edge_above_larger_fraction(f, square):
    import numpy as np

    base = np.vstack((square.base * 0.5, square.base * 10 + [20, 0, 0]))
    sheet = f.Sheet(base, np.vstack((square.triangles, square.triangles + 4)))
    pose = base.copy()
    pose[:4, 0] *= 0.9
    pose[4:, 0] *= 1.05
    _, strain, principal = sheet.measure(pose)
    matrix = np.diag([1000 / 960, 1000 / 540, 1, 1])
    picks = {key: rec for key, _, rec in f.candidates(sheet, pose, strain, principal, matrix)}
    assert picks["strain"]["strain"] == pytest.approx(-0.10)
    assert picks["strain"]["edge_px"] == pytest.approx(0.45)
    assert picks["delta_px"]["strain"] == pytest.approx(0.05)
    assert picks["delta_px"]["delta_px"] == pytest.approx(0.5)
    assert picks["principal"]["area_px2"] == pytest.approx(0.1125)
    pose[:4, 0] = 0.8 * base[:4, 0]
    _, strain, principal = sheet.measure(pose)
    picks = {key: rec for key, _, rec in f.candidates(sheet, pose, strain, principal, matrix)}
    assert picks["principal"]["over_10pct_count"] == 2
    assert picks["principal"]["over_10pct_sum_px2"] == pytest.approx(0.2)
    matrix[0, 3] = 2
    assert not list(f.candidates(sheet, pose, strain, principal, matrix))
    matrix[3, 3] = -1
    with pytest.raises(ValueError, match="depth"):
        f.project(pose, matrix)


def test_near_ray_requires_same_surface_and_depth(f, monkeypatch):
    import numpy as np

    class Vector(np.ndarray):
        def normalized(self):
            return self / self.length

        length = property(np.linalg.norm)

    ns = SimpleNamespace
    monkeypatch.setitem(sys.modules, "mathutils", ns(Vector=lambda p: p.view(Vector)))
    obj = ns(name="wing", matrix_world=np.eye(3))
    point = np.array([1.0, 2.0, 3.0])

    def probe(name, index, dz):
        loc = (point + [0, 0, dz]) / 1000
        scene = ns(ray_cast=lambda *args: (True, loc, None, index, ns(name=name), None))
        return f._probe(scene, None, np.zeros(3), obj, point, 5)["near_hit"]

    assert probe("wing", 2, 0.001)
    assert not probe("fern", 2, 0)
    assert not probe("wing", 3, 0)
    assert not probe("wing", 2, 0.1)


def test_evaluated_subframes_and_topology_guard(f, square, monkeypatch):
    import numpy as np

    class Buffer(SimpleNamespace):
        def __len__(self):
            return len(next(iter(vars(self).values())))

        def foreach_get(self, key, dest):
            dest[:] = getattr(self, key).ravel()

    ns, frames = SimpleNamespace, []
    name, camera = "Fore · R", "04   /   Departure"
    basis = Buffer(co=square.base / 1000)
    keys = ns(reference_key=ns(data=basis))
    raw = ns(modifiers=[], data=ns(vertices=basis, shape_keys=keys))
    tris = Buffer(vertices=square.triangles.copy(), polygon_index=np.zeros(2))
    mesh = ns(vertices=Buffer(co=basis.co.copy()), loop_triangles=tris)
    wing = ns(data=mesh, visible_camera=True, hide_render=False, matrix_world=np.eye(4))
    world = ns(inverted=lambda: np.eye(4), translation=np.zeros(3))
    cam = ns(name=camera, data=ns(type="PERSP"), matrix_world=world)
    cam.calc_matrix_camera = lambda *args, **kw: np.eye(4)
    render = ns(
        fps=24,
        fps_base=1,
        use_border=False,
        frame_map_old=1,
        frame_map_new=1,
        pixel_aspect_x=1,
        pixel_aspect_y=1,
        resolution_x=1920,
        resolution_y=1080,
    )

    def set_frame(frame, subframe):
        frames.append(frame + subframe)
        mesh.vertices.co[:, 0] = basis.co[:, 0] * (0.8 if frames[-1] == 195.25 else 1)
        if corrupt and frames[-1] == 169.25:
            tris.vertices[:] = [[3, 2, 1], [3, 1, 0]]

    scene = ns(
        render=render,
        camera=cam,
        objects={name: raw},
        frame_set=set_frame,
        unit_settings=ns(scale_length=1),
    )
    graph = ns(objects={camera: cam, name: wing})
    context = ns(scene=scene, evaluated_depsgraph_get=lambda: graph)
    monkeypatch.setitem(sys.modules, "bpy", ns(context=context))
    monkeypatch.setattr(f, "WINGS", [name])
    monkeypatch.setattr(f, "_probe", lambda *args: {"near_hit": True})
    corrupt = False
    report = f.inspect_scene()
    assert frames == [*f.REST, *np.arange(169, 208.25, 0.25)]
    assert report["screen"]["quarters"]["strain"]["frame"] == 195.25
    assert report["screen"]["centres"]["strain"]["strain"] == 0
    wing_stats = report["wings"][name]
    assert wing_stats["evaluated"]["peak"]["strain"] == pytest.approx(-0.2)
    assert wing_stats["evaluated"]["principal_peak"]["vertical_at_triangle"] == 0
    assert wing_stats["vertical"]["edge_rms"] == 0
    corrupt = True
    with pytest.raises(ValueError, match="triangulation changed"):
        f.inspect_scene()


def test_digest_before_open_autoexec_exclusive_output_and_drift(f, tmp_path, monkeypatch):
    ns, calls = SimpleNamespace, []
    scene, out = tmp_path.resolve() / "test.blend", tmp_path / "new.json"
    scene.write_text("synthetic")
    digest = f._digest(scene)
    settings = ns(use_scripts_auto_execute=True)
    bpy = ns(
        app=ns(background=True, version_string="test"),
        context=ns(preferences=ns(filepaths=settings)),
        data=ns(filepath=str(scene), libraries=[], texts=[]),
        ops=ns(wm=ns(open_mainfile=lambda **kw: calls.append(kw) or {"FINISHED"})),
    )
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    monkeypatch.setattr(f, "inspect_scene", dict)
    with pytest.raises(ValueError, match="digest"):
        f.main([scene, "0" * 64, out])
    with pytest.raises(ValueError, match="disable-autoexec"):
        f.main([scene, digest, out])
    assert not calls and not out.exists()
    settings.use_scripts_auto_execute = False
    f.main([scene, digest, out])
    assert calls == [{"filepath": str(scene), "load_ui": False, "use_scripts": False}]
    assert json.loads(out.read_text())["scene_sha256"] == digest
    with pytest.raises(ValueError, match="fresh"):
        f.main([scene, digest, out])
    monkeypatch.setattr(f, "inspect_scene", lambda: scene.write_text("changed"))
    changed = tmp_path / "changed.json"
    with pytest.raises(ValueError, match="changed"):
        f.main([scene, digest, changed])
    assert not changed.exists()
