"""Sequential, offline execution of frozen motion policies on independent panels.

Run in a network-denied process. Keep the run directory private. Only the
aggregate receipt is intended for Git. See docs/MODEL_TRIALS.md.
"""

import argparse
import hashlib
import json
import math
import os
import platform
import resource
import secrets
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from . import motion_deepseek as deep
from .motion_observe import observe
from .motion_policy import LABELS, ROLES, arms, decode, key_prompt, prompt, safe_id

VERSION = 1
TIME_LIMIT = 1200
KIMI_WEIGHTS = {
    "model-00001-of-00002.safetensors": "9fa24384962d98e76557bbb00193e2ac40aa6456f617cbd79730eb63787c40a4",
    "model-00002-of-00002.safetensors": "63ce34dfdd6f4ca593e196cfffe6336c304984d7c870112c9df86b6f3b719433",
}


@contextmanager
def lease(root):
    lock = root.resolve().parent / "active-model.lock"
    lock.mkdir()
    owned = lock.stat()
    try:
        yield
    finally:
        if lock.exists() and os.path.samestat(owned, lock.lstat()):
            lock.rmdir()


def now():
    return datetime.now(UTC).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    blob = canonical(value) + b"\n"
    with path.open("xb") as target:
        target.write(blob)


def sources():
    from leonardo import continuity

    folder = Path(__file__).resolve().parent
    host = folder.parent / "src" / "leonardo"
    files = [
        folder / f"motion_{name}.py"
        for name in ("trial", "policy", "cases", "observe", "deepseek", "kimi")
    ]
    if Path(continuity.__file__).resolve() != (host / "continuity.py").resolve():
        raise ValueError("Unexpected imported legacy detector")
    files.extend(host / name for name in ("repair.py", "continuity.py"))
    return {p.name: deep.file_sha(p) for p in files}


def inputs(folder):
    files = sorted(folder.iterdir())
    if len(files) != 12 or not all(f.is_dir() and not f.is_symlink() for f in files):
        raise ValueError("Expected 12 input directories")
    return {
        safe_id(f.name): {
            key: deep.file_sha(f / key)
            for key in ["track.json", *(f"frame_{n:04d}.png" for n in range(1, 8))]
        }
        for f in files
    }


def prepare(panel, dest, representation, purpose):
    from PIL import __version__ as pillow

    start = time.monotonic()
    dest.mkdir(parents=True)
    hashes = inputs(panel / "inputs")
    rows = {}
    breakdown = {"legacy_s": 0.0, "registration_s": 0.0}
    for id_ in hashes:
        sheet = dest / "sheets" / (id_ + ".png")
        observation = observe(panel / "inputs" / id_, sheet, breakdown)
        rows[id_] = {**observation, "image_sha256": deep.file_sha(sheet)}
    meta = {
        "version": VERSION,
        "purpose": purpose,
        "representation": representation,
        "fingerprint": sources(),
        "created": now(),
        "input_sha256": digest(hashes),
        "truth_sha256": deep.file_sha(panel / "truth.json"),
        "python": platform.python_version(),
        "pillow": pillow,
        "observations": rows,
        "timing": breakdown,
        "prepare_seconds": time.monotonic() - start,
    }
    write(dest / "job.json", meta)
    return meta


def check_job(dest):
    job = read(dest / "job.json")
    if job["version"] != VERSION or job["fingerprint"] != sources():
        raise ValueError("Experiment sources changed since preparation")
    if len(job["observations"]) != 12:
        raise ValueError("Incomplete observations")
    for name, item in job["observations"].items():
        path = dest / "sheets" / (safe_id(name) + ".png")
        if deep.file_sha(path) != item["image_sha256"]:
            raise ValueError("Sheet mismatch")
    return job


