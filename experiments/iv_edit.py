"""Blender 4.5: build and reopen an editable four-second VSE comparison.

blender --background --factory-startup --python-exit-code 1 -P experiments/iv_edit.py -- ROOT

Source numbers are zero-based. Blender frame 1 plays 0000.png and sample 0
of each full-length stem. The CGI ramp is already in the supplied pictures.
"""

import sys
from pathlib import Path

import bpy

STEMS = ("air", "ring", "click", "pulse", "escapement")
INSERT_START = 45
INSERT_END = 75  # Exclusive. Both cuts use the same 30 source images.


def picture(strips, root, folder, channel, start, end):
    paths = [root / folder / f"{frame:04}.png" for frame in range(start, end)]
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    strip = strips.new_image(folder.title(), str(paths[0]), channel, start + 1)
    for path in paths[1:]:
        strip.elements.append(path.name)
    strip.directory = f"//{folder}/"
    strip.blend_type = "REPLACE"
    return strip


def setup(scene, root, edit):
    scene.frame_start, scene.frame_end = 1, len(edit["frames"])
    render = scene.render
    render.fps, render.fps_base = edit["fps"], 1.0
    render.resolution_x, render.resolution_y, render.resolution_percentage = 1920, 1080, 100
    render.ffmpeg.audio_mixrate = edit["sample_rate"]
    scene["cue_sample"] = edit["cue_sample"]
    scene.timeline_markers.new("Contact", frame=edit["contact"] + 1)
    strips = scene.sequence_editor_create().strips
    for channel, stem in enumerate(STEMS, 1):
        path = root / "audio" / f"{stem}.wav"
        if not path.is_file():
            raise FileNotFoundError(path)
        audio = strips.new_sound(stem.title(), str(path), channel, 1)
        if audio.frame_duration != scene.frame_end or audio.sound.samplerate != edit["sample_rate"]:
            raise ValueError(f"Expected a four-second 48 kHz stem: {path}")
        audio.show_waveform = True


def populate(scene, root, edit):
    strips = scene.sequence_editor.strips
    # Leave the entire plate under the insert so either trim remains reversible.
    if edit["variant"] == "continuous":
        picture(strips, root, "continuous", 6, 0, scene.frame_end)
    else:
        picture(strips, root, "plate", 6, 0, scene.frame_end)
        insert = picture(strips, root, "insert", 7, INSERT_START, INSERT_END)
        start = edit["cut"]
        end = start + sum(row["shot"] == "insert" for row in edit["frames"])
        insert.frame_offset_start = start - INSERT_START
        insert.frame_offset_end = INSERT_END - end
        scene.timeline_markers.new("Insert", frame=start + 1)
        scene.timeline_markers.new("Return", frame=end + 1)
    scene.frame_set(1)


def verify(scene, edit):
    """Check Blender's actual visible source for every frame after reloading."""
    strips = scene.sequence_editor.strips
    images = [s for s in strips if s.type == "IMAGE"]
    for row in edit["frames"]:
        frame = row["frame"] + 1
        visible = (s for s in images if s.frame_final_start <= frame < s.frame_final_end)
        top = max(visible, key=lambda s: s.channel)
        folder = "continuous" if row["shot"] == "composite" else row["shot"]
        source = top.directory + top.strip_elem_from_frame(frame).filename
        if source != f"//{folder}/{frame - 1:04}.png":
            raise ValueError(f"{scene.name} frame {frame}: unexpected source {source}")
    for stem in STEMS:
        strip = strips[stem.title()]
        if (
            strip.sound.filepath != f"//audio/{stem}.wav"
            or strip.sound.samplerate != edit["sample_rate"]
            or (strip.frame_final_start, strip.frame_final_end) != (1, 97)
            or strip.sound_offset
            or strip.mute
            or strip.volume != 1.0
        ):
            raise ValueError(f"{scene.name}: unexpected timing or mix for {stem}")
    if (
        scene.timeline_markers["Contact"].frame != edit["contact"] + 1
        or scene["cue_sample"] != edit["cue_sample"]
    ):
        raise ValueError(f"{scene.name}: contact moved")


def main(root):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from iv_timeline import make_timeline

    edits = {
        "Cut": make_timeline(contact=48),
        "Cut +3": make_timeline(contact=48, cut_offset=3),
        "Continuous": make_timeline(contact=48, variant="continuous"),
    }
    bpy.ops.wm.read_factory_settings(app_template="Video_Editing")
    base = bpy.context.scene
    setup(base, root, edits["Continuous"])
    # Copy the common audio before adding pictures. Keep inactive scenes on save.
    scenes = {"Cut": base.copy(), "Cut +3": base.copy(), "Continuous": base}
    for name, scene in scenes.items():
        scene.name = name
        scene.use_fake_user = True
        populate(scene, root, edits[name])
    for sound in bpy.data.sounds:
        sound.filepath = bpy.path.relpath(sound.filepath, start=str(root))
    path = str(root / "edit.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path)
    if bpy.context.scene.name != "Continuous":
        raise ValueError("Expected Continuous as the active scene")
    for name, edit in edits.items():
        verify(bpy.data.scenes[name], edit)
    print(f"Verified three edits and five stems per scene in {path}")


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
