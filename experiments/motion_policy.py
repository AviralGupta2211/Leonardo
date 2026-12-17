"""Turn constrained model votes into auditable camera edits.

The public contract is seven samples of a constant-velocity pan. No answer
key, generator, seed, baseline verdict or other model output enters a prompt.
"""

import math
import re

LABELS = ("0", "2", "3", "4", "5", "6", "23", "34", "45", "56")
ROLES = ("deepseek", "kimi")


def track(points):
    if len(points) != 7 or any(
        len(p) != 2
        or any(type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 512 for x in p)
        for p in points
    ):
        raise ValueError("Expected seven finite bounded 2D offsets")
    return [tuple(p) for p in points]


def residuals(points):
    """Subtract the straight path between the boundary samples, in pixels."""
    data = track(points)
    return [
        [
            round(v - ((6 - i) * data[0][axis] + i * data[-1][axis]) / 6, 2)
            for axis, v in enumerate(p)
        ]
        for i, p in enumerate(data)
    ]


def prompt(role, observation, *, representation="raw"):
    if role not in ROLES or representation not in ("raw", "residual", "distance"):
        raise ValueError("Unknown task")
    image = role == "kimi"
    source = "aligned" if image else "camera"
    data = track(observation[source])
    start = (
        "Inspect the seven numbered frames for an abrupt background displacement. "
        "Ignore moving foreground objects. Background registration measured from pixels: "
        if image
        else "Select camera keys to replace by straight interpolation of their neighbors. "
        "Projected camera positions in pixels: "
    )
    if representation == "distance":
        table = " ".join(
            f"{i}={math.hypot(x, y):.1f}" for i, (x, y) in enumerate(residuals(data), 1)
        )
        return (
            (
                "Review this camera sequence. Background distances measured on these images"
                if image
                else "Select camera keys for interpolation. Camera distances"
            )
            + " from a steady pan in pixels, by frame ID. "
            "Find the IDs whose distance exceeds 12. Return the ID or concatenate both IDs. "
            "For a steady shot with all distances small, return 0.\n"
            "1=0 2=51 3=1 4=2 5=0 6=0 7=0\nAnswer: 2\n"
            "1=0 2=1 3=0 4=0 5=0 6=3 7=0\nAnswer: 0\n"
            "1=0 2=0 3=35 4=35 5=1 6=2 7=0\nAnswer: 34\n" + table + "\nAnswer:"
        )
    if representation == "residual":
        data = residuals(data)
        start += "signed XY deviations from the intended linear pan, "
    else:
        start += "XY motion should be stationary or follow a linear pan, "
    table = " ".join(f"F{i}({x:g},{y:g})" for i, (x, y) in enumerate(data, 1))
    return (
        start + "listed by frame. " + table + ". "
        "One frame or two consecutive frames can be displaced by tens of pixels. "
        "The first and last frames are correct. Small deviations of a few pixels are normal. "
        "Reply with just the displaced frame numbers concatenated, or 0 if there is no fault. "
        "Valid answers: " + ", ".join(LABELS) + ". Answer:"
    )


def key_prompt(role, observation, index, *, compare=False, examples=False):
    """One independent decision for each interior frame, never preselected."""
    if role not in ROLES or type(index) is not int or not 2 <= index <= 6:
        raise ValueError("Unknown key")
    data = track(observation["camera" if role == "deepseek" else "aligned"])
    u, v = data[index - 1]
    a, b = residuals(data)[index - 1]
    if examples:
        if role == "kimi":
            return (
                "A stable camera may drift a few pixels, but a jump of tens of pixels is a defect. "
                f"Is a displacement of {math.hypot(a, b):g} pixels a defect?"
            )
        return (
            "Offset (1,0): 0\nOffset (0,-40): 1\nOffset (0,0): 0\n"
            f"Offset (30,0): 1\nOffset (0,2): 0\nOffset ({a:g},{b:g}): "
        )
    if compare:
        return (
            f"The camera in frame {index} is supposed to be at ({u - a:g}, {v - b:g}). "
            f"It is now at ({u:g}, {v:g}). Is it displaced? Answer Yes or No."
        )
    if role == "deepseek":
        return (
            "Should this camera key be replaced? Keep a key if distance from the intended pan "
            "is tiny. Replace if it is large. "
            f"Distance: {math.hypot(a, b):g} pixels."
        )
    return (
        f"Inspect frame {index}. Background registration in the images measured a "
        f"distance of {math.hypot(a, b):g} pixels from a steady pan. "
        "Flag large displacements. Ignore tiny ones and subject motion. Is this a camera fault?"
    )


def decode(text):
    if type(text) is not str or text.strip() not in LABELS:
        raise ValueError("The entire response must be one action label")
    code = text.strip()
    return [] if code == "0" else [int(c) for c in code]


def interpolate(camera, frames):
    data = track(camera)
    if not frames:
        return {}
    if frames != decode("".join(map(str, frames))):
        raise ValueError("Invalid proposed interval")
    left, right = frames[0] - 1, frames[-1] + 1
    return {
        str(i): [
            ((right - i) * a + (i - left) * b) / (right - left)
            for a, b in zip(data[left - 1], data[right - 1], strict=True)
        ]
        for i in frames
    }


def geometric_control(observation, source="aligned"):
    """An additional two-axis, non-learned comparator with the same motion prior."""
    data = residuals(observation[source])
    bad = [i for i, (x, y) in enumerate(data, 1) if math.hypot(x, y) > 12]
    code = "".join(map(str, bad)) or "0"
    return code if code in LABELS else "0"


def arms(observation, deepseek, kimi):
    """Evaluate single calls independently, then replay both under strict agreement."""
    first, second = decode(deepseek), decode(kimi)
    control = decode(geometric_control(observation))
    baseline = observation["baseline"]

    def proposal(indices):
        return {"frames": indices, "repair": interpolate(observation["camera"], indices)}

    # Preserve the existing controller's confirmed detections in every assisted arm.
    # Run both models on every input anyway to measure their standalone decisions.
    protected = bool(baseline["frames"] or baseline["repair"])
    critique = {"frames": second, "repair": {}}
    return {
        "baseline": baseline,
        "deepseek": baseline if protected else proposal(first),
        "kimi": baseline if protected else critique,
        "both": baseline if protected else proposal(first if first == second else []),
        "geometric": proposal(control),
        "camera_geometric": proposal(decode(geometric_control(observation, "camera"))),
        "deepseek_only": proposal(first),
        "kimi_only": critique,
    }


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Invalid observation identifier")
    return value
