"""Measure a film's soundtrack: loudness, peaks, silence, clipping, and when the loud moments are.

    sound.py film.mp4                               numbers, and where the loudest moments fall
    sound.py film.mp4 --picture sound.png           also a spectrogram over a loudness curve
    sound.py film.wav --fps 24 --target-lufs -16    a WAV, with a loudness target of -16 +/- 2 LUFS

Integrated loudness, loudness range and true peak come from ffmpeg's ebur128 filter (EBU R 128).
Silence at head and tail, clipping and DC offset are measured on the decoded samples. The loudest
moments are listed with their time, film frame and shot, so they can be set against what the
picture does at that instant.

Exit code 0: nothing wrong. 1: no sound, silence throughout, clipping, a true peak above
--max-true-peak, a DC offset, or loudness outside a stated target. 2: could not run.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import tempfile
from array import array
from pathlib import Path

import lktools as lt


def db(value: float) -> float | None:
    return round(20 * math.log10(value), 2) if value > 0 else None


def level(text: str) -> float | None:
    """A level as ffmpeg prints it; -inf and nan become None."""
    value = lt.number(text)
    return value if value is not None and math.isfinite(value) else None


SPECTRUM = "showspectrumpic=s=1472x512:legend=0:mode=combined:color=magma:scale=log"


def decode(path: Path, spectrum: Path | None = None) -> tuple[str, bytes]:
    """One pass of ffmpeg over the sound: the ebur128 log, the samples as 16-bit PCM, and, when
    asked, a bare spectrogram of the whole band written to `spectrum`."""
    graph = f"[0:a:0]asplit={3 if spectrum else 2}[meter][pcm]" + ("[spec]" if spectrum else "")
    graph += ";[meter]ebur128=peak=sample+true[metered]"
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info", "-y", "-i",
           str(path)]
    outputs = ["-map", "[metered]", "-f", "null", "-", "-map", "[pcm]", "-f", "s16le", "-acodec",
               "pcm_s16le", "pipe:1"]
    if spectrum:
        graph += f";[spec]{SPECTRUM}[picture]"
        outputs += ["-map", "[picture]", "-frames:v", "1", "-update", "1", str(spectrum)]
    done = lt.run([*cmd, "-filter_complex", graph, *outputs])
    return done.stderr.decode("utf-8", "replace"), done.stdout


def loudness(text: str) -> dict:
    """EBU R 128 figures and the momentary loudness every 0.1 s, from ffmpeg's ebur128 log."""
    series = []
    pattern = re.compile(r"t:\s*([\d.]+)\s+TARGET:.*?M:\s*(\S+)\s+S:\s*(\S+)")
    for line in text.splitlines():
        found = pattern.search(line)
        if found:
            series.append((float(found[1]), level(found[2]), level(found[3])))
    summary = text.rsplit("Summary:", 1)[-1] if "Summary:" in text else ""

    def grab(expr: str) -> float | None:
        found = re.search(expr, summary, re.DOTALL)
        return level(found[1]) if found else None

    integrated = grab(r"I:\s*(\S+)\s+LUFS")
    # Loudness range is built from 3 s windows. With only a few of them ffmpeg's figure is an
    # artefact (a 3 s tone reads 20 LU), so it is left out for very short programmes.
    windows = sum(1 for _, _, s in series if s is not None and s > -70)
    return {
        # ffmpeg prints -70 when the programme never rises above the measuring gate.
        "integrated_lufs": integrated if integrated is not None and integrated > -69.9 else None,
        "loudness_range_lu": grab(r"LRA:\s*(\S+)\s+LU") if windows >= 30 else None,
        "sample_peak_dbfs": grab(r"Sample peak:\s+Peak:\s*(\S+)\s+dBFS"),
        "true_peak_dbtp": grab(r"True peak:\s+Peak:\s*(\S+)\s+dBFS"),
        "momentary": [(t, m) for t, m, _ in series],
        "short_term": [(t, s) for t, _, s in series],
    }


