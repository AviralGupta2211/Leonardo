"""Synthetic schedules, source headers and a small VSE double. No Blender or project inputs."""

import importlib
import json
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
timeline = importlib.import_module("experiments.match_cut.timeline")
cut = importlib.import_module("experiments.contact_film.cut")
direct = importlib.import_module("experiments.match_cut.direct")

STEMS = ("room", "case", "latch", "spring", "skin")


@pytest.mark.parametrize("detail,count", [(27, 129), (74, 169)])
def test_complete_rolls_and_exact_five_stem_sum(tmp_path, monkeypatch, detail, count):
    root = tmp_path.resolve()
    # Only exercise the header and endpoint checks here. The VSE double supplies pixels.
    header = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">IIBB", 1920, 1080, 16, 2)
    image = header + b"\0\0\0\0IEND\xaeB\x60\x82"
    for name, n in (("Live", 142), ("Detail", detail)):
        (root / name).mkdir()
        for i in range(1, n + 1):
            (root / name / f"{i:04}.png").write_bytes(image)
    audio = root / "Audio/Stems"
    audio.mkdir(parents=True)
    tracks = {name: np.array([i, -i], dtype="<i2") for i, name in enumerate(STEMS, 1)}
    tracks["Mix"] = np.array([15, -15], dtype="<i2")
    for name in tracks:
        ((audio.parent if name == "Mix" else audio) / f"{name}.wav").touch()

    def pcm(path, samples):
        cut.regular(path)
        assert samples == count * 2000
        return tracks[path.stem]

    monkeypatch.setattr(cut, "pcm", pcm)

    def read():
        return timeline.inputs(root, {"Live": 142, "Detail": detail}, count)

    mix, stems = read()
    assert tuple(stems) == STEMS and mix.tolist() == [15, -15]
    cam = audio / "cam.wav"
    cam.touch()
    with pytest.raises(ValueError, match="stem set"):
        read()
    cam.unlink()
    # A wrapping int16 sum would match this mix.
    for name in STEMS:
        tracks[name][:] = (16384, -16384)
    tracks["Mix"][:] = (16384, -16384)
    with pytest.raises(ValueError, match="integer stem sum"):
        read()
    handle = root / "Live/0142.png"
    handle.write_bytes(image[:-1])
    with pytest.raises(ValueError, match="PNG"):
        read()
    handle.unlink()
    handle.symlink_to(root / "Live/0001.png")
    with pytest.raises(ValueError, match="linked"):
        read()
    handle.unlink()
    handle.write_bytes(image)
    (root / f"Detail/{detail:04}.png").unlink()
    with pytest.raises(ValueError, match="Detail frame set"):
        read()


def _strip(kind, channel, start, length, muted=False):
    return SimpleNamespace(
        type=kind,
        channel=channel,
        mute=muted,
        lock=False,
        modifiers=[],
        retiming_keys=[],
        frame_start=start,
        frame_duration=length,
        frame_final_start=start,
        frame_final_end=start + length,
        frame_offset_start=0,
        frame_offset_end=0,
        animation_offset_start=0,
        animation_offset_end=0,
    )


def _picture(folder, first, start, length, lookups):
    strip = _strip("IMAGE", 1, start, length)
    strip.directory = f"//{folder}/"
    strip.elements = [SimpleNamespace(filename=f"{n:04}.png") for n in range(first, first + length)]
    strip.colorspace_settings = SimpleNamespace(name="Non-Color")
    strip.alpha_mode, strip.blend_type = "STRAIGHT", "REPLACE"
    strip.blend_alpha = strip.color_multiply = strip.color_saturation = 1
    strip.transform = SimpleNamespace(scale_x=1, scale_y=1, offset_x=0, offset_y=0, rotation=0)
    strip.crop = SimpleNamespace(min_x=0, max_x=0, min_y=0, max_y=0)
    strip.use_proxy = strip.use_reverse_frames = strip.use_flip_x = strip.use_flip_y = False
    strip.use_deinterlace = strip.use_multiview = strip.multiply_alpha = False
    strip.strobe = 0

    def lookup(frame):
        lookups.append(frame)
        return strip.elements[frame - start]

    strip.strip_elem_from_frame = lookup
    return strip


