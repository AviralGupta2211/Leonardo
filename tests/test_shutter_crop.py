"""Synthetic projection witnesses for the shutter crop. No external assets."""

import math
import unittest
from dataclasses import replace
from fractions import Fraction as Q
from itertools import pairwise, product

from experiments.shutter_crop import Camera, Crop, shutter_crop

CAM = Camera(100, 70, focal_px=50, focus_distance=10)
ALL = Crop(0, 0, 100, 70)
CENTRE = [(0, 0, 10)]


def cubic(controls, t):
    """de Casteljau evaluation in camera space, before projection."""
    level = controls
    for _ in range(3):
        level = [tuple(a + (b - a) * t for a, b in zip(p, q)) for p, q in pairwise(level)]
    return level[0]


def pixel(cam, point, lens, offset):
    """Follow a ray through the pupil to the focus plane, then project that point."""
    u, v, depth = point
    distance = cam.focus_distance
    along = Q(distance) / depth
    result = []
    for coord, origin, shift, size in zip((u, v), lens, offset, (cam.width, cam.height)):
        focused = origin + (coord - origin) * along
        result.append(math.floor((focused * cam.focal_px / distance) + Q(size, 2) + shift))
    return tuple(result)


class ShutterCropTests(unittest.TestCase):
    def test_midpoint_misses_a_crossing(self):
        self.assertIsNone(shutter_crop(CAM, [(-11, 0, 10)], 0))
        self.assertEqual(shutter_crop(CAM, [(-20, 0, 10), (-2, 0, 10)], 0), Crop(0, 35, 41, 36))

    def test_closed_contacts_and_half_open_raster(self):
        self.assertEqual(shutter_crop(CAM, [(-10, -7, 10)], 0), Crop(0, 0, 1, 1))
        self.assertIsNone(shutter_crop(CAM, [(10, 0, 10)], 0))
        self.assertIsNone(shutter_crop(CAM, [(0, 7, 10)], 0))
        self.assertIsNone(shutter_crop(CAM, [(0, -8, 10)], 0))
        self.assertEqual(shutter_crop(CAM, [(9, -6, 10)], 1), Crop(86, 0, 100, 13))
        self.assertEqual(shutter_crop(Camera(1, 1, 1, 1), CENTRE, 0), Crop(0, 0, 1, 1))

    def test_finite_radius_and_filter(self):
        self.assertEqual(shutter_crop(CAM, [(0, 0, 6)], 1), Crop(40, 25, 61, 46))
        wide = replace(CAM, filter_px=Q(3, 2))
        self.assertEqual(shutter_crop(wide, CENTRE, 0), Crop(48, 33, 52, 37))
        self.assertEqual(shutter_crop(wide, [(10, 0, 10)], 0), Crop(98, 33, 100, 37))

    def test_lens_support_on_both_sides_of_focus(self):
        wide = replace(CAM, aperture_radius=1)
        self.assertEqual(shutter_crop(wide, CENTRE, 0), Crop(50, 35, 51, 36))
        self.assertEqual(shutter_crop(wide, [(0, 0, 5)], 0), Crop(45, 30, 56, 41))
        self.assertEqual(shutter_crop(wide, [(0, 0, 20)], 0), Crop(47, 32, 53, 38))

    def test_depth_tracks_horizontal_motion(self):
        # Both centres lie on one ray. Pairing the second x with the first z wastes pixels.
        path = [(-1, 0, 2), (-5, 0, 10)]
        self.assertEqual(shutter_crop(CAM, path, 0), Crop(25, 35, 26, 36))

    def test_numerical_edges(self):
        cam = Camera(100, 70, 1, 1)
        x = math.nextafter(1.0, 0.0)
        self.assertEqual(50 + x, 51)
        self.assertEqual(shutter_crop(cam, [(x, 0, 1)], 0), Crop(50, 35, 51, 36))
        tiny = math.nextafter(0.0, 1.0)
        huge = replace(cam, focal_px=1e290)
        self.assertEqual(shutter_crop(huge, [(0, 0, tiny)], 0), Crop(50, 35, 51, 36))
        self.assertEqual(shutter_crop(huge, [(0, 0, tiny)], tiny), ALL)

    def test_unknown_or_possible_camera_plane_intersection(self):
        for hull, radius in [(None, 1), (CENTRE, None), ([(0, 0, -5)], 0), (CENTRE, 10)]:
            self.assertEqual(shutter_crop(CAM, hull, radius), ALL)
        self.assertEqual(shutter_crop(CAM, [(0, 0, 1), (1, 1, -1)], Q(1, 4)), ALL)

    def test_invalid_model(self):
        for field, value in [
            ("width", True),
            ("height", 1.5),
            ("height", 0),
            ("width", -3),
            ("focal_px", -2),
            ("focus_distance", 0),
            ("aperture_radius", -1),
            ("filter_px", -1),
            ("focal_px", math.inf),
            ("aperture_radius", math.nan),
        ]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                shutter_crop(replace(CAM, **{field: value}), CENTRE, 1)
        for bad in [[], [(0, 1)], [(False, 0, 1)], [(0, 0, -1), (math.nan, 0, 1)], ""]:
            with self.assertRaises(ValueError):
                shutter_crop(CAM, bad, 1)
        for bad in [-1, math.inf, False, "1"]:
            with self.assertRaises(ValueError):
                shutter_crop(CAM, CENTRE, bad)
        with self.assertRaises(TypeError):
            shutter_crop(None, CENTRE, 1)

    def test_curved_path_with_lens_and_filter(self):
        cam = Camera(101, 71, 50, 11, Q(3, 4), Q(3, 2))
        path = [(-25, 0, 15), (14, -7, 9), (17, 4, 9), (-24, 0, 13)]
        radius = Q(1, 2)
        # Endpoints alone say to skip this exposure. The cubic crosses the picture.
        self.assertIsNone(shutter_crop(cam, path[::3], radius))
        bounds = shutter_crop(cam, path, radius)
        self.assertIsNotNone(bounds)
        self.assertNotEqual(bounds, Crop(0, 0, 101, 71))
        directions = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (Q(3, 5), Q(4, 5))]
        offsets = list(product((-cam.filter_px, cam.filter_px), repeat=2))
        hits = 0
        for index in range(33):
            centre = cubic(path, Q(index, 32))
            for signs in product((-1, 1), repeat=3):
                # Cube corners also test the slack in the enclosing sphere bound.
                point = tuple(a + radius * b for a, b in zip(centre, signs))
                for direction, delta in product(directions, offsets):
                    lens = tuple(cam.aperture_radius * a for a in direction)
                    x, y = pixel(cam, point, lens, delta)
                    if 0 <= x < cam.width and 0 <= y < cam.height:
                        hits += 1
                        self.assertTrue(bounds.left <= x < bounds.right)
                        self.assertTrue(bounds.top <= y < bounds.bottom)
        self.assertGreater(hits, 1000)
