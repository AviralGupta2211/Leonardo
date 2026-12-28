"""Sparse, source-only holdouts for a native-resolution composite.

Freeze the disks on the original before looking at the solve. Use lossless RGB
in the same transfer function and range. A changed foreground pixel is a leak
even if none of the supplied layers admits painting it. Check unchanged controls
for registration, resampling or encoding errors before attributing a leak.

Exposed disks witness an open line of sight. Matching RGB there is possible
even with a visible insert. Test recovery against the insert's unoccluded
opacity, and report how much actually intersected the disks. Uncertain disks
are descriptive only. There is no fractional ground truth at a blurred edge.
"""

from collections.abc import Iterable, Mapping

import numpy as np

Sample = Mapping[str, object]
_LABELS = ("foreground", "exposed", "uncertain", "unchanged")


def _index(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < 0:
        raise ValueError("frame, x, y and radius must be non-negative integers")
    return int(value)


def _disks(frame: int, samples: Iterable[Sample], height: int, width: int) -> np.ndarray:
    labels = np.zeros((height, width), dtype=np.uint8)
    for sample in samples:
        if _index(sample["frame"]) != frame:
            continue
        x, y, r = (_index(sample[k]) for k in ("x", "y", "radius"))
        if x - r < 0 or y - r < 0 or x + r >= width or y + r >= height:
            raise ValueError("disk extends outside the native frame")
        code = 1 + _LABELS.index(sample["label"])
        box = labels[y - r : y + r + 1, x - r : x + r + 1]
        dy, dx = np.ogrid[-r : r + 1, -r : r + 1]
        disk = dx * dx + dy * dy <= r * r
        if np.any(disk & (box != 0) & (box != code)):
            raise ValueError("conflicting labels on the same pixel")
        box[disk] = code
    return labels


def _plane_values(plane: np.ndarray, shape: tuple, pixels: tuple) -> np.ndarray:
    if plane.shape != shape:
        raise ValueError("layers must match the native H x W grid")
    if plane.dtype.type in (np.uint8, np.uint16):
        return plane[pixels].astype(np.float64) / np.iinfo(plane.dtype).max
    if plane.dtype.kind not in "bf" or not (plane.min() >= 0 and plane.max() <= 1):
        raise ValueError("expected a finite unit layer or full-range uint8/uint16")
    return plane[pixels].astype(np.float64)


def _measure(label: str, delta: np.ndarray, planes: dict[str, np.ndarray]) -> dict:
    result = {
        "pixels": int(delta.size),
        "changed_pixels": int(np.count_nonzero(delta)),
        "max_delta16": int(delta.max()),
    }
    for name, values in planes.items():
        result[f"{name}_mean"] = float(values.mean())
        result[f"{name}_nonzero_pixels"] = int(np.count_nonzero(values))
        if label in ("foreground", "unchanged") and name in ("alpha", "shadow"):
            result[f"{name}_mae"] = result[f"{name}_mean"]
    if label in ("foreground", "exposed") and "visibility" in planes:
        visible = planes["visibility"]
        target = int(label == "exposed")
        result["visibility_mae"] = float(np.abs(visible - target).mean())
        result["visibility_miss_pixels"] = int(np.count_nonzero((visible >= 0.5) != target))
    if label == "exposed" and "alpha" in planes and "support" in planes:
        alpha, support = planes["alpha"], planes["support"]
        result["alpha_mae"] = float(np.abs(alpha - support).mean())
        result["suppressed_pixels"] = int(np.count_nonzero(alpha < 0.5 * support))
    return result


def audit_frame(
    frame: int,
    original: np.ndarray,
    composite: np.ndarray,
    samples: Iterable[Sample],
    *,
    support: np.ndarray | None = None,
    visibility: np.ndarray | None = None,
    alpha: np.ndarray | None = None,
    shadow: np.ndarray | None = None,
) -> dict:
    """Measure one annotated frame. Results contain only populated groups.

    Each sample supplies zero-based frame, x, y, radius and label. Coordinates
    are integer pixel centres from the top left. Closed disks of one label
    form a union. Use foreground for protected interiors, exposed for clear
    witnesses, uncertain for mixed edges and unchanged for distant controls.

    RGB arrays are H x W x 3, independently uint8 or uint16. Compare exactly
    after expanding uint8 by 257. Optional H x W layers are bool, float [0,1]
    or full-range uint8/uint16. Support is projected opacity before occlusion,
    visibility is transmittance (one means clear), alpha is applied insert
    opacity and shadow is applied shadow strength (zero means no darkening).

    The labels group covers every sampled pixel. The optional overlap group
    repeats the measurements on positive support only. Visibility misses use a 0.5 cutoff.
    Suppressed pixels retain less than half the exposed opacity. These are
    diagnostics, independent of exact RGB leakage. Missing layers omit metrics.
    """
    frame = _index(frame)
    if original.shape != composite.shape or original.ndim != 3 or original.shape[2] != 3:
        raise ValueError("expected two aligned H x W x 3 RGB frames")
    if any(a.dtype.type not in (np.uint8, np.uint16) for a in (original, composite)):
        raise ValueError("RGB must be uint8 or uint16")
    shape = original.shape[:2]
    labels = _disks(frame, samples, *shape)
    pixels = np.nonzero(labels)
    codes = labels[pixels]
    if not codes.size:
        raise ValueError("no annotations for this frame")

    def rgb16(image: np.ndarray) -> np.ndarray:
        return image[pixels].astype(np.int32) * (257 if image.dtype == np.uint8 else 1)

    delta = np.abs(rgb16(original) - rgb16(composite)).max(axis=1)
    layers = {"support": support, "visibility": visibility, "alpha": alpha, "shadow": shadow}
    planes = {k: _plane_values(v, shape, pixels) for k, v in layers.items() if v is not None}

    def groups(selected: np.ndarray) -> dict:
        result = {}
        for code, label in enumerate(_LABELS, 1):
            mask = selected & (codes == code)
            if mask.any():
                result[label] = _measure(
                    label, delta[mask], {k: v[mask] for k, v in planes.items()}
                )
        return result

    report = {"frame": frame, "labels": groups(codes > 0)}
    if support is not None:
        report["overlap"] = groups(planes["support"] > 0)
    return report


def summarize(audits: Iterable[dict], *, expected_frames: Iterable[int]) -> dict:
    """Count unique frame-pixels and identify gaps and possible failed reveals.

    Supply the frozen frame indices, including missing observations. For a
    post-crossing test restrict both inputs to that phase. A fully suppressed
    frame needs positive exposed overlap and applied alpha below half the
    projected value at every such pixel. Keep missing support, zero overlap
    and missing applied alpha distinct from evidence of successful recovery.
    No exposed change means identical RGB across positive exposed overlap.
    Inspect these frames even when the layer reports successful recovery.
    """
    expected = {_index(i) for i in expected_frames}
    if not expected:
        raise ValueError("expected_frames must contain at least one index")
    seen = set()
    counts = {label + "_pixels": 0 for label in _LABELS}
    counts.update(
        leak_pixels=0,
        control_changed_pixels=0,
        foreground_overlap_pixels=0,
        exposed_overlap_pixels=0,
        changed_exposed_overlap_pixels=0,
        leak_overlap_pixels=0,
        suppressed_pixels=0,
    )
    frames = {
        name: []
        for name in (
            "leak",
            "control_changed",
            "missing_support",
            "no_foreground_overlap",
            "no_exposed_overlap",
            "no_exposed_change",
            "missing_exposed_alpha",
            "fully_suppressed",
        )
    }
    for row in audits:
        i = _index(row["frame"])
        if i not in expected or i in seen:
            raise ValueError("unexpected or duplicate frame")
        seen.add(i)
        for label, group in row["labels"].items():
            counts[label + "_pixels"] += group["pixels"]
        for label, event in (("foreground", "leak"), ("unchanged", "control_changed")):
            changed = row["labels"].get(label, {}).get("changed_pixels", 0)
            counts[event + "_pixels"] += changed
            if changed:
                frames[event].append(i)
        if "overlap" not in row:
            frames["missing_support"].append(i)
            continue
        protected = row["overlap"].get("foreground", {})
        if "foreground" in row["labels"] and not protected:
            frames["no_foreground_overlap"].append(i)
        counts["foreground_overlap_pixels"] += protected.get("pixels", 0)
        counts["leak_overlap_pixels"] += protected.get("changed_pixels", 0)
        if "exposed" not in row["labels"]:
            continue
        exposed = row["overlap"].get("exposed")
        if not exposed:
            frames["no_exposed_overlap"].append(i)
            continue
        counts["exposed_overlap_pixels"] += exposed["pixels"]
        counts["changed_exposed_overlap_pixels"] += exposed["changed_pixels"]
        if not exposed["changed_pixels"]:
            frames["no_exposed_change"].append(i)
        if "suppressed_pixels" not in exposed:
            frames["missing_exposed_alpha"].append(i)
            continue
        counts["suppressed_pixels"] += exposed["suppressed_pixels"]
        if exposed["suppressed_pixels"] == exposed["pixels"]:
            frames["fully_suppressed"].append(i)
    return {
        "frames": sorted(seen),
        "missing_frames": sorted(expected - seen),
        **counts,
        **{name + "_frames": sorted(ids) for name, ids in frames.items()},
    }
