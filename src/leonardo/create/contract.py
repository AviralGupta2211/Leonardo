"""The frozen agreement between a scene author and Leonardo.

An author answers a brief twice. First it lists checkable requirements, which are
hashed and can never be edited by a repair. Then it writes a scene program. Every
requirement quotes the words of the brief it came from, and anything Leonardo
cannot measure has to be declared for human review rather than silently dropped.
"""

from __future__ import annotations

import json
import re
from numbers import Real
from pathlib import Path

VERSION = 1
WHEN = {"start", "end", "some", "always"}
RELATIONS = {"above", "below", "left_of", "right_of", "in_front_of", "behind", "inside"}
SOLVERS = {"rigid_body", "cloth", "soft_body", "fluid", "particles"}
CAMERA = {"still", "moves", "orbits", "closer", "farther"}
CHANGES = {"size", "shape", "light"}
PALETTE = {
    "black": "#111111",
    "white": "#f2f2f0",
    "gray": "#808080",
    "silver": "#c0c0c4",
    "red": "#c81e1e",
    "orange": "#e8771a",
    "yellow": "#f0c419",
    "gold": "#c9962e",
    "green": "#2e8b3d",
    "teal": "#1f8a8a",
    "blue": "#2456c4",
    "navy": "#14234f",
    "purple": "#7a35a8",
    "pink": "#ee8fb0",
    "brown": "#6e4322",
    "tan": "#c89f6c",
    "cream": "#f1e4c3",
}

# Required fields, then optional fields with their type or allowed values.
CHECKS = {
    "exists": ({"object": str}, {"count": int}),
    "color": ({"object": str, "name": set(PALETTE)}, {}),
    "moves": ({"object": str, "min_sizes": Real}, {"direction": {"up", "down", "sideways"}}),
    "still": ({"object": str}, {}),
    "rotates": ({"object": str, "min_degrees": Real}, {}),
    "touches": ({"a": str, "b": str, "when": WHEN}, {}),
    "apart": ({"a": str, "b": str, "when": WHEN}, {}),
    "relation": ({"a": str, "b": str, "is": RELATIONS, "when": WHEN}, {}),
    "visible": ({"object": str, "when": WHEN}, {}),
    "framed": ({"object": str, "when": WHEN}, {}),
    "changes": ({"object": str, "what": CHANGES}, {}),
    "starts_before": ({"first": str, "then": str}, {}),
    "larger": ({"a": str, "b": str}, {"min_ratio": Real}),
    "simulated": ({"object": str, "solver": SOLVERS}, {}),
    "camera": ({"motion": CAMERA}, {}),
}


class ContractError(ValueError):
    pass


def _words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def _field(check, name, kind, value):
    if isinstance(kind, set):
        good = value in kind if isinstance(value, str) else False
        want = "one of " + ", ".join(sorted(kind))
    elif kind is Real:
        good, want = isinstance(value, Real) and not isinstance(value, bool) and value > 0, "> 0"
    elif kind is int:
        good, want = type(value) is int and value > 0, "a positive whole number"
    else:
        good, want = isinstance(value, str) and bool(value.strip()), "a name"
    if not good:
        raise ContractError(f"{check}.{name} must be {want}, not {value!r}")


def validate_requirements(data: dict, brief: str) -> dict:
    """Reject anything vague before a scene exists to argue about."""
    if not isinstance(data, dict) or set(data) != {"subject", "checks", "review", "airborne"}:
        raise ContractError("Requirements need exactly subject, checks, review and airborne")
    if not isinstance(data["subject"], str) or not data["subject"].strip():
        raise ContractError("Name the main subject")
    if not isinstance(data["checks"], list) or len(data["checks"]) < 3:
        raise ContractError("Give at least three measurable checks")
    source = " ".join(_words(brief))
    for item in data["checks"]:
        if not isinstance(item, dict) or item.get("check") not in CHECKS:
            raise ContractError(f"Unknown check: {item!r}")
        required, optional = CHECKS[item["check"]]
        fields = set(item) - {"check", "quote"}
        if not set(required) <= fields or not fields <= set(required) | set(optional):
            raise ContractError(f"Wrong fields for {item['check']}: {sorted(fields)}")
        for name in fields:
            _field(item["check"], name, {**required, **optional}[name], item[name])
    for item in [*data["checks"], *data["review"]]:
        quote = item.get("quote") if isinstance(item, dict) else None
        words = _words(quote) if isinstance(quote, str) else []
        if not words or f" {' '.join(words)} " not in f" {source} ":
            raise ContractError(f"Every item must quote the brief exactly: {quote!r}")
    for item in data["review"]:
        if set(item) != {"quote", "why"} or not str(item["why"]).strip():
            raise ContractError("Review items need a quote and why it cannot be measured")
    if not isinstance(data["airborne"], list) or not all(
        isinstance(n, str) and n.strip() for n in data["airborne"]
    ):
        raise ContractError("airborne must list the names allowed to float")
    if not any(c["check"] == "visible" and c["object"] == data["subject"] for c in data["checks"]):
        raise ContractError("Require the subject to be visible")
    return data


def uncovered(data: dict, brief: str) -> list[str]:
    """Words of the brief that no check or review item quotes. Reported, never hidden."""
    covered = set()
    for item in [*data["checks"], *data["review"]]:
        covered.update(_words(item["quote"]))
    small = {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "so",
        "that",
        "the",
        "their",
        "then",
        "there",
        "this",
        "to",
        "until",
        "while",
        "with",
    }
    seen = []
    for word in _words(brief):
        if word not in covered and word not in small and word not in seen:
            seen.append(word)
    return seen


def read_requirements(path: Path, brief: str) -> dict:
    try:
        return validate_requirements(json.loads(path.read_text(encoding="utf-8")), brief)
    except json.JSONDecodeError as err:
        raise ContractError(f"Requirements are not valid JSON: {err}") from err


def schema_text() -> str:
    lines = []
    for name, (required, optional) in CHECKS.items():
        parts = []
        for group, mark in ((required, ""), (optional, "?")):
            for key, kind in group.items():
                kinds = {str: "name", int: "integer", Real: "number"}
                value = "|".join(sorted(kind)) if isinstance(kind, set) else kinds[kind]
                parts.append(f"{key}{mark}: {value}")
        lines.append(f"- {name} ({', '.join(parts)})")
    return "\n".join(lines)
