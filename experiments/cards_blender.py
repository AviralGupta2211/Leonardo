"""Build the solid-color paper study in Blender 4.5, without rendering it.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
    --python experiments/cards_blender.py -- INPUT.json FRESH.blend
"""

import hashlib
import json
import os
import sys
from pathlib import Path
from struct import Struct
from tempfile import TemporaryDirectory
from typing import NamedTuple

if __package__:
    from . import paper_scene
else:
    # Blender doesn't add the --python script's directory to the import path.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import paper_scene

GROUND_SIZE = 100
FLOAT = Struct("f")


class Rectangle(NamedTuple):
    location: tuple[float, float, float]
    scale: tuple[float, float, float]


class Pose(NamedTuple):
    camera: tuple[float, float, float]
    emitter: Rectangle
    radiance: float
    plates: list[Rectangle]


def linear_rgb(color):
    def decode(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return tuple(map(decode, paper_scene._rgb(color)))


def _rectangle(x, y, z, width, height):
    return Rectangle((x, -y, z), (width, height, 1.0))


def _float32(value):
    return FLOAT.unpack(FLOAT.pack(value))[0]


def pose(scene, frame):
    """Use exactly the coordinates passed to the paper renderer, with Y reflected."""
    (x, y, z), light, plates, _ = paper_scene._frame(scene, frame)
    half_width = 0.4 * z
    if max(abs(x) + half_width, abs(y) + half_width * 9 / 16) > GROUND_SIZE / 2:
        raise ValueError(f"frame {frame} extends beyond the ground")
    # Keyframe storage can collapse almost coincident planes onto one another.
    previous = 0.0
    for plate in plates:
        height = _float32(plate[2])
        if not previous < height < _float32(min(z, light[2])):
            raise ValueError(f"frame {frame} loses plane separation in Blender")
        previous = height
    return Pose((x, -y, z), _rectangle(*light[:5]), light[5], [_rectangle(*p) for p in plates])


def prepare(source: str):
    """Validate and sample the very same JSON string that will be embedded."""
    scene = json.loads(source, object_pairs_hook=paper_scene._object)
    paper_scene._schema(scene)
    for layer in scene["layers"]:
        if layer["pattern"] != 0:
            raise ValueError("Cycles cards require pattern=0 on every layer")
        name = "plate:" + layer["id"]
        if "\0" in name or len(name.encode("utf-8")) > 63:
            raise ValueError(f"invalid Blender 4.5 object name {name!r}")
    return scene, [pose(scene, i) for i in range(1, paper_scene.FRAMES + 1)]


def _configure(scene):
    import bpy

    scene.frame_start, scene.frame_end = 1, paper_scene.FRAMES
    render = scene.render
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y, render.resolution_percentage = 640, 360, 100
    render.pixel_aspect_x = render.pixel_aspect_y = 1
    render.fps, render.fps_base = 24, 1
    render.use_motion_blur = False
    render.dither_intensity = 0
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    scene.display_settings.display_device = "sRGB"
    view = scene.view_settings
    view.view_transform, view.look = "Standard", "None"
    view.exposure, view.gamma = 0, 1
    scene.world = bpy.data.worlds.new("Black")
    scene.world.use_nodes = False
    scene.world.color = (0, 0, 0)

    cycles = scene.cycles
    cycles.seed = 37
    cycles.use_animated_seed = False
    cycles.use_adaptive_sampling = False
    cycles.use_denoising = False
    cycles.pixel_filter_type = "BOX"
    if hasattr(cycles, "filter_width"):
        cycles.filter_width = 1
    else:
        render.filter_size = 1
    cycles.max_bounces = cycles.diffuse_bounces = cycles.glossy_bounces = 0
    cycles.transmission_bounces = cycles.volume_bounces = cycles.transparent_max_bounces = 0


def _plane(scene, name, color=None):
    """A downward white emitter or an upward Lambertian receiver with local fill."""
    import bpy

    source = color is None
    mesh = bpy.data.meshes.new(name)
    corners = [(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)]
    mesh.from_pydata(corners, [], [(3, 2, 1, 0) if source else (0, 1, 2, 3)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    if obj.name != name:
        raise ValueError(f"Blender changed object name {name!r} to {obj.name!r}")
    obj.visible_camera = not source
    material = bpy.data.materials.new(name)
    mesh.materials.append(material)
    material.use_nodes = True
    material.cycles.emission_sampling = "FRONT" if source else "NONE"
    nodes = material.node_tree.nodes
    link = material.node_tree.links.new
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (400, 0)
    emission = nodes.new("ShaderNodeEmission")
    emission.location = (-160, 0)
    if source:
        emission.inputs["Color"].default_value = (1, 1, 1, 1)
        link(emission.outputs[0], output.inputs["Surface"])
    else:
        rgba = (*linear_rgb(color), 1.0)
        diffuse = nodes.new("ShaderNodeBsdfDiffuse")
        diffuse.location = (-160, 220)
        diffuse.inputs["Color"].default_value = rgba
        diffuse.inputs["Roughness"].default_value = 0
        # Camera fill must not radiate into other surfaces, even in direct mode.
        if scene.get("legacy_fill", False):
            emission.inputs["Color"].default_value = rgba
            emission.inputs["Strength"].default_value = 0.34
        else:
            emission.inputs["Color"].default_value = (*[0.34 * v for v in rgba[:3]], 1.0)
            ray = nodes.new("ShaderNodeLightPath")
            ray.location = (-420, -40)
            link(ray.outputs["Is Camera Ray"], emission.inputs["Strength"])
        add = nodes.new("ShaderNodeAddShader")
        add.location = (120, 80)
        link(diffuse.outputs[0], add.inputs[0])
        link(emission.outputs[0], add.inputs[1])
        link(add.outputs[0], output.inputs["Surface"])
    return obj, emission.inputs["Strength"]


def _key_rectangle(obj, rect, frame):
    obj.location, obj.scale = rect
    obj.keyframe_insert("location", frame=frame)
    obj.keyframe_insert("scale", frame=frame)


def _animate(scene, data, poses):
    import bpy

    lens = bpy.data.cameras.new("camera")
    lens.type, lens.sensor_fit = "PERSP", "HORIZONTAL"
    lens.sensor_width, lens.lens = 36, 45
    lens.clip_start, lens.clip_end = 1e-6, 1000
    lens.dof.use_dof = False
    # An unrotated native camera looks down -Z with world +Y up.
    camera = bpy.data.objects.new("camera", lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    ground, _ = _plane(scene, "ground", data["ground"])
    ground.scale = (GROUND_SIZE, GROUND_SIZE, 1)
    emitter, strength = _plane(scene, "emitter")
    plates = [_plane(scene, "plate:" + p["id"], p["color"])[0] for p in data["layers"]]
    for frame, sample in enumerate(poses, 1):
        camera.location = sample.camera
        camera.keyframe_insert("location", frame=frame)
        _key_rectangle(emitter, sample.emitter, frame)
        strength.default_value = sample.radiance
        strength.keyframe_insert("default_value", frame=frame)
        for obj, rect in zip(plates, sample.plates, strict=True):
            _key_rectangle(obj, rect, frame)

    # Each newly keyed ID has its own single-slot action in Blender 4.5.
    strength.id_data.animation_data.action.name = "Emitter radiance"
    channels = [(camera, 3), (strength.id_data, 1), (emitter, 6)]
    channels.extend((plate, 6) for plate in plates)
    for owner, expected in channels:
        curves = owner.animation_data.action.fcurves
        if len(curves) != expected or any(len(c.keyframe_points) != len(poses) for c in curves):
            raise RuntimeError(f"Incomplete animation for {owner.name!r}")
        for curve in curves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
    scene.frame_set(1)


def build(path: Path, destination: Path, *, legacy_fill=False):
    if path.suffix.lower() != ".json" or destination.suffix != ".blend":
        raise ValueError("expected INPUT.json FRESH.blend")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise NotADirectoryError(destination.parent)
    raw = path.read_bytes()
    source = raw.decode("utf-8")
    data, poses = prepare(source)

    import bpy

    if bpy.app.version[:2] != (4, 5):
        raise RuntimeError("requires Blender 4.5")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene["source_json"] = source
    scene["legacy_fill"] = legacy_fill
    scene["source_sha256"] = hashlib.sha256(raw).hexdigest()
    _configure(scene)
    _animate(scene, data, poses)

    # Blender's background save can overwrite existing files. Publish a complete
    # copy with an exclusive hard link even if another job wins the same name.
    with TemporaryDirectory(dir=destination.parent.resolve()) as directory:
        staged = Path(directory) / "cards.blend"
        status = bpy.ops.wm.save_as_mainfile(filepath=str(staged), copy=True, relative_remap=False)
        if "FINISHED" not in status:
            raise RuntimeError("Blender failed to save cards")
        os.link(staged, destination)


if __name__ == "__main__":
    inputs = sys.argv[sys.argv.index("--") + 1 :]
    if len(inputs) < 2 or inputs[2:] not in ([], ["--legacy-fill"]):
        raise ValueError("expected -- INPUT.json FRESH.blend [--legacy-fill]")
    build(Path(inputs[0]), Path(inputs[1]), legacy_fill=len(inputs) > 2)
