"""Glacial valley in metres, looking north (+Y). Water level is Z = 0.

Without art controls the original valley, camera and animated water are retained.
Low and side eyes travel at water or walking height, high looks down the valley.
A forest with direction beyond a sky tint defaults to a walk among the trunks.
Mixed vistas keep the channel and peaks open. Bare ground omits grass and talus.
Palette entries colour mountain rock and snow, forest needles or the lake/river
bed. Still water has a flat, unanimated interface reflecting the actual world.
The caller owns the sky, sun, lighting quality, lens scaling and camera motion.
"""

from math import cos, hypot, sin, tau
from random import Random

import bpy
from mathutils.noise import noise


def _smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _mesh(name, vertices, faces, materials, indices=None, smooth=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces, shade_flat=not smooth)
    for material in materials:
        mesh.materials.append(material)
    if indices is not None:
        mesh.polygons.foreach_set("material_index", indices)
    mesh.update()
    return mesh


def _place(scene, name, mesh):
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


class _Valley:
    """Coordinate fields shared by the landforms and their surface cover."""

    def __init__(self, plan):
        self.seed = plan["seed"]
        subjects = plan["subjects"]
        self.mountain = "mountain" in subjects
        self.forest = "forest" in subjects
        self.lake = "lake" in subjects
        self.river = "river" in subjects
        self.wet = self.lake or self.river
        art = plan.get("art", {})
        self.palette = art.get("palette", {})
        self.still = art.get("still_water", False)
        self.bare = art.get("bare_ground", False)
        eye = art.get("eye")
        # A world tint alone must not switch the terrain and camera to the grove.
        directed = any(value for key, value in art.items() if key != "sky")
        if eye is None and directed and self.forest and not self.wet and not self.mountain:
            eye = "side"
        self.close = eye in ("low", "side")
        self.grove = self.close and self.forest and not self.wet
        rng = Random(self.seed)
        self.slice = rng.uniform(-100, 100)
        self.hand = rng.choice((-1, 1))
        self.phase = rng.uniform(-0.42, 0.42)
        self.cape_y = 54 + 7 * self.phase

        # Look across a lake at grazing incidence, but high enough over a
        # winding channel to see the water on the far side of each gravel bar.
        if self.river:
            self.eye = 24.0 if self.lake else 19.0
            self.focus = 79.0
            self.pitch = 0.065 if self.mountain else 0.125
        else:
            self.eye = 11.0 if self.lake else (17.0 if self.forest else 12.0)
            self.focus = 55.0
            self.pitch = 0.031 if self.mountain else 0.097
        self.lens = 32.0 if self.mountain or self.river else 36.0
        # Keep the peaks and snow line in place when changing eye height.
        self.range_eye = self.eye
        if eye == "high":
            self.eye, self.focus = 32.0, 82.0
            self.pitch = 0.15 if self.mountain else 0.29
        elif self.close:
            self.eye = 0.75 if eye == "low" else 1.65
            # film.camera moves up to 12% of this offset in either direction.
            # Leave clearance above the surface even at the end of a fast push.
            self.focus = 18.0 if self.grove else 55.0
            # A level track over water keeps the eye low and exposes a wider
            # stretch of the basin as the shoreline recedes on a pull.
            self.pitch = 0.0 if self.wet else (0.08 if self.grove else 0.025)

    def pigment(self, subject):
        if subject not in self.palette:
            return None
        if __package__:
            from .pigment import rgb
        else:
            from pigment import rgb
        return rgb(self.palette[subject])

    def camera(self):
        target = (0.0, self.focus, self.eye - self.pitch * self.focus)
        return target, (0.0, 0.0, self.eye), self.lens

    def shore(self, x, y):
        """Signed distance approximation, negative inside either basin."""
        n = self.slice
        d = 1e3
        if self.river:
            # Contract the bends at the mouth so the foreground still gets
            # a full S when the lake occupies the middle of the frame.
            period = 10.6 if self.lake else 14.2
            t = (y - 51) / period + self.phase
            bend = (13 + 0.038 * y) * cos(t) + 3.7 * sin(0.53 * t + 1.7)
            width = 9.4 - 0.019 * y + 1.3 * sin(t * 1.7)
            d = abs(x - self.hand * bend) - width * (1 + 0.31 * sin(t) ** 2)
            d = max(d, y - (136 if self.lake else 259))
        if self.lake:
            if self.river:
                cy, ry, rx = 161, 63, 75
            else:
                cy, ry, rx = 104, 78, 24 + 0.16 * y
            inlet = self.hand * (6 * sin(0.069 * y + self.phase) - 3)
            u = (x - inlet + 7 * noise((x / 34, y / 29, n))) / rx
            v = (y - cy + 5 * noise((x / 22, y / 31, n + 3))) / ry
            d = min(d, (hypot(u, v) - 1) * min(rx, ry))
            if not self.river:
                # Offsetting the two capes leaves a long central reflection
                # between close, tree-bearing outcrops on opposite banks.
                across = self.hand * x
                near = 13 - hypot(max(0, 29 - across) * 0.75, y - self.cape_y)
                far = 15 - hypot(max(0, 44 + across) * 0.62, (y - 88) * 0.83)
                d = max(d, near, far)
        d += 2.7 * noise((x / 9, y / 12, n))
        d += 0.85 * noise((x / 2.8, y / 3, n))
        if self.close:
            # Extend a sheltered inlet under the entire dolly and orbit arc.
            # Rejoin the seeded banks before the first headland or river bend.
            width = 24 if self.lake and not self.river else 17
            inlet = hypot(x, 0.65 * y) - width + 1.8 * noise((x / 8, y / 6, n))
            d = min(d, inlet - 8 * _smooth(24, 12, y))
        return d

    def ground(self, x, y):
        n = self.slice
        folds = noise((x / 42, y / 47, n))
        ridge = noise((x / 15, y / 19, n + 2))
        grit = noise((x / 4.5, y / 5.1, n))
        micro = noise((x / 1.35, y / 1.35, n + 5))
        axis = 11 * sin(y / 27 + self.phase) + 18 * folds
        side = abs(x - axis)
        slope = _smooth(9, 100, side)
        # Two projecting shoulders lead the eye past the basin. Keep the
        # floor between them low enough to read the receding waterline.
        shoulder = _smooth(65, 180, y) * _smooth(12, 125, side)
        hills = (
            3.2
            + 1.9 * folds
            + 1.65 * ridge
            + 0.57 * grit
            + 0.17 * micro
            + slope * (7 + 11 * folds + 4 * ridge)
            + shoulder * (14 + 10 * sin(y / 23 + x / 51) + 7 * folds)
            + _smooth(210, 315, y) * (15 + 13 * folds + 4 * ridge)
        )
        if not self.wet:
            hills += 1.4 * sin(y / 14 + x / 18 + folds)
            if self.close:
                # A gently rolling floor leaves room for low, lateral sunlight.
                floor = 0.16 * ridge + 0.075 * grit + 0.025 * micro
                return floor + _smooth(24, 84, y) * (hills - floor)
            return hills
        d = self.shore(x, y)
        if d < 0:
            return max(-7.0, d * (0.37 + 0.11 * grit))
        beach = min(4.0, d) * (0.21 + 0.14 * ridge + 0.1 * grit + 0.05 * micro)
        return max(0.0, beach + _smooth(0, 26 + 12 * folds, d) * hills)


