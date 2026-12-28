"""Exercise the edit on synthetic linear curves without a scene runtime."""

import importlib
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
delay = importlib.import_module("experiments.contact_film.delay")


@pytest.fixture
def recut(monkeypatch):
    lab = importlib.import_module("experiments.contact_film")
    iris = importlib.import_module("experiments.iris")
    spec = importlib.util.spec_from_file_location(
        "recut", Path(delay.__file__).with_name("recut.py")
    )
    module = importlib.util.module_from_spec(spec)
    with monkeypatch.context() as isolated:
        isolated.setattr(lab, "bench", None, raising=False)
        isolated.setattr(iris, "scene", None, raising=False)
        spec.loader.exec_module(module)
    return module


class Keys(list):
    def insert(self, t, value, *, options):
        assert options == {"FAST"}
        point = SimpleNamespace(
            co=SimpleNamespace(x=t, y=value),
            interpolation="BEZIER",
            handle_left_type="AUTO",
            handle_right_type="AUTO",
            handle_left=[t - 0.25, value - 0.5],
            handle_right=[t + 0.25, value + 0.5],
        )
        self.append(point)
        return point

    def remove(self, point, *, fast):
        assert fast
        super().remove(point)


class Ramp:
    """Use linear evaluation even for the exterior keys carrying handle metadata."""

    def __init__(self, slope):
        self.keyframe_points = Keys()
        for t in (0, 19, 28, 34.1, 35, 46, 48, 75):
            self.keyframe_points.insert(t, slope * (t - 35), options={"FAST"})
        self.update()

    def update(self):
        self.keyframe_points.sort(key=lambda p: p.co.x)
        self.times = np.array([p.co.x for p in self.keyframe_points])
        self.values = np.array([p.co.y for p in self.keyframe_points])

    def evaluate(self, t):
        return float(np.interp(t, self.times, self.values))


SLOPES = (0.01, -1e-6, 0.1)


@pytest.fixture
def edit(recut):
    channels = [Ramp(s) for s in SLOPES]
    samples = recut.probes(channels)
    for channel in channels:
        recut.remap(channel)
    return channels, samples


def test_remap_preserves_exterior_keys_and_samples_both_ramps(recut, edit):
    channels, samples = edit
    times = [t for t, _, _ in samples]
    dense = {k / 32 for k in range(27 * 32, 47 * 32 + 1)}
    shutters = {f + d for f in range(1, 75) for d in (-0.21, -0.105, 0, 0.105, 0.21)}
    assert times == sorted(dense | shutters)

    # Quarter, half and three-quarter points of each smoothstep, computed independently.
    for t, source in [
        (28, 28),
        (29.75, 29.4375),
        (31.5, 30.5),
        (33.25, 31.5625),
        (37, 35),
        (40.75, 39.0625),
        (42.5, 41.5),
        (44.25, 43.9375),
        (46, 46),
    ]:
        _, before, target = samples[times.index(t)]
        assert before == pytest.approx([s * (t - 35) for s in SLOPES])
        assert target == pytest.approx([s * (source - 35) for s in SLOPES])
        assert recut.levels(channels, t) == pytest.approx(target)

    for channel, slope in zip(channels, SLOPES, strict=True):
        keys = channel.keyframe_points
        assert [p.co.x for p in keys] == [
            0,
            19,
            *(k / 16 for k in range(28 * 16, 46 * 16 + 1)),
            48,
            75,
        ]
        for point in keys:
            t = point.co.x
            assert point.interpolation == ("LINEAR" if 28 <= t < 46 else "BEZIER")
            if t <= 28 or t >= 46:
                value = slope * (t - 35)
                assert point.co.y == value
                assert point.handle_left_type == point.handle_right_type == "FREE"
                assert point.handle_left == [t - 0.25, value - 0.5]
                assert point.handle_right == [t + 0.25, value + 0.5]

    report = recut.validate(channels, samples)
    assert report["tested"] == len(times)
    # The centres at both guards are unchanged. Their inner shoulders still move.
    assert report["changed"] == list(range(28, 47))
    assert all(
        0 < error < abs(slope) * 0.001
        for error, slope in zip(report["maximum"], SLOPES, strict=True)
    )


def test_interior_peak_survives_removing_its_source_keys(recut):
    channel = Ramp(0)
    peak = next(p for p in channel.keyframe_points if p.co.x == 35)
    peak.co.y = 1
    channel.update()
    recut.remap(channel)
    # The old adjacent keys at 34.1 and 46 give the peak two unequal slopes.
    assert [channel.evaluate(t) for t in (36, 36.5, 37, 38)] == pytest.approx(
        [0, 4 / 9, 1, 10 / 11]
    )


