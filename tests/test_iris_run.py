"""Exercise Aster request, motion witnesses and geometry identity checks."""

import json
from collections import UserDict
from types import SimpleNamespace as Obj

import pytest

from experiments import iris_model, iris_run, iris_stage


class Objects(UserDict):
    def __iter__(self):
        return iter(self.data.values())


@pytest.mark.parametrize("name", ("original", "edit"))
def test_rig_and_recipe(name):
    plan = json.loads(iris_run.recipe(name))
    assert plan == iris_model.plan(name)
    assert (
        iris_run.source(name)["scene_sha256"]
        != iris_run.source("edit" if name == "original" else "original")["scene_sha256"]
    )
    pose = iris_model.pose(plan, 48)
    body = Obj(rotation_euler=Obj(z=pose["body"]), name="Bayonet")
    objects = Objects(Bayonet=body)
    for i in range(plan["blades"]):
        theta = iris_stage.math.tau * i / plan["blades"]
        for part, angle in (
            ("Journal", theta),
            ("Leaf", theta + iris_stage.math.pi - pose["swing"]),
        ):
            label = f"{part} {i + 1:02}"
            objects[label] = Obj(
                name=label,
                type="MESH",
                parent=body,
                hide_render=False,
                rotation_euler=Obj(z=angle),
                location=(*iris_model.polar(plan["pitch_radius"], theta), 0),
            )
    scene = Obj(objects=objects)
    iris_stage.assembly(scene, plan, pose)
    objects["Leaf 01"].rotation_euler.z += 0.001
    with pytest.raises(ValueError, match="pivot"):
        iris_stage.assembly(scene, plan, pose)
    del objects["Leaf 01"]
    with pytest.raises(ValueError, match="leaf count"):
        iris_stage.assembly(scene, plan, pose)


@pytest.mark.parametrize("field", ("angle", "key", "eye"))
def test_wrong_pose(field):
    pose = iris_model.pose(iris_model.plan("original"), 96)
    actual = {
        "angle": pose["driver"],
        "key": [*pose["key"], pose["watts"]],
        "eye": list(pose["eye"]),
    }
    iris_stage.witness(96, pose, actual)
    if field == "angle":
        actual[field] += 0.001
    else:
        actual[field][-1] += 0.01
    with pytest.raises(ValueError, match=field):
        iris_stage.witness(96, pose, actual)


@pytest.mark.parametrize("offset", ["location", "evaluated"])
def test_displaced_journal(offset):
    from experiments.iris_journals import origin

    journal = Obj(location=[0.0] * 3, matrix_local=Obj(translation=[0.0] * 3))
    origin(journal, 7)
    point = journal.location if offset == "location" else journal.matrix_local.translation
    point[0] = 0.1
    with pytest.raises(ValueError, match="Displaced journal 7"):
        origin(journal, 7)
