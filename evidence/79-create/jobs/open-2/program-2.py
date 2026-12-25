import math

import bpy
from mathutils import Vector


def fold(kit, name, points, faces, paper, parent, at=(0, 0, 0), thick=0.012):
    """A sheet of paper: flat facets, sharp creases, a little thickness."""
    obj = kit.mesh(name, points, faces, paper, parent=parent, at=at)
    sheet = obj.modifiers.new("Paper", "SOLIDIFY")
    sheet.thickness, sheet.offset = thick, 0
    return obj


def limb(kit, name, length, wide, tip, paper, parent, at=(0, 0, 0)):
    """A long folded dart that hangs along -Z with a ridge down the front."""
    w, t = wide / 2, tip / 2
    pts = [(-w, 0.01, 0.03), (0, -w * 0.75, 0.05), (w, 0.01, 0.03), (0, w * 0.6, 0.04),
           (-w * 0.92, 0, -length * 0.45), (0, -w * 0.8, -length * 0.45), (w * 0.92, 0, -length * 0.45), (0, w * 0.6, -length * 0.45),
           (-t, 0, -length), (0, -t, -length), (t, 0, -length), (0, t, -length)]  # fmt: skip
    faces = []
    for r in (0, 4):
        for j in range(4):
            k = (j + 1) % 4
            faces.append((r + j, r + 4 + j, r + 4 + k))
            faces.append((r + j, r + 4 + k, r + k))
    faces += [(0, 1, 2), (0, 2, 3), (8, 10, 9), (8, 11, 10)]
    return fold(kit, name, pts, faces, paper, parent, at, 0.006)


