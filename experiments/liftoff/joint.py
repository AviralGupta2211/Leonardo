"""Rigid two-link contact for a leg with a stationary tarsus, in millimetres."""

import numpy as np

_REST = np.array([0.0, 0.0, 11.0])


def _array(name, value, shape):
    data = np.asarray(value)
    if data.shape != shape or data.dtype.kind not in "iuf":
        raise ValueError(f"{name} must be a real array of shape {shape}")
    data = data.astype(np.float64, copy=False)
    if not np.isfinite(data).all():
        raise ValueError(f"{name} must be finite")
    return data


def _rotation(value):
    matrix = _array("rotation", value, (3, 3))
    single = np.asarray(value).dtype == np.float32
    tolerance = 4 * np.finfo(np.float32).eps if single else 1e-12
    if np.linalg.det(matrix) <= 0 or not np.allclose(
        matrix.T @ matrix, np.eye(3), atol=tolerance, rtol=0
    ):
        raise ValueError("rotation must be a proper orthogonal matrix")
    if single:
        # Remove float32 roundoff only after validating the supplied rotation.
        u, _, vt = np.linalg.svd(matrix)
        return u @ vt
    return matrix


def _unit(vector, error):
    # Inputs are sums or cross products of unit directions. A residual at
    # roundoff scale carries no reliable direction, even if nonzero.
    length = np.linalg.norm(vector)
    if not np.isfinite(length) or length <= 8 * np.finfo(float).eps:
        raise ValueError(error)
    return vector / length


def _frame(link, normal):
    """Use the bend plane to fix twist even when the posed links line up."""
    along = link / np.linalg.norm(link)
    across = _unit(np.cross(normal, along), "undefined link frame")
    return np.column_stack((along, across, np.cross(along, across)))


def pinned(joints, position, rotation) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return parent-local Femur, Tibia and Tarsus rotations for column vectors.

    joints are rest hip, knee, ankle and pad in thorax coordinates. position
    and rotation place the thorax in bough space. The rest pose is (0, 0, 11)
    with aligned axes. The ankle and all tarsal geometry stay fixed in the
    bough. Supply a proper rotation. Explicit float32 rotation arrays have
    single-precision roundoff removed after validation. Raise ValueError for
    invalid, unreachable or ambiguous poses.
    """
    hip, knee, ankle, foot = _array("joints", joints, (4, 3))
    position = _array("position", position, (3,))
    rotation = _rotation(rotation)

    femur, tibia = knee - hip, ankle - knee
    a, b = np.linalg.norm(femur), np.linalg.norm(tibia)
    if not a or not b or np.array_equal(ankle, foot):
        raise ValueError("all three leg segments must have positive length")
    span = ankle - hip
    rest_normal = _unit(np.cross(tibia / b, femur / a), "rest leg has no bend plane")
    if np.array_equal(position, _REST) and np.array_equal(rotation, np.eye(3)):
        return np.eye(3), np.eye(3), np.eye(3)

    # Work in bough axes relative to the rest root. Only the hip moves.
    target = ankle - (position - _REST + rotation @ hip)
    distance = np.linalg.norm(target)
    inner, outer = abs(a - b), a + b
    if not inner <= distance <= outer:
        raise ValueError(f"unreachable ankle at {distance} mm outside [{inner}, {outer}]")
    if distance == 0:
        raise ValueError("coincident hip and ankle have no unique axis")

    # Parallel transport the rest bend normal by the shortest turn of the
    # hip-ankle axis. Of the two reflections (rest axis, then bisector), the
    # first leaves this normal unchanged. No world-up vector or frame history.
    axis = target / distance
    rest_axis = span / np.linalg.norm(span)
    bisector = _unit(rest_axis + axis, "opposite axes have no unique transport")
    normal = rest_normal - 2 * (rest_normal @ bisector) * bisector
    # Restore orthogonality lost to cancellation near opposite axes.
    pole = _unit(np.cross(normal, axis), "undefined knee pole")
    normal = np.cross(axis, pole)

    # The knee lies on the intersection circle of spheres about hip and
    # ankle. Factor its squared radius so both reach boundaries admit tangency.
    center = (distance**2 + (a - b) * (a + b)) / (2 * distance)
    radius = np.sqrt(
        (outer - distance) * (outer + distance) * (distance - inner) * (distance + inner)
    ) / (2 * distance)
    upper = center * axis + radius * pole
    lower = target - upper

    # These two turns are absolute in the bough. Undo each parent in turn,
    # with identity as the required absolute orientation of the entire tarsus.
    thigh = _frame(upper, normal) @ _frame(femur, rest_normal).T
    shin = _frame(lower, normal) @ _frame(tibia, rest_normal).T
    return rotation.T @ thigh, thigh.T @ shin, shin.T
