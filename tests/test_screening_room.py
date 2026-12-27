"""A reviewer can keep a note without seeing a source path or the owner's order."""

import hashlib
import json
import shutil
import subprocess

import pytest

from experiments.screening import ballot, room


@pytest.fixture
def pair(tmp_path):
    files = (tmp_path / "Client Name.mp4", tmp_path / "Later edit.mp4")
    for letter, path in enumerate(files):
        path.write_bytes(b"dummy" + bytes([letter]))
    return (*files, tmp_path / "Job %04d")


@pytest.fixture
def simulated(pair, monkeypatch):
    def inspect(path):
        return {
            "frames": 6,
            "width": 64,
            "height": 36,
            "fps": 24,
            "samples": 12000,
            "sample_rate": 48000,
            "sha256": room.sha(path),
        }

    def images(watch, letter, focus):
        assert focus == [2, 6]
        for i in range(1, 3):
            (watch / f"{letter}-{i:02}.png").write_bytes(bytes([i]))

    monkeypatch.setattr(room.movie, "inspect", inspect)
    monkeypatch.setattr(room, "stills", images)
    return pair


@pytest.mark.parametrize("reverse", [0, 1])
def test_vote_on_both_orders_and_move(simulated, monkeypatch, capsys, reverse):
    first, second, job = simulated
    monkeypatch.setattr(room.secrets, "randbelow", lambda n: reverse)
    room.main(["prepare", str(first), str(second), str(job), "--focus", "6", "2"])
    receipt = json.loads(capsys.readouterr().out)["receipt"]
    new = job.rename(job.parent / "relocated")
    key = json.loads(room.verify(new, receipt))
    assert key["order"]["A"] == ("second" if reverse else "first")
    page = (new / "Watch/index.html").read_text()
    assert all(
        word not in page
        for word in [first.name, second.name, key["nonce"], *key["sources"].values(), "%%SESSION%%"]
    )
    assert "connect-src" not in page and "default-src 'none'" in page
    config = json.loads((new / "Receipt.json").read_bytes())["player"]
    assert config["focus"] == [2, 6]
    assert config["id"] in page and config["commitment"] in page
    vote = {
        "id": config["id"],
        "commitment": config["commitment"],
        "frames": 6,
        "reviewer": "agent",
        "viewed": ["B", "A"],
        "choice": "B",
        "reason": "Synthetic form",
        "notes": [{"frame": 2, "sample": 2000, "category": "cut", "text": "Earlier", "take": "A"}],
    }
    path = job.parent / "vote.json"
    path.write_bytes(room.pack(vote))
    room.main(["decode", str(new), receipt, str(path)])
    result = json.loads(capsys.readouterr().out)
    assert result["choice"] == key["order"]["B"]
    assert result["notes"][0]["take"] == key["order"]["A"]
    assert result["notes"][0]["sample"] == 2000
    vote["commitment"] = receipt
    with pytest.raises(ValueError):
        ballot.decode(room.verify(new, receipt), room.pack(vote))


@pytest.mark.parametrize(
    "changed", ["Watch/index.html", "Watch/A-01.png", "Watch/B.mp4", "Owner.json", "Receipt.json"]
)
def test_modified_screening_is_not_a_receipt(simulated, changed):
    *_, job = simulated
    receipt = room.prepare(*simulated, [2, 6])
    victim = job / changed
    victim.write_bytes(victim.read_bytes() + b" ")
    with pytest.raises(ValueError):
        room.verify(job, receipt)
    with pytest.raises(FileExistsError):
        room.prepare(*simulated, [2, 6])


@pytest.mark.parametrize("focus", [[], [1, 1], [True], [0], [7], [1.0], list(range(1, 14))])
def test_invalid_selection_makes_no_output(simulated, focus):
    with pytest.raises(ValueError):
        room.prepare(*simulated, focus)
    assert not simulated[-1].exists()


def test_mismatch_and_links(simulated, monkeypatch):
    first, second, job = simulated
    with pytest.raises(ValueError, match="Identical"):
        room.prepare(first, first, job, [2, 6])
    alias = first.with_suffix(".other")
    alias.symlink_to(second)
    with pytest.raises(ValueError):
        room.prepare(first, alias, job, [2, 6])
    fake = room.movie.inspect
    monkeypatch.setattr(
        room.movie, "inspect", lambda p: {**fake(p), "width": 64 if p == first else 32}
    )
    with pytest.raises(ValueError, match="disagree"):
        room.prepare(*simulated, [2, 6])
    assert not job.exists()


@pytest.mark.parametrize("reverse,error", [(0, "Source changed"), (1, "Copy differs")])
def test_source_change_and_failed_jobs(simulated, monkeypatch, reverse, error):
    first, _, job = simulated
    monkeypatch.setattr(room.secrets, "randbelow", lambda n: reverse)
    create = room.stills

    def mutate(*args):
        create(*args)
        first.write_bytes(b"another take")

    monkeypatch.setattr(room, "stills", mutate)
    with pytest.raises(ValueError, match=error):
        room.prepare(*simulated, [2, 6])
    assert not (job / "Receipt.json").exists()


def test_review_folder_is_exclusive(simulated):
    job = simulated[-1]
    receipt = room.prepare(*simulated, [2, 6])
    (job / "Watch/Extra").mkdir()
    with pytest.raises(ValueError, match="Wrong watch"):
        room.verify(job, receipt)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg")
def test_focus_frames_match_decoded_sequence(pair):
    from PIL import Image

    first, second, owner = pair
    for index, path in enumerate((first, second)):
        job = "testsrc2=size=64x36:rate=24,trim=end_frame=6" + (",negate" if index else "")
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                job,
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=stereo,atrim=end_sample=12000",
                "-threads:v",
                "1",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movie_timescale",
                "48000",
                "-video_track_timescale",
                "48000",
                path,
            ],
            check=True,
        )
    key = json.loads(room.verify(owner, room.prepare(*pair, [6, 1, 3])))
    for letter in "AB":
        ready = owner / "Watch" / (letter + ".mp4")
        src = first if key["order"][letter] == "first" else second
        assert (
            hashlib.sha256(ready.read_bytes()).digest() == hashlib.sha256(src.read_bytes()).digest()
        )
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                src,
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        step = 64 * 36 * 3
        for number, frame in enumerate([1, 3, 6], 1):
            with Image.open(owner / "Watch" / f"{letter}-{number:02}.png") as picture:
                assert picture.tobytes() == raw[(frame - 1) * step : frame * step]
