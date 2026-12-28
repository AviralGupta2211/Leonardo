"""Unreal 5.7 Sequencer experiment. Importing this module never edits a project.

Use create only in the disposable camera lab described in the evidence. No
save, overwrite, asset load, plug-in management, remote control or source I/O.
"""

import hashlib
import math

from . import motion, verify

PACKAGE = "/Game/LeonardoCameraLab"
WORLD = PACKAGE + "/Lab.Lab"
AXES = ("Location.X", "Location.Y", "Location.Z", "Rotation.X", "Rotation.Y", "Rotation.Z")
SCALE = ("Scale.X", "Scale.Y", "Scale.Z")
FOCAL = "CurrentFocalLength"
F_STOP = 5.6
NEAR_CM = 0.01


def require(ok, name):
    if not ok:
        raise ValueError(name)


def plan_for(csv_bytes, digest, film, edit):
    require(type(csv_bytes) is bytes and len(csv_bytes) <= 371000, "bounded local camera bytes")
    require(
        type(digest) is str and hashlib.sha256(csv_bytes).hexdigest() == digest,
        "camera export identity",
    )
    plan = motion.compile_plan(csv_bytes, film, edit)
    verify.check(csv_bytes, plan)
    return plan


def create(csv_bytes, digest, film, edit, *, disposable_lab=False):
    """Explicit entry point. Give the unsaved disposable level and sequence to the operator."""
    require(disposable_lab is True, "requires explicit disposable lab")
    plan = plan_for(csv_bytes, digest, film, edit)
    import unreal

    return _write(unreal, plan, csv_bytes)


def _preflight(u, asset):
    version = u.SystemLibrary.get_engine_version()
    require(version.startswith("5.7."), "unexpected editor")
    editor = u.get_editor_subsystem(u.UnrealEditorSubsystem)
    world = editor.get_editor_world()
    require(
        world and world.get_path_name() == WORLD and editor.get_game_world() is None,
        "wrong level or playing",
    )
    dirty = u.EditorLoadingAndSavingUtils
    require(
        not dirty.get_dirty_map_packages() and not dirty.get_dirty_content_packages(),
        "dirty editor",
    )
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    require(
        assets.does_directory_exist(PACKAGE) and not assets.does_asset_exist(PACKAGE + "/" + asset),
        "new asset only",
    )
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    require(
        not any(isinstance(a, u.CameraActor) for a in actors.get_all_level_actors()),
        "camera already present",
    )
    return actors


def _channels(u, section, *, transform):
    ext = u.MovieSceneSectionExtensions
    if transform:
        require(
            section.get_editor_property("use_quaternion_interpolation") is False,
            "transform interpolation",
        )
        channels = list(ext.get_all_channels(section))
        require(
            all(isinstance(c, u.MovieSceneScriptingDoubleChannel) for c in channels),
            "unsupported transform channel type",
        )
        by_name = {str(c.channel_name): c for c in channels}
        require(
            len(channels) == 9 and set(by_name) == set(AXES + SCALE),
            "unsupported transform channels",
        )
        return [by_name[name] for name in AXES + SCALE]
    channels = list(ext.get_all_channels(section))
    require(
        len(channels) == 1 and isinstance(channels[0], u.MovieSceneScriptingFloatChannel),
        "focal channel",
    )
    return channels


def _section(u, track, shot):
    part = track.add_section()
    u.MovieSceneSectionExtensions.set_range(part, shot["start"], shot["stop"])
    return part


def _key(u, channel, tick, value):
    value = channel.add_key(
        u.FrameNumber(tick),
        value,
        sub_frame=0.0,
        time_unit=u.MovieSceneTimeUnit.DISPLAY_RATE,
        interpolation=u.MovieSceneKeyInterpolation.LINEAR,
    )
    require(value is not None, "failed key insertion")


