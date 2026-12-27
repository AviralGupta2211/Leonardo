"""Rendered frames, each filed under a name made from all that can change its pixels."""

import hashlib
import json
import os
from pathlib import Path


class Mismatch(ValueError):
    """A stored picture is not the one that was rendered for its name."""


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def picture(self, key):
        return self.root / (key + ".png")

    def note(self, key):
        return self.root / (key + ".json")

    def get(self, key, frame):
        """The record of a stored frame, or None when it was never rendered."""
        if not self.note(key).exists():
            return None
        record = json.loads(self.note(key).read_text())
        right = (record.get("key"), record.get("frame")) == (key, frame)
        if not right or not self.picture(key).exists():
            raise Mismatch(f"The stored frame {frame} belongs to another picture")
        if sha256(self.picture(key)) != record["sha256"]:
            raise Mismatch(f"The stored frame {frame} changed after it was rendered")
        return record

    def put(self, key, frame, picture, seconds):
        """File a finished picture. The record comes last, so a crash leaves no half entry."""
        record = {"key": key, "frame": frame, "sha256": sha256(picture), "seconds": seconds}
        os.replace(picture, self.picture(key))
        part = self.root / f"{key}.{os.getpid()}.part"
        part.write_text(json.dumps(record) + "\n")
        os.replace(part, self.note(key))
        return record

    def drop(self, key):
        """Forget one entry so that it is rendered again."""
        for path in (self.note(key), self.picture(key)):
            path.unlink(missing_ok=True)
