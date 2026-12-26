"""Stills from a video laid out as a labelled grid, so a film can be looked at without playing it.

    contact_sheet.py film.mp4 --per-shot 3 -o sheet.png      first, middle and last frame of each shot
    contact_sheet.py film.mp4 --frames 16                    16 frames evenly spaced over the film
    contact_sheet.py film.mp4 --at 0,47,48,120-123           exact film frames
    contact_sheet.py film.mp4 --cuts 3                       3 frames either side of every cut
    contact_sheet.py film.mp4 --at 96 --crop 0.4,0.3,0.2,0.2 add a zoomed crop beside each still

Every cell is labelled with its shot, film frame and time. timeline.json is read from beside the
video unless --timeline names another. Sheets are 1600 px wide and split into pages rather than
grow taller than --max-height, because a picture shown to a model is scaled down to fit.

Exit code 0: the sheets were written. 1: a requested frame is not in the video. 2: could not run.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cuts as cuts_tool
import lktools as lt


def parse_frame_list(text: str) -> list[int]:
    """'0,12,24-27' -> [0, 12, 24, 25, 26, 27]"""
    frames: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                first, last = (int(v) for v in part.split("-", 1))
                frames.extend(range(first, last + 1))
            else:
                frames.append(int(part))
        except ValueError as exc:
            raise lt.ToolError(f"'{part}' is not a frame number or a range like 10-14") from exc
    return frames


def parse_crop(text: str, width: int, height: int) -> tuple[int, int, int, int]:
    """A crop as x,y,w,h in source pixels. Values up to 1 are fractions of the frame."""
    if text in ("centre", "center"):
        text = "0.375,0.375,0.25,0.25"
    try:
        x, y, w, h = (float(v) for v in text.split(","))
    except ValueError as exc:
        raise lt.ToolError(f"--crop wants x,y,w,h or 'centre', not '{text}'") from exc
    if max(x, y, w, h) <= 1.0:
        x, y, w, h = x * width, y * height, w * width, h * height
    x0, y0 = min(width - 1, max(0, round(x))), min(height - 1, max(0, round(y)))
    return x0, y0, max(1, min(width - x0, round(w))), max(1, min(height - y0, round(h)))


def spaced_frames(total: int, count: int) -> list[int]:
    """`count` frames spread over the film, each in the middle of an equal slice of it."""
    count = max(1, min(count, total))
    return [min(total - 1, int((i + 0.5) * total / count)) for i in range(count)]


def shot_frames(shot: lt.Shot, count: int) -> list[int]:
    """One still is the middle frame; more are spread from the first frame to the last."""
    if count <= 1 or shot.frames == 1:
        return [shot.start + shot.frames // 2]
    count = min(count, shot.frames)
    return [shot.start + round(k * (shot.frames - 1) / (count - 1)) for k in range(count)]


def frame_lines(frame: int, timeline: lt.Timeline | None, fps: float, tag: str = "") -> list[str]:
    seconds = float(frame / lt.snap_fps(fps))
    shot = timeline.shot_at(frame) if timeline else None
    if tag:
        second = f"{shot.index:02d} {shot.name}" if shot else ""
        return [f"f{frame} · {tag}" if tag.strip() else f"f{frame}", f"{second} · {seconds:.3f}s"]
    if shot:
        local = f"frame {frame - shot.start + 1} of {shot.frames}"
        return [f"{shot.index:02d} {shot.name}", f"f{frame} · {seconds:.3f}s · {local}"]
    return [f"f{frame}", f"{seconds:.3f}s"]


def detect_cuts(video: Path) -> list[int]:
    return cuts_tool.detect(cuts_tool.scan(video))["cuts"]


def make_sheet(video, out, *, timeline=None, count=None, per_shot=None, at=None, cut_radius=None,
               crops=(), cols=None, width=1600, max_height=1200) -> dict:
    """Draw the sheet or sheets and return the report that the command prints as JSON."""
    video = Path(video)
    info = lt.video_info(video)
    total = info.frames or (timeline.frames if timeline else 0)
    if not total:
        total = lt.number(lt.ffprobe_json(video, "-count_packets", "-select_streams", "v:0")
                          ["streams"][0].get("nb_read_packets"), int) or 0
    fps = info.fps
    if cut_radius is None and at is None and count is None and per_shot is None:
        per_shot, count = (3, None) if timeline else (None, 12)
    crop_boxes = [parse_crop(c, info.width, info.height) for c in crops]
    row_titles = None
    split_after = None
    groups: list[list[tuple[int, str]]] = []  # rows of (frame, tag) when the rows are fixed
    if cut_radius is not None:
        mode = f"{cut_radius} frames either side of each cut"
        cut_list = timeline.cuts if timeline else detect_cuts(video)
        row_titles = []
        for i, cut in enumerate(cut_list):
            row = []
            for frame in range(cut - cut_radius, cut + cut_radius):
                if 0 <= frame < max(total, cut + 1):
                    tag = "last" if frame == cut - 1 else "first" if frame == cut else " "
                    row.append((frame, tag))
            groups.append(row)
            before = timeline.shot_at(cut - 1) if timeline else None
            after = timeline.shot_at(cut) if timeline else None
            names = f" · from {before.index:02d} {before.name} to {after.index:02d} {after.name}" \
                if before and after else ""
            row_titles.append(f"cut {i + 1} at f{cut} · {float(cut / lt.snap_fps(fps)):.3f}s{names}")
        cols = 2 * cut_radius
        split_after = cut_radius - 1
        samples = [f for row in groups for f, _ in row]
    elif at is not None:
        mode, samples = "chosen frames", list(at)
    elif per_shot is not None:
        if not timeline:
            raise lt.ToolError("--per-shot needs timeline.json (beside the video, or --timeline)")
        mode = f"{per_shot} per shot"
        samples = [f for shot in timeline.shots for f in shot_frames(shot, per_shot)]
    else:
        mode, samples = f"{count} evenly spaced", spaced_frames(total, count)
    per_frame = 1 + len(crop_boxes)
    if cols is None:
        cols = {1: 4, 2: 4, 3: 3, 4: 4}.get(per_frame, per_frame)
    if not samples:
        raise lt.ToolError("there are no frames to show (no cuts in the timeline?)")
    aspect = (info.width, info.height)
    cell_w, cell_h = lt.cell_size(width, cols, aspect, split_after is not None)
    modules = lt.pil()
    thumbs: dict[int, list] = {}
    for frame, raw in lt.read_frames(video, frames=samples, info=info):
        full = lt.frame_image(raw, info.width, info.height)
        thumb = full.resize((cell_w, cell_h), modules.Image.LANCZOS)
        if crop_boxes:
            draw = modules.ImageDraw.Draw(thumb)
            sx, sy = cell_w / info.width, cell_h / info.height
            for x, y, w, h in crop_boxes:
                draw.rectangle([x * sx, y * sy, (x + w) * sx - 1, (y + h) * sy - 1],
                               outline=lt.WARNING, width=2)
        thumbs[frame] = [thumb] + [full.crop((x, y, x + w, y + h)) for x, y, w, h in crop_boxes]
    missing = sorted({f for f in samples if f not in thumbs})

    def cells_for(frame: int, tag: str = "") -> list[lt.Cell]:
        lines = frame_lines(frame, timeline, fps, tag)
        place = lt.describe_frame(frame, timeline, fps)
        cells = [lt.Cell(thumbs[frame][0], lines, {**place, "kind": "frame"})]
        for i, (x, y, w, h) in enumerate(crop_boxes):
            zoom = min(cell_w / w, cell_h / h)
            crop_lines = [f"{lines[0]} · crop {i + 1}", f"x{x} y{y} {w}x{h} px · zoom {zoom:.1f}x"]
            cells.append(lt.Cell(thumbs[frame][i + 1], crop_lines,
                                 {**place, "kind": "crop", "crop": [x, y, w, h],
                                  "zoom": round(zoom, 3)}, edge=lt.WARNING))
        return cells

    if groups:
        rows = [[c for f, tag in row if f in thumbs for c in cells_for(f, tag)] for row in groups]
    else:
        flat = [c for f in samples if f in thumbs for c in cells_for(f)]
        rows = [flat[i:i + cols] for i in range(0, len(flat), cols)]
    title = f"{video.name} · {info.width}x{info.height} · {fps:g} fps · {total} frames"
    pages = lt.draw_sheets(rows, title=title, note=mode, cols=cols, aspect=aspect, width=width,
                           max_height=max_height, row_titles=row_titles, split_after=split_after)
    report = {
        "tool": "contact_sheet",
        "file": str(video),
        "mode": mode,
        "frames": sorted(thumbs),
        "missing": missing,
        "sheets": lt.save_sheets(pages, out),
        "problems": [],
    }
    if missing:
        report["problems"].append(
            f"{len(missing)} requested frames are not in the video (it has {total}): "
            + ", ".join(str(f) for f in missing[:12])
        )
    report["ok"] = not report["problems"]
    return report


def render_text(report: dict) -> str:
    lines = [f"{s['file']}  {s['width']}x{s['height']}  {len(s['cells'])} cells"
             for s in report["sheets"]]
    return "\n".join([*lines, lt.verdict_lines(report)])


@lt.cli
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--timeline", type=Path, help="timeline.json (default: beside the video)")
    pick = parser.add_mutually_exclusive_group()
    pick.add_argument("--frames", type=int, metavar="N", help="N frames evenly spaced")
    pick.add_argument("--per-shot", type=int, metavar="K",
                      help="K frames from each shot (the default, K=3, when there is a timeline)")
    pick.add_argument("--at", metavar="LIST", help="exact film frames, such as 0,47,48,120-123")
    pick.add_argument("--cuts", type=int, nargs="?", const=3, metavar="R",
                      help="strip mode: R frames (default 3) either side of each cut, one row a cut")
    parser.add_argument("--crop", action="append", default=[], metavar="X,Y,W,H",
                        help="add a zoomed crop of every still: source pixels, or fractions of the "
                             "frame when all four are at most 1, or 'centre'. May be repeated")
    parser.add_argument("--cols", type=int, help="pictures per row (strip mode sets its own)")
    parser.add_argument("--width", type=int, default=1600, help="sheet width in pixels")
    parser.add_argument("--max-height", type=int, default=1200,
                        help="start a new sheet rather than grow taller than this")
    parser.add_argument("-o", "--out", type=Path,
                        help="PNG to write (default: <video name>-sheet.png in this folder)")
    lt.add_report_args(parser)
    args = parser.parse_args(argv)
    if args.cols is not None and args.cols < 1:
        parser.error("--cols must be at least 1")
    timeline = lt.find_timeline(args.video, args.timeline)
    out = args.out or Path(f"{args.video.stem}-sheet.png")
    report = make_sheet(
        args.video, out, timeline=timeline, count=args.frames, per_shot=args.per_shot,
        at=parse_frame_list(args.at) if args.at is not None else None, cut_radius=args.cuts,
        crops=args.crop, cols=args.cols if args.cuts is None else None, width=args.width,
        max_height=args.max_height)
    return lt.finish(report, render_text(report), args)


if __name__ == "__main__":
    raise SystemExit(main())