def _camera(u, actors, sequence, cut_track, shot):
    keys = shot["keys"]
    actor = actors.spawn_actor_from_class(
        u.CineCameraActor,
        u.Vector(*keys[0][1:4]),
        u.Rotator(roll=keys[0][4], pitch=keys[0][5], yaw=keys[0][6]),
    )
    require(isinstance(actor, u.CineCameraActor), "camera creation")
    actor.set_actor_label("Leonardo_" + shot["lens"])
    component = actor.get_cine_camera_component()
    width, height = shot["filmback"]
    gate = u.CameraFilmbackSettings(
        sensor_width=width,
        sensor_height=height,
        sensor_horizontal_offset=0.0,
        sensor_vertical_offset=0.0,
    )
    optics = component.get_editor_property("lens_settings")
    require(
        optics.squeeze_factor == 1
        and optics.min_f_stop <= F_STOP <= optics.max_f_stop
        and all(optics.min_focal_length <= row[7] <= optics.max_focal_length for row in keys),
        "lens range",
    )
    for name, value in (
        ("filmback", gate),
        ("current_aperture", F_STOP),
        ("current_focal_length", keys[0][7]),
        ("override_custom_near_clipping_plane", True),
        ("custom_near_clipping_plane", NEAR_CM),
        ("constrain_aspect_ratio", True),
    ):
        component.set_editor_property(name, value)
    seq = u.MovieSceneSequenceExtensions
    binding = seq.add_possessable(sequence, actor)
    optics_binding = seq.add_possessable(sequence, component)
    optics_binding.set_parent(binding)
    pose = binding.add_track(u.MovieScene3DTransformTrack)
    transform = _section(u, pose, shot)
    transform.set_editor_property("use_quaternion_interpolation", False)
    channels = _channels(u, transform, transform=True)
    for scale in channels[6:]:
        scale.set_default(1.0)
    lens = optics_binding.add_track(u.MovieSceneFloatTrack)
    u.MovieScenePropertyTrackExtensions.set_property_name_and_path(lens, FOCAL, FOCAL)
    focus = _channels(u, _section(u, lens, shot), transform=False)[0]
    for tick, *values in keys:
        for channel, value in zip([*channels[:6], focus], values, strict=True):
            _key(u, channel, tick, value)
    cut = _section(u, cut_track, shot)
    cut.set_camera_binding_id(seq.get_binding_id(sequence, binding))
    return actor, binding, optics_binding


def _write(u, plan, csv_bytes):
    motion.validate(plan)
    verify.check(csv_bytes, plan)
    name = "Leonardo_" + plan["film"] + "_" + plan["edit"]
    actors = _preflight(u, name)
    factory = u.LevelSequenceFactoryNew()
    tools = u.AssetToolsHelpers.get_asset_tools()
    sequence = tools.create_asset(name, PACKAGE, u.LevelSequence, factory)
    require(
        sequence and sequence.get_path_name() == f"{PACKAGE}/{name}.{name}", "fresh camera asset"
    )
    seq = u.MovieSceneSequenceExtensions
    seq.set_display_rate(sequence, u.FrameRate(24, 1))
    seq.set_playback_start(sequence, 0)
    seq.set_playback_end(sequence, plan["frames"])
    track = seq.add_track(sequence, u.MovieSceneCameraCutTrack)
    cameras = [_camera(u, actors, sequence, track, s) for s in plan["shots"]]
    returned = _decode(u, sequence, cameras, plan)
    report = verify.check(csv_bytes, returned)
    return sequence, cameras, returned, report


def _one(items, kind):
    require(len(items) == 1 and isinstance(items[0], kind), "ambiguous track")
    return items[0]


def _part(u, track, span):
    sections = track.get_sections()
    require(len(sections) == 1 and _range(u, sections[0]) == span, "track interval")
    return sections[0]


def _range(u, part):
    e = u.MovieSceneSectionExtensions
    return e.get_start_frame(part), e.get_end_frame(part)


def _read_channel(u, channel, start, stop):
    keys = channel.get_keys()
    require(len(keys) == stop - start, "missing channel keys")
    result = []
    for i, key in enumerate(keys, start):
        t = key.get_time(time_unit=u.MovieSceneTimeUnit.DISPLAY_RATE)
        require(t.frame_number.value == i and t.sub_frame == 0, "wrong time")
        require(key.get_interpolation_mode() == u.RichCurveInterpMode.RCIM_LINEAR, "not linear")
        result.append(float(key.get_value()))
    return result