def _scene(shots, count, master, lookups):
    strips, markers = {}, []
    for name, folder, first, start, length in shots:
        strips[name] = _picture(folder, first, start, length, lookups)
        markers.append(SimpleNamespace(name=name, frame=start))
    for channel, (name, path) in enumerate(cut.audio_paths(STEMS, master).items(), 2):
        strip = _strip("SOUND", channel, 1, count, master and name != "Master")
        strip.sound = SimpleNamespace(
            filepath=path, packed_file=None, use_mono=False, samplerate=48000, channels="STEREO"
        )
        strip.volume, strip.pan, strip.sound_offset = 1, 0, 0
        strips[name] = strip
    scene = SimpleNamespace(
        name="Cut",
        node_tree=None,
        timeline_markers=markers,
        sequence_editor=SimpleNamespace(strips=strips, channels=[], proxy_dir=""),
        render=SimpleNamespace(ffmpeg=SimpleNamespace(), image_settings=SimpleNamespace()),
        display_settings=SimpleNamespace(),
        view_settings=SimpleNamespace(),
        sequencer_colorspace_settings=SimpleNamespace(),
    )
    scene.frame_set = lambda f: setattr(scene, "frame_current", f)
    scene.frame_set(1)
    cut.settings(scene, count, check=False)
    return scene


@pytest.fixture
def native(tmp_path, monkeypatch):
    """Only simulate the operator boundary. Run the real readback, path and publication checks."""
    preferences = SimpleNamespace(filepaths=SimpleNamespace(use_scripts_auto_execute=False))
    data = SimpleNamespace(libraries=[], texts=[], actions=[], node_groups=[], user_map=dict)
    bpy = SimpleNamespace(
        root=tmp_path.resolve(),
        context=SimpleNamespace(preferences=preferences),
        data=data,
        app=SimpleNamespace(background=True, version=(4, 5, 0)),
        builds=[],
        lookups=[],
        fault=None,
        solos=[],
        paths=set(),
    )

    def inputs(root, rolls, count):
        assert root == bpy.root
        assert rolls == {"Live": 142, "Detail": {129: 27, 169: 74}[count]}
        bpy.schedule = direct.edit("Before" if count == 169 else "After")
        bpy.tracks = {}
        for i, name in enumerate(STEMS, 1):
            values = np.zeros(count * 4000, dtype="<i2")
            values[[i, -i]] = (i, -2 * i)
            bpy.tracks[name] = values
        bpy.mix = sum(bpy.tracks.values())
        return bpy.mix, bpy.tracks

    def assemble(bpy, path, shots, count, stems, master):
        assert not path.exists() and path.parent == bpy.root and stems == STEMS
        bpy.builds.append(master)
        path.write_text(json.dumps([shots, count, master]))

    def reopen(filepath, load_ui, use_scripts):
        assert not load_ui and not use_scripts
        shots, count, master = json.loads(Path(filepath).read_text())
        scene = bpy.context.scene = _scene(shots, count, master, bpy.lookups)
        strips = scene.sequence_editor.strips
        data.filepath, data.scenes = filepath, [scene]
        data.sounds = [s.sound for s in strips.values() if s.type == "SOUND"]
        bpy.paths = {s.filepath for s in data.sounds}
        bpy.paths.update(f"//{name}/{i:04}.png" for name, i in bpy.schedule)
        if bpy.fault == "lookup":
            original = strips["Return"].strip_elem_from_frame
            strips["Return"].strip_elem_from_frame = lambda f: original(f + (f == 91))
        elif bpy.fault == "path":
            bpy.paths.add("//Audio/Stems/cam.wav")
        elif bpy.fault == "lock":
            strips["room"].lock = True
        elif bpy.fault == "mono":
            strips["case"].sound.use_mono = True
        return {"FINISHED"}

    def mixdown(bpy, folder, reference):
        strips = bpy.context.scene.sequence_editor.strips
        audible = [
            name for name, strip in strips.items() if strip.type == "SOUND" and not strip.mute
        ]
        if audible == ["Master"]:
            actual = bpy.mix
        else:
            actual = sum(bpy.tracks[name] for name in audible)
        if len(audible) == 1 and audible[0] in STEMS:
            bpy.solos.append(audible[0])
        if (bpy.fault == "mix" and audible == list(STEMS)) or (
            bpy.fault == "solo" and audible == ["case"]
        ):
            actual = np.roll(actual, 2)
        return cut.compare_audio(actual.astype("<f4") / 32767, reference)

    def render(write_still, scene):
        s = bpy.context.scene
        assert write_still and scene == s.name
        name, index = bpy.schedule[s.frame_current - 1]
        value = _code(name, index) + int(bpy.fault == "rgb" and s.frame_current == 58)
        Path(s.render.filepath).write_text(str(value))
        if bpy.fault == "race":
            (bpy.root / "Cut.blend").write_text("other")
        if bpy.fault == "changed":
            Path(data.filepath).write_text("changed")
        return {"FINISHED"}

    def pixels(bpy, path):
        if path.parent.name in ("Live", "Detail"):
            return _code(path.parent.name, int(path.stem))
        return int(path.read_text())

    bpy.ops = SimpleNamespace(
        wm=SimpleNamespace(open_mainfile=reopen), render=SimpleNamespace(render=render)
    )
    bpy.utils = SimpleNamespace(blend_paths=lambda: bpy.paths)
    monkeypatch.setattr(timeline, "inputs", inputs)
    monkeypatch.setattr(cut, "assemble", assemble)
    monkeypatch.setattr(cut, "mixdown", mixdown)
    monkeypatch.setattr(cut, "pixels", pixels)
    return bpy


