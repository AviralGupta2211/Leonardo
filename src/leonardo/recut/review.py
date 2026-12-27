"""An SDR viewing copy for direction. The numbered pictures and PCM own the edit."""

import json
import subprocess
from pathlib import Path


def _run(command):
    job = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    if job.returncode or job.stderr:
        error = job.stderr[-500:].decode(errors="replace")
        raise ValueError(f"{command[0]} failed ({job.returncode}) {error}")
    return job.stdout


def check(movie, plan):
    fields = (
        "stream=codec_type,codec_name,width,height,time_base,start_pts,duration_ts,pix_fmt,"
        "sample_rate,channels:frame=media_type,pts"
    )
    report = json.loads(
        _run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-i",
                movie,
                "-of",
                "json",
                "-show_entries",
                fields,
            ]
        )
    )
    streams = report["streams"]
    expected = plan["frames"] * 2000
    if len(streams) != 2 or any(
        (s.get("time_base"), s.get("start_pts"), s.get("duration_ts")) != ("1/48000", 0, expected)
        for s in streams
    ):
        raise ValueError("Review tracks must start together and end on the last sample")
    video, sound = streams
    if (video.get("codec_name"), video.get("width"), video.get("height"), video.get("pix_fmt")) != (
        "h264",
        *plan["size"],
        "yuv420p",
    ) or (sound.get("codec_name"), sound.get("sample_rate"), sound.get("channels")) != (
        "aac",
        "48000",
        2,
    ):
        raise ValueError("Wrong review format")
    pts = [r.get("pts") for r in report["frames"] if r.get("media_type") == "video"]
    if pts != list(range(0, expected, 2000)):
        raise ValueError("The review changed the picture clock")
    _run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-i",
            movie,
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-f",
            "null",
            "-",
        ]
    )


def encode(folder, plan):
    pattern = Path(str(folder.absolute()).replace("%", "%%")) / "Pictures/%04d.png"
    movie = folder / "Review.mp4"
    video = "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p"
    _run(
        [
            "ffmpeg",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-xerror",
            "-filter_threads",
            "2",
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-protocol_whitelist",
            "file",
            "-f",
            "image2",
            "-threads",
            "2",
            "-i",
            pattern,
            "-protocol_whitelist",
            "file",
            "-f",
            "wav",
            "-i",
            folder / "Mix.wav",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map_chapters",
            "-1",
            "-map_metadata",
            "-1",
            "-vf",
            video,
            "-c:v",
            "libx264",
            "-crf",
            "13",
            "-threads:v",
            "4",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-colorspace",
            "bt709",
            "-color_range",
            "tv",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-video_track_timescale",
            "48000",
            "-movie_timescale",
            "48000",
            "-use_editlist",
            "1",
            "-movflags",
            "+faststart",
            movie,
        ]
    )
    return movie
