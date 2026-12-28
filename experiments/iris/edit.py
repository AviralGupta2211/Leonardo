"""Blender 4.5 VSE. Pass -- build ROOT --name Cut --cut 61 or -- verify ROOT [--probe NEW_DIR].

Use -- roll ROOT --from-name Cut --from-cut 61 --name Revision --cut 65 to edit a copy.
Frame 1 starts at sample 0. Each strip includes all its handles, with element
numbers on the film clock. --cut accepts the start of shot 2 alone, or the
comma-separated starts of shots 2 through 5. Each has four frames of handles.
"""

import argparse
import hashlib
import io
import json
import os
import re
import struct
import sys
import tempfile
import wave
from pathlib import Path

END = 361  # Exclusive, like Blender's frame_final_end.
RATE = 48_000
SAMPLES = 720_000
TITLE = "Overlays"
MIX = "Mix.wav"
PROBES = (1, 60, 61, 62, 64, 65, 132, 133, 168, 204, 205, 249, 276, 277, 290, 300, 335, 360)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def boundaries(cut):
    middle = (cut, 133, 205, 277) if type(cut) is int else cut
    require(
        type(middle) is tuple
        and len(middle) == 4
        and all(
            type(f) is int and abs(f - origin) <= 4
            for f, origin in zip(middle, (61, 133, 205, 277), strict=True)
        ),
        "shot starts must stay inside their four-frame handles",
    )
    return (1, *middle, END)


def parse_cut(value):
    if not re.fullmatch(r"[1-9][0-9]{1,2}(?:,[1-9][0-9]{1,2}){0,3}", value):
        raise argparse.ArgumentTypeError("expected a shot start or four comma-separated starts")
    numbers = tuple(map(int, value.split(",")))
    cut = numbers[0] if len(numbers) == 1 else numbers
    boundaries(cut)
    return cut


def layout(cut):
    """Folder, channel, available source range and visible range (both half-open)."""
    starts = boundaries(cut)
    for i, (first, stop) in enumerate(((1, 65), (57, 137), (129, 209), (201, 281), (273, END))):
        # Alternate lanes so even the untrimmed sources never overlap on insertion.
        yield f"Plates/{i + 1:02}", 1 + i % 2, first, stop, starts[i], starts[i + 1]
    yield TITLE, 3, 277, END, 277, END


def regular(path):
    require(
        not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1,
        f"expected an unlinked regular file: {path}",
    )


