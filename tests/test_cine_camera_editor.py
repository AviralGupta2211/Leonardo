"""Observe a bounded editor transaction and corrupt the returned records."""

import hashlib
import json
import sys

import pytest

from experiments.cine_camera import editor, recorder, rehearse, verify


@pytest.fixture
def example():
    data = rehearse.fixture("Forge", 901)
    pin = hashlib.sha256(data).hexdigest()
    return data, pin, editor.plan_for(data, pin, "Forge", "Original")


def test_explicit_opt_in_before_import(example, monkeypatch):
    data, pin, _ = example
    u = recorder.Recorder()
    monkeypatch.setitem(sys.modules, "unreal", u)
    with pytest.raises(ValueError, match="explicit"):
        editor.create(data, pin, "Forge", "Original", disposable_lab=1)
    with pytest.raises(ValueError, match="identity"):
        editor.create(data, "a" * 64, "Forge", "Original", disposable_lab=True)
    assert not u.assets and not u.actors
    sequence, actors, readback, report = editor.create(
        data, pin, "Forge", "Original", disposable_lab=True
    )
    assert sequence.start == 0 and sequence.end == 96 and report["landmarks"] == 864
    assert [a.label for a in u.actors] == ["Leonardo_Lens01", "Leonardo_Lens02", "Leonardo_Lens03"]
    assert [c.camera for c in sequence.tracks[0].parts] == [0, 2, 4]
    assert [row["crop"] for row in readback["shots"]] == [
        [384.0, 216.0],
        [41.700000000000045, 301.575],
        [41.700000000000045, 301.575],
    ]
    for (actor, parent, child), shot in zip(actors, readback["shots"], strict=True):
        first = shot["keys"][0]
        assert actor.initial == (tuple(first[1:4]), tuple(first[4:7]))
        assert child.target == actor.component and parent.target == actor
        assert child.parent == parent and child.tracks[0].path == "CurrentFocalLength"
    with pytest.raises(ValueError, match="new asset"):
        editor.create(data, pin, "Forge", "Original", disposable_lab=True)
    assert len(u.assets) == 1 and len(u.actors) == 3


@pytest.mark.parametrize(
    "fault", ["map", "busy", "dirty", "content", "vintage", "existed", "camera", "directory"]
)
def test_fail_before_first_write(example, fault):
    data, _, plan = example
    u = recorder.Recorder()
    if fault == "map":
        u.map = "/Game/Test.Test"
    elif fault == "busy":
        u.get_game_world = object
    elif fault == "dirty":
        u.EditorLoadingAndSavingUtils.get_dirty_map_packages = lambda: [1]
    elif fault == "content":
        u.EditorLoadingAndSavingUtils.get_dirty_content_packages = lambda: [1]
    elif fault == "vintage":
        u.SystemLibrary.get_engine_version = lambda: "5.70"
    elif fault == "existed":
        u.does_asset_exist = lambda _: True
    elif fault == "camera":
        u.get_all_level_actors = lambda: [recorder.Camera()]
    else:
        u.does_directory_exist = lambda _: False
    with pytest.raises(ValueError):
        editor._write(u, plan, data)
    assert not u.actors and not u.assets


