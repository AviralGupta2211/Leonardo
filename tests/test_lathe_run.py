import copy
import json
import struct

import pytest
from PIL import Image

from experiments import lathe_schema as schema
from experiments.lathe_design import design
from experiments.lathe_record import COMMON, EXTRA, MORE, PAIRS, SUBJECTS, matches
from experiments.lathe_run import check, geometry, payload


@pytest.fixture(scope="module")
def tea():
    return json.loads(design("tea"))


def test_constraints(tea):
    for key in ("tea", "vinyl"):
        assert len(design(key)) > 0
        assert design(key) != design(key, True)
    for profile in [
        [(0, 0), (0, 1), (1, 0)],
        [(0, 0), (1, 0), (0, 1), (0, 1)],
        [(0, 0), (1, 0), (0.5, 0), (1, 1)],
        [(0, 0), (1, 0), (0, 1), (0.2, -1)],
        [(0, 0), (1, 0), (1, 1), (-0.1, 0)],
    ]:
        with pytest.raises(ValueError):
            schema.validate_profile(profile)
    with pytest.raises(ValueError, match="Duplicate JSON"):
        schema.unique([("a", 1), ("a", 2)])
    doc = copy.deepcopy(tea)
    doc["lights"][0]["id"] = doc["objects"][0]["id"]
    with pytest.raises(ValueError):
        schema.validate(doc)


def test_hardware_payload_is_bounded(tmp_path, tea):
    table = tmp_path / "lut.png"
    Image.new("RGB", (65 * 65, 65), (1, 2, 3)).save(table)
    edges, records = geometry(tea)
    data = payload(tea, [1, 96], table, True)
    n, e, m, l = struct.unpack_from("<4I", data)
    assert n == len(tea["objects"]) == len(records)
    assert 16 * e == len(edges) and e == sum(len(v["profile"]) for v in tea["objects"])
    pos = 16 + e * 16 + m * 32
    assert data[pos : pos + 4] == bytes([1, 2, 3, 255])
    pos += 65**3 * 4
    stride = (1 + l) * 32 + n * 64 + (2 * n - 1) * 48
    assert len(data) == pos + stride * 2
    for i, frame in enumerate([0, 95]):
        xyz = struct.unpack_from("<3f", data, pos + stride * i)
        assert xyz == pytest.approx(tea["camera"][frame][:3])
        for j, v in enumerate(tea["objects"]):
            offset = pos + stride * i + (1 + l) * 32 + 64 * j
            pack = struct.unpack_from("<12f4I", data, offset)
            assert pack[:3] == pytest.approx(v["poses"][frame][:3])
            assert pack[4:8] == pytest.approx(v["poses"][frame][3:])
            assert pack[12] + pack[13] <= e and pack[14] < m


def test_study_arms():
    assert len(SUBJECTS) == 4
    arms = {**COMMON, **EXTRA}
    assert set(arms) == {arm for pair in PAIRS + MORE for arm in pair} | {"animation"}
    for a, b in PAIRS + MORE:
        assert (arms[a].height, arms[a].selected) == (arms[b].height, arms[b].selected)
    assert arms["animation"].height == 1080 and arms["animation"].selected == "full"
    assert arms["path"].mode == 3 and arms["disk"].mode == 2
    assert not arms["linear"].tree
    with pytest.raises(ValueError, match="seed"):
        matches({"seed": True}, {"seed": 1})
    good = {"index": 1, "device": "gpu", "gpu_s": 0.2, "wall_s": 0.3}
    check([good], [48])
    for key, val in (("gpu_s", float("nan")), ("wall_s", -0.1), ("index", 3), ("device", "")):
        with pytest.raises(ValueError):
            check([{**good, key: val}], [48])


def test_rejects_geometry_lost_in_transit_and_distant_lights(tea):
    cam = copy.deepcopy(tea)
    cam["camera"][0] = [900, 1, 3, 900.00002, 1, 1, 34]
    with pytest.raises(ValueError, match="float32 camera"):
        schema.validate(cam)
    part = copy.deepcopy(tea)
    part["objects"][0]["profile"] = [(0, 4), (1, 4), (1, 4.0000002), (0, 4.0000002)]
    schema.validate_profile(part["objects"][0]["profile"])
    with pytest.raises(ValueError, match="zero area"):
        schema.validate(part)
    light = copy.deepcopy(tea)
    light["lights"][0]["poses"][0][0] = 7000
    with pytest.raises(ValueError, match="outside ray range"):
        schema.validate(light)


def test_worker_costs():
    from experiments.lathe_record import durations

    assert durations([1, 2], 4) == [1, 2]
    for costs in ([60] * 3, [-1], [float("inf")], [float("nan")], [True], []):
        with pytest.raises(ValueError):
            durations(costs, 6.62)


def test_movie_must_agree_with_decoded_sources(tmp_path, monkeypatch):
    from experiments import cards_movie as video
    from experiments import lathe_record as lr

    path = tmp_path / "movie.mp4"
    path.write_bytes(b"mock")
    png = ["aa"] * 96
    rgb = ["bb"] * 96
    probe = {"nb_read_frames": "96"}
    receipt = {
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "frames": list(range(1, 97)),
        "probe": probe,
        "png_sha256": png,
        "rgb24_sha256": rgb,
        "decoded_rgb24_sha256": rgb,
        "movie_sha256": lr.digest(path),
        "movie_bytes": 4,
    }
    monkeypatch.setattr(lr, "read", lambda file: receipt)
    monkeypatch.setattr(video, "_identity", lambda p: None)
    monkeypatch.setattr(video, "_load", lambda *a: (png, rgb, 0, 0))
    monkeypatch.setattr(video, "_decode", lambda *a: None)
    monkeypatch.setattr(video, "_probe", lambda *a: (probe, None))
    monkeypatch.setattr(video, "_verify", lambda *a: rgb)
    assert lr.archive(tmp_path, tmp_path, png) == receipt
    receipt["probe"] = {"nb_read_frames": "1"}
    with pytest.raises(ValueError, match="probe"):
        lr.archive(tmp_path, tmp_path, png)
    receipt.update(probe=probe, rgb24_sha256=["bad"] * 96, decoded_rgb24_sha256=["bad"] * 96)
    with pytest.raises(ValueError, match="rgb24_sha256"):
        lr.archive(tmp_path, tmp_path, png)
    monkeypatch.setattr(lr, "archive", lambda *a: receipt)
    monkeypatch.setattr(lr, "diagnose", lambda *a: {"passed": False})
    with pytest.raises(ValueError, match="diagnostics"):
        lr.delivery(tmp_path, "Nightshift", {"sha256": png}, False)