def make_requests(dest, job, role):
    requests = []
    for name, item in sorted(job["observations"].items()):
        mode = job["representation"]
        if mode in ("keys", "pairs", "examples"):
            for i in range(2, 7):
                pair = mode == "pairs"
                query = key_prompt(role, item, i, compare=pair, examples=mode == "examples")
                choices = ["Yes", "No"] if pair or role == "kimi" else ["Keep", "Replace"]
                if mode == "examples" and role == "deepseek":
                    choices = ["0", "1"]
                req = {"id": f"{safe_id(name)}_{i}", "prompt": query, "options": choices}
                if role == "kimi":
                    req["image"] = str((dest / "sheets" / (name + ".png")).resolve())
                requests.append(req)
            continue
        question = prompt(role, item, representation=job["representation"])
        request = {"id": safe_id(name), "prompt": question, "options": list(LABELS)}
        if role == "kimi":
            request["image"] = str((dest / "sheets" / (name + ".png")).resolve())
        requests.append(request)
    return requests


def signature(request):
    data = dict(request)
    if "image" in data:
        data["image"] = deep.file_sha(Path(data["image"]))
    return digest(data)


def remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("Trial budget exhausted")
    return left


def verify_kimi(root):
    for path, sha in {
        "model/tokenizer.json": "c34fa50073df60c8365acdc1de380bba0cbfc4b7e18b9541e11158a4c2de124c",
        "metadata/tiktoken.model": "b6c497a7469b33ced9c38afb1ad6e47f03f5e5dc05f15930799210ec050c5103",
    }.items():
        if deep.file_sha(root / path) != sha:
            raise ValueError("Tokenizer data mismatch")
    for name, sha in KIMI_WEIGHTS.items():
        if deep.file_sha(root / "model" / name) != sha:
            raise ValueError("Kimi model mismatch")


def kimi_batch(root, requests, deadline):
    with tempfile.TemporaryDirectory(prefix="leonardo-vl-") as work:
        argv = [
            str(root / ".venv" / "bin" / "python"),
            "-I",
            str(Path(__file__).resolve().with_name("motion_kimi.py")),
        ]
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": work,
            "TMPDIR": work,
            "XDG_CACHE_HOME": work,
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "KIMI_ROOT": str(root),
        }
        result = subprocess.run(
            argv,
            env=env,
            cwd=root,
            input=canonical(requests),
            capture_output=True,
            timeout=remaining(deadline),
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                "Kimi runner failed: " + result.stderr[-450:].decode(errors="replace")
            )
        outputs = json.loads(result.stdout)
        stats = [json.loads(line) for line in result.stderr.splitlines() if line.startswith(b"{")]
        if stats and "mlx_peak_GiB" in stats[-1]:
            outputs[-1]["usage"] = stats[-1]
            outputs[-1]["actual_timings"] = stats
        return outputs


def validate_responses(requests, responses):
    if type(responses) is not list or len(requests) != len(responses):
        raise ValueError("Missing or extra answers")
    checked = {}
    votes = {}
    for req, answer in zip(requests, responses, strict=True):
        if req["id"] != answer["id"] or req["id"] in checked:
            raise ValueError("Misaligned or repeated answer")
        code = answer["response"].strip()
        if code not in req["options"]:
            raise ValueError("Decision outside request choices")
        if tuple(req["options"]) != LABELS:
            base, number = req["id"].rsplit("_", 1)
            row = votes.setdefault(base, {})
            if number in row or number not in ("2", "3", "4", "5", "6"):
                raise ValueError("Invalid frame or repeated decision")
            row[number] = (code in ("Yes", "Replace", "1"), signature(req))
            continue
        decode(code)
        checked[req["id"]] = {"label": code, "request_sha256": signature(req)}
    for key, group in votes.items():
        if key in checked or len(group) != 5:
            raise ValueError("Incomplete frame decisions")
        label = "".join(n for n in sorted(group) if group[n][0]) or "0"
        decode(label)
        checked[key] = {"label": label, "request_sha256": digest(group)}
    return checked


def run(dest, role, root, metal, sealed=None):
    with lease(root):
        return predict(dest, role, root, metal, sealed)


