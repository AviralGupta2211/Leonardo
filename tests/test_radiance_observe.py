"""Exercise the observer on in-memory scene data without a Blender installation."""

import json
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import mock_open

import pytest

from experiments import radiance_observe as observer

EV = [-0.35, 0.125, 0.6]


def rna(**fields):
    properties = [
        NS(identifier=name, type="POINTER" if isinstance(value, NS) else "FLOAT", is_readonly=False)
        for name, value in fields.items()
    ]
    return NS(bl_rna=NS(properties=properties), **fields)


class Matrix(list):
    def normalized(self):
        return self


class Elements(list):
    def foreach_get(self, key, target):
        values = [v for item in self for v in getattr(item, key)]
        assert len(values) == len(target)
        for i, v in enumerate(values):
            target[i] = v


def mesh():
    return NS(
        name="Ceramic",
        vertices=Elements(NS(co=[i, 0, i % 2]) for i in range(4)),
        edges=Elements([NS(vertices=[0, 1]), NS(vertices=[1, 2])]),
        loops=Elements(NS(vertex_index=[i]) for i in range(4)),
        polygons=Elements([NS(loop_start=[0], material_index=[0], use_smooth=True)]),
    )


def obj(kind, name, data=None):
    matrix = Matrix([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    item = NS(
        name=name,
        type=kind,
        data=data,
        parent=None,
        matrix_world=matrix,
        rotation_mode="XYZ",
        matrix_basis=matrix,
        matrix_parent_inverse=matrix,
        hide_render=False,
        is_holdout=False,
        is_shadow_catcher=False,
        visible_camera=True,
        visible_diffuse=True,
        visible_glossy=True,
        visible_transmission=True,
        visible_volume_scatter=True,
        visible_shadow=True,
        material_slots=[],
        modifiers=[],
    )
    item.evaluated_get = lambda graph: item
    return item


def animate(owner, path, values):
    points = [
        NS(
            co=[i, v],
            interpolation="BEZIER",
            handle_left=[i - 0.3, v],
            handle_right=[i + 0.3, v],
            handle_left_type="AUTO",
            handle_right_type="AUTO",
            easing="AUTO",
        )
        for i, v in enumerate(values, 1)
    ]
    curve = NS(
        data_path=path,
        array_index=0,
        keyframe_points=points,
        extrapolation="CONSTANT",
        modifiers=[],
        group=None,
        sampled_points=[],
        mute=False,
        is_valid=True,
    )
    slot = object()
    strip = NS(channelbag=lambda requested: NS(fcurves=[curve]) if requested is slot else None)
    action = NS(layers=[NS(strips=[strip])], fcurves=[])
    owner.animation_data = NS(action_slot=slot, action=action, nla_tracks=[], drivers=[])
    return curve


def shot(values=None, mutate=None):
    view = rna(
        exposure=0.5, view_transform="AgX", look="Medium High", gamma=1, use_curve_mapping=False
    )
    render = rna(
        engine="CYCLES",
        fps=24,
        fps_base=1.0,
        resolution_x=320,
        resolution_y=180,
        resolution_percentage=100,
        image_settings=rna(file_format="PNG", color_depth="8"),
    )
    camera = obj(
        "CAMERA",
        "Lens",
        rna(
            name="Camera",
            lens=58,
            shift_x=0,
            dof=rna(focus_distance=1.2, aperture_fstop=5.6, focus_object=None),
        ),
    )
    sun = obj(
        "LIGHT",
        "Daylight",
        rna(
            name="Sun",
            type="SUN",
            energy=4.4,
            angle=0.05,
            color=[1, 0.8, 0.6],
            cycles=rna(use_mis=True),
            node_tree=None,
        ),
    )
    silk = obj(
        "LIGHT",
        "Silk",
        rna(
            name="Fill",
            type="AREA",
            size=0.6,
            size_y=0.4,
            color=[1, 1, 1],
            energy=14,
            cycles=rna(),
            node_tree=None,
        ),
    )
    assembly = obj("EMPTY", "Assembly.Mug")
    mug = obj("MESH", "Hero.Mug", mesh())
    mug.parent = assembly
    paint = NS(identifier="Base Color", default_value=[0.1, 0.4, 0.7, 1])
    stop = NS(position=0.2, color=[0.5, 0.5, 0.5, 1])
    ramp = rna(interpolation="LINEAR")
    ramp.elements = [stop]
    shader = rna(
        name="Glaze",
        type="BSDF_PRINCIPLED",
        bl_idname="ShaderNodeBsdfPrincipled",
        mute=False,
        color_ramp=ramp,
    )
    shader.inputs, shader.outputs = [paint], []
    link = NS(from_node=shader, from_socket=paint, to_node=shader, to_socket=paint, is_muted=False)
    mat = rna(name="Ceramic", use_nodes=True, node_tree=NS(nodes=[shader], links=[link]))
    mug.material_slots.append(NS(material=mat, link="DATA"))
    objects = [camera, sun, silk, assembly, mug]
    root = NS(
        name="Root",
        exclude=False,
        holdout=False,
        indirect_only=False,
        children=[],
        collection=NS(objects=objects, hide_render=False),
    )
    layer = rna(
        layer_collection=root,
        samples=0,
        use=True,
        cycles=rna(),
        material_override=None,
        world_override=None,
    )
    scene = NS(
        name="Studio",
        camera=camera,
        render=render,
        display_settings=rna(display_device="sRGB"),
        cycles=rna(device="CPU", samples=8, seed=41, use_denoising=True, max_bounces=7),
        use_nodes=False,
        sequence_editor=None,
        unit_settings=rna(scale_length=1),
        view_settings=view,
        world=rna(name="World", color=[0.1, 0.2, 0.3], node_tree=None, cycles=rna()),
        objects=objects,
        view_layers=[layer],
        frame_start=1,
        frame_step=1,
        frame_end=3,
    )
    motion = animate(camera, "location", [0.1, 0.2, 0.3])
    animate(sun, "rotation_euler", [0.2, 0.4, 0.6])
    key = animate(scene, "view_settings.exposure", values) if values is not None else None
    rig = NS(
        scene=scene,
        view_layer=layer,
        evaluated_depsgraph_get=lambda: None,
        camera=camera,
        sun=sun,
        silk=silk,
        mug=mug,
        paint=paint,
        stop=stop,
        link=link,
        layer=layer,
        assembly=assembly,
        motion=motion,
        key=key,
    )

    def frame_set(i):
        camera.matrix_world[0][3] = i / 10
        sun.matrix_world[0][2] = i / 5
        view.exposure = 0.5 if values is None else values[i - 1]
        if mutate and i == 2:
            mutate(rig)

    scene.frame_set = frame_set
    return rig


def report(*args):
    return json.loads(json.dumps(observer.observe(shot(*args))))


@pytest.mark.parametrize("values", [EV, [0.0] * 3])
def test_verify_absolute_keys_and_measured_ev(values):
    original = report()
    edited = report(values)
    assert original["exposures"] == [0.5] * 3 and not original["exposure_keys"]
    assert edited["exposures"] == values
    before = deepcopy(edited)
    assert observer.verify(original, edited, values)
    assert observer.verify(report([0.5] * 3), edited, values)
    assert edited == before
    assert observer.verify(original, edited, [ev + 1e-8 for ev in values])
    with pytest.raises(ValueError, match="exposure"):
        observer.verify(original, edited, [ev + 0.5 for ev in values])


@pytest.mark.parametrize(
    "field, change",
    [
        ("camera", lambda r: setattr(r.camera.data, "lens", 60)),
        ("camera", lambda r: setattr(r.camera.data.dof, "aperture_fstop", 8)),
        ("pose|camera", lambda r: r.camera.matrix_world[1].__setitem__(3, 0.01)),
        ("lights", lambda r: setattr(r.sun.data, "angle", 0.07)),
        ("lights", lambda r: r.sun.data.color.__setitem__(1, 0.7)),
        ("lights", lambda r: setattr(r.silk.data, "size_y", 0.42)),
        ("lights", lambda r: setattr(r.silk.data, "energy", 16)),
        ("lights", lambda r: r.silk.matrix_world[2].__setitem__(3, 0.1)),
        ("lights", lambda r: r.scene.world.color.reverse()),
        ("geometry", lambda r: r.assembly.matrix_world[0].__setitem__(3, 0.2)),
        ("geometry", lambda r: setattr(r.mug, "hide_render", True)),
        ("geometry", lambda r: r.mug.data.vertices[1].co.__setitem__(1, 0.1)),
        ("geometry", lambda r: r.mug.data.loops.reverse()),
        ("geometry", lambda r: setattr(r.mug.data.polygons[0], "material_index", [1])),
        ("geometry", lambda r: setattr(r.mug.data.polygons[0], "use_smooth", False)),
        ("materials", lambda r: r.paint.default_value.reverse()),
        ("materials", lambda r: setattr(r.stop, "position", 0.19)),
        ("materials", lambda r: setattr(r.link, "is_muted", True)),
        ("settings", lambda r: setattr(r.scene.cycles, "seed", 42)),
        ("settings", lambda r: setattr(r.scene.cycles, "max_bounces", 4)),
        ("settings", lambda r: setattr(r.scene.view_settings, "gamma", 1.2)),
        ("settings", lambda r: setattr(r.scene.render.image_settings, "color_depth", "16")),
        ("settings", lambda r: setattr(r.layer, "samples", 1)),
    ],
)
def test_middle_frame_mutations(field, change):
    with pytest.raises(ValueError, match=f"Changed ({field}) at frame 2"):
        observer.verify(report(), report(EV, change), EV)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["exposures"].__setitem__(1, 0.15),
        lambda r: r["exposures"].__setitem__(0, float("nan")),
        lambda r: r["exposure_keys"].clear(),
        lambda r: r["exposure_keys"].pop(1),
        lambda r: r["exposure_keys"][1].__setitem__(1, 0.0),
        lambda r: r["exposure_keys"][0].__setitem__(0, 1.5),
        lambda r: r["frames"].pop(),
        lambda r: r["frames"].reverse(),
        lambda r: r["frames"][1].pop("materials"),
        lambda r: r["timing"].update(fps_base=1.001),
        lambda r: r["timing"].update(step=2),
        lambda r: r["render"].update(samples=4),
        lambda r: r.update(unexpected=True),
    ],
)
def test_corrupt_or_inconsistent_report(change):
    edited = report(EV)
    change(edited)
    with pytest.raises(ValueError):
        observer.verify(report(), edited, EV)


