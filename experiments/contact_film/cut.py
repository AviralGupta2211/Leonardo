"""Blender 4.5 LTS native cut. Run with -b --factory-startup --disable-autoexec
--python-exit-code 1 -P experiments/contact_film/cut.py -- ROOT [--macro N] [--verify SHA256].

Only reopen a trusted local build with an independently retained digest. The caller
pins the source bytes. This checks the actual edit, not a sidecar or saved notes.
"""

import argparse
import hashlib
import json
import os
import struct
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

LIVE, INSERT = 142, 74
FPS, RATE = 24, 48_000
WIDTH, HEIGHT = 1920, 1080
STEMS = ("room", "case", "latch", "spring", "skin")
BLOCK = 32


def require(ok, message):
    if not ok:
        raise ValueError(message)


def clips(macro):
    """Strip name, source directory, first source frame, timeline start, length."""
    if macro is None:
        return [("Live", "Live", 1, 1, LIVE)]
    require(type(macro) is int and 1 <= macro <= LIVE, "expected a one-based Live frame")
    before = [("Live", "Live", 1, 1, macro - 1)] if macro > 1 else []
    return [
        *before,
        ("Insert", "Insert", 1, macro, INSERT),
        ("Return", "Live", macro, macro + INSERT, LIVE - macro + 1),
    ]


def source_at(frame, macro):
    """Independent timeline oracle for Blender's strip_elem_from_frame."""
    if macro is None or frame < macro:
        return f"//Live/{frame:04}.png"
    if frame < macro + INSERT:
        return f"//Insert/{frame - macro + 1:04}.png"
    return f"//Live/{frame - INSERT:04}.png"


def regular(path):
    require(
        not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1,
        f"missing or linked file: {path.name}",
    )


def digest(path):
    regular(path)
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def png(path):
    regular(path)
    with path.open("rb") as file:
        header = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">IIBB", WIDTH, HEIGHT, 16, 2)
        require(file.read(len(header)) == header, "expected full-size RGB16 PNG")
        file.seek(-12, os.SEEK_END)
        require(file.read() == b"\0\0\0\0IEND\xaeB\x60\x82", "incomplete PNG")


def pcm(path, samples):
    regular(path)
    with wave.open(str(path), "rb") as wav:
        require(wav.getparams()[:4] == (2, 2, RATE, samples), "expected exact stereo PCM16 clock")
        data = wav.readframes(samples + 1)
        require(len(data) == 4 * samples, "incomplete PCM")
        return np.frombuffer(data, "<i2")


