"""Assemble a local inspection room from the authenticated full-frame movies."""

import argparse
import json
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from PIL import Image

from .alloy_cycles import digest
from .lathe_schema import require

HOME = Path(__file__).resolve().parents[1]
STUDIES = {
    "direct": ("66-direct", "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26"),
    "sustain": ("68-sustain", "42c103128bf479074f0d74702a324091e7db9fe5487f84577f0434cb6e45f266"),
    "net": ("74-fluxfilm", "824f456fa6d8b3204b34ed62ca6b945cc61ed54d401b7833f4c7d8f59f4c2c4d"),
}
SHOTS = ("original", "edit")
CONVERT = "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p"
VIEW = [
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
    "-c:v",
    "libx264",
    "-preset",
    "veryfast",
    "-crf",
    "14",
    "-threads",
    "3",
    "-an",
    "-movflags",
    "+faststart",
]


def studies():
    out = {}
    for route, (folder, pin) in STUDIES.items():
        body = (HOME / "evidence" / folder / "study.json").read_bytes()
        require(sha256(body).hexdigest() == pin, "Unrecognized study")
        out[route] = json.loads(body)["shots"]
    return out


def timeline(reports):
    out = {}
    for shot in SHOTS:
        base = reports["direct"][shot]
        target = base["clock"]["wall_s"]
        item = out[shot] = {"direct": target}
        for route in ("sustain", "net"):
            row = reports[route][shot]
            q = row["quality"]
            frames = q["frame_metrics"]
            require([f["frame"] for f in frames] == list(range(1, 97)), "Broken timeline")
            reference = row["control"]["movie"] if route == "sustain" else row["direct_movie"]
            require(reference == base["movie"], "Crossed references")
            item[route] = {
                "charged": row["charged_wall_s"] if route == "sustain" else row["end_to_end_s"],
                "success": row["clock"]["wall_s"] if route == "sustain" else row["end_to_end_s"],
                "passed": q["passed"],
                "worst": q["min_block_frame"],
                "frames": frames,
            }
    return out


def ff(*args):
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-n", *args], check=True, timeout=300
    )


def check_picture(image, expected):
    with Image.open(image) as im:
        require(im.size == (1920, 1080) and im.mode == "RGB", "Expected native RGB")
        require(sha256(im.tobytes()).hexdigest() == expected, "Incorrect inspection still")


def check_view(path, w, n):
    result = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,nb_frames",
            "-of",
            "json",
            path,
        ],
        timeout=30,
    )
    require(
        json.loads(result)["streams"]
        == [{"width": w, "height": 1080, "r_frame_rate": "24/1", "nb_frames": str(n)}],
        "Wrong viewing copy",
    )


def verify(dest, reports):
    for shot in SHOTS:
        frame = reports["net"][shot]["quality"]["min_block_frame"]
        for route in STUDIES:
            row = reports[route][shot]
            stem = f"{route}-{shot}"
            require(digest(dest / "masters" / (stem + ".mp4")) == row["movie"], "Changed master")
            require(
                digest(dest / "projects" / (stem + ".blend")) == row["project"], "Changed project"
            )
            check_picture(dest / "media" / (stem + ".png"), row["rgb_sha256"][frame - 1])
        check_view(dest / "media" / (shot + ".mp4"), 1920, 96)
        for arm in ("net", "sustain"):
            check_view(dest / "media" / f"compare-{arm}-{shot}.mp4", 3840, 96)
    check_view(dest / "Leonardo-III.mp4", 1920, 192)


def media(delivery, runs, dest, reports):
    for name in ("projects", "masters", "media"):
        (dest / name).mkdir()
    for shot, attempt in zip(SHOTS, ("0001", "0002"), strict=True):
        sources = {
            "direct": delivery / "direct3" / f"direct3-{shot}",
            "sustain": runs / "sustain" / shot / attempt,
            "net": runs / "fluxfilm1" / shot / "1",
        }
        frame = reports["net"][shot]["quality"]["min_block_frame"]
        paths = {}
        for arm, folder in sources.items():
            row = reports[arm][shot]
            stem = f"{arm}-{shot}"
            src = folder / "movie/movie.mp4"
            project = folder / "design" / (shot + ".blend")
            require(
                digest(src) == row["movie"] and digest(project) == row["project"], "Wrong archive"
            )
            movie = paths[arm] = dest / "masters" / (stem + ".mp4")
            shutil.copyfile(src, movie)
            shutil.copyfile(project, dest / "projects" / (stem + ".blend"))
            ff(
                "-threads",
                "2",
                "-i",
                movie,
                "-vf",
                f"select=eq(n\\,{frame - 1})",
                "-frames:v",
                "1",
                "-pix_fmt",
                "rgb24",
                "-threads",
                "2",
                dest / "media" / (stem + ".png"),
            )
        ff(
            "-threads",
            "2",
            "-i",
            paths["sustain"],
            "-filter_threads",
            "1",
            "-vf",
            CONVERT,
            *VIEW,
            dest / "media" / f"{shot}.mp4",
        )
        for arm in ("net", "sustain"):
            ff(
                "-threads",
                "2",
                "-i",
                paths["direct"],
                "-threads",
                "2",
                "-i",
                paths[arm],
                "-filter_complex_threads",
                "1",
                "-filter_complex",
                "[0:v][1:v]hstack=inputs=2," + CONVERT,
                *VIEW,
                "-g",
                "12",
                dest / "media" / f"compare-{arm}-{shot}.mp4",
            )
    cuts = dest / "two-takes.txt"
    cuts.write_text("file 'media/original.mp4'\nfile 'media/edit.mp4'\n")
    ff(
        "-f",
        "concat",
        "-safe",
        "1",
        "-i",
        cuts,
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        dest / "Leonardo-III.mp4",
    )


def pages(dest, reports):
    data = timeline(reports)
    (dest / "data.js").write_text(
        "window.films = " + json.dumps(data, separators=(",", ":"), allow_nan=False) + ";\n"
    )
    for ext in ("html", "js", "css"):
        shutil.copyfile(
            Path(__file__).with_suffix("." + ext),
            dest / ("index.html" if ext == "html" else "fieldbook." + ext),
        )


def pack(delivery, runs, dest):
    require(not dest.is_symlink() and not dest.exists(), "Choose a new location")
    for source in (delivery, runs):
        require(not dest.resolve().is_relative_to(source.resolve()), "Output inside archive")
    reports = studies()
    dest.mkdir(parents=True)
    media(delivery, runs, dest, reports)
    verify(dest, reports)
    pages(dest, reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("delivery", "runs", "dest"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    pack(args.delivery, args.runs, args.dest)
