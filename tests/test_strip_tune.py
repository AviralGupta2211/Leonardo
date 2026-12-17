"""Exercise the product repair on the host with synthetic spiral studies."""

import json
import math
from dataclasses import asdict, replace
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw

from experiments import strip_tune as tune
from leonardo.studio.runtime import HERE, Settings, read, sha, write


def pixels(defects=None, clip=0.02, peak=0.98):
    defects = ["bright"] if defects is None else defects
    return {"passed": not defects, "defects": defects, "max_white_clip": clip, "max_p95": peak}


def glint(luma=220, status="pass"):
    return {"status": status, "measurements": {"median_highlight_luma": luma}}


@pytest.mark.parametrize(
    "watts,clip,peak,expected",
    [
        (0.4, 0.02, 0.98, 0.2),
        (0.4, 0.02001, 0.98, 0.1),
        (0.4, 0.02, 0.99, 0.1),
        (0.0004, 0.05, 1, 0.0001),
        (0.000399, 0.05, 1, None),
        (0.0002, 0, 0.98, 0.0001),
        (0.000199, 0, 0.98, None),
        (3, 0.02, 1, 0.75),
    ],
)
def test_power_boundaries(watts, clip, peak, expected):
    assert tune.propose(watts, pixels(clip=clip, peak=peak), glint()) == expected


@pytest.mark.parametrize("bad", [True, False, None, "1", -1, math.inf, math.nan])
def test_invalid_numbers_do_not_propose(bad):
    assert tune.propose(bad, pixels(), glint()) is None
    assert tune.propose(1, pixels(clip=bad), glint()) is None
    assert tune.propose(1, pixels(peak=bad), glint()) is None
    assert tune.propose(1, pixels(), glint(bad)) is None


def save(path, data):
    path.write_text(json.dumps(data))


def seal(folder, row):
    hashes = {
        p.relative_to(folder).as_posix(): sha(p)
        for p in folder.rglob("*")
        if p.is_file() and p.name not in ("checksums.json", "summary.json")
    }
    save(folder / "checksums.json", hashes)
    row.update(manifest=sha(folder / "checksums.json"), project=hashes["shot.blend"])
    save(folder / "summary.json", row)
    return row


def movie(path, cfg):
    assert path.read_bytes() == b"preview"
    return {
        "width": cfg.width,
        "height": cfg.width * 9 // 16,
        "r_frame_rate": "24/1",
        "nb_read_frames": "96",
    }


