"""Compare aligned straight RGBA samples without a renderer or a quality threshold.

All colour arithmetic is display-referred. Work in integer units of 1/255² to
keep both composites exact, including differences smaller than one output code.
Hidden RGB is immaterial. Means pool the union of nonzero alpha pixels, so a
larger transparent crop or extra empty holds cannot improve the spatial score.
Relative error divides the sum of per-pixel maximum errors by the sum of
per-pixel maximum alphas. This stays in [0, 1] and adding faint haze to clear
pixels cannot dilute it, since each such pixel contributes equally to both sums.
"""

from copy import deepcopy

import numpy as np

_UNIT = 255 * 255


def _bounds(x, y, mask):
    """Return half-open crop coordinates [left, top, right, bottom]."""
    if not mask.any():
        return None
    xs, ys = x[mask], y[mask]
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def _geometry(x, y, rgba):
    """Measure alpha-weighted pixel centres and straight RGB in [0, 1]."""
    alpha = rgba[3]
    mass = int(alpha.sum(dtype=np.int64))
    return {
        "ink": mass / 255,  # area in fully opaque pixels
        "bbox": _bounds(x, y, alpha > 0),
        "centroid": [int(axis @ alpha) / mass + 0.5 for axis in (x, y)] if mass else None,
        "rgb": ((rgba[:3] * alpha).sum(axis=1, dtype=np.int64) / (255 * mass)).tolist()
        if mass
        else None,
    }


def _means(sums, pixels, error, ink):
    alpha, *rgb = (sums / (_UNIT * max(1, pixels))).tolist()
    return {
        "mean_alpha": alpha,
        "mean_black": sum(rgb[:3]) / 3,
        "mean_white": sum(rgb[3:]) / 3,
        "mean_black_rgb": rgb[:3],
        "mean_white_rgb": rgb[3:],
        "relative_error": error / max(1, ink),
    }


class Series:
    """Stream consecutive frames of a fixed crop. Retain only the previous residual.

    Pixel errors use the largest absolute difference across alpha and all six
    composite channels. Time residuals compare signed candidate and reference
    frame-to-frame changes at the same coordinates, including disappearing ink.
    They use the same maximum over channels divided by two (opposite full swings
    score one), averaged over the union of both frames' supports.

    Bounds are half-open crop coordinates. Displacement is the candidate minus
    reference ink centroid in pixels [dx, dy], undefined when either is clear.
    """

    def __init__(self):
        self._frames = []
        self._sums = np.zeros(7, dtype=np.int64)
        self._error = self._ink = 0
        self._previous = None

    def add(self, frame: int, reference: np.ndarray, candidate: np.ndarray) -> None:
        """Add one aligned H×W×4 pair. Caller buffers can be reused immediately."""
        if isinstance(frame, bool) or not isinstance(frame, (int, np.integer)):
            raise TypeError("expected an integer frame number")
        frame = int(frame)
        if self._frames and frame != self._frames[-1]["frame"] + 1:
            raise ValueError("expected consecutive frames")
        for image in (reference, candidate):
            if (
                type(image) is not np.ndarray
                or image.dtype != np.uint8
                or image.ndim != 3
                or image.shape[2] != 4
                or not image.size
                or image.shape != reference.shape
                or (self._previous is not None and image.shape[:2] != self._previous[0].shape)
            ):
                raise ValueError("expected a fixed pair of equal, nonempty uint8 RGBA arrays")

        active = (reference[..., 3] | candidate[..., 3]) != 0
        union = active if self._previous is None else active | self._previous[0]
        y, x = np.nonzero(union)
        ref = np.ascontiguousarray(reference[y, x].T, dtype=np.int32)
        got = np.ascontiguousarray(candidate[y, x].T, dtype=np.int32)
        alpha = (got[3] - ref[3]) * 255
        black = got[:3] * got[3] - ref[:3] * ref[3]
        # On white the uncovered background contributes (1 - alpha) per channel.
        signed = np.vstack((alpha, black, black - alpha))
        absolute = np.abs(signed)
        peak = absolute.max(axis=0)
        sums = absolute.sum(axis=1, dtype=np.int64)
        error = int(peak.sum(dtype=np.int64))
        ink = 255 * int(np.maximum(ref[3], got[3]).sum(dtype=np.int64))
        current = active[y, x]
        pixels = int(current.sum())
        source, delivery = _geometry(x, y, ref), _geometry(x, y, got)
        displacement = None
        if source["ink"] and delivery["ink"]:
            displacement = [b - a for a, b in zip(source["centroid"], delivery["centroid"])]

        # Boolean selection from the joint row-major scan preserves the order of
        # each frame's sparse samples. Save a copy before differencing in place.
        next_state = (active, signed[:, current])
        time_residual = time_peak = time_bbox = None
        if self._previous is not None:
            old_mask, old_signed = self._previous
            signed[:, old_mask[y, x]] -= old_signed
            temporal = np.abs(signed).max(axis=0)
            time_residual = int(temporal.sum(dtype=np.int64)) / (2 * _UNIT * max(1, x.size))
            time_peak = int(temporal.max(initial=0)) / (2 * _UNIT)
            time_bbox = _bounds(x, y, temporal > 0)

        self._previous = next_state
        self._sums += sums
        self._error += error
        self._ink += ink
        self._frames.append(
            {
                "frame": frame,
                "pixels": pixels,
                "changed_pixels": int(np.count_nonzero(peak)),
                "diff_bbox": _bounds(x, y, peak > 0),
                "reference": source,
                "candidate": delivery,
                "displacement": displacement,
                **_means(sums, pixels, error, ink),
                "peak": int(peak.max(initial=0)) / _UNIT,
                "time_residual": time_residual,
                "time_peak": time_peak,
                "time_bbox": time_bbox,
            }
        )

    def report(self) -> dict:
        """Return a snapshot. Worst frame maximizes channel MAE, peak frame a single error.

        Ties choose the first frame. Time means weight each adjacent pair equally,
        including empty holds. A single frame has no temporal comparison.
        """
        if not self._frames:
            raise ValueError("no frames to compare")
        frames = self._frames
        pixels = sum(f["pixels"] for f in frames)
        worst = max(
            frames, key=lambda f: max(f["mean_alpha"], *f["mean_black_rgb"], *f["mean_white_rgb"])
        )
        peak = max(frames, key=lambda f: f["peak"])
        pairs = frames[1:]
        return {
            "count": len(frames),
            "pixels": pixels,
            "changed_pixels": sum(f["changed_pixels"] for f in frames),
            **_means(self._sums, pixels, self._error, self._ink),
            "peak": peak["peak"],
            "peak_frame": peak["frame"],
            "worst_frame": worst["frame"],
            "mean_time_residual": sum(f["time_residual"] for f in pairs) / len(pairs)
            if pairs
            else None,
            "peak_time_residual": max((f["time_peak"] for f in pairs), default=None),
            "worst_time_frame": max(pairs, key=lambda f: f["time_residual"])["frame"]
            if pairs
            else None,
            "frames": deepcopy(frames),
        }