def predict(dest, role, root, metal, sealed=None):
    if role not in ROLES:
        raise ValueError("Unknown role")
    path = dest / (role + ".json")
    if path.exists():
        raise FileExistsError(path)
    job = check_job(dest)
    if job["purpose"] == "qualification":
        check_seal(dest, job, role, "Metal" if role == "kimi" or metal else "CPU", sealed)
    requests = make_requests(dest, job, role)
    start = time.monotonic()
    begin = now()
    write(dest / (role + ".started.json"), {"start": begin, "seal": sealed, "role": role})
    initial_cpu = time.process_time()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    deadline = start + TIME_LIMIT
    if role == "deepseek":
        deep.verify(root)
        verify_s = time.monotonic() - start
        outputs = []
        for request in requests:
            if time.monotonic() - start > TIME_LIMIT - 1:
                raise TimeoutError("DeepSeek budget exhausted")
            answer = deep.complete(
                root,
                request["prompt"],
                request["options"],
                metal=metal,
                examples=job["representation"] == "examples",
                timeout=min(180, remaining(deadline)),
            )
            outputs.append({"id": request["id"], **answer})
        weights = {deep.MODEL: deep.MODEL_SHA}
    elif role == "kimi":
        verify_kimi(root)
        verify_s = time.monotonic() - start
        outputs = kimi_batch(root.resolve(), requests, deadline)
        weights = KIMI_WEIGHTS
    else:
        raise ValueError("Unknown role")
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    seconds = time.monotonic() - start
    write(dest / (role + ".local.json"), outputs)
    answers = validate_responses(requests, outputs)
    if seconds > TIME_LIMIT:
        raise TimeoutError("Inference over trial budget")
    dev = "Metal" if role == "kimi" or metal else "CPU"
    engine, worker_s = backend(role, dev, outputs)
    result = {
        "version": VERSION,
        "backend": engine,
        "worker_s": worker_s,
        "verify_s": verify_s,
        "role": role,
        "job_sha256": digest(job),
        "weights": weights,
        "device_requested": "Metal" if role == "kimi" or metal else "CPU",
        "mlx_peak_GiB": outputs[-1].get("usage", {}).get("mlx_peak_GiB"),
        "raw_sha256": digest(outputs),
        "answers": answers,
        "start": begin,
        "end": now(),
        "wall_s": seconds,
        "cpu_s": time.process_time()
        - initial_cpu
        + usage.ru_utime
        + usage.ru_stime
        - before.ru_utime
        - before.ru_stime,
        "child_peak_rss_bytes": usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
    }
    validate_record(result, role, outputs)
    write(path, result)
    return result


MEASUREMENTS = (
    "version",
    "role",
    "job_sha256",
    "weights",
    "device_requested",
    "mlx_peak_GiB",
    "raw_sha256",
    "start",
    "end",
    "wall_s",
    "cpu_s",
    "child_peak_rss_bytes",
    "backend",
    "verify_s",
    "worker_s",
)


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def backend(role, device, responses):
    if role == "kimi":
        metrics = responses[-1].get("usage", {})
        if (
            device != "Metal"
            or not positive(metrics.get("mlx_peak_GiB"))
            or not positive(metrics.get("worker_s"))
            or metrics.get("device_type") != "gpu"
        ):
            raise ValueError("No MLX device or allocation evidence")
        return "mlx-metal", metrics["worker_s"]
    if (
        device not in ("Metal", "CPU")
        or not responses
        or any(
            row.get("metal_reported") is not (device == "Metal") or not positive(row.get("seconds"))
            for row in responses
        )
    ):
        raise ValueError("Inconsistent llama.cpp offload evidence")
    return "llama.cpp-" + device, sum(row["seconds"] for row in responses)