@pytest.mark.parametrize("requested", [[], EV[:2], [0, True, 1], [1, float("inf"), 2], None])
def test_invalid_target(requested):
    with pytest.raises(ValueError):
        observer.verify(report(), report(EV), requested)


def test_active_slot_and_protected_animation():
    rig = shot(EV)
    rig.scene.animation_data.action_slot = object()
    with pytest.raises(ValueError, match="key"):
        observer.verify(report(), observer.observe(rig), EV)
    rig = shot(EV)
    rig.key.mute = True
    with pytest.raises(ValueError, match="F-curve"):
        observer.observe(rig)
    rig = shot(EV)
    rig.motion.keyframe_points[1].interpolation = "LINEAR"
    with pytest.raises(ValueError, match="animation"):
        observer.verify(report(), observer.observe(rig), EV)


@pytest.mark.parametrize("field", ["pose", "sun_direction"])
def test_identical_static_shots_are_outside_experiment(field):
    original, edited = report(), report(EV)
    for saved in (original, edited):
        for row in saved["frames"]:
            row[field] = saved["frames"][0][field]
    with pytest.raises(ValueError, match="motion"):
        observer.verify(original, edited, EV)


def test_write_only_a_new_report():
    destination = NS(open=mock_open())
    observer._write(shot(EV), destination)
    destination.open.assert_called_once_with("x", encoding="utf-8")
    payload = destination.open.return_value.write.call_args.args[0]
    assert observer.verify(report(), json.loads(payload), EV)
    destination.open.side_effect = FileExistsError
    with pytest.raises(FileExistsError):
        observer._write(shot(EV), destination)
    destination.open.return_value.write.assert_called_once()


def test_packed_texture_content():
    rig = shot(EV)
    node = rig.mug.material_slots[0].material.node_tree.nodes[0]
    node.image = NS(
        name="Wood",
        packed_file=NS(data=b"one"),
        colorspace_settings=NS(name="sRGB"),
        alpha_mode="STRAIGHT",
    )
    first = observer.observe(rig)
    node.image.packed_file.data = b"two"
    with pytest.raises(ValueError, match="materials"):
        observer.verify(first, observer.observe(rig), EV)


def test_curve_controls_and_temporary_mesh_cleanup():
    data = rna(render_resolution_u=12, bevel_depth=0.02)
    spline = rna(type="BEZIER")
    point = rna(co=[0, 1, 2], radius=0.4)
    spline.bezier_points = [point]
    data.splines = [spline]
    original = NS(data=data)
    cleared = []
    curve = NS(type="CURVE", to_mesh=mesh, to_mesh_clear=lambda: cleared.append(True))
    first = observer._geometry(original, curve)
    point.radius += 0.1
    assert observer._geometry(original, curve) != first
    assert cleared == [True, True]
