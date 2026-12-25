import math

import bpy


def ear(kit, name, length, width, skin, inner, at, turn, parent):
    """A cupped leaf: open on local -Y, point up."""
    verts, faces, rows, cols = [], [], 14, 16
    for i in range(rows + 1):
        h = i / rows
        r = width / 2 * max(0.03, math.sin(math.pi * (0.22 + 0.78 * h)) ** 0.8)
        for j in range(cols + 1):
            a = math.radians(-20 + 220 * j / cols)
            verts.append((r * math.cos(a), 0.75 * r * math.sin(a) - 0.12 * length * h * h, length * h))
    w = cols + 1
    faces = [(i * w + j, i * w + j + 1, (i + 1) * w + j + 1, (i + 1) * w + j) for i in range(rows) for j in range(cols)]
    obj = kit.mesh(name, verts, faces, skin, at=at, turn=turn, parent=parent, smooth=True)
    obj.data.materials.append(inner)
    shell = obj.modifiers.new("Thickness", "SOLIDIFY")
    shell.thickness, shell.offset, shell.material_offset = width * 0.07, 0, 1
    return obj


def build(kit):
    coat = kit.material("White coat", "white", rough=0.75)
    coat.node_tree.nodes["Principled BSDF"].inputs["Subsurface Weight"].default_value = 0.15
    pink = kit.material("Pink skin", "#e5a8a2", rough=0.55)
    iris = kit.material("Blue iris", "#4f93b8", rough=0.08, coat=1)
    pupil = kit.material("Pupil", "#08090a", rough=0.05, coat=1)
    hair = kit.material("Whisker", "white", rough=0.4)
    set_ = kit.material("Teal set", "#4f7a7c", rough=0.95)
    kit.sweep(set_, back=4.5, name="Floor")
    cat = kit.group("Cat", turn=(0, 0, 14))
    strokes = [
        ([(0, 0.5, 0.5), (0, 0.2, 0.92), (0, -0.08, 1.28), (0, -0.2, 1.58)], [0.54, 0.45, 0.36, 0.28]),
        ([(-0.1, -0.24, 1.88), (0.1, -0.24, 1.88)], [0.33, 0.33]),
        ([(-0.1, -0.36, 1.84), (0.1, -0.36, 1.84)], [0.31, 0.31]),
        ([(0, -0.5, 1.88), (0, -0.71, 1.79)], [0.14, 0.08]),
    ]
    for s in (-1, 1):
        strokes += [
            ([(s * 0.24, -0.42, 1.73), (s * 0.065, -0.67, 1.725)], [0.18, 0.1]),
            ([(s * 0.16, -0.12, 1.1), (s * 0.17, -0.27, 0.55), (s * 0.17, -0.3, 0.12), (s * 0.17, -0.41, 0.095)], [0.19, 0.115, 0.095, 0.105]),
            ([(s * 0.34, 0.35, 0.48), (s * 0.42, -0.02, 0.28)], [0.34, 0.2]),
            ([(s * 0.42, 0.05, 0.1), (s * 0.4, -0.3, 0.095)], [0.095, 0.1]),
        ]
    strokes.append(([(0, -0.5, 1.68), (0, -0.67, 1.66)], [0.09, 0.07]))
    body = kit.organic("Cat body", strokes, coat, parent=cat, detail=0.02, smooth=10)

    eyes = [(s * 0.165, -0.592, 1.91) for s in (-1, 1)]
    bare = [(e, 0.115) for e in eyes] + [((0, -0.78, 1.79), 0.06)]
    tail_base = (0.12, 0.88, 0.13)
    tail = kit.organic(
        "Cat tail",
        [([(0, 0, 0), (0.42, -0.02, -0.02), (0.82, -0.3, -0.03), (0.93, -0.75, -0.03), (0.78, -1.2, -0.03), (0.5, -1.42, 0.0)], [0.12, 0.105, 0.1, 0.095, 0.085, 0.06])],
        coat, at=tail_base, parent=cat, detail=0.02,
    )  # fmt: skip

    def furry(obj, length, count, keep):
        # Hair grows from the finished skin, so freeze the remeshed surface first.
        graph = bpy.context.evaluated_depsgraph_get()
        skin = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
        obj.modifiers.clear()
        obj.data = skin
        for p in skin.polygons:
            p.use_smooth = True
        group = obj.vertex_groups.new(name="Fur density")
        for v in obj.data.vertices:
            group.add([v.index], keep(v.co), "REPLACE")
        mod = kit.fur(obj, length, count=count, thickness=0.028, clump=0.35)
        system = mod.particle_system
        system.vertex_group_density = "Fur density"
        system.vertex_group_length = "Fur density"
        s = system.settings
        s.use_advanced_hair = True
        s.child_type, s.child_radius = "SIMPLE", 0.05
        s.normal_factor = 0.8 * length / 4
        s.factor_random = 0.25 * length / 4
        s.object_align_factor = (0, 0.3 * length / 4, -0.55 * length / 4)

    def on_body(p):
        if any((p - type(p)(c)).length < r for c, r in bare):
            return 0.0
        face = p.z > 1.6 and p.y < -0.3
        return 0.0 if p.z < 0.05 else 0.35 if face or p.z < 0.25 else 1.0

    furry(body, 0.15, 30000, on_body)
    furry(tail, 0.17, 7000, lambda p: 0.9)

    for i, s in enumerate((-1, 1), 1):
        ear(kit, f"Cat ear {i}", 0.33, 0.32, coat, pink, (s * 0.24, -0.27, 2.08), (-6, s * 18, s * 16), cat)
        x, y, z = eyes[i - 1]
        ball = kit.sphere(f"Cat eye {i}", 0.082, iris, at=(x, y, z), parent=cat, turn=(0, 0, s * 12))
        dot = kit.sphere(f"Pupil {i}", 0.05, pupil, at=(x + s * 0.005, y - 0.05, z), parent=cat)
        dot.scale = (0.8, 0.75, 1.05)
        assert ball
        cap = [(0.0885 * math.sin(math.radians(q)), 0.0885 * math.cos(math.radians(q))) for q in range(0, 61, 6)]
        lid = kit.lathe(f"Eyelid {i}", [(0, 0.0885), *cap[1:], (0.07, 0.035)], coat, at=(x, y, z), turn=(4, s * -16, 0), parent=cat)
        assert lid
        for k in range(5):
            a = math.radians(-22 + 11 * k)
            root = (s * 0.1, -0.745, 1.74 + 0.012 * (k - 2))
            tip = (s * (0.09 + 0.5 * math.cos(a)), -0.62, 1.74 + 0.4 * math.sin(a) - 0.05)
            mid = (s * 0.32, -0.74, (root[2] + tip[2]) / 2 + 0.035)
            kit.tube(f"Whisker {i}{k}", [(s * 0.08, -0.67, root[2]), root, mid, tip], [0.004, 0.004, 0.003, 0.001], hair, parent=cat)
    nose = kit.sphere("Nose", 0.042, pink, at=(0, -0.785, 1.785), parent=cat)
    nose.scale = (1.0, 0.6, 0.7)
    mouth = kit.material("Mouth line", "#9a6a66", rough=0.7)
    kit.tube("Mouth", [(-0.08, -0.74, 1.685), (-0.04, -0.752, 1.672), (0, -0.735, 1.70), (0.04, -0.752, 1.672), (0.08, -0.74, 1.685)], 0.009, mouth, parent=cat)

    # The tail rests on the floor and its tip side sweeps back and forth.
    for t, a in ((0, -5), (1.3, 7), (2.4, -2), (3.4, 6), (4, 3)):
        kit.key(tail, t, turn=(0, 0, a))
    kit.world("#a9c0c4", 0.4)
    kit.light("Window key", (-3.0, -4.6, 3.6), (0, -0.1, 1.3), 1.8, 420, "#fff1de")
    kit.light("Fill", (4, -3.5, 2), (0, 0, 1.1), 3.5, 90, "#d9e8ff")
    kit.light("Rim", (2.4, 3.2, 4), (0, 0, 1.4), 1.6, 380)
    kit.camera([(0, (0.3, -6.6, 1.75), (0.12, 0, 1.13)), (4, (0.15, -6.1, 1.75), (0.1, 0, 1.14))], lens=50)
