"""Forward cuts over one ordered source catalog. All intervals are half-open."""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import zip_longest

Edit = Sequence[tuple[str, int, int]]
Spans = tuple[tuple[int, int], ...]


def _positive(value: int) -> bool:
    return type(value) is int and value > 0


@dataclass(frozen=True, slots=True)
class Shot:
    id: str
    frames: int

    def __post_init__(self):
        if type(self.id) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", self.id):
            raise ValueError("invalid shot id")
        if not _positive(self.frames):
            raise ValueError("shot length must be a positive integer")


@dataclass(frozen=True, slots=True)
class Frame:
    frame: int
    shot: str
    source: int
    master: int
    sample_start: int
    sample_end: int


def _sources(shots: Sequence[Shot], edit: Edit):
    if not isinstance(shots, Sequence) or not isinstance(edit, Sequence) or not edit:
        raise ValueError("expected an ordered catalog and a nonempty edit")
    catalog = {}
    offset = 0
    for shot in shots:
        if type(shot) is not Shot or shot.id in catalog:
            raise ValueError("expected shots with unique ids")
        catalog[shot.id] = offset, shot.frames
        offset += shot.frames

    previous = -1
    for piece in edit:
        if not isinstance(piece, (tuple, list)) or len(piece) != 3:
            raise ValueError("expected a shot id, start and stop")
        name, start, stop = piece
        if type(name) is not str or name not in catalog:
            raise ValueError("unknown shot")
        base, length = catalog[name]
        if base <= previous:
            raise ValueError("each shot may occur once, in catalog order")
        if type(start) is not int or type(stop) is not int or not 0 <= start < stop <= length:
            raise ValueError("invalid source interval")
        previous = base
        for source in range(start, stop):
            yield name, source, base + source


def compile_edit(
    shots: Sequence[Shot], edit: Edit, *, fps: int = 24, sample_rate: int = 48_000
) -> tuple[Frame, ...]:
    """Place PCM boundaries on the output clock, including across cuts."""
    if not _positive(fps) or not _positive(sample_rate) or sample_rate < fps:
        raise ValueError("expected integer rates with sample_rate >= fps > 0")
    return tuple(
        Frame(i, name, source, master, i * sample_rate // fps, (i + 1) * sample_rate // fps)
        for i, (name, source, master) in enumerate(_sources(shots, edit))
    )


def verify_edit(
    shots: Sequence[Shot],
    edit: Edit,
    plan: Sequence[Frame],
    *,
    fps: int = 24,
    sample_rate: int = 48_000,
) -> None:
    """Raise ValueError on any deviation from the requested edit and clock."""
    expected = compile_edit(shots, edit, fps=fps, sample_rate=sample_rate)
    if not isinstance(plan, Sequence) or len(plan) != len(expected):
        raise ValueError("wrong frame count")
    for actual, wanted in zip(plan, expected, strict=True):
        if type(actual) is not Frame:
            raise ValueError(f"invalid record at frame {wanted.frame}")
        # Numeric equality alone would accept False for zero and 1.0 for one.
        numbers = actual.frame, actual.source, actual.master, actual.sample_start, actual.sample_end
        if (
            type(actual.shot) is not str
            or any(type(x) is not int for x in numbers)
            or actual != wanted
        ):
            raise ValueError(f"mapping mismatch at frame {wanted.frame}")


@dataclass(frozen=True, slots=True)
class EditDiff:
    changed: Spans
    rebuild: Spans


def _keys(shots: Sequence[Shot], edit: Edit, titles: Mapping[int, str] | None):
    masters = [master for _, _, master in _sources(shots, edit)]
    if titles is None:
        titles = {}
    if not isinstance(titles, Mapping):
        raise ValueError("expected titles keyed by output frame")
    for i, title in titles.items():
        if type(i) is not int or not 0 <= i < len(masters) or type(title) is not str:
            raise ValueError("invalid title or output frame")
    return [(master, titles.get(i, "")) for i, master in enumerate(masters)]


def _spans(indices: Iterable[int]) -> Spans:
    spans = []
    for i in indices:
        if spans and spans[-1][1] == i:
            spans[-1] = (spans[-1][0], i + 1)
        else:
            spans.append((i, i + 1))
    return tuple(spans)


def diff_edit(
    shots: Sequence[Shot],
    before: Edit,
    after: Edit,
    *,
    before_titles: Mapping[int, str] | None = None,
    after_titles: Mapping[int, str] | None = None,
) -> EditDiff:
    """Compare output slots (including deletions) and find new pictures absent anywhere before."""
    old = _keys(shots, before, before_titles)
    new = _keys(shots, after, after_titles)
    available = set(old)
    return EditDiff(
        changed=_spans(i for i, (a, b) in enumerate(zip_longest(old, new)) if a != b),
        rebuild=_spans(i for i, key in enumerate(new) if key not in available),
    )
