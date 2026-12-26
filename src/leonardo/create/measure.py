"""Independent, read-only measurement of a saved project in a fresh Blender process.

Nothing here trusts the scene program. Each frozen requirement is evaluated from the
reopened scene, and every result carries the value that was observed.
"""

import fnmatch
import itertools
import json
import math
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from mathutils.bvhtree import BVHTree

SOLID = {"MESH", "CURVE", "FONT", "SURFACE", "META"}
MODIFIER = {"cloth": "CLOTH", "soft_body": "SOFT_BODY", "fluid": "FLUID"}


class Missing(ValueError):
    pass


def linear_to_lab(rgb):
    r, g, b = rgb
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = [v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in (x, y, z)]
    return (116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2]))


def from_hex(text):
    srgb = [int(text[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]


class Scene:
    def __init__(self, spec):
        self.spec = spec
        self.scene = bpy.context.scene
        self.first, self.last = self.scene.frame_start, self.scene.frame_end
        # Collision proxies and other hidden helpers are not part of the picture.
        for obj in self.scene.objects:
            if obj.hide_render:
                obj.hide_viewport = True
        self.solids = [o for o in self.scene.objects if o.type in SOLID and not o.hide_render]
        emitters = {s.settings.instance_object for o in self.solids for s in o.particle_systems} - {
            None
        }
        self.pieces = emitters
        self.solids = [o for o in self.solids if o not in emitters]
        self.trees = {}
        self.tracks = {}
        self.at = None
        self.walk()

    def go(self, frame):
        if self.at != frame:
            self.scene.frame_set(frame)
            self.graph = bpy.context.evaluated_depsgraph_get()
            self.trees, self.at = {}, frame

    def named(self, name):
        """The object, everything parented below it, or every object matching a glob."""
        roots = [o for o in self.scene.objects if fnmatch.fnmatchcase(o.name, name)]
        if not roots:
            raise Missing(f"No object is named {name!r}")
        found = [o for r in roots for o in (r, *r.children_recursive) if o in self.solids]
        if not found:
            raise Missing(f"{name!r} has no visible geometry")
        return list(dict.fromkeys(found))

    def corners(self, obj):
        shown = obj.evaluated_get(self.graph)
        return [shown.matrix_world @ Vector(c) for c in shown.bound_box]

    def box(self, objects):
        points = [p for o in objects for p in self.corners(o)]
        low = Vector([min(p[i] for p in points) for i in range(3)])
        return low, Vector([max(p[i] for p in points) for i in range(3)])

    def size(self, objects):
        low, high = self.box(objects)
        return max((high - low).length, 1e-9)

    def walk(self):
        """One pass over the timeline recording boxes and rotations."""
        rows = {o.name: [] for o in self.scene.objects if o in self.solids or o.type == "EMPTY"}
        camera = []
        for frame in range(self.first, self.last + 1):
            self.go(frame)
            for obj in self.scene.objects:
                if obj.name not in rows:
                    continue
                shown = obj.evaluated_get(self.graph)
                turn = shown.matrix_world.to_quaternion()
                if obj in self.solids:
                    low, high = self.box([obj])
                else:
                    low = high = shown.matrix_world.translation.copy()
                values = [*low, *high]
                if not all(math.isfinite(v) for v in values):
                    raise ValueError(f"{obj.name} has invalid geometry at frame {frame}")
                rows[obj.name].append((low, high, turn))
            m = self.scene.camera.evaluated_get(self.graph).matrix_world
            camera.append((m.translation.copy(), m.to_quaternion().copy()))
        self.tracks, self.camera = rows, camera

    def path(self, name):
        objects = self.named(name)
        out = []
        for i in range(self.last - self.first + 1):
            lows, highs = zip(*(self.tracks[o.name][i][:2] for o in objects), strict=True)
            low = Vector([min(v[k] for v in lows) for k in range(3)])
            high = Vector([max(v[k] for v in highs) for k in range(3)])
            out.append((low, high))
        return out

    def tree(self, obj):
        """Full surface for overlaps and sampled vertices for approximate distances."""
        if obj.name not in self.trees:
            shown = obj.evaluated_get(self.graph)
            mesh = shown.to_mesh()
            world = shown.matrix_world
            verts = [world @ v.co for v in mesh.vertices]
            polygons = [tuple(p.vertices) for p in mesh.polygons]
            shown.to_mesh_clear()
            step = max(1, len(verts) // 1500)
            tree = BVHTree.FromPolygons(verts, polygons) if polygons else None
            self.trees[obj.name] = (tree, verts[::step])
        return self.trees[obj.name]

    def gap(self, first, second, stop=0.0):
        """Smallest sampled surface distance. Crossing surfaces count as zero."""
        best = math.inf
        for a in first:
            for b in second:
                (la, ha), (lb, hb) = self.box([a]), self.box([b])
                far = math.sqrt(sum(max(la[i] - hb[i], lb[i] - ha[i], 0) ** 2 for i in range(3)))
                if far >= best:
                    continue
                (ta, va), (tb, vb) = self.tree(a), self.tree(b)
                if not ta or not tb:
                    continue
                if ta.overlap(tb):
                    return 0.0
                for tree, points in ((ta, vb), (tb, va)):
                    for p in points:
                        hit = (
                            tree.find_nearest(p, best)
                            if best < math.inf
                            else (tree.find_nearest(p))
                        )
                        if hit[0] is not None and hit[3] < best:
                            best = hit[3]
                if best <= stop:
                    return best
        return best

    def frames(self, when, *, every_frame=False):
        if when == "start":
            return [self.first]
        if when == "end":
            return [self.last]
        if every_frame:
            return range(self.first, self.last + 1)
        step = max(1, (self.last - self.first) // 24)
        return sorted({*range(self.first, self.last + 1, step), self.last})

    def hold(self, when, test, *, every_frame=False):
        """Evaluate test(frame) -> (bool, value) under start, end, some or always."""
        values = []
        for frame in self.frames(when, every_frame=every_frame):
            self.go(frame)
            good, value = test(frame)
            values.append(value)
            if good and when == "some":
                return True, {"frame": frame, "value": value}
            if not good and when == "always":
                return False, {"frame": frame, "value": value}
        good = when == "always" or (when in ("start", "end") and good)
        return good, {
            "value": values[-1] if when != "some" else values[:: max(1, len(values) // 5)]
        }

    # Requirements

    def exists(self, c):
        found = self.named(c["object"])
        if "count" not in c:
            return True, {"parts": len(found)}
        roots = [o for o in self.scene.objects if fnmatch.fnmatchcase(o.name, c["object"])]
        names = {o.name for o in roots}
        # Count whole things: skip a match that sits below another match.
        top = [o for o in roots if not any(p.name in names for p in self.parents(o))]
        return len(top) == c["count"], {"count": len(top)}

    @staticmethod
    def parents(obj):
        while obj.parent:
            obj = obj.parent
            yield obj

    def color(self, c):
        area = {}
        self.go(self.first)
        for obj in self.named(c["object"]):
            low, high = self.box([obj])
            d = high - low
            materials = [s.material for s in obj.material_slots if s.material]
            weights = {}
            if obj.type == "MESH" and len(materials) > 1:
                for p in obj.data.polygons:
                    m = obj.material_slots[p.material_index].material
                    weights[m] = weights.get(m, 0) + p.area
                total = sum(weights.values()) or 1
                weights = {m: w / total for m, w in weights.items()}
            elif materials:
                weights = {materials[0]: 1}
            surface = 2 * (d.x * d.y + d.y * d.z + d.x * d.z)
            for m, w in weights.items():
                area[m] = area.get(m, 0) + w * surface
        area.pop(None, None)
        if not area:
            return False, {"value": "no material"}
        seen = []
        for m, share in sorted(area.items(), key=lambda x: -x[1]):
            rgb = m.get("leonardo_color")
            if rgb is None:
                node = m.node_tree and m.node_tree.nodes.get("Principled BSDF")
                rgb = (
                    list(node.inputs["Base Color"].default_value)[:3]
                    if node
                    else m.diffuse_color[:3]
                )
            lab = linear_to_lab(list(rgb))
            near = sorted(
                self.spec["palette"],
                key=lambda n: math.dist(lab, linear_to_lab(from_hex(self.spec["palette"][n]))),
            )[:2]
            seen.append({"material": m.name, "nearest": near, "share": round(share, 5)})
        top = seen[0]["share"]
        # The named color must cover the object or at least a third of its largest area.
        good = any(c["name"] in s["nearest"] and s["share"] >= top / 3 for s in seen)
        return good, {"materials": seen[:4]}

    def moves(self, c):
        track = self.path(c["object"])
        size = max((track[0][1] - track[0][0]).length, 1e-9)
        spots = [(a + b) / 2 for a, b in track]
        start = spots[0]
        way = c.get("direction")
        if way == "up":
            value = max(p.z for p in spots) - start.z
        elif way == "down":
            value = start.z - min(p.z for p in spots)
        elif way == "sideways":
            value = max((p - start).xy.length for p in spots)
        else:
            value = max((p - start).length for p in spots)
        return value / size >= c["min_sizes"], {"sizes": round(value / size, 3)}

    def still(self, c):
        track = self.path(c["object"])
        size = max((track[0][1] - track[0][0]).length, 1e-9)
        value = max(max((a - track[0][0]).length, (b - track[0][1]).length) for a, b in track)
        return value / size <= 0.02, {"sizes": round(value / size, 4)}

    def rotates(self, c):
        roots = [o for o in self.scene.objects if fnmatch.fnmatchcase(o.name, c["object"])]
        if not roots:
            raise Missing(f"No object is named {c['object']!r}")
        totals = {}
        for root in roots:
            # A turning part inside a named assembly counts for the assembly.
            for obj in (root, *root.children_recursive):
                rows = self.tracks.get(obj.name)
                if rows:
                    total = sum(
                        abs(math.degrees(a[2].rotation_difference(b[2]).angle))
                        for a, b in itertools.pairwise(rows)
                    )
                    totals[root.name] = max(totals.get(root.name, 0), total)
        value = min(totals.values(), default=0)
        return value >= c["min_degrees"], {"degrees": round(value, 1)}

    def tolerance(self, a, b):
        return max(1e-4, 0.02 * min(self.size(a), self.size(b)))

    def touches(self, c, want=True):
        a, b = self.named(c["a"]), self.named(c["b"])

        def test(_frame):
            limit = self.tolerance(a, b)
            gap = self.gap(a, b, limit)
            return (gap <= limit) == want, round(gap, 5)

        return self.hold(c["when"], test)

    def apart(self, c):
        return self.touches(c, want=False)

    def place(self, name):
        """Bounds of a shape, or the position of a light, camera or empty."""
        try:
            return self.box(self.named(name))
        except Missing:
            obj = self.scene.objects.get(name)
            if obj is None:
                raise
            at = obj.evaluated_get(self.graph).matrix_world.translation.copy()
            return at, at

    def relation(self, c):
        kind = c["is"]

        def test(_frame):
            (la, ha), (lb, hb) = self.place(c["a"]), self.place(c["b"])
            ca, cb = (la + ha) / 2, (lb + hb) / 2
            if kind == "inside":
                pad = 0.02 * (hb - lb).length
                good = all(lb[i] - pad <= ca[i] <= hb[i] + pad for i in range(3))
                good = good and (ha - la).length <= (hb - lb).length * 1.05
                return good, [round(v, 3) for v in ca - cb]
            if kind in ("above", "below"):
                d = ca.z - cb.z
                return (d > 0) == (kind == "above") and d != 0, round(d, 4)
            camera = self.scene.camera.evaluated_get(self.graph)
            va = world_to_camera_view(self.scene, camera, ca)
            vb = world_to_camera_view(self.scene, camera, cb)
            if kind in ("left_of", "right_of"):
                d = va.x - vb.x
                if min(va.z, vb.z) <= 0:  # Projection mirrors points behind the camera.
                    back = camera.matrix_world.inverted()
                    d = (back @ ca).x - (back @ cb).x
                return (d < 0) == (kind == "left_of") and d != 0, round(d, 4)
            d = va.z - vb.z
            return (d < 0) == (kind == "in_front_of") and d != 0, round(d, 4)

        return self.hold(c["when"], test)

    def clear(self, obj, face):
        """Transmission belongs to a particular hit polygon, never the whole object."""
        shown = obj.evaluated_get(self.graph)
        if shown.type != "MESH" or not 0 <= face < len(shown.data.polygons):
            return False
        slot = shown.data.polygons[face].material_index
        if not 0 <= slot < len(shown.material_slots):
            return False
        material = shown.material_slots[slot].material
        if not material or not material.use_nodes or not material.node_tree:
            return False
        # The kit's glass flag captures authoring time. A keyframe can subsequently
        # open or close the pane. Use the active output and its evaluated socket.
        output = material.node_tree.get_output_node("CYCLES")
        surface = output.inputs.get("Surface") if output and not output.mute else None
        if not surface or len(surface.links) != 1:
            return False
        link = surface.links[0]
        if not link.is_valid or link.is_muted:
            return False
        node = link.from_node
        if node.type != "BSDF_PRINCIPLED" or node.mute:
            return False
        transmission = node.inputs.get("Transmission Weight")
        metallic = node.inputs.get("Metallic")
        if not transmission or not metallic or transmission.is_linked or metallic.is_linked:
            return False
        return transmission.default_value * (1.0 - metallic.default_value) > 0.5

    @contextmanager
    def meshes(self, objects):
        """Use evaluated mesh data directly. Only other geometry needs conversion."""
        with ExitStack() as cleanup:
            parts = []
            for obj in objects:
                shown = obj.evaluated_get(self.graph)
                if shown.type == "MESH":
                    mesh = shown.data
                else:
                    mesh = shown.to_mesh()
                    cleanup.callback(shown.to_mesh_clear)
                parts.append((shown, mesh))
            yield parts

    def first_surface(self, camera, names, point, depth, limit=None):
        """Trace from the near plane to the sample or an explicit camera-axis depth."""
        pose = camera.matrix_world.normalized()
        near = camera.data.clip_start
        if limit is None:
            limit = depth
        if camera.data.type == "ORTHO":
            # Parallel rays start at different positions on the near plane.
            way = -pose.col[2].xyz
            start = point - way * (depth - near)
            distance = limit - near
        else:
            # One unit of axial depth travels farther along an off-axis perspective ray.
            step = (point - pose.translation) / depth
            start = pose.translation + step * near
            way = step.normalized()
            distance = step.length * (limit - near)

        for _ in range(12):
            if distance <= 0:
                return None, None
            hit, at, normal, face, obj, _m = self.scene.ray_cast(
                self.graph, start, way, distance=distance
            )
            if not hit:
                return None, None
            if obj.name in names or not self.clear(obj, face):
                return obj, at
            # Advance one float32 spacing on the axis crossing this surface most
            # strongly. A translation along the pane must not increase the gap we skip.
            axis = max(range(3), key=lambda i: abs(way[i] * normal[i]))
            if abs(way[axis]) < 1e-8:
                return obj, at
            spacing = math.ldexp(1.0, math.frexp(abs(at[axis]))[1] - 24)
            bias = max(2**-24, spacing) / abs(way[axis])
            distance -= (at - start).length + bias
            start = at + way * bias
        return obj, at  # Treat unresolved layers as blocked.

    def seen(self, objects):
        """Share of sampled front surface that is in frame and unobstructed."""
        camera = self.scene.camera.evaluated_get(self.graph)
        near, far = camera.data.clip_start, camera.data.clip_end
        names = {o.name for o in objects}
        # Keep the same stride across the combined faces without transforming every center.
        points, offset = [], 0
        with self.meshes(objects) as parts:
            step = max(1, sum(len(mesh.polygons) for _, mesh in parts) // 240)
            for shown, mesh in parts:
                faces = mesh.polygons
                for i in range(-offset % step, len(faces), step):
                    points.append(shown.matrix_world @ faces[i].center)
                offset += len(faces)
        size = self.size(objects)
        framed = open_ = 0
        for p in points:
            v = world_to_camera_view(self.scene, camera, p)
            if not (0 <= v.x <= 1 and 0 <= v.y <= 1 and near <= v.z <= far):
                continue
            framed += 1
            obj, at = self.first_surface(camera, names, p, v.z)
            if obj is None:
                open_ += 1
            elif obj.name in names:
                # Only the target's own surface gets a tolerance at the sample point.
                open_ += 1 if (at - p).length <= 0.01 * size else 0.5
        total = max(1, len(points))
        return framed / total, open_ / total

    def cover(self, objects, across=64):
        """Share of the picture the objects fill, from a grid of camera rays."""
        camera = self.scene.camera.evaluated_get(self.graph)
        pose = camera.matrix_world.normalized()
        names = {o.name for o in objects}
        tr, br, bl, tl = camera.data.view_frame(scene=self.scene)
        down = max(1, round(across * (tr - br).length / (tr - tl).length))
        hits = 0
        for i in range(across):
            for j in range(down):
                u, v = (i + 0.5) / across, (j + 0.5) / down
                p = tl.lerp(tr, u).lerp(bl.lerp(br, u), v)
                obj, _ = self.first_surface(camera, names, pose @ p, -p.z, camera.data.clip_end)
                hits += bool(obj and obj.name in names)
        return hits / (across * down)

    def visible(self, c):
        objects = self.named(c["object"])

        def test(_frame):
            framed, shown = self.seen(objects)
            if framed >= 0.2 and shown >= 0.1:
                return True, {"in_frame": round(framed, 3), "unblocked": round(shown, 3)}
            # A close-up shows little of a long object but fills the picture with it.
            share = self.cover(objects)
            note = {"in_frame": round(framed, 3), "unblocked": round(shown, 3)}
            return share >= 0.05, {**note, "picture": round(share, 3)}

        return self.hold(c["when"], test, every_frame=True)

    def bounds_inside(self, camera, shown):
        """A convex frustum containing all eight corners contains the entire evaluated box.

        A corner outside proves nothing about the actual shape. Unavailable bounds (all
        -1 in Blender), malformed boxes and other projections also need the vertex test.
        """
        if shown.type != "MESH" or camera.data.type not in {"PERSP", "ORTHO"}:
            return False
        corners = [tuple(c) for c in shown.bound_box]
        if len(corners) != 8 or any(len(c) != 3 or not all(map(math.isfinite, c)) for c in corners):
            return False
        limits = [(min(axis), max(axis)) for axis in zip(*corners, strict=True)]
        unique = set(corners)
        if len(unique) < 2 or unique != set(itertools.product(*limits)):
            return False
        near, far = camera.data.clip_start, camera.data.clip_end
        for corner in corners:
            p = shown.matrix_world @ Vector(corner)
            v = world_to_camera_view(self.scene, camera, p)
            if not (0 < v.x < 1 and 0 < v.y < 1 and near < v.z < far):
                return False
        return True

    def cut(self, objects):
        """Share of the shape inside the picture, and the edges that cut it."""
        camera = self.scene.camera.evaluated_get(self.graph)
        near, far = camera.data.clip_start, camera.data.clip_end
        total, inside, edges, slack = 0, 0, set(), 0.002
        with self.meshes(objects) as parts:
            for shown, mesh in parts:
                count = len(mesh.vertices)
                total += count
                # For eight vertices or fewer it is cheaper to test the vertices directly.
                if count > 8 and self.bounds_inside(camera, shown):
                    inside += count
                    continue
                world = shown.matrix_world
                for vertex in mesh.vertices:
                    v = world_to_camera_view(self.scene, camera, world @ vertex.co)
                    if v.z <= 0:
                        edges.add("behind camera")
                        continue
                    out = {
                        name
                        for name, past in (
                            ("near", v.z < near),
                            ("far", v.z > far),
                            ("left", v.x < -slack),
                            ("right", v.x > 1 + slack),
                            ("bottom", v.y < -slack),
                            ("top", v.y > 1 + slack),
                        )
                        if past
                    }
                    edges |= out
                    inside += not out
        # Rounded down, so a part that is barely cut never reads as whole.
        share = math.floor(1000 * inside / max(1, total)) / 1000
        return share, sorted(edges)

    def framed(self, c):
        """The whole object is inside the picture. visible only asks for part of it."""
        objects = self.named(c["object"])

        def test(_frame):
            share, edges = self.cut(objects)
            return bool(share) and not edges, {"inside": share, "cut_by": edges}

        return self.hold(c["when"], test, every_frame=True)

    def crops(self):
        """Required things that the picture cuts. A note for the author, not a failure."""
        checks = self.spec["requirements"]["checks"]
        names = [c[k] for c in checks for k in ("object", "a", "b", "first", "then") if k in c]
        ruled = {(c["object"], c["when"]) for c in checks if c["check"] == "framed"}
        worst = {}
        for frame in sorted({self.first, (self.first + self.last) // 2, self.last}):
            self.go(frame)
            for name in dict.fromkeys(names):
                if (
                    (name, "always") in ruled
                    or (frame == self.first and (name, "start") in ruled)
                    or (frame == self.last and (name, "end") in ruled)
                ):
                    continue
                try:
                    objects = self.named(name)
                except Missing:
                    continue
                if any(o.get("leonardo_role") == "ground" for o in objects):
                    continue
                share, edges = self.cut(objects)
                if edges and share < worst.get(name, {"inside": 2})["inside"]:
                    worst[name] = {
                        "object": name, "frame": frame, "inside": share, "cut_by": edges,
                    }  # fmt: skip
        return sorted(worst.values(), key=lambda r: r["inside"])

    def changes(self, c):
        what = c["what"]
        if what == "light":
            values = self.lights(c["object"])
            span = max(values) - min(values)
            good = span > 0.1 * max(max(values), 1e-9)
            return good, {"min": round(min(values), 4), "max": round(max(values), 4)}
        if what == "size":
            sizes = [(b - a).length for a, b in self.path(c["object"])]
            ratio = max(sizes) / max(min(sizes), 1e-9)
            return ratio >= 1.05, {"ratio": round(ratio, 3)}
        # Shape: vertices move relative to the object's own frame.
        worst = 0.0
        for obj in self.named(c["object"]):
            first = None
            for frame in self.frames("some"):
                self.go(frame)
                shown = obj.evaluated_get(self.graph)
                mesh = shown.to_mesh()
                step = max(1, len(mesh.vertices) // 800)
                now = [v.co.copy() for v in list(mesh.vertices)[::step]]
                shown.to_mesh_clear()
                if first is None:
                    first = now
                elif len(first) != len(now):
                    worst = math.inf
                else:
                    low, high = self.box([obj])
                    scale = max((high - low).length, 1e-9)
                    move = max((a - b).length for a, b in zip(first, now, strict=True))
                    worst = max(worst, move * max(obj.matrix_world.to_scale()) / scale)
        return worst >= 0.02, {"sizes": round(worst, 4) if worst < math.inf else "new topology"}

    def lights(self, name):
        roots = [o for o in self.scene.objects if fnmatch.fnmatchcase(o.name, name)]
        roots = [o for r in roots for o in (r, *r.children_recursive)]
        if not roots:
            raise Missing(f"No object is named {name!r}")
        values = []
        for frame in range(self.first, self.last + 1):
            self.go(frame)
            total = 0.0
            for obj in roots:
                shown = obj.evaluated_get(self.graph)
                if obj.type == "LIGHT":
                    total += shown.data.energy
                for slot in shown.material_slots:
                    tree = slot.material and slot.material.evaluated_get(self.graph).node_tree
                    for node in tree.nodes if tree else ():
                        if "Emission Strength" in node.inputs:
                            total += node.inputs["Emission Strength"].default_value
                        elif node.type == "EMISSION":
                            total += node.inputs["Strength"].default_value
            values.append(total)
        return values

    def onset(self, name):
        track = self.path(name)
        size = max((track[0][1] - track[0][0]).length, 1e-9)
        rows = [self.tracks[o.name] for o in self.named(name)]
        for i, (a, b) in enumerate(track):
            if max((a - track[0][0]).length, (b - track[0][1]).length) > 0.02 * size:
                return i
            if any(r[0][2].rotation_difference(r[i][2]).angle > math.radians(3) for r in rows):
                return i
        return None

    def starts_before(self, c):
        a, b = self.onset(c["first"]), self.onset(c["then"])
        return a is not None and b is not None and a < b, {"first": a, "then": b}

    def larger(self, c):
        self.go(self.first)
        ratio = self.size(self.named(c["a"])) / self.size(self.named(c["b"]))
        return ratio >= c.get("min_ratio", 1.0), {"ratio": round(ratio, 3)}

    def simulated(self, c):
        solver = c["solver"]
        good = []
        for obj in self.named(c["object"]):
            if solver == "rigid_body":
                good.append(bool(obj.rigid_body) and obj.rigid_body.type == "ACTIVE"
                            and not obj.rigid_body.kinematic)  # fmt: skip
            elif solver == "particles":
                good.append(any(p.settings.type == "EMITTER" for p in obj.particle_systems))
            else:
                good.append(any(m.type == MODIFIER[solver] for m in obj.modifiers))
        return any(good), {"parts": sum(good), "of": len(good)}

    def camera_motion(self, c):
        subject = self.path(self.spec["requirements"]["subject"])
        spots = [(a + b) / 2 for a, b in subject]
        size = max((subject[0][1] - subject[0][0]).length, 1e-9)
        eyes = [p for p, _ in self.camera]
        move = max((p - eyes[0]).length for p in eyes)
        turn = max(
            math.degrees(self.camera[0][1].rotation_difference(q).angle) for _, q in self.camera
        )
        gaps = [(p - s).length for p, s in zip(eyes, spots, strict=True)]
        a, b = eyes[0] - spots[0], eyes[-1] - spots[-1]
        swing = math.degrees(a.angle(b, 0))
        note = {"moved_sizes": round(move / size, 3), "turned": round(turn, 2),
                "distance": round(gaps[-1] / gaps[0], 3), "swing": round(swing, 1)}  # fmt: skip
        good = {
            "still": move <= 0.01 * size and turn <= 0.5,
            "moves": move > 0.05 * size or turn > 2,
            "orbits": swing >= 10,
            "closer": gaps[-1] <= 0.92 * gaps[0],
            "farther": gaps[-1] >= 1.08 * gaps[0],
        }[c["motion"]]
        return good, note

    # Checks every scene must pass

    def floating(self):
        """Visible parts at the first frame with no chain of contact to the ground."""
        self.go(self.first)
        boxes = sorted(((self.box([o]), o) for o in self.solids), key=lambda x: x[0][0].x)
        parent = {o.name: o.name for o in self.solids}

        def find(n):
            while parent[n] != n:
                parent[n] = parent[parent[n]]
                n = parent[n]
            return n

        ground = [o for o in self.solids if o.get("leonardo_role") == "ground"]
        if not ground and self.solids:
            wide = max(self.solids, key=lambda o: (self.box([o])[1] - self.box([o])[0]).xy.length)
            ground = [wide]
        for g in ground[1:]:
            parent[find(g.name)] = find(ground[0].name)
        for i, ((la, ha), a) in enumerate(boxes):
            for (lb, hb), b in boxes[i + 1 :]:
                pad = max(1e-4, 0.015 * min((ha - la).length, (hb - lb).length))
                if lb.x > ha.x + pad:
                    if lb.x > ha.x + 0.015 * (ha - la).length + 1e-4:
                        break
                    continue
                if find(a.name) == find(b.name):
                    continue
                if any(la[k] > hb[k] + pad or lb[k] > ha[k] + pad for k in (1, 2)):
                    continue
                if self.gap([a], [b], pad) <= pad:
                    parent[find(a.name)] = find(b.name)
        home = find(ground[0].name) if ground else None
        groups = {}
        for o in self.solids:
            if find(o.name) != home:
                groups.setdefault(find(o.name), []).append(o)
        return groups

    def allowed(self, obj):
        chain = [obj, *self.parents(obj)]
        return any(
            fnmatch.fnmatchcase(o.name, n)
            for o in chain
            for n in self.spec["requirements"]["airborne"]
        )

    def general(self):
        groups = self.floating()
        loose = [
            sorted(o.name for o in g)[:6]
            for g in groups.values()
            if not any(self.allowed(o) for o in g)
        ]
        self.go(self.first)
        total = 0
        for obj in self.solids:
            shown = obj.evaluated_get(self.graph)
            if shown.type == "MESH":
                total += len(shown.data.polygons)
        bare = sorted(o.name for o in self.solids if not any(s.material for s in o.material_slots))
        return [
            {"check": "attached", "passed": not loose, "observed": {"floating": loose[:12]}},
            {"check": "materials", "passed": not bare, "observed": {"without": bare[:12]}},
            {"check": "budget", "passed": total <= 6_000_000, "observed": {"faces": total}},
        ]


def main():
    folder = Path(sys.argv[-1])
    spec = json.loads((folder / "job.json").read_text())
    try:
        bpy.context.preferences.filepaths.use_scripts_auto_execute = False
        bpy.ops.wm.open_mainfile(filepath=str(folder / "scene.blend"), load_ui=False)
        if bpy.context.scene.get("leonardo_program_sha256") != spec["program_sha256"]:
            raise ValueError("Project does not come from this program")
        scene = Scene(spec)
        results = scene.general()
        for c in spec["requirements"]["checks"]:
            method = scene.camera_motion if c["check"] == "camera" else getattr(scene, c["check"])
            try:
                passed, observed = method(c)
            except Missing as err:
                passed, observed = False, {"error": str(err)}
            results.append({**c, "passed": bool(passed), "observed": observed})
        report = {
            "ok": True,
            "blender": bpy.app.version_string,
            "frames": [scene.first, scene.last],
            "objects": len(scene.solids),
            "checks": results,
            "crops": scene.crops(),
        }
    except Exception as err:  # noqa: BLE001 - reported to the loop
        report = {"ok": False, "error": f"{type(err).__name__}: {err}"}
    (folder / "measure.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
