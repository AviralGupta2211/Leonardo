"""Exercise Forge comparison with tiny saved builds and no renderer."""

import json

import pytest
from PIL import Image, PngImagePlugin

from experiments import alloy_panels, forge_light, forge_stage
from experiments.alloy_cycles import BOUNCES, LOOK, digest


def save(path, data):
    path.write_text(json.dumps(data))
    return digest(path)


def load(path):
    return json.loads(path.read_bytes())


def make_build(folder, shot, preset, defect=None):
    design = folder / "design"
    export = folder / f"export{shot}"
    design.mkdir(parents=True, exist_ok=True)
    export.mkdir()
    direction = "same" if shot == "original" else "opposite"
    plan = {"goal": {"direction": direction}, "module": 0.04, "wheels": [{"teeth": 24}]}
    plan_hash = save(design / f"{shot}.json", plan)
    observed = {**plan, "module": 0.05} if defect == "measured" else plan
    measured = save(design / f"{shot}-report.measured.json", observed)
    blend = design / f"{shot}.blend"
    blend.write_text(("hero" if defect == "project" else preset) + shot)
    project = digest(blend)
    audit = save(
        design / f"{shot}-report.json",
        {
            "passed": True,
            "frames_checked": 96,
            "blend_sha256": project,
            "plan_sha256": plan_hash,
            "measured_sha256": measured,
        },
    )
    triangles = export / "tri.bin"
    triangles.write_bytes(bytes([int(defect == "triangles")]) * 128)
    sky, scale, silk = forge_stage.light_balance(preset)
    frames = []
    for i in range(96):
        eye, _, _, power = forge_stage.motion(i / 95, 26 * 0.04, preset)
        frames.append(
            {
                "frame": i + 1,
                "camera": [*eye, *([0] * 13)],
                "transforms": [[0] * 12],
                "lights": [
                    [0, 0, 1, p, *([0] * 12)]
                    for p in (power * scale, 62 * scale, 53 * scale, 172 * silk)
                ],
            }
        )
    scene = save(
        export / "scene.json",
        {
            "project": project,
            "triangles": digest(triangles),
            "sky": sky,
            "frames": frames,
            "objects": [{"name": "wheel", "offset": 0, "count": 1}],
        },
    )
    save(
        design / f"{shot}-receipt.json",
        {
            "shot": shot,
            "preset": preset,
            "frames_checked": 96,
            "triangles": 1,
            "geometry": {"passed": True},
            "clearance": {"passed": True},
            "sha256": {
                f"design/{shot}.json": plan_hash,
                f"design/{shot}.blend": project,
                f"design/{shot}-report.json": audit,
                f"design/{shot}-report.measured.json": measured,
                f"export{shot}/scene.json": scene,
                f"export{shot}/tri.bin": digest(triangles),
            },
        },
    )
    return {
        "shot": shot,
        "project": project,
        "scene_sha256": plan_hash,
        "audit_sha256": audit,
        "measured_sha256": measured,
    }


def make_render(hd, source, value):
    hd.mkdir()
    job = {
        **source,
        "backend": "cycles",
        "frames": [1, 48, 96],
        "samples": 64,
        "size": list(alloy_panels.SIZE),
        "adaptive": 0.02,
        "denoise": True,
        "seed": 37,
    }
    save(hd / "job.json", {**job, "dest": str(hd)})
    worker = {
        **job,
        "blender": "4.5",
        "devices": ["fixture"],
        "device": "GPU",
        "compute_device_type": "METAL",
        "use_animated_seed": False,
        "use_adaptive_sampling": True,
        "denoiser": "OPENIMAGEDENOISE",
        "denoising_use_gpu": True,
        "pixel_filter_type": "BOX",
        "dither_intensity": 0,
        "use_persistent_data": True,
        "bounces": BOUNCES,
        "view": "AgX",
        "look": LOOK,
        "camera": "Track",
        "writes": [],
    }
    info = PngImagePlugin.PngInfo()
    info.add_text("source", str(hd))
    for frame in job["frames"]:
        path = hd / f"frame_{frame:04d}.png"
        image = Image.new("RGB", alloy_panels.SIZE, (value, frame, 80))
        if frame == 48:
            for x, level in enumerate((0, 19, 20, 30, 41, 244, 245, 255)):
                image.paste((level,) * 3, (x, 0, x + 1, image.height))
        image.save(path, pnginfo=info)
        worker["writes"].append({"frame": frame, "seconds": 0.2})
    save(hd / "worker.json", worker)
    for row in worker["writes"]:
        row["sha256"] = digest(hd / f"frame_{row['frame']:04d}.png")
    save(hd / "result.json", {**worker, "worker": {"wall_s": 1}, "wall_s": 2, "driver_cpu_s": 0.1})


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(alloy_panels, "SIZE", (8, 8))
    root = tmp_path / "inputs"
    for preset, value in (("hero", 50), ("fill", 100)):
        for shot in ("original", "edit"):
            source = make_build(root / preset, shot, preset)
            make_render(root / preset / f"hd{shot}", source, value + (shot == "edit"))
    return root


@pytest.mark.parametrize(
    "defect,reason",
    [("project", "distinct builds"), ("triangles", "geometry differs"), ("measured", "digests")],
)
def test_internally_consistent_but_unmatched_builds(tmp_path, monkeypatch, defect, reason):
    monkeypatch.setattr(alloy_panels, "SIZE", (8, 8))
    for preset in ("hero", "fill"):
        folder = tmp_path / preset
        source = make_build(folder, "edit", preset, defect if preset == "fill" else None)
        make_render(folder / "hdedit", source, 50)
    with pytest.raises(ValueError, match=reason):
        forge_light.shot_sources(tmp_path, "edit")


