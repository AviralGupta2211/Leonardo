"""Synthetic Tandem deliveries and independent projection witnesses, without workers."""

import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from test_studio_run import fake_render, fake_reopen, pixels

from experiments import (
    alloy_cycles,
    duet,
    interval_run,
    lathe_schema,
    prism_crop,
    prism_cycles,
    rapidbuild,
    stream_sink,
    studio_record,
    studio_run,
    tandem_reopen,
    window_record,
    window_run,
)
from experiments import tandem_record as record
from experiments import tandem_run as run
from experiments.halo_run import digest, write
from experiments.lathe_record import read

FRAMES = list(range(1, 97))


@pytest.mark.parametrize("shot", ["original", "edit"])
def test_full_prism_job_and_recipe(tmp_path, shot):
    args = run.options(tmp_path, Path("test-blender"))
    assert (args.stage, args.dest, args.blender) == (
        tmp_path / "stage",
        tmp_path / "movie",
        "test-blender",
    )
    source = {"shot": shot, "project": "saved", "parent": "fresh"}
    assert prism_crop.make_job(source, args) == {
        **source,
        "mode": "interval",
        "support": "prism",
        "frames": FRAMES,
        "size": [1920, 1080],
        "seed": 37,
        "samples": 8,
        "adaptive": 0.05,
        "transport": "tga",
        "grid": 32,
        "margin": 24,
        "context": 40,
        "runs": 2,
        "save_png": False,
        "movie": True,
    }
    kernels = run.recipe()
    for name in (
        "tandem_run",
        "duet",
        "stream_sink",
        "prism_crop",
        "prism_cycles",
        "prism_support",
        "window_film",
        "window_run",
        "window_plan",
        "studio_run",
    ):
        assert kernels[name] == digest(Path(run.__file__).with_name(name + ".py"))
    assert studio_run.ROUTES == ("native", "fixed", "moving", "interval")


@pytest.mark.parametrize("failure", [None, "verify", "inputs"])
def test_private_duet_and_stream_rollback(tmp_path, monkeypatch, failure):
    args = run.options(tmp_path, "unused")
    project = args.stage / "interval.blend"
    hashes = [str(f) for f in FRAMES]
    calls = []
    original_encode = stream_sink.encode

    def unchanged():
        assert prism_crop.stream_sink is window_run.stream_sink is stream_sink
        assert stream_sink.encode is original_encode
        assert stream_sink._verify is serial

    def produce(command, dest, scratch, job, result):
        unchanged()
        assert Path(prism_cycles.__file__).resolve() in command
        geometry = [[0, 0, 1920, 1080]] * 96
        write(dest / "plan.json", prism_cycles.schedule(job, geometry))
        write(dest / "worker.json", {})
        result.update(
            job=job,
            geometry=geometry,
            plan_sha256=digest(dest / "plan.json"),
            worker_sha256=digest(dest / "worker.json"),
            writes=[{"rgb_sha256": h} for h in hashes],
        )
        yield from FRAMES

    def stream(frames, path, size):
        assert list(frames) == FRAMES
        path.write_bytes(b"stub")
        return hashes

    def serial(path, size, rgb):
        unchanged()
        calls.append("stream")
        return {"decoded_rgb_sha256": rgb}

    def concurrent(path, size, rgb, *, tuning):
        unchanged()
        calls.append("duet")
        assert size == (1920, 1080) and rgb == hashes
        if failure == "verify":
            raise ValueError("bad decode")
        if failure == "inputs":
            (args.dest / "worker.json").write_text("changed")
        return {"decoded_rgb_sha256": rgb}

    monkeypatch.setattr(window_run, "inputs", lambda path: (project, {"shot": "edit"}))
    monkeypatch.setattr(window_run, "produce", produce)
    monkeypatch.setattr(stream_sink, "_stream", stream)
    monkeypatch.setattr(stream_sink, "_verify", serial)
    monkeypatch.setattr(duet, "verify", concurrent)
    if failure:
        with pytest.raises(ValueError, match="bad decode|Changed delivery inputs"):
            run.render(args)
        assert not (args.dest / "movie.mp4").exists()
        assert not (args.dest / "result.json").exists()
    else:
        assert run.render(args)["sink"]["decoded_rgb_sha256"] == hashes
    unchanged()
    args.dest = tmp_path / "plain-prism"
    prism_crop.render(args)
    assert calls == ["duet", "stream"]


@pytest.fixture
def arm(tmp_path):
    path = tmp_path / "trial/tandem-edit"
    path.mkdir(parents=True)
    return path


