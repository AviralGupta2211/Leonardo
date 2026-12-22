"""Render the complete Direct hero with one synchronous Cycles animation call."""

import json
import sys
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

if __package__:
    from . import direct3_cycles as direct
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import direct3_cycles as direct

require = direct.require


def animate(bpy, scratch, plan, frames):
    scene = bpy.context.scene
    render = scene.render
    require(not scratch.is_symlink() and not any(scratch.iterdir()), "Expected empty scratch")
    render.filepath = str(scratch / "frame_####")
    render.use_file_extension = True
    render.use_overwrite = False
    render.use_placeholder = False
    writes = []
    failure = None
    evaluated = None

    # Render evaluation can leave the original object's transform behind the
    # dependency graph. Copy values while the render graph is still alive.
    def changed(current, graph=None):
        nonlocal evaluated, failure
        try:
            if not failure and graph is not None and graph.mode == "RENDER":
                # scene_eval.objects can expose original, unevaluated object data.
                # Depsgraph.objects supplies the actual evaluated transforms and light.
                witness = SimpleNamespace(
                    camera=graph.objects[current.camera.name], objects=graph.objects
                )
                evaluated = (current.frame_current, direct.interval_stage.state(witness))
        except Exception as exc:  # noqa: BLE001 - propagate Blender callback failures
            failure = exc

    def written(current, *_):
        nonlocal tick, failure, evaluated
        try:
            if failure:
                raise failure
            frame = current.frame_current
            require(
                current == scene and len(writes) < len(frames) and frame == frames[len(writes)],
                "Unexpected animation write",
            )
            path = scratch / f"frame_{frame:04d}.tga"
            require(path.is_file() and not path.is_symlink(), "Missing animation output")
            if evaluated is None:
                pose = direct.interval_stage.state(current)
                source = "render_write"
            else:
                number, pose = evaluated
                require(number == frame, "Stale render graph")
                source = "render_graph"
                evaluated = None
            now = perf_counter()
            writes.append(
                {
                    "frame": frame,
                    "rect": plan["rects"][frame - 1],
                    "pose": pose,
                    "pose_source": source,
                    "seconds": now - tick,
                }
            )
            tick = now
            print("\n" + direct.READY.decode("ascii") + str(frame), flush=True)
        except Exception as exc:  # noqa: BLE001 - propagate Blender callback failures
            # Blender can swallow handler exceptions. Fail the producer's
            # strict event parser immediately and reject any eventual FINISHED.
            failure = exc
            print("\n" + direct.READY.decode("ascii") + "ERROR " + repr(exc), flush=True)

    handlers = bpy.app.handlers
    handlers.frame_change_post.append(changed)
    handlers.render_write.append(written)
    try:
        start = tick = perf_counter()
        status = bpy.ops.render.render(animation=True)
        elapsed = perf_counter() - start
    finally:
        handlers.render_write.remove(written)
        handlers.frame_change_post.remove(changed)
    if failure:
        raise failure
    require("FINISHED" in status and len(writes) == len(frames), "Incomplete animation")
    return {"writes": writes, "animation_s": elapsed, "invocations": 1}


def render(bpy, request):
    job = dict(request)
    dest, scratch = Path(job.pop("dest")), Path(job.pop("scratch"))
    settings = direct.configure(bpy, job)
    start = perf_counter()
    plan = direct.window_plan.schedule(job, None)
    path = dest / "plan.json"
    direct.alloy_cycles.write(path, plan)
    report = {
        "job": job,
        "settings": settings,
        "plan_sha256": direct.alloy_cycles.digest(path),
        "plan_s": perf_counter() - start,
    }
    report.update(animate(bpy, scratch, plan, job["frames"]))
    direct.alloy_cycles.write(dest / "worker.json", report)


if __name__ == "__main__":
    import bpy

    (job_file,) = sys.argv[sys.argv.index("--") + 1 :]
    render(bpy, json.loads(Path(job_file).read_bytes(), object_pairs_hook=direct.unique))
