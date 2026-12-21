"""Build one Forge shot with a separate, read-only Blender reopen.

The second process signals after closing the audit files. While the host inspects
the measured gears, Blender can extract into a private directory. Only a verified
export is published. Timings partition the critical path: audit_s ends at the
signal and extract_s counts only the remaining wait and export validation. The
reopen log also records the full, overlapping extraction duration. wall_s includes
both launches and final artifact readback, before writing the receipt.
"""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import forge_design as forge
from .lathe_schema import require
from .rapidbuild_reopen import AUDITED


def _verify(source, report, payload, plan, project, timing):
    name = source.stem
    measured = report.with_suffix(".measured.json")
    audit, audit_hash = forge.read_hashed(report)
    observed, measured_hash = forge.read_hashed(measured)
    require(source.read_bytes() == payload, f"Changed {name} plan")
    require(
        audit["passed"] is True
        and audit["failures"] == []
        and audit["blender"][:2] == [4, 5]
        and audit["frames_checked"] == forge.LAST
        and audit["plan_sha256"] == hashlib.sha256(payload).hexdigest()
        and audit["blend_sha256"] == project
        and audit["measured_sha256"] == measured_hash,
        f"Inconsistent {name} audit",
    )
    require(observed["goal"] == plan["goal"], "Wrong measured goal")
    start = perf_counter()
    geometry = forge.inspect(observed)
    timing["inspect_s"] = perf_counter() - start
    require(geometry["passed"] is True, f"{name} inspection failed: {geometry.get('failures')}")
    start = perf_counter()
    clearance = forge.certify(observed)
    timing["certify_s"] = perf_counter() - start
    require(clearance["passed"] is True, f"{name} clearance failed")
    return {
        "shot": name,
        "blender": audit["blender"],
        "frames_checked": audit["frames_checked"],
        "geometry": geometry,
        "clearance": clearance,
        "sha256": {
            f"design/{source.name}": audit["plan_sha256"],
            f"design/{name}.blend": project,
            f"design/{report.name}": audit_hash,
            f"design/{measured.name}": measured_hash,
        },
    }


def _reopen(cmd, path, verify, timing):
    start = perf_counter()
    with (
        path.open("xb") as log,
        subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as worker,
    ):
        result = None
        for line in worker.stdout:
            log.write(line)
            if line.rstrip() == AUDITED:
                timing["audit_s"] = perf_counter() - start
                try:
                    result = verify()
                    ready = perf_counter()
                finally:
                    # Drain even on rejection so Blender can finish and exit before cleanup.
                    shutil.copyfileobj(worker.stdout, log)
                break
        if status := worker.wait():
            raise subprocess.CalledProcessError(status, cmd)
        require(result is not None, f"Missing audit completion in {path}")
        return result, ready


def build(root, name, payload, preset, blender, export=True):
    """Use a fresh root. With export=False, triangles is None and extract_s is zero."""
    start = perf_counter()
    require(name in forge.SHOTS and preset in forge.PRESETS, "Unknown shot or preset")
    require(isinstance(payload, bytes) and type(export) is bool, "Expected plan bytes and bool")
    plan = forge.read_plan(payload)
    require(plan["goal"]["direction"] == forge.SHOTS[name], f"Wrong {name} plan")
    root = Path(root).resolve(strict=True)
    design = root / "design"
    dest = root / f"export{name}"
    require(not os.path.lexists(dest) and not os.path.lexists(design), "Expected fresh shot")
    design.mkdir()
    source = design / f"{name}.json"
    blend = design / f"{name}.blend"
    report = design / f"{name}-report.json"
    with source.open("xb") as stream:
        stream.write(payload)

    flags = [blender, "-b", "--factory-startup", "--disable-autoexec"]
    script = ["--python-exit-code", "1", "-P"]
    stage = [*flags, *script, forge.HERE / "forge_stage.py", "--", source, blend, preset]
    before = perf_counter()
    with (design / f"{name}-forge_stage.py.log").open("xb") as log:
        subprocess.run(stage, stdout=log, stderr=subprocess.STDOUT, check=True)
    timing = {"stage_s": perf_counter() - before}
    project = forge.digest(blend)

    def verify():
        return _verify(source, report, payload, plan, project, timing)

    worker = forge.HERE / "rapidbuild_reopen.py"
    cmd = [*flags, blend, *script, worker, "--", source, report, preset]
    with TemporaryDirectory(prefix=".rapidbuild-", dir=design) as tmp:
        pending = Path(tmp) / dest.name
        if export:
            cmd.append(pending)
        result, ready = _reopen(cmd, design / f"{name}-{worker.name}.log", verify, timing)
        hashes = result["sha256"]
        count = None
        if export:
            scene, scene_hash = forge.read_hashed(pending / "scene.json")
            count = forge.validate_export(scene, pending / "tri.bin", project, plan, preset)
            hashes[f"{dest.name}/scene.json"] = scene_hash
            hashes[f"{dest.name}/tri.bin"] = scene["triangles"]
        timing["extract_s"] = perf_counter() - ready if export else 0.0
        for file, expected in hashes.items():
            path = root / file if file.startswith("design/") else Path(tmp) / file
            require(forge.digest(path) == expected, f"Changed {file}")
        require(not os.path.lexists(dest), "Expected fresh export")
        if export:
            pending.rename(dest)

    timing["wall_s"] = perf_counter() - start
    result.update(preset=preset, triangles=count, timing=timing)
    receipt = design / f"{name}-receipt.json"
    forge.write(receipt, result)
    if export:
        forge.check_receipt(receipt, result)
    else:
        require(forge.read_hashed(receipt)[0] == result, "Receipt mismatch")
    return result
