"""Measure how steady the picture is from frame to frame, and plot it.

    flicker.py film.mp4 --plot flicker.png

Three things are measured on every frame:
  mean luma   the frame's average brightness, 0 to 1 (Rec.709 luma of the display values)
  jump        a change in mean luma from one frame to the next that is both large and several
              times larger than the changes around it, and is not on a cut
  shimmer     how much single pixels wobble from frame to frame in places where the picture as a
              whole is holding still: the mean of |(before + after) / 2 - this| in 8-bit steps.
              For plain noise this is close to the noise's standard deviation. Fine detail that
              crawls (aliasing) and a denoiser that boils both raise it; so does film grain.
  patch       the same wobble for the part of the picture that has most of it. The frame is cut
              into eight columns of about square patches and each is averaged over the shot. A
              subject that boils in front of a quiet background (glass, hair, a blurred rim)
              fills a patch or two and hardly moves the frame's own average.

What the shimmer figures cannot tell (the controls are in README.md under "Limits and traps"):
  - Fine texture that slides, as under a slow pan or tilt, reads as shimmer though nothing is wrong.
  - Frames are read 480 pixels across by taking single source pixels, so of a film 1920 across
    one pixel in sixteen is looked at. Noise lies on all of them and is sampled fairly. A wobble
    that sits only on the pixels in between is not seen.
  - An area whose pixels brighten and darken together counts as moving and is left out. Only the
    pump figure sees it, and only when the area is large enough to move the frame's mean.

Cuts come from timeline.json when there is one, otherwise they are detected. Exit code 0: steady.
1: a luma jump inside a shot, a shot that pumps, shimmer above --max-shimmer or a patch above
--max-patch. 2: could not run.
"""

from __future__ import annotations

import argparse
import itertools
from pathlib import Path

import cuts as cuts_tool
import lktools as lt

PATCH_COLUMNS = 8    # patches across the picture
PATCH_STILL = 0.25   # share of a patch that must hold still in a frame for the frame to count


