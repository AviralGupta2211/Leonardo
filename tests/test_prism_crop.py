"""Small CPU oracles. No renderer, external processes or development assets."""

import math
from array import array
from itertools import product
from random import Random
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from experiments import prism_crop, prism_cycles, window_plan
from experiments import prism_support as support


def matrix(angle, tx=0, ty=0):
    c, s = math.cos(angle), math.sin(angle)
    return ((c, -s, 0, tx), (s, c, 0.3, ty), (0, 0, 1, 0), (0.2, -0.4, -1, 5))


def box(points):
    return list(product(*[(min(axis), max(axis)) for axis in zip(*points, strict=True)]))


def test_layer_hulls_match_all_vertices_under_perspective_and_motion():
    rng = Random(106)
    points = [(rng.uniform(-1, 1), rng.uniform(-1, 1), i % 4 / 8) for i in range(300)]
    hull = support.support_hull(points + points)
    assert len(hull) < len(points) // 3
    for f in range(96):
        angle = math.tau * f / 95
        mat = matrix(angle, 0.5 * math.sin(angle), 0.3 * math.cos(angle))
        result = support.refine([(mat, box(points), lambda: hull)], 0.1, (1920, 1080))
        u, v = [], []
        for x, y, z in points:
            w = 5 - z + 0.2 * x - 0.4 * y
            a = math.cos(angle) * x - math.sin(angle) * y + 0.5 * math.sin(angle)
            b = math.sin(angle) * x + math.cos(angle) * y + 0.3 * z + 0.3 * math.cos(angle)
            u.append(960 + 960 * a / w)
            v.append(540 - 540 * b / w)
        assert result == (
            math.floor(min(u)) - 8,
            math.floor(min(v)) - 8,
            math.ceil(max(u)) + 8,
            math.ceil(max(v)) + 8,
        )


def test_exact_turn_singleton_collinear_and_nonfinite():
    # Tiny difference lost by subtracting the same distant endpoint twice.
    points = [(-1.0, -1.0, 0), (0, -(2**-100), 0), (1, 1, 0), (0, 1, 0)]
    assert set(support.support_hull(points)) == set(points)
    line = [(i, i, 0) for i in range(8)]
    assert set(support.support_hull(line + [(0, 0, 1)])) == {line[0], line[-1], (0, 0, 1)}
    with pytest.raises(ValueError):
        support.support_hull([(math.nan, 0, 0)])


def test_cache_compares_coordinates_even_with_same_object_name_and_count():
    class Vertices(list):
        def foreach_get(self, attr, dest):
            assert attr == "co"
            dest[:] = array("f", (x for point in self for x in point))

    obj = NS(name="wheel", data=NS(vertices=Vertices([(0, 0, 0), (1, 0, 0)])))
    cache = support.MeshCache()
    hull = cache.hull(obj)
    assert cache.hull(obj) is hull
    obj.data.vertices[-1] = (2, 0, 0)
    assert (2, 0, 0) in cache.hull(obj) and cache.hull(obj) is not hull


def test_refine_skips_only_enclosed_mesh_and_keeps_disconnected_blocker():
    disk = [(math.cos(d), math.sin(d), 0) for d in (0, math.pi / 2, math.pi, 3 * math.pi / 2)]
    mat = matrix(math.pi / 4)
    size = (1920, 1080)
    plate = (mat, box(disk), lambda: disk)
    tiny = [(0, 0, 0)]
    interior = (mat, tiny, lambda: pytest.fail("should be pruned"))
    blocker = (matrix(0, 2, 1), tiny, lambda: tiny)
    base = support.refine([interior, plate], 0.1, size)
    coarse = support.projected(mat, box(disk), 0.1, size)
    assert base[0] > coarse[0] and base[1] > coarse[1]
    assert base[2] < coarse[2] and base[3] < coarse[3]
    with_blocker = support.refine([interior, blocker, plate], 0.1, size)
    assert with_blocker[2] > base[2] and with_blocker[1] < base[1]


@pytest.mark.parametrize("point", [(0, 0, 5), (0, 0, 9), (math.inf, 0, 1), (9, 0, 1)])
def test_uncertain_depth_or_edge_falls_back(point):
    points = [(0, 0, 0), point]
    assert support.refine([(matrix(0), points, lambda: points)], 0.1, (320, 180)) == (
        0,
        0,
        320,
        180,
    )


