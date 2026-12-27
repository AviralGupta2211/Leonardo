"""Check the focus stills against a full independent decode. Give the job and receipt digest."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image


def run(folder, receipt):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.screening.room import verify

    verify(folder, receipt)
    meta = json.loads((folder / "Receipt.json").read_bytes())["player"]
    names = [folder / "Watch" / name for name in ("A.mp4", "B.mp4")]
    checks = 0
    for name in names:
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-i",
                name.absolute(),
                "-map",
                "0:v",
                "-an",
                "-fps_mode",
                "passthrough",
                "-pix_fmt",
                "rgb24",
                "-c:v",
                "rawvideo",
                "-threads:v",
                "1",
                "-f",
                "framehash",
                "-hash",
                "sha256",
                "-",
            ],
            stdin=subprocess.DEVNULL,
            timeout=600,
        )
        rows = [x.split(",") for x in data.decode("ascii").splitlines() if not x.startswith("#")]
        if len(rows) != meta["frames"] or [int(r[2]) for r in rows] != list(range(len(rows))):
            raise ValueError("Incomplete frame clock")
        for n, frame in enumerate(meta["focus"], 1):
            path = name.with_name(f"{name.stem}-{n:02}.png")
            with Image.open(path) as image:
                if image.mode != "RGB" or image.size != (meta["width"], meta["height"]):
                    raise ValueError("Wrong focus format")
                actual = hashlib.sha256(image.tobytes()).hexdigest()
            if actual != rows[frame - 1][5].strip():
                raise ValueError(f"Wrong still at {frame}")
            checks += 1
    verify(folder, receipt)
    print(json.dumps({"stills": checks, "pictures": 2 * meta["frames"], "match": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("receipt")
    args = parser.parse_args()
    run(args.job, args.receipt)
