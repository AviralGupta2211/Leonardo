"""Adverse checks on the original artwork, closed settings and offline handoff."""

import json
import shutil
import subprocess
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256

import pytest

from experiments.vector_titles import contract, export, iris

NODE = pytest.mark.skipif(not shutil.which("node"), reason="needs a local Node runtime")


@pytest.mark.parametrize(
    "text",
    [
        "[]",
        "NaN",
        '{"x":Infinity}',
        '{"x":1.5}',
        '{"x":null}',
        '{"x":{}}',
        '{"x":1,"x":2}',
        '{"k":true, "k":false}',
        " " * 1024 + "{}",
    ],
)
def test_bad_direction_syntax(text):
    with pytest.raises(ValueError):
        contract.note(text)


@pytest.mark.parametrize(
    ("path", "bad"),
    [
        (("version",), True),
        (("width",), 1920.0),
        (("height",), 1),
        (("first",), 278),
        (("layers", 0, "name"), "path.jsx"),
        (("layers", 0, "name"), "a" * 49),
        (("layers", 0, "width"), False),
        (("layers", 1, "width"), float("inf")),
        (("layers", 0, "color", 0), -1),
        (("layers", 0, "section"), "word"),
        (("layers", 1, "keys", 3, "position", 0), 12),
        (("layers", 1, "keys", 0, "frame"), 278),
        (("layers", 1, "keys", 3, "opacity"), float("nan")),
        (("layers", 1, "keys", 4, "opacity"), 1.01),
        (("layers", 1, "keys", 80, "points"), [[12, 23]]),
        (("layers", 5, "points"), [[0, 0]]),
        (("layers", 0, "keys"), []),
    ],
)
def test_exact_bounded_contract(path, bad):
    plan = iris.layout()
    obj = plan
    for field in path[:-1]:
        obj = obj[field]
    obj[path[-1]] = bad
    with pytest.raises(ValueError):
        contract.literal(plan)


def test_safe_area_and_name_collisions():
    base = iris.layout()
    first, second, *_ = base["layers"]
    key = first["keys"][-1]
    key["position"] = [96, 54]
    with pytest.raises(ValueError, match="safe"):
        contract.validate(base)
    key["position"] = [910, 500]
    second["name"] = first["name"].lower()
    with pytest.raises(ValueError, match="name"):
        contract.validate(base)


def test_unknown_template_and_script_boundary():
    for template in ["", export.TOKEN * 2]:
        with pytest.raises(ValueError):
            export.jsx_text(template, iris.layout())
    page = export.build_page(iris.layout(), {}, [], "</ScRiPt><other>")
    assert page.lower().count("</script>") == 1
    assert r"\u003c/ScRiPt>\u003cother>" in page
    content = page.split("<script>")[1].split("</script>")[0]
    assert (
        "script-src 'sha256-" + b64encode(sha256(content.encode()).digest()).decode() + "'" in page
    )
    assert "connect-src 'none'" in page


@NODE
@pytest.mark.parametrize(
    "change",
    [
        {"x": 435},
        {"tracking": -19},
        {"delay": 17},
        {"weight": True},
        {"duration": 19},
        {"primary": "#00000G"},
        {"accent": "blue"},
        {"caption": 0},
        {"__proto__": {}},
        {"command": "anything"},
        {"x": None},
    ],
)
def test_unknown_or_out_of_range_settings_are_rejected_before_output(tmp_path, change):
    dest = tmp_path.resolve() / "Export"
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        export.write(dest, change)
    assert not dest.exists()


@NODE
@pytest.mark.parametrize(
    "direction",
    [
        {"x": 436, "y": 302, "tracking": -18, "weight": 75, "duration": 20, "delay": 0},
        {"x": 1484, "y": 778, "tracking": 26, "weight": 140, "duration": 52, "delay": 16},
        {
            "x": 1466,
            "y": 477,
            "tracking": 15,
            "weight": 119,
            "duration": 45,
            "delay": 4,
            "primary": "#E4F2FF",
            "accent": "#65DAFD",
        },
    ],
)
def test_full_boundary_samples_and_inverse(direction):
    plan = iris.layout()
    initial = deepcopy(plan)
    results, peak = export.checked(plan, {**direction, "caption": False})
    assert results["undo"] == initial == plan
    assert peak < 1e-15
    assert results["note"]["primary"] == direction.get("primary", "#f5f4ec").lower()
    for layer, old in zip(results["target"]["layers"], initial["layers"], strict=True):
        assert layer["width"] == pytest.approx(old["width"] * direction["weight"] / 100)
        assert len(layer["keys"]) == 84
        offset = direction["tracking"] * (layer["letter"] - 1.5) if layer["letter"] >= 0 else 0
        x, y = old["keys"][-1]["position"]
        assert layer["keys"][-1]["position"] == pytest.approx(
            [x + direction["x"] - 1428 + offset, y + direction["y"] - 530]
        )
        if layer["section"] == "caption":
            assert not any(k["opacity"] for k in layer["keys"])
        else:
            assert layer["keys"][direction["delay"]]["opacity"] == 0
            assert layer["keys"][direction["delay"] + direction["duration"]]["opacity"] == 1


@NODE
def test_replay_script_and_fresh_destination(tmp_path):
    folder = tmp_path.resolve() / "Title"
    doc = export.write(folder, {"caption": False})
    assert doc["recorded_samples"] == 2268
    for name, digest in doc["files"].items():
        assert sha256((folder / name).read_bytes()).hexdigest() == digest
    assert doc == json.loads((folder / "receipt.json").read_text())
    prefix, suffix = (export.HERE / "shapes.jsx").read_text().split(export.TOKEN)
    script = (folder / "IRIS.jsx").read_text()
    assert script.startswith(prefix) and script.endswith(suffix)
    plan = json.loads(script[len(prefix) : -len(suffix)])
    assert contract.validate(plan) == json.loads((folder / "Motion.json").read_text())
    with pytest.raises(ValueError, match="new local output"):
        export.write(folder, {})
    assert doc == json.loads((folder / "receipt.json").read_text())


def test_wrong_set_or_link_is_rejected(tmp_path):
    local = tmp_path.resolve()
    with pytest.raises(ValueError):
        export.pictures(None, "0" * 64)
    with pytest.raises(ValueError):
        export.write(local / "output", {}, local, "0" * 64)
    (local / "0277.png").write_bytes(b"broken")
    with pytest.raises(ValueError):
        export.fingerprint(local)
    (local / "0278.png").symlink_to(local / "0277.png")
    (local / "0277.png").write_bytes(export.HEADER + b"test")
    with pytest.raises(ValueError):
        export.fingerprint(local)
