"""Recover revolved parts and their motion from anonymous geometry. Fail closed on a partial fit."""

import argparse
import copy
import math
from pathlib import Path
from time import perf_counter

from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import load, require, validate, validate_profile
from .recover_fit import fit
from .recover_verify import verify


def multiply(a, b):
    w, x, y, z = a
    t, u, v, s = b
    return (
        w * t - x * u - y * v - z * s,
        w * u + t * x + y * s - z * v,
        w * v + t * y + z * u - x * s,
        w * s + t * z + x * v - y * u,
    )


def rotate(p, q):
    return multiply(multiply(q, (0, *p)), (q[0], -q[1], -q[2], -q[3]))[1:]


def compose(pose, form):
    q = pose[3:]
    require(abs(math.hypot(*q) - 1) < 1e-5, "Rigid pose required")
    q = [v / math.hypot(*q) for v in q]
    offset = rotate(form["center"], q)
    return [*(x + y for x, y in zip(pose[:3], offset, strict=True)), *multiply(q, form["q"])]


def classify(meshes):
    proposals = []
    for j, mesh in enumerate(meshes):
        vertices, faces = mesh["vertices"], mesh["faces"]
        result = {"index": j, "vertices": len(vertices), "faces": len(faces), "accepted": False}
        begin = perf_counter()
        try:
            form = fit(vertices, faces)
            require(form["sectors"] == 192, "Unsupported tessellation")
            result["fit_s"] = perf_counter() - begin
            start = perf_counter()
            audit = verify(vertices, faces, form)
            validate_profile(form["profile"])
            result.update(
                verify_s=perf_counter() - start, certificate=audit, form=form, accepted=True
            )
        except ValueError as e:
            result["reason"] = str(e)
        result["wall_s"] = perf_counter() - begin
        proposals.append(result)
    return proposals


def check_motion(look, objects):
    # Compare pre-composition world poses to independently authored and
    # Blender-audited tracks. Do not reuse rotate() or compose() here.
    reference = {v["id"]: v["poses"] for v in look["objects"]}
    position = quaternion = 0.0
    for obj in objects:
        rows = reference[obj["id"]]
        require(len(rows) == len(obj["poses"]) == 96, "Incomplete motion")
        for p, q in zip(rows, obj["poses"], strict=True):
            d = math.dist(p[:3], q[:3])
            e = min(math.dist(p[3:], q[3:]), math.dist(p[3:], [-x for x in q[3:]]))
            require(d <= 1e-6 and e <= 1e-6, "Extracted motion differs from audited track")
            position = max(position, d)
            quaternion = max(quaternion, e)
    return {"max_position_error": position, "max_quaternion_chord": quaternion}


def assemble(look, proposal, objects, skipped):
    # Only call this step after fitting every unique unlabelled geometry.
    # Cameras, lights, material associations and units come from the shared look.
    require(
        {v["id"] for v in look["lights"]} == set(skipped) and len(skipped) == len(look["lights"]),
        "Unexpected emitters",
    )
    mapping = {v["id"]: v["material"] for v in look["objects"]}
    require(
        len(mapping) == len(objects) and set(mapping) == {v["id"] for v in objects},
        "Missing or duplicate parts",
    )
    require(all(v["accepted"] for v in proposal), "Partial reconstruction, keep Blender")
    require(all(v["form"]["sectors"] == 192 for v in proposal), "Unsupported tessellation")
    used = {v["mesh"] for v in objects}
    require(
        used == set(range(len(proposal))) and all(type(v["mesh"]) is int for v in objects),
        "Inconsistent mesh assignments",
    )
    check_motion(look, objects)
    parts = []
    for v in objects:
        form = proposal[v["mesh"]]["form"]
        parts.append(
            {
                "id": v["id"],
                "material": mapping[v["id"]],
                "profile": form["profile"],
                "poses": [compose(p, form) for p in v["poses"]],
            }
        )
    return validate({**look, "objects": parts})


def reject_tests(meshes):
    # Apply three independent corruptions to one representative large object.
    # Never mutate the saved input. Run the entire classifier on each copy.
    mesh = max(meshes, key=lambda v: len(v["vertices"]))
    vertices = mesh["vertices"]
    scale = max(math.dist(p, vertices[0]) for p in vertices)
    output = {}
    for fault in ("deformation", "missing_face", "reversed_winding"):
        sample = copy.deepcopy(mesh)
        if fault == "deformation":
            sample["vertices"][0][0] += 0.025 * scale
        elif fault == "missing_face":
            sample["faces"].pop()
        else:
            sample["faces"][0].reverse()
        output[fault] = classify([sample])[0]
    return output


def recover(root, source, name):
    begin = perf_counter()
    file = root / (name + "-extract.json")
    design = source / (name + ".json")
    blend = source / (name + ".blend")
    audit = source / (name + "-audit.json")
    original = digest(blend)
    data = read(file)
    require(data["blend_sha256"] == original, "Extraction from different project")
    matches(
        read(audit),
        {
            "blend_sha256": original,
            "source_sha256": digest(design),
            "passed": True,
            "frames_checked": 96,
        },
    )
    report = {
        "project": original,
        "extraction": digest(file),
        "design": digest(design),
        "audit": digest(audit),
    }
    meshes = data["meshes"]
    proposals = classify(meshes)
    objects = data["objects"]
    report.update(
        meshes=proposals,
        instances=len(objects),
        vertex_count=sum(v["vertices"] for v in proposals),
        face_count=sum(v["faces"] for v in proposals),
        verified_meshes=sum(v["accepted"] for v in proposals),
    )
    report["verified_objects"] = sum(proposals[o["mesh"]]["accepted"] for o in objects)
    report["route"] = "original"
    if len(proposals) == report["verified_meshes"]:
        try:
            result = assemble(load(design), proposals, objects, data["skipped_emitters"])
        except ValueError as exc:
            report["reason"] = str(exc)
        else:
            dest = root / (name + ".json")
            write(dest, result)
            report.update(route="analytic", candidate_sha256=digest(dest))
    report.update(recovery_s=perf_counter() - begin)
    report["faults"] = reject_tests(meshes)
    require(
        digest(blend) == original
        and digest(design) == report["design"]
        and digest(file) == report["extraction"],
        "Original input changed",
    )
    write(root / (name + "-recovery.json"), report)
    print(
        name,
        report["route"],
        report["verified_meshes"],
        len(proposals),
        report["verified_objects"],
        report["instances"],
        round(report["recovery_s"], 3),
        flush=True,
    )
    require(not any(row["accepted"] for row in report["faults"].values()), "Failed rejection")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("source", type=Path)
    p.add_argument("name")
    a = p.parse_args()
    recover(a.root, a.source, a.name)
