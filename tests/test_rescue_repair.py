"""Exercise the coordinator with tiny synthetic receipts and an in-process PNG writer."""

import json
from pathlib import Path
from time import perf_counter

import pytest
from PIL import Image

from experiments import rescue_predict as prediction
from experiments import rescue_repair as repair
from experiments.halo_run import digest, write
from experiments.lathe_record import read

SIZE = (160, 104)
INTERIORS = [[0, 32, 32, 64], [64, 64, 96, 96], [128, 96, 160, 104]]
PADDED = [[0, 0, 64, 96], [32, 32, 128, 104], [96, 64, 160, 104]]


def _receipt(root, name, scene, label, settings):
    folder = root / (label + name)
    folder.mkdir()
    frames = list(range(1, 97))
    writes = []
    for f in frames:
        sha = "0" * 64
        if f in prediction.PROBES + prediction.TRAIN:
            image = Image.new("RGB", SIZE, (f, f, f))
            if label == "movie":
                image.paste("white", INTERIORS[0])
            path = folder / f"frame_{f:04d}.png"
            image.save(path)
            sha = digest(path)
        writes.append({"frame": f, "sha256": sha})
    data = {
        "frames": frames,
        "writes": writes,
        "size": SIZE,
        "scene_sha256": scene,
        "seed": 37,
        "samples": 8,
        **settings,
    }
    write(folder / "result.json", data)
    return data


@pytest.fixture
def study(tmp_path, monkeypatch):
    monkeypatch.setattr(prediction, "SIZE", SIZE)
    monkeypatch.setattr(repair.finish_record, "revised", lambda name: name.encode())
    monkeypatch.setattr(repair, "_timed", lambda *_: pytest.fail("Unexpected worker"))
    work, original = tmp_path / "rescue", tmp_path / "finish"
    work.mkdir()
    original.mkdir()
    for name in repair.NAMES:
        scene = original / f"{name}.json"
        scene.write_bytes(name.encode())
        project = original / f"{name}.blend"
        project.write_bytes(b"project " + name.encode())
        audit = original / f"{name}-audit.json"
        write(
            audit,
            {
                "source_sha256": digest(scene),
                "blend_sha256": digest(project),
                "passed": True,
                "frames_checked": 96,
                "fps": 24,
                "resolution": [1920, 1080],
            },
        )
        write(
            original / f"{name}-project.json",
            {
                "audit_sha256": digest(audit),
                "machine": "arm64",
                "wall_s": 4,
                **{stage: {"wall_s": 1} for stage in ("construction", "export", "reopen")},
            },
        )
        movie = _receipt(
            original,
            name,
            digest(scene),
            "movie",
            {
                "backend": "finish",
                "mode": 4,
                "filter": "color",
            },
        )
        cycles = _receipt(
            original,
            name,
            digest(scene),
            "conventional",
            {
                "backend": "cycles",
                "adaptive": 0.05,
                "denoise": True,
                "devices": ["test"],
                "bounces": {"max_bounces": 12, "diffuse_bounces": 4, "glossy_bounces": 4},
                "project": digest(project),
                "audit_sha256": digest(audit),
            },
        )
        model = work / "model.json"
        if name == "Nightshift":
            write(
                model,
                {
                    "frames": prediction.TRAIN,
                    "scene": digest(scene),
                    "examples": 8 * 70,
                    "train_inputs": [
                        [r["writes"][f - 1]["sha256"] for r in (movie, cycles)]
                        for f in prediction.TRAIN
                    ],
                    "model": {"features": repair.FEATURE_NAMES, "bias": 0, "trees": []},
                },
            )
        plan = work / f"{name}-plan.json"
        write(
            plan,
            {
                "source": digest(original / ("movie" + name) / "result.json"),
                "model": digest(model),
                "budget": prediction.BUDGET,
                "wall_s": 1,
                "rows": [
                    {
                        "frame": f,
                        "rects": INTERIORS,
                        "seconds": 0.001,
                        "fraction": prediction.area(INTERIORS) / (SIZE[0] * SIZE[1]),
                    }
                    for f in range(1, 97)
                    if f not in prediction.TRAIN
                ],
            },
        )
        write(
            work / f"{name}-quality.json",
            {
                "plan": digest(plan),
                "control": digest(original / ("conventional" + name) / "result.json"),
            },
        )
    return work, original


@pytest.fixture
def synthetic(study, monkeypatch):
    calls = []

    def simulate(command, stdin, stdout, stderr):
        start = perf_counter()
        assert command[0] == "fake" and "--disable-autoexec" in command
        project = Path(command[4])
        assert project.is_absolute() and Path(command[-3]) == repair.SCRIPT
        calls.append(project.stem)
        path = Path(command[-1])
        assert path.is_absolute()
        job = read(path)
        dest = Path(job["dest"])
        assert dest.is_absolute() and not dest.stat().st_mode & 0o077
        assert job["project"] == digest(project)
        assert (job["samples"], job["adaptive"], job["seed"]) == (8, 0.05, 37)
        assert job["plan"] == [{"frame": f, "rects": PADDED} for f in (6, 24, 48, 72, 96)]
        writes = []
        for row in job["plan"]:
            f = row["frame"]
            for i, rect in enumerate(row["rects"]):
                x, y, u, v = rect
                crop = Image.new("RGB", (u - x, v - y), "magenta")
                a, b, c, d = INTERIORS[i]
                crop.paste("white" if i == 2 else (f, f, f), (a - x, b - y, c - x, d - y))
                crop.save(dest / f"{f:04d}_{i:02d}.png")
                writes.append({"frame": f, "index": i, "rect": rect, "seconds": 0.0})
        write(
            dest / "worker.json",
            {
                "project": job["project"],
                "device": "METAL: test",
                "writes": writes,
            },
        )
        return {"wall_s": perf_counter() - start, "cpu_s": 0.0, "peak_rss_bytes": 1}

    monkeypatch.setattr(repair, "_timed", simulate)
    return calls


