"""An optional mix. Synthesize friction from the saved sleeve motion, keeping both contacts.

Use only the certified, local IRIS ramp. No supplied audio, animation or executable input.
The ordinary candidate comparison deliberately keeps the unmodified mix.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

N = 74_000
START = 140_000
END = START + N


def read_curve(root, identity, out):
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.iris.inspect_rig import reopen, require

    with (root / "Scene.blend").open("rb") as source:
        require(hashlib.file_digest(source, "sha256").hexdigest() == identity, "wrong scene")
    report = {}
    scene, _ = reopen(bpy, root, report)
    require(report["sha256"] == identity, "scene drift")
    rig = scene.objects["Focus scale"].parent
    require(scene.objects["Focus rails   /   156"].parent == rig, "detached sleeve")
    (curve,) = rig.animation_data.action.fcurves
    require(curve.data_path == "rotation_euler" and curve.array_index == 2, "wrong curve")
    angle = np.degrees([curve.evaluate(71 + j / 2000) for j in range(N + 1)])
    require(abs(angle[0] + 39) < 1e-4 and abs(angle[-1]) < 1e-4, "incorrect rotation")
    with out.open("xb") as stream:
        np.save(stream, angle, allow_pickle=False)


def align(angle, degrees):
    """Link the new path to the planned center exposures. Compare to the prior eased stroke."""
    from .finish import require

    require(
        angle.shape == (N + 1,) and np.all(np.isfinite(angle)) and len(degrees) == 37,
        "bad sampling",
    )
    delta = np.abs(angle[::2000] - [-39.0, *degrees])
    require(
        np.max(delta) < 1e-4 and abs(angle[-1]) < 1e-4 and np.min(np.diff(angle)) >= 0,
        "saved motion differs",
    )
    path = (angle - angle[0]) / (angle[-1] - angle[0])
    samples = np.arange(N + 1)
    t = samples / N
    old = t * t * (3 - 2 * t)
    contact = np.linspace(0.035, 0.965, 1000)
    shift = np.interp(contact, path, samples) - np.interp(contact, old, samples)
    return path, {
        "max_rotation_error_deg": float(delta.max()),
        "max_travel_change": float(np.abs(path - old).max()),
        "max_crossing_change_ms": float(np.abs(shift).max() / 48),
        "mean_abs_crossing_change_ms": float(np.abs(shift).mean() / 48),
        "travel_sha256": hashlib.sha256(path.astype("<f8")).hexdigest(),
    }


def synthesize(original, temp, stroke):
    """Only substitute the moving layer. Keep the first 20 ms and every stop sample."""
    from . import foley
    from .finish import pcm, require, sha

    old = original / "Audio"
    draft = temp / "Raw"
    info = foley.make_audio(draft, stroke=stroke)
    for name in (*info["stems"], "sound.json"):
        if name != "Focus.wav":
            require(sha(old / name) == sha(draft / name), "fixed stem drift")
    base = pcm(old / "Focus.wav")
    proposed = pcm(draft / "Focus.wav")
    source = pcm(old / "Mix.wav")
    require(np.array_equal(source, sum(pcm(old / n) for n in info["stems"])), "source sum")
    offset = np.arange(N)
    # Hold the release transient and blend over 30 ms on either side of the pull.
    envelope = foley._ease(np.minimum(offset - 960, N - 1 - offset) / 1440)
    change = np.zeros_like(source)
    change[START:END] = np.rint((proposed - base)[START:END] * envelope[:, None])
    active = np.flatnonzero(np.any(change, axis=1))
    require(active.size > 0 and active[0] > START + 960 and active[-1] < END - 1, "invalid change")
    mix = source + change
    dest = temp / "Audio"
    dest.mkdir()
    foley._write(dest / "Focus.wav", base + change)
    foley._write(dest / "Mix.wav", mix)
    require(np.array_equal(pcm(dest / "Mix.wav"), mix), "new mix differs")
    return {
        "first": int(active[0]),
        "last": int(active[-1]),
        "sample_frames_changed": int(active.size),
        "mix_file": sha(dest / "Mix.wav"),
        "focus": sha(dest / "Focus.wav"),
        "peak_pcm": int(np.max(np.abs(mix))),
        "pcm": hashlib.sha256(mix.astype("<i2")).hexdigest(),
    }


def audition(original, alternate, identity, program, temp):
    from .finish import blender, require

    file = temp / "Angle.npy"
    plan = json.loads((alternate / "ramp.json").read_bytes())
    require(plan["scene"] == identity, "plan identity")
    blender(program, "follow.py", alternate, identity, file)
    stroke, timing = align(np.load(file, allow_pickle=False), plan["degrees"])
    return {**timing, **synthesize(original, temp, stroke)}


if __name__ == "__main__":
    base, signature, dest = sys.argv[sys.argv.index("--") + 1 :]
    read_curve(Path(base), signature, Path(dest))
