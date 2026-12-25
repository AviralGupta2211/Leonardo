"""Bounded author, build, measure and repair loop with every attempt kept."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import os
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from ..blender.runner import locate_blender
from .contract import PALETTE, VERSION, ContractError, read_requirements, uncovered
from .guard import GuardError, check_program
from .prompt import look_request, program_request, requirements_request

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Job:
    brief: str
    seconds: float = 4.0
    fps: int = 24
    seed: int = 41
    takes: int = 4
    looks: int = 1
    probe_width: int = 480
    probe_height: int = 270
    probe_samples: int = 16
    device: str = "CPU"

    def validate(self):
        if not self.brief.strip() or len(self.brief) > 4000:
            raise ValueError("Give a brief of up to 4000 characters")
        if not math.isfinite(self.seconds) or not 1 <= self.seconds <= 20:
            raise ValueError("Shots last 1 to 20 seconds")
        if not 12 <= self.fps <= 60 or not 1 <= self.takes <= 10 or not 0 <= self.looks <= 3:
            raise ValueError("Unsupported fps, take or look limit")
        return self

    @property
    def frames(self):
        return max(2, round(self.seconds * self.fps))


def sha(text):
    return hashlib.sha256(text if isinstance(text, bytes) else text.encode()).hexdigest()


def save(path, data):
    temp = path.with_name(path.name + ".part")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


# Running Blender


def runtime(blender=None):
    """A Blender binary, or a Python that has the bpy module (LEONARDO_BPY_PYTHON)."""
    module = None if blender else os.environ.get("LEONARDO_BPY_PYTHON")
    if module:
        return [module, "-I"], []
    exe = locate_blender(blender)
    if Path(exe).name.startswith("python"):
        return [exe, "-I"], []
    flags = ["-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "-P"]
    return [exe, *flags], ["--"]


def no_network():
    tool = shutil.which("unshare")
    if not tool:
        return []
    prefix = [tool, "-r", "-n"]
    try:
        done = subprocess.run([*prefix, "true"], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    return prefix if done.returncode == 0 else []


def launch(script, argument, log, *, blender=None, timeout=300):
    """Run one worker with no inherited secrets. Returns seconds and isolation facts."""
    head, tail = runtime(blender)
    prefix = no_network()
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="leonardo-") as home, log.open("wb") as out:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "TMPDIR": home, "LANG": "C.UTF-8"}
        process = subprocess.Popen(
            [*prefix, *head, str(HERE / script), *tail, str(argument)],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            env=env,
            cwd=home,
            start_new_session=True,
        )
        try:
            code = process.wait(timeout)
        except BaseException as err:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            if not isinstance(err, subprocess.TimeoutExpired):
                raise
            code = "timeout"
    return {
        "exit": code,
        "wall_s": round(time.perf_counter() - start, 3),
        "network_blocked": bool(prefix),
    }


def probes(frames):
    return sorted({1, max(1, round(frames / 3)), max(1, round(frames * 2 / 3)), frames})


def picture_checks(folder, frames, moving):
    """Catch pictures that are black, blown out, flat or frozen. Not a beauty score."""
    rows, images = [], []
    for frame in frames:
        with Image.open(folder / f"{frame:04d}.png") as im:
            im = im.convert("RGB")
        images.append(im)
        luma = im.convert("L")
        stat, hist = ImageStat.Stat(luma), luma.histogram()
        total = luma.width * luma.height
        rows.append(
            {
                "frame": frame,
                "mean": round(stat.mean[0] / 255, 4),
                "spread": round(stat.stddev[0] / 255, 4),
                "black": round(sum(hist[:6]) / total, 4),
                "white": round(sum(hist[250:]) / total, 4),
            }
        )
    exposed = all(0.04 <= r["mean"] <= 0.92 and r["black"] < 0.7 and r["white"] < 0.3 for r in rows)
    out = [
        {"check": "exposure", "passed": exposed, "observed": rows},
        {
            "check": "contrast",
            "passed": all(r["spread"] >= 0.03 for r in rows),
            "observed": {"lowest": min(r["spread"] for r in rows)},
        },
    ]
    if moving:
        change = 0.0
        for a, b in itertools.pairwise(images):
            change = max(change, ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0])
        out.append(
            {
                "check": "picture_moves",
                "passed": change / 255 >= 0.002,
                "observed": {"largest_change": round(change / 255, 5)},
            }
        )
    return out


MOTION = {"moves", "rotates", "changes", "starts_before"}


def run_take(root, job, number, source, requirements, *, blender=None):
    folder = root / f"take-{number}"
    folder.mkdir()
    (folder / "program.py").write_text(source, encoding="utf-8")
    report = {"take": number, "program_sha256": sha(source), "stage": "guard", "checks": []}

    def done(**facts):
        report.update(facts)
        report["passed"] = report["stage"] == "complete" and all(
            c["passed"] for c in report["checks"]
        )
        save(folder / "report.json", report)
        return report

    try:
        check_program(source)
    except GuardError as err:
        return done(error=str(err))
    spec = {
        "seconds": job.seconds,
        "fps": job.fps,
        "seed": job.seed,
        "palette": PALETTE,
        "program_sha256": report["program_sha256"],
        "requirements": requirements,
    }
    save(folder / "job.json", spec)
    for stage, script, result in (
        ("build", "worker.py", "build.json"),
        ("measure", "measure.py", "measure.json"),
    ):
        report["stage"] = stage
        report[stage] = launch(script, folder, folder / f"{stage}.log", blender=blender)
        if not (folder / result).is_file():
            return done(error=f"The {stage} step ended early ({report[stage]['exit']})")
        facts = load(folder / result)
        if not facts["ok"]:
            line = f" (program line {facts['line']})" if facts.get("line") else ""
            return done(error=facts["error"] + line)
    if facts["frames"] != [1, job.frames]:
        return done(error="The saved timeline is wrong")
    report["checks"] = facts["checks"]
    report["crops"] = facts["crops"]
    report["blender"] = facts["blender"]
    report["stage"] = "probe"
    frames = probes(job.frames)
    try:
        report["probe"] = render(
            root, folder, frames, folder / "probes", job.probe_width, job.probe_height,
            job.probe_samples, job.device, blender=blender,
        )  # fmt: skip
        moving = any(c["check"] in MOTION for c in requirements["checks"])
        report["checks"] += picture_checks(folder / "probes", frames, moving)
    except (OSError, RuntimeError) as err:
        return done(error=f"Test frames failed: {err}")
    project = (folder / "scene.blend").read_bytes()
    return done(stage="complete", project_sha256=sha(project))


def render(
    root, folder, frames, out, width, height, samples, device, *, blender=None, timeout=3600
):
    out.mkdir()
    task = out / "job.json"
    save(
        task,
        {
            "project": str((folder / "scene.blend").resolve()),
            "frames": list(frames),
            "out": str(out.resolve()),
            "width": width,
            "height": height,
            "samples": samples,
            "device": device,
        },
    )
    facts = launch("shoot.py", task.resolve(), out / "render.log", blender=blender, timeout=timeout)
    missing = [f for f in frames if not (out / f"{f:04d}.png").is_file()]
    if facts["exit"] != 0 or missing:
        raise RuntimeError(f"render exit {facts['exit']}, {len(missing)} frames missing")
    for frame in frames:
        with Image.open(out / f"{frame:04d}.png") as im:
            im.load()
            if im.size != (width, height):
                raise RuntimeError(f"Frame {frame} has the wrong size")
    return facts


# Authors


class Waiting(Exception):
    """The next answer has to be written to this path."""

    def __init__(self, path, request):
        super().__init__(str(path))
        self.path, self.request = path, request


class FileAuthor:
    """Any person or agent that reads a request file and writes the answer beside it."""

    def answer(self, request, path):
        raise Waiting(path, request)


class CommandAuthor:
    """Any model behind a command that reads a prompt on stdin and prints its answer."""

    def __init__(self, command, timeout=900):
        self.command = shlex.split(command)
        if not self.command:
            raise ValueError("Empty author command")
        self.timeout = timeout

    def answer(self, request, path):
        done = subprocess.run(
            self.command,
            input=request.read_text(encoding="utf-8"),
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        if done.returncode or not done.stdout.strip():
            raise RuntimeError(f"Author command failed with exit {done.returncode}")
        path.write_text(unfence(done.stdout), encoding="utf-8")


def unfence(text):
    """Keep only the first fenced block when a model wraps its answer in one."""
    lines = text.strip().splitlines()
    marks = [i for i, line in enumerate(lines) if line.startswith("```")]
    if len(marks) >= 2:
        lines = lines[marks[0] + 1 : marks[1]]
    return "\n".join(lines) + "\n"


def ask(author, request, path, text):
    if path.is_file():
        return
    request.write_text(text, encoding="utf-8")
    author.answer(request, path)


# The loop


def start(root, job):
    root = Path(root)
    if (root / "settings.json").is_file():
        saved = load(root / "settings.json")
        if saved["job"] != asdict(job):
            raise ValueError("This folder belongs to a different job")
        return root
    job.validate()
    if root.exists() and any(root.iterdir()):
        raise ValueError("Choose a new or empty job folder")
    root.mkdir(parents=True, exist_ok=True)
    save(root / "settings.json", {"contract": VERSION, "job": asdict(job)})
    return root


def reopen(root):
    if not (Path(root) / "settings.json").is_file():
        raise ValueError("No job here yet. Start one with --brief")
    return Job(**load(Path(root) / "settings.json")["job"])


def lock_requirements(root, job, author):
    path, lock = root / "requirements.json", root / "requirements.lock"
    problem = None
    for attempt in range(3):
        ask(
            author,
            root / "requirements-request.md",
            path,
            requirements_request(job.brief, job.seconds, problem),
        )
        try:
            data = read_requirements(path, job.brief)
            break
        except ContractError as err:
            if lock.exists() or attempt == 2:
                raise
            problem = str(err)
            path.replace(root / f"requirements-rejected-{sha(path.read_bytes())[:8]}.json")
    digest = sha(path.read_bytes())
    if not lock.exists():
        lock.write_text(digest + "\n")
    elif lock.read_text().strip() != digest:
        raise ContractError("Requirements changed after they were locked")
    return data


def score(report):
    stages = ["guard", "build", "measure", "probe", "complete"]
    good = sum(c["passed"] for c in report["checks"])
    return report["passed"], stages.index(report["stage"]), good / max(1, len(report["checks"]))


def advance(root, author, *, blender=None):
    """Run until the shot is checked, the budget ends, or a FileAuthor must answer."""
    root = Path(root)
    job = reopen(root)
    if (root / "result.json").is_file():
        return load(root / "result.json")
    requirements = lock_requirements(root, job, author)
    reports, looks, notes = [], 0, None
    for number in range(1, job.takes + 1):
        path = root / f"program-{number}.py"
        previous = root / f"program-{number - 1}.py"
        ask(
            author,
            root / f"program-{number}-request.md",
            path,
            program_request(
                job,
                requirements,
                (HERE / "kit.py").read_text(encoding="utf-8"),
                previous.read_text(encoding="utf-8") if reports else None,
                reports[-1] if reports else None,
                notes,
            ),
        )
        source = path.read_text(encoding="utf-8")
        saved = root / f"take-{number}" / "report.json"
        if saved.is_file():
            report = load(saved)
            if report["program_sha256"] != sha(source):
                raise ValueError(f"program-{number}.py changed after it ran")
        else:
            shutil.rmtree(root / f"take-{number}", ignore_errors=True)
            report = run_take(root, job, number, source, requirements, blender=blender)
        reports.append(report)
        notes = None
        if not report["passed"]:
            continue
        if looks >= job.looks or number == job.takes:
            break
        looks += 1
        answer = root / f"look-{number}.json"
        ask(
            author,
            root / f"look-{number}-request.md",
            answer,
            look_request(job, root, number, report),
        )
        verdict = load(answer)
        if verdict.get("verdict") not in ("keep", "revise"):
            raise ValueError("A look must answer keep or revise")
        if verdict["verdict"] == "keep":
            break
        notes = verdict.get("defects") or []
    # Prefer the latest among equals, because a look revision follows a passing take.
    best = max(reports, key=lambda r: (*score(r), r["take"]))
    result = {
        "status": "checked" if best["passed"] else "unresolved",
        "take": best["take"],
        "takes": len(reports),
        "project": f"take-{best['take']}/scene.blend" if best["stage"] == "complete" else None,
        "failed": [c for c in best["checks"] if not c["passed"]],
        "error": best.get("error"),
        "crops": best.get("crops", []),
        "for_review": requirements["review"],
        "unquoted_words": uncovered(requirements, job.brief),
        "creative_acceptance": "not reviewed",
        "worker_s": round(
            sum(
                r.get(k, {}).get("wall_s", 0)
                for r in reports
                for k in ("build", "measure", "probe")
            ),
            3,
        ),
    }
    save(root / "result.json", result)
    return result


def film(root, *, width=960, height=540, samples=32, device=None, blender=None, timeout=7200):
    """Render every frame of the selected take and encode a movie when FFmpeg exists."""
    root = Path(root)
    job, result = reopen(root), load(root / "result.json")
    if not result["project"]:
        raise ValueError("No take produced a complete project")
    out = root / f"film-{width}x{height}"
    folder = root / f"take-{result['take']}"
    frames = range(1, job.frames + 1)
    facts = render(
        root, folder, frames, out, width, height, samples, device or job.device,
        blender=blender, timeout=timeout,
    )  # fmt: skip
    tool = shutil.which("ffmpeg")
    if tool:
        subprocess.run(
            [tool, "-v", "error", "-framerate", str(job.fps), "-i", str(out / "%04d.png"),
             "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
             str(out / "film.mp4")],
            check=True,
        )  # fmt: skip
        facts["movie"] = str(out / "film.mp4")
    return facts
