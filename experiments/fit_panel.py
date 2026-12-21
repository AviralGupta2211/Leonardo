"""Run the same search on an authored scanner and three independent .fit briefs."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

from leonardo import assembly, fitting, swept
from leonardo.mount_repair import suggest

ROOT = Path(__file__).resolve().parent


def save(path, data):
    payload = (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    with path.open("xb") as out:
        out.write(payload)
    return hashlib.sha256(payload).hexdigest()


def panel(dest):
    dest.mkdir()
    files = {
        m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
        for m in (fitting, swept, assembly)
    }
    scanner = (ROOT / "mounts/scanner.fit").read_bytes()
    inputs = {"scanner": scanner, "incoming": scanner + (ROOT / "mounts/add.fit").read_bytes()}
    for i in range(1, 4):
        inputs[f"transfer{i}"] = (ROOT / f"transfer/{i:02d}.fit").read_bytes()
    records = {}
    for name, payload in inputs.items():
        start = perf_counter()
        try:
            row = fitting.solve(payload.decode("utf-8"))
        except ValueError as exc:
            row = {"status": "invalid", "error": str(exc), "plan": None}
        row["wall_s"] = perf_counter() - start
        row["source_sha256"] = hashlib.sha256(payload).hexdigest()
        plan = row.pop("plan")
        if plan is not None:
            row["plan_sha256"] = save(dest / f"{name}.json", plan)
        records[name] = row
    incoming = json.loads((dest / "incoming.json").read_text())
    for name, finish in (("conflict", "brass"), ("expected", "ivory")):
        next(p for p in incoming["parts"] if p["id"] == "bridge")["finish"] = finish
        save(dest / f"{name}.json", incoming)
    save(dest / "decisions.json", {"sources": files, "runs": records})
    return records


def alternatives(dest):
    # Proposals live separately from the frozen runs, even if exactly one works.
    reports = {}
    for name, record in json.loads((dest / "decisions.json").read_text())["runs"].items():
        if record["status"] != "infeasible" or not name.startswith("transfer"):
            continue
        brief = (ROOT / f"transfer/0{name[-1]}.fit").read_text()
        start = perf_counter()
        report = suggest(brief)
        report["wall_s"] = perf_counter() - start
        options = report["options"]
        if report["status"] == "proposal" and len(options) == 1:
            proposal = options[0]
            with (dest / f"{name}-proposed.fit").open("x") as output:
                output.write(proposal["text"])
            report["plan_sha256"] = save(dest / f"{name}-proposed.json", proposal["result"]["plan"])
        reports[name] = report
    save(dest / "alternatives.json", reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    for name, row in panel(parser.parse_args().dest).items():
        print(name, row["status"], row.get("error", ""), row.get("attempts"), row.get("rejections"))
    alternatives(parser.parse_args().dest)
