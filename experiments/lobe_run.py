"""Trace one pinned conditional-transport arm through the instrumented Metal worker."""

import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

from . import continuation_native, continuation_verify, lobe_shader, relay_run
from .alloy_run import pack
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require
from .lumen_run import frames


def setup(build, name, scene, finish, shader):
    require(name in ("original", "edit") and scene in ("hero", "fill"), "Unknown take")
    meta = read(build / "build.json")
    base = build / scene
    native = continuation_native.worker()
    require(
        meta["profile"] == 2
        and meta["transfer"] == "shared"
        and meta["sha256"]["relay"] == digest(base / "relay")
        and meta["sha256"]["continuation.mm"] == sha256(native).hexdigest()
        and (build / "continuation.mm").read_bytes() == native
        and all(
            meta["sha256"][k] == digest(continuation_native.HERE / k)
            for k in ("alloy_accel.h", "fusion_oidn.h")
        ),
        "Mismatched worker",
    )
    data, code = relay_run.inputs(base, name, finish, shader)
    identity = {
        "build": digest(build / "build.json"),
        "name": name,
        "scene": scene,
        "project": data["project"],
        "triangles": data["triangles"],
        "code": code,
    }
    continuation_verify.pinned(identity, meta)
    return data, identity


def run(
    parent,
    finish,
    tag,
    *,
    policy,
    name="original",
    scene="hero",
    selected="1,48,96",
    height=1080,
    samples=4,
    seed=37,
    word=0,
    capture=False,
):
    start = perf_counter()
    require(type(tag) is str and tag.isascii() and tag.replace("-", "").isalnum(), "Bad run id")
    require(
        type(samples) is int
        and 1 <= samples <= 256
        and type(seed) is int
        and 0 <= seed < 2**31
        and height in (360, 1080)
        and type(height) is int
        and type(capture) is bool,
        "Invalid render settings",
    )
    chosen = frames(selected)
    build = parent / "build"
    base = build / scene
    width = height * 16 // 9
    program = lobe_shader.source((build / "fusion.metal").read_bytes(), policy, word)
    folder = parent / tag
    folder.mkdir(mode=0o700)
    shader = folder / "trace.metal"
    shader.write_bytes(program)
    data, identity = setup(build, name, scene, finish, shader)
    command = [(base / "relay").absolute(), shader.absolute(), "2"]
    if capture:
        command.append(folder.absolute())
    mode = lobe_shader.MODES[policy]
    with TemporaryFile() as inp, TemporaryFile() as log:
        pack(
            inp,
            data,
            base / ("export" + name) / "tri.bin",
            width,
            height,
            chosen,
            samples,
            mode,
            seed,
        )
        relay_run.append_lut(inp, finish / "agx.png")
        setup_s = perf_counter() - start
        writes, worker = relay_run.render(command, inp, log, folder, (width, height), chosen)
    wall_s = perf_counter() - start
    require(
        setup(build, name, scene, finish, shader) == (data, identity), "Input changed during trace"
    )
    for i, w in enumerate(writes, 1):
        if capture:
            raw = folder / f"probe-{i}.f32"
            require(raw.stat().st_size == 24 * width * height, "Bad probe")
            w["raw_sha256"] = digest(raw)
    result = {
        "schema": "lobe/1",
        **identity,
        "frames": chosen,
        "size": [width, height],
        "policy": policy,
        "word": word,
        "samples": samples,
        "seed": seed,
        "mode": mode,
        "capture": capture,
        "profile": 2,
        "writes": writes,
        "worker": worker,
        "wall_s": wall_s,
        "setup_s": setup_s,
    }
    continuation_verify.check_costs(result)
    write(folder / "result.json", result)
    print(tag, len(writes), round(wall_s, 4), flush=True)
    return result


def receipt(
    parent,
    finish,
    tag,
    *,
    policy,
    name="original",
    scene="hero",
    selected="1,48,96",
    height=1080,
    samples=4,
    seed=37,
    word=0,
    capture=False,
):
    build = parent / "build"
    folder = parent / tag
    shader = folder / "trace.metal"
    require(
        shader.read_bytes()
        == lobe_shader.source((build / "fusion.metal").read_bytes(), policy, word),
        "Unrecognized shader",
    )
    _, identity = setup(build, name, scene, finish, shader)
    r = read(folder / "result.json")
    width = height * 16 // 9
    expected = {
        "schema": "lobe/1",
        **identity,
        "frames": frames(selected),
        "size": [width, height],
        "policy": policy,
        "word": word,
        "samples": samples,
        "seed": seed,
        "mode": lobe_shader.MODES[policy],
        "capture": capture,
        "profile": 2,
    }
    require(
        all(type(r[k]) is type(v) and r[k] == v for k, v in expected.items()), "Changed condition"
    )
    matches(r, {"frames": expected["frames"], "size": expected["size"]})
    continuation_verify.check_costs(r)
    for i, (frame, w) in enumerate(zip(r["frames"], r["writes"], strict=True), 1):
        matches(w["worker"], {"index": i})
        matches(w, {"frame": frame})
        require(
            digest(folder / f"frame_{frame:04d}.png") == w["sha256"],
            "Changed frame",
        )
        raw = folder / f"probe-{i}.f32"
        if capture:
            require(
                raw.stat().st_size == 24 * width * height and digest(raw) == w["raw_sha256"],
                "Changed probe",
            )
        else:
            require("raw_sha256" not in w and not raw.exists(), "Unexpected probe")
    return r


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent", type=Path)
    p.add_argument("finish", type=Path)
    p.add_argument("tag")
    p.add_argument("policy", choices=tuple(lobe_shader.MODES))
    p.add_argument("--name", default="original")
    p.add_argument("--scene", default="hero")
    p.add_argument("--selected", default="1,48,96")
    for k, v in [("height", 1080), ("samples", 4), ("seed", 37), ("word", 0)]:
        p.add_argument("--" + k, type=int, default=v)
    p.add_argument("--capture", action="store_true")
    run(**vars(p.parse_args()))
