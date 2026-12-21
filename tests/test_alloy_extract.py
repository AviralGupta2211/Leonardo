"""Offline checks for the Blender worker and its binary handoff."""

import hashlib
import json
import math
import struct
import sys
from types import SimpleNamespace as NS

import pytest

from experiments import alloy_extract as alloy
from experiments import gear_finish, gear_studio


def pose(x=3):
    return [[0, -1, 0, x], [1, 0, 0, 4], [0, 0, 1, 5], [0, 0, 0, 1]]


@pytest.mark.parametrize(
    "row,col,value",
    [
        (0, 1, 1),
        (1, 0, 2),
        (2, 1, 0.001),
        (0, 0, 0.001),
        (2, 3, math.inf),
        (3, 2, 1),
    ],
)
def test_reject_reflection_scale_shear_and_invalid_affine(row, col, value):
    matrix = pose()
    matrix[row][col] = value
    with pytest.raises(ValueError):
        alloy.rigid(matrix)


class Sockets(dict):
    def __missing__(self, key):
        self[key] = NS(links=[], is_linked=False, default_value=0)
        return self[key]


class Links(list):
    def new(self, output, socket):
        link = NS(from_node=output.node, from_socket=output, is_muted=False)
        socket.links.append(link)
        socket.is_linked = True
        self.append(link)


class Nodes(list):
    def new(self, kind):
        node = NS(
            type=kind,
            bl_idname=kind,
            inputs=Sockets(),
            outputs=Sockets(),
            mute=False,
            location=NS(x=0, y=0),
            object=None,
        )
        for key in (0, "Object", "Value", "Fac"):
            node.outputs[key].node = node
        self.append(node)
        return node

    def get(self, name):
        assert name == "Principled BSDF"
        return self[0]


def new_material(name):
    nodes, links = Nodes(), Links()
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Alpha"].default_value = 1
    shader.inputs["IOR"].default_value = 1.5
    output = nodes.new("OUTPUT_MATERIAL")
    output.is_active_output = True
    links.new(shader.outputs[0], output.inputs["Surface"])
    tree = NS(nodes=nodes, links=links, animation_data=None)
    return NS(name=name, animation_data=None, node_tree=tree, metallic=0, roughness=0.5)


@pytest.fixture
def metals(monkeypatch):
    # Run both production node builders. Identical names must not affect recognition.
    monkeypatch.setitem(sys.modules, "bpy", NS(data=NS(materials=NS(new=new_material))))
    return [
        gear_studio.metal("metal", (0.2, 0.3, 0.4), 0.72, 0.29),
        gear_finish._metal("metal", (0.8, 0.6, 0.2), 0.285, 0.91),
    ]


def test_reject_unknown_materials(metals):
    plain, turned = metals
    turned.node_tree.nodes[-1].inputs[1].default_value = 0.3
    with pytest.raises(ValueError, match="procedural"):
        alloy.material(turned)
    tree = plain.node_tree
    tree.links.new(tree.nodes.new("Texture").outputs[0], tree.nodes[0].inputs["Base Color"])
    with pytest.raises(ValueError, match="links"):
        alloy.material(plain)


def mesh():
    # Shared vertex 0 has two different corner normals.
    return NS(
        vertices=[NS(co=p) for p in [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]],
        loops=range(6),
        corner_normals=[NS(vector=v) for v in [(0, 0, 2)] * 3 + [(0, 3, 0), (0, 4, 3), (0, 1, 0)]],
        calc_loop_triangles=lambda: None,
        loop_triangles=[
            NS(vertices=(0, 1, 2), loops=(0, 1, 2), material_index=1),
            NS(vertices=(0, 3, 1), loops=(3, 4, 5), material_index=0),
        ],
    )


class Objects(list):
    def __contains__(self, name):
        return any(obj.name == name for obj in self)


@pytest.fixture
def shot(tmp_path, metals):
    project = tmp_path / "example.blend"
    project.write_bytes(b"saved project")
    collection = NS(
        collection=NS(hide_render=False),
        children=[],
        exclude=False,
        holdout=False,
        indirect_only=False,
    )
    layer = NS(layer_collection=collection, use=True, material_override=None)
    render = NS(
        use_motion_blur=False,
        use_border=False,
        pixel_aspect_x=1,
        pixel_aspect_y=1,
        resolution_x=1280,
        resolution_y=720,
    )
    world = NS(color=(0.1, 0.2, 0.3), use_nodes=False, animation_data=None)
    scene = NS(
        frame_start=1, frame_end=96, frame_step=1, world=world, render=render, objects=Objects()
    )

    def add(name, kind, data):
        ob = NS(
            type=kind,
            data=data,
            matrix_world=pose(),
            is_evaluated=True,
            hide_render=False,
            is_instancer=False,
            is_holdout=False,
            is_shadow_catcher=kind == "LIGHT",
            visible_camera=kind != "LIGHT",
            visible_shadow=True,
            visible_diffuse=True,
            visible_glossy=True,
            material_slots=[NS(material=m) for m in metals],
        )
        original = NS(
            name=name,
            type=kind,
            users_collection=[collection.collection],
            visible_get=lambda: True,
            evaluated_get=lambda graph: ob,
            animation_data=None,
            modifiers=[],
            data=NS(
                animation_data=None,
                shape_keys=None,
                resolution_u=12,
                render_resolution_u=0,
                follow_curve=None,
                bevel_object=None,
                taper_object=None,
            ),
        )
        scene.objects.append(original)
        return original, ob

    wheel, dial = add("Z dial", "MESH", mesh())
    wheel.modifiers.append(NS(type="BEVEL", show_render=True, show_viewport=True))
    scene.camera, cam = add(
        "Track",
        "CAMERA",
        NS(
            type="PERSP",
            sensor_fit="AUTO",
            shift_x=0,
            shift_y=0,
            dof=NS(use_dof=False),
            lens=60,
            sensor_width=36,
        ),
    )
    _, text = add("A label", "FONT", None)
    text.cleared = []
    text.to_mesh = mesh
    text.to_mesh_clear = lambda: text.cleared.append(scene.frame_current_final)
    lights = [
        add(
            str(i),
            "LIGHT",
            NS(
                type="AREA",
                shape="RECTANGLE",
                use_nodes=False,
                spread=math.pi,
                size=2,
                size_y=3,
                energy=i,
                color=(1, 0.5, 0.25),
            ),
        )[1]
        for i in range(4)
    ]

    def set_frame(f):
        scene.frame_current_final = f
        dial.matrix_world = pose(f)
        lights[0].data.energy = 100 + f

    scene.frame_set = set_frame
    context = NS(
        scene=scene,
        view_layer=layer,
        evaluated_depsgraph_get=lambda: object(),
        preferences=NS(filepaths=NS(use_scripts_auto_execute=False)),
    )
    return NS(
        context=context,
        app=NS(version=(4, 5, 1), background=True, autoexec_fail=False),
        data=NS(is_saved=True, filepath=str(project)),
        dial=dial,
        wheel=wheel,
        text=text,
        cam=cam,
        lights=lights,
    )


