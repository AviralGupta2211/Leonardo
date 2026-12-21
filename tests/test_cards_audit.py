"""Synthetic depsgraph observations for the offline card audit. No Blender."""

import hashlib
import io
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from experiments import cards_audit as audit

PRIVATE = "/private/artist-name"
PLATE = "plate:" + PRIVATE


@pytest.fixture
def source():
    return {
        "name": "private title",
        "camera": [[0, 0, 10], [1, 0.5, 12]],
        "light": [[-1, -1, 7, 2, 1, 12], [2, 0, 8, 1, 3, 24]],
        "ground": "#FFFFFF",
        "layers": [
            {
                "id": PRIVATE,
                "motion": [[0, 0.5, 1, 2, 1], [1, -0.5, 2, 3, 2]],
                "color": "#800a00",
                "pattern": 0,
            }
        ],
    }


def observation(frame):
    # Hand-expanded tracks, starting at the top right vertex in world XY.
    t = (frame - 1) / 95
    s = t * t * (3 - 2 * t)
    camera = (s, -0.5 * s, 10 + 2 * s)

    def quad(x, y, z, width, height, albedo=None):
        a, b = width / 2, height / 2
        points = [(x + a, y + b, z), (x - a, y + b, z), (x - a, y - b, z), (x + a, y - b, z)]
        if albedo is None:
            points.reverse()
        scale = 45 / (36 * (camera[2] - z))
        result = {
            "world": points,
            "normal": (0, 0, -1 if albedo is None else 1),
            "projected": [
                (0.5 + (u - camera[0]) * scale, 0.5 + (v - camera[1]) * scale * 16 / 9)
                for u, v, _ in points
            ],
            "visible_camera": albedo is not None,
        }
        if albedo is None:
            result["radiance"] = (12 + 12 * s,) * 3
        else:
            result.update(albedo=albedo, fill=tuple(c * 0.34 for c in albedo))
        return result

    return {
        "frame": frame,
        "camera": camera,
        "planes": {
            "ground": quad(0, 0, 0, 100, 100, (1, 1, 1)),
            "emitter": quad(3 * s - 1, 1 - s, 7 + s, 2 - s, 1 + 2 * s),
            PLATE: quad(s, s - 0.5, 1 + s, 2 + s, 1 + s, (0.2158605001, 0.0030352698, 0)),
        },
    }


@pytest.fixture
def rows():
    return [observation(f) for f in range(1, 97)]


def public(report):
    text = json.dumps(report, allow_nan=False)
    assert PRIVATE not in text and "private title" not in text


def test_complete_take(source, rows):
    result = audit.validate(source, iter(rows))
    assert result["passed"], result["failures"]
    assert result["frames_checked"] == 96 and result["plate_count"] == 1
    for metric in audit.TOLERANCES:
        assert result[f"max_{metric}_error"] < 1e-9
    public(result)


@pytest.mark.parametrize(
    "name, field, value, reason",
    [
        ("ground", "normal", (0, 0, -1), "normal"),
        ("ground", "visible_camera", False, "camera visibility"),
        ("ground", "fill", (0.34, 0.34, 0), "color"),
        ("emitter", "normal", (0, 0, 1), "normal"),
        ("emitter", "visible_camera", True, "camera visibility"),
        ("emitter", "radiance", (12, 12, 12), "radiance"),
        ("emitter", "radiance", (1, math.nan, 1), "invalid measurement"),
        (PLATE, "visible_camera", False, "camera visibility"),
        (PLATE, "normal", (0.1, 0, 1), "normal"),
        (PLATE, "world", [], "corner count"),
        (PLATE, "albedo", (128 / 255, 10 / 255, 0), "color"),
        (PLATE, "fill", (0, 0, 0), "color"),
    ],
)
def test_bad_middle_frame(source, rows, name, field, value, reason):
    rows[34]["planes"][name][field] = value
    report = audit.validate(source, rows)
    assert not report["passed"] and report["frames_checked"] == 34
    assert "frame 35" in report["failures"][0] and reason in report["failures"][0]
    public(report)


@pytest.mark.parametrize("plane", ["emitter", PLATE, "ground"])
def test_match_actual_corners_not_bounds(source, rows, plane):
    face = rows[-1]["planes"][plane]
    face["world"][1] = face["world"][0]
    report = audit.validate(source, rows)
    assert not report["passed"] and "world" in report["failures"][0]
    public(report)


def test_projected_vertex_pairing(source, rows):
    points = rows[1]["planes"][PLATE]["projected"]
    points[1], points[2] = points[2], points[1]
    report = audit.validate(source, rows)
    assert report["failures"] == ["frame 2 plate 1 projection"]
    public(report)


def test_camera_and_projection_conventions(source, rows):
    assert audit.project((2, -1, 13), (6, 1.25, 3)) == (1, 1)
    assert audit.sample(source["light"], 96) == (2, 0, 8, 1, 3, 24)
    rows[19]["camera"] = (0.2, -0.1, 10.4)  # linear interpolation
    assert audit.validate(source, rows)["failures"] == ["frame 20 camera position"]


def test_coverage_and_private_diagnostics(source, rows):
    for bad in [rows[:-1], rows[::-1], rows + rows[:1], [None], [{"frame": True}]]:
        assert not audit.validate(source, bad)["passed"]
    rows[0]["planes"][PRIVATE] = rows[0]["planes"].pop(PLATE)
    result = audit.validate(source, rows)
    assert not result["passed"]
    public(result)
    source["layers"][0]["pattern"] = 1
    assert "solid colors" in audit.validate(source, rows)["failures"][0]


