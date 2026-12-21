"""Time building a fresh revised project and independently reopening it."""

import argparse
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from .halo_run import digest, write
from .lathe_record import SUBJECTS, read
from .lathe_schema import require
from .paper_series import _timed

HERE = Path(__file__).resolve().parent


def memory():
    if sys.platform != "darwin":
        return None
    return subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True).strip()


def run(root, name, blender):
    root = root.resolve()
    root.mkdir(exist_ok=True, parents=True)
    code = HERE / "lathe_blend.py"
    scene = root / (name + ".json")
    dest = root / (name + ".blend")
    checked = root / (name + "-audit.json")
    common = [blender, "-b", "--factory-startup", "--disable-autoexec"]
    flags = ["--python-exit-code", "1", "-P", code, "--"]
    commands = {
        "construction": [sys.executable, "-m", "experiments.finish_design", name, scene],
        "export": [*common, *flags, "build", scene, dest],
        "reopen": [*common, dest, *flags, "check", scene, checked],
    }
    data = {
        "machine": platform.machine(),
        "python": platform.python_version(),
        "swap_before": memory(),
    }
    start = perf_counter()
    for stage, cmd in commands.items():
        with tempfile.TemporaryFile() as log:
            data[stage] = _timed(cmd, subprocess.DEVNULL, log, log)
    audit = read(checked)
    require(
        audit["passed"]
        and audit["frames_checked"] == 96
        and audit["blend_sha256"] == digest(dest)
        and audit["source_sha256"] == digest(scene),
        "Failed project check",
    )
    data.update(wall_s=perf_counter() - start, audit_sha256=digest(checked), swap_after=memory())
    write(root / (name + "-project.json"), data)
    print(name, data["wall_s"], audit["objects"], audit["faces"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("name", choices=SUBJECTS)
    p.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    a = p.parse_args()
    run(a.root, a.name, a.blender)
