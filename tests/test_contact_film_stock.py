"""Local inventory controls using synthetic project bytes and PNG header probes only."""

import hashlib
import importlib
import struct
from pathlib import Path

import pytest

pytest.importorskip("numpy")
plate = importlib.import_module("experiments.contact_film.plate")
stock = importlib.import_module("experiments.contact_film.stock")
delay = importlib.import_module("experiments.contact_film.delay")

DEVICE = "synthetic device"
STUDY = "a" * 64
OTHER = "b" * 64
BASE = {"hardware": DEVICE, "width": 1920}


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _ledger(folder, frames):
    # The ordered binary digests are the contract, independent of directory order.
    entries = (hashlib.sha256((folder / f"{i:04d}.json").read_bytes()).digest() for i in frames)
    return hashlib.sha256(b"".join(entries)).hexdigest()


def _expose(folder, seal, frames, *, width=1920, kind=2, depth=16):
    # Only the IHDR prefix is inspected by stock.picture. A counter makes each
    # payload unique so swapping exposures is observable without image data.
    prefix = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(
        ">IIBB", width, width * 9 // 16, depth, kind
    )
    for i in reversed(frames):
        path = folder / f"{i:04d}.png"
        path.write_bytes(prefix + i.to_bytes(2, "big"))
        plate.write(
            path.with_suffix(".json"),
            {
                "frame": i,
                "image": _digest(path),
                "hardware": DEVICE,
                "seconds": 0.125,
                "input": seal,
            },
        )


def _scene(root, study=None, **changes):
    live = study is not None
    project = root / ("Live.blend" if live else "Insert.blend")
    project.write_bytes(b"synthetic project")
    folder = root / ("Elements" if live else "Pictures")
    folder.mkdir()
    lab = Path(plate.__file__).resolve().parent
    files = [
        lab / f"{name}.py" for name in ("bench", "metal", "movement", "plate", "jewel", "stock")
    ]
    files += [
        lab.parent / "iris" / f"{name}.py" for name in ("scene", "barrel", "diaphragm", "delivery")
    ]
    if live:
        files.append(lab / "element.py")
    code = {str(p.relative_to(lab.parent)): _digest(p) for p in files}
    owner = root / ("object.json" if live else "owner.json")
    recipe = {"code": code, "study": study} if live else {"sources": code, "objects": 1}
    plate.write(
        owner,
        {
            "blender": "synthetic",
            "project": _digest(project),
            "width": 384 if live else 1920,
            "samples": 32,
            "turn": -1,
            **recipe,
            **changes,
        },
    )
    return _digest(owner), folder


@pytest.mark.parametrize("study, count, width, kind", [(None, 74, 1920, 2), (STUDY, 142, 384, 6)])
def test_complete_shot_matches_independent_receipt_ledger(tmp_path, study, count, width, kind):
    root = tmp_path.resolve()
    seal, folder = _scene(root, study)
    frames = range(1, count + 1)
    _expose(folder, seal, frames, width=width, kind=kind)
    ledger = _ledger(folder, frames)
    expected = {
        "scene": seal,
        "study": study,
        "receipts": ledger,
        "hardware": DEVICE,
        "seconds": count / 8,
        "turn": -1,
        "count": count,
        "width": width,
        "samples": 32,
    }
    assert stock.camera(root, seal, study=study) == expected
    assert stock.camera(root, seal, study=study, expected=ledger) == expected
    with pytest.raises(ValueError, match="wrong scene receipt"):
        stock.camera(root, None, study=study)
    if study:
        with pytest.raises(ValueError, match="different solve"):
            stock.camera(root, seal, study=OTHER)


@pytest.fixture
def insert(tmp_path):
    root = tmp_path.resolve()
    seal, folder = _scene(root)
    _expose(folder, seal, range(1, 75))
    return root, seal, folder


