"""Pair the four sampling policies with the pinned #170 reconstruction screen."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path

from . import duet
from . import recon_iv_screen as recon
from .lathe_record import matches
from .lathe_schema import require
from .strata_run import ARMS, POLICY, panel

PRIOR = Path(__file__).resolve().parents[1] / "evidence/170-reconstruction/screen.json"
PRIOR_SHA256 = "04c8b519fff2e8f5def1b56b643458f7c3235214d5d2d59c977234913d73c4ef"
CONTROLS = {"default": "high", "fast": "fast"}
# Compare code separately so only the candidate shader can vary.
SHARED = tuple(k for k in recon.PUBLIC if k not in ("code", "tag", "setup_s", "wall_s"))

public = duet._bind(recon.public, PUBLIC=(*recon.PUBLIC, "schema", "policy"))
_collect = duet._bind(recon.collect, ARMS=ARMS, panel=panel, public=public)
costs = duet._bind(recon.costs, ARMS=ARMS, panel=panel)
stills = duet._bind(recon.stills, ARMS=ARMS)
compare_batch = duet._bind(recon.compare_batch, ARMS=ARMS)
motion_summary = duet._bind(recon.motion_summary, ARMS=ARMS)
motion = duet._bind(recon.motion, ARMS=ARMS, compare_batch=compare_batch)
# In Python 3.11 these names occur only in comprehension code objects, outside
# _bind's co_names check. Set them only in the two private namespaces it created.
motion_summary.__globals__["panel"] = panel
motion.__globals__["motion_summary"] = motion_summary


def _prior():
    raw = PRIOR.read_bytes()
    require(sha256(raw).hexdigest() == PRIOR_SHA256, "Changed #170 screen")
    return json.loads(raw)


def _check_pngs(tag, receipt, reference):
    for actual, expected in zip(receipt["writes"], reference["writes"], strict=True):
        frame = expected["frame"]
        require(
            type(actual["frame"]) is int
            and actual["frame"] == frame
            and actual["sha256"] == expected["sha256"],
            f"Different #170 PNG for {tag} at frame {frame}",
        )


def check_reconstruction(runs, prior):
    """Match every input except the selected sampler, and both original output grids."""
    controls = {}
    for run in prior["runs"]:
        if run["arm"] in CONTROLS.values():
            r = run["receipt"]
            controls[run["arm"], r["scene"], r["name"], r["seed"]] = r

    require(next(iter(ARMS)) == "default", "Expected original HIGH as first arm")
    programs, tags, matched = {}, set(), set()
    for run, (arm, trial) in zip(runs, panel(), strict=True):
        r = run["receipt"]
        policy = "original" if arm in CONTROLS else arm.removesuffix("-fast")
        require(
            run["arm"] == arm and trial.policy == POLICY[arm] == policy and r["tag"] not in tags,
            "Unexpected policy, order or duplicate trial",
        )
        tags.add(r["tag"])
        baseline = CONTROLS["fast" if arm.endswith("fast") else "default"]
        ref = controls[baseline, trial.scene, trial.name, trial.seed]
        shader = r["code"]["reconstruct.metal"]
        require(
            isinstance(shader, str)
            and re.fullmatch("[0-9a-f]{64}", shader)
            and programs.setdefault(policy, shader) == shader,
            f"Mixed or invalid sampling program for {trial.tag}",
        )
        code = dict(ref["code"])
        if arm in CONTROLS:
            _check_pngs(trial.tag, r, ref)
            matched.add(ref["tag"])
        else:
            code["reconstruct.metal"] = shader
        matches(
            r,
            {
                **{k: ref[k] for k in SHARED},
                "schema": "strata/1",
                "tag": trial.tag,
                "policy": policy,
                "code": code,
            },
        )
    require(len(set(programs.values())) == 4, "Expected four distinct sampling programs")
    require(matched == {r["tag"] for r in controls.values()}, "Incomplete #170 controls")


def collect(parent, finish):
    prior = _prior()
    runs, cells = _collect(parent, finish)
    check_reconstruction(runs, prior)
    return runs, cells


def _witness(report):
    return [(c["shot"], c["frame"], c["sha256"]) for c in report["spatial"]["controls"]]


def evaluate(parent, output):
    # The upstream evaluator collects and verifies all receipts again after scoring.
    measure = duet._bind(
        recon.evaluate, ARMS=ARMS, collect=collect, costs=costs, stills=stills, motion=motion
    )
    report = measure(parent, output)
    prior = _prior()
    fixed = ("thresholds", "transitions", "speed_credit", "protocol_passed", "temporal_qualified")
    matches(report, {k: prior[k] for k in fixed})
    require(_witness(report) == _witness(prior), "Different #170 Witness controls")
    count = sum(len(r["receipt"]["writes"]) for r in report["runs"] if r["arm"] in CONTROLS)
    require(count == 108, "Incomplete #170 PNG comparison")
    return {
        **report,
        "schema": "strata-screen/1",
        "arms": dict(ARMS),
        "policies": dict(POLICY),
        "thresholds": dict(report["thresholds"]),
        "reconstruction": {
            "screen_sha256": PRIOR_SHA256,
            "arms": dict(CONTROLS),
            "matched_png": count,
        },
        "scope": "Default and vs_full refer to original HIGH. " + report["scope"],
    }


def write(parent, output, report):
    require(not report.exists() and not report.is_symlink(), "Choose a new report")
    doc = evaluate(parent, output)
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False)
    with report.open("x", encoding="utf-8") as stream:
        stream.write(text + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "output", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.parent, args.output, args.report)
