"""Exercise the blind panel CLI with small, spatially distinct RGB fixtures."""

import hashlib
import json

import pytest
from PIL import Image, PngImagePlugin

from experiments import alloy_panels as panels


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(panels, "SIZE", (32, 20))
    root = tmp_path / "arbitrary" / "source"
    for shot, value in (("original", 30), ("edit", 70)):
        audit = f"{value:064x}"
        for prefix in ("hd", "largepair"):
            folder = root / (prefix + shot)
            folder.mkdir(parents=True)
            record = {
                "size": [32, 20],
                "project": f"{value + 1:064x}",
                "seed": 37,
                "frames": [1, 48, 96],
                "writes": [],
            }
            if prefix == "hd":
                record.update(backend="cycles", shot=shot, samples=64, audit_sha256=audit)
            else:
                record.update(
                    backend="alloy",
                    samples=8,
                    mode=2,
                    filter="paired",
                    code={f"{shot}-report.json": audit},
                )
            metadata = PngImagePlugin.PngInfo()
            metadata.add_text("source", folder.name)
            for frame in record["frames"]:
                path = folder / f"frame_{frame:04d}.png"
                image = Image.new("RGB", panels.SIZE)
                for y in range(20):
                    for x in range(32):
                        image.putpixel((x, y), (value + x, record["samples"] + y, frame))
                image.save(path, pnginfo=metadata)
                record["writes"].append({"frame": frame, "sha256": sha(path)})
            (folder / "result.json").write_text(json.dumps(record))
    return root


@pytest.mark.parametrize("second", [48, 96])
def test_blind_panels(root, tmp_path, second):
    dest = tmp_path / "review"
    panels.main(
        [str(root), str(dest), "--seed", "42", "--label", "Forge", "--frames", f"1,{second}"]
    )
    blind = dest / "blind"
    names = ["01.png", "02.png", "03.png", "04.png"]
    assert sorted(p.name for p in blind.iterdir()) == names + ["SHA256SUMS"]
    assert (blind / "SHA256SUMS").read_text() == "".join(
        f"{sha(blind / name)}  {name}\n" for name in names
    )
    key = dest / "key.json"
    assert (dest / "key.sha256").read_text() == f"{sha(key)}  key.json\n"
    answers = json.loads(key.read_bytes())
    assert answers["label"] == "Forge"
    assert answers["seed"] == 42
    assert answers["crop_xyxy"] == [8, 5, 24, 15]
    for shot in ("original", "edit"):
        rows = [r for r in answers["panels"].values() if r["shot"] == shot]
        assert sorted(r["frame"] for r in rows) == [1, second]
        assert sorted(r["left"]["method"] for r in rows) == ["cycles", "metal"]

    for name in names:
        row = answers["panels"][name]
        assert row["sha256"] == sha(blind / name)
        assert {row["left"]["method"], row["right"]["method"]} == {"cycles", "metal"}
        with Image.open(blind / name) as panel:
            assert panel.size == (32, 20)
            assert panel.mode == "RGB" and not panel.info
            for x, side in ((0, "left"), (16, "right")):
                source = row[side]
                prefix = "hd" if source["method"] == "cycles" else "largepair"
                folder = root / (prefix + row["shot"])
                path = folder / f"frame_{row['frame']:04d}.png"
                assert root / source["path"] == path
                assert source["sha256"] == sha(path)
                assert source["result_sha256"] == sha(folder / "result.json")
                with Image.open(path) as original:
                    full = original.resize((16, 10), Image.Resampling.LANCZOS)
                    detail = original.crop((8, 5, 24, 15))
                    assert panel.crop((x, 0, x + 16, 10)).tobytes() == full.tobytes()
                    assert panel.crop((x, 10, x + 16, 20)).tobytes() == detail.tobytes()


def test_reproducible_and_no_overwrite(root, tmp_path):
    def run(name, seed):
        dest = tmp_path / name
        panels.panels(root, dest, seed)
        return {p.relative_to(dest): p.read_bytes() for p in dest.rglob("*") if p.is_file()}

    first = run("first", 7)
    assert first == run("again", 7)
    other = run("other", 23)
    assert any(first[p] != other[p] for p in first if p.suffix == ".png")
    with pytest.raises(FileExistsError):
        run("first", 23)


@pytest.mark.parametrize(
    "folder, field, value",
    [
        ("hdoriginal", "samples", 32),
        ("hdedit", "shot", "original"),
        ("hdedit", "backend", "alloy"),
        ("largepairedit", "size", [640, 360]),
        ("largepairoriginal", "project", "0" * 64),
        ("largepairoriginal", "code", {"original-report.json": "0" * 64}),
        ("largepairedit", "seed", 99),
        ("largepairedit", "samples", 4),
        ("largepairedit", "mode", 3),
        ("largepairedit", "filter", "guided"),
        ("hdoriginal", "frames", [1, 96]),
    ],
)
def test_reject_unmatched_records(root, tmp_path, folder, field, value):
    path = root / folder / "result.json"
    record = json.loads(path.read_bytes())
    record[field] = value
    path.write_text(json.dumps(record))
    dest = tmp_path / "bad"
    with pytest.raises(ValueError):
        panels.panels(root, dest, 42)
    assert not dest.exists()


@pytest.mark.parametrize("defect", ["tampered", "size", "alpha", "duplicate", "missing"])
def test_reject_bad_frame_before_publication(root, tmp_path, defect):
    folder = root / "largepairedit"
    path = folder / "frame_0048.png"
    manifest = folder / "result.json"
    record = json.loads(manifest.read_bytes())
    if defect == "tampered":
        path.write_bytes((folder / "frame_0096.png").read_bytes())
    elif defect in ("size", "alpha"):
        image = Image.new("RGB", (16, 10)) if defect == "size" else Image.new("RGBA", panels.SIZE)
        image.save(path)
        record["writes"][1]["sha256"] = sha(path)
    elif defect == "duplicate":
        record["frames"].append(48)
        record["writes"].append(record["writes"][1])
    else:
        record["frames"].pop(1)
        record["writes"].pop(1)
    manifest.write_text(json.dumps(record))
    dest = tmp_path / "bad"
    with pytest.raises(ValueError):
        panels.panels(root, dest, 7)
    assert not dest.exists()
