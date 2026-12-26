"""CPU-only fixtures for the standalone continuation comparison."""

import hashlib
import io
import json

import pytest
from PIL import Image

from experiments import continuation_view as view
from experiments.halo_run import digest, write


def _data(page):
    return json.loads(page.split('type="application/json">', 1)[1].split("</script>", 1)[0])


@pytest.fixture
def study(tmp_path, monkeypatch):
    parent = tmp_path / "study"
    parent.mkdir()
    root = tmp_path / "output #1"
    buf = io.BytesIO()
    Image.new("1", view.SIZE).save(buf, "PNG")
    png = buf.getvalue()
    pin = hashlib.sha256(png).hexdigest()
    metric = {
        "ssim": 0.98,
        "min_block_ssim": 0.45,
        "rgb_mae": 0.01,
        "luma_mae": 0.01,
        "max_tile_mae": 0.02,
        "temporal_mae": None,
        "peak_rgb8": 10,
    }
    metric["gates"] = view.scoring._gates({k: metric[v] for k, v in view.scoring.FIELDS.items()})
    controls = []
    pins = {}
    for shot in view.ladder.SHOTS:
        for frame in view.ladder.FRAMES:
            pins[f"{shot}-{frame}"] = [pin, pin]
            controls.append(
                {
                    "shot": shot,
                    "frame": frame,
                    "sha256": [pin, pin],
                    "ab": metric,
                    "references_qualified": False,
                    "disagreement": 2,
                }
            )
            for seed in view.CONTROLS:
                folder = root / "forge/hero" / f"seed{seed}{shot}"
                folder.mkdir(exist_ok=True, parents=True)
                (folder / f"frame_{frame:04d}.png").write_bytes(png)
    lock = tmp_path / "pins.json"
    lock.write_text(json.dumps({"reference_sha256": pins}))
    monkeypatch.setattr(view.quality, "_STUDY", lock)

    stages = {"trace_s": 0.25, "reconstruction_span_s": 0.0, "display_s": 0.125}
    spans = dict(stages, gpu_s=0.375, pose_s=0.125, wall_s=1.0)
    delta = dict.fromkeys(stages, 0.0)

    def batches(plan):
        runs = []
        for name, spec in plan:
            folder = parent / name
            folder.mkdir()
            frames = view.bench.frames(spec["selected"])
            receipt = dict(
                spec,
                mode=view.DEPTHS[spec["policy"]],
                frames=frames,
                size=view.SIZE,
                writes=[],
                project="private-project",
                setup_s=1.0,
                wall_s=18.0,
                worker={"wall_s": 11.0, "cpu_s": 2.0, "peak_rss_bytes": 1000},
            )
            if spec["policy"] in view.bench.continuation_run.FIXED:
                receipt.update(probability=None, coin_seed=None)
            for index, frame in enumerate(frames, 1):
                (folder / f"frame_{frame:04d}.png").write_bytes(png)
                receipt["writes"].append(
                    {
                        "frame": frame,
                        "sha256": pin,
                        "filter_s": 0,
                        "display_png_s": 0.1,
                        "worker": dict(spans, index=index, setup_s=1.0, device="mock"),
                    }
                )
            result = folder / "result.json"
            write(result, receipt)
            runs.append({"run_id": name, "receipt": receipt, "sha256": digest(result)})
        return runs

    def results(arms):
        grid = {}
        for arm in arms:
            grid[arm] = []
            for control in controls:
                shot = control["shot"]
                samples = []
                for seed in view.ladder.SEEDS:
                    run_id = f"{seed}-{shot}-{arm}"
                    if arm == "full4":
                        run_id = f"{seed}-{shot}-full"
                    elif arm in view.LADDER:
                        run_id = "ladder-" + run_id
                    samples.append(
                        {
                            "seed": seed,
                            "run_id": run_id,
                            "sha256": pin,
                            "recurrent": 1,
                            "worst_recurrent_xyxy": [1904, 1072, 1920, 1080],
                            "worst_recurrent_ssim": 0.5,
                            "signed_mse": -0.001,
                            "gpu_stages": stages,
                            "gpu_delta_vs_full4": delta,
                            "vs_full": {"wins": 0, "losses": 0},
                            "a": metric,
                            "b": metric,
                        }
                    )
                grid[arm].append({"shot": shot, "frame": control["frame"], "seeds": samples})
        return grid

    runs = batches(view.bench.plan())
    for run in runs:
        run["cost"] = view.bench.costs(run["receipt"])
    ladder = batches(view.ladder.plan()) + [r for r in runs if r["run_id"].endswith("-full")]
    screen_summary = {
        "frame_count": 36,
        "batch_wall_per_frame_s": 2.0,
        "post_first_per_frame_s": spans,
        "all_per_frame_s": spans,
    }
    ladder_summary = {"mean_gpu_stages": stages, "mean_gpu_delta_vs_full4": delta}
    shared = {
        "controls": controls,
        "protocol_passed": None,
        "settings": {
            "thresholds": view.scoring.LIMITS,
            "size": view.SIZE,
            "blocks_per_frame": view.COUNT,
            "reference_seeds": view.CONTROLS,
            "seeds": view.ladder.SEEDS,
            "frames": view.ladder.FRAMES,
        },
    }
    for name, report in (
        ("timing", {"runs": runs, "summary": dict.fromkeys(view.SCREEN, screen_summary)}),
        ("quality", dict(**shared, results=results(view.SCREEN))),
        (
            "ladder",
            dict(
                **shared,
                runs=ladder,
                results=results(view.LADDER),
                summary=dict.fromkeys(view.LADDER, ladder_summary),
            ),
        ),
    ):
        report.update(
            schema=f"continuation-{name}/1", speed_credit=False, includes_final_delivery=False
        )
        (parent / f"{name}.json").write_text(json.dumps(report))
    return parent, root


