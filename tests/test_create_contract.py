import copy
import json
from pathlib import Path

import pytest

from leonardo.create.contract import (
    CHECKS,
    ContractError,
    read_requirements,
    schema_text,
    uncovered,
    validate_requirements,
)
from leonardo.create.guard import GuardError, check_program
from leonardo.create.loop import HERE, Job
from leonardo.create.prompt import kit_reference, look_request

BRIEF = "A red ball drops onto a wooden table, bounces, and glows softly at dusk."
GOOD = {
    "subject": "Ball",
    "checks": [
        {"check": "visible", "object": "Ball", "when": "always", "quote": "A red ball"},
        {"check": "color", "object": "Ball", "name": "red", "quote": "red ball"},
        {
            "check": "touches",
            "a": "Ball",
            "b": "Table",
            "when": "some",
            "quote": "onto a wooden table",
        },
    ],
    "review": [{"quote": "at dusk", "why": "Mood is judged by eye"}],
    "airborne": ["Ball"],
}


def test_valid_requirements_and_uncovered_words(tmp_path):
    assert validate_requirements(copy.deepcopy(GOOD), BRIEF) == GOOD
    assert uncovered(GOOD, BRIEF) == ["drops", "bounces", "glows", "softly"]
    path = tmp_path / "r.json"
    path.write_text(json.dumps(GOOD))
    assert read_requirements(path, BRIEF)["subject"] == "Ball"
    path.write_text("{")
    with pytest.raises(ContractError, match="not valid JSON"):
        read_requirements(path, BRIEF)


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d.pop("review"),
        lambda d: d["checks"].pop(),
        lambda d: d["checks"][0].update(check="beautiful"),
        lambda d: d["checks"][0].update(when="sometimes"),
        lambda d: d["checks"][1].update(name="crimson"),
        lambda d: d["checks"][1].update(extra=1),
        lambda d: d["checks"][1].pop("name"),
        lambda d: d["checks"][1].update(quote="blue ball"),
        lambda d: d["checks"][1].update(quote="all"),  # part of a word is no quote
        lambda d: d["checks"][1].update(quote="..."),
        lambda d: d["review"][0].update(why=" "),
        lambda d: d.update(subject="Table"),
        lambda d: d.update(airborne="Ball"),
        lambda d: d["checks"].append(
            {"check": "moves", "object": "Ball", "min_sizes": True, "quote": "drops"}
        ),
    ],
)
def test_vague_or_unquoted_requirements_are_rejected(edit):
    data = copy.deepcopy(GOOD)
    edit(data)
    with pytest.raises(ContractError):
        validate_requirements(data, BRIEF)


def test_requests_describe_every_check_and_kit_method():
    assert all(f"- {name} (" in schema_text() for name in CHECKS)
    text = kit_reference((HERE / "kit.py").read_text())
    assert "kit.box(name, size" in text and "(self" not in text and "kit._" not in text


def test_guard_accepts_ordinary_scene_code():
    check_program(
        "import bpy\nimport math\nfrom mathutils import Vector\n"
        "def build(kit):\n"
        "    b = kit.box('Box', (1, 1, 1))\n"
        "    bpy.ops.object.select_all(action='DESELECT')\n"
        "    bpy.data.objects['Box'].location = Vector((0, 0, math.pi))\n"
    )


@pytest.mark.parametrize(
    "line",
    [
        "import os",
        "import bpy as b",
        "from bpy import ops",
        "from math import *",
        "open('x')",
        "getattr(kit, 'x')",
        "x = eval",
        "x = bpy",
        "x = bpy.ops",
        "x = bpy.data",
        "bpy.ops.wm.save_mainfile()",
        "bpy.ops.export_scene.gltf()",
        "bpy.app.handlers.frame_change_pre.append(1)",
        "bpy.data.libraries.load('x')",
        "bpy.data.images.load('x')",
        "bpy.context.blend_data.texts.new('x')",
        "kit.scene.render.filepath = 'x'",
        "bpy.ops.object.volume_import(filepath='x')",
        "().__class__",
        "kit._finish()",
        "'{0.__class__}'.format(kit)",
        "kit.box.__globals__",
        "math = 1",
        "x = (",
    ],
)
def test_guard_refuses_files_processes_and_reflection(line):
    with pytest.raises(GuardError):
        check_program(f"import bpy\nimport math\ndef build(kit):\n    {line}\n")


def test_guard_needs_one_entry_point():
    for source in ("x = 1", "def build(): pass", "def build(kit): pass\ndef build(kit): pass"):
        with pytest.raises(GuardError, match="build"):
            check_program(source)


def test_author_is_told_what_the_frame_cuts():
    job = Job("A red ball")
    crops = [{"object": "Red lens", "frame": 1, "inside": 0.0, "cut_by": ["top"]}]
    text = look_request(job, Path("job"), 1, {"crops": crops})
    assert "- Red lens: 0.0% inside at frame 1, cut by top" in text
    assert "cut by the frame" not in look_request(job, Path("job"), 1, {"crops": []})