def png_size(data, title, path):
    require(
        data[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
        and data[24:26] in ((b"\x08\x06",) if title else (b"\x08\x02", b"\x10\x02"))
        and data.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"),
        f"unexpected PNG: {path}",
    )
    size = struct.unpack_from(">II", data, 16)
    require(all(n and n % 2 == 0 for n in size), f"expected even dimensions: {path}")
    return size


def media(root):
    """Bind the project to the exact files, including unused handles, independent of ROOT."""
    digest = hashlib.sha256()

    def read(relative):
        path = root / relative
        regular(path)
        data = path.read_bytes()
        digest.update(relative.encode() + b"\0" + hashlib.sha256(data).digest())
        return data

    for path in (root / "Audio", root / "Plates"):
        require(path.is_dir() and not path.is_symlink(), f"unsafe media directory: {path}")
    stems = json.loads(read("Audio/sound.json"))["stems"]
    require(
        isinstance(stems, list)
        and stems
        and all(
            isinstance(s, str)
            and Path(s).name == s
            and "\\" not in s
            and Path(s).suffix.lower() == ".wav"
            for s in stems
        ),
        "expected WAV basenames in stems",
    )
    tracks = [MIX, *stems]
    require(len({s.casefold() for s in tracks}) == len(tracks), "duplicate audio track")
    for name in tracks:
        with wave.open(io.BytesIO(read(f"Audio/{name}")), "rb") as wav:
            require(
                wav.getframerate() == RATE
                and wav.getnchannels() == 2
                and wav.getnframes() == SAMPLES
                and len(wav.readframes(SAMPLES)) == SAMPLES * 2 * wav.getsampwidth(),
                f"expected 720000 stereo samples at 48 kHz: {name}",
            )

    size = None
    for folder, _, first, stop, _, _ in layout(61):
        path = root / folder
        require(path.is_dir() and not path.is_symlink(), f"unsafe media directory: {path}")
        for frame in range(first, stop):
            relative = f"{folder}/{frame:04}.png"
            actual = png_size(read(relative), folder == TITLE, relative)
            size = size or actual
            require(actual == size, f"size mismatch: {relative}")
    return size, tracks, digest.hexdigest()


def settings(scene, size, *, check):
    """Apply the production settings or check the saved values without touching them."""

    def apply(obj, **fields):
        for key, value in fields.items():
            if check:
                require(getattr(obj, key) == value, f"unexpected {key}, expected {value}")
            else:
                setattr(obj, key, value)

    render = scene.render
    apply(scene, frame_start=1, frame_end=360, frame_step=1, use_preview_range=False)
    apply(scene, use_audio=True, use_nodes=False)
    apply(render, fps=24, fps_base=1, pixel_aspect_x=1, pixel_aspect_y=1)
    apply(render, resolution_x=size[0], resolution_y=size[1], resolution_percentage=100)
    apply(render, use_sequencer=True, use_compositing=False, use_border=False, dither_intensity=0)
    apply(render.ffmpeg, audio_mixrate=RATE, audio_channels="STEREO")
    apply(render.image_settings, file_format="PNG", color_mode="RGB", color_depth="8")
    apply(scene.display_settings, display_device="sRGB")
    apply(scene.view_settings, view_transform="Standard", look="None", exposure=0, gamma=1)
    apply(scene.view_settings, use_curve_mapping=False, use_white_balance=False)
    apply(scene.sequencer_colorspace_settings, name="sRGB")


def assemble(bpy, root, name, cut):
    size, tracks, identity = media(root)
    result = bpy.ops.wm.read_factory_settings(app_template="Video_Editing")
    require("FINISHED" in result, "failed to initialize the video editor")
    scene = bpy.context.scene
    scene.name = name
    scene["iris_media_sha256"] = identity
    settings(scene, size, check=False)
    strips = scene.sequence_editor_create().strips
    for folder, channel, first, stop, start, end in layout(cut):
        strip = strips.new_image(folder, str(root / folder / f"{first:04}.png"), channel, first)
        for frame in range(first + 1, stop):
            strip.elements.append(f"{frame:04}.png")
        strip.directory = f"//{folder}/"
        strip.colorspace_settings.name = "sRGB"
        strip.alpha_mode = "STRAIGHT"
        strip.blend_type = "ALPHA_OVER" if folder == TITLE else "REPLACE"
        strip.frame_offset_start, strip.frame_offset_end = start - first, stop - end
        # Keep downstream angles protected from accidental manual drags.
        strip.lock = folder not in ("Plates/01", "Plates/02")
        if folder != TITLE:
            scene.timeline_markers.new(folder, frame=start)
    for channel, file in enumerate(tracks, 4):
        strip = strips.new_sound(file, str(root / "Audio" / file), channel, 1)
        strip.sound.filepath = f"//Audio/{file}"
        strip.show_waveform = True
        strip.mute = file != MIX
        strip.lock = True
    scene.frame_set(1)


def check_strip(strip, kind, channel, first, stop, start, end, muted=False):
    require(
        (strip.type, strip.channel, strip.mute) == (kind, channel, muted)
        and (strip.frame_start, strip.frame_duration) == (first, stop - first)
        and (strip.frame_offset_start, strip.frame_offset_end) == (start - first, stop - end)
        and (strip.frame_final_start, strip.frame_final_end) == (start, end)
        and not strip.animation_offset_start
        and not strip.animation_offset_end
        and not strip.modifiers,
        f"unexpected strip or trim: {strip.name}",
    )


def predecessor(source, cut):
    """Identify one exact saved edit, independently of its absolute location."""
    regular(source)
    with source.open("rb") as file:
        signature = hashlib.file_digest(file, "sha256").hexdigest()
    return json.dumps([source.stem, signature, boundaries(cut)[:-1]])


def verify(bpy, path, name, cut, *, load_ui=False, previous=None):
    """Reopen from disk and query Blender's frame mapping, including the last visible frame."""
    regular(path)
    size, tracks, identity = media(path.parent)
    result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=load_ui, use_scripts=False)
    require(
        "FINISHED" in result and Path(bpy.data.filepath).samefile(path), "failed to reopen edit"
    )
    scene = bpy.context.scene
    if previous is not None:
        require(scene.get("iris_rolled_from") == previous, "different predecessor project")
    elif name == "Cut":
        require("iris_rolled_from" not in scene, "expected the original cut")
    require(
        len(bpy.data.scenes) == 1
        and scene.name == name
        and not bpy.data.texts
        and not scene.animation_data
        and scene.get("iris_media_sha256") == identity,
        "unexpected scene, animation, scripts or changed source media",
    )
    settings(scene, size, check=True)
    require(scene.render.frame_map_old == scene.render.frame_map_new, "time remapping")
    editor = scene.sequence_editor
    require(
        editor
        and len(editor.strips) == 6 + len(tracks)
        and not any(c.mute for c in editor.channels),
        "missing, extra or muted channels",
    )
    markers = sorted((m.frame, m.name) for m in scene.timeline_markers)
    require(
        markers == [(a, f"Plates/{i:02}") for i, a in enumerate(boundaries(cut)[:-1], 1)],
        "shot markers changed",
    )
    for folder, channel, first, stop, start, end in layout(cut):
        strip = editor.strips[folder]
        check_strip(strip, "IMAGE", channel, first, stop, start, end)
        transform, crop = strip.transform, strip.crop
        require(
            transform.offset_x == transform.offset_y == transform.rotation == 0
            and transform.scale_x == transform.scale_y == 1
            and crop.min_x == crop.max_x == crop.min_y == crop.max_y == 0
            and not strip.use_flip_x
            and not strip.use_flip_y
            and not strip.use_deinterlace
            and strip.color_multiply == strip.color_saturation == 1,
            f"picture geometry or color changed: {folder}",
        )
        require(
            strip.lock == (folder not in ("Plates/01", "Plates/02"))
            and strip.directory == f"//{folder}/"
            and strip.colorspace_settings.name == "sRGB"
            and strip.alpha_mode == "STRAIGHT"
            and strip.blend_alpha == 1
            and strip.blend_type == ("ALPHA_OVER" if folder == TITLE else "REPLACE")
            and not strip.use_proxy
            and not strip.use_reverse_frames
            and [e.filename for e in strip.elements] == [f"{i:04}.png" for i in range(first, stop)],
            f"unexpected image source, handles or blend: {folder}",
        )
        for frame in range(start, end):
            require(
                strip.strip_elem_from_frame(frame).filename == f"{frame:04}.png",
                f"wrong source at {folder} frame {frame}",
            )
    for channel, file in enumerate(tracks, 4):
        strip = editor.strips[file]
        check_strip(strip, "SOUND", channel, 1, END, 1, END, file != MIX)
        sound = strip.sound
        require(
            sound.filepath == f"//Audio/{file}"
            and not sound.packed_file
            and (sound.samplerate, sound.channels) == (RATE, "STEREO")
            and strip.lock
            and strip.volume == 1
            and not strip.sound_offset,
            f"unexpected sound or mix: {file}",
        )
    print(
        f"Verified {name}: {size}, 360 frames, cut {cut}, {len(tracks)} tracks, SHA256 {identity}"
    )
    return scene


