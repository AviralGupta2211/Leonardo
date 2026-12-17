"""Ask both offline adapters about concrete proposed subjects and counterfactuals."""

import argparse
import json
import time
import unicodedata
from pathlib import Path

from experiments import motion_deepseek as deep
from experiments import motion_trial as runtime

LABELS = {
    "perfume": "a perfume bottle",
    "leaf": "a leaf",
    "grass blade": "grass",
    "ball": "a ball",
    "sphere bounce": "a ball",
    "water ripples": "a water splash or ripples",
    "kettle": "a kettle",
    "flask": "a water bottle",
}


def example_prompt(brief, subject):
    return (
        "Read each video brief. Return 1 if it requests the object in the question and 0 if not.\n"
        "Brief: Film a small cedar hut.\nSubject: a chair\nAnswer: 0\n"
        "Brief: Track a striped fish in a reef.\nSubject: a fish\nAnswer: 1\n"
        "Brief: Show the sun reflecting on a train.\nSubject: a train\nAnswer: 1\n"
        "Brief: A lemon falls from a branch.\nSubject: an engine\nAnswer: 0\n"
        f"Brief: {brief}\nSubject: {subject}\nAnswer:"
    )


def questions(cases, examples=False):
    if not 1 <= len(cases) <= 16:
        raise ValueError("Use 1–16 previews")
    items = []
    for k in sorted(cases):
        row = cases[k]
        brief = unicodedata.normalize("NFKD", row["brief"]).encode("ascii", "ignore").decode()
        subject = LABELS.get(row["subject"], row["subject"])
        items.append((k, brief, Path(row["image"]).resolve(strict=True), subject))
    if len({item[3] for item in items}) < 2:
        raise ValueError("Need different classes for negative controls")
    requests = []
    for i, (key, brief, image, subject) in enumerate(items):
        if image.suffix.lower() != ".png" or not image.is_file():
            raise ValueError("Invalid preview")
        foil = next(t[3] for t in items[i + 1 :] + items[:i] if t[3] != subject)
        for j, name in enumerate((subject, foil)):
            text = f"Video request: {brief}\nIs the main subject or action requested {name}? Consider the requested object, not the background. Answer only Yes or No."
            if examples:
                text = example_prompt(brief, name)
            query = f"Is the main subject or action shown in this image {name}? Answer Yes or No."
            requests.append((f"{key}{j}", name, text, query, image))
    return requests


def run(root, items, out, examples=False):
    start = time.monotonic()
    out.mkdir()
    rows = questions(items, examples)
    options = ["Yes", "No"]
    text = {}
    vision = []
    with runtime.lease(root / "DeepSeek"):
        deep.verify(root / "DeepSeek")
        for key, name, prompt, query, image in rows:
            answer = deep.complete(root / "DeepSeek", prompt, ["0", "1"] if examples else options)
            text[key] = {
                "candidate": name,
                "requested": {"0": "No", "1": "Yes"}.get(answer["response"], answer["response"]),
                "seconds": answer["seconds"],
                "question": runtime.digest(prompt),
            }
            vision.append({"id": key, "image": str(image), "prompt": query, "options": options})
        t = time.monotonic()
        (out / "deepseek.json").write_text(json.dumps(text, indent=2))
        runtime.verify_kimi(root / "Kimi")
        answers = runtime.kimi_batch(root / "Kimi", vision, t + 600)
        for req, a in zip(vision, answers, strict=True):
            if req["id"] != a["id"] or a["response"] not in options:
                raise ValueError("Mismatched vision answer")
            entry = text[req["id"]]
            entry.update(
                pictured=a["response"],
                vision_input=runtime.signature(req),
                compatible=entry["requested"] == a["response"] == "Yes",
            )
    return {
        "deepseek": deep.MODEL_SHA,
        "kimi": runtime.KIMI_WEIGHTS,
        "deepseek_s": t - start,
        "kimi_s": time.monotonic() - t,
        "rows": text,
        "usage": answers[-1].get("usage"),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("models", "mapping", "out"):
        p.add_argument(arg, type=Path)
    p.add_argument("--examples", action="store_true")
    args = p.parse_args()
    r = run(
        args.models.resolve(),
        json.loads(args.mapping.read_text()),
        args.out,
        args.examples,
    )
    (args.out / "summary.json").write_text(json.dumps(r, indent=2, allow_nan=False))
