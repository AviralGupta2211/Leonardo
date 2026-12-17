"""Render artifact integrity checks; not an aesthetic critic."""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image


@dataclass(frozen=True)
class ArtifactReport:
    passed: bool
    frame_count: int
    empty_frames: tuple[str, ...]
    invalid_png_frames: tuple[str, ...]
    missing_expected_frames: tuple[str, ...]
    blend_file_exists: bool


class ArtifactError(RuntimeError):
    code = "artifact_integrity"


def verify_png(path, size):
    # Pillow can stop at the IEND header without checking its final CRC.
    with path.open("rb") as stream:
        stream.seek(-12, 2)
        if stream.read() != bytes.fromhex("0000000049454e44ae426082"):
            raise ValueError("Missing or invalid PNG end chunk")
    with Image.open(path, formats=["PNG"]) as image:
        if size and image.size != size:
            raise ValueError("Unexpected image dimensions")
        if image.mode not in ("RGB", "RGBA"):
            raise ValueError("Expected RGB or RGBA")
        image.verify()
    with Image.open(path, formats=["PNG"]) as image:
        image.load()
        return image.size, image.convert("RGB").tobytes()


def inspect_render(
    output_dir: str | Path,
    expected_frames: int | None = None,
    *,
    size: tuple[int, int] | None = None,
    blend_name: str | None = None,
) -> ArtifactReport:
    root = Path(output_dir)
    folder = root / "frames"
    frames = sorted(folder.glob("frame_*.png"))
    count = expected_frames if expected_frames is not None else len(frames)
    expected = {f"frame_{i:04d}.png" for i in range(1, count + 1)}
    actual = {p.name for p in frames}
    missing = tuple(sorted(expected - actual))
    empty, invalid = [], []
    for path in frames:
        if not path.is_file() or path.stat().st_size == 0:
            empty.append(str(path))
            continue
        try:
            verify_png(path, size)
        except (SyntaxError, ValueError, OSError, Image.DecompressionBombError):
            invalid.append(str(path))
    projects = list(root.glob("*.blend"))
    # File-level check only. The runner also reopens the project in Blender.
    blend = (
        len(projects) == 1
        and (blend_name is None or projects[0].name == blend_name)
        and projects[0].is_file()
        and projects[0].stat().st_size > 0
    )
    return ArtifactReport(
        bool(frames) and not empty and not invalid and actual == expected and blend,
        len(frames),
        tuple(empty),
        tuple(invalid),
        missing,
        blend,
    )
