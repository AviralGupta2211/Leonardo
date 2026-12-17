"""Offline checks using synthetic frames and local FFmpeg previews."""

import json
import stat
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image, PngImagePlugin

from experiments import take_blind as blind

PRIVATE = "method-xyz-1234ms"


def movie(folder, *options):
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-i",
            "frame_%04d.png",
            "-map_metadata",
            "-1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "ultrafast",
            *options,
            "preview.mp4",
        ],
        cwd=folder,
        check=True,
    )


@pytest.fixture(scope="module")
def takes(tmp_path_factory):
    root = tmp_path_factory.mktemp("sources")
    sources = {}
    tags = PngImagePlugin.PngInfo()
    tags.add_text("Comment", PRIVATE)
    for code in (20, 80):
        key = f"{PRIVATE}-{code}"
        folder = root / key
        folder.mkdir()
        for n in range(1, 97):
            image = Image.new("RGB", (640, 360), (code, n, 100))
            image.putpixel((0, 0), (n, 0, 1))
            image.save(folder / f"frame_{n:04d}.png", pnginfo=tags, compress_level=1)
        (folder / "settings.json").write_text(PRIVATE)
        movie(folder)
        sources[key] = str(folder)
    return sources


def run(tmp_path, data, out):
    manifest = tmp_path / "private.json"
    manifest.write_text(json.dumps(data) if isinstance(data, dict) else data)
    return blind.main(["--input", str(manifest), "--out", str(out)])


def test_full_review_and_private_map(tmp_path, takes, capsys, monkeypatch):
    preview = blind._preview

    def preview_with_log(source, dest):
        preview(source, dest)
        (dest.parent / "diagnostic.log").write_text(PRIVATE)

    monkeypatch.setattr(blind, "_preview", preview_with_log)
    out = tmp_path / "set"
    assert run(tmp_path, takes, out) == 0
    assert capsys.readouterr() == ("", "")
    assert {p.name for p in out.iterdir()} == {"owner.json", "blind"}
    owner = out / "owner.json"
    assert stat.S_IMODE(owner.stat().st_mode) == 0o600
    report = json.loads(owner.read_text())
    assert report["key_to_id"].keys() == takes.keys()
    assert set(report["key_to_id"].values()) == {"001", "002"}
    assert set(report["prep_seconds"]) == {"001", "002"}
    assert all(t > 0 for t in report["prep_seconds"].values())
    public = out / "blind"
    assert {p.name for p in public.iterdir()} == {"001", "002"}
    assert all(p.stat().st_mtime == blind.STAMP for p in public.rglob("*"))
    for key, label in report["key_to_id"].items():
        source, kit = Path(takes[key]), public / label
        sheets = [f"sheet_{i:02d}.png" for i in range(1, 7)]
        stills = [f"frame_{i:04d}.png" for i in (1, 24, 48, 72, 96)]
        assert {p.name for p in kit.iterdir()} == {*sheets, *stills, "preview.mp4"}
        assert (kit / "preview.mp4").read_bytes() == (source / "preview.mp4").read_bytes()
        for name in stills:
            with Image.open(kit / name) as result, Image.open(source / name) as original:
                assert result.mode == "RGB" and result.size == (640, 360)
                assert result.tobytes() == original.tobytes()
                assert original.info["Comment"] == PRIVATE
                assert not result.info
        for page, name in enumerate(sheets):
            with Image.open(kit / name) as sheet:
                assert sheet.size == (1280, 720) and sheet.mode == "RGB"
                assert not sheet.info
                for cell in range(16):
                    n = 16 * page + cell + 1
                    with Image.open(source / f"frame_{n:04d}.png") as original:
                        expected = original.getpixel((320, 180))
                    assert (
                        sheet.getpixel((320 * (cell % 4) + 160, 180 * (cell // 4) + 90)) == expected
                    )


def test_fresh_shuffle_and_no_overwrite(tmp_path, takes):
    first, second = tmp_path / "one", tmp_path / "two"
    with patch.object(blind.secrets.SystemRandom, "shuffle") as shuffle:
        assert run(tmp_path, takes, first) == 0
        shuffle.side_effect = list.reverse
        assert run(tmp_path, takes, second) == 0
        assert shuffle.call_count == 2
    owner = first / "owner.json"
    saved = owner.read_bytes()
    assert json.loads(saved)["key_to_id"] == dict(zip(takes, ["001", "002"], strict=True))
    assert json.loads((second / "owner.json").read_text())["key_to_id"] == dict(
        zip(takes, ["002", "001"], strict=True)
    )
    assert run(tmp_path, takes, first) == 2
    assert owner.read_bytes() == saved


@pytest.mark.parametrize(
    "data", ["{}", "[]", "{", '{"a":"/","a":"/"}', '{"a":"relative"}', '{"":"/"}', '{"a":3}']
)
def test_invalid_manifest(tmp_path, data):
    out = tmp_path / "set"
    assert run(tmp_path, data, out) == 2
    assert not out.exists()


@pytest.mark.parametrize(
    "fault",
    ["missing", "extra", "symlink", "size", "rgba", "truncated", "no_movie", "tag", "short"],
)
def test_fail_closed(tmp_path, takes, fault, capsys):
    folder = tmp_path / PRIVATE
    folder.mkdir()
    original = Path(next(iter(takes.values())))
    for item in original.iterdir():
        (folder / item.name).write_bytes(item.read_bytes())
    frame = folder / "frame_0001.png"
    if fault == "missing":
        frame.unlink()
    elif fault == "extra":
        (folder / "frame_0097.png").write_bytes(frame.read_bytes())
    elif fault == "symlink":
        frame.unlink()
        frame.symlink_to(original / frame.name)
    elif fault == "size":
        Image.new("RGB", (639, 360)).save(frame)
    elif fault == "rgba":
        Image.new("RGBA", (640, 360)).save(frame)
    elif fault == "truncated":
        frame.write_bytes(frame.read_bytes()[:-8])
    elif fault == "no_movie":
        (folder / "preview.mp4").unlink()
    elif fault == "tag":
        movie(folder, "-metadata", f"comment={PRIVATE}")
    elif fault == "short":
        movie(folder, "-frames:v", "95")
    out = tmp_path / "set"
    assert run(tmp_path, {PRIVATE: str(folder)}, out) == 2
    assert not out.exists()
    stdout, stderr = capsys.readouterr()
    assert not stdout and stderr and PRIVATE not in stderr
    if fault == "tag":
        assert "metadata" in stderr