@pytest.mark.parametrize(
    "fault",
    [
        "clock",
        "late",
        "gap",
        "crop",
        "unit",
        "pitch",
        "fraction",
        "strobe",
        "fallback",
        "scale",
        "path",
        "focal",
        "gate",
        "cut",
        "binding",
        "parent",
        "lost",
        "renamed",
        "clip",
        "squeeze",
        "aperture",
        "shift",
        "extra",
        "default",
        "time",
        "quaternion",
    ],
)
def test_reject_damaged_return(example, fault):
    data, _, plan = example
    u = recorder.Recorder()
    s, actors, _, _ = editor._write(u, plan, data)
    actor, pose, lens = actors[1]
    part = pose.tracks[0].parts[0]
    focal = lens.tracks[0].parts[0].channels[0]
    channels = {c.channel_name: c for c in part.channels}
    x = channels["Location.X"].values[1]
    cut = s.tracks[0].parts[1]
    if fault == "clock":
        s.rate.denominator = 2
    elif fault == "late":
        s.end += 1
    elif fault == "gap":
        part.end -= 1
    elif fault == "crop":
        plan["shots"][1]["crop"][0] = 384.0
    elif fault == "unit":
        x.value *= 100
    elif fault == "pitch":
        channels["Rotation.Y"].values[1].value += 1
    elif fault == "fraction":
        x.time.sub_frame = 0.25
    elif fault == "strobe":
        x.mode = "CONSTANT"
    elif fault == "fallback":
        channels["Location.X"].channel_name = "Translation.X"
    elif fault == "scale":
        channels["Scale.Y"].values = [x]
    elif fault == "path":
        lens.tracks[0].path = "CurrentAperture"
    elif fault == "focal":
        focal.values.reverse()
        for j, key in enumerate(focal.values, cut.start):
            key.time.frame_number.value = j
    elif fault == "gate":
        actor.component.filmback.sensor_height += 0.0035
    elif fault == "cut":
        cut.end += 1
    elif fault == "binding":
        cut.camera = actors[0][1].index
    elif fault == "parent":
        lens.parent = actors[0][1]
    elif fault == "lost":
        s.bindings.pop()
    elif fault == "renamed":
        actor.label = "Wrong"
    elif fault == "clip":
        actor.component.custom_near_clipping_plane = 10
    elif fault == "squeeze":
        actor.component.lens_settings.squeeze_factor = 2
    elif fault == "aperture":
        actor.component.current_aperture = 1.8
    elif fault == "shift":
        actor.component.filmback.sensor_vertical_offset = 1
    elif fault == "extra":
        lens.tracks[0].parts[0].channels.append(recorder.Focal("Extra"))
    elif fault == "default":
        channels["Scale.X"].default = 2
    elif fault == "time":
        x.time.frame_number.value -= 1
    else:
        part.use_quaternion_interpolation = True
    with pytest.raises(ValueError):
        verify.check(data, editor._decode(u, s, actors, plan))


@pytest.mark.parametrize("film", ["Forge", "Iris"])
def test_all_tracks_round_trip(film):
    data = rehearse.fixture(film, 13409)
    values = rehearse.run(film, data, hashlib.sha256(data).hexdigest())
    assert json.loads(json.dumps(values, allow_nan=False)) == values
    assert {v["edit"] for v in values} == {"Original", "Revision"}
    for v in values:
        assert v["frames"] == (96 if film == "Forge" else 360)
        assert v["max_projection_px"] < 0.02
        assert v["off_axis_frames"] > 0
        assert v["keys"] == v["frames"] * 7


@pytest.mark.parametrize("mode", ["only_camera", "only_lens", "inventory"])
def test_swapped_possessable_is_not_the_requested_camera(example, mode):
    data, _, plan = example
    u = recorder.Recorder()
    s, actors, _, _ = editor._write(u, plan, data)
    if mode == "inventory":
        s.bindings[-1] = s.bindings[0]
    else:
        i = 1 if mode == "only_camera" else 2
        actors[0][i].target = actors[1][i].target
    with pytest.raises(ValueError, match="bound|binding"):
        editor._decode(u, s, actors, plan)


@pytest.mark.parametrize(
    "fault", ["weight", "cut_key", "lens_id", "missing", "cycle", "null", "swapped_type"]
)
def test_extra_channel_and_ownership_regressions(example, fault):
    data, _, plan = example
    u = recorder.Recorder()
    s, actors, _, _ = editor._write(u, plan, data)
    cut = s.tracks[0].parts[0]
    _, binding, child = actors[0]
    channels = binding.tracks[0].parts[0].channels
    if fault in ("weight", "cut_key"):
        extra = recorder.Focal("Weight")
        extra.values = [recorder.Key(u.FrameNumber(0), 0.35)]
        (channels if fault == "weight" else cut.channels).append(extra)
    elif fault == "cycle":
        binding.parent = child
    elif fault == "null":
        cut.camera = None
    elif fault == "lens_id":
        child.index = None
    elif fault == "missing":
        binding.index = cut.camera = None
    else:
        wrong = recorder.Focal(channels[-1].channel_name)
        wrong.values = channels[-1].values
        channels[-1] = wrong
    with pytest.raises(ValueError, match="unsupported|binding|wrong camera"):
        editor._decode(u, s, actors, plan)
