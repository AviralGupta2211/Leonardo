"""Retain a verified mesh's local texture space when that is also a lathe frame."""

import argparse
import math
from pathlib import Path
from time import perf_counter

from .halo_run import digest, write
from .lathe_record import read
from .lathe_schema import load, require, validate_profile
from .recover_scene import assemble
from .recover_verify import verify


def align(mesh, form, scale):
    # The topology solver can choose any sector as zero and any axial origin.
    # A local-space roughness function observes *both* choices. Try the native
    # frame only if it is another certificate for this same complete surface.
    require(
        math.hypot(*form["center"][:2]) <= scale * 1e-7 and math.hypot(*form["q"][1:3]) <= 1e-7,
        "Tilted or displaced texture frame",
    )
    native = [(x, z) for x, y, z in mesh["vertices"] if x >= 0 and y == 0]
    require(len(native) == len(form["profile"]), "No unique sampled positive meridian")
    profile = []
    for r, z in form["profile"]:
        expected = (r, z + form["center"][2])
        i = min(range(len(native)), key=lambda k: math.dist(native[k], expected))
        p = native.pop(i)
        require(math.dist(p, expected) <= 1e-6 * scale, "Meridian differs from fitted shape")
        profile.append(list(p))
    validate_profile(profile)
    alt = {
        **form,
        "center": [0, 0, 0],
        "q": [1, 0, 0, 0],
        "profile": profile,
        "max_error": scale * 1e-6,
    }
    return alt, verify(mesh["vertices"], mesh["faces"], alt)


def adjust(root, source, name):
    start = perf_counter()
    earlier = read(root / (name + "-recovery.json"))
    file = root / (name + "-extract.json")
    design = source / (name + ".json")
    require(
        earlier["route"] == "analytic"
        and digest(file) == earlier["extraction"]
        and earlier["design"] == digest(design),
        "Unverified input",
    )
    data = read(file)
    proposals = []
    for mesh, old in zip(data["meshes"], earlier["meshes"], strict=True):
        form, checked = align(mesh, old["form"], old["certificate"]["scale"])
        proposals.append({"accepted": True, "form": form, "certificate": checked})
    doc = assemble(load(design), proposals, data["objects"], data["skipped_emitters"])
    dest = root / (name + "-local.json")
    write(dest, doc)
    report = {
        "source": earlier["extraction"],
        "design": earlier["design"],
        "candidate_sha256": digest(dest),
        "meshes": [q["certificate"] for q in proposals],
        "wall_s": perf_counter() - start,
    }
    write(root / (name + "-alignment.json"), report)
    print(name, "aligned", len(proposals), round(report["wall_s"], 3), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("source", type=Path)
    p.add_argument("name")
    a = p.parse_args()
    adjust(a.root, a.source, a.name)
