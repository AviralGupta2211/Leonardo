"""Counterfactual single-offset edits. Never relax a brief silently."""

from leonardo.fitting import parse, solve


def suggest(text, *, radius=10, per_trial=2000, trials=1200):
    """Enumerate one scalar mounting displacement, nearest integer change first.

    Keep parents, sizes, material, faces, option lists and travel fixed. Gather
    all solutions at the nearest successful distance. Never change the input
    and never claim minimality if a search timed out.
    """
    if any(type(n) is not int or n < 1 for n in (radius, per_trial, trials)):
        raise ValueError("positive search bounds required")
    before = solve(text, budget=per_trial)
    if before["status"] != "infeasible":
        return {"status": before["status"], "options": [], "checks": 0}
    lines = text.splitlines()
    slots = [
        (p.line, k)
        for p in parse(text)[1:]
        for k in (10, 11)
        if lines[p.line - 1].split()[k].lstrip("+-").isdigit()
    ]
    solutions = []
    checks = skipped = 0
    for distance in range(1, radius + 1):
        for index, field in slots:
            for delta in (-distance, distance):
                if checks >= trials:
                    return {"status": "budget", "checks": checks, "options": solutions}
                checks += 1
                fields = lines[index - 1].split()
                original = int(fields[field])
                if abs(original + delta) >= 1_000_000:
                    continue
                fields[field] = str(original + delta)
                revised = lines.copy()
                revised[index - 1] = " ".join(fields)
                proposal = "\n".join(revised) + "\n"
                result = solve(proposal, budget=per_trial)
                if result["status"] == "budget":
                    skipped += 1
                if result["status"] == "verified":
                    solutions.append(
                        {
                            "line": index,
                            "id": fields[1],
                            "axis": "uv"[field - 10],
                            "old_mm": original,
                            "change_mm": delta,
                            "text": proposal,
                            "result": result,
                        }
                    )
        if solutions:
            break
    status = "budget" if skipped else ("proposal" if solutions else "no_single_edit")
    return {"status": status, "checks": checks, "unresolved": skipped, "options": solutions}
