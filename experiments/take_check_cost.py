"""Time serial and concurrent verification. Reject any non-timing difference."""

import argparse
import json
import statistics
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path


def fingerprint(payload):
    clean = {}
    for key, item in payload.items():
        if key == "verification_s":
            continue
        if isinstance(item, dict):
            item = {k: v for k, v in item.items() if k != "timings"}
        clean[key] = item
    return sha256(json.dumps(clean, allow_nan=False, sort_keys=True).encode()).hexdigest()


def measure(root, original):
    expected = fingerprint(json.loads(original.read_text()))
    rows = []
    for parallel in (False, True, True, False):
        cmd = [sys.executable, "-m", "experiments.take_pair"]
        cmd.extend(f"{root}-{name}" for name in ("direct", "bilinear", "aperture"))
        cmd.append("--aperture")
        if parallel:
            cmd.append("--concurrent")
        start = time.perf_counter()
        raw = subprocess.check_output(cmd)
        wall = time.perf_counter() - start
        result = json.loads(raw)
        digest = fingerprint(result)
        if digest != expected:
            raise ValueError("Verification changed a non-timing result")
        rows.append(
            {
                "concurrent": parallel,
                "outer_s": wall,
                "inner_s": result["verification_s"],
                "sha256": digest,
            }
        )
    serial, concurrent = [
        statistics.mean(r["outer_s"] for r in rows if r["concurrent"] is mode)
        for mode in (False, True)
    ]
    return {
        "group": root.name,
        "original_sha256": sha256(original.read_bytes()).hexdigest(),
        "repeat": rows,
        "mean_serial_s": serial,
        "mean_concurrent_s": concurrent,
        "ratio": serial / concurrent,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("original", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.root, args.original), indent=2, allow_nan=False))
