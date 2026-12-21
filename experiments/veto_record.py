"""Evaluate shadow-query policies on Forge. Count with separate instrumented runs."""

from hashlib import sha256

from . import quota_record, relay_run, relay_shader, signal_record, veto_shader
from .alloy_transfer import build
from .halo_run import write
from .lathe_schema import require

BUDGETS = ("rapid", "fine")
VARIANTS = veto_shader.VARIANTS


def check_counts(counts, size, samples, mode):
    pixels = size[0] * size[1]
    limits = veto_shader.count_limits(samples, mode)
    require(set(counts) == set(limits), "Unexpected counters")
    for field, limit in limits.items():
        require(type(counts[field]) is int and 0 <= counts[field] <= pixels * limit, "Out of range")
    require(counts["shadow"] <= counts["eligible"], "Impossible shadow count")
    require(counts["closest"] >= samples * pixels, "Missing primary rays")


def snapshot(table):
    shadow = veto_shader.SHADOW.read_bytes()
    programs, expected = {}, {}
    for budget in BUDGETS:
        kernel = quota_record.BUDGETS[budget][-1]
        data = relay_shader.source(table, kernel)
        for variant in VARIANTS:
            beauty = veto_shader.source(data, variant, shadow=shadow)
            pair = (beauty, veto_shader.instrument_program(beauty))
            programs[data, variant] = pair
            expected[f"{kernel}-{variant}.metal"] = tuple(sha256(s).hexdigest() for s in pair)
    return programs, expected


def instrument(base, table, finish, dest, execute, programs):
    if execute:
        dest.mkdir()
    signal_record.kernels(table, dest, BUDGETS, VARIANTS, lambda d, v: programs[d, v][1], execute)
    records = {}
    for case in signal_record.schedules(BUDGETS, VARIANTS):
        args = quota_record.arguments(base, finish, dest, *case)
        args.iterations = 0
        if execute:
            relay_run.run(args)
        receipt = quota_record.verify(args)
        rows = []
        for frame, row in zip(quota_record.FRAMES, receipt["writes"], strict=True):
            pixels = quota_record.pinned(args.dest / f"frame_{frame:04d}.png", row["sha256"])
            counts = veto_shader.totals(pixels.tobytes())
            check_counts(counts, pixels.size, args.samples, args.mode)
            rows.append({"frame": frame, **counts})
        records[args.dest.name] = {
            "counts": rows,
            "code": receipt["code"],
            "triangles": receipt["triangles"],
            "sha256": [r["sha256"] for r in receipt["writes"]],
            "device": receipt["device"],
            "project": receipt["project"],
        }
    return records


def validate(results, counters, expected):
    for row in results:
        name = row["name"]
        control = name.rsplit("-", 1)[0] + "-identity"
        actual = counters[name]
        budget, _, variant = name.split("-")
        filename = f"{quota_record.BUDGETS[budget][-1]}-{variant}.metal"
        beauty, counter = expected[filename]
        require(
            row["code"][filename] == beauty
            and actual["code"] == {**row["code"], filename: counter}
            and row["triangles"] == actual["triangles"],
            "Different diagnostic code or scene",
        )
        require(
            row["device"] == actual["device"] and row["project"] == actual["project"],
            "Different diagnostic inputs",
        )
        for frame, reference in zip(actual["counts"], counters[control]["counts"], strict=True):
            for key in ("frame", "eligible", "closest"):
                require(frame[key] == reference[key], "Modified path proposals")
            require(reference["shadow"] == reference["eligible"], "Invalid baseline")
        row["diagnostic"] = {
            **{k: v for k, v in actual.items() if k not in ("code", "triangles")},
            "shader": counter,
        }


def study(base, alloy, finish, dest, execute):
    if execute:
        dest.mkdir()
    table = build(alloy)
    programs, expected = snapshot(table)
    result = signal_record.profile(
        base,
        alloy,
        finish,
        dest / "beauty",
        execute,
        BUDGETS,
        VARIANTS,
        lambda d, v: programs[d, v][0],
    )
    counters = instrument(base, table, finish, dest / "counts", execute, programs)
    validate(result["results"], counters, expected)
    require(snapshot(build(alloy))[1] == expected, "Changed shader family")
    return result


if __name__ == "__main__":
    a = signal_record.arguments(__doc__)
    write(a.output, study(a.base, a.alloy, a.finish, a.dest, a.render))
