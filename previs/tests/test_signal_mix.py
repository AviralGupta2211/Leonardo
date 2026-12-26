"""Timing and reproducibility of the optional Signal 2 effects pass."""

import json
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import signal_check as check
import signal_mix as mix


def test_plan_matches_receipt_and_all_cuts():
    src = mix.RECIPE
    record = json.loads((src / "evidence.json").read_bytes())
    plan = json.loads((src / "plan.json").read_bytes())
    assert record["contacts_sha256"] == check.sha(src / "steps.json")
    assert record["plan_sha256"] == check.sha(src / "plan.json")
    assert len(record["takes_sha256"]) == len(set(record["takes_sha256"])) == 17
    assert [row["take"] for row in plan["pieces"]] == [f"shot-{i:02}.mp4" for i in range(1, 18)]
    assert sum(row["frames"] for row in plan["pieces"]) == record["frames"] == 792
    assert len(record["stems_sha256"]) == len(plan["sound"]) == 7
    assert set(record["stems_sha256"]) == {s["file"] for s in plan["sound"]}
    assert record["samples_per_channel"] == mix.LENGTH == 33 * 48000
    assert record["fps"] == plan["fps"] == 24
    assert record["mux_offsets_samples"] == [0, 0, 0]


def test_picture_clock_detects_duplicate_or_truncated():
    frames = [{"pts": n * 512} for n in range(792)]
    check.stamps(frames, "1/12288")
    with pytest.raises(ValueError, match="792"):
        check.stamps(frames[:-1], "1/12288")
    frames[591] = frames[590]
    with pytest.raises(ValueError, match="drift"):
        check.stamps(frames, "1/12288")


def test_passage_correlation_detects_late_or_missing_audio():
    a = mix._floor()
    rng = np.random.default_rng(109)
    for at in [10.5, 22.5, 29.23]:
        i = round(at * mix.RATE)
        a[i : i + 2000] = rng.normal(0, 0.1, size=(2000, 2))
    assert check.alignment(a, np.roll(a, 2, axis=0)) == [2, 2, 2]
    with pytest.raises(ValueError, match="drift"):
        check.alignment(a, np.roll(a, -3, axis=0))
    with pytest.raises(ValueError, match="Missing"):
        check.alignment(a, mix._floor())
    with pytest.raises(ValueError, match="sample count"):
        check.alignment(a, a[1:])


def test_bridge_hits_land_at_the_latch_and_stop(monkeypatch):
    events = []
    place = mix._place

    def capture(out, second, pulse, pan):
        events.append(round(second * mix.RATE))
        place(out, second, pulse, pan)

    monkeypatch.setattr(mix, "_place", capture)
    out = mix.bridge()
    for onset in [504000, 1344000]:
        assert onset in events
        assert np.abs(out[onset : onset + 2400]).max() > 0.15


def test_weather_is_seeded_and_quiets_inside():
    a = mix.rain()
    assert a.shape == (mix.LENGTH, 2) and np.isfinite(a).all()
    assert np.array_equal(a, mix.rain())
    assert a[-3 * mix.RATE :].std() < a[: 3 * mix.RATE].std() / 5
    assert not np.any(mix.interior()[: 29 * mix.RATE])


def test_bad_contact_and_existing_folder_preserve_inputs(tmp_path):
    with pytest.raises(ValueError, match="Invalid boot"):
        mix.boots([{"frame": 792, "shot": 11, "side": "left"}])
    sentinel = tmp_path / "boots.wav"
    sentinel.write_bytes(b"unchanged")
    with pytest.raises(FileExistsError):
        mix.make(tmp_path)
    assert sentinel.read_bytes() == b"unchanged"


def test_audit_rejects_reordered_pictures_and_channel_errors():
    order = [str(i).encode() for i in range(792)]
    assert len(check.picture_order(order, order[:])) == 64
    with pytest.raises(ValueError, match="content or order"):
        check.picture_order(order, order[1:] + order[:1])
    rng = np.random.default_rng(777)
    master = rng.normal(0, 0.07, size=(mix.LENGTH, 2)).astype("f4")
    master[:, 1] += master[:, 0] * 4
    assert check.coverage(master, master * 0.4) > 0.999
    with pytest.raises(ValueError, match="Stereo placement"):
        check.coverage(master, master[:, ::-1])
    late = master.copy()
    late[31 * mix.RATE : 32 * mix.RATE, 1] = 0
    with pytest.raises(ValueError, match="Missing channel"):
        check.coverage(master, late)


def test_legacy_piece_cache_versions_are_distinct(monkeypatch, tmp_path):
    engine = check.polish
    plan, pieces = engine.read_plan(mix.RECIPE / "plan.json")
    monkeypatch.delattr(engine, "_target", raising=False)
    keys = []
    for version in (1, 2):
        monkeypatch.setattr(engine, "VERSION", version)
        keys.append(check.conform_path(plan, pieces[0], tmp_path, "sha"))
    assert keys[0] != keys[1]
    assert all(len(k.stem) == 12 and not k.exists() for k in keys)
    monkeypatch.setattr(engine, "VERSION", 9001)
    with pytest.raises(ValueError, match="Unsupported cache"):
        check.conform_path(plan, pieces[0], tmp_path, "sha")
