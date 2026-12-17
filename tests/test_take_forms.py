"""Pure planner/mesh checks plus optional offline Blender geometry tests."""

import itertools
import math
import runpy
import sys
import unittest
from collections import Counter
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "experiments"
forms = runpy.run_path(str(SOURCE / "take_forms.py"))
product = runpy.run_path(str(SOURCE / "take_product.py"))
plan = product["plan"]


class ProductControls(unittest.TestCase):
    def test_carry_on(self):
        spec = plan(
            "Front view of a red rolling carry-on with black wheels and chrome rails. "
            "Handle rises from rest to full extension over frames 12 to 78."
        )
        self.assertEqual(spec["subject"], "suitcase")
        self.assertEqual(spec["shot"]["yaw"], 0)
        self.assertEqual(spec["motion"], {"orbit": 0, "push": 0, "spin": 0, "lock": True})
        self.assertEqual(spec["articulation"]["poses"], [[12, 0], [78, 1]])
        self.assertEqual(spec["colors"]["wheels"], "black")
        self.assertEqual(spec["colors"]["body"], "red")
        self.assertFalse(spec["unhandled"])
        for verb, initial, final in [
            ("extends", 0, 1),
            ("retracts", 1, 0),
            ("rises then lowers", 0, 0),
        ]:
            a = plan(f"Wheeled luggage. The grip {verb}.")["articulation"]
            self.assertEqual((a["poses"][0][1], a["poses"][-1][1]), (initial, final))
        a = plan("Spinner suitcase with handle already fully extended")["articulation"]
        self.assertEqual((a["poses"], a["rest"]), ([], 1))
        self.assertIn("free body dynamics", plan("A rolling suitcase rolls away")["unhandled"])
        self.assertIn("opening luggage shell", plan("A suitcase opens")["unhandled"])

    def test_footwear(self):
        for side, angle in [("left", 90), ("right", -90)]:
            p = plan(
                f"A single unmarked matte yellow rubber rainboot, toe pointing {side}, in profile"
            )
            self.assertEqual(p["subject"], "boot")
            self.assertEqual(p["shot"]["yaw"], angle)
            self.assertTrue(p["flags"]["matte"] and p["flags"]["plain"])
            self.assertFalse(p["flags"]["pair"])
            p = plan(
                f"Blue canvas low-top sneaker with white laces and cream sole, toe pointing {side}. "
                "Turns 90 degrees to face the camera."
            )
            self.assertEqual(p["subject"], "shoe")
            self.assertEqual(p["colors"]["body"], "blue")
            self.assertEqual(p["colors"]["laces"], "white")
            self.assertEqual(p["colors"]["sole"], "cream")
            self.assertFalse(p["unhandled"])
            self.assertEqual((p["shot"]["yaw"], p["motion"]["spin"]), (angle, angle))
            self.assertTrue(p["motion"]["lock"])
        p = plan("A canvas shoe rotates 90 degrees so that its toe faces the camera")
        self.assertEqual(p["shot"]["yaw"], -90)
        p = plan("A pair of green Wellington boots on a seamless floor")
        self.assertTrue(p["flags"]["pair"])
        p = plan("Maroon tennis shoe with yellow laces and sole")
        self.assertEqual((p["colors"]["laces"], p["colors"]["sole"]), ("yellow", "yellow"))

    def test_silverware(self):
        for phrase, count, yaw in [
            ("four-tined fork, handle on the left", 4, 0),
            ("fork with three prongs pointing left", 3, 180),
            ("2-tine fork with handle pointing right", 2, 180),
            ("soup spoon, bowl to the right", 0, 0),
        ]:
            p = plan(
                f"Overhead shot of a polished steel {phrase} lying flat on a seamless coral floor"
            )
            self.assertTrue(p["flags"]["gloss"])
            self.assertTrue(p["shot"]["top"] and p["shot"]["flat"])
            self.assertEqual(p["shot"]["yaw"], yaw)
            self.assertEqual(p["flags"].get("tines", 0), count)
            self.assertEqual(p["colors"]["surface"], "coral")
            self.assertEqual(p["colors"]["back"], "coral")
            self.assertFalse(p["unhandled"])
        self.assertIn("additional products", plan("a fork and spoon")["unhandled"])
        self.assertIsNone(plan("a tuning fork"))
        self.assertIsNone(plan("A fork in the road"))


