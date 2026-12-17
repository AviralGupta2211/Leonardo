"""Host regressions for shading-only edits on evaluated tabletop meshes."""

from types import SimpleNamespace as NS

import pytest

from experiments import radiance_observe as observer
from tests.test_radiance_observe import EV, Elements, shot


def shaded_report(values=None, change=None):
    rig = shot(values, change)
    mesh = rig.mug.data
    # Two coplanar triangles share edge (1, 2). Corners 2 and 3 both use vertex 2.
    edges = [(0, 1), (1, 2), (2, 0), (1, 3), (3, 2)]
    mesh.edges = Elements(NS(vertices=pair, use_edge_sharp=False) for pair in edges)
    mesh.loops = Elements(NS(vertex_index=[i]) for i in (0, 1, 2, 2, 1, 3))
    mesh.polygons.append(NS(loop_start=[3], material_index=[0], use_smooth=True))
    mesh.attributes = {
        "sharp_edge": NS(data=[NS(value=False) for _ in mesh.edges]),
        "sharp_face": NS(data=[NS(value=False) for _ in mesh.polygons]),
    }
    mesh.has_custom_normals = True
    mesh.corner_normals = Elements(NS(vector=[0, 1, 0]) for _ in mesh.loops)
    mesh.corner_normals[3].vector = [0.6, 0.8, 0]
    return observer.observe(rig)


def test_exposure_only_preserves_shading():
    assert observer.verify(shaded_report(), shaded_report(EV), EV)


def swap_split_normals(mesh):
    first, second = mesh.corner_normals[2:4]
    first.vector, second.vector = second.vector, first.vector


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda m: setattr(m.edges[1], "use_edge_sharp", True), id="edge-flag"),
        pytest.param(
            lambda m: setattr(m.attributes["sharp_edge"].data[1], "value", True), id="sharp-edge"
        ),
        pytest.param(
            lambda m: setattr(m.attributes["sharp_face"].data[0], "value", True), id="sharp-face"
        ),
        pytest.param(lambda m: setattr(m, "has_custom_normals", False), id="custom-layer"),
        pytest.param(
            lambda m: setattr(m.corner_normals[2], "vector", [0, 0.8, 0.6]), id="split-normal"
        ),
        pytest.param(swap_split_normals, id="split-normal-order"),
    ],
)
def test_shading_only_change_at_frame_two(change):
    edited = shaded_report(EV, lambda rig: change(rig.mug.data))
    with pytest.raises(ValueError, match="Changed geometry at frame 2"):
        observer.verify(shaded_report(), edited, EV)
