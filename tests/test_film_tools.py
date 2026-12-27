"""The film review tools, checked against tiny films built from ffmpeg's own test sources."""

import importlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import zlib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "films" / "tools"
NAMES = ("compare", "contact_sheet", "cuts", "flicker", "lktools", "probe", "review", "sound")


def load_tools():
    """Import the tools from their own folder, then leave sys.path and sys.modules as they were.

    previs/finish has a cuts.py and a sound.py too. When both suites ran in one process, the one
    that came second got the modules of the first.
    """
    others = {name: sys.modules.pop(name) for name in NAMES if name in sys.modules}
    sys.path.insert(0, str(TOOLS))
    try:
        return [importlib.import_module(name) for name in NAMES]
    finally:
        sys.path.remove(str(TOOLS))
        for name in NAMES:
            sys.modules.pop(name, None)
        sys.modules.update(others)


compare, contact_sheet, cuts, flicker, lktools, probe, review, sound = load_tools()

SIZE = (160, 90)
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-color_range", "tv", "-movflags", "+faststart"]
# A quiet 440 Hz bed for 3 s with a loud 1 kHz burst from 1.25 s to 1.75 s, inside the second shot.
TONE = "0.02*sin(2*PI*440*t)+0.4*sin(2*PI*1000*t)*between(t,1.25,1.75)"


def ff(*args):
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    subprocess.run([*command, *map(str, args)], check=True)


def make_shot(path, colour, shift=0):
    """One second of a flat colour with a white box that moves every frame."""
    # Convert RGB like the kit. Tag the filtered frames too, since FFmpeg 9.1 can drop
    # output-only primaries and transfer flags when the filter graph leaves them unknown.
    graph = (
        f"[0:v][1:v]overlay=x='{6 + shift}+n*5':y='20+n*2':format=rgb,"
        "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p,"
        "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
    )
    ff("-f", "lavfi", "-i", f"color=c={colour}:s={SIZE[0]}x{SIZE[1]}:r=24:d=1,format=rgb24",
       "-f", "lavfi", "-i", "color=c=white:s=12x12:r=24:d=1,format=rgba",
       "-filter_complex", graph, "-frames:v", "24", *X264, path)


def join(folder, name="demo"):
    """What film.h does when every shot has a file: join without re-encoding, then add the sound."""
    shots = sorted(folder.glob("shot-*.mp4"))
    (folder / "list.txt").write_text("".join(f"file '{p.name}'\n" for p in shots))
    ff("-f", "concat", "-safe", "0", "-i", folder / "list.txt", "-c", "copy", folder / "silent.mp4")
    ff("-i", folder / "silent.mp4", "-i", folder / f"{name}.wav", "-map", "0:v:0", "-map", "1:a:0",
       "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
       folder / f"{name}-preview.mp4")
    (folder / "list.txt").unlink()
    (folder / "silent.mp4").unlink()


def write_timeline(folder, cuts_at=(24, 48), name="demo"):
    """timeline.json in the form Film::write_timeline gives it."""
    edges = [0, *cuts_at, 72]
    names = ["red", "green", "blue"]
    shots = [{"index": i + 1, "name": names[i], "start": a, "end": b - 1, "frames": b - a,
              "start_seconds": a / 24, "seconds": (b - a) / 24, "lens_mm": 35.0,
              "story_start": a / 24, "speed": 1.0, "note": f"the box crosses a {names[i]} field"}
             for i, (a, b) in enumerate(itertools.pairwise(edges))]
    data = {"name": name, "fps": 24.0, "width": SIZE[0], "height": SIZE[1], "frames": 72,
            "seconds": 3.0, "shots": shots, "cuts": list(cuts_at)}
    (folder / "timeline.json").write_text(json.dumps(data, indent=2))
    return folder / "timeline.json"


@pytest.fixture(scope="module")
def tools_ready():
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg tools unavailable")
    encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"])
    if b"libx264" not in encoders or b" aac " not in encoders:
        pytest.skip("FFmpeg lacks libx264 or aac")
    pytest.importorskip("PIL")


@pytest.fixture(scope="module")
def run_folder(tools_ready, tmp_path_factory):
    """The folder a film run leaves: three shot files, the joined film with sound, the timeline."""
    folder = tmp_path_factory.mktemp("demo") / "preview"
    folder.mkdir()
    for i, colour in enumerate(("red", "green", "blue")):
        make_shot(folder / f"shot-{i + 1:02d}-{colour}.mp4", colour)
    ff("-f", "lavfi", "-i", f"aevalsrc='{TONE}|{TONE}':s=48000:d=3", folder / "demo.wav")
    join(folder)
    write_timeline(folder)
    return folder


@pytest.fixture(scope="module")
def film(run_folder):
    return run_folder / "demo-preview.mp4"


@pytest.fixture(scope="module")
def timeline(run_folder):
    return lktools.load_timeline(run_folder / "timeline.json")