def test_consistent_replacement_still_breaks_pinned_ledger(insert):
    root, seal, folder = insert
    ledger = _ledger(folder, range(1, 75))
    last = folder / "0074.png"
    stamp = last.with_suffix(".json")
    last.write_bytes((folder / "0001.png").read_bytes())
    with pytest.raises(ValueError, match="wrong capture"):
        stock.camera(root, seal)
    stamp.write_bytes(plate.canonical({**plate.read(stamp), "image": _digest(last)}))
    assert stock.camera(root, seal)["receipts"] != ledger
    with pytest.raises(ValueError, match="different receipt ledger"):
        stock.camera(root, seal, expected=ledger)


def test_exact_inventory_including_last_exposure(insert):
    root, seal, folder = insert
    foreign = root / "extra"
    foreign.mkdir()
    with pytest.raises(ValueError, match="unexpected shoot files"):
        stock.camera(root, seal)
    foreign.rename(folder / "extra")
    with pytest.raises(ValueError, match="missing or extra exposure"):
        stock.camera(root, seal)
    (folder / "extra").rmdir()
    (folder / "0074.json").unlink()
    with pytest.raises(FileNotFoundError):
        stock.camera(root, seal)


def test_owner_rechecked_after_last_exposure(insert, monkeypatch):
    root, seal, _ = insert
    owner = root / "owner.json"
    check_header = stock.picture

    def change_owner(path, width, kind):
        check_header(path, width, kind)
        if path.name == "0074.png":
            owner.write_bytes(plate.canonical({**plate.read(owner), "turn": 1}))

    monkeypatch.setattr(stock, "picture", change_owner)
    with pytest.raises(ValueError, match="scene changed"):
        stock.camera(root, seal)


def test_ambiguous_receipt_rejected_before_it_can_enter_ledger(tmp_path):
    root = tmp_path.resolve()
    seal, folder = _scene(root)
    _expose(folder, seal, [1])
    stamp = folder / "0001.json"
    # A permissive JSON reader would keep the last (correct) frame number.
    stamp.write_bytes(b'{"frame": 2, ' + stamp.read_bytes()[1:])
    with pytest.raises(ValueError, match="noncanonical record"):
        stock.camera(root, seal)


@pytest.mark.parametrize(
    "study, changes, reason",
    [
        (None, {"sources": {}}, "macro version"),
        (None, {"width": 960}, "macro version"),
        (STUDY, {"code": {}}, "different solve or object"),
        (STUDY, {"width": 1920}, "element gate"),
        (None, {"turn": 0}, "direction"),
        (STUDY, {"project": OTHER}, "changed project"),
    ],
)
def test_fresh_seal_cannot_rescue_wrong_recipe(tmp_path, study, changes, reason):
    root = tmp_path.resolve()
    seal, _ = _scene(root, study, **changes)
    with pytest.raises(ValueError, match=reason):
        stock.camera(root, seal, study=study)


@pytest.mark.parametrize(
    "frame, change, reason",
    [
        (1, {"frame": True}, "wrong capture"),
        (1, {"seconds": True}, "exposure time"),
        (1, {"seconds": 0}, "exposure time"),
        (1, {"seconds": 3600}, "exposure time"),
        (1, {"hardware": ""}, "different hardware"),
        (2, {"hardware": "another device"}, "different hardware"),
        (2, {"frame": 1}, "wrong capture"),
        (2, {"input": OTHER}, "wrong capture"),
        (2, {"extra": 0}, "receipt fields"),
    ],
)
def test_bad_receipt_stops_before_next_exposure(tmp_path, frame, change, reason):
    root = tmp_path.resolve()
    seal, folder = _scene(root)
    _expose(folder, seal, range(1, frame + 1))
    stamp = folder / f"{frame:04d}.json"
    stamp.write_bytes(plate.canonical({**plate.read(stamp), **change}))
    with pytest.raises(ValueError, match=reason):
        stock.camera(root, seal)


@pytest.mark.parametrize(
    "study, width, depth, kind",
    [(None, 1920, 8, 2), (None, 960, 16, 2), (STUDY, 384, 16, 2), (None, 1920, 16, 6)],
)
def test_matching_digest_cannot_rescue_wrong_header(tmp_path, study, width, depth, kind):
    root = tmp_path.resolve()
    seal, folder = _scene(root, study)
    _expose(folder, seal, [1], width=width, depth=depth, kind=kind)
    with pytest.raises(ValueError, match="unexpected image type"):
        stock.camera(root, seal, study=study)


