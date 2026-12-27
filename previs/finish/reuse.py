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

import errno
import hashlib
import json
import os
import platform
import re
import zlib
from itertools import groupby
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
import numpy as np

# Any change to these files may change a picture or a sound, so it empties the store in effect.
CODE = ("camera.py", "layers.py", "media.py", "parts.py", "polish.py", "reuse.py", "sound.py", "splice.py")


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


def pack(data: np.ndarray) -> bytes:
    """A picture in less room, and back to the bit.

    Film grain is mostly the same in all three colours and leans on its neighbour. So red and blue are
    kept as what they have over green, and every number as what it has over the one to its left. What
    is left is small numbers without any pattern, for which a plain Huffman code is as good as a search for
    repetitions and much faster.
    """
    planes = np.atleast_3d(data).transpose(2, 0, 1).copy()
    if len(planes) >= 3:
        planes[0] -= planes[1]
        planes[2] -= planes[1]
    planes[:, :, 1:] -= planes[:, :, :-1].copy()
    coder = zlib.compressobj(1, zlib.DEFLATED, -15, 9, zlib.Z_HUFFMAN_ONLY)
    return coder.compress(planes) + coder.flush()


def unpack(body: bytes, shape: tuple) -> np.ndarray:
    planes = np.frombuffer(zlib.decompress(body, -15), np.uint8)
    planes = np.cumsum(planes.reshape(shape[2] if len(shape) == 3 else 1, *shape[:2]), 2, dtype=np.uint8)
    if len(planes) >= 3:
        planes[0] += planes[1]
        planes[2] += planes[1]
    return np.ascontiguousarray(planes.transpose(1, 2, 0)).reshape(shape)


class Store:
    """Arrays on disk, each with a small record, under the name of what they were made from.

    With `packed`, pictures take less room. An entry is read the same whichever way it was written.
    """

    def __init__(self, folder: Path, *, packed: bool = False) -> None:
        self.folder, self.tools, self.packed = folder, toolkit(), packed
        self.used: set[str] = set()  # the names asked for or written since the start
        self.full = 0  # how many entries found no room on the disk

    def name(self, kind: str, parts: dict) -> str:
        return digest_json([kind, self.tools, parts])

    def whole(self, name: str) -> bool:
        """Whether an entry is there and as it was written, without unpacking it."""
        self.used.add(name)
        return self.seal(name) is not None

    def seal(self, name: str) -> str | None:
        """The checksum of the actual stored bytes, only if they match the header and key."""
        # An unrelated file can be arbitrarily large. Check the header first and
        # stream the remainder so eviction never needs a full copy in memory.
        try:
            with (self.folder / name[:2] / name).open("rb") as file:
                seal = file.read(65)
                if not re.fullmatch(rb"[0-9a-f]{64}\n", seal):
                    return None
                content = hashlib.file_digest(file, lambda: hashlib.sha256(name.encode()))
                checksum = content.hexdigest()
                return checksum if seal[:-1] == checksum.encode() else None
        except OSError:
            return None

    def get(self, name: str) -> tuple[np.ndarray | None, dict, str]:
        """The array, its record and what was found: "kept", "new" or "damaged"."""
        return self.get_sealed(name)[:3]

    def get_sealed(self, name: str) -> tuple[np.ndarray | None, dict, str, str | None]:
        """Like get, with the seal from the same read as the decoded array."""
        self.used.add(name)
        try:
            raw = (self.folder / name[:2] / name).read_bytes()
        except FileNotFoundError:
            return None, {}, "new", None
        except OSError:
            return None, {}, "damaged", None
        try:
            seal, head, body = raw.split(b"\n", 2)
            checksum = digest(name.encode(), head, b"\n", body)
            if seal != checksum.encode():
                return None, {}, "damaged", None
            told = json.loads(head)
            data = unpack(body, told["shape"]) if told.get("packed") else \
                np.frombuffer(body, told["dtype"]).reshape(told["shape"])
            return data, told["record"], "kept", checksum
        except (ValueError, KeyError, TypeError, AttributeError, zlib.error):
            return None, {}, "damaged", None

    def put(self, name: str, data: np.ndarray, record: dict | None = None) -> None:
        data = np.ascontiguousarray(data)
        self.used.add(name)
        about = {"dtype": data.dtype.str, "shape": data.shape, "record": record or {}}
        if self.packed and data.dtype == np.uint8 and data.ndim > 1 and data.size:
            body, about["packed"] = pack(data), 1
        else:
            body = data.tobytes()
        head = json.dumps(about).encode()
        target = self.folder / name[:2] / name
        try:
            self._write(target, name, head, body)
        except OSError as error:
            # Without room the film is still made, only nothing is kept of it.
            if not self.packed or error.errno not in (errno.ENOSPC, errno.EDQUOT):
                raise
            self.full += 1

    def _write(self, target: Path, name: str, head: bytes, body: bytes) -> None:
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

    def trim(self, limit: int, worth: dict[str, int] | None = None) -> int:
        """Remove entries until the store fits into `limit` bytes. Gives back how many went.

        First goes what this run did not use, the oldest first, then the rest by its `worth`, the lowest first.
        What is not in there goes last. A plausible name alone cannot establish ownership.
        Leave unverified files alone even if that means the directory stays over budget.
        """
        worth, found = worth or {}, []
        for file in self.folder.glob("??/*"):
            if (re.fullmatch("[0-9a-f]{64}", file.name) and file.parent.name == file.name[:2]
                    and not file.parent.is_symlink() and not file.is_symlink() and file.is_file()):
                info, name = file.stat(), file.name
                rank = worth.get(name, 1 << 30) if name in self.used or name in worth else -1
                found.append((rank, info.st_mtime_ns, info.st_size, file))
        total, gone = sum(size for _, _, size, _ in found), 0
        for _, _, size, file in sorted(found, key=lambda e: e[:2]):
            if total <= limit:
                break
            if self.seal(file.name) is None:
                continue
            file.unlink(missing_ok=True)
            total, gone = total - size, gone + 1
        return gone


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
