"""One stage from this process. No materials, scripts, linked data or external USD."""

import math
from time import perf_counter

import numpy as np

from .owner import digest, topology
from .samples import OPEN, need

# One world unit is a metre. USD lens and apertures are tenths of that unit.
MM = 0.01


def contained(path):
    """Assert the properties of our own numeric output before re-opening it.

    A check on an in-process writer. Never apply this as a trust test to an
    arbitrary stage. Avoid loading the whole text into working memory.
    """
    need(path.suffix == ".usda", "plain stage")
    with path.open("rb") as f:
        need(f.readline(64) == b"#usda 1.0\n", "wrong stage encoding")
        while block := f.read(1 << 20):
            need(
                block.isascii() and not any(c in block for c in (b"@", b"<", b">", b"\\", b"\0")),
                "unexpected reference or escape",
            )


def write(path, times, values, faces):
    from pxr import Gf, Usd, UsdGeom, Vt

    p, c, f = values
    topology(faces, p.shape[1])
    start = perf_counter()
    need(path.suffix == ".usda" and not path.exists() and not path.is_symlink(), "fresh stage")
    stage = Usd.Stage.CreateNew(str(path))
    stage.SetStartTimeCode(1)
    stage.SetEndTimeCode(24)
    stage.SetTimeCodesPerSecond(24)
    stage.SetFramesPerSecond(24)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    surface = UsdGeom.Mesh.Define(stage, "/Cloth")
    surface.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    surface.CreateDoubleSidedAttr(True)
    surface.CreateFaceVertexCountsAttr(
        Vt.IntArray.FromNumpy(np.full(len(faces), faces.shape[1], dtype=np.int32))
    )
    surface.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(np.ascontiguousarray(faces.ravel())))
    points = surface.CreatePointsAttr()
    bounds = surface.CreateExtentAttr()
    eye = UsdGeom.Camera.Define(stage, "/Optic")
    eye.CreateProjectionAttr(UsdGeom.Tokens.perspective)
    eye.CreateHorizontalApertureAttr(36 * MM)
    eye.CreateVerticalApertureAttr(20.25 * MM)
    eye.CreateClippingRangeAttr(Gf.Vec2f(0.001, 40))
    eye.CreateShutterOpenAttr(-OPEN)
    eye.CreateShutterCloseAttr(OPEN)
    pose = eye.AddTransformOp()
    lens = eye.CreateFocalLengthAttr()
    for t, vertices, matrix, focal in zip(times, p, c, f, strict=True):
        instant = Usd.TimeCode(float(t))
        xyz = np.ascontiguousarray(vertices, dtype=np.float32)
        need(points.Set(Vt.Vec3fArray.FromNumpy(xyz), instant), "write vertices")
        box = np.stack([xyz.min(axis=0), xyz.max(axis=0)])
        need(bounds.Set(Vt.Vec3fArray.FromNumpy(box), instant), "write extent")
        # Gf.Matrix4d transforms row vectors. Blender uses column vectors.
        need(pose.Set(Gf.Matrix4d(*matrix.T.ravel().tolist()), instant), "write pose")
        need(lens.Set(float(focal) * MM, instant), "write lens")
    need(
        stage.GetRootLayer().Save() and not stage.GetRootLayer().GetExternalReferences(),
        "stage save",
    )
    contained(path)
    return {
        "seconds": perf_counter() - start,
        "bytes": path.stat().st_size,
        "keys": len(times),
        "digest": digest(path),
    }


def clock(stage, times, faces):
    from pxr import Usd, UsdGeom

    need(
        (
            stage.GetStartTimeCode(),
            stage.GetEndTimeCode(),
            stage.GetFramesPerSecond(),
            stage.GetTimeCodesPerSecond(),
        )
        == (1, 24, 24, 24),
        "stage clock",
    )
    need(
        UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
        and UsdGeom.GetStageMetersPerUnit(stage) == 1,
        "stage units",
    )
    need(stage.GetInterpolationType() == Usd.InterpolationTypeLinear, "interpolation")
    need(
        not stage.GetRootLayer().GetExternalReferences()
        and {str(p.GetPath()) for p in stage.Traverse()} == {"/Cloth", "/Optic"},
        "unexpected contents",
    )
    surface = UsdGeom.Mesh.Get(stage, "/Cloth")
    eye = UsdGeom.Camera.Get(stage, "/Optic")
    need(bool(surface) and bool(eye), "stage actors")
    need(
        surface.GetSubdivisionSchemeAttr().Get() == UsdGeom.Tokens.none
        and surface.GetDoubleSidedAttr().Get(),
        "surface model",
    )
    indices = np.asarray(surface.GetFaceVertexIndicesAttr().Get())
    counts = np.asarray(surface.GetFaceVertexCountsAttr().Get())
    need(
        np.array_equal(indices, faces.ravel())
        and counts.shape == (len(faces),)
        and np.all(counts == faces.shape[1]),
        "stage faces",
    )
    need(
        eye.GetProjectionAttr().Get() == UsdGeom.Tokens.perspective
        and abs(eye.GetHorizontalApertureAttr().Get() / MM - 36) < 1e-5
        and abs(eye.GetVerticalApertureAttr().Get() / MM - 20.25) < 1e-5
        and eye.GetHorizontalApertureOffsetAttr().Get()
        == eye.GetVerticalApertureOffsetAttr().Get()
        == 0
        and eye.GetShutterOpenAttr().Get() == -OPEN
        and eye.GetShutterCloseAttr().Get() == OPEN
        and np.allclose(eye.GetClippingRangeAttr().Get(), [0.001, 40], atol=1e-9, rtol=1e-7),
        "optical model",
    )
    paths = eye.GetOrderedXformOps()
    need(len(paths) == 1 and not surface.GetOrderedXformOps(), "unexpected transforms")
    for attr in [
        surface.GetPointsAttr(),
        surface.GetExtentAttr(),
        paths[0],
        eye.GetFocalLengthAttr(),
    ]:
        need(attr.GetTimeSamples() == times.tolist(), "stage keys")
    return surface, eye


def load(path, proof, times, faces, checks, n):
    from pxr import Usd

    start = perf_counter()
    need(digest(path) == proof["digest"], "stage drift")
    stage = Usd.Stage.Open(str(path), load=Usd.Stage.LoadNone)
    surface, eye = clock(stage, times, faces)
    p = np.empty((len(checks), n, 3), dtype=np.float32)
    c = np.empty((len(checks), 4, 4), dtype=np.float64)
    f = np.empty(len(checks), dtype=np.float64)
    points = surface.GetPointsAttr()
    extent = surface.GetExtentAttr()
    for i, t in enumerate(checks):
        code = Usd.TimeCode(float(t))
        vertices = np.asarray(points.Get(code))
        need(vertices.shape == (n, 3), "wrong number of stage points")
        box = np.asarray(extent.Get(code))
        need(
            box.shape == (2, 3)
            and np.all(vertices.min(axis=0) >= box[0] - 1e-6)
            and np.all(vertices.max(axis=0) <= box[1] + 1e-6),
            "bad extent",
        )
        p[i] = vertices
        c[i] = np.asarray(eye.GetLocalTransformation(code)).T
        f[i] = eye.GetFocalLengthAttr().Get(code) / MM
        need(math.isfinite(f[i]), "bad lens")
    need(digest(path) == proof["digest"], "stage changed")
    return (p, c, f), perf_counter() - start
