# Keep a moving foreground layer inside a render crop

A centre sampled once can be off screen while the beginning or end of the same
exposure is visible. Supply a bound for the **entire shutter interval**. The
experiment computes a half-open raster rectangle for the layer. It uses only
the Python standard library. The production renderer remains unchanged.

## Replay

From the checkout root, use Python 3.11 or newer.

```sh
python3 -B -m unittest discover -s tests -p test_shutter_crop.py
```

Here a point moves linearly from left to right. Its midpoint projects to x = −5.
By the end of the exposure it reaches column 40.

```python
from experiments.shutter_crop import Camera, Crop, shutter_crop

camera = Camera(100, 70, focal_px=50, focus_distance=10)
assert shutter_crop(camera, [(-11, 0, 10)], 0) is None
hull = [(-20, 0, 10), (-2, 0, 10)]
assert shutter_crop(camera, hull, 0) == Crop(0, 35, 41, 36)
assert shutter_crop(camera, None, 0) == Crop(0, 0, 100, 70)
```

The tests also put both endpoints outside the frame and move the centre back
through it along a cubic Bézier path. An independent witness follows rays from
pupil positions to the focus plane. It checks projected points along the curve
at varying depths, including finite extent and filter offsets.

## What the caller must know

- Use camera space with x to the right, y down and positive z forward. The
  optical centre is (width / 2, height / 2). Focal length in pixels, focus
  distance, aperture and pixel shape stay fixed. The pixels are square.
- Give a nonempty list or tuple of camera-space triples. Every centre over
  the exposure must be in their convex hull. The endpoints suffice for a
  linear segment. A polynomial Bézier curve stays inside the hull of **all**
  its control points. Sparse keyframes alone give no such guarantee.
- Enclose every contributing surface around that moving centre with one
  radius in scene units. Use the same units for focus distance and aperture
  radius. Supply a per-axis filter bound in pixels including any additional
  finite sampling support required by the caller.
- Coordinates and lens parameters accept finite Python integers, floats and
  fractions. A float is treated as its exact stored value. Include upstream
  uncertainty in the supplied bounds. Dimensions are positive integers.
- Floor projected coordinates to select pixels. An exact integer maximum
  retains that column or row. `Crop(left, top, right, bottom)` uses exclusive
  stops and a top-left origin. Map to the renderer’s coordinate convention
  separately and verify the resulting raster dimensions.

An unknown hull or radius supplied as `None` returns a full frame. So does
possible contact with the camera plane. A result of `None` means the entire
bound misses the frame. A malformed parameter raises an error. Never skip a
render on an error.

## Why the rectangle contains the projection

For a point (X, Y, Z) and pupil coordinate a the horizontal position is

```text
width / 2 + f * ((X - a) / Z + a / focus_distance)
```

The vertical formula uses height, Y and the vertical pupil coordinate.
Each sphere fits inside a cube of radius r along each axis. The sum of
the centre hull and that cube is the convex hull of all control points
translated by the eight cube corners.

Fix a pupil position. For a convex combination of vertices at positive
depths, the projected coordinate is a convex combination of their projected
coordinates with weights proportional to each original weight times its
vertex depth. The extrema therefore occur among those vertices. At each
vertex the pupil contribution is linear in a. Taking both aperture extrema
adds a margin of `aperture_radius * abs(f / focus_distance - f / Z)`.
Testing both depths at each control point retains the correlation between
depth and position. The remaining margins are the cube’s projected half
extent and filter radius. Fraction arithmetic keeps rounding out of the
calculation until the final pixel selection.

## Use a full frame when support is uncertain

This derivation covers the geometric support of an isolated layer with the
stated lens model. A shadow, reflection, scattered light, unbounded filter,
lens distortion, moving focus or changed camera can require a different
bound. Require full-frame controls before enabling a crop on a renderer.
Compare alpha across the whole frame and colour wherever alpha is nonzero.
Verify border coordinates, sampling, shutter settings, denoising and
compositing separately. The synthetic tests establish no speed ratio or
renderer equivalence. To withdraw the experiment, stop importing this
module or revert its integration commit.