def inputs(root, count, stems):
    require(root.is_absolute() and root.is_dir() and root == root.resolve(), "unsafe root")
    sequences = {"Live": LIVE}
    if count != LIVE:
        sequences["Insert"] = INSERT
    for folder in (*sequences, "Audio", "Audio/Stems"):
        path = root / folder
        require(not path.is_symlink() and path.is_dir(), f"missing or linked {folder}")
    for folder, length in sequences.items():
        path = root / folder
        expected = {f"{i:04}.png" for i in range(1, length + 1)}
        names = {p.name for p in path.iterdir() if p.suffix.lower() == ".png"}
        require(names == expected, f"unexpected {folder} frame set")
        for name in sorted(names):
            png(path / name)
    tracks = {p.name for p in (root / "Audio/Stems").iterdir() if p.suffix.lower() == ".wav"}
    require(tracks == {f"{name}.wav" for name in stems}, "unexpected stem set")
    samples = count * (RATE // FPS)
    mix = pcm(root / "Audio/Mix.wav", samples)
    total = np.zeros(mix.shape, dtype=np.int32)
    for name in stems:
        total += pcm(root / f"Audio/Stems/{name}.wav", samples)
    require(np.array_equal(total, mix), "Mix.wav differs from integer stem sum")
    return mix


def settings(scene, count, *, check):
    def fields(obj, **values):
        for key, value in values.items():
            if check:
                require(getattr(obj, key) == value, f"unexpected {key}")
            else:
                setattr(obj, key, value)

    fields(
        scene,
        frame_start=1,
        frame_end=count,
        frame_step=1,
        use_preview_range=False,
        use_nodes=False,
        use_audio=True,
        audio_volume=1,
    )
    render = scene.render
    fields(
        render,
        fps=FPS,
        fps_base=1,
        frame_map_old=100,
        frame_map_new=100,
        resolution_x=WIDTH,
        resolution_y=HEIGHT,
        resolution_percentage=100,
        pixel_aspect_x=1,
        pixel_aspect_y=1,
        use_sequencer=True,
        use_compositing=False,
        use_border=False,
        use_multiview=False,
        use_stamp=False,
        dither_intensity=0,
        filepath="//",
    )
    fields(render.ffmpeg, audio_mixrate=RATE, audio_channels="STEREO")
    fields(
        render.image_settings,
        file_format="PNG",
        color_mode="RGB",
        color_depth="16",
        color_management="FOLLOW_SCENE",
    )
    # Display-referred RGB codes. Avoid an sRGB transfer-function round trip.
    fields(scene.display_settings, display_device="sRGB")
    fields(
        scene.view_settings,
        view_transform="Raw",
        look="None",
        exposure=0,
        gamma=1,
        use_curve_mapping=False,
        use_white_balance=False,
    )
    fields(scene.sequencer_colorspace_settings, name="Non-Color")


def audio_paths(stems, master):
    tracks = {name: f"//Audio/Stems/{name}.wav" for name in stems}
    if master:
        tracks["Master"] = "//Audio/Mix.wav"
    return tracks


def save(bpy, path):
    require(not os.path.lexists(path), "staging path occupied")
    result = bpy.ops.wm.save_as_mainfile(filepath=str(path), relative_remap=False)
    require("FINISHED" in result, "could not save native edit")


def assemble(bpy, path, shots, count, stems, master):
    result = bpy.ops.wm.read_factory_settings(app_template="Video_Editing")
    require("FINISHED" in result, "could not initialize VSE")
    scene = bpy.context.scene
    scene.name = "Cut"
    settings(scene, count, check=False)
    # The editing template otherwise serializes the user's home directory.
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"//"
    # Establish // before adding sound. Blender also stores a path on the strip
    # that changing strip.sound.filepath alone would leave absolute.
    save(bpy, path)
    path.unlink()
    strips = scene.sequence_editor_create().strips
    for name, folder, first, start, length in shots:
        strip = strips.new_image(name, f"//{folder}/{first:04}.png", 1, start)
        for number in range(first + 1, first + length):
            strip.elements.append(f"{number:04}.png")
        strip.directory = f"//{folder}/"
        strip.colorspace_settings.name = "Non-Color"
        strip.alpha_mode = "STRAIGHT"
        strip.blend_type = "REPLACE"
        scene.timeline_markers.new(name, frame=start)
    for channel, (name, source) in enumerate(audio_paths(stems, master).items(), 2):
        strip = strips.new_sound(name, source, channel, 1)
        strip.show_waveform = True
        strip.mute = master and name != "Master"
    scene.frame_set(1)
    save(bpy, path)


def check_strip(strip, kind, channel, start, length, muted=False):
    require(
        (strip.type, strip.channel, strip.mute) == (kind, channel, muted)
        and (strip.frame_start, strip.frame_duration) == (start, length)
        and (strip.frame_final_start, strip.frame_final_end) == (start, start + length)
        and not strip.frame_offset_start
        and not strip.frame_offset_end
        and not strip.animation_offset_start
        and not strip.animation_offset_end
        and not strip.modifiers
        and not strip.retiming_keys
        and not strip.lock,
        f"unexpected {kind} strip, timing or mute",
    )


def check_picture(strip, folder, first, length):
    transform, crop = strip.transform, strip.crop
    require(
        strip.directory == f"//{folder}/"
        and [e.filename for e in strip.elements]
        == [f"{i:04}.png" for i in range(first, first + length)]
        and strip.colorspace_settings.name == "Non-Color"
        and strip.alpha_mode == "STRAIGHT"
        and strip.blend_type == "REPLACE"
        and strip.blend_alpha == strip.color_multiply == strip.color_saturation == 1
        and transform.scale_x == transform.scale_y == 1
        and transform.offset_x == transform.offset_y == transform.rotation == 0
        and crop.min_x == crop.max_x == crop.min_y == crop.max_y == 0
        and not any(
            (
                strip.use_proxy,
                strip.use_reverse_frames,
                strip.use_flip_x,
                strip.use_flip_y,
                strip.use_deinterlace,
                strip.use_multiview,
                strip.strobe,
                strip.multiply_alpha,
            )
        ),
        "unexpected image source, interpretation or transform",
    )


def check_edit(bpy, macro, count, stems):
    scene = bpy.context.scene
    data = bpy.data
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
    settings(scene, count, check=True)
    editor = scene.sequence_editor
    require(
        editor and not editor.proxy_dir and not any(c.mute or c.lock for c in editor.channels),
        "missing editor or changed channels",
    )
    strips = editor.strips
    shots = clips(macro)
    master = "Master" in strips
    tracks = audio_paths(stems, master)
    require(
        len(strips) == len(shots) + len(tracks) and len(data.sounds) == len(tracks),
        "wrong strip or sound count",
    )
    require(
        sorted((m.frame, m.name) for m in scene.timeline_markers)
        == [(start, name) for name, _, _, start, _ in shots],
        "changed edit markers",
    )
    images = []
    for name, folder, first, start, length in shots:
        strip = strips[name]
        check_strip(strip, "IMAGE", 1, start, length)
        check_picture(strip, folder, first, length)
        images.append(strip)
    expected = set(tracks.values())
    for frame in range(1, count + 1):
        active = [s for s in images if s.frame_final_start <= frame < s.frame_final_end]
        require(len(active) == 1, "picture gap or overlap")
        strip = active[0]
        source = source_at(frame, macro)
        require(
            strip.directory + strip.strip_elem_from_frame(frame).filename == source,
            f"wrong source at frame {frame}",
        )
        expected.add(source)
    for channel, (name, path) in enumerate(tracks.items(), 2):
        strip = strips[name]
        check_strip(strip, "SOUND", channel, 1, count, master and name != "Master")
        sound = strip.sound
        require(
            sound
            and sound.filepath == path
            and not sound.packed_file
            and not sound.use_mono
            and (sound.samplerate, sound.channels) == (RATE, "STEREO")
            and strip.volume == 1
            and strip.pan == strip.sound_offset == 0,
            "changed sound source or gain",
        )
    require(set(bpy.utils.blend_paths()) == expected, "unexpected external file reference")
    return master


def float_wave(data):
    """Blender's native float WAV has format tag 3, unsupported by Python 3.11 wave."""
    require(
        data[:4] == b"RIFF"
        and data[8:12] == b"WAVE"
        and int.from_bytes(data[4:8], "little") == len(data) - 8,
        "invalid mixdown RIFF",
    )
    offset = 12
    chunks = {}
    while offset < len(data):
        require(offset + 8 <= len(data), "truncated mixdown chunk header")
        name, size = struct.unpack_from("<4sI", data, offset)
        offset += 8
        require(offset + size <= len(data) and name not in chunks, "invalid mixdown chunk")
        chunks[name] = data[offset : offset + size]
        offset += size + size % 2
    require(
        offset == len(data)
        and b"data" in chunks
        and chunks.get(b"fmt ", b"")[:16] == struct.pack("<HHIIHH", 3, 2, RATE, RATE * 8, 8, 32),
        "expected stereo float32 mixdown",
    )
    return np.frombuffer(chunks[b"data"], "<f4")


class NativeMixError(ValueError):
    """Native audio did not reproduce the expected stereo interval."""


def compare_audio(actual, reference):
    # Audaspace converts int16 to float with the positive full-scale divisor.
    # It may finish a block past the scene end. Never align, fit gain or trim the head.
    padding, partial = divmod(actual.size - reference.size, 2)
    if partial or not 0 <= padding <= BLOCK:
        raise NativeMixError("unexpected native mix duration")
    values = actual[: reference.size].astype(np.float64) * 32767
    require(np.isfinite(values).all(), "nonfinite native mix")
    error = np.abs(values - reference)
    return {
        "format": "F32",
        "pcm_scale": 32767,
        "max_error_lsb": float(error.max()),
        "extra_samples_per_channel": padding,
        "pcm16_matches": bool(np.array_equal(np.rint(values), reference)),
    }


def mixdown(bpy, folder, reference):
    path = folder / "Native.wav"
    result = bpy.ops.sound.mixdown(
        filepath=str(path),
        check_existing=False,
        container="WAV",
        codec="PCM",
        format="F32",
        channels="STEREO",
        mixrate=RATE,
        split_channels=False,
        accuracy=BLOCK,
    )
    require("FINISHED" in result, "native mixdown failed")
    regular(path)
    actual = float_wave(path.read_bytes())
    path.unlink()
    return compare_audio(actual, reference)


def pixels(bpy, path):
    png(path)
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        require(image.is_float and tuple(image.size) == (WIDTH, HEIGHT), "wrong image precision")
        values = np.empty(WIDTH * HEIGHT * 4, dtype=np.float32)
        image.pixels.foreach_get(values)
        return np.rint(values * 65535)
    finally:
        bpy.data.images.remove(image)


def probe_picture(bpy, root, folder, macro):
    """Decode both sides of each splice and the endpoints through the reopened VSE."""
    scene = bpy.context.scene
    frames = sorted({i for _, _, _, start, n in clips(macro) for i in (start, start + n - 1)})
    for frame in frames:
        scene.frame_set(frame)
        target = folder / f"{frame:04}.png"
        scene.render.filepath = str(target)
        require(scene.render.filepath == str(target), "truncated probe path")
        result = bpy.ops.render.render(write_still=True, scene=scene.name)
        require("FINISHED" in result, "VSE render failed")
        source = root / source_at(frame, macro)[2:]
        require(
            np.array_equal(pixels(bpy, source), pixels(bpy, target)),
            f"RGB16 changed at frame {frame}",
        )
        target.unlink()
    return frames


def reopen(bpy, path, pin):
    require(not bpy.context.preferences.filepaths.use_scripts_auto_execute, "autoexec enabled")
    require(digest(path) == pin, "Cut.blend SHA256 mismatch")
    result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    require("FINISHED" in result and Path(bpy.data.filepath) == path, "reopen failed")


def run(bpy, root, macro, pin, publish):
    shots = clips(macro)
    count = LIVE + (INSERT if macro is not None else 0)
    stems = STEMS + (("cam",) if macro is not None else ())
    destination = root / "Cut.blend"
    reference = inputs(root, count, stems)
    building = pin is None
    if building and os.path.lexists(destination):
        raise FileExistsError(destination)
    # Keep staged projects beside Cut.blend to preserve relative media paths.
    # A killed verification must never leave a new file in a sealed release.
    work = root if building else root.parent
    with tempfile.TemporaryDirectory(dir=work, prefix=".cut-") as scratch:
        folder = Path(scratch)
        staged = Path(scratch + ".blend")
        require(not os.path.lexists(staged), "occupied staging file")
        path = staged if building else destination

        def readback(use_master):
            if building:
                assemble(bpy, path, shots, count, stems, use_master)
            sha = digest(path) if building else pin
            reopen(bpy, path, sha)
            master = check_edit(bpy, macro, count, stems)
            require(not building or use_master == master, "wrong audible strips")
            native = mixdown(bpy, folder, reference)
            if not native["pcm16_matches"]:
                raise NativeMixError("native mix differs from Mix.wav")
            return sha, master, native

        try:
            try:
                sha, master, native = readback(use_master=False)
            except NativeMixError:
                if not building:
                    raise
                # Keep every stem editable and mute it under the exact stereo master.
                staged.unlink()
                sha, master, native = readback(use_master=True)
            probes = probe_picture(bpy, root, folder, macro)
            require(digest(path) == sha, "project changed during verification")
            if building:
                publish(staged, destination)
            require(digest(destination) == sha, "published SHA256 changed")
        finally:
            if building:
                staged.unlink(missing_ok=True)
    return {
        "sha256": sha,
        "frames": count,
        "macro": macro,
        "fps": FPS,
        "size": [WIDTH, HEIGHT],
        "mapped_frames": count,
        "rgb16_exact_frames": probes,
        "stems": list(stems),
        "audible": "master" if master else "stems",
        "sample_rate": RATE,
        "samples_per_channel": reference.size // 2,
        "stem_sum_exact": True,
        "native_mix": native,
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
        and not {"--enable-autoexec", "-y"}.intersection(flags),
        "use Blender 4.5 factory background with autoexec off",
    )
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("root", type=Path)
    parser.add_argument("--macro", type=int)
    parser.add_argument("--verify")
    args = parser.parse_args(sys.argv[len(flags) + 1 :])
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from iris.delivery import _publish

    report = run(bpy, args.root, args.macro, args.verify, _publish)
    print("CUT " + json.dumps(report, separators=(",", ":"), allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
