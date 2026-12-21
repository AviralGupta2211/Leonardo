"""Studio protocol tests with synthetic projects, clocks and 16x16 RGB readbacks."""

import hashlib
import json
import math
import sys
from functools import partial
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from experiments import (
    forge_design,
    forge_stage,
    interval_run,
    interval_stage,
    paper_series,
    rapidbuild,
    studio_audit,
    studio_reopen,
    window_plan,
    window_record,
    window_run,
)
from experiments import studio_record as record
from experiments import studio_run as run
from experiments.halo_run import digest, write
from experiments.lathe_record import read
from leonardo import transmission


def fake_build(
    root, shot, payload, preset, blender, *, export, lens=59, observed=None, project_id=None
):
    assert preset == "hero" and export is False and blender == Path("blender")
    design = root / "design"
    design.mkdir()
    plan = forge_design.read_plan(payload)
    source = design / f"{shot}.json"
    source.write_bytes(payload)
    project = source.with_suffix(".blend")
    project.write_bytes((project_id or root.name).encode())
    report = design / f"{shot}-report.json"
    measured = report.with_suffix(".measured.json")
    if observed is None:
        measured.write_bytes(payload)
    else:
        write(measured, observed)
    write(
        report,
        {
            "passed": True,
            "failures": [],
            "frames_checked": 96,
            "blender": [4, 5, 18],
            "blend_sha256": digest(project),
            "plan_sha256": digest(source),
            "measured_sha256": digest(measured),
            "lens_mm": lens,
        },
    )
    build = rapidbuild._verify(source, report, payload, plan, digest(project), {})
    timing = {
        "stage_s": 1,
        "audit_s": 1,
        "inspect_s": 1,
        "certify_s": 1,
        "extract_s": 0,
        "wall_s": 5,
    }
    build.update(preset=preset, timing=timing, triangles=None)
    write(design / f"{shot}-receipt.json", build)
    return build


def save_worker(dest, worker, **extras):
    write(dest / "worker.json", worker)
    result = dict(
        worker,
        worker_sha256=digest(dest / "worker.json"),
        job_sha256=digest(dest / "job.json"),
        wall_s=6,
        driver_cpu_s=1,
        worker={"cpu_s": 1, "peak_rss_bytes": 123, "wall_s": 4},
    )
    result.update(extras)
    write(dest / "result.json", result)
    return result


def fake_stage(args):
    dest = args.dest
    dest.mkdir()
    job = dict(record.alloy_control.inputs(args.design, args.shot), mode="build")
    write(dest / "job.json", dict(job, dest=str(dest)))
    project = dest / "interval.blend"
    project.write_bytes(job["project"].encode())
    return save_worker(dest, {"job": job, "derived": digest(project), "blender": "4.5.18 LTS"})


def pixels(frame):
    return bytes([frame, 0, 1]) * 256


