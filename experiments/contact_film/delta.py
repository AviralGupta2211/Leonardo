"""Locality of the one delayed stroke. Both inputs must pass screen.verify.

Keep original and replacement ledgers outside each package. This comparison
accounts for actual decoded changes and distinguishes them from authorized
scope. An inter-frame encoder can propagate a change far from the edit.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np

from experiments.iris import delivery

from . import cut, screen
from .plate import digest, need

COUNT = 216
FRAME = 2000
HITS = ("case", "latch", "skin", "spring")


def hash_table(table, size):
    lines = table.decode("ascii").splitlines()
    need("#tb 0: 1/24" in lines and "#hash: SHA256" in lines, "picture clock")
    result = []
    for line in lines:
        if line.startswith("#"):
            continue
        a, b, c, d, e, h = [x.strip() for x in line.split(",")]
        n = len(result)
        need(
            tuple(map(int, (a, b, c, d, e))) == (0, n, n, 1, size)
            and re.fullmatch("[0-9a-f]{64}", h),
            "incorrect picture order or size",
        )
        result.append(h)
    need(len(result) == COUNT, "missing frames")
    return result


def movie(path):
    table = delivery._ff(
        *delivery._input(path, "mov"),
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-c:v",
        "rawvideo",
        "-threads:v",
        "1",
        "-f",
        "framehash",
        "-hash",
        "sha256",
        "-",
    )
    return hash_table(table, 1920 * 1080 * (6 if path.name == screen.MASTER else 3 / 2))


def differences(a, b):
    need(len(a) == len(b) == COUNT, "timeline length")
    return [f for f, (x, y) in enumerate(zip(a, b, strict=True), 1) if x != y]


def region(a, b, macro):
    changed = differences(a, b)
    allowed = set(range(macro + 27, macro + 46))
    must = {macro + 32, macro + 33, macro + 34, macro + 35, macro + 36}
    need(must <= set(changed) <= allowed, "change outside approved interval or absent at trip")
    return changed


def samples(path):
    return cut.pcm(path, FRAME * COUNT).reshape(-1, 2)


def check_tracks(before, after, macro):
    t = (macro - 1) * FRAME
    start = t + 27 * FRAME
    strike = t + 35 * FRAME
    end = t + 45 * FRAME
    report = {}
    for name in ("room", "cam", *HITS, "mix"):
        a, b = before[name], after[name]
        need(a.shape == b.shape == (FRAME * COUNT, 2) and a.dtype == b.dtype == np.int16, "clock")
        changed = np.flatnonzero((a != b).any(axis=1))
        if name == "room":
            need(not len(changed), "changed room")
        else:
            need(
                len(changed) > 0 and start <= changed[0] <= changed[-1] < end,
                "unexpected audio footprint",
            )
        if name in HITS:
            need(
                a[strike].any()
                and b[strike + 4000].any()
                and not b[strike : strike + 4000].any()
                and not a[end - 4000 : end].any(),
                "missing or doubled hit",
            )
            need(
                np.array_equal(a[:strike], b[:strike])
                and np.array_equal(a[strike : end - 4000], b[strike + 4000 : end]),
                "incorrect impulse shift",
            )
        report[name] = {
            "changed_pairs": len(changed),
            "first": int(changed[0]) if len(changed) else None,
            "last": int(changed[-1]) if len(changed) else None,
        }
    for data in (before, after):
        need(
            np.array_equal(
                sum(data[k].astype(np.int32) for k in ("room", "cam", *HITS)), data["mix"]
            ),
            "stems",
        )
    return report


def tracks(root):
    path = root / "Audio"
    return {
        "mix": samples(path / "Mix.wav"),
        **{k: samples(path / "Stems" / (k + ".wav")) for k in ("room", "cam", *HITS)},
    }


def compare(base, original, edit, revision, undo):
    need(
        not base.samefile(edit) and not base.samefile(undo) and not edit.samefile(undo),
        "distinct copies",
    )
    a, r = screen.opened(base, original)
    b, s = screen.opened(edit, revision)
    need(screen.opened(undo, original) == (a, r), "undo")
    macro = a["macro"]
    need(type(macro) is int and a["alternate"] is None and b["alternate"] is not None, "direction")
    for key in ("source", "assembly", "macro", "live_cues", "timeline", "studio"):
        need(a[key] == b[key], "changed source or timeline")
    need(
        a["cues"][1:] == b["cues"][1:]
        and a["cues"][0] == [macro + 35, "press"]
        and b["cues"][0] == [macro + 37, "press"],
        "timing",
    )
    need(
        a["replacement_frames"] == [] and b["replacement_frames"] == list(range(28, 47)),
        "changed receipt scope",
    )
    need(digest(base / "license.json") == digest(edit / "license.json"), "attribution")
    raw = region(r["lossless"], s["lossless"], macro)

    def decode(name):
        return [movie(root / "Delivery" / name) for root in (base, edit)]

    master = region(*decode(screen.MASTER), macro)
    watch = differences(*decode(screen.WATCH))
    need(len(watch) > 0, "unchanged review")
    sound = check_tracks(tracks(base), tracks(edit), macro)
    for root, pin, doc, report in (
        (base, original, a, r),
        (edit, revision, b, s),
        (undo, original, a, r),
    ):
        need(screen.opened(root, pin) == (doc, report), "changed during comparison")
    return {
        "lossless": raw,
        "master": master,
        "review": watch,
        "review_outside": sorted(set(watch) - set(range(macro + 27, macro + 46))),
        "sound": sound,
        "restored": original,
        "replacement_count": 19,
        "live_reused": 142,
        "macro_reused": 55,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "original", "edit", "revision", "undo"):
        p.add_argument(name, type=str if name in ("original", "revision") else Path)
    values = vars(p.parse_args())
    result = compare(**{k: v.absolute() if isinstance(v, Path) else v for k, v in values.items()})
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
