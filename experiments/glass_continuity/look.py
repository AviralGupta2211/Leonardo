"""Glass, liquid, brushed metal, paper, stone and studio panels, all procedural."""


class Nodes:
    """Short names for building a material."""

    def __init__(self, owner, clear=True):
        owner.use_nodes = True
        self.tree = owner.node_tree
        if clear:
            self.tree.nodes.clear()

    def add(self, kind, out=0, _set=None, **inputs):
        node = self.tree.nodes.new(kind)
        for key, value in (_set or {}).items():
            setattr(node, key, value)
        for key, value in inputs.items():
            socket = node.inputs[int(key[1:]) if key[0] == "i" and key[1:].isdigit() else
                                 key.replace("_", " ")]
            self.put(value, socket)
        return node.outputs[out] if out is not None else node

    def put(self, value, socket):
        if hasattr(value, "links"):
            self.tree.links.new(value, socket)
        elif isinstance(value, (tuple, list)) and len(value) == 3 and socket.type == "RGBA":
            socket.default_value = (*value, 1)
        else:
            socket.default_value = value

    def math(self, op, a, b=0.0, c=0.0):
        return self.add("ShaderNodeMath", _set={"operation": op}, i0=a, i1=b, i2=c)

    def out(self, shader, socket="Surface", kind="ShaderNodeOutputMaterial"):
        node = next((n for n in self.tree.nodes if n.bl_idname == kind), None)
        self.tree.links.new(shader, (node or self.tree.nodes.new(kind)).inputs[socket])


def _material(name):
    import bpy

    m = bpy.data.materials.new(name)
    return m, Nodes(m)


def clear(name, ior, shade=(1, 1, 1), depth=0.0, color=(1, 1, 1), rough=0.0):
    """A clear boundary. The ratio is inside to outside, as seen from the side of the normal.

    Lamps shine through it in a straight line, tinted by shade. That replaces focused light,
    which would take far more samples. Depth above 0 lets the inside swallow light.
    """
    m, n = _material(name)
    glass = n.add("ShaderNodeBsdfGlass", IOR=ior, Roughness=rough)
    straight = n.add("ShaderNodeBsdfTransparent", Color=shade)
    path = n.add("ShaderNodeLightPath", None)
    simple = n.math("MAXIMUM", path.outputs["Is Shadow Ray"], path.outputs["Is Diffuse Ray"])
    n.out(n.add("ShaderNodeMixShader", i0=simple, i1=glass, i2=straight))
    if depth:
        n.out(n.add("ShaderNodeVolumeAbsorption", Color=color, Density=depth), "Volume")
    return m


def brushed(name, color, rough=0.24, marks=260, stretch=0.75):
    """Metal finished on a lathe: fine rings, so highlights stretch along the axis."""
    m, n = _material(name)
    place = n.add("ShaderNodeTexCoord", "Object")
    split = n.add("ShaderNodeSeparateXYZ", None, i0=place)
    x, y, z = split.outputs
    r = n.math("SQRT", n.math("ADD", n.math("MULTIPLY", x, x), n.math("MULTIPLY", y, y)))
    line = n.math("ADD", z, n.math("MULTIPLY", r, 0.83))
    fine = n.add("ShaderNodeTexNoise", _set={"noise_dimensions": "1D"}, W=line, Scale=marks,
                 Detail=1.5)
    hand = n.add("ShaderNodeTexNoise", Vector=place, Scale=6.0, Detail=2.0)
    polish = n.math("ADD", n.math("MULTIPLY_ADD", fine, 0.12, rough - 0.06),
                    n.math("MULTIPLY_ADD", hand, 0.08, -0.04))
    bump = n.add("ShaderNodeBump", Distance=0.00012, Height=fine)
    tone = n.add("ShaderNodeMix", 2, _set={"data_type": "RGBA"}, i0=fine,
                 i6=tuple(0.86 * c for c in color), i7=color)
    around = n.add("ShaderNodeTangent", _set={"direction_type": "RADIAL", "axis": "Z"})
    n.out(n.add("ShaderNodeBsdfPrincipled", Base_Color=tone, Metallic=1.0, Roughness=polish,
                Normal=bump, Anisotropic=stretch, Anisotropic_Rotation=0.25, Tangent=around))
    return m


def solid(name, color, rough, metallic=0.0, grain=0.0, scale=300, coat=0.0, through=0.0):
    m, n = _material(name)
    extra = {}
    if grain:
        place = n.add("ShaderNodeTexCoord", "Object")
        fibre = n.add("ShaderNodeTexNoise", Vector=place, Scale=scale, Detail=3.0)
        extra["Normal"] = n.add("ShaderNodeBump", Distance=grain, Height=fibre)
    if through:
        extra["Transmission_Weight"] = through
    n.out(n.add("ShaderNodeBsdfPrincipled", Base_Color=color, Metallic=metallic, Roughness=rough,
                Coat_Weight=coat, **extra))
    return m


