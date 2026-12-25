"""Draw the 12 test briefs. Committed before anyone saw a prompt.

Usage: python -I draw.py VBench_full_info.json > briefs.json
"""

import hashlib
import json
import sys

SOURCE_SHA256 = "5dd2de80ee43cda750b2b72ea7023657c0b90d3702041c7e4608c65dbe50dccd"
SEED = "leonardo-create-79"
PER_GROUP = 3
GROUPS = {
    "motion": "subject_consistency",
    "space": "spatial_relationship",
    "color": "color",
    "open": "overall_consistency",
}


def main():
    with open(sys.argv[1], "rb") as f:
        raw = f.read()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise SystemExit("This is not the prompt file named in the plan")
    rows, drawn = json.loads(raw), {}
    for group, dimension in GROUPS.items():
        pool = {r["prompt_en"].strip() for r in rows if dimension in r["dimension"]}
        pool -= set(drawn.values())
        order = sorted(pool, key=lambda p: hashlib.sha256(f"{SEED}|{group}|{p}".encode()).digest())
        for i, prompt in enumerate(order[:PER_GROUP], 1):
            drawn[f"{group}-{i}"] = prompt
    print(json.dumps(drawn, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