def test_comparison(root, tmp_path):
    dest = tmp_path / "review"
    forge_light.main([str(root), str(dest), "--seed", "42"])
    blind = dest / "blind"
    names = ["01.png", "02.png", "03.png", "04.png"]
    assert sorted(p.name for p in blind.iterdir()) == names + ["SHA256SUMS"]
    assert (blind / "SHA256SUMS").read_text() == "".join(
        f"{digest(blind / name)}  {name}\n" for name in names
    )
    key = load(dest / "key.json")
    assert key["seed"] == 42 and key["crop_xyxy"] == [2, 2, 6, 6]
    assert (dest / "key.sha256").read_text() == f"{digest(dest / 'key.json')}  key.json\n"
    for shot in ("original", "edit"):
        rows = [r for r in key["panels"].values() if r["shot"] == shot]
        assert sorted(r["frame"] for r in rows) == [1, 96]
        assert sorted(r["left"]["method"] for r in rows) == ["fill", "hero"]
        for preset, hashes in key["source_sha256"][shot].items():
            for path, sha in hashes.items():
                assert digest(root / preset / path) == sha
    for name in names:
        row = key["panels"][name]
        assert digest(blind / name) == row["sha256"]
        assert {row["left"]["method"], row["right"]["method"]} == {"hero", "fill"}
        with Image.open(blind / name) as image:
            assert not image.info and image.size == (8, 8)
            for side, x in (("left", 0), ("right", 4)):
                item = row[side]
                path = root / item["path"]
                assert (
                    path
                    == root / item["method"] / f"hd{row['shot']}" / f"frame_{row['frame']:04d}.png"
                )
                assert digest(path) == item["sha256"]
                assert digest(path.parent / "result.json") == item["result_sha256"]
                with Image.open(path) as source:
                    assert image.getpixel((x, 6)) == source.getpixel((2, 4))

    assert key["metrics_sha256"] == digest(dest / "metrics.json")
    frames = load(dest / "metrics.json")["frames"]
    assert len(frames) == 12
    assert {r["path"] for r in frames} == {str(p.relative_to(root)) for p in root.rglob("*.png")}
    for row in frames:
        path = root / row["path"]
        assert row["sha256"] == digest(path)
        if row["frame"] == 48:
            assert row["dark_share_lt_20"] == row["highlight_share_gt_244"] == 0.25
            assert row["median_luma"] == 35.5
        else:
            with Image.open(path) as image:
                assert row["median_luma"] == image.convert("L").getpixel((0, 0))


def test_seed_and_fresh_destination(root, tmp_path):
    def run(dest, seed):
        forge_light.compare(root, dest, seed)
        return {p.relative_to(dest): p.read_bytes() for p in dest.rglob("*") if p.is_file()}

    first = run(tmp_path / "first", 7)
    assert first == run(tmp_path / "again", 7)
    other = run(tmp_path / "other", 23)
    assert any(first[p] != other[p] for p in first if p.suffix == ".png")
    with pytest.raises(FileExistsError):
        run(tmp_path / "first", 23)
    with pytest.raises(ValueError):
        run(root / "review", 7)


@pytest.mark.parametrize("change", ["camera", "transforms", "objects", "sky", "power", "position"])
def test_reject_scene_drift_even_with_updated_receipt(root, tmp_path, change):
    path = root / "fill/exportedit/scene.json"
    data = load(path)
    frame = data["frames"][37]  # Outside the three rendered frames.
    if change == "camera":
        frame["camera"][5] = 1
    elif change == "transforms":
        frame["transforms"][0][0] = 1
    elif change == "objects":
        data["objects"][0]["name"] = "other"
    elif change == "sky":
        data["sky"] = forge_stage.light_balance("hero")[0]
    else:
        frame["lights"][0][3 if change == "power" else 0] += 1
    receipt = root / "fill/design/edit-receipt.json"
    record = load(receipt)
    record["sha256"]["exportedit/scene.json"] = save(path, data)
    save(receipt, record)
    with pytest.raises(ValueError):
        forge_light.compare(root, tmp_path / "bad", 123)
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize(
    "path",
    [
        "design/edit.blend",
        "design/edit-report.measured.json",
        "design/edit.json",
        "design/edit-report.json",
        "exportedit/tri.bin",
        "exportedit/scene.json",
        "hdedit/frame_0001.png",
        "hdedit/frame_0048.png",
        "hdedit/frame_0096.png",
    ],
)
def test_reject_changed_bytes(root, tmp_path, path):
    with (root / "fill" / path).open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError):
        forge_light.compare(root, tmp_path / "bad", 123)
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize(
    "field,value",
    [
        ("seed", 88),
        ("adaptive", 0.01),
        ("samples", 32),
        ("size", [8, 4]),
        ("backend", "alloy"),
        ("frames", [1, 96]),
        ("audit_sha256", "0" * 64),
        ("shot", "edit"),
    ],
)
def test_reject_mismatched_render(root, tmp_path, field, value):
    for name in ("job", "worker", "result"):
        path = root / "fill/hdoriginal" / f"{name}.json"
        save(path, {**load(path), field: value})
    with pytest.raises(ValueError):
        forge_light.compare(root, tmp_path / "bad", 123)
    assert not (tmp_path / "bad").exists()
