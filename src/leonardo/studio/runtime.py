"""Render original shots in fresh directories, with an independent reopen per take."""

import hashlib
import json
import math
import os
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from ..blender.runner import locate_blender
from ..evaluation import inspect_render
from .language import interpret, validate
from .motion import inspect_pixels

HERE = Path(__file__).resolve().parent


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(path, data):
    payload = json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
    with path.open("x") as f:
        f.write(payload)


def read(path):
    return json.loads(path.read_text())


def cpu():
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


@dataclass(frozen=True)
class Settings:
    width: int = 1280
    frames: int = 96
    samples: int = 12
    device: str = "CPU"
    assets: str = "procedural"
    ev: float = 0.0
    framing: float = 1.0
    reuse: bool = False

    def check(self):
        if type(self.reuse) is not bool:
            raise ValueError("Expected boolean reuse flag")
        for val, low, high in (
            (self.width, 256, 4096),
            (self.frames, 2, 240),
            (self.samples, 1, 1024),
        ):
            if type(val) is not int or not low <= val <= high:
                raise ValueError(f"Expected integer in [{low}, {high}]")
        if self.width % 32:
            raise ValueError("Width must be divisible by 32")
        if self.device not in ("CPU", "METAL") or self.assets not in ("procedural", "hybrid"):
            raise ValueError("Unknown device or asset path")
        if not (-5 <= self.ev <= 5 and 0.7 <= self.framing <= 2):
            raise ValueError("Exposure or framing outside bounds")


def launch(cmd, log):
    with log.open("x") as f:
        p = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, check=False)
    if p.returncode:
        raise RuntimeError(f"Process exited {p.returncode}. See {log}")


def movie(folder):
    encoder = shutil.which("ffmpeg")
    if not encoder:
        raise RuntimeError("The studio requires ffmpeg to assemble the review movie")
    launch(
        [
            encoder,
            "-v",
            "error",
            "-n",
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-i",
            str(folder / "frames/frame_%04d.png"),
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(folder / "preview.mp4"),
        ],
        folder / "encode.log",
    )
    if not (folder / "preview.mp4").stat().st_size:
        raise RuntimeError("Empty review movie")


