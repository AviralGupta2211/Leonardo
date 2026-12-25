"""Real Blender checks. Set LEONARDO_BPY_PYTHON to a Python 3.11 that has bpy 4.5."""

import json
import os

import pytest

from leonardo.create.loop import Job, run_take

pytestmark = pytest.mark.skipif(
    not os.environ.get("LEONARDO_BPY_PYTHON"), reason="needs LEONARDO_BPY_PYTHON"
)

SCENE = """
def build(kit):
    red = kit.material("Red", "red")
    wood = kit.material("Wood", "tan", pattern="wood")
    kit.ground(kit.material("Floor paint", "gray"), name="Floor")
    table = kit.group("Table")
    kit.box("Top", (2, 1.2, 0.1), wood, at=(0, 0, 0.75), bevel=0.01, parent=table)
    for i, (x, y) in enumerate(((-0.9, -0.5), (0.9, -0.5), (-0.9, 0.5), (0.9, 0.5))):
        kit.box(f"Leg {i + 1}", (0.08, 0.08, 0.72), wood, at=(x, y, 0.36), parent=table)
    ball = kit.sphere("Ball", 0.15, red, at=(0, 0, 1.6))
    kit.rigid(ball, "falls", "SPHERE", bounce=0.6)
    kit.rigid(kit.scene.objects["Top"], "fixed", "BOX", bounce=0.6)
    lamp = kit.light("Lamp", (1, -2, 3), (0, 0, 0.8), 1, 60)
    kit.value(lamp.data, "energy", 0, 60)
    kit.value(lamp.data, "energy", 1, 160)
    kit.studio_lights((0, 0, 0.8), 1.4)
    kit.world()
    kit.camera([(0, (2.2, -3.6, 1.7), (0, 0, 0.8)), (1, (1.6, -3.4, 1.6), (0, 0, 0.8))], lens=40)
    # EDIT
"""
CHECKS = {
    "seen": {"check": "visible", "object": "Ball", "when": "always"},
    "red": {"check": "color", "object": "Ball", "name": "red"},
    "legs": {"check": "exists", "object": "Leg *", "count": 4},
    "falls": {"check": "moves", "object": "Ball", "min_sizes": 1, "direction": "down"},
    "table": {"check": "still", "object": "Table"},
    "lands": {"check": "touches", "a": "Ball", "b": "Table", "when": "some"},
    "starts apart": {"check": "apart", "a": "Ball", "b": "Table", "when": "start"},
    "above": {"check": "relation", "a": "Ball", "b": "Table", "is": "above", "when": "always"},
    "whole": {"check": "framed", "object": "Ball", "when": "always"},
    "solver": {"check": "simulated", "object": "Ball", "solver": "rigid_body"},
    "bigger": {"check": "larger", "a": "Table", "b": "Ball", "min_ratio": 3},
    "lamp": {"check": "changes", "object": "Lamp", "what": "light"},
    "camera": {"check": "camera", "motion": "moves"},
}
FAULTS = {
    "seen": 'kit.box("Wall", (6, 0.1, 4), wood, at=(0, -1.5, 2))',
    "red": 'ball.data.materials[0] = kit.material("Wrong", "green")',
    "legs": 'kit.scene.objects["Leg 4"].hide_render = True; kit.scene.objects["Leg 4"].name = "X"',
    "falls": 'ball.rigid_body.enabled = False',
    "table": 'kit.key(table, 0, at=(0, 0, 0)); kit.key(table, 1, at=(0.4, 0, 0))',
    "lands": 'ball.location.x = 3',
    "starts apart": 'ball.location.z = 0.94',
    "above": 'ball.location.x = 3',
    "whole": 'kit.scene.camera.data.shift_x = 0.6',
    "solver": 'ball.rigid_body.type = "PASSIVE"',
    "bigger": 'ball.scale = (4, 4, 4)',
    "lamp": 'lamp.data.animation_data_clear()',
    "camera": 'kit.scene.camera.animation_data_clear()',
}  # fmt: skip


