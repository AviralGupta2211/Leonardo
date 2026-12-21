"""Blender 4.5 worker for independent top-down, half-open Lathe repair crops."""

import hashlib
import json
import os
import struct
import sys
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter


def validate(job):
    """Preflight the entire plan before any render, including filename collisions."""
    fields = {"project", "dest", "size", "samples", "adaptive", "seed", "plan"}
    if not isinstance(job, dict) or job.keys() != fields:
        raise ValueError("Invalid job fields")
    size = job["size"]
    if not (
        isinstance(size, list)
        and len(size) == 2
        and all(type(n) is int and 4 <= n <= 65536 for n in size)
        and type(job["samples"]) is int
        and 1 <= job["samples"] <= 65536
        and type(job["seed"]) is int
        and 0 <= job["seed"] <= 2147483647
        and type(job["adaptive"]) in (int, float)
        and 0 <= job["adaptive"] <= 1
    ):
        raise ValueError("Invalid film or Cycles settings")
    w, h = size
    if not isinstance(job["plan"], list) or not job["plan"]:
        raise ValueError("Expected a nonempty plan")
    seen = set()
    for row in job["plan"]:
        if not isinstance(row, dict) or row.keys() != {"frame", "rects"}:
            raise ValueError("Invalid plan fields")
        frame = row["frame"]
        if type(frame) is not int or not 1 <= frame <= 96 or frame in seen:
            raise ValueError("Invalid or repeated frame")
        seen.add(frame)
        if not isinstance(row["rects"], list) or not row["rects"]:
            raise ValueError("Expected nonempty rects")
        for rect in row["rects"]:
            if not (
                isinstance(rect, list)
                and len(rect) == 4
                and all(type(n) is int for n in rect)
                and 0 <= rect[0] < rect[2] <= w
                and 0 <= rect[1] < rect[3] <= h
            ):
                raise ValueError(f"Invalid rect for frame {frame}: {rect}")
    if not isinstance(job["dest"], str):
        raise TypeError("Expected a destination path")
    dest = Path(job["dest"])
    if not dest.is_absolute() or dest.is_symlink() or not dest.is_dir() or any(dest.iterdir()):
        raise ValueError("Expected an absolute, existing empty destination directory")
    return dest


def border(rect, w, h):
    """Convert once to Blender's bottom-up film coordinates, without repadding."""

    def edge(pixel, extent):
        # As in lumen_stage, bias interior edges inside the desired truncation
        # interval so float32 storage cannot move an edge one pixel to the left.
        return (pixel + 0.125) / extent if 0 < pixel < extent else pixel / extent

    x0, y0, x1, y1 = rect
    return edge(x0, w), edge(h - y1, h), edge(x1, w), edge(h - y0, h)


def check_png(path, rect):
    """Reopen only our own new output. Blender's Python need not include Pillow."""
    x0, y0, x1, y1 = rect
    with path.open("rb") as stream:
        header = stream.read(33)
        if (
            len(header) != 33
            or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            or zlib.crc32(header[12:29]) != int.from_bytes(header[29:33], "big")
            or header[24:26] != b"\x08\x02"  # 8-bit RGB
        ):
            raise ValueError(f"Invalid RGB PNG: {path.name}")
        size = struct.unpack(">II", header[16:24])
        if size != (x1 - x0, y1 - y0):
            raise ValueError(f"Unexpected crop size {size} for {rect}")
        stream.seek(-12, os.SEEK_END)
        if stream.read() != b"\x00\x00\x00\x00IEND\xaeB\x60\x82":
            raise ValueError(f"Incomplete PNG: {path.name}")


def configure(bpy, job):
    scene = bpy.context.scene
    c, r = scene.cycles, scene.render
    with Path(bpy.data.filepath).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if (
        digest != job["project"]
        or r.engine != "CYCLES"
        or scene.view_settings.view_transform != "AgX"
        or scene.view_settings.look != "AgX - Medium High Contrast"
        or c.pixel_filter_type != "BOX"
        or r.film_transparent
        or (scene.frame_start, scene.frame_end) != (1, 96)
    ):
        raise ValueError("Unverified Lathe control")
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for dev in prefs.devices:
        dev.use = dev.type == "METAL"
    devices = [dev.name for dev in prefs.devices if dev.use]
    if not devices:
        raise RuntimeError("Metal unavailable")
    c.device = "GPU"
    c.samples, c.seed = job["samples"], job["seed"]
    c.use_animated_seed = False
    c.use_adaptive_sampling = job["adaptive"] > 0
    if c.use_adaptive_sampling:
        c.adaptive_threshold = job["adaptive"]
    # Match lathe_record's denoised lathe_control invocation.
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_use_gpu = True
    r.use_persistent_data = True
    r.use_sequencer = r.use_compositing = False
    r.resolution_percentage = 100
    r.resolution_x, r.resolution_y = job["size"]
    if [r.resolution_x, r.resolution_y] != job["size"]:
        raise ValueError("Blender clamped the film size")
    r.image_settings.file_format = "PNG"
    r.image_settings.color_depth = "8"
    r.image_settings.color_mode = "RGB"
    r.image_settings.compression = 10
    r.dither_intensity = 0
    return "METAL: " + ", ".join(devices)


def worker(job):
    import bpy

    dest = validate(job)
    device = configure(bpy, job)
    scene = bpy.context.scene
    r = scene.render
    writes = []
    # Blender can overwrite files. Render privately and publish each validated
    # file with an exclusive hard link, even if a name appeared after preflight.
    with TemporaryDirectory(dir=dest) as scratch:
        for row in job["plan"]:
            frame = row["frame"]
            start = perf_counter()
            scene.frame_set(frame)
            for index, rect in enumerate(row["rects"]):
                path = Path(scratch) / f"{frame:04d}_{index:02d}.png"
                left, bottom, right, top = border(rect, *job["size"])
                r.use_border = r.use_crop_to_border = True
                r.border_min_x, r.border_min_y = 0.0, 0.0
                r.border_max_x, r.border_max_y = right, top
                r.border_min_x, r.border_min_y = left, bottom
                r.filepath = str(path)
                if "FINISHED" not in bpy.ops.render.render(write_still=True):
                    raise RuntimeError(f"Failed render: {path.name}")
                check_png(path, rect)
                os.link(path, dest / path.name)
                writes.append(
                    {
                        "frame": frame,
                        "index": index,
                        "rect": rect,
                        "seconds": perf_counter() - start,
                    }
                )
                start = perf_counter()
        manifest = Path(scratch) / "worker.json"
        with manifest.open("x") as stream:
            json.dump(
                {"project": job["project"], "device": device, "writes": writes},
                stream,
                allow_nan=False,
                indent=2,
            )
            stream.write("\n")
        os.link(manifest, dest / manifest.name)


if __name__ == "__main__":
    (job_path,) = sys.argv[sys.argv.index("--") + 1 :]
    worker(json.loads(Path(job_path).read_text(encoding="utf-8")))