def _grid(rng, height, near, far, columns, rows, *, perspective=False):
    """Jitter a triangulated strip. Allocate the most samples close to the lens."""
    vertices, faces = [], []
    for j in range(rows + 1):
        for i in range(columns + 1):
            v = (j + rng.uniform(-0.19, 0.19)) / rows
            u = 2 * (i + rng.uniform(-0.19, 0.19)) / columns - 1
            y = near + (far - near) * (v * (0.33 + 0.67 * v) if perspective else v)
            # Extra wings for the ends of the orbit, with denser sampling
            # inside the principal field of view.
            x = u * (max(38, y * 0.92 + 11) + 0.51 * y * u * u)
            vertices.append((x, y, height(x, y)))
            if i and j:
                c = len(vertices) - 1
                a = c - columns - 2
                b, d = a + 1, c - 1
                if rng.random() < 0.5:
                    faces.extend(((a, b, c), (a, c, d)))
                else:
                    faces.extend(((a, b, d), (b, c, d)))
    return vertices, faces


def _range(scene, valley, material, distant):
    """Overlapping spurs on a warped divide, undercut by branching gullies."""
    rng = Random(valley.seed + (102 if distant else 101))
    near, far = (390, 735) if distant else (211, 463)
    mid = 0.5 * (near + far)
    n = valley.slice + (17 if distant else 11)
    alpine = valley.mountain
    # The flanks of adjacent peaks intersect to form cols. Skewing each
    # ridge separately breaks the symmetry of the skyline and the buttresses.
    peaks = []
    for i in range(-5, 6):
        x = mid * (0.31 * i + rng.uniform(-0.07, 0.07))
        if distant:
            x += 0.15 * mid
        y = mid * rng.uniform(0.91, 1.10)
        h = 1.0 if i == 0 else rng.uniform(0.59, 0.92)
        peaks.append((x, y, h, rng.uniform(0.22, 0.38) * mid, rng.uniform(-0.7, 0.7)))

    def relief(x, y):
        u, v = x / mid, y / mid
        warp = noise((u * 7, v * 6, n))
        cross = noise((u * 11, v * 8, n + 3))
        px = x + (0.072 * warp + 0.024 * cross) * mid
        py = y + 0.095 * mid * noise((u * 6, v * 5, n + 1))
        z = 0.0
        for cx, cy, lift, span, lean in peaks:
            dx = px - cx
            if abs(dx) < span:
                dy = (py - cy - dx * lean) / (0.32 * mid)
                z = max(z, lift - hypot(dx / span, dy))
        if alpine:
            # Successively finer cuts across the fall line. Stronger cuts on
            # spurs than on the fans of scree at their feet.
            cuts = 0.0
            for f, weight in ((12, 0.31), (25, 0.17), (52, 0.09), (108, 0.041), (218, 0.017)):
                cuts += weight * abs(noise(((u + warp * 0.03) * f, v * f * 0.61, n)))
            z = 0.35 + 0.84 * z + 0.12 * cross - cuts * (0.56 + z)
        else:
            z = 0.41 + 0.37 * z + 0.25 * warp + 0.11 * cross
            z += 0.043 * noise((u * 37, v * 31, n))
        return max(0.03, z) * _smooth(near, near + 64, y) * _smooth(far, far - 72, y)

    columns, rows = (278, 80) if distant else ((530, 172) if alpine else (330, 102))
    vertices, faces = _grid(rng, relief, near, far, columns, rows)
    # Normalize the angle subtended by the highest summit. This protects the
    # headroom even when the seed moves a spur closer to the camera.
    angle = (0.132 if distant else 0.189) if alpine else (0.085 if distant else 0.112)
    scale = min((valley.range_eye + angle * y + 3) / z for x, y, z in vertices if z > 0.01)
    vertices = [(x, y, z * scale - 3) for x, y, z in vertices]
    name = "Hero.Mountain" if alpine else "Uplands"
    name += ".Divide" if distant else ".Spurs"
    _place(scene, name, _mesh(name, vertices, faces, [material]))


