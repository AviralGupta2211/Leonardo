"""Pair #184's grouping changes with the two immutable controls from #177."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from . import duet
from . import recon_iv_screen as base
from . import strata_screen as previous
from .lathe_record import matches
from .lathe_schema import require
from .phase_sampler_run import ARMS, POLICY, panel

PRIOR = previous.PRIOR.parents[1] / "177-strata" / "screen.json"
PIN = "0072548a293c0e8f9be0a4fdcb544a294aa0dd41a2f2f70ec297c43d66802acf"
HOLD = ("default", "fast", "joint", "joint-fast")
_collect = duet._bind(base.collect, ARMS=ARMS, panel=panel, public=previous.public)
costs = duet._bind(base.costs, ARMS=ARMS, panel=panel)
stills = duet._bind(base.stills, ARMS=ARMS)
compare_batch = duet._bind(base.compare_batch, ARMS=ARMS)
motion_summary = duet._bind(base.motion_summary, ARMS=ARMS)
motion = duet._bind(base.motion, ARMS=ARMS, compare_batch=compare_batch)
# The nested comprehensions in Python 3.11 have their own co_names. The private copies
# inherit the globals of the base functions, so bind the two nested calls explicitly.
motion_summary.__globals__["panel"] = panel
motion.__globals__["motion_summary"] = motion_summary


def prior():
    data = PRIOR.read_bytes()
    require(sha256(data).hexdigest() == PIN, "Changed #177 report")
    return json.loads(data)


def verify(runs, control):
    refs = {}
    for run in control["runs"]:
        r = run["receipt"]
        if run["arm"] in HOLD:
            refs[run["arm"], r["scene"], r["name"], r["seed"]] = r
    checked = set()
    programs = {}
    seen = set()
    expected_arms = {"default", "fast"}
    for policy in ("joint", "pixel", "separated", "quarter"):
        expected_arms.update((policy, policy + "-fast"))
    require(set(ARMS) == set(POLICY) == expected_arms, "Changed phase labels")
    for (arm, trial), item in zip(panel(), runs, strict=True):
        r = item["receipt"]
        require(item["arm"] == arm, "Wrong phase label")
        options = (trial.scene, trial.name, trial.seed)
        # Infer semantics without the runner maps, even if its receipts agree with a swap.
        expected = "original" if arm in ("default", "fast") else arm.removesuffix("-fast")
        quality = 4 if arm.endswith("fast") else 6
        require(
            (arm, *options) not in seen
            and arm in expected_arms
            and trial.policy == POLICY[arm] == expected
            and trial.quality == quality
            and ARMS[arm] == (quality, 0),
            "Mismatched phase condition",
        )
        seen.add((arm, *options))
        anchor = arm if arm in HOLD else ("fast" if quality == 4 else "default")
        ref = refs[anchor, *options]
        shader = r["code"]["reconstruct.metal"]
        require(
            isinstance(shader, str)
            and len(shader) == 64
            and all(c in "0123456789abcdef" for c in shader)
            and programs.setdefault(trial.policy, shader) == shader,
            "Mixed or malformed phase source",
        )
        code = dict(ref["code"])
        for w, target in zip(r["writes"], ref["writes"], strict=True):
            require(
                w["worker"]["device"] == target["worker"]["device"]
                and w["worker"]["quality"] == quality
                and w["worker"]["variant"] == 0,
                "Mismatched worker or device",
            )
            require(
                type(w["frame"]) is int
                and w["frame"] == target["frame"]
                and (arm not in HOLD or w["sha256"] == target["sha256"]),
                f"Different #177 PNG or frame for {trial.tag} at frame {target['frame']}",
            )
        if arm in HOLD:
            checked.add(ref["tag"])
        else:
            code["reconstruct.metal"] = shader
        matches(
            r,
            {
                **{k: ref[k] for k in previous.SHARED},
                "schema": "phase-sampler/1",
                "tag": trial.tag,
                "policy": trial.policy,
                "code": code,
            },
        )
    require(
        len(seen) == 60 and len(checked) == len(refs) == 24 and len(set(programs.values())) == 5,
        "Missing control or aliased sampling program",
    )


def collect(parent, finish):
    runs, cells = _collect(parent, finish)
    verify(runs, prior())
    return runs, cells


def evaluate(parent, output):
    screen = duet._bind(
        base.evaluate, ARMS=ARMS, collect=collect, costs=costs, stills=stills, motion=motion
    )
    report = screen(parent, output)
    old = prior()
    matches(
        report,
        {
            k: old[k]
            for k in (
                "thresholds",
                "transitions",
                "speed_credit",
                "protocol_passed",
                "temporal_qualified",
            )
        },
    )
    require(previous._witness(report) == previous._witness(old), "Changed references")
    for arm in HOLD:
        for column in ("recurrent", "recurrent_intersection", "worst_recurrent"):
            require(
                report["spatial"]["summary"][arm][column] == old["spatial"]["summary"][arm][column],
                "Control analysis drift",
            )
    return {
        **report,
        "schema": "phase-sampler-screen/1",
        "policies": dict(POLICY),
        "scope": "Original HIGH is the common control. " + report["scope"],
        "retained": {"screen_sha256": PIN, "matched_arms": list(HOLD), "matched_png": 216},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("parent", "output", "report"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    require(not args.report.exists() and not args.report.is_symlink(), "Choose a fresh report")
    doc = evaluate(args.parent, args.output)
    with args.report.open("x") as f:
        json.dump(doc, f, sort_keys=True, separators=(",", ":"), allow_nan=False)
        f.write("\n")
