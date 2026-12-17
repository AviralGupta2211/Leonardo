"""Run with python3 -B -m unittest discover -s tests -p test_press.py."""

import importlib.util
import json
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

FILE = Path(__file__).resolve().parents[1] / "experiments" / "press.py"
SPEC = importlib.util.spec_from_file_location("press", FILE)
press = importlib.util.module_from_spec(SPEC)
_old_bytecode_setting = sys.dont_write_bytecode
try:
    sys.dont_write_bytecode = True
    SPEC.loader.exec_module(press)
finally:
    sys.dont_write_bytecode = _old_bytecode_setting


class PressTest(unittest.TestCase):
    def test_approach_dwell_and_withdrawal(self):
        gaps = [press.gap(f) for f in range(1, 97)]
        self.assertAlmostEqual(gaps[0], 2.4)
        self.assertTrue(all(gaps[i] > gaps[i + 1] for i in range(11)))
        self.assertEqual(gaps[11:36], [0.0] * 25)
        self.assertTrue(all(gaps[i] < gaps[i + 1] for i in range(35, 51)))
        self.assertAlmostEqual(gaps[43], 1.2)
        self.assertEqual(gaps[51:], [2.4] * 45)

    def test_input_depth_survives_shape_blending(self):
        for f in range(1, 97):
            for d in (0.0, 0.125, 0.543, 0.92, 1.0):
                center, bottom, a, b = press.pose(f, d)
                self.assertGreaterEqual(a, 0)
                self.assertGreaterEqual(b, 0)
                self.assertAlmostEqual(a + b, d)
                self.assertAlmostEqual(center, 3.2 - 1.6 * d)
                self.assertAlmostEqual(
                    center, 3.2 + a * press.profile(0) + b * press.profile(0, True)
                )
                self.assertAlmostEqual(bottom - center, press.gap(f))

    def test_no_intersection_even_with_full_depth_after_release(self):
        for f in range(12, 97):
            _, bottom, a, b = press.pose(f, 1.0)
            for j in range(181):
                r = j / 100
                dz = 0.11 - math.sqrt(max(0, 0.11**2 - max(0, r - 1.69) ** 2))
                z = 3.2 + a * press.profile(r) + b * press.profile(r, True)
                self.assertLessEqual(z, bottom + dz + 1e-9)
                if f <= 36 and r <= 1.69:
                    self.assertAlmostEqual(z, bottom)

    def test_local_footprint_and_continuous_rim(self):
        for relaxed in (False, True):
            for r in (4.8, 5.5, 8.0, 20.0):
                self.assertEqual(press.profile(r, relaxed), 0.0)
        self.assertLess(abs(press.profile(1.6901) + 1.6), 1e-7)
        self.assertGreater(press.profile(3.73), 0.0)

    def test_rectangular_perimeter(self):
        self.assertEqual(press.edge_distance(1, 0, 0), 8)
        self.assertEqual(press.edge_distance(0, -1, 0), 5.5)
        for i in range(360):
            c, s = math.cos(math.radians(i)), math.sin(math.radians(i))
            r = press.edge_distance(c, s, 0)
            self.assertLessEqual(abs(c * r), 8.000001)
            self.assertLessEqual(abs(s * r), 5.500001)
            self.assertGreater(r, press.edge_distance(c, s, 0.22))

    def test_job_validation_without_blender(self):
        def parse(**overrides):
            job = {
                "dest": str(FILE / "unused"),
                "asset": "procedural",
                "depths": [0] * 96,
                "resources": str(FILE.parent),
            }
            job.update(overrides)
            with patch.object(Path, "read_text", return_value=json.dumps(job)):
                return press.read_job("synthetic.json")

        for asset in ("procedural", "hybrid"):
            self.assertEqual(parse(asset=asset)["asset"], asset)
        for bad in (
            [1] * 95,
            [1] * 97,
            [False] * 96,
            [None] * 96,
            ["0"] * 96,
            [float("nan")] * 96,
            [1.01] * 96,
            [-0.01] * 96,
        ):
            with self.assertRaises(ValueError):
                parse(depths=bad)
        for bad in ({"dest": "relative"}, {"dest": str(FILE)}, {"asset": "remote"}):
            with self.assertRaises(ValueError):
                parse(**bad)


def verify_saved_scene():
    """Optional Blender check against the original input, not the embedded animation."""
    import bpy

    job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text())
    scene = bpy.context.scene
    dest = Path(bpy.data.filepath).parent
    assert scene.render.filepath == "//frame_"
    assert Path(scene.render.frame_path(frame=1)) == dest / "frame_0001.png"
    files = [i for i in bpy.data.images if i.source == "FILE"]
    assert len(files) == int(job["asset"] == "hybrid")
    assert all(i.packed_file and i.size[0] > 0 for i in files)
    assert scene.render.image_settings.file_format == "PNG"
    assert (scene.frame_start, scene.frame_end, scene.render.fps) == (1, 96, 24)
    assert (scene.render.resolution_x, scene.render.resolution_y) == (640, 360)
    assert scene.render.resolution_percentage == 100
    assert scene.render.engine == "CYCLES" and scene.cycles.device == "CPU"
    assert scene.cycles.samples == 16 and scene.cycles.use_denoising
    assert scene.camera.name == "Camera"
    assert not bpy.data.libraries and not bpy.data.texts
    tool, pad = scene.objects["Press"], scene.objects["Foam"]
    assert all(abs(d - actual) < 1e-5 for actual, d in zip(tool.dimensions, (3.6, 3.6, 5.6)))
    for frame, depth in enumerate(job["depths"], 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        foam = pad.evaluated_get(graph)
        piston = tool.evaluated_get(graph)
        center = foam.matrix_world @ foam.data.vertices[0].co
        origin = piston.matrix_world.translation
        assert max(abs(center.x), abs(center.y), abs(origin.x), abs(origin.y)) < 1e-6
        assert abs(center.z - (3.2 - 1.6 * depth)) < 1e-5, frame
        assert abs(origin.z - center.z - press.gap(frame)) < 1e-5, frame
        assert abs(min(p[2] for p in piston.bound_box)) < 1e-6
        assert abs(min(p[2] for p in foam.bound_box)) < 1e-6
    print("Saved scene passed all 96 frame checks")


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        verify_saved_scene()
    else:
        unittest.main()
