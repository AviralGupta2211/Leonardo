"""A finishing camera that belongs to a shot, so that a trim leaves the approved movement alone.

In previs-polish/1 a push-in runs over the length of its piece and the handheld path is drawn anew for
the frame where the piece starts. A cut that moves by one frame therefore gives both shots another
camera. In previs-polish/2 a plan names its cameras, and each says for which stretch of the take it was
approved:

    "cameras": {"wide": {"from": 10, "frames": 60, "view": [[1.04, 0.5, 0.5], [1.08, 0.48, 0.5]],
                         "hand": 0.4, "seed": 172, "count": 72}}

`from` and `frames` are the stretch as it was approved. They stay as they are when the piece is trimmed.
The camera counts frames of its take from there, so every picture of the take that is still in the film
is seen from the same place, at every moment that the shutter is open.

What the move does outside the approved stretch is `beyond`:

    continue   it goes on at the speed it had at that end (the default)
    hold       it stands still
    fit        it is spread over the piece as it is now, and so ends on the new cut. Only the
               move: the hand stays on the take

A hold or a slower or faster `speed` of the piece holds, slows or speeds up the camera with the take.
The engine (`rumble`) and the jolts stay on the clock of the film. A jolt may name a camera and a frame
of its take in place of a second of the film, and then it stays on that action.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from fractions import Fraction

import media

BEYOND = ("continue", "hold", "fit")
REACH = 1.2  # seconds after which previs-polish/1 lets go of a jolt, for a piece that starts later


@dataclass(frozen=True)
class Camera:
    """How one shot is looked at, on the clock of its take."""

    first: int  # the frame of the take where the approved stretch begins
    frames: int  # how many frames of the film it lasted
    speed: float = 1.0  # the speed of the piece when it was approved
    view: tuple = ((1.04, 0.5, 0.5),)
    beyond: str = "continue"
    hand: float = 0.0
    rumble: float = 0.0
    seed: int = 0
    count: int = 0  # what the camera's own frame counter shows at `first`
    jolts: dict = field(default_factory=dict)  # which way this shot is thrown by a jolt, for as long as it lasts

    def at(self, first: int, speed: float, n: int) -> tuple[float, float]:
        """Frame `n` of a piece on the counter of this camera, and how fast the counter runs there."""
        mine, now = Fraction(str(self.speed)), Fraction(str(speed))
        return float((first - self.first + n * now) / mine), float(now / mine)

    def picture(self, first: int, speed: float, n: int) -> int:
        """The frame of the take that frame `n` of a piece shows. Half frames are rounded on the camera's
        counter: rounded from the start of the piece, a trim would pick other pictures in a slowed shot."""
        now = Fraction(str(speed))
        count = (first - self.first) / now + n
        if count.denominator == 1:
            return self.first + round(int(count) * speed)  # to the last bit as in previs-polish/1
        return self.first + round(count * now)

    def look(self, tau: float, lag: float, n: int, frames: int) -> list[float]:
        """Zoom and centre, `lag` frames from the middle of the open shutter."""
        if self.beyond == "fit":
            tau, length = n, frames
        else:
            length = self.frames
        keys, last = self.view, len(self.view) - 1
        if not last:
            return list(keys[0])
        inside = 0 <= tau <= length - 1
        if not inside and (self.beyond == "hold" or length == 1):
            return list(keys[0] if tau < 0 else keys[-1])
        where = (tau + lag) / max(1, length - 1) * last
        if inside:
            # The arithmetic of previs-polish/1 to the last bit, with its shutter that stands still at the end.
            a = min(int(where), last)
        else:
            a = 0 if tau < 0 else last - 1
        b, t = min(a + 1, last), where - a
        out = [p * (1 - t) + q * t for p, q in zip(keys[a], keys[b], strict=True)]
        if not inside:
            out[0] = max(out[0], min(1.0, *(k[0] for k in keys)))  # a pull-out stops at the edge of the take
        return out


def _number(value, what: str, low: float = -math.inf, *, above: bool = False) -> None:
    if type(value) not in (int, float) or not math.isfinite(value) or value < low or (above and value == low):
        raise media.ToolError(f"{what} must be a finite number" + (f" {'above' if above else 'from'} {low:g}"
                                                                if low > -math.inf else ""))


def _whole(value, what: str, low: int) -> None:
    if type(value) is not int or value < low:
        raise media.ToolError(f"{what} must be a whole number from {low}")


def _known(given, known: set, what: str) -> None:
    if not isinstance(given, dict):
        raise media.ToolError(f"{what} must be settings in braces")
    if set(given) - known:
        raise media.ToolError(f"{what}: no such setting: {', '.join(sorted(set(given) - known))}")


def read_camera(name: str, given: dict) -> Camera:
    what = f'camera "{name}"'
    _known(given, {"from", "frames", "speed", "view", "beyond", "hand", "rumble", "seed", "count", "jolts", "note"},
           what)
    if "from" not in given or "frames" not in given:
        raise media.ToolError(f'{what} needs "from" and "frames", the stretch of the take it was approved for')
    _whole(given["from"], f'{what}: "from"', 0)
    _whole(given["frames"], f'{what}: "frames"', 1)
    _number(given.get("speed", 1), f"{what}: speed", 0, above=True)
    for key in ("hand", "rumble"):
        _number(given.get(key, 0), f"{what}: {key}", 0)
    for key in ("seed", "count"):
        _whole(given.get(key, 0), f"{what}: {key}", 0)
    if given.get("beyond", "continue") not in BEYOND:
        raise media.ToolError(f"{what}: beyond is one of {', '.join(BEYOND)}")
    view = given.get("view", [[1.04, 0.5, 0.5]])
    if not isinstance(view, list) or not view or any(not isinstance(k, list) or len(k) != 3 for k in view):
        raise media.ToolError(f"{what}: view is a list of [zoom, x, y]")
    for key in view:
        for value in key:
            _number(value, f"{what}: view")
        _number(key[0], f"{what}: zoom", 0, above=True)
    sides = given.get("jolts", {})
    if not isinstance(sides, dict) or any(type(s) is not int or s not in (-1, 0, 1) for s in sides.values()):
        raise media.ToolError(f"{what}: jolts gives -1, 0 or 1 for the id of a jolt")
    return Camera(given["from"], given["frames"], given.get("speed", 1), tuple(tuple(k) for k in view),
                  given.get("beyond", "continue"), given.get("hand", 0), given.get("rumble", 0),
                  given.get("seed", zlib.crc32(name.encode())), given.get("count", 0), sides)


def read_cameras(plan: dict) -> dict[str, Camera]:
    given = plan.get("cameras", {})
    if not isinstance(given, dict):
        raise media.ToolError('"cameras" gives each camera under its name')
    return {name: read_camera(name, one) for name, one in given.items()}


def check_jolts(jolts: list, cameras: dict) -> None:
    """In previs-polish/2 every jolt has a name, a side and a clock, so that no cut can change them."""
    if not isinstance(jolts, list):
        raise media.ToolError("jolts must be a list")
    seen = set()
    for given in jolts:
        _known(given, {"id", "at", "camera", "frame", "size", "hz", "fade", "side", "reach", "note"}, "a jolt")
        name = given.get("id")
        if not isinstance(name, str) or not name or name in seen:
            raise media.ToolError("every jolt needs an id of its own")
        seen.add(name)
        action = "camera" in given or "frame" in given
        if action == ("at" in given):
            raise media.ToolError(f'jolt "{name}" needs either "at", a second of the film, or "camera" and "frame"')
        if action:
            if given.get("camera") not in cameras:
                raise media.ToolError(f'jolt "{name}": no such camera')
            _whole(given.get("frame"), f'jolt "{name}": frame', 0)
        else:
            _number(given["at"], f'jolt "{name}": at')
        _number(given.get("size"), f'jolt "{name}": size', 0)
        for key in ("hz", "fade", "reach"):
            _number(given.get(key, 1), f'jolt "{name}": {key}', 0, above=True)
        if type(given.get("side", 1)) is not int or given.get("side", 1) not in (-1, 1):
            raise media.ToolError(f'jolt "{name}": side is 1 or -1')
    for name, one in cameras.items():
        if set(one.jolts) - seen:
            raise media.ToolError(f'camera "{name}": no such jolt: {", ".join(sorted(set(one.jolts) - seen))}')


def felt(jolt: dict, frame: int, fps: float) -> bool:
    """Whether a jolt still shakes this frame of the film. Decided by picture, never by piece."""
    return jolt["reach"] is None or frame / fps - jolt["reach"] < jolt["at"]


def jolts_of(piece, jolts: list[dict], fps: float) -> list[dict]:
    """The jolts that this piece can feel, each with its second in the film, its side and its reach."""
    out = []
    for given in jolts:
        mine, name = piece.camera, given["id"]
        if "camera" in given:
            if given["camera"] != piece.shot:
                continue
            at = float((piece.start + (given["frame"] - piece.first) / Fraction(str(piece.speed))) / Fraction(str(fps)))
        else:
            at = given["at"]
        side = mine.jolts.get(name, given.get("side", 1))
        reach = None if name in mine.jolts else given.get("reach", max(REACH, 8 * given.get("fade", 0.14)))
        one = {"at": at, "size": given["size"], "hz": given.get("hz", 9.0), "fade": given.get("fade", 0.14),
               "side": side, "reach": reach}
        if side and at < (piece.start + piece.frames) / fps and felt(one, piece.start, fps):
            out.append(one)
    return out