def test_complete_view(study, capsys):
    parent, root = study
    view.main([str(parent), str(root)])
    assert capsys.readouterr().out == "Built view.html\n"
    target = parent / "view.html"
    page = target.read_text()
    assert str(parent.parent) not in page and "private-project" not in page
    assert "http:" not in page and "https:" not in page
    cases = _data(page)["cases"]
    assert len(cases) == 12 and all(len(c["arms"]) == 11 for c in cases.values())
    pose = cases["edit-1-271"]
    assert pose["refs"][0] == "../output%20%231/forge/hero/seed101edit/frame_0001.png"
    full = pose["arms"]["full4"]
    assert full["src"] == "271-edit-full/frame_0001.png"
    assert full["settings"]["capture"] is False and full["settings"]["coin_seed"] is None
    assert full["stages"] == [0.25, 0.0, 0.125]  # A zero reconstruction gap is valid.
    assert full["a"]["gates"]["max_temporal_mae"] is None
    assert full["a"]["gates"]["min_block_ssim"] is False
    for arm in ("full16", "deep16"):
        match = cases["original-96-37"]["arms"][arm]
        assert match["src"] == f"ladder-37-original-{arm}/frame_0096.png"
    with pytest.raises(FileExistsError):
        view.build(parent, root)
    assert target.read_text() == page


@pytest.mark.parametrize(
    "problem,reason",
    [
        ("run", "Wrong run"),
        ("counts", "paired block counts"),
        ("frame", "Invalid keys"),
        ("pin", "SHA mismatch"),
        ("duplicate", "duplicate"),
        ("baseline", "Mismatched full4"),
        ("credit", "delivery status"),
        ("control", "Changed Witness"),
        ("capture", "Invalid experimental condition"),
    ],
)
def test_reject_misleading_inputs(study, problem, reason):
    parent, root = study
    file = parent / "ladder.json"
    doc = json.loads(file.read_bytes())
    pose = doc["results"]["deep16"][0]
    row = pose["seeds"][0]
    if problem == "run":
        row["run_id"] = "../outside"
    elif problem == "counts":
        row["vs_full"]["wins"] = 4
    elif problem == "frame":
        pose["frame"] = True
    elif problem == "pin":
        (parent / row["run_id"] / "frame_0001.png").write_bytes(b"tampered")
    elif problem == "duplicate":
        pose["seeds"].append(row)
    elif problem == "baseline":
        doc["results"]["full4"][0]["seeds"][0]["signed_mse"] = 0.04
    elif problem == "credit":
        doc["speed_credit"] = None
    elif problem == "control":
        (root / "forge/hero/seed101edit/frame_0001.png").write_bytes(b"changed")
    else:
        doc["runs"][0]["receipt"]["capture"] = None
    file.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match=reason):
        view.build(parent, root)
    assert not (parent / "view.html").exists()


@pytest.mark.parametrize(
    "report,frame,field,value",
    [
        ("timing", 1, "trace_s", -1),
        ("timing", 47, "reconstruction_span_s", -0.001),  # Outside the viewer's three poses.
        ("ladder", 48, "display_s", -0.001),
        ("ladder", 96, "trace_s", 0),
        ("timing", 48, "display_s", 0),
        ("ladder", 1, "gpu_s", 1.5),
    ],
)
def test_bad_stage_prevents_publication(study, report, frame, field, value):
    parent, root = study
    path = parent / f"{report}.json"
    data = json.loads(path.read_bytes())
    writes = data["runs"][0]["receipt"]["writes"]
    next(w for w in writes if w["frame"] == frame)["worker"][field] = value
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Invalid stage breakdown"):
        view.build(parent, root)
    assert not (parent / "view.html").exists()