def test_closed_studio_includes_receiver_and_rejects_camera_visible_light():
    projection = MagicMock()
    projection.__matmul__.return_value.__matmul__.side_effect = lambda m: m
    camera = NS(
        is_evaluated=True,
        matrix_world=MagicMock(),
        calc_matrix_camera=lambda *a, **kw: projection,
        data=NS(type="PERSP", clip_start=0.1, clip_end=100, dof=NS(use_dof=False)),
    )
    camera.matrix_world.normalized().to_3x3().determinant.return_value = 1
    scene = NS(
        background_set=None,
        use_nodes=False,
        sequence_editor=None,
        world=NS(use_nodes=False, color=support.interval_stage.SKY),
        cycles=NS(pixel_filter_type="BOX"),
        camera=NS(evaluated_get=lambda _: camera),
        render=NS(
            use_motion_blur=False,
            use_multiview=False,
            use_freestyle=False,
            film_transparent=False,
            pixel_aspect_x=1,
            pixel_aspect_y=1,
        ),
        objects=[],
    )
    graph = NS(
        scene=scene, mode="VIEWPORT", view_layer=NS(material_override=None), object_instances=[]
    )

    def add(**kw):
        obj = NS(
            is_evaluated=True,
            hide_render=False,
            is_instancer=False,
            instance_type="NONE",
            particle_systems=[],
            **kw,
        )
        scene.objects.append(
            NS(hide_render=False, visible_get=lambda **kw: True, evaluated_get=lambda _: obj)
        )
        return obj

    key = add(type="LIGHT", visible_camera=False, data=NS(type="AREA"))
    points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
    for x in (-1.5, 1.5):
        add(
            type="MESH",
            mode="OBJECT",
            modifiers=[],
            material_slots=[],
            bound_box=box(points),
            matrix_world=matrix(0, x),
        )
    cache = NS(hull=lambda obj: points)
    size = 640, 360
    result = support.support(scene, graph, size, cache)
    assert result[0] < 240 and result[2] > 470 and result != (0, 0, *size)
    key.visible_camera = True
    with pytest.raises(ValueError, match="emitter"):
        support.support(scene, graph, size, cache)
    key.visible_camera = False
    scene.render.use_motion_blur = True
    with pytest.raises(ValueError, match="Unsupported"):
        support.support(scene, graph, size, cache)


@pytest.mark.parametrize("runs", [1, 2, 4])
def test_context_never_spends_area_or_moves_inside_support(runs):
    rng = Random(17)
    job = {
        "size": (1920, 1080),
        "mode": "interval",
        "runs": runs,
        "grid": 32,
        "margin": 24,
        "context": 40,
    }
    boxes = [
        [i * 7, 100, 780 + i * 7 + rng.randrange(200), rng.randrange(504, 948)] for i in range(96)
    ]
    base = window_plan.schedule(job, boxes)
    plan = prism_cycles.schedule(job, boxes)
    assert base["fraction"] == plan["fraction"] and plan["size_runs"] <= runs
    assert plan["bounds"] != boxes
    for raw, bounds, rect in zip(boxes, plan["bounds"], plan["rects"], strict=True):
        assert window_plan.union([bounds, raw]) == tuple(bounds)
        minimum = window_plan.aligned(bounds, job["size"], 32, 24)
        assert window_plan.union([minimum, rect]) == tuple(rect)
    boxes[56] = [0, 0, *job["size"]]
    assert prism_cycles.schedule(job, boxes)["rects"][56] == boxes[56]


def test_context_is_maximal_for_each_axis():
    for lo, hi, limit, allocated in [
        (25, 600, 1080, 664),
        (129, 940, 1920, 896),
        (0, 94, 640, 160),
    ]:
        start, end = prism_cycles._expand(lo, hi, limit, allocated, 32, 24, 64)
        feasible = [
            k
            for k in range(41)
            if any(
                x <= max(0, lo - 24 - k) and x + allocated >= min(limit, hi + 24 + k)
                for x in range(0, limit - allocated + 1, 32)
            )
        ]
        assert (start, end) == (max(0, lo - max(feasible)), min(limit, hi + max(feasible)))


def test_cli_is_matched():
    args = prism_crop.arguments(["stage", "dest"])
    assert (args.samples, args.height, args.transport, args.seed, args.adaptive) == (
        8,
        1080,
        "tga",
        37,
        0.05,
    )
    assert args.frames == "pilot" and args.runs == 2 and args.margin == 24
    with pytest.raises(ValueError):
        prism_crop.arguments(["stage", "dest", "--margin", "15"])


