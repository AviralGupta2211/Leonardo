# Product feature visibility

For a request such as “Orbit the kettle until its hidden spout emerges on the left,” the planner records the landmark, start and end states and optional screen side in `shot.occlusion`. The separate `shot.feature` field still controls detail framing. The visible endpoint can also come first.

The planner chooses the starting yaw from the landmark's local axis and the signed difference between camera orbit and product rotation. It preserves explicit travel and timing. The supported landmarks include side handles on mugs, kettles and flasks, kettle spouts, watch crowns, toaster levers, phone camera modules and front print on selected opaque products. Known conflicts such as a full revolution with no relative change, a lens-only shift or a glass vessel enter `unhandled`.

After keying the scene, the builder projects deterministic face samples from the evaluated landmark at both ends of the combined motion window. A hidden endpoint requires another product part to block every sample. A visible endpoint requires at least half the samples to hit the landmark first. A specified side requires the mean visible horizontal coordinate to be more than 0.05 from center in normalized device coordinates. Cropped rays and misses provide no evidence. The only set surface traversed is the transparent back of the studio sweep.

Successful builds return counts and coordinates in `feature_visibility`. A failed measurement raises `ValueError` with the frame and counts. This is a sampled geometry test, so it cannot certify every pixel, optical transmission, or the path between endpoints. Only one transition is planned per shot. A short arc can fail when the feature projects beyond the body at the intended hidden pose. A 45° left watch-crown reveal failed this check while a quarter turn passed.

## Reproduction

Run the scoped Python tests from Foundry with `python -m pytest -q tests/test_take_product.py`. The same file has a geometry-only entry point for a fresh background process. It resets the in-memory factory scene between cases.

```sh
Blender -b -t 1 --factory-startup --offline-mode --disable-autoexec --python-exit-code 1 --python tests/test_take_product.py
```
