"""Offline sample schedule search. No renderer or runtime integration.

Use model = fit(rows), json.dumps(model, allow_nan=False), then
choose(json.loads(payload), context). Context needs the baseline 'reference'
and the three fields below. Diagnostics can be dropped for deployment.
benchmark(rows) separately refits the entire search for each held-out scene.

Each scene/context must have a passing reference. Supply comparable end-to-end
wall times on one device, resolution and workload. Repeats estimate the mean
cost of one take, but even one bad repeat vetoes that option. Each scene/context
contributes once. Search costs and retries are outside this objective.

Two distinct scenes and 20% headroom are conservative screening heuristics,
not confidence bounds. Timing noise, correlated scenes and selection on small
samples can all mislead. Recheck new takes and review the images. Even a
perfect comparison can reproduce a poor reference.
"""

from collections import defaultdict
from itertools import combinations
from math import fsum, isfinite
from statistics import fmean

_FIELDS = ("family", "assets", "moving_light")
_KEYS = ("reference", *_FIELDS)
_METRICS = ("max_luma_mae", "max_rgb_mae", "min_ssim", "max_temporal_mae", "max_tile_mae")
_VERSION = "take-search-v1"
_MIN_SCENES = 2
_BUDGET = 0.8


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _label(value):
    return isinstance(value, str) and bool(value.strip())


def _context(row):
    if type(row.get("reference")) is not int or row["reference"] < 1:
        raise ValueError("Expected a positive integer reference")
    if not _label(row.get("family")) or not _label(row.get("assets")):
        return None
    if type(row.get("moving_light")) is not bool:
        return None
    return {key: row[key] for key in _KEYS}


def _budget_used(metrics):
    """Fraction of the recorded compare() limits consumed by the worst check."""
    limits = metrics.get("thresholds")
    if not isinstance(limits, dict) or set(limits) != set(_METRICS):
        return None
    ratios = []
    for name in _METRICS:
        value, limit = metrics.get(name), limits[name]
        if not _number(value) or not _number(limit):
            return None
        if name == "min_ssim":
            floor = metrics.get("min_block_ssim")
            if not _number(floor) or floor > 1 or value > 1:
                return None
            value = min(value, floor)
            value, limit = 1 - value, 1 - limit
        if value < 0 or limit <= 0:
            return None
        ratios.append(value / limit)
    peak = max(ratios)
    return peak if isfinite(peak) else None


def _assess(row):
    if row["family"] == "kinetic":
        physics = row.get("physics")
        if not isinstance(physics, dict) or physics.get("status") != "pass":
            return "failed", None
    if row["samples"] == row["reference"]:
        return ("passed" if row["passed"] else "failed"), None
    metrics = row.get("metrics")
    if not isinstance(metrics, dict):
        return ("invalid_metrics" if row["passed"] else "failed"), None
    ratio = _budget_used(metrics)
    if (
        not row["passed"]
        or metrics.get("passed") is False
        or metrics.get("defects")
        or metrics.get("protocol_passed") is not True
    ):
        return "failed", ratio
    if metrics.get("passed") is not True or ratio is None:
        return "invalid_metrics", None
    return ("margin" if ratio > _BUDGET else "passed"), ratio


def _prepare(rows):
    """Index by context, scene and sample count. Collapse only true repeats."""
    grouped = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in rows:
        context = _context(row)
        if context is None or not _label(row.get("scene")):
            raise ValueError("Expected scene, family, assets and a boolean moving_light")
        if type(row.get("samples")) is not int or row["samples"] < 1:
            raise ValueError("Expected a positive integer samples count")
        if type(row.get("passed")) is not bool:
            raise ValueError("Expected a boolean passed")
        if not _number(row.get("wall_s")) or row["wall_s"] <= 0:
            raise ValueError("Expected positive finite wall_s")
        grouped[tuple(context.values())][row["scene"]][row["samples"]].append(row)

    data = {}
    for key, scenes in sorted(grouped.items()):
        data[key] = {}
        for scene, options in sorted(scenes.items()):
            takes = {}
            for samples, repeats in options.items():
                checks = [_assess(row) for row in repeats]
                takes[samples] = {
                    "wall_s": fmean(row["wall_s"] for row in repeats),
                    "issues": sorted({status for status, _ in checks if status != "passed"}),
                    "worst_ratio": max((r for _, r in checks if r is not None), default=None),
                }
            if key[0] not in takes or takes[key[0]]["issues"]:
                raise ValueError(f"Missing or failed reference for {scene!r} at {key!r}")
            data[key][scene] = takes
    return data


def _options(scenes, reference):
    """A count may compete only if measured and safe on every scene in this context."""
    for samples in sorted(set().union(*scenes.values())):
        observed = [takes[samples] for takes in scenes.values() if samples in takes]
        issues = {
            scene: takes[samples]["issues"] if samples in takes else ["missing"]
            for scene, takes in scenes.items()
            if samples not in takes or takes[samples]["issues"]
        }
        reasons = set().union(*issues.values())
        if samples != reference and len(scenes) < _MIN_SCENES:
            reasons.add("low_support")
        ratios = [take["worst_ratio"] for take in observed if take["worst_ratio"] is not None]
        yield {
            "samples": samples,
            "support": len(observed),
            "wall_s": fsum(t["wall_s"] for t in observed) if "missing" not in reasons else None,
            "worst_ratio": max(ratios, default=None),
            "rejected": sorted(reasons),
            "issues_by_scene": issues,
        }