def take(tmp_path, source, checks, airborne=("Ball",)):
    job = Job("test", seconds=1, probe_width=64, probe_height=36, probe_samples=1)
    needs = {
        "subject": "Ball" if "Ball" in source else "Hero",
        "checks": list(checks),
        "review": [],
        "airborne": list(airborne),
    }
    return run_take(tmp_path, job, 1, source, needs)


def outcome(report):
    assert report["stage"] == "complete", (report.get("error"), report["stage"])
    return {json.dumps({k: v for k, v in c.items() if k not in ("passed", "observed")}): c["passed"]
            for c in report["checks"]}  # fmt: skip


def test_clean_scene_passes_every_check(tmp_path):
    report = take(tmp_path, SCENE, CHECKS.values())
    assert [c for c in report["checks"] if not c["passed"]] == []
    assert report["passed"] and (tmp_path / "take-1/scene.blend").is_file()


@pytest.mark.parametrize("name", FAULTS)
def test_each_planted_fault_is_caught(tmp_path, name):
    report = take(tmp_path, SCENE.replace("# EDIT", FAULTS[name]), [CHECKS[name]])
    assert outcome(report)[json.dumps(CHECKS[name])] is False


def test_a_close_up_counts_as_visible(tmp_path):
    near = "kit.camera([(0, (0.3, -0.45, 1.02), (0.3, 0, 0.8))], lens=50)"
    check = {"check": "visible", "object": "Table", "when": "start"}
    report = take(tmp_path, SCENE.replace("# EDIT", near), [check])
    row = next(c for c in report["checks"] if c["check"] == "visible")
    assert row["passed"] and row["observed"]["value"]["in_frame"] < 0.2


def test_a_cropped_part_is_reported_even_when_every_check_passes(tmp_path):
    part = {"check": "color", "object": "Leg *", "name": "tan"}
    seen = {"check": "visible", "object": "Table", "when": "always"}
    low = "kit.camera([(0, (2.2, -3.6, 1.7), (0, 0, 1.2))], lens=50)"
    report = take(tmp_path, SCENE.replace("# EDIT", low), [part, seen])
    assert report["passed"]
    crops = {c["object"]: c for c in report["crops"]}
    assert set(crops) == {"Leg *", "Table"} and "bottom" in crops["Leg *"]["cut_by"]
    whole = {**seen, "check": "framed"}
    (tmp_path / "again").mkdir()
    ruled = take(tmp_path / "again", SCENE.replace("# EDIT", low), [part, whole])
    assert not ruled["passed"] and [c["object"] for c in ruled["crops"]] == ["Leg *"]


def test_floating_and_bare_parts_are_reported(tmp_path):
    extra = 'kit.box("Lost", (0.2, 0.2, 0.2), at=(0.5, 0, 1.3))'
    report = take(tmp_path, SCENE.replace("# EDIT", extra), [])
    rows = {c["check"]: c for c in report["checks"]}
    assert rows["attached"]["observed"]["floating"] == [["Lost"]]
    assert rows["materials"]["observed"]["without"] == ["Lost"]
    assert not report["passed"]


