"""One photographed fastener and its evidence. No smoothing across contact.

Direction comes from a single reference and templates in track. The gold
silhouette estimates never enter pose, width, roll, or shading. The spring
observer supplies timing at a different position. Most of the target is too
small and oblique for a calibrated 3D camera, so keep units and gaps visible.
"""

import argparse
import tempfile
from pathlib import Path
from time import monotonic

import numpy as np

from experiments.iris.delivery import _publish

from . import observe, plate, track
from .plate import digest, fresh, need, read, write

LENGTH = 142
INSERT = 74


def inputs():
    here = Path(__file__).resolve().parent
    return {s: digest(here / (s + ".py")) for s in ("plate", "track", "observe", "fitting")}


def _stats(v):
    need(len(v) > 0, "no support")
    a = np.asarray(v, float)
    need(a.ndim == 1 and np.all(np.isfinite(a)), "nonfinite sample")
    return {
        "n": len(v),
        "p50": float(np.median(a)),
        "p95": float(np.quantile(a, 0.95)),
        "worst": float(np.max(a)),
        "rms": float(np.sqrt(np.mean(a * a))),
    }


def score(rows, observations):
    groups = {"fixed": [], "plane": [], "parallax": [], "width": [], "drift": []}
    counts = {"lost": [], "offscreen_or_missed": [], "low_support": [], "no_lip": []}
    last = None
    distances = []
    for i, (track_row, seen) in enumerate(zip(rows, observations, strict=True)):
        need(i == track_row["i"] == seen["i"], "inconsistent frame indices")
        if not track_row["valid"]:
            counts["lost"].append(i)
        if not seen["valid"]:
            counts["offscreen_or_missed"].append(i)
        if track_row["confidence"] < 0.7:
            counts["low_support"].append(i)
        if not track_row["parallax"]:
            counts["no_lip"].append(i)
        # Exclude the setup frame itself. A gap is neither an observed
        # success nor a zero error.
        if i == track.REFERENCE_FRAME or not track_row["valid"] or not seen["valid"]:
            last = None
            continue
        point = complex(seen["x"], seen["y"])
        e = complex(track_row["x"], track_row["y"]) - point
        groups["fixed"].append(
            abs(complex(rows[track.REFERENCE_FRAME]["x"], rows[track.REFERENCE_FRAME]["y"]) - point)
        )
        groups["plane"].append(abs(complex(track_row["plane_x"], track_row["plane_y"]) - point))
        groups["parallax"].append(abs(e))
        groups["width"].append(abs(track_row["width"] - seen["width"]))
        distances.append((abs(e), i))
        if last is not None:
            groups["drift"].append(abs(e - last))
        last = e
    return {
        "px": {k: _stats(v) for k, v in groups.items()},
        "coverage": counts,
        "largest": sorted(distances, reverse=True)[:12],
    }


def cues(timeline, events):
    """First displayed exposure in the new state. No sound precedes it."""
    need(
        len(timeline) == LENGTH
        and all(entry["frame"] == j + 1 for j, entry in enumerate(timeline)),
        "film length",
    )
    pairs = events["cycles"]
    need(
        len(pairs) == 3 and events["press"] == pairs[0]["press"], "review failed press observation"
    )
    before = -1
    result = []
    for pair in pairs:
        for action in ("press", "release"):
            source = pair[action]
            need(type(source) is int and before < source <= timeline[-1]["source"], "invalid cue")
            entry = next(r for r in timeline if r["source"] >= source)
            need(not result or entry["frame"] > result[-1][0], "dropped stroke")
            result.append((entry["frame"], action))
            before = source
    return result


def schedule(simple):
    """Hold the first impact for the cutaway. Restore native motion on return."""
    cut = simple[0][0]
    need(1 < cut < LENGTH and simple[0][1] == "press", "no cutaway lead")
    shots = [("Live", f) for f in range(1, LENGTH + 1)]
    shots[cut - 1 : cut - 1] = [("Insert", f) for f in range(1, INSERT + 1)]
    return shots, [(cut + 35, "press")] + [(f + INSERT, act) for f, act in simple[1:]], cut


