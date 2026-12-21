import json
import sys
from dataclasses import replace
from itertools import combinations

import pytest

from experiments.assembly_pilot import cabinet_plan, case_plan, main, scene
from leonardo.assembly import HIGH, LOW, At, Part, Plan, against, compile_assembly


def _parts(result):
    return {part["id"]: part for part in result["parts"]}


def _pos(part, axis, t, side=0):
    center = (1 - t) * part["start"][axis] + t * part["end"][axis]
    return center + side * part["size"][axis] / 2


def test_bidirectional_solution_and_inherited_travel():
    # The ball constrains the block's X even though the equation names the ball first.
    plan = Plan()
    plan.parts.extend(
        [Part("ball", "sphere", (2, 2, 2), "a"), Part("block", "box", (4, 2, 2), "b")]
    )
    plan.constraints = [
        ("ball", "x", against("block", HIGH)),
        ("ball", "x", At(offset=1, travel=-2)),
        ("block", "y", At(travel=3)),
        ("block", "z", At(own=LOW)),
        ("ball", "y", At("block")),
        ("ball", "z", At("block")),
    ]
    result = compile_assembly(plan)
    parts = _parts(result)
    assert parts["block"]["start"] == [-2, 0, 1]
    assert parts["block"]["end"] == [-4, 3, 1]
    assert parts["ball"]["end"] == [-1, 3, 1]
    plan.parts.reverse()
    plan.constraints.reverse()
    assert compile_assembly(plan) == result


@pytest.mark.parametrize("extended, stages, stroke", [(False, 1, 0.32), (True, 2, 0.46)])
def test_case_connected_throughout(extended, stages, stroke):
    parts = _parts(scene("case", extended))
    grip, shell = parts["grip"], parts["shell"]
    assert sum(name.startswith("rail_") for name in parts) == 2 * stages
    assert shell["start"] == shell["end"]
    for hand in "lr":
        for row in "fb":
            wheel = parts["wheel_" + hand + row]
            assert wheel["start"] == wheel["end"]
            assert wheel["shape"] == "cylinder"
            assert wheel["size"][0] == wheel["size"][2] != wheel["size"][1]
            assert _pos(wheel, 2, 0, LOW) == pytest.approx(0)
            assert _pos(wheel, 2, 0, HIGH) < _pos(shell, 2, 0, LOW)
            if row == "f":
                assert _pos(wheel, 1, 0, LOW) == pytest.approx(_pos(shell, 1, 0, LOW))
        for t in (0, 0.5, 1):
            parent = parts["socket_" + hand]
            for i in range(stages):
                rail = parts[f"rail_{hand}{i}"]
                assert rail["start"][:2] == rail["end"][:2] == parent["start"][:2]
                assert _pos(rail, 2, t, LOW) < _pos(parent, 2, t, HIGH) < _pos(rail, 2, t, HIGH)
                assert _pos(rail, 2, t) - rail["start"][2] == pytest.approx(
                    t * stroke * (i + 1) / stages
                )
                parent = rail
            assert _pos(parent, 2, t, HIGH) == pytest.approx(_pos(grip, 2, t, LOW))
            assert abs(_pos(parent, 0, t) - _pos(grip, 0, t)) < grip["size"][0] / 2
            assert _pos(parent, 1, t) == _pos(grip, 1, t)


@pytest.mark.parametrize("extended", [False, True])
def test_cabinet_opposed_motion_and_clearance(extended):
    parts = _parts(scene("other", extended))
    assert ("door_r" in parts) == extended
    directions = {"l": 1, "r": -1} if extended else {"l": 1}
    for hand, sign in directions.items():
        for prefix in ("pull_", "door_"):
            p = parts[prefix + hand]
            assert p["end"][0] - p["start"][0] == pytest.approx(sign * 0.4)
            assert p["end"][1:] == p["start"][1:]
    for t in (0, 0.25, 0.5, 0.75, 1):
        for a, b in combinations(parts.values(), 2):
            assert any(
                abs(_pos(a, i, t) - _pos(b, i, t)) >= (a["size"][i] + b["size"][i]) / 2 - 1e-9
                for i in range(3)
            ), (a["id"], b["id"], t)


def test_geometry_reacts_to_parameters():
    case = _parts(compile_assembly(case_plan(diameter=0.1, width=0.5, stroke=0.24)))
    assert _pos(case["shell"], 2, 0, LOW) == pytest.approx(0.11)
    assert case["rail_r0"]["start"][0] == pytest.approx(0.11)
    assert case["grip"]["end"][2] - case["grip"]["start"][2] == pytest.approx(0.24)
    door = _parts(compile_assembly(cabinet_plan(bay=0.5)))["door_l"]
    assert door["end"][0] - door["start"][0] == pytest.approx(0.52)


@pytest.mark.parametrize(
    "shape,size",
    [
        ("sphere", (1, 2, 1)),
        ("cylinder", (1, 1, 1)),
        ("cylinder", (1, 2, 3)),
        ("box", (1, 0, 1)),
        ("box", (1, float("inf"), 1)),
        ("cone", (1, 1, 1)),
    ],
)
def test_bad_geometry(shape, size):
    plan = Plan()
    plan.add(Part("a", shape, size, "red"), x=At(), y=At(), z=At(own=LOW))
    with pytest.raises(ValueError, match="Invalid"):
        compile_assembly(plan)


@pytest.mark.parametrize(
    "part,axis,change,error",
    [
        ("grip", "x", {"travel": 0.5}, "Lost contact"),
        ("rail_l0", "z", {"travel": 0.31}, "Conflicting z"),
        ("wheel_rf", "z", {"offset": 0.01}, "Conflicting z"),
        ("shell", "x", {"reference": "grip"}, "Unanchored x"),
        ("shell", "x", {"reference": "missing"}, "Unknown part"),
        ("shell", "x", {"travel": float("nan")}, "Invalid offset"),
        ("plate", "z", {"travel": -1}, "below floor|Lost contact"),
    ],
)
def test_broken_constraints(part, axis, change, error):
    plan = case_plan()
    plan.constraints = [
        (p, a, replace(at, **change) if (p, a) == (part, axis) else at)
        for p, a, at in plan.constraints
    ]
    with pytest.raises(ValueError, match=error):
        compile_assembly(plan)


def test_too_short_rail_leaves_socket():
    plan = case_plan()
    plan.parts = [
        replace(p, size=(0.022, 0.022, 0.18)) if p.id == "rail_l0" else p for p in plan.parts
    ]
    with pytest.raises(ValueError, match="Lost contact"):
        compile_assembly(plan)


def test_floor_and_duplicate_id():
    plan = Plan()
    plan.add(Part("p", "box", (1, 1, 1), "red"), x=At(), y=At(), z=At(own=LOW, travel=-0.1))
    with pytest.raises(ValueError, match="below floor"):
        compile_assembly(plan)
    plan.parts *= 2
    with pytest.raises(ValueError, match="duplicate"):
        compile_assembly(plan)


def test_stable_cli(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["assembly_pilot"])
    main()
    first = capsys.readouterr().out
    main()
    assert first == capsys.readouterr().out
    assert json.loads(first) == {
        name: {"original": scene(name), "edited": scene(name, True)} for name in ("case", "other")
    }
    monkeypatch.setattr(sys, "argv", ["assembly_pilot", "case", "--extended"])
    main()
    assert json.loads(capsys.readouterr().out) == scene("case", True)
    with pytest.raises(ValueError, match="Unknown scene"):
        scene("unknown")
