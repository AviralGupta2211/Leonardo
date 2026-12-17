"""Offline, advisory selection of an earlier or a revised preview by subject alone."""

import argparse
import re
import time
import unicodedata
from pathlib import Path

from experiments import motion_deepseek as deep
from experiments import motion_trial as runtime

# Grammar terminals double as the subject vocabulary for the image questions.
NOUNS = (
    "ball",
    "bottle",
    "candle",
    "can",
    "camera",
    "dominoes",
    "earbuds",
    "fan",
    "flower",
    "glass",
    "grass",
    "headphones",
    "jar",
    "kettle",
    "lamp",
    "laptop",
    "leaf",
    "mug",
    "ocean",
    "pen",
    "perfume",
    "pump",
    "rock",
    "soap",
    "splash",
    "stamp",
    "tree",
    "watch",
)


def subject_query(brief):
    if not isinstance(brief, str) or not 1 <= len(brief) <= 1600 or "<" in brief or ">" in brief:
        raise ValueError("Expected plain text")
    text = unicodedata.normalize("NFKD", brief).encode("ascii", "ignore").decode()
    return (
        "Name the main object requested in this video. Ignore background and camera directions. "
        "Choose the closest single noun from the list. Prefer a specific product to its container.\n"
        "List: " + ", ".join(NOUNS) + "\nBrief: " + text + "\nMain object:"
    )


def choose(results):
    """Retain earlier proposals when both are positive. Never promote a negative."""
    if not results or len(results) > 3 or any(r not in ("Yes", "No") for r in results):
        raise ValueError("Malformed preview verdicts")
    return next((i for i, r in enumerate(results) if r == "Yes"), None)


def load(items):
    if not isinstance(items, dict) or not 1 <= len(items) <= 12:
        raise ValueError("Expected 1-12 briefs")
    requests = {}
    for key in sorted(items):
        if not re.fullmatch("[a-z][a-z0-9]{0,15}", key):
            raise ValueError("Use anonymous short IDs")
        values = items[key]["previews"]
        if type(values) is not list or not 1 <= len(values) <= 3:
            raise ValueError("Expected up to three candidate images")
        paths = [Path(v).resolve(strict=True) for v in values]
        if len(set(paths)) != len(paths) or not all(
            p.is_file() and p.suffix.lower() == ".png" for p in paths
        ):
            raise ValueError("Expected distinct PNG files")
        requests[key] = subject_query(items[key]["brief"]), paths
    return requests


DESCRIPTIONS = {
    "stamp": "a hand stamp for pressing a seal into wax",
    "fan": "an electric fan with blades and a grille",
    "grass": "blades of grass",
    "bottle": "a bottle with a cap or a neck",
    "flower": "a flower with petals",
    "pump": "a pump dispenser",
    "splash": "a splash of liquid",
    "dominoes": "a row of domino tiles",
    "perfume": "a perfume bottle",
    "glass": "a drinking glass",
    "headphones": "a pair of headphones",
    "earbuds": "a pair of earbuds",
}


def question(name, descriptive):
    if descriptive:
        phrase = DESCRIPTIONS.get(name, "a " + name)
        return f"Is the main subject or action shown in this image {phrase}? Answer Yes or No."
    return f"Is the main subject of this picture {name}? Answer Yes or No."


def run(models, items, dest, *, descriptive=False, both=False):
    start = time.perf_counter()
    if both and descriptive:
        raise ValueError("Use one prompting policy")
    requests = load(items)
    dest.mkdir()
    text = {}
    images = []
    with runtime.lease(models / "DeepSeek"):
        deep.verify(models / "DeepSeek")
        for key, (prompt, paths) in requests.items():
            answer = deep.complete(models / "DeepSeek", prompt, list(NOUNS))
            runtime.backend("deepseek", "Metal", [answer])
            name = answer["response"]
            if name not in NOUNS:
                raise ValueError("Invalid subject")
            text[key] = {
                "subject": name,
                "seconds": answer["seconds"],
                "query": runtime.digest([prompt, NOUNS]),
            }
            for index, picture in enumerate(paths):
                for probe, extended in enumerate((False, True) if both else (descriptive,)):
                    query = question(name, extended)
                    images.append(
                        {
                            "id": key + str(index) + (str(probe) if both else ""),
                            "image": str(picture),
                            "prompt": query,
                            "options": ["Yes", "No"],
                        }
                    )
        width = 2 if both else 1
        if len(images) > 24 * width or len({r["id"] for r in images}) != len(images):
            raise ValueError("Too many or ambiguous image jobs")
        runtime.write(dest / "subjects.json", text)
        middle = time.perf_counter()
        runtime.verify_kimi(models / "Kimi")
        responses = runtime.kimi_batch(models / "Kimi", images, time.monotonic() + 600)
        runtime.backend("kimi", "Metal", responses)
        verdicts = {k: [] for k in requests}
        for req, ans in zip(images, responses, strict=True):
            if req["id"] != ans["id"] or ans["response"] not in req["options"]:
                raise ValueError("Invalid image verdict")
            verdicts[req["id"][:-width]].append(
                {"verdict": ans["response"], "input": runtime.signature(req)}
            )
    rows = {}
    for k, infos in verdicts.items():
        actions = [
            "Yes" if all(r["verdict"] == "Yes" for r in infos[n : n + width]) else "No"
            for n in range(0, len(infos), width)
        ]
        index = choose(actions)
        rows[k] = {**text[k], "images": infos, "first_positive": index}
    return {
        "deepseek": deep.MODEL_SHA,
        "kimi": runtime.KIMI_WEIGHTS,
        "deepseek_s": middle - start,
        "kimi_s": time.perf_counter() - middle,
        "usage": responses[-1]["usage"],
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("models", "mapping", "out"):
        parser.add_argument(k, type=Path)
    parser.add_argument("--descriptive", action="store_true")
    parser.add_argument("--both", action="store_true")
    args = parser.parse_args()
    data = run(
        args.models.resolve(),
        runtime.read(args.mapping),
        args.out,
        descriptive=args.descriptive,
        both=args.both,
    )
    runtime.write(args.out / "report.json", data)
