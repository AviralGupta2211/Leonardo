"""Synthetic Lathe shots only. Set LATHE_BLENDER to exercise Blender 4.5 in background."""

import hashlib
import importlib.util
import json
import math
import os
import subprocess
from collections import Counter
from operator import setitem
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "experiments" / "lathe_blend.py"
spec = importlib.util.spec_from_file_location("lathe_blend", SCRIPT)
lathe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lathe)


def shot():
    # A shallow cone, nearly parallel bands, an axis run, and a pointed tip.
    cap = [[0, 0], [1, 0], [1, 0.1], [0.97, 0.13], [0, 0.14], [0, 0.07]]
    sleeve = [[0.4, 1], [0.4, 0], [0.6, 0], [0.6255, 0.5], [0.65, 1]]
    tip = [[0.4, 0], [0, 0.8], [0, 0]]
    materials = {}
    bodies = []
    for i, profile in enumerate((cap, sleeve, tip, cap)):
        name = f"Surface{i}"
        materials[name] = {
            "base": [0.03, 0.18, 0.33],
            "metal": i / 3,
            "rough": 0.1 + i * 0.15,
            "finish": i,
        }
        poses = []
        for k in range(96):
            angle = math.pi * k / 95
            sign = (-1) ** k
            poses.append(
                [i * 2.6 - 4, k / 100, 0, sign * math.cos(angle), 0, sign * math.sin(angle), 0]
            )
        bodies.append({"id": f"Body{i}", "material": name, "profile": profile, "poses": poses})
    bodies[3]["id"] = "Camera"
    bodies[3]["material"] = "Emitter:Key"
    materials["Emitter:Key"] = materials.pop("Surface3")
    return {
        "version": 1,
        "name": "synthetic private shot",
        "objects": bodies,
        "materials": materials,
        "camera": [[k / 100, -10, 4, 0.1, 0, 0.25, 42 - k / 10] for k in range(96)],
        "lights": [
            {
                "id": "Key",
                "radius": 1.3,
                "poses": [[-4, -3, 6 + k / 100, 8 + k / 4, 12, 23] for k in range(96)],
            },
            {
                "id": "Rim",
                "radius": 0.25,
                "poses": [[7, 4, 4, 1, k / 96, 96 - k] for k in range(96)],
            },
        ],
    }


def test_prepare():
    data = shot()
    assert lathe.prepare(json.dumps(data)) == data
    with pytest.raises(ValueError, match="duplicate"):
        lathe.prepare('{"version":1,' + json.dumps(data)[1:])
    assert lathe.focal_length(90) == pytest.approx(18)
    assert lathe.camera_name(data) == "Camera.001"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["objects"][1]["profile"].reverse(),
        lambda d: d["objects"][1]["profile"].append([-1, 0]),
        lambda d: d["objects"][0].update(material="missing"),
        lambda d: d["lights"][0].update(id="Body0"),
        lambda d: d["lights"][0]["poses"].pop(),
        lambda d: setitem(d["lights"][1]["poses"][-1], 4, -0.1),
        lambda d: setitem(d["camera"][-1], 6, math.nan),
        lambda d: setitem(d["objects"][1]["poses"][-1], 5, 1),
        lambda d: d["materials"]["Surface0"].update(finish=True),
    ],
)
def test_invalid_input(mutate):
    data = shot()
    mutate(data)
    with pytest.raises(ValueError):
        lathe.prepare(json.dumps(data))


def check_closed_mesh(vertices, faces, normals):
    edges = Counter()
    corners = iter(normals)
    for face in faces:
        assert len(set(face)) == len(face)
        edges.update(zip(face, face[1:] + face[:1]))
        a, b, c = (vertices[i] for i in face[:3])
        u, v = ([p - q for p, q in zip(point, a)] for point in (b, c))
        cross = [u[i - 2] * v[i - 1] - u[i - 1] * v[i - 2] for i in range(3)]
        for _ in face:
            normal = next(corners)
            assert math.isclose(math.hypot(*normal), 1)
            assert sum(x * y for x, y in zip(normal, cross)) > 0.999 * math.hypot(*cross)
    assert next(corners, None) is None
    assert all(count == edges[b, a] == 1 for (a, b), count in edges.items())
    assert {a for a, _ in edges} == set(range(len(vertices)))


def test_winding_poles_and_rim_normals():
    for body in shot()["objects"]:
        check_closed_mesh(*lathe.lathe(body["profile"]))
    vertices, faces, normals = lathe.lathe([(0, 0), (2, 0), (2, 1), (0, 1)])
    assert len(vertices) == 386 and len(faces) == 576
    assert sum(len(f) == 3 for f in faces) == 384
    at_rim = [n for i, n in zip((i for f in faces for i in f), normals) if vertices[i] == (2, 0, 0)]
    assert set(at_rim) == {(1, 0, 0), (0, 0, -1)}


def test_emitter():
    vertices, faces, normals = lathe.unit_sphere()
    assert len(vertices) == 192 * 95 + 2 and len(faces) == 192 * 96
    assert normals == [vertices[i] for face in faces for i in face]
    check_closed_mesh(vertices, faces, normals)


@pytest.mark.skipif(not os.getenv("LATHE_BLENDER"), reason="optional Blender 4.5 background test")
def test_reopen():
    with TemporaryDirectory(dir="/private/tmp") as directory:
        base = Path(directory)
        source, blend = base / "shot.json", base / "shot.blend"
        data = shot()
        source.write_text(json.dumps(data))
        command = [os.environ["LATHE_BLENDER"], "-b", "--factory-startup", "--disable-autoexec"]
        script = ["--python-exit-code", "1", "-P", SCRIPT, "--"]
        subprocess.run([*command, *script, "build", source, blend], check=True)
        digest = hashlib.sha256(blend.read_bytes()).hexdigest()

        def check(name, frames=96, failure=None):
            source.write_text(json.dumps(data))
            receipt = base / name
            result = subprocess.run(
                [*command, blend, *script, "check", source, receipt], check=False
            )
            raw = receipt.read_text()
            assert "/" not in raw and "synthetic" not in raw
            report = json.loads(raw)
            assert report.get("failure") == failure, report
            assert report["passed"] is (failure is None)
            assert result.returncode == int(failure is not None)
            assert report["frames_checked"] == frames
            assert report["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
            assert report["blend_sha256"] == digest
            return report

        report = check("receipt.json")
        assert report["counts"] == {"objects": 4, "lights": 2, "materials": 4}
        assert report["meshes"] == 4 and report["segments"] == 192
        assert report["max_normal_error"] < 0.0005
        assert report["max_fov_error_degrees"] < 0.0001
        assert report["max_basis_error"] < 1e-6
        assert report["max_position_error"] < 1e-6
        assert report["max_emission_error"] < 1e-6
        data["lights"][1]["poses"][95][5] += 1
        check("emission.json", 95, "radiance")
        data = shot()
        data["camera"][53][6] += 1
        check("camera.json", 53, "field of view")
        data = shot()
        data["objects"][0]["poses"][24][3:] = [1, 0, 0, 0]
        check("rotation.json", 24, "rotation or scale")
        data = shot()
        data["lights"][0]["radius"] += 0.1
        check("radius.json", 0, "rotation or scale")
        data = shot()
        data["objects"][0]["profile"][2][0] += 0.02
        check("profile.json", 0, "mesh vertices")
        data = shot()
        data["materials"]["Surface2"]["metal"] = 0
        check("metal.json", 0, "metal")
