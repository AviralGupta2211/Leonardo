"""Run in Blender on the small locally generated chart. Arguments after -- are DIR SHA256."""

import hashlib
import os
import sys
from pathlib import Path


def create(bpy, folder, expected):
    chart = folder / "Card.exr"
    if (
        bpy.app.version != (4, 5, 18)
        or folder.is_symlink()
        or list(folder.iterdir()) != [chart]
        or chart.is_symlink()
        or not chart.is_file()
        or not 0 < chart.stat().st_size < 2_000_000
        or chart.stat().st_nlink != 1
        or hashlib.sha256(chart.read_bytes()).hexdigest() != expected
    ):
        raise ValueError("Expected only the new Leonardo chart and Blender 4.5.18")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    camera = bpy.data.objects.new("Canvas", bpy.data.cameras.new("Canvas"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    render = scene.render
    render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    render.resolution_x, render.resolution_y, render.resolution_percentage = 320, 180, 100
    render.use_overwrite = False
    render.use_file_extension = False
    render.use_compositing = True
    render.image_settings.file_format = "OPEN_EXR"
    render.image_settings.color_mode = "RGBA"
    render.image_settings.color_depth = "16"
    render.image_settings.exr_codec = "ZIP"
    scene.view_settings.view_transform = "Raw"
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    layer = tree.nodes.new("CompositorNodeImage")
    layer.image = bpy.data.images.load(str(chart))
    layer.image.alpha_mode = "PREMUL"
    layer.image.colorspace_settings.name = "Linear Rec.709"
    if tuple(layer.image.size) != (320, 180) or not layer.image.is_float:
        raise ValueError("Chart has the wrong size or depth")
    over = tree.nodes.new("CompositorNodeAlphaOver")
    over.inputs[0].default_value = 1
    over.use_premultiply = False
    tree.links.new(layer.outputs["Image"], over.inputs[2])
    tree.links.new(over.outputs["Image"], tree.nodes.new("CompositorNodeComposite").inputs["Image"])
    for label, level in [("Black", 0.0), ("White", 1.0)]:
        over.inputs[1].default_value = (level, level, level, 1.0)
        target = folder / (label + ".exr")
        if os.path.lexists(target):
            raise FileExistsError(target)
        render.filepath = str(target)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"} or not target.is_file():
            raise RuntimeError("Compositor did not return the expected EXR")


if __name__ == "__main__":
    import bpy

    directory, sha = sys.argv[sys.argv.index("--") + 1 :]
    create(bpy, Path(directory).absolute(), sha)
