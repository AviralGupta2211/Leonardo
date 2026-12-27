"""Prepare or verify a private review. Keep everything except the Watch folder with the owner."""

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
from pathlib import Path

from . import ballot, movie

HERE = Path(__file__).resolve().parent
TAKES = ("A", "B")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def folder(path):
    require(path.is_dir(), "Expected directory")
    require(not any(p.is_symlink() for p in (*path.parents, path)), "Linked folder")


def regular(path):
    folder(path.parent)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected an unlinked regular file")


def sha(path):
    regular(path)
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pack(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def write(path, data):
    with path.open("xb") as f:
        f.write(data)


def selected(values, count):
    require(1 <= len(values) <= 12, "Select 1 to 12 focus frames")
    require(all(type(n) is int and 1 <= n <= count for n in values), "Focus outside film")
    require(len(set(values)) == len(values), "Duplicate focus frame")
    return sorted(values)


def stills(watch, letter, focus):
    # The filter is built exclusively from checked frame numbers. The input is a local copy.
    choose = "+".join(f"eq(n\\,{i - 1})" for i in focus)
    pattern = str(watch.absolute()).replace("%", "%%") + "/" + letter + "-%02d.png"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-xerror",
            "-threads",
            "2",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-i",
            watch / (letter + ".mp4"),
            "-map",
            "0:v:0",
            "-vf",
            "select=" + choose,
            "-fps_mode",
            "passthrough",
            "-an",
            "-pix_fmt",
            "rgb24",
            "-threads:v",
            "2",
            "-c:v",
            "png",
            "-compression_level",
            "2",
            "-start_number",
            "1",
            "-f",
            "image2",
            pattern,
        ],
        stdin=subprocess.DEVNULL,
        check=True,
        timeout=600,
    )


def player(config):
    # Never embed paths, labels, notes or any media-controlled strings in markup.
    template = (HERE / "room.html").read_bytes()
    require(template.count(b"%%SESSION%%") == 1, "Bad template")
    token = pack(config).strip()
    require(not set(b"<>&'") & set(token), "Invalid display data")
    return template.replace(b"%%SESSION%%", token)


def inventory(watch, count):
    folder(watch)
    names = {"index.html", "A.mp4", "B.mp4"}
    names.update(f"{a}-{n:02}.png" for a in TAKES for n in range(1, count + 1))
    require({p.name for p in watch.iterdir()} == names, "Wrong watch files")
    return {name: sha(watch / name) for name in sorted(names)}


def prepare(first: Path, second: Path, output: Path, focus):
    sources = {"first": first.absolute(), "second": second.absolute()}
    output = output.absolute()
    folder(output.parent)
    if os.path.lexists(output):
        raise FileExistsError(output)
    for src in sources.values():
        regular(src)
    records = {k: movie.inspect(p).copy() for k, p in sources.items()}
    digests = {k: r.pop("sha256") for k, r in records.items()}
    spec = records["first"]
    require(spec == records["second"], "The pictures or clocks disagree")
    require(digests["first"] != digests["second"], "Identical movies")
    focus = selected(focus, spec["frames"])
    names = list(sources)
    if secrets.randbelow(2):
        names.reverse()
    order = dict(zip(TAKES, names, strict=True))
    key = {
        "id": secrets.token_hex(16),
        "frames": spec["frames"],
        "nonce": secrets.token_hex(32),
        "order": order,
        "sources": digests,
    }
    config = {
        "id": key["id"],
        "commitment": hashlib.sha256(pack(key)).hexdigest(),
        "focus": focus,
        **spec,
    }
    output.mkdir(mode=0o700)
    watch = output / "Watch"
    watch.mkdir(mode=0o700)
    write(output / "Owner.json", pack(key))
    # Create both movies first. Source timestamps and path names stay out of the review.
    for k in TAKES:
        name = order[k]
        path = watch / (k + ".mp4")
        with sources[name].open("rb") as src, path.open("xb") as dest:
            shutil.copyfileobj(src, dest)
        require(sha(path) == digests[name], "Copy differs")
        stills(watch, k, focus)
    write(watch / "index.html", player(config))
    files = inventory(watch, len(focus))
    require({k: sha(v) for k, v in sources.items()} == digests, "Source changed")
    receipt = output / "Receipt.json"
    write(receipt, pack({"player": config, "files": files}))
    return sha(receipt)


def read_small(path):
    regular(path)
    require(path.stat().st_size <= 1_048_576, "Record too large")
    return path.read_bytes()


def verify(output, receipt):
    output = output.absolute()
    folder(output)
    require(re.fullmatch("[0-9a-f]{64}", receipt), "Expected a trusted SHA-256")
    data = read_small(output / "Receipt.json")
    require(hashlib.sha256(data).hexdigest() == receipt, "Receipt changed")
    record = json.loads(data)
    config = record["player"]
    raw = read_small(output / "Owner.json")
    require(hashlib.sha256(raw).hexdigest() == config["commitment"], "Owner record changed")
    key = json.loads(raw)
    focus = selected(config["focus"], config["frames"])
    require(key["frames"] == config["frames"] and key["id"] == config["id"], "Wrong session")
    files = inventory(output / "Watch", len(focus))
    require(files == record["files"], "Viewing copy changed")
    for k in TAKES:
        require(files[k + ".mp4"] == key["sources"][key["order"][k]], "Incorrect assignment")
    return raw


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    prep = commands.add_parser("prepare")
    prep.add_argument("first", type=Path)
    prep.add_argument("second", type=Path)
    prep.add_argument("job", type=Path)
    prep.add_argument("--focus", type=int, nargs="+", action="extend", required=True)
    for name in ("verify", "decode"):
        cmd = commands.add_parser(name)
        cmd.add_argument("job", type=Path)
        cmd.add_argument("receipt", help="trusted SHA-256 printed by prepare")
        if name == "decode":
            cmd.add_argument("ballot", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            result = {"receipt": prepare(args.first, args.second, args.job, args.focus)}
        else:
            raw = verify(args.job, args.receipt)
            result = {"verified": True}
            if args.action == "decode":
                result = ballot.decode(raw, read_small(args.ballot.absolute()))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))


if __name__ == "__main__":
    main()
