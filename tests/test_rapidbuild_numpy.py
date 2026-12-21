"""Numerical parity with Forge/Alloy. Also runnable with unittest and NumPy alone."""

import math
import random
import unittest
from array import array
from importlib.util import find_spec
from types import SimpleNamespace as NS

from experiments import alloy_extract, forge_audit
from experiments.rapidbuild_reopen import Projection, pack_mesh


class Items(list):
    """Expose both Blender's item view and its flat bulk-read API."""

    def foreach_get(self, key, dst):
        values = [getattr(item, key) for item in self]
        dst[:] = values if key == "material_index" else [v for row in values for v in row]


def mesh():
    rng = random.Random(44)
    # Store input at Blender precision before either implementation reads it.
    points = [tuple(array("f", (rng.uniform(-5, 5) for _ in range(3)))) for _ in range(48)]
    normals = [tuple(array("f", (rng.uniform(-1, 1) for _ in range(3)))) for _ in range(99)]
    normals[:3] = [(0, -0.0, 2), (1e-38, 3e-38, 0), (1e36, 1e38, 1e37)]
    normals[:3] = [tuple(array("f", xyz)) for xyz in normals[:3]]
    return NS(
        calc_loop_triangles=lambda: None,
        vertices=Items(NS(co=xyz) for xyz in points),
        loops=range(99),
        corner_normals=Items(NS(vector=n) for n in normals),
        loop_triangles=Items(
            NS(
                vertices=(0, i + 1, i + 2),
                loops=(3 * i + 1, 3 * i, 3 * i + 2),
                material_index=i % 2,
            )
            for i in range(33)
        ),
    )


SURFACES = [(0.5, 0.3, 0.1, 0.7, 0.32, 0.0), (0.27, 0.58, 0.73, 0.95, 0.27, 1.0)]


@unittest.skipUnless(find_spec("numpy"), "requires Blender's NumPy or equivalent")
class BulkGeometry(unittest.TestCase):
    def test_reference_bytes_split_normals_slots_and_padding(self):
        sample = mesh()
        expected = alloy_extract.pack_mesh(sample, SURFACES)
        actual = pack_mesh(sample, SURFACES)
        self.assertEqual(actual, expected)
        self.assertEqual(actual, memoryview(expected))
        sample.corner_normals[7].vector = (0, 0, 1)
        self.assertNotEqual(pack_mesh(sample, SURFACES), memoryview(expected))

    def test_invalid_mesh(self):
        for label, damage in [
            ("empty", lambda m: m.loop_triangles.clear()),
            ("nonfinite", lambda m: setattr(m.vertices[-1], "co", (0, math.inf, 0))),
            ("normals", lambda m: m.corner_normals.pop()),
            ("normal", lambda m: setattr(m.corner_normals[4], "vector", (0, 0, 0))),
            ("normal", lambda m: setattr(m.corner_normals[5], "vector", (0, math.nan, 0))),
            ("slot", lambda m: setattr(m.loop_triangles[3], "material_index", -1)),
            ("slot", lambda m: setattr(m.loop_triangles[3], "material_index", 2)),
            ("vertex", lambda m: setattr(m.loop_triangles[4], "vertices", (-1, 2, 3))),
            ("corner", lambda m: setattr(m.loop_triangles[5], "loops", (1, 2, 99))),
        ]:
            with self.subTest(label=label):
                sample = mesh()
                damage(sample)
                with self.assertRaisesRegex(ValueError, label):
                    pack_mesh(sample, SURFACES)

    def test_unclipped_projection_matches_repeated_views(self):
        projector = Projection()
        camera = NS(clip_start=0.1, clip_end=10)
        wheels = [[v.co for v in mesh().vertices], [(-3, -2, 1), (2, 3, 2)]]
        for offset in (-0.21, 0.5, 0.62):
            clip = [(3, 0.7, -0.4, offset), (1, 3, 0.2, 0), None, (0.1, -0.1, 0.5, 5)]
            for points in wheels:
                self.assertEqual(
                    projector(points, clip, camera), forge_audit.screen_bounds(points, clip, camera)
                )
        self.assertEqual(len(projector.coordinates), 2)

    def test_all_depth_limits_and_projection_finiteness(self):
        project = Projection()
        clip = [(1, 0, 0, 0), (0, 1, 0, 0), None, (0, 0, 1, 0)]
        camera = NS(clip_start=0.5, clip_end=2)
        points = [(1, 0, 0.5), (0, 1, 2)]
        self.assertEqual(project(points, clip, camera), [0.5, 0.5, 1.5, 0.75])
        for bad in (-1, 0.4999, 2.0001, math.nan):
            with self.assertRaisesRegex(forge_audit.gear.Mismatch, "depth"):
                project([*points, (0, 0, bad)], clip, camera)
        clip[0] = (1, 0, 0, math.inf)
        with self.assertRaisesRegex(forge_audit.gear.Mismatch, "projection"):
            project(points, clip, camera)
