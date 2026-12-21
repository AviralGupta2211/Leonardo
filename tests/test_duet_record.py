"""Verify the study's pairing and receipt association without running FFmpeg."""

from pathlib import Path

import pytest

from experiments import duet_record as record


def test_balanced_pairs():
    assert list(record.schedule()) == [
        ("ab", "original", "baseline"),
        ("ab", "original", "duet"),
        ("ab", "edit", "duet"),
        ("ab", "edit", "baseline"),
        ("ba", "original", "duet"),
        ("ba", "original", "baseline"),
        ("ba", "edit", "baseline"),
        ("ba", "edit", "duet"),
    ]


def test_mismatched_case_binding(tmp_path):
    result = tmp_path / "result.json"
    result.write_bytes(b"{}")
    record.write(
        tmp_path / "clock.json",
        {"shot": "original", "order": "ab", "arm": "baseline", "receipt": record.digest(result)},
    )
    with pytest.raises(ValueError, match="arm"):
        record.inspect(Path(), Path(), Path(), tmp_path, "ab", "original", "duet")
    result.write_bytes(b"changed")
    with pytest.raises(ValueError, match="receipt"):
        record.inspect(Path(), Path(), Path(), tmp_path, "ab", "original", "baseline")


def test_different_pixels_disqualify_even_one_arm(monkeypatch, tmp_path):
    path = tmp_path / "kernels"
    path.mkdir()
    (path / "joint.metal").write_bytes(b"control")
    monkeypatch.setattr(record, "build", lambda _: b"table")
    monkeypatch.setattr(record.relay_shader, "source", lambda *args: b"control")

    def inspect(base, finish, shader, folder, order, shot, arm):
        return {"decoded_rgb_sha256": [shot, arm]}

    monkeypatch.setattr(record, "inspect", inspect)
    with pytest.raises(ValueError, match="Different output pixels"):
        record.study(tmp_path, None, None, tmp_path, False)