@pytest.mark.parametrize("guard", [28, 46])
def test_missing_guard_stops_before_mutating(recut, guard):
    channel = Ramp(1)
    keys = channel.keyframe_points
    keys[:] = [p for p in keys if p.co.x != guard]
    before = repr(keys)
    with pytest.raises(ValueError, match="guard"):
        recut.remap(channel)
    assert repr(keys) == before


@pytest.mark.parametrize(
    "lane, t, error, reason",
    [
        (0, 37, 0.0006, "changed motion"),
        (1, 37, 2e-7, "changed motion"),
        (2, 37, 0.006, "changed motion"),
        (1, 36.105, float("nan"), "nonfinite"),
        (0, 27.79, 1e-12, "external"),
        (2, 46.21, 1e-12, "external"),
    ],
)
def test_each_actuator_has_a_strict_limit_and_exact_exterior(recut, edit, lane, t, error, reason):
    channels, samples = edit
    evaluate = channels[lane].evaluate
    channels[lane].evaluate = lambda x: evaluate(x) + error if x == t else evaluate(x)
    with pytest.raises(ValueError, match=reason):
        recut.validate(channels, samples)


@pytest.mark.parametrize("lane", [0, 1, 2])
def test_leaving_one_actuator_on_the_original_clock_fails(recut, edit, lane):
    channels, samples = edit
    channels[lane] = Ramp(SLOPES[lane])
    with pytest.raises(ValueError, match="changed motion"):
        recut.validate(channels, samples)


def test_intervention_requires_actual_shutter_changes(recut, edit):
    channels, samples = edit
    # Differences at 37 +/- 7/32 are outside the exposure and cannot fill the gap.
    incomplete = [row for row in samples if abs(row[0] - 37) > 0.210001]
    with pytest.raises(ValueError, match="movement interval"):
        recut.validate(channels, incomplete)


def _owner(path, axis):
    channel = SimpleNamespace(mute=False, modifiers=[])
    slot = object()

    def find(key, index):
        return channel if (key, index) == (path, axis) else None

    def channelbag(selected):
        assert selected is slot
        return SimpleNamespace(fcurves=SimpleNamespace(find=find))

    strip = SimpleNamespace(channelbag=channelbag)
    action = SimpleNamespace(layers=[SimpleNamespace(strips=[strip])])
    data = SimpleNamespace(action=action, action_slot=slot, drivers=[])
    return SimpleNamespace(animation_data=data), channel


def test_only_z_rotation_z_travel_and_socket_strength_are_selected(recut, monkeypatch):
    wheel, rotation = _owner("rotation_euler", 2)
    rod, travel = _owner("location", 2)
    glass, light = _owner("synthetic.default_value", 0)
    socket = SimpleNamespace(path_from_id=lambda name: "synthetic." + name)
    glass.nodes = {"Principled BSDF": SimpleNamespace(inputs={"Emission Strength": socket})}
    materials = {"Excited lacquer": SimpleNamespace(node_tree=glass)}
    scene = SimpleNamespace(
        objects={"Contact | commutator": wheel, "Pushrod | vertical travel": rod}
    )
    with monkeypatch.context() as isolated:
        isolated.setitem(
            sys.modules, "bpy", SimpleNamespace(data=SimpleNamespace(materials=materials))
        )
        result = recut.curves(scene)
    assert all(a is b for a, b in zip(result, (rotation, travel, light), strict=True))


@pytest.mark.parametrize("fault", ["axis", "path", "mute", "modifier", "driver", "layer", "strip"])
def test_reject_wrong_or_ambiguous_actuator(recut, fault):
    owner, channel = _owner("location", 2)
    data = owner.animation_data
    layers = data.action.layers
    if fault == "mute":
        channel.mute = True
    elif fault == "modifier":
        channel.modifiers.append(object())
    elif fault == "driver":
        data.drivers.append(object())
    elif fault == "layer":
        layers.append(layers[0])
    elif fault == "strip":
        layers[0].strips.append(object())
    with pytest.raises(ValueError, match="animation structure|actuator key"):
        recut.lane(owner, "scale" if fault == "path" else "location", 1 if fault == "axis" else 2)


@pytest.mark.parametrize(
    "fault",
    ["first", "middle", "repeat", "centres", "absent_lane", "absent_ref", "before", "after"],
)
def test_reject_incomplete_or_nonfinite_probes(recut, edit, fault):
    channels, samples = edit
    if fault == "first":
        samples.pop(0)
    elif fault == "middle":
        samples.pop(len(samples) // 2)
    elif fault == "repeat":
        samples[1] = samples[2]
    elif fault == "centres":
        samples = [row for row in samples if row[0] == int(row[0])]
    elif fault == "absent_lane":
        channels.pop()
    elif fault == "absent_ref":
        samples[0][1].pop()
    else:
        samples[len(samples) // 2][1 if fault == "before" else 2][0] = float("nan")
    with pytest.raises(ValueError, match="movement interval|actuators|nonfinite"):
        recut.validate(channels, samples)