def fake_render(args, *, change=None):
    dest = args.dest
    dest.mkdir()
    _, source = window_run.inputs(args.stage)
    job = window_run.make_job(source, args)
    assert job["size"] == [1920, 1080] and job["samples"] == 8
    assert job["movie"] and job["transport"] == "tga" and not job["save_png"]
    assert job["frames"] == list(range(1, 97))
    write(dest / "job.json", dict(job, dest=str(dest), scratch="temporary"))
    bounds = None if args.mode == "native" else [[0, 0, 1920, 1080]] * 96
    if change == "bounds":
        bounds[30] = [1, 0, 1920, 1080]
    schedule = window_plan.schedule(job, bounds)
    write(dest / "plan.json", schedule)
    settings = {
        "device": "GPU",
        "devices": ["other" if change == "device" else "test"],
        "compute_device_type": "METAL",
        "samples": 8,
        "seed": 37,
        "use_animated_seed": False,
        "use_adaptive_sampling": True,
        "denoise": True,
        "denoiser": "OPENIMAGEDENOISE",
        "denoising_use_gpu": True,
        "prefilter": "ACCURATE",
        "quality": "HIGH",
        "guides": "RGB_ALBEDO_NORMAL",
        "layer_denoise": True,
        "pixel_filter_type": "BOX",
        "dither_intensity": 0,
        "use_persistent_data": True,
        "bounces": window_run.BOUNCES,
        "view": "AgX",
        "look": window_run.LOOK,
        "camera": "Track",
        "format": "TARGA_RAW",
        "sampling_pattern": "AUTOMATIC",
        "meshes": 26,
        "threshold": 0.05,
        "blender": "4.5.18 LTS",
    }
    plan = read(dest.parent / "design" / (job["shot"] + ".json"))
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    rows, hashes, writes = [], [], []
    for f in job["frames"]:
        t = (f - 1) / 95
        _, _, key, power = forge_stage.motion(t, width, "hero")
        eye = interval_stage.camera_pose(f, width + 0.86)[0]
        pose = {"eye": list(eye), "key": [*key, power], "angle": t * plan["wheels"][0]["omega"]}
        if change == "pose" and f == 48:
            pose["angle"] += 1e-7
        row = {"frame": f, "pose": pose, "seconds": 0.01, "rect": schedule["rects"][f - 1]}
        rows.append(row)
        sample = 250 if change == "defect" and f == 48 else f
        hashes.append(hashlib.sha256(pixels(sample)).hexdigest())
        writes.append(
            dict(
                row,
                guard={},
                rgb_sha256=hashes[-1],
                duplicate_of=None,
                sha256=None,
                read_s=0.001,
                finish_s=0.001,
            )
        )
    movie = dest / "movie.mp4"
    movie.write_bytes(b"stub")
    sink = {
        "rgb_sha256": hashes,
        "decoded_rgb_sha256": hashes,
        "movie_bytes": 4,
        "movie_sha256": digest(movie),
        "wall_s": 5,
        "encode_s": 4.5,
        "verify_s": 0.4,
    }
    worker = {
        "job": job,
        "settings": settings,
        "plan_s": 0.1,
        "writes": rows,
        "plan_sha256": digest(dest / "plan.json"),
    }
    return save_worker(
        dest,
        worker,
        writes=writes,
        sky_rgb=list(window_run.window_film.SKY),
        trim=window_run.window_film.TRIM,
        planned_fraction=1,
        fraction=1,
        unique_rgb=96,
        size_runs=1,
        rect_runs=1,
        prep_s=0.1,
        children_cpu_s=2,
        sink=sink,
    )


def track(position, target):
    # Build the test fixture with Euler rotations about world Z and local X.
    x, y, z = [a - b for a, b in zip(position, target, strict=True)]
    az = math.atan2(x, -y)
    tilt = math.atan2(math.hypot(x, y), z)
    a, b = math.cos(az), math.sin(az)
    c, d = math.cos(tilt), math.sin(tilt)
    return [
        [a, -b * c, b * d, position[0]],
        [b, a * c, -a * d, position[1]],
        [0, d, c, position[2]],
        [0, 0, 0, 1],
    ]


def fake_reopen(root):
    movie = read(root / "movie/result.json")
    job, settings = movie["job"], movie["settings"]
    plan = read(root / "design" / (job["shot"] + ".json"))
    stage = {
        "name": interval_stage.STAGE,
        "parent": job["parent"],
        "plan": job["scene_sha256"],
        "preset": "hero",
        "sky": list(interval_stage.SKY),
        "engine": "CYCLES",
        "size": [1920, 1080, 100],
        "fps": [24, 1.0],
        "timeline": [1, 96, 1],
        **{k: settings[k] for k in ("blender", "camera", "view", "look", "bounces", "meshes")},
    }
    frames = []
    for row in movie["writes"]:
        f, pose = row["frame"], row["pose"]
        t = (f - 1) / 95
        wheels = {}
        for spec in plan["wheels"]:
            x, y = spec["center"]
            angle = pose["angle"] if spec["id"] == "driver" else spec["phase"] + t * spec["omega"]
            c, s = math.cos(angle), math.sin(angle)
            wheels[spec["id"]] = {
                "angle": angle,
                "world": [[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, 0], [0, 0, 0, 1]],
            }
        frames.append(
            {
                "frame": f,
                "rgb_sha256": row["rgb_sha256"],
                "camera": track(pose["eye"], [0, 0, -0.18]),
                "shift": [0.166 - 0.313 * t * t * (3 - 2 * t), 0],
                "key": track(pose["key"][:3], [0, 0, 0.10]),
                "energy": pose["key"][3],
                "wheels": wheels,
                "bound": [0, 0, 1920, 1080],
            }
        )
    return {"binding": studio_reopen.binding(root, movie), "stage": stage, "frames": frames}