def test_revision_is_bound_to_distinct_project_parent_and_intervention(tmp_path):
    root = tmp_path.resolve()
    project = root / "Insert.blend"
    project.write_bytes(b"revised")
    manifest = root / "hesitation.json"
    doc = {
        "parent": STUDY,
        "original": OTHER,
        "project": _digest(project),
        "code": delay.authors(),
        "range": [28, 46],
        "delay": 2,
    }
    plate.write(manifest, doc)
    seal = _digest(manifest)
    assert delay.receipt(root, seal, STUDY, OTHER) == doc
    with pytest.raises(ValueError, match="wrong version"):
        delay.receipt(root, seal, OTHER, OTHER)
    project.write_bytes(b"changed")
    with pytest.raises(ValueError, match="different geometry owner"):
        delay.receipt(root, seal, STUDY, OTHER)
    project.write_bytes(b"revised")
    manifest.write_bytes(plate.canonical({**doc, "original": doc["project"]}))
    with pytest.raises(ValueError, match="different geometry owner"):
        delay.receipt(root, _digest(manifest), STUDY, doc["project"])
    manifest.write_bytes(plate.canonical({**doc, "range": [29, 46]}))
    with pytest.raises(ValueError, match="different variant"):
        delay.receipt(root, seal, STUDY, OTHER)
    with pytest.raises(ValueError, match="wrong intervention"):
        delay.receipt(root, _digest(manifest), STUDY, OTHER)


def test_partial_replacements_resume_only_inside_shutter_interval(tmp_path):
    root = tmp_path.resolve()
    folder = root / "Pictures"
    folder.mkdir()
    _expose(folder, OTHER, [28, 46])
    assert delay.inventory(root, OTHER, BASE, partial=True) == {
        "receipts": _ledger(folder, [28, 46]),
        "seconds": 0.25,
        "count": 2,
    }
    with pytest.raises(FileNotFoundError):
        delay.inventory(root, OTHER, BASE)
    _expose(folder, OTHER, range(29, 46))
    assert delay.inventory(root, OTHER, BASE) == {
        "receipts": _ledger(folder, range(28, 47)),
        "seconds": 19 / 8,
        "count": 19,
    }
    with pytest.raises(ValueError, match="changed replacement"):
        delay.inventory(root, STUDY, BASE)
    _expose(folder, OTHER, [47])
    with pytest.raises(ValueError, match="wrong exposure interval"):
        delay.inventory(root, OTHER, BASE, partial=True)


@pytest.mark.parametrize("suffix", ["png", "json"])
def test_partial_replacements_reject_orphans(tmp_path, suffix):
    root = tmp_path.resolve()
    folder = root / "Pictures"
    folder.mkdir()
    _expose(folder, OTHER, [35])
    (folder / f"0035.{suffix}").unlink()
    with pytest.raises(FileNotFoundError):
        delay.inventory(root, OTHER, BASE, partial=True)


@pytest.mark.parametrize(
    "change", [{"hardware": "other"}, {"frame": 35.0}, {"seconds": True}, {"image": STUDY}]
)
def test_partial_replacements_require_the_same_device_and_valid_receipt(tmp_path, change):
    root = tmp_path.resolve()
    folder = root / "Pictures"
    folder.mkdir()
    _expose(folder, OTHER, [35])
    stamp = folder / "0035.json"
    stamp.write_bytes(plate.canonical({**plate.read(stamp), **change}))
    with pytest.raises(ValueError, match="changed replacement"):
        delay.inventory(root, OTHER, BASE, partial=True)


