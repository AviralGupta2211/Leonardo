"""Bake a Blender AgX display transform from linear RGB into a logarithmic 65³ table."""

import math
import sys
from array import array
from pathlib import Path

SIZE = 65


def run(file):
    import bpy

    if file.suffix != ".png" or file.exists():
        raise ValueError("Need an unused PNG path")
    scene = bpy.context.scene
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.dither_intensity = 0
    out = scene.render.image_settings
    out.file_format, out.color_mode, out.color_depth = "PNG", "RGB", "8"
    image = bpy.data.images.new("Lathe Calibration", SIZE * SIZE, SIZE, float_buffer=True)
    # Log2(1 + 512 * x) over [0,16] including black. Flip blue for PNG row order.
    axis = [math.expm1(math.log(2) * i / 4) / 512 for i in range(SIZE)]
    pixels = array("f")
    for b in reversed(axis):
        for g in axis:
            for r in axis:
                pixels.extend((r, g, b, 1))
    image.pixels.foreach_set(pixels)
    image.save_render(str(file), scene=scene)


if __name__ == "__main__":
    run(Path(sys.argv[-1]))
