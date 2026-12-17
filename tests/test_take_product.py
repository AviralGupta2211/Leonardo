"""Regression fixtures for the plain Python product planner."""

import itertools
import json
import math
import runpy
import sys
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "experiments" / "take_product.py"
product = runpy.run_path(str(MODULE))
plan = product["plan"]


class ProductTest(unittest.TestCase):
    def test_routing(self):
        for text, subject in [
            ("A frosted perfume bottle with a silver atomizer", "perfume"),
            ("A sage electric kettle with a gooseneck spout", "kettle"),
            ("The cap of a skincare serum dropper bottle lifts off", "serum"),
            ("Wireless earbuds in an ivory charging case", "earbuds"),
            ("Turntable ad for a matte teal insulated water bottle", "flask"),
            ("Brushed steel retro film camera on oak. Camera orbits.", "camera"),
            ("A pair of black over-ear headphones", "headphones"),
            ("A sleek wireless gaming mouse with a glowing wheel", "mouse"),
            ("A navy tube of hand cream", "tube"),
            ("A blue aluminum soda can covered in droplets", "can"),
            ("A white electric toothbrush on a plinth", "toothbrush"),
            ("A rose gold smartwatch on a stone table", "watch"),
            ("A leather strap wristwatch", "watch"),
            ("A ceramic coffee mug", "mug"),
            ("Smartphone showing its rear camera bump", "phone"),
            ("A portable Bluetooth speaker", "speaker"),
        ]:
            with self.subTest(text=text):
                spec = plan(text)
                self.assertEqual(spec["subject"], subject)
                self.assertEqual(json.loads(json.dumps(spec)), plan(text))
                self.assertTrue(75 <= spec["score"] <= 100)

    def test_declines(self):
        for text in [
            "",
            "  ",
            "A dog chases a ball",
            "I can see the moon",
            "The camera arcs around a polished sculpture",
            "A mouse eats cheese",
            "Watch the sun rise over the ocean",
            "A camera follows a running horse",
            "A bottle rocket flying across the sky",
            "A tiny robot opens a box",
            "A woman holds a perfume bottle",
            "A fox darts through a forest",
            "Camera pans across misty mountains",
            "A castle in the snow",
        ]:
            with self.subTest(text=text):
                self.assertIsNone(plan(text))
        self.assertEqual(plan("bottle")["score"], 50)

    def test_roles(self):
        s = plan("A matte teal bottle with a gold cap on a white pedestal against a navy backdrop")
        self.assertEqual(
            s["colors"], {"body": "teal", "trim": "gold", "surface": "white", "back": "navy"}
        )
        self.assertTrue(s["flags"]["matte"])
        self.assertTrue(s["flags"]["plinth"])
        self.assertFalse(s["flags"]["round"])

    def test_motion(self):
        s = plan("A red soda can spins 180 degrees clockwise from frames 12 to 76. Locked camera")
        self.assertEqual(s["window"], [12, 76])
        self.assertEqual(s["motion"]["spin"], -180)
        self.assertFalse(s["motion"]["orbit"])
        s = plan("Camera orbits 60° counterclockwise around a metal flask from 1s to 3s")
        self.assertEqual(s["motion"]["orbit"], -60)
        self.assertEqual(s["window"], [24, 72])
        s = plan("The perfume cap lifts off. Camera pushes in. Rack focus to the label")
        self.assertTrue(s["flags"]["rack"])
        self.assertTrue(s["flags"]["open"])
        self.assertEqual(s["motion"]["push"], 1)

    def test_independent_timing(self):
        s = plan(
            "A perfume bottle. Cap lifts from frames 12 to 44. Camera pushes in from frames 50 to 88."
        )
        self.assertEqual(s["windows"], {"joint": [12, 44], "camera": [50, 88]})
        self.assertIsNone(plan("Camera follows a car passing a bottle shop"))
        self.assertTrue(
            plan("A glass perfume bottle with a black cap that lifts vertically")["flags"]["open"]
        )

    def test_known_limits(self):
        s = plan('A can of soda labeled "TIDE" with a splash of water and ice cubes')
        self.assertIn("fluid or particle effects", s["unhandled"])
        self.assertIn("surrounding props", s["unhandled"])
        self.assertEqual(s["title"], "TIDE")
        self.assertTrue(plan("An unbranded bottle with no text")["flags"]["plain"])

    def test_surface_finish_and_trim_are_local(self):
        s = plan(
            "A glossy purple kettle with a satin green handle on a matte light-grey counter against a peach backdrop. Soft key light from the right."
        )
        self.assertEqual(s["colors"]["surface"], "light gray")
        self.assertEqual(s["colors"]["back"], "peach")
        self.assertEqual(s["colors"]["handle"], "green")
        self.assertIn("matte", s["finishes"]["surface"])
        self.assertTrue(s["flags"]["gloss"])
        self.assertFalse(s["flags"]["matte"] or s["flags"]["mirror"])
        self.assertEqual(s["lighting"]["side"], 1)
        self.assertTrue(s["lighting"]["soft"])

    def test_still_and_negative_instructions(self):
        s = plan(
            "Hold the viewpoint fixed on a charcoal insulated bottle with brushed steel cap. No camera rotation. Shift only the lens to the left."
        )
        self.assertEqual(s["motion"], {"lock": True, "spin": 0, "push": 0, "orbit": 0})
        self.assertEqual(s["unhandled"], [])
        self.assertTrue(s["flags"]["sensor"])
        self.assertFalse(
            any(s["flags"][k] for k in ("sweep", "open", "close", "press", "float", "rack"))
        )
        self.assertIn("brushed", s["finishes"]["trim"])
        self.assertFalse(s["flags"]["metal"])
        self.assertEqual(s["colors"]["trim"], "steel")
        self.assertIn("human interaction", plan("A hand lifts the mug from the table")["unhandled"])

    def test_view_angles(self):
        for phrase, angle in [
            ("turns from front on to three-quarter view", 45),
            ("turns a quarter-turn", 90),
            ("rotates 90 degrees", 90),
            ("turns half a turn", 180),
            ("turns three quarters of a turn", 270),
        ]:
            with self.subTest(phrase=phrase):
                s = plan(
                    f"A red mug {phrase} while a narrow highlight sweeps from right to left. Locked camera."
                )
                self.assertEqual(s["motion"]["spin"], -angle)
                self.assertTrue(s["flags"]["sweep"])
                self.assertEqual(s["lighting"]["travel"], -1)
        s = plan(
            "The camera orbits 25 degrees while a blue vase rotates 115 degrees. Light from the left."
        )
        self.assertEqual((s["motion"]["orbit"], s["motion"]["spin"]), (25, -115))

    def test_fan_and_reveal(self):
        s = plan(
            "Start close on the grille of a sage desk fan. Dolly straight back to reveal the whole object. Keep blades stationary."
        )
        self.assertEqual(s["subject"], "fan")
        self.assertFalse(s["flags"]["rotor"])
        self.assertEqual(s["motion"]["push"], -1)
        self.assertEqual(s["shot"]["feature"], "grille")
        self.assertTrue(s["shot"]["full"])
        self.assertTrue(s["shot"]["tight"])
        s = plan("A mint fan with rotating blades on a white table. Fixed camera.")
        self.assertTrue(s["flags"]["rotor"])
        self.assertFalse(s["motion"]["spin"])

    def test_plain_text_and_quoted_color(self):
        s = plan('A silver soda can labeled "RED" on white')
        self.assertEqual(s["title"], "RED")
        self.assertEqual(s["colors"]["body"], "silver")
        self.assertFalse(s["flags"]["plain"])
        self.assertTrue(plan("A soda can against a navy backdrop")["flags"]["plain"])
        self.assertTrue(plan("A blank perfume bottle without a logo")["flags"]["plain"])

    def test_palette_and_light_are_independent(self):
        s = plan(
            "A powder-blue task lamp with a brass base. Use a warm cream seamless sweep. A short shadow falls to the right."
        )
        self.assertEqual(s["subject"], "lamp")
        self.assertEqual(s["colors"]["body"], "powder blue")
        self.assertEqual(s["colors"]["base"], "brass")
        self.assertEqual(s["colors"]["surface"], "warm cream")
        self.assertEqual(s["colors"]["back"], "warm cream")
        self.assertFalse(s["flags"]["sweep"])
        self.assertEqual(s["lighting"]["side"], -1)
        self.assertEqual(s["lighting"]["height"], "high")
        s = plan("An analog watch with a green dial, gold hands and tan leather strap. Front view.")
        self.assertEqual(s["colors"]["dial"], "green")
        self.assertEqual(s["colors"]["strap"], "tan")
        self.assertEqual(s["colors"]["hands"], "gold")
        self.assertEqual(s["unhandled"], [])

    def test_closed_vessel_and_set(self):
        s = plan(
            "A cylindrical matte mauve flask with a polished gold cap on a black background. Hold a stationary view. A soft vertical reflection on the cap."
        )
        self.assertEqual(s["colors"]["back"], "black")
        self.assertTrue(s["flags"]["matte"])
        self.assertFalse(s["flags"]["gloss"])
        self.assertFalse(s["flags"]["mirror"])
        self.assertFalse(s["flags"]["sweep"])
        self.assertIn("gloss", s["finishes"]["trim"])
        self.assertTrue(s["lighting"]["strip"])
        self.assertEqual(s["unhandled"], [])

    def test_staging_and_limits(self):
        s = plan("A round glass vase on a square plinth. Studio still.")
        self.assertFalse(s["flags"]["square"])
        self.assertTrue(s["flags"]["round"])
        self.assertTrue(s["motion"]["lock"])
        self.assertTrue(s["glass"])
        self.assertIn("additional products", plan("Two red kettles on a turntable")["unhandled"])
        self.assertIn("head oscillation", plan("An oscillating desk fan")["unhandled"])
        self.assertTrue(
            plan("A photo of an orange mug with the handle to the left")["shot"]["reverse"]
        )


