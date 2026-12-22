"""Build a standalone editable six-second Blender sequence and verify its layers."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iv_edit import INSERT_END, INSERT_START, STEMS, picture


def main(root):
    bpy.ops.wm.read_factory_settings(app_template="Video_Editing")
    scene = bpy.context.scene
    scene.name = "Marunouchi"
    scene.frame_start, scene.frame_end = 1, 144
    scene.render.fps, scene.render.fps_base = 24, 1.0
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 100
    scene.render.ffmpeg.audio_mixrate = 48000
    for name, frame in [
        ("Street", 1),
        ("Wrist", 49),
        ("Latch", 97),
        ("Inside", 109),
        ("Return", 121),
    ]:
        scene.timeline_markers.new(name, frame=frame)
    strips = scene.sequence_editor_create().strips
    strips.new_sound("Street", str(root / "street/street.wav"), 1, 1)
    for channel, stem in enumerate(STEMS, 2):
        strips.new_sound(stem.title(), str(root / "audio" / (stem + ".wav")), channel, 49)
    for strip in strips:
        strip.show_waveform = True
        strip.sound.filepath = bpy.path.relpath(strip.sound.filepath, start=str(root))
    picture(strips, root, "street/lead", 7, 0, 48)
    # Add the wrist higher in the stack so the initial position cannot collide
    # with the first strip while Blender loads the sequence.
    wrist = picture(strips, root, "continuous", 8, 0, 96)
    wrist.frame_start = 49
    inside = picture(strips, root, "insert", 9, INSERT_START, INSERT_END)
    inside.frame_start = 49 + INSERT_START
    inside.frame_offset_start = 60 - INSERT_START
    inside.frame_offset_end = INSERT_END - 72
    scene.frame_set(1)
    project = str(root / "marunouchi.blend")
    bpy.ops.wm.save_as_mainfile(filepath=project, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=project)
    strips = bpy.context.scene.sequence_editor.strips
    recipe = json.loads((root / "street/timeline.json").read_text())
    for row in recipe["frames"]:
        f = row["frame"] + 1
        actual = max(
            (
                s
                for s in strips
                if s.type == "IMAGE" and s.frame_final_start <= f < s.frame_final_end
            ),
            key=lambda s: s.channel,
        )
        path = actual.directory + actual.strip_elem_from_frame(f).filename
        if path != f"//{row['source']}/{row['source_frame']:04d}.png":
            raise ValueError(f"Image changed at {f}")
    for name in ("Street", *(s.title() for s in STEMS)):
        s = strips[name]
        if (s.frame_final_start, s.frame_final_end, s.sound.samplerate) != (
            1 if name == "Street" else 49,
            145,
            48000,
        ):
            raise ValueError("Unexpected audio trim")
    bpy.ops.sound.mixdown(
        filepath=str(root / "street/reopened.wav"), container="WAV", codec="PCM", format="S16"
    )
    print("Verified all 144 pictures and six sound strips")


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
