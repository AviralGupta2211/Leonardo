"""Offline semantic audit. Two independent local models see opposite sides of a proposed shot."""

import argparse
import json
import random
import time
import unicodedata
from pathlib import Path

from experiments import motion_deepseek as deep
from experiments import motion_trial as runtime

# A deliberately small shared vocabulary. Neither adapter receives a reference or the other decision.
CONCEPTS = (
    "a bottle, flask, perfume or container",
    "machinery, electronics, fan or appliance",
    "a plant, leaf, flower, tree or grass",
    "a ball or rolling sphere",
    "a stamp or tool pressing into a surface",
    "liquid splash, waves, droplets or ripples",
    "a wide outdoor landscape",
    "dominoes, pendulum or swinging weights",
    "a cup, bowl, plate or cookware",
    "other or ambiguous subject",
)
OPTIONS = tuple("ABCDEFGHIJ")


def query(index, brief=None):
    order = list(range(len(CONCEPTS)))
    random.Random(530 + index).shuffle(order)
    items = "\n".join(f"{key}. {CONCEPTS[i]}" for key, i in zip(OPTIONS, order, strict=True))
    if brief is not None:
        normal = unicodedata.normalize("NFKD", brief).encode("ascii", "ignore").decode()
        text = (
            "Requested video: "
            + normal
            + "\nWhat is the main subject requested? Focus on the hero, ignoring background, lighting and motion."
        )
    else:
        text = "What is the main subject visible in this picture? Focus on the hero, ignoring background, lighting and motion."
    prompt = f"{text}\nChoose the closest category. Answer with its letter only.\n{items}"
    return prompt, dict(zip(OPTIONS, order, strict=True))


def verdict(code1, code2):
    if any(type(i) is not int or not 0 <= i < len(CONCEPTS) for i in (code1, code2)):
        raise ValueError("Invalid label")
    if len(CONCEPTS) - 1 in (code1, code2):
        return "uncertain"
    return "compatible" if code1 == code2 else "mismatch"


def run(root, items, dest):
    if not 1 <= len(items) <= 24 or len(set(items)) != len(items):
        raise ValueError("Batch size")
    dest.mkdir()
    start = time.monotonic()
    order = sorted(items)
    labels = {}
    images = []
    names = []
    seen = {}
    with runtime.lease(root / "DeepSeek"):
        deep.verify(root / "DeepSeek")
        for index, key in enumerate(order):
            item = items[key]
            brief = item["brief"]
            picture = Path(item["image"]).resolve(strict=True)
            if not picture.is_file() or picture.suffix.lower() != ".png":
                raise ValueError("Expected a local preview PNG")
            if brief not in seen:
                prompt, options = query(len(seen), brief)
                answer = deep.complete(root / "DeepSeek", prompt, list(OPTIONS))
                seen[brief] = {
                    "label": options[answer["response"]],
                    "prompt": runtime.digest(prompt),
                    "seconds": answer["seconds"],
                }
            labels[key] = seen[brief]
            prompt, options = query(107 + index)
            images.append(
                {
                    "id": str(index),
                    "image": str(picture),
                    "prompt": prompt,
                    "options": list(OPTIONS),
                }
            )
            names.append(options)
        t1 = time.monotonic()
        (dest / "deepseek.json").write_text(json.dumps(labels, indent=2))
        runtime.verify_kimi(root / "Kimi")
        outputs = runtime.kimi_batch(root / "Kimi", images, t1 + 600)
        t2 = time.monotonic()
    records = {}
    for key, request, lookup, answer in zip(order, images, names, outputs, strict=True):
        if request["id"] != answer["id"]:
            raise ValueError("Unaligned response")
        v = lookup[answer["response"]]
        a = labels[key]["label"]
        records[key] = {
            "requested": a,
            "pictured": v,
            "decision": verdict(a, v),
            "vision_input": runtime.signature(request),
        }
    return {
        "deepseek": deep.MODEL_SHA,
        "kimi": runtime.KIMI_WEIGHTS,
        "classes": CONCEPTS,
        "deepseek_s": t1 - start,
        "kimi_s": t2 - t1,
        "kimi_usage": outputs[-1].get("usage"),
        "wall_s": time.monotonic() - start,
        "rows": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("mapping", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    results = run(args.models.resolve(), json.loads(args.mapping.read_text()), args.out)
    with (args.out / "summary.json").open("x") as stream:
        json.dump(results, stream, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
