"""Wrong-return probes perturb private copies only."""

import csv
from decimal import Decimal

import pytest

from experiments.studio_exchange import layers, media, trials


def test_scale_only_optics(tmp_path):
    path, copy = tmp_path / "Keys.csv", tmp_path / "Scaled.csv"
    source = "frame,focal_mm,width_mm,height_mm,cx_px\n1,30.002,32,18,961.5\n"
    path.write_text(source)
    trials.doubled(path, copy)
    assert copy.read_text() == "frame,focal_mm,width_mm,height_mm,cx_px\n1,60.004,64,36,961.5\n"
    assert path.read_text() == source
    with pytest.raises(FileExistsError):
        trials.doubled(path, copy)


def test_change_one_translate_x_key(tmp_path):
    path, copy = tmp_path / "Poses.csv", tmp_path / "Offset.csv"
    source = "frame,part,m03\n1,Part001,0\n2,Part001,-2.1\n2,Part002,0\n"
    path.write_text(source)
    trials.offset(path, copy, 2, "Part001")
    with copy.open(newline="") as stream:
        assert [Decimal(r["m03"]) for r in csv.DictReader(stream)] == [0, Decimal("-2.099"), 0]
    assert path.read_text() == source


@pytest.mark.parametrize("film", ["Iris", "Forge"])
def test_approved_source_stays_intact(tmp_path, film):
    mapping = media._paths(media.plan(film))
    records = {}
    for name in mapping:
        if name.parts[0] in ("Sound", "Titles"):
            file = tmp_path / name
            file.parent.mkdir(exist_ok=True)
            file.write_text(name.name)
            records[name.as_posix()] = trials.digest(file)
    key = layers.fingerprint(film, records)
    with pytest.raises(ValueError):
        trials.swap_layers(film, tmp_path, "f" * 64)
    result = trials.swap_layers(film, tmp_path, key)
    assert result["title_hold_rejected"] is (True if film == "Iris" else None)
    assert all(trials.digest(tmp_path / name) == record for name, record in records.items())


def test_reject_unknown_replay_before_decoding(tmp_path):
    (tmp_path / "Result.json").write_text("incomplete")
    with pytest.raises(ValueError, match="different job"):
        trials.run(tmp_path, "0" * 64, "1" * 64)
