"""Static red dune for the independent crest study. Coordinates are metres, Z up.

The worker can import this file directly. The gust can sample the same surface
on the host without a scene, a random seed or Blender's Python modules.
"""

from cmath import rect
from math import cos, sin, tau


def ridge(x):
    """Return (y, z) on the sharp crest at world x."""
    y = 0.075 * sin(1.64 * x + 0.2) + 0.019 * sin(3.64 * x - 0.3) + 0.003 * sin(10.7 * x)
    z = 2.18 + 0.30 * x + 0.031 * cos(1.95 * x + 0.22)
    z += 0.010 * sin(3.47 * x - 0.55) + 0.002 * sin(8.8 * x)
    return y, z


def _drift(d):
    """Lateral bend of the ripple fronts, also used to align the mesh strips."""
    return d * (0.55 - 0.037 * d)


def _smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _ripples(x, d, fine=False):
    # Two trains of ripples turn at slightly different rates across the apron.
    # The younger, shorter fronts gain ground in streaks away from the lip.
    u = x + _drift(d)
    u += 0.058 * sin(1.6 * x + 1.25 * d) + 0.016 * sin(4.7 * x + 2.8 * d)
    u += 0.007 * sin(8.7 * x + 0.88 * d) + 0.0025 * sin(17 * x + 10 * d)
    u += 0.025 * sin(2.0 * x + 4.6 * d) + 0.009 * cos(7.5 * d - 1.2 * x)
    phase = tau * (11.6 if fine else 8.1) * u
    offset = 9.6 * u - 5.1 * d + 1.2 * sin(3.6 * x + 1.8 * d) + 0.6 * cos(2.4 * x - 2.6 * d)
    mix = _smooth(0.5 + 0.42 * sin(2.7 * u + 4.6 * d) + 0.27 * cos(4.1 * u - 3.4 * d))
    mix *= _smooth((d - 0.15) / 0.71)

    # At equal strength and opposite phase a crest terminates. Form the
    # asymmetric profile from powers of the sum so the sharp harmonics
    # disappear first at each fork, with no phase jump or division by zero.
    front = rect(1 - mix, phase) + rect(mix, phase + offset)
    wave = front + front**2 * rect(0.24, -0.35) + front**3 * rect(0.04, -0.6)

    # Broad wind-scoured patches keep a trace of relief. The width of the
    # smooth strip at the crest also varies, leaving the lip itself fixed.
    amplitude = 0.00285 + 0.00045 * sin(3.2 * x - 2.1 * d) + 0.0003 * cos(9 * x + 5.3 * d)
    scour = sin(2.5 * x + 2.8 * d) + 0.75 * cos(4.8 * x - 2.3 * d) + 0.3 * sin(8 * x + 6 * d)
    amplitude *= 1 - 0.93 * _smooth((scour - 0.64) / 0.94) * _smooth(d / 0.86)
    lip = _smooth(d / (0.26 + 0.09 * sin(3.1 * x + 0.6 * d)))
    return (0.48 if fine else 1) * amplitude * wave.imag * lip


def _relief(x, d, fine=False):
    """Signed height relative to the lip, with positive d towards the camera."""
    if d <= 0:
        # Steep lee face. No distant shoulder to break the sky silhouette.
        return d * (0.55 + 0.018 * sin(2.3 * x))

    # A convex shoulder grades into a gentler apron with broad shallow swales.
    slope = 0.32 + 0.11 / (1 + 0.72 * d)
    swale = 0.019 * sin(1.1 * x + 0.83 * d) + 0.012 * cos(1.83 * x - 0.6 * d)
    slope += swale / (1 + 0.38 * d)

    return -d * slope + _ripples(x, d, fine)


def height(x, y, *, fine=False):
    """Sample the sand surface at world (x, y), including the geometric ripples."""
    crest_y, crest_z = ridge(x)
    return crest_z + _relief(x, crest_y - y, fine)