def centre(image, box):
    x, y, w, h = box
    return image.getpixel((x + w // 2, y + h // 2))


def name_of(rgb):
    return ("red", "green", "blue")[max(range(3), key=lambda i: rgb[i])]


def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


# ---------------------------------------------------------------------------------------------
# Pieces that need no ffmpeg
# ---------------------------------------------------------------------------------------------
def test_timeline_that_disagrees_with_itself_is_reported(tmp_path):
    path = write_timeline(tmp_path)
    assert lktools.load_timeline(path).problems == []
    data = json.loads(path.read_text())
    data["shots"][1]["start"] = 25
    data["frames"] = 80
    path.write_text(json.dumps(data))
    problems = lktools.load_timeline(path).problems
    assert any("shot 2 starts on frame 25" in p for p in problems)
    assert any("add up to 72 frames" in p for p in problems)
    path.write_text("{}")
    with pytest.raises(lktools.ToolError):
        lktools.load_timeline(path)


def test_find_output_selects_only_the_requested_mode(tmp_path):
    for mode in lktools.MODES:
        folder = tmp_path / mode
        folder.mkdir()
        write_timeline(folder)
        (folder / f"demo-{mode}.mp4").touch()
    with pytest.raises(lktools.ToolError, match="pick one with --mode"):
        lktools.find_output(tmp_path)
    for mode in lktools.MODES:
        folder = tmp_path / mode
        for source in (tmp_path, folder):
            output = lktools.find_output(source, mode)
            assert output.mode == mode and output.folder == folder
            assert output.film == folder / f"demo-{mode}.mp4"


def test_find_output_does_not_take_a_preview_from_the_final_folder(tmp_path):
    folder = tmp_path / "final"
    folder.mkdir()
    write_timeline(folder)
    (folder / "demo-preview.mp4").touch()
    assert lktools.find_output(tmp_path, "final").film is None
    assert lktools.find_output(tmp_path).film is None


@pytest.mark.parametrize(("mode", "other"), itertools.permutations(lktools.MODES, 2))
def test_find_output_rejects_wrong_movie_suffix_even_when_inferring(tmp_path, mode, other):
    folder = tmp_path / mode
    folder.mkdir()
    path = write_timeline(folder)
    (folder / f"demo-{other}.mp4").touch()
    path.write_text(json.dumps({**json.loads(path.read_text()), "mode": mode}))
    for source in (folder, tmp_path):
        assert lktools.find_output(source, mode).film is None
        assert lktools.find_output(source).film is None
    # A legacy export without a mode suffix remains usable alongside the conflicting movie.
    legacy = folder / "festival-cut.mp4"
    legacy.touch()
    assert lktools.find_output(tmp_path).film == legacy
    assert lktools.find_output(folder, mode).film is None


def test_legacy_export_in_flat_folder_respects_declared_mode(tmp_path):
    path = write_timeline(tmp_path)
    movie = tmp_path / "custom-preview.mp4"
    movie.touch()
    assert lktools.find_output(tmp_path).film == movie
    data = json.loads(path.read_text())
    path.write_text(json.dumps({**data, "mode": "final"}))
    assert lktools.find_output(tmp_path).film is None
    movie.rename(tmp_path / "custom-final.mp4")
    assert lktools.find_output(tmp_path).film == tmp_path / "custom-final.mp4"


def test_renaming_preview_to_final_cannot_change_its_timeline_mode(tmp_path, capsys):
    folder = tmp_path / "final"
    folder.mkdir()
    path = write_timeline(folder)
    data = json.loads(path.read_text())
    (folder / "demo-final.mp4").touch()
    out = tmp_path / "review"
    for mode in ("preview", "guide"):
        path.write_text(json.dumps({**data, "mode": mode}))
        for source in (tmp_path, folder):
            assert review.main([str(source), "--mode", "final", "--out", str(out)]) == 2
            error = capsys.readouterr().err
            assert f"timeline mode '{mode}'" in error and "--mode final" in error
            assert not out.exists()
            with pytest.raises(lktools.ToolError, match="timeline mode"):
                lktools.find_output(source)
    for mode in ("final", ""):
        path.write_text(json.dumps({**data, "mode": mode}))
        assert lktools.find_output(folder, "final").film == folder / "demo-final.mp4"


def test_unjoined_render_never_resurrects_a_previous_master(tmp_path, capsys):
    folder = tmp_path / "final"
    folder.mkdir()
    path = write_timeline(folder)
    data = json.loads(path.read_text())
    data.update(mode="final", delivery={"complete": False})
    path.write_text(json.dumps(data))
    old = folder / "demo-final.mp4"
    old.write_bytes(b"previous master")
    (folder / "demo.wav").touch()
    (folder / "shot-01-red.mp4").touch()
    for mode in ("final", None):
        output = lktools.find_output(tmp_path, mode)
        assert output.film is None and output.wav is None
        assert output.shots == {1: folder / "shot-01-red.mp4"}
    out = tmp_path / "review"
    assert review.main([str(tmp_path), "--mode", "final", "--out", str(out)]) == 2
    assert "no joined film" in capsys.readouterr().err
    assert not out.exists() and old.read_bytes() == b"previous master"
    for malformed in (None, {}, {"complete": "false"}, {"complete": True}):
        path.write_text(json.dumps({**data, "delivery": malformed}))
        with pytest.raises(lktools.ToolError, match="delivery record"):
            lktools.find_output(tmp_path)


def publish_generation(folder, generation, *, complete=True):
    """Publish tiny, fingerprinted stand-ins using the driver's sibling renames."""
    def put(name, text):
        staged = folder / f".{name}.part"
        raw = text.encode()
        staged.write_bytes(raw)
        staged.replace(folder / name)
        return f"{len(raw)}-{zlib.crc32(raw):08x}"

    clip = put("shot-01-red.mp4", "shot-" + generation)
    row = {"frame": 0, "render_s": 1 if generation == "A" else 2}
    metrics = put("metrics-shot-01.jsonl", json.dumps(row) + "\n")
    delivery = {"complete": complete}
    if complete:
        delivery.update(video=put("demo-final.mp4", "movie-" + generation), audio=True,
                        wav=put("demo.wav", "sound-" + generation),
                        shots=[{"video": clip, "metrics": metrics}])
    shot = {"index": 1, "start": 0, "frames": 1, "name": "red", "note": generation}
    put("timeline.json", json.dumps({"name": "demo", "mode": "final", "fps": 24,
                                    "shots": [shot], "delivery": delivery}))


def test_scored_delivery_checks_wav_and_accepts_older_records(tmp_path):
    folder = tmp_path / "final"
    folder.mkdir()
    publish_generation(folder, "A")
    wav = folder / "demo.wav"
    assert lktools.find_output(folder).wav == wav
    wav.write_bytes(b"sound-B")
    with pytest.raises(lktools.ToolError, match="demo.wav has changed"):
        lktools.find_output(folder)
    wav.unlink()
    with pytest.raises(lktools.ToolError, match=r"demo\.wav"):
        lktools.find_output(folder)
    path = folder / "timeline.json"
    data = json.loads(path.read_text())
    del data["delivery"]["wav"]  # The first delivery records only had an audio flag.
    path.write_text(json.dumps(data))
    with pytest.raises(lktools.ToolError, match=r"demo\.wav"):
        lktools.find_output(folder)
    wav.write_bytes(b"sound-A")
    assert lktools.find_output(folder).wav == wav
    data["delivery"]["audio"] = False
    path.write_text(json.dumps(data))
    assert lktools.find_output(folder).wav is None


def try_publish(folder, complete=True):
    """Try the driver's exclusive directory lock without waiting for the reader."""
    fcntl = pytest.importorskip("fcntl")
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        publish_generation(folder, "B", complete=complete)
        return True
    finally:
        os.close(fd)


@pytest.mark.parametrize("complete", [True, False], ids=["replace", "withdraw"])
def test_review_holds_publication_lock_through_report(tmp_path, monkeypatch, complete):
    folder = tmp_path / "final"
    folder.mkdir()
    publish_generation(folder, "A")
    seen, attempts = [], []

    def check(path, **kwargs):
        seen.append(path.read_text())
        attempts.append(try_publish(folder, complete))
        return {"ok": True}

    def info(path):
        seen.append(path.read_text())
        return SimpleNamespace(frames=1)

    def markdown(*args):
        attempts.append(try_publish(folder, complete))
        return "review"

    monkeypatch.setattr(probe, "check", check)
    monkeypatch.setattr(cuts, "analyse", check)
    monkeypatch.setattr(flicker, "measure", lambda path: None)
    monkeypatch.setattr(flicker, "analyse", lambda *a, **kw: {"shots": []})
    monkeypatch.setattr(sound, "analyse", lambda *a, **kw: {})
    monkeypatch.setattr(contact_sheet, "make_sheet", lambda *a, **kw: {"problems": []})
    monkeypatch.setattr(lktools, "video_info", info)
    monkeypatch.setattr(review, "markdown", markdown)
    result = review.review(tmp_path, mode="final")
    assert attempts == [False, False, False]
    assert result["ok"] and seen == ["movie-A", "movie-A", "shot-A"]
    assert result["shots"][0]["note"] == "A"
    assert result["shots"][0]["metrics"]["render_seconds"] == 1
    assert json.loads((folder / "review/review.json").read_text()) == result
    assert try_publish(folder, complete), "the writer must be able to publish after review"
    updated = lktools.find_output(folder)
    assert updated.timeline.shots[0].note == "B"
    assert (updated.film is not None) == complete


def test_review_releases_both_locks_on_failure(tmp_path, monkeypatch):
    current, previous = tmp_path / "final", tmp_path / "previous/final"
    for folder in (current, previous):
        folder.mkdir(parents=True)
        publish_generation(folder, "A")

    def fail(*args, **kwargs):
        for folder in (current, previous):
            # compare.py discovers its inputs again while the review holds them.
            assert lktools.find_output(folder).film is not None
            assert not try_publish(folder)
        raise lktools.ToolError("failed to decode")

    monkeypatch.setattr(probe, "check", fail)
    with pytest.raises(lktools.ToolError, match="failed to decode"):
        review.review(current, against=previous.parent)
    assert try_publish(current) and try_publish(previous)


def test_utf8_delivery_matches_cpp_and_checks_each_joined_file(run_folder, tmp_path, capsys):
    folder = tmp_path / "final"
    shutil.copytree(run_folder, folder)
    movie, wav = folder / "Caf---final.mp4", folder / "Caf--.wav"
    (folder / "demo-preview.mp4").rename(movie)
    (folder / "demo.wav").rename(wav)
    path = write_timeline(folder, name="Café")
    data = json.loads(path.read_text())
    data["mode"] = "final"
    path.write_text(json.dumps(data))
    # Legacy timelines have no delivery record.
    assert lktools.find_output(tmp_path, "final").film == movie
    assert lktools.safe_name("🌱_A-海") == "----_A----"
    data["shots"][0]["name"] = "赤"
    (folder / "shot-01-red.mp4").rename(folder / "shot-01----.mp4")
    write_metrics(folder, measured_luma(movie))

    def fingerprint(path):
        raw = path.read_bytes()
        return f"{len(raw)}-{zlib.crc32(raw):08x}"

    clips = sorted(folder.glob("shot-*.mp4"))
    metrics = sorted(folder.glob("metrics-shot-*.jsonl"))
    records = [
        {"video": fingerprint(clip), "metrics": fingerprint(log)}
        for clip, log in zip(clips, metrics, strict=True)
    ]
    data["delivery"] = {
        "complete": True, "video": fingerprint(movie), "shots": records, "audio": True
    }
    path.write_text(json.dumps(data))
    output = lktools.find_output(tmp_path, "final")
    assert output.film == movie and output.wav == wav
    assert list(output.shots.values()) == clips
    good = tmp_path / "verified"
    assert review.main([str(tmp_path), "--mode", "final", "--out", str(good)]) == 0
    assert json.loads((good / "review.json").read_text())["mode"] == "final"
    capsys.readouterr()
    data["delivery"]["audio"] = False
    path.write_text(json.dumps(data))
    assert lktools.find_output(folder).wav is None and wav.is_file()
    for item in (movie, clips[0], metrics[-1]):
        before = item.read_bytes()
        item.write_bytes(bytes([before[0] ^ 1]) + before[1:])
        out = tmp_path / "review"
        assert review.main([str(folder), "--mode", "final", "--out", str(out)]) == 2
        assert f"{item.name} has changed" in capsys.readouterr().err
        assert not out.exists()
        item.write_bytes(before)


def test_review_cannot_substitute_preview_for_missing_final(tmp_path, capsys):
    preview = tmp_path / "preview"
    preview.mkdir()
    write_timeline(preview)
    (preview / "demo-preview.mp4").touch()
    assert lktools.find_output(tmp_path).mode == "preview"
    out = tmp_path / "review"
    for source in (tmp_path, preview):
        assert review.main([str(source), "--mode", "final", "--out", str(out)]) == 2
        assert "--mode final" in capsys.readouterr().err
        assert not out.exists()


def test_small_helpers():
    assert lktools.frame_ranges([5, 3, 4, 9, 9]) == [(3, 5), (9, 9)]
    assert lktools.runs_of([False, True, True, False, True]) == [(1, 2), (4, 4)]
    assert lktools.nice_ticks(0, 72, 10) == [0, 10, 20, 30, 40, 50, 60, 70]
    assert contact_sheet.parse_frame_list("0,12,24-26") == [0, 12, 24, 25, 26]
    assert contact_sheet.spaced_frames(72, 6) == [6, 18, 30, 42, 54, 66]
    assert contact_sheet.parse_crop("0.25,0.5,0.5,0.25", 160, 90) == (40, 45, 80, 22)
    assert contact_sheet.parse_crop("10,20,300,300", 160, 90) == (10, 20, 150, 70)
    assert lktools.snap_fps(23.976) * 1001 == 24000


def test_moov_position_is_read_from_the_boxes(tmp_path):
    def box(kind, payload=b""):
        return (8 + len(payload)).to_bytes(4, "big") + kind + payload

    front, back = tmp_path / "front.mp4", tmp_path / "back.mp4"
    front.write_bytes(box(b"ftyp", b"isom") + box(b"moov", b"x" * 20) + box(b"mdat", b"y" * 50))
    back.write_bytes(box(b"ftyp", b"isom") + box(b"mdat", b"y" * 50) + box(b"moov", b"x" * 20))
    assert probe.moov_at_front(front) is True
    assert probe.moov_at_front(back) is False


@pytest.mark.parametrize("tool", ["contact_sheet", "probe", "cuts", "sound", "flicker", "compare",
                                  "review"])
def test_every_tool_is_a_script_with_help(tool):
    done = subprocess.run([sys.executable, str(TOOLS / f"{tool}.py"), "--help"],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert done.stdout.startswith("usage:") and "Exit code" in done.stdout


def test_tools_keep_to_their_own_folder_beside_modules_of_the_same_name(monkeypatch):
    for name in ("cuts", "sound"):  # what previs/finish leaves behind when its tests ran first
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    path, before = list(sys.path), {name: sys.modules.get(name) for name in NAMES}
    tools = dict(zip(NAMES, load_tools(), strict=True))
    assert [Path(tool.__file__) for tool in tools.values()] == [TOOLS / f"{n}.py" for n in NAMES]
    assert all(tools[user].cuts_tool is tools["cuts"]
               for user in ("contact_sheet", "flicker", "review"))
    assert tools["review"].sound_tool is tools["sound"]
    assert sys.path == path and {name: sys.modules.get(name) for name in NAMES} == before


@pytest.mark.parametrize(("tool", "arguments", "key", "found"), [
    ("flicker", [], "cuts", [24, 48]),
    ("contact_sheet", ["--cuts", "1"], "frames", [23, 24, 47, 48]),
])
def test_a_script_asks_its_own_cuts_tool_without_a_timeline(
        film, tmp_path, tool, arguments, key, found):
    shutil.copy(film, tmp_path / "bare.mp4")
    (tmp_path / "cuts.py").write_text("raise ImportError('not the cuts tool')\n")
    done = subprocess.run([sys.executable, str(TOOLS / f"{tool}.py"), "bare.mp4", "--json", "-",
                           *arguments], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)[key] == found


def test_a_missing_file_is_exit_code_2(tools_ready, tmp_path, capsys):
    for tool in (probe, cuts, sound, flicker, contact_sheet):
        assert tool.main([str(tmp_path / "nothing.mp4")]) == 2
    assert compare.main([str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4")]) == 2
    assert review.main([str(tmp_path / "nowhere")]) == 2
    assert "error:" in capsys.readouterr().err


# ---------------------------------------------------------------------------------------------
# probe
# ---------------------------------------------------------------------------------------------
def test_probe_reports_what_was_built(film, timeline, tmp_path):
    target = probe.build_target("kit", timeline, ["channels=2"])
    report = probe.check(film, target=target, audio="required")
    found = report["found"]
    assert report["ok"], report["problems"]
    assert (found["container"], found["video_codec"], found["profile"]) == ("mp4", "h264", "High")
    assert (found["pix_fmt"], found["width"], found["height"]) == ("yuv420p", *SIZE)
    assert found["fps"] == 24 and found["frames"] == 72
    tags = ("color_primaries", "color_transfer", "color_space", "color_range")
    assert [found[k] for k in tags] == ["bt709", "bt709", "bt709", "tv"]
    # Merely relabelling BT.601 as BT.709 gives the red field a visible green component.
    ((_, first),) = lktools.read_frames(film, frames=[0])
    assert tuple(first[:3]) == pytest.approx((255, 0, 0), abs=8)
    assert found["faststart"] == "yes"
    assert (found["audio_codec"], found["sample_rate"], found["channels"]) == ("aac", "48000", 2)
    assert abs(found["audio_seconds"] - found["video_seconds"]) <= 1 / 24
    checked = {r["check"] for r in report["checks"] if r["ok"]}
    assert {"frame count", "moov atom at front", "sound minus picture", "colour range"} <= checked

    out = tmp_path / "probe.json"
    assert probe.main([str(film), "--audio", "required", "--json", str(out)]) == 0
    assert json.loads(out.read_text())["found"]["frames"] == 72


def test_probe_rejects_bt709_matrix_without_primaries_or_transfer(tools_ready, tmp_path):
    path = tmp_path / "matrix-only.mp4"
    ff("-f", "lavfi", "-i", "color=black:s=160x90:r=24:d=1",
       "-vf", "setparams=range=tv:colorspace=bt709:color_primaries=unknown:color_trc=unknown",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_range", "tv",
       "-movflags", "+faststart", path)
    report = probe.check(path, target=probe.build_target("kit", None, []))
    assert not report["ok"]
    failed = {row["check"] for row in report["checks"] if row["ok"] is False}
    assert failed == {"colour primaries", "transfer function"}


def test_probe_fails_on_each_mismatch(film, timeline, tmp_path, capsys):
    wrong = probe.build_target("kit", timeline, ["profile=Main", "frames=70", "sample_rate=44100"])
    report = probe.check(film, target=wrong)
    assert not report["ok"]
    failed = {r["check"] for r in report["checks"] if r["ok"] is False}
    assert failed == {"profile", "frame count", "sample rate"}
    assert probe.main([str(film), "--expect", "profile=Main"]) == 1
    assert "FAIL  profile: found High, wanted Main" in capsys.readouterr().out

    # No colour tags, moov at the end, and a soundtrack a second short.
    bare = tmp_path / "bare.mp4"
    ff("-f", "lavfi", "-i", f"testsrc2=s={SIZE[0]}x{SIZE[1]}:r=24:d=3", "-f", "lavfi", "-i",
       "sine=frequency=440:sample_rate=48000:duration=2", "-c:v", "libx264", "-preset", "veryfast",
       "-pix_fmt", "yuv420p", "-c:a", "aac", bare)
    report = probe.check(bare, target=probe.build_target("kit", timeline, []))
    failed = {r["check"] for r in report["checks"] if r["ok"] is False}
    assert {"colour primaries", "transfer function", "colour matrix", "moov atom at front",
            "sound minus picture"} <= failed
    assert report["found"]["faststart"] == "no"
    silent = probe.check(bare, target={}, audio="absent")
    assert any("audio stream" in p for p in silent["problems"])


# ---------------------------------------------------------------------------------------------
# cuts
# ---------------------------------------------------------------------------------------------
def test_cuts_are_found_on_the_frames_that_were_built(film, timeline):
    report = cuts.analyse(film, timeline=timeline)
    assert report["ok"], report["problems"]
    assert report["frames"] == 72
    assert report["detected"] == [24, 48]
    assert [(r["expected"], r["detected"], r["status"]) for r in report["cuts"]] == [
        (24, 24, "found"), (48, 48, "found")]
    assert report["black"] == report["frozen"] == report["flashes"] == report["unexpected"] == []
    assert cuts.analyse(film)["detected"] == [24, 48]  # with no timeline at all


def test_a_wrong_timeline_is_caught(film, tmp_path, capsys):
    wrong = lktools.load_timeline(write_timeline(tmp_path, cuts_at=(30, 48)))
    scanned = cuts.scan(film)
    report = cuts.analyse(film, timeline=wrong, data=scanned)
    assert not report["ok"]
    first = report["cuts"][0]
    assert (first["expected"], first["detected"], first["offset"], first["status"]) == (
        30, 24, -6, "moved")
    assert report["cuts"][1]["status"] == "found"
    assert any("frame 30 is on frame 24" in p for p in report["problems"])
    assert cuts.analyse(film, timeline=wrong, tolerance=6, data=scanned)["ok"]
    assert cuts.main([str(film), "--timeline", str(tmp_path / "timeline.json")]) == 1
    assert "FAIL  the cut listed on frame 30 is on frame 24" in capsys.readouterr().out


def test_black_frozen_and_flash_frames_are_reported(film, timeline, tmp_path, capsys):
    black = tmp_path / "black.mp4"
    ff("-i", film, "-vf", "drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='eq(n,40)'",
       "-an", *X264, black)
    report = cuts.analyse(black, timeline=timeline)
    assert not report["ok"]
    assert [(b["frame"], b["end"], b["position"], b["shot"]) for b in report["black"]] == [
        (40, 40, "inside shot", 2)]
    assert [(f["frame"], f["returns"]) for f in report["flashes"]] == [(40, True)]
    assert report["detected"] == [24, 48]  # the black frame is not taken for two cuts
    assert cuts.main([str(black), "--timeline", str(timeline.path), "--allow", "black,flash",
                      "--json", "-"]) == 0

    # One frame shown four more times (ffmpeg's loop with start=10 repeats the picture of frame
    # 9): frames 9 to 13 are one picture, and the cuts move four frames later.
    held = tmp_path / "held.mp4"
    ff("-i", film, "-vf", "loop=loop=4:size=1:start=10,setpts=N/24/TB", "-frames:v", "72", "-an",
       *X264, held)
    boxes = [lktools.frame_image(raw, *SIZE).convert("L").point(lambda v: 255 * (v > 200)).getbbox()
             for _, raw in lktools.read_frames(held, frames=range(8, 16))]
    left = [b[0] for b in boxes]
    assert left[0] < left[1] == left[2] == left[3] == left[4] == left[5] < left[6] < left[7]
    report = cuts.analyse(held)
    assert [(f["frame"], f["end"], f["frames"]) for f in report["frozen"]] == [(9, 13, 5)]
    assert report["detected"] == [28, 52]
    assert not report["ok"] and any("does not change for 5 frames" in p for p in report["problems"])
    assert json.loads(capsys.readouterr().out)["ok"]  # the --json - report of the run above


# ---------------------------------------------------------------------------------------------
# sound
# ---------------------------------------------------------------------------------------------
def loudnorm_values(stderr):
    # FFmpeg can print the muxer summary before or after loudnorm's JSON.
    data, _ = json.JSONDecoder().raw_decode(stderr, stderr.rindex("{"))
    return float(data["input_i"]), float(data["input_tp"])


@pytest.mark.parametrize("tail", ["", "[out#0/null] audio:2250KiB\nsize=N/A time=00:00:03.00\n"])
def test_loudnorm_values_with_or_without_trailing_output(tail):
    text = '[Parsed_loudnorm_0]\n{\n "input_i": "-10.53", "input_tp": "-7.52"\n}\n'
    assert loudnorm_values(text + tail) == (-10.53, -7.52)


def ffmpeg_loudness(path):
    """Integrated loudness and true peak from ffmpeg's loudnorm filter, a second implementation."""
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
                           "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                          capture_output=True, text=True, check=True)
    return loudnorm_values(done.stderr)


def test_sound_matches_ffmpeg_and_finds_the_loud_moment(film, timeline, tmp_path):
    picture = tmp_path / "sound.png"
    report = sound.analyse(film, timeline=timeline, picture=picture)
    assert report["ok"], report["problems"]
    loud, peak = ffmpeg_loudness(film)
    assert abs(report["integrated_lufs"] - loud) < 1.0
    assert abs(report["true_peak_dbtp"] - peak) < 1.0
    assert (report["codec"], report["sample_rate"], report["channels"]) == ("aac", 48000, 2)
    assert report["clipped_samples"] == 0
    assert report["head_silence_s"] == 0 and report["tail_silence_s"] <= 0.05
    assert max(abs(v) for v in report["dc_offset"]) < 0.001
    top = report["loudest"][0]
    assert 1.25 <= top["seconds"] <= 1.75
    assert (top["shot"], top["shot_name"]) == (2, "green") and 30 <= top["frame"] <= 42
    assert 1.2 <= report["peaks"][0]["seconds"] <= 1.8

    # The picture: the 1 kHz burst is bright where and when it sounds, and dark a second earlier.
    from PIL import Image

    drawn = report["picture"]
    image = Image.open(picture).convert("L")
    assert image.size == (1600, drawn["height"])
    x0, y0, width, height = drawn["panels"][0]
    row = y0 + height - round(height * 1000 / 16000)

    def brightness(seconds):
        return image.getpixel((x0 + round(width * seconds / drawn["x_max"]), row))

    assert brightness(1.5) > brightness(0.5) + 60
    assert brightness(1.5) > brightness(2.5) + 60


def test_sound_faults_are_reported(tools_ready, film, tmp_path, capsys):
    # Half a second... of silence, then a tone that is too loud to fit and sits off centre.
    harsh = tmp_path / "harsh.wav"
    ff("-f", "lavfi", "-i", "aevalsrc='gte(t,1.5)*(0.3+1.2*sin(2*PI*300*t))':s=48000:d=3", harsh)
    report = sound.analyse(harsh, fps=24)
    assert not report["ok"]
    assert report["head_silence_s"] == pytest.approx(1.5, abs=0.02)
    assert report["clipped_samples"] > 1000
    assert report["clip_times"][0] == pytest.approx(1.5, abs=0.01)
    assert report["dc_offset"][0] > 0.05
    text = " ".join(report["problems"])
    assert "clipping" in text and "DC offset" in text and "true peak" in text
    assert any("silence at the head" in w for w in report["warnings"])
    assert sound.main([str(harsh), "--fps", "24"]) == 1

    silent = tmp_path / "silent.mp4"
    ff("-i", film, "-an", "-c:v", "copy", silent)
    assert sound.main([str(silent)]) == 1
    assert sound.main([str(silent), "--allow-missing"]) == 0
    assert sound.main([str(film), "--target-lufs", "-30"]) == 1
    capsys.readouterr()


# ---------------------------------------------------------------------------------------------
# flicker
# ---------------------------------------------------------------------------------------------
def test_flicker_is_quiet_on_a_steady_film(film, timeline, tmp_path):
    from PIL import ImageStat

    report = flicker.analyse(film, timeline=timeline, plot=tmp_path / "flicker.png")
    assert report["ok"], report["problems"]
    assert report["cuts"] == [24, 48] and report["jumps"] == []
    # Mean luma per shot, against a direct average over every pixel of every frame.
    sums = [0.0, 0.0, 0.0]
    for frame, raw in lktools.read_frames(film):
        picture = lktools.luma_image(lktools.frame_image(raw, *SIZE))
        sums[frame // 24] += ImageStat.Stat(picture).mean[0] / 255
    for shot, total in zip(report["shots"], sums, strict=True):
        assert shot["luma_mean"] == pytest.approx(total / 24, abs=0.01)
        assert shot["shimmer_mean"] < 0.3 and shot["pump"] < 0.001
    assert report["shots"][2]["luma_mean"] < report["shots"][0]["luma_mean"]
    assert report["plot"]["width"] == 1600 and (tmp_path / "flicker.png").stat().st_size > 10000


def test_flicker_finds_noise_and_a_brightness_pop(film, timeline, tmp_path, capsys):
    noisy = tmp_path / "noisy.mp4"
    ff("-i", film, "-vf", "noise=alls=24:allf=t:enable='between(n,24,47)',"
       "eq=brightness=0.2:enable='eq(n,60)'", "-an", "-c:v", "libx264", "-crf", "8", noisy)
    report = flicker.analyse(noisy, timeline=timeline)
    assert not report["ok"]
    red, green, blue = report["shots"]
    assert green["shimmer_mean"] > 5 and red["shimmer_mean"] < 0.5 and blue["shimmer_mean"] < 0.5
    assert 60 in [j["frame"] for j in report["jumps"]]
    assert all(j["shot"] == 3 for j in report["jumps"])
    assert any("shot 02 green: shimmer" in p for p in report["problems"])
    assert flicker.main([str(noisy), "--timeline", str(timeline.path)]) == 1
    capsys.readouterr()


def test_flicker_finds_a_subject_that_boils_in_front_of_a_quiet_picture(film, timeline, tmp_path,
                                                                        capsys):
    # Noise in a box of 24 x 26 pixels, a twentieth of the picture, through shot 2 only: the
    # frame's own average stays far under its limit and the patch the box covers is far over.
    boiling = tmp_path / "boiling.mp4"
    ff("-i", film, "-filter_complex",
       "[0:v]split[a][b];[b]crop=24:26:78:21,noise=alls=16:allf=t[n];"
       "[a][n]overlay=78:21:enable='between(n,24,47)'",
       "-an", "-c:v", "libx264", "-crf", "8", boiling)
    report = flicker.analyse(boiling, timeline=timeline)
    red, green, blue = report["shots"]
    assert green["shimmer_mean"] < 1.5 and green["shimmer_patch"] > 6
    assert green["shimmer_patch_at"] == [5, 2]
    assert red["shimmer_patch"] < 0.5 and blue["shimmer_patch"] < 0.5
    assert not report["ok"]
    assert [p for p in report["problems"] if "shot 02 green: one part of the picture" in p]
    assert report["settings"]["patch_grid"] == [8, 4]
    assert flicker.analyse(boiling, timeline=timeline, max_patch=40)["ok"]
    # Noise this strong moves even the blurred picture, so it reads as movement and is left out.
    # The eye needs no help with it.
    wild = tmp_path / "wild.mp4"
    ff("-i", film, "-filter_complex",
       "[0:v]split[a][b];[b]crop=24:26:78:21,noise=alls=40:allf=t[n];"
       "[a][n]overlay=78:21:enable='between(n,24,47)'",
       "-an", "-c:v", "libx264", "-crf", "8", wild)
    assert flicker.analyse(wild, timeline=timeline)["shots"][1]["shimmer_patch"] < 4
    assert flicker.main([str(boiling), "--timeline", str(timeline.path)]) == 1
    assert "worst patch" in capsys.readouterr().out
    # A patch that never holds still is left out instead of being counted as quiet.
    data = {"patch_grid": [2, 1],
            "patches": [[None, 1.0], [None, 3.0], [9.0, None], *[[None, None]] * 5]}
    assert flicker.worst_patch(data, range(8)) == (2.0, 2, 1)
    assert flicker.worst_patch(data, range(3)) == (9.0, 1, 1)
    assert flicker.worst_patch({"patch_grid": [2, 1], "patches": [[None, None]]}, [0]) == (0.0, 0, 0)


# ---------------------------------------------------------------------------------------------
# contact sheets
# ---------------------------------------------------------------------------------------------
def test_contact_sheet_shows_the_right_frames_with_nothing_overlapping(film, timeline, tmp_path):
    from PIL import Image

    report = contact_sheet.make_sheet(film, tmp_path / "sheet.png", timeline=timeline, per_shot=3)
    assert report["ok"] and report["frames"] == [0, 12, 23, 24, 36, 47, 48, 60, 71]
    (sheet,) = report["sheets"]
    image = Image.open(sheet["file"])
    assert image.size == (1600, sheet["height"]) and sheet["height"] <= 1200
    cells = sheet["cells"]
    assert [c["shot_name"] for c in cells] == ["red"] * 3 + ["green"] * 3 + ["blue"] * 3
    assert [c["local"] for c in cells[:3]] == [0, 12, 23]
    assert [name_of(centre(image, c["box"])) for c in cells] == [c["shot_name"] for c in cells]
    boxes = [c["box"] for c in cells] + [c["label_box"] for c in cells]
    for i, a in enumerate(boxes):
        assert a[0] >= 0 and a[1] >= 0 and a[0] + a[2] <= 1600 and a[1] + a[3] <= sheet["height"]
        assert not any(overlap(a, b) for b in boxes[i + 1:])
    for cell in cells:
        x, y, w, h = cell["label_box"]
        label = image.crop((x, y, x + w, y + h)).convert("L")
        assert label.getextrema()[1] > 200  # there is light text in the band
        assert h >= 50 and cell["box"][2] >= 380  # two lines of 18 px type or more; wide pictures


def test_contact_sheet_modes(film, timeline, tmp_path, capsys):
    from PIL import Image

    # Exact frames, the last of one shot and the first of the next, each with a zoomed crop
    # that is shown at more than the still's own scale.
    report = contact_sheet.make_sheet(film, tmp_path / "at.png", timeline=timeline, at=[23, 24],
                                      crops=["0.25,0.25,0.25,0.25"])
    image = Image.open(report["sheets"][0]["file"])
    cells = report["sheets"][0]["cells"]
    assert [(c["frame"], c["kind"]) for c in cells] == [
        (23, "frame"), (23, "crop"), (24, "frame"), (24, "crop")]
    assert [name_of(centre(image, c["box"])) for c in cells] == ["red", "red", "green", "green"]
    assert cells[1]["crop"] == [40, 22, 40, 22]
    assert cells[1]["zoom"] > 2 * cells[0]["box"][2] / SIZE[0]
    # Evenly spaced, with no timeline.
    report = contact_sheet.make_sheet(film, tmp_path / "even.png", count=6)
    assert report["frames"] == [6, 18, 30, 42, 54, 66]
    assert "shot" not in report["sheets"][0]["cells"][0]
    # Strips: three frames either side of each cut, one row a cut.
    report = contact_sheet.make_sheet(film, tmp_path / "cuts.png", timeline=timeline, cut_radius=3)
    cells = report["sheets"][0]["cells"]
    image = Image.open(report["sheets"][0]["file"])
    assert [c["frame"] for c in cells] == [21, 22, 23, 24, 25, 26, 45, 46, 47, 48, 49, 50]
    assert [name_of(centre(image, c["box"])) for c in cells] == (
        ["red"] * 3 + ["green"] * 6 + ["blue"] * 3)
    assert len({c["box"][1] for c in cells}) == 2
    # Exact frames, the last of one shot and the first of the next, each with a zoomed crop
    # that is shown at more than the still's own scale.
    report = contact_sheet.make_sheet(film, tmp_path / "at.png", timeline=timeline, at=[23, 24],
                                      crops=["0.25,0.25,0.25,0.25"])
    image = Image.open(report["sheets"][0]["file"])
    cells = report["sheets"][0]["cells"]
    assert [(c["frame"], c["kind"]) for c in cells] == [
        (23, "frame"), (23, "crop"), (24, "frame"), (24, "crop")]
    assert [name_of(centre(image, c["box"])) for c in cells] == ["red", "red", "green", "green"]
    assert cells[1]["crop"] == [40, 22, 40, 22]
    assert cells[1]["zoom"] > 2 * cells[0]["box"][2] / SIZE[0]
    # More rows than fit become more sheets; a frame that is not in the film is a failure.
    out = tmp_path / "pages.json"
    code = contact_sheet.main([str(film), "--frames", "24", "--max-height", "700", "-o",
                               str(tmp_path / "pages.png"), "--json", str(out)])
    pages = json.loads(out.read_text())["sheets"]
    assert code == 0 and len(pages) > 1 and sum(len(p["cells"]) for p in pages) == 24
    assert all(Path(p["file"]).is_file() and p["height"] <= 700 for p in pages)
    assert contact_sheet.main([str(film), "--at", "70,99", "-o", str(tmp_path / "x.png")]) == 1
    capsys.readouterr()


# ---------------------------------------------------------------------------------------------
# compare and review
# ---------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def second_folder(run_folder, tmp_path_factory):
    """The same run after shot 2 alone was rendered again with the box somewhere else."""
    folder = tmp_path_factory.mktemp("again") / "preview"
    shutil.copytree(run_folder, folder)
    shutil.rmtree(folder / "review", ignore_errors=True)
    make_shot(folder / "shot-02-green.mp4", "green", shift=30)
    join(folder)
    return folder


def test_compare_proves_only_one_shot_changed(run_folder, second_folder, film, tmp_path, capsys):
    report = compare.compare(run_folder, second_folder, sheet=tmp_path / "compare.png")
    assert not report["ok"] and not report["identical"]
    by_name = {p["what"]: p for p in report["pairs"]}
    assert by_name["shot 01"]["identical"] and by_name["shot 01"]["bytes_identical"]
    assert by_name["shot 03"]["identical"]
    changed = by_name["shot 02"]
    assert not changed["identical"] and changed["differing_frames"] == 24
    assert 10 < changed["psnr_min"] < 40 and 0.5 < changed["ssim_min"] < 1
    assert len(changed["per_frame"]) == 24
    assert [s["identical"] for s in by_name["film"]["shots"]] == [True, False, True]
    assert by_name["film"]["first_difference"] == 24
    assert by_name["film"]["differing"] == [(24, 47)]
    assert sorted(p for p in report["problems"]) == [
        "film, shot 02 green differs (24 frames)", "shot 02 differs (24 frames)"]
    kinds = [c["kind"] for c in report["sheets"][0]["cells"]]
    assert kinds[:3] == ["a", "b", "difference"] and report["sheets"][0]["width"] == 1600

    out = tmp_path / "compare.json"
    code = compare.main([str(run_folder), str(second_folder), "--changed", "2", "--no-metrics",
                         "--json", str(out)])
    allowed = json.loads(out.read_text())
    assert code == 0 and allowed["ok"] and not allowed["identical"]
    same = compare.compare(film, film, timeline=lktools.find_timeline(film))
    assert same["ok"] and same["identical"] and same["pairs"][0]["bytes_identical"]
    assert all(s["identical"] for s in same["pairs"][0]["shots"])
    capsys.readouterr()


def write_metrics(folder, luma):
    """metrics-shot-NN.jsonl as film.h writes it, one line a frame."""
    for shot, value in enumerate(luma, start=1):
        lines = [json.dumps({
            "frame": (shot - 1) * 24 + local, "shot": shot, "local": local, "story": local / 24,
            "render_s": 0.25, "luma_mean": value, "luma_p01": 0.0, "luma_p50": value,
            "luma_p99": 1.0, "clip_low": 0.0, "clip_high": 0.01,
            "cam": {"pos": [0, 1, 5], "target": [0, 0, 0], "focal_mm": 35.0, "fstop": 2.8,
                    "focus": 5.0},
            "objects": {"box": {"area": 0.01, "box": [0.1, 0.2, 0.2, 0.4]}}})
            for local in range(24)]
        (folder / f"metrics-shot-{shot:02d}.jsonl").write_text("\n".join(lines) + "\n")


def measured_luma(movie):
    from PIL import ImageStat

    luma = [0.0, 0.0, 0.0]  # mean luma of each shot, as the renderer would have measured it
    for frame, raw in lktools.read_frames(movie, frames=[12, 36, 60]):
        picture = lktools.luma_image(lktools.frame_image(raw, *SIZE))
        luma[frame // 24] = ImageStat.Stat(picture).mean[0] / 255
    return luma


def test_review_writes_the_scorecard_with_the_facts_filled_in(run_folder, tmp_path, capsys):
    write_metrics(run_folder, measured_luma(run_folder / "demo-preview.mp4"))
    out = tmp_path / "review"
    assert review.main([str(run_folder.parent), "--out", str(out)]) == 0
    result = json.loads((out / "review.json").read_text())
    assert result["ok"] and result["problems"] == [] and result["mode"] == "preview"
    assert set(result["reports"]) == {"probe", "cuts", "flicker", "sound", "shots"}
    assert [s["file_frames"] for s in result["shots"]] == [24, 24, 24]
    assert result["shots"][0]["metrics"]["objects"][0]["name"] == "box"
    for name in ("review.md", "sheet-overview.png", "sheet-cuts.png", "flicker.png", "sound.png"):
        assert (out / name).stat().st_size > 1000
    text = (out / "review.md").read_text()
    assert "None. Every measured check passed." in text
    for category in ("Light", "Composition", "Motion", "Materials", "Sound", "Story clarity"):
        assert f"| {category} | __ / 10 |" in text
    assert "| 24 | 1.000 | 02 green | 24 | +0 | found |" in text
    assert "| frame count | 72 | 72 | ok |" in text
    assert "the box crosses a red field" in text and "box 1.0%" in text
    assert "fix the lowest" in text.lower() or "the lowest score" in text.lower()
    capsys.readouterr()


def test_review_puts_measured_faults_first(run_folder, second_folder, tmp_path, capsys):
    # The re-rendered folder, with a timeline that lists the first cut six frames late and
    # metrics that disagree with the encoded picture about its brightness.
    broken = tmp_path / "broken" / "preview"
    shutil.copytree(second_folder, broken)
    write_timeline(broken, cuts_at=(30, 48))
    write_metrics(broken, [0.9, 0.9, 0.9])
    out = tmp_path / "review"
    code = review.main([str(broken), "--out", str(out), "--against", str(run_folder),
                        "--changed", "2"])
    assert code == 1
    result = json.loads((out / "review.json").read_text())
    text = " ".join(result["problems"])
    assert "cuts: the cut listed on frame 30 is on frame 24" in text
    assert "has 24 frames but the timeline gives shot 01 30" in text
    assert "range or matrix mismatch" in text
    faults = (out / "review.md").read_text().split("## 2.")[0]
    fault = "- **cuts: the cut listed on frame 30 is on frame 24 in the video (-6 frames)**"
    assert fault in faults
    # Against the first run only shot 2 differs, which --changed 2 allows.
    compared = result["reports"]["compare"]
    assert compared["ok"], compared["problems"]
    assert [p["identical"] for p in compared["pairs"]] == [True, False, True, False]
    assert "### Against an earlier render" in (out / "review.md").read_text()
    assert (out / "sheet-compare.png").is_file() or (out / "sheet-compare-01.png").is_file()
    capsys.readouterr()
