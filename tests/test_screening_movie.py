"""Small synthetic controls for blind review movie inspection."""

import hashlib
import json
import shutil
import struct
import subprocess

import pytest

from experiments.screening.movie import inspect


def _movie(folder, *options, frames=6, delta=0, extra_input=()):
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("Requires FFmpeg and ffprobe")
    path = folder / "screening copy.mp4"
    video = f"testsrc2=size=32x24:rate=24,trim=end_frame={frames}"
    audio = f"anullsrc=r=48000:cl=stereo,atrim=end_sample={frames * 2000 + delta}"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            video,
            "-f",
            "lavfi",
            "-i",
            audio,
            *extra_input,
            "-c:v",
            "libx264",
            "-threads:v",
            "1",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movie_timescale",
            "48000",
            "-video_track_timescale",
            "48000",
            "-movflags",
            "+faststart",
            *options,
            path,
        ],
        check=True,
    )
    return path


@pytest.mark.parametrize("frames", [2, 64, 96, 360, 1440])
def test_presentation_samples_and_original_bytes(tmp_path, frames):
    # 64 frames fill whole AAC packets. The other lengths need end trimming.
    path = _movie(tmp_path, frames=frames)
    original = path.read_bytes()
    assert inspect(path) == {
        "frames": frames,
        "width": 32,
        "height": 24,
        "fps": 24,
        "sample_rate": 48000,
        "samples": 2000 * frames,
        "sha256": hashlib.sha256(original).hexdigest(),
    }
    assert path.read_bytes() == original


def test_track_order_and_exact_video_time_base(tmp_path):
    path = _movie(tmp_path, "-map", "1:a", "-map", "0:v", "-video_track_timescale", "12288")
    assert inspect(path)["samples"] == 12000


def test_short_final_packet_with_no_edit_list(tmp_path):
    # Present the encoder delay at zero. The final packet can report its
    # short duration and the corresponding padding at the same time.
    path = _movie(
        tmp_path, "-bf", "0", "-use_editlist", "0", "-af", "asetpts=PTS+1024", delta=-1024
    )
    assert inspect(path)["samples"] == 12000


@pytest.mark.parametrize("frames", [1, 1441])
def test_frame_limits(tmp_path, frames):
    path = _movie(tmp_path, frames=frames)
    with pytest.raises(ValueError):
        inspect(path)


@pytest.mark.parametrize("delta", [-1, 1])
def test_one_sample_mismatch(tmp_path, delta):
    path = _movie(tmp_path, delta=delta)
    with pytest.raises(ValueError):
        inspect(path)


def test_priming_shift_with_matching_duration(tmp_path):
    path = _movie(tmp_path, "-af", "asetpts=PTS+1", delta=-1)
    with pytest.raises(ValueError):
        inspect(path)


def test_irregular_pts_with_matching_totals(tmp_path):
    # One tick late in the middle, with the same average rate and endpoints.
    path = _movie(
        tmp_path,
        "-vf",
        r"settb=1/48000,setpts=PTS+if(eq(N\,3)\,1\,0)",
        "-fps_mode",
        "passthrough",
        "-enc_time_base:v",
        "1:48000",
        frames=8,
    )
    with pytest.raises(ValueError):
        inspect(path)


@pytest.mark.parametrize(
    "options",
    [
        ("-af", r"asetpts=PTS+if(eq(N\,4096)\,1\,0)"),
        ("-vf", "setpts=PTS+1"),
        ("-vf", "scale=3842:24"),
        ("-vf", "setsar=2/1"),
        ("-pix_fmt", "yuv444p"),
        ("-c:v", "mpeg4"),
        ("-c:a", "alac"),
        ("-ac", "1"),
        ("-ar", "44100"),
        ("-an",),
        ("-map", "0:v", "-map", "1:a", "-map", "1:a"),
        ("-f", "mov"),
        ("-metadata", "title=Take B"),
        ("-metadata", "location=+00.0000+000.0000/"),
        ("-metadata:s:v", "handler_name=Take B"),
        ("-metadata:s:a", "language=eng"),
    ],
)
def test_rejects_incompatible_or_identifying_media(tmp_path, options):
    path = _movie(tmp_path, *options)
    with pytest.raises(ValueError):
        inspect(path)


def test_truncated_faststart_movie(tmp_path):
    original = _movie(tmp_path).read_bytes()
    damaged = tmp_path / "truncated.mp4"
    damaged.write_bytes(original[:-1])
    with pytest.raises(ValueError):
        inspect(damaged)


@pytest.mark.parametrize(
    "change",
    [
        "clock",
        "track",
        "media",
        "edit",
        "rate",
        "matrix",
        "rotate",
        "size",
        "repeat",
        "bad box",
    ],
)
def test_disagreeing_headers_and_transforms(tmp_path, change):
    path = _movie(tmp_path, frames=24)
    data = bytearray(path.read_bytes())
    movie, video, media, edit = (
        data.index(tag) + 4 for tag in (b"mvhd", b"tkhd", b"mdhd", b"elst")
    )
    if change == "clock":
        # FFprobe can return one second from the packets despite all three
        # presentation headers declaring a three-second video.
        for pos in (movie + 16, video + 20, edit + 8):
            struct.pack_into(">I", data, pos, 3 * 48000)
    elif change == "rotate":
        struct.pack_into(">9i", data, video + 40, 0, -65536, 0, 65536, 0, 0, 0, 0, 1 << 30)
    else:
        pos, value = {
            "track": (video + 20, 48001),
            "media": (media + 16, 48001),
            "edit": (edit + 8, 48001),
            "rate": (edit + 16, 32768),
            "matrix": (movie + 36, 65535),
            "size": (video + 76, 33 << 16),
            "repeat": (edit + 4, 2),
            "bad box": (media - 8, 0),
        }[change]
        struct.pack_into(">I", data, pos, value)
    path.write_bytes(data)
    with pytest.raises(ValueError):
        inspect(path)


def test_empty_aac_payload_with_intact_packet_table(tmp_path):
    source = _movie(tmp_path)
    info = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "packet=pos,size",
            "-of",
            "json",
            source,
        ]
    )
    packet = json.loads(info)["packets"][-1]
    pos, size = int(packet["pos"]), int(packet["size"])
    # An immediate AAC end element carries no samples. Leave all timestamps intact.
    data = bytearray(source.read_bytes())
    data[pos : pos + size] = b"\xe0" + bytes(size - 1)
    damaged = tmp_path / "empty-aac.mp4"
    damaged.write_bytes(data)
    with pytest.raises(ValueError):
        inspect(damaged)


def test_chapter(tmp_path):
    chapter = tmp_path / "chapter.ffmeta"
    chapter.write_text(";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=250\ntitle=Take B\n")
    path = _movie(tmp_path, "-map_chapters", "2", extra_input=("-f", "ffmetadata", "-i", chapter))
    with pytest.raises(ValueError):
        inspect(path)


def test_rejects_nonregular_paths_before_probing(tmp_path):
    target = tmp_path / "target.mp4"
    target.touch()
    link = tmp_path / "link.mp4"
    link.symlink_to(target)
    for path in (tmp_path, link):
        with pytest.raises(ValueError, match="regular"):
            inspect(path)
