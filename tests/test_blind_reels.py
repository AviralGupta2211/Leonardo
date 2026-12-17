"""Synthetic studio outputs and ballot fixtures only."""

import hashlib
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

SCRIPT = Path(__file__).resolve().parents[1] / "experiments" / "blind_reels.py"
spec = importlib.util.spec_from_file_location("blind_reels", SCRIPT)
reels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reels)


def write(path, value):
    path.write_text(json.dumps(value))


def studio(run, offset, count=7, width=64, mode="RGBA"):
    take = run / "take-01"
    (take / "frames").mkdir(parents=True)
    write(run / "report.json", {"selected": take.name, "status": "technical_pass"})
    write(take / "settings.json", {"width": width, "frames": count, "method": run.name})
    (take / "preview.mp4").write_bytes(b"original-preview")
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Software", "secret-renderer")
    metadata.add_itxt("Comment", str(take))
    for n in range(1, count + 1):
        image = Image.new("RGBA", (width, width * 9 // 16), (offset, n, 250, 0))
        image.putpixel((n, 1), (255, offset, 0, 255))
        image.convert(mode).save(
            take / "frames" / f"frame_{n:04d}.png",
            pnginfo=metadata,
            icc_profile=b"secret-profile",
            dpi=(100, 100),
        )
    return take


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="Movie round trip needs ffmpeg")
@pytest.mark.parametrize("swap", [0, 1])
def test_public_pair_exact_frames_movies_and_commitment(tmp_path, monkeypatch, swap, capsys):
    first = studio(tmp_path / "method-one", 11)
    second = studio(tmp_path / "method-two", 222, mode="RGB")
    write(
        second / "checksums.json",
        {
            path.relative_to(second).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in second.rglob("*")
            if path.is_file()
        },
    )
    public, private = tmp_path / "pair", tmp_path / "sealed"
    monkeypatch.setattr(reels.secrets, "randbelow", lambda limit: swap)
    args = ["prepare", first.parent, second, "--public", public, "--private", private]
    assert reels.main(list(map(str, args))) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest == json.loads((public / "pair.json").read_bytes())
    secret = (private / "mapping.json").read_bytes()
    assert hashlib.sha256(secret).hexdigest() == manifest["mapping_sha256"]
    mapping = json.loads(secret)
    assert len(bytes.fromhex(mapping["nonce"])) == 32
    assert private.stat().st_mode & 0o077 == 0
    assert (private / "mapping.json").stat().st_mode & 0o077 == 0
    assert manifest["contact_frames"] == [1, 2, 3, 5, 6, 7]
    assert manifest["fps"] == 24
    assert {p.name for p in public.iterdir()} == {"A", "B", "pair.json", "ballot.json"}
    for path in public.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            for marker in (
                "method-one",
                "method-two",
                "secret-renderer",
                "original-preview",
                "take-01",
                "secret-profile",
                "frame_000",
                str(tmp_path),
                mapping["nonce"],
            ):
                assert marker.encode() not in content
            if path.suffix == ".png":
                with Image.open(path) as image:
                    assert image.mode == "RGB" and not image.info

    for label, take in zip("AB", [second, first] if swap else [first, second], strict=True):
        side = public / label
        assert mapping["sources"][label]["take"] == str(take.resolve())
        assert {p.name for p in side.iterdir()} == {"frames", "contact.png", "review.mov"}
        frames = sorted((side / "frames").iterdir())
        assert [p.name for p in frames] == [f"{n:04d}.png" for n in range(1, 8)]
        expected = bytearray()
        for n, dest in enumerate(frames, 1):
            with Image.open(take / "frames" / f"frame_{n:04d}.png") as original:
                assert original.info["Software"] == "secret-renderer"
                pixels = original.convert("RGB").tobytes()
            with Image.open(dest) as image:
                assert image.tobytes() == pixels
            expected.extend(pixels)
        assert mapping["sources"][label]["rgb_sha256"] == hashlib.sha256(expected).hexdigest()
        with Image.open(side / "contact.png") as sheet:
            assert sheet.getpixel((64, 2 * (36 + 22) + 22))[1] == 7
        decoded = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(side / "review.mov"),
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        assert decoded == expected


def test_refuses_reuse_overlap_and_mismatched_inputs(tmp_path):
    left = studio(tmp_path / "left", 1)
    right = studio(tmp_path / "right", 2, count=6)
    public, private = tmp_path / "public", tmp_path / "private"
    existing = tmp_path / "occupied"
    existing.mkdir()
    for a, b in [
        (existing, private),
        (public, existing),
        (public, public / "key"),
        (private / "pair", private),
        (left / "pair", private),
        (public, public),
    ]:
        with pytest.raises(ValueError, match="fresh"):
            reels.prepare(left, right, a, b)
    with pytest.raises(ValueError, match="matching"):
        reels.prepare(left, right, public, private)
    with pytest.raises(ValueError, match="distinct"):
        reels.prepare(left, left.parent, public, private)
    (right / "frames/frame_0003.png").rename(right / "frames/frame_0007.png")
    with pytest.raises(ValueError, match="Missing"):
        reels.prepare(left, right, public, private)
    assert not public.exists() and not private.exists() and not list(existing.iterdir())


@pytest.mark.parametrize("damage", ["dimensions", "checksum", "animation"])
def test_invalid_frame_never_publishes_pair(tmp_path, monkeypatch, damage):
    first = studio(tmp_path / "one", 1)
    second = studio(tmp_path / "two", 2)
    public = tmp_path / "pair"
    monkeypatch.setattr(reels.secrets, "randbelow", lambda limit: 0)
    frame = first / "frames/frame_0001.png"
    if damage == "dimensions":
        Image.new("RGB", (32, 18)).save(frame)
    elif damage == "checksum":
        write(first / "checksums.json", {"frames/frame_0001.png": "wrong"})
    else:
        Image.new("RGB", (64, 36)).save(
            frame, save_all=True, append_images=[Image.new("RGB", (64, 36), "white")]
        )
    with pytest.raises(ValueError, match="matching|checksums"):
        reels.prepare(first, second, public, tmp_path / "secret")
    assert not (public / "pair.json").exists()


def test_movie_digest_mismatch_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: "SHA256=wrong")
    with pytest.raises(ValueError, match="Movie differs"):
        reels._movie(tmp_path, "expected")


