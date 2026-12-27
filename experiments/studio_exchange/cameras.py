"""Export physical camera keys or check a studio CSV against the signed-off local stage.

This checks physical optics and projection math. It neither launches nor certifies Unreal Engine.
"""

import argparse
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

from . import bundle, camera_check, camera_keys, media
from .stage import digest, require


class _OpticsMismatch(ValueError):
    def __init__(self, result):
        super().__init__("Export changed physical camera optics")
        self.result = result


def compare(film: str, folder: Path, csv_path: Path):
    if not stat.S_ISREG(csv_path.lstat().st_mode) or csv_path.stat().st_nlink != 1:
        raise ValueError("Expected a single regular camera CSV")
    initial = digest(csv_path)
    optics = camera_check.optics(film, csv_path, media._receipt(folder / "Reference.json"))
    old = folder / "OriginalScene.csv"
    original = camera_check.measure(film, csv_path, old)
    reopened = camera_check.measure(film, csv_path, folder / "ReopenedScene.csv")
    centered = camera_check.measure(film, csv_path, old, centered=True)
    require(digest(csv_path) == initial, "Camera data changed during measurement")
    return {
        "film": film,
        "sha256": initial,
        "optics": optics,
        "source": original,
        "reopened": reopened,
        "if_centered": centered,
        "passed": optics["passed"] and original["passed"] and reopened["passed"],
    }


def run(action: str, film: str, folder: Path, sha256: str, target: Path):
    require(action in ("create", "check"), "Unknown camera exchange operation")
    media._directory(folder)
    media._directory(target.parent)
    bundle.verify_stage(folder, media.plan(film), sha256)
    require(not target.resolve().is_relative_to(folder.resolve()), "Keep keys outside the stage")
    if action == "check":
        return compare(film, folder, target)
    if os.path.lexists(target):
        raise FileExistsError(target)
    data = camera_keys.render(film, media._receipt(folder / "Reference.json"))
    # Both of these shoots use shifted lenses. Prove that dropping the shift fails.
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        draft = Path(temp) / "Cameras.csv"
        draft.write_bytes(data)
        result = compare(film, folder, draft)
    if not result["optics"]["passed"]:
        raise _OpticsMismatch(result)
    require(result["passed"], "Export lost framing")
    require(not result["if_centered"]["passed"], "Missing off-axis negative control")
    require(hashlib.sha256(data).hexdigest() == result["sha256"], "Export changed")
    with target.open("xb") as stream:
        stream.write(data)
    require(digest(target) == result["sha256"], "Wrong stored keys")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "check"))
    parser.add_argument("film", choices=("Forge", "Iris"))
    parser.add_argument("stage", type=Path)
    parser.add_argument("expected", help="trusted SHA-256 of stage exchange.json")
    parser.add_argument("keys", type=Path)
    args = parser.parse_args(argv)
    try:
        result = run(args.action, args.film, args.stage, args.expected, args.keys)
    except _OpticsMismatch as exc:
        result = exc.result
    except (ValueError, OSError, KeyError, TypeError) as exc:
        result = {"passed": False, "error": type(exc).__name__}
    print(json.dumps(result, allow_nan=False))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
