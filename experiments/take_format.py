"""Shared 16:9 take sizes for offline Python and Blender jobs."""

DEFAULT_SIZE = (640, 360)
SIZES = (DEFAULT_SIZE, (1280, 720), (1920, 1080))


def checked_size(size):
    if (
        not isinstance(size, (tuple, list))
        or len(size) != 2
        or any(type(n) is not int for n in size)
        or tuple(size) not in SIZES
    ):
        raise ValueError("Expected 640x360, 1280x720 or 1920x1080.")
    return tuple(size)


def job_size(job):
    """Build and reopen jobs opt in with a JSON size pair."""
    size = checked_size(job.get("size", DEFAULT_SIZE))
    facts = job.get("facts", {})
    if size != DEFAULT_SIZE and (
        job.get("sensor") or facts.get("optical_direction") or facts.get("optical_path")
    ):
        raise ValueError("Optical takes require 640x360.")
    return size
