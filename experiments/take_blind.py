"""Build one independently shuffled, offline review set from a private JSON file."""

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image, ImageFile

if __package__:
    from .take_format import DEFAULT_SIZE, SIZES, checked_size
else:
    from take_format import DEFAULT_SIZE, SIZES, checked_size

FRAMES = tuple(f"frame_{n:04d}.png" for n in range(1, 97))
INSPECT = (1, 24, 48, 72, 96)
SHEETS = tuple(f"sheet_{n:02d}.png" for n in range(1, 7))
REVIEW_FILES = ("preview.mp4", *SHEETS, *(FRAMES[n - 1] for n in INSPECT))
STAMP = 946684800  # 2000-01-01 UTC


class InvalidInput(ValueError):
    """Messages are safe to display without identifying a source."""


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidInput("Duplicate take key.")
    return result


def _sources(manifest, output):
    if not manifest.is_absolute() or not output.is_absolute():
        raise InvalidInput("Use absolute paths.")
    data = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or not data:
        raise InvalidInput("Expected a nonempty JSON object.")
    sources = []
    for key, value in data.items():
        if not key.strip() or not isinstance(value, str) or not Path(value).is_absolute():
            raise InvalidInput("Each take needs a nonblank key and an absolute directory path.")
        folder = Path(value).resolve(strict=True)
        if not folder.is_dir() or output.resolve().is_relative_to(folder):
            raise InvalidInput("Use take directories separate from the output.")
        sources.append((key, folder))
    secrets.SystemRandom().shuffle(sources)
    return sources


def _regular(path):
    if path.is_symlink() or not path.is_file():
        raise InvalidInput("Expected regular frame and preview files.")


def _frame(path, size=DEFAULT_SIZE):
    _regular(path)
    with path.open("rb") as stream:
        # Pillow also exposes 16-bit RGB as RGB after downsampling.
        header = stream.read(26)
        if header[24:26] != b"\x08\x02":
            raise InvalidInput("Expected an 8-bit RGB PNG.")
        with Image.open(stream, formats=["PNG"]) as image:
            if (
                image.size != size
                or image.mode != "RGB"
                or "transparency" in image.info
                or image.is_animated
            ):
                raise InvalidInput(f"Expected one opaque {size[0]}x{size[1]} RGB frame.")
            image.verify()
        stream.seek(-12, os.SEEK_END)
        if stream.read() != bytes.fromhex("0000000049454e44ae426082"):
            raise InvalidInput("Invalid PNG end chunk.")
        with Image.open(stream, formats=["PNG"]) as image:
            # Fresh pixels only. Even a Pillow copy carries profiles and EXIF.
            return Image.frombytes("RGB", image.size, image.tobytes())


# FFmpeg writes these technical fields even with -map_metadata -1.
_FORMAT = {
    "major_brand": r"isom|mp4[12]",
    "minor_version": r"0|512",
    "compatible_brands": r"(?:isom|iso[2-9]|avc1|mp4[12]|hvc1|hev1|av01|vp09)+",
    "encoder": r"Lavf(?:\d+\.\d+\.\d+)?",
}
_VIDEO = {
    "language": "und",
    "handler_name": "VideoHandler",
    "vendor_id": r"(?:\[0\]){4}",
    "encoder": (
        r"Lavc(?:\d+\.\d+\.\d+)? "
        r"(?:libx26[45]|mpeg4|libaom-av1|libvpx-vp9|h264_videotoolbox|hevc_videotoolbox)"
    ),
}


def _check_tags(section, allowed):
    for name, value in section.get("tags", {}).items():
        if name not in allowed or not re.fullmatch(allowed[name], value):
            raise InvalidInput("Unexpected preview metadata.")


