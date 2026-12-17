# Frame a stationary product with a moving film gate

Run only on generated perspective cameras with a horizontal sensor, fixed viewpoint, square pixels and static objects. This routine lives in the optional shot compiler. Rebuilding a shot writes a new project.

The controller reads explicit width, height and initial distances from a frame edge in pixels. A percentage of frame width or height is also supported. It uses evaluated Blender geometry for the visible product hierarchy, including curve tessellation, bevels and text. The limits refer to the whole geometric silhouette. A point inside the silhouette, such as a label center or a dial needle, is outside this contract.

At a fixed nodal point, projected distances from the optical center scale linearly with focal length. For original coordinate x, focal multiplier k and horizontal lens shift s, the new coordinate is

```text
x' = 320 + k(x − 320) − 640s
y' = 180 + k(y − 180) + 640t
```

Here y grows downward and t is vertical lens shift. Both shifts are normalized by the pixel width. The solver reserves room for the entire requested travel and takes the tightest admissible scale. It uses exact dimensions where supplied, centers unconstrained axes over the move, and offsets the optical center for required edges. It rejects incompatible aspect ratios, near-plane clipping and impossible edges. Smoothstep travel is monotone, so the two endpoints bound every intermediate projection of each static vertex. Reprojection through Blender must agree with each solution within 0.01 pixels.

## Development checks

`python -m pytest tests/test_take_compose.py` checks 400 synthetic boxes including all four directions. Under Blender 4.5.18 four additional scratch builds checked an insulated flask, ceramic mug, kettle and headphones. The flask's requested height of 220 pixels and top margin of 38 produced top and bottom coordinates of 38 and 258 at the start and 96 and 316 at the end. A mug specified as 280 pixels wide and 200 from the left edge occupied horizontal coordinates 200–480 then 110–390. The largest absolute geometric reprojection discrepancy across all four checks was below 0.00003 pixels. These results do not certify edge contrast, perceived center, occlusions, silhouette identification or creative acceptance.