@pytest.fixture
def simulate(monkeypatch, tmp_path):
    monkeypatch.setattr(forge_design, "inspect", lambda obs: {"passed": True})
    monkeypatch.setattr(forge_design, "certify", lambda obs: {"passed": True})
    monkeypatch.setattr(rapidbuild, "build", fake_build)
    monkeypatch.setattr(interval_run, "build", fake_stage)
    monkeypatch.setattr(window_run, "render", fake_render)
    monkeypatch.setattr(window_record, "SIZE", (16, 16))
    monkeypatch.setattr(
        window_record.stream_record, "decode", lambda path, sink: map(pixels, range(1, 97))
    )
    monkeypatch.setattr(run.dispatch_run, "swap", lambda: "test")
    monkeypatch.setattr(run, "perf_counter", iter(range(0, 1000, 10)).__next__)

    def timed(command, stdin, stdout, stderr):
        if command[0] == "test-blender":
            arm, report = command[-2:]
            assert command[1:7] == [
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                arm / "stage/interval.blend",
                "--python-exit-code",
                "1",
            ]
            assert command[7:-2] == ["-P", Path(studio_reopen.__file__).resolve(), "--"]
            write(report, fake_reopen(arm))
            return {"wall_s": 3, "cpu_s": 2, "peak_rss_bytes": 999}
        assert command[:3] == [sys.executable, "-m", "experiments.studio_run"]
        assert command[-1] == "--inner" and stdout is stderr
        run.main(command[3:])
        return {"wall_s": 51, "cpu_s": 12, "peak_rss_bytes": 456}

    monkeypatch.setattr(paper_series, "_timed", timed)

    def create(shot="original", route="native"):
        path = tmp_path / "deliveries" / f"{route}-{shot}"
        run.main([shot, route, "blender", str(path)])
        return path

    return create


def test_full_replay_on_independent_saves(simulate, tmp_path, monkeypatch):
    for shot in run.SHOTS:
        for route in run.ROUTES:
            simulate(shot, route)
    root, audits = tmp_path / "deliveries", tmp_path / "offline"
    before = {p: digest(p) for p in root.rglob("*") if p.is_file()}
    command = [str(root), str(audits), "--blender", "test-blender"]
    studio_audit.main(command)
    with pytest.raises(FileExistsError):
        studio_audit.main(command)
    checked = Mock(wraps=window_run.checked)
    monkeypatch.setattr(window_run, "checked", checked)
    out = tmp_path / "summary.json"
    record.main([str(root), str(out), "--audits", str(audits)])
    assert before == {p: digest(p) for p in root.rglob("*") if p.is_file()}
    result = read(out)
    assert checked.call_count == 8 and not result["delivery_qualified"]
    for name in ("original", "edit"):
        shot = result["shots"][name]
        assert len(shot["identity"]["poses"]) == 96
        rows = shot["arms"]
        assert all(r["offline_audit"]["wall_s"] == 3 and r["clock"]["wall_s"] == 51 for r in rows)
        assert [row["route"] for row in rows] == ["native", "fixed", "moving", "interval"]
        assert len({row["parent"] for row in rows}) == len({row["project"] for row in rows}) == 4
        for row in rows[1:]:
            assert row["quality"]["frames"] == 96 and row["quality"]["passed"]
            assert row["pixel_identical_frames"] == list(range(1, 97))
    with pytest.raises(FileExistsError):
        simulate()


@pytest.mark.parametrize(
    "change", ["parent", "stage", "measured", "movie", "receipt", "clock", "solve"]
)
def test_stale_inputs(simulate, change):
    root = simulate()
    relative = {
        "parent": "design/original.blend",
        "stage": "stage/interval.blend",
        "measured": "design/original-report.measured.json",
        "movie": "movie/movie.mp4",
        "receipt": "delivery.json",
        "clock": "clock.json",
        "solve": "design/original.json",
    }
    path = root / relative[change]
    if change == "clock":
        path.write_text(json.dumps(dict(read(path), wall_s=49)))
    else:
        path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError):
        record.inspect(root, "original", "native")


