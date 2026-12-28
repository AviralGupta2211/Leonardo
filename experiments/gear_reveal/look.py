"""Procedural metals, studio light and world for the gear reveal."""


def _nodes(material):
    material.use_nodes = True
    tree = material.node_tree
    return tree.nodes, tree.links.new, tree.nodes["Principled BSDF"]


def _math(nodes, link, op, a, b=None, c=None):
    node = nodes.new("ShaderNodeMath")
    node.operation = op
    for i, v in enumerate((a, b, c)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            node.inputs[i].default_value = v
        else:
            link(v, node.inputs[i])
    return node.outputs[0]


def _noise(nodes, link, vector, scale, detail=3.0, dims="3D", rough=0.55):
    node = nodes.new("ShaderNodeTexNoise")
    node.noise_dimensions = dims
    node.inputs["Scale"].default_value = scale
    node.inputs["Detail"].default_value = detail
    node.inputs["Roughness"].default_value = rough
    link(vector, node.inputs["W" if dims == "1D" else "Vector"])
    return node.outputs["Fac"]


def _tint(nodes, link, shader, color, shade):
    """Darken the base color by a texture. The denoiser sees color, so the texture survives."""
    tone = nodes.new("ShaderNodeMix")
    tone.data_type, tone.blend_type = "RGBA", "MULTIPLY"
    tone.inputs[0].default_value = 1.0
    tone.inputs[6].default_value = (*color, 1)
    link(shade, tone.inputs[7])
    link(tone.outputs[2], shader.inputs["Base Color"])


def metal(
    name,
    color,
    rough,
    *,
    metallic=1.0,
    lay=None,
    stretch=0.0,
    groove=0.0,
    wear=0.07,
    film=0.0,
    feed=105,
    grime=1.1,
):
    """Lay is the tool direction: turned, ground (along Z), brushed (along X) or None.

    Stretch lengthens highlights across the tool marks. Groove tilts the surface by
    those marks. Wear varies the polish in soft patches, as handling does. Feed is the
    number of marks per scene unit. Grime is how much darker the deep marks are.
    """
    import bpy

    material = bpy.data.materials.new(name)
    nodes, link, shader = _nodes(material)
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    material.diffuse_color = (*color, 1)
    place = nodes.new("ShaderNodeTexCoord").outputs["Object"]
    split = nodes.new("ShaderNodeSeparateXYZ")
    link(place, split.inputs[0])
    x, y, z = split.outputs
    patches = _noise(nodes, link, place, 7, 1.5)
    polish = _math(nodes, link, "MULTIPLY_ADD", patches, 2 * wear, rough - wear)
    if lay:
        if lay == "turned":
            r2 = _math(
                nodes,
                link,
                "ADD",
                _math(nodes, link, "MULTIPLY", x, x),
                _math(nodes, link, "MULTIPLY", y, y),
            )
            across = _math(
                nodes,
                link,
                "ADD",
                _math(nodes, link, "SQRT", r2),
                _math(nodes, link, "MULTIPLY", z, 0.83),
            )
        elif lay == "brushed":
            across = _math(nodes, link, "ADD", y, z)
        else:
            across = z
        coarse = _noise(nodes, link, across, feed, 1, "1D", 0.7)
        fine = _noise(nodes, link, across, 4 * feed, 0, "1D")
        # From far away the fine marks are thinner than a pixel. Fade them to their mean.
        near = nodes.new("ShaderNodeMapRange")
        for i, v in zip(range(1, 5), (1.5, 3.2, 0.35, 0.0)):
            near.inputs[i].default_value = v
        link(nodes.new("ShaderNodeCameraData").outputs["View Distance"], near.inputs[0])
        fine = _math(
            nodes, link, "MULTIPLY", _math(nodes, link, "SUBTRACT", fine, 0.5), near.outputs[0]
        )
        lines = _math(
            nodes, link, "ADD", _math(nodes, link, "MULTIPLY_ADD", coarse, 0.65, 0.175), fine
        )
        polish = _math(
            nodes, link, "ADD", polish, _math(nodes, link, "MULTIPLY_ADD", lines, 0.14, -0.07)
        )
        # Tool marks also hold a little grime.
        shade = _math(nodes, link, "MULTIPLY_ADD", lines, grime, 1 - 0.527 * grime)
        _tint(nodes, link, shader, color, _math(nodes, link, "MINIMUM", shade, 1.12))
        if groove:
            bump = nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = 1.0
            bump.inputs["Distance"].default_value = groove
            link(lines, bump.inputs["Height"])
            link(bump.outputs[0], shader.inputs["Normal"])
        if stretch:
            tangent = nodes.new("ShaderNodeTangent")
            tangent.direction_type = "RADIAL"
            tangent.axis = {"turned": "Z", "ground": "X", "brushed": "Y"}[lay]
            link(tangent.outputs[0], shader.inputs["Tangent"])
            shader.inputs["Anisotropic"].default_value = stretch
            shader.inputs["Anisotropic Rotation"].default_value = 0.25 if lay == "turned" else 0.0
    elif groove:
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Distance"].default_value = groove
        link(_noise(nodes, link, place, 170, 0.5), bump.inputs["Height"])
        link(bump.outputs[0], shader.inputs["Normal"])
    clamp = _math(nodes, link, "MAXIMUM", polish, 0.06)
    link(clamp, shader.inputs["Roughness"])
    if film:
        # A thin wipe of oil, heavier where the patches are smoother.
        shader.inputs["Coat Roughness"].default_value = 0.08
        shader.inputs["Coat IOR"].default_value = 1.46
        link(_math(nodes, link, "MULTIPLY", patches, film), shader.inputs["Coat Weight"])
    return material


def glass(name, ior=1.5):
    """A thin clear pane. Both faces mirror a little, more at a flat angle, the rest goes through."""
    import bpy

    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes, link = material.node_tree.nodes, material.node_tree.links.new
    nodes.clear()
    # Blender turns the ratio around behind the surface, which a thin pane does not do.
    behind = nodes.new("ShaderNodeNewGeometry").outputs["Backfacing"]
    fresnel = nodes.new("ShaderNodeFresnel")
    link(_math(nodes, link, "MULTIPLY_ADD", behind, 1 / ior - ior, ior), fresnel.inputs["IOR"])
    mirror = nodes.new("ShaderNodeBsdfGlossy")
    mirror.inputs["Roughness"].default_value = 0.03
    mix = nodes.new("ShaderNodeMixShader")
    link(
        _math(nodes, link, "MINIMUM", _math(nodes, link, "MULTIPLY", fresnel.outputs[0], 1.9), 1),
        mix.inputs[0],
    )
    link(nodes.new("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[1])
    link(mirror.outputs[0], mix.inputs[2])
    link(mix.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    return material


def finishes(metals):
    """Material tables by finish name: shared parts, then one set per wheel."""
    steel = metals["driver"]["face"]
    shared = {
        "land": metal("Polished edge", (0.74, 0.75, 0.76), 0.15, wear=0.03),
        "bore": metal("Honed bore", (0.45, 0.47, 0.50), 0.22, lay="turned", stretch=0.5),
        "groove": metal("Tool relief", (0.20, 0.21, 0.23), 0.40, lay="turned"),
        "post": metal(
            "Ground shaft", (0.62, 0.63, 0.65), 0.17, lay="ground", groove=0.0001, wear=0.03
        ),
        "dark": metal("Black oxide", (0.030, 0.033, 0.038), 0.34, metallic=0.85, groove=0.0006),
        "milled": metal("Milled steel", (0.42, 0.44, 0.47), 0.27),
        "brushed": metal("Brushed steel", steel, 0.27, lay="brushed", stretch=0.6, groove=0.0003),
        "brass": metal(
            "Turned brass", (0.80, 0.52, 0.20), 0.20, lay="turned", stretch=0.5, groove=0.0002
        ),
        "knurl": metal("Knurled ring", (0.12, 0.125, 0.135), 0.30, metallic=0.95),
        "dial": metal("Dial enamel", (0.012, 0.013, 0.016), 0.36, metallic=0.0, wear=0.02),
        "mark": metal("Ivory marking", (0.72, 0.68, 0.58), 0.45, metallic=0.0, wear=0.0),
        "etch": metal("Laser etching", (0.035, 0.036, 0.040), 0.55, metallic=0.3, wear=0.0),
    }
    ruby = metal("Ruby", (0.55, 0.012, 0.022), 0.06, metallic=0.0, wear=0.0)
    shader = ruby.node_tree.nodes["Principled BSDF"]
    shader.inputs["Coat Weight"].default_value = 1.0
    shader.inputs["Coat Roughness"].default_value = 0.02
    shared["ruby"] = ruby
    shared["glass"] = glass("Dial glass")

    def wheel(label, table):
        """Three colors. Feed, grime, stretch and polish are optional, see metal()."""
        marks = {k: table[k] for k in ("feed", "grime") if k in table}
        turned = marks | {"lay": "turned", "stretch": table.get("stretch", 0.85), "film": 0.25}
        ground = marks | {"lay": "ground"}
        shine = table.get("polish", 0.0)
        return shared | {
            "face": metal(
                label + " turned face", table["face"], 0.20 - shine, groove=0.00035, **turned
            ),
            "web": metal(label + " web", table["web"], 0.23 - shine / 2, groove=0.0004, **turned),
            "wall": metal(label + " milled wall", table["web"], 0.24, groove=0.0003, **ground),
            "flank": metal(
                label + " ground flank", table["flank"], 0.19, groove=0.0002, film=0.35, **ground
            ),
            "bush": shared["brass"],
        }

    sets = {name: wheel(name.title(), colors) for name, colors in metals.items()}
    sets["idler"]["bush"] = shared["face"] = sets["driver"]["face"]
    # Names used by Forge's shaft, key and retainer.
    for table in (shared, *sets.values()):
        table |= {
            "journal": shared["post"],
            "nickel": sets["driver"]["face"],
            "cut": shared["milled"],
            "lock": shared["dark"],
            "bronze": shared["brass"],
            "key": shared["milled"],
        }
    return shared, sets


def housing_materials(bpy, table):
    """Give the public Forge case a blasted, lightly handled surface on a lighter table."""
    changes = {
        "Graphite": (0.36, 0.0011),
        "Skirt": (0.36, 0.0011),
        "Land": (0.27, 0.0004),
        "Milled": (0.22, 0.0),
        "Well": (0.42, 0.0009),
        "Black oxide": (0.26, 0.0004),
        "Studio slate": (0.40, 0.0),
    }
    for finish, (rough, grain) in changes.items():
        material = bpy.data.materials.get("Case | " + finish)
        if material is None:
            continue
        nodes, link, shader = _nodes(material)
        place = nodes.new("ShaderNodeTexCoord").outputs["Object"]
        if finish == "Studio slate":
            # Worn stone: soft clouds and fine specks.
            clouds = _math(
                nodes,
                link,
                "MULTIPLY_ADD",
                _noise(nodes, link, place, 1.7, 6, rough=0.7),
                0.9,
                0.55,
            )
            specks = _math(
                nodes, link, "MULTIPLY_ADD", _noise(nodes, link, place, 60, 3), 0.5, 0.75
            )
            _tint(nodes, link, shader, table, _math(nodes, link, "MULTIPLY", clouds, specks))
        patches = _noise(nodes, link, place, 2.6 if finish == "Studio slate" else 5.0, 2, rough=0.7)
        link(
            _math(nodes, link, "MULTIPLY_ADD", patches, 0.22, rough - 0.11),
            shader.inputs["Roughness"],
        )
        if grain:
            bump = nodes.new("ShaderNodeBump")
            bump.inputs["Distance"].default_value = grain
            link(_noise(nodes, link, place, 110, 1), bump.inputs["Height"])
            link(bump.outputs[0], shader.inputs["Normal"])


def show_marks(bpy, scene):
    """Let the denoiser see the tool marks.

    Cycles describes a polished surface to the denoiser by what it mirrors. Fine marks on
    the steel then look like noise and get smeared. Here every material hands over its own
    color and normal, and the compositor denoises with those. Clear glass has neither, so
    the surface behind it counts.
    """
    guides = ("Surface color", "Surface normal")
    for name in guides:
        aov = scene.view_layers[0].aovs.add()
        aov.name, aov.type = name, "COLOR"
    for material in bpy.data.materials:
        if any(n.type == "BSDF_TRANSPARENT" for n in material.node_tree.nodes):
            continue
        nodes, link, shader = _nodes(material)
        plain = nodes.new("ShaderNodeNewGeometry").outputs["Normal"]
        for name, source in zip(guides, (shader.inputs["Base Color"], shader.inputs["Normal"])):
            out = nodes.new("ShaderNodeOutputAOV")
            out.aov_name = name
            if source.is_linked:
                link(source.links[0].from_socket, out.inputs["Color"])
            elif name == guides[0]:
                out.inputs["Color"].default_value = source.default_value
            else:
                link(plain, out.inputs["Color"])
    scene.use_nodes = True
    nodes, link = scene.node_tree.nodes, scene.node_tree.links.new
    nodes.clear()
    layers = nodes.new("CompositorNodeRLayers")
    clean = nodes.new("CompositorNodeDenoise")
    clean.prefilter, clean.use_hdr = "ACCURATE", True
    link(layers.outputs["Image"], clean.inputs["Image"])
    link(layers.outputs[guides[0]], clean.inputs["Albedo"])
    link(layers.outputs[guides[1]], clean.inputs["Normal"])
    link(clean.outputs[0], nodes.new("CompositorNodeComposite").inputs[0])


def world(bpy, scene, level):
    """A dark room with a cool ceiling glow and a low warm horizon for the metal to reflect."""
    scene.world = bpy.data.worlds.new("Workshop dusk")
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    nodes, link = tree.nodes, tree.links.new
    back = nodes["Background"]
    split = nodes.new("ShaderNodeSeparateXYZ")
    link(nodes.new("ShaderNodeTexCoord").outputs["Generated"], split.inputs[0])
    ramp = nodes.new("ShaderNodeValToRGB")
    link(_math(nodes, link, "MULTIPLY_ADD", split.outputs[2], 0.5, 0.5), ramp.inputs[0])
    stops = [
        (0.0, (0.010, 0.011, 0.014)),
        (0.50, (0.030, 0.026, 0.024)),
        (0.58, (0.014, 0.018, 0.026)),
        (0.78, (0.030, 0.042, 0.062)),
        (0.93, (0.085, 0.108, 0.145)),
        (1.0, (0.060, 0.078, 0.105)),
    ]
    band = ramp.color_ramp
    band.elements[0].position, band.elements[0].color = stops[0][0], (*stops[0][1], 1)
    band.elements[1].position, band.elements[1].color = stops[-1][0], (*stops[-1][1], 1)
    for p, rgb in stops[1:-1]:
        band.elements.new(p).color = (*rgb, 1)
    link(ramp.outputs[0], back.inputs[0])
    back.inputs[1].default_value = level


def softbox(bpy, name, at, target, power, size, color, falloff=0.35, only=None):
    """An area light whose panel fades toward its edges, as a real diffuser does.

    With "only" it lights just the parts whose names begin with that word.
    """
    from experiments.gear_studio import look_at

    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size, data.size_y = size
    data.energy, data.color = power, color
    data.use_nodes = True
    tree = data.node_tree
    nodes, link = tree.nodes, tree.links.new
    emit = nodes["Emission"]
    split = nodes.new("ShaderNodeSeparateXYZ")
    link(nodes.new("ShaderNodeNewGeometry").outputs["Parametric"], split.inputs[0])
    fades = []
    for axis in split.outputs[:2]:
        side = _math(nodes, link, "ABSOLUTE", _math(nodes, link, "MULTIPLY_ADD", axis, 2.0, -1.0))
        ease = nodes.new("ShaderNodeMapRange")
        ease.interpolation_type = "SMOOTHSTEP"
        for i, v in zip(range(1, 5), (1.0 - falloff, 1.0, 1.0, 0.0)):
            ease.inputs[i].default_value = v
        link(side, ease.inputs[0])
        fades.append(ease.outputs[0])
    link(_math(nodes, link, "MULTIPLY", *fades), emit.inputs["Strength"])
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = at
    look_at(obj, target)
    if only:
        lit = bpy.data.collections.new("Lit by " + name)
        for part in bpy.context.scene.objects:
            if part.type == "MESH" and part.name.startswith(only):
                lit.objects.link(part)
        obj.light_linking.receiver_collection = lit
    return obj
