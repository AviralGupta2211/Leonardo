"""Decide whether a finished take is right, without trusting the tools that made it.

It opens the saved project again, renders again from it, and decodes the delivered film.
Every new frame and some old ones get a quick small render. A few get a full render that
must match exactly.

python -m experiments.gear_reveal.judge TAKE_DIR REPORT.json [--against APPROVED_DIR] [--exact 7]

With --work DIR the judge keeps its own renders, filed under the project they came from.
"""

import argparse
import fnmatch
import hashlib
import itertools
import json
import random
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

from experiments.gear_reveal.keys import digest

# Quick looks compare small, noisy pictures. Their worst hundredth differs by 25 steps of 255
# or less when all is well, and by 100 or more in a neighbouring frame or a stale reflection.
WRONG = 45


def small(shot):
    """The size for quick looks: 480 pixels wide, or the whole picture when it is smaller."""
    width, height = shot["size"]
    part = min(1, 480 / width)
    return round(width * part), round(height * part)


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tool(*args):
    return subprocess.run(list(map(str, args)), check=True, capture_output=True).stdout


def _module(name, *args):
    """Run one of the Blender steps in a fresh process. Returns True when it accepts."""
    command = [sys.executable, "-m", "experiments.gear_reveal." + name, *map(str, args)]
    return subprocess.run(command, check=False, capture_output=True).returncode == 0


