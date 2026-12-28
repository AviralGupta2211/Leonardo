"""The gear reveal: paths, designs, store, sound, judge and the saved Blender project."""

import itertools
import json
import shutil
import struct
import subprocess
import sys
import wave
import zlib
from math import atan2, degrees, hypot, pi
from pathlib import Path

import pytest

from experiments.gear_reveal import motion, outlines
from experiments.gear_reveal.keys import changed
from experiments.gear_reveal.render import frames
from experiments.gear_reveal.stage import load
from experiments.gear_reveal.store import Mismatch, Store, sha256

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "experiments" / "gear_reveal"
SHOTS = ("shot.json", "second.json")


@pytest.fixture(params=SHOTS)
def shot(request):
    return load(HOME / request.param)


def test_camera_moves_without_a_jolt(shot):
    track = motion.camera(shot)
    last = shot["frames"]
    for name in ("eye", "aim", "focus"):
        for axis in range(3):
            x = [track.at(1 + i / 8)[name][axis] for i in range((last - 1) * 8 + 1)]
            speed = [(b - a) * 8 for a, b in itertools.pairwise(x)]
            turn = [abs(b - a) * 8 for a, b in itertools.pairwise(speed)]
            assert max(turn) < 0.045, name
    eyes = [track.at(f)["eye"] for f in range(1, last + 1)]
    assert min(hypot(*(q - p for p, q in zip(a, b))) for a, b in itertools.pairwise(eyes)) > 0.004


def test_longer_wide_leaves_the_macro_alone(shot):
    held = json.loads(json.dumps(shot))
    held["camera"]["wide_hold"] = 3
    a, b = motion.camera(shot), motion.camera(held)
    leave, join = shot["camera"]["wide"][-1]["frame"], shot["camera"]["macro"][0]["frame"]
    for t in (1, leave / 2, leave, join, join + 7.25, shot["frames"]):
        assert a.at(t) == b.at(t)
    assert a.at(leave + 3)["eye"] != b.at(leave + 3)["eye"]
    drift = shot["camera"]["wide"]
    step = [(q - p) / (leave - 1) for p, q in zip(drift[0]["eye"], drift[1]["eye"])]
    assert b.at(leave + 3)["eye"] == pytest.approx(
        [p + 3 * s for p, s in zip(drift[1]["eye"], step)]
    )


def test_focus_follows_the_contact_and_nothing_else_moves(shot):
    plain = json.loads(json.dumps(shot))
    del plain["camera"]["pull"]
    later = json.loads(json.dumps(shot))
    later["arm"]["contact_frame"] += 2
    hit = shot["arm"]["contact_frame"]
    start, _, _, back = (hit + f for f in shot["camera"]["pull"]["around_contact"])
    still, pulled, moved = (motion.camera(s) for s in (plain, shot, later))
    for t in (1, start):
        assert pulled.at(t) == still.at(t)
    for t in (back, shot["frames"]):
        assert pulled.at(t) == still.at(t) | {
            "fstop": pytest.approx(shot["camera"]["pull"]["settle"])
        }
    at, was = pulled.at(hit), still.at(hit)
    assert (at["eye"], at["aim"]) == (was["eye"], was["aim"])
    assert at["fstop"] == shot["camera"]["pull"]["fstop"] > was["fstop"]
    far = [hypot(*(a - b for a, b in zip(s["focus"], s["eye"]))) for s in (was, at)]
    assert far[1] > far[0] + 0.1
    assert moved.at(hit + 2)["fstop"] == at["fstop"] and moved.at(start + 1) == still.at(start + 1)


def test_ball_meets_the_stop_on_the_contact_frame(shot):
    arm = shot["arm"]
    reach = arm["stop_radius"] + arm["ball_radius"]

    def gap(t):
        x, y = motion.tip(arm, motion.arm_angle(shot, t))
        return hypot(x - arm["stop"][0], y - arm["stop"][1]) - reach

    contact = arm["contact_frame"]
    assert gap(contact) == pytest.approx(0, abs=1e-12)
    assert gap(contact - 0.25) > 1e-4
    assert min(gap(1 + i / 16) for i in range(shot["frames"] * 16)) > -1e-9
    # The stop is hard. The arm arrives with speed left and does not coast in.
    assert gap(contact - 1) > 0.01


