"""Build or verify a trusted Blender 4.5 edit with relative picture and sound sources.

Run with --background --factory-startup --disable-autoexec --python-exit-code 1
-P experiments/match_cut/timeline.py -- ABS_ROOT Before|After [--verify SHA256].
Keep the source tree and the independent Cut.blend digest under operator control.
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.contact_film import cut
from experiments.contact_film.cut import require

# Strip name, source directory, first source frame, timeline start, length.
# Keep the three native strips independent of direct.edit's frame-by-frame oracle.
SHOTS = {
    "Before": (
        ("Live", "Live", 1, 1, 27),
        ("Detail", "Detail", 5, 28, 40),
        ("Return", "Live", 28, 68, 102),
    ),
    "After": (
        ("Live", "Live", 1, 1, 31),
        ("Detail", "Detail", 1, 32, 27),
        ("Return", "Live", 59, 59, 71),
    ),
}


def inputs(root, rolls, count):
    """Check both complete rolls, including the unused handles, and the five stereo stems."""
    require(root.is_absolute() and root.is_dir() and root == root.resolve(), "unsafe root")
    for folder in (*rolls, "Audio", "Audio/Stems"):
        path = root / folder
        require(path.is_dir() and not path.is_symlink(), f"missing or linked {folder}")

    def names(folder, suffix):
        return {p.name for p in (root / folder).iterdir() if p.suffix.lower() == suffix}

    for folder, length in rolls.items():
        expected = {f"{i:04}.png" for i in range(1, length + 1)}
        require(names(folder, ".png") == expected, f"unexpected {folder} frame set")
        for name in sorted(expected):
            cut.png(root / folder / name)
    require(names("Audio", ".wav") == {"Mix.wav"}, "unexpected mix set")
    require(names("Audio/Stems", ".wav") == {f"{s}.wav" for s in cut.STEMS}, "unexpected stem set")
    samples = count * (cut.RATE // cut.FPS)
    mix = cut.pcm(root / "Audio/Mix.wav", samples)
    stems = {s: cut.pcm(root / f"Audio/Stems/{s}.wav", samples) for s in cut.STEMS}
    total = np.sum(list(stems.values()), axis=0, dtype=np.int32)
    require(np.array_equal(total, mix), "Mix.wav differs from integer stem sum")
    return mix, stems


def check_edit(bpy, shots, sources):
    """Inspect the reopened VSE, including Blender's own element lookup on every frame."""
    scene, data = bpy.context.scene, bpy.data
    require(
        len(data.scenes) == 1
        and scene.name == "Cut"
        and not data.libraries
        and not data.texts
        and not data.actions
        and not data.node_groups
        and not any(getattr(block, "animation_data", None) for block in data.user_map())
        and not scene.node_tree
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
        "unexpected scene, library, script or animation",
    )
    cut.settings(scene, len(sources), check=True)
    editor = scene.sequence_editor
    require(
        editor and not editor.proxy_dir and not any(c.mute or c.lock for c in editor.channels),
        "missing editor or changed channels",
    )
    strips = editor.strips
    master = "Master" in strips
    tracks = cut.audio_paths(cut.STEMS, master)
    require(
        len(strips) == len(shots) + len(tracks)
        and len(data.sounds) == len(tracks)
        and all(name in strips for name in tracks)
        and all(name in strips for name, *_ in shots),
        "unexpected strips or sounds",
    )
    require(
        sorted((m.frame, m.name) for m in scene.timeline_markers)
        == [(start, name) for name, _, _, start, _ in shots],
        "changed edit markers",
    )
    images = []
    for name, folder, first, start, length in shots:
        strip = strips[name]
        cut.check_strip(strip, "IMAGE", 1, start, length)
        cut.check_picture(strip, folder, first, length)
        images.append(strip)
    for frame, source in enumerate(sources, 1):
        active = [s for s in images if s.frame_final_start <= frame < s.frame_final_end]
        require(len(active) == 1, "picture gap or overlap")
        strip = active[0]
        element = strip.strip_elem_from_frame(frame)
        require(
            element and strip.directory + element.filename == source,
            f"wrong source at frame {frame}",
        )
    for channel, (name, path) in enumerate(tracks.items(), 2):
        strip = strips[name]
        cut.check_strip(strip, "SOUND", channel, 1, len(sources), master and name != "Master")
        sound = strip.sound
        require(
            sound
            and sound.filepath == path
            and not sound.packed_file
            and not sound.use_mono
            and (sound.samplerate, sound.channels) == (cut.RATE, "STEREO")
            and strip.volume == 1
            and strip.pan == strip.sound_offset == 0,
            "changed sound source or gain",
        )
    require(set(bpy.utils.blend_paths()) == set(sources).union(tracks.values()), "external paths")
    return master


