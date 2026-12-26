"""Find the cuts in an encoded video and compare them with the frames timeline.json gives.

    cuts.py film.mp4                       cuts against timeline.json beside the video
    cuts.py generated.mp4 --timeline guide/timeline.json --tolerance 1
    cuts.py film.mp4 --allow frozen        a held frame is intended here

Also reports black frames, frozen frames (the picture does not change) and flash frames (one frame
unlike both its neighbours). A cut is a frame whose difference from the frame before is large and
several times the difference between its neighbours, so fast motion alone is not called a cut.

Exit code 0: every listed cut is where the timeline says, and nothing else was found. 1: a cut is
missing, moved or unlisted, or there is a black, frozen or flash frame that --allow does not cover.
2: could not run.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import lktools as lt

FAULTS = ("black", "frozen", "flash", "extra")
BLACK_PLACES = {"film head": "at the head of the film", "film tail": "at the tail of the film",
                "inside shot": "inside a shot", "inside film": "inside the film",
                "shot head": "at the head of a shot", "shot tail": "at the tail of a shot"}


def scan(video, *, width: int = 160, black_level: float = 0.06) -> dict:
    """Decode every frame small and measure it: mean luma, how much of it is near black, and how
    far it is from the frame before and from the frame two before (0 = same, 1 = opposite)."""
    info = lt.video_info(video)
    w = min(width, info.width)
    h = max(2, round(w * info.height / info.width))
    modules = lt.pil()
    level = round(black_level * 255)
    luma, dark, change, skip = [], [], [], []
    before = two_before = None

    def distance(a, b) -> float:
        return sum(modules.ImageStat.Stat(modules.ImageChops.difference(a, b)).mean) / (3 * 255)

    for _, raw in lt.read_frames(video, size=(w, h), flags="area", info=info):
        image = lt.frame_image(raw, w, h)
        histogram = lt.luma_image(image).histogram()
        luma.append(sum(i * c for i, c in enumerate(histogram)) / (255 * w * h))
        dark.append(sum(histogram[:level + 1]) / (w * h))
        change.append(distance(image, before) if before is not None else 0.0)
        skip.append(distance(image, two_before) if two_before is not None else 0.0)
        two_before, before = before, image
    if not luma:
        raise lt.ToolError(f"no frames could be decoded from {video}")
    return {"fps": info.fps, "frames": len(luma), "size": [w, h], "luma": luma, "dark": dark,
            "change": change, "skip": skip}


def detect(data: dict, *, min_change: float = 0.01, ratio: float = 3.0, window: int = 5) -> dict:
    """Cuts and flash frames from scan() data.

    Frame n starts a new picture when change[n] is at least min_change and at least `ratio` times
    the median change of the frames within `window` of it. Two such frames in a row are a flash
    frame: one frame that belongs to neither side.
    """
    change, skip = data["change"], data["skip"]
    count = len(change)
    reference = [0.0] * count
    strong = [False] * count
    for i in range(1, count):
        near = [change[j] for j in range(max(1, i - window), min(count, i + window + 1)) if j != i]
        reference[i] = lt.median(near)
        strong[i] = change[i] >= min_change and change[i] >= ratio * reference[i]
    cuts, flashes = [], []
    i = 1
    while i < count:
        if strong[i] and i + 1 < count and strong[i + 1]:
            returns = skip[i + 1] < 0.5 * min(change[i], change[i + 1])
            flashes.append({"frame": i, "returns": returns})
            if not returns:
                cuts += [i, i + 1]
            i += 2
            continue
        if strong[i]:
            cuts.append(i)
        i += 1
    return {"cuts": cuts, "flashes": flashes, "reference": reference, "strong": strong}


def analyse(video, *, timeline: lt.Timeline | None = None, tolerance: int = 0, allow=(),
            min_change: float = 0.01, ratio: float = 3.0, black_level: float = 0.06,
            black_amount: float = 0.98, freeze_level: float = 0.0006, freeze_min: int = 2,
            data: dict | None = None) -> dict:
    """The full cut report for one video. `data` may carry a scan() made earlier."""
    video = Path(video)
    data = data or scan(video, black_level=black_level)
    found = detect(data, min_change=min_change, ratio=ratio)
    change, count, fps = data["change"], data["frames"], data["fps"]
    problems, warnings = [], []

    def place(frame: int) -> dict:
        return lt.describe_frame(frame, timeline, fps)

    def spot(frame: int) -> str:
        return lt.where(frame, timeline, fps)

    report = {"tool": "cuts", "file": str(video), "frames": count, "fps": fps,
              "detected": found["cuts"], "expected": timeline.cuts if timeline else None}
    matched: set[int] = set()
    rows = []
    if timeline:
        problems += [f"timeline: {p}" for p in timeline.problems]
        if count != timeline.frames:
            problems.append(f"the video has {count} frames but the timeline says {timeline.frames}")
        spare = [c for c in found["cuts"] if c not in timeline.cuts]
        for cut in timeline.cuts:
            row = {"expected": cut, **{k: v for k, v in place(cut).items() if k != "frame"}}
            inside = 0 < cut < count
            row["change"] = round(change[cut], 5) if inside else None
            if cut in found["cuts"]:
                row.update(detected=cut, offset=0, status="found")
                matched.add(cut)
            else:
                near = [c for c in spare if c not in matched and abs(c - cut) <= 12]
                peak = inside and change[cut] >= max(change[max(1, cut - 1):cut + 2])
                if near:
                    best = min(near, key=lambda c: abs(c - cut))
                    matched.add(best)
                    row.update(detected=best, offset=best - cut, status="moved")
                    if abs(best - cut) > tolerance:
                        problems.append(
                            f"the cut listed on frame {cut} is on frame {best} in the video "
                            f"({best - cut:+d} frames)")
                elif (peak and change[cut] >= 0.5 * min_change
                      and change[cut] >= 1.5 * found["reference"][cut]):
                    row.update(detected=cut, offset=0, status="weak")
                    warnings.append(f"the cut on frame {cut} is faint: the pictures on its two "
                                    f"sides are nearly alike (change {change[cut]:.4f})")
                else:
                    row.update(detected=None, offset=None, status="missing")
                    problems.append(f"no cut was found at {spot(cut)}, where the timeline lists one")
            rows.append(row)
    report["cuts"] = rows
    extra = [c for c in found["cuts"] if c not in matched] if timeline else []
    report["unexpected"] = [{**place(c), "change": round(change[c], 5)} for c in extra]
    if "extra" not in allow:
        problems += [f"the picture changes abruptly at {spot(c)}, where no cut is listed"
                     for c in extra]

    report["flashes"] = [{**place(f["frame"]), "returns": f["returns"]} for f in found["flashes"]]
    for flash in found["flashes"]:
        kind = "one frame unlike its neighbours" if flash["returns"] else "a shot one frame long"
        (warnings if "flash" in allow else problems).append(f"flash frame, {kind}: "
                                                            + spot(flash["frame"]))

    report["black"] = []
    for first, last in lt.runs_of([d >= black_amount for d in data["dark"]]):
        shot = timeline.shot_at(first) if timeline else None
        if first == 0:
            position = "film head"
        elif last == count - 1:
            position = "film tail"
        elif shot and first > shot.start and last < shot.end:
            position = "inside shot"
        elif shot:
            position = "shot head" if first == shot.start else "shot tail"
        else:
            position = "inside film"
        length = last - first + 1
        report["black"].append({**place(first), "end": last, "frames": length,
                                "position": position})
        text = f"{length} black frame{'s' * (length > 1)} {BLACK_PLACES[position]}: {spot(first)}"
        blink = length < 3 or position in ("inside shot", "inside film")
        (problems if blink and "black" not in allow else warnings).append(text)

    report["frozen"] = []
    black_frames = {f for b in report["black"] for f in range(b["frame"], b["end"] + 1)}
    still = [i >= 1 and c <= freeze_level for i, c in enumerate(change)]
    for first, last in lt.runs_of(still):
        start, length = first - 1, last - first + 2
        if all(f in black_frames for f in range(start, last + 1)):
            continue
        report["frozen"].append({**place(start), "end": last, "frames": length})
        if length >= freeze_min:
            text = f"the picture does not change for {length} frames from {spot(start)}"
            (warnings if "frozen" in allow else problems).append(text)

    report.update(problems=problems, warnings=warnings, ok=not problems,
                  settings={"tolerance": tolerance, "min_change": min_change, "ratio": ratio,
                            "black_level": black_level, "black_amount": black_amount,
                            "freeze_level": freeze_level, "freeze_min": freeze_min,
                            "allow": sorted(allow), "analysis_size": data["size"]})
    return report


def render_text(report: dict) -> str:
    lines = [f"{report['file']}: {report['frames']} frames at {report['fps']:g} fps"]
    if report["cuts"]:
        rows = [[r["expected"], f"{r.get('shot', '')} {r.get('shot_name', '')}".strip(),
                 "-" if r["detected"] is None else r["detected"],
                 "-" if r["offset"] is None else f"{r['offset']:+d}", r["status"]]
                for r in report["cuts"]]
        lines.append(lt.text_table(["listed", "into shot", "found", "offset", "status"], rows))
    else:
        lines.append("cuts found on frames: " + (", ".join(map(str, report["detected"])) or "none"))
    for key, label in (("unexpected", "unlisted abrupt changes"), ("flashes", "flash frames"),
                       ("black", "black runs"), ("frozen", "frozen runs")):
        items = [str(i["frame"]) + (f"-{i['end']}" if "end" in i and i["end"] != i["frame"]
                                    else "") for i in report[key]]
        lines.append(f"{label}: " + (", ".join(items) or "none"))
    return "\n".join([*lines, lt.verdict_lines(report)])


@lt.cli
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--timeline", type=Path, help="timeline.json (default: beside the video)")
    parser.add_argument("--tolerance", type=int, default=0, metavar="N",
                        help="accept a cut up to N frames from where it is listed (default 0)")
    parser.add_argument("--allow", default="", metavar="LIST",
                        help=f"comma-separated faults to report without failing: {', '.join(FAULTS)}"
                             " (extra = abrupt changes the timeline does not list)")
    parser.add_argument("--min-change", type=float, default=0.01,
                        help="smallest frame-to-frame change, 0 to 1, that can be a cut (0.01)")
    parser.add_argument("--ratio", type=float, default=3.0,
                        help="a cut must change this many times more than its neighbours (3)")
    parser.add_argument("--black-level", type=float, default=0.06,
                        help="luma, 0 to 1, at or below which a pixel counts as black (0.06)")
    parser.add_argument("--black-amount", type=float, default=0.98,
                        help="fraction of black pixels that makes a frame black (0.98)")
    parser.add_argument("--freeze-level", type=float, default=0.0006,
                        help="change, 0 to 1, at or below which two frames are the same picture "
                             "(0.0006, about 0.15 of an 8-bit step)")
    parser.add_argument("--freeze-min", type=int, default=2,
                        help="fail on this many identical frames in a row (2)")
    lt.add_report_args(parser)
    args = parser.parse_args(argv)
    allow = {a.strip() for a in args.allow.split(",") if a.strip()}
    if allow - set(FAULTS):
        parser.error(f"--allow takes: {', '.join(FAULTS)}")
    report = analyse(
        args.video, timeline=lt.find_timeline(args.video, args.timeline),
        tolerance=args.tolerance, allow=allow, min_change=args.min_change, ratio=args.ratio,
        black_level=args.black_level, black_amount=args.black_amount,
        freeze_level=args.freeze_level, freeze_min=args.freeze_min)
    return lt.finish(report, render_text(report), args)


if __name__ == "__main__":
    raise SystemExit(main())
