"""Nine rigid iris leaves. Local XY in millimetres, front glass toward +Z."""

import itertools
from math import acos, cos, radians, sin, tau

_COUNT = 9
_PIVOT = 25.5  # optical axis to hinge
_ARM = 35.0  # hinge to centre of the concave cutting arc
_ARC = 32.0
_TILT = radians(45.5)  # azimuth of the blade's line of constant height
_SLOPE = 0.023
_PIVOT_Z = -_SLOPE * _ARM * sin(_TILT)
_STOPS = ((1, 0.68), (126, 1.0), (142, 1.0), (168, 0.0), (177, 0.0), (192, 1.0), (235, 0.60))


def aperture(frame: float) -> float:
    """Fraction of clear radial travel, easing to rest at each stop."""
    if frame <= _STOPS[0][0]:
        return _STOPS[0][1]
    for (start, a), (end, b) in itertools.pairwise(_STOPS):
        if frame <= end:
            t = (frame - start) / (end - start)
            return a + (b - a) * t * t * (3 - 2 * t)
    return _STOPS[-1][1]


def _swing(opening):
    # The optical axis is inside the cutting circle. Its nearest point is
    # exactly one clear radius away. Solve the hinge triangle for rotation.
    distance = _ARC - (4.25 + 11.75 * opening)
    return acos((_PIVOT**2 + _ARM**2 - distance**2) / (2 * _PIVOT * _ARM))


def _pivot(index):
    phase = tau * index / _COUNT
    return (_PIVOT * cos(phase), _PIVOT * sin(phase), _PIVOT_Z), phase


def _keyframes(phase):
    return [phase + _swing(aperture(frame)) for frame in range(1, 361)]


def _blade_mesh():
    """Sweep a 40 µm sheet with a narrow, sloping polished land along its lip."""
    vertices, faces, materials = [], [], []
    # Each leaf climbs slightly from heel to tip, so the ninth can overlap
    # the first just like every other pair. The local origin is on the sheet.
    for i in range(125):
        degrees = -4.0 + 0.75 * i
        angle = radians(degrees)
        width = 13.2 - 8.0 * ((degrees - 44) / 46) ** 2
        # Clockwise section from the inner wall. Material of the outgoing face.
        section = (
            (0.0, -0.010, 0),
            (0.0, 0.002, 1),
            (0.010, 0.012, 1),
            (0.090, 0.020, 0),
            (width - 0.012, 0.020, 1),
            (width, 0.008, 0),
            (width, -0.008, 0),
            (width - 0.012, -0.020, 0),
            (0.010, -0.020, 0),
        )
        n = len(section)
        for j, (inset, height, material) in enumerate(section):
            x = (_ARC + inset) * cos(angle) - _ARM
            y = (_ARC + inset) * sin(angle)
            z = _SLOPE * (y * cos(_TILT) - x * sin(_TILT))
            vertices.append((x, y, z + height))
            if i:
                a = (i - 1) * n + j
                b = (i - 1) * n + (j + 1) % n
                faces.append((a, b, b + n, a + n))
                materials.append(material)
    faces.extend((tuple(reversed(range(n))), tuple(range(len(vertices) - n, len(vertices)))))
    materials.extend((0, 0))
    return vertices, faces, materials


def build_iris(parent, blade_material, edge_material) -> list:
    """Build nine individually editable solids and bake only their hinge angles."""
    import bpy

    vertices, faces, materials = _blade_mesh()
    blades = []
    for i in range(_COUNT):
        name = f"Iris.Blade.{i + 1:02d}"
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(vertices, [], faces)
        mesh.materials.append(blade_material)
        mesh.materials.append(edge_material)
        for polygon, slot in zip(mesh.polygons, materials, strict=True):
            polygon.material_index = slot
        mesh.update()

        blade = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(blade)
        blade.parent = parent
        location, phase = _pivot(i)
        blade.location = location
        angles = _keyframes(phase)
        for frame, angle in enumerate(angles, 1):
            blade.rotation_euler.z = angle
            blade.keyframe_insert(data_path="rotation_euler", index=2, frame=frame)
        blade.rotation_euler.z = angles[0]
        blades.append(blade)
    return blades
