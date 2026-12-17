"""Render artifact integrity checks; not an aesthetic critic."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ArtifactReport:
    passed: bool
    frame_count: int
    empty_frames: tuple[str, ...]
    invalid_png_frames: tuple[str, ...]
    missing_expected_frames: tuple[str, ...]
    blend_file_exists: bool


def inspect_render(
    output_dir: str | Path,
    expected_frames: int | None = None,
) -> ArtifactReport:
    root = Path(output_dir)
    folder = root / "frames"
    frames = sorted(folder.glob("frame_*.png")) if folder.is_dir() else []
    empty = tuple(str(p) for p in frames if not p.is_file() or p.stat().st_size == 0)
    sig = b"\x89PNG\r\n\x1a\n"
    invalid = tuple(
        str(p)
        for p in frames
        if p.is_file() and p.stat().st_size > 0 and p.read_bytes()[:8] != sig
    )
    missing = (
        ()
        if expected_frames is None or len(frames) == expected_frames
        else (f"expected {expected_frames} frames, found {len(frames)}",)
    )
    blend = any(root.glob("*.blend"))
    return ArtifactReport(
        bool(frames) and not empty and not invalid and not missing and blend,
        len(frames),
        empty,
        invalid,
        missing,
        blend,
    )
