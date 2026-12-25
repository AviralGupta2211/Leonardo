"""Check a delivered video file against what it is meant to be.

    probe.py film.mp4                      check against the kit's own delivery format
    probe.py film.mp4 --audio required     ... and insist on a soundtrack
    probe.py film.mp4 --expect profile=Main --expect channels=2
    probe.py film.mp4 --target none        only report, plus the checks that hold for any file

Reads the container, codec, profile, pixel format, size, frame rate, frame count (by decoding),
colour tags, whether the moov atom is at the front, and the audio stream, and compares picture and
sound durations. Size, rate and frame count are checked against timeline.json when one sits
beside the video or is named with --timeline. Exit code 0: all as wanted. 1: a mismatch. 2: could
not run.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import lktools as lt

# What films/kit/film.h writes: H.264 in MP4, 8-bit 4:2:0, tagged BT.709 limited range, moov first.
KIT_TARGET = {
    "container": "mp4",
    "video_codec": "h264",
    "profile": "High",
    "pix_fmt": "yuv420p",
    "color_primaries": "bt709",
    "color_transfer": "bt709",
    "color_space": "bt709",
    "color_range": "tv",
    "faststart": "yes",
    "audio_codec": "aac",
    "sample_rate": "48000",
}
KEYS = [*KIT_TARGET, "width", "height", "fps", "frames", "channels"]


def top_level_atoms(path: Path) -> list[tuple[str, int, int]]:
    """(type, offset, size) of each top-level box of an MP4 or MOV file."""
    atoms = []
    total = path.stat().st_size
    with path.open("rb") as handle:
        pos = 0
        while pos + 8 <= total:
            handle.seek(pos)
            head = handle.read(16)
            size = int.from_bytes(head[:4], "big")
            kind = head[4:8].decode("latin-1")
            if size == 1 and len(head) == 16:
                size = int.from_bytes(head[8:16], "big")
            elif size == 0:
                size = total - pos
            if size < 8 or not kind.isprintable():
                break
            atoms.append((kind, pos, size))
            pos += size
    return atoms


def moov_at_front(path: Path) -> bool | None:
    """True when the index (moov) comes before the media (mdat), so playback can start at once."""
    kinds = [kind for kind, _, _ in top_level_atoms(path)]
    if "moov" not in kinds or "mdat" not in kinds:
        return None
    return kinds.index("moov") < kinds.index("mdat")


def facts(path: Path) -> dict:
    """Everything measured about the file, as plain values."""
    data = lt.ffprobe_json(path, "-count_frames")
    fmt = data.get("format", {})
    video = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    audio = next((s for s in data["streams"] if s.get("codec_type") == "audio"), None)
    if video is None:
        raise lt.ToolError(f"{path} has no video stream")
    brand = (fmt.get("tags") or {}).get("major_brand", "").strip()
    names = fmt.get("format_name", "").split(",")
    if "mp4" in names:
        container = "mov" if brand == "qt" else "mp4"
    else:
        container = names[0]
    fps = lt.ratio(video.get("avg_frame_rate"))
    frames = lt.number(video.get("nb_read_frames"), int)
    video_seconds = lt.number(video.get("duration"))
    if video_seconds is None and frames and fps:
        video_seconds = frames / fps
    front = moov_at_front(path) if "mp4" in names else None
    out = {
        "container": container,
        "brand": brand,
        "video_codec": video.get("codec_name"),
        "profile": video.get("profile"),
        "level": video.get("level"),
        "pix_fmt": video.get("pix_fmt"),
        "width": video.get("width"),
        "height": video.get("height"),
        "pixel_aspect": video.get("sample_aspect_ratio", "1:1"),
        "fps": fps,
        "fps_text": video.get("avg_frame_rate"),
        "fps_base": video.get("r_frame_rate"),
        "frames": frames,
        "frames_in_container": lt.number(video.get("nb_frames"), int),
        "color_primaries": video.get("color_primaries"),
        "color_transfer": video.get("color_transfer"),
        "color_space": video.get("color_space"),
        "color_range": video.get("color_range"),
        "faststart": None if front is None else ("yes" if front else "no"),
        "video_seconds": video_seconds,
        "video_start": lt.number(video.get("start_time")),
        "video_bit_rate": lt.number(video.get("bit_rate"), int),
        "size_bytes": path.stat().st_size,
        "seconds": lt.number(fmt.get("duration")),
        "audio": audio is not None,
    }
    if audio is not None:
        out.update(
            audio_codec=audio.get("codec_name"),
            audio_profile=audio.get("profile"),
            sample_rate=audio.get("sample_rate"),
            channels=audio.get("channels"),
            channel_layout=audio.get("channel_layout"),
            audio_seconds=lt.number(audio.get("duration")),
            audio_start=lt.number(audio.get("start_time")),
            audio_bit_rate=lt.number(audio.get("bit_rate"), int),
        )
    return out


def build_target(preset: str, timeline: lt.Timeline | None, expects: list[str]) -> dict:
    if preset not in ("kit", "none"):
        raise lt.ToolError(f"unknown target '{preset}': use kit or none")
    target = dict(KIT_TARGET) if preset == "kit" else {}
    if timeline:
        target.update(fps=f"{timeline.fps:g}", frames=str(timeline.frames))
        if timeline.width and timeline.height:
            target.update(width=str(timeline.width), height=str(timeline.height))
    for item in expects:
        key, sep, value = item.partition("=")
        if not sep or key not in KEYS:
            raise lt.ToolError(f"--expect wants key=value with a key from: {', '.join(KEYS)}")
        if value == "any":
            target.pop(key, None)
        else:
            target[key] = value
    return target


def check(path, *, target: dict, audio: str = "any") -> dict:
    """Measure the file and compare it with the target. Returns the report."""
    path = Path(path)
    found = facts(path)
    rows = []

    def row(name, value, wanted=None, ok=None, note=""):
        rows.append({"check": name, "found": value, "wanted": wanted, "ok": ok, "note": note})

    def same(key, name):
        wanted = target.get(key)
        value = found.get(key)
        ok = None if wanted is None else str(value).lower() == str(wanted).lower()
        row(name, "not tagged" if value is None else value, wanted, ok)

    same("container", "container")
    same("video_codec", "video codec")
    same("profile", "profile")
    same("pix_fmt", "pixel format")
    size_wanted = None
    if "width" in target and "height" in target:
        size_wanted = f"{target['width']}x{target['height']}"
    size = f"{found['width']}x{found['height']}"
    row("resolution", size, size_wanted, None if size_wanted is None else size == size_wanted)
    row("pixel shape", found["pixel_aspect"], "1:1", found["pixel_aspect"] in ("1:1", "0:1", "N/A"),
        "pixels that are not square show stretched in some players")
    fps = found["fps"]
    steady = found["fps_text"] == found["fps_base"]
    fps_wanted = lt.number(target.get("fps"))
    fps_ok = steady and (fps_wanted is None or (fps is not None and abs(fps - fps_wanted) < 0.01))
    row("frame rate", f"{fps:.3f} ({found['fps_text']})" if fps else "unknown",
        target.get("fps"), fps_ok, "" if steady else "average and base rate differ: not constant")
    frames_wanted = lt.number(target.get("frames"), int)
    row("frame count", found["frames"], frames_wanted,
        None if frames_wanted is None else found["frames"] == frames_wanted)
    same("color_primaries", "colour primaries")
    same("color_transfer", "transfer function")
    same("color_space", "colour matrix")
    same("color_range", "colour range")
    same("faststart", "moov atom at front")

    if audio == "absent":
        row("audio stream", "present" if found["audio"] else "none", "none", not found["audio"])
    else:
        row("audio stream", "present" if found["audio"] else "none",
            "present" if audio == "required" else None,
            found["audio"] if audio == "required" else None)
    if found["audio"]:
        same("audio_codec", "audio codec")
        same("sample_rate", "sample rate")
        same("channels", "channels")
        frame_s = 1.0 / fps if fps else 1.0 / 24
        video_s, audio_s = found["video_seconds"], found.get("audio_seconds")
        if video_s is not None and audio_s is not None:
            gap = audio_s - video_s
            row("sound minus picture", f"{gap:+.4f} s (picture {video_s:.4f}, sound {audio_s:.4f})",
                f"within {frame_s:.4f} s", abs(gap) <= frame_s + 1e-6,
                "one frame is the tolerance")
        v0, a0 = found.get("video_start"), found.get("audio_start")
        if v0 is not None and a0 is not None:
            row("sound start minus picture start", f"{a0 - v0:+.4f} s", f"within {frame_s:.4f} s",
                abs(a0 - v0) <= frame_s + 1e-6)
    seconds = found["seconds"] or 0.0
    row("length", f"{seconds:.3f} s")
    megabits = found["size_bytes"] * 8 / seconds / 1e6 if seconds else 0.0
    row("file size", f"{found['size_bytes']} bytes ({megabits:.2f} Mbit/s overall)")

    problems = [
        f"{r['check']}: found {r['found']}, wanted {r['wanted']}" + (f" ({r['note']})" if r["note"]
                                                                   and r["ok"] is False else "")
        for r in rows if r["ok"] is False
    ]
    return {"tool": "probe", "file": str(path), "target": target, "audio_policy": audio,
            "found": found, "checks": rows, "problems": problems, "ok": not problems}


def render_text(report: dict) -> str:
    def mark(ok):
        return "-" if ok is None else "ok" if ok else "FAIL"

    rows = [[r["check"], r["found"], "" if r["wanted"] is None else r["wanted"], mark(r["ok"])]
            for r in report["checks"]]
    return "\n".join([report["file"], lt.text_table(["check", "found", "wanted", "result"], rows),
                      lt.verdict_lines(report)])


@lt.cli
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--timeline", type=Path, help="timeline.json (default: beside the video)")
    parser.add_argument("--no-timeline", action="store_true",
                        help="do not look for timeline.json beside the video")
    parser.add_argument("--target", default="kit",
                        help="kit (default): what the film kit's encoder writes. none: no format "
                             "expectations")
    parser.add_argument("--expect", action="append", default=[], metavar="KEY=VALUE",
                        help=f"set or override one expectation; VALUE 'any' drops it. Keys: "
                             f"{', '.join(KEYS)}")
    parser.add_argument("--audio", choices=("any", "required", "absent"), default="any",
                        help="whether a soundtrack must be there (default: either, and checked "
                             "when present)")
    lt.add_report_args(parser)
    args = parser.parse_args(argv)
    timeline = None if args.no_timeline else lt.find_timeline(args.video, args.timeline)
    target = build_target(args.target, timeline, args.expect)
    report = check(args.video, target=target, audio=args.audio)
    return lt.finish(report, render_text(report), args)


if __name__ == "__main__":
    raise SystemExit(main())
