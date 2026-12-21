"""Reopen the delivery ledger and score decoded movies against frozen development controls."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path

from PIL import Image

from . import (
    alloy_control,
    dispatch_control,
    dispatch_run,
    forge_design,
    relay_run,
    stream_record,
    stream_relay,
    take_metrics,
    witness_math,
)
from .alloy_record import positive
from .alloy_transfer import build
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require
from .quota_record import references
from .relay_shader import source
from .stream_relay import FRAMES, SIZE


def check_components(timing, cycles):
    parts = [timing[k] for k in ("stage_s", "audit_s", "inspect_s", "certify_s")]
    positive(*parts)
    if cycles:
        require(timing["extract_s"] == 0, "Cycles extraction")
    else:
        positive(timing["extract_s"])
    durations([*parts, timing["extract_s"]], timing["wall_s"])


def check_time(clock, delivery, build_record, movie):
    check_components(build_record["timing"], delivery["route"].startswith("cycles"))
    positive(
        clock["cpu_s"],
        clock["peak_rss_bytes"],
        delivery["build_s"],
        delivery["render_archive_s"],
        build_record["timing"]["wall_s"],
        movie["wall_s"],
    )
    durations([delivery["build_s"], delivery["render_archive_s"]], clock["wall_s"])
    durations([build_record["timing"]["wall_s"]], delivery["build_s"])
    durations([movie["wall_s"]], delivery["render_archive_s"])
    sink = movie["sink"]
    positive(movie["prep_s"], sink["encode_s"], sink["verify_s"])
    durations([movie["prep_s"], sink["wall_s"]], movie["wall_s"])
    durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])


def check_project(root, shot, route, base):
    design = root / "design"
    request, payload = dispatch_run.plan(shot)
    require(payload == (base / "design" / f"{shot}.json").read_bytes(), "Reference request")
    require(payload == (design / f"{shot}.json").read_bytes(), "Changed request")
    receipt = design / f"{shot}-receipt.json"
    record = read(receipt)
    report = design / f"{shot}-report.json"
    observed = read(report.with_suffix(".measured.json"))
    project = digest(design / f"{shot}.blend")
    source_info = alloy_control.inputs(design, shot)
    matches(read(report), {"passed": True, "failures": [], "frames_checked": 96})
    matches(
        record,
        {
            "shot": shot,
            "preset": "hero",
            "blender": read(report)["blender"],
            "geometry": forge_design.inspect(observed),
            "clearance": forge_design.certify(observed),
            "frames_checked": 96,
        },
    )
    for name in ("geometry", "clearance"):
        matches(record[name], {"passed": True})
    matches(
        source_info, {"measured_sha256": digest(base / "design" / f"{shot}-report.measured.json")}
    )
    expected = {
        f"design/{shot}{ext}"
        for ext in (".json", ".blend", "-report.json", "-report.measured.json")
    }
    if route.startswith("cycles"):
        require(record["triangles"] is None, "Unexpected export")
    else:
        check = forge_design.shot(
            root, shot, payload, forge_design.read_plan(payload), "hero", None
        )
        forge_design.check_receipt(receipt, check)
        for leaf in ("tri.bin", "scene.json"):
            expected.add(f"export{shot}/{leaf}")
        # Compare every exported pose, material, mesh and camera. Each fresh
        # Blender file also carries its own unique project hash.
        folder = f"export{shot}"
        reference = read(base / folder / "scene.json")
        require(digest(base / folder / "tri.bin") == reference["triangles"], "Changed geometry")
        require(
            read(root / folder / "scene.json") == {**reference, "project": project},
            "Different exported scene",
        )
    require(record["sha256"] == {p: digest(root / p) for p in expected}, "Build inventory")
    return record, {
        "shot": shot,
        "route": route,
        "request": request,
        "project": project,
        "build_receipt": digest(receipt),
        "movie_receipt": digest(root / "movie/result.json"),
    }


def control(root, shot, samples):
    return {
        **alloy_control.inputs(root / "design", shot),
        "backend": "cycles",
        "size": list(SIZE),
        "frames": FRAMES,
        "samples": samples,
        "seed": 37,
        "adaptive": 0.05,
        "denoise": True,
    }


def check_renderer(root, shot, route, movie, base, alloy, finish):
    sink, worker = movie["sink"], movie["worker"]
    if route.startswith("cycles"):
        expected = control(root, shot, int(route[6:]))
        matches(movie, {"backend": "cycles-stream", "project": expected["project"]})
        frames = root / "movie/frames"
        matches(read(frames / "job.json"), {**expected, "dest": str(frames.resolve())})
        result = alloy_control.verify(frames, expected, worker["worker"])
        require(result == worker, "Mismatched Cycles worker output")
        dispatch_control.check_readback(frames, sink["rgb_sha256"])
        trace = worker["worker"]["wall_s"]
        device = worker["devices"]
    else:
        kernel, spp, mode, steps = ("joint", 2, 1, 4) if route == "rapid" else ("tangent", 8, 2, 3)
        shader = root / f"{kernel}.metal"
        require(shader.read_bytes() == source(build(alloy), kernel), "Wrong kernel")
        require(digest(root / "relay") == digest(base / "relay"), "Wrong binary")
        scene, code = relay_run.inputs(root, shot, finish, shader)
        matches(
            movie,
            {
                "backend": "relay-stream",
                "code": code,
                "project": scene["project"],
                "triangles": scene["triangles"],
                "size": list(SIZE),
                "frames": FRAMES,
                "seed": 37,
                "samples": spp,
                "mode": mode,
                "iterations": steps,
            },
        )
        trace = worker["wall_s"]
        stream_relay.validate_worker(worker["rows"], trace)
        device = [worker["rows"][0]["device"]]
    durations([trace], sink["encode_s"])
    return trace, device


def frozen_control(base, shot):
    folder = base / f"cycles{shot}"
    r = read(folder / "result.json")
    checked = alloy_control.verify(folder, control(base, shot, 8), r["worker"])
    matches(r, checked)
    return folder, {str(row["frame"]): row["sha256"] for row in checked["writes"]}


def reference_frame(reference, i):
    folder, hashes = reference
    path = folder / f"frame_{i:04d}.png"
    require(not path.is_symlink() and path.is_file(), "Invalid reference file")
    data = path.read_bytes()
    # alloy_control.verify validated the format of precisely these bytes.
    require(hashlib.sha256(data).hexdigest() == hashes[str(i)], "Changed reference frame")
    with Image.open(BytesIO(data), formats=["PNG"]) as img:
        return img.copy()


def score(movie, sink, reference, shot, controls):
    rows, probes = [], []
    previous = None
    hashes = sink["rgb_sha256"]
    require(len(set(hashes)) == len(FRAMES), "Duplicate frames")
    matches(sink, {"movie_sha256": digest(movie), "decoded_rgb_sha256": hashes})
    for i, pixel, sha in zip(FRAMES, stream_record.decode(movie, sink), hashes, strict=True):
        require(hashlib.sha256(pixel).hexdigest() == sha, "Different RGB readback")
        image = Image.frombytes("RGB", SIZE, pixel)
        ref = reference_frame(reference, i)
        row, previous = take_metrics._measure(i, ref, image, previous)
        rows.append(row)
        if (shot, i) in controls:
            probes.append({"frame": i, **witness_math.measure(image, *controls[shot, i])})
    require(digest(movie) == sink["movie_sha256"], "Changed MP4")
    result = take_metrics._summary(rows, SIZE)
    result["failed_local_frames"] = sum(
        r["min_block_ssim"] < take_metrics._LIMITS["min_ssim"] for r in result.pop("frame_metrics")
    )
    return result, probes


def inspect(root, shot, route, base, alloy, finish, controls, reference):
    require(route in dispatch_run.ROUTES, "Unsupported route")
    clock = read(root / "clock.json")
    matches(clock, {"receipt": digest(root / "delivery.json")})
    d = read(root / "delivery.json")
    record, expected = check_project(root, shot, route, base)
    matches(d, expected)
    movie = read(root / "movie/result.json")
    matches(movie, {"project": d["project"], "shot": shot})
    matches(movie["sink"], {"movie_sha256": d["movie"]})
    check_time(clock, d, record, movie)
    trace, device = check_renderer(root, shot, route, movie, base, alloy, finish)
    sink = movie["sink"]
    quality, probes = score(root / "movie/movie.mp4", sink, reference, shot, controls)
    return {
        **d,
        "clock": clock,
        "trace_worker_s": trace,
        "device": device,
        "sink_verify_s": sink["verify_s"],
        "components": record["timing"],
        "quality": quality,
        "probes": probes,
        "rgb_sha256": sink["rgb_sha256"],
    }


def study(base, alloy, finish, root, routes):
    controls, hashes = references(base)
    require(routes and len(set(routes)) == len(routes), "Expected distinct routes")
    rows, manifest = [], {}
    for shot in ("original", "edit"):
        reference = frozen_control(base, shot)
        manifest[shot] = reference[1]
        for route in routes:
            folder = root / f"{route}-{shot}"
            row = inspect(folder, shot, route, base, alloy, finish, controls, reference)
            print(folder.name, row["clock"]["wall_s"], row["quality"]["defects"], flush=True)
            rows.append(row)
    return {
        "scope": "mechanical request through verified movie before external review",
        "delivery_qualified": False,
        "controls": hashes,
        "cycles8_png_sha256": manifest,
        "results": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "alloy", "finish", "root", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("routes", nargs="+", choices=dispatch_run.ROUTES)
    write_args = vars(p.parse_args())
    destination = write_args.pop("output")
    write(destination, study(**write_args))