@pytest.fixture
def delivery(arm, monkeypatch):
    """Use Studio's synthetic poses and tiny pixel hashes with a Prism job."""
    plan = {
        "module": 0.1,
        "wheels": [
            {"id": "driver", "teeth": 20, "phase": 0, "omega": 2, "center": [-1, 0]},
            {"id": "output", "teeth": 20, "phase": 0.1, "omega": -2, "center": [1, 0]},
        ],
    }
    design, stage = arm / "design", arm / "stage"
    design.mkdir()
    stage.mkdir()
    write(design / "edit.json", plan)
    parent = design / "edit.blend"
    parent.write_bytes(b"parent")
    build = {"sha256": {"design/edit.blend": digest(parent)}, "timing": {}}
    write(design / "edit-receipt.json", build)
    project = stage / "interval.blend"
    project.write_bytes(b"stage")
    saved = {
        "job": {
            "shot": "edit",
            "project": digest(parent),
            "mode": "build",
            "audit_sha256": "forge",
        },
        "job_sha256": "stage-job",
        "worker_sha256": "stage-worker",
        "derived": digest(project),
        "blender": "4.5.18 LTS",
    }
    write(stage / "result.json", saved)
    source = {
        "shot": "edit",
        "parent": digest(parent),
        "project": digest(project),
        "scene_sha256": digest(design / "edit.json"),
        "build_sha256": digest(stage / "result.json"),
    }
    monkeypatch.setattr(run.dispatch_run, "plan", lambda shot: ({"shot": shot}, b"plan"))
    monkeypatch.setattr(rapidbuild, "build", Mock(return_value=build))
    monkeypatch.setattr(interval_run, "build", Mock(return_value=saved))
    monkeypatch.setattr(window_run, "inputs", lambda path: (project, source))
    monkeypatch.setattr(studio_record, "check_build", lambda *args: (plan, build, saved, {}))
    monkeypatch.setattr(studio_record, "check_clock", Mock())
    verify = Mock(side_effect=lambda path, size, rgb: {"decoded_rgb_sha256": rgb})
    monkeypatch.setattr(stream_sink, "_verify", verify)

    def deliver(change=None):
        def render(args):
            job = prism_crop.make_job(source, args)
            with monkeypatch.context() as local:
                local.setattr(window_run, "make_job", lambda *_: job)
                data = fake_render(args)
            data["geometry"] = [[0, 0, 1920, 1080] for _ in FRAMES]
            if change:
                change(data)
            worker = args.dest / "worker.json"
            worker.write_text(json.dumps(dict(read(worker), geometry=data["geometry"])))
            data["worker_sha256"] = digest(worker)
            (args.dest / "result.json").write_text(json.dumps(data))
            return data

        monkeypatch.setattr(run, "render", render)
        run.deliver("edit", Path("unused"), arm)
        write(arm / "clock.json", {"receipt": digest(arm / "delivery.json")})
        return verify

    return deliver


@pytest.mark.parametrize(
    "bad,expected",
    [
        ("short", "Incomplete"),
        ("duplicate", "repeated"),
        ("decode", "decoded_rgb_sha256"),
        ("job", "job"),
        ("archive", "movie_sha256"),
        ("parent", "Forge product"),
        ("build", "Changed build receipt"),
        ("stage", "Changed stage receipt"),
    ],
)
def test_no_receipt_for_inconsistent_delivery(delivery, arm, bad, expected):
    def corrupt(movie):
        rows = movie["writes"]
        if bad == "short":
            rows.pop()
        elif bad == "duplicate":
            rows[-1]["rgb_sha256"] = rows[0]["rgb_sha256"]
        elif bad == "decode":
            movie["sink"]["decoded_rgb_sha256"] = list(reversed(movie["sink"]["rgb_sha256"]))
        elif bad == "job":
            movie["job"]["context"] += 1
        elif bad == "archive":
            movie["sink"]["movie_sha256"] = "unrelated"
        elif bad == "parent":
            (arm / "design/edit.blend").write_bytes(b"replaced")
        elif bad == "build":
            (arm / "design/edit-receipt.json").write_text("{}")
        else:
            (arm / "stage/result.json").write_text("{}")

    with pytest.raises(ValueError, match=expected):
        delivery(corrupt)
    assert not (arm / "delivery.json").exists()


def test_stream_reverification_and_kernel_binding(delivery, arm):
    verify = delivery()
    rapidbuild.build.assert_called_once_with(
        arm, "edit", b"plan", "hero", Path("unused"), export=False
    )
    movie, row, identity = record.inspect(arm, "edit")
    verify.assert_called_once_with(
        arm / "movie/movie.mp4", (1920, 1080), movie["sink"]["rgb_sha256"]
    )
    assert row["route"] == "tandem" and identity["frames"] == FRAMES
    studio_record.check_clock.assert_called_once()
    verify.side_effect = None
    verify.return_value = {"decoded_rgb_sha256": []}
    with pytest.raises(ValueError, match="Changed movie verification"):
        record.inspect(arm, "edit")
    path = arm / "delivery.json"
    data = read(path)
    data["kernels"]["duet"] = "stale"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="receipt"):
        record.inspect(arm, "edit")
    (arm / "clock.json").write_text(json.dumps({"receipt": digest(path)}))
    with pytest.raises(ValueError, match="kernels"):
        record.inspect(arm, "edit")


