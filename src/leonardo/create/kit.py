"""Small Blender library offered to scene programs. Plain objects, nothing hidden.

Colors are sRGB hex strings or palette names. Times are seconds. Angles are degrees.
Everything made here stays an ordinary, named, editable Blender object.
"""

import itertools
import math
import random

import bmesh
import bpy
from mathutils import Vector

ANIMATED = {"default_value", "energy", "lens", "size", "angle", "influence", "aperture_fstop"}


class Kit:
    def __init__(self, seconds, fps, seed, palette):
        self.scene = bpy.context.scene
        self.seconds, self.fps = seconds, fps
        self.frames = max(2, round(seconds * fps))
        self.random = random.Random(seed)
        self.palette = palette
        self.scene.render.fps = fps
        self.scene.frame_start, self.scene.frame_end = 1, self.frames
        self._simulated = False

    # Names and values

    def frame(self, t):
        return 1 + t * self.fps

    def rgb(self, color):
        """Linear RGB from a hex string or palette name."""
        text = self.palette.get(color, color).lstrip("#")
        srgb = [int(text[i : i + 2], 16) / 255 for i in (0, 2, 4)]
        return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)

    def material(
        self,
        name,
        color,
        rough=0.45,
        metal=0.0,
        coat=0.0,
        glass=0.0,
        glow=0.0,
        pattern=None,
        second=None,
        scale=1.0,
        bump=0.15,
    ):
        """pattern: wood, speckle, noise, marble, brushed, fabric, checker or stripes."""
        base = self.rgb(color)
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m["leonardo_color"] = list(base)
        m["leonardo_glass"] = float(glass)
        nodes, link = m.node_tree.nodes, m.node_tree.links.new
        bsdf = nodes["Principled BSDF"]
        for key, value in (
            ("Base Color", (*base, 1)),
            ("Roughness", rough),
            ("Metallic", metal),
            ("Coat Weight", coat),
            ("Transmission Weight", glass),
            ("Emission Color", (*base, 1)),
            ("Emission Strength", glow),
        ):
            bsdf.inputs[key].default_value = value
        if not pattern:
            return m
        other = self.rgb(second) if second else tuple(c * 0.55 for c in base)
        coords, mapping = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeMapping")
        link(coords.outputs["Object"], mapping.inputs["Vector"])
        stretch = {"wood": (0.6, 7, 7), "brushed": (0.5, 40, 40)}.get(pattern, (1, 1, 1))
        mapping.inputs["Scale"].default_value = [s * scale for s in stretch]
        if pattern == "checker":
            tex = nodes.new("ShaderNodeTexChecker")
            tex.inputs["Color1"].default_value = (*base, 1)
            tex.inputs["Color2"].default_value = (*other, 1)
            link(mapping.outputs[0], tex.inputs["Vector"])
            link(tex.outputs["Color"], bsdf.inputs["Base Color"])
            return m
        if pattern in ("marble", "stripes", "fabric"):
            tex = nodes.new("ShaderNodeTexWave")
            tex.inputs["Distortion"].default_value = {"marble": 9, "fabric": 1}.get(pattern, 0)
            tex.inputs["Scale"].default_value = 12 if pattern == "fabric" else 1.5
            value = tex.outputs["Fac"]
        else:
            tex = nodes.new("ShaderNodeTexNoise")
            tex.inputs["Scale"].default_value = {"speckle": 45, "noise": 5}.get(pattern, 3)
            tex.inputs["Detail"].default_value = 8
            value = tex.outputs["Fac"]
        link(mapping.outputs[0], tex.inputs["Vector"])
        ramp = nodes.new("ShaderNodeValToRGB")
        low, high = {"speckle": (0.6, 0.68), "stripes": (0.48, 0.52), "marble": (0.0, 0.25)}.get(
            pattern, (0.32, 0.7)
        )
        ends = (base, other) if pattern == "speckle" else (other, base)
        for stop, at, col in zip(ramp.color_ramp.elements, (low, high), ends, strict=True):
            stop.position, stop.color = at, (*col, 1)
        link(value, ramp.inputs["Fac"])
        link(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        if bump:
            node = nodes.new("ShaderNodeBump")
            node.inputs["Strength"].default_value = bump
            node.inputs["Distance"].default_value = 0.02
            link(value, node.inputs["Height"])
            link(node.outputs["Normal"], bsdf.inputs["Normal"])
        return m

    # Parts

    def _finish(self, obj, material, parent, at, turn, bevel, smooth):
        if obj.name not in self.scene.collection.all_objects:
            self.scene.collection.objects.link(obj)
        obj.location = at
        obj.rotation_euler = [math.radians(a) for a in turn]
        if parent:
            obj.parent = parent
        if material and hasattr(obj.data, "materials"):
            obj.data.materials.append(material)
        if bevel:
            mod = obj.modifiers.new("Bevel", "BEVEL")
            mod.width, mod.segments, mod.limit_method = bevel, 3, "ANGLE"
            mod.harden_normals = True
        if smooth and obj.type == "MESH":
            for polygon in obj.data.polygons:
                polygon.use_smooth = True
        return obj

    def mesh(
        self, name, verts, faces, material=None, parent=None, at=(0, 0, 0), turn=(0, 0, 0),
        bevel=0, smooth=False,
    ):  # fmt: skip
        data = bpy.data.meshes.new(name)
        data.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
        bm = bmesh.new()
        bm.from_mesh(data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(data)
        bm.free()
        obj = bpy.data.objects.new(name, data)
        return self._finish(obj, material, parent, at, turn, bevel, smooth or bool(bevel))

    def group(self, name, at=(0, 0, 0), parent=None, turn=(0, 0, 0)):
        """An empty. Checks on its name cover every part parented below it."""
        return self._finish(bpy.data.objects.new(name, None), None, parent, at, turn, 0, False)

    def box(self, name, size, material=None, at=(0, 0, 0), bevel=0, **more):
        x, y, z = (s / 2 for s in size)
        verts = [(a * x, b * y, c * z) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        return self.mesh(name, verts, faces, material, at=at, bevel=bevel, **more)

    def lathe(self, name, profile, material=None, at=(0, 0, 0), sides=96, **more):
        """Revolve (radius, height) points around local Z. Radius 0 closes an end."""
        verts, rings, faces = [], [], []
        for r, z in profile:
            count = 1 if r <= 1e-9 else sides
            rings.append((len(verts), count))
            for i in range(count):
                a = 2 * math.pi * i / sides
                verts.append((r * math.cos(a), r * math.sin(a), z))
        for (a, na), (b, nb) in itertools.pairwise(rings):
            for i in range(sides):
                j = (i + 1) % sides
                quad = [a + i % na, a + j % na, b + j % nb, b + i % nb]
                quad = list(dict.fromkeys(quad))
                if len(quad) > 2:
                    faces.append(quad)
        more.setdefault("smooth", True)
        return self._crease(self.mesh(name, verts, faces, material, at=at, **more))

    def _crease(self, obj, angle=35):
        obj.data.set_sharp_from_angle(angle=math.radians(angle))
        return obj

    def cylinder(self, name, radius, height, material=None, at=(0, 0, 0), top=None, **more):
        """Centered on `at`, along local Z. `top` tapers to another radius (0 for a cone)."""
        h, end = height / 2, radius if top is None else top
        points = [(0, -h), (radius, -h), (end, h)] + ([(0, h)] if end > 0 else [])
        return self.lathe(name, points, material, at=at, **more)

    def sphere(self, name, radius, material=None, at=(0, 0, 0), squash=1.0, **more):
        n = 32
        points = [
            (radius * math.sin(math.pi * i / n) if 0 < i < n else 0,
             -radius * squash * math.cos(math.pi * i / n))
            for i in range(n + 1)
        ]  # fmt: skip
        return self.lathe(name, points, material, at=at, **more)

    def ring(self, name, radius, thickness, material=None, at=(0, 0, 0), **more):
        steps, sides = 72, 18
        verts = [
            ((radius + thickness * math.cos(q)) * math.cos(p),
             (radius + thickness * math.cos(q)) * math.sin(p), thickness * math.sin(q))
            for p in (2 * math.pi * i / steps for i in range(steps))
            for q in (2 * math.pi * j / sides for j in range(sides))
        ]  # fmt: skip
        faces = [
            (i * sides + j, (i + 1) % steps * sides + j,
             (i + 1) % steps * sides + (j + 1) % sides, i * sides + (j + 1) % sides)
            for i in range(steps) for j in range(sides)
        ]  # fmt: skip
        return self.mesh(name, verts, faces, material, at=at, smooth=True, **more)

    def extrude(self, name, outline, depth, material=None, at=(0, 0, 0), bevel=0, **more):
        """Outline of (x, z) points, extruded by depth along local Y, centered."""
        n, d = len(outline), depth / 2
        verts = [(x, -d, z) for x, z in outline] + [(x, d, z) for x, z in outline]
        faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
        faces += [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
        return self.mesh(name, verts, faces, material, at=at, bevel=bevel, **more)

    def tube(self, name, points, radius, material=None, at=(0, 0, 0), closed=False, **more):
        """A smooth tube through points. `radius` may be one number or one per point."""
        curve = bpy.data.curves.new(name, "CURVE")
        curve.dimensions, curve.bevel_depth, curve.bevel_resolution = "3D", 1.0, 5
        curve.use_fill_caps, curve.resolution_u = True, 8
        spline = curve.splines.new("NURBS")
        spline.points.add(len(points) - 1)
        radii = radius if isinstance(radius, (list, tuple)) else [radius] * len(points)
        for p, xyz, r in zip(spline.points, points, radii, strict=True):
            p.co, p.radius = (*xyz, 1), r
        spline.use_endpoint_u, spline.order_u = True, min(4, len(points))
        spline.use_cyclic_u = closed
        obj = bpy.data.objects.new(name, curve)
        more = {"parent": None, "turn": (0, 0, 0), **more}
        return self._finish(obj, material, more["parent"], at, more["turn"], 0, False)

    def terrain(self, name, size, height, material=None, at=(0, 0, 0), steps=120, **more):
        """Grid whose z is height(x, y)."""
        sx, sy = size
        verts = []
        for i in range(steps + 1):
            for j in range(steps + 1):
                x, y = (i / steps - 0.5) * sx, (j / steps - 0.5) * sy
                verts.append((x, y, height(x, y)))
        w = steps + 1
        faces = [
            (i * w + j, (i + 1) * w + j, (i + 1) * w + j + 1, i * w + j + 1)
            for i in range(steps)
            for j in range(steps)
        ]
        return self.mesh(name, verts, faces, material, at=at, smooth=True, **more)

    def text(self, name, words, size, depth, material=None, at=(0, 0, 0), turn=(90, 0, 0)):
        curve = bpy.data.curves.new(name, "FONT")
        curve.body, curve.size, curve.extrude = words, size, depth / 2
        curve.align_x, curve.align_y = "CENTER", "CENTER"
        return self._finish(bpy.data.objects.new(name, curve), material, None, at, turn, 0, False)

    def organic(self, name, strokes, material=None, at=(0, 0, 0), detail=None, smooth=8, **more):
        """One seamless body from strokes [(points, radii), ...]: animals, hands, roots, clouds."""
        verts, faces, smallest = [], [], math.inf
        for points, radii in strokes:
            for (a, ra), (b, rb) in itertools.pairwise(zip(points, radii, strict=True)):
                a, b = Vector(a), Vector(b)
                smallest = min(smallest, ra, rb)
                count = max(2, math.ceil((b - a).length / (0.3 * min(ra, rb))))
                for i in range(count + 1):
                    u = i / count
                    self._ball(verts, faces, a.lerp(b, u), ra + (rb - ra) * u)
        obj = self.mesh(name, verts, faces, material, at=at, smooth=True, **more)
        mod = obj.modifiers.new("One body", "REMESH")
        mod.mode, mod.use_smooth_shade = "VOXEL", True
        mod.voxel_size = detail or max(smallest * 0.35, max(obj.dimensions) / 250)
        soften = obj.modifiers.new("Soften", "SMOOTH")
        soften.factor, soften.iterations = 0.5, smooth
        return obj

    @staticmethod
    def _ball(verts, faces, at, r, rows=8, sides=12):
        base = len(verts)
        for i in range(rows + 1):
            for j in range(sides):
                p, q = math.pi * i / rows, 2 * math.pi * j / sides
                ring = max(math.sin(p), 1e-3) * r
                verts.append((at.x + ring * math.cos(q), at.y + ring * math.sin(q),
                              at.z + r * math.cos(p)))  # fmt: skip
        for i in range(rows):
            for j in range(sides):
                k = (j + 1) % sides
                a, b = base + i * sides, base + (i + 1) * sides
                faces.append((a + j, b + j, b + k, a + k))
        faces.append(tuple(base + j for j in range(sides)))
        faces.append(tuple(base + rows * sides + j for j in reversed(range(sides))))

    def fur(self, obj, length, count=6000, thickness=0.02, clump=0.2):
        """Static hair on a plain mesh. Cycles draws it in the object's first material."""
        mod = obj.modifiers.new("Fur", "PARTICLE_SYSTEM")
        s = mod.particle_system.settings
        s.type, s.hair_length, s.count = "HAIR", length, count
        s.child_type, s.rendered_child_count, s.clump_factor = "INTERPOLATED", 12, clump
        s.roughness_2 = 0.02 * length
        s.root_radius, s.tip_radius, s.radius_scale = 1.0, 0.2, thickness * length
        return mod

    def scatter(self, name, piece, spots, material=None, **more):
        """Copies of a mesh as one object. spots: [(position, scale, turn_about_z), ...]."""
        verts, faces = [], []
        for at, scale, turn in spots:
            base, c, s = len(verts), math.cos(math.radians(turn)), math.sin(math.radians(turn))
            for v in piece.data.vertices:
                x, y, z = v.co * scale
                verts.append((at[0] + c * x - s * y, at[1] + s * x + c * y, at[2] + z))
            faces += [tuple(base + i for i in p.vertices) for p in piece.data.polygons]
        material = material or (piece.data.materials[0] if piece.data.materials else None)
        return self.mesh(name, verts, faces, material, smooth=True, **more)

    def ocean(self, name, size, height, material=None, at=(0, 0, 0), wind=8.0, detail=12):
        """Moving open water. height is the typical wave height in scene units."""
        plane = self.mesh(name, [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)], material, at=at)
        mod = plane.modifiers.new("Ocean", "OCEAN")
        mod.geometry_mode, mod.repeat_x, mod.repeat_y = "GENERATE", 3, 3
        mod.spatial_size, mod.size = 50, size / 150
        mod.resolution = mod.viewport_resolution = detail
        mod.wave_scale, mod.wind_velocity = height / (size / 150), wind
        mod.choppiness, mod.use_normals = 1.0, False
        mod.time = 0
        mod.keyframe_insert("time", frame=1)
        mod.time = self.seconds
        mod.keyframe_insert("time", frame=self.frames)
        self._ease(plane, "time", 0, "LINEAR")
        plane["leonardo_role"] = "ground"
        return plane

    # Set and light

    def ground(self, material, z=0.0, size=200.0, name="Ground"):
        obj = self.mesh(
            name,
            [(-size / 2, -size / 2, 0), (size / 2, -size / 2, 0),
             (size / 2, size / 2, 0), (-size / 2, size / 2, 0)],
            [(0, 1, 2, 3)], material, at=(0, 0, z),
        )  # fmt: skip
        obj["leonardo_role"] = "ground"
        return obj

    def sweep(self, material, z=0.0, back=6.0, width=60.0, height=30.0, name="Studio sweep"):
        """Seamless floor and wall. The wall stands at y=+back."""
        r = min(4.0, back * 0.6)
        path = [(-60.0, 0.0), (back - r, 0.0)]
        path += [
            (back - r + r * math.sin(a), r - r * math.cos(a))
            for a in (math.pi / 2 * i / 24 for i in range(1, 25))
        ]
        path.append((back, height))
        verts = [(x, y, h) for y, h in path for x in (-width / 2, width / 2)]
        faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(path) - 1)]
        obj = self.mesh(name, verts, faces, material, at=(0, 0, z), smooth=True)
        obj["leonardo_role"] = "ground"
        return obj

    def world(self, color="#8fa3b8", strength=0.5):
        world = bpy.data.worlds.new("World")
        self.scene.world = world
        world.use_nodes = True
        node = world.node_tree.nodes["Background"]
        node.inputs["Color"].default_value = (*self.rgb(color), 1)
        node.inputs["Strength"].default_value = strength
        return world

    def sky(self, elevation=25, rotation=0, strength=0.12):
        """Physical sky with a visible sun. Pair with exposure for low sun."""
        world = self.world()
        nodes = world.node_tree.nodes
        sky = nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        sky.sun_elevation = math.radians(elevation)
        sky.sun_rotation = math.radians(rotation)
        world.node_tree.links.new(sky.outputs[0], nodes["Background"].inputs["Color"])
        nodes["Background"].inputs["Strength"].default_value = strength
        return world

    def light(self, name, at, aim, size, power, color="#ffffff", kind="AREA"):
        """kind AREA, SPOT, POINT or SUN. For SUN, power is around 1 to 5."""
        data = bpy.data.lights.new(name, kind)
        data.energy, data.color = power, self.rgb(color)
        if kind == "AREA":
            data.size = size
        elif kind == "SUN":
            data.angle = math.radians(size)
        else:
            data.shadow_soft_size = size
        obj = bpy.data.objects.new(name, data)
        self.scene.collection.objects.link(obj)
        obj.location = at
        obj.rotation_euler = self._aim(at, aim)
        return obj

    def studio_lights(self, center=(0, 0, 0), size=1.0, power=1.0):
        """Soft key, cool fill and rim, scaled to a subject about `size` across."""
        c, s = Vector(center), size
        for name, offset, wide, watts, color in (
            ("Key light", (-2.2, -2.4, 3.2), 1.6, 160, "#fff1de"),
            ("Fill light", (3.0, -2.6, 1.6), 3.0, 45, "#dce9ff"),
            ("Rim light", (1.2, 3.0, 2.8), 1.8, 130, "#ffffff"),
        ):
            at = c + Vector(offset) * s
            self.light(name, at, c, wide * s, watts * s * s * power, color)

    @staticmethod
    def _aim(at, look):
        return (Vector(look) - Vector(at)).to_track_quat("-Z", "Y").to_euler()

    # Camera and motion

    def camera(self, path, lens=50, focus=None, fstop=None):
        """path is [(time, position, look_at), ...]. One entry holds still."""
        data = bpy.data.cameras.new("Camera")
        data.lens = lens
        obj = bpy.data.objects.new("Camera", data)
        self.scene.collection.objects.link(obj)
        self.scene.camera = obj
        if len(path) == 1:
            obj.location, obj.rotation_euler = path[0][1], self._aim(path[0][1], path[0][2])
        else:
            last = None
            for f in range(1, self.frames + 1):
                at, look = self._between(path, (f - 1) / self.fps)
                euler = self._aim(at, look)
                if last:
                    euler.make_compatible(last)
                obj.location, obj.rotation_euler, last = at, euler, euler
                obj.keyframe_insert("location", frame=f)
                obj.keyframe_insert("rotation_euler", frame=f)
        if focus is not None and fstop:
            data.dof.use_dof, data.dof.aperture_fstop = True, fstop
            data.dof.focus_object = focus
        return obj

    @staticmethod
    def _between(path, t):
        if t <= path[0][0]:
            return Vector(path[0][1]), Vector(path[0][2])
        for (t0, a0, b0), (t1, a1, b1) in itertools.pairwise(path):
            if t <= t1:
                u = (t - t0) / (t1 - t0)
                u = u * u * (3 - 2 * u)
                return Vector(a0).lerp(Vector(a1), u), Vector(b0).lerp(Vector(b1), u)
        return Vector(path[-1][1]), Vector(path[-1][2])

    def key(self, obj, t, at=None, turn=None, scale=None, ease="BEZIER"):
        """Key any of position, rotation in degrees and scale at time t. ease may be LINEAR."""
        for name, value in (("location", at), ("rotation_euler", turn), ("scale", scale)):
            if value is None:
                continue
            if name == "rotation_euler":
                value = [math.radians(a) for a in value]
            elif name == "scale" and not isinstance(value, (list, tuple)):
                value = (value,) * 3
            target = obj.rotation_euler if name == "rotation_euler" else None
            if target is not None:
                obj.rotation_euler = value
            elif name == "location":
                obj.location = value
            else:
                obj.scale = value
            obj.keyframe_insert(name, frame=self.frame(t))
            self._ease(obj, name, t, ease)

    def value(self, owner, name, t, value, ease="BEZIER"):
        """Key a node socket's default_value, a light's energy or a lens."""
        if name not in ANIMATED:
            raise ValueError(f"value() can key {', '.join(sorted(ANIMATED))}")
        setattr(owner, name, value)
        owner.keyframe_insert(name, frame=self.frame(t))
        self._ease(owner.id_data, name, t, ease)

    def _ease(self, block, name, t, ease):
        action = block.animation_data.action if block.animation_data else None
        for curve in action.fcurves if action else ():
            if curve.data_path.endswith(name):
                for point in reversed(curve.keyframe_points):
                    if abs(point.co.x - self.frame(t)) < 1e-3:
                        point.interpolation = ease
                        break

    def follow(self, obj, place, turn=None):
        """Key every frame from place(t) and optional turn(t) in degrees."""
        for f in range(self.frames):
            t = f / self.fps
            self.key(obj, t, at=place(t), turn=turn(t) if turn else None, ease="LINEAR")

    # Physics

    def _physics_world(self):
        if not self.scene.rigidbody_world:
            bpy.ops.rigidbody.world_add()
        world = self.scene.rigidbody_world
        world.substeps_per_frame, world.solver_iterations = 20, 40
        world.point_cache.frame_start, world.point_cache.frame_end = 1, self.frames
        self._simulated = True

    def rigid(self, obj, kind="falls", shape="CONVEX_HULL", mass=1.0, friction=0.5, bounce=0.1,
              asleep=False):  # fmt: skip
        """kind: falls (simulated), fixed, or driven (follows its keys and pushes others)."""
        self._physics_world()
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.rigidbody.object_add()
        body = obj.rigid_body
        body.type = "ACTIVE" if kind == "falls" else "PASSIVE"
        body.kinematic = kind == "driven"
        body.collision_shape, body.mass = shape, mass
        body.friction, body.restitution = friction, bounce
        body.use_margin = True
        body.collision_margin = 0 if shape in ("BOX", "SPHERE") else 0.001
        if asleep:
            body.use_deactivation = body.use_start_deactivated = True
        return body

    def cloth(self, obj, mass=0.3, stiffness=15.0, pins=None, quality=8, self_collide=False):
        """pins is a vertex index list that stays put. Give the mesh enough vertices."""
        mod = obj.modifiers.new("Cloth", "CLOTH")
        s = mod.settings
        s.quality, s.mass = quality, mass
        s.tension_stiffness = s.compression_stiffness = s.shear_stiffness = stiffness
        s.bending_stiffness = 0.5
        mod.collision_settings.distance_min = 0.008
        mod.collision_settings.use_self_collision = self_collide
        if pins:
            group = obj.vertex_groups.new(name="Pins")
            group.add(list(pins), 1.0, "REPLACE")
            s.vertex_group_mass = "Pins"
        mod.point_cache.frame_start, mod.point_cache.frame_end = 1, self.frames
        self._simulated = True
        return mod

    def soft(self, obj, stiffness=0.6, mass=1.0, goal=0.0):
        mod = obj.modifiers.new("Softbody", "SOFT_BODY")
        s = mod.settings
        s.mass, s.use_goal, s.goal_default = mass, goal > 0, goal
        s.use_edges, s.pull, s.push, s.bend = True, stiffness, stiffness, stiffness
        s.use_stiff_quads = True
        mod.point_cache.frame_start, mod.point_cache.frame_end = 1, self.frames
        self._simulated = True
        return mod

    def collider(self, obj, thickness=0.01, friction=5.0):
        """Let cloth, soft bodies and particles hit this object."""
        mod = obj.modifiers.new("Collision", "COLLISION")
        obj.collision.thickness_outer = thickness
        obj.collision.cloth_friction = friction
        return mod

    def particles(self, obj, piece, count, start, end, life, speed=1.0, spread=0.3, gravity=1.0,
                  size=1.0, size_random=0.4):  # fmt: skip
        """Emit copies of `piece` from the faces of obj. Times are seconds."""
        mod = obj.modifiers.new("Particles", "PARTICLE_SYSTEM")
        s = mod.particle_system.settings
        s.count, s.lifetime = count, life * self.fps
        s.frame_start, s.frame_end = self.frame(start), self.frame(end)
        s.normal_factor, s.factor_random = speed, spread
        s.effector_weights.gravity = gravity
        s.render_type, s.instance_object = "OBJECT", piece
        s.particle_size, s.size_random = size, size_random
        cache = mod.particle_system.point_cache
        cache.frame_start, cache.frame_end = 1, self.frames
        self._simulated = True
        return mod

    def finish(self):
        if self._simulated:
            bpy.context.view_layer.update()
            bpy.ops.ptcache.free_bake_all()
            bpy.ops.ptcache.bake_all(bake=True)
