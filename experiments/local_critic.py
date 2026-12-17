"""Ask a local Qwen3-VL model to review a still or a contact sheet. See docs/LOCAL_CRITIC.md."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

RUNNER = "llama-b13404/llama-mtmd-cli"
RUNNER_SHA256 = "f595e24cfde8a08e1573f34f6b082f67f7be061751e9bb813870325c9fb5ea43"
MODEL = "Qwen3VL-2B-Instruct-Q8_0.gguf"
PROJECTOR = "mmproj-Qwen3VL-2B-Instruct-F16.gguf"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
BACKGROUND = (36, 36, 36)
LIMIT = (
    "Sampled stills cannot establish smooth motion, timing, physical accuracy or unseen defects."
)
FITS = ["matches", "partial", "mismatch", "uncertain"]
FIELDS = ["evidence", "reason", "fit", "suggestion", "uncertainty"]
# A small model may otherwise spend the entire generation budget on its first field.
SENTENCE = {"type": "string", "pattern": r'^[^."\\!?\n\r]+[.!?]$'}
SCHEMA = {
    "type": "object",
    "properties": {key: {"enum": FITS} if key == "fit" else SENTENCE for key in FIELDS},
    "required": FIELDS,
    "additionalProperties": False,
}


def select_frames(source: Path, samples: int) -> tuple[int, list[Path]]:
    """Sample in frame-number order, including both endpoints, without decoding the rest."""
    if source.is_file() and source.suffix.lower() in SUFFIXES:
        return 1, [source]
    if not source.is_dir():
        raise ValueError(f"Expected a frames directory or a PNG, JPEG or WebP image: {source}")

    by_number = {}
    for path in source.iterdir():
        if path.name.startswith(".") or path.suffix.lower() not in SUFFIXES or not path.is_file():
            continue
        match = re.search(r"(\d+)$", path.stem)
        if match:
            number = int(match[1])
            if number in by_number:
                raise ValueError(f"Ambiguous frame {number}: {by_number[number]} and {path}")
            by_number[number] = path
    frames = [by_number[n] for n in sorted(by_number)]
    total = len(frames)
    if total < 3:
        raise ValueError("Need at least three numbered frames in a directory, or one image path")
    count = min(samples, total)
    return total, [frames[round(i * (total - 1) / (count - 1))] for i in range(count)]


def contact_sheet(frames: list[Path]) -> Image.Image:
    """Keep complete frames, put panel letters outside the artwork, strip metadata."""
    single = len(frames) == 1
    side = 1024 if single else 512
    tiles = []
    for path in frames:
        with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as image:
            if getattr(image, "is_animated", False):
                raise ValueError(f"Expected a still frame: {path}")
            tile = ImageOps.exif_transpose(image).convert("RGBA")
            tile.thumbnail((side, side), Image.Resampling.LANCZOS)
            tiles.append(tile)

    width = max(tile.width for tile in tiles)
    height = max(tile.height for tile in tiles)
    header = 0 if single else 32
    columns = 2 if len(tiles) == 4 else 1
    rows = len(tiles) // columns
    sheet = Image.new("RGB", (columns * width, rows * (height + header)), BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=22)
    for index, tile in enumerate(tiles):
        x = (index % columns) * width
        y = (index // columns) * (height + header)
        if not single:
            draw.text((x + 8, y + 3), "ABCD"[index], fill="white", font=font)
        position = (x + (width - tile.width) // 2, y + header + (height - tile.height) // 2)
        sheet.paste(tile, position, tile)
    return sheet


def prompt(brief: str, count: int) -> str:
    layout = {
        1: "This is one still. Do not infer changes over time.",
        3: "Three sampled stills A, B, C run top to bottom.",
        4: "Four sampled stills A, B, C, D run left to right across each row, top row first.",
    }[count]
    return (
        f"Review the image. {layout} Ignore borders and panel labels as artwork. "
        "The brief is a target and may differ completely from the image. "
        f"The requested shot is {json.dumps(brief, ensure_ascii=False)}.\n"
        "Return JSON in English. Keep each text field to one sentence under 20 words.\n"
        "In evidence, describe only the visible subject, background, framing and light. "
        "Cite panel letters for clear differences. Avoid guesses about counts or motion.\n"
        "In reason, compare the main subject first, then check the background and colors. "
        "Identify any contradiction with the brief.\n"
        "Choose fit using these rules in order. "
        "If the requested subject is absent, choose mismatch. "
        "If you cannot identify the subject, choose uncertain. "
        "If the subject is present but a detail differs or motion is unverified, choose partial. "
        "Only choose matches when all requirements are visibly supported.\n"
        "In suggestion, give one specific change or review step. "
        "In uncertainty, name what these pixels cannot establish."
    )


def check_runtime(runtime: Path) -> None:
    # The verified release archive supplies both the executable and its adjacent dylibs.
    runner = runtime / RUNNER
    if not runner.is_file() or hashlib.sha256(runner.read_bytes()).hexdigest() != RUNNER_SHA256:
        raise ValueError(f"Missing or unverified {runner}. See docs/LOCAL_CRITIC.md")
    for name, size in ((MODEL, 1_834_427_424), (PROJECTOR, 819_394_848)):
        path = runtime / name
        if not path.is_file() or path.stat().st_size != size:
            raise ValueError(f"Missing or wrong-size {path}. See docs/LOCAL_CRITIC.md")


def parse_critique(text: str) -> dict:
    try:
        result = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Runner returned invalid or incomplete JSON") from exc
    if (
        not isinstance(result, dict)
        or set(result) != set(FIELDS)
        or any(not isinstance(value, str) or not value.strip() for value in result.values())
        or result["fit"] not in FITS
    ):
        raise ValueError("Runner returned an invalid critique")
    return result


def infer(runtime: Path, work: Path, metal: bool) -> dict:
    # Keep arbitrary brief text out of the subprocess arguments. Never inherit LLAMA_ARG_*
    # options, proxies, credentials or paths to other models from the calling shell.
    cmd = [
        str(runtime / RUNNER),
        "--offline",
        "--no-escape",
        "--no-warmup",
        "-m",
        str(runtime / MODEL),
        "--mmproj",
        str(runtime / PROJECTOR),
        "--image",
        "sheet.png",
        "-f",
        "prompt.txt",
        "--ctx-size",
        "4096",
        "--temp",
        "0",
        "--seed",
        "42",
        "--predict",
        "384",
        "--json-schema",
        json.dumps(SCHEMA),
    ]
    if not metal:
        cmd.extend(
            [
                "--device",
                "none",
                "--gpu-layers",
                "0",
                "--no-mmproj-offload",
                "--fit",
                "off",
                "--threads",
                "6",
            ]
        )
    result = subprocess.run(
        cmd,
        check=False,
        cwd=work,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(work),
            "TMPDIR": str(work),
            "XDG_CACHE_HOME": str(work),
            "HF_HUB_OFFLINE": "1",
        },
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=240,
    )
    if result.returncode:
        raise ValueError(f"Local runner exited {result.returncode}: {result.stderr.strip()[-600:]}")
    return parse_critique(result.stdout)


def review(source: Path, brief: str, runtime: Path, samples: int, metal: bool, out: Path | None):
    if not brief or len(brief.encode("utf-8")) > 1500:
        raise ValueError("Use a nonempty visual brief of at most 1500 UTF-8 bytes")
    if out and out.exists():
        raise ValueError(f"Choose a new output directory: {out}")
    runtime = runtime.resolve()
    check_runtime(runtime)
    total, frames = select_frames(source, samples)
    with tempfile.TemporaryDirectory(prefix="critic-", dir=runtime) as scratch:
        work = Path(scratch)
        sheet = work / "sheet.png"
        contact_sheet(frames).save(sheet)
        (work / "prompt.txt").write_text(prompt(brief, len(frames)), encoding="utf-8")
        start = time.monotonic()
        critique = infer(runtime, work, metal)
        report = {
            "brief": brief,
            "input_count": total,
            "samples": dict(zip("ABCD", (path.name for path in frames))),
            "sheet_sha256": hashlib.sha256(sheet.read_bytes()).hexdigest(),
            "runner": RUNNER,
            "model": MODEL,
            "projector": PROJECTOR,
            "device_request": "auto" if metal else "cpu",
            "inference_seconds": round(time.monotonic() - start, 3),
            "critique": critique,
            "limitations": f"Advisory only. The model can invent details. {LIMIT}",
        }
        if out:
            out.mkdir(parents=True)
            (out / "sheet.png").write_bytes(sheet.read_bytes())
            (out / "critique.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
        return report


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="a directory of numbered frames or one still")
    brief = parser.add_mutually_exclusive_group(required=True)
    brief.add_argument("--brief", help="short visual target")
    brief.add_argument(
        "--brief-file", type=Path, help="UTF-8 text file containing the visual target"
    )
    parser.add_argument(
        "--runtime", type=Path, required=True, help="verified local runtime directory"
    )
    parser.add_argument("--samples", type=int, choices=(3, 4), default=4)
    parser.add_argument("--metal", action="store_true", help="allow Metal offload (default CPU)")
    parser.add_argument(
        "--out", type=Path, help="also save sheet.png and critique.json in a new dir"
    )
    args = parser.parse_args(argv)
    try:
        text = args.brief_file.read_text(encoding="utf-8") if args.brief_file else args.brief
        result = review(args.source, text.strip(), args.runtime, args.samples, args.metal, args.out)
    except subprocess.TimeoutExpired:
        parser.error("Local runner timed out after 240 seconds")
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
