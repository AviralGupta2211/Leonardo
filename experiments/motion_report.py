"""Check published aggregate claims without exposing private fixtures or responses."""

import argparse
import json
import re
from pathlib import Path

from . import motion_trial as trial


def require(value, message):
    if not value:
        raise ValueError(message)


def check(report, commitment):
    require(
        re.fullmatch(r"[0-9a-f]{64}", commitment) and report["seal_sha256"] == commitment,
        "Bad commitment",
    )
    panels = report["trials"]
    require(len(panels) == 2, "Expected two independent panels")
    for field in ("input_sha256", "truth_sha256", "job_sha256"):
        require(len({p[field] for p in panels}) == 2, "Repeated panel")
    for p in panels:
        require(p["code"] == trial.sources(), "Frozen sources differ")
        require(
            p["purpose"] == "qualification" and p["representation"] == "examples",
            "Unexpected policy",
        )
        require(set(p["roles"]) == set(trial.ROLES), "Missing contributor")
        for role, r in p["roles"].items():
            require(set(r) == set(trial.MEASUREMENTS), "Unexpected fields")
            require(r["role"] == role and r["job_sha256"] == p["job_sha256"], "Detached receipt")
            expected = (
                trial.KIMI_WEIGHTS if role == "kimi" else {trial.deep.MODEL: trial.deep.MODEL_SHA}
            )
            device = "mlx-metal" if role == "kimi" else "llama.cpp-Metal"
            require(
                r["weights"] == expected
                and r["backend"] == device
                and r["device_requested"] == "Metal",
                "Runtime mismatch",
            )
            require(
                all(
                    trial.positive(r[k])
                    for k in ("wall_s", "worker_s", "verify_s", "cpu_s", "child_peak_rss_bytes")
                ),
                "Invalid cost",
            )
            require(
                r["worker_s"] + r["verify_s"] <= r["wall_s"] + 0.01
                and r["wall_s"] <= trial.TIME_LIMIT,
                "Duration mismatch",
            )
            require(
                trial.positive(r["mlx_peak_GiB"]) if role == "kimi" else r["mlx_peak_GiB"] is None,
                "Invalid MLX receipt",
            )
        scores = p["summary"]
        require(
            set(scores)
            == {
                "baseline",
                "suspected",
                "geometric",
                "camera_geometric",
                "deepseek",
                "kimi",
                "both",
                "deepseek_only",
                "kimi_only",
            },
            "Missing controls",
        )
        for s in scores.values():
            require(
                0 <= s["successful_repairs"] <= 8 and 0 <= s["exact_bad_localizations"] <= 8,
                "Invalid score",
            )
            require(
                all(type(n) in (int, float) and n >= 0 for n in s.values()), "Invalid aggregate"
            )
        require(trial.judge(scores) == p["improved"], "Changed verdict")
    result = {k: all(p["improved"][k] for p in panels) for k in trial.ROLES}
    require(
        result == report["passed"] and all(result.values()) == report["qualified"],
        "Incorrect joint verdict",
    )
    return result


def input_signatures(folder, report):
    """Reconstruct ordered request digests from pre-inference jobs alone."""
    result = []
    for (_, dest), p in zip(trial.campaign_paths(folder), report["trials"], strict=True):
        job = trial.check_job(dest)
        require(trial.digest(job) == p["job_sha256"], "Different pre-inference job")
        roles = {}
        for role in trial.ROLES:
            reqs = trial.make_requests(dest, job, role)
            require(len(reqs) == 60, "Incomplete prompts")
            roles[role] = trial.digest([trial.signature(r) for r in reqs])
        result.append(roles)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--seal", required=True)
    cli.add_argument("--jobs", type=Path)
    args = cli.parse_args()
    report = trial.read(args.report)
    verdict = check(report, args.seal)
    if args.jobs:
        expected = trial.read(args.report.with_name("requests.json"))
        require(input_signatures(args.jobs, report) == expected, "Different model inputs")
    print(json.dumps(verdict))


if __name__ == "__main__":
    main()