def stone(name, color, rough):
    """A dark honed table. Soft clouds in the polish keep the reflections from looking computed."""
    m, n = _material(name)
    place = n.add("ShaderNodeTexCoord", "Object")
    cloud = n.add("ShaderNodeTexNoise", Vector=place, Scale=1.6, Detail=5.0, Roughness=0.62)
    speck = n.add("ShaderNodeTexNoise", Vector=place, Scale=46.0, Detail=2.0)
    shade = n.add("ShaderNodeMix", 2, _set={"data_type": "RGBA"},
                  i0=n.math("MULTIPLY_ADD", speck, 0.5, n.math("MULTIPLY", cloud, 0.5)),
                  i6=tuple(0.55 * c for c in color), i7=tuple(1.5 * c for c in color))
    n.out(n.add("ShaderNodeBsdfPrincipled", Base_Color=shade,
                Roughness=n.math("MULTIPLY_ADD", cloud, 0.16, rough - 0.08)))
    return m


def glow(name, spec):
    """A wall that shines softly around one point, without lighting noise."""
    m, n = _material(name)
    place = n.add("ShaderNodeNewGeometry", "Position")
    split = n.add("ShaderNodeSeparateXYZ", None, i0=place)
    (cx, cz), (sx, sz) = spec["center"], spec["size"]
    u = n.math("DIVIDE", n.math("SUBTRACT", split.outputs[0], cx), sx)
    v = n.math("DIVIDE", n.math("SUBTRACT", split.outputs[2], cz), sz)
    d = n.math("ADD", n.math("MULTIPLY", u, u), n.math("MULTIPLY", v, v))
    near = n.math("EXPONENT", n.math("MULTIPLY", d, -1.0))
    tone = n.add("ShaderNodeMix", 2, _set={"data_type": "RGBA"}, i0=near, i6=spec["outer"],
                 i7=spec["inner"])
    n.out(n.add("ShaderNodeEmission", Color=tone, Strength=spec["strength"]))
    return m


def reflector(name, spec):
    """A card that fades to nothing at its edge, so that no hard line shows in the glass."""
    m, n = _material(name)
    place = n.add("ShaderNodeTexCoord", "Object")
    split = n.add("ShaderNodeSeparateXYZ", None, i0=place)
    u, v = (n.math("MULTIPLY", s, 2.0) for s in split.outputs[:2])
    d = n.math("ADD", n.math("MULTIPLY", u, u), n.math("MULTIPLY", v, v))
    fade = n.add("ShaderNodeMapRange", _set={"interpolation_type": "SMOOTHSTEP"}, i0=d, i1=0.0,
                 i2=1.0, i3=1.0, i4=0.0)
    n.out(n.add("ShaderNodeMixShader", i0=fade, i1=n.add("ShaderNodeBsdfTransparent"),
                i2=n.add("ShaderNodeEmission", Color=spec["color"], Strength=spec["strength"])))
    return m


def mist(density, color=(1.0, 0.97, 0.93)):
    m, n = _material("Mist")
    grid = n.add("ShaderNodeVolumeInfo", "Density")
    n.out(n.add("ShaderNodeVolumeScatter", Color=color, Anisotropy=0.45,
                Density=n.math("MULTIPLY", grid, density)), "Volume")
    return m


def panel(name, at, target, power, size, color, falloff=0.45, seen=True):
    """A studio panel that fades towards its edges, as a real diffuser does."""
    import bpy
    from mathutils import Vector

    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size, data.size_y = size
    data.energy, data.color = power, color
    n = Nodes(data)
    split = n.add("ShaderNodeSeparateXYZ", None, i0=n.add("ShaderNodeNewGeometry", "Parametric"))
    fade = None
    for axis in split.outputs[:2]:
        side = n.math("ABSOLUTE", n.math("MULTIPLY_ADD", axis, 2.0, -1.0))
        ease = n.add("ShaderNodeMapRange", _set={"interpolation_type": "SMOOTHSTEP"},
                     i0=side, i1=1 - falloff, i2=1.0, i3=1.0, i4=0.0)
        fade = ease if fade is None else n.math("MULTIPLY", fade, ease)
    n.out(n.add("ShaderNodeEmission", Strength=fade), kind="ShaderNodeOutputLight")
    lamp = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(lamp)
    lamp.location = at
    lamp.rotation_euler = aim(Vector(at), Vector(target))
    lamp.visible_camera = False
    lamp.visible_glossy = lamp.visible_transmission = seen
    return lamp


def aim(at, target, near=None):
    turn = (target - at).to_track_quat("-Z", "Y")
    return turn.to_euler("XYZ", near) if near else turn.to_euler("XYZ")
