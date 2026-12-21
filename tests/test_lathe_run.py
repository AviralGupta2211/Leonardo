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