@pytest.mark.parametrize("frames", ["pilot", "full"])
def test_synthetic_delivery_and_replay(frames, tmp_path, monkeypatch):
    """Exercise the real producer, guards and receipts using tiny fake TGA files."""
    import hashlib
    from contextlib import nullcontext, redirect_stdout
    from io import BytesIO, StringIO
    from pathlib import Path

    from PIL import Image
    from test_window_run import _box, _scene, _stage

    run = prism_crop.window_run
    dest = tmp_path / "out"
    project = _stage(tmp_path / "stage")
    args = prism_crop.arguments([str(project), str(dest), "--frames", frames])
    args.height = 90
    queried, written = [], []

    def fake_support(scene, graph, size, cache):
        queried.append(scene.frame)
        return _box(scene.frame, size)

    def fake_state(scene):
        return {
            "eye": [scene.frame, 0, 1],
            "key": [0, 0, 1, 100 + scene.frame],
            "angle": scene.frame,
        }

    def spawn(cmd, **kwargs):
        assert Path(cmd[-3]).name == "prism_cycles.py"
        job = run.read(Path(cmd[-1]))
        bpy = _scene(project)
        scene = bpy.context.scene

        def draw(*, write_still):
            assert write_still and scene.cycles.samples == 8
            assert scene.render.image_settings.file_format == "TARGA_RAW"
            rect = run.read(dest / "plan.json")["rects"][scene.frame - 1]
            image = Image.new("RGB", window_plan.dimensions(rect), run.window_film.SKY)
            x, y = _box(scene.frame, job["size"])[:2]
            image.putpixel((x - rect[0], y - rect[1]), (255, 0, scene.frame))
            image.save(scene.render.filepath)
            written.append(scene.frame)
            return {"FINISHED"}

        bpy.ops = NS(render=NS(render=draw))
        log = StringIO()
        with redirect_stdout(log):
            prism_cycles.render(bpy, job)
        return nullcontext(NS(stdout=BytesIO(log.getvalue().encode()), pid=1, returncode=None))

    def encode(source, movie, size, validate):
        start = run.perf_counter()
        hashes = [hashlib.sha256(pixels).hexdigest() for pixels in source]
        assert len(set(hashes)) == 96 and size == (160, 90)
        validate()
        movie.write_bytes(b"mock")
        encoded = run.perf_counter()
        movie_digest = run.digest(movie)
        verified = run.perf_counter()
        return {
            "rgb_sha256": hashes,
            "decoded_rgb_sha256": hashes,
            "movie_bytes": 4,
            "movie_sha256": movie_digest,
            "encode_s": encoded - start,
            "verify_s": verified - encoded,
            "wall_s": verified - start,
        }

    monkeypatch.setattr(support, "support", fake_support)
    monkeypatch.setattr(prism_cycles.interval_stage, "state", fake_state)
    monkeypatch.setattr(run.subprocess, "Popen", spawn)
    usage = NS(ru_utime=0, ru_stime=0, ru_maxrss=0)
    monkeypatch.setattr(run.os, "wait4", lambda pid, flags: (pid, 0, usage))
    monkeypatch.setattr(run.stream_sink, "encode", encode)
    result = prism_crop.render(args)
    assert queried == list(window_plan.FRAMES)
    assert written == list(window_plan.FRAMES if frames == "full" else window_plan.PILOT)
    assert result == prism_crop.checked(project, dest)
    assert result["trim"] == 8
    result["geometry"][47] = [0, 0, 160, 90]
    with pytest.raises(ValueError, match="Inconsistent Prism plan"):
        prism_crop.verify_plan(dest, result)


def test_check_only_measures_native_pose_matches(monkeypatch, capsys):
    import json

    from PIL import Image

    from experiments import window_record

    args = ["stage", "candidate", "--check-against", "native"]
    job = prism_crop.make_job({}, prism_crop.arguments(args))
    candidate = {
        "job": job,
        "settings": {},
        "unique_rgb": 3,
        "wall_s": 1,
        "fraction": 0.3,
        "plan_s": 0.1,
    }
    control = {**candidate, "job": {**job, "mode": "native"}}

    def verified(folder, data):
        for f in window_plan.PILOT:
            row = {"frame": f, "rect": [0, 0, 32, 32], "pose": f, "rgb_sha256": folder.name}
            yield row, Image.new("RGB", (32, 32), (f, 0, int(data is candidate)))

    monkeypatch.setattr(prism_crop, "render", lambda *_: pytest.fail("unexpected render"))
    monkeypatch.setattr(prism_crop.window_run, "checked", lambda *a: control)
    monkeypatch.setattr(prism_crop, "checked", lambda *a: candidate)
    monkeypatch.setattr(window_record, "verified", verified)
    monkeypatch.setattr(window_record, "costs", lambda *_: None)
    prism_crop.main(args)
    evidence = json.loads(capsys.readouterr().out)
    assert evidence["max_rgb_code_error"] == 1 and len(evidence["probes"]) == 3
    control["job"]["seed"] += 1
    with pytest.raises(ValueError, match="Unmatched seed"):
        prism_crop.main(args)


@pytest.mark.parametrize("key,value", [("runs", 2), ("support", "prism")])
def test_cpu_control_requires_exact_window_job(monkeypatch, tmp_path, key, value):
    from experiments import prism_study, window_record, window_run

    root = tmp_path / "window2/original-interval"
    root.mkdir(parents=True)
    (root / "result.json").write_bytes(b"{}")
    monkeypatch.setattr(prism_study, "DELIVERY", tmp_path)
    source = {"shot": "original"}
    args = window_run.parser().parse_args(
        ["stage", str(root), "interval", "--transport", "tga", "--frames", "full"]
    )
    job = window_run.make_job(source, args)
    assert job["runs"] == 4 and "support" not in job
    job[key] = value
    monkeypatch.setattr(window_run, "inputs", lambda *_: (None, source))
    monkeypatch.setattr(window_run, "checked", lambda *_: {"job": job, "unique_rgb": 96})
    monkeypatch.setattr(window_record, "costs", lambda *_: None)
    with pytest.raises(ValueError, match="Mismatched job"):
        prism_study.control(tmp_path, source, "original", 2, "interval")