def test_existing_destination_is_preserved(arm, monkeypatch):
    monkeypatch.setattr(run, "timed", lambda *_: pytest.fail("reused a delivery directory"))
    write(arm / "clock.json", {"receipt": "prior"})
    with pytest.raises(FileExistsError):
        run.main(["edit", "unused", str(arm)])
    assert read(arm / "clock.json") == {"receipt": "prior"}


def reopen(monkeypatch, root, folder, *, replace=False):
    """Supply only the scene and standalone imports used by the reopen script."""
    seen = []
    cache = object()
    scene = NS(frame_set=seen.append)
    bpy = NS(context=NS(scene=scene, evaluated_depsgraph_get=lambda: seen[-1]))

    def boxes(context, arm, path):
        assert context is bpy and arm == root and not seen
        write(path, fake_reopen(arm))

    def mesh(current, graph, size, shared):
        assert current is scene and graph == seen[-1] and shared is cache
        assert size == [1920, 1080]
        if replace and graph == 96:
            (root / "stage/interval.blend").write_bytes(b"replacement")
        return graph % 15, 0, 1920, 1080

    with monkeypatch.context() as local:
        local.setattr(sys, "path", sys.path.copy())
        local.setitem(sys.modules, "studio_reopen", NS(reopen=boxes))
        local.setitem(sys.modules, "prism_support", NS(MeshCache=lambda: cache, support=mesh))
        local.setitem(sys.modules, "alloy_cycles", alloy_cycles)
        local.setitem(sys.modules, "lathe_schema", lathe_schema)
        tandem_reopen.run(bpy, root, folder / "report.json", folder / "support.json")
    assert seen == FRAMES


def test_replaced_stage_cannot_publish_support(delivery, arm, monkeypatch):
    delivery()
    with pytest.raises(ValueError, match="Changed project"):
        reopen(monkeypatch, arm, arm, replace=True)
    assert not (arm / "support.json").exists()


@pytest.fixture
def audit(delivery, arm, monkeypatch):
    def projected(movie):
        for f, box in enumerate(movie["geometry"], 1):
            box[0] = f % 15

    delivery(projected)
    movie, row, _ = record.inspect(arm, "edit")
    folder = arm.parent.parent / "trial-audits" / arm.name
    folder.mkdir(parents=True)
    reopen(monkeypatch, arm, folder)
    reference = read(folder / "report.json")
    reference["stage"]["parent"] = "independent-native-save"
    for frame in reference["frames"]:
        frame["rgb_sha256"] = "native-" + str(frame["frame"])
    return arm, row, movie, folder, reference


def test_mesh_replay_is_separate_from_native_boxes(audit):
    _, _, movie, folder, reference = audit
    assert reference["frames"][0]["bound"] != movie["geometry"][0]
    assert record.check_report(*audit) == {
        "report_sha256": digest(folder / "report.json"),
        "support_sha256": digest(folder / "support.json"),
    }


@pytest.mark.parametrize("field", ["geometry", "report", "script"])
def test_mesh_witness_must_bind_every_projection_and_report(audit, field):
    path = audit[3] / "support.json"
    support = read(path)
    if field == "geometry":
        support[field][-1][0] += 1
    else:
        support[field] = "other"
    path.write_text(json.dumps(support))
    with pytest.raises(ValueError, match=field):
        record.check_report(*audit)


@pytest.mark.parametrize(
    "bad,expected",
    [
        ("binding", "binding"),
        ("stage", "stage"),
        ("clock", "delivery"),
        ("pixel", "rgb_sha256"),
        ("bound", "poses or support"),
        ("camera", "poses or support"),
        ("shared", "output angle"),
    ],
)
def test_rehashed_report_cannot_hide_motion_or_receipt_changes(audit, bad, expected):
    _, row, _, folder, reference = audit
    path = folder / "report.json"
    report = read(path)
    frame = report["frames"][47]
    if bad == "binding":
        report["binding"]["movie_receipt"] = "other"
    elif bad == "stage":
        report["stage"]["fps"][0] = 25
    elif bad == "clock":
        row["clock"]["receipt"] = "unrelated"
    elif bad == "pixel":
        frame["rgb_sha256"] = "different"
    elif bad == "bound":
        frame["bound"][2] -= 1
    elif bad == "camera":
        frame["camera"][0][0] += 1e-8
    else:
        # Matching native and candidate transforms are insufficient by themselves.
        for data in (reference, report):
            data["frames"][47]["wheels"]["output"]["angle"] += 0.01
    path.write_text(json.dumps(report))
    support = folder / "support.json"
    support.write_text(json.dumps(dict(read(support), report=digest(path))))
    with pytest.raises(ValueError, match=expected):
        record.check_report(*audit)