@pytest.fixture
def comparison(tmp_path, monkeypatch):
    def fake_movie(dest, expected):
        (dest / "review.mov").write_text(expected)

    monkeypatch.setattr(reels, "_movie", fake_movie)
    public, private = tmp_path / "pair", tmp_path / "key"
    reels.prepare(
        studio(tmp_path / "left", 1, 2), studio(tmp_path / "right", 2, 2), public, private
    )
    ballots = []
    for judge in ["First", "Second"]:
        record = json.loads((public / "ballot.json").read_bytes())
        record.update(
            judge=judge,
            independent=True,
            method_blind=True,
            watched_both_in_full=True,
            quality="comparable",
            reason=f"Test reason {judge}",
        )
        for label in "AB":
            record[label] = {
                "pass": True,
                **{axis: f"{judge} {label} {axis}" for axis in reels.AXES},
            }
        path = tmp_path / f"{judge}.json"
        write(path, record)
        ballots.append(path)
    return public, private, ballots


def test_only_two_complete_independent_records_and_no_unblinding(comparison, capsys):
    public, private, ballots = comparison
    args = ["aggregate", *map(str, [public, private, *ballots])]
    assert reels.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "comparable" and not result["issues"]
    assert result["records"] == [json.loads(p.read_bytes()) for p in ballots]
    assert "sources" not in result and str(private.parent) not in json.dumps(result)
    for incomplete in ([], ballots[:1], ballots * 2, [ballots[0]] * 2):
        assert reels.aggregate(public, private, incomplete)["status"] == "inconclusive"
    ballots[0].write_text('{"judge":')
    assert reels.main(args) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "inconclusive"


def test_new_commitment_for_identical_order_blocks_vote_reuse(tmp_path, comparison, monkeypatch):
    public, private, ballots = comparison
    original = json.loads((private / "mapping.json").read_bytes())
    monkeypatch.setattr(reels.secrets, "randbelow", lambda limit: 0)
    new_pair, new_key = tmp_path / "another", tmp_path / "sealed"
    sources = [original["sources"][side]["take"] for side in "AB"]
    repeated = reels.prepare(*sources, new_pair, new_key)
    assert (
        repeated["mapping_sha256"]
        != json.loads((public / "pair.json").read_bytes())["mapping_sha256"]
    )
    assert reels.aggregate(new_pair, new_key, ballots)["status"] == "inconclusive"


@pytest.mark.parametrize("field", ['"quality":"B better"', '"invalid":NaN', '"invalid":1e999'])
def test_ambiguous_and_invalid_json_stays_inconclusive(comparison, capsys, field):
    public, private, ballots = comparison
    ballots[1].write_text("{" + field + "," + ballots[1].read_text()[1:])
    assert reels.main(["aggregate", *map(str, [public, private, *ballots])]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "inconclusive"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("judge", "  fIrSt "),
        ("judge", ""),
        ("independent", 1),
        ("method_blind", False),
        ("watched_both_in_full", None),
        ("reason", "  "),
        ("quality", "A better"),
        ("quality", "uncertain"),
        ("mapping_sha256", "other"),
        ("A.pass", False),
        ("B.pass", "true"),
        ("A.motion", ""),
        ("B.realism", None),
        ("A.brief_fidelity", []),
        ("B.artifacts", "  "),
        ("unexpected", True),
    ],
)
def test_conflict_or_incomplete_is_inconclusive(comparison, key, value):
    public, private, ballots = comparison
    record = json.loads(ballots[1].read_bytes())
    if "." in key:
        side, axis = key.split(".")
        record[side][axis] = value
    else:
        record[key] = value
    write(ballots[1], record)
    result = reels.aggregate(public, private, ballots)
    assert result["status"] == "inconclusive" and result["issues"]
    assert result["records"][1] == record


@pytest.mark.parametrize(
    "target",
    [
        "key/mapping.json",
        "pair/pair.json",
        "pair/ballot.json",
        "pair/A/frames/0002.png",
        "pair/B/contact.png",
        "pair/A/review.mov",
    ],
)
def test_tamper_invalidates_votes(comparison, target):
    public, private, ballots = comparison
    with (public.parent / target).open("ab") as stream:
        stream.write(b" " if target.startswith("key") else b"changed")
    assert reels.aggregate(public, private, ballots)["status"] == "inconclusive"


@pytest.mark.parametrize("name", ["mapping.json", "A/notes.txt", "costs.txt"])
def test_method_leak_invalidates_pair(comparison, name):
    public, private, ballots = comparison
    (public / name).write_bytes((private / "mapping.json").read_bytes())
    assert reels.aggregate(public, private, ballots)["status"] == "inconclusive"
