"""Opt-in, CPU-only cue normalization for Studio. See docs/LOCAL_PLANNER.md."""

import json
import re
import subprocess
import tempfile
import warnings
from pathlib import Path

from leonardo.studio import language

from . import local_critic


class Abstention(ValueError):
    """The complete brief could not be represented faithfully as a single shot."""


# A candidate must have a literal cue anchor. No wildcard spans, subject rewrites
# or free-form text from the model. Require independent agreement on direction.
_GLIDE = r"(?:eas(?:e|es|ing)|inch(?:es|ing)?|creep(?:s|ing)?|glid(?:e|es|ing)|mov(?:e|es|ing))"
_CUES = {
    "camera": {
        "push": rf"{_GLIDE} (?:nearer|closer in)|draw(?:s|ing)? (?:near|nearer|closer)|dolly inward",
        "pull": rf"{_GLIDE} (?:farther away|further away|outward)|reced(?:e|es|ing)|dolly outward",
        "orbit": r"encircl(?:e|es|ing)|sweep(?:s|ing)? around|makes? a circuit of",
        "pan": r"(?:camera|lens) (?:traverses|sweeps sideways|slides horizontally)",
        "locked": r"(?:camera|lens) (?:stays put|holds still|does not move)",
    },
    "light": {
        "sunset": r"daybreak|break of day|first blush of dawn",
        "moonlight": r"after dark|dead of night|by moonbeam",
        "overcast": r"cloud laden (?:sky|skies)|blanket of clouds|sunless skies",
        "daylight": r"broad daylight|in full sunshine",
    },
    "speed": {
        "slow": r"unhurried(?:ly)?|at (?:a leisurely|an unhurried|a measured) pace",
        "fast": r"speedily|at (?:a brisk|a rapid) pace",
    },
}
_PHRASE = re.compile(
    r"\b(?:"
    + "|".join(
        f"(?P<{label}>{pattern})"
        for choices in _CUES.values()
        for label, pattern in choices.items()
    )
    + r")\b"
)
_FIELD = {label: field for field, choices in _CUES.items() for label in choices}


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def _classify(model_dir: Path, cues: dict[str, str]) -> dict:
    runtime = model_dir.resolve()
    local_critic.check_runtime(runtime)
    schema = {
        "type": "object",
        "properties": {k: {"enum": [*_CUES[k], "abstain"]} for k in cues},
        "required": list(cues),
        "additionalProperties": False,
    }
    # b13404 enters chat mode without media. Feed exactly one line and EOF.
    # Only matched phrases go to stdin, never a raw brief or a chat command.
    prompt = (
        "Classify each film cue. Return only JSON. Use abstain if uncertain. "
        "Camera: push = nearer, pull = farther, orbit = around, locked = stationary, "
        "pan = sideways. Light: sunset = dawn, daybreak or dusk, daylight = daytime, "
        "overcast = cloudy, moonlight = night. Speed: slow or fast. "
        + " ".join(f'{k}: "{v}".' for k, v in cues.items())
    )
    command = [
        str(runtime / local_critic.RUNNER),
        "--offline",
        "--no-escape",
        "--no-warmup",
        "-m",
        str(runtime / local_critic.MODEL),
        "--mmproj",
        str(runtime / local_critic.PROJECTOR),
        "--device",
        "none",
        "--gpu-layers",
        "0",
        "--no-mmproj-offload",
        "--fit",
        "off",
        "--threads",
        "6",
        "--ctx-size",
        "4096",
        "--temp",
        "0",
        "--seed",
        "42",
        "--predict",
        "64",
        "--json-schema",
        json.dumps(schema),
    ]
    with tempfile.TemporaryDirectory(prefix="planner-") as work:
        result = subprocess.run(
            command,
            check=False,
            cwd=work,
            input=prompt + "\n",
            encoding="utf-8",
            capture_output=True,
            env={
                "PATH": "/usr/bin:/bin",
                "HOME": work,
                "TMPDIR": work,
                "XDG_CACHE_HOME": work,
                "HF_HUB_OFFLINE": "1",
            },
            timeout=240,
        )
    if result.returncode:
        raise RuntimeError(f"Local planner runner exited {result.returncode}")
    # The chat banner and echoed prompt contain no braces. The last '>' is
    # the next chat prompt. Never extract a plausible subset of a bad object.
    _, start, body = result.stdout.partition("{")
    try:
        value = json.loads(start + body.strip().removesuffix(">"), object_pairs_hook=_unique)
    except ValueError as exc:
        raise Abstention("Invalid or incomplete local planner JSON") from exc
    if (
        not isinstance(value, dict)
        or value.keys() != cues.keys()
        or any(type(value[k]) is not str or value[k] not in _CUES[k] for k in cues)
    ):
        raise Abstention("Missing, unsupported or uncertain local cue")
    return value


