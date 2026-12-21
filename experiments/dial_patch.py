"""Recompute low-agreement frames and their immediate neighbors on copies.

The third seed is deliberately absent from this controller. Run dial_score
separately after both independent repairs finish.
"""

import argparse
import itertools
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter

COUNT = 96
SAMPLES = 192
FACTOR = 4
SEEDS = (37, 193)


def choose(rows):
    from experiments.take_metrics import _LIMITS

    if [r["frame"] for r in rows] != list(range(1, COUNT + 1)):
        raise ValueError("missing or duplicated baseline frame")
    bad = []
    for row in rows:
        value = row["min_block_ssim"]
        if type(value) not in (int, float) or not -1 <= value <= 1:
            raise ValueError("invalid local SSIM")
        if value < _LIMITS["min_ssim"]:
            bad.append(row["frame"])
    return bad, sorted({i for j in bad for i in (j - 1, j, j + 1) if 1 <= i <= COUNT})


def verify(folder, project_hash, seed):
    from experiments.meridian_run import frame_digest, summarize

    meta = json.loads((folder / "render.json").read_text())
    record = json.loads((folder / "receipt.json").read_text())
    expected = {
        "samples": SAMPLES,
        "moving": True,
        "probe": False,
        "height": 360,
        "seed": seed,
        "gpu_denoise_requested": True,
    }
    if not all(record.get(k) == v and meta.get(k) == v for k, v in expected.items()):
        raise ValueError("incompatible baseline")
    if record["project_sha256"] != project_hash or record["frames_digest"] != frame_digest(
        folder, meta["times"]
    ):
        raise ValueError("changed original project or frames")
    if summarize(meta, record["process_wall_s"])["frame_count"] != COUNT:
        raise ValueError("wrong timeline")
    return record


def rerender(binary, project, folder, seed, frames):
    from experiments.meridian_convergence import digest, frame_name, write_json

    folder.mkdir()
    cmd = [
        binary,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        str(project),
        "--python-exit-code",
        "1",
        "--python",
        str(Path(__file__).resolve()),
        "--",
        str(folder),
        str(seed),
        *map(str, frames),
    ]
    with (folder / "blender.log").open("xb") as log:
        start = perf_counter()
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
        wall = perf_counter() - start
    meta = json.loads((folder / "render.json").read_text())
    expected = {
        "samples": SAMPLES * FACTOR,
        "seed": seed,
        "project_sha256": digest(project),
        "backend": "METAL",
        "engine": "CYCLES",
        "compute": "GPU",
        "moving": True,
        "adaptive": False,
        "animated_seed": False,
        "size": [640, 360],
        "percentage": 100,
        "denoiser": "OPENIMAGEDENOISE",
        "gpu_denoise_requested": True,
    }
    if any(meta.get(k) != v for k, v in expected.items()):
        raise ValueError("rerender changed settings")
    if [f for f, _ in meta["times"]] != frames:
        raise ValueError("missing or wrong render writes")
    times = [0] + [t for _, t in meta["times"]] + [wall]
    if not all(a < b for a, b in itertools.pairwise(times)):
        raise ValueError("bad render timing")
    meta.update(
        process_wall_s=wall,
        frame_count=len(frames),
        frame_sha256={frame_name(f): digest(folder / frame_name(f)) for f in frames},
    )
    write_json(folder / "receipt.json", meta)
    return wall


def repair(root, project, binary):
    from experiments.meridian_convergence import digest, write_json
    from experiments.take_metrics import compare

    start = perf_counter()
    project_hash = digest(project)
    originals = [root / f"s{s}" for s in SEEDS]
    receipts = [verify(p, project_hash, s) for p, s in zip(originals, SEEDS, strict=True)]
    comparison = compare(*originals)
    bad, selected = choose(comparison["frame_metrics"])
    patch = root / "patch"
    patch.mkdir()
    selection = {
        "project_sha256": project_hash,
        "seed_order": list(SEEDS),
        "bad": bad,
        "frames": selected,
        "base_samples": SAMPLES,
        "repair_samples": SAMPLES * FACTOR,
        "baseline_wall_s": sum(r["process_wall_s"] for r in receipts),
        "selection_wall_s": perf_counter() - start,
    }
    write_json(patch / "selection.json", selection)
    cost = []
    if selected:
        for seed in SEEDS:
            cost.append(rerender(binary, project, patch / f"s{seed}", seed, selected))
    if digest(project) != project_hash or any(
        verify(p, project_hash, s) != r for p, s, r in zip(originals, SEEDS, receipts, strict=True)
    ):
        raise ValueError("changed input")
    elapsed = perf_counter() - start
    return write_json(
        patch / "controller.json",
        {
            **selection,
            "repair_process_s": cost,
            "controller_wall_s": elapsed,
            "render_and_controller_s": selection["baseline_wall_s"] + elapsed,
        },
    )


if __name__ == "__main__":
    if "--" in sys.argv and "--python" in sys.argv:
        # New isolated Blender process. Reuse the exact convergence render settings.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import meridian_convergence as worker

        dest, seed, *frames = sys.argv[sys.argv.index("--") + 1 :]
        worker.FRAMES = tuple(map(int, frames))
        worker.worker(Path(dest), SAMPLES * FACTOR, int(seed))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("root", type=Path)
        parser.add_argument("project", type=Path)
        parser.add_argument("--blender", default="blender")
        args = parser.parse_args()
        print(repair(args.root.resolve(), args.project.resolve(), args.blender))
