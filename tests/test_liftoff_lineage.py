"""Keep the shoot identities and all exposure receipts distinct."""

import importlib
import struct
from copy import deepcopy

import pytest

pytest.importorskip("numpy")
records = importlib.import_module("experiments.after_rain.records")
production = importlib.import_module("experiments.after_rain.production")
lineage = importlib.import_module("experiments.liftoff.lineage")
package = importlib.import_module("experiments.liftoff.package")
performance = importlib.import_module("experiments.liftoff.performance")


def test_handle_count():
    jobs = lineage.expected()
    assert sorted(f for i, f in jobs if i == 3) == list(range(168, 173))
    assert sorted(f for i, f in jobs if i == 4) == list(range(168, 205))
    assert len(jobs) == 42


def fake(root, parent=None):
    root.mkdir()
    (root / "Scene.blend").write_text(root.name)
    spec = {
        "width": 1920,
        "fps": 24,
        "samples": 224,
        "clock": [1, 240],
        "adaptive": 0.009,
        "sources": records.source_digests(),
        "scene": records.digest(root / "Scene.blend"),
    }
    if parent is not None:
        spec["take"] = {
            "author": performance.author(),
            "parent": parent,
            "mode": "clarity",
            "pilot": False,
            "interval": [168, 204],
        }
    records.write(root / "scene.json", spec)
    seal = records.digest(root / "scene.json")
    for i, f in records.coordinates():
        if parent and not lineage.window(i, f):
            continue
        frame, stamp = lineage.paths(root, i, f)
        frame.parent.mkdir(parents=True, exist_ok=True)
        # Header-only fixture for a ledger check, never submitted to a decoder.
        frame.write_bytes(
            records.PNG + struct.pack(">IIBB", 1920, 1080, 16, 2) + f"{root.name}/{i}/{f}".encode()
        )
        row = {
            "shot": i,
            "frame": f,
            "seconds": 1.0,
            "hardware": "test",
            "manifest": seal,
            "sha256": records.digest(frame),
        }
        records.write(stamp, row)
    _, log = records.inventory(root, seal, spec, partial=parent is not None)
    return seal, spec, log


@pytest.fixture
def shoots(tmp_path):
    root = tmp_path.resolve()
    a, b, out = (root / n for n in ("film", "replacement", "result"))
    first, base, log = fake(a)
    second, variant, batches = fake(b, first)
    doc = {
        "scene_manifest": first,
        "post": production.post_digests(),
        "format": production.FORMAT,
        "direction": production.direction({}),
        "plates": log,
        "files": production.tree(a),
    }
    records.write(a / "release.json", doc)
    pin = records.digest(a / "release.json")
    state = lineage.input_state(a, pin, b, second, batches["receipts"])
    out.mkdir()
    lineage.stage(out, a, b)
    return (a, pin, b, second, batches["receipts"]), out, state, doc, base, variant


def test_mixed_ledger(shoots):
    args, root, state, doc, base, variant = shoots
    result = lineage.inspect(root, state, doc)
    assert (result["new"], result["reused"], result["new_seconds"]) == (42, 222, 42.0)
    assert result["new_ledger"] == args[-1]
    for i, f in records.coordinates():
        source = args[2] if 168 <= f <= 204 else args[0]
        for x, y in zip(lineage.paths(source, i, f), lineage.paths(root, i, f), strict=True):
            assert not x.samefile(y) and x.read_bytes() == y.read_bytes()
    assert lineage.input_state(*args) == state
    with pytest.raises(ValueError, match="unapproved"):
        lineage.input_state(*args[:-1], "0" * 64)
    with pytest.raises(ValueError, match="new receipt mismatch"):
        lineage.inspect(root, dict(state, new_receipts="0" * 64), doc)
    for key, value in (
        ("pilot", True),
        ("mode", "unknown"),
        ("author", {}),
        ("interval", [167, 204]),
        ("parent", "1" * 64),
    ):
        changed = deepcopy(variant)
        changed["take"][key] = value
        with pytest.raises(ValueError):
            lineage.validate(base, state["source"], changed)
    for key, value in (("samples", 128), ("width", 320), ("scene", base["scene"])):
        with pytest.raises(ValueError):
            lineage.validate(base, state["source"], {**variant, key: value})


def test_forged_timing_does_not_hide_in_reuse(shoots):
    _, root, state, doc, *_ = shoots
    for f, match in ((167, "reused bytes changed"), (168, "new receipt mismatch")):
        _, stamp = lineage.paths(root, 4, f)
        original = stamp.read_bytes()
        row = records.read(stamp)
        stamp.write_bytes(records.canonical({**row, "seconds": 2.0}))
        with pytest.raises(ValueError, match=match):
            lineage.inspect(root, state, doc)
        stamp.write_bytes(original)


def test_substitution_and_orphans(shoots):
    args, root, state, doc, *_ = shoots
    old, new = lineage.paths(args[0], 3, 170), lineage.paths(root, 3, 170)
    for a, b in zip(old, new, strict=True):
        b.write_bytes(a.read_bytes())
    with pytest.raises(ValueError, match="changed render input"):
        lineage.inspect(root, state, doc)
    lineage.paths(args[2], 4, 200)[0].unlink()
    with pytest.raises(ValueError, match="incomplete"):
        lineage.input_state(*args)


def test_data_scope_and_lossless_boundaries():
    a = [str(i) for i in range(240)]
    b = a.copy()
    b[179:187] = ["revised"] * 8
    assert package.boundaries(a, b, 171) == list(range(180, 188))
    for f in (1, 167, 205, 240):
        changed = b.copy()
        changed[f - 1] = "bad"
        with pytest.raises(ValueError, match="interval"):
            package.boundaries(a, changed, 169)
    b[185] = a[185]
    with pytest.raises(ValueError, match="missing launch"):
        package.boundaries(a, b, 169)


@pytest.mark.parametrize("frame", [167, 168])
def test_replacement_cannot_repeat_a_retained_exposure(shoots, tmp_path, frame):
    args, _, _, doc, _, variant = shoots
    a, rev, b, seal, _ = args
    p, st = lineage.paths(b, 4, 168)
    old, _ = lineage.paths(a, 4, frame)
    p.write_bytes(old.read_bytes())
    st.write_bytes(records.canonical({**records.read(st), "sha256": records.digest(p)}))
    _, data = records.inventory(b, seal, variant, partial=True)
    state = lineage.input_state(a, rev, b, seal, data["receipts"])
    staged = tmp_path.resolve() / "checked"
    staged.mkdir()
    lineage.stage(staged, a, b)
    if frame == 167:
        with pytest.raises(ValueError, match="repeated exposure"):
            lineage.inspect(staged, state, doc)
    else:
        assert lineage.inspect(staged, state, doc)["new"] == 42