def test_export_contract(shot, tmp_path):
    dest = tmp_path / "result"
    alloy.run(shot, dest)
    binary = (dest / "tri.bin").read_bytes()
    data = json.loads((dest / "scene.json").read_text())
    assert set(data) == {"project", "triangles", "objects", "frames", "sky"}
    assert data["project"] == hashlib.sha256(b"saved project").hexdigest()
    assert data["triangles"] == hashlib.sha256(binary).hexdigest()
    assert data["sky"] == [0.1, 0.2, 0.3]
    assert data["objects"] == [
        {"name": "Z dial", "offset": 0, "count": 2},
        {"name": "A label", "offset": 2, "count": 2},
    ]
    assert shot.text.cleared == [1, 96]
    assert len(binary) == 4 * 128 and binary[:256] == binary[256:]
    rows = list(struct.iter_unpack("<4f", binary[:256]))
    origin = (0, 0, 0, 0)
    x, y, z = (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0)
    assert rows[:6] == [origin, x, y, z, z, z]
    assert rows[6] == pytest.approx((0.8, 0.6, 0.2, 0.91))
    assert rows[7] == pytest.approx((0.285, 1, 0, 0))
    assert rows[8:12] == [origin, z, x, y]
    assert rows[12] == pytest.approx((0, 0.8, 0.6, 0))
    assert rows[13] == y
    assert rows[14] == pytest.approx((0.2, 0.3, 0.4, 0.72))
    assert rows[15] == pytest.approx((0.29, 0, 0, 0))
    assert len(data["frames"]) == 96
    for f, frame in enumerate(data["frames"], 1):
        assert frame["frame"] == f
        assert frame["transforms"] == [[0, 1, 0, -1, 0, 0, 0, 0, 1, x, 4, 5] for x in (f, 3)]
        assert frame["camera"] == [3, 4, 5, 0.3, 0, 0, -1, 0, 0, 1, 0, 0, -1, 0, 0, 0]
        assert frame["lights"] == [
            [3, 4, 5, w, 0, 1, 0, 2, -1, 0, 0, 3, 1, 0.5, 0.25, 0] for w in (100 + f, 1, 2, 3)
        ]
    with pytest.raises(FileExistsError):
        alloy.run(shot, dest)
    with pytest.raises(ValueError, match="absolute"):
        alloy.run(shot, dest.relative_to(tmp_path))


@pytest.mark.parametrize("frame", [42, 96])
def test_geometry_change_before_publication(shot, tmp_path, frame):
    scene = shot.context.scene
    if frame != 96:
        shot.wheel.animation_data = object()
    advance = scene.frame_set

    def animate(f):
        advance(f)
        shot.dial.data.vertices[0].co = (0, 0, 0.1 if f == frame else 0)

    scene.frame_set = animate
    with pytest.raises(ValueError, match="changing mesh"):
        alloy.run(shot, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_bad_inputs(shot):
    shot.cam.data.shift_x = 0.1
    with pytest.raises(ValueError, match="perspective"):
        alloy.camera(shot.cam)
    shot.lights[0].data.shape = "DISK"
    with pytest.raises(ValueError, match="rectangular"):
        alloy.light(shot.lights[0])
    shot.dial.data.corner_normals[0].vector = (0, 0, 0)
    with pytest.raises(ValueError, match="normal"):
        alloy.geometry(shot.dial)
    shot.wheel.modifiers[0].show_render = False
    with pytest.raises(ValueError, match="modifier"):
        alloy.validate_mesh(shot.wheel)


def test_invalid_text_slot_still_releases_temporary_mesh(shot):
    shot.text.material_slots.pop()
    with pytest.raises(ValueError, match="slot"):
        alloy.extract(shot.context)
    assert shot.text.cleared == [1]


@pytest.mark.parametrize("kind", ["dial", "text"])
def test_reject_shadow_catcher_geometry(shot, kind):
    getattr(shot, kind).is_shadow_catcher = True
    with pytest.raises(ValueError, match="shadow catcher geometry"):
        alloy.extract(shot.context)


def test_incomplete_or_hidden_shot(shot):
    scene = shot.context.scene
    shot.dial.hide_render = True
    with pytest.raises(ValueError, match="hidden"):
        alloy.extract(shot.context)
    shot.dial.hide_render = False
    scene.objects.pop()
    with pytest.raises(ValueError, match="inventory"):
        alloy.extract(shot.context)