def _water(scene, valley, vertices, faces):
    # Project submerged triangles onto the lake datum, carrying the signed
    # depth at *all* their corners. Interpolation reaches zero exactly where
    # each triangle crosses the bank, even on a narrow lip of shingle.
    surfaces = {}
    for face in faces:
        if all(vertices[i][2] >= 0 for i in face):
            continue
        river = valley.river and (not valley.lake or vertices[face[0]][1] < 91)
        subject = "river" if river else "lake"
        if subject not in surfaces:
            surfaces[subject] = ({}, [])
        indices, triangles = surfaces[subject]
        triangles.append(tuple(indices.setdefault(i, len(indices)) for i in face))
    materials = {}
    for subject, (indices, triangles) in surfaces.items():
        name = "Hero.River" if subject == "river" else "Hero.Lake"
        tint = valley.pigment(subject)
        if tint not in materials:
            materials[tint] = _water_material(scene, valley, tint)
        points = [(vertices[i][0], vertices[i][1], 0.0) for i in indices]
        mesh = _mesh(name, points, triangles, [materials[tint]])
        depth = mesh.attributes.new("Water depth", "FLOAT", "POINT")
        depth.data.foreach_set("value", [-vertices[i][2] for i in indices])
        _place(scene, name, mesh)


# Scene-linear tints for aerial perspective, keyed to the four sky conditions.
_AIR = {
    "daylight": (0.32, 0.42, 0.57),
    "sunset": (0.36, 0.195, 0.215),
    "overcast": (0.73, 0.80, 0.87),
    "moonlight": (0.037, 0.069, 0.155),
}

# Seasonal accents in the meadow and on the tips of the foliage.
_HEATH = {
    "default": (0.29, 0.235, 0.079),
    "amber": (0.47, 0.224, 0.043),
    "blue": (0.082, 0.18, 0.205),
    "green": (0.145, 0.26, 0.053),
    "red": (0.38, 0.081, 0.027),
    "white": (0.57, 0.51, 0.36),
    "black": (0.061, 0.054, 0.046),
}


