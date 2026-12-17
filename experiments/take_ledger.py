"""Post-run accounting from immutable public trial receipts and blinded votes."""

import argparse
import hashlib
import json
import math
from pathlib import Path


def seconds(t, *, zero=False):
    if type(t) not in (int, float) or not math.isfinite(t) or t < 0 or (not zero and t == 0):
        raise ValueError("Invalid or missing elapsed duration")
    return t


def read(path):
    return json.loads(path.read_text())


def accepted(row, votes, count):
    """No majority rule. An omitted field or an inconclusive assessment vetoes credit."""
    if row.get("status") != "awaiting review" or not votes or len(votes) != 2:
        return False
    if not (
        row.get("project")
        and row.get("movie")
        and row.get("human_edits") == 0
        and row.get("verified", {}).get("checked") == 96
        and row.get("timing", {}).get("exit") == 0
        and all(
            row.get(key, {}).get("passed") is True and row[key].get("frames") == 96
            for key in ("pixels", "timeline", "audit")
        )
    ):
        return False
    return count > 0 and all(
        all(vote.get(k) is True for k in ("all96", "technical", "realism", "accept"))
        and len(vote.get("criteria", [])) == count
        and all(v is True for v in vote["criteria"])
        and bool(vote.get("why"))
        for vote in votes
    )


def batch(root, name, modes, replay_s):
    panel = root / ("optics.json" if name == "optics" else "general.json")
    tasks = read(panel)
    data = read(root / (name + "-runs.json"))
    if data["sources"]["panel"] != hashlib.sha256(panel.read_bytes()).hexdigest():
        raise ValueError("Panel does not match receipts")
    rows = data["results"]
    cases = {r["id"]: r for r in tasks}
    expected = {
        f"{k}-{a}-{mode}" for k in cases for a in ("procedural", "hybrid") for mode in modes
    }
    physical = {k: r for k, r in rows.items() if "same_as" not in r}
    if (
        len(cases) != len(tasks)
        or len(physical) != data["physical_runs"]
        or set(rows) != expected
        or len(rows) != data["policy_runs"]
    ):
        raise ValueError("Unexpected attempts")
    reviews = read(root / (name + "-review.json"))
    lookup = {}
    for group in reviews.values():
        if seconds(group["combined_upper_s"]) < math.ceil(
            seconds(group["preparation_s"])
        ) + seconds(group["blind_review_s"]):
            raise ValueError("Undercharged review")
        for k in group["assessments"]:
            if k in lookup or k not in physical or k.split("-")[0] != group["brief"]:
                raise ValueError("Invalid review mapping")
            lookup[k] = group
    passed = {}
    for k, r in rows.items():
        source = r.get("same_as", k)
        if source not in physical or k.rsplit("-", 1)[0] != source.rsplit("-", 1)[0]:
            raise ValueError("Invalid alias")
        r = physical[source]
        votes = lookup.get(source, {}).get("assessments", {}).get(source)
        if r["status"] == "awaiting review" and not votes:
            raise ValueError("Unreviewed take")
        passed[k] = accepted(r, votes, len(cases[k.split("-")[0]]["requirements"]))
    by_asset = {
        asset: math.fsum(
            seconds(r["timing"]["wall_s"]) for k, r in physical.items() if k.split("-")[1] == asset
        )
        for asset in ("procedural", "hybrid")
    }
    total = seconds(data["timing"]["wall_s"])
    overhead = total - sum(by_asset.values())
    if overhead < -1e-6:
        raise ValueError("Negative overhead")
    summary = {
        "controller_s": total,
        "machine_s": by_asset,
        "shared_s": max(seconds(data["timing"]["setup_s"], zero=True), overhead),
        "replay_upper_s": seconds(replay_s),
        "review_upper_s": sum(g["combined_upper_s"] for g in reviews.values()),
        "attempts": len(physical),
        "aliases": len(rows) - len(physical),
        "verified_frames": sum(r.get("verified", {}).get("checked", 0) for r in physical.values()),
        "successes": {
            mode: sorted(
                {k.split("-")[0] for k, v in passed.items() if v and k.endswith("-" + mode)}
            )
            for mode in modes
        },
        "accepted_attempts": sorted(k for k, v in passed.items() if v),
    }
    return summary, passed, physical, lookup