def _preview(source, dest, size=DEFAULT_SIZE):
    _regular(source)
    # Copy bytes only, then check the exact file that will be published.
    shutil.copyfile(source, dest)
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-export_all",
            "1",
            "-export_xmp",
            "1",
            "-count_frames",
            "-show_entries",
            "format_tags:stream_tags:stream=codec_type,width,height,nb_read_frames:chapter=id",
            "-of",
            "json",
            dest.name,
        ],
        cwd=dest.parent,
        check=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=60,
    )
    if result.returncode or result.stderr:
        raise InvalidInput("Could not verify preview.")
    probe = json.loads(result.stdout)
    streams = probe["streams"]
    if len(streams) != 1 or probe.get("chapters"):
        raise InvalidInput("Expected only one video track and no chapters.")
    video = streams[0]
    if (
        video.get("codec_type") != "video"
        or (video.get("width"), video.get("height")) != size
        or video.get("nb_read_frames") != "96"
    ):
        raise InvalidInput(f"Expected a 96-frame {size[0]}x{size[1]} video.")
    _check_tags(probe["format"], _FORMAT)
    _check_tags(video, _VIDEO)


def _prepare(folder, dest, size=DEFAULT_SIZE):
    names = {
        p.name
        for p in folder.iterdir()
        if p.name.lower().startswith("frame_") and p.suffix.lower() == ".png"
    }
    if names != set(FRAMES):
        raise InvalidInput("Expected exactly frame_0001.png through frame_0096.png.")
    dest.mkdir()
    source, target = folder / "preview.mp4", dest / "preview.mp4"
    if size == DEFAULT_SIZE:
        _preview(source, target)
    else:
        _preview(source, target, size)
    for first in range(0, len(FRAMES), 16):
        sheet = Image.new("RGB", (1280, 720))
        for cell, name in enumerate(FRAMES[first : first + 16]):
            frame = _frame(folder / name, size)
            if first + cell + 1 in INSPECT:
                frame.save(dest / name)
            tile = frame.resize((320, 180), Image.Resampling.LANCZOS)
            sheet.paste(tile, (cell % 4 * 320, cell // 4 * 180))
        sheet.save(dest / SHEETS[first // 16])


def prepare(manifest: Path, output: Path, size=DEFAULT_SIZE) -> None:
    """Reserve a new private set and publish only after every take passes."""
    try:
        size = checked_size(size)
    except ValueError as exc:
        raise InvalidInput(str(exc)) from exc
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise InvalidInput("Disable truncated image loading.")
    sources = _sources(manifest, output)
    output.mkdir(mode=0o700, exist_ok=False)
    try:
        owner = {"key_to_id": {}, "prep_seconds": {}}
        with TemporaryDirectory(dir=output) as temp:
            stage = Path(temp)
            for index, (key, folder) in enumerate(sources, 1):
                label = f"{index:03d}"
                start = perf_counter()
                _prepare(folder, stage / label, size)
                owner["prep_seconds"][label] = perf_counter() - start
                owner["key_to_id"][key] = label

            with (output / "owner.json").open("x", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o600)
                json.dump(owner, stream, indent=2, allow_nan=False)
                stream.write("\n")

            # Publish only the expected files after all timed work. A diagnostic
            # log in the staging directory must never become a review artifact.
            review = output / ".publishing"
            review.mkdir(mode=0o700)
            for label in owner["key_to_id"].values():
                dest = review / label
                dest.mkdir()
                for name in REVIEW_FILES:
                    shutil.copyfile(stage / label / name, dest / name)
                    os.utime(dest / name, (STAMP, STAMP))
                os.utime(dest, (STAMP, STAMP))
            os.utime(review, (STAMP, STAMP))
            review.rename(output / "blind")
    except BaseException:
        shutil.rmtree(output)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Absolute private JSON path")
    parser.add_argument("--out", required=True, type=Path, help="Absolute new set directory")
    sizes = {f"{w}x{h}": (w, h) for w, h in SIZES}
    parser.add_argument("--size", choices=sizes, default="640x360")
    args = parser.parse_args(argv)
    try:
        prepare(args.input, args.out, size=sizes[args.size])
    except InvalidInput as exc:
        print(exc, file=sys.stderr)
    except FileExistsError:
        print("Choose a new output directory.", file=sys.stderr)
    except (
        OSError,
        ValueError,
        SyntaxError,
        subprocess.SubprocessError,
        Image.DecompressionBombError,
    ):
        print("Check input JSON, media, file access and local ffprobe.", file=sys.stderr)
    else:
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
