"""Pure reconciliation and small Blender API doubles. No Blender or disk writes."""

import json
import sys
from copy import deepcopy
from itertools import product
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from experiments import assembly_reconcile as edit
from experiments.assembly_pilot import scene


def box(key, finish="oak"):
    return {
        "id": key,
        "finish": finish,
        "shape": "box",
        "size": [2, 2, 2],
        "start": [0, 0, 1],
        "end": [0, 0, 1],
    }


@pytest.fixture
def plans():
    base = {"parts": [box("a"), box("b")]}
    live = {"a": "brass", "b": "oak"}
    incoming = {"parts": [box("c", "rubber"), box("b", "teal"), box("a")]}
    return base, live, incoming


def test_disjoint_reordered_and_convergent(plans):
    base, live, incoming = plans
    before = deepcopy(plans)
    expected = {"parts": [box("c", "rubber"), box("b", "teal"), box("a", "brass")]}
    assert edit.reconcile(*plans) == expected
    assert plans == before
    incoming["parts"][-1]["finish"] = "brass"
    assert edit.reconcile(base, live, incoming) == expected


def test_local_override_remains_visible_on_next_revision(plans):
    _, _, incoming = plans
    resolved = edit.reconcile(*plans)
    live = {p["id"]: p["finish"] for p in resolved["parts"]}
    edit.check(incoming, live, resolved)
    with pytest.raises(edit.Conflict, match="finish mismatch"):
        edit.check(incoming, live, incoming)
    later = deepcopy(incoming)
    later["parts"].append(box("d"))
    later["parts"][2]["finish"] = "ivory"
    with pytest.raises(edit.Conflict, match="competing"):
        edit.reconcile(incoming, live, later)


@pytest.mark.parametrize(
    "change",
    [
        {"shape": "sphere"},
        {"start": [1, 0, 1]},
        {"end": [0, 0, 2]},
        {"size": [1, 1, 1]},
        {"id": "renamed"},
        {"extra": 0},
        {"finish": "unlisted"},
    ],
)
def test_unsupported_existing_edits(plans, change):
    base, live, incoming = plans
    incoming["parts"][-1].update(change)
    with pytest.raises(edit.Conflict):
        edit.reconcile(*plans)
    expected = {"parts": [dict(box("a", "brass"), **change), box("b")]}
    with pytest.raises(edit.Conflict):
        edit.check(base, live, expected)


@pytest.mark.parametrize("name", ["case", "other"])
def test_resizing_pilot_is_not_additive(name):
    base = scene(name)
    live = {p["id"]: p["finish"] for p in base["parts"]}
    with pytest.raises(edit.Conflict, match="geometry"):
        edit.reconcile(base, live, scene(name, True))


@pytest.mark.parametrize(
    "change",
    [
        {"id": "a"},
        {"id": "/private/path"},
        {"shape": "cone"},
        {"size": [1, 2, 3], "shape": "cylinder"},
        {"size": [0, 1, 1]},
        {"end": [0, 0, 0]},
        {"start": [True, 0, 1]},
        {"start": [float("nan"), 0, 1]},
        {"finish": "chrome"},
        {"finish": []},
        {"parent": "a"},
    ],
)
def test_invalid_addition(plans, change):
    plans[2]["parts"][0].update(change)
    with pytest.raises(edit.Conflict):
        edit.reconcile(*plans)


def test_strict_addition_and_exact_scene_membership(plans):
    base, live, incoming = plans
    with pytest.raises(edit.Conflict, match="addition"):
        edit.reconcile(base, live, base)
    for bad in ({"a": "oak"}, dict(live, c="oak"), dict(live, a="unknown")):
        with pytest.raises(edit.Conflict):
            edit.reconcile(base, bad, incoming)
    incoming["parts"].pop()
    with pytest.raises(edit.Conflict, match="removal"):
        edit.reconcile(*plans)


@pytest.mark.parametrize("text", ['{"parts": [],"parts": []}', "junk", None])
def test_bad_source(text):
    with pytest.raises(edit.Conflict):
        edit.parse_plan(text)


def material(finish):
    rgb, metal, rough = edit.PALETTE[finish]
    inputs = {
        "Base Color": NS(default_value=(*rgb, 1)),
        "Metallic": NS(default_value=metal),
        "Roughness": NS(default_value=rough),
    }
    shader = NS(type="BSDF_PRINCIPLED", mute=False, inputs=inputs)
    output = NS(type="OUTPUT_MATERIAL")
    link = NS(from_node=shader, to_node=output, to_socket=NS(name="Surface"), is_muted=False)
    tree = NS(animation_data=None, nodes=[shader, output], links=[link])
    return NS(
        name="unrelated.001",
        use_nodes=True,
        node_tree=tree,
        animation_data=None,
        diffuse_color=(*rgb, 1),
    )


class Identity:
    def __matmul__(self, value):
        return value


class Object(dict):
    def __init__(self, key, mat):
        super().__init__(leo_part=key)
        self.name = "renamed.002"
        self.type = "MESH"
        self.data = NS(
            vertices=[NS(co=xyz) for xyz in product((-1, 1), (-1, 1), (0, 2))], materials=[mat]
        )
        self.material_slots = [NS(link="DATA", material=mat)]
        self.matrix_world = Identity()


class Scene(dict):
    frame_current, frame_subframe = 17, 0.5

    def frame_set(self, frame, subframe=0):
        self.frame_current, self.frame_subframe = frame, subframe


