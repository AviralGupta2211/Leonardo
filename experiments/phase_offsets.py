"""Create extra diagnostic copies after scoring the held-out assignments."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

OFFSETS = (0.0, 0.10, 0.16, 0.20, 1.0, -2.0, 3.0, 7.0)


def run():
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from phase_challenge import displace

    number, path = sys.argv[sys.argv.index("--") + 1 :]
    dest = Path(path)
    index = int(number)
    if not 0 <= index < len(OFFSETS) or os.path.lexists(dest) or dest.suffix != ".blend":
        raise ValueError("invalid copy")
    displace(bpy.context.scene, bpy.data.actions, "output", OFFSETS[index])
    with TemporaryDirectory(dir=dest.parent) as work:
        temp = Path(work) / "stage.blend"
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
            filepath=str(temp), copy=True, relative_remap=False
        ):
            raise RuntimeError("save failed")
        os.link(temp, dest)


if __name__ == "__main__":
    run()