def study(folder, cfg, *, watts, basis=True, real=False):
    frames = folder / "frames"
    frames.mkdir(parents=True)
    (folder / "basis").mkdir()
    settings = dict(asdict(cfg), basis=basis, watts=watts, brief="synthetic soap")
    if cfg.assets == "hybrid":
        settings["wood_sha256"] = sha(HERE / "resources/wood.jpg")
    write(folder / "settings.json", settings)
    (folder / "shot.blend").write_text(f"project {watts}")
    preview = folder / "preview.mp4"
    preview.write_bytes(b"preview")
    sources = {}
    for i in range(7):
        name = f"basis/strip_{i:02}.exr"
        (folder / name).write_text(f"lamp {i} {watts}")
        sources[name] = sha(folder / name)
    size = (cfg.width, cfg.width * 9 // 16)
    for n in range(1, 97):
        path = frames / f"frame_{n:04}.png"
        if real:
            image = Image.new("RGB", size, (90,) * 3)
            x = 362 + 2 * n
            level = 255 if watts == 1 else 200
            ImageDraw.Draw(image).rectangle((x - 34, 85, x + 34, 275), (level,) * 3)
            image.save(path, compress_level=1)
        else:
            path.write_text(f"frame {n} {watts}")
    render = {
        "version": "4.5",
        "device": "CPU" if cfg.device == "CPU" else "Apple M4",
        "samples": cfg.samples,
        "build_s": 1,
        "render_s": 5,
        "basis": {
            "basis_count": 7,
            "frame_count": 96,
            "width": size[0],
            "height": size[1],
            "energy": watts,
            "sigma": 0.82,
            "color_space": "Linear Rec.709",
            "source_sha256": sources,
            "basis_bytes": sum((folder / f).stat().st_size for f in sources),
            "frames_bytes": sum(f.stat().st_size for f in frames.iterdir()),
            "basis_render_s": 2,
            "basis_s": 3,
            "synthesis_s": 1,
            "total_s": 4,
        },
    }
    bounds = {
        "Hero.Tin": [[-0.111, -0.005], [-0.053, 0.053], [0, 0.028]],
        "Hero.Soap": [[-0.106, -0.01], [-0.048, 0.048], [0.01, 0.03]],
        "Hero.Lid": [[0.005, 0.111], [-0.053, 0.053], [0, 0.012]],
    }
    check = {
        "status": "pass",
        "frames": 96,
        "bounds": bounds,
        "gap_m": 0.01,
        "light_centroids": [0.02 + i / 1200 for i in range(96)],
    }
    measured = tune.images.observe(frames, 96, size, True)
    local = tune.glint.inspect(frames)
    write(folder / "render.json", render)
    write(folder / "check.json", check)
    write(folder / "pixels.json", measured)
    write(folder / "glint.json", local)
    passed = measured["passed"] and local["status"] == "pass"
    return seal(
        folder,
        {
            "status": "technical_pass" if passed else "unresolved",
            "creative_acceptance": "incomplete",
            "human_edits_inside_loop": 0,
            "render": render,
            "total_s": 9,
            "cpu_s": 12,
            "movie": movie(preview, cfg),
            "defects": measured["defects"],
            "glint": local["status"],
        },
    )


@pytest.fixture
def paths(tmp_path, monkeypatch):
    drafts = tmp_path / "brief.json"
    write(drafts, {"p2": "synthetic soap"})
    monkeypatch.setattr(tune, "_DRAFTS", drafts)
    monkeypatch.setattr(tune, "verify_movie", movie)
    monkeypatch.setattr(tune, "run", Mock(side_effect=study))
    return tmp_path / "source", tmp_path / "out"


@pytest.fixture
def observed(paths, monkeypatch):
    source, _ = paths
    records = {True: [pixels(), glint()], False: [pixels([], 0.01, 0.9), glint(180)]}
    monkeypatch.setattr(tune.images, "observe", lambda path, *_: records[path.parent == source][0])
    monkeypatch.setattr(tune.glint, "inspect", lambda path: records[path.parent == source][1])
    return records


def snapshot(folder):
    return {p.relative_to(folder): sha(p) for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("real", [True, False])
def test_only_power_changes_and_skill_links_both_verified_runs(paths, real, request):
    source, out = paths
    cfg = Settings(width=640)
    if not real:
        request.getfixturevalue("observed")
        cfg = Settings(width=1280, device="METAL", assets="hybrid", samples=1, ev=-1)
    study(source, cfg, watts=1, real=real)
    before = snapshot(source)
    tune.run.side_effect = lambda *a, **kw: study(*a, **kw, real=real)
    report = tune.tune(source, out)
    power = 0.25 if real else 0.5
    tune.run.assert_called_once_with(out / "repair", cfg, watts=power, basis=True)
    assert report == read(out / "tuning.json")
    assert report["status"] == "technical_pass" and report["selected"] == "repair"
    assert report["creative_acceptance"] == "incomplete" and report["human_edits_inside_loop"] == 0
    assert report["original"] == sha(source / "summary.json")
    assert report["repair"] == sha(out / "repair/summary.json")
    assert read(out / "skill.json") == {
        "operation": "set_strip_power",
        "watts": power,
        "scope": "spiral",
        "measured_assets": cfg.assets,
        "source": report["original"],
        "evidence": report["repair"],
    }
    assert snapshot(source) == before


def refused(out, status):
    report = read(out / "tuning.json")
    assert report["status"] == status and report["selected"] is None
    assert not (out / "skill.json").exists()


@pytest.mark.parametrize(
    "p,g",
    [
        (pixels([]), glint()),
        (pixels(["dark"]), glint()),
        (pixels(["bright", "frozen"]), glint()),
        (pixels(), glint(219.999)),
        (pixels(), glint(status="fail")),
        (pixels(), glint(status="inconclusive")),
    ],
)
def test_no_unjustified_repair(paths, observed, p, g):
    source, out = paths
    observed[True] = [p, g]
    study(source, Settings(), watts=1)
    tune.tune(source, out)
    tune.run.assert_not_called()
    refused(out, "no_proposal")


@pytest.mark.parametrize(
    "p,g",
    [
        (pixels([], 0.02, 0.9), glint()),
        (pixels([], 0.01, 0.98), glint()),
        (pixels(["dark"], 0, 0.1), glint()),
        (pixels([], 0, 0.9), glint(status="fail")),
        (pixels([], 0, 0.9), glint(status="inconclusive")),
    ],
)
def test_repair_needs_both_improvements_and_both_passes(paths, observed, p, g):
    source, out = paths
    observed[False] = [p, g]
    study(source, Settings(), watts=1)
    tune.tune(source, out)
    refused(out, "rejected")


@pytest.mark.parametrize(
    "filename,key,value",
    [
        ("summary", "status", "technical_pass"),
        ("summary", "creative_acceptance", "pass"),
        ("summary", "human_edits_inside_loop", False),
        ("summary", "error", "failed"),
        ("summary", "movie", {}),
        ("summary", "project", "wrong"),
        ("summary", "cpu_s", -1),
        ("settings", "basis", 1),
        ("settings", "reuse", True),
        ("settings", "framing", True),
        ("settings", "width", 960),
        ("settings", "brief", "wrong"),
        ("settings", "watts", 4),
        ("settings", "watts", True),
        ("check", "frames", 95),
        ("check", "bounds", {}),
        ("check", "light_centroids", [1] * 96),
        ("pixels", "passed", 0),
        ("glint", "measurements", {}),
        ("render", "samples", 7),
        ("render", "device", "Apple M4"),
        ("basis", "energy", 0.1),
        ("basis", "basis_count", 6),
        ("basis", "source_sha256", {}),
        ("basis", "frames_bytes", 1),
        ("basis", "width", 640),
    ],
)
def test_refuse_inconsistent_records_even_after_rehash(paths, observed, filename, key, value):
    source, out = paths
    row = study(source, Settings(), watts=1)
    if filename == "summary":
        save(source / "summary.json", {**row, key: value})
    else:
        path = source / ("render.json" if filename == "basis" else f"{filename}.json")
        data = read(path)
        (data["basis"] if filename == "basis" else data)[key] = value
        save(path, data)
        row["render"] = read(source / "render.json")
        seal(source, row)
    with pytest.raises(ValueError):
        tune.tune(source, out)
    tune.run.assert_not_called()
    refused(out, "error")


@pytest.mark.parametrize("fault", ["missing", "empty", "tamper", "link", "duplicate", "manifest"])
def test_incomplete_or_changed_artifacts(paths, observed, fault):
    source, out = paths
    row = study(source, Settings(), watts=1)
    basis = source / "basis/strip_06.exr"
    if fault == "missing":
        basis.unlink()
        seal(source, row)
    elif fault == "empty":
        (source / "shot.blend").write_bytes(b"")
        seal(source, row)
    elif fault == "tamper":
        (source / "frames/frame_0096.png").write_bytes(b"changed")
    elif fault == "link":
        target = basis.rename(source.parent / "outside.exr")
        basis.symlink_to(target)
    elif fault == "duplicate":
        path = source / "summary.json"
        path.write_text('{"status": "error", ' + path.read_text()[1:])
    else:
        path = source / "checksums.json"
        path.write_text(path.read_text() + " ")
    with pytest.raises(ValueError):
        tune.tune(source, out)
    tune.run.assert_not_called()
    refused(out, "error")


@pytest.mark.parametrize(
    "fault", ["source", "summary", "settings", "bounds", "returned", "project"]
)
def test_recheck_after_render_before_retaining(paths, observed, fault):
    source, out = paths
    study(source, Settings(), watts=1)

    def repair(folder, cfg, **kwargs):
        row = study(folder, replace(cfg, ev=1) if fault == "settings" else cfg, **kwargs)
        if fault == "source":
            (source / "shot.blend").write_bytes(b"changed")
        elif fault == "summary":
            path = source / "summary.json"
            path.write_text(path.read_text() + " ")
        elif fault == "bounds":
            path = folder / "check.json"
            data = read(path)
            data["bounds"]["Hero.Lid"][2][1] = 0.02
            save(path, data)
            seal(folder, row)
        elif fault == "returned":
            row["status"] = "error"
        elif fault == "project":
            (folder / "shot.blend").write_bytes((source / "shot.blend").read_bytes())
            seal(folder, row)
        return row

    tune.run.side_effect = repair
    with pytest.raises(ValueError):
        tune.tune(source, out)
    refused(out, "error")


def test_never_reuse_outputs_or_write_inside_source(paths, observed):
    source, out = paths
    study(source, Settings(), watts=1)
    before = snapshot(source)
    out.mkdir()
    (out / "prior").write_text("unchanged")
    with pytest.raises(FileExistsError):
        tune.tune(source, out)
    with pytest.raises(ValueError):
        tune.tune(source, source / "nested")
    assert snapshot(source) == before
    assert (out / "prior").read_text() == "unchanged"
    tune.run.assert_not_called()


@pytest.mark.parametrize("name", ["summary.json", "basis/strip_04.exr", "frames/frame_0096.png"])
def test_repair_changed_during_source_replay(paths, observed, monkeypatch, name):
    source, out = paths
    study(source, Settings(), watts=1)

    def during_replay(path, cfg):
        target = out / "repair" / name
        if path.parent == source and target.exists():
            target.write_bytes(b"changed during replay")
        return movie(path, cfg)

    monkeypatch.setattr(tune, "verify_movie", during_replay)
    with pytest.raises(ValueError):
        tune.tune(source, out)
    refused(out, "error")


def test_render_failure_leaves_error_report_without_skill(paths, observed):
    source, out = paths
    study(source, Settings(), watts=1)
    tune.run.side_effect = RuntimeError("render failed")
    with pytest.raises(RuntimeError, match="render failed"):
        tune.tune(source, out)
    refused(out, "error")
