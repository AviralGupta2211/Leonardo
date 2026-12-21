"""Re-extract two independent saved projects and measure one-time preparation cost."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter

from .halo_run import digest, write
from .lathe_schema import require
from .paper_series import _timed

HERE = Path(__file__).resolve().parent


def repeat(root, blender, polish=True):
    overall = perf_counter()
    results = {}
    with TemporaryDirectory(dir=root) as scratch:

        def task(key, source, script, target, reference, files):
            command = [
                blender,
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                source,
                "--python-exit-code",
                "1",
                "-P",
                HERE / script,
                "--",
                target,
            ]
            with TemporaryFile() as log:
                timing = _timed(command, subprocess.DEVNULL, log, log)
            require(
                all(digest(reference / f) == digest(target / f) for f in files), "Rebuild drift"
            )
            results[key] = {
                **timing,
                "script": digest(HERE / script),
                "source": digest(source),
                "outputs": {k: digest(target / k) for k in files},
            }

        dest = Path(scratch)
        for name in ("original", "edit"):
            task(
                name,
                root / "design" / (name + ".blend"),
                "alloy_extract.py",
                dest / name,
                root / ("export" + name),
                ["scene.json", "tri.bin"],
            )
        if polish:
            task(
                "polish",
                root / "design" / "original.blend",
                "alloy_polish.py",
                dest / "polish",
                root / "polish",
                ["table.bin"],
            )
            # Generate from the initial extraction with identical table bytes.
            for lib, shader in (
                ("alloy_transfer", "radial.metal"),
                ("alloy_relief", "paired.metal"),
            ):
                code = (
                    "from experiments.alloy_transfer import build; from experiments.alloy_relief import paired; from pathlib import Path; import sys; data=build(Path(sys.argv[1])); sys.stdout.buffer.write("
                    + ("paired(data)" if lib == "alloy_relief" else "data")
                    + ")"
                )
                with (dest / shader).open("xb") as out, TemporaryFile() as log:
                    timings = _timed(
                        [sys.executable, "-c", code, root], subprocess.DEVNULL, out, log
                    )
                require(digest(dest / shader) == digest(root / shader), "Mismatched shader")
                results[lib] = {**timings, "shader": digest(root / shader)}
    return {"checks": results, "elapsed_s": perf_counter() - overall}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("blender")
    p.add_argument("--no-polish", action="store_true")
    a = p.parse_args()
    write(a.root / "recheck.json", repeat(a.root.resolve(), a.blender, not a.no_polish))