TOUR = """
import math

def build(kit):
    m = [kit.material(p, "teal", pattern=p) for p in
         ("wood", "speckle", "noise", "marble", "brushed", "fabric", "checker", "stripes")]
    glass = kit.material("Glass", "white", rough=0.02, glass=1)
    kit.sweep(m[2])
    hero = kit.group("Hero")
    kit.cylinder("Base", 0.5, 0.2, m[0], at=(0, 0, 0.1), bevel=0.02, parent=hero)
    kit.cylinder("Cone", 0.3, 0.5, m[1], at=(0, 0, 0.45), top=0, parent=hero)
    kit.lathe("Vase", [(0, 0), (0.2, 0), (0.3, 0.3), (0.1, 0.6)], glass, at=(1, 0, 0))
    kit.ring("Ring", 0.3, 0.05, m[4], at=(-1, 0, 0.05))
    kit.extrude("Wedge", [(0, 0), (0.5, 0), (0, 0.4)], 0.3, m[5], at=(1.6, 0, 0))
    kit.tube("Cable", [(-2, 0, 0.04), (-1.8, 0.3, 0.2), (-1.5, 0, 0.04)], [0.05, 0.03, 0.05], m[6])
    kit.text("Word", "ZO", 0.4, 0.1, m[7], at=(0, 0.8, 0.12))
    kit.terrain("Hill", (1, 1), lambda x, y: 0.2 * math.cos(3 * x) * math.cos(3 * y), m[3],
                at=(0, 2, 0), steps=20)
    cloth = kit.terrain("Cloth", (0.8, 0.8), lambda x, y: 0, m[5], at=(0, 0, 0.9), steps=14)
    kit.cloth(cloth)
    for name in ("Cone", "Base", "Studio sweep"):
        kit.collider(kit.scene.objects[name])
    drop = kit.sphere("Drop", 0.02, m[1], at=(0, 0, -5))
    source = kit.box("Emitter", (0.3, 0.3, 0.05), m[0], at=(-1, 0, 1.6))
    kit.particles(source, drop, 40, 0, 0.8, 1, speed=0.2)
    jelly = kit.terrain("Jelly", (0.3, 0.3), lambda x, y: 0, m[3], at=(1.6, 0, 1.0), steps=5)
    kit.soft(jelly)
    cat = kit.organic("Cat", [([(0, 0, 0.2), (0.5, 0, 0.25)], [0.15, 0.12]),
                              ([(0, 0, 0.2), (0, 0, 0)], [0.05, 0.04])], m[1], at=(-2, 2, 0.03))
    kit.fur(kit.sphere("Puff", 0.2, m[2], at=(-1.5, 1.5, 0.19)), 0.05, count=100)
    seed = kit.sphere("Seed", 0.03, m[3], at=(2, 2, 0.02), sides=8)
    kit.scatter("Seeds", seed, [((2.2 + i / 10, 2, 0.02), 1, 0) for i in range(5)])
    kit.ocean("Sea", 6, 0.05, m[0], at=(0, 9, 0), detail=6)
    kit.follow(kit.scene.objects["Ring"], lambda t: (-1, -t, 0.05), lambda t: (0, 0, 200 * t))
    kit.key(kit.scene.objects["Word"], 0, scale=1)
    kit.key(kit.scene.objects["Word"], 1, scale=1.4)
    kit.sky(20)
    kit.studio_lights((0, 0, 0.4), 2)
    kit.camera([(0, (0, -6, 2), (0, 0, 0.4))], focus=hero, fstop=2.8)
"""


def test_every_kit_part_survives_save_and_reopen(tmp_path):
    checks = [
        {"check": "simulated", "object": "Cloth", "solver": "cloth"},
        {"check": "changes", "object": "Cloth", "what": "shape"},
        {"check": "simulated", "object": "Jelly", "solver": "soft_body"},
        {"check": "moves", "object": "Jelly", "min_sizes": 0.3, "direction": "down"},
        {"check": "simulated", "object": "Emitter", "solver": "particles"},
        {"check": "rotates", "object": "Ring", "min_degrees": 150},
        {"check": "changes", "object": "Word", "what": "size"},
        {"check": "camera", "motion": "still"},
        {"check": "exists", "object": "Cat", "count": 1},
        {"check": "changes", "object": "Sea", "what": "shape"},
        {"check": "relation", "a": "Key light", "b": "Hero", "is": "left_of", "when": "start"},
        {"check": "visible", "object": "Hero", "when": "always"},
    ]
    report = take(tmp_path, TOUR, checks, ["Cloth", "Emitter", "Jelly"])
    assert report.get("error") is None
    assert [c for c in report["checks"] if not c["passed"]] == []


def test_program_errors_carry_the_line(tmp_path):
    report = take(tmp_path, "def build(kit):\n    Ball = 1\n    missing()\n", [])
    assert report["stage"] == "build" and "program line 3" in report["error"]
