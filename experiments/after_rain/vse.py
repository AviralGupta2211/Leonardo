"""Blender 4.5 worker for the self-contained AFTER RAIN cut. All ranges are half-open."""

import json
import sys
from pathlib import Path

STARTS = (49, 105, 169)
END = 241
TITLE = 209
SHOTS = ("01  Shelter", "02  Camouflage", "03  Blue", "04  Departure")
MIX = "Audio/Mix.wav"


def layout(starts):
    """Strip name, folder, lane, whole source interval and visible interval."""
    if not (
        type(starts) is tuple
        and len(starts) == 3
        and all(type(f) is int and abs(f - s) <= 4 for f, s in zip(starts, STARTS, strict=True))
    ):
        raise ValueError("Expected three integer starts within four frames of the original cuts")
    edges = (1, *starts, END)
    sources = ((1, 53), (45, 109), (101, 173), (165, END))
    # Alternating lanes leave room for both handles before the trims are applied.
    return [
        (SHOTS[i], f"Plates/{i + 1:02}", 1 + i % 2, lo, hi, edges[i], edges[i + 1])
        for i, (lo, hi) in enumerate(sources)
    ] + [("End title", "Overlays", 3, TITLE, END, TITLE, END)]


def _settings(scene, size, *, check):
    def fields(obj, **values):
        for key, value in values.items():
            if not check:
                setattr(obj, key, value)
            if getattr(obj, key) != value:
                raise ValueError(f"Unexpected {key} in saved edit")

    render = scene.render
    fields(scene, frame_start=1, frame_end=END - 1, frame_step=1, use_preview_range=False)
    fields(scene, use_audio=True, audio_volume=1, use_nodes=False)
    fields(render, fps=24, fps_base=1, pixel_aspect_x=1, pixel_aspect_y=1)
    fields(render, resolution_x=size[0], resolution_y=size[1], resolution_percentage=100)
    fields(render, use_sequencer=True, use_compositing=False, use_border=False, dither_intensity=0)
    fields(render, filepath="//Preview/", threads_mode="FIXED", threads=4)
    fields(render.ffmpeg, audio_mixrate=48000, audio_channels="STEREO")
    fields(render.image_settings, file_format="PNG", color_mode="RGB", color_depth="8")
    # The plates have already passed through AgX. Blend straight titles in display space.
    fields(scene.display_settings, display_device="sRGB")
    fields(scene.view_settings, view_transform="Standard", look="None", exposure=0, gamma=1)
    fields(scene.view_settings, use_curve_mapping=False, use_white_balance=False)
    fields(scene.sequencer_colorspace_settings, name="sRGB")


def _build(bpy, root, scratch, rows, size, source):
    if "FINISHED" not in bpy.ops.wm.read_factory_settings(app_template="Video_Editing"):
        raise RuntimeError("Failed to initialize the video editor")
    scene = bpy.context.scene
    scene.name = "AFTER RAIN"
    scene["source_sha256"] = source
    _settings(scene, size, check=False)
    strips = scene.sequence_editor_create().strips
    for name, folder, lane, lo, hi, start, stop in rows:
        strip = strips.new_image(name, str(root / folder / f"{lo:04}.png"), lane, lo)
        for frame in range(lo + 1, hi):
            strip.elements.append(f"{frame:04}.png")
        strip.directory = f"//{folder}/"
        strip.colorspace_settings.name = "sRGB"
        strip.alpha_mode = "STRAIGHT"
        strip.blend_type = "ALPHA_OVER" if lane == 3 else "REPLACE"
        strip.frame_offset_start, strip.frame_offset_end = start - lo, hi - stop
        scene.timeline_markers.new(name, frame=start)
    sound = strips.new_sound("Stereo mix", str(root / MIX), 4, 1)
    sound.sound.filepath = f"//{MIX}"
    sound.show_waveform = sound.lock = True
    scene.frame_set(1)
    # Save outside the package. Exclusive publication avoids Blender's overwrite and backups.
    staged = scratch / "Cut.blend"
    result = bpy.ops.wm.save_as_mainfile(filepath=str(staged), copy=True, relative_remap=False)
    if "FINISHED" not in result:
        raise RuntimeError("Blender could not save the cut")
    with (root / staged.name).open("xb") as out:
        out.write(staged.read_bytes())


