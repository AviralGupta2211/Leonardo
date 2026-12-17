"""Prepare and tally a local A/B comparison of two studio runs or take directories.

    python experiments/blind_reels.py prepare RUN1 RUN2 --public pair --private sealed
    python experiments/blind_reels.py aggregate pair sealed one.json two.json

Both output directories must be new and disjoint. Keep sealed private. Give each
judge a separate copy of pair and the same method-neutral brief. Retain the
published mapping_sha256 before review. Each judge independently completes a
copy of ballot.json outside pair, following pair.json. Freeze both records before
opening sealed. SHA-256 of the exact mapping.json bytes must equal the commitment.

Aggregate prints JSON with both records, never the mapping. Exit 0 means comparable,
1 means inconclusive. Independence and full viewing are self-attested. Use a
player supporting PNG in MOV (24 fps). The pixels themselves cannot be redacted.
"""

import argparse
import hashlib
import json
import math
import re
import secrets
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

AXES = ("motion", "realism", "brief_fidelity", "artifacts")
GUIDE = (
    "Use the contact sheets for orientation only. Watch both movies in full and "
    "inspect the numbered PNGs. Work independently without knowing the mapping. "
    "Enter your judge ID and confirm each statement with true or false. Give a "
    "specific observation for each criterion on each reel, citing frame numbers "
    "where useful. Mark each pass true or false against the shared brief. Set "
    "quality to comparable, A better, B better or uncertain and explain why."
)


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON field")
    return obj


