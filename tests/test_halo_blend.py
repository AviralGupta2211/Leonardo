"""Synthetic Halo shots only. Set HALO_BLENDER to run the background round trip."""

import hashlib
import importlib.util
import json
import math
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "experiments" / "halo_blend.py"
spec = importlib.util.spec_from_file_location("halo_blend", SCRIPT)
halo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(halo)


def shot():
    frames = []
    for i in range(1, 97):
        t = i / 96
        surface = {"diffuse": [0.3, 0.11, 0.14], "mirror": [0.4, 0.12, 0.01]}
        objects = [
            {**surface, "id": "red", "radius": 1, "center": [t, 0, 1]},
            {
                **surface,
                "id": "blue",
                "radius": 0.5,
                "center": [-2, t, 0.5],
                "diffuse": [0, 0.02, 0.6],
            },
        ]
        frames.append(
            {
                "frame": i,
                "eye": [t, -7, 4 + t] if i < 96 else [0, 0, 8],
                "target": [0, 0, 1],
                "vfov": 32 + 5 * t,
                "floor": {"diffuse": [0.5] * 3, "mirror": [0.12] * 3},
                "objects": objects if i % 2 else objects[::-1],
                "lights": [
                    {
                        "id": "lamp",
                        "radius": 0.75,
                        "center": [7 + t, -4, 8],
                        "emission": [5 * t, 21 - t, 0.1],
                    },
                    {
                        "id": "rim",
                        "radius": 0.25,
                        "center": [-9, -7, 10 + t],
                        "emission": [0, 1, 100 * t],
                    },
                ],
            }
        )
    # The top edge just clears the horizon. A fixed floor with half-width 4096 would miss it.
    frames[0].update(eye=[0, 0, 4], target=[0, 1, 4 - math.tan(math.radians(16)) - 0.0001], vfov=32)
    return {"version": 1, "frames": frames}


def test_pose_reader_and_floor():
    data = shot()
    frames = halo.prepare(json.dumps(data))
    assert frames == data["frames"]
    assert halo.focal_length(frames[0]) == pytest.approx(18 / math.tan(math.radians(16)))
    assert halo.floor_extent(frames) > 40000
    with pytest.raises(ValueError, match="duplicate"):
        halo.prepare('{"version":1,' + json.dumps(data)[1:])


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(frame=95),
        lambda p: p.update(target=p["eye"]),
        lambda p: p.update(vfov=180),
        lambda p: p.update(eye=[True, 1, 2]),
        lambda p: p["floor"].update(diffuse=[0, 0, 0]),
        lambda p: p["objects"][0].update(radius=0.3),
        lambda p: p["objects"][0].update(id=p["objects"][1]["id"]),
        lambda p: p["objects"][1].update(mirror=[0.5] * 3),
        lambda p: p["lights"].clear(),
        lambda p: p["lights"][0].update(emission=[1, math.inf, 0]),
        lambda p: p["lights"][0].update(emission=[0, -0.1, 0.2]),
    ],
)
def test_invalid_last_pose(mutate):
    data = shot()
    mutate(data["frames"][-1])
    with pytest.raises(ValueError):
        halo.prepare(json.dumps(data))


def test_shared_unit_sphere():
    verts, faces = halo.unit_sphere()
    assert len(verts) == halo.SEGMENTS * (halo.RINGS - 1) + 2
    assert len(faces) == halo.SEGMENTS * halo.RINGS
    assert max(abs(math.hypot(*v) - 1) for v in verts) < 1e-12
    assert all(len(set(f)) == len(f) for f in faces)


def test_view_distance():
    assert halo.view_distance(0, 0, -1, 90) == 1
    assert halo.view_distance(-1, 0.5, 1, 90) == 0
    assert halo.view_distance(0, -2, 1, 90) == pytest.approx(math.sqrt(0.5))
    # A step along each outward normal from the upper right corner.
    w = 16 / 9
    assert halo.view_distance(w + 1, 2, -w, 90) == pytest.approx(math.hypot(1, 1, w + 1))


@pytest.mark.skipif(not os.getenv("HALO_BLENDER"), reason="optional Blender 4.5 background test")
def test_reopen():
    with TemporaryDirectory(dir="/private/tmp") as directory:
        base = Path(directory)
        source = base / "poses.json"
        blend = base / "shot.blend"
        data = shot()
        source.write_text(json.dumps(data))
        command = [os.environ["HALO_BLENDER"], "-b", "--factory-startup", "--disable-autoexec"]
        script = ["--python-exit-code", "1", "-P", SCRIPT, "--"]
        subprocess.run([*command, *script, "build", source, blend], check=True)

        def check(name, expected):
            receipt = base / name
            result = subprocess.run(
                [*command, blend, *script, "check", source, receipt], check=False
            )
            assert result.returncode == expected
            assert "/" not in receipt.read_text()
            report = json.loads(receipt.read_text())
            assert report["passed"] == (expected == 0)
            assert report["blend_sha256"] == hashlib.sha256(blend.read_bytes()).hexdigest()
            assert report["poses_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
            return report

        report = check("receipt.json", 0)
        assert (report["frames_checked"], report["objects"], report["lights"]) == (96, 2, 2)
        assert report["floor_half_extent"] > 40000
        assert report["primary_view_light_intersections"] == 0
        data["frames"][72]["lights"][0]["emission"][1] += 1
        source.write_text(json.dumps(data))
        report = check("bad.json", 1)
        assert (report["frames_checked"], report["failure"]) == (72, "radiance")
        data["frames"][25]["vfov"] += 1
        source.write_text(json.dumps(data))
        report = check("optics.json", 1)
        assert (report["frames_checked"], report["failure"]) == (25, "field of view")
        data["frames"][10]["objects"][0]["center"][1] += 1
        source.write_text(json.dumps(data))
        report = check("motion.json", 1)
        assert (report["frames_checked"], report["failure"]) == (10, "position")
        for frame in data["frames"]:
            frame["floor"]["mirror"] = [0.9] * 3
        source.write_text(json.dumps(data))
        assert check("material.json", 1)["failure"] == "mirror"
