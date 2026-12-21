"""One Cycles border per exposure. All rectangles here are top-down and half open."""

MODES = ("native", "full", "fixed", "track", "slide", "interval")
PAD = 8


def dimensions(box):
    x, y, right, bottom = box
    return right - x, bottom - y


def area(box):
    width, height = dimensions(box)
    return width * height


def union(boxes):
    x, y, right, bottom = zip(*boxes, strict=True)
    return min(x), min(y), max(right), max(bottom)


def _fit(box, width, height, size):
    """Translate a constant size window, splitting spare margin between opposite sides."""
    x, y, right, bottom = box
    left = max(0, min(size[0] - width, (x + right - width) // 2))
    top = max(0, min(size[1] - height, (y + bottom - height) // 2))
    return left, top, left + width, top + height


def _intervals(boxes, penalty):
    """Minimize submitted pixels plus a stated pixel equivalent per buffer allocation.

    Over a consecutive run the least feasible size is the pair of independent
    maxima. Every optimal prefix ends with one such run. Break ties in favour
    of fewer runs. The penalty is a planning hypothesis, never a timer.
    """
    best = [(0, 0)]
    previous = [None]
    for end in range(1, len(boxes) + 1):
        width = height = 0
        choice = None
        for start in reversed(range(end)):
            w, h = dimensions(boxes[start])
            width, height = max(width, w), max(height, h)
            cost, count = best[start]
            score = cost + (end - start) * width * height + penalty, count + 1
            if choice is None or score < choice:
                choice = score
                last = start, width, height
        best.append(choice)
        previous.append(last)

    end = len(boxes)
    while end:
        start, w, h = previous[end]
        yield start, end, w, h
        end = start


def plan(mode, size, bounds, penalty):
    """Plan independently of any rendered samples. A full bound stays full."""
    if (
        mode not in MODES
        or len(size) != 2
        or not all(type(v) is int and v > 0 for v in size)
        or type(penalty) is not int
        or penalty < 0
        or not bounds
    ):
        raise ValueError("Invalid interval settings")
    width, height = size
    boxes = [tuple(b) for b in bounds]
    for box in boxes:
        x, y, right, bottom = box
        if not (
            all(type(v) is int for v in box)
            and 0 <= x < right <= width
            and 0 <= y < bottom <= height
        ):
            raise ValueError("Invalid film bounds")
    if mode in {"native", "full"}:
        return [(0, 0, width, height)] * len(boxes)
    if mode == "fixed":
        return [union(boxes)] * len(boxes)
    if mode == "track":
        return boxes
    if mode == "slide":
        widths, heights = zip(*(dimensions(box) for box in boxes), strict=True)
        w, h = max(widths), max(heights)
        return [_fit(box, w, h, size) for box in boxes]
    result = boxes.copy()
    for start, end, w, h in _intervals(boxes, penalty):
        for i in range(start, end):
            result[i] = _fit(boxes[i], w, h, size)
    return result