class _Surface:
    """Build editable Cycles materials. Texture frequencies are in world space."""

    def __init__(self, name, color, roughness):
        self.mat = bpy.data.materials.new(name)
        self.mat.diffuse_color = (*color, 1)
        self.mat.use_nodes = True
        self.tree = self.mat.node_tree
        self.shader = self.tree.nodes["Principled BSDF"]
        self.shader.inputs["Roughness"].default_value = roughness
        self.shader.inputs["Base Color"].default_value = (*color, 1)
        self.geometry = self.node("NewGeometry")

    def node(self, kind):
        return self.tree.nodes.new("ShaderNode" + kind)

    def feed(self, socket, value):
        if isinstance(value, (int, float, tuple)):
            socket.default_value = value
        else:
            self.tree.links.new(value, socket)

    def xyz(self, source):
        node = self.node("SeparateXYZ")
        self.feed(node.inputs[0], self.geometry.outputs[source])
        return node.outputs

    def math(self, op, a, b):
        node = self.node("Math")
        node.operation = op
        self.feed(node.inputs[0], a)
        self.feed(node.inputs[1], b)
        return node.outputs[0]

    def remap(self, value, start, end, low=0.0, high=1.0):
        node = self.node("MapRange")
        node.clamp = True
        for i, arg in enumerate((value, start, end, low, high)):
            self.feed(node.inputs[i], arg)
        return node.outputs[0]

    def mix(self, factor, a, b):
        node = self.node("MixRGB")
        for i, arg in enumerate((factor, a, b)):
            self.feed(node.inputs[i], arg)
        return node.outputs[0]

    def ramp(self, value, *stops):
        node = self.node("ValToRGB")
        self.feed(node.inputs[0], value)
        ramp = node.color_ramp
        ramp.elements.remove(ramp.elements[1])
        for i, (position, color) in enumerate(stops):
            element = ramp.elements.new(position) if i else ramp.elements[0]
            element.position = position
            element.color = (*color, 1)
        return node.outputs[0]

    def texture(self, scale, detail, stretch=None, motion=None):
        pos = self.geometry.outputs["Position"]
        if stretch:
            node = self.node("VectorMath")
            node.operation = "MULTIPLY"
            self.feed(node.inputs[0], pos)
            self.feed(node.inputs[1], stretch)
            pos = node.outputs[0]
        node = self.node("TexNoise")
        self.feed(node.inputs["Vector"], pos)
        node.inputs["Scale"].default_value = scale
        node.inputs["Detail"].default_value = detail
        node.inputs["Roughness"].default_value = 0.6
        if motion:
            # Evolve the wavelets in place without sliding the reflected
            # landscape, changing the timeline or tying wind to camera speed.
            scene, rate = motion
            node.noise_dimensions = "4D"
            w = node.inputs["W"]
            for frame in (scene.frame_start, scene.frame_end):
                w.default_value = rate * (frame - scene.frame_start) / scene.render.fps
                w.keyframe_insert("default_value", frame=frame)
        return node.outputs["Fac"]

    def bump(self, height, strength, distance):
        node = self.node("Bump")
        self.feed(node.inputs["Height"], height)
        self.feed(node.inputs["Strength"], strength)
        self.feed(node.inputs["Distance"], distance)
        self.feed(self.shader.inputs["Normal"], node.outputs[0])

    def finish(self, color, light=None, haze_limit=0.88):
        self.feed(self.shader.inputs["Base Color"], color)
        output = self.tree.nodes["Material Output"]
        if light:
            # A single-scattering approximation on distant surfaces keeps
            # the air out of the volume integrator on low-sample previews.
            distance = self.node("CameraData").outputs["View Distance"]
            haze = self.remap(distance, 41, 730, 0, haze_limit)
            air = self.node("Emission")
            air.inputs["Color"].default_value = (*_AIR[light], 1)
            mix = self.node("MixShader")
            self.feed(mix.inputs[0], haze)
            self.feed(mix.inputs[1], self.shader.outputs[0])
            self.feed(mix.inputs[2], air.outputs[0])
            self.feed(output.inputs["Surface"], mix.outputs[0])
            self.mat.cycles.emission_sampling = "NONE"

        # Arrange nodes by dependency depth for editing in the saved shot.
        levels = {}
        pending = [(output, 0)]
        while pending:
            node, level = pending.pop()
            if levels.get(node, -1) < level:
                levels[node] = level
                pending.extend((link.from_node, level + 1) for s in node.inputs for link in s.links)
        offsets = {}
        for node, column in levels.items():
            node.location = (-330 * column, offsets.get(column, 0))
            offsets[column] = node.location.y - (720 if node == self.shader else 470)
        return self.mat


def _shade(color, scale):
    return tuple(c * scale for c in color)


def _terrain_material(plan, valley, *, upland):
    if valley.bare and not upland:
        # Let shadows read against a continuous bed of earth and needles.
        s = _Surface("Forest floor" if valley.forest else "Earth", (0.20, 0.125, 0.063), 0.86)
        grain = s.texture(6.5, 3)
        soil = s.ramp(
            s.math("ADD", s.texture(0.95, 4), s.math("MULTIPLY", grain, 0.36)),
            (0.41, (0.057, 0.031, 0.018)),
            (0.68, (0.20, 0.125, 0.063)),
            (0.91, (0.34, 0.26, 0.15)),
        )
        s.bump(grain, 0.33, 0.035)
        return s.finish(soil, plan["light"])

    s = _Surface("Schist and névé" if upland else "Shingle and heath", (0.14, 0.15, 0.08), 0.83)
    position = s.xyz("Position")
    z, up = position["Z"], s.xyz("Normal")["Z"]
    patch = s.texture(0.053 if upland else 0.125, 5)
    beds = s.texture(0.27 if upland else 0.95, 4, stretch=(0.71, 0.6, 2.6))
    chips = s.texture(1.15 if upland else 6.5, 3)
    flecks = s.math("ADD", beds, s.math("MULTIPLY", chips, 0.36))
    rock = s.ramp(
        flecks,
        (0.41, (0.032, 0.035, 0.042)),
        (0.60, (0.102, 0.108, 0.119)),
        (0.72, (0.21, 0.196, 0.165)),
        (0.84, (0.35, 0.345, 0.31)),
        (0.93, (0.19, 0.185, 0.165)),
    )
    meadow = s.ramp(
        s.math("ADD", patch, s.math("MULTIPLY", chips, 0.32)),
        (0.41, (0.028, 0.046, 0.021)),
        (0.58, (0.086, 0.116, 0.036)),
        (0.69, (0.16, 0.171, 0.057)),
        (0.79, _HEATH[plan["hue"]]),
        (0.97, (0.39, 0.319, 0.166)),
    )
    exposure = s.math("ADD", up, s.math("MULTIPLY", beds, 0.39))
    cover = s.remap(exposure, 0.935, 1.127)
    if upland and valley.mountain:
        # Subtract the rise of the distant cirque from the snow line. Slope
        # and broken bedding carry tongues of snow down sheltered couloirs.
        altitude = s.math("SUBTRACT", z, s.math("MULTIPLY", position["Y"], 0.084))
        datum = valley.range_eye
        cover = s.math("MULTIPLY", cover, s.remap(altitude, datum + 6, datum - 8))
        stone = s.mix(cover, rock, meadow)
        drift = s.math("ADD", s.math("MULTIPLY", patch, 33), s.math("MULTIPLY", flecks, 19))
        field = s.math("ADD", altitude, s.math("ADD", drift, s.math("MULTIPLY", up, 26)))
        line = datum + 56
        snow = s.math("MULTIPLY", s.remap(field, line, line + 2.8), s.remap(exposure, 0.69, 0.97))
        ice = s.ramp(beds, (0.22, (0.49, 0.61, 0.73)), (0.73, (0.91, 0.95, 0.99)))
        base = s.mix(snow, stone, ice)
        s.bump(flecks, s.remap(snow, 0, 1, 0.57, 0.11), 0.46)
        tint = valley.pigment("mountain")
        if tint is not None:
            # Preserve the relative brightness of rock, meadow and snow.
            base = s.ramp(base, (0, _shade(tint, 0.34)), (1, tint))
            return s.finish(base, plan["light"], haze_limit=0.24)
    else:
        if valley.wet and not upland:
            edge = s.math("ADD", z, s.math("MULTIPLY", beds, 0.95))
            cover = s.math("MULTIPLY", cover, s.remap(edge, 0.74, 1.48))
            rock = s.mix(s.remap(z, 0, 0.32), (0.043, 0.047, 0.039, 1), rock)
        base = s.mix(cover, rock, meadow)
        s.bump(chips, 0.43, 0.23 if upland else 0.069)
    return s.finish(base, plan["light"])


