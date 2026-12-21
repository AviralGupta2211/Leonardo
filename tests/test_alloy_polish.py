"""Offline checks for the Cycles strip baker, with no Blender process."""

import hashlib
import json
import struct
import sys
from array import array
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from experiments import alloy_polish as polish
from experiments import gear_finish
from tests.test_alloy_extract import new_material


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", NS(data=NS(materials=NS(new=new_material))))

    def build(name="test", base=0.285):
        mat = gear_finish._metal(name, (0.1, 0.3, 0.5), base)
        nodes = mat.node_tree.nodes
        noise = next(n for n in nodes if n.bl_idname == "ShaderNodeTexNoise")
        noise.noise_type, noise.normalize = "FBM", True
        noise.inputs["Roughness"].default_value = 0.5
        noise.inputs["Lacunarity"].default_value = 2
        nodes[-1].use_clamp = False
        mat.copy = build
        return mat

    return build


class Object(dict):
    def __init__(self, mat, parent=None):
        super().__init__({} if parent else {"leo_wheel": "driver"})
        self.parent = parent
        self.material_slots = [NS(material=mat)]


def test_verify_entire_chain_and_shared_signal(production):
    first = production()
    wheel = Object(first)
    gold = production("gilt", 0.19)
    scene = NS(objects=[wheel, Object(gold, wheel)])
    selected, shader = polish.production(scene)
    assert selected is first
    assert shader["scene_object_index"] == shader["material_slot_index"] == 0
    assert shader["materials_checked"] == 2
    _, noise = polish.grain(gold)
    noise.inputs["Roughness"].default_value = 0.9
    with pytest.raises(ValueError, match="differ"):
        polish.production(scene)
    noise.inputs["Scale"].default_value = 419
    with pytest.raises(ValueError, match="procedural"):
        polish.production(scene)
    noise.inputs["Scale"].default_value = 420
    gold.node_tree.nodes[-1].inputs[0].links[0].from_socket = noise.outputs["Color"]
    with pytest.raises(ValueError, match="TexNoise"):
        polish.production(scene)


def test_emission_uses_existing_noise_and_exact_centers(production):
    mat = production()
    output, noise = polish.grain(mat)
    radius = noise.inputs["W"].links[0].from_socket
    polish.emitter(mat)

    # The socket doubles append links even when Blender replaces a single input.
    def source(socket):
        return socket.links[-1].from_socket

    emission = source(output.inputs["Surface"]).node
    channels = source(emission.inputs["Color"]).node
    assert source(channels.inputs[0]) is noise.outputs["Fac"]
    center = source(noise.inputs["W"])
    assert source(channels.inputs[1]) is center
    snap = source(center.node.inputs[0]).node
    assert source(snap.inputs[0]) is radius
    assert snap.operation == "SNAP" and center.node.operation == "ADD"
    assert snap.inputs[1].default_value == 1.25 / 16384
    assert center.node.inputs[1].default_value == 0.625 / 16384
    assert noise.inputs["Scale"].default_value == 420


def pixels(width, reverse=False):
    row = array("f")
    for i in range(width):
        index = width - 1 - i if reverse else i
        row.extend((index / width, (index + 0.5) * polish.STEP, 1, 1))
    return row * polish.HEIGHT


def test_strip_validation_and_boundary_rounding(monkeypatch):
    monkeypatch.setattr(polish, "WIDTH", 4)
    rgba = pixels(4)
    rgba[0:2] = array("f", [0.75, 0.75 * polish.STEP])
    assert polish.decode(rgba, False) == ([0, 0.25, 0.5, 0.75], 1)
    with pytest.raises(ValueError, match="mapping"):
        polish.decode(rgba, True)
    for channel, bad in enumerate((float("nan"), 0.5, 0.75, 0)):
        invalid = pixels(4)
        invalid[channel] = bad
        with pytest.raises(ValueError):
            polish.decode(invalid, False)


@pytest.fixture
def worker(tmp_path, production):
    project = tmp_path / "private-name.blend"
    project.write_bytes(b"project")
    scene = {"leo_source_hash": "a" * 64}
    scene = NS(get=scene.get, objects=[Object(production("private-name"))])
    data = Mock(filepath=str(project), is_saved=True)
    strip = data.scenes.new.return_value
    strip.name = "Polish"
    strip.render.image_settings = NS()
    strip.cycles = NS()
    data.objects.new.side_effect = lambda name, resource: NS(data=resource)
    bpy = NS(
        data=data,
        context=NS(scene=scene, preferences=NS(filepaths=NS(use_scripts_auto_execute=False))),
        app=NS(version=(4, 5, 0), background=True, autoexec_fail=False, version_string="4.5.0"),
        ops=Mock(),
    )

    def render(scene, write_still):
        assert scene == strip.name and write_still
        assert strip.render.threads_mode == "FIXED" and strip.render.threads == 3
        assert strip.cycles.device == "CPU" and strip.cycles.pixel_filter_type == "BOX"
        assert strip.cycles.samples > 1 and not strip.cycles.use_denoising
        assert strip.camera.data.ortho_scale == 1.25 and strip.camera.location[0] == 0.625
        assert strip.cycles.seed == int(strip.camera.location[1] > 0)
        return {"FINISHED"}

    def load(path, check_existing):
        assert not check_existing and path == strip.render.filepath
        assert Path(path).suffix == ".exr"
        image = NS(is_float=True, channels=4, size=(16384, polish.HEIGHT), colorspace_settings=NS())

        def read(buffer):
            assert image.colorspace_settings.name == "Non-Color"
            buffer[:] = pixels(16384, reverse=strip.camera.location[1] > 0)

        image.pixels = NS(foreach_get=read)
        return image

    bpy.ops.render.render.side_effect = render
    data.images.load.side_effect = load
    return bpy


def test_fresh_binary_and_path_free_receipt(worker, tmp_path):
    dest = tmp_path / "output"
    polish.run(worker, dest)
    assert {p.name for p in dest.iterdir()} == {"table.bin", "receipt.json"}
    raw = (dest / "table.bin").read_bytes()
    assert struct.unpack("<16384f", raw) == tuple(i / 16384 for i in range(16384))
    payload = (dest / "receipt.json").read_text()
    assert "private-name" not in payload and str(tmp_path) not in payload
    receipt = json.loads(payload)
    assert receipt["table_sha256"] == hashlib.sha256(raw).hexdigest()
    assert receipt["source_sha256"] == hashlib.sha256(b"project").hexdigest()
    assert receipt["checks"]["reverse_max_abs"] == 0
    assert worker.data.images.remove.call_count == 2
    worker.data.scenes.remove.assert_called_once()
    assert not Path(worker.data.scenes.new.return_value.render.filepath).exists()
    with pytest.raises(FileExistsError):
        polish.run(worker, dest)
    assert worker.ops.render.render.call_count == 2


def test_reject_reversed_disagreement_before_publication(worker, monkeypatch, tmp_path):
    forward = [0.5] * 16384
    reverse = forward.copy()
    reverse[512] = 0.51
    monkeypatch.setattr(polish, "render_strip", Mock(side_effect=[(forward, 0), (reverse, 0)]))
    dest = tmp_path / "output"
    with pytest.raises(ValueError, match="reverse-axis"):
        polish.run(worker, dest)
    assert not dest.exists()
