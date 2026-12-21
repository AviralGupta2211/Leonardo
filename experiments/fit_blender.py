"""Materialize development layouts, reconcile an artist finish and verify copies."""

import argparse
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from experiments.fit_panel import save
from experiments.meridian_run import digest

ROOT = Path(__file__).resolve().parent


def validate_conflict(receipt, destination):
    if receipt != {"status": "conflict", "reason": "competing finishes"}:
        raise ValueError("expected a specific finish dispute")
    if destination.exists() or destination.is_symlink():
        raise ValueError("conflicting edit created a project")


def study(blender, d, probes=True, repairs=False):
    before = perf_counter()
    operations = {}
    projects = {}
    audit = {}
    renders = {}

    def invoke(label, cmd, *, expect_error=False):
        log = d / (label + ".txt")
        with log.open("xb") as sink:
            tick = perf_counter()
            p = subprocess.run(cmd, stdout=sink, stderr=subprocess.STDOUT, check=False)
            elapsed = perf_counter() - tick
        operations[label] = {"wall_s": elapsed, "exit": p.returncode}
        if bool(p.returncode) != expect_error:
            raise RuntimeError(f"unexpected result for {label}")
        return log

    def run(label, script, cmd, source=None, *, conflict=False):
        options = [blender, "-b", "--factory-startup", "--disable-autoexec"]
        if source:
            options.append(source)
        return invoke(
            label,
            options + ["--python-exit-code", "1", "--python", ROOT / script, "--", *cmd],
            expect_error=conflict,
        )

    def edit(source, label, args, conflict=False):
        src = projects[source]
        orig = digest(src)
        log = run(label, "assembly_reconcile.py", args, src, conflict=conflict)
        if digest(src) != orig:
            raise ValueError("editor changed its input")
        marker = "LEO_EDIT="
        rows = [
            json.loads(line.removeprefix(marker))
            for line in log.read_text().splitlines()
            if line.startswith(marker)
        ]
        if len(rows) != 1 or rows[0]["status"] != ("conflict" if conflict else "ok"):
            raise ValueError(f"missing edit receipt {label}")
        operations[label]["receipt"] = rows[0]
        if conflict:
            validate_conflict(rows[0], args[-1])
        if not conflict and args[0] != "check":
            projects[label] = args[-1]

    def verify(name, plan):
        src = projects[name]
        path = d / (name + "-audit.json")
        run("audit-" + name, "assembly_audit.py", [plan, path], src)
        result = json.loads(path.read_text())
        if (
            not result["passed"]
            or result["frames_checked"] != 96
            or result["project_sha256"] != digest(src)
            or result["plan_sha256"] != digest(plan)
        ):
            raise ValueError("stale or failed audit")
        audit[name] = result

    subjects = (
        ("vise", "clock")
        if repairs
        else ("scanner", "transfer1-proposed", "transfer2", "transfer3")
    )
    for name in subjects:
        plan = d / f"{name}.json"
        run("build-" + name, "meridian.py", [d / name, "--build", "--moving", "--assembly", plan])
        projects[name] = d / name / "shot.blend"
        verify(name, plan)
    if not repairs:
        edit("scanner", "artist", ["artist", "bridge", "ivory", d / "artist.blend"])
        edit("artist", "merged", ["merge", d / "incoming.json", d / "merged.blend"])
        edit("artist", "competing", ["merge", d / "conflict.json", d / "disputed.blend"], True)
        expected = d / "expected.json"
        edit("merged", "inspect", ["check", expected])
        verify("merged", expected)
    if probes:
        for name in audit:
            src = projects[name]
            output = d / f"{name}-probe"
            invoke(
                "probe-" + name,
                [
                    sys.executable,
                    "-m",
                    "experiments.meridian_run",
                    src,
                    output,
                    "--blender",
                    blender,
                    "--probe",
                    "--samples",
                    "32",
                    "--gpu-denoise",
                ],
            )
            renders[name] = json.loads((output / "receipt.json").read_text())
            if renders[name]["project_sha256"] != digest(src):
                raise ValueError("wrong probe source")
            frames = []
            for frame in (1, 48, 96):
                path = output / f"frame_{frame:04d}.png"
                frames.append(bytes.fromhex(digest(path)))
            if sha256(b"".join(frames)).hexdigest() != renders[name]["frames_digest"]:
                raise ValueError("probe sequence changed")
            clean = d / f"{name}.png"
            invoke(
                "publish-" + name,
                [
                    "ffmpeg",
                    "-nostdin",
                    "-n",
                    "-loglevel",
                    "error",
                    "-i",
                    output / "frame_0048.png",
                    "-vf",
                    "sidedata=mode=delete",
                    "-map_metadata",
                    "-1",
                    "-frames:v",
                    "1",
                    clean,
                ],
            )
            if any(
                key in clean.read_bytes()
                for key in (b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"/Users/")
            ):
                raise ValueError("unexpected PNG metadata")
            renders[name]["still_sha256"] = digest(clean)
    hashes = {name: digest(path) for name, path in projects.items()}
    if any(row["project_sha256"] != hashes[name] for name, row in audit.items()):
        raise ValueError("changed project")
    save(
        d / "study.json",
        {
            "operations": operations,
            "audits": audit,
            "projects": hashes,
            "renders": renders,
            "wall_s": perf_counter() - before,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dir", type=Path)
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--repairs", action="store_true")
    args = parser.parse_args()
    study(args.blender, args.dir.resolve(), repairs=args.repairs)
