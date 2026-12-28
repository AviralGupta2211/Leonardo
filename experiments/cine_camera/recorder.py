"""Small in-memory observer for the camera writer. No editor, maps or assets.

This records our expected interaction surface, not Unreal behavior. Keep
geometry evaluation outside this module. Let tests damage the captured state.
"""

import struct
from types import SimpleNamespace as Record


def single(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


class Key:
    def __init__(self, frame, value):
        self.time = Record(frame_number=frame, sub_frame=0.0)
        self.value = value
        self.mode = "RCIM_LINEAR"

    def get_interpolation_mode(self):
        return self.mode

    def get_time(self, *, time_unit):
        if time_unit != "display":
            raise ValueError("read unit")
        return self.time

    def get_value(self):
        return self.value


class Channel:
    def __init__(self, name):
        self.channel_name = name
        self.values = []
        self.default = None

    def add_key(self, frame, value, *, sub_frame, time_unit, interpolation):
        if (sub_frame, time_unit, interpolation) != (0, "display", "linear"):
            raise ValueError("key units")
        key = Key(frame, value)
        self.values.append(key)
        return key

    def get_keys(self):
        return self.values

    def set_default(self, n):
        self.default = n

    def get_default(self):
        return self.default


class Double(Channel):
    pass


class Focal(Channel):
    def add_key(self, frame, value, **kw):
        return super().add_key(frame, single(value), **kw)


class Properties:
    def get_editor_property(self, name):
        return getattr(self, name)

    def set_editor_property(self, name, value):
        setattr(self, name, value)


class Part(Properties):
    def __init__(self, channels):
        self.channels = channels
        self.start = self.end = self.camera = None

    def set_camera_binding_id(self, identity):
        self.camera = identity

    def get_camera_binding_id(self):
        return self.camera


class Track:
    def __init__(self):
        self.parts = []

    def get_sections(self):
        return self.parts

    def add_section(self):
        part = Part(self.channels())
        self.parts.append(part)
        return part


class Cuts(Track):
    def channels(self):
        return []


class Transform(Track):
    def channels(self):
        # Intentionally reverse the axes. A writer relying on list order fails.
        return [
            Double(f"{prefix}.{axis}")
            for prefix in ("Scale", "Rotation", "Location")
            for axis in "ZYX"
        ]


class Glass(Track):
    def channels(self):
        return [Focal("Float")]


class Binding:
    def __init__(self, index, target):
        self.index = index
        self.target = target
        self.tracks = []
        self.parent = None

    def add_track(self, kind):
        t = kind()
        self.tracks.append(t)
        return t

    def is_valid(self):
        return type(self.index) is int and self.index >= 0

    def get_id(self):
        return self.index

    def get_parent(self):
        return self.parent

    def set_parent(self, parent):
        self.parent = parent

    def get_tracks(self):
        return self.tracks


class Camera:
    def __init__(self):
        self.component = Properties()
        self.component.lens_settings = Record(
            min_focal_length=4,
            max_focal_length=1000,
            squeeze_factor=1,
            min_f_stop=1.2,
            max_f_stop=22,
        )

    def set_actor_label(self, label):
        self.label = label

    def get_actor_label(self):
        return self.label

    def get_cine_camera_component(self):
        return self.component


class Asset(Binding):
    def __init__(self, path):
        super().__init__(-1, None)
        self.path = path
        self.bindings = []

    def get_path_name(self):
        return self.path


class Sequence:
    def set_display_rate(self, s, r):
        s.rate = r

    def get_display_rate(self, s):
        return s.rate

    def set_playback_start(self, s, start):
        s.start = start

    def set_playback_end(self, s, end):
        s.end = end

    def get_playback_start(self, s):
        return s.start

    def get_playback_end(self, s):
        return s.end

    def add_track(self, s, kind):
        return s.add_track(kind)

    def get_tracks(self, s):
        return s.tracks

    def add_possessable(self, s, obj):
        b = Binding(len(s.bindings), obj)
        s.bindings.append(b)
        return b

    def get_binding_id(self, s, binding):
        if binding not in s.bindings:
            raise ValueError("external camera")
        return binding.index

    def locate_bound_objects(self, s, binding, context):
        target = binding.target
        if binding not in s.bindings:
            return []
        if isinstance(target, Camera) and hasattr(context, "get_path_name"):
            return [target]
        if isinstance(context, Camera) and context.component is target:
            return [target]
        return []

    def get_bindings(self, s):
        return s.bindings


class Sections:
    def set_range(self, p, a, b):
        p.start, p.end = a, b

    def get_start_frame(self, p):
        return p.start

    def get_end_frame(self, p):
        return p.end

    def get_channels_by_type(self, p, kind):
        return [c for c in p.channels if isinstance(c, kind)]

    def get_all_channels(self, p):
        return p.channels


class PropertyPaths:
    def set_property_name_and_path(self, track, name, path):
        if name != path:
            raise ValueError("nested property")
        track.path = path

    def get_property_path(self, track):
        return track.path


class Recorder:
    CineCameraActor = Camera
    CameraActor = Camera
    LevelSequence = Asset
    LevelSequenceFactoryNew = object
    MovieScene3DTransformTrack = Transform
    MovieSceneFloatTrack = Glass
    MovieSceneCameraCutTrack = Cuts
    MovieSceneScriptingDoubleChannel = Double
    MovieSceneScriptingFloatChannel = Focal
    MovieSceneSequenceExtensions = Sequence()
    MovieSceneSectionExtensions = Sections()
    MovieScenePropertyTrackExtensions = PropertyPaths()
    MovieSceneTimeUnit = Record(DISPLAY_RATE="display")
    MovieSceneKeyInterpolation = Record(LINEAR="linear")
    RichCurveInterpMode = Record(RCIM_LINEAR="RCIM_LINEAR")
    EditorActorSubsystem = "actors"
    EditorAssetSubsystem = "assets"
    UnrealEditorSubsystem = "world"

    def __init__(self):
        self.actors = []
        self.assets = {}
        self.map = "/Game/LeonardoCameraLab/Lab.Lab"
        self.SystemLibrary = Record(get_engine_version=lambda: "5.7.0-simulated")
        self.EditorLoadingAndSavingUtils = Record(
            get_dirty_map_packages=list, get_dirty_content_packages=list
        )
        self.AssetToolsHelpers = Record(get_asset_tools=lambda: self)

    def get_editor_subsystem(self, which):
        if which not in ("world", "actors", "assets"):
            raise ValueError("subsystem")
        return self

    def get_editor_world(self):
        return Record(get_path_name=lambda: self.map)

    def get_game_world(self):
        return None

    def does_directory_exist(self, path):
        return path == "/Game/LeonardoCameraLab"

    def does_asset_exist(self, path):
        return path in self.assets

    def create_asset(self, name, path, kind, factory):
        folder = f"{path}/{name}"
        if folder in self.assets or kind is not Asset:
            raise ValueError("would replace")
        asset = Asset(f"{folder}.{name}")
        self.assets[folder] = asset
        return asset

    def get_all_level_actors(self):
        return self.actors

    def spawn_actor_from_class(self, kind, position, rotation):
        actor = kind()
        actor.initial = (position, rotation)
        self.actors.append(actor)
        return actor

    def Vector(self, x, y, z):
        return x, y, z

    def Rotator(self, *, roll, pitch, yaw):
        return roll, pitch, yaw

    def CameraFilmbackSettings(self, **kw):
        return Record(**{k: single(v) for k, v in kw.items()})

    def FrameNumber(self, value):
        return Record(value=value)

    def FrameRate(self, a, b):
        return Record(numerator=a, denominator=b)
