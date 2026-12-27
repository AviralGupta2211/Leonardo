"""Where does the time of one run of polish.py go? Seconds of work by kind, with the pool in one process.

    python evidence/219-moving-edit/profile.py plan.json takes out        with --reuse, as it is in `out`

Work that ffmpeg does while Python waits is counted where Python waits. The sum is longer than the run takes with
four workers, because nothing here happens at the same time.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "previs/finish"))
import media
import polish
import reuse
import sound
import splice

spent, calls, inside = Counter(), Counter(), []


def timed(name, work):
    def run(*args, **more):
        label = name(*args) if callable(name) else name
        began = time.perf_counter()
        inside.append(0.0)
        try:
            return work(*args, **more)
        finally:
            took = time.perf_counter() - began
            spent[label] += took - inside.pop()
            calls[label] += 1
            if inside:
                inside[-1] += took
    return run


def kind(command, **_):
    text = " ".join(map(str, command))
    if command[0] == "ffprobe":
        return "checks: ffprobe"
    if "framehash" in text or "-f null" in text:
        return "checks: decode"
    if "concat" in text:
        return "mux: join"
    if "aac" in text:
        return "sound: code and mux"
    return "sound: other ffmpeg"


class Here:
    def __init__(self, *_, **__):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def submit(self, work, *args):
        answer = work(*args)
        return type("Done", (), {"result": lambda self: answer})()


def steps(frames):
    source = frames
    def run(*args, **more):
        it = iter(source(*args, **more))
        step = timed("source decode", lambda: next(it, None))
        while (one := step()) is not None:
            yield one
    return run


def main() -> None:
    plan, takes, out = map(Path, sys.argv[1:4])
    polish.ProcessPoolExecutor = Here
    media.run = timed(kind, media.run)
    media.read_frames = steps(media.read_frames)
    media.file_hash = timed("hashing files", media.file_hash)
    media.Writer.write = timed("encoding: waiting to write", media.Writer.write)
    media.Writer.close = timed("encoding: finishing", media.Writer.close)
    polish.look_through = timed("effects: camera", polish.look_through)
    polish.develop = timed("effects: light, lens, grain", polish.develop)
    polish.Grain.__init__ = timed("effects: grain sheets", polish.Grain.__init__)
    reuse.digest_array = timed("hashing pictures", reuse.digest_array)
    reuse.Store.get = timed("cache read", reuse.Store.get)
    reuse.Store.put = timed("cache write", reuse.Store.put)
    sound.loudness = timed("sound: loudness", sound.loudness)
    splice.give_sound = timed("sound: levelling", splice.give_sound)
    polish.layer = timed("sound: layers", polish.layer)
    began = time.perf_counter()
    polish.polish(plan, takes, out, jobs=1, keep=True, wav=True)
    total = time.perf_counter() - began
    spent["everything else"] = total - sum(spent.values())
    print(json.dumps({"seconds": round(total, 2), "kinds": {
        k: {"seconds": round(v, 2), "calls": calls[k]} for k, v in spent.most_common()}}, indent=1))


if __name__ == "__main__":
    main()