def samples_report(raw: bytes, channels: int, rate: int, silence_db: float) -> dict:
    """Clipping, DC offset and silence, measured on the decoded 16-bit samples."""
    samples = array("h")
    samples.frombytes(raw[:len(raw) // (2 * channels) * 2 * channels])
    if sys.byteorder == "big":
        samples.byteswap()
    count = len(samples) // channels
    if count == 0:
        return {"samples": 0, "seconds": 0.0}
    dc, peaks, clipped = [], [], 0
    for c in range(channels):
        one = samples[c::channels]
        dc.append(round(sum(one) / len(one) / 32768, 6))
        peaks.append(max(max(one), -min(one)) / 32768)
        clipped += one.count(32767) + one.count(-32768)
    clip_times = []
    if clipped:
        for full in (32767, -32768):
            pos = 0
            while len(clip_times) < 40:
                try:
                    pos = samples.index(full, pos)
                except ValueError:
                    break
                clip_times.append(round(pos // channels / rate, 4))
                pos += rate // 50 * channels  # skip on 20 ms: one entry per burst
    block = max(1, rate // 100) * channels  # 10 ms
    envelope = []
    for start in range(0, len(samples), block):
        part = samples[start:start + block]
        envelope.append(max(max(part), -min(part)) / 32768)
    floor = 10 ** (silence_db / 20)
    loud = [i for i, v in enumerate(envelope) if v > floor]
    seconds = count / rate
    return {
        "samples": count,
        "seconds": round(seconds, 4),
        "dc_offset": dc,
        "peak_dbfs": [db(p) for p in peaks],
        "clipped_samples": clipped,
        "clip_times": sorted(clip_times)[:20],
        "head_silence_s": round(loud[0] * 0.01, 2) if loud else round(seconds, 2),
        "tail_silence_s": round(max(0.0, seconds - (loud[-1] + 1) * 0.01), 2) if loud
        else round(seconds, 2),
        "silent": not loud,
        "envelope": envelope,
    }


def top_moments(points: list[tuple[float, float]], count: int, apart: float) -> list[tuple]:
    """The `count` highest points that are at least `apart` seconds from one another."""
    chosen: list[tuple[float, float]] = []
    for t, value in sorted((p for p in points if p[1] is not None), key=lambda p: -p[1]):
        if all(abs(t - other) >= apart for other, _ in chosen):
            chosen.append((t, value))
            if len(chosen) == count:
                break
    return chosen


def draw_picture(spectrum: Path, out: Path, report: dict, timeline, fps) -> dict:
    """A spectrogram above the momentary loudness curve, on one time axis, with the cuts drawn."""
    path = Path(report["file"])
    rate, seconds = report["sample_rate"], report["seconds"]
    top_hz = min(16000, rate // 2)
    # The whole band was drawn at a power-of-two height and is cropped here: ffmpeg's own band
    # limit (stop=) puts tones on the wrong row at some picture heights.
    picture = lt.pil().Image.open(spectrum)
    picture.load()
    keep = round(picture.height * top_hz / (rate / 2))
    picture = picture.crop((0, picture.height - keep, picture.width, picture.height))
    ticks = [(hz / top_hz, f"{hz // 1000} kHz" if hz else "0") for hz in range(0, top_hz + 1, 4000)]
    curve = [(max(0.0, t - 0.2), max(-70.0, m)) for t, m in report["momentary"] if m is not None]
    marks = [(m["seconds"], m["lufs"], f"{m['lufs']:.1f} at {m['seconds']:.2f}s")
             for m in report["loudest"]]
    cuts, names = [], []
    if timeline:
        cuts = [timeline.seconds(c) for c in timeline.cuts]
        names = [(timeline.seconds(s.start), f"{s.index:02d} {s.name}") for s in timeline.shots]
    spread = report["loudness_range_lu"]
    note = (f"integrated {report['integrated_lufs']} LUFS · range "
            f"{'not measured' if spread is None else f'{spread} LU'} · true peak "
            f"{report['true_peak_dbtp']} dBTP · vertical lines are cuts")
    panels = [
        {"title": f"Spectrogram, 0 to {top_hz // 1000} kHz, brighter is louder", "image": picture,
         "yticks": ticks},
        {"title": "Momentary loudness, LUFS (400 ms window); dots are the loudest moments",
         "points": curve, "color": lt.BLUE, "hi": 0.0, "marks": marks},
    ]
    return lt.plot_panels(out, title=f"{path.name} · sound", note=note, panels=panels,
                          x_max=seconds, x_label="seconds", cuts=cuts, shot_names=names)


def analyse(path, *, timeline: lt.Timeline | None = None, fps: float | None = None,
            picture: Path | None = None, target_lufs: float | None = None,
            tolerance_lu: float = 2.0, max_true_peak: float = -1.0, silence_db: float = -60.0,
            moments: int = 5, allow_missing: bool = False) -> dict:
    """The full sound report for one file."""
    path = Path(path)
    data = lt.ffprobe_json(path)
    audio = next((s for s in data["streams"] if s.get("codec_type") == "audio"), None)
    video = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    report = {"tool": "sound", "file": str(path), "audio": audio is not None, "problems": [],
              "warnings": []}
    problems, warnings = report["problems"], report["warnings"]
    if audio is None:
        (warnings if allow_missing else problems).append("the file has no audio stream")
        report["ok"] = not problems
        return report
    if fps is None:
        fps = timeline.fps if timeline else (lt.ratio(video.get("avg_frame_rate")) if video
                                             else None)
    channels, rate = int(audio["channels"]), int(audio["sample_rate"])
    report.update(codec=audio.get("codec_name"), sample_rate=rate, channels=channels,
                  channel_layout=audio.get("channel_layout"))
    with tempfile.TemporaryDirectory() as folder:
        spectrum = Path(folder) / "spectrum.png" if picture is not None else None
        text, raw = decode(path, spectrum)
        measured = loudness(text)
        pcm = samples_report(raw, channels, rate, silence_db)
        report.update(seconds=pcm["seconds"])
        if spectrum is not None and spectrum.is_file() and pcm["samples"]:
            spectrum_picture = spectrum.read_bytes()
        else:
            spectrum_picture = None
    envelope = pcm.pop("envelope", [])
    report.update({k: v for k, v in measured.items() if k != "short_term"})
    report.update(pcm)

    def place(seconds: float) -> dict:
        seconds = round(seconds, 3)
        out = {"seconds": seconds}
        if fps:
            frame = int(seconds * fps + 1e-6)
            out.update({k: v for k, v in lt.describe_frame(frame, timeline, fps).items()
                        if k != "seconds"})
        return out

    report["loudest"] = [{**place(max(0.0, t - 0.2)), "lufs": m}
                         for t, m in top_moments(measured["momentary"], moments, 0.75)]
    hits = top_moments([(i * 0.01, v) for i, v in enumerate(envelope)], moments, 0.25)
    report["peaks"] = [{**place(t), "dbfs": db(v)} for t, v in hits if v > 0]

    if pcm.get("samples", 0) == 0:
        problems.append("the audio stream holds no samples")
    elif pcm["silent"]:
        problems.append(f"the soundtrack is silent throughout (nothing above {silence_db:g} dBFS)")
    else:
        if pcm["clipped_samples"]:
            first = pcm["clip_times"][0] if pcm["clip_times"] else 0.0
            problems.append(f"clipping: {pcm['clipped_samples']} samples at full scale, the first "
                            f"at {first:.3f} s")
        worst_dc = max(abs(v) for v in pcm["dc_offset"])
        if worst_dc > 0.01:
            problems.append(f"DC offset of {worst_dc:.4f} of full scale")
        elif worst_dc > 0.002:
            warnings.append(f"small DC offset of {worst_dc:.4f} of full scale")
        peak = measured["true_peak_dbtp"]
        if peak is not None and peak > max_true_peak:
            problems.append(f"true peak {peak:.1f} dBTP is above the limit of {max_true_peak:g}")
        for side in ("head", "tail"):
            if pcm[f"{side}_silence_s"] > 1.0:
                warnings.append(f"{pcm[f'{side}_silence_s']:.2f} s of silence at the {side}")
        loud = measured["integrated_lufs"]
        if loud is None:
            warnings.append("too quiet or too short for an integrated loudness figure")
        elif target_lufs is not None and abs(loud - target_lufs) > tolerance_lu:
            problems.append(f"integrated loudness {loud:.1f} LUFS is outside {target_lufs:g} "
                            f"+/- {tolerance_lu:g}")
    if spectrum_picture is not None:
        with tempfile.TemporaryDirectory() as folder:
            bare = Path(folder) / "spectrum.png"
            bare.write_bytes(spectrum_picture)
            report["picture"] = draw_picture(bare, Path(picture), report, timeline, fps)
    report["ok"] = not problems
    return report


def render_text(report: dict) -> str:
    if not report["audio"]:
        return "\n".join([report["file"], lt.verdict_lines(report)])

    def show(value, unit):
        return "none" if value is None else f"{value:g} {unit}"

    rows = [
        ["stream", (f"{report['codec']}, {report['sample_rate']} Hz, {report['channels']} ch, "
                    f"{report.get('seconds', 0):.3f} s")],
        ["integrated loudness", show(report["integrated_lufs"], "LUFS")],
        ["loudness range", show(report["loudness_range_lu"], "LU")],
        ["true peak", show(report["true_peak_dbtp"], "dBTP")],
        ["sample peak", show(report["sample_peak_dbfs"], "dBFS")],
        ["silence at head", show(report.get("head_silence_s"), "s")],
        ["silence at tail", show(report.get("tail_silence_s"), "s")],
        ["clipped samples", report.get("clipped_samples")],
        ["DC offset per channel", ", ".join(f"{v:+.5f}" for v in report.get("dc_offset", []))],
    ]
    lines = [report["file"], lt.text_table(["measure", "value"], rows), "loudest moments:"]
    for moment in report["loudest"]:
        shot = f"  shot {moment['shot']:02d} {moment['shot_name']}" if "shot" in moment else ""
        frame = f"  frame {moment['frame']}" if "frame" in moment else ""
        lines.append(f"  {moment['seconds']:8.2f} s  {moment['lufs']:6.1f} LUFS{frame}{shot}")
    if "picture" in report:
        lines.append(f"picture: {report['picture']['file']}")
    return "\n".join([*lines, lt.verdict_lines(report)])


@lt.cli
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path, help="a video with sound, or a sound file")
    parser.add_argument("--timeline", type=Path, help="timeline.json (default: beside the file)")
    parser.add_argument("--fps", type=float, help="frame rate for turning times into frames, when "
                                                  "the file has no picture and there is no timeline")
    parser.add_argument("--picture", type=Path, metavar="PNG",
                        help="write a spectrogram over a loudness curve")
    parser.add_argument("--target-lufs", type=float, help="fail if integrated loudness is further "
                                                          "than --tolerance from this")
    parser.add_argument("--tolerance", type=float, default=2.0, help="LU either side (default 2)")
    parser.add_argument("--max-true-peak", type=float, default=-1.0,
                        help="highest true peak allowed, dBTP (default -1)")
    parser.add_argument("--silence-level", type=float, default=-60.0,
                        help="level in dBFS below which sound counts as silence (default -60)")
    parser.add_argument("--moments", type=int, default=5, help="how many loud moments to list")
    parser.add_argument("--allow-missing", action="store_true",
                        help="a file with no audio stream is not a failure (guide films are silent)")
    lt.add_report_args(parser)
    args = parser.parse_args(argv)
    report = analyse(
        args.file, timeline=lt.find_timeline(args.file, args.timeline), fps=args.fps,
        picture=args.picture, target_lufs=args.target_lufs, tolerance_lu=args.tolerance,
        max_true_peak=args.max_true_peak, silence_db=args.silence_level, moments=args.moments,
        allow_missing=args.allow_missing)
    return lt.finish(report, render_text(report), args)


if __name__ == "__main__":
    raise SystemExit(main())
