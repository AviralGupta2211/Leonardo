"""Host-side tests for the observer, without importing Blender or NumPy."""

import json
import sys
from types import SimpleNamespace

import pytest

from leonardo.blender import measure

# The lower rim extends beyond the diamond-shaped upper face.
DAIS = [(0, 2, 1), (2, 0, 1), (0, -2, 1), (-2, 0, 1), (2.5, 0, 0)]
CAP = SimpleNamespace(vertices=(0, 1, 2, 3), loop_total=4)


def foot(x, z):
    return [(x + dx, dy, z + dz) for dx in (-0.25, 0.25) for dy in (-0.25, 0.25) for dz in (0, 1)]


@pytest.mark.parametrize("winding", [CAP.vertices, CAP.vertices[::-1]])
def test_signed_gaps_and_entire_sole_inside_flat_cap(winding):
    face = SimpleNamespace(vertices=winding, loop_total=4)
    feet = {"foot_L": foot(-1.5, 1.125), "foot_R": foot(1, 0.75)}
    gaps, supported = measure._contact(DAIS, [face], feet)
    assert gaps == {"foot_L": 0.125, "foot_R": -0.25}
    assert supported is True

    # Center and all corners are inside the AABB, but two corners overhang the top.
    feet["foot_R"] = foot(1.51, 1)
    assert measure._contact(DAIS, [face], feet)[1] is False


def test_invalid_contact_geometry():
    feet = {name: foot(0, 1) for name in measure.FEET}
    with pytest.raises(ValueError, match="flat top"):
        measure._contact([*DAIS, (0, 0, 1.1)], [CAP], feet)
    with pytest.raises(ValueError, match="Non-convex"):
        measure._contact([(0, -1, 1), *DAIS[1:]], [CAP], feet)
    feet["foot_L"] = [(0, 0, 0), (0, 0, 1)]
    with pytest.raises(ValueError, match="sole"):
        measure._contact(DAIS, [CAP], feet)


def test_evaluates_every_frame_and_projects_only_visible_robot_meshes(monkeypatch):
    def mesh(name, visible=True):
        return SimpleNamespace(
            name=name,
            type="MESH",
            visible_get=lambda: visible,
            evaluated_get=lambda graph: SimpleNamespace(
                data=SimpleNamespace(polygons=[CAP]),
                hide_render=False,
                visible_camera=True,
                name=name,
                frame=graph,
            ),
        )

    objects = [mesh(name) for name in (*measure.FEET, "Dais", "Stage", "Inlay_0", "arm")]
    objects.append(mesh("hidden", False))
    camera = SimpleNamespace(type="CAMERA", data=SimpleNamespace(type="PERSP", lens=55.0))
    camera.evaluated_get = lambda graph: camera
    scene = SimpleNamespace(frame_start=1, frame_end=3, objects=objects, camera=camera, render=None)
    scene.frame_set = lambda frame: setattr(scene, "frame", frame)
    context = SimpleNamespace(scene=scene, evaluated_depsgraph_get=lambda: scene.frame)
    bpy = SimpleNamespace(context=context, app=SimpleNamespace(version_string="test"))

    def vertices(obj):
        points = DAIS if obj.name == "Dais" else foot(0, obj.frame)
        return SimpleNamespace(name=obj.name, tolist=lambda: points)

    def project(camera, graph, render, meshes):
        assert {mesh.name for mesh in meshes} == {"foot_L", "foot_R", "arm"}
        return [-0.1, 0.2, 1.1, 0.9]

    monkeypatch.setattr(measure, "_world_vertices", vertices)
    monkeypatch.setattr(measure, "_bbox", project)
    report = measure.measure(bpy)
    assert report["version"] == "test" and report["lens_mm"] == 55
    assert report["frames"] == [
        {
            "frame": i,
            "gaps": {"foot_L": i - 1, "foot_R": i - 1},
            "supported": True,
            "bbox": [-0.1, 0.2, 1.1, 0.9],
        }
        for i in (1, 2, 3)
    ]

    camera.data.type = "ORTHO"
    with pytest.raises(ValueError, match="perspective"):
        measure.measure(bpy)
    camera.data.type = "PERSP"
    scene.objects = [obj for obj in objects if obj.name != "foot_R"]
    with pytest.raises(ValueError, match="foot_R"):
        measure.measure(bpy)


def test_output_requires_a_new_absolute_path_and_finite_json(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "bpy", object())
    monkeypatch.setattr(sys, "argv", ["measure.py", "--", "relative.json"])
    with pytest.raises(ValueError, match="absolute"):
        measure.main()

    path = tmp_path / "report.json"
    sys.argv[-1] = str(path)
    report = {"lens_mm": float("nan")}
    monkeypatch.setattr(measure, "measure", lambda bpy: report)
    with pytest.raises(ValueError):
        measure.main()
    assert not path.exists()

    report["lens_mm"] = 55
    measure.main()
    report["lens_mm"] = 50
    with pytest.raises(FileExistsError):
        measure.main()
    assert json.loads(path.read_text()) == {"lens_mm": 55}