def _water_material(scene, valley, tint=None):
    s = _Surface("Glacial water", tint or (0.029, 0.106, 0.115), 0.065)
    s.shader.inputs["IOR"].default_value = 1.333
    depth = s.node("Attribute")
    depth.attribute_name = "Water depth"
    bed = depth.outputs["Fac"]
    if tint is not None or valley.still:
        # A dark neutral bed leaves the hue to the reflected environment.
        # Explicit pigments affect the submerged layer, never the reflection.
        shallow = tint or (0.085, 0.077, 0.061)
        deep = _shade(tint, 0.26) if tint else (0.006, 0.009, 0.012)
        color = s.ramp(s.remap(bed, 0, 3.5), (0, shallow), (1, deep))
        if valley.still:
            # Return before creating wave, foam, normal or animation nodes.
            s.shader.inputs["Roughness"].default_value = 0.008
            s.shader.inputs["Specular IOR Level"].default_value = 0.85
            return s.finish(color)
    flow = 1.0 if valley.river else 0.0
    if valley.river and valley.lake:
        flow = s.remap(s.xyz("Position")["Y"], 116, 89)
    # The same dielectric interface continues through the river mouth.
    # Small, wind-aligned capillary waves sit on a longer crossing swell.
    swell = s.texture(0.63, 2, (0.71, 1.75, 1), (scene, 0.16))
    ripple = s.texture(2.1, 2, (0.95, 2.74, 1), (scene, 0.73))
    waves = s.math("ADD", swell, s.math("MULTIPLY", ripple, 0.32))
    s.bump(waves, s.remap(flow, 0, 1, 0.27, 0.69), 0.049)
    s.feed(s.shader.inputs["Roughness"], s.remap(flow, 0, 1, 0.047, 0.115))
    if tint is None:
        color = s.ramp(
            s.remap(bed, 0, 4.6),
            (0, (0.133, 0.137, 0.092)),
            (0.085, (0.076, 0.164, 0.13)),
            (0.32, (0.022, 0.109, 0.106)),
            (1, (0.006, 0.035, 0.051)),
        )
    if valley.river:
        shallows = s.math("MULTIPLY", flow, s.remap(bed, 0.8, 0.04))
        flecks = s.remap(waves, 0.76, 0.95)
        color = s.mix(s.math("MULTIPLY", shallows, flecks), color, (0.57, 0.67, 0.65, 1))
    return s.finish(color)


def _foliage(plan, valley):
    bark = _Surface("Fissured bark", (0.095, 0.052, 0.029), 0.88)
    grain = bark.texture(4, 2, stretch=(2.3, 2.3, 0.5))
    colors = bark.ramp(grain, (0.29, (0.028, 0.019, 0.013)), (0.72, (0.16, 0.099, 0.055)))
    materials = [bark.finish(colors, plan["light"])]
    tint = valley.pigment("forest")
    # Separate values for the shaded inner crown, old needles and new growth.
    for name, dark, light in (
        ("Heart", (0.009, 0.021, 0.016), (0.042, 0.084, 0.047)),
        ("Bough", (0.014, 0.047, 0.037), (0.108, 0.154, 0.054)),
        ("Flush", (0.039, 0.083, 0.032), _HEATH[plan["hue"]]),
    ):
        if tint is not None:
            gain = {"Heart": 0.33, "Bough": 0.67, "Flush": 1.0}[name]
            dark, light = _shade(tint, gain * 0.23), _shade(tint, gain)
        s = _Surface(f"Spruce · {name}", dark, 0.77)
        s.shader.inputs["Specular IOR Level"].default_value = 0.22
        variation = s.math("MULTIPLY", s.node("ObjectInfo").outputs["Random"], 0.23)
        tips = s.math("ADD", variation, s.texture(2.3, 2))
        materials.append(s.finish(s.ramp(tips, (0.37, dark), (0.93, light)), plan["light"]))
    return materials


