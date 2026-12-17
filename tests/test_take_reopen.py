"""Pure unit tests plus opt-in offline Blender 4.5 reopen tests."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from experiments import take_reopen as verifier

ROOT = Path(__file__).resolve().parents[1]


def job():
    return {
        "facts": {"hero": ["Hero"], "animated": ["Camera"], "external": []},
        "asset": "procedural",
        "samples": 3,
    }


class PureTests(unittest.TestCase):
    def test_contract(self):
        self.assertFalse(verifier.validate(job()))
        for value in (True, 0, -2, 1.5, None):
            self.assertTrue(verifier.validate(dict(job(), samples=value)))
        for key, value in (
            ("hero", []),
            ("animated", "Camera"),
            ("external", [3]),
            ("hero", [""]),
            ("hero", [True]),
        ):
            j = job()
            j["facts"][key] = value
            self.assertTrue(verifier.validate(j))

    def test_external(self):
        j = dict(job(), asset="hybrid")
        self.assertTrue(verifier.validate(j))
        for value in ("//sky.hdr", "folder\\sky.hdr", ".."):
            j["facts"]["external"] = [value]
            self.assertTrue(verifier.validate(j))
        j["facts"]["external"] = ["sky.hdr"]
        self.assertFalse(verifier.validate(j))
        self.assertTrue(verifier.validate(dict(j, asset="procedural")))

    def test_settings(self):
        actual = {
            "start": 1,
            "end": 96,
            "step": 1,
            "fps": 24,
            "remap": False,
            "width": 640,
            "height": 360,
            "percent": 100,
            "border": False,
            "engine": "CYCLES",
            "samples": 3,
            "format": "PNG",
            "color": "RGB",
        }
        self.assertFalse(verifier.mismatches(actual, 3))
        for key in actual:
            self.assertEqual(verifier.mismatches(dict(actual, **{key: None}), 3), [key])


BUILD = """
import bpy, json, sys
from pathlib import Path
root=Path(sys.argv[-1])
s=bpy.context.scene
s.frame_end=96
s.render.engine='CYCLES'
s.render.resolution_x=640
s.render.resolution_y=360
s.render.resolution_percentage=100
s.render.image_settings.color_mode='RGB'
s.cycles.samples=3
ob=s.objects['Cube']
ob.name='Hero'
cam=s.camera
def save(name):
    s.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(root/(name+'.blend')))
def key(block,path,v,f):
    setattr(block,path,v)
    block.keyframe_insert(data_path=path,frame=f)
save('static')
empty=bpy.data.objects.new('Unrelated',None)
s.collection.objects.link(empty)
key(empty,'location',(0,0,0),1)
key(empty,'location',(1,1,1),96)
save('unrelated')
bpy.data.objects.remove(empty, do_unlink=True)
key(cam.data,'shift_x',0.,1)
key(cam.data,'shift_x',.08,96)
save('lens')
s.render.fps=23
s.cycles.samples=4
save('badsettings')
s.render.fps=24
s.cycles.samples=3
s.camera=None
save('nocamera')
s.camera=cam
for f,v in ((1,False),(47,True),(48,False)):
    key(ob,'hide_render',v,f)