def take(path, plan, cfg, exe):
    start, start_cpu = time.perf_counter(), cpu()
    path.mkdir()
    write(path / "plan.json", plan)
    write(path / "settings.json", asdict(cfg))
    fresh = [exe, "--background", "--factory-startup", "--disable-autoexec"]
    worker = ["--python-exit-code", "1", "--python"]
    launch([*fresh, *worker, str(HERE / "film.py"), "--", str(path)], path / "render.log")
    rendered = read(path / "render.json")
    if rendered["plan_sha256"] != sha(path / "plan.json") or rendered["samples"] != cfg.samples:
        raise RuntimeError("Render record inconsistent with requested plan")
    project = path / "shot.blend"
    project_id = sha(project)
    size = (cfg.width, cfg.width * 9 // 16)
    expansion = 0.0
    if cfg.reuse:
        from .sensor import expand

        begin = time.perf_counter()
        expand(path, rendered["sensor"], size, cfg.frames)
        expansion = time.perf_counter() - begin
    if not inspect_render(path, cfg.frames, size=size, blend_name="shot.blend").passed:
        raise RuntimeError("Invalid rendered project or PNG sequence")
    launch(
        [
            *fresh,
            str(project),
            *worker,
            str(HERE / "inspect_scene.py"),
            "--",
            str(path / "plan.json"),
            str(path / "geometry.json"),
            str(cfg.frames),
            str(cfg.width),
        ],
        path / "observer.log",
    )
    geometry = read(path / "geometry.json")
    if (
        not geometry["passed"]
        or len(geometry["frames"]) != cfg.frames
        or sha(project) != project_id
    ):
        raise RuntimeError("Saved scene failed verification")
    pixels = inspect_pixels(path / "frames", cfg, plan, geometry)
    write(path / "pixels.json", pixels)
    movie(path)
    defects = list(pixels["defects"])
    margin = min(min(x, y, 1 - r, 1 - t) for x, y, r, t in (v["bbox"] for v in geometry["frames"]))
    if plan["family"] != "landscape" and margin < 0.015:
        defects.append("framing")
    files = sorted(p for p in path.rglob("*") if p.is_file() and p.suffix != ".log")
    write(path / "checksums.json", {str(p.relative_to(path)): sha(p) for p in files})
    return {
        "take": path.name,
        "settings": asdict(cfg),
        "render": rendered,
        "expansion_s": expansion,
        "margin": margin,
        "project": project_id,
        "evidence": sha(path / "checksums.json"),
        "defects": defects,
        "p95": pixels["p95"],
        "technical_pass": bool(pixels["passed"] and not defects),
        "wall_s": time.perf_counter() - start,
        "cpu_s": cpu() - start_cpu,
    }


def proposal(cfg, measurement):
    # Only one diagnosed change per attempt. Never rewrite the asset or its controls.
    defects = measurement["defects"]
    if "framing" in defects:
        factor = (0.5 - measurement["margin"]) / 0.43
        return replace(cfg, framing=min(2.0, cfg.framing * factor))
    if ("dark" in defects) != ("bright" in defects):
        delta = 2.2 * math.log2(0.78 / max(0.001, measurement["p95"]))
        if "dark" in defects:
            delta = max(0.5, min(2, delta))
        else:
            delta = min(-0.5, max(-2, delta))
        return replace(cfg, ev=min(5.0, max(-5.0, cfg.ev + delta)))
    return None


# Two published requirement lists from the pre-transition parser at
# 10e0d52. Accept only their complete canonical payloads, including plan,
# clause statuses and every unresolved entry. Never accept a partial match.
_EARLY_DRAFTS = {
    "5c13dfc94fee414491cdac045ed459e6f913435a6cec0d56390adf054472cecc",
    "c24d0c741e900d836b2809e77f9b00e7ac8502a5794ef1ffdd1d7d93fd451187",
}


def verify_draft(report):
    if "draft" not in report:
        if "creative_acceptance" in report:
            raise ValueError("Unexpected creative verdict")
        return False
    draft = report["draft"]
    if (
        not isinstance(draft, dict)
        or report.get("creative_acceptance") != "incomplete"
        or draft.get("plan") != report["plan"]
        or not isinstance(draft.get("requirements"), list)
        or not draft["requirements"]
        or not isinstance(draft.get("unresolved"), list)
        or not all(isinstance(v, str) and v.strip() for v in draft["unresolved"])
        or draft.get("coverage") != ("partial" if draft["unresolved"] else "unverified")
        or any(
            not isinstance(row, dict) or row.get("status") == "partial" and not draft["unresolved"]
            for row in draft["requirements"]
        )
    ):
        raise ValueError("Inconsistent draft record")
    from .draft import compile_brief

    plan = report["plan"]
    canonical = json.dumps(draft, sort_keys=True, allow_nan=False)
    if hashlib.sha256(canonical.encode()).hexdigest() not in _EARLY_DRAFTS:
        expected = compile_brief(plan["brief"], plan["seed"])
        if canonical != json.dumps(expected, sort_keys=True, allow_nan=False):
            raise ValueError("Changed coverage, requirements or unresolved instructions")
    return True


def preserve(folder, record):
    manifest = folder / "checksums.json"
    if sha(manifest) != record["evidence"] or any(
        sha(folder / name) != digest for name, digest in read(manifest).items()
    ):
        raise RuntimeError(f"Take changed during evaluation: {folder.name}")


def run(plan, out, cfg, *, blender=None, repairs=1, draft=None):
    start, start_cpu = time.perf_counter(), cpu()
    plan = validate(plan)
    cfg.check()
    if draft is not None and (
        draft.get("plan") != plan or draft.get("coverage") not in ("partial", "unverified")
    ):
        raise ValueError("Unverified draft record and validated plan must agree")
    if plan["camera"] == "scan" or cfg.reuse:
        from .sensor import offsets, validate_reuse

        if cfg.reuse:
            validate_reuse(plan)
        offsets(cfg.width, cfg.frames, plan["speed"])
    if type(repairs) is not int or not 0 <= repairs <= 4:
        raise ValueError("Expected 0 to 4 repairs")
    root = Path(out).expanduser().resolve()
    exe = locate_blender(blender)
    try:
        root.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise ValueError("Choose a fresh studio output") from exc
    report = {
        "plan": plan,
        "status": "error",
        "selected": None,
        "takes": [],
        "human_edits_inside_loop": 0,
    }
    if draft is not None:
        report["draft"] = draft
        report["creative_acceptance"] = "incomplete"
        verify_draft(report)
    incumbent = None
    try:
        for i in range(repairs + 1):
            attempt = take(root / f"take-{i:02}", plan, cfg, exe)
            report["takes"].append(attempt)
            accepted = incumbent is None or (
                set(attempt["defects"]) < set(incumbent["defects"])
                and (attempt["technical_pass"] or attempt["defects"])
            )
            attempt["accepted"] = bool(accepted)
            if not accepted:
                break
            incumbent = attempt
            report["selected"] = attempt["take"]
            if attempt["technical_pass"]:
                break
            new = proposal(cfg, attempt)
            if not new or new == cfg:
                break
            cfg = new
        for record in report["takes"]:
            preserve(root / record["take"], record)
        report["status"] = "technical_pass" if incumbent["technical_pass"] else "unresolved"
    except Exception as exc:
        report["error"] = type(exc).__name__
        raise
    finally:
        report["elapsed_s"] = time.perf_counter() - start
        report["cpu_s"] = cpu() - start_cpu
        write(root / "report.json", report)
    return report


def command(args):
    start = time.perf_counter()
    draft = None
    if args.draft:
        if args.plan or args.sky is not None or args.speed is not None or args.revision:
            raise ValueError("Draft directly from an original brief without overrides")
        from .draft import compile_brief

        draft = compile_brief(args.brief, seed=args.seed)
        plan = validate(draft["plan"])
    elif args.plan:
        plan = validate(read(Path(args.plan)))
    elif args.directed:
        from .intent import parse

        plan = validate(parse(args.brief, seed=args.seed, strict=True))
    else:
        plan = interpret(args.brief, seed=args.seed)
    if args.revision:
        from .revision import revise

        if not args.plan or args.sky is not None or args.speed is not None:
            raise ValueError("Use --revision with --plan and no other creative overrides")
        plan = revise(plan, args.revision)
    if args.sky is not None:
        plan = validate(dict(plan, art={**plan.get("art", {}), "sky": args.sky}))
    if args.speed is not None:
        plan = validate(dict(plan, speed=args.speed))
    if args.plan_only:
        print(json.dumps(draft or plan, indent=2, allow_nan=False))
        return 0
    if not args.out:
        raise ValueError("Choose a fresh output folder with --out")
    cfg = Settings(
        args.width, args.frames, args.samples, args.device, args.assets, args.ev, reuse=args.reuse
    )
    result = run(plan, args.out, cfg, blender=args.blender, repairs=args.repairs, draft=draft)
    print(
        json.dumps(
            {
                "selected": result["selected"],
                "status": result["status"],
                **(
                    {
                        "coverage": draft["coverage"],
                        "unresolved": draft["unresolved"],
                        "creative_acceptance": "incomplete",
                    }
                    if draft
                    else {}
                ),
                "command_s": time.perf_counter() - start,
                "output": args.out,
            }
        )
    )
    if result["status"] != "technical_pass":
        return 3
    return 4 if draft else 0


def add_command(subparsers):
    p = subparsers.add_parser("studio", help="Plan and render an offline editable shot")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("brief", nargs="?")
    source.add_argument("--plan")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--draft",
        action="store_true",
        help="Make a partial study with an explicit list of unresolved directions",
    )
    mode.add_argument("--directed", action="store_true", help="Read multi-sentence art direction")
    p.add_argument("--plan-only", action="store_true")
    p.add_argument("--out")
    p.add_argument("--blender")
    p.add_argument("--assets", choices=["procedural", "hybrid"], default="procedural")
    p.add_argument("--device", choices=["CPU", "METAL"], default="CPU")
    p.add_argument("--frames", type=int, default=96)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--seed", type=int, default=41)
    p.add_argument("--repairs", type=int, default=1)
    p.add_argument(
        "--reuse", action="store_true", help="Reuse rays for a static tabletop lens scan"
    )
    p.add_argument("--ev", type=float, default=0)
    p.add_argument("--speed", type=float)
    p.add_argument("--revision", help="Request one change on a copy of --plan")
    p.add_argument("--sky", help="Override the world tint in this copy of the plan")
    p.set_defaults(func=command)