def _spruce(rng, materials, tier, *, mature=False):
    """One metre tall prototype. Tier zero retains the individual side shoots."""
    vertices, faces, slots = [], [], []
    radius = rng.uniform(0.128, 0.193)
    # Crowns recede as the stand closes. Expose the lower bole to side light.
    skirt = rng.uniform(0.35, 0.51) if mature else rng.uniform(0.115, 0.27)
    lean = rng.uniform(-0.031, 0.031)

    def trunk(z):
        return lean * z * z, 0.009 * sin(5 * z), z

    sides = (12 if mature else 7) if tier == 0 else 5
    for level, (z, r) in enumerate(((-0.09, 0.024), (0.045, 0.013), (0.42, 0.009), (1, 0.001))):
        x, y, _ = trunk(z)
        for i in range(sides):
            a = tau * i / sides
            k = len(vertices)
            vertices.append((x + r * cos(a), y + r * sin(a), z))
            if level:
                j = k + 1 if i + 1 < sides else k + 1 - sides
                faces.append((k - sides, j - sides, j, k))
                slots.append(0)

    def spray(start, end, width, drop, slot):
        # Fold the spray around its midrib. Staggered shoulders give an
        # irregular silhouette from above as well as in the reflection.
        x, y, z = start
        dx, dy, dz = end[0] - x, end[1] - y, end[2] - z
        scale = width / hypot(dx, dy)
        k = len(vertices)
        vertices.extend((start, end))
        for side, rise in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            t = rng.uniform(0.30, 0.66)
            vertices.append(
                (
                    x + t * dx - side * dy * scale,
                    y + t * dy + side * dx * scale,
                    z + t * dz - drop + rise * width * rng.uniform(0.71, 1.38),
                )
            )
        for i in range(4):
            b, c = k + 2 + i, k + 2 + (i + 1) % 4
            faces.extend(((k, c, b), (k + 1, b, c)))
        slots.extend([slot] * 8)

    # Sparse dead limbs below the first live whorls.
    if tier == 0:
        for _ in range(12):
            a = rng.random() * tau
            x, y, z = trunk(rng.uniform(0.07, skirt))
            length = rng.uniform(0.026, 0.073)
            tip = (x + length * cos(a), y + length * sin(a), z - length * rng.random())
            spray((x, y, z), tip, 0.002, 0.004, 0)

    count = (94, 74, 54)[tier]
    phase = rng.random() * tau
    for i in range(count):
        u = (i + rng.random() * 0.83) / count
        a = phase + i * 2.39996 + rng.uniform(-0.46, 0.46)
        x, y, z = trunk(skirt + u * (1 - skirt))
        length = radius * (1 - u) ** 0.72 * rng.uniform(0.72, 1.18)
        dx, dy = cos(a) * length, sin(a) * length
        rise = length * (0.54 * u + rng.uniform(-0.26, 0.065))
        sag = length * (0.23 - 0.15 * u)
        tip = x + dx, y + dy, z + rise
        # A central bough and a fan of pendent secondary branchlets. At
        # distance broaden the bough to conserve its projected leaf area.
        width = length * (0.079, 0.158, 0.295)[tier] + 0.003
        spray((x, y, z), tip, width, sag, 1 if tier == 0 or rng.random() < 0.46 else 2)
        shoots = (14, 4, 0)[tier]
        for j in range(shoots):
            t = 0.12 + 0.83 * (j + rng.random()) / shoots
            start = (x + t * dx, y + t * dy, z + t * rise - 4 * t * (1 - t) * sag)
            reach = rng.uniform(0.15, 0.34) * (1.22 - 0.52 * t)
            side = reach * (-1 if j % 2 else 1) * rng.uniform(0.57, 1.17)
            end = (
                start[0] + dx * reach - dy * side,
                start[1] + dy * reach + dx * side,
                start[2] + length * (0.25 * u + rng.uniform(-0.32, 0.09)),
            )
            slot = 3 if rng.random() < 0.075 + 0.21 * u else (1 if t < 0.35 else 2)
            spray(start, end, width * rng.uniform(0.57, 0.98), length * 0.039, slot)
    return _mesh(f"Spruce · LOD {tier}", vertices, faces, materials, slots)


def _grove(valley, rng):
    """Stagger tall pines around a walkable opening, including off-axis casters."""
    for row in range(9):
        y = 8 + row * 4.8
        spacing = 4.8
        offset = 0.5 if row == 0 else rng.random()
        extent = int((0.7 * y + 9) / spacing)
        for i in range(-extent, extent):
            px = (i + offset + rng.uniform(-0.16, 0.16)) * spacing
            py = y + rng.uniform(-1.3, 1.3)
            if valley.mountain and abs(px) < 0.21 * py:
                continue
            if row > 1 and rng.random() < 0.21:
                continue
            yield (px, py, valley.ground(px, py)), rng.uniform(13.0, 20.0)


