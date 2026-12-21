"""Exercise the Forge reopen contract with float32 geometry, without Blender."""

import json
import math
import sys
from array import array
from itertools import chain
from types import SimpleNamespace as NS

import pytest

from experiments import alloy_control, forge_wheels, gear_clearance
from experiments import forge_audit as audit
from experiments.gear_trial import REQUESTS
from leonardo import gear_check, transmission


def plan(shot):
    return transmission.design(json.loads(REQUESTS.read_text())[shot])


def f32(x):
    return array("f", [x])[0]


class Buffer:
    def __init__(self, key, length, values):
        self.key, self.length, self.values = key, length, values

    def __len__(self):
        return self.length

    def foreach_get(self, key, buf):
        assert key == self.key and len(buf) == len(self.values)
        buf[:] = self.values


def mesh(raw):
    coords = array("f", chain.from_iterable(raw.vertices))
    loops = array("i", chain.from_iterable(raw.faces))
    counts = array("i", map(len, raw.faces))
    return NS(
        vertices=Buffer("co", len(raw.vertices), coords),
        polygons=Buffer("loop_total", len(counts), counts),
        loops=Buffer("vertex_index", len(loops), loops),
        shape_keys=None,
        animation_data=None,
    )


def test_supported_plans_only():
    original = plan("original")
    for bad in (plan("variation"), transmission.inject(original)):
        with pytest.raises(audit.gear.Mismatch):
            audit.read_plan(json.dumps(bad))
    original["goal"]["direction"] = "opposite"
    with pytest.raises(audit.gear.Mismatch, match="count"):
        audit.read_plan(json.dumps(original))
    with pytest.raises(ValueError, match="Duplicate"):
        audit.read_plan('{"module": 0.04, "module": 0.04}')


def test_chamfers_working_sections_and_connectivity():
    spec = plan("original")["wheels"][0]
    raw = forge_wheels._wheel(spec)
    size = len(spec["profile"])
    for row in range(1, 5):
        i = -row * size
        x, y, z = raw.vertices[i]
        raw.vertices[i] = x + 0.001, y, z
        with pytest.raises(audit.gear.Mismatch, match="chamfer|involute"):
            audit.tooth_section(spec, audit.snapshot(mesh(raw)), {})
        raw.vertices[i] = x, y, z
    # A disconnected point cloud can preserve every measured coordinate.
    low = len(raw.vertices) - 2 * size
    raw.faces = [face for face in raw.faces if low not in face]
    with pytest.raises(audit.gear.Mismatch, match="side faces"):
        audit.tooth_section(spec, audit.snapshot(mesh(raw)), {})


def test_shaft_journal():
    raw = forge_wheels._shaft(True)
    raw.vertices[-192] = (0.064, 0, -0.155)
    with pytest.raises(audit.gear.Mismatch, match="shaft ring"):
        audit.shaft_section("driver", audit.snapshot(mesh(raw)))


def test_bevel_expansion_and_bore_flats():
    spec = plan("original")["wheels"][0]
    stats = {}
    audit.tooth_section(spec, audit.snapshot(mesh(forge_wheels._wheel(spec))), stats)
    bore = stats["bore_radius"]
    assert bore == pytest.approx(0.0654 * math.cos(math.pi / 140))
    raw = forge_wheels._shaft(True)
    # Observed on the reopened driver after Blender's edge break.
    raw.vertices[-192] = (0.06504029864137391, 0, -0.155)
    expanded = audit.snapshot(mesh(raw))
    result = audit.shaft_section("driver", expanded, bore=bore)
    assert result["radial_clearance"] == pytest.approx(0.00034324, abs=1e-8)
    with pytest.raises(audit.gear.Mismatch, match="shaft envelope"):
        audit.shaft_section("driver", expanded)
    # This radius fits within the ring vertices but exceeds the flat between them.
    raw.vertices[-192] = (0.06539, 0, -0.155)
    with pytest.raises(audit.gear.Mismatch, match="shaft clearance"):
        audit.shaft_section("driver", audit.snapshot(mesh(raw)), bore=bore)


def test_projection_allows_cropping():
    clip = [[2, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]]
    cam = NS(clip_start=0.1, clip_end=10)
    assert audit.screen_bounds([(-2, 0, 1), (2, 4, 2)], clip, cam) == [-1.5, 0.5, 1.5, 1.5]
    with pytest.raises(audit.gear.Mismatch, match="depth"):
        audit.screen_bounds([(0, 0, -1)], clip, cam)


class Objects(dict):
    def __iter__(self):
        return iter(self.values())


class Object(dict):
    def __bool__(self):
        return True

    def __init__(self, name, kind, data, **props):
        super().__init__(props)
        self.name, self.type, self.data = name, kind, data
        self.modifiers = []
        self.rotation_mode = "XYZ"


class Projection:
    def __matmul__(self, other):
        return self