def _code(folder, number):
    return (32768 if folder == "Detail" else 0) + number


@pytest.mark.parametrize(
    "version,count,probes,fallback",
    [
        ("After", 129, [1, 31, 32, 58, 59, 129], False),
        ("Before", 169, [1, 27, 28, 67, 68, 169], True),
    ],
)
def test_new_cut_and_pinned_cli_reopen(
    native, version, count, probes, fallback, monkeypatch, capsys
):
    if fallback:
        native.fault = "mix"
    flags = [
        "blender",
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
        "-P",
        "experiments/match_cut/timeline.py",
        "--",
        str(native.root),
        version,
    ]
    monkeypatch.setitem(sys.modules, "bpy", native)
    monkeypatch.setattr(sys, "argv", flags)
    timeline.main()
    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith("CUT ")
    result = json.loads(line[4:])
    pin = cut.digest(native.root / "Cut.blend")
    assert result["sha256"] == pin
    assert result["frames"] == result["mapped_frames"] == count
    assert result["rgb16_exact_frames"] == probes
    assert result["sample_rate"] == 48000 and result["samples_per_channel"] == count * 2000
    assert result["fps"] == 24 and result["size"] == [1920, 1080]
    assert result["reopened"] and result["stem_sum_exact"] and result["native_mix"]["pcm16_matches"]
    assert result["controls"]["solo_pcm16_exact"] == result["stems"] == list(STEMS)
    assert result["controls"]["picture_mutes"] == ["Live", "Detail", "Return"]
    assert result["audible"] == ("master" if fallback else "stems")
    native.lookups.clear()
    native.solos.clear()
    flags.extend(["--verify", pin])
    timeline.main()
    assert capsys.readouterr().out.strip() == line
    assert native.builds == ([False, True] if fallback else [False])
    assert native.lookups == list(range(1, count + 1))
    assert native.solos == list(STEMS)
    strips = native.context.scene.sequence_editor.strips
    assert all(s.mute == (fallback and name in STEMS) for name, s in strips.items())
    assert native.context.scene.render.filepath == "//" and native.context.scene.frame_current == 1
    assert not list(native.root.glob(".cut-*"))