save('hidden')
ob.animation_data_clear()
ob.hide_render=False
cam.data.animation_data_clear()
mat=bpy.data.materials.new('Glass')
mat.use_nodes=True
ob.data.materials.clear()
ob.data.materials.append(mat)
nt=mat.node_tree
sock=nt.nodes.get('Principled BSDF').inputs['Roughness']
key(sock,'default_value',.1,1)
key(sock,'default_value',.9,96)
save('shader')
ob.shape_key_add(name='Basis')
k=ob.shape_key_add(name='Stretch')
k.data[0].co.z+=.3
key(k,'value',0.,1)
key(k,'value',1.,96)
rig=bpy.data.objects.new('Rig',None)
s.collection.objects.link(rig)
ob.parent=rig
key(rig,'location',(0,0,0),1)
key(rig,'location',(.5,0,0),96)
lamp=s.objects['Light'].data
key(lamp,'energy',200.,1)
key(lamp,'energy',800.,96)
save('multi')
ob.location.z=-100.
save('outside')
ob.location.z=0.
src=bpy.data.images.new('Small', width=4, height=4)
src.filepath_raw=str(root/'test.png')
src.file_format='PNG'
src.save()
bpy.data.images.remove(src)
im=bpy.data.images.load(str(root/'test.png'))
tex=nt.nodes.new("ShaderNodeTexEnvironment")
tex.image=im
nt.links.new(tex.outputs[0],nt.nodes.get('Principled BSDF').inputs['Base Color'])
save('unpacked')
im.pack()
im.name='Renamed'
im.filepath_raw='//packed/test.png'
save('packed')
"""


@unittest.skipUnless(
    os.getenv("TAKE_BLENDER") and shutil.which(os.environ["TAKE_BLENDER"]),
    "set TAKE_BLENDER to a local Blender 4.5 executable for offline reopen tests",
)
class NativeTests(unittest.TestCase):
    def test_reopen(self):
        cli = [
            os.environ["TAKE_BLENDER"],
            "-b",
            "-t",
            "2",
            "--factory-startup",
            "--disable-autoexec",
            "--offline-mode",
            "--python-exit-code",
            "9",
        ]

        def launch(*args):
            result = subprocess.run(
                [*cli, *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=60,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout[-1200:])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            launch("--python-expr", BUILD, "--", tmp)
            check = root / "check.json"
            report = root / "report.json"

            def run(name, ok, animated, hybrid=False):
                j = dict(job(), output=str(report))
                j["facts"]["animated"] = animated
                if hybrid:
                    j["asset"] = "hybrid"
                    j["facts"]["external"] = ["test.png"]
                check.write_text(json.dumps(j))
                blend = root / (name + ".blend")
                digest = hashlib.sha256(blend.read_bytes()).hexdigest()
                report.write_text("{}")
                launch(str(blend), "--python", verifier.__file__, "--", str(check))
                r = json.loads(report.read_text())
                print(name, r["failures"], r.get("animation"), flush=True)
                self.assertEqual(r["blend_sha256"], digest)
                self.assertEqual(hashlib.sha256(blend.read_bytes()).hexdigest(), digest)
                self.assertEqual(len(r["frames"]), 96, r["failures"])
                self.assertIs(r["passed"], ok, r["failures"])
                self.assertNotIn(tmp, report.read_text())
                return r

            self.assertGreater(run("lens", True, ["Camera"])["camera_states"], 1)
            self.assertIn("no animation animated[0]", run("lens", False, ["Hero"])["failures"])
            bad = run("badsettings", False, ["Camera"])
            self.assertTrue({"fps", "samples"} <= set(bad["failures"]))
            self.assertIn("invalid camera", run("nocamera", False, ["Camera"])["failures"])
            self.assertEqual(run("shader", True, ["Hero"])["varying_ids"], 1)
            multi = run("multi", True, ["Hero", "Light"])
            self.assertTrue(
                {"shape", "transform", "material"} <= set(multi["animation"][0]["sources"])
            )
            self.assertIn("no evaluated change", run("static", False, [])["failures"])
            self.assertIn("no evaluated change", run("unrelated", False, ["Unrelated"])["failures"])
            self.assertEqual(run("hidden", False, ["Camera"])["hero_frames"], [95])
            self.assertEqual(run("outside", False, ["Hero"])["hero_frames"], [0])
            self.assertIn("unpacked image", run("unpacked", False, ["Hero"], True)["failures"])
            run("packed", True, ["Hero"], True)

    @unittest.skipUnless(
        os.getenv("TAKE_BUILDERS") and os.getenv("TAKE_RESOURCES"),
        "set TAKE_BUILDERS=1 and TAKE_RESOURCES to test the three Blender builders",
    )
    def test_categories(self):
        cli = [
            os.environ["TAKE_BLENDER"],
            "-b",
            "-t",
            "2",
            "--factory-startup",
            "--disable-autoexec",
            "--offline-mode",
            "--python-exit-code",
            "9",
        ]
        for category, prompt, mode in (
            (
                "product",
                "A pair of ivory wireless earbuds in a charging case opening on a walnut table in a sage green studio. Camera pushes in.",
                "hybrid",
            ),
            ("interaction", "A metal ball drops onto a red foam pad.", "procedural"),
            ("nature", "A macro shot of dew on a swaying green leaf in sunlight.", "hybrid"),
        ):
            with self.subTest(category=category), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                script = """
import bpy, pathlib, runpy, json, sys
sys.dont_write_bytecode = True
folder, resources, category, text, asset, repo = sys.argv[-6:]
experiments = pathlib.Path(repo) / "experiments"
root = pathlib.Path(folder)
module = runpy.run_path(str(experiments / ("take_" + category + ".py")))
bridge = runpy.run_path(str(experiments / "take_build.py"))
dest = root/"project"
bridge["build"](dict(dest=str(dest), family=category, spec=module["plan"](text),
                     asset=asset, resources=resources, samples=3,
                     sensor="left" if category=="product" else None))
facts=json.loads((dest/"facts.json").read_text())
(root/"check.json").write_text(json.dumps(dict(output=str(root/"report.json"), facts=facts, asset=asset,samples=3)))
"""
                for args in (
                    [
                        "--python-expr",
                        script,
                        "--",
                        tmp,
                        os.environ["TAKE_RESOURCES"],
                        category,
                        prompt,
                        mode,
                        str(ROOT),
                    ],
                    [
                        str(root / "project" / "shot.blend"),
                        "--python",
                        verifier.__file__,
                        "--",
                        str(root / "check.json"),
                    ],
                ):
                    result = subprocess.run(
                        cli + args,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        timeout=75,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout[-1200:])
                r = json.loads((root / "report.json").read_text())
                print(
                    category, r["failures"][:5], r.get("images"), r.get("varying_ids"), flush=True
                )
                self.assertTrue(r["passed"], r["failures"][:5])


if __name__ == "__main__":
    unittest.main()