@pytest.mark.parametrize("change", ["audit", "device", "pose", "bounds", "rgb"])
def test_mismatched_pair(simulate, monkeypatch, tmp_path, change):
    simulate()
    simulate(route="fixed")
    if change == "audit":
        monkeypatch.setattr(rapidbuild, "build", partial(fake_build, lens=50))
    if change == "rgb":

        def decode(path, sink):
            for frame in range(1, 97):
                if frame == 96 and path.parent.parent.name == "moving-original":
                    yield pixels(1)
                else:
                    yield pixels(frame)

        monkeypatch.setattr(window_record.stream_record, "decode", decode)
    monkeypatch.setattr(window_run, "render", partial(fake_render, change=change))
    simulate(route="moving")
    monkeypatch.setattr(run, "SHOTS", ("original",))
    root = tmp_path / "deliveries"
    routes = ("native", "fixed", "moving")
    with pytest.raises(ValueError, match="Mismatched|Different projected|Changed decoded"):
        studio_audit.audit(root, tmp_path / "deliveries-audits", "test-blender", routes)
        record.compare_shot(root, "original", routes)


def test_lossless_candidate_can_still_fail_quality(simulate, monkeypatch, tmp_path):
    simulate()
    monkeypatch.setattr(window_run, "render", partial(fake_render, change="defect"))
    candidate = simulate(route="interval")

    def decode(path, sink):
        for f in range(1, 97):
            yield pixels(250 if path.parent.parent == candidate and f == 48 else f)

    monkeypatch.setattr(window_record.stream_record, "decode", decode)
    monkeypatch.setattr(run, "SHOTS", ("original",))
    root = tmp_path / "deliveries"
    routes = ("native", "interval")
    studio_audit.audit(root, tmp_path / "deliveries-audits", "test-blender", routes)
    pair = record.compare_shot(root, "original", routes)
    row = pair["arms"][1]
    assert row["max_rgb_code_error"] == 202
    assert not row["quality"]["passed"]
    assert "max_temporal_mae" in row["quality"]["defects"]


def test_recheck_trajectory_and_nested_clocks(simulate):
    root = simulate()
    movie, row, _ = record.inspect(root, "original", "native")
    movie["writes"][43]["pose"]["key"][3] += 0.1
    with pytest.raises(ValueError, match="pose"):
        record.check_poses(read(root / "design/original.json"), movie["writes"])
    build = {"timing": row["forge"]}
    for mapping, field, bad in (
        (row, "build_s", 4),
        (row, "stage_s", 5),
        (row, "render_archive_s", 5),
        (row["clock"], "cpu_s", float("nan")),
        (row["clock"], "cpu_s", 4.99),
        (row["clock"], "peak_rss_bytes", 0),
        (row["clock"], "peak_rss_bytes", 122),
        (row["clock"], "swap_before", None),
        (row["forge"], "extract_s", 0.1),
        (row["forge"], "audit_s", 4),
        (row["stage"]["worker"], "wall_s", 7),
        (movie["worker"], "cpu_s", False),
        (movie["worker"], "cpu_s", 2.1),
        (movie["writes"][0], "finish_s", 5),
    ):
        saved = mapping[field]
        mapping[field] = bad
        with pytest.raises(ValueError):
            record.check_clock(row["clock"], row, build, row["stage"], movie)
        mapping[field] = saved
    # One renderer is included in children_cpu_s, and worker peaks do not add.
    record.check_clock(
        dict(row["clock"], cpu_s=5, peak_rss_bytes=123), row, build, row["stage"], movie
    )


def test_valid_alternative_train_is_not_the_solved_train(tmp_path):
    # Use real inspect and certify through rapidbuild._verify. This other exact
    # 7:4 train also fits the original envelope and passes both checks.
    request, payload = run.dispatch_run.plan("edit")
    other = transmission.design({**request, "max_driver": 20})
    other["goal"] = request
    assert [wheel["teeth"] for wheel in other["wheels"]] == [20, 35]
    assert [wheel["teeth"] for wheel in json.loads(payload)["wheels"]] == [24, 42]
    receipt = fake_build(
        tmp_path, "edit", payload, "hero", Path("blender"), export=False, observed=other
    )
    assert receipt["geometry"]["passed"] and receipt["clearance"]["passed"]
    with pytest.raises(ValueError, match="teeth"):
        record.check_build(tmp_path, "edit", payload)


@pytest.mark.parametrize("field", ["id", "center", "phase", "omega", "profile"])
def test_train_tolerances(field):
    _, payload = run.dispatch_run.plan("original")
    plan, measured = json.loads(payload), json.loads(payload)
    output = measured["wheels"][-1]
    output["center"][0] += 1e-7
    output["phase"] -= 1e-7
    output["omega"] += 1e-7
    record.check_train(plan, measured)
    if field == "id":
        output[field] = "idler"
    elif field == "profile":
        output[field][12][0] += 0.001
    elif field == "center":
        output[field][1] += 0.001
    else:
        output[field] += 0.001
    with pytest.raises(ValueError, match=field):
        record.check_train(plan, measured)