class FormedProductTest(unittest.TestCase):
    def test_capture_lens_is_not_the_subject(self):
        for subject, name in (
            ("cardboard box", "box"),
            ("digital camera", "camera"),
            ("phone", "phone"),
            ("speaker", "speaker"),
            ("pen", "pen"),
        ):
            for text in (
                f"Show a rotating {subject} on a white studio floor. Use a 50mm lens.",
                f"Show a rotating {subject} on a white studio floor. Use a 24–70mm lens.",
                f"Show a rotating {subject} on a white studio floor. Use a fisheye lens.",
                f"Show a rotating {subject} on a white studio floor. Shot on a 70-200 mm telephoto lens.",
                f"Through an 85mm prime lens, film a rotating {subject} on a white studio floor.",
                f"Studio close-up of a {subject} with a 35mm macro lens.",
            ):
                with self.subTest(text=text):
                    self.assertEqual(plan(text)["subject"], name)
        self.assertIsNone(plan("Show a stationary raincoat on the studio floor. Use a 50mm lens."))
        self.assertEqual(
            plan("Show a black 35mm lens on white. Use a 90mm prime lens.")["subject"], "lens"
        )

    def test_standalone_optics_and_camera_language(self):
        for text, subject in [
            ("A silver 35mm prime lens with a rubber focus ring", "lens"),
            ("Focus on a 50mm prime lens standing upright on a white studio turntable", "lens"),
            ("Close-up on a fisheye lens on a dark plinth", "lens"),
            ("Focus the shot on a fisheye lens on a dark plinth.", "lens"),
            ("Focus the shot on a 24–70mm lens standing on a white turntable.", "lens"),
            ("Use a fisheye lens as the hero product in a rotating studio shot.", "lens"),
            ("Use a zoom lens as the main subject in a close-up.", "lens"),
            ("Close up of a black lens with a silver focus ring", "lens"),
            ("A mirrorless camera with a 50mm prime lens", "camera"),
            ("A camera with a 50mm lens", "camera"),
            ("A camera with a lens in a studio", "camera"),
            ("An unmarked phone with a raised camera lens", "phone"),
            ("A studio shot of a brass wedding band", "ring"),
            ("Round brushed aluminum mint tin", "tin"),
            ("Printed tin can of cola", "can"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(plan(text)["subject"], subject)
        for text in ("Camera lens shift only", "Studio ring light", "A cake tin"):
            self.assertIsNone(plan(text))

    def test_coatings_and_bearing_surfaces(self):
        spec = plan(
            "An unmarked matte black 50mm camera lens with a rubber focus ring, "
            "red accent ring and a blue front element on a white floor. Camera orbits."
        )
        self.assertEqual(
            [spec["colors"][r] for r in ("body", "trim", "lens", "surface")],
            ["black", "red", "blue", "white"],
        )
        self.assertEqual(spec["finishes"]["body"], ["matte"])
        self.assertIn("opaque", spec["finishes"]["handle"])
        self.assertTrue(spec["flags"]["plain"])
        self.assertTrue(spec["motion"]["orbit"])
        self.assertFalse(spec["unhandled"])
        self.assertTrue(plan("A zoom lens lying on its side")["shot"]["flat"])
        self.assertIn(
            "moving lens components", plan("A zoom lens. Its focus ring turns.")["unhandled"]
        )

    def test_metal_and_gem_are_independent(self):
        s = plan(
            "Rose gold engagement ring with a blue sapphire and platinum prongs on a black table"
        )
        self.assertTrue(s["flags"]["stone_set"])
        self.assertEqual(
            [s["colors"][r] for r in ("body", "gem", "trim", "surface")],
            ["rose gold", "blue", "platinum", "black"],
        )
        for text in (
            "A plain gold wedding ring against a ruby backdrop",
            "A silver engagement ring without a stone",
        ):
            self.assertFalse(plan(text)["flags"]["stone_set"])
        self.assertTrue(plan("A gold diamond ring")["flags"]["stone_set"])
        self.assertIn("specialized ring design", plan("A pavé diamond ring")["unhandled"])

    def test_lid_travel_and_plain_finish(self):
        s = plan(
            "A brushed rectangular tea tin with matte navy lid on an oak desk. "
            'No lettering, even "ABC". The lid lifts off then closes.'
        )
        self.assertEqual(s["title"], "")
        self.assertEqual(s["colors"]["trim"], "navy")
        self.assertEqual(s["finishes"]["trim"], ["matte"])
        self.assertTrue(s["flags"]["square"] and s["flags"]["wood"])
        self.assertEqual(s["articulation"]["mode"], "lift")
        self.assertEqual([p for _, p in s["articulation"]["poses"]], [0, 1, 1, 0])
        self.assertTrue(plan("A tea tin. The lid lifts off and returns.")["flags"]["close"])
        self.assertTrue(plan("An open storage tin")["flags"]["lidless"])
        self.assertIn("specialized lid mechanism", plan("A hinged pocket tin")["unhandled"])
        self.assertIn("trim", plan("A teal coffee canister with matching lid")["matching"])

    def assert_closed(self, geometry):
        vertices, faces = geometry
        edges = set()
        for face in faces:
            for a, b in zip(face, face[1:] + face[:1]):
                self.assertGreater(math.dist(vertices[a], vertices[b]), 1e-7)
                self.assertNotIn((a, b), edges)
                edges.add((a, b))
        self.assertEqual(edges, {(b, a) for a, b in edges})

    def test_seams_and_through_bores(self):
        form = product["_formed_shell"]
        self.assert_closed(product["_brilliant"](0.5))
        # A pressed shell has a floor but a turned sleeve must retain its bore.
        shell = form([(0.3, 0), (0.3, 1), (0.25, 1), (0.25, 0.05)], flats=(1, 0.8))
        self.assert_closed(shell)
        verts, faces = shell
        count = len(verts) // 4
        for i in range(count):
            self.assertAlmostEqual(math.dist(verts[count + i], verts[2 * count + i]), 0.05)
        self.assertEqual(len(faces[-1]), count)
        sleeve = form([(1, 0, 0.05), (1, 1, 0.05), (0.9, 1), (0.9, 0)], ribs=24, hollow=True)
        self.assert_closed(sleeve)
        self.assertTrue(all(len(face) == 4 for face in sleeve[1]))
        radii = [math.hypot(x, y) for x, y, z in sleeve[0][: len(sleeve[0]) // 4]]
        self.assertAlmostEqual(min(radii), 0.95)
        self.assertAlmostEqual(max(radii), 1)


class OcclusionTest(unittest.TestCase):
    def test_visible_endpoint_and_side(self):
        for prompt, feature, first, side in [
            (
                "A teacup turns until its hidden handle emerges on the left.",
                "handle",
                "hidden",
                "left",
            ),
            (
                "A kettle slowly turns so the spout comes into view on the right.",
                "spout",
                "hidden",
                "right",
            ),
            ("A flask rotates until its grip disappears.", "handle", "visible", None),
            (
                "A mug turns with the handle going from visible to hidden.",
                "handle",
                "visible",
                None,
            ),
            (
                "A coffee cup rotates to reveal the handle on screen right.",
                "handle",
                "hidden",
                "right",
            ),
            (
                "The camera arcs around a kettle to hide the spout on the left.",
                "spout",
                "visible",
                "left",
            ),
            (
                "A mug starts with the handle on the right and turns until it is hidden.",
                "handle",
                "visible",
                "right",
            ),
        ]:
            with self.subTest(prompt=prompt):
                spec = plan(prompt)
                self.assertEqual(json.loads(json.dumps(spec)), spec)
                self.assertEqual(spec["unhandled"], [])
                shot = spec["shot"]
                cut = shot["occlusion"]
                self.assertIsNone(shot["feature"])
                self.assertEqual(
                    (cut["feature"], cut["start"], cut["side"]), (feature, first, side)
                )
                motion = spec["motion"]
                a = math.radians(shot["yaw"])
                b = a + math.radians(motion["orbit"] - motion["spin"])
                far, near = (a, b) if first == "hidden" else (b, a)
                axis = -1 if feature == "spout" else 1
                self.assertLess(axis * math.sin(far), -0.98)
                if side:
                    self.assertGreater(axis * math.cos(near) * (1 if side == "right" else -1), 0.95)

    def test_tracks_and_explicit_travel(self):
        s = plan(
            "A ceramic mug turns counterclockwise by 60 degrees from frames 13 to 70 until its handle appears on the left. Camera fixed just above the rim."
        )
        self.assertEqual(s["motion"], {"orbit": 0, "spin": 60, "push": 0, "lock": True})
        self.assertEqual(s["windows"]["spin"], [13, 70])
        self.assertGreater(s["shot"]["elevation"], 0)
        self.assertEqual(s["shot"]["occlusion"]["side"], "left")
        s = plan(
            "A kettle rotates 55 degrees while the camera orbits 35 degrees to reveal the spout on the right."
        )
        self.assertEqual((s["motion"]["spin"], s["motion"]["orbit"]), (-55, 35))
        self.assertEqual(s["shot"]["occlusion"]["feature"], "spout")
        s = plan(
            "A stationary product. The camera orbits a thermos to reveal its handle on the left."
        )
        self.assertEqual((s["motion"]["spin"], s["motion"]["orbit"]), (0, -90))
        self.assertEqual(plan("A soda can spins to reveal its label.")["motion"]["spin"], -180)

    def test_no_incidental_reveal(self):
        for prompt in [
            "A mug rotates with a handle on the left.",
            "A kettle turns. Its handle remains visible.",
            "A mug with a handle. A highlight appears on the left.",
            "A mug with a visible handle in a still image.",
            "A mug turns. Never reveal the handle.",
            "A mug turns. The handle never comes into view.",
            "A kettle. Start close on the handle and pull back to reveal the whole product.",
            "A mug. Dolly back to reveal the handle.",
            "A laptop opens to reveal the keyboard.",
        ]:
            with self.subTest(prompt=prompt):
                self.assertNotIn("occlusion", plan(prompt)["shot"])

    def test_incompatible_motion_is_unhandled(self):
        for prompt in [
            "A mug spins 360 degrees to reveal its handle.",
            "A mug rotates clockwise to reveal the handle on the left.",
            "A glass mug turns to reveal its handle.",
            "A mug turns to reveal its handle. Shift only the lens left.",
            "A mug turns to reveal its handle. Top down.",
            "A mug stays still. Reveal its handle. Fixed camera.",
        ]:
            with self.subTest(prompt=prompt):
                spec = plan(prompt)
                self.assertIn("handle visibility transition", spec["unhandled"])
                self.assertNotIn("occlusion", spec["shot"])

    def test_visibility_requires_evidence(self):
        matches = product["_visibility_matches"]
        for samples, visible, blocked in [(0, 0, 0), (100, 0, 99), (100, 1, 99), (100, 30, 70)]:
            stats = {"samples": samples, "visible": visible, "occluded": blocked, "screen_x": 0.4}
            self.assertFalse(matches(stats, "hidden", None))
            self.assertFalse(matches(stats, "visible", None))
        stats = {"samples": 100, "visible": 90, "occluded": 10, "screen_x": -0.3}
        self.assertFalse(matches(stats, "visible", "right"))
        self.assertTrue(matches(stats, "visible", "left"))


if "bpy" in sys.modules:
    import bpy

    @unittest.skipUnless(
        bpy.app.background and not bpy.data.filepath, "needs empty background Blender"
    )
    class PracticalGeometryTest(unittest.TestCase):
        def test_low_container_and_low_viewpoint(self):
            for text, short in (
                ("A low, circular silver tin", True),
                ("A tea tin from a low angle", False),
            ):
                bpy.ops.wm.read_factory_settings(use_empty=True)
                studio = product["_Studio"](bpy, plan(text), "procedural", ".")
                studio.run()
                self.assertEqual(studio.height / studio.width < 0.48, short)

        def test_coated_metal_inherits_color(self):
            for phrase, paint in [("metal", "red"), ("steel", "steel"), ("blue metal", "blue")]:
                bpy.ops.wm.read_factory_settings(use_empty=True)
                spec = plan(f"A red desk lamp with a tilted {phrase} shade.")
                studio = product["_Studio"](bpy, spec, "procedural", ".")
                studio.run()
                shade = studio.scene.objects["Shade"].active_material
                values = shade.node_tree.nodes["Principled BSDF"].inputs
                for channel, goal in zip(
                    values["Base Color"].default_value[:3], product["_rgb"](paint), strict=True
                ):
                    self.assertAlmostEqual(channel, goal, places=5)
                self.assertGreater(values["Metallic"].default_value, 0.85)

        def test_beams_reach_set_and_follow_power(self):
            from bpy_extras.object_utils import world_to_camera_view
            from mathutils import Vector

            for subject, label in [
                ("desk lamp", "Reading pool"),
                ("table lamp", "Reading pool"),
                ("flashlight lying flat", "Reflector spill"),
                ("flashlight lying flat", "Reflector spill.001"),
            ]:
                with self.subTest(subject=subject, label=label):
                    bpy.ops.wm.read_factory_settings(use_empty=True)
                    spec = plan(f"A {subject} on a blue table turns on. Locked camera.")
                    studio = product["_Studio"](bpy, spec, "procedural", ".")
                    facts = studio.run()
                    self.assertIn(label, facts["animated"])
                    source = studio.scene.objects[label]
                    bulb = bpy.data.materials["Opal diffuser"].node_tree.nodes["Principled BSDF"]
                    strength = bulb.inputs["Emission Strength"]
                    self.assertEqual(source.data.energy, 0)
                    self.assertEqual(strength.default_value, 0)
                    studio.scene.frame_set(96)
                    self.assertGreater(source.data.energy, 0)
                    self.assertGreater(strength.default_value, 0)
                    graph = bpy.context.evaluated_depsgraph_get()
                    world = source.evaluated_get(graph).matrix_world
                    axis = (world.to_3x3() @ Vector((0, 0, -1))).normalized()
                    hit, point, _, _, obj, _ = studio.scene.ray_cast(graph, world.translation, axis)
                    self.assertTrue(hit)
                    self.assertEqual(obj, studio.cove)
                    self.assertAlmostEqual(point.z, 0, places=5)
                    self.assertGreater(point.length / studio.scale, 1.25)
                    self.assertLess(point.length / studio.scale, 3.6)
                    camera = studio.scene.camera
                    view = world_to_camera_view(studio.scene, camera, point)
                    self.assertTrue(0 < view.x < 1 and 0 < view.y < 1 and view.z > 0, view)
                    eye = camera.matrix_world.translation
                    _, _, _, _, visible, _ = studio.scene.ray_cast(
                        graph, eye, (point - eye).normalized()
                    )
                    self.assertEqual(visible, studio.cove)
                    self.assertFalse(camera.animation_data)

        def test_strip_corners_above_floor(self):
            from mathutils import Vector

            for motion in ("", "A narrow highlight sweeps across the product."):
                bpy.ops.wm.read_factory_settings(use_empty=True)
                studio = product["_Studio"](
                    bpy, plan(f"A soap dispenser. {motion}"), "procedural", "."
                )
                studio.run()
                strip = studio.scene.objects["Reflection • strip"]
                self.assertEqual(bool(studio.sweep), bool(motion))
                for frame in (1, 48, 96):
                    studio.scene.frame_set(frame)
                    for x, y in itertools.product((-0.5, 0.5), repeat=2):
                        corner = strip.matrix_world @ Vector(
                            (x * strip.data.size, y * strip.data.size_y, 0)
                        )
                        self.assertGreater(corner.z / studio.scale, 0.5)

    @unittest.skipUnless(
        bpy.app.background and not bpy.data.filepath, "needs empty background Blender"
    )
    class OcclusionGeometryTest(unittest.TestCase):
        """Exercise the actual rays from a factory-startup background process."""

        def test_keyed_visibility(self):
            for prompt, mark, side, opening in [
                (
                    "A porcelain cup slowly turns from frames 8 to 65 until its hidden handle comes into view. Fixed camera slightly above the rim.",
                    "handle",
                    1,
                    True,
                ),
                ("A mug rotates 30 degrees to reveal its handle on the left.", "handle", -1, True),
                (
                    "A travel mug turns until the handle on the right disappears.",
                    "handle",
                    1,
                    False,
                ),
                (
                    "Camera arcs around a gooseneck kettle, revealing the spout on the left.",
                    "spout",
                    -1,
                    True,
                ),
                (
                    "A kettle turns 55 degrees over frames 11 to 45 while the camera orbits 35 degrees over frames 30 to 81 to reveal the handle on the right.",
                    "handle",
                    1,
                    True,
                ),
                ("A wristwatch turns to reveal its crown on the left.", "crown", -1, True),
                ("A toaster turns 45 degrees to reveal its lever on the right.", "lever", 1, True),
                ("A kettle turns 30 degrees to reveal its spout on the left.", "spout", -1, True),
                ("A soda can rotates to reveal its label.", "label", None, True),
                ("A smartphone turns to reveal the camera bump.", "camera bump", None, True),
            ]:
                with self.subTest(prompt=prompt):
                    bpy.ops.wm.read_factory_settings(use_empty=True)
                    spec = plan(prompt)
                    studio = product["_Studio"](bpy, spec, "procedural", ".")
                    report = studio.run()["feature_visibility"]
                    self.assertEqual(report["feature"], mark)
                    start, end = report["start"], report["end"]
                    hidden, shown = (start, end) if opening else (end, start)
                    self.assertGreater(hidden["samples"], 100)
                    self.assertEqual(hidden["occluded"], hidden["samples"])
                    self.assertEqual(hidden["visible"], 0)
                    self.assertGreater(shown["visible"], shown["samples"] * 0.5)
                    if side:
                        self.assertGreater(side * shown["screen_x"], 0.1)
                    self.assertEqual(studio.scene.frame_current, 1)
                    if spec["motion"]["lock"]:
                        self.assertIsNone(studio.scene.camera.animation_data)
                    if spec["motion"]["spin"] and not spec["motion"]["orbit"]:
                        self.assertEqual([start["frame"], end["frame"]], spec["window"])
                    if spec["motion"]["spin"] and spec["motion"]["orbit"]:
                        self.assertEqual((start["frame"], end["frame"]), (11, 81))

        def test_incorrect_pose_fails_closed(self):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            spec = plan("A mug turns to reveal the handle.")
            spec["shot"]["yaw"] = 0
            with self.assertRaisesRegex(ValueError, "expected hidden at start"):
                product["build"](spec, "procedural", ".")


class ArticulationTest(unittest.TestCase):
    def test_hinge_sequences(self):
        s = plan(
            "A brushed aluminum laptop with black keys. The lid opens to 112 degrees from frames 10 to 38, then closes from frames 65 to 90. Locked camera."
        )
        self.assertEqual(s["subject"], "laptop")
        self.assertEqual(s["colors"]["keys"], "black")
        self.assertEqual(s["articulation"]["mode"], "hinge")
        self.assertEqual(s["articulation"]["angle"], 112)
        self.assertEqual(s["articulation"]["poses"], [[10, 0], [38, 1], [65, 1], [90, 0]])
        self.assertEqual(s["windows"]["joint"], [10, 90])
        self.assertEqual(s["motion"]["spin"], 0)
        self.assertEqual(json.loads(json.dumps(s)), s)
        s = plan("A case of earbuds closes and then opens. Left side view.")
        self.assertEqual([v for _, v in s["articulation"]["poses"]], [1, 0, 0, 1])
        self.assertEqual(s["shot"]["yaw"], -90)
        self.assertIn(
            "hinge angle outside travel", plan("A laptop opens to 200 degrees")["unhandled"]
        )

    def test_rest_and_motion_are_distinct(self):
        for prompt, rest in [
            ("An open laptop", 1),
            ("A closed laptop", 0),
            ("An earbud case held open", 1),
        ]:
            s = plan(prompt + ". Fixed camera.")
            self.assertFalse(s["articulation"]["poses"])
            self.assertEqual(s["articulation"]["rest"], rest)
        s = plan("A box with a hinged lid that opens on a plinth.")
        self.assertEqual(s["articulation"]["mode"], "hinge")
        s = plan("A green gift box. Its lid slides left. Camera orbits 70 degrees.")
        self.assertEqual(s["articulation"]["mode"], "slide")
        self.assertEqual(s["articulation"]["direction"], -1)
        self.assertEqual(s["motion"]["orbit"], 70)

    def test_thread_and_drive(self):
        s = plan("A cosmetic jar. The lid unscrews then returns to the jar.")
        self.assertEqual(s["articulation"]["mode"], "screw")
        self.assertEqual(s["articulation"]["poses"][-1][1], 0)
        drive = product["_drive"]
        self.assertEqual(drive("screw", 0), (0, 0))
        self.assertEqual(drive("screw", 1), (1, 1))
        lift, rotation = drive("screw", 0.5)
        self.assertLess(lift, 0.2)
        self.assertEqual(rotation, 1)
        self.assertEqual(drive("hinge", 0.5), (0.5, 0.5))

    def test_actuator_repeats_and_hold(self):
        s = plan(
            "A pale blue hand soap dispenser with a white pump. Press the pump twice from frames 16 to 80."
        )
        self.assertEqual(s["colors"]["body"], "pale blue")
        self.assertEqual(s["colors"]["trim"], "white")
        track = s["articulation"]["actuator"]
        self.assertEqual([v for _, v in track], [0, 1, 1, 0, 1, 1, 0])
        samples = list(product["_samples"](track))
        self.assertEqual(samples[0], (16, 0))
        self.assertEqual(samples[-1], (80, 0))
        self.assertTrue(all(a[0] < b[0] for a, b in itertools.pairwise(samples)))
        self.assertTrue(all(0 <= v <= 1 for _, v in samples))
        self.assertGreater(len({v for _, v in samples}), 5)
        self.assertEqual(
            plan("The toaster lever is pressed and held down.")["articulation"]["actuator"][-1][1],
            1,
        )

    def test_practical_light(self):
        s = plan(
            "A blue desk lamp with a brushed steel arm. The bulb fades on with a warm amber glow over frames 15-70 while the camera orbits 35 degrees over frames 22-88."
        )
        self.assertEqual(s["colors"]["arm"], "steel")
        self.assertEqual(s["colors"]["light"], "warm amber")
        self.assertIn("brushed", s["finishes"]["arm"])
        self.assertEqual(s["power"], [[15, 0], [70, 1]])
        self.assertEqual(s["windows"]["camera"], [22, 88])
        self.assertEqual(s["motion"]["orbit"], 35)
        self.assertNotIn("changing illumination", s["unhandled"])
        s = plan("The desk lamp turns off over 2 seconds.")
        self.assertEqual(s["power"], [[1, 1], [48, 0]])
        self.assertEqual(s["motion"]["spin"], 0)
        self.assertFalse(s["motion"]["orbit"])
        self.assertEqual(plan("A flashlight pulses once.")["power"][-1][1], 0)
        self.assertIn(
            "changing illumination", plan("A blue mug. The key light turns on.")["unhandled"]
        )
        self.assertIn("lamp articulation", plan("A lamp. The shade tilts.")["unhandled"])

    def test_shift_guard(self):
        for text in [
            "A lamp turns on as its button is pressed.",
            "A laptop opens.",
            "A fan with spinning blades.",
        ]:
            s = plan(text + " Shift only the lens to the left.")
            self.assertFalse(s["articulation"]["poses"] or s["power"] or s["flags"]["rotor"])
            self.assertNotIn("actuator", s["articulation"])
            self.assertEqual(s["motion"], {"lock": True, "spin": 0, "orbit": 0, "push": 0})

    def test_rotor_acceleration(self):
        s = plan("A desk fan. Blades spin up and coast to a stop.")
        self.assertTrue(s["flags"]["rotor"] and s["flags"]["coast"] and s["flags"]["ramp"])
        phase = product["_rotor_phase"]
        samples = [phase(i / 20, True, True) for i in range(21)]
        self.assertEqual((samples[0], samples[-1]), (0, 1))
        self.assertEqual(sorted(samples), samples)
        self.assertLess(samples[1], 0.01)
        self.assertGreater(samples[-2], 0.99)


class StudioTest(unittest.TestCase):
    def test_pool_exposure_and_color(self):
        pool, rgb = product["_pool_light"], product["_rgb"]
        hue = "ffad56"
        for surface in ["ffffff", "black", "blue", "cobalt", "teal", "red", "walnut"]:
            with self.subTest(surface=surface):
                color, watts = pool(hue, surface, 3, 0.9)
                gain = watts * 0.9 / (math.tau * 3 / 0.9) ** 2
                reflected = [gain * c * (0.04 + 0.96 * r) for c, r in zip(color, rgb(surface))]
                self.assertGreater(max(reflected), 0.3)
                self.assertLess(max(reflected), 1.3)
                self.assertGreater(reflected[0], reflected[2])
                self.assertTrue(all(0 <= c <= 1 for c in color))
                self.assertAlmostEqual(pool(hue, surface, 6, 0.9)[1], 4 * watts)
                self.assertAlmostEqual(pool(hue, surface, 3, 0.45)[1], 8 * watts)
        self.assertGreater(pool(hue, "blue", 3, 1)[1], pool(hue, "white", 3, 1)[1])
        self.assertEqual(pool("0000ff", "red", 1, 1)[0][:2], (0, 0))

    def test_strip_clears_receiver(self):
        center = product["_strip_center"]
        for height in [0.6, 2, 4.5, 6]:
            span = max(5.8, 1.5 * height)
            for z in (height * 0.47 + 0.95, height * 0.51 + 0.38):
                self.assertGreater(center(z, span) - span / 2, 0.5)
        self.assertEqual(center(6, 5.8), 6)

    def test_stationary_views(self):
        for subject, angle, yaw, elev in [
            ("laptop", "stationary left profile", -90, 0),
            ("earbud case", "elevated right side view", 90, 34),
            ("kettle", "slightly elevated side view", 0, 19),
            ("vase", "front view from 32 degrees above", 0, 32),
            ("ceramic mug", "side profile with handle to the left", 180, 0),
            ("watch", "top down", None, 90),
        ]:
            with self.subTest(subject=subject):
                s = plan(f"A {subject}. {angle}.")
                self.assertTrue(s["motion"]["lock"])
                self.assertEqual(s["shot"]["yaw"], yaw)
                self.assertEqual(product["_view_height"](s["subject"], s["shot"], 4, False), elev)

    def test_detail_bindings(self):
        for kind, feature, obj in [
            ("laptop", "keyboard", "Keycap.012"),
            ("earbuds", "earbuds", "Acoustic pod.001"),
            ("phone", "camera bump", "Camera platform"),
            ("camera", "lens", "Front element"),
            ("pump", "nozzle", "Outlet"),
            ("kettle", "handle", "Loop handle"),
            ("watch", "crown", "Crown knurl.017"),
            ("serum", "dropper", "Dropper collar"),
        ]:
            match = product["_landmark"](kind, feature)
            self.assertTrue(match.fullmatch(obj))
            self.assertFalse(match.fullmatch("Studio floor"))
        s = plan(
            "An open laptop. Close up of the keyboard, dolly back to reveal the whole computer."
        )
        self.assertEqual(s["shot"]["feature"], "keyboard")
        self.assertEqual(s["motion"]["push"], -1)
        self.assertFalse(s["articulation"]["poses"])

    def test_independent_materials(self):
        s = plan(
            "A matte plum kettle with a matching handle and spout, brass knob on a white table."
        )
        self.assertEqual(s["matching"], ["handle", "spout"])
        self.assertEqual(s["colors"]["knob"], "brass")
        self.assertNotIn("metal", s["finishes"]["body"])
        s = plan("A pair of white earbuds in a matte-black charging case.")
        self.assertEqual(s["colors"]["buds"], "white")
        self.assertEqual(s["colors"]["body"], "black")
        s = plan("A glass serum bottle with gold collar and white rubber dropper.")
        self.assertTrue(s["glass"])
        self.assertEqual(s["colors"]["bulb"], "white")
        self.assertIn("opaque", s["finishes"]["bulb"])
        self.assertNotIn("opaque", s["finishes"]["body"])
        s = plan("An amber glass bottle with a cork stopper. The cork lifts out.")
        self.assertTrue(s["flags"]["cork"])
        self.assertTrue(s["articulation"]["poses"])

    def test_continuous_receiver(self):
        s = plan(
            "An ivory flask on a seamless white sweep. No visible plinth edges. Lens shift right."
        )
        self.assertTrue(s["flags"]["seamless"])
        self.assertFalse(s["flags"]["plinth"])
        verts, faces = product["_sweep_mesh"](False)
        self.assertTrue(all(len(f) == 4 for f in faces))
        self.assertEqual(len(verts), 2 * (len(faces) + 1))
        self.assertTrue(all(verts[i][2] == 0 for i in faces[0]))
        self.assertTrue(all(verts[i][2] == 0 for i in faces[1]))
        self.assertGreater(verts[1][0], 200)
        self.assertLess(verts[0][0], -200)
        for i, face in enumerate(faces):
            a, b, c, d = (verts[j] for j in face)
            self.assertGreater(b[0], a[0])
            self.assertGreaterEqual(c[1], b[1])
            self.assertGreaterEqual(c[2], b[2])
            self.assertGreater(math.dist(a, d), 0)
            if i:
                self.assertEqual(tuple(reversed(faces[i - 1][2:])), face[:2])
        self.assertTrue(
            plan("A lamp on a brass plinth against a seamless backdrop.")["flags"]["plinth"]
        )


if __name__ == "__main__":
    if "bpy" in sys.modules:
        suite = unittest.TestSuite(
            unittest.defaultTestLoader.loadTestsFromTestCase(case)
            for case in (OcclusionGeometryTest, PracticalGeometryTest)
        )
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not result.wasSuccessful() or result.skipped:
            raise RuntimeError("Blender geometry checks did not complete successfully")
    else:
        unittest.main()