def _read_gate(component):
    gate = component.get_editor_property("filmback")
    get = component.get_editor_property
    require(
        gate.sensor_horizontal_offset == 0
        and gate.sensor_vertical_offset == 0
        and get("lens_settings").squeeze_factor == 1
        and get("constrain_aspect_ratio")
        and get("override_custom_near_clipping_plane")
        and math.isclose(get("custom_near_clipping_plane"), NEAR_CM, abs_tol=1e-7)
        and math.isclose(get("current_aperture"), F_STOP, abs_tol=1e-5),
        "physical lens",
    )
    return [float(gate.sensor_width), float(gate.sensor_height)]


def _identity(binding):
    require(binding is not None and binding.is_valid(), "invalid binding")
    value = binding.get_id()
    require(value is not None and str(value).strip(), "missing binding ID")
    return str(value)


def _decode(u, sequence, cameras, plan):
    """Read key times and values from Sequencer. Retain the crop as an explicit external decision."""
    seq = u.MovieSceneSequenceExtensions
    rate = seq.get_display_rate(sequence)
    require(
        (rate.numerator, rate.denominator) == (24, 1) and seq.get_playback_start(sequence) == 0,
        "clock",
    )
    track = _one(seq.get_tracks(sequence), u.MovieSceneCameraCutTrack)
    cuts = sorted(track.get_sections(), key=lambda p: _range(u, p)[0])
    expected = {_identity(b) for _, parent, child in cameras for b in (parent, child)}
    bindings = seq.get_bindings(sequence)
    require(
        len(bindings) == len(expected) == 2 * len(cameras)
        and {_identity(b) for b in bindings} == expected,
        "camera binding inventory",
    )
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    result = []
    for cut, record, reference in zip(cuts, cameras, plan["shots"], strict=True):
        actor, binding, child = record
        ancestor = binding.get_parent()
        require(ancestor is None or not ancestor.is_valid(), "actor binding is not a root")
        require(
            len(u.MovieSceneSectionExtensions.get_all_channels(cut)) == 0, "unsupported cut channel"
        )
        require(
            list(seq.locate_bound_objects(sequence, binding, world)) == [actor], "wrong bound actor"
        )
        component = actor.get_cine_camera_component()
        require(
            list(seq.locate_bound_objects(sequence, child, actor)) == [component],
            "wrong bound optics",
        )
        parent = child.get_parent()
        require(_identity(parent) == _identity(binding), "unparented optics")
        require(
            cut.get_camera_binding_id() is not None
            and cut.get_camera_binding_id() == seq.get_binding_id(sequence, binding),
            "wrong camera",
        )
        span = _range(u, cut)
        a, b = span
        require((a, b) == (reference["start"], reference["stop"]), "wrong cut")
        pose = _one(binding.get_tracks(), u.MovieScene3DTransformTrack)
        axes = _channels(u, _part(u, pose, span), transform=True)
        require(
            all(not scale.get_keys() and scale.get_default() == 1 for scale in axes[6:]), "scale"
        )
        lens = _one(child.get_tracks(), u.MovieSceneFloatTrack)
        require(
            u.MovieScenePropertyTrackExtensions.get_property_path(lens) == FOCAL, "wrong focal path"
        )
        focus = _channels(u, _part(u, lens, span), transform=False)
        columns = [_read_channel(u, c, a, b) for c in axes[:6] + focus]
        keys = [list(row) for row in zip(range(a, b), *columns, strict=True)]
        label = actor.get_actor_label()
        require(label == "Leonardo_" + reference["lens"], "camera label")
        result.append(
            {
                "lens": label.removeprefix("Leonardo_"),
                "keys": keys,
                "start": a,
                "stop": b,
                "filmback": _read_gate(actor.get_cine_camera_component()),
                "crop": list(reference["crop"]),
            }
        )
    return {
        "film": plan["film"],
        "edit": plan["edit"],
        "fps": rate.numerator,
        "frames": seq.get_playback_end(sequence),
        "raster": list(plan["raster"]),
        "shots": result,
    }