@pytest.mark.parametrize(
    "field", ["parent", "project", "build_receipt", "stage_receipt", "movie_receipt"]
)
def test_reused_project_or_receipt(simulate, field):
    _, native, _ = record.inspect(simulate(), "original", "native")
    _, fixed, _ = record.inspect(simulate(route="fixed"), "original", "fixed")
    record.check_independent([native, fixed])
    fixed[field] = native[field]
    with pytest.raises(ValueError, match="Reused " + field):
        record.check_independent([native, fixed])


def test_reused_forge_build_even_with_distinct_movie_receipts(simulate, tmp_path, monkeypatch):
    native = simulate()
    monkeypatch.setattr(rapidbuild, "build", partial(fake_build, project_id=native.name))
    fixed = simulate(route="fixed")
    assert (
        read(native / "delivery.json")["movie_receipt"]
        != read(fixed / "delivery.json")["movie_receipt"]
    )
    with pytest.raises(ValueError, match="Reused parent"):
        studio_audit.audit(native.parent, tmp_path / "offline", "test-blender", ("native", "fixed"))
    assert not (tmp_path / "offline/fixed-original/receipt.json").exists()


def test_same_wrong_motion_on_every_route_fails_the_recipe(simulate):
    # All original Window witnesses still agree, including every driver angle.
    # A common shift, roll or output-wheel error must fail even on the native arm.
    for route in run.ROUTES:
        arm = simulate("edit", route)
        movie, row, _ = record.inspect(arm, "edit", route)
        report = fake_reopen(arm)
        record.validate_audit(arm, movie, row, report)
        frame = report["frames"][47]
        output = frame["wheels"]["output"]
        for seq, index, message in (
            (frame["camera"][0], 2, "camera"),
            (frame["camera"][1], 0, "camera"),
            (frame["shift"], 0, "shift"),
            (frame["key"][2], 2, "key"),
            (output, "angle", "output angle"),
            (output["world"][1], 0, "output matrix"),
        ):
            saved = seq[index]
            seq[index] += 0.02
            with pytest.raises(ValueError, match=message):
                record.validate_audit(arm, movie, row, report)
            seq[index] = saved


def test_offline_audit_is_stage_and_frame_specific(simulate, tmp_path):
    first = simulate()
    arm = simulate(route="moving")
    movie, row, _ = record.inspect(arm, "original", "moving")
    report = fake_reopen(arm)
    with pytest.raises(ValueError, match="binding"):
        record.validate_audit(arm, movie, row, fake_reopen(first))
    for obj, key, wrong in (
        (report["stage"], "name", "Forge"),
        (report["stage"], "parent", "0" * 64),
        (report["binding"], "project", "0" * 64),
        (report["binding"], "clock", "0" * 64),
        (report["binding"], "movie_receipt", "0" * 64),
        (report["binding"]["settings"], "samples", 4),
        (report["frames"][3], "frame", 5),
        (report["frames"][-1], "rgb_sha256", "0" * 64),
    ):
        saved = obj[key]
        obj[key] = wrong
        with pytest.raises(ValueError, match="Mismatched"):
            record.validate_audit(arm, movie, row, report)
        obj[key] = saved
    with pytest.raises(ValueError, match="Missing offline"):
        record.audited(arm, "original", "moving", tmp_path)


def test_rescore_rechecks_audit_and_its_digest(simulate, tmp_path):
    arm = simulate()
    audits = tmp_path / "offline"
    folder = audits / arm.name
    folder.mkdir(parents=True)
    path = folder / "report.json"
    receipt = folder / "receipt.json"
    movie, row, _ = record.inspect(arm, "original", "native")
    report = fake_reopen(arm)
    motion = record.validate_audit(arm, movie, row, report)
    write(path, report)
    write(
        receipt,
        {
            "report_sha256": digest(path),
            "delivery": row["clock"]["receipt"],
            "cpu_s": 1,
            "wall_s": 1,
            "peak_rss_bytes": 1,
            "motion_sha256": motion,
        },
    )
    report["frames"][24]["shift"][0] += 0.1
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="report_sha256"):
        record.audited(arm, "original", "native", audits)
    receipt.write_text(json.dumps(dict(read(receipt), report_sha256=digest(path))))
    with pytest.raises(ValueError, match="shift at 25"):
        record.audited(arm, "original", "native", audits)