def _reopen(bpy, path, rows, size, source):
    from experiments.iris.edit import check_strip, require

    result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    require("FINISHED" in result and Path(bpy.data.filepath).samefile(path), "Could not reopen cut")
    scene = bpy.context.scene
    require(scene.get("source_sha256") == source, "Source media differ from the saved cut")
    require(
        len(bpy.data.scenes) == 1
        and scene.name == "AFTER RAIN"
        and not bpy.data.texts
        and not bpy.data.libraries
        and not any(getattr(block, "animation_data", None) for block in bpy.data.user_map())
        and scene.render.frame_map_old == scene.render.frame_map_new,
        "Changed scene, scripts, animation or time mapping",
    )
    _settings(scene, size, check=True)
    editor = scene.sequence_editor
    require(
        editor and len(editor.strips) == 6 and not any(c.mute for c in editor.channels),
        "Missing, extra or muted channels",
    )
    markers = sorted((m.frame, m.name) for m in scene.timeline_markers)
    require(markers == [(row[-2], row[0]) for row in rows], "Changed shot markers")
    for name, folder, lane, lo, hi, start, stop in rows:
        strip = editor.strips[name]
        check_strip(strip, "IMAGE", lane, lo, hi, start, stop)
        move, crop = strip.transform, strip.crop
        require(
            strip.directory == f"//{folder}/"
            and [e.filename for e in strip.elements] == [f"{f:04}.png" for f in range(lo, hi)]
            and all(
                strip.strip_elem_from_frame(f).filename == f"{f:04}.png" for f in range(start, stop)
            )
            and strip.colorspace_settings.name == "sRGB"
            and strip.alpha_mode == "STRAIGHT"
            and strip.blend_type == ("ALPHA_OVER" if lane == 3 else "REPLACE")
            and strip.blend_alpha == strip.color_multiply == strip.color_saturation == 1
            and move.offset_x == move.offset_y == move.rotation == 0
            and move.scale_x == move.scale_y == 1
            and crop.min_x == crop.max_x == crop.min_y == crop.max_y == 0
            and not (strip.use_flip_x or strip.use_flip_y or strip.use_deinterlace)
            and not (strip.lock or strip.use_reverse_frames or strip.use_proxy),
            f"Changed image strip or handles on {name}",
        )
    audio = editor.strips["Stereo mix"]
    check_strip(audio, "SOUND", 4, 1, END, 1, END)
    require(
        len(bpy.data.sounds) == 1
        and audio.sound.filepath == f"//{MIX}"
        and not audio.sound.packed_file
        and audio.lock
        and audio.show_waveform
        and (audio.sound.samplerate, audio.sound.channels) == (48000, "STEREO")
        and audio.volume == 1
        and audio.pan == 0
        and not audio.sound_offset,
        "Changed sound source, level or sync",
    )
    return scene


def _run(root, scratch, starts, size, source, check):
    import bpy

    if bpy.app.version[:2] != (4, 5):
        raise RuntimeError("Blender 4.5 LTS is required")
    rows = layout(tuple(starts))
    if not check:
        _build(bpy, root, scratch, rows, size, source)
    scene = _reopen(bpy, root / "Cut.blend", rows, size, source)
    # Blender 4.5 can repeat its last mix block. Keep it short and verify all padding is silent.
    result = bpy.ops.sound.mixdown(
        filepath=str(scratch / "Editor.wav"),
        container="WAV",
        codec="PCM",
        format="S16",
        accuracy=128,
        split_channels=False,
    )
    if "FINISHED" not in result:
        raise RuntimeError("Could not mix down the reopened editor")
    for frame in range(1, END):
        scene.frame_set(frame)
        scene.render.filepath = str(scratch / f"{frame:04}.png")
        if "FINISHED" not in bpy.ops.render.render(write_still=True, scene=scene.name):
            raise RuntimeError(f"VSE failed at frame {frame}")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    folder, temp, options = sys.argv[sys.argv.index("--") + 1 :]
    _run(Path(folder), Path(temp), *json.loads(options))