def test_probes_paste_metrics_and_replay(study, synthetic, monkeypatch):
    work, original = study
    monkeypatch.chdir(work.parent)
    result = repair.collect(Path("rescue"), Path("finish"), "fake")
    assert synthetic == ["Nightshift", "Satsuma"]
    assert read(work / "repair.json") == result
    assert str(work.parent) not in json.dumps(result)
    for name, run in result["runs"].items():
        folder = work / "repair" / name
        assert run["totals"]["fixed"] == 20
        assert run["totals"]["new"] == 10
        assert [row["frame"] for row in run["rows"]] == prediction.PROBES
        for row in run["rows"]:
            f = row["frame"]
            expected = Image.new("RGB", SIZE, (f, f, f))
            expected.paste("white", INTERIORS[2])
            path = folder / f"frame_{f:04d}.png"
            with Image.open(path) as image:
                assert image.tobytes() == expected.tobytes()
            assert digest(path) == row["repaired_sha256"]
            assert (row["failed_before"], row["failed_after"]) == (4, 2)
            assert row["before"]["rgb_mae"] > row["after"]["rgb_mae"] > 0
            assert row["after"]["temporal_mae"] is None
            assert row["before"]["frame"] == row["after"]["frame"] == f
    before = {p: p.stat().st_mtime_ns for p in work.rglob("*")}
    assert repair.collect(work, original) == result
    with pytest.raises(FileExistsError):
        repair.collect(work, original, "fake")
    assert before == {p: p.stat().st_mtime_ns for p in work.rglob("*")}
    assert len(synthetic) == 2


@pytest.mark.parametrize(
    "file",
    [
        "model.json",
        "Satsuma-plan.json",
        "movieSatsuma/result.json",
        "conventionalSatsuma/result.json",
        "Satsuma.blend",
        "Satsuma.json",
        "movieNightshift/frame_0001.png",
        "conventionalSatsuma/frame_0096.png",
    ],
)
def test_preflight_both_before_render(study, file):
    work, original = study
    path = work / file if (work / file).exists() else original / file
    with path.open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError):
        repair.collect(work, original, "fake")
    assert not (work / "repair").exists()


@pytest.mark.parametrize("change", ["rect", "index", "missing", "size", "halo", "output", "time"])
def test_replay_rejects_changed_run(study, synthetic, change):
    work, original = study
    repair.collect(work, original, "fake")
    folder = work / "repair" / "Nightshift"
    crops = folder / "crops"
    manifest = crops / "worker.json"
    data = read(manifest)
    if change in ("rect", "index", "missing", "time"):
        if change == "missing":
            data["writes"].pop()
        else:
            key, value = {
                "rect": ("rect", INTERIORS[0]),
                "index": ("index", 1),
                "time": ("seconds", -1),
            }[change]
            data["writes"][0][key] = value
        manifest.write_text(json.dumps(data))
    elif change == "size":
        Image.new("RGB", (2, 2)).save(crops / "0006_00.png")
    else:
        path = crops / "0006_00.png" if change == "halo" else folder / "frame_0006.png"
        with Image.open(path) as image:
            image.putpixel((0, 0), (1, 2, 3))
            image.save(path)
    with pytest.raises(ValueError):
        repair.collect(work, original)
    assert len(synthetic) == 2


@pytest.mark.parametrize(
    "rects",
    [
        [],
        [[0, 0, 32, 32]] * 2,
        [[16, 32, 64, 64]],
        [[0, 0, 160, 32]],
        [[0, 96, 32, 128]],
        [[0, 0, 32, 32.0]],
    ],
)
def test_invalid_probe_selection(study, rects):
    plan = read(study[0] / "Nightshift-plan.json")
    row = next(r for r in plan["rows"] if r["frame"] == 6)
    row.update(rects=rects, fraction=prediction.area(rects) / (SIZE[0] * SIZE[1]))
    with pytest.raises(ValueError):
        repair._regions(plan)


def test_partial_run_is_never_replaced(study):
    work, original = study
    crop = work / "repair" / "Satsuma" / "crops" / "0006_00.png"
    crop.parent.mkdir(parents=True)
    crop.write_bytes(b"prior")
    with pytest.raises(FileExistsError):
        repair.collect(work, original, "fake")
    assert crop.read_bytes() == b"prior"


def test_malformed_report_cannot_enable_output_writes(study, synthetic):
    work, original = study
    result = repair.collect(work, original, "fake")
    result["runs"]["Nightshift"]["rows"][0] = None
    (work / "repair.json").write_text(json.dumps(result))
    output = work / "repair" / "Nightshift" / "frame_0006.png"
    output.rename(output.with_suffix(".saved"))
    with pytest.raises(ValueError, match="saved rows"):
        repair.collect(work, original)
    assert not output.exists()
    assert len(synthetic) == 2
