"""Small synthetic inputs only, with no Blender dependency."""

from types import SimpleNamespace

import pytest

from experiments.recover_extract import emission_surface, extract, permute_mesh, rigid_pose


def test_permutation_preserves_local_coordinates_and_winding():
    vertices = [(0, 0, 0), (2, 0, 0), (2, 1, 0), (0, 1, 0), (1, 1, 3)]
    faces = [(3, 2, 1, 0), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    result = permute_mesh(vertices, iter(faces))
    assert result == permute_mesh(vertices, faces)
    new = list(map(tuple, result["vertices"]))
    assert new != vertices
    assert sorted(new) == sorted(vertices)
    restored = [tuple(vertices.index(new[i]) for i in face) for face in result["faces"]]
    assert restored != faces
    assert sorted(restored) == sorted(faces)


def test_small_mesh_keeps_distinct_coincident_vertices():
    vertices = [[0, 0, 0], [0, 0, 1], [0, 0, 0], [1, 0, 0], [0, 1, 0]]
    result = permute_mesh(vertices, [(0, 1, 3), (2, 3, 4)])
    assert sorted(result["vertices"]) == sorted(vertices)
    a, b = result["faces"]
    assert [result["vertices"][i] for i in a] == [vertices[i] for i in (2, 3, 4)]
    assert a[0] != b[0]
    assert a[1] == b[2]


def material(kind):
    shader = SimpleNamespace(type=kind, mute=False)
    link = SimpleNamespace(from_node=shader, is_muted=False)
    surface = SimpleNamespace(links=[link])
    output = SimpleNamespace(
        type="OUTPUT_MATERIAL", is_active_output=True, inputs={"Surface": surface}
    )
    return SimpleNamespace(use_nodes=True, node_tree=SimpleNamespace(nodes=[shader, output]))


def test_only_connected_emission_counts():
    mat = material("EMISSION")
    assert emission_surface(mat)
    mat.node_tree.nodes[-1].inputs["Surface"].links.clear()
    assert not emission_surface(mat)
    assert not emission_surface(material("BSDF_PRINCIPLED"))
    assert not emission_surface(None)


class Quaternion(list):
    def normalized(self):
        return self

    def to_matrix(self):
        return [(1, 0, 0), (0, -1, 0), (0, 0, -1)]

    def negate(self):
        self[:] = [-v for v in self]


class World(list):
    def __init__(self, frame):
        self.translation = (frame, -2, 3)
        self.q = Quaternion([0, 1 if frame % 2 else -1, 0, 0])
        super().__init__(self.q.to_matrix())

    def to_quaternion(self):
        return self.q


@pytest.mark.parametrize("row", [(2, 0, 0), (-1, 0, 0), (1, 0.1, 0), (float("nan"), 0, 0)])
def test_quaternion_conversion_cannot_hide_nonrigid_motion(row):
    world = World(1)
    world[0] = row
    with pytest.raises(ValueError, match="nonrigid"):
        rigid_pose(world, None)


class Mesh:
    def __init__(self):
        self.shape_keys = self.animation_data = None
        self.vertices = [SimpleNamespace(co=v) for v in [(0, 0, 0), (0, 1, 0), (1, 0, 0)]]
        self.polygons = [SimpleNamespace(vertices=(0, 1, 2))]


def part(name, mesh, shader="BSDF_PRINCIPLED"):
    return SimpleNamespace(
        type="MESH",
        name=name,
        data=mesh,
        is_instancer=False,
        modifiers=[],
        material_slots=[SimpleNamespace(material=material(shader))],
        evaluated_get=lambda frame: SimpleNamespace(is_evaluated=True, matrix_world=World(frame)),
    )


def context(*objects):
    scene = SimpleNamespace(objects=objects)
    scene.frame_set = lambda frame: setattr(scene, "frame_current_final", frame)
    return SimpleNamespace(scene=scene, evaluated_depsgraph_get=lambda: scene.frame_current_final)


def test_extract_uses_datablock_identity_and_evaluated_world_samples():
    shared = Mesh()
    ctx = context(
        SimpleNamespace(type="CAMERA", is_instancer=False),
        part("body", Mesh(), "EMISSION"),
        part("Emitter", shared),
        part("second", shared),
        part("third", Mesh()),
    )
    geometry = permute_mesh([v.co for v in shared.vertices], [(0, 1, 2)])
    assert geometry["vertices"][0] != [0, 0, 0]
    poses = [[frame, -2, 3, 0, 1, 0, 0] for frame in range(1, 97)]
    assert extract(ctx, "abc") == {
        "blend_sha256": "abc",
        "meshes": [geometry, geometry],
        "objects": [
            {"id": "Emitter", "mesh": 0, "poses": poses},
            {"id": "second", "mesh": 0, "poses": poses},
            {"id": "third", "mesh": 1, "poses": poses},
        ],
        "skipped_emitters": ["body"],
    }


def test_reject_scale_appearing_only_at_last_sample():
    obj = part("body", Mesh())

    def evaluate(frame):
        world = World(frame)
        if frame == 96:
            world[2] = (0, 0, -1.1)
        return SimpleNamespace(is_evaluated=True, matrix_world=world)

    obj.evaluated_get = evaluate
    with pytest.raises(ValueError, match="nonrigid"):
        extract(context(obj), "abc")


@pytest.mark.parametrize("change", ["modifiers", "shape_keys", "animation_data"])
def test_refuse_deformation_even_on_shared_geometry(change):
    mesh = Mesh()
    a, b = part("a", mesh), part("b", mesh)
    if change == "modifiers":
        b.modifiers.append(object())
    elif change == "shape_keys":
        mesh.shape_keys = SimpleNamespace(animation_data=SimpleNamespace(drivers=[object()]))
    else:
        mesh.animation_data = SimpleNamespace(action=object())
    with pytest.raises(ValueError, match="unsupported"):
        extract(context(a, b), "abc")