@pytest.mark.parametrize(
    "report,arm,group",
    [("timing", "full", "post_first_per_frame_s"), ("ladder", "deep16", "mean_gpu_stages")],
)
def test_stale_mean_prevents_publication(study, report, arm, group):
    parent, root = study
    path = parent / f"{report}.json"
    data = json.loads(path.read_bytes())
    data["summary"][arm][group]["trace_s"] += 0.001
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="timing summary"):
        view.build(parent, root)
    assert not (parent / "view.html").exists()


@pytest.mark.parametrize("report", ["timing", "quality", "ladder"])
def test_duplicate_report_keys_prevent_publication(study, report):
    parent, root = study
    path = parent / f"{report}.json"
    key = "trace_s" if report != "quality" else "signed_mse"
    before = path.read_text()
    assert f'"{key}":' in before
    path.write_text(before.replace(f'"{key}":', f'"{key}": -1, "{key}":', 1))
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        view.build(parent, root)
    assert not (parent / "view.html").exists()


@pytest.mark.parametrize(
    "problem,reason",
    [
        ("missing", "unsafe receipt"),
        ("symlink", "unsafe receipt"),
        ("linked run", "unsafe receipt"),
        ("bytes", "receipt SHA"),
        ("pin", "receipt SHA"),
        ("duplicate", "Duplicate JSON key"),
        ("boolean", "receipt mismatch"),
    ],
)
def test_receipt_binding_prevents_publication(study, problem, reason):
    parent, root = study
    report = parent / "ladder.json"
    data = json.loads(report.read_bytes())
    run = data["runs"][0]
    result = parent / run["run_id"] / "result.json"
    if problem == "missing":
        result.unlink()
    elif problem == "symlink":
        other = result.rename(parent / "real.json")
        result.symlink_to(other)
    elif problem == "linked run":
        other = result.parent.rename(parent / "other")
        result.parent.symlink_to(other, target_is_directory=True)
    elif problem == "bytes":
        result.write_bytes(result.read_bytes() + b" ")
    elif problem == "pin":
        run["sha256"] = "0" * 64
    elif problem == "duplicate":
        text = result.read_text().replace('"trace_s":', '"trace_s": -1, "trace_s":', 1)
        result.write_text(text)
        run["sha256"] = digest(result)
    else:
        # The recorded hash and the file agree. The embedded receipt still has a numeric zero.
        receipt = json.loads(result.read_bytes())
        receipt["writes"][0]["worker"]["reconstruction_span_s"] = False
        result.write_text(json.dumps(receipt))
        run["sha256"] = digest(result)
    report.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=reason):
        view.build(parent, root)
    assert not (parent / "view.html").exists()


@pytest.mark.parametrize("field", ["gpu_delta_vs_full4", "mean_gpu_delta_vs_full4"])
def test_boolean_is_not_a_zero_timing(study, field):
    parent, root = study
    path = parent / "ladder.json"
    report = json.loads(path.read_bytes())
    row = report["results"]["full4"][0]["seeds"][0]
    target = report["summary"]["full4"] if field.startswith("mean_") else row
    assert target[field]["trace_s"] == 0
    target[field]["trace_s"] = False
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="ladder stages|ladder timing summary"):
        view.build(parent, root)
    assert not (parent / "view.html").exists()


def test_asset_path_and_size(tmp_path):
    png = tmp_path / "frame_0001.png"
    Image.new("RGB", (8, 8)).save(png)
    pin = hashlib.sha256(png.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="1920"):
        view._asset(tmp_path, tmp_path, png, 1, pin)
    with pytest.raises(ValueError, match="unsafe"):
        view._asset(tmp_path, tmp_path, png, 2, pin)
    link = tmp_path / "frame_0002.png"
    link.symlink_to(png)
    with pytest.raises(ValueError, match="unsafe"):
        view._asset(tmp_path, tmp_path, link, 2, pin)


def test_embedded_data_cannot_end_script(tmp_path, monkeypatch):
    payload = {"test": "</script><script>alert(1)</script>&"}
    monkeypatch.setattr(view, "manifest", lambda *_: payload)
    page = view.build(tmp_path, tmp_path).read_text()
    assert payload["test"] not in page
    assert _data(page) == payload


def test_zoom_bounds():
    assert view._windows(None) == [[0, 0, 1920, 1080]]
    assert view._windows([0, 0, 16, 16])[-1] == [0, 0, 128, 72]
    assert view._windows([480, 256, 496, 272])[-1] == [424, 228, 128, 72]
    assert view._windows([1904, 1072, 1920, 1080]) == [
        [0, 0, 1920, 1080],
        [1536, 864, 384, 216],
        [1792, 1008, 128, 72],
    ]
    for box in ([0, 0, 17, 16], [-16, 0, 0, 16], [1904, 1072, 1920, 1088]):
        with pytest.raises(ValueError, match="block"):
            view._windows(box)