def _stands(valley, rng):
    """Jittered stands with glades, a riparian setback and a diffuse tree line."""
    # The lake's rocky points are narrow enough to fall between rows in
    # the scatter. Give each its own shore pine, with room for the crown.
    sentinels = []
    if valley.lake and not valley.river:
        for x, y in ((18.3 * valley.hand, valley.cape_y), (-28.6 * valley.hand, 87.0)):
            z = valley.ground(x, y)
            sentinels.append((x, y))
            yield (x, y, z), rng.uniform(10.2, 13.5)

    y = 32.0 if valley.river else 21.0
    if valley.grove:
        yield from _grove(valley, rng)
        y = 52.0
    while y < 297:
        spacing = 4.4 + 0.008 * y
        limit = 0.62 * y + abs(y - valley.focus) * 0.51 + 6
        x = -limit + rng.random() * spacing
        while x < limit:
            px, py = x + rng.uniform(-0.36, 0.36) * spacing, y + rng.uniform(-1.9, 1.9)
            x += spacing
            grove = noise((px / 26, py / 29, valley.slice + 29))
            density = (0.79 + grove * 0.8) * _smooth(297, 225, py)
            if rng.random() > density:
                continue
            z = valley.ground(px, py)
            if z < 0.49 or any(hypot(px - sx, py - sy) < 4 for sx, sy in sentinels):
                continue
            # A foreground break in the canopy keeps the channel and the
            # principal peak visible. Let farther stands close the clearing.
            opening = abs(px - 0.073 * py * sin(py / 22))
            clearance = (0.245 * py + 2.1) * _smooth(127, 63, py)
            if opening < clearance and rng.random() < (0.98 if valley.wet else 0.91):
                continue
            height = (rng.uniform(7.2, 16.1) + 3.1 * grove) * (1 - 0.29 * _smooth(173, 290, py))
            if py < 112:
                cap = valley.range_eye + 0.151 * py - z
                if opening < clearance:
                    cap = min(cap, 0.46 * height)
                height = min(height, cap)
            if height > 2.7:
                yield (px, py, z), height
        y += spacing


def _forest(scene, plan, valley):
    rng = Random(valley.seed + 201)
    materials = _foliage(plan, valley)
    prototypes = [
        [_spruce(rng, materials, tier, mature=valley.grove) for _ in range(4)] for tier in range(3)
    ]
    # The nearest trees are individually editable linked meshes. Put distant
    # stands on vertex instancers by size and habit to bound the object count
    # without realizing thousands of copies of the crown geometry.
    sites = list(_stands(valley, rng))
    # Pick a few prominent specimen trees on each side of the sight line.
    # Background stands need no individual per-frame bounds measurements.
    primary = set()
    for side in (-1, 1):
        candidates = []
        for (x, y, z), h in sites:
            if y < 90 and side * x > 0:
                distance = hypot(x - side * 0.32 * y, 0.46 * (y - valley.focus))
                candidates.append((distance - 0.38 * h, (x, y, z)))
        primary.update(point for _, point in sorted(candidates)[:4])

    stands = {}
    for point, height in sites:
        y = point[1]
        variant = rng.randrange(4)
        if y < 90:
            name = "Hero.Forest.Spruce" if point in primary else "Spruce"
            tree = _place(scene, name, prototypes[0][variant])
            tree.location = point
            tree.rotation_euler = (
                rng.uniform(-0.042, 0.042),
                rng.uniform(-0.04, 0.04),
                rng.random() * tau,
            )
            width = height * rng.uniform(0.81, 1.16)
            tree.scale = (width, width, height)
        else:
            tier = 1 if y < 163 else 2
            stands.setdefault((tier, variant, 2 * round(height / 2)), []).append(point)

    for (tier, variant, height), points in stands.items():
        locations = _mesh("Tree positions", points, [], [], smooth=False)
        stand = _place(scene, "Treeline", locations)
        stand.instance_type = "VERTS"
        stand.show_instancer_for_render = False
        stand.show_instancer_for_viewport = False
        tree = _place(scene, "Distant spruce", prototypes[tier][variant])
        tree.parent = stand
        tree.scale = (height, height, height)
        tree.rotation_euler.z = rng.random() * tau


def _stone(rng, vertices, faces, center, size):
    """Embed a split, weathered stone with a tilted, chipped upper face."""
    x, y, z = center
    angle = rng.random() * tau
    dx, dy = cos(angle) * size, sin(angle) * size
    aspect = rng.uniform(0.52, 0.94)
    tilt = rng.uniform(-0.28, 0.28)
    height = rng.uniform(0.48, 1.04) * size
    sides = rng.randint(5, 8)
    profile = []
    for i in range(sides):
        a = (i + rng.uniform(-0.23, 0.23)) * tau / sides
        r = rng.uniform(0.76, 1.1)
        profile.append((r * cos(a), r * sin(a) * aspect))
    for level, (radius, h) in enumerate(((0.76, -0.9), (1, 0.16), (0.79, 0.78), (0.49, 0.97))):
        for i, (u, v) in enumerate(profile):
            r = radius * rng.uniform(0.88, 1.12)
            k = len(vertices)
            vertices.append(
                (
                    x + r * (u * dx - v * dy),
                    y + r * (u * dy + v * dx),
                    z + height * (h + tilt * u + rng.uniform(-0.087, 0.087)),
                )
            )
            if level:
                j = k + 1 if i + 1 < sides else k + 1 - sides
                faces.append((k - sides, j - sides, j, k))
    faces.append(tuple(range(len(vertices) - sides, len(vertices))))


