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

    def film(self, name):
        return self.root / f"track-{name}.mp4", self.root / f"track-{name}.sha256"

    def track(self, name):
        """Where a coded picture track is kept and whether it is there, checked."""
        path, note = self.film(name)
        if not note.exists():
            return path, False
        if not path.exists() or sha256(path) != note.read_text().strip():
            raise Mismatch("The stored picture track changed after it was coded")
        return path, True

    def keep_track(self, name):
        """Note the checksum of a finished track. Without it the track is coded again."""
        path, note = self.film(name)
        note.write_text(sha256(path) + "\n")

    def drop(self, name):
        """Forget a picture or a track so that it is made again."""
        for path in (self.note(name), self.picture(name), *self.film(name)):
            path.unlink(missing_ok=True)
