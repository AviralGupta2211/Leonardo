"""Reopen one saved project. Compute both box and mesh projections for all poses."""

import json
import sys
from pathlib import Path


def run(bpy, root, report, support):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import prism_support
    import studio_reopen
    from alloy_cycles import digest, write
    from lathe_schema import require

    studio_reopen.reopen(bpy, root, report)
    scene = bpy.context.scene
    project = root / "stage/interval.blend"
    binding = json.loads(report.read_bytes())["binding"]
    geometry = []
    cache = prism_support.MeshCache()
    for frame in range(1, 97):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        geometry.append(list(prism_support.support(scene, graph, [1920, 1080], cache)))
    require(binding["project"] == digest(project), "Changed project")
    write(
        support, {"geometry": geometry, "report": digest(report), "script": digest(Path(__file__))}
    )


if __name__ == "__main__":
    import bpy

    run(bpy, *(Path(arg) for arg in sys.argv[sys.argv.index("--") + 1 :]))
