"""The ordinary check, for comparison: frames that differ from the last one more than usual.

python -m experiments.glass_continuity.plain set TRIAL_DIR LIMIT.json
python -m experiments.glass_continuity.plain test TRIAL_DIR LIMIT.json
Two limits: the lowest that keeps every clean film of the first setup quiet, and the lowest that
keeps the untouched film quiet. It names no fault, so it scores when it points at either end.
"""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

from experiments.glass_continuity.critic import read


def spikes(film):
    """The worst block of each frame's difference, against the same block just before and after."""
    x = read(film)[0]
    d = np.stack([cv2.resize(cv2.absdiff(a, b).max(2), (40, 23), interpolation=cv2.INTER_AREA)
                  for a, b in pairwise(x)]).astype(np.float32)
    out = np.zeros(len(x) + 1)
    for t in range(1, len(d) - 1):
        out[t + 2] = (d[t] - np.maximum(d[t - 1], d[t + 1])).max()
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("what", choices=["set", "test"])
    p.add_argument("trial", type=Path)
    p.add_argument("limit", type=Path)
    a = p.parse_args()
    key = json.loads((a.trial / "key.json").read_text())
    seen = {k: spikes(a.trial / "films" / f"{k}.mp4") for k in key}
    if a.what == "set":
        calm = {k: seen[k].max() for k in key if key[k]["family"] is None}
        nothing = next(k for k in key if key[k].get("note") == "nothing")
        a.limit.write_text(json.dumps({"quiet on every clean film": float(max(calm.values())),
                                       "quiet on the untouched film": float(calm[nothing])}))
    result = {}
    for name, limit in json.loads(a.limit.read_text()).items():
        count = {}
        for k, case in key.items():
            frames = np.flatnonzero(seen[k] > limit)
            hit = bool(len(frames))
            if hit and case["span"] and case["family"]:
                ends = np.array([case["span"][0], case["span"][1] + 1])
                hit = bool(np.abs(frames[:, None] - ends).min() <= 2)
            got = count.setdefault(case["family"] or "clean", [0, 0])
            got[0] += int(hit)
            got[1] += 1
        result[name] = {"limit": limit, "flagged_of": count}
    print(json.dumps(result, indent=1))