def validate_record(record, role, responses):
    if set(record) != {*MEASUREMENTS, "answers"}:
        raise ValueError("Unexpected response fields")
    if not all(
        positive(record[key])
        for key in ("cpu_s", "wall_s", "child_peak_rss_bytes", "verify_s", "worker_s")
    ):
        raise ValueError("Invalid cost measurement")
    if type(record["child_peak_rss_bytes"]) is not int:
        raise ValueError("Expected RSS bytes")
    if record["worker_s"] + record["verify_s"] > record["wall_s"] + 0.01:
        raise ValueError("Inconsistent worker duration")
    for key in ("start", "end"):
        if datetime.fromisoformat(record[key]).astimezone(UTC).isoformat() != record[key]:
            raise ValueError("Expected UTC")
    if (
        abs(
            (
                datetime.fromisoformat(record["end"]) - datetime.fromisoformat(record["start"])
            ).total_seconds()
            - record["wall_s"]
        )
        > 2
    ):
        raise ValueError("Inconsistent wall time")
    if (record["backend"], record["worker_s"]) != backend(
        role, record["device_requested"], responses
    ):
        raise ValueError("Device or worker cost mismatch")


def verify_answers(dest, job, role):
    record = read(dest / (role + ".json"))
    responses = read(dest / (role + ".local.json"))
    validate_record(record, role, responses)
    expected = {deep.MODEL: deep.MODEL_SHA} if role == "deepseek" else KIMI_WEIGHTS
    if (
        record["version"] != VERSION
        or record["role"] != role
        or record["weights"] != expected
        or record["job_sha256"] != digest(job)
        or record["raw_sha256"] != digest(responses)
        or record["mlx_peak_GiB"] != responses[-1].get("usage", {}).get("mlx_peak_GiB")
        or not 0 < record["wall_s"] <= TIME_LIMIT
    ):
        raise ValueError("Response receipt mismatch")
    requests = make_requests(dest, job, role)
    if record["answers"] != validate_responses(requests, responses):
        raise ValueError("Cannot reproduce model decisions")
    return record


def judge(scores):
    base = scores["baseline"]
    if any(
        not (
            r["submitted_cases"] == r["cases"] == 12
            and r["bad_cases"] == 8
            and r["clean_cases"] == 4
        )
        for r in scores.values()
    ):
        raise ValueError("Partial panel")

    def improves(key, metric):
        row = scores[key]
        protected = (
            "false_positive_frames",
            "clean_false_positive_cases",
            "collateral_edits",
            "clean_cases_edited",
            "missed_frames",
        )
        return row[metric] > base[metric] and all(row[k] <= base[k] for k in protected)

    return {
        "deepseek": improves("deepseek", "successful_repairs"),
        "kimi": improves("kimi", "exact_bad_localizations")
        and scores["kimi"]["exact_bad_localizations"]
        > scores["suspected"]["exact_bad_localizations"],
    }


def evaluate(panel, dest, *, sealed=False):
    """Rebuild everything except actual model calls and refuse changed observations."""
    from .motion_cases import score

    job = check_job(dest)
    if (job["purpose"] == "qualification") != sealed:
        raise ValueError("Evaluate the entire sealed trial together")
    with tempfile.TemporaryDirectory() as work:
        replay = prepare(panel, Path(work) / "replay", job["representation"], job["purpose"])
        for key in (
            "input_sha256",
            "truth_sha256",
            "observations",
            "fingerprint",
            "python",
            "pillow",
        ):
            if job[key] != replay[key]:
                raise ValueError("Cannot reproduce inputs or baseline")
    records = {r: verify_answers(dest, job, r) for r in ROLES}
    predictions = {}
    for name, obs in sorted(job["observations"].items()):
        predictions.setdefault("suspected", {})[name] = {"frames": obs["suspected"], "repair": {}}
        labels = [records[role]["answers"][name]["label"] for role in ROLES]
        for policy, answer in arms(obs, *labels).items():
            predictions.setdefault(policy, {})[name] = answer
    score_start = time.monotonic()
    scores = {policy: score(panel, p) for policy, p in predictions.items()}
    check_controls(panel, scores["baseline"]["cases"])
    summary = {policy: s["aggregate"] for policy, s in scores.items()}
    return {
        "version": VERSION,
        "purpose": job["purpose"],
        "representation": job["representation"],
        "code": job["fingerprint"],
        "job_sha256": digest(job),
        "input_sha256": job["input_sha256"],
        "truth_sha256": deep.file_sha(panel / "truth.json"),
        "predictions_sha256": digest(predictions),
        "scoring_sha256": digest(scores),
        "prepare_seconds": job["prepare_seconds"],
        "timing": job["timing"],
        "score_s": time.monotonic() - score_start,
        "environment": {k: job[k] for k in ("python", "pillow")},
        "roles": {k: {field: r[field] for field in MEASUREMENTS} for k, r in records.items()},
        "summary": summary,
        "improved": judge(summary),
    }