def roll(bpy, source, from_cut, name, cut):
    # Keep the saved editing workspace along with the existing strips and their controls.
    identity = predecessor(source, from_cut)
    scene = verify(bpy, source, source.stem, from_cut, load_ui=True)
    require(predecessor(source, from_cut) == identity, "source changed while loading")
    scene["iris_rolled_from"] = identity
    strips = scene.sequence_editor.strips
    for folder, _, first, stop, start, end in layout(cut):
        if folder == TITLE:
            continue
        strip = strips[folder]
        strip.frame_offset_start, strip.frame_offset_end = start - first, stop - end
        scene.timeline_markers[folder].frame = start
    scene.name = name


def build(bpy, path, cut, *, from_name=None, from_cut=None):
    if os.path.lexists(path):
        raise FileExistsError(path)
    if from_name is None:
        assemble(bpy, path.parent, path.stem, cut)
    else:
        roll(bpy, path.with_name(f"{from_name}.blend"), from_cut, path.stem, cut)
    # A sibling preserves // paths on the test reopen. Never replace an existing project.
    bpy.context.preferences.filepaths.save_version = 0
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".blend", delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(staged), copy=True, relative_remap=False, check_existing=False
        )
        require("FINISHED" in result, "save failed")
        previous = (
            predecessor(path.with_name(f"{from_name}.blend"), from_cut) if from_name else None
        )
        verify(bpy, staged, path.stem, cut, previous=previous)
        os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def project_name(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,61}", value):
        raise argparse.ArgumentTypeError("expected a project basename")
    return value


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "roll", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--name", type=project_name, default="Cut")
    parser.add_argument("--cut", type=parse_cut, default=61)
    parser.add_argument("--from-name", type=project_name)
    parser.add_argument("--from-cut", type=parse_cut)
    parser.add_argument("--probe", type=Path)
    parser.add_argument(
        "--all-frames", action="store_true", help="decode all 360 frames and mix down PCM"
    )
    args = parser.parse_args(argv)
    if (args.from_name is None) != (args.from_cut is None):
        parser.error("provide --from-name and --from-cut together")
    if args.mode == "roll" and args.from_name is None:
        parser.error("roll requires --from-name and --from-cut")
    if args.mode == "build" and args.from_name is not None:
        parser.error("building a new project has no predecessor")
    if args.all_frames and not args.probe:
        parser.error("--all-frames requires --probe")
    if args.probe and args.mode != "verify":
        parser.error("--probe requires verify")
    require(args.root.is_dir() and not args.root.is_symlink(), "expected a real project directory")
    path = args.root.resolve() / f"{args.name}.blend"

    import bpy

    require(bpy.app.version[:2] == (4, 5), "requires Blender 4.5 LTS")
    if args.mode in ("build", "roll"):
        build(bpy, path, args.cut, from_name=args.from_name, from_cut=args.from_cut)
        print(f"Published {path}")
    else:
        previous = (
            predecessor(path.with_name(f"{args.from_name}.blend"), args.from_cut)
            if args.from_name
            else None
        )
        scene = verify(bpy, path, args.name, args.cut, previous=previous)
        if args.probe:
            args.probe.mkdir()
            if args.all_frames:
                result = bpy.ops.sound.mixdown(
                    filepath=str(args.probe.resolve() / "Editor.wav"),
                    check_existing=False,
                    container="WAV",
                    codec="PCM",
                    format="S16",
                    split_channels=False,
                )
                require("FINISHED" in result, "VSE mixdown failed")
            for frame in range(1, 361) if args.all_frames else PROBES:
                scene.frame_set(frame)
                target = args.probe.resolve() / f"{frame:04}.png"
                scene.render.filepath = str(target)
                result = bpy.ops.render.render(write_still=True, scene=scene.name)
                require("FINISHED" in result and target.is_file(), f"probe failed: {frame}")
                data = target.read_bytes()
                require(
                    data[24:26] == b"\x08\x02"
                    and png_size(data, False, target)
                    == (scene.render.resolution_x, scene.render.resolution_y),
                    f"expected full-size 8-bit RGB probe: {target}",
                )


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