def test_measurement_exception_is_sanitized(source):
    def broken():
        yield observation(1)
        raise RuntimeError(PRIVATE)

    report = audit.validate(source, broken())
    assert not report["passed"] and report["frames_checked"] == 1
    public(report)


def test_product_of_emission_inputs_and_opaque_receiver():
    def socket(value):
        return NS(is_linked=False, default_value=value)

    emission = NS(type="EMISSION", inputs={"Color": socket((3, 3, 3, 1)), "Strength": socket(4)})
    assert audit.measure_material(emission, True)["radiance"] == (12, 12, 12)
    with pytest.raises(audit.AuditError, match="opaque"):
        audit.measure_material(NS(type="BSDF_TRANSPARENT"), False)


def test_every_transform_key_must_be_linear():
    curves = [
        NS(
            data_path=path,
            array_index=i,
            mute=False,
            keyframe_points=[NS(co=(f, 0), interpolation="LINEAR") for f in range(1, 97)],
        )
        for path in ("location", "scale")
        for i in range(3)
    ]
    obj = NS(type="MESH", animation_data=NS(action=NS(fcurves=curves)))
    audit.check_keys(obj)
    curves[5].keyframe_points[52].interpolation = "BEZIER"
    with pytest.raises(audit.AuditError, match="linear keys"):
        audit.check_keys(obj)
    curves.pop()
    with pytest.raises(audit.AuditError, match="missing transform"):
        audit.check_keys(obj)


def test_settings():
    render = NS(
        fps=24,
        fps_base=1,
        frame_map_old=100,
        frame_map_new=100,
        engine="CYCLES",
        use_motion_blur=False,
        resolution_x=640,
        resolution_y=360,
        resolution_percentage=100,
        pixel_aspect_x=1,
        pixel_aspect_y=1,
        use_border=False,
        dither_intensity=0,
        image_settings=NS(file_format="PNG", color_mode="RGB", color_depth="8"),
    )
    view = NS(view_transform="Standard", look="None", exposure=0, gamma=1, use_curve_mapping=False)
    cycles = NS(
        use_denoising=False,
        use_adaptive_sampling=False,
        max_bounces=0,
        pixel_filter_type="BOX",
        filter_width=1,
    )
    scene = NS(
        frame_start=1,
        frame_end=96,
        frame_step=1,
        render=render,
        cycles=cycles,
        view_settings=view,
        display_settings=NS(display_device="sRGB"),
        use_nodes=False,
    )
    audit.check_settings(scene)
    for owner, field, value in [
        (render, "fps_base", 1.001),
        (render, "use_motion_blur", True),
        (render, "resolution_y", 361),
        (cycles, "use_denoising", True),
        (cycles, "use_adaptive_sampling", True),
        (cycles, "pixel_filter_type", "GAUSSIAN"),
        (cycles, "filter_width", 1.5),
        (view, "view_transform", "AgX"),
    ]:
        old = getattr(owner, field)
        setattr(owner, field, value)
        with pytest.raises(audit.AuditError):
            audit.check_settings(scene)
        setattr(owner, field, old)


def test_evaluated_emitter_replaces_original():
    inputs = {
        "Color": NS(is_linked=False, default_value=(1, 1, 1, 1)),
        "Strength": NS(is_linked=False, default_value=23.5),
    }
    shader = NS(type="EMISSION", inputs=inputs, mute=False)
    link = NS(is_valid=True, is_muted=False, from_node=shader)
    output = NS(mute=False, inputs={"Volume": NS(is_linked=False), "Surface": NS(links=[link])})
    evaluated = NS(
        node_tree=NS(get_output_node=lambda engine: output if engine == "CYCLES" else None)
    )
    material = NS(use_nodes=True, original=NS(evaluated_get=lambda graph: evaluated))
    node = audit.surface(material, object())
    assert audit.measure_material(node, True)["radiance"] == (23.5,) * 3
    link.is_muted = True
    with pytest.raises(audit.AuditError, match="inactive"):
        audit.surface(material, object())


def test_report_contract_in_memory(monkeypatch, source, rows):
    raw = json.dumps(source).encode()
    files = {"input.json": raw, "shot.blend": b"saved data"}

    class Report(io.StringIO):
        def close(self):
            files["report.json"] = self.getvalue()
            super().close()

    def open_file(path, mode="r", **kwargs):
        if path.name == "report.json":
            assert mode == "x"
            if path.name in files:
                raise FileExistsError
            return Report()
        data = files[path.name]
        return io.BytesIO(data) if mode == "rb" else io.StringIO(data.decode())

    monkeypatch.setitem(sys.modules, "bpy", NS(data=NS(filepath="shot.blend")))
    monkeypatch.setattr(sys, "argv", ["blender", "--", "input.json", "report.json"])

    def measured(digest, modes):
        modes.add(True)
        return iter(rows)

    monkeypatch.setattr(audit, "measurements", measured)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", open_file)
        audit.main()
        with pytest.raises(FileExistsError):
            audit.main()
        report = json.loads(files.pop("report.json"))
        rows.pop()
        with pytest.raises(RuntimeError, match="audit failed"):
            audit.main()
    assert report["passed"]
    assert report["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert report["blend_sha256"] == hashlib.sha256(files["shot.blend"]).hexdigest()
    public(report)
    failure = json.loads(files["report.json"])
    assert not failure["passed"] and failure["frames_checked"] == 95
    public(failure)