def _checked_shot(text: str) -> tuple[dict, list[str]]:
    """Reject lossy cases even when Studio would choose a first cue or default."""
    shot = language.interpret(text)
    rates = [float(a or b) for a, b in language._MULTIPLIER.findall(text)]
    rest = language._MULTIPLIER.sub(" ", text)
    lights, _ = language._extract(language._LIGHT, rest)
    fixed = language._FIXED_LIGHT.search(rest)
    _, moving, rest = language._lighting(rest)
    hues, rest = language._extract(language._HUE, rest)
    speeds, rest = language._extract(language._SPEED, rest)
    rest = language._DIRECTED_PAN.sub("pan", " ".join(rest.split()))
    _, rest = language._extract(language._CAMERA, rest)
    mentions = list(language._SUBJECT.finditer(rest))
    if not set(shot["subjects"]).issubset(m.lastgroup for m in mentions):
        raise Abstention("Name a supported subject explicitly")
    if re.search(r"\b(?:angle|aerial|macro|closeup|close up|vertical|left|right)\b", rest):
        raise Abstention("Unsupported framing or direction")
    if len(hues) > 1 or len(lights) > 1 or (fixed and moving):
        raise Abstention("Conflicting or multiple palette or lighting requests")
    rates.extend(language._EXTENT[s] for s in speeds)
    if len(set(rates)) > 1 or (rates and shot["camera"] == "locked"):
        raise Abstention("Conflicting or inapplicable camera speed")
    # Let Studio validate an explicit ball count. Do not consume other numbers.
    if "count" in shot and language._quantity(rest) == shot["count"]:
        rest = language._QUANTITY.sub(" ", rest, count=1)
    if re.search(r"\b(?:\d+|two|three|four|five|pair|trio|another|once|twice)\b", rest):
        raise Abstention("Unsupported quantity or numeric constraint")
    if shot["family"] == "tabletop":
        if re.search(
            r"\b(?:spoons?|teaspoons?|napkins?|cutlery|sprig|"
            r"(?:and|with|beside|plus|alongside) (?:a |the )?glass(?=$|[.,!?]| at | in | on ))\b",
            rest.strip(),
        ):
            raise Abstention("Extra props are not editable subjects")
        if len(mentions) != len(shot["subjects"]) or any(
            m[0].endswith(("s", "ae")) for m in mentions
        ):
            raise Abstention("Only one instance of each tabletop subject is supported")
    # Studio permits descriptive context in addition to its editable fields.
    # Surface these words to callers instead of promising a matching render.
    remaining = set(re.findall(r"\w+", language._SUBJECT.sub(" ", rest)))
    descriptions = language._DETAILS[shot["family"]] | {
        "bright",
        "dark",
        "large",
        "small",
        "tiny",
        "tall",
        "glossy",
        "matte",
        "background",
        "backdrop",
        "foreground",
        "shadows",
        "reflections",
        "backlit",
    }
    return shot, sorted((remaining & descriptions) - {shot["family"]})


def plan(brief: str, model_dir: str | Path | None) -> dict:
    """Return one editable Studio shot or raise Abstention. None disables inference."""
    try:
        text = language._normalize(brief)
        if len(brief.encode("utf-8")) > 1500:
            raise Abstention("Brief exceeds 1500 UTF-8 bytes")
        cues = {}
        expected = {}

        def replace(match):
            label = match.lastgroup
            field = _FIELD[label]
            if field in cues:
                raise Abstention(f"Multiple unfamiliar {field} cues")
            cues[field] = match[0]
            expected[field] = label
            # Keep a following light from absorbing the word "locked".
            return "locked camera" if label == "locked" else label

        normalized = _PHRASE.sub(replace, text)
        # Preflight the *entire* request before starting an expensive process.
        shot, details = _checked_shot(normalized)
        for field, label in expected.items():
            value = language._EXTENT[label] if field == "speed" else label
            if shot[field] != value:
                raise Abstention(f"Ambiguous {field} cue")
        shot["brief"] = brief
        language.validate(shot)
    except Abstention:
        raise
    except ValueError as exc:
        raise Abstention(str(exc)) from exc

    if cues:
        if model_dir is None:
            raise Abstention("Local cue normalization is disabled")
        if _classify(Path(model_dir), cues) != expected:
            raise Abstention("Local model disagreed with the requested cue")
    if details:
        warnings.warn(
            "Brief details without dedicated shot fields include " + ", ".join(details),
            stacklevel=2,
        )
    return shot
