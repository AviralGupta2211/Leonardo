"""Static beam alignment diagnostic. Use a fresh output folder, offline.

.venv/bin/python -m experiments.assembly_advice OUT
.venv/bin/python -m experiments.assembly_advice OUT --models /path/to/Leonardo-II

Only --models runs inference. The combined arm keeps the beam on disagreement.
"""

import argparse
import json
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw

from . import motion_deepseek as deep
from . import motion_trial as trial

ACTIONS = {"A": 0, "B": -56, "C": 56}
QUESTION = (
    "Center the blue beam on the two fixed orange posts with equal overhang. "
    "A = keep it in place, B = move the beam left 56 pixels, C = move it right 56 pixels. "
    "Return one letter."
)
LIMIT_S = 300


def panel(dest):
    """Cross both beam positions with both support positions in each of two spans."""
    truth, observations = {}, {}
    requests = {"deepseek": [], "kimi": []}
    for half_span in (56, 80):
        # Support midpoint, injected beam displacement. Undo the displacement to repair.
        for mid, shift in ((140, 0), (196, -56), (140, 56), (196, 0)):
            key = f"p{len(truth)}"
            left, right = mid - half_span, mid + half_span
            beam = mid + shift
            image = Image.new("RGB", (336, 224), "white")
            draw = ImageDraw.Draw(image)
            for x in (left, right):
                draw.rectangle((x - 12, 84, x + 12, 195), fill="#ed871a")
            radius = half_span + 20
            draw.rectangle((beam - radius, 42, beam + radius, 83), fill="#1759c4")
            path = dest / f"{key}.png"
            image.save(path)
            truth[key] = -shift
            observations[key] = (left, right, beam)
            coords = f"Center x in pixels increasing right. Posts {left} and {right}. Beam {beam}."
            row = {"id": key, "options": list(ACTIONS)}
            requests["deepseek"].append({**row, "prompt": f"{coords} {QUESTION}"})
            requests["kimi"].append({**row, "prompt": QUESTION, "image": str(path.resolve())})
    return truth, observations, requests


def score(truth, moves):
    if moves.keys() != truth.keys() or any(dx not in ACTIONS.values() for dx in moves.values()):
        raise ValueError("Expected one legal move per diagram")
    return {
        "total": len(truth),
        "exact": sum(moves[k] == dx for k, dx in truth.items()),
        "exact_repairs": sum(dx != 0 and moves[k] == dx for k, dx in truth.items()),
        "clean_edits": sum(dx == 0 and moves[k] != 0 for k, dx in truth.items()),
        "missed": sum(dx != 0 and moves[k] == 0 for k, dx in truth.items()),
        "wrong_direction": sum(dx * moves[k] < 0 for k, dx in truth.items()),
    }


def predict(role, root, requests, record, dest):
    start = time.monotonic()
    deadline = start + LIMIT_S
    with trial.lease(root):
        if role == "deepseek":
            deep.verify(root)
            record["weights"] = {deep.MODEL: deep.MODEL_SHA}
        else:
            trial.verify_kimi(root)
            record["weights"] = trial.KIMI_WEIGHTS
        record["verify_s"] = time.monotonic() - start
        if role == "deepseek":
            outputs = []
            for req in requests:
                answer = deep.complete(
                    root,
                    req["prompt"],
                    req["options"],
                    metal=True,
                    timeout=min(180, trial.remaining(deadline)),
                )
                outputs.append({"id": req["id"], **answer})
        else:
            outputs = trial.kimi_batch(root, requests, deadline)
        trial.remaining(deadline)
    trial.write(dest / f"{role}.local.json", outputs)
    record["raw_sha256"] = trial.digest(outputs)
    moves = {}
    for req, answer in zip(requests, outputs, strict=True):
        if answer["id"] != req["id"] or answer["response"] not in ACTIONS:
            raise ValueError("Misaligned or invalid decision")
        moves[req["id"]] = ACTIONS[answer["response"]]
    record["backend"], record["worker_s"] = trial.backend(role, "Metal", outputs)
    return moves


def run(dest, models=None):
    start = time.monotonic()
    started = trial.now()
    dest.mkdir(parents=True)
    truth, observations, requests = panel(dest)
    receipt = {
        "start_utc": started,
        "code": {
            name: deep.file_sha(Path(__file__).with_name(name))
            for name in (
                "assembly_advice.py",
                "motion_trial.py",
                "motion_deepseek.py",
                "motion_kimi.py",
            )
        },
        "requests_sha256": {
            role: trial.digest([trial.signature(req) for req in rows])
            for role, rows in requests.items()
        },
        "truth_dx": truth,
        "workers": {},
        "limit_s_per_worker": LIMIT_S,
    }
    before = time.monotonic()
    arms = {
        "keep": dict.fromkeys(observations, 0),
        "geometry": {
            k: (left + right) // 2 - beam for k, (left, right, beam) in observations.items()
        },
    }
    receipt["controls_s"] = time.monotonic() - before
    if models is not None:
        for role, folder in (("deepseek", "DeepSeek"), ("kimi", "Kimi")):
            record = receipt["workers"][role] = {}
            before = time.monotonic()
            try:
                arms[role] = predict(
                    role, (models / folder).resolve(), requests[role], record, dest
                )
            except (
                OSError,
                ValueError,
                RuntimeError,
                subprocess.SubprocessError,
                LookupError,
                TypeError,
                AttributeError,
            ) as exc:
                # Preserve the other arm, never count a failed worker as a keep vote.
                record["error"] = f"{type(exc).__name__}: {exc}"[:600]
            record["wall_s"] = time.monotonic() - before
        if "deepseek" in arms and "kimi" in arms:
            arms["both"] = {
                k: dx if dx == arms["kimi"][k] else 0 for k, dx in arms["deepseek"].items()
            }
    receipt["moves_dx"] = arms
    receipt["scores"] = {name: score(truth, moves) for name, moves in arms.items()}
    receipt["wall_s"] = time.monotonic() - start
    trial.write(dest / "receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("dest", type=Path)
    parser.add_argument(
        "--models", type=Path, help="Parent of pinned DeepSeek and Kimi directories"
    )
    args = parser.parse_args()
    receipt = run(args.dest, args.models)
    print(json.dumps(receipt, indent=2))
    return int(any("error" in r for r in receipt["workers"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
