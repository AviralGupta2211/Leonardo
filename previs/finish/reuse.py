"""Finished pictures and sounds that are kept, so that an edit makes only what it changes.

    python previs/finish/polish.py polish.json --takes takes --out film --reuse

polish.py keeps whole pieces. A cut that moves by three frames changes the length of one piece and the
start of the next, so both are finished again although nearly all of their pictures are the same.
Here every picture is kept under a name made from everything that decides it: the decoded picture of
the take, where the camera stands, the look, the light, and the number that places its grain. A sound
layer is kept under its settings and the content of its file. Nothing is guessed from the edit itself.
Where the name differs in any part, the work is done again.

An entry carries a checksum over its name and its content. A damaged or misplaced one is made again.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
from itertools import groupby
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
import numpy as np

# Any change to these files may change a picture or a sound, so it empties the store in effect.
CODE = ("camera.py", "media.py", "polish.py", "reuse.py", "sound.py", "splice.py")


def digest(*parts: bytes | memoryview) -> str:
    total = hashlib.sha256()
    for part in parts:
        total.update(part)
    return total.hexdigest()


def digest_array(data: np.ndarray) -> str:
    data = np.ascontiguousarray(data)
    return digest(f"{data.dtype.str}{data.shape}".encode(), data.data)


def digest_json(data: object) -> str:
    """Numbers are written so that they read back exactly, and a setting that is not one is an error."""
    return digest(json.dumps(data, sort_keys=True, allow_nan=False).encode())


def toolkit() -> str:
    """The code and libraries that make the pictures and the sound."""
    here = Path(__file__).resolve().parent
    return digest_json([[digest((here / name).read_bytes()) for name in CODE],
                        cv2.__version__, np.__version__, platform.machine()])


class Store:
    """Arrays on disk, each with a small record, under the name of what they were made from."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.tools = folder, toolkit()

    def name(self, kind: str, parts: dict) -> str:
        return digest_json([kind, self.tools, parts])

    def get(self, name: str) -> tuple[np.ndarray | None, dict, str]:
        """The array, its record and what was found: "kept", "new" or "damaged"."""
        try:
            raw = (self.folder / name[:2] / name).read_bytes()
        except FileNotFoundError:
            return None, {}, "new"
        except OSError:
            return None, {}, "damaged"
        try:
            seal, head, body = raw.split(b"\n", 2)
            if seal.decode("ascii") != digest(name.encode(), head, b"\n", body):
                return None, {}, "damaged"
            told = json.loads(head)
            data = np.frombuffer(body, told["dtype"]).reshape(told["shape"])
        except (ValueError, KeyError, TypeError):
            return None, {}, "damaged"
        return data, told["record"], "kept"

    def put(self, name: str, data: np.ndarray, record: dict | None = None) -> None:
        data = np.ascontiguousarray(data)
        head = json.dumps({"dtype": data.dtype.str, "shape": data.shape, "record": record or {}}).encode()
        body = data.tobytes()
        target = self.folder / name[:2] / name
        target.parent.mkdir(parents=True, exist_ok=True)
        # Written beside its place and moved there whole, so that an interrupted run leaves no half entry.
        with NamedTemporaryFile(dir=target.parent, prefix=".part-", delete=False) as file:
            try:
                file.write(digest(name.encode(), head, b"\n", body).encode() + b"\n" + head + b"\n")
                file.write(body)
                file.close()
                os.replace(file.name, target)
            except BaseException:
                file.close()
                Path(file.name).unlink(missing_ok=True)
                raise

    def size(self) -> int:
        return sum(f.stat().st_size for f in self.folder.rglob("*") if f.is_file())


def spans(numbers: list[int]) -> str:
    """48, 49, 50, 72 as "48-50, 72"."""
    runs = [[n for _, n in run] for _, run in groupby(enumerate(sorted(numbers)), lambda p: p[1] - p[0])]
    return ", ".join(f"{r[0]}-{r[-1]}" if len(r) > 1 else str(r[0]) for r in runs)


def explain(rows: list[dict], before: list[dict]) -> None:
    """Say of every picture or sound that was made what differs from the last film at the same place.

    This is for the reader. It has no part in deciding what is made.
    """
    known = {row["at"]: row for row in before}
    for row in rows:
        if row["did"] != "made":
            continue
        old, parts = known.get(row["at"], {}).get("parts"), row.get("parts")
        if row.pop("found", "") == "damaged":
            row["why"] = "the kept one is damaged"
        elif not parts:
            row["why"] = "never kept"
        elif not old:
            row["why"] = "nothing to compare with"
        else:
            changed = [k for k in parts if parts[k] != old.get(k)]
            row["why"] = ", ".join(changed) + " changed" if changed else "tools changed, or not in the store"


def summary(rows: list[dict]) -> dict:
    """How many were made and kept, and which were made for what reason."""
    out = {did: sum(r["did"] == did for r in rows) for did in ("made", "kept", "in kept pieces")}
    why = {}
    for row in rows:
        if row["did"] == "made":
            why.setdefault(row["why"], []).append(row["at"])
    return {**out, "why": {k: spans(v) if all(type(n) is int for n in v) else v for k, v in why.items()}}