def optical_pair(root, stem, candidate, summary, passed, rows, groups, budget):
    direct = stem + "-direct"
    delivered = stem + "-" + candidate
    arms = [direct, stem + "-bilinear", delivered]
    costs = {k: seconds(rows[k]["timing"]["wall_s"]) for k in arms}
    base = {"machine_s": costs}
    if not all(rows[k]["status"] == "awaiting review" for k in arms):
        return {**base, "eligible": False}
    group = groups[direct]
    if not all(groups[k] is group for k in arms):
        raise ValueError("Split blind group")
    comparable = [
        p["decisions"] for p in group["comparable"] if set(p["pair"]) == {direct, delivered}
    ]
    parity = (
        len(comparable) == 1 and len(comparable[0]) == 2 and all(d is True for d in comparable[0])
    )
    result = read(root / (stem + "-comparison.json"))
    spent = seconds(budget["comparison_upper_s"][stem])
    if spent < seconds(result["verification_s"]):
        raise ValueError("Undercharged verification")
    verified = passed[direct] and passed[delivered]
    score = result[candidate]
    if result["pixel_match"] is not score["passed"] or score["frames"] != 96:
        raise ValueError("Incomplete pixel decision")
    pixel_match = score["passed"] is True
    transfer = verified and result["objective_transfer"] is True
    attributable = transfer and result["incremental_kernel_gain"] is True
    review = group["combined_upper_s"]
    full = costs[direct] + review
    candidate_time = (
        costs[delivered] + review + spent + summary["shared_s"] + summary["replay_upper_s"]
    )
    qualified = verified and parity and pixel_match
    saved = full - candidate_time
    return {
        **base,
        "eligible": True,
        "both_accepted": verified,
        "comparable": parity,
        "pixel_match": pixel_match,
        "transfer": transfer,
        "kernel_transfer": attributable,
        "review_upper_s": review,
        "verification_upper_s": spent,
        "charged_reference_s": full,
        "charged_candidate_s": candidate_time,
        "matched_ratio": full / candidate_time if qualified else None,
        "search_payback_uses": math.ceil(seconds(budget["search_s"]) / saved)
        if qualified and saved > 0
        else None,
    }


def collect(root, *, optics_only=False):
    budget = read(root / "costs.json")
    candidate = budget["candidate"]
    if candidate not in ("adaptive", "aperture"):
        raise ValueError("Unknown method")
    general = previous = None
    if not optics_only:
        previous = batch(root, "previous", ["on"], budget["replay_upper_s"]["previous"])[0]
        general = batch(root, "general", ["off", "on"], budget["replay_upper_s"]["general"])[0]
    optics, passed, rows, groups = batch(
        root, "optics", ["direct", "bilinear", candidate], budget["replay_upper_s"]["optics"]
    )
    stems = sorted({k.rsplit("-", 1)[0] for k in rows})
    paired = {
        k: optical_pair(root, k, candidate, optics, passed, rows, groups, budget) for k in stems
    }
    ids = None if optics_only else general["successes"]["on"]

    def count(check):
        return sorted({k.split("-")[0] for k, p in paired.items() if check(p)})

    return {
        "coverage": ids,
        "groups": None
        if optics_only
        else sorted({r["group"] for r in read(root / "general.json") if r["id"] in ids}),
        "transfer": count(lambda p: p.get("transfer")),
        "kernel_transfer": count(lambda p: p.get("kernel_transfer")),
        "matched": {
            str(n): count(lambda p, n=n: (p.get("matched_ratio") or 0) >= n) for n in [2, 10, 100]
        },
        "previous": previous,
        "general": general,
        "optics": optics,
        "pairs": paired,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    parser.add_argument(
        "--optics-only", action="store_true", help="Leave general coverage explicitly unmeasured"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            collect(args.receipts, optics_only=args.optics_only),
            allow_nan=False,
            indent=2,
            sort_keys=True,
        )
    )
