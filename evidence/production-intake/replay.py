"""Recheck the frozen production intake with Python 3.11. All inputs are local data."""

import argparse
import hashlib
import json
import re
import sys
import tomllib
from collections import defaultdict
from pathlib import Path

# Independent of snapshot.json. SHA-256 of the original dataset, ordered inventory,
# concatenated OSV replies and [entries, exact entries] per manifest, as compact JSON.
INTAKE = "16ac439695ff9a153581272aceed1eaf449fb860ba0db0190c4b599bad2939b3"
SNAPSHOT = Path(__file__).with_name("snapshot.json")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def extract(path, text):
    """Yield one exact query or None per entry, including duplicate installations."""
    if path == "uv.lock":
        for item in tomllib.loads(text)["package"]:
            source = item["source"].get("registry", "").rstrip("/")
            yield (
                ("PyPI", item["name"], item["version"])
                if source == "https://pypi.org/simple"
                else None
            )
    elif path.endswith("/package-lock.json"):
        for key, item in json.loads(text)["packages"].items():
            if not key:
                continue
            if item.get("resolved", "").startswith("https://registry.npmjs.org/") and item.get(
                "version"
            ):
                yield "npm", item.get("name") or key.rsplit("node_modules/", 1)[-1], item["version"]
            else:
                yield None
    elif path == "bun.lock":
        # The pinned Bun JSON has trailing commas and workspace-only rows.
        for item in json.loads(re.sub(r",(?=\s*[\]}])", "", text))["packages"].values():
            match = re.fullmatch(r"(.+)@(\d+\.\d+\.\d+[-+.a-zA-Z0-9]*)", item[0])
            yield ("npm", *match.groups()) if match and item[1:2] == [""] else None
    else:
        require(re.fullmatch(r"requirements[.\w-]*\.txt", path), "unknown manifest")
        for line in text.splitlines():
            if pin := line.partition("#")[0].strip():
                match = re.fullmatch(r"([\w.-]+)\s*==\s*([\w.-]+)", pin)
                yield ("PyPI", *match.groups()) if match else None


def rebuild(root):
    """Parse metadata only. Never import the collector or resolve a package."""

    def read(name):
        return json.loads((root / name).read_bytes())

    data = read("dataset.json")
    manifests = read("manifests.json")
    require(len(data["projects"]) == 12 and len(manifests) == 13, "wrong scope")
    require(
        set(root.glob("lock-*.data")) == {root / f"lock-{i}.data" for i in range(13)}, "lock set"
    )
    refs = defaultdict(set)
    counts = []
    for i, (m, record) in enumerate(zip(manifests, data["manifests"], strict=True)):
        name, path, size, blob = record
        project = next(j for j, p in enumerate(data["projects"]) if p["name"] == name)
        expected = {"i": project, "p": path, "bytes": size, "blob": blob}
        require(compact(m) == compact(expected), "manifest join")
        raw = (root / f"lock-{i}.data").read_bytes()
        git_blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        require(len(raw) == size and git_blob == blob, f"lock {i} size or Git blob")
        entries = list(extract(path, raw.decode()))
        counts.append([len(entries), len(entries) - entries.count(None)])
        for ecosystem, package, version in filter(None, entries):
            package = package.lower()
            if ecosystem == "PyPI":
                package = re.sub(r"[-_.]+", "-", package)
            refs[ecosystem, package, version].add(i)

    queries = [[*key, sorted(ids)] for key, ids in sorted(refs.items())]
    require(compact(queries) == compact(read("inventory.json")), "ordered query inventory")
    batches = [root / f"batch-{start:04d}.json" for start in range(0, len(queries), 250)]
    require(sorted(root.glob("batch*.json")) == batches, "OSV batch set")
    replies = []
    for path in batches:
        batch = read(path.name)
        size = min(250, len(queries) - len(replies))
        require(isinstance(batch, list) and len(batch) == size, "OSV batch length")
        replies.extend(batch)
    return freeze(data, queries, replies, counts)


def freeze(data, queries, replies, counts):
    digest = hashlib.sha256(compact([data, queries, replies, counts]).encode()).hexdigest()
    require(digest == INTAKE, "frozen provenance, coverage, queries or OSV results changed")
    projects = data["projects"]
    names = [p["name"] for p in projects]
    manifests = []
    for (name, path, size, blob), (total, exact) in zip(data["manifests"], counts, strict=True):
        manifests.append(
            {
                "project": names.index(name),
                "path": path,
                "bytes": size,
                "git_blob": blob,
                "entries": total,
                "exact_entries": exact,
            }
        )

    packages, modified = [], {}
    for query, reply in zip(queries, replies, strict=True):
        ids = []
        for item in reply.get("vulns", []):
            key, stamp = item["id"], item["modified"]
            require(modified.setdefault(key, stamp) == stamp, "inconsistent OSV modification")
            ids.append(key)
        packages.append([*query, ids])
    return {
        "date": data["date"],
        "source": data["source"],
        "index_base": 0,
        "projects": projects,
        "manifests": manifests,
        "package_columns": ["ecosystem", "name", "version", "manifest_indices", "osv_ids"],
        "packages": packages,
        "osv_modified": sorted(modified.items()),
    }