class Sections(unittest.TestCase):
    def test_watertight_blank_and_distinct_tips(self):
        for count in (0, 2, 3, 4, 6):
            verts, faces = forms["cutlery"](count)
            edges = Counter(
                (i, j) for face in faces for i, j in itertools.pairwise((*face, face[0]))
            )
            self.assertTrue(all(n == 1 and edges[j, i] == 1 for (i, j), n in edges.items()))
            self.assertEqual(len(verts) - len(edges) // 2 + len(faces), 2)
            self.assertGreaterEqual(min(z for _, _, z in verts), -1e-8)
            contact = [x for x, _, z in verts if abs(z) < 1e-7]
            self.assertLess(min(contact), -1)
            self.assertGreater(max(contact), 1)
            if count:
                ys = sorted({round(y, 6) for x, y, z in verts if x > 2.277})
                self.assertEqual(1 + sum(b - a > 0.025 for a, b in itertools.pairwise(ys)), count)
            else:
                bowl = [z for x, y, z in verts if 1.3 < x < 1.4]
                self.assertGreater(max(bowl) - min(bowl), 0.2)

    def test_last(self):
        foot = forms["last"]
        for station in forms["sections"](forms["_VAMP"] + forms["_SHAFT"]):
            for i in range(16):
                a = i * math.pi / 16
                x, y, z = foot(station, a, 1)
                mirror = foot(station, -a, -1)
                self.assertEqual((-x, y, z), mirror)
        self.assertGreater(foot(forms["_VAMP"][0], 0)[2], foot(forms["_VAMP"][0], math.pi)[2])
        self.assertGreater(forms["_SHAFT"][-1][3], min(row[3] for row in forms["_SHAFT"]))


if "bpy" in sys.modules:
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    class SceneGeometry(unittest.TestCase):
        def test_support_and_projection(self):
            sys.path.insert(0, str(SOURCE))
            self.addCleanup(sys.path.pop, 0)
            for prompt in (
                "Locked front view of a navy rolling suitcase with black wheels. Handle extends.",
                "Single matte yellow rubber boot in profile, toe pointing right",
                "Red canvas sneaker, white laces and sole. Turn 90 degrees to face camera.",
                "Overhead polished four-tined dinner fork on blue seamless floor, handle right",
                "Gold spoon with handle to the left, overhead shot",
                "Pair of green rain boots in profile",
            ):
                bpy.ops.wm.read_factory_settings(use_empty=True)
                spec = plan(prompt)
                facts = product["build"](spec, "procedural", ".")
                self.assertFalse(facts["external"])
                scene = bpy.context.scene
                root = bpy.data.objects[facts["root"]]
                start = scene.camera.matrix_world.copy()
                heights = []
                for frame in (1, 49, 96):
                    scene.frame_set(frame)
                    self.assertEqual(scene.camera.matrix_world, start)
                    graph = bpy.context.evaluated_depsgraph_get()
                    verts = []
                    for obj in root.children_recursive:
                        if obj.type != "MESH":
                            continue
                        mesh = obj.evaluated_get(graph)
                        verts.extend(mesh.matrix_world @ v.co for v in mesh.data.vertices)
                    self.assertAlmostEqual(min(p.z for p in verts), 0, delta=0.00005)
                    for v in verts[::29]:
                        p = world_to_camera_view(scene, scene.camera, v)
                        self.assertGreater(min(p.x, p.y, 1 - p.x, 1 - p.y), 0)
                    if spec["subject"] == "suitcase":
                        heights.append(bpy.data.objects["Crossbar"].matrix_world.translation.z)
                        self.assertAlmostEqual(
                            bpy.data.objects["Spinner wheel"].matrix_world.translation.z,
                            0.197 * facts["meters_per_design_unit"],
                        )
                if heights:
                    self.assertLess(heights[0], heights[1])
                    self.assertLess(heights[1], heights[2])
                if spec["subject"] == "shoe":
                    self.assertAlmostEqual(
                        root.rotation_euler.z, scene.camera.rotation_euler.z, places=5
                    )


if __name__ == "__main__":
    if "bpy" not in sys.modules:
        unittest.main()
    else:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(SceneGeometry)
        if not unittest.TextTestRunner().run(suite).wasSuccessful():
            raise RuntimeError("Product geometry checks failed")