def test_arm_passes_the_lens_on_time_wherever_the_contact_goes(shot):
    arm = shot["arm"]
    cross, hit = arm["pass"], arm["contact_frame"]
    for contact in range(hit - 8, hit + 12, 2):
        moved = json.loads(json.dumps(shot))
        moved["arm"]["contact_frame"] = contact
        for t in (1, 20, cross["frame"] - 4.5, cross["frame"]):
            assert motion.arm_angle(moved, t) == motion.arm_angle(shot, t)
        # One swing to the pin, without a turn on the way.
        count = 8 * (contact - arm["turn_frame"])
        way = [motion.arm_angle(moved, contact - i / 8) for i in range(count)]
        assert all(near <= far for near, far in itertools.pairwise(way))
    at = [degrees(motion.arm_angle(shot, cross["frame"] + s)) for s in (-0.01, 0, 0.01)]
    assert at[1] == pytest.approx(cross["angle"])
    assert (at[0] - at[2]) / 0.02 == pytest.approx(cross["speed"], rel=1e-3)
    late = json.loads(json.dumps(shot))
    late["arm"]["pass"]["speed"] = 1.0
    with pytest.raises(ValueError, match="in this order"):
        motion.arm_angle(late, cross["frame"])


def test_workshop_light_goes_down_once(shot):
    level = [motion.room_level(shot, f) for f in range(shot["frames"] + 1)]
    assert level[0] == 1 and level[-1] == pytest.approx(shot["light"]["room"]["dim"])
    assert all(a >= b for a, b in itertools.pairwise(level))
    assert shot["light"]["room"]["fade"][1] < shot["swap_frame"]


@pytest.mark.parametrize("name", ["shot", "second", "revision", "second-revision"])
def test_openings_stay_inside_the_web(name):
    shot = load(HOME / (name + ".json"))
    designs = [*shot["web"].values(), *shot.get("web_after", {}).values()]
    for design in designs:
        loops = outlines.ports(design, 0.2, 0.6)
        assert len(loops) == design["count"]
        middles = []
        for loop in loops:
            area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(loop, loop[1:] + loop[:1])) / 2
            assert area > 0
            assert all(0.199 < hypot(*p) < 0.601 for p in loop)
            x, y = (sum(p[i] for p in loop) / len(loop) for i in (0, 1))
            middles.append((area, hypot(x, y), atan2(y, x)))
        step = 2 * pi / design["count"]
        for one, two in itertools.pairwise(middles):
            assert one[:2] == pytest.approx(two[:2])
            assert (two[2] - one[2]) % (2 * pi) == pytest.approx(step)


def test_revision_changes_only_what_it_names():
    before, after = load(HOME / "shot.json"), load(HOME / "revision.json")
    assert {k for k in after if after[k] != before.get(k)} == {"camera", "scope", "web_after"}
    assert after["camera"] | {"wide_hold": 0} == before["camera"] | {"wide_hold": 0}
    assert load(HOME / "shot.json", {"arm.contact_frame": 82})["arm"]["contact_frame"] == 82
    strip = load(HOME / "shot.json", {"light.strip.1.power": 90})["light"]["strip"]
    assert [k["power"] for k in strip] == [80, 90, 48]


def test_small_note_only_takes_the_pins_off_the_bench():
    before, after = load(HOME / "shot.json"), load(HOME / "small-note.json")
    assert {k for k in after if after[k] != before.get(k)} == {"bench", "scope"}
    assert [part for part in before["bench"] if part["kind"] != "pins"] == after["bench"]


def test_store_refuses_pictures_that_are_not_its_own(tmp_path):
    store = Store(tmp_path / "store")

    def picture(text):
        path = tmp_path / "new.png"
        path.write_bytes(text)
        return path

    store.put("a" * 64, 7, picture(b"seven"), 1.0)
    store.put("b" * 64, 8, picture(b"eight"), 1.0)
    assert store.get("a" * 64, 7)["frame"] == 7
    assert store.get("c" * 64, 9) is None

    good = store.picture("a" * 64).read_bytes()
    store.picture("a" * 64).write_bytes(b"stale")
    with pytest.raises(Mismatch, match="changed after"):
        store.get("a" * 64, 7)
    store.picture("a" * 64).write_bytes(good)
    assert store.get("a" * 64, 7)

    # A whole entry copied over another one keeps its own name inside.
    store.picture("a" * 64).write_bytes(store.picture("b" * 64).read_bytes())
    store.note("a" * 64).write_bytes(store.note("b" * 64).read_bytes())
    with pytest.raises(Mismatch, match="another picture"):
        store.get("a" * 64, 7)
    store.drop("a" * 64)
    assert store.get("a" * 64, 7) is None
    assert store.get("b" * 64, 8)