def _search(costs, fixed):
    """Enumerate every subset of predictors, always conditioning on reference.

    Within a partition the buckets are independent. Intersect their feasible
    counts, then minimize summed wall time in each bucket. All three predictors
    together attain the exact-context optimum, so compression costs no time.
    """
    trials = []
    for size in range(len(_FIELDS) + 1):
        for fields in combinations(_FIELDS, size):
            indices = [0, *(_KEYS.index(field) for field in fields)]
            buckets = defaultdict(list)
            for key in costs:
                buckets[tuple(key[i] for i in indices)].append(key)
            rules, times = [], list(fixed)
            for values, keys in buckets.items():
                reference = values[0]
                common = set.intersection(*(set(costs[k]) for k in keys))
                # Prefer reference on ties, then more samples.
                samples = min(
                    common,
                    key=lambda n: (fsum(costs[k][n] for k in keys), n != reference, -n),
                )
                times.extend(costs[k][samples] for k in keys)
                if samples != reference:
                    when = dict(zip(("reference", *fields), values, strict=True))
                    rules.append({"when": when, "samples": samples})
            trials.append((fsum(times), len(rules), fields, rules))
    trials.sort(key=lambda t: (t[0], t[1], len(t[2])))
    trace = [
        {"wall_s": wall, "rules": count, "fields": list(fields)}
        for wall, count, fields, _ in trials
    ]
    return trials[0][3], trace


def _fit(data):
    costs, support, diagnostics = {}, [], []
    baseline, fixed = [], []
    for key, scenes in data.items():
        context = dict(zip(_KEYS, key, strict=True))
        options = list(_options(scenes, context["reference"]))
        feasible = {o["samples"]: o["wall_s"] for o in options if not o["rejected"]}
        baseline.append(feasible[context["reference"]])
        if len(scenes) >= _MIN_SCENES:
            support.append(context)
            costs[key] = feasible
        else:
            # The exact support guard forces this choice even for a constant rule.
            fixed.append(feasible[context["reference"]])
        diagnostics.append({"context": context, "scenes": len(scenes), "options": options})
    rules, trace = _search(costs, fixed)
    model = {
        "version": _VERSION,
        "min_scenes": _MIN_SCENES,
        "max_budget_fraction": _BUDGET,
        "support": support,
        "rules": rules,
        "diagnostics": {
            "scenes": len({scene for scenes in data.values() for scene in scenes}),
            "reference_wall_s": fsum(baseline),
            "selected_wall_s": trace[0]["wall_s"],
            "search": trace,
            "contexts": diagnostics,
        },
    }
    for item in diagnostics:
        item["selected"] = choose(model, item["context"])
    return model


def fit(rows) -> dict:
    """Return a deterministic JSON model with in-sample diagnostics.

    Supply scene, family and assets strings, boolean moving_light and passed,
    positive integer samples and reference, positive wall_s, and the unmodified
    compare() dict in metrics for alternatives. The search trace ranks feature
    subsets by total seconds, then rule and feature counts. Each rule also
    checks reference. Only observed counts can win.
    """
    return _fit(_prepare(rows))


def choose(model, context) -> int:
    """Use only pre-take features. Unknown or incomplete contexts keep their reference."""
    if model.get("version") != _VERSION:
        raise ValueError("Unknown take search model version")
    key = _context(context)
    if key is not None and key in model["support"]:
        for rule in model["rules"]:
            if all(key[field] == value for field, value in rule["when"].items()):
                return rule["samples"]
    return context["reference"]


def benchmark(rows) -> dict:
    """Leave one scene out across *all* contexts, including failed observations.

    Never replace a held-out failure or missing measurement with a reference.
    Only report speedup for complete, safe folds with some non-reference use.
    """
    data = _prepare(rows)
    scenes = sorted({scene for group in data.values() for scene in group})
    decisions = []
    for scene in scenes:
        train = {}
        for key, group in data.items():
            others = {name: takes for name, takes in group.items() if name != scene}
            if others:
                train[key] = others
        model = _fit(train)
        for key, group in data.items():
            if scene not in group:
                continue
            context = dict(zip(_KEYS, key, strict=True))
            samples = choose(model, context)
            takes = group[scene]
            take = takes.get(samples)
            decisions.append(
                {
                    "scene": scene,
                    **context,
                    "train_support": len(group) - 1,
                    "samples": samples,
                    "reference_wall_s": takes[key[0]]["wall_s"],
                    "wall_s": take["wall_s"] if take else None,
                    "issues": take["issues"] if take else ["missing"],
                }
            )

    baseline = fsum(d["reference_wall_s"] for d in decisions)
    missing = sum("missing" in d["issues"] for d in decisions)
    selected = None if missing else fsum(d["wall_s"] for d in decisions)
    changed = sum(d["samples"] != d["reference"] for d in decisions)
    rejected = sum(bool(d["issues"]) for d in decisions)
    return {
        "scenes": len(scenes),
        "decisions": decisions,
        "non_reference": changed,
        "fallbacks": len(decisions) - changed,
        "missing": missing,
        "failed": sum("failed" in d["issues"] for d in decisions),
        "margin_violations": sum("margin" in d["issues"] for d in decisions),
        "invalid_metrics": sum("invalid_metrics" in d["issues"] for d in decisions),
        "reference_wall_s": baseline,
        "selected_wall_s": selected,
        "speedup": baseline / selected if changed and not rejected else None,
    }