def _tuft(rng, vertices, faces, center, size):
    x, y, z = center
    for _ in range(rng.randint(6, 11)):
        a = rng.random() * tau
        dx, dy = cos(a), sin(a)
        h = size * rng.uniform(0.58, 1.23)
        spread = size * rng.uniform(0.12, 0.49)
        w = size * rng.uniform(0.018, 0.046)
        px, py = x + dx * spread * 0.32, y + dy * spread * 0.32
        k = len(vertices)
        vertices.extend(
            (
                (px - dy * w, py + dx * w, z - 0.12 * size),
                (px + dy * w, py - dx * w, z - 0.12 * size),
                (px + dx * spread + 0.29 * h, py + dy * spread, z + h),
            )
        )
        faces.append((k, k + 1, k + 2))


def _ground_cover(scene, plan, valley, vertices, faces):
    rng = Random(valley.seed + 301)
    stones, facets, sedge, blades = [], [], [], []
    near = 4 if valley.grove else 14
    # Use triangle centroids rather than re-sampling the continuous height
    # function. This puts even the smallest tufts on the rendered surface.
    for i, j, k in faces:
        a, b, c = vertices[i], vertices[j], vertices[k]
        x = (a[0] + b[0] + c[0]) / 3
        y = (a[1] + b[1] + c[1]) / 3
        if y < near or y > 159 or abs(x) > 0.6 * y + 0.48 * abs(y - valley.focus):
            continue
        z = (a[2] + b[2] + c[2]) / 3
        if z < -0.52:
            continue
        bank = valley.wet and z < 0.8
        clump = noise((x / 6, y / 8, valley.slice + 37))
        if rng.random() < (0.23 if bank else 0.019) * (1 + 2.4 * clump):
            size = 0.07 + rng.random() ** 4 * (0.95 if bank else 1.42)
            if valley.close and y < 24:
                size *= 0.22
            if z > -size * 0.55:
                _stone(rng, stones, facets, (x, y, z), size)
        elif y < 107 and (valley.grove or z > 0.36) and rng.random() < 0.18 - clump * 0.49:
            size = rng.uniform(0.16, 0.62)
            _tuft(rng, sedge, blades, (x, y, z), size * 0.45 if valley.grove else size)

    if facets:
        s = _Surface("Mica and feldspar", (0.16, 0.14, 0.12), 0.75)
        veins = s.texture(1.27, 4, stretch=(1.0, 0.82, 3.4))
        tone = s.ramp(
            veins,
            (0.25, (0.051, 0.048, 0.044)),
            (0.54, (0.17, 0.163, 0.154)),
            (0.73, (0.33, 0.31, 0.25)),
            (0.78, (0.48, 0.46, 0.41)),
        )
        if valley.wet:
            dry = s.remap(s.xyz("Position")["Z"], 0.02, 0.21)
            tone = s.mix(dry, (0.045, 0.052, 0.046, 1), tone)
            s.feed(s.shader.inputs["Roughness"], s.remap(dry, 0, 1, 0.24, 0.81))
        s.bump(s.texture(12, 3), 0.42, 0.034)
        _place(scene, "Erratics", _mesh("Talus", stones, facets, [s.finish(tone)]))
    if blades:
        s = _Surface("Meadow fescue", (0.18, 0.19, 0.05), 0.87)
        tone = s.ramp(
            s.texture(0.45, 3),
            (0.28, (0.045, 0.084, 0.018)),
            (0.58, _HEATH[plan["hue"]]),
            (0.79, (0.39, 0.34, 0.122)),
        )
        _place(scene, "Swards", _mesh("Sedge", sedge, blades, [s.finish(tone)], smooth=False))


def build(scene, plan):
    """Populate a validated landscape shot. The caller owns lighting and camera motion."""
    valley = _Valley(plan)
    upland = _terrain_material(plan, valley, upland=True)
    _range(scene, valley, upland, distant=True)
    _range(scene, valley, upland, distant=False)

    near = -12 if valley.close else 3
    vertices, faces = _grid(
        Random(valley.seed), valley.ground, near, 340, 304, 298, perspective=True
    )
    ground = _terrain_material(plan, valley, upland=False)
    _place(scene, "Ground", _mesh("Valley floor", vertices, faces, [ground]))
    if valley.wet:
        _water(scene, valley, vertices, faces)
    if not valley.bare:
        _ground_cover(scene, plan, valley, vertices, faces)
    if valley.forest:
        _forest(scene, plan, valley)
    return valley.camera()
