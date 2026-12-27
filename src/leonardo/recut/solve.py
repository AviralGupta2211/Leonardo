"""Find the closest legal edit on an absolute, one-based frame timeline."""

from array import array
from collections import defaultdict

_SAMPLES = 2000
_FIELDS = {"min_hold", "avoid", "lock", "start", "cue"}


def _integer(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field} must be an integer in {low}..{high}")
    return value


def _list(value, field, size=None):
    if type(value) is not list:
        raise ValueError(f"{field} must be a list")
    if size is not None and len(value) != size:
        raise ValueError(f"each {field} entry must have {size} elements")
    return value


def _constraints(plan, direction, suspect):
    if type(direction) is not dict or any(
        type(key) is not str or key not in _FIELDS for key in direction
    ):
        raise ValueError("expected a direction object with only min_hold, avoid, lock, start, cue")
    shots, frames = plan["shots"], plan["frames"]
    hold = _integer(direction.get("min_hold", 1), 1, frames, "min_hold")
    locks = {
        _integer(frame, 1, frames, "lock") for frame in _list(direction.get("lock", []), "lock")
    }
    starts, cues = {}, {}
    for key, targets, low, high in (
        ("start", starts, 1, frames),
        ("cue", cues, 0, frames * _SAMPLES - 1),
    ):
        for item in _list(direction.get(key, []), key):
            shot, value = _list(item, key, 2)
            _integer(shot, 1, len(shots), f"{key} shot")
            if shot == 1 or shot in targets:
                raise ValueError(f"{key} requires a distinct shot after shot 1")
            targets[shot] = _integer(value, low, high, key)
    starts[1] = 1

    # Sweep exclusions backwards. Overlapping ranges cost two events each.
    events = [defaultdict(int) for _ in shots]
    for key, items in (("avoid", direction.get("avoid", [])), ("suspect", suspect)):
        for item in _list(items, key):
            shot, first, last = _list(item, key, 3)
            index = _integer(shot, 1, len(shots), f"{key} shot") - 1
            source = shots[index]
            _integer(first, source["first"], source["last"], f"{key} first")
            _integer(last, first, source["last"], f"{key} last")
            events[index][last] += 1
            events[index][first - 1] -= 1
    return hold, locks, starts, cues, events


def _outside(frame, start, end):
    """Count earlier frames outside this shot's approved interval [start, end)."""
    return min(frame, start) - 1 + max(0, frame - end)


def solve(plan: dict, direction: dict, suspect: list[list[int]]) -> list[int]:
    """Return optimal shot starts for a validated plan, or raise ValueError.

    Minimize cue error in samples, changed frames, total cut displacement,
    then the starts themselves, in that order. Inputs stay untouched.
    Each available source frame and each direction entry takes constant work.
    """
    hold, locks, starts, cues, events = _constraints(plan, direction, suspect)
    shots = plan["shots"]
    if hold * len(shots) > plan["frames"]:
        raise ValueError(f"min_hold {hold} needs at least {hold * len(shots)} frames")

    # suffix[t] is the optimal cost from the next shot starting at t.
    end = plan["frames"] + 1
    suffix = {end: (0, 0, 0)}
    links = []
    for i in range(len(shots), 0, -1):
        shot = shots[i - 1]
        first, last = shot["first"], shot["last"]
        original = plan["cuts"][i - 1]
        exclusions = events[i - 1]
        fixed, cue = starts.get(i), cues.get(i)
        following = array("H", [0]) * (last - first + 1)
        costs = {}
        best = None
        blocked = run = 0
        for frame in range(last, first - 1, -1):
            blocked += exclusions.get(frame, 0)
            if blocked and frame in locks and original <= frame < end:
                raise ValueError(f"locked frame {frame} is excluded from shot {i}")
            if blocked or (frame in locks and not original <= frame < end):
                best = None
                run = 0
                continue
            run += 1
            if run < hold:
                continue

            # Each step in a clear run adds one possible stop. Changes for
            # [frame, stop) equal outside(stop) - outside(frame), so the best
            # stop so far stays comparable as the start moves earlier.
            stop = frame + hold
            if stop in suffix:
                error, changes, shift = suffix[stop]
                candidate = (error, changes + _outside(stop, original, end), shift, stop)
                if best is None or candidate < best:
                    best = candidate  # Earliest next cut breaks ties between optimal suffixes.
            if best is None or (fixed is not None and frame != fixed):
                continue
            error, changes, shift, next_cut = best
            following[frame - first] = next_cut
            changes -= _outside(frame, original, end)
            timing = abs((frame - 1) * _SAMPLES - cue) if cue is not None else 0
            costs[frame] = (error + timing, changes, shift + abs(frame - original))

        if not costs:
            target = f"starting at {fixed} " if fixed is not None else ""
            raise ValueError(
                f"no feasible edit for shot {i} {target}in frames {first}..{last} "
                f"with min_hold {hold}. Its last frame must fall in "
                f"{min(suffix) - 1}..{max(suffix) - 1}. Check locks and exclusions."
            )
        links.append((first, following))
        end, suffix = original, costs

    cuts = []
    frame = 1
    for first, following in reversed(links):
        cuts.append(frame)
        frame = following[frame - first]
    return cuts