@pytest.fixture
def project(monkeypatch, plans):
    shot = Scene(leo_source=json.dumps(plans[0]))
    oak = material("oak")
    shot.objects = [Object("a", oak), Object("b", oak), {}]
    bpy = NS(data=NS(filepath="source.blend"), context=NS(scene=shot, mode="OBJECT"))
    monkeypatch.setattr(edit, "paint", lambda finish, *args: material(finish))
    monkeypatch.setattr(edit, "primitive", lambda p, m: shot.objects.append(Object(p["id"], m)))
    monkeypatch.setattr(edit.Path, "read_text", lambda *args, **kw: json.dumps(plans[2]))
    monkeypatch.setattr(edit.os.path, "lexists", lambda path: False)
    monkeypatch.setattr(edit, "save_copy", Mock())
    return bpy


def test_artist_merge_reopen(project, plans, monkeypatch):
    shot = project.context.scene
    original = shot["leo_source"]
    a, b, _ = shot.objects
    oak = a.data.materials[0]
    edit.execute(project, ["artist", "a", "brass", "artist.blend"])
    assert shot["leo_source"] == original
    assert a.material_slots[0].link == "OBJECT"
    assert b.material_slots[0].material is oak
    brass = a.material_slots[0].material
    result = edit.execute(project, ["merge", "plan.json", "merged.blend"])
    assert result == {
        "added": ["c"],
        "changed": {"b": "teal"},
        "finishes": {"a": "brass", "b": "teal", "c": "rubber"},
    }
    assert json.loads(shot["leo_source"]) == plans[2]
    assert a.material_slots[0].material is brass
    assert a.data.materials == b.data.materials == [oak]
    assert (shot.frame_current, shot.frame_subframe) == (17, 0.5)
    monkeypatch.setattr(
        edit.Path, "read_text", lambda *args, **kw: json.dumps(edit.reconcile(*plans))
    )
    assert edit.execute(project, ["check", "expected.json"])["finishes"] == result["finishes"]
    assert edit.save_copy.call_count == 2


@pytest.mark.parametrize("key,finish", [("unknown", "brass"), ("a", "gold"), ("a", "oak")])
def test_artist_requires_known_part_and_new_palette_finish(project, key, finish):
    with pytest.raises(edit.Conflict):
        edit.execute(project, ["artist", key, finish, "artist.blend"])
    edit.save_copy.assert_not_called()


@pytest.mark.parametrize(
    "error", ["duplicate", "unknown", "slots", "shader", "bounds", "collision"]
)
def test_stop_before_edit(project, error, monkeypatch):
    shot = project.context.scene
    a, b, _ = shot.objects
    if error == "duplicate":
        b["leo_part"] = "a"
    elif error == "unknown":
        b["leo_part"] = "d"
    elif error == "slots":
        b.material_slots.clear()
    elif error == "shader":
        mat = b.material_slots[0].material
        mat.name = "oak"
        mat.node_tree.nodes[0].inputs["Metallic"].default_value = 0.9
    elif error == "bounds":
        b.data.vertices[0].co = (4, 0, 0)
    else:
        monkeypatch.setattr(edit.os.path, "lexists", lambda path: True)
    with pytest.raises(edit.Conflict):
        edit.execute(project, ["artist", "a", "ivory", "artist.blend"])
    edit.save_copy.assert_not_called()
    assert a.material_slots[0].link == "DATA"


def test_cli_reports_and_no_conflict_output(project, plans, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "bpy", project)
    monkeypatch.setattr(sys, "argv", ["blender", "--", "artist", "a", "brass", "/private/a.blend"])
    edit.main()
    ok = capsys.readouterr().out
    assert ok.startswith("LEO_EDIT=") and ok.count("\n") == 1 and "/private" not in ok
    assert json.loads(ok.removeprefix("LEO_EDIT="))["status"] == "ok"
    plans[2]["parts"][-1]["finish"] = "ivory"
    monkeypatch.setattr(
        sys, "argv", ["blender", "--", "merge", "/private/p.json", "/private/m.blend"]
    )
    with pytest.raises(RuntimeError):
        edit.main()
    assert (
        capsys.readouterr().out == 'LEO_EDIT={"reason":"competing finishes","status":"conflict"}\n'
    )
    assert edit.save_copy.call_count == 1
    assert len(project.context.scene.objects) == 3


@pytest.mark.parametrize("failure", ["race", "cancelled", "empty"])
def test_failed_save_does_not_publish_or_overwrite(monkeypatch, failure):
    prefs = NS(save_version=2)
    save = Mock(return_value={"CANCELLED" if failure == "cancelled" else "FINISHED"})
    bpy = NS(context=NS(preferences=NS(filepaths=prefs)), ops=NS(wm=NS(save_as_mainfile=save)))
    files = Mock()
    files.stat.return_value.st_size = 0 if failure == "empty" else 100
    files.link.side_effect = FileExistsError()
    monkeypatch.setattr(edit, "os", files)
    monkeypatch.setattr(edit.tempfile, "mkstemp", Mock(return_value=(5, "temp.blend")))
    output = edit.Path("merged.blend")
    with pytest.raises(FileExistsError if failure == "race" else edit.Conflict):
        edit.save_copy(bpy, output)
    assert save.call_args.kwargs["copy"] and save.call_args.kwargs["filepath"] == "temp.blend"
    if failure == "race":
        files.link.assert_called_once_with("temp.blend", output)
    else:
        files.link.assert_not_called()
    files.unlink.assert_called_once_with("temp.blend")
    assert prefs.save_version == 2
