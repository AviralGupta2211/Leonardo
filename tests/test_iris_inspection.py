"""The viewing list must match the release, including the exact edit and sound."""

import hashlib
import json
import wave

import pytest

pytest.importorskip("numpy")
pytest.importorskip("cv2")

from experiments.iris import inspection as qc
from experiments.iris.finish import sha


def release(tmp, version="Cut"):
    root = tmp / "Film"
    where, plates = root, root / "Pictures"
    proof = root / "report.json"
    starts = [1, 61, 130, 208, 277]
    first = version in ("Cut", "Revision")
    if first:
        starts = [1, 65 if version == "Revision" else 61, 133, 205, 277]
        where = root / "Screen" / version
        plates = where / "Pictures"
        proof = where.parent / "production.json"
    elif version == "Directed":
        where, plates = root / "Direction", root / "Note/Pictures"
        proof = where / "report.json"
    plates.mkdir(parents=True)
    archive = where / "Delivery"
    archive.mkdir(parents=True)
    (root / "Audio").mkdir()
    pcm = bytes(2880000)
    with wave.open(str(root / "Audio/Mix.wav"), "wb") as track:
        track.setparams((2, 2, 48000, 0, "NONE", ""))
        track.writeframes(pcm)
    files = {}
    for name in ("Master.mov", "Iris.mp4"):
        path = archive / name
        path.write_text(name)
        files[name] = {"sha256": sha(path)}
    movies = {"files": files, "pcm_sha256": hashlib.sha256(pcm).hexdigest()}
    (archive / "delivery.json").write_text(json.dumps(movies))
    record = {"starts": starts, "delivery": movies}
    if first:
        record = {
            "takes": [{"name": "Cut", "cut": 61}, {"name": "Revision", "cut": 65}],
            "comparison": {"lossless": {"sha256": ["Cut", "Revision", "Cut"]}},
            "deliveries": {version: movies},
        }
    elif version == "Directed":
        record["comparison"] = {"lossless": {"directed": "Directed"}}
    else:
        record["lossless"] = version
        if version == "Follow":
            record["audition"] = {"mix": "different"}
        if version == "Polish":
            record["balance"] = {"mix": "softer"}
    proof.write_text(json.dumps(record))
    return (root, version, sha(proof)), archive, plates, tuple(starts)


@pytest.mark.parametrize("version", qc.VERSIONS)
def test_versions(tmp_path, version):
    args, archive, pictures, starts = release(tmp_path, version)
    result = qc.describe(*args)
    assert result[0] == archive and result[2] == pictures and result[-2:] == (version, starts)


@pytest.mark.parametrize("fault", ["identity", "file", "receipt", "mix", "edition", "alias"])
def test_stale_input(tmp_path, fault):
    (root, version, identity), archive, _, _ = release(tmp_path, "Follow")
    if fault == "identity":
        identity = "bad"
    if fault == "file":
        (archive / "Master.mov").write_bytes(b"changed")
    if fault == "receipt":
        (archive / "delivery.json").write_bytes(b"{}")
    if fault == "mix":
        with (root / "Audio/Mix.wav").open("r+b") as wav:
            wav.seek(-1, 2)
            wav.write(b"x")
    if fault == "edition":
        version = "Candidate"
    if fault == "alias":
        archive.rename(tmp_path / "Moved")
        archive.symlink_to(tmp_path / "Moved", target_is_directory=True)
    with pytest.raises(ValueError):
        qc.describe(root, version, identity)


@pytest.mark.parametrize("fault", ["pictures", "count", "sound", "none"])
def test_review_publication(tmp_path, monkeypatch, fault):
    args, archive, _, starts = release(tmp_path)
    out = tmp_path / "Inspection"
    timeline, shots = [], []
    for a, b in zip(starts, (*starts[1:], 361), strict=True):
        item = {
            "first": a,
            "last": b - 1,
            "local": [{"frame": a + 3}],
            "residual": [],
            "exposure_pop": [],
            "freeze": [],
            "exact_repeats": [],
        }
        timeline.append(item)
        shots.append({"frames_tested": b - a - 2, "coverage": 0.3, "unknown_peaks": []})
    if fault == "count":
        shots[0]["frames_tested"] -= 1
    scan = {"lossless": "wrong" if fault == "pictures" else "Cut", "shots": timeline}
    monkeypatch.setattr(qc.temporal, "scan", lambda *_: scan)
    monkeypatch.setattr(qc.stability, "run", lambda *_: {"shots": shots})
    for module in (qc.visible, qc.pupil, qc.focus_check):
        monkeypatch.setattr(module, "run", lambda *_: {"ok": True})
    monkeypatch.setattr(qc.cue_check, "check", lambda *_: {"ok": fault != "sound"})
    if fault in ("pictures", "count"):
        with pytest.raises(ValueError, match="sequence|incomplete"):
            qc.run(*args, out)
        assert not out.exists()
        return
    data = qc.run(*args, out)
    assert data["action_and_sound"] == (fault != "sound")
    assert data["release"] == sha(archive / "delivery.json")
    assert data["shots"][1]["inspect"] == {"local": 64}
    for name, identity in data["reports"].items():
        assert identity == sha(out / f"{name}.json")
    with pytest.raises(ValueError, match="outside"):
        qc.run(*args, out)
    with pytest.raises(ValueError, match="outside"):
        qc.run(*args, args[0] / "New")