@pytest.mark.parametrize("count", [0, 95, 97])
def test_matching_incomplete_or_extra_motion_rejected(count):
    frames = [{"frame": f} for f in range(1, count + 1)]
    with pytest.raises(ValueError, match="poses or support"):
        record.exact_motion(frames, deepcopy(frames))


@pytest.mark.parametrize("change", ["quality", "parent", "audit", "archive"])
def test_comparison_preserves_defects_and_rechecks_evidence(audit, monkeypatch, tmp_path, change):
    arm, row, movie, folder, reference = audit
    studio = tmp_path / "studio"
    native = studio / "native-edit"
    (native / "movie").mkdir(parents=True)
    archive = native / "movie/movie.mp4"
    archive.write_bytes(b"native")
    report = tmp_path / "studio-audits/native-edit/report.json"
    report.parent.mkdir(parents=True)
    write(report, reference)
    control = deepcopy(movie)
    control["sink"]["movie_sha256"] = digest(archive)
    control["writes"][47]["rgb_sha256"] = hashlib.sha256(pixels(250)).hexdigest()
    identity = dict(record.inspect(arm, "edit")[2], motion_sha256="native-motion")
    baseline = {
        "shot": "edit",
        "route": "native",
        "movie": digest(archive),
        "clock": {"receipt": "delivery", "wall_s": 30},
        "parent": row["parent"] if change == "parent" else reference["stage"]["parent"],
        "project": "native-stage",
        "build_receipt": "build",
        "stage_receipt": "stage",
        "movie_receipt": "movie",
        "offline_audit_receipt": "audit",
        "offline_audit": {"report_sha256": digest(report)},
        "stage": {
            "job": {"audit_sha256": "native-forge"},
            "job_sha256": "job",
            "worker_sha256": "worker",
        },
        "window": {"job_sha256": "render", "worker_sha256": "render-worker"},
    }
    controls = {"identity": identity, "arms": [baseline]}
    monkeypatch.setattr(studio_record, "audited", Mock(return_value=(control, baseline, identity)))
    monkeypatch.setattr(window_record, "SIZE", (16, 16))

    def decode(path, sink):
        for f in FRAMES:
            yield pixels(250 if path == archive and f == 48 else f)

    def recheck(path, *args):
        if path == arm and change == "audit":
            support = folder / "support.json"
            support.write_text(support.read_text() + " ")
        if path == native and change == "archive":
            archive.write_bytes(b"changed")

    monkeypatch.setattr(window_record.stream_record, "decode", decode)
    monkeypatch.setattr(studio_record, "recheck", recheck)
    if change == "quality":
        result = record.compare(studio, arm.parent, "edit", controls)
        assert result["controls_s"] == {"native": 30}
        assert not result["quality"]["passed"]
        assert result["max_rgb_code_error"] == 202
        assert "max_temporal_mae" in result["quality"]["defects"]
    else:
        expected = {
            "parent": "Reused parent",
            "audit": "Changed audit",
            "archive": "Changed archive",
        }
        with pytest.raises(ValueError, match=expected[change]):
            record.compare(studio, arm.parent, "edit", controls)


def test_repeat_requires_matching_hulls_windows_and_passing_pairs():
    from experiments.tandem_repeat import pair

    base = {
        "quality": {"passed": True},
        "window": {"rects": [[1, 2, 3, 4]], "geometry": [[1, 2, 3, 4]]},
        "clock": {"wall_s": 4},
    }
    alt = {**base, "clock": {"wall_s": 3}}
    assert pair(base, alt, base, base) == [1, 4 / 3]
    for path, value in [
        (("window", "rects"), []),
        (("window", "geometry"), []),
        (("quality", "passed"), False),
    ]:
        altered = deepcopy(alt)
        altered[path[0]][path[1]] = value
        with pytest.raises(ValueError):
            pair(base, altered, base, base)


@pytest.mark.parametrize(
    "name",
    [
        "alloy_cycles",
        "window_cycles",
        "rescue_cycles",
        "cards_movie",
        "lumen_bounds",
        "interval_film",
        "lathe_oidn",
    ],
)
def test_dependency_mutation_changes_recipe(monkeypatch, name):
    before = run.recipe()
    actual = run.digest
    monkeypatch.setattr(run, "digest", lambda p: "different" if p.stem == name else actual(p))
    after = run.recipe()
    assert {k for k in before if after[k] != before[k]} == {name}