def reopened(tmp_path, monkeypatch, shot):
    source = tmp_path / (shot + ".json")
    blend = tmp_path / (shot + ".blend")
    output = tmp_path / (shot + "-report.json")
    data = plan(shot)
    source.write_bytes(audit.gear.encode(data))
    blend.write_bytes(b"simulated scene")
    cam = Object(
        "Track", "CAMERA", NS(type="PERSP", sensor_width=36, lens=59, clip_start=0.1, clip_end=10)
    )
    cam.calc_matrix_camera = lambda *a, **kw: Projection()
    cam.matrix_world = NS(normalized=lambda: NS(inverted=lambda: None))
    objects = Objects(Track=cam)
    for name in ("Key", "Kicker", "Gold return", "Silk"):
        objects[name] = Object(
            name, "LIGHT", NS(type="AREA", shape="RECTANGLE", size=1, size_y=2, energy=3)
        )
    key = objects["Key"]
    for w in data["wheels"]:
        name = w["id"]
        wheel = Object(name, "MESH", mesh(forge_wheels._wheel(w)), leo_wheel=name, teeth=w["teeth"])
        objects[name] = wheel
        shaft = Object(name + " | Shaft", "MESH", mesh(forge_wheels._shaft(name != "idler")))
        shaft.parent = wheel
        shaft.modifiers = [
            NS(type=k, show_render=True, show_viewport=True, width=0.001)
            for k in ("BEVEL", "WEIGHTED_NORMAL")
        ]
        objects[shaft.name] = shaft

    def frame_set(frame):
        scene.frame_current_final = frame
        cam.matrix_world.translation = (0, frame, 2)
        key.matrix_world = NS(translation=(frame, 0, 4))
        key.data.energy = frame
        for w in data["wheels"]:
            wheel = objects[w["id"]]
            angle = f32(w["phase"] + w["omega"] * (frame - 1) / 95)
            wheel.rotation_euler = NS(z=angle)
            c, s = math.cos(angle), math.sin(angle)
            wheel.matrix_world = [
                [c, -s, 0, f32(w["center"][0])],
                [s, c, 0, 0],
                [0, 0, 1, 0],
                [0, 0, 0, 1],
            ]
            objects[wheel.name + " | Shaft"].matrix_world = wheel.matrix_world

    render = NS(
        use_border=False, resolution_x=1920, resolution_y=1080, pixel_aspect_x=1, pixel_aspect_y=1
    )
    scene = NS(
        get={"leo_source_hash": audit.gear.digest(source)}.get,
        frame_start=1,
        frame_end=96,
        frame_step=1,
        frame_set=frame_set,
        objects=objects,
        camera=cam,
        render=render,
    )
    context = NS(
        scene=scene,
        view_layer=NS(use=True, layer_collection=None),
        evaluated_depsgraph_get=lambda: None,
        preferences=NS(filepaths=NS(use_scripts_auto_execute=False)),
    )
    bpy = NS(
        app=NS(version=(4, 5, 0), background=True, autoexec_fail=False),
        context=context,
        data=NS(filepath=str(blend), is_saved=True),
    )
    monkeypatch.setattr(sys, "argv", ["blender", "--factory-startup", "--disable-autoexec", "--"])
    monkeypatch.setattr(audit.gear, "visible", lambda obj, *args: obj)
    monkeypatch.setattr(audit.gear, "render_collections", lambda layer: [])
    monkeypatch.setattr(audit, "screen_bounds", lambda *args: [-0.1, 0.1, 1.2, 0.9])
    return bpy, source, output


@pytest.mark.parametrize("shot", ["original", "edit"])
def test_measured_reports(tmp_path, monkeypatch, shot):
    bpy, source, output = reopened(tmp_path, monkeypatch, shot)
    report = audit.run(bpy, source, output)
    assert report["passed"], report["failures"]
    assert alloy_control.inputs(tmp_path, shot)["measured_sha256"] == report["measured_sha256"]
    assert report["key_energy_change"] == report["key_motion"] == report["camera_motion"] == 95
    measured = json.loads(output.with_suffix(".measured.json").read_bytes())
    reference = plan(shot)
    assert measured["goal"] == reference["goal"]
    for spec, w in zip(reference["wheels"], measured["wheels"], strict=True):
        assert w["id"] == spec["id"]
        assert w["profile"] == [[f32(x), f32(y)] for x, y in spec["profile"]]
        assert w["profile"] != spec["profile"]
        assert w["center"] == list(map(f32, spec["center"]))
        assert w["phase"] == f32(spec["phase"])
        assert w["omega"] == f32(spec["phase"] + spec["omega"]) - w["phase"]
        assert gear_check._Wheel.read(w).n == spec["teeth"]
        assert gear_clearance._measure(w).error < 1e-6
        bounds = report["wheels"][w["id"]]["screen_bounds"]
        assert [b["frame"] for b in bounds] == list(range(1, 97))
    with pytest.raises(FileExistsError):
        audit.run(bpy, source, output)


@pytest.mark.parametrize(
    "fault", ["hash", "tag", "shaft", "angle", "mesh", "light", "lens", "power"]
)
def test_rejects_faults(tmp_path, monkeypatch, fault):
    bpy, source, output = reopened(tmp_path, monkeypatch, "edit")
    scene = bpy.context.scene
    objects = scene.objects
    advance = scene.frame_set

    def step(frame):
        advance(frame)
        if fault == "power":
            objects["Key"].data.energy = 1
        if frame != 44:
            return
        if fault == "shaft":
            objects["driver | Shaft"].matrix_world = objects["output"].matrix_world
        if fault == "angle":
            objects["driver"].rotation_euler.z += math.tau
        if fault == "mesh":
            objects["output"].data.vertices.values[-4] += 0.01
        if fault == "light":
            objects["Silk"].data.shape = "DISK"
        if fault == "lens":
            objects["Track"].data.lens = 60

    scene.frame_set = step
    if fault == "hash":
        source.write_bytes(source.read_bytes() + b" ")
    if fault == "tag":
        objects["extra"] = objects["driver"]
    report = audit.run(bpy, source, output)
    assert not report["passed"] and report["failures"]
    assert report["frames_checked"] == {"hash": 0, "tag": 0, "power": 96}.get(fault, 43)
    assert not output.with_suffix(".measured.json").exists()