def test_worker_reads_the_delivered_path_and_every_evaluated_frame(simulate, tmp_path, monkeypatch):
    arm = simulate("edit")
    expected = fake_reopen(arm)
    source = (arm / "design/edit.json").read_text()
    cam, key = NS(type="CAMERA", data=NS()), NS(type="LIGHT", data=NS())
    wheels = {
        w["id"]: NS(
            name=w["id"],
            get={"leo_wheel": w["id"], "teeth": w["teeth"]}.get,
            rotation_mode="XYZ",
            rotation_euler=NS(),
            data=w["id"],
        )
        for w in json.loads(source)["wheels"]
    }
    scene = Mock()
    scene.camera, scene.objects = cam, [cam, key, *(NS(type="LIGHT") for _ in range(3))]
    seen = []

    def frame_set(frame):
        seen.append(frame)
        scene.frame_current_final = frame
        sample = expected["frames"][frame - 1]
        cam.matrix_world = sample["camera"]
        cam.data.shift_x, cam.data.shift_y = sample["shift"]
        key.matrix_world, key.data.energy = sample["key"], sample["energy"]
        for name, wheel in wheels.items():
            wheel.rotation_euler.z = sample["wheels"][name]["angle"]
            wheel.matrix_world = sample["wheels"][name]["world"]

    scene.frame_set = frame_set
    scene.__getitem__ = Mock(side_effect={"leo_source": source}.__getitem__)
    bpy = NS(
        app=NS(version=(4, 5, 18), background=True, autoexec_fail=False),
        data=NS(is_saved=True, filepath=str(arm / "design/edit.blend")),
        context=NS(
            scene=scene,
            view_layer=NS(layer_collection=None),
            evaluated_depsgraph_get=lambda: None,
            preferences=NS(filepaths=NS(use_scripts_auto_execute=False)),
        ),
    )
    monkeypatch.setattr(sys, "argv", ["blender", "--factory-startup", "--disable-autoexec", "--"])
    monkeypatch.setattr(studio_reopen, "stage_settings", lambda *args: expected["stage"])
    gear, forge = studio_reopen.gear_reopen, studio_reopen.forge_audit
    monkeypatch.setattr(gear, "tagged_wheels", lambda *args: wheels)
    monkeypatch.setattr(gear, "render_collections", lambda layer: [])
    monkeypatch.setattr(gear, "visible", lambda obj, *args: obj)
    monkeypatch.setattr(forge, "rig", lambda *args: (cam, key, None))
    monkeypatch.setattr(forge, "snapshot", lambda data: data)
    monkeypatch.setattr(forge, "tooth_section", Mock())
    monkeypatch.setattr(interval_stage, "support", lambda *args: (0, 0, 1920, 1080))
    path = tmp_path / "observed.json"
    with pytest.raises(ValueError, match="delivered stage"):
        studio_reopen.reopen(bpy, arm, path)
    assert not path.exists()
    bpy.data.filepath = str(arm / "stage/interval.blend")
    studio_reopen.reopen(bpy, arm, path)
    assert seen == list(range(1, 97))
    assert forge.tooth_section.call_count == 2
    assert read(path) == expected


@pytest.mark.parametrize(
    "routes", [("native",), ("moving", "fixed"), ("native", "fixed", "fixed"), ("native", "tight")]
)
def test_no_unmatched_scoring(tmp_path, routes):
    with pytest.raises(ValueError):
        record.study(tmp_path, routes)


def test_rescore_preflight_preserves_original_receipts(tmp_path, monkeypatch):
    monkeypatch.setattr(record, "inspect", lambda *args: pytest.fail("unexpected replay"))
    original = tmp_path / "clock.json"
    write(original, {"wall_s": 51})
    with pytest.raises(FileExistsError):
        record.main([str(tmp_path), str(original)])
    assert read(original) == {"wall_s": 51}
    new = tmp_path / "summary.json"
    with pytest.raises(ValueError, match="Missing offline"):
        record.main([str(tmp_path), str(new), "--audits", str(tmp_path / "missing")])
    assert not new.exists()
