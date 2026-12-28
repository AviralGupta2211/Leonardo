"""Late mix change for IRIS. Preserve attack timing, channel balance and other stems."""

import argparse
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

import numpy as np

from . import delivery, finish, foley
from .finish import require, sha

# Intervals are half-open and sample-addressed in stereo sample frames.
LEVELS = {
    "Contacts.wav": ((214000, 238000, -2), (496000, 520000, -4)),
    "Mount.wav": ((420000, 520000, -4),),
}


def reduce_level(name, samples):
    require(samples.shape == (720000, 2) and samples.dtype == np.int32, "expected decoded stem")
    out = samples.copy()
    for a, b, db in LEVELS[name]:
        require(
            not samples[a - 64 : a].any()
            and not samples[b - 64 : b + 64].any()
            and samples[a:b].any(),
            "expected an isolated mechanical event",
        )
        out[a:b] = np.rint(samples[a:b] * 10 ** (db / 20))
    return out


def mix(source, approved, out):
    require(
        source.is_dir()
        and source.resolve() == source
        and out.parent.resolve() == out.parent
        and not out.is_relative_to(source)
        and not os.path.lexists(out),
        "choose physical paths and a fresh destination",
    )
    original = source / "Mix.wav"
    require(sha(original) == approved, "different mix")
    inputs = {name: sha(source / name) for name in (*foley._STEMS, "sound.json")}
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        staging = Path(temp) / "Audio"
        staging.mkdir()
        previous = np.zeros((720000, 2), dtype=np.int32)
        new = np.zeros_like(previous)
        for name in foley._STEMS:
            stem = finish.pcm(source / name)
            require(stem.shape == previous.shape, "short stem")
            previous += stem
            if name in LEVELS:
                stem = reduce_level(name, stem)
                foley._write(staging / name, stem)
            else:
                shutil.copyfile(source / name, staging / name)
                require(sha(staging / name) == inputs[name], "changed untouched stem")
            new += stem
        require(np.array_equal(finish.pcm(original), previous), "inconsistent approved sum")
        shutil.copyfile(source / "sound.json", staging / "sound.json")
        foley._write(staging / "Mix.wav", new)
        finish.verify_mix(Path(temp), staging / "Mix.wav")
        require(
            sha(original) == approved
            and all(sha(source / f) == digest for f, digest in inputs.items()),
            "input drift",
        )
        result = {
            "prior": approved,
            "file": sha(staging / "Mix.wav"),
            "pcm": hashlib.sha256(new.astype("<i2").tobytes()).hexdigest(),
            "sample_frames_changed": int(np.count_nonzero(np.any(new != previous, axis=1))),
            "peak": int(np.abs(new).max()),
        }
        delivery._publish(staging, out)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("approved")
    p.add_argument("out", type=Path)
    print(mix(**vars(p.parse_args())))