def test_store_refuses_a_changed_picture_track(tmp_path):
    store = Store(tmp_path)
    path, coded = store.track("x")
    assert not coded
    path.write_bytes(b"film")
    assert store.track("x") == (path, False)
    store.keep_track("x")
    assert store.track("x") == (path, True)
    path.write_bytes(b"another film")
    with pytest.raises(Mismatch, match="picture track"):
        store.track("x")


def test_references_are_filed_under_all_that_shapes_them(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    from experiments.gear_reveal import changes, reference

    take, made = tmp_path / "take.blend", []
    take.write_text("project")

    def render(take, crop, out, samples, seed):
        made.append((take.read_text(), crop[1:], samples, seed))
        out.write_text(repr(made[-1]))

    monkeypatch.setattr(reference, "render", render)
    monkeypatch.setattr(reference, "_blender", lambda: ["4.5"])
    monkeypatch.setattr(changes, "picture", lambda path: path.read_text())
    folder = tmp_path / "references"
    # One label for all of them, as a careless second run would have it.
    asked = [(("teeth", 12, 300, 420), 32), (("teeth", 96, 300, 420), 512)]
    asked += [(("teeth", 96, 300, 420), 32), (("teeth", 96, 301, 420), 512)]
    for crop, samples in asked:
        pair = reference.pair(take, "frame", crop, folder, samples)
        assert pair == [repr(("project", crop[1:], samples, seed)) for seed in (1001, 2002)]
    assert len(made) == len(set(made)) == 8
    reference.pair(take, "frame", ("other label", 96, 300, 420), folder, 512)
    # A note that does not touch this frame gives another project and the same name.
    take.write_text("another project")
    assert "another" not in reference.pair(take, "frame", *asked[1][:1], folder, 512)[0]
    assert len(made) == 8
    assert "another" in reference.pair(take, "another frame", *asked[1][:1], folder, 512)[0]
    pictures = sorted(folder.glob("*.png"))
    pictures[0].write_text(pictures[1].read_text())
    with pytest.raises(Mismatch):
        for name in ("frame", "another frame"):
            for crop, samples in asked:
                reference.pair(take, name, crop, folder, samples)


def test_error_and_flicker_leave_the_noise_of_the_reference_out():
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import reference

    assert reference.spots("teeth:92-93:300:420") == [
        ("teeth", 92, 300, 420),
        ("teeth", 93, 300, 420),
    ]
    rng = np.random.default_rng(1)
    truth = [rng.uniform(0, 255, (270, 480, 3)) for _ in range(2)]
    noisy = [[t + rng.normal(0, 6, t.shape) for _ in range(2)] for t in truth]
    rough = [rng.normal(0, 3, truth[0].shape) for _ in range(2)]
    crop = ("teeth", 93, 300, 420)
    # The same fault on both frames is an error, but it does not flicker.
    for faults, flickers in ((rough, 3 * 2**0.5), (rough[:1] * 2, 0)):
        before, now = ([t + f, *n] for t, f, n in zip(truth, faults, noisy))
        row = reference.compare(crop, *now, 512)
        assert row["delivered_error"] == pytest.approx(3, abs=0.1)
        assert row["reference_noise"] == pytest.approx(6 / 2**0.5, abs=0.1)
        move = reference.flicker(crop, before, now)
        assert move["frames"] == [92, 93]
        assert move["flicker"] == pytest.approx(flickers, abs=0.5)
        assert move["real_change"] == pytest.approx(255 / 6**0.5, rel=0.02)


def test_frame_lists_and_changed_parts():
    assert frames("3,7-9") == [3, 7, 8, 9]
    a = [{"frame": 1, "key": "x", "parts": {"wheel": "1", "arm": "1"}}]
    b = [{"frame": 1, "key": "y", "parts": {"wheel": "2", "arm": "1"}}]
    assert changed(a, a) == [{"frame": 1, "parts": []}]
    assert changed(a, b) == [{"frame": 1, "parts": ["wheel"]}]
    with pytest.raises(ValueError, match="disagree"):
        changed(a, [b[0] | {"key": "x"}])


def test_small_changes_of_the_light_are_found():
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import paths

    shown = np.linspace(-12, 8, 100), np.linspace(0, 255, 100)
    before = np.random.default_rng(1).exponential(0.2, (3, 270, 481)).astype("f4")
    assert not paths.changed(before, before, shown).any()
    glint, haze = before.copy(), before.copy()
    glint[1, 100:103, 200:204] *= 3  # Small and strong, in one color.
    haze[:, 150:, :200] *= 1.08  # Wide and faint.
    found = paths.changed(before, glint, shown)
    assert found[99:104, 199:205].all() and found.sum() < 2000
    found = paths.changed(before, haze, shown)
    assert found[160:, :190].all() and not found[:130].any() and not found[:, 220:].any()
    for after in (glint, haze):
        there, back = (paths.changed(*pair, shown) for pair in ((before, after), (after, before)))
        assert np.array_equal(there, back)
    # With too little left to keep, every pixel gets fresh samples.
    glare = before.copy()
    glare[:, :, :420] += 1
    assert paths.changed(before, glare, shown).all()


def test_errors_of_old_light_and_their_flicker_are_counted(tmp_path):
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal.changes import save
    from experiments.gear_reveal.speed import likeness

    slow, fast = tmp_path / "slow", tmp_path / "fast"
    for folder in (slow, fast / "masks"):
        folder.mkdir(parents=True)
    whole, mask = np.full((40, 64, 3), 100.0), np.zeros((40, 64, 3))
    mask[20:] = 255  # The lower half has fresh samples.
    for frame, step in ((7, 0), (8, 12)):
        made = whole.copy()
        made[10, 10:13, 1] += step
        made[30, 30] += 3
        for path, x in ((slow, whole), (fast, made), (fast / "masks", mask)):
            save(path / f"{frame:04d}.png", x)
    first, second = likeness(slow, fast, [7, 8])
    assert first["kept"]["largest"] == 0 and first["rendered_again"]["over_1"] == 1
    assert second["kept"]["over_8"] == 3 and second["kept"]["pixels"] == 20 * 64
    assert "flicker" not in first and second["flicker"]["over_8"] == 3


def test_stencils_let_every_needed_ray_through():
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import paths

    needed = np.zeros((270, 481), bool)
    needed[95:106, 195:206] = True
    needed[::17, 330:] = True
    for blur in ((0, 0, 0), (0.0, 0.03, -0.012)):
        closed = np.zeros((135, 241), bool)
        for row, first, last in paths.bars(~paths.openings(needed, blur)):
            assert not closed[row, first:last].any()
            closed[row, first:last] = True
        assert closed.any()
        closed = closed.repeat(paths.CELL, 0).repeat(paths.CELL, 1)[:270, :481]
        away = np.argwhere(closed)
        for y, x in np.argwhere(needed)[::29]:
            radius = abs(blur[1] * (y + 0.5) / 270 + blur[2]) * 481 + 1
            assert np.abs(away - (y, x)).max(1).min() > radius


def test_sound_edits_stay_in_their_own_stem():
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import sound
    from experiments.gear_reveal.stage import plan_for

    shot = load(HOME / "shot.json")
    plan = plan_for(shot)
    late = load(HOME / "shot.json", {"arm.contact_frame": 82})
    a, b = sound.stems(shot, plan), sound.stems(late, plan)
    assert {len(x) for x in a.values()} == {shot["frames"] * 2000}
    assert np.array_equal(a["machine"], b["machine"]) and np.array_equal(a["teeth"], b["teeth"])
    start = [int(np.flatnonzero(np.abs(x["click"]).sum(1) > 1e-6)[0]) for x in (a, b)]
    assert start == [77 * 2000, 81 * 2000]
    pair = [x["click"][s : s + 9000] for x, s in zip((a, b), start)]
    assert np.abs(pair[0] - pair[1]).max() < 1e-9
    first = int(np.flatnonzero(np.abs(a["arm"] - b["arm"]).sum(1))[0])
    assert first >= (shot["arm"]["pass"]["frame"] - 1) * 2000 - 1000
    assert 0.4 < np.abs(sound.mix(a, shot)).max() < 0.9


def test_finish_is_repeatable_and_keeps_the_tone():
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import film

    look = load(HOME / "shot.json")["finish"]
    flat = np.full((180, 320, 3), 20000, "<u2")
    one, two = film.finish(flat, 5, look), film.finish(flat, 5, look)
    assert np.array_equal(one, two)
    assert not np.array_equal(one, film.finish(flat, 6, look))
    assert abs(one.mean() - 20000) < 20
    assert 0.3 < one.std() / 257 < 2.5


def test_judge_hears_a_shifted_knock_and_a_moved_part():
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import judge

    rng = np.random.default_rng(1)
    x = rng.standard_normal((96000, 2)) * 0.002
    x[48000:52000] += rng.standard_normal((4000, 2)) * 0.2 * np.exp(-np.arange(4000) / 800)[:, None]
    assert judge.onset(x, 1.0) == pytest.approx(1.0, abs=0.001)
    assert abs(judge.onset(np.roll(x, 480, 0), 1.0) - 1.01) < 0.001
    a = rng.standard_normal(12000)
    assert judge.lag(np.roll(a, 7), a) == 7

    before = [{"frame": f, "parts": {"output": "1", "Arm | Beam": "1"}} for f in (55, 56)]
    after = [before[0], {"frame": 56, "parts": {"output": "2", "Arm | Beam": "2"}}]
    assert judge.outside(before, after, {"output": [56, 108], "Arm *": [56, 56]}) == []
    assert judge.outside(before, after, {"output": [56, 108]}) == ["Arm | Beam on frame 56"]
    assert judge.outside(before, after, {}) == ["Arm | Beam on frame 56", "output on frame 56"]

    calm = np.full((270, 480, 3), 90, "u1")
    spot = calm.copy()
    spot[96:136, 200:240] += 60
    assert judge.blocks(calm, calm) == 0
    assert judge.blocks(calm, spot) > judge.WRONG


def test_judge_finds_lost_lights_and_shadows(monkeypatch):
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import judge

    shot = {"frames": 3, "size": [100, 100]}
    film = np.full((3, 100, 100, 3), 90, "u1")
    monkeypatch.setattr(judge, "pictures", lambda path, size: film[int(path.stem) - 1][None])
    assert all(judge.tones(Path("frames"), shot)[0].values())
    film[1, :1, :30] = (255, 200, 90)
    film[2, :12] = 0
    tests, facts = judge.tones(Path("frames"), shot)
    assert not any(tests.values())
    assert facts["most_blown_out"] == {"frame": 2, "share": 0.003}
    assert facts["most_black"] == {"frame": 3, "share": 0.12}


@pytest.mark.parametrize("count", [28, 108])
def test_sound_ends_with_the_last_picture(count, tmp_path):
    np = pytest.importorskip("numpy")
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg codes the film")
    from experiments.gear_reveal import faults, film, judge

    shot = {"size": [64, 36], "fps": 24, "frames": count}
    shot["finish"] = {"grain": 1.0, "seed": 1, "crf": 30}
    (tmp_path / "frames").mkdir()
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x36:rate=24"]
    command += ["-frames:v", str(count), "-pix_fmt", "rgb48be", tmp_path / "frames" / "%04d.png"]
    subprocess.run(command, check=True)
    noise = np.random.default_rng(1).standard_normal((count * 2000, 2)) * 3000
    with wave.open(str(tmp_path / "mix.wav"), "wb") as f:
        f.setparams((2, 2, 48000, 0, "NONE", ""))
        f.writeframes(noise.astype("<i2").tobytes())
    made = tmp_path / "film.mp4"
    film.picture_track(tmp_path / "frames", shot, tmp_path / "track.mp4")
    film.join(tmp_path / "track.mp4", tmp_path / "mix.wav", made)
    assert all(judge.container(made, shot)[0].values())
    heard, gaps, start = judge.played(made)
    assert (len(heard), any(gaps), start) == (count * 2000, False, 0)

    faults.shorten(made, 32)
    refused = [name for name, ok in judge.container(made, shot)[0].items() if not ok]
    assert refused == ["sound ends with the picture"]
    assert len(judge.played(made)[0]) == count * 2000 - 32


def test_take_names_the_commit_of_its_code(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    if not shutil.which("git"):
        pytest.skip("Git knows the commit")
    from experiments.gear_reveal import take

    def git(*args):
        who = ["-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false"]
        command = ["git", "-C", str(tmp_path), *who, *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    monkeypatch.setattr(take, "HERE", tmp_path)
    assert take.commit() is None
    git("init", "-q")
    (tmp_path / "take.py").write_text("1")
    git("add", ".")
    git("commit", "-qm", "one")
    assert take.commit() == git("rev-parse", "HEAD")
    (tmp_path / "take.py").write_text("2")
    assert take.commit() is None


def test_takes_agree_by_pixels_and_not_by_the_time_in_the_files(tmp_path):
    pytest.importorskip("numpy")
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg reads the pictures")
    from experiments.gear_reveal import proof

    one, two = tmp_path / "one", tmp_path / "two"
    (one / "frames").mkdir(parents=True)
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x36:rate=1"]
    subprocess.run([*command, "-frames:v", "3", one / "frames" / "%04d.png"], check=True)
    (one / "shot.json").write_text(json.dumps({"fps": 24, "frames": 3}))
    (one / "sound").mkdir()
    for name in ("sound/mix.wav", "film.mp4"):
        (one / name).write_text(name)
    shutil.copytree(one, two)
    later, note = two / "frames" / "0002.png", b"tEXtDate\0tomorrow"
    data = later.read_bytes()
    chunk = struct.pack(">I", len(note) - 4) + note + struct.pack(">I", zlib.crc32(note))
    later.write_bytes(data[:33] + chunk + data[33:])  # Right after the size of the picture.
    assert sha256(later) != sha256(one / "frames" / "0002.png")
    assert proof.same(one, two) == {"pictures": True, "sound": True, "film": True}
    shutil.copyfile(two / "frames" / "0003.png", later)
    assert proof.same(one, two) == {"pictures": False, "sound": True, "film": True}


def test_a_repair_counts_only_with_all_pictures_and_the_same_sound(tmp_path):
    pytest.importorskip("numpy")
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg reads the pictures")
    from experiments.gear_reveal import proof

    good = tmp_path / "good"
    for name in ("frames", "sound"):
        (good / name).mkdir(parents=True)
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x36:rate=1"]
    subprocess.run([*command, "-frames:v", "3", good / "frames" / "%04d.png"], check=True)
    (good / "shot.json").write_text(json.dumps({"fps": 24, "frames": 3}))
    (good / "film.mp4").write_text("film")
    with wave.open(str(good / "sound" / "mix.wav"), "wb") as f:
        f.setparams((2, 2, 48000, 0, "NONE", ""))
        f.writeframes(bytes(4 * 6000))

    def outcome(change):
        other = tmp_path / change.__name__
        shutil.copytree(good, other)
        change(other)
        again = proof.same(other, good)
        wrong = [name for name, ok in again.items() if not ok]
        return wrong, proof.repaired({"refused_by": "store", "repair": again})

    def nothing(take):
        pass

    def one_sample(take):
        mix = bytearray((take / "sound" / "mix.wav").read_bytes())
        mix[-1] ^= 1
        (take / "sound" / "mix.wav").write_bytes(mix)

    def no_last_picture(take):
        (take / "frames" / "0003.png").unlink()

    def one_picture_more(take):
        shutil.copyfile(take / "frames" / "0003.png", take / "frames" / "0004.png")

    assert outcome(nothing) == ([], True)
    assert outcome(one_sample) == (["sound"], False)
    assert outcome(no_last_picture) == (["pictures"], False)
    assert outcome(one_picture_more) == (["pictures"], False)
    # Two takes that lost the same picture agree with each other. Neither is whole.
    no_last_picture(good)
    assert not proof.same(good, tmp_path / "no_last_picture")["pictures"]
    assert not proof.repaired(
        {"refused_by": None, "repair": proof.same(tmp_path / "nothing", tmp_path / "nothing")}
    )


def test_judge_sees_a_change_in_the_approved_take(tmp_path):
    pytest.importorskip("numpy")
    from experiments.gear_reveal import judge

    names = {
        "film_sha256": "film.mp4",
        "sound_sha256": "sound/mix.wav",
        "project_sha256": "take.blend",
        "shot_sha256": "shot.json",
    }
    for folder in ("frames", "sound"):
        (tmp_path / folder).mkdir()
    for name in ("frames/0001.png", *names.values()):
        (tmp_path / name).write_text(name)
    record = {key: sha256(tmp_path / name) for key, name in names.items()}
    record["frames"] = [{"frame": 1, "sha256": sha256(tmp_path / "frames" / "0001.png")}]
    (tmp_path / "take.json").write_text(json.dumps(record))
    assert judge.locked(tmp_path)
    (tmp_path / "frames" / "0001.png").write_text("touched up")
    assert not judge.locked(tmp_path)


def _step(module, *args):
    return subprocess.run(
        [sys.executable, "-m", "experiments.gear_reveal." + module, *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    """Projects for the approved take, the revision and two broken ones."""
    pytest.importorskip("bpy")
    folder = tmp_path_factory.mktemp("takes")
    base = HOME / "revision.json"
    edits = {
        "approved": {"base": str(HOME / "shot.json"), "set": {}},
        "revision": {"base": str(base), "set": {}},
        "early": {"base": str(base), "set": {"swap_frame": 51}},
        "late": {"base": str(base), "set": {"swap_frame": 60}},
    }
    for name, shot in edits.items():
        (folder / f"{name}.json").write_text(json.dumps(shot))
        done = _step("stage", folder / f"{name}.json", folder / f"{name}.blend")
        assert done.returncode == 0, done.stderr
        (folder / f"{name}-plan.json").write_text(json.dumps(load(folder / f"{name}.json")))
    return folder


def _audit(folder, name):
    done = _step("audit", folder / f"{name}.blend", folder / f"{name}-audit.json")
    return done.returncode, json.loads((folder / f"{name}-audit.json").read_text())


def test_saved_projects_pass_the_audit(saved):
    code, report = _audit(saved, "approved")
    assert code == 0 and report["web_change_frames"] == []
    code, report = _audit(saved, "revision")
    assert code == 0 and report["web_change_frames"] == [56]
    assert report["contact"]["frame"] == 78
    assert report["webs"]["output | before"]["openings"] == 7
    assert report["webs"]["output | after"]["openings"] == 9
    assert report["steady_rotation_error_rad"] < 2e-5


@pytest.mark.parametrize("name", ["early", "late"])
def test_audit_refuses_a_change_in_plain_sight(saved, name):
    code, report = _audit(saved, name)
    assert code == 1 and "the swap is not covered" in report["failures"]


def test_audit_wants_the_planned_web_on_screen(saved):
    """The approved project claims to be the revision."""
    from experiments.gear_reveal import faults

    good = json.loads((saved / "revision-plan.json").read_text())
    (saved / "claims.json").write_text(json.dumps(good))
    faults._blender("unchanged", saved / "approved.blend", saved / "claims.blend", 62)
    code, report = _audit(saved, "claims")
    assert code == 1 and "the web does not change on the planned frame" in report["failures"]
    assert "frame 108 does not show the planned web of output" in report["failures"]


def test_take_does_not_go_on_with_another_project(saved, tmp_path):
    from experiments.gear_reveal import take

    plan = load(saved / "revision.json")
    (tmp_path / "shot.json").write_text(json.dumps(plan))
    (tmp_path / "take.blend").write_bytes((saved / "approved.blend").read_bytes())
    with pytest.raises(ValueError, match="another plan"):
        take.make(saved / "revision.json", tmp_path, tmp_path / "store")
    assert not list((tmp_path / "store").glob("*.png"))


def test_keys_find_the_frames_that_change(saved):
    rows = []
    for name in ("approved", "revision"):
        assert _step("keys", saved / f"{name}.blend", saved / f"{name}-keys.json").returncode == 0
        rows.append(json.loads((saved / f"{name}-keys.json").read_text()))
    found = {r["frame"]: r["parts"] for r in changed(*rows)}
    assert [f for f, parts in found.items() if not parts] == [*range(1, 26), 55]
    assert {tuple(found[f]) for f in range(26, 55)} == {("Camera",)}
    assert {tuple(found[f]) for f in range(56, 109)} == {("output",)}


def test_a_card_counts_only_on_its_frames_and_for_its_parts(saved, tmp_path):
    plan = json.loads((saved / "approved-plan.json").read_text())
    boxes = plan["light"]["boxes"]
    cards = {b["name"]: b for b in boxes if "only" in b}
    plan["light"]["boxes"] = [b for b in boxes if "only" not in b]
    (tmp_path / "plain.json").write_text(json.dumps(plan))
    assert _step("stage", tmp_path / "plain.json", tmp_path / "plain.blend").returncode == 0
    rows = []
    for take in (tmp_path / "plain.blend", saved / "approved.blend"):
        out = tmp_path / f"{take.stem}-keys.json"
        assert _step("keys", take, out).returncode == 0
        rows.append(json.loads(out.read_text()))
    found = {r["frame"]: r["parts"] for r in changed(*rows)}
    for frame, parts in found.items():
        lit = [n for n, b in cards.items() if b["frames"][0] <= frame <= b["frames"][1]]
        assert parts == lit, frame
    script = """
import json, sys, bpy
bpy.ops.wm.open_mainfile(filepath=sys.argv[1])
groups = {o.name: o.light_linking.receiver_collection for o in bpy.context.scene.objects}
print("LIT", json.dumps({n: [o.name for o in g.objects] for n, g in groups.items() if g}))
"""
    asked = [sys.executable, "-c", script, str(saved / "approved.blend")]
    done = subprocess.run(asked, capture_output=True, text=True, check=True, cwd=ROOT)
    lit = json.loads(next(x for x in done.stdout.splitlines() if x.startswith("LIT"))[4:])
    assert lit.keys() == cards.keys()
    assert all(lit.values())
    assert all(p.startswith(cards[n]["only"]) for n, parts in lit.items() for p in parts)


def test_denoiser_gets_every_surface_and_counts_in_the_names(saved):
    script = """
import sys, bpy
bpy.ops.wm.open_mainfile(filepath=sys.argv[1])
for material in bpy.data.materials:
    guides = [n for n in material.node_tree.nodes if n.type == "OUTPUT_AOV"]
    names = [] if material.name == "Dial glass" else ["Surface color", "Surface normal"]
    assert sorted(n.aov_name for n in guides) == names
clean = bpy.context.scene.node_tree.nodes["Denoise"]
assert all(clean.inputs[name].is_linked for name in ("Image", "Albedo", "Normal"))
clean.prefilter = "NONE"
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[2])
"""
    files = [str(saved / name) for name in ("approved.blend", "blurry.blend")]
    subprocess.run([sys.executable, "-c", script, *files], check=True, cwd=ROOT)
    rows = []
    for name in ("approved", "blurry"):
        assert _step("keys", saved / f"{name}.blend", saved / f"{name}-keys.json").returncode == 0
        rows.append(json.loads((saved / f"{name}-keys.json").read_text()))
    assert {tuple(r["parts"]) for r in changed(*rows)} == {("settings",)}


def test_a_frame_never_depends_on_the_frames_before_it(saved, tmp_path):
    """Frame 44 gets more samples than frame 45, and on frame 57 the first card comes in.

    Blender alone would carry some of the old scene over.
    """
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal.changes import picture

    steps = load(HOME / "shot.json")["render"]["samples"]
    assert [count for first, count in steps if first in (41, 45)] == [96, 48]
    boxes = load(HOME / "shot.json")["light"]["boxes"]
    assert min(b["frames"][0] for b in boxes if "frames" in b) == 57
    for frame in (45, 57):
        pair = []
        for wanted in (f"{frame - 1},{frame}", str(frame)):
            out = tmp_path / wanted
            asked = (saved / "approved.blend", out, "--frames", wanted, "--scale", "10")
            done = _step("render", *asked)
            assert done.returncode == 0, done.stderr
            pair.append(picture(out / f"{frame:04d}.png"))
        assert np.array_equal(*pair), frame


def test_old_light_gives_the_picture_of_a_whole_new_frame(saved, tmp_path):
    np = pytest.importorskip("numpy")
    from experiments.gear_reveal import paths
    from experiments.gear_reveal.changes import picture

    small = ("--frames", "96", "--scale", "20", "--samples", "4")
    for name, take in (("old", "approved"), ("whole", "revision")):
        done = _step("paths", "notes", saved / f"{take}.blend", tmp_path / name, *small)
        assert done.returncode == 0, done.stderr
    done = _step(
        *("paths", "revise", saved / "revision.blend", tmp_path / "fast"),
        *("--notes", tmp_path / "old", *small),
    )
    assert done.returncode == 0, done.stderr
    new = picture(tmp_path / "fast" / "masks" / "0096.png")[..., 0] > 128
    old, whole, fast = (
        paths.light(tmp_path / name / "raw" / "color-0096.exr") for name in ("old", "whole", "fast")
    )
    assert 0.3 < new.mean() < 0.9
    # What is rendered again holds the very light of a whole frame, and the lens is closed elsewhere.
    assert (fast == whole)[:, new].all() and not (old == whole)[:, new].all()
    assert (fast[:, ~new] == 0).all(0).mean() > 0.3
    names = [tmp_path / name / "0096.png" for name in ("whole", "fast")]
    assert np.abs(np.subtract(*map(picture, names))).mean() < 0.2

    # Notes that changed, or that were made with other settings, are refused.
    held, spoiled = tmp_path / "old", tmp_path / "old" / "raw" / "normal-0096.exr"
    ask = ("revise", saved / "revision.blend", tmp_path / "again", "--notes", held, *small)
    assert "other settings" in _step("paths", *ask[:-1], "8").stderr
    shutil.copyfile(tmp_path / "whole" / "raw" / spoiled.name, spoiled)
    assert "is not the one that the notes name" in _step("paths", *ask).stderr