@pytest.mark.parametrize(
    "fault,message",
    [
        ("lookup", "wrong source at frame 91"),
        ("path", "external paths"),
        ("lock", "strip"),
        ("mono", "sound source"),
        ("rgb", "RGB16 changed at frame 58"),
        ("solo", "native solo differs from stem: case"),
        ("changed", "project changed"),
    ],
)
def test_readback_error_never_publishes(native, fault, message):
    native.fault = fault
    with pytest.raises(ValueError, match=message):
        timeline.run(native, native.root, "After")
    assert native.builds == [False]
    assert not list(native.root.iterdir())
    if fault == "solo":
        assert not any(s.mute for s in native.context.scene.sequence_editor.strips.values())


def test_bad_pin_existing_file_and_read_only_mix_failure(native):
    pin = timeline.run(native, native.root, "After")["sha256"]
    native.lookups.clear()
    with pytest.raises(FileExistsError):
        timeline.run(native, native.root, "After")
    with pytest.raises(ValueError, match="SHA256"):
        timeline.run(native, native.root, "After", "0" * 64)
    assert not native.lookups
    native.fault = "mix"
    with pytest.raises(cut.NativeMixError):
        timeline.run(native, native.root, "After", pin)
    assert native.builds == [False]
    assert cut.digest(native.root / "Cut.blend") == pin
    assert not list(native.root.glob(".cut-*"))


def test_no_clobber_at_publication(native):
    native.fault = "race"
    with pytest.raises(FileExistsError):
        timeline.run(native, native.root, "Before")
    assert (native.root / "Cut.blend").read_text() == "other"
    assert not list(native.root.glob(".cut-*"))


def test_pin_cannot_authorize_a_different_schedule(native):
    pin = timeline.run(native, native.root, "After")["sha256"]
    with pytest.raises(ValueError, match="frame_end"):
        timeline.run(native, native.root, "Before", pin)
    assert native.builds == [False] and cut.digest(native.root / "Cut.blend") == pin


def test_linked_project_rejected_even_with_matching_digest(native):
    other = native.root / "other"
    other.write_bytes(b"sentinel")
    (native.root / "Cut.blend").symlink_to(other)
    with pytest.raises(ValueError, match="linked"):
        timeline.run(native, native.root, "Before", cut.digest(other))
    assert other.read_bytes() == b"sentinel" and not native.builds


@pytest.mark.parametrize("flag,enabled", [("-y", False), ("--enable-autoexec", False), ("", True)])
def test_cli_rejects_autoexec_before_build(native, monkeypatch, flag, enabled):
    native.context.preferences.filepaths.use_scripts_auto_execute = enabled
    flags = ["blender", "--factory-startup", "--disable-autoexec"]
    if flag:
        flags.append(flag)
    monkeypatch.setitem(sys.modules, "bpy", native)
    monkeypatch.setattr(sys, "argv", [*flags, "--", str(native.root), "Before"])
    with pytest.raises(ValueError, match="autoexec"):
        timeline.main()
    assert not native.builds and not list(native.root.iterdir())


def test_verification_scratch_is_disjoint_from_the_sealed_film(native, monkeypatch):
    pin = timeline.run(native, native.root, "After")["sha256"]

    def interrupt(_bpy, folder, _reference):
        assert folder.parent == native.root.parent
        assert not list(native.root.glob(".cut-*"))
        raise TimeoutError("interrupted check")

    monkeypatch.setattr(cut, "mixdown", interrupt)
    with pytest.raises(TimeoutError, match="interrupted check"):
        timeline.run(native, native.root, "After", pin)
    assert cut.digest(native.root / "Cut.blend") == pin