def pictures(source, size):
    """Decode a film, one picture or a folder of numbered pictures at one size."""
    source = Path(source)
    command = ["ffmpeg", "-v", "error"]
    scale = f"scale={size[0]}:{size[1]}:flags=area"
    if source.is_dir():
        command += ["-framerate", "24", "-start_number", "1", "-i", source / "%04d.png"]
    else:
        command += ["-i", source]
        if source.suffix == ".mp4":
            scale += ":in_color_matrix=bt709:in_range=tv"
    command += ["-vf", scale, "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    data = _tool(*command, "-")
    return np.frombuffer(data, "u1").reshape(-1, size[1], size[0], 3)


def soften(x):
    """The same small blur for both pictures, so that pixel filters do not count."""
    x = x.astype(np.float32)
    for axis in (-3, -2):
        for _ in range(2):
            x = (np.roll(x, 1, axis) + 2 * x + np.roll(x, -1, axis)) / 4
    return x[..., 2:-2, 2:-2, :]


def blocks(a, b, side=8):
    """Mean difference of the worst hundredth of all 8 by 8 blocks, in steps of 255."""
    d = np.abs(soften(a) - soften(b)).mean(-1)
    h, w = (n // side * side for n in d.shape)
    d = np.sort(d[:h, :w].reshape(h // side, side, w // side, side).mean((1, 3)), None)
    return float(d[-max(1, round(len(d) / 100)) :].mean())


def container(film, shot):
    """Frame times, formats and the order of the file, as a player meets them."""
    info = json.loads(
        _tool("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", film)
    )
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    sound = next(s for s in info["streams"] if s["codec_type"] == "audio")
    rows = _tool(
        *("ffprobe", "-v", "error", "-select_streams", "v", "-show_entries"),
        *("frame=best_effort_timestamp_time", "-of", "csv=p=0", film),
    )
    times = [float(r.strip(",")) for r in rows.decode().split()]
    head, boxes = film.read_bytes(), []
    at = 0
    while at < len(head):
        n = int.from_bytes(head[at : at + 4], "big")
        boxes.append(head[at + 4 : at + 8].decode())
        at += n if n > 1 else int.from_bytes(head[at + 8 : at + 16], "big")
    late = max(abs(t - i / shot["fps"]) for i, t in enumerate(times))
    tests = {
        "frames": len(times) == shot["frames"],
        "frame times": late < 1e-4,
        "size": [video["width"], video["height"]] == shot["size"],
        "picture format": (video["codec_name"], video["pix_fmt"]) == ("h264", "yuv420p"),
        "color": {video.get(k) for k in ("color_space", "color_transfer", "color_primaries")}
        == {"bt709"},
        "sound format": (sound["codec_name"], sound["sample_rate"], sound["channels"])
        == ("aac", "48000", 2),
        "sound ends with the picture": sound["time_base"] == "1/48000"
        and sound["duration_ts"] * shot["fps"] == shot["frames"] * 48000,
        "starts while loading": boxes.index("moov") < boxes.index("mdat"),
    }
    return tests, {
        "bytes": len(head),
        "largest_time_error": late,
        "picture_bits_per_second": int(video["bit_rate"]),
    }


def order(film, folder, shot):
    """Each film frame must be its own picture, closer than the one before and after."""
    a, b = pictures(film, small(shot)), pictures(folder, small(shot))
    if len(a) != shot["frames"] or len(b) != shot["frames"]:
        return {"every frame is its picture": False}, {"film": len(a), "pictures": len(b)}
    a, b = a.astype(np.int16), b.astype(np.int16)
    own = [float(np.abs(x - y).mean()) for x, y in zip(a, b)]
    still = [i + 2 for i, (x, y) in enumerate(itertools.pairwise(b)) if np.abs(x - y).mean() < 0.02]
    wrong = []
    for i, x in enumerate(a):
        near = [float(np.abs(x - b[j]).mean()) for j in (i - 1, i + 1) if 0 <= j < len(b)]
        # Grain and coding cost about 2.7 steps on small pictures. A neighbour costs 6 or more.
        if own[i] > 4 or own[i] > min(near) + 0.05:
            wrong.append(i + 1)
    text = _tool(
        *("ffmpeg", "-v", "error", "-i", film, "-framerate", "24", "-start_number", "1"),
        *("-i", Path(folder) / "%04d.png", "-lavfi"),
        "[1:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[r];"
        "[0:v][r]ssim=stats_file=-",
        *("-f", "null", "-"),
    ).decode()
    alike = [float(r.split("All:")[1].split()[0]) for r in text.splitlines() if "All:" in r]
    return {
        "every frame is its picture": not wrong,
        "no picture stands still": not still,
        "coding keeps the picture": min(alike) > 0.9,
    }, {
        "still_frames": still,
        "wrong_frames": wrong,
        "largest_mean_difference": max(own),
        "lowest_ssim": min(alike),
    }


def tones(folder, shot):
    """The most blown out and the most black that any picture holds, as shares of its pixels."""
    white, black = {}, {}
    for f in range(1, shot["frames"] + 1):
        brightest = pictures(Path(folder) / f"{f:04d}.png", shot["size"]).max(-1)
        white[f], black[f] = float((brightest == 255).mean()), float((brightest <= 1).mean())
    tests = {
        "lights keep their detail": max(white.values()) < 0.002,
        "shadows keep their detail": max(black.values()) < 0.1,
    }
    worst = {"blown_out": white, "black": black}
    return tests, {
        "most_" + name: {"frame": max(x, key=x.get), "share": max(x.values())}
        for name, x in worst.items()
    }


def played(film):
    """The film's sound placed by the time at which each block is played.

    Some versions of FFmpeg also decode what follows the end of the film. It is left out.
    """
    rows = _tool(
        *("ffprobe", "-v", "error", "-select_streams", "a", "-show_entries"),
        *("frame=pts_time,nb_samples", "-of", "csv=p=0", film),
    )
    rows = [r.split(",") for r in rows.decode().split()]
    rows = [(round(float(t) * 48000), int(n)) for t, n, *_ in rows]
    data = np.frombuffer(
        _tool("ffmpeg", "-v", "error", "-i", film, "-map", "0:a", "-f", "f32le", "-"), "<f4"
    ).reshape(-1, 2)
    gaps = [q[0] - p[0] - p[1] for p, q in itertools.pairwise(rows)]
    start = max(rows[0][0], 0)
    end = _tool(
        *("ffprobe", "-v", "error", "-select_streams", "a"),
        *("-show_entries", "stream=duration_ts", "-of", "csv=p=0", film),
    )
    return np.concatenate([np.zeros((start, 2), np.float32), data])[: int(end)], gaps, start


def onset(x, around, span=0.06):
    """First moment of the knock: where fast energy leaves the level before it."""
    a = int((around - span) * 48000)
    part = np.diff(x[a : a + int(2 * span * 48000)].mean(1), 2)
    power = np.convolve(part**2, np.ones(24) / 24, "valid")
    quiet = np.median(power[: int(span * 48000 * 0.6)])
    loud = np.flatnonzero(power > max(quiet * 60, power.max() * 0.02))
    return None if not len(loud) else (a + int(loud[0]) + 23) / 48000


def lag(a, b, reach=240):
    """Shift in samples that lines up two short pieces of sound."""
    n = 2 * len(a)
    c = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)
    c = np.concatenate([c[-reach:], c[: reach + 1]])
    return int(np.argmax(c)) - reach


def hearing(film, wav, shot, contact):
    """Compare the delivered sound with the master and with the measured contact."""
    with wave.open(str(wav)) as f:
        form = (f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes())
        master = np.frombuffer(f.readframes(form[3]), "<i2").reshape(-1, 2) / 32768
    heard, gaps, start = played(film)
    n = min(len(master), len(heard))
    shifts, step = [], 12000
    for a in range(0, n - step + 1, step):
        one, two = heard[a : a + step].mean(1), master[a : a + step].mean(1)
        shifts.append(lag(one, two))
    noise = heard[:n] - master[:n]
    fidelity = float(10 * np.log10((master[:n] ** 2).mean() / (noise**2).mean()))
    knock = {k: onset(x, contact) for k, x in (("master", master), ("film", heard))}
    late = {k: None if t is None else 1000 * (t - contact) for k, t in knock.items()}
    tests = {
        "master is 48 kHz and as long as the picture": form
        == (48000, 2, 2, round(shot["frames"] * 48000 / shot["fps"])),
        "no clipping": float(np.abs(master).max()) < 0.99 and float(np.abs(heard).max()) < 1,
        "no gap in the film's sound": not any(gaps) and start == 0 and len(heard) == len(master),
        "film sound is the master": max(map(abs, shifts)) <= 1 and fidelity > 12,
        "knock is on the contact": all(t is not None and abs(t) < 3 for t in late.values()),
    }
    return tests, {
        "peak": float(np.abs(master).max()),
        "signal_to_error_db": fidelity,
        "largest_shift_samples": max(map(abs, shifts)),
        "knock_after_contact_ms": late,
    }


def quick_look(take, shot, numbers, work):
    """Render frames again, small, and compare them with the delivered pictures."""
    jobs = []
    for i in range(2):
        scale = round(100 * small(shot)[0] / shot["size"][0])
        command = [sys.executable, "-m", "experiments.gear_reveal.render", take / "take.blend"]
        command += [work / "small", "--frames", ",".join(map(str, numbers[i::2])), "--scale", scale]
        command += ["--samples", "16", "--threads", "2"]
        out = subprocess.DEVNULL
        jobs.append(subprocess.Popen(list(map(str, command)), stdout=out, stderr=out))
    codes = [job.wait() for job in jobs]
    if any(codes):
        raise ValueError("The small renders failed")
    pair = (take / "frames", work / "small")
    return {
        f: round(blocks(*(pictures(d / f"{f:04d}.png", small(shot))[0] for d in pair)), 2)
        for f in numbers
    }


def exact_look(take, shot, numbers, work):
    """Render some frames again at full quality in a new process, without the store."""
    if not _module(
        "render", take / "take.blend", work / "full", "--frames", ",".join(map(str, numbers))
    ):
        raise ValueError("The full renders failed")
    out = {}
    for f in numbers:
        a, b = (
            np.frombuffer(
                _tool(
                    *("ffmpeg", "-v", "error", "-i", folder / f"{f:04d}.png"),
                    *("-f", "rawvideo", "-pix_fmt", "rgb48le", "-"),
                ),
                "<u2",
            )
            for folder in (take / "frames", work / "full")
        )
        same = a.shape == b.shape
        out[f] = float(np.abs(a.astype(int) - b.astype(int)).max() / 257) if same else 255.0
    return out


def outside(before, keys, scope):
    """Changes that the plan did not ask for, found in the two saved projects."""
    out = []
    for a, b in zip(before, keys, strict=True):
        for name in sorted({*a["parts"], *b["parts"]}):
            if a["parts"].get(name) == b["parts"].get(name):
                continue
            asked = [r for p, r in scope.items() if fnmatch.fnmatchcase(name, p)]
            if not any(first <= a["frame"] <= last for first, last in asked):
                out.append(f"{name} on frame {a['frame']}")
    return out


def sound_outside(before, after, scope, fps):
    """Frames whose sound samples differ although the plan did not ask for it."""
    with wave.open(str(before)) as f, wave.open(str(after)) as g:
        a, b = (np.frombuffer(x.readframes(x.getnframes()), "<i2") for x in (f, g))
    if len(a) != len(b):
        return ["length"]
    moved = np.unique(np.flatnonzero(a != b) // 2 * fps // 48000 + 1)
    first, last = scope.get("sound", (0, -1))
    return [int(f) for f in moved if not first <= f <= last]


def locked(take):
    """Are the files of an approved take still the ones that its record names?"""
    record = json.loads((take / "take.json").read_text())
    names = {f"frames/{f['frame']:04d}.png": f["sha256"] for f in record["frames"]}
    names |= {"film.mp4": record["film_sha256"], "sound/mix.wav": record["sound_sha256"]}
    names |= {"take.blend": record["project_sha256"], "shot.json": record["shot_sha256"]}
    return all((take / p).exists() and _hash(take / p) == name for p, name in names.items())


def judge(take, against=None, exact=7, quick=True, keep=None):
    take = Path(take)
    shot = json.loads((take / "shot.json").read_text())
    tests, facts = {}, {}

    def add(result):
        tests.update(result[0])
        facts.update(result[1])

    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        if keep:
            work = Path(keep) / _hash(take / "take.blend")[:16]
            work.mkdir(parents=True, exist_ok=True)
        tests["project passes the audit"] = _module(
            "audit", take / "take.blend", work / "audit.json"
        )
        audit = json.loads((work / "audit.json").read_text())
        tests["project holds the plan"] = audit["plan"] == digest(shot)
        contact = audit["contact"]["second"]
        facts["contact_second"] = contact
        add(container(take / "film.mp4", shot))
        add(order(take / "film.mp4", take / "frames", shot))
        add(tones(take / "frames", shot))
        if contact is not None:
            add(hearing(take / "film.mp4", take / "sound" / "mix.wav", shot, contact))

        if not _module("keys", take / "take.blend", work / "keys.json"):
            raise ValueError("The project cannot be named")
        keys = json.loads((work / "keys.json").read_text())
        changed, untouched = list(range(1, shot["frames"] + 1)), []
        if against:
            against = Path(against)
            tests["the approved take is untouched"] = locked(against)
            if not _module("keys", against / "take.blend", work / "before.json"):
                raise ValueError("The approved project cannot be named")
            before = json.loads((work / "before.json").read_text())
            changed = [b["frame"] for a, b in zip(before, keys) if a["key"] != b["key"]]
            untouched = [f for f in range(1, shot["frames"] + 1) if f not in changed]
            differ = [
                f
                for f in untouched
                if _picture_hash(against / "frames", f) != _picture_hash(take / "frames", f)
            ]
            scope = shot.get("scope", {})
            extra = outside(before, keys, scope)
            wav = [d / "sound" / "mix.wav" for d in (against, take)]
            loud = sound_outside(*wav, scope, shot["fps"])
            tests["unchanged frames are the approved ones"] = not differ
            tests["nothing changed that the plan does not name"] = not extra
            tests["the sound changed only where the plan says"] = not loud
            facts |= {"changed_frames": changed, "differ": differ}
            facts |= {"changes_outside_plan": extra[:20], "sound_outside_plan": loud[:20]}

        # The names could miss something, so a few frames that count as untouched are rendered
        # too. The film decides which ones, so the maker cannot know them beforehand.
        luck = random.Random(_hash(take / "film.mp4"))
        luck.shuffle(untouched)
        worst = []
        if quick:
            looks = quick_look(take, shot, sorted(changed + untouched[:8]), work)
            bad = [f for f, v in looks.items() if v > WRONG]
            tests["every frame looks like its project"] = not bad
            facts |= {"small_difference": looks, "frames_that_look_wrong": bad}
            worst = [max(looks, key=looks.get)]
        if exact:
            # The cover, the contact, and the last frame, which stays on the screen.
            swap = shot["swap_frame"]
            must = [swap - 1, swap, swap + 3, round(audit["contact"]["frame"] or swap)]
            must += [shot["frames"], *worst, *untouched[:1]]
            rest = [f for f in changed if f not in must]
            luck.shuffle(rest)
            numbers = sorted(list(dict.fromkeys(must + rest))[:exact])
            error = exact_look(take, shot, numbers, work)
            tests["full renders match"] = not any(error.values())
            facts["full_render_difference"] = error
    return {"passed": all(tests.values()), "tests": tests, "facts": facts}


def _picture_hash(folder, frame):
    data = _tool(
        *("ffmpeg", "-v", "error", "-i", folder / f"{frame:04d}.png"),
        *("-f", "rawvideo", "-pix_fmt", "rgb48le", "-"),
    )
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("--against", type=Path)
    p.add_argument("--exact", type=int, default=7, help="frames to render again at full size")
    p.add_argument("--skip-quick", action="store_true")
    p.add_argument("--work", type=Path)
    a = p.parse_args()
    r = judge(a.take, a.against, a.exact, not a.skip_quick, a.work)
    a.report.write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps(r["tests"], indent=1))
    raise SystemExit(0 if r["passed"] else 1)
