"""Review a film's output folder: run every check and write a folder an agent can read.

    review.py renders/salt-run/preview                    writes renders/salt-run/preview/review/
    review.py renders/salt-run --mode final --out /tmp/r
    review.py after/final --against before/final --changed 3

Runs probe, cuts, flicker and sound on the joined film, checks each shot file and the per-frame
metrics the renderer wrote, draws the contact sheets and plots, and writes:

    review.md     every measured fact, then a scorecard for the judgments that need eyes
    review.json   the same facts for a program
    sheet-*.png   stills of every shot, and the frames either side of every cut
    flicker.png   mean luma and shimmer per frame
    sound.png     spectrogram and loudness over time

Exit code 0: no measured fault. 1: at least one (they are listed first in review.md). 2: could
not run. A clean exit says the file is sound, not that the film is good: score it with your eyes.
"""

from __future__ import annotations

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

import compare as compare_tool
import contact_sheet
import cuts as cuts_tool
import flicker as flicker_tool
import lktools as lt
import probe as probe_tool
import sound as sound_tool

RUBRIC = [
    ("Light", "sheet-overview",
     ("Is there a clear key direction, and do shadows fall where it says they should? Is the "
     "subject brighter or more contrasted than what surrounds it? Are blacks black and "
     "highlights held (see the luma and clipped columns)? Does the light match from shot to "
     "shot within a scene?")),
    ("Composition", "sheet-overview",
     ("Is the subject where the eye lands, at a size that fits the shot's purpose? Is anything "
     "cut by the frame edge or hidden behind something? Is there depth: foreground, subject, "
     "background? Does screen direction hold across each cut (see the cut strips)?")),
    ("Motion", "sheet-cuts",
     ("Across the first, middle and last still of a shot, does the camera move with a purpose and "
     "ease in and out? Do things have weight, or do they slide and pop? Do the frames either "
     "side of each cut differ enough to read as a cut and not as a jump? Check any luma jump, "
     "frozen run or flash frame listed above.")),
    ("Materials", "a crop sheet",
     ("Zoom in before judging (contact_sheet.py --crop). Do surfaces tell metal from stone from "
     "skin, with detail at more than one scale? Is there noise, banding, shimmer or a crawling "
     "edge (see the shimmer column)? Do reflections and shadows touch the things that cast them?")),
    ("Sound", "sound.png",
     ("Does each loud moment in the table sit on the frame of the picture event that causes it? "
     "Is there a bed under the events, or silence between them? Is the level steady from shot "
     "to shot, and does the film start and end cleanly? No picture can show timbre: say what "
     "the spectrogram suggests and mark the rest as unheard.")),
    ("Story clarity", "sheet-overview",
     ("Cover the shot notes and describe each shot from its stills alone, then compare. Would a "
     "stranger know who or what to watch, what changes, and why the film ends where it does? "
     "Is every shot held long enough to read and no longer?")),
]


def read_metrics(path: Path) -> tuple[list[dict], int]:
    """The per-frame lines of a metrics-shot-NN.jsonl file, and how many lines could not be read."""
    rows, bad = [], 0
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            bad += 1
    return rows, bad


def shot_metrics(rows: list[dict]) -> dict:
    """What the renderer measured over one shot."""
    def column(key):
        return [float(r[key]) for r in rows if isinstance(r.get(key), int | float)]

    luma, render = column("luma_mean"), column("render_s")
    areas: dict[str, list[float]] = {}
    for row in rows:
        for name, value in (row.get("objects") or {}).items():
            if isinstance(value, dict) and isinstance(value.get("area"), int | float):
                areas.setdefault(name, []).append(float(value["area"]))
    biggest = sorted(areas.items(), key=lambda kv: -max(kv[1]))[:4]
    return {
        "frames": len(rows),
        "luma_mean": round(sum(luma) / len(luma), 4) if luma else None,
        "luma_min": round(min(luma), 4) if luma else None,
        "luma_max": round(max(luma), 4) if luma else None,
        "clip_high_max": max(column("clip_high"), default=None),
        "clip_low_max": max(column("clip_low"), default=None),
        "render_seconds": round(sum(render), 2) if render else None,
        "objects": [{"name": name, "frames_visible": len(values),
                     "area_max": round(max(values), 4), "area_min": round(min(values), 4)}
                    for name, values in biggest],
    }


