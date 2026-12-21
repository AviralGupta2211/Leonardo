"""Planar involute outlines for visualizing external spur gears."""

from math import atan, cos, hypot, isfinite, pi, radians, sin, sqrt, tan, tau

_PRESSURE_ANGLE = radians(20)
_FLANK_STEPS = 8  # Per side of the pitch circle
_ARC_STEPS = 3  # Per half of a tip or root arc


def profile(teeth: int, module: float) -> list[list[float]]:
    """Return a CCW polygon starting at the +X tooth tip, without a closing copy.

    Below the base circle a radial segment connects each flank to the root.
    These are visual outlines without cutter-generated fillets.
    """
    if not isinstance(teeth, int) or not 18 <= teeth <= 84:
        raise ValueError("teeth must be an integer from 18 to 84")
    if not isfinite(module) or module <= 0:
        raise ValueError("module must be finite and positive")

    pitch = module * teeth / 2
    base = pitch * cos(_PRESSURE_ANGLE)
    tip = pitch + module
    root = pitch - 1.25 * module
    step = tau / teeth

    # For roll t = tan(alpha), the involute sweeps t - alpha from the base.
    # Anchor it at the specified circular half-thickness on the pitch circle.
    pitch_roll = tan(_PRESSURE_ANGLE)
    base_angle = (pi / 2 - 0.045) / teeth + pitch_roll - _PRESSURE_ANGLE

    def half_width(roll: float) -> float:
        return base_angle - (roll - atan(roll))

    tip_roll = sqrt((tip / base) ** 2 - 1)
    start_roll = sqrt(max(0.0, (root / base) ** 2 - 1))
    tip_angle = half_width(tip_roll)
    root_angle = half_width(start_roll)

    # Sample from tooth center to gap center, including the pitch point exactly.
    half = [(tip_angle * i / _ARC_STEPS, tip) for i in range(_ARC_STEPS)]
    for outer, inner in ((tip_roll, pitch_roll), (pitch_roll, start_roll)):
        for i in range(_FLANK_STEPS):
            roll = outer + (inner - outer) * i / _FLANK_STEPS
            half.append((half_width(roll), base * hypot(1, roll)))
    if root < base:
        half.append((base_angle, base))
    for i in range(_ARC_STEPS + 1):
        half.append((root_angle + (step / 2 - root_angle) * i / _ARC_STEPS, root))

    # Reflect about the gap, sharing both arc midpoints with their neighbors.
    sector = half + [(step - angle, radius) for angle, radius in half[-2:0:-1]]
    return [
        [radius * cos(k * step + angle), radius * sin(k * step + angle)]
        for k in range(teeth)
        for angle, radius in sector
    ]