def test_sealed_tree_and_copy_reject_stale_inputs(tmp_path):
    root = tmp_path.resolve() / "Package"
    (root / "Shot").mkdir(parents=True)
    (root / "Empty").mkdir()
    item = root / "Shot" / "package.json"
    plate.write(item, {"value": 1})
    files = {"Shot/": None, "Empty/": None, "Shot/package.json": _digest(item)}
    record = {"code": {"version": 1}, "files": files}
    manifest = root / "package.json"
    plate.write(manifest, record)
    pin = _digest(manifest)
    assert stock.sealed(root, pin, manifest.name, record["code"]) == record
    with pytest.raises(ValueError, match="different post version"):
        stock.sealed(root, pin, manifest.name, {"version": 2})
    with pytest.raises(ValueError, match="unexpected package"):
        stock.sealed(root, OTHER, manifest.name, record["code"])
    inventory = stock.tree(root)
    copy = root.parent / "Copy"
    stock.target(copy, root)
    stock.duplicate(root, copy, inventory)
    item.write_bytes(b"changed")
    with pytest.raises(ValueError, match="different contents"):
        stock.sealed(root, pin, manifest.name, record["code"])
    retry = root.parent / "Retry"
    with pytest.raises(ValueError, match="changed source tree"):
        stock.duplicate(root, retry, inventory)
    assert not retry.exists()
    assert stock.sealed(copy, pin, manifest.name, record["code"]) == record


def test_target_respects_each_source_and_preexisting_output(tmp_path):
    root = tmp_path.resolve()
    first, second = root / "first", root / "second"
    first.mkdir()
    (second / "sub").mkdir(parents=True)
    with pytest.raises(ValueError, match="inside an original"):
        stock.target(second / "sub" / "output", first, second)
    marker = root / "output"
    marker.write_bytes(b"existing")
    with pytest.raises(ValueError, match="fresh destination"):
        stock.target(marker, first, second)
    assert marker.read_bytes() == b"existing"


def test_aliases_cannot_redirect_scan_or_write(tmp_path):
    root = tmp_path.resolve()
    original = root / "Original"
    original.mkdir()
    alias = root / "alias"
    try:
        alias.symlink_to(original, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory links unavailable")
    with pytest.raises(ValueError, match="linked path"):
        stock.target(alias / "output", original)
    with pytest.raises(ValueError, match="linked path"):
        stock.target(root / "output", alias)
    with pytest.raises(ValueError, match="linked path"):
        stock.tree(root)
    original.rename(root / "renamed")
    with pytest.raises(ValueError, match="fresh destination"):
        stock.target(alias)
    assert not original.exists()


def test_hardlinked_receipt_rejected_before_reading_image(tmp_path):
    root = tmp_path.resolve()
    seal, folder = _scene(root)
    _expose(folder, seal, [1])
    try:
        (folder / "0002.json").hardlink_to(folder / "0001.json")
    except (OSError, NotImplementedError):
        pytest.skip("Hard links unavailable")
    with pytest.raises(ValueError, match="physical file"):
        stock.camera(root, seal)


@pytest.mark.parametrize(
    "changes", [{"turn": True}, {"samples": 0}, {"samples": 32.5}, {"blender": ""}]
)
def test_bad_capture_settings_stop_before_reading_the_frames(tmp_path, changes):
    root = tmp_path.resolve()
    seal, _ = _scene(root, **changes)
    with pytest.raises(ValueError, match="invalid camera capture|changed project or direction"):
        stock.camera(root, seal)


def test_extra_fields_rejected_in_replacement_log(tmp_path):
    root = tmp_path.resolve()
    folder = root / "Pictures"
    folder.mkdir()
    _expose(folder, OTHER, [29])
    file = folder / "0029.json"
    file.write_bytes(plate.canonical({**plate.read(file), "extra": True}))
    with pytest.raises(ValueError, match="unexpected receipt fields"):
        delay.inventory(root, OTHER, BASE, partial=True)


def test_sparse_roll_returns_just_the_valid_pairs(tmp_path):
    root = tmp_path.resolve()
    seal, folder = _scene(root)
    _expose(folder, seal, [4, 74])
    assert stock.preflight(folder, seal, DEVICE, 74, 1920, 2) == {
        f"{n:04}.{ext}" for n in [4, 74] for ext in ("png", "json")
    }
    assert not (folder / "0001.png").exists()
