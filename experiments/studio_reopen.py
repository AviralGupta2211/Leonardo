"""Read-only Blender worker for studio_audit. No render, device setup or save."""

import json
import sys
from pathlib import Path

if __package__:
    from . import forge_audit, gear_reopen, interval_stage
    from .alloy_cycles import BOUNCES, digest, write
    from .lathe_schema import require, unique
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import forge_audit
    import gear_reopen
    import interval_stage
    from alloy_cycles import BOUNCES, digest, write
    from lathe_schema import require, unique


def binding(root, movie):
    """Compute independently in Blender and in the offline scorer."""
    job = movie["job"]
    shot = job["shot"]
    require(shot in ("original", "edit"), "Wrong Studio request")
    design = root / "design"
    return {
        "audit_script": digest(Path(__file__)),
        "clock": digest(root / "clock.json"),
        "delivery": digest(root / "delivery.json"),
        "build_receipt": digest(design / f"{shot}-receipt.json"),
        "stage_receipt": digest(root / "stage/result.json"),
        "movie_receipt": digest(root / "movie/result.json"),
        "parent": digest(design / f"{shot}.blend"),
        "project": digest(root / "stage/interval.blend"),
        "scene_sha256": digest(design / f"{shot}.json"),
        "movie": movie["sink"]["movie_sha256"],
        "job": job,
        "settings": movie["settings"],
    }


def stage_settings(bpy, scene):
    """Saved settings are distinct from Window's in-memory sampling and transport."""
    r = scene.render
    require(
        "Studio tabletop" not in scene.objects
        and all(
            scene.objects[name].type == "MESH"
            for name in ("Slate stage", "Copper reveal", "Recessed foot")
        )
        and scene.world
        and not scene.world.use_nodes
        and not r.use_border
        and not r.film_transparent
        and r.pixel_aspect_x == r.pixel_aspect_y == 1
        and bpy.context.view_layer.use,
        "Expected the finite Interval stage",
    )
    return {
        "blender": bpy.app.version_string,
        "name": scene.name,
        "parent": scene.get("interval_source"),
        "plan": scene.get("leo_source_hash"),
        "preset": scene.get("forge_preset"),
        "sky": list(scene.world.color),
        "camera": scene.camera.name,
        "engine": r.engine,
        "size": [r.resolution_x, r.resolution_y, r.resolution_percentage],
        "fps": [r.fps, r.fps_base],
        "timeline": [scene.frame_start, scene.frame_end, scene.frame_step],
        "view": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "bounces": {name: getattr(scene.cycles, name) for name in BOUNCES},
        "meshes": sum(obj.type == "MESH" for obj in scene.objects),
    }


def matrix(obj):
    return [list(row) for row in obj.matrix_world]


def collect(bpy, plan, movie):
    scene = bpy.context.scene
    camera = scene.camera
    lights = [obj for obj in scene.objects if obj.type == "LIGHT"]
    require(len(lights) == 4 and camera.type == "CAMERA", "Unexpected rig")
    wheels = gear_reopen.tagged_wheels(scene, plan["wheels"])
    meshes = {}
    frames = []
    for f, row in zip(range(1, 97), movie["writes"], strict=True):
        scene.frame_set(f)
        require(row["frame"] == scene.frame_current_final == f, "Different frame")
        graph = bpy.context.evaluated_depsgraph_get()
        collections = set(gear_reopen.render_collections(bpy.context.view_layer.layer_collection))
        cam, key, _ = forge_audit.rig(scene, camera, lights, graph, collections)
        train = {}
        for spec in plan["wheels"]:
            name = spec["id"]
            wheel = gear_reopen.visible(wheels[name], graph, collections)
            require(
                wheel.name == wheel.get("leo_wheel") == name
                and wheel.get("teeth") == spec["teeth"]
                and wheel.rotation_mode == "XYZ",
                f"Wrong {name} identity",
            )
            mesh = forge_audit.snapshot(wheel.data)
            if f == 1:
                forge_audit.tooth_section(spec, mesh, {})
                meshes[name] = mesh
            require(mesh == meshes[name], f"Changing {name} geometry")
            train[name] = {"angle": wheel.rotation_euler.z, "world": matrix(wheel)}
        frames.append(
            {
                "frame": f,
                "rgb_sha256": row["rgb_sha256"],
                "camera": matrix(cam),
                "shift": [cam.data.shift_x, cam.data.shift_y],
                "key": matrix(key),
                "energy": key.data.energy,
                "wheels": train,
                "bound": list(interval_stage.support(scene, graph, movie["job"]["size"])),
            }
        )
    return frames


def reopen(bpy, root, output):
    flags = sys.argv[: sys.argv.index("--")]
    project = root / "stage/interval.blend"
    require(
        bpy.app.version[:2] == (4, 5)
        and bpy.app.background
        and "--factory-startup" in flags
        and "--disable-autoexec" in flags
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute
        and not bpy.app.autoexec_fail
        and bpy.data.is_saved
        and Path(bpy.data.filepath).resolve(strict=True) == project.resolve(strict=True),
        "Expected a safe reopen of the delivered stage",
    )
    movie = json.loads((root / "movie/result.json").read_bytes(), object_pairs_hook=unique)
    source = binding(root, movie)
    job = movie["job"]
    require(
        all(source[k] == job[k] for k in ("parent", "project", "scene_sha256"))
        and job["build_sha256"] == source["stage_receipt"],
        "Different renderer inputs",
    )
    plan = forge_audit.read_plan((root / "design" / (job["shot"] + ".json")).read_bytes())
    scene = bpy.context.scene
    require(
        json.loads(scene["leo_source"], object_pairs_hook=unique) == plan, "Wrong embedded plan"
    )
    settings = stage_settings(bpy, scene)
    frames = collect(bpy, plan, movie)
    require(binding(root, movie) == source, "Inputs changed during stage audit")
    write(output, {"binding": source, "stage": settings, "frames": frames})


if __name__ == "__main__":
    import bpy

    base, destination = sys.argv[sys.argv.index("--") + 1 :]
    reopen(bpy, Path(base), Path(destination))