def probe_controls(bpy, folder, shots, stems):
    """Exercise independent picture mutes and solo every stem in memory, even under a master."""
    scene = bpy.context.scene
    strips = scene.sequence_editor.strips
    pictures = [name for name, *_ in shots]
    audio = cut.audio_paths(cut.STEMS, "Master" in strips)
    original = {name: strips[name].mute for name in (*pictures, *audio)}
    try:
        for name in pictures:
            strips[name].mute = True
            require(
                all(strips[k].mute == (k == name or muted) for k, muted in original.items()),
                f"coupled picture mute: {name}",
            )
            strips[name].mute = False
        for name, expected in stems.items():
            for track in audio:
                strips[track].mute = track != name
            scene.frame_set(1)
            require(
                all(strips[k].mute == (k in audio and k != name) for k in original),
                f"coupled stem mute: {name}",
            )
            solo = cut.mixdown(bpy, folder, expected)
            require(solo["pcm16_matches"], f"native solo differs from stem: {name}")
    finally:
        for name, muted in original.items():
            strips[name].mute = muted
    require(all(strips[k].mute == muted for k, muted in original.items()), "mute restore failed")
    return {"picture_mutes": pictures, "solo_pcm16_exact": list(stems)}


def probe_picture(bpy, root, folder, shots, sources):
    """Decode both endpoints and both sides of each join through the reopened VSE."""
    scene = bpy.context.scene
    frames = sorted({i for _, _, _, start, n in shots for i in (start, start + n - 1)})
    original_path, original_frame = scene.render.filepath, scene.frame_current
    try:
        for frame in frames:
            scene.frame_set(frame)
            target = folder / f"{frame:04}.png"
            scene.render.filepath = str(target)
            require(scene.render.filepath == str(target), "truncated probe path")
            result = bpy.ops.render.render(write_still=True, scene=scene.name)
            require("FINISHED" in result, "VSE render failed")
            source = root / sources[frame - 1][2:]
            require(
                np.array_equal(cut.pixels(bpy, source), cut.pixels(bpy, target)),
                f"RGB16 changed at frame {frame}",
            )
            target.unlink()
    finally:
        scene.render.filepath = original_path
        scene.frame_set(original_frame)
    return frames


def run(bpy, root, version, pin=None):
    from experiments.iris import delivery
    from experiments.match_cut import direct

    sources = [f"//{folder}/{i:04}.png" for folder, i in direct.edit(version)]
    rolls = {
        "Live": direct.LIVE_COUNT,
        "Detail": cut.INSERT if version == "Before" else direct.DETAIL,
    }
    count, shots = len(sources), SHOTS[version]
    destination = root / "Cut.blend"
    building = pin is None
    if building and os.path.lexists(destination):
        raise FileExistsError(destination)
    mix, stems = inputs(root, rolls, count)
    # Interrupted probes must not change the sealed inventory on readback.
    work = root if building else root.parent
    with tempfile.TemporaryDirectory(dir=work, prefix=".cut-") as tmp:
        folder = Path(tmp)
        # The stage must be beside Cut.blend so // resolves identically before publication.
        path = Path(tmp + ".blend") if building else destination
        require(not building or not os.path.lexists(path), "occupied staging file")

        def readback(use_master):
            if building:
                cut.assemble(bpy, path, shots, count, cut.STEMS, use_master)
            sha = cut.digest(path) if building else pin
            cut.reopen(bpy, path, sha)
            master = check_edit(bpy, shots, sources)
            require(not building or use_master == master, "wrong audible strips")
            native = cut.mixdown(bpy, folder, mix)
            if not native["pcm16_matches"]:
                raise cut.NativeMixError("native mix differs from Mix.wav")
            return sha, master, native

        try:
            try:
                sha, master, native = readback(False)
            except cut.NativeMixError:
                if not building:
                    raise
                # As in the parent edit, retain all five muted controls under the stereo master.
                path.unlink()
                sha, master, native = readback(True)
            controls = probe_controls(bpy, folder, shots, stems)
            probes = probe_picture(bpy, root, folder, shots, sources)
            require(cut.digest(path) == sha, "project changed during verification")
            if building:
                delivery._publish(path, destination)
            require(cut.digest(destination) == sha, "published SHA256 changed")
        finally:
            if building:
                path.unlink(missing_ok=True)
    return {
        "sha256": sha,
        "version": version,
        "frames": count,
        "fps": cut.FPS,
        "size": [cut.WIDTH, cut.HEIGHT],
        "mapped_frames": count,
        "rgb16_exact_frames": probes,
        "stems": list(stems),
        "audible": "master" if master else "stems",
        "sample_rate": cut.RATE,
        "samples_per_channel": mix.size // 2,
        "stem_sum_exact": True,
        "native_mix": native,
        "controls": controls,
        "reopened": True,
    }


def main():
    import bpy

    flags = sys.argv[: sys.argv.index("--")]
    require(
        bpy.app.background
        and bpy.app.version[:2] == (4, 5)
        and "--factory-startup" in flags
        and "--disable-autoexec" in flags
        and not {"--enable-autoexec", "-y"}.intersection(flags)
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
        "use Blender 4.5 factory background with autoexec off",
    )
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("root", type=Path)
    parser.add_argument("version", choices=SHOTS)
    parser.add_argument("--verify")
    args = parser.parse_args(sys.argv[len(flags) + 1 :])
    result = run(bpy, args.root, args.version, args.verify)
    print("CUT " + json.dumps(result, separators=(",", ":"), allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