def poses(rows, clock, moments):
    # Author a press in the observed exposure. Do not add contact in a
    # photograph that predates the physical event.
    active = False
    keys = dict(moments)
    result = []
    for entry in clock:
        j = entry["frame"]
        if j in keys:
            active = keys[j] == "press"
        p = rows[entry["source"]]
        need(
            p["valid"] is True and p["parallax"] is True and p["confidence"] >= 0.25,
            "unsupported pose, review",
        )
        need(
            1300 < p["x"] < 1520
            and 560 < p["y"] < 680
            and 130 < p["width"] < 170
            and 0.03 <= p["ratio"] <= 0.35
            and abs(p["roll_deg"]) < 8,
            "placement bounds",
        )
        result.append(
            {
                **entry,
                **{
                    key: p[key]
                    for key in ("x", "y", "ratio", "width", "roll_deg", "confidence", "metal_luma")
                },
                "active": active,
            }
        )
    return result


def verify(root, pin):
    plate.physical(root, folder=True)
    manifest = root / "solve.json"
    need(digest(manifest) == pin, "solve identity")
    info = read(manifest)
    need(info["source"] == plate.SOURCE and inputs() == info["code"], "solve version")
    required = {"license.json", "tracks.json", "observations.json", "held.json"}
    need(
        set(info["files"]) == required
        and {p.name for p in root.iterdir()} == required | {"solve.json"},
        "incomplete analysis",
    )
    for name, h in info["files"].items():
        need(
            digest(root / name) == h,
            "analysis changed",
        )
    tracks = read(root / "tracks.json")["rows"]
    observations = read(root / "observations.json")
    rights = read(root / "license.json")
    need(
        all(
            rights.get(k) == v
            for k, v in {
                "original": plate.SOURCE,
                "author": "LGR",
                "license": plate.LICENSE,
                "title": plate.TITLE,
                "source": plate.URL,
            }.items()
        )
        and all(
            type(rights.get(k)) is str and rights[k].strip() for k in ("modifications", "notice")
        ),
        "incomplete license",
    )
    need(len(tracks) == len(observations["rows"]) == plate.COUNT, "analysis count")
    timeline = plate.conform(info["timestamps_ms"])
    marks = cues(timeline, observations["events"])
    need(
        poses(tracks, timeline, marks) == info["poses"]
        and [list(v) for v in marks] == info["cues"],
        "solve drift",
    )
    need(
        plate.canonical(score(tracks, observations["rows"])) == (root / "held.json").read_bytes(),
        "wrong held record",
    )
    need(digest(manifest) == pin, "changed survey")
    return info


def make(src, root):
    fresh(root)
    code = inputs()
    start = monotonic()
    rights = plate.rights(src)
    times = plate.probe(src)
    timeline = plate.conform(times)

    def frames():
        return plate.frames(src)

    t0 = monotonic()
    rows = track.solve(frames)
    t1 = monotonic()
    seen = observe.study(frames)
    t2 = monotonic()
    note = score(rows, seen["rows"])
    marks = cues(timeline, seen["events"])
    motion = poses(rows, timeline, marks)
    serials = {
        "license.json": rights,
        "tracks.json": {"rows": rows},
        "observations.json": seen,
        "held.json": note,
    }
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".survey-") as temp:
        stage = Path(temp) / "Study"
        stage.mkdir(mode=0o700)
        for name, obj in serials.items():
            write(stage / name, obj)
        record = {
            "source": plate.SOURCE,
            "code": code,
            "timestamps_ms": times,
            "poses": motion,
            "cues": marks,
            "files": {n: digest(stage / n) for n in serials},
            "seconds": {
                "source": t0 - start,
                "bracket": t1 - t0,
                "independent": t2 - t1,
                "total": monotonic() - start,
            },
        }
        write(stage / "solve.json", record)
        pin = digest(stage / "solve.json")
        verify(stage, pin)
        _publish(stage, root)
    print("SURVEY", pin)
    print("CUES", marks)
    print("PX", note["px"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("study", type=Path)
    args = p.parse_args()
    make(args.source.absolute(), args.study.absolute())
