# Predeclared test for camera transfer

[Issue #253](https://github.com/AviralGupta2211/Leonardo/issues/253). Compare at the same pixel density.
Freeze the crop code and this protocol before generating the independent challenge.

**Supported case.** A resolved, opaque, isolated silhouette with nearly constant
foreground radiance across the edge. The input is scene-linear associated RGBA
with a box filter, square pixels and three guard pixels. Require explicit selection.
The normal fallback is the previous bilinear rule. Render the original camera
whenever a decision about the lens, filter or matte cannot be justified.

Compare nearest, bilinear, the line reconstruction, signed Catmull-Rom and
signed Lanczos-3. Retain negative lobes and HDR values when measuring. Measure
an extra clipped Lanczos control on alpha. Report its clipping cost separately.
Do not use a reference image to guide a reconstruction.

- Development. Use 24 original 192 × 120 poses from each target, cropped
  to 172 × 100. Move the crop by a changing fractional amount in each axis.
  Score quad, rectangles, circle and notch as resolved edges. Require at least
  50% lower normalized absolute coverage and temporal residual error than
  bilinear on *each*, and lower aggregate coverage error than either signed kernel.
  Require no alpha excursion beyond 0.000001 and relative drift of total covered
  area below 0.000002 when nothing can leave the frame.
- Stress. Record every result for subpixel threads, line pairs, two-colour
  occlusion and partial transparency. The sharp and soft choices are both
  evidence. Flag losses. Retain the ordinary fallback.
- Fresh trial. A separate contributor generates a new resolved case and
  adverse cases after the kernel is frozen. Report the same measures, including
  failures. Require the same coverage and temporal improvement for any new
  resolved case before recommending it.
- Blender. Five independently sampled box-filtered camera pairs and an alternate
  filter. Measure noise with a repeated native shift render. The whole cutout
  includes unresolved features. Report wins and losses, including the largest
  discrepancy. No blanket acceptance threshold for that mixed subject.
- Cost. Report all modes at the same size, including input checks, with warm-up,
  rotated order, repetitions and temporary storage. Report file, build and
  compute costs separately. Claim no renderer acceleration.

Normalize absolute alpha error by reference coverage. For temporal error
compare consecutive changes of the error image in screen space, normalized
by the current reference coverage. This includes error moving with the subject.
Measure unclamped RGB error over both black and white. Record absolute peaks
even when the integrated measure improves. A small mean can hide a bad contour.
