"""Development only. Choose a contact face, with all three placements feasible.

python -m experiments.fit_advice OUT
python -m experiments.fit_advice OUT --models MODEL_PARENT

Use a fresh private OUT. Only --models invokes the pinned local workers. Run
under network denial as for motion_trial. Only receipt.json is for sharing.

Compare fallback with lexicon on all rows using fixes and regressions. Consensus
abstains on disagreement, so read correct/answered alongside answered/total.
Both paired policies reuse the same calls and each costs both workers. Kimi gets
the same text plus a redundant diagram. Success cannot establish image use,
geometric feasibility, solver improvement or generalization beyond these prompts.
"""

import argparse
import json
import random
import re
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import assembly_advice as advice
from . import motion_trial as trial

FACES = ("top", "front", "right")
LETTERS = "ABC"
# Each tier has two wording styles per face in FACES order. No model examples.
INTENTS = {
    "direct_or_paraphrase": (
        ("Center the pad on the top.", "Let the pad lie flat on the lid."),
        ("Fit the pad to the front panel.", "Have the pad face the viewer."),
        ("Attach the pad on the right.", "Use the lateral wall."),
    ),
    "travel": (
        (
            "It must slide both across the width and in depth without losing contact.",
            "It should trace a circle on the box without changing elevation.",
        ),
        (
            "It must slide vertically and across the width while staying flush.",
            "Let me move it up and down and left and right like a cursor on my screen.",
        ),
        (
            "Allow it to slide vertically and in depth on its mounting plane.",
            "I need to move it higher or closer to me without ever shifting left or right.",
        ),
    ),
    "indirect": (
        (
            "Keep the front and right walls completely bare for vents.",
            "A marble dropped over the center of the box must land on the pad.",
        ),
        (
            "The lid and the lateral wall must stay clear for hinges.",
            "I should see the pad as a full square when looking straight ahead at box height.",
        ),
        (
            "Leave the top free for books and the front clear for a screen.",
            "A second box sits immediately beside this one. Use the pad as a spacer between them.",
        ),
    ),
}


def cases():
    """Cross every order with every target. Balance letters and faces within tiers."""
    rng = random.Random(48)
    rows = []
    for tier, (kind, pairs) in enumerate(INTENTS.items()):
        # Keep the winding fixed within a style so each style has one A, B and C.
        steps = rng.sample((1, -1), 2)
        for face, pair in enumerate(pairs):
            # Vary the first face across tiers, reversing the winding for the twin.
            start = tier - face
            for step, intent in zip(steps, pair, strict=True):
                order = [FACES[(start + step * i) % 3] for i in range(3)]
                rows.append(
                    {
                        "kind": kind,
                        "intent": intent,
                        "order": order,
                        "truth": LETTERS[order.index(FACES[face])],
                    }
                )
    rng.shuffle(rows)
    return {f"q{i:02d}": row for i, row in enumerate(rows)}


# Normal direction cues and in-plane motion cues. A slide along a face normal
# rules that face out. Resolve ties by fixed face priority, independent of A/B/C.
CUES = {
    "top": {"top", "above", "up", "upward", "upper", "lid", "roof", "ceiling", "horizontal"},
    "front": {"front", "forward", "viewer", "audience", "near", "nearest", "frontal"},
    "right": {"right", "side", "lateral", "flank", "starboard"},
}
NORMAL_TRAVEL = {
    "top": {"vertical", "vertically", "height"},
    "front": {"depth", "lengthwise"},
    "right": {"width", "widthwise", "across"},
}


def baseline(intent, order):
    words = set(re.findall("[a-z]+", intent.lower()))
    polarity = -1 if words & {"bare", "clear", "free", "avoid"} else 1

    def rank(face):
        blocked = "slide" in words and bool(words & NORMAL_TRAVEL[face])
        return not blocked, polarity * len(words & CUES[face])

    return LETTERS[order.index(max(FACES, key=rank))]


def diagram(order, path):
    """Same oblique view in each column, with the orange square flush on one face."""
    image = Image.new("RGB", (504, 196), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=21)
    ink = "#18334a"
    # Origin and edge vectors for the three projected faces.
    x, y, z = (96, 0), (40, -32), (0, 96)
    planes = {
        "top": ((-68, 80), x, y, "#cee6f4"),
        "front": ((-68, 80), x, z, "#8ab6d5"),
        "right": ((28, 80), y, z, "#5783a8"),
    }
    for i, (letter, chosen) in enumerate(zip(LETTERS, order, strict=True)):
        cx = i * 168 + 84
        draw.text((cx, 22), f"{letter}  {chosen.upper()}", fill=ink, font=font, anchor="mm")
        for face, ((u, v), (ax, ay), (bx, by), color) in planes.items():
            for inset, fill in [(0, color), (0.25, "#ff851b")]:
                if inset and face != chosen:
                    continue
                end = 1 - inset
                points = [
                    (cx + u + a * ax + b * bx, v + a * ay + b * by)
                    for a, b in [(inset, inset), (end, inset), (end, end), (inset, end)]
                ]
                draw.polygon(points, fill=fill, outline=ink, width=2)
    image.save(path)