def campaign_paths(folder):
    return [(folder / "reserved" / n, folder / n) for n in ("A", "B")]


def check_unique(panels):
    seen = set()
    for panel, _ in panels:
        hashes = inputs(panel / "inputs")
        for files in hashes.values():
            # Hash frames without the random identifier or absolute track origin.
            key = digest({k: v for k, v in files.items() if k.endswith(".png")})
            if key in seen:
                raise ValueError("Repeated seven-frame content")
            seen.add(key)


def seal(folder, representation, metal):
    """Generate both blinded panels before accepting the first response."""
    from .motion_cases import generate, score

    folder.mkdir(parents=True)
    (folder / "reserved").mkdir(mode=0o700)
    panels = campaign_paths(folder)
    seeds = [secrets.randbits(128) for _ in panels]
    if len(set(seeds)) != 2:
        raise ValueError("Repeated seed")
    records = []
    for seed, (panel, dest) in zip(seeds, panels, strict=True):
        generate(panel, seed)
        job = prepare(panel, dest, representation, "qualification")
        check_controls(
            panel, score(panel, {k: v["baseline"] for k, v in job["observations"].items()})["cases"]
        )
        records.append({"seed_sha256": digest(seed), "job_sha256": digest(job)})
    check_unique(panels)
    write(folder / "reserved" / "seeds.json", seeds)
    seal_record = {
        "panels": records,
        "device": {"deepseek": "Metal" if metal else "CPU", "kimi": "Metal"},
        "representation": representation,
        "created": now(),
        "version": VERSION,
        "limit": TIME_LIMIT,
        "policy": sources(),
    }
    write(folder / "seal.json", seal_record)
    return digest(seal_record)


def check_seal(dest, job, role, device, sealed):
    record = read(dest.parent / "seal.json")
    if digest(record) != sealed or dest.name not in ("A", "B"):
        raise ValueError("Expected original seal for this panel")
    pos = ("A", "B").index(dest.name)
    if (
        record["panels"][pos]["job_sha256"] != digest(job)
        or record["device"][role] != device
        or record["limit"] != TIME_LIMIT
        or record["representation"] != job["representation"]
        or record["policy"] != job["fingerprint"]
        or record["version"] != VERSION
    ):
        raise ValueError("Changed panel, budget or policy")
    return record


def check_controls(panel, baseline):
    cases = read(panel / "truth.json")["cases"]
    directions = set()
    for k, c in cases.items():
        if not c["frames"]:
            if not baseline[k]["exact_localization"] or baseline[k]["collateral_edits"]:
                raise ValueError("Baseline failed a clean control")
        elif len(c["frames"]) == 1:
            index = c["frames"][0] - 1
            diff = c["observed"][index][0] - c["intended"][index][0]
            if abs(diff) == 48 and baseline[k]["repair_success"]:
                directions.add(diff)
    if directions != {-48, 48}:
        raise ValueError("Missing baseline positive controls")


