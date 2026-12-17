"""Check opposite visual descriptions in both orders with local model adapters."""

import argparse
import re
import time
from pathlib import Path

from experiments import motion_deepseek as deep
from experiments import motion_trial as runtime

LABELS = ["A", "B"]


def questions(a, b, brief=None):
    if (
        not all(
            isinstance(s, str)
            and 0 < len(s) <= 512
            and s.isascii()
            and "<" not in s
            and ">" not in s
            for s in (a, b)
        )
        or a == b
    ):
        raise ValueError("Expected two distinct plain descriptions")
    if brief is None:
        first = "Which description better matches the visible picture?"
    else:
        if not isinstance(brief, str) or not 1 <= len(brief) <= 1600:
            raise ValueError("Invalid direction")
        first = (
            "Brief: "
            + brief
            + "\nWhich visible property should the finished shot show according to this brief?"
        )
    return [first + f"\nA. {x}\nB. {y}\nAnswer A or B." for x, y in ((a, b), (b, a))]


def stable(labels):
    if len(labels) != 2 or any(v not in LABELS for v in labels):
        raise ValueError("Missing or unknown answer")
    i, j = map(LABELS.index, labels)
    return None if i == j else i


def verdict(target, observed):
    if target is None or observed is None:
        return "abstain"
    return "match" if target == observed else "conflict"


def reconcile(labels):
    choice = stable(labels[:2])
    if len(labels) == 2:
        return choice
    if len(labels) != 4 or any(x not in ("Yes", "No") for x in labels[2:]):
        raise ValueError("Invalid cross-check")
    if labels[2] == labels[3]:
        return choice
    other = labels[2:].index("Yes")
    return other if choice in (None, other) else None


def run(models, panel, descriptions, earlier, revised, cross_check=False):
    started = time.perf_counter()
    jobs = []
    cases = {}
    if not 1 <= len(descriptions) <= 12:
        raise ValueError("Expected 1 to 12 property pairs")
    schedule = runtime.read(earlier / "schedule.json")
    if schedule["panel"] != deep.file_sha(panel):
        raise ValueError("Mismatched brief panel")
    prompts = {r["id"]: r["brief"] for r in runtime.read(panel)}
    for k, alternatives in sorted(descriptions.items()):
        if not re.fullmatch("[a-z]", k) or len(alternatives) != 2:
            raise ValueError("Invalid case")
        dirs = [
            key
            for key, alias in schedule["jobs"]
            if not alias and key in (k + "-procedural-on", k + "-procedural-off")
        ]
        if len(dirs) != 1:
            raise ValueError("Expected one physical procedural take")
        cases[k] = {
            "descriptions": alternatives,
            "text": [],
            "images": {"original": [], "revision": []},
        }
        for n, folder in enumerate((earlier / dirs[0], revised / (k + "-procedural-probe"))):
            picture = folder / "probe_96.png"
            if not picture.is_file() or picture.is_symlink():
                raise ValueError("Missing preview")
            queries = questions(*alternatives)
            if cross_check:
                queries.extend(
                    "Does the picture show this? " + v + ". Answer Yes or No." for v in alternatives
                )
            for j, question in enumerate(queries):
                jobs.append(
                    {
                        "id": f"{k}{n}{j}",
                        "image": str(picture),
                        "prompt": question,
                        "options": LABELS if j < 2 else ["Yes", "No"],
                    }
                )
    with runtime.lease(models / "DeepSeek"):
        deep.verify(models / "DeepSeek")
        for k, case in cases.items():
            for query in questions(*case["descriptions"], prompts[k]):
                response = deep.complete(models / "DeepSeek", query, LABELS)
                runtime.backend("deepseek", "Metal", [response])
                case["text"].append(
                    {
                        "label": response["response"],
                        "input": runtime.digest([query, LABELS]),
                        "elapsed_s": response["seconds"],
                    }
                )
        middle = time.perf_counter()
        runtime.verify_kimi(models / "Kimi")
        responses = runtime.kimi_batch(models / "Kimi", jobs, time.monotonic() + 600)
        runtime.backend("kimi", "Metal", responses)
        for job, answer in zip(jobs, responses, strict=True):
            if job["id"] != answer["id"]:
                raise ValueError("Out-of-order responses")
            k, n, _ = job["id"]
            side = ("original", "revision")[int(n)]
            cases[k]["images"][side].append(
                {"label": answer["response"], "input": runtime.signature(job)}
            )
    for case in cases.values():
        target = stable([t["label"] for t in case["text"]])
        case["requested"] = target
        case["results"] = {}
        for name, answers in case["images"].items():
            observed = reconcile([q["label"] for q in answers])
            case["results"][name] = {"visible": observed, "verdict": verdict(target, observed)}
    return {
        "cases": cases,
        "deepseek": deep.MODEL_SHA,
        "kimi": runtime.KIMI_WEIGHTS,
        "deepseek_s": middle - started,
        "kimi_s": time.perf_counter() - middle,
        "usage": responses[-1]["usage"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cross-check", action="store_true")
    for name in ("models", "panel", "descriptions", "earlier", "revised", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Output already exists")
    runtime.write(
        args.out,
        run(
            args.models.resolve(),
            args.panel,
            runtime.read(args.descriptions),
            args.earlier.resolve(),
            args.revised.resolve(),
            cross_check=args.cross_check,
        ),
    )