def requests(dest, rows):
    jobs = {"deepseek": [], "kimi": []}
    for key, row in rows.items():
        order = row["order"]
        mapping = ", ".join(f"{k} = {face}" for k, face in zip(LETTERS, order, strict=True))
        prompt = (
            "A square orange pad mounts flush on one face of an upright box, initially centered. "
            "The viewer looks straight at the front. Right means the viewer's right. "
            f"Request: {row['intent']} Which face fits? {mapping}. Return one letter."
        )
        req = {"id": key, "options": list(LETTERS), "prompt": prompt}
        path = dest / f"{key}.png"
        diagram(order, path)
        jobs["deepseek"].append(req)
        jobs["kimi"].append({**req, "image": str(path.resolve())})
    return jobs


def score(rows, answers, reference):
    if answers.keys() != rows.keys() or any(v not in (*LETTERS, None) for v in answers.values()):
        raise ValueError("Expected one choice or explicit abstention per intent")
    covered = [k for k, v in answers.items() if v is not None]
    hits = {k for k in covered if answers[k] == rows[k]["truth"]}
    base = {k for k in covered if reference[k] == rows[k]["truth"]}
    return {
        "total": len(rows),
        "answered": len(covered),
        "correct": len(hits),
        "fixes": len(hits - base),
        "regressions": len(base - hits),
        "by_kind": {
            kind: {
                "total": sum(row["kind"] == kind for row in rows.values()),
                "answered": sum(rows[k]["kind"] == kind for k in covered),
                "correct": sum(rows[k]["kind"] == kind for k in hits),
            }
            for kind in INTENTS
        },
    }


def compare(rows, arms):
    if "deepseek" in arms and "kimi" in arms:
        consensus = {k: v if v == arms["kimi"][k] else None for k, v in arms["deepseek"].items()}
        arms["consensus"] = consensus
        arms["fallback"] = {k: v or arms["lexicon"][k] for k, v in consensus.items()}
    return {name: score(rows, votes, arms["lexicon"]) for name, votes in arms.items()}


def run(dest, models=None):
    start = time.monotonic()
    started = trial.now()
    dest.mkdir(mode=0o700, parents=True)
    rows = cases()
    jobs = requests(dest, rows)
    workers = {}
    receipt = {
        "purpose": "development_contact_intent",
        "start_utc": started,
        "code_sha256": {
            name: advice.deep.file_sha(Path(__file__).with_name(name + ".py"))
            for name in (
                "fit_advice",
                "assembly_advice",
                "motion_trial",
                "motion_deepseek",
                "motion_kimi",
            )
        },
        "panel_sha256": trial.digest(rows),
        "requests_sha256": {
            role: trial.digest([trial.signature(r) for r in batch]) for role, batch in jobs.items()
        },
        "workers": workers,
        "limit_s_per_worker": advice.LIMIT_S,
    }
    before = time.monotonic()
    arms = {
        "first": dict.fromkeys(rows, "A"),
        "lexicon": {k: baseline(r["intent"], r["order"]) for k, r in rows.items()},
    }
    receipt["controls_s"] = time.monotonic() - before
    if models is not None:
        # Reuse the pinned adapter's validated choices, undoing its beam-specific encoding.
        labels = {dx: letter for letter, dx in advice.ACTIONS.items()}
        for role, folder in (("deepseek", "DeepSeek"), ("kimi", "Kimi")):
            record = workers[role] = {}
            before = time.monotonic()
            try:
                moves = advice.predict(role, (models / folder).resolve(), jobs[role], record, dest)
                votes = {k: labels[v] for k, v in moves.items()}
                if votes.keys() != rows.keys() or any(v not in LETTERS for v in votes.values()):
                    raise ValueError("Unexpected assembly adapter output")
                arms[role] = votes
            except (
                OSError,
                ValueError,
                RuntimeError,
                subprocess.SubprocessError,
                LookupError,
                TypeError,
                AttributeError,
            ) as exc:
                record["error"] = type(exc).__name__
                trial.write(dest / f"{role}.error.local.json", {"detail": str(exc)})
            record["wall_s"] = time.monotonic() - before
    receipt["scores"] = compare(rows, arms)
    if "consensus" in arms:
        receipt["paired_model_wall_s"] = sum(w["wall_s"] for w in workers.values())
    audit = {"rows": rows, "answers": arms}
    trial.write(dest / "audit.local.json", audit)
    receipt["audit_sha256"] = trial.digest(audit)
    receipt["wall_s"] = time.monotonic() - start
    trial.write(dest / "receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("dest", type=Path)
    parser.add_argument("--models", type=Path, help="Parent of pinned DeepSeek and Kimi folders")
    args = parser.parse_args()
    receipt = run(args.dest, args.models)
    print(json.dumps(receipt, indent=2))
    return int(any("error" in w for w in receipt["workers"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
