"""Short protocol and delivery checks with a synthetic renderer."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from experiments import paper_series as bench


@pytest.fixture
def inputs(tmp_path):
    scene = tmp_path / "private.json"
    scene.write_text(
        json.dumps(
            {
                "name": str(tmp_path),
                "camera": [[0, 0, 10], [1, 0, 10]],
                "light": [[0, 0, 8, 2, 2, 1]] * 2,
                "ground": "#0011FF",
                "layers": [
                    {
                        "id": str(scene),
                        "color": "#abcdef",
                        "motion": [[0, 0, 1, 2, 1]] * 2,
                        "pattern": 4,
                    }
                ],
            }
        )
    )
    binary = tmp_path / "renderer"
    binary.write_text(f"""#!{sys.executable}
import json, sys
arm, width, height = sys.argv[1:]
assert (width, height) == ("32", "18")
last = -1
for i, line in enumerate(sys.stdin, 1):
    values = line.split()
    assert len(values) == 22 and last < float(values[0])
    assert values[9:13] == ["0", "17", "255", "1"]
    assert values[-4:] == ["171", "205", "239", "4"]
    last = float(values[0])
    code = 100 + i + ((-1) ** i if arm == "series" else 0)
    sys.stdout.buffer.write(bytes([code]) * 32 * 18 * 3)
print(json.dumps(dict(frames=i, setup_s=0, light_s=.1, paint_s=.2, write_s=.3)), file=sys.stderr)
""")
    binary.chmod(0o700)
    return binary, scene, tmp_path / "new output"


def _args(inputs):
    return [*map(str, inputs), "--height", "18", "--frames", "3", "--repeats", "2"]


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_short_delivery(inputs):
    binary, scene, out = inputs
    assert bench.main(_args(inputs)) == 0
    text = (out / "report.json").read_text()
    assert str(out.parent) not in text
    report = json.loads(text)
    assert report["scene_sha256"] == hashlib.sha256(scene.read_bytes()).hexdigest()
    assert report["binary_sha256"] == hashlib.sha256(binary.read_bytes()).hexdigest()
    assert report["audit"]["layers"][0]["min_visible_fraction"] == 1
    assert report["integrity"]["repeat_deterministic"] is True
    passes = report["passes"]
    assert [(p["repeat"], p["arm"]) for p in passes] == [
        (1, "series"),
        (1, "exact"),
        (2, "exact"),
        (2, "series"),
    ]
    for p in passes:
        assert p["video"]["nb_read_frames"] == "3"
        assert p["video"]["codec_name"] == "h264"
        assert p["phases"]["paint_s"] == 0.2
        assert p["pass_wall_s"] >= p["render_plus_encode_s"] > 0
        assert p["render_plus_encode_s"] == p["render"]["wall_s"] + p["encode"]["wall_s"]
    assert {p.name for p in out.iterdir()} == {
        "report.json",
        "exact.mp4",
        "series.mp4",
        "exact.png",
        "series.png",
    }
    for name, info in report["artifacts"].items():
        assert info["sha256"] == hashlib.sha256((out / name).read_bytes()).hexdigest()
    for arm, codes in [("exact", [101, 102, 103]), ("series", [100, 103, 102])]:
        assert report["raw_frame_sha256"][arm] == [
            hashlib.sha256(bytes([code]) * 32 * 18 * 3).hexdigest() for code in codes
        ]
        with Image.open(out / f"{arm}.png") as still:
            assert still.getpixel((0, 0)) == (codes[1],) * 3
    metrics = report["metrics"]
    assert metrics["mean_rgb_mae"] == pytest.approx(1 / 255)
    assert metrics["frame_metrics"][0]["temporal_mae"] is None
    assert metrics["mean_temporal_mae"] == pytest.approx(2 / 255)


def test_medians_pair_render_and_encoder_before_reducing():
    passes = [
        {
            "arm": arm,
            "render": {"wall_s": r},
            "encode": {"wall_s": e},
            "render_plus_encode_s": r + e,
        }
        for arm in ("exact", "series")
        for r, e in [(1, 10), (2, 2), (8, 1)]
    ]
    assert bench._medians(passes)["series"] == {
        "render_process_s": 2,
        "encode_s": 2,
        "render_plus_encode_s": 9,
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"frames": 2},
        {"frames": 3.0},
        {"setup_s": True},
        {"light_s": -1},
        {"write_s": float("nan")},
        {"paint_s": float("inf")},
        {"path": "private"},
    ],
)
def test_reject_invalid_summary(bad):
    data = {"frames": 3, "setup_s": 0, "light_s": 0, "paint_s": 0, "write_s": 0}
    with pytest.raises(ValueError):
        bench._summary(json.dumps(data | bad), 3)


@pytest.mark.parametrize("failure", ["short", "extra", "unstable"])
def test_reject_invalid_frames(inputs, monkeypatch, failure, capsys):
    def render(command, stdin, stdout, stderr):
        byte = 1 if failure == "unstable" and len(calls) == 2 else 0
        calls.append(command[1])
        stdout.write(bytes([byte]) * (32 * 18 * 3 * 3 + {"short": -1, "extra": 1}.get(failure, 0)))
        stderr.write(b'{"frames":3,"setup_s":0,"light_s":0,"paint_s":0,"write_s":0}')
        return {"wall_s": 1}

    calls = []
    monkeypatch.setattr(bench, "_timed", render)
    monkeypatch.setattr(bench, "_encode", lambda *args: ({"wall_s": 1}, {}))
    assert bench.main([*_args(inputs), "--first", "exact"]) == 2
    assert calls[0] == "exact"
    expected = "nondeterministic raw frame 1" if failure == "unstable" else "byte count"
    assert expected in capsys.readouterr().err
    assert not list(inputs[2].iterdir())


@pytest.mark.parametrize("error", [b"decode error", b""])
def test_probe_rejects_diagnostics_or_wrong_decode_count(monkeypatch, error):
    stream = {
        "codec_type": "video",
        "codec_name": "h264",
        "width": 32,
        "height": 18,
        "pix_fmt": "yuv420p",
        "avg_frame_rate": "24/1",
        "nb_frames": "3",
        "nb_read_frames": "3" if error else "2",
    }
    data = json.dumps({"streams": [stream], "format": {"format_name": "mp4"}})
    result = subprocess.CompletedProcess([], 0, data, error)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: result)
    with pytest.raises(ValueError, match="decoding|metadata"):
        bench._probe(Path("movie.mp4"), (32, 18), 3, "yuv420p")


def test_existing_output_untouched(inputs):
    out = inputs[2]
    out.mkdir()
    (out / "report.json").write_text("existing")
    assert bench.main(_args(inputs)) == 2
    assert (out / "report.json").read_text() == "existing"


@pytest.mark.parametrize(
    "option, value",
    [
        ("--height", "0"),
        ("--height", "20"),
        ("--frames", "1"),
        ("--frames", "97"),
        ("--repeats", "0"),
    ],
)
def test_cli_bounds(inputs, option, value):
    with pytest.raises(SystemExit) as error:
        bench.main([*_args(inputs), option, value])
    assert error.value.code == 2
    assert not inputs[2].exists()