def confirm(folder, seal_digest):
    from .motion_cases import generate

    panels = campaign_paths(folder)
    record = read(folder / "seal.json")
    seeds = read(folder / "reserved" / "seeds.json")
    if (
        digest(record) != seal_digest
        or len(set(seeds)) != 2
        or len(seeds) != 2
        or len(record["panels"]) != 2
    ):
        raise ValueError("Missing or invalid precommitment")
    check_unique(panels)
    for (panel, dest), seed, ref in zip(panels, seeds, record["panels"], strict=True):
        if digest(seed) != ref["seed_sha256"]:
            raise ValueError("Changed seed")
        with tempfile.TemporaryDirectory() as tmp:
            replica = Path(tmp) / "panel"
            generate(replica, seed)
            if inputs(panel / "inputs") != inputs(replica / "inputs") or deep.file_sha(
                panel / "truth.json"
            ) != deep.file_sha(replica / "truth.json"):
                raise ValueError("Generator replay failed")
        job = check_job(dest)
        for role in ROLES:
            answer = read(dest / (role + ".json"))
            check_seal(dest, job, role, answer["device_requested"], seal_digest)
            marker = read(dest / (role + ".started.json"))
            if (
                marker != {"start": answer["start"], "seal": seal_digest, "role": role}
                or answer["start"] < record["created"]
                or answer["end"] < answer["start"]
            ):
                raise ValueError("Inconsistent attempt or timing")
    return {"seal_sha256": seal_digest, **summarize(panels)}


def summarize(pairs):
    if len(pairs) != 2:
        raise ValueError("Two independent trials required")
    receipts = [evaluate(p, d, sealed=True) for p, d in pairs]
    for key in ("input_sha256", "truth_sha256"):
        if len({r[key] for r in receipts}) != 2:
            raise ValueError("Duplicate trial")
    if any(r["purpose"] != "qualification" for r in receipts):
        raise ValueError("Development results cannot qualify")
    if any(receipts[0][k] != receipts[1][k] for k in ("representation", "code")):
        raise ValueError("Frozen policy mismatch")
    passed = {role: all(r["improved"][role] for r in receipts) for role in ROLES}
    return {"passed": passed, "qualified": all(passed.values()), "trials": receipts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cli = parser.add_subparsers(dest="command", required=True)
    start = cli.add_parser("prepare")
    start.add_argument("panel", type=Path)
    start.add_argument("dest", type=Path)
    start.add_argument(
        "--representation",
        choices=("raw", "residual", "distance", "keys", "pairs", "examples"),
        default="raw",
    )
    start.add_argument("--purpose", choices=("development", "qualification"), default="development")
    predict = cli.add_parser("predict")
    predict.add_argument("dest", type=Path)
    predict.add_argument("role", choices=ROLES)
    predict.add_argument("runtime", type=Path)
    predict.add_argument("--cpu", action="store_true", help="Disable Metal for DeepSeek")
    inspect = cli.add_parser("evaluate")
    inspect.add_argument("panel", type=Path)
    inspect.add_argument("dest", type=Path)
    predict.add_argument("--seal")
    freeze = cli.add_parser("seal")
    freeze.add_argument("folder", type=Path)
    freeze.add_argument(
        "--representation",
        choices=("raw", "residual", "distance", "keys", "pairs", "examples"),
        required=True,
    )
    freeze.add_argument("--cpu", action="store_true")
    check = cli.add_parser("qualify")
    check.add_argument("folder", type=Path)
    check.add_argument("--seal", required=True)
    args = parser.parse_args()
    if args.command == "seal":
        print(seal(args.folder, args.representation, not args.cpu))
    elif args.command == "prepare":
        result = prepare(args.panel, args.dest, args.representation, args.purpose)
        print(digest(result))
    elif args.command == "predict":
        result = run(args.dest, args.role, args.runtime, not args.cpu, args.seal)
        print(json.dumps({"role": args.role, "wall_s": result["wall_s"], "sha256": digest(result)}))
    elif args.command == "evaluate":
        print(json.dumps(evaluate(args.panel, args.dest), indent=2))
    else:
        result = confirm(args.folder, args.seal)
        print(json.dumps(result, indent=2))
        return 0 if result["qualified"] else 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