def review(folder, *, mode: str | None = None, out_dir: Path | None = None, per_shot: int = 3,
           cut_radius: int = 3, crops=(), allow=(), tolerance: int = 0,
           target_lufs: float | None = None, against: Path | None = None, changed=()) -> dict:
    """Run every check on one output folder, write the review folder, and return the report."""
    # Keep both inputs stable from discovery through the final report write.
    with ExitStack() as inputs:
        output = inputs.enter_context(lt.open_output(folder, mode))
        if against is not None:
            against = inputs.enter_context(lt.locked_folder(against))
        return _review(output, out_dir=out_dir, per_shot=per_shot, cut_radius=cut_radius,
                       crops=crops, allow=allow, tolerance=tolerance, target_lufs=target_lufs,
                       against=against, changed=changed)


def _review(output: lt.Output, *, out_dir, per_shot, cut_radius, crops, allow, tolerance,
            target_lufs, against, changed) -> dict:
    timeline = output.timeline
    if output.film is None:
        raise lt.ToolError(f"{output.folder} holds no joined film yet: render every shot whole "
                           "first, or run the single tools on a shot file")
    film = output.film
    out_dir = Path(out_dir) if out_dir else output.folder / "review"
    out_dir.mkdir(parents=True, exist_ok=True)
    silent_by_design = output.mode == "guide"
    audio_policy = "absent" if silent_by_design else ("required" if output.wav else "any")
    reports = {}
    reports["probe"] = probe_tool.check(
        film, target=probe_tool.build_target("kit", timeline, []), audio=audio_policy)
    reports["cuts"] = cuts_tool.analyse(film, timeline=timeline, tolerance=tolerance, allow=allow)
    stability = flicker_tool.measure(film)
    reports["flicker"] = flicker_tool.analyse(film, timeline=timeline, data=stability,
                                              plot=out_dir / "flicker.png")
    reports["sound"] = sound_tool.analyse(
        film, timeline=timeline, picture=out_dir / "sound.png", target_lufs=target_lufs,
        allow_missing=audio_policy != "required")
    sheets = {}
    sheets["overview"] = contact_sheet.make_sheet(
        film, out_dir / "sheet-overview.png", timeline=timeline, per_shot=per_shot)
    if timeline.cuts:
        sheets["cuts"] = contact_sheet.make_sheet(
            film, out_dir / "sheet-cuts.png", timeline=timeline, cut_radius=cut_radius)
    if crops:
        sheets["crops"] = contact_sheet.make_sheet(
            film, out_dir / "sheet-crops.png", timeline=timeline, per_shot=1, crops=crops)
    if against is not None:
        reports["compare"] = compare_tool.compare(
            against, output.folder, changed=changed, sheet=out_dir / "sheet-compare.png")

    # Shot by shot: the shot's own file, and what the renderer wrote down while making it.
    own = {"problems": [], "warnings": []}
    shots = []
    by_shot = {s["shot"]: s for s in reports["flicker"]["shots"]}
    for shot in timeline.shots:
        row = {"shot": shot.index, "name": shot.name, "start": shot.start, "end": shot.end,
               "frames": shot.frames, "seconds": round(shot.frames / timeline.fps, 3),
               "note": shot.note, "file": None, "file_frames": None, "metrics": None,
               "measured": by_shot.get(shot.index)}
        path = output.shots.get(shot.index)
        if path is None:
            own["warnings"].append(f"shot {shot.index:02d} {shot.name} has no file of its own in "
                                   "the folder")
        else:
            row["file"] = path.name
            row["file_frames"] = lt.video_info(path).frames
            if row["file_frames"] != shot.frames:
                own["problems"].append(
                    f"{path.name} has {row['file_frames']} frames but the timeline gives shot "
                    f"{shot.index:02d} {shot.frames}: the joined film is older or newer than it")
        if shot.index in output.metrics:
            lines, bad = read_metrics(output.metrics[shot.index])
            row["metrics"] = shot_metrics(lines)
            if bad:
                own["warnings"].append(f"{output.metrics[shot.index].name}: {bad} unreadable lines")
            if lines and len(lines) != shot.frames:
                own["warnings"].append(
                    f"{output.metrics[shot.index].name} has {len(lines)} lines for a shot of "
                    f"{shot.frames} frames (a partial re-render appends to it)")
            rendered = row["metrics"]["luma_mean"]
            encoded = row["measured"]["luma_mean"] if row["measured"] else None
            if rendered is not None and encoded is not None and len(lines) == shot.frames:
                row["luma_encoded_minus_rendered"] = round(encoded - rendered, 4)
                if abs(encoded - rendered) > 0.03:
                    own["problems"].append(
                        f"shot {shot.index:02d} {shot.name}: the encoded picture's mean luma is "
                        f"{encoded:.3f} but the renderer measured {rendered:.3f}; a difference "
                        "this large points at a range or matrix mismatch in the encode")
        shots.append(row)
    own["ok"] = not own["problems"]
    reports["shots"] = own

    problems = [f"{tool}: {p}" for tool, r in reports.items() for p in r.get("problems", [])]
    problems += [f"contact sheet: {p}" for s in sheets.values() for p in s["problems"]]
    warnings = [f"{tool}: {w}" for tool, r in reports.items() for w in r.get("warnings", [])]
    result = {
        "tool": "review", "folder": str(output.folder), "mode": output.mode, "film": str(film),
        "name": timeline.name, "review_folder": str(out_dir), "shots": shots,
        "reports": reports, "sheets": sheets, "problems": problems, "warnings": warnings,
        "ok": not problems,
    }
    (out_dir / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    (out_dir / "review.md").write_text(markdown(result, timeline))
    return result


def fmt(value, pattern="{:.3f}", none="-") -> str:
    return none if value is None else pattern.format(value)


def markdown(result: dict, timeline: lt.Timeline) -> str:
    """review.md: the measured faults, the measured facts, the pictures, then the scorecard."""
    reports, sheets = result["reports"], result["sheets"]
    probe, cuts, flicker, sound = (reports[k] for k in ("probe", "cuts", "flicker", "sound"))
    found = probe["found"]
    seconds = timeline.frames / timeline.fps
    lines = [
        f"# Review of {result['name']}" + (f" ({result['mode']})" if result["mode"] else ""),
        "",
        (f"`{result['film']}`: {found['width']}x{found['height']}, {timeline.fps:g} fps, "
        f"{found['frames']} frames, {seconds:.2f} s, {len(timeline.shots)} shots."),
        "",
        "## 1. Measured faults: fix these first",
        "",
    ]
    if result["problems"]:
        lines += [f"- **{p}**" for p in result["problems"]]
    else:
        lines.append("None. Every measured check passed. That says the file is sound, not that "
                     "the film is good.")
    if result["warnings"]:
        lines += ["", "Worth a look, not counted as faults:", ""]
        lines += [f"- {w}" for w in result["warnings"]]

    lines += ["", "## 2. Measured facts", "", "### Delivery (probe.py)", ""]
    rows = [[r["check"], r["found"], "" if r["wanted"] is None else r["wanted"],
             "" if r["ok"] is None else ("ok" if r["ok"] else "**FAIL**")]
            for r in probe["checks"]]
    lines.append(lt.md_table(["Check", "Found", "Wanted", "Result"], rows))

    lines += ["", "### Shots", ""]
    rows = []
    for shot in result["shots"]:
        measured, metrics = shot["measured"] or {}, shot["metrics"] or {}
        if shot["file"] is None:
            file_state = "no file"
        else:
            file_state = "ok" if shot["file_frames"] == shot["frames"] else \
                f"**{shot['file_frames']} frames**"
        luma = "-"
        if measured:
            luma = (f"{measured['luma_mean']:.3f} ({measured['luma_min']:.3f} to "
                    f"{measured['luma_max']:.3f})")
        per_frame = None
        if metrics.get("render_seconds") is not None and metrics.get("frames"):
            per_frame = metrics["render_seconds"] / metrics["frames"]
        seen = ", ".join(f"{o['name']} {100 * o['area_max']:.1f}%"
                         for o in metrics.get("objects", [])) or "-"
        rows.append([
            f"{shot['shot']:02d} {shot['name']}", f"{shot['start']}-{shot['end']}",
            f"{shot['seconds']:.2f}", file_state, luma,
            fmt(metrics.get("clip_high_max"), "{:.2%}"), fmt(measured.get("shimmer_mean"), "{:.2f}"),
            fmt(per_frame, "{:.2f}"), seen, shot["note"] or "-"])
    lines.append(lt.md_table(
        ["Shot", "Frames", "Seconds", "Shot file", "Luma mean (range), encoded", ("Clipped white, "
         "worst frame"), "Shimmer", "Render s per frame", "Largest on screen, at most", "Shot note"],
        rows))
    lines += ["", ("Luma is 0 to 1 on the encoded picture. Clipped white, render time and what is "
              "on screen come from the renderer's metrics files; a dash means there were none.")]

    lines += ["", "### Cuts (cuts.py)", ""]
    if cuts["cuts"]:
        rows = [[r["expected"], f"{r.get('seconds', 0):.3f}",
                 f"{r.get('shot', 0):02d} {r.get('shot_name', '')}",
                 "-" if r["detected"] is None else r["detected"],
                 "-" if r["offset"] is None else f"{r['offset']:+d}", r["status"],
                 fmt(r["change"], "{:.3f}")] for r in cuts["cuts"]]
        lines.append(lt.md_table(["Listed on frame", "Seconds", "Into shot", "Found on frame",
                                  "Offset", "Status", "Change across it (0 to 1)"], rows))
    else:
        lines.append("The timeline lists no cuts.")

    def frame_list(items) -> str:
        parts = [str(i["frame"]) + (f"-{i['end']}" if i.get("end", i["frame"]) != i["frame"]
                                    else "") for i in items]
        return ", ".join(parts) or "none"

    lines += ["", f"- Abrupt changes the timeline does not list: {frame_list(cuts['unexpected'])}",
              f"- Black frames: {frame_list(cuts['black'])}",
              f"- Frozen runs (the picture does not change): {frame_list(cuts['frozen'])}",
              f"- Flash frames: {frame_list(cuts['flashes'])}"]

    lines += ["", "### Picture stability (flicker.py)", ""]
    grid = flicker["settings"].get("patch_grid", [0, 0])
    rows = [[f"{s['shot']:02d} {s['name']}", f"{s['luma_min']:.3f} to {s['luma_max']:.3f}",
             f"{s['pump']:.4f}", f"{s['shimmer_mean']:.2f}", f"{s['shimmer_p95']:.2f}",
             s["shimmer_worst_frame"],
             (f"{s.get('shimmer_patch', 0):.2f} (column {s.get('shimmer_patch_at', [0, 0])[0]}, "
              f"row {s.get('shimmer_patch_at', [0, 0])[1]})"),
             f"{s['steady_area']:.0%}"] for s in flicker["shots"]]
    lines.append(lt.md_table(["Shot", "Mean luma range", "Pump", "Shimmer mean", "Shimmer p95",
                              "Worst frame", "Worst patch", "Area measured"], rows))
    jumps = ", ".join(f"frame {j['frame']} ({j['delta']:+.3f})" for j in flicker["jumps"])
    lines += ["", f"- Luma jumps inside a shot: {jumps or 'none'}",
              ("- Shimmer is in 8-bit steps, measured where the picture holds still; grain reads "
               "as shimmer too, so compare shots with each other."),
              (f"- Worst patch: the picture is cut into {grid[0]} columns and {grid[1]} rows, "
               "counted from the top left, and each patch is averaged over the shot. A subject "
               "that boils in front of a quiet background shows here and not in the mean. Open "
               "that part of a few frames at full size before trusting either number."),
              "", "![flicker](flicker.png)"]

    lines += ["", "### Sound (sound.py)", ""]
    if not sound["audio"]:
        lines.append("The film has no audio stream"
                     + (" (guide films are silent by design)." if result["mode"] == "guide"
                        else "."))
    else:
        rows = [
            ["Stream", f"{sound['codec']}, {sound['sample_rate']} Hz, {sound['channels']} channels"],
            ["Integrated loudness", fmt(sound["integrated_lufs"], "{:.1f} LUFS", "not measurable")],
            ["Loudness range", fmt(sound["loudness_range_lu"], "{:.1f} LU",
                                   "not measured (under 30 windows of 3 s)")],
            ["True peak", fmt(sound["true_peak_dbtp"], "{:.1f} dBTP")],
            ["Silence at head / tail", (f"{fmt(sound.get('head_silence_s'), '{:.2f}')} s / "
                                       f"{fmt(sound.get('tail_silence_s'), '{:.2f}')} s")],
            ["Clipped samples", sound.get("clipped_samples", "-")],
            ["DC offset per channel", ", ".join(f"{v:+.5f}" for v in sound.get("dc_offset", []))],
        ]
        lines.append(lt.md_table(["Measure", "Value"], rows))
        lines += ["", ("Loudest moments. Check that each one sits on the picture event that "
                  "causes it:"), ""]
        rows = []
        for moment in sound["loudest"]:
            frame = moment.get("frame")
            near = min(timeline.cuts, key=lambda c: abs(c - frame), default=None) \
                if frame is not None else None
            rows.append([f"{moment['seconds']:.2f}", "-" if frame is None else frame,
                         f"{moment.get('shot', 0):02d} {moment.get('shot_name', '')}",
                         f"{moment['lufs']:.1f}",
                         "-" if near is None else f"{frame - near:+d} from the cut on {near}"])
        lines.append(lt.md_table(["Seconds", "Frame", "Shot", "Momentary LUFS", "Nearest cut"],
                                 rows))
        if "picture" in sound:
            lines += ["", "![sound](sound.png)"]

    if "compare" in reports:
        compared = reports["compare"]
        lines += ["", "### Against an earlier render (compare.py)", "",
                  f"A is `{compared['a']}`, B is this folder.", ""]
        rows = []
        for pair in compared["pairs"]:
            if "a" not in pair:
                rows.append([pair["what"], f"missing in {pair['missing_in']}", "", ""])
                continue
            state = "identical" if pair["identical"] else f"differs in {pair['differing_frames']}"
            rows.append([pair["what"], state + (" (same bytes)" if pair["bytes_identical"] else ""),
                         fmt(pair.get("psnr_min"), "{:.2f}"), fmt(pair.get("ssim_min"), "{:.4f}")])
        lines.append(lt.md_table(["What", "Result", "Worst PSNR dB", "Worst SSIM"], rows))
        lines += [f"![compare]({Path(s['file']).name})" for s in compared.get("sheets", [])]

    lines += ["", "## 3. Pictures to open", "",
              "Open every one before scoring. Labels give shot, film frame and time.", ""]
    captions = {"overview": "stills of every shot: first, middle and last frame",
                "cuts": "the frames either side of every cut; the yellow bar is the cut",
                "crops": "one still per shot with zoomed crops"}
    for key, sheet in sheets.items():
        lines += [f"- `{Path(s['file']).name}`: {captions[key]}" for s in sheet["sheets"]]
    lines += ["- `flicker.png`: mean luma and shimmer for every frame, with the cuts",
              "- `sound.png`: spectrogram and loudness on the film's time axis"
              if "picture" in sound else "- (no sound picture: the film is silent)",
              "", "A sheet is scaled down, so fine detail is lost. To look closely at one place:",
              "", "```bash",
              (f"python films/tools/contact_sheet.py {result['film']} --at FRAME --crop "
              "0.4,0.3,0.2,0.2 -o close.png"), "```"]

    lines += ["", "## 4. Scorecard: the judgments that need eyes", "",
              ("Score each line from 1 to 10 and name the evidence by shot and frame. "
              "1 to 3: broken or missing. 4 to 5: reads, but looks like a test render. "
              "6 to 7: competent, with visible faults. 8: good, a viewer would not stop on it. "
              "9 to 10: you would put it next to the references. Score what the pictures show, "
              "not what the code intends."), ""]
    lines.append(lt.md_table(
        ["Category", "Score", "Evidence (shot, frame, what is seen)", "Worst thing"],
        [[name, "__ / 10", "", ""] for name, _, _ in RUBRIC]))
    lines.append("")
    for name, picture, questions in RUBRIC:
        lines += [f"**{name}** (open {picture}). {questions}", ""]
    lines += ["### Next step", "",
              "1. Any measured fault in section 1 comes before every score.",
              ("2. Then the lowest score: name the one change that would raise it most, and make "
              "only that change."),
              ("3. Re-render only the shots it touches (`--shot N`), then prove the rest did not "
              "move: `python films/tools/review.py <folder> --against <previous folder> "
              "--changed N`."),
              ("4. Review again. Stop when section 1 is empty and no score is below 8, or when "
              "two rounds in a row raise nothing: then say plainly what is still weak."), "",
              "Lowest score: ____  ·  Change to make: ____  ·  Shots to re-render: ____", ""]
    return "\n".join(lines)


def render_text(result: dict) -> str:
    lines = [f"review of {result['film']}", f"written to {result['review_folder']}/review.md"]
    for tool, report in result["reports"].items():
        state = "ok" if report.get("ok", True) else f"{len(report['problems'])} faults"
        lines.append(f"  {tool:8s} {state}")
    return "\n".join([*lines, lt.verdict_lines(result)])


@lt.cli
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path,
                        help="a film's output folder: the one that holds timeline.json, or its "
                             "parent")
    parser.add_argument("--mode", choices=lt.MODES, help="which render to review, when the "
                                                         "folder holds more than one")
    parser.add_argument("--out", type=Path, help="review folder (default: <folder>/review)")
    parser.add_argument("--per-shot", type=int, default=3, help="stills per shot (3)")
    parser.add_argument("--cut-frames", type=int, default=3,
                        help="frames shown either side of each cut (3)")
    parser.add_argument("--crop", action="append", default=[], metavar="X,Y,W,H",
                        help="also make a sheet with this zoomed crop of each shot; may repeat")
    parser.add_argument("--allow", default="", metavar="LIST",
                        help="faults cuts.py should not fail on: black, frozen, flash, extra")
    parser.add_argument("--tolerance", type=int, default=0,
                        help="frames a cut may sit from where the timeline lists it (0)")
    parser.add_argument("--target-lufs", type=float, help="loudness target, +/- 2 LU")
    parser.add_argument("--against", type=Path, metavar="FOLDER",
                        help="an earlier output folder to compare with, shot by shot")
    parser.add_argument("--changed", default="", metavar="LIST",
                        help="with --against: shot numbers that are meant to differ")
    lt.add_report_args(parser)
    args = parser.parse_args(argv)
    allow = {a.strip() for a in args.allow.split(",") if a.strip()}
    if allow - set(cuts_tool.FAULTS):
        parser.error(f"--allow takes: {', '.join(cuts_tool.FAULTS)}")
    try:
        changed = {int(v) for v in args.changed.split(",") if v.strip()}
    except ValueError:
        parser.error("--changed takes shot numbers, such as 1 or 2,5")
    result = review(args.folder, mode=args.mode, out_dir=args.out, per_shot=args.per_shot,
                    cut_radius=args.cut_frames, crops=args.crop, allow=allow,
                    tolerance=args.tolerance, target_lufs=args.target_lufs, against=args.against,
                    changed=changed)
    return lt.finish(result, render_text(result), args)


if __name__ == "__main__":
    raise SystemExit(main())
