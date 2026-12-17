"""Exercise the reopen checks without launching Blender."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from leonardo.studio import inspect_scene as inspector


class Object:
    def __init__(self, name, kind="MESH", parent=None, **fields):
        self.name, self.type, self.parent = name, kind, parent
        self.material_slots = []
        self.active_material = None
        self.hide_render = self.is_holdout = False
        self.visible_camera = True
        self.data = triangle()
        self.__dict__.update(fields)

    def evaluated_get(self, graph):
        return self


class Objects(list):
    def get(self, name):
        return next((o for o in self if o.name == name), None)


class Point(tuple):
    def to_4d(self):
        return (*self, 1)


class Identity:
    def __matmul__(self, point):
        return point


def triangle(right=0.5):
    return NS(
        points={0: Point((-0.5, 0, 0)), 1: Point((right, 0, 0)), 2: Point((0, 0.5, 0))},
        loop_triangles=[NS(vertices=(0, 1, 2))],
    )


def direction(x=0):
    return [[1, 0, x, 0], [0, 1, 0, 0], [-x, 0, 1, 0]]


@pytest.fixture
def shot(monkeypatch):
    plan = {"family": "tabletop", "subjects": ["mug"], "camera": "locked", "moving_light": False}
    settings = {
        "width": 320,
        "frames": 3,
        "samples": 8,
        "device": "CPU",
        "ev": 0.4,
        "assets": "procedural",
    }
    tags = {"plan_sha256": "digest", "assets": "procedural"}
    assembly = Object("Assembly.Mug", "EMPTY")
    mug = Object("Hero.Mug", parent=assembly)
    sun = Object(
        "Daylight",
        "LIGHT",
        data=NS(type="SUN", energy=1, color=(1, 1, 1)),
        matrix_world=direction(),
    )
    objects = Objects([mug, sun, assembly, Object("Ground")])
    layer = NS(
        exclude=False,
        holdout=False,
        indirect_only=False,
        children=[],
        collection=NS(hide_render=False, objects=objects),
    )
    view = NS(layer_collection=layer, samples=0, use=True)
    render = NS(
        engine="CYCLES",
        resolution_x=320,
        resolution_y=180,
        resolution_percentage=100,
        use_border=False,
        fps=24,
        fps_base=1,
        image_settings=NS(file_format="PNG", color_mode="RGB"),
    )
    scene = NS(
        get=tags.get,
        render=render,
        objects=objects,
        frame_start=1,
        frame_end=3,
        frame_step=1,
        view_settings=NS(exposure=0.400000006),
        cycles=NS(device="CPU", samples=8, use_adaptive_sampling=False, time_limit=0),
        frame_set=lambda n: None,
        shift=0,
        position=0,
    )
    context = NS(scene=scene, view_layer=view, evaluated_depsgraph_get=lambda: None)
    bpy = NS(context=context, app=NS(version_string="test"), data=NS(images=[]))

    def camera(scene, graph):
        return Identity(), {
            "lens_mm": 58.0,
            "clip_range": [0.01, 10],
            "camera_rotation": [1, 0, 0, 0],
            "camera_position": [scene.position, 0, 0],
            "projection": [[scene.shift]],
        }

    monkeypatch.setattr(inspector, "_camera", camera)
    monkeypatch.setattr(inspector, "_world_vertices", lambda obj, mesh: mesh.points)

    def inspect():
        return inspector.inspect_scene(bpy, plan, 3, 320, settings=settings, plan_sha256="digest")

    return NS(
        bpy=bpy,
        plan=plan,
        settings=settings,
        tags=tags,
        inspect=inspect,
        scene=scene,
        render=render,
        objects=objects,
        assembly=assembly,
        mug=mug,
        view=view,
        layer=layer,
        sun=sun,
    )


def test_cli_checks_original_bytes_and_sibling_settings(shot, tmp_path, monkeypatch):
    folder = tmp_path / "take"
    folder.mkdir()
    path = folder / "plan.json"
    raw = (json.dumps(shot.plan, indent=3) + "\r\n").encode()
    path.write_bytes(raw)
    shot.tags["plan_sha256"] = hashlib.sha256(raw).hexdigest()
    (folder / "settings.json").write_text(json.dumps(shot.settings))
    monkeypatch.setitem(sys.modules, "bpy", shot.bpy)
    for i in range(2):
        output = tmp_path / f"{i}.json"
        monkeypatch.setattr(sys, "argv", ["script", "--", str(path), str(output), "3", "320"])
        if i == 0:
            inspector.main()
        else:
            path.write_bytes(raw + b" ")
            with pytest.raises(RuntimeError, match="SHA-256"):
                inspector.main()
        report = json.loads(output.read_text())
        assert report["passed"] == (i == 0)
        assert len(report["frames"]) == 3
        assert report["render_samples"] == 8


@pytest.mark.parametrize(
    ("action", "count", "prefix", "indices"),
    [
        ("bounce", 1, "Rebound", [2]),
        ("bounce", 2, "Rebound", [1, 3]),
        ("bounce", 3, "Rebound", [1, 2, 3]),
        ("roll", 1, "Roller", [1]),
        ("roll", 2, "Roller", [1, 2]),
        ("domino", None, "Domino", range(1, 10)),
        ("pendulum", None, "Bob", range(1, 6)),
    ],
)
def test_kinetic_identities(action, count, prefix, indices):
    plan = {"family": "kinetic", "subjects": [action]}
    if count:
        plan["count"] = count
    scene = NS(objects=[Object(f"Hero.{prefix} {i}") for i in indices])
    errors = []
    inspector._framing_objects(scene, plan, errors)
    assert not errors
    scene.objects[-1].name = f"Hero.{prefix} 0"
    inspector._framing_objects(scene, plan, errors)
    assert errors
    scene.objects.append(Object(f"Hero.{prefix} {indices[-1]}"))
    errors.clear()
    inspector._framing_objects(scene, plan, errors)
    assert errors


@pytest.mark.parametrize("count", [None, True, 0, 1.0, 3])
def test_invalid_roll_count(count):
    with pytest.raises(ValueError, match="count"):
        inspector._expected_heroes({"family": "kinetic", "subjects": ["roll"], "count": count})


def test_mixed_landscape_requires_both_water_meshes(shot):
    shot.plan.update(family="landscape", subjects=["mountain", "forest", "river", "lake"])
    shot.objects.remove(shot.mug)
    shot.objects.extend(
        Object("Hero." + name)
        for name in (
            "Mountain.Spurs",
            "Mountain.Divide",
            "Forest.Spruce",
            "Forest.Spruce.001",
            "River",
            "Lake",
        )
    )
    assert shot.inspect()["passed"]
    shot.objects.pop()
    assert "Hero.Lake" in shot.inspect()["errors"][0]


def test_hidden_or_offscreen_subject_is_not_rescued_by_another(shot):
    shot.plan["subjects"].append("vase")
    vase = Object("Hero.Vase")
    shot.objects.append(vase)
    shot.scene.frame_set = lambda n: setattr(vase, "hide_render", n == 2)
    assert "Frame 2: non-renderable heroes" in shot.inspect()["errors"][0]
    vase.data.points = {i: Point((x + 3, y, z)) for i, (x, y, z) in vase.data.points.items()}
    assert "outside view" in shot.inspect()["errors"][0]


def test_nested_evaluated_curve_and_trim_expand_framing(shot):
    cleared = []
    trim = Object("Trim", parent=shot.assembly, data=triangle(0.75))
    handle = Object("Handle", "CURVE", parent=trim)
    handle.evaluated_get = lambda graph: Object(
        "Handle", "CURVE", to_mesh=lambda: triangle(1.2), to_mesh_clear=lambda: cleared.append(1)
    )
    shot.objects.extend([trim, handle, Object("Backdrop", data=triangle(4))])
    result = shot.inspect()
    assert result["passed"]
    assert result["hero_count"] == 3
    assert result["framing"]["cropped_frames"] == [1, 2, 3]
    assert result["frames"][0]["bbox"][2] == pytest.approx(1.1)
    assert result["frames"][0]["heroes"]["Trim"]["bbox"][2] == pytest.approx(0.875)
    assert len(cleared) == 3


@pytest.mark.parametrize(
    ("moving", "angles", "passed"),
    [
        (True, [0, 1, 2], True),
        (True, [0, 1, 1], False),
        (True, [0, 0, 0], False),
        (False, [0, 1, 0], False),
        (False, [0, 0, 0], True),
    ],
)
def test_sun_direction_every_frame(shot, moving, angles, passed):
    shot.plan["moving_light"] = moving

    def animate(n):
        shot.sun.matrix_world = direction(angles[n - 1])
        shot.sun.matrix_world[0][3] = n

    shot.scene.frame_set = animate
    assert shot.inspect()["passed"] == passed


@pytest.mark.parametrize("field", ["hidden", "zero", "layer", "type"])
def test_inactive_sun(shot, field):
    def animate(n):
        shot.sun.hide_render = field == "hidden" and n == 2
        shot.sun.data.energy = 0 if field == "zero" and n == 2 else 1
        shot.layer.exclude = field == "layer" and n == 2
        shot.sun.data.type = "AREA" if field == "type" and n == 2 else "SUN"

    shot.scene.frame_set = animate
    result = shot.inspect()
    assert not result["passed"] and "Sun" in result["frames"][1]["error"]


@pytest.mark.parametrize(
    ("target", "key", "value"),
    [
        ("render", "engine", "BLENDER_EEVEE_NEXT"),
        ("render", "resolution_percentage", 50),
        ("render", "fps_base", 2),
        ("cycles", "samples", 2),
        ("cycles", "device", "GPU"),
        ("cycles", "use_adaptive_sampling", True),
        ("view", "samples", 4),
        ("view_settings", "exposure", 0),
        ("image_settings", "file_format", "JPEG"),
    ],
)
def test_render_drift_on_middle_frame(shot, target, key, value):
    owner = {"view": shot.view, "image_settings": shot.render.image_settings}.get(
        target, getattr(shot.scene, target, None)
    )
    original = getattr(owner, key)
    shot.scene.frame_set = lambda n: setattr(owner, key, value if n == 2 else original)
    result = shot.inspect()
    assert not result["passed"] and result["errors"][0].startswith("Frame 2:")


def test_projection_motion_is_specific_to_scan(shot):
    shot.scene.frame_set = lambda n: setattr(shot.scene, "shift", int(n == 2))
    assert not shot.inspect()["passed"]
    shot.plan["camera"] = "scan"
    assert shot.inspect()["passed"]
    shot.plan["camera"] = "pan"

    def animate(n):
        shot.scene.shift = shot.scene.position = n

    shot.scene.frame_set = animate
    assert not shot.inspect()["passed"]


def attach_texture(shot, name, kind):
    path = Path(inspector.__file__).with_name("resources") / name
    image = NS(source="FILE", name=name, filepath=str(path), packed_file=NS(data=path.read_bytes()))
    shot.bpy.data.images.append(image)
    texture = Object("Texture", kind, image=image, mute=False, inputs=[])
    link = NS(from_node=texture, is_muted=False)
    output = Object(
        "Output", "OUTPUT", is_active_output=True, mute=False, inputs=[NS(links=[link])]
    )
    return NS(use_nodes=True, node_tree=NS(nodes=[texture, output]))


def test_packed_assets_must_match_contents_and_be_connected(shot):
    shot.settings["assets"] = "hybrid"
    shot.scene.world = attach_texture(shot, "sky.hdr", "TEX_ENVIRONMENT")
    assert "asset path" in shot.inspect()["errors"][0]
    shot.tags["assets"] = "hybrid"
    assert "wood.jpg" in shot.inspect()["errors"][0]
    ground = shot.objects.get("Ground")
    ground.active_material = attach_texture(shot, "wood.jpg", "TEX_IMAGE")
    assert shot.inspect()["passed"]
    shot.scene.world.node_tree.nodes[0].mute = True
    assert "Disconnected" in shot.inspect()["errors"][0]
    shot.scene.world.node_tree.nodes[0].mute = False
    sky, wood = shot.bpy.data.images
    sky.packed_file.data = b"changed"
    wood.packed_file = None
    assert len(shot.inspect()["errors"]) == 2
    shot.tags["assets"] = shot.settings["assets"] = "procedural"
    assert "Unexpected texture" in shot.inspect()["errors"][0]


def test_inspect_rejects_wrong_framing_on_reopen(shot):
    shot.settings["framing"] = 1.0
    assert shot.inspect()["passed"]
    shot.settings["framing"] = 2.0
    result = shot.inspect()
    assert not result["passed"]
    assert "focal length" in result["errors"][0]