def encode(doc):
    # One record per line keeps a changed package reviewable.
    fields = []
    for key, value in doc.items():
        if key in {"projects", "manifests", "packages", "osv_modified"}:
            text = "[\n    " + ",\n    ".join(map(compact, value)) + "\n  ]"
        else:
            text = compact(value)
        fields.append(f'  "{key}": {text}')
    return ("{\n" + ",\n".join(fields) + "\n}\n").encode()


def verify(raw):
    doc = json.loads(raw)
    projects, manifests = doc["projects"], doc["manifests"]
    data = {"date": doc["date"], "source": doc["source"], "projects": projects, "manifests": []}
    counts, queries, replies = [], [], []
    for m in manifests:
        name = projects[m["project"]]["name"]
        data["manifests"].append([name, m["path"], m["bytes"], m["git_blob"]])
        counts.append([m["entries"], m["exact_entries"]])
    stamps = dict(doc["osv_modified"])
    for *query, ids in doc["packages"]:
        queries.append(query)
        replies.append({"vulns": [{"id": k, "modified": stamps[k]} for k in ids]} if ids else {})
    expected = freeze(data, queries, replies, counts)
    require(encode(expected) == raw, "noncanonical or extra snapshot data")
    return expected


def summarize(doc):
    projects, manifests, packages = doc["projects"], doc["manifests"], doc["packages"]
    keys = [row[:3] for row in packages]
    require(keys == sorted(keys) and len(set(map(tuple, keys))) == len(keys), "query keys")
    by_manifest = [set() for _ in manifests]
    by_project = [set() for _ in projects]
    by_ecosystem = defaultdict(set)
    for k, (ecosystem, _, _, refs, ids) in enumerate(packages):
        require(refs and refs == sorted(set(refs)) and len(ids) == len(set(ids)), "join")
        by_ecosystem[ecosystem].add(k)
        for i in refs:
            by_manifest[i].add(k)
            by_project[manifests[i]["project"]].add(k)
    for m, indices in zip(manifests, by_manifest, strict=True):
        require(len(indices) <= m["exact_entries"] <= m["entries"], "manifest coverage")

    def stats(indices):
        hits = [packages[i][4] for i in indices if packages[i][4]]
        return {
            "keys": len(indices),
            "matched": len(hits),
            "pairs": sum(map(len, hits)),
            "ids": len(set().union(*hits)),
        }

    total = stats(range(len(packages)))
    require(total == {"keys": 2978, "matched": 133, "pairs": 810, "ids": 648}, "OSV totals")
    return {
        "projects": len(projects),
        "repository_advisories": sum(len(p["repository_advisories"]) for p in projects),
        "manifests": len(manifests),
        "manifest_bytes": sum(m["bytes"] for m in manifests),
        "entries": sum(m["entries"] for m in manifests),
        "exact_entries": sum(m["exact_entries"] for m in manifests),
        "manifests_with_keys": sum(map(bool, by_manifest)),
        "projects_with_keys": sum(map(bool, by_project)),
        "manifest_keys": sum(map(len, by_manifest)),
        "project_keys": sum(map(len, by_project)),
        "osv": total,
        "by_ecosystem": {name: stats(keys) for name, keys in by_ecosystem.items()},
        "by_project": {
            p["name"]: stats(indices) for p, indices in zip(projects, by_project, strict=True)
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?")
    parser.add_argument(
        "--source", type=Path, help="also re-extract the original local review data"
    )
    parser.add_argument("--emit", action="store_true", help="rebuild from --source to stdout")
    args = parser.parse_args()
    if args.emit and (not args.source or args.snapshot):
        parser.error("--emit requires --source and no snapshot argument")
    try:
        rebuilt = encode(rebuild(args.source)) if args.source else None
        if args.emit:
            summarize(verify(rebuilt))
            sys.stdout.buffer.write(rebuilt)
            return
        raw = (args.snapshot or SNAPSHOT).read_bytes()
        doc = verify(raw)
        if rebuilt is not None:
            require(rebuilt == raw, "source replay mismatch")
        print(json.dumps(summarize(doc), sort_keys=True))
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration) as error:
        raise SystemExit(f"intake replay failed: {error}") from None


if __name__ == "__main__":
    main()
