"""Hold the critic's verdicts against the key.

python -m experiments.glass_continuity.score TRIAL_DIR VERDICTS.json > score.json
A planted fault counts as found only with the right name and the right time: both ends within two
frames, or one end for a verdict that names a single cut. A late sound needs its offset within
1.5 frames. Anything else the critic says about a film is a false alarm.
"""

import argparse
import json
from pathlib import Path

FAMILIES = ("reflection", "contact", "ghost", "pop", "slip", "attack")


def wilson(k, n, z=1.96):
    """95 % interval of a share, usable for five films."""
    if not n:
        return [0.0, 1.0]
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z / d * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5
    return [round(max(0.0, mid - half), 3), round(min(1.0, mid + half), 3)]


def timed(case, fault):
    if case["family"] == "attack":
        late = next(iter(case["shift"].values()))
        return fault["family"] == "attack" and abs(fault["offset_frames"] - late) <= 1.5
    if fault["family"] == "attack":
        return False
    (a, b), (x, y) = case["span"], fault["frames"]
    if fault.get("open"):
        # Between frames x and y something changed, and the critic saw no second end.
        return min(abs(y - a), abs(x - b)) <= 2
    return abs(x - a) <= 2 and abs(y - b) <= 2


def score(key, verdicts):
    rows = []
    for name, case in key.items():
        said = verdicts[f"{name}.mp4"]["faults"]
        hits = [f for f in said if case["family"] and timed(case, f)]
        right = [f for f in hits if f["family"] == case["family"]]
        rows.append({"film": name, "planted": case["family"], "note": case.get("note"),
                     "span": case["span"], "shift": case.get("shift"), "found": bool(right),
                     "called": (right or hits or [{"family": None}])[0]["family"],
                     "score": (right or hits or [{"score": 0}])[0]["score"],
                     "false_alarms": [{k: f.get(k) for k in ("family", "frames", "score")}
                                      for f in said if f not in hits]})
    families = {}
    for family in FAMILIES:
        mine = [r for r in rows if r["planted"] == family]
        k = sum(r["found"] for r in mine)
        called = {}
        for r in mine:
            called[str(r["called"])] = called.get(str(r["called"]), 0) + 1
        families[family] = {"found": k, "of": len(mine), "wilson95": wilson(k, len(mine)),
                            "called": called, "weakest": min((r["score"] for r in mine), default=0)}
    clean = [r for r in rows if r["planted"] is None]
    bad = sum(bool(r["false_alarms"]) for r in clean)
    k = sum(f["found"] for f in families.values())
    n = sum(f["of"] for f in families.values())
    return {"families": families, "all": {"found": k, "of": n, "wilson95": wilson(k, n)},
            "clean": {"films_with_alarm": bad, "of": len(clean),
                      "wilson95": wilson(bad, len(clean))},
            "extra_alarms_on_faulty": sum(len(r["false_alarms"]) for r in rows if r["planted"]),
            "misses": [r for r in rows if r["planted"] and not r["found"]],
            "alarms": [r for r in rows if r["false_alarms"]], "films": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial", type=Path)
    p.add_argument("verdicts", type=Path, nargs="+")
    a = p.parse_args()
    said = {}
    for part in a.verdicts:
        said |= json.loads(part.read_text())
    print(json.dumps(score(json.loads((a.trial / "key.json").read_text()), said), indent=1))