def measure(video, *, width: int = 480, still_level: int = 2) -> dict:
    """Per-frame mean luma, change from the frame before, and shimmer.

    Frames are decoded by taking single source pixels (no averaging), so a pixel's wobble is seen
    at its true size. Shimmer for frame n needs frames n-1 and n+1, so the first and last are 0.
    """
    info = lt.video_info(video)
    w = min(width, info.width)
    h = max(2, round(w * info.height / info.width))
    modules = lt.pil()
    chops, stat, blur = modules.ImageChops, modules.ImageStat.Stat, modules.ImageFilter.BoxBlur(2)
    luma, change, shimmer, steady = [], [], [0.0], [0.0]
    cols = PATCH_COLUMNS
    rows = max(2, round(cols * h / w))
    boxes = [(c * w // cols, r * h // rows, (c + 1) * w // cols, (r + 1) * h // rows)
             for r in range(rows) for c in range(cols)]
    patches = [[None] * len(boxes)]  # per frame, per patch: shimmer, or None where it moved
    older = None  # (luma image, blurred luma, rgb) of the two frames before
    old = None
    for _, raw in lt.read_frames(video, size=(w, h), flags="neighbor", info=info):
        rgb = lt.frame_image(raw, w, h)
        grey = lt.luma_image(rgb)
        soft = grey.filter(blur)
        luma.append(stat(grey).mean[0] / 255)
        change.append(sum(stat(chops.difference(rgb, old[2])).mean) / (3 * 255) if old else 0.0)
        if older is not None:
            # The middle frame against the average of its neighbours, where nothing moved.
            wobble = chops.difference(chops.add(older[0], grey, scale=2.0), old[0])
            moved = chops.lighter(chops.difference(older[1], old[1]),
                                  chops.difference(soft, old[1]))
            mask = moved.point(lambda v: 255 if v <= still_level else 0)
            area = stat(mask).mean[0] / 255
            steady.append(area)
            shimmer.append(stat(wobble, mask).mean[0] if area > 0.02 else 0.0)
            row = []
            for box in boxes:
                part = mask.crop(box)
                still = stat(part).mean[0] / 255
                row.append(stat(wobble.crop(box), part).mean[0] if still >= PATCH_STILL else None)
            patches.append(row)
        older, old = old, (grey, soft, rgb)
    if not luma:
        raise lt.ToolError(f"no frames could be decoded from {video}")
    if len(luma) > 1:
        shimmer.append(0.0)
        steady.append(0.0)
        patches.append([None] * len(boxes))
    return {"fps": info.fps, "frames": len(luma), "size": [w, h], "luma": luma, "change": change,
            "shimmer": shimmer[:len(luma)], "steady": steady[:len(luma)],
            "patch_grid": [cols, rows], "patches": patches[:len(luma)]}


def worst_patch(data: dict, frames) -> tuple[float, int, int]:
    """The patch with the highest shimmer averaged over `frames`: (shimmer, column, row).

    Columns and rows count from 1 at the top left. A patch counts only if it held still in a
    quarter of the frames or more; (0, 0, 0) when none did.
    """
    cols, _ = data["patch_grid"]
    frames = list(frames)
    best = (0.0, 0, 0)
    for index in range(len(data["patches"][0]) if data["patches"] else 0):
        values = [data["patches"][n][index] for n in frames]
        values = [v for v in values if v is not None]
        if not values or len(values) < max(1, len(frames) // 4):
            continue
        mean = sum(values) / len(values)
        if mean > best[0]:
            best = (mean, index % cols + 1, index // cols + 1)
    return best


def analyse(video, *, timeline: lt.Timeline | None = None, plot: Path | None = None,
            jump: float = 0.02, jump_ratio: float = 4.0, max_pump: float = 0.004,
            max_shimmer: float = 3.0, max_patch: float = 4.0,
            data: dict | None = None) -> dict:
    """The full stability report for one video."""
    video = Path(video)
    data = data or measure(video)
    luma, count, fps = data["luma"], data["frames"], data["fps"]
    if timeline:
        cuts = [c for c in timeline.cuts if 0 < c < count]
        spans = [(s.index, s.name, s.start, min(s.end, count - 1)) for s in timeline.shots
                 if s.start < count]
    else:
        cuts = cuts_tool.detect({"change": data["change"], "skip": [1.0] * count})["cuts"]
        edges = [0, *cuts, count]
        spans = [(i + 1, f"shot {i + 1}", a, b - 1)
                 for i, (a, b) in enumerate(itertools.pairwise(edges))]
    problems, warnings, jumps, shots = [], [], [], []
    for index, name, first, last in spans:
        frames = range(first, last + 1)
        step = {n: luma[n] - luma[n - 1] for n in frames if n > first}
        # Pumping: brightness that goes up and down from frame to frame instead of drifting.
        # The upper quartile of the bends is used, so one pop (a jump) does not count as pumping.
        bend = [abs(luma[n - 1] - 2 * luma[n] + luma[n + 1]) / 2 for n in frames
                if first < n < last]
        for n, delta in step.items():
            near = [abs(step[m]) for m in range(n - 6, n + 7) if m != n and m in step]
            if abs(delta) >= jump and abs(delta) >= jump_ratio * lt.median(near):
                jumps.append({**lt.describe_frame(n, timeline, fps), "delta": round(delta, 4)})
        inner = [n for n in frames if first < n < last]
        wobble = [data["shimmer"][n] for n in inner]
        worst = max(inner, key=lambda n: data["shimmer"][n]) if inner else first
        patch, patch_col, patch_row = worst_patch(data, inner)
        row = {
            "shot": index, "name": name, "start": first, "end": last,
            "luma_mean": round(sum(luma[n] for n in frames) / len(frames), 4),
            "luma_min": round(min(luma[n] for n in frames), 4),
            "luma_max": round(max(luma[n] for n in frames), 4),
            "pump": round(lt.percentile(bend, 0.75), 5),
            "shimmer_mean": round(sum(wobble) / len(wobble), 3) if wobble else 0.0,
            "shimmer_p95": round(lt.percentile(wobble, 0.95), 3),
            "shimmer_worst_frame": worst,
            "shimmer_patch": round(patch, 3),
            "shimmer_patch_at": [patch_col, patch_row],
            "steady_area": round(sum(data["steady"][n] for n in inner) / len(inner), 3)
            if inner else 0.0,
        }
        shots.append(row)
        label = f"shot {index:02d} {name}"
        if row["pump"] > max_pump:
            problems.append(f"{label}: brightness pumps from frame to frame (second difference "
                            f"of mean luma {row['pump']:.4f} of full scale, limit {max_pump:g})")
        if row["shimmer_mean"] > max_shimmer:
            problems.append(f"{label}: shimmer {row['shimmer_mean']:.2f} 8-bit steps on average, "
                            f"worst on frame {worst} (limit {max_shimmer:g})")
        elif patch > max_patch:
            cols, rows = data["patch_grid"]
            problems.append(f"{label}: one part of the picture shimmers "
                            f"{row['shimmer_patch']:.2f} 8-bit steps "
                            f"on average through the shot, column {patch_col} of {cols} and row "
                            f"{patch_row} of {rows} from the top left (limit {max_patch:g}); "
                            "look at it at full size")
    for item in jumps:
        problems.append(f"mean luma jumps by {item['delta']:+.3f} inside a shot at "
                        + lt.where(item["frame"], timeline, fps))
    report = {
        "tool": "flicker", "file": str(video), "frames": count, "fps": fps, "cuts": cuts,
        "luma_mean": round(sum(luma) / count, 4), "luma_min": round(min(luma), 4),
        "luma_max": round(max(luma), 4), "shots": shots, "jumps": jumps,
        "per_frame": {"luma": [round(v, 5) for v in luma],
                      "shimmer": [round(v, 3) for v in data["shimmer"]]},
        "settings": {"jump": jump, "jump_ratio": jump_ratio, "max_pump": max_pump,
                     "max_shimmer": max_shimmer, "max_patch": max_patch,
                     "patch_grid": data["patch_grid"], "analysis_size": data["size"]},
        "problems": problems, "warnings": warnings,
    }
    if plot is not None:
        names = [(first, f"{index:02d} {name}") for index, name, first, _ in spans]
        marks = [(j["frame"], luma[j["frame"]], f"f{j['frame']} {j['delta']:+.3f}") for j in jumps]
        panels = [
            {"title": "Mean luma per frame, 0 to 1; dots are jumps inside a shot",
             "points": list(enumerate(luma)), "color": lt.BLUE, "marks": marks},
            {"title": "Shimmer per frame, 8-bit steps, where the picture holds still",
             "points": list(enumerate(data["shimmer"])), "color": lt.ORANGE, "lo": 0.0},
        ]
        report["plot"] = lt.plot_panels(
            plot, title=f"{video.name} · picture stability",
            note=f"{count} frames at {fps:g} fps · vertical lines are cuts", panels=panels,
            x_max=max(1, count - 1), x_label="film frame", cuts=cuts, shot_names=names)
    report["ok"] = not problems
    return report


def render_text(report: dict) -> str:
    rows = [[f"{s['shot']:02d} {s['name']}", f"{s['start']}-{s['end']}", f"{s['luma_mean']:.3f}",
             f"{s['luma_min']:.3f}-{s['luma_max']:.3f}", f"{s['pump']:.4f}",
             f"{s['shimmer_mean']:.2f}", f"{s['shimmer_p95']:.2f}",
             f"{s['shimmer_patch']:.2f} at {s['shimmer_patch_at'][0]},{s['shimmer_patch_at'][1]}"]
            for s in report["shots"]]
    head = ["shot", "frames", "luma", "luma range", "pump", "shimmer", "shimmer p95",
            "worst patch"]
    lines = [f"{report['file']}: {report['frames']} frames", lt.text_table(head, rows)]
    if "plot" in report:
        lines.append(f"plot: {report['plot']['file']}")
    return "\n".join([*lines, lt.verdict_lines(report)])


@lt.cli
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--timeline", type=Path, help="timeline.json (default: beside the video)")
    parser.add_argument("--plot", type=Path, metavar="PNG", help="save the two curves as a picture")
    parser.add_argument("--jump", type=float, default=0.02,
                        help="smallest frame-to-frame change in mean luma that is a jump (0.02)")
    parser.add_argument("--jump-ratio", type=float, default=4.0,
                        help="a jump must be this many times its neighbours' changes (4)")
    parser.add_argument("--max-pump", type=float, default=0.004,
                        help="highest upper-quartile second difference of mean luma in a shot (0.004)")
    parser.add_argument("--max-shimmer", type=float, default=3.0,
                        help="highest mean shimmer allowed in a shot, in 8-bit steps (3)")
    parser.add_argument("--max-patch", type=float, default=4.0,
                        help="highest mean shimmer allowed in any one patch of a shot (4)")
    lt.add_report_args(parser)
    args = parser.parse_args(argv)
    report = analyse(args.video, timeline=lt.find_timeline(args.video, args.timeline),
                     plot=args.plot, jump=args.jump, jump_ratio=args.jump_ratio,
                     max_pump=args.max_pump, max_shimmer=args.max_shimmer,
                     max_patch=args.max_patch)
    return lt.finish(report, render_text(report), args)


if __name__ == "__main__":
    raise SystemExit(main())