def build(kit):
    paper = kit.material("White paper", "white", rough=0.85, pattern="noise", second="#e9e7e2", scale=9, bump=0.12)
    shade = kit.material("White paper inside", "#f0eee9", rough=0.9)
    paper.node_tree.nodes["Principled BSDF"].inputs["Subsurface Weight"].default_value = 0.1
    back = kit.material("White backdrop", "white", rough=0.95)
    kit.sweep(back, back=4.2, name="Backdrop")
    troupe = kit.group("Dancers")

    ease = lambda u: u * u * (3 - 2 * u)

    def curve(rows, t):
        if t <= rows[0][0]:
            return Vector(rows[0][1])
        for (a, p), (b, q) in zip(rows, rows[1:]):
            if t <= b:
                return Vector(p).lerp(Vector(q), ease((t - a) / (b - a)))
        return Vector(rows[-1][1])

    def dancer(n, home, facing, delay, flip):
        # Joints are empties. Every part is folded paper hung from a joint.
        root = kit.group(f"Dancer {n}", at=home, parent=troupe)
        hips = kit.group(f"Hips {n}", at=(0, 0, 1.02), parent=root)
        chest = kit.group(f"Chest {n}", at=(0, 0, 0.06), parent=hips)
        head = kit.group(f"Head {n}", at=(0, 0, 0.56), parent=chest)
        # Bodice: a tall kite with a raised center crease and pinched waist.
        bod = [(-0.07, 0, -0.06), (0, -0.08, -0.05), (0.07, 0, -0.06), (0, 0.07, -0.05),
               (-0.19, 0, 0.42), (0, -0.13, 0.34), (0.19, 0, 0.42), (0, 0.09, 0.4), (0, -0.02, 0.56)]  # fmt: skip
        faces = [(0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7), (4, 5, 8), (5, 6, 8), (6, 7, 8), (7, 4, 8), (0, 3, 2), (0, 2, 1)]
        fold(kit, f"Bodice {n}", bod, faces, paper, chest, thick=0.008)
        kite = [(0, -0.03, -0.05), (-0.1, 0, 0.12), (0, -0.11, 0.11), (0.1, 0, 0.12), (0, 0.09, 0.13), (0, 0.02, 0.3)]
        fold(kit, f"Face {n}", kite, [(0, 2, 1), (0, 3, 2), (0, 4, 3), (0, 1, 4), (1, 2, 5), (2, 3, 5), (3, 4, 5), (4, 1, 5)], paper, head, thick=0.006)
        bun = [(0, 0.05, 0.2), (-0.07, 0.13, 0.25), (0.07, 0.13, 0.25), (0, 0.22, 0.3), (0, 0.12, 0.36)]
        fold(kit, f"Bun {n}", bun, [(0, 1, 2), (1, 3, 2), (0, 4, 1), (0, 2, 4), (1, 4, 3), (2, 3, 4)], paper, head, thick=0.006)
        # Skirt: a pleated ring that opens as the dancer turns.
        skirt = kit.group(f"Skirt {n}", at=(0, 0, 0.02), parent=hips)
        pleats, verts, faces = 18, [], []
        for ring, (rad, z, deep) in enumerate(((0.075, 0.02, 0.008), (0.3, -0.13, 0.05), (0.52, -0.33, 0.085))):
            for k in range(2 * pleats):
                a = math.pi * k / pleats
                q = rad + (deep if k % 2 else -deep) * 0.6
                verts.append((q * math.cos(a), q * math.sin(a), z + (deep if k % 2 else -deep)))
        m = 2 * pleats
        for ring in range(2):
            for k in range(m):
                j = (k + 1) % m
                faces += [(ring * m + k, ring * m + m + k, ring * m + m + j), (ring * m + k, ring * m + m + j, ring * m + j)]
        fold(kit, f"Pleats {n}", verts, faces, paper, skirt, thick=0.008)

        both = kit.group(f"Dancer {n} arms", at=(0, 0, 0.42), parent=chest)
        arms = {}
        for s in (-1, 1):
            upper = kit.group(f"Shoulder {n} {s}", at=(s * 0.165, 0, 0), parent=both)
            limb(kit, f"Upper arm {n} {s}", 0.34, 0.085, 0.05, paper, upper)
            lower = kit.group(f"Elbow {n} {s}", at=(0, 0, -0.32), parent=upper)
            limb(kit, f"Forearm {n} {s}", 0.34, 0.06, 0.012, paper, lower)
            # A wide folded sleeve trails from the arm like a crane's wing.
            wing = [(0, 0.0, -0.02), (0, 0.015, -0.3), (s * -0.03, 0.2, -0.36), (s * -0.03, 0.26, -0.2), (0, 0.1, -0.02)]
            fold(kit, f"Sleeve {n} {s}", wing, [(0, 1, 4), (1, 3, 4), (1, 2, 3)], shade, upper, thick=0.006)
            arms[s] = (upper, lower)
        legs = {}
        for s, word in ((-1, "right"), (1, "left")):
            thigh = kit.group(f"Dancer {n} {word} leg", at=(s * 0.075, 0, -0.02), parent=hips)
            limb(kit, f"Thigh {n} {word}", 0.5, 0.13, 0.07, paper, thigh)
            shin = kit.group(f"Knee {n} {word}", at=(0, 0, -0.48), parent=thigh)
            limb(kit, f"Shin {n} {word}", 0.52, 0.085, 0.016, paper, shin)
            legs[s] = (thigh, shin)

        f = flip
        # Rows are (time, angles in degrees). The right foot is the supporting foot.
        lift = [(0, (-12, 0, 0)), (1.2, (-95, 0, 10 * f)), (2.3, (62, 0, 0)), (3.3, (-30, 0, 0)), (4, (-70, 0, 0))]
        bend = [(0, (18, 0, 0)), (1.2, (78, 0, 0)), (2.3, (22, 0, 0)), (3.3, (40, 0, 0)), (4, (12, 0, 0))]
        spine = [(0, (4, 0, 0)), (1.2, (-10, 0, 0)), (2.3, (34, 0, 0)), (3.3, (-6, 8 * f, 0)), (4, (-14, 0, 0))]
        turn = [(0, (0, 0, facing)), (1.2, (0, 0, facing + 70 * f)), (2.3, (0, 0, facing + 150 * f)), (3.3, (0, 0, facing + 300 * f)), (4, (0, 0, facing + 360 * f))]
        reach = {
            1: [(0, (-30, -35, 0)), (1.2, (-10, -165, 0)), (2.3, (-20, -100, 0)), (3.3, (-60, -60, 0)), (4, (0, -150, 0))],
            -1: [(0, (-40, 20, 0)), (1.2, (-10, 95, 0)), (2.3, (-20, 100, 0)), (3.3, (0, 160, 0)), (4, (20, 100, 0))],
        }
        elbow = [(0, 38), (1.2, 12), (2.3, 6), (3.3, 45), (4, 14)]
        rad = math.radians
        for frame in range(kit.frames):
            real = frame / kit.fps
            t = max(0, min(4, real - delay * math.sin(math.pi * real / 4)))
            plie = 14 + 12 * math.cos(2 * math.pi * t / 1.15)
            # Solve hip height so the supporting toe stays on the floor.
            down = 0.48 * math.cos(rad(plie)) + 0.522 * math.cos(rad(plie))
            hip = down + 0.02
            kit.key(root, real, at=home, turn=curve(turn, t), ease="LINEAR")
            kit.key(hips, real, at=(0, 0, hip), ease="LINEAR")
            kit.key(chest, real, turn=curve(spine, t), ease="LINEAR")
            kit.key(head, real, turn=(-0.6 * curve(spine, t).x, 0, 18 * f * math.sin(1.6 * t)), ease="LINEAR")
            kit.key(legs[-1][0], real, turn=(-plie, 0, 0), ease="LINEAR")
            kit.key(legs[-1][1], real, turn=(2 * plie, 0, 0), ease="LINEAR")
            kit.key(legs[1][0], real, turn=curve(lift, t), ease="LINEAR")
            kit.key(legs[1][1], real, turn=curve(bend, t), ease="LINEAR")
            for s in (-1, 1):
                a = curve(reach[s], t)
                kit.key(arms[s][0], real, turn=a, ease="LINEAR")
                rows = [(x, (0, -s * y, 0)) for x, y in elbow]
                kit.key(arms[s][1], real, turn=curve(rows, t), ease="LINEAR")
            kit.key(both, real, turn=(0, 0, 25 * f * math.sin(1.9 * t)), ease="LINEAR")
            spin = 0.5 + 0.5 * math.sin(1.5 * t - 0.6)
            kit.key(skirt, real, scale=(1 + 0.16 * spin, 1 + 0.16 * spin, 1.15 - 0.4 * spin), ease="LINEAR")

    dancer(1, (0, -0.35, 0), 0, 0.0, 1)
    dancer(2, (-1.75, 0.45, 0), 25, 0.22, 1)
    dancer(3, (1.75, 0.45, 0), -25, 0.22, -1)

    kit.world("#ffffff", 0.13)
    kit.light("Key softbox", (-5.2, -1.7, 3.6), (0, 0.2, 0.9), 0.8, 900, "#fff4e6")
    kit.light("Fill", (4.5, -3, 2.4), (0, 0, 1), 4, 28, "#e2ebff")
    kit.light("Rim", (3.4, 2.4, 4.2), (0, 0, 1.2), 1.0, 200)
    kit.camera([(0, (-0.5, -6.9, 1.35), (0, 0, 0.98)), (4, (0.5, -6.3, 1.2), (0, 0, 1.0))], lens=46)
    bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