def _terrain(fine=False):
    # The locked view narrows towards the camera. Shear the grid with the
    # ripple fronts to resolve their short cross section at 7 mm while taking
    # longer 25 mm steps along them. Both faces share the row at d = 0.
    columns = 1001
    back = (-1.6, -0.8, -0.32, -0.09)
    depths = [*back, *(i / 40 for i in range(151))]
    vertices = []
    faces = []
    previous_width = 0
    for row, d in enumerate(depths, start=-len(back)):
        # The shear follows the right frame edge. Retire three columns per
        # foreground row on the left and stitch the short off-screen margin.
        first = 3 * max(0, row)
        width = columns - first
        offset = _drift(max(0, d))
        start = len(vertices)
        for i in range(first, columns):
            x = (i - columns // 2) * 0.007 - offset
            y, z = ridge(x)
            vertices.append((x, y - d, z + _relief(x, d, fine)))
        if start:
            for far in range(start - previous_width, start - width):
                faces.append((far, start, far + 1))
            for near in range(start, start + width - 1):
                far = near - width
                faces.append((far, near, near + 1))
                faces.append((far, near + 1, far + 1))
        previous_width = width
    return vertices, faces


def _sand():
    import bpy

    mat = bpy.data.materials.new("Sand.GarnetCopper")
    mat.diffuse_color = (0.46, 0.115, 0.032, 1)
    mat.use_nodes = True
    tree = mat.node_tree
    link = tree.links.new
    shader = tree.nodes["Principled BSDF"].inputs
    shader["Roughness"].default_value = 0.81
    shader["IOR"].default_value = 1.46

    def node(kind, x, y):
        item = tree.nodes.new("ShaderNode" + kind)
        item.location = (x, y)
        return item

    position = node("TexCoord", -1150, 0).outputs["Object"]

    def noise(y, scale, detail):
        tex = node("TexNoise", -920, y)
        link(position, tex.inputs["Vector"])
        tex.inputs["Scale"].default_value = scale
        tex.inputs["Detail"].default_value = detail
        return tex.outputs["Fac"]

    # Individual grains are subpixel in the locked view. Keep their bump
    # fine, but carry colour variation through centimetre-scale clusters
    # between the grains and the broad deposits of darker minerals.
    patches = noise(460, 1.7, 3.5)
    clusters = noise(130, 38, 2.0)
    grains = noise(-200, 540, 1.5)

    def blend(x, a, b, factor):
        mix = node("MixRGB", x, 370)
        mix.inputs[0].default_value = factor
        link(a, mix.inputs[1])
        link(b, mix.inputs[2])
        return mix.outputs["Color"]

    deposits = blend(-710, patches, clusters, 0.55)
    mineral = blend(-500, deposits, grains, 0.35)
    ramp = node("ValToRGB", -290, 370)
    dark, light = ramp.color_ramp.elements
    dark.position, dark.color = 0.36, (0.24, 0.036, 0.012, 1)
    light.position, light.color = 0.64, (0.68, 0.205, 0.054, 1)
    link(mineral, ramp.inputs["Fac"])
    link(ramp.outputs["Color"], shader["Base Color"])

    bump = node("Bump", -380, -100)
    bump.inputs["Strength"].default_value = 0.38
    bump.inputs["Distance"].default_value = 0.0005
    link(grains, bump.inputs["Height"])
    link(bump.outputs["Normal"], shader["Normal"])
    return mat


def build(scene, *, fine=False):
    """Link and return the single Hero.Dune object in the supplied scene."""
    import bpy

    mesh = bpy.data.meshes.new("Hero.Dune")
    vertices, faces = _terrain(True) if fine else _terrain()
    mesh.from_pydata(vertices, [], faces, shade_flat=False)
    mesh.update()
    mesh.set_sharp_from_angle(angle=0.60)
    mesh.materials.append(_sand())
    obj = bpy.data.objects.new("Hero.Dune", mesh)
    scene.collection.objects.link(obj)
    return obj