def _finite(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number")
    return value


def _parse(data):
    return json.loads(data, object_pairs_hook=_unique, parse_float=_finite, parse_constant=_finite)


def _read(path):
    return _parse(path.read_bytes())


def _write(path, obj):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, indent=2, allow_nan=False)
        stream.write("\n")


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _source(root):
    """Resolve the selected take only. Never use the original preview or its metadata."""
    report_path = root / "report.json"
    if report_path.exists():
        report = _read(report_path)
        if report["status"] not in ("technical_pass", "unresolved") or not re.fullmatch(
            r"take-[0-9]{2}", report["selected"]
        ):
            raise ValueError("Expected a completed studio run")
        root = root / report["selected"]
    settings = _read(root / "settings.json")
    count, width = settings["frames"], settings["width"]
    if (
        type(count) is not int
        or not 2 <= count <= 240
        or type(width) is not int
        or not 2 <= width <= 4096
    ):
        raise ValueError("Invalid studio settings")
    folder = root / "frames"
    paths = [folder / f"frame_{i:04d}.png" for i in range(1, count + 1)]
    if set(paths) != {p for p in folder.iterdir() if p.suffix.lower() == ".png"}:
        raise ValueError("Missing or unexpected studio frames")
    return root.resolve(), (width, width * 9 // 16), paths


def _movie(dest, expected):
    # Mux the sanitized stills directly. No RGB/YUV round trip, interpolation or audio.
    ffmpeg = ["ffmpeg", "-nostdin", "-v", "error", "-xerror"]
    subprocess.run(
        ffmpeg
        + [
            "-n",
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-i",
            "frames/%04d.png",
            "-map_metadata",
            "-1",
            "-fflags",
            "+bitexact",
            "-c:v",
            "copy",
            "-movflags",
            "+faststart",
            "review.mov",
        ],
        cwd=dest,
        check=True,
    )
    decoded = subprocess.check_output(
        ffmpeg
        + [
            "-i",
            "review.mov",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "hash",
            "-hash",
            "sha256",
            "-",
        ],
        cwd=dest,
        text=True,
    )
    if decoded.strip() != f"SHA256={expected}":
        raise ValueError("Movie differs from source RGB timeline")


def _reel(dest, source, size, samples):
    root, _, paths = source
    frames = dest / "frames"
    frames.mkdir(parents=True)
    digest = hashlib.sha256()
    checksums = root / "checksums.json"
    hashes = None
    if checksums.exists():
        hashes = _read(checksums)
        if not isinstance(hashes, dict):
            raise ValueError("Invalid studio checksums")
    sheet = None
    for n, path in enumerate(paths, 1):
        data = path.read_bytes()
        if (
            hashes is not None
            and hashes.get(f"frames/{path.name}") != hashlib.sha256(data).hexdigest()
        ):
            raise ValueError("Frame disagrees with studio checksums")
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            if image.size != size or image.mode not in ("RGB", "RGBA") or image.is_animated:
                raise ValueError("Expected matching, single RGB or RGBA frames")
            image.verify()
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            pixels = image.convert("RGB").tobytes()
        digest.update(pixels)
        # A new pixel buffer excludes PNG text, EXIF, ICC, DPI and source file names.
        clean = Image.frombytes("RGB", size, pixels)
        clean.save(frames / f"{n:04d}.png")
        if n in samples:
            clean.thumbnail((480, 270), Image.Resampling.LANCZOS)
            w, h = clean.width, clean.height + 22
            if sheet is None:
                sheet = Image.new("RGB", (2 * w, ((len(samples) + 1) // 2) * h), "#202020")
            row, col = divmod(samples.index(n), 2)
            ImageDraw.Draw(sheet).text((col * w + 4, row * h + 4), str(n), fill="white")
            sheet.paste(clean, (col * w, row * h + 22))
    sheet.save(dest / "contact.png")
    _movie(dest, digest.hexdigest())
    return {"take": str(root), "rgb_sha256": digest.hexdigest()}


def _ballot(commitment):
    return {
        "mapping_sha256": commitment,
        "judge": "",
        "independent": None,
        "method_blind": None,
        "watched_both_in_full": None,
        **{label: {"pass": None, **dict.fromkeys(AXES, "")} for label in "AB"},
        "quality": "",
        "reason": "",
    }


def _media(public):
    return {
        path.relative_to(public).as_posix(): _sha(path)
        for label in "AB"
        for path in sorted((public / label).rglob("*"))
        if path.is_file()
    }


def prepare(first, second, public, private):
    """Write the pair and a separate salted commitment opening in fresh directories."""
    inputs = [Path(p).resolve() for p in (first, second)]
    public, private = Path(public).absolute(), Path(private).absolute()
    for out, other in [(public, private), (private, public)]:
        if (
            out.exists()
            or out.is_symlink()
            or any(out.resolve().is_relative_to(p) for p in [other.resolve(), *inputs])
        ):
            raise ValueError("Use fresh, disjoint output directories outside the inputs")
    sources = [_source(p) for p in inputs]
    root, size, paths = sources[0]
    other, other_size, other_paths = sources[1]
    if root == other or size != other_size or len(paths) != len(other_paths):
        raise ValueError("Expected distinct takes with matching dimensions and frame counts")
    if secrets.randbelow(2):
        sources.reverse()
    private.mkdir(mode=0o700, parents=True)
    public.mkdir(parents=True)
    count = len(paths)
    intervals = min(5, count - 1)
    samples = [1 + round(i * (count - 1) / intervals) for i in range(intervals + 1)]
    info = {
        "fps": 24,
        "frames": count,
        "size": list(size),
        "contact_frames": samples,
        "instructions": GUIDE,
    }
    mapping = {
        "nonce": secrets.token_hex(32),
        "sources": {
            label: _reel(public / label, source, size, samples)
            for label, source in zip("AB", sources, strict=True)
        },
        "pair": info,
        "files": _media(public),
    }
    secret = private / "mapping.json"
    _write(secret, mapping)
    secret.chmod(0o600)
    commitment = _sha(secret)
    manifest = {**info, "mapping_sha256": commitment}
    _write(public / "ballot.json", _ballot(commitment))
    _write(public / "pair.json", manifest)
    return manifest


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _check(record, commitment):
    if not isinstance(record, dict) or record.keys() != _ballot(commitment).keys():
        return "Invalid or incomplete ballot"
    if record["mapping_sha256"] != commitment:
        return "Different pair"
    if not _text(record["judge"]) or not _text(record["reason"]):
        return "Missing judge or reasoning"
    for key in ("independent", "method_blind", "watched_both_in_full"):
        if record[key] is not True:
            return f"Unconfirmed {key}"
    for label in "AB":
        reel = record[label]
        if not isinstance(reel, dict) or set(reel) != {"pass", *AXES}:
            return f"Incomplete record for {label}"
        if not all(_text(reel[key]) for key in AXES):
            return f"Missing observations for {label}"
        if reel["pass"] is not True:
            return f"{label} did not pass"
    if record["quality"] != "comparable":
        return "Comparable quality was not affirmed"
    return None


def _sealed_contents(public, media):
    """A stray file can disclose a mapping even when the movies still match."""
    allowed = {"pair.json", "ballot.json", *media}
    expected_dirs = {"A", "B", "A/frames", "B/frames"}
    if public.is_symlink():
        return False
    for path in public.rglob("*"):
        name = path.relative_to(public).as_posix()
        if path.is_symlink() or (
            name not in expected_dirs if path.is_dir() else name not in allowed
        ):
            return False
    return True


def aggregate(public, private, ballots):
    """Verify the frozen pair and retain every supplied judgment, including disagreement."""
    public, private = Path(public), Path(private)
    result = {"status": "inconclusive", "records": [], "issues": []}
    issues = result["issues"]
    try:
        secret = (private / "mapping.json").read_bytes()
        commitment = hashlib.sha256(secret).hexdigest()
        mapping = _parse(secret)
        result["mapping_sha256"] = commitment
        expected = {**mapping["pair"], "mapping_sha256": commitment}
        if (
            not _sealed_contents(public, mapping["files"])
            or _read(public / "pair.json") != expected
            or _read(public / "ballot.json") != _ballot(commitment)
            or mapping["files"] != _media(public)
        ):
            issues.append("Pair or mapping changed")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        issues.append("Cannot verify pair or mapping")
        commitment = None

    judges = set()
    for number, path in enumerate(ballots, 1):
        try:
            record = _read(Path(path))
            if not isinstance(record, dict) or "judge" not in record:
                record = None
        except (OSError, ValueError, RecursionError):
            record = None
        result["records"].append(record)
        issue = _check(record, commitment)
        if issue:
            issues.append(f"Ballot {number} - {issue}")
        else:
            judges.add(" ".join(record["judge"].casefold().split()))
    if len(result["records"]) != 2 or len(judges) != 2:
        issues.append("Need exactly two qualifying independent judges")
    if not issues:
        result["status"] = "comparable"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("first", type=Path)
    build.add_argument("second", type=Path)
    build.add_argument("--public", type=Path, required=True)
    build.add_argument("--private", type=Path, required=True)
    tally = commands.add_parser("aggregate")
    tally.add_argument("public", type=Path)
    tally.add_argument("private", type=Path)
    tally.add_argument("ballots", nargs="*", type=Path)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        try:
            result = prepare(args.first, args.second, args.public, args.private)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            SyntaxError,
            Image.DecompressionBombError,
            subprocess.CalledProcessError,
        ) as exc:
            parser.error(str(exc))
    else:
        result = aggregate(args.public, args.private, args.ballots)
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(result.get("status") == "inconclusive")


if __name__ == "__main__":
    raise SystemExit(main())
