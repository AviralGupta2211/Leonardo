"""Check the narrow offline contract without reading weights or user cases."""

import json
from contextlib import nullcontext

import pytest

from experiments import take_concordance as cc


def test_codebooks_and_uncertainty():
    a = cc.query(9, "A pink flower.")
    b = cc.query(109)
    assert a == cc.query(9, "A pink flower.")
    assert a[1] != b[1]
    assert "pink" in a[0] and "pink" not in b[0]
    assert set(a[1].values()) == set(range(len(cc.CONCEPTS)))
    assert cc.verdict(4, 4) == "compatible"
    assert cc.verdict(4, 5) == "mismatch"
    assert cc.verdict(9, 9) == "uncertain"
    assert cc.verdict(4, 9) == "uncertain"
    with pytest.raises(ValueError):
        cc.verdict(False, 1)


def test_role_separation_and_alignment(tmp_path, monkeypatch):
    image = tmp_path / "quiet.png"
    image.write_bytes(b"test")
    items = {"case": {"brief": "A small pink flower", "image": str(image)}}
    monkeypatch.setattr(cc.runtime, "lease", lambda x: nullcontext())
    monkeypatch.setattr(cc.deep, "verify", lambda x: None)
    monkeypatch.setattr(cc.runtime, "verify_kimi", lambda x: None)

    def language(root, prompt, options):
        assert "small pink" in prompt and "quiet.png" not in prompt
        return {"response": "A", "seconds": 0.02}

    def vision(root, rows, deadline):
        assert rows[0]["image"] == str(image.resolve()) and "small pink" not in json.dumps(rows)
        return [{"id": "0", "response": "B"}]

    monkeypatch.setattr(cc.deep, "complete", language)
    monkeypatch.setattr(cc.runtime, "kimi_batch", vision)
    r = cc.run(tmp_path, items, tmp_path / "correct")
    assert r["rows"]["case"]["requested"] == cc.query(0)[1]["A"]
    assert r["rows"]["case"]["pictured"] == cc.query(107)[1]["B"]
    assert str(image) not in json.dumps(r)
    monkeypatch.setattr(cc.runtime, "kimi_batch", lambda *args: [{"id": "3", "response": "D"}])
    with pytest.raises(ValueError, match="Unaligned"):
        cc.run(tmp_path, items, tmp_path / "wrong")
