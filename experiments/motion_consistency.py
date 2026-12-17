"""Compare five Kimi decisions with and without shared visual input on development data."""

import argparse
import json
import shutil
import tempfile
import time
from pathlib import Path

from . import motion_trial as trial


def compare(dest, root):
    job = trial.check_job(dest)
    if job["purpose"] != "development" or job["representation"] not in (
        "keys",
        "pairs",
        "examples",
    ):
        raise ValueError("Expected a development job with five decisions per image")
    requests = trial.make_requests(dest, job, "kimi")
    # Choose two examples by ID only. Do not read labels or handpick predictions.
    first = requests[:10]
    with trial.lease(root), tempfile.TemporaryDirectory() as scratch:
        copies = []
        for i, r in enumerate(first):
            clone = Path(scratch) / f"copy{i}.png"
            shutil.copyfile(r["image"], clone)
            copies.append({**r, "image": str(clone), "id": "replica_" + r["id"]})
        start = time.monotonic()
        trial.verify_kimi(root)
        responses = trial.kimi_batch(root.resolve(), first + copies, start + trial.TIME_LIMIT)
        engine, worker = trial.backend("kimi", "Metal", responses)
        if [r["id"] for r in responses] != [r["id"] for r in first + copies]:
            raise ValueError("Misaligned decisions")
        matches = sum(
            a["response"] == b["response"]
            for a, b in zip(responses[:10], responses[10:], strict=True)
        )
        return {
            "backend": engine,
            "wall_s": time.monotonic() - start,
            "worker_s": worker,
            "peak_GiB": responses[-1]["usage"]["mlx_peak_GiB"],
            "matched": matches,
            "total": len(first),
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("job", type=Path)
    cli.add_argument("root", type=Path)
    args = cli.parse_args()
    report = compare(args.job, args.root)
    print(json.dumps(report))
    return 0 if report["matched"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
