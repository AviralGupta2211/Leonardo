"""Matched real Relay movie deliveries using both verifier implementations."""

import argparse
from pathlib import Path

from . import duet, duet_bench, relay_run, relay_shader, stream_record, stream_relay, stream_sink
from .alloy_record import positive
from .alloy_transfer import build
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require


def schedule():
    for order in ("ab", "ba"):
        for shot in ("original", "edit"):
            pair = ("baseline", "duet")
            if (order == "ba") ^ (shot == "edit"):
                pair = pair[::-1]
            for arm in pair:
                yield order, shot, arm


def code():
    return {
        **duet_bench._sources(),
        "stream_relay.py": digest(Path(stream_relay.__file__)),
        "duet_record.py": digest(Path(__file__)),
    }


def inspect(base, finish, shader, folder, order, shot, arm):
    movie = folder / "movie.mp4"
    receipt = folder / "result.json"
    clock = read(folder / "clock.json")
    matches(clock, {"order": order, "shot": shot, "arm": arm, "receipt": digest(receipt)})
    scene, inputs = relay_run.inputs(base, shot, finish, shader)
    data = read(receipt)
    matches(
        data,
        {
            "shot": shot,
            "backend": "relay-stream",
            "code": inputs,
            "size": [1920, 1080],
            "frames": stream_relay.FRAMES,
            "project": scene["project"],
            "triangles": scene["triangles"],
            "samples": 2,
            "mode": 1,
            "iterations": 4,
            "seed": 37,
        },
    )
    worker, sink = data["worker"], data["sink"]
    stream_relay.validate_worker(worker["rows"], worker["wall_s"])
    positive(clock["cpu_s"], data["prep_s"], sink["verify_s"], sink["encode_s"])
    durations([worker["wall_s"]], sink["encode_s"])
    durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])
    durations([data["prep_s"], sink["wall_s"]], data["wall_s"])
    durations([data["wall_s"]], clock["wall_s"])
    hashes = sink["rgb_sha256"]
    require(len(hashes) == len(set(hashes)) == 96, "Missing or repeated frames")
    # Recheck with the independent established verifier, regardless of arm.
    verified = stream_sink._verify(movie, stream_relay.SIZE, hashes)
    matches(sink, verified)
    require(digest(receipt) == clock["receipt"], "Changed verification receipt")
    return {
        **clock,
        "inputs": inputs,
        "device": worker["rows"][0]["device"],
        "worker_s": worker["wall_s"],
        "encode_s": sink["encode_s"],
        "verify_s": sink["verify_s"],
        **verified,
    }


def study(base, alloy, finish, root, run):
    sources = code()
    shader = base / "kernels/joint.metal"
    expected = relay_shader.source(build(alloy), "joint")
    require(shader.read_bytes() == expected, "Different reference shader")
    if run:
        root.mkdir()
        write(root / "code.json", sources)
        for order, shot, arm in schedule():
            folder = root / f"{order}-{shot}-{arm}"
            fn = duet.render if arm == "duet" else stream_relay.render
            clock = stream_record.timed(
                lambda render=fn, name=shot, dest=folder: render(
                    base, name, finish, shader, dest, samples=2, mode=1, iterations=4
                )
            )
            clock.update(order=order, shot=shot, arm=arm, receipt=digest(folder / "result.json"))
            write(folder / "clock.json", clock)
            print(folder.name, clock["wall_s"], flush=True)
    rows, expected_frames = [], {}
    for order, shot, arm in schedule():
        folder = root / f"{order}-{shot}-{arm}"
        row = inspect(base, finish, shader, folder, order, shot, arm)
        hashes = row.pop("decoded_rgb_sha256")
        require(expected_frames.setdefault(shot, hashes) == hashes, "Different output pixels")
        rows.append(row)
    require(sources == read(root / "code.json") == code(), "Changed implementation")
    require(shader.read_bytes() == expected, "Changed control shader")
    return {
        "scope": "From audited export through verified movie, including render and encode",
        "code": sources,
        "rgb_sha256": expected_frames,
        "cases": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("base", "alloy", "finish", "root", "output"):
        p.add_argument(field, type=Path)
    p.add_argument("--run", action="store_true")
    args = vars(p.parse_args())
    output = args.pop("output")
    write(output, study(**args))
