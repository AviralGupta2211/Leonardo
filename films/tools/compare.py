"""Compare two videos, or two film output folders, frame by frame.

    compare.py before/final after/final --changed 1    only shot 1 may differ
    compare.py a.mp4 b.mp4 --sheet diff.png            the worst frames side by side
    compare.py a.mp4 b.mp4 --timeline timeline.json    say which shots differ

Pictures are compared by a hash of every decoded frame, so "identical" means every pixel of every
frame is equal, whatever the files' bytes are. Where frames differ, PSNR and SSIM are measured for
each frame and the worst frames are named. With two folders each shot file is compared with its
partner, and the joined films too. This is the proof that re-rendering one shot left the others
untouched.

Exit code 0: identical, or only the shots named by --changed differ. 1: something else differs.
2: could not run.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import tempfile
from pathlib import Path

import lktools as lt


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def quality(a: Path, b: Path) -> list[dict]:
    """PSNR (dB, None when the frames are equal) and SSIM for each pair of frames."""
    with tempfile.TemporaryDirectory() as folder:
        psnr_log, ssim_log = Path(folder) / "psnr.log", Path(folder) / "ssim.log"
        graph = (
            "[0:v:0]setpts=PTS-STARTPTS,split[a1][a2];[1:v:0]setpts=PTS-STARTPTS,split[b1][b2];"
            f"[a1][b1]psnr=stats_file={psnr_log}:shortest=1[p];"
            f"[a2][b2]ssim=stats_file={ssim_log}:shortest=1[s]"
        )
        lt.run([*lt.FFMPEG, "-i", str(a), "-i", str(b), "-filter_complex", graph,
                "-map", "[p]", "-f", "null", "-", "-map", "[s]", "-f", "null", "-"])
        psnr = [re.search(r"psnr_avg:(\S+)", ln) for ln in psnr_log.read_text().splitlines()]
        ssim = [re.search(r"All:(\S+)", ln) for ln in ssim_log.read_text().splitlines()]
    rows = []
    for i, (p, s) in enumerate(zip(psnr, ssim, strict=False)):
        value = p[1] if p else "nan"
        rows.append({"frame": i,
                     "psnr": None if value in ("inf", "nan") else round(float(value), 3),
                     "ssim": round(float(s[1]), 6) if s else None})
    return rows


def compare_pair(a: Path, b: Path, *, timeline: lt.Timeline | None = None,
                 metrics: bool = True) -> dict:
    """Everything about one pair of files."""
    info_a, info_b = lt.video_info(a), lt.video_info(b)
    same_bytes = file_hash(a) == file_hash(b)
    if same_bytes and info_a.frames:
        # Equal files hold equal pictures: there is nothing to decode.
        hashes_a = hashes_b = [""] * info_a.frames
    else:
        hashes_a, hashes_b = lt.frame_hashes(a), lt.frame_hashes(b)
    same_size = (info_a.width, info_a.height) == (info_b.width, info_b.height)
    shared = min(len(hashes_a), len(hashes_b))
    differing = [i for i in range(shared) if hashes_a[i] != hashes_b[i]]
    out = {
        "a": str(a), "b": str(b),
        "frames_a": len(hashes_a), "frames_b": len(hashes_b),
        "size_a": [info_a.width, info_a.height], "size_b": [info_b.width, info_b.height],
        "bytes_identical": same_bytes,
        "identical": same_size and len(hashes_a) == len(hashes_b) and not differing,
        "differing_frames": len(differing),
        "first_difference": differing[0] if differing else None,
        "differing": lt.frame_ranges(differing),
    }
    if timeline and timeline.frames == len(hashes_a):
        out["shots"] = []
        for shot in timeline.shots:
            count = sum(1 for i in differing if shot.start <= i <= shot.end)
            lost = max(0, shot.end + 1 - shared) if shot.end >= shared else 0
            out["shots"].append({"shot": shot.index, "name": shot.name, "frames": shot.frames,
                                 "differing_frames": count + lost,
                                 "identical": count == 0 and lost == 0})
    if metrics and not out["identical"] and same_size and shared:
        rows = quality(a, b)
        out["per_frame"] = rows
        finite = [r["psnr"] for r in rows if r["psnr"] is not None]
        scores = [r["ssim"] for r in rows if r["ssim"] is not None]
        out.update(
            psnr_min=min(finite) if finite else None,
            psnr_mean_of_differing=round(sum(finite) / len(finite), 3) if finite else None,
            ssim_min=min(scores) if scores else None,
            ssim_mean=round(sum(scores) / len(scores), 6) if scores else None,
            worst=[r["frame"] for r in sorted((r for r in rows if r["psnr"] is not None),
                                              key=lambda r: r["psnr"])[:8]],
        )
    return out


def draw_sheet(pair: dict, out: Path, *, timeline, mode: str, count: int, gain: float) -> list:
    """The worst frames of a pair as rows of A, B and (in diff mode) their difference."""
    a, b = Path(pair["a"]), Path(pair["b"])
    info = lt.video_info(a)
    shared = min(pair["frames_a"], pair["frames_b"])
    frames = sorted(pair.get("worst", [])[:count])
    if not frames:
        frames = sorted({min(shared - 1, int((i + 0.5) * shared / count)) for i in range(count)})
    by_frame = {r["frame"]: r for r in pair.get("per_frame", [])}
    size = (info.width, info.height)
    modules = lt.pil()
    pictures_a = {f: lt.frame_image(raw, *size) for f, raw in lt.read_frames(a, frames=frames)}
    pictures_b = {f: lt.frame_image(raw, *size)
                  for f, raw in lt.read_frames(b, frames=frames, size=size)}
    rows, titles = [], []
    for frame in frames:
        if frame not in pictures_a or frame not in pictures_b:
            continue
        place = lt.describe_frame(frame, timeline, info.fps)
        score = by_frame.get(frame, {})
        psnr = "equal" if score.get("psnr") is None else f"PSNR {score['psnr']:.1f} dB"
        ssim = "" if score.get("ssim") is None else f" · SSIM {score['ssim']:.4f}"
        shot = f" · {place['shot']:02d} {place['shot_name']}" if "shot" in place else ""
        titles.append(f"f{frame} · {place['seconds']:.3f}s{shot} · {psnr}{ssim}")
        cells = [lt.Cell(pictures_a[frame], ["A", a.name], {**place, "kind": "a"}),
                 lt.Cell(pictures_b[frame], ["B", b.name], {**place, "kind": "b"})]
        if mode == "diff":
            delta = modules.ImageChops.difference(pictures_a[frame], pictures_b[frame])
            delta = delta.point(lambda v: min(255, round(v * gain)))
            cells.append(lt.Cell(delta, [f"difference x{gain:g}", "black means equal"],
                                 {**place, "kind": "difference"}))
        rows.append(cells)
    if not rows:
        return []
    what = "worst frames by PSNR" if pair.get("worst") else "evenly spaced frames"
    note = f"A: {a}   B: {b}   {what}"
    pages = lt.draw_sheets(rows, title=f"compare · {a.name} against {b.name}", note=note,
                           cols=3 if mode == "diff" else 2, aspect=size, row_titles=titles,
                           max_height=1400)
    return lt.save_sheets(pages, out)


def compare(a, b, *, timeline: lt.Timeline | None = None, changed=(), sheet: Path | None = None,
            sheet_mode: str = "diff", sheet_frames: int = 3, gain: float = 8.0,
            metrics: bool = True) -> dict:
    """Compare two files or two output folders and return the report."""
    a, b = Path(a), Path(b)
    report = {"tool": "compare", "a": str(a), "b": str(b), "changed_allowed": sorted(changed),
              "pairs": [], "problems": [], "warnings": []}
    problems, warnings = report["problems"], report["warnings"]
    if a.is_dir() != b.is_dir():
        raise lt.ToolError("give two video files or two output folders, not one of each")
    main_pair = None
    if a.is_dir():
        out_a, out_b = lt.find_output(a), lt.find_output(b)
        timeline = out_a.timeline
        layout_a = [(s.name, s.frames) for s in out_a.timeline.shots]
        layout_b = [(s.name, s.frames) for s in out_b.timeline.shots]
        report["same_shot_list"] = layout_a == layout_b
        if layout_a != layout_b:
            warnings.append("the two timelines list different shots or shot lengths")
        for index in sorted(set(out_a.shots) | set(out_b.shots)):
            if index not in out_a.shots or index not in out_b.shots:
                side = "B" if index in out_a.shots else "A"
                report["pairs"].append({"what": f"shot {index:02d}", "shot": index,
                                        "identical": False, "missing_in": side})
                problems.append(f"shot {index:02d} has no file in {side}")
                continue
            pair = compare_pair(out_a.shots[index], out_b.shots[index], metrics=metrics)
            pair.update(what=f"shot {index:02d}", shot=index)
            report["pairs"].append(pair)
        if out_a.film and out_b.film:
            pair = compare_pair(out_a.film, out_b.film, metrics=metrics,
                                timeline=timeline if layout_a == layout_b else None)
            pair.update(what="film")
            report["pairs"].append(pair)
            main_pair = pair
        elif not report["pairs"]:
            raise lt.ToolError("the folders hold no shot files and no joined film to compare")
        if main_pair is None:
            real = [p for p in report["pairs"] if "a" in p]
            main_pair = next((p for p in real if not p["identical"]), real[0] if real else None)
    else:
        pair = compare_pair(a, b, timeline=timeline, metrics=metrics)
        pair.update(what="file")
        report["pairs"].append(pair)
        main_pair = pair

    for pair in report["pairs"]:
        if "a" not in pair:
            continue
        if pair["frames_a"] != pair["frames_b"]:
            problems.append(f"{pair['what']}: A has {pair['frames_a']} frames, B has "
                            f"{pair['frames_b']}")
        if pair["size_a"] != pair["size_b"]:
            problems.append(f"{pair['what']}: the pictures are different sizes")
        shots = pair.get("shots")
        if shots is not None:
            units = [(s["shot"], s["identical"], f"{pair['what']}, shot {s['shot']:02d} {s['name']}",
                      s["differing_frames"]) for s in shots]
        else:
            units = [(pair.get("shot"), pair["identical"], pair["what"], pair["differing_frames"])]
        # A joined film that cannot be split into shots (the shot lists differ) proves nothing
        # either way when the shot files themselves were compared: it is noted, not failed.
        loose = pair["what"] == "film" and shots is None and len(report["pairs"]) > 1
        for shot, identical, label, count in units:
            if identical and shot in changed:
                warnings.append(f"{label} was expected to change but is identical")
            if not identical and shot not in changed:
                text = f"{label} differs ({count} frames)"
                if loose:
                    warnings.append(text + "; the shot lists differ, so see the shot files")
                else:
                    problems.append(text)
    if sheet is not None and main_pair is not None:
        report["sheets"] = draw_sheet(main_pair, Path(sheet), timeline=timeline, mode=sheet_mode,
                                      count=sheet_frames, gain=gain)
    report["identical"] = all(p.get("identical") for p in report["pairs"])
    report["ok"] = not problems
    return report


def render_text(report: dict) -> str:
    rows = []
    for pair in report["pairs"]:
        if "a" not in pair:
            rows.append([pair["what"], "-", f"missing in {pair['missing_in']}", "", "", ""])
            continue
        if pair["bytes_identical"]:
            state = "identical (same bytes)"
        elif pair["identical"]:
            state = "identical pictures"
        else:
            state = f"differs in {pair['differing_frames']} frames"
        psnr = pair.get("psnr_min")
        rows.append([pair["what"], f"{pair['frames_a']}/{pair['frames_b']}", state,
                     "" if pair["first_difference"] is None else pair["first_difference"],
                     "" if psnr is None else f"{psnr:.2f}",
                     "" if pair.get("ssim_min") is None else f"{pair['ssim_min']:.4f}"])
        for shot in pair.get("shots", []):
            state = "identical" if shot["identical"] else f"differs in {shot['differing_frames']}"
            rows.append([f"  shot {shot['shot']:02d} {shot['name']}", shot["frames"], state,
                         "", "", ""])
    head = ["what", "frames A/B", "result", "first differing frame", "worst PSNR dB", "worst SSIM"]
    lines = [f"A: {report['a']}", f"B: {report['b']}", lt.text_table(head, rows)]
    lines += [f"sheet: {s['file']}" for s in report.get("sheets", [])]
    return "\n".join([*lines, lt.verdict_lines(report)])


@lt.cli
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("a", type=Path, help="a video, or a film output folder")
    parser.add_argument("b", type=Path, help="the other one")
    parser.add_argument("--timeline", type=Path,
                        help="for two files: timeline.json that says which frames are which shot "
                             "(default: beside A)")
    parser.add_argument("--changed", default="", metavar="LIST",
                        help="shot numbers that are meant to differ, such as 1 or 2,5")
    parser.add_argument("--sheet", type=Path, metavar="PNG",
                        help="write a contact sheet of the worst frames")
    parser.add_argument("--sheet-mode", choices=("diff", "side"), default="diff",
                        help="diff: A, B and their difference (default). side: A and B only")
    parser.add_argument("--sheet-frames", type=int, default=3, help="rows on the sheet (3)")
    parser.add_argument("--gain", type=float, default=8.0,
                        help="how much the difference picture is brightened (8)")
    parser.add_argument("--no-metrics", action="store_true", help="skip PSNR and SSIM")
    lt.add_report_args(parser)
    args = parser.parse_args(argv)
    try:
        changed = {int(v) for v in args.changed.split(",") if v.strip()}
    except ValueError:
        parser.error("--changed takes shot numbers, such as 1 or 2,5")
    timeline = None if args.a.is_dir() else lt.find_timeline(args.a, args.timeline)
    report = compare(args.a, args.b, timeline=timeline, changed=changed, sheet=args.sheet,
                     sheet_mode=args.sheet_mode, sheet_frames=args.sheet_frames, gain=args.gain,
                     metrics=not args.no_metrics)
    return lt.finish(report, render_text(report), args)


if __name__ == "__main__":
    raise SystemExit(main())
