"""Check option logits and suffix independence with a real, offline Kimi worker."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import motion_kimi as k
from . import motion_trial as trial


def check(folder):
    sys.addaudithook(k.local_only)
    import mlx.core as mx
    import numpy as np
    import tiktoken
    from mlx import nn
    from PIL import Image

    k.mx, k.nn, k.np, k.tiktoken, k.Image = mx, nn, np, tiktoken, Image
    mx.set_default_device(mx.gpu)
    mx.set_cache_limit(192 << 20)
    mx.set_memory_limit(12 << 30)
    job = trial.check_job(folder)
    if job["purpose"] != "development" or job["representation"] != "examples":
        raise ValueError("Only compare development inputs")
    rows = trial.make_requests(folder, job, "kimi")[:5]
    tok = k.load()
    # Use unequal suffix lengths and perturb only the third question.
    rows[1] = {**rows[1], "prompt": "Check the camera. " + rows[1]["prompt"]}
    altered = [*rows]
    altered[2] = {**rows[2], "prompt": "Would you flag a camera jump of seventy five pixels?"}
    groups = [rows, altered, *[[r] for r in rows]]
    values = []
    original = k.finite_argmax

    def capture(x):
        values.append(np.array(x.astype(mx.float32)))
        return original(x)

    k.finite_argmax = capture
    try:
        k.panel(groups, tok)
    finally:
        k.finite_argmax = original
    a, b, c = np.stack(values).reshape(3, 5, 2)
    peers = [0, 1, 3, 4]

    def diff(x, y):
        return {
            "max_absolute_logit_delta": float(np.abs(x - y).max()),
            "label_changes": int(np.sum(x.argmax(axis=1) != y.argmax(axis=1))),
        }

    return {
        "versus_single": diff(a, c),
        "unchanged_siblings": diff(a[peers], b[peers]),
        "changed_question": diff(a[2:3], b[2:3]),
        "peak_GiB": mx.get_peak_memory() / (1 << 30),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("development", type=Path)
    cli.add_argument("root", type=Path)
    args = cli.parse_args()
    folder = args.development.resolve()
    root = args.root.resolve()
    with trial.lease(root):
        trial.verify_kimi(root)
        os.chdir(root)
        print(json.dumps(check(folder)))


if __name__ == "__main__":
    main()
