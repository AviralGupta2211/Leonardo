"""Transfer the photographed fastener's wear to a recessed CG face.

A reversible artistic operation on one known shot in a display approximation.
Retain the real front lip and the material response already present on the case.
No optical flow, deblurring, physical reflectance or unseen detail is inferred.
"""

import hashlib
import math

import cv2
import numpy as np

from experiments.contact_film import attach, plate, weave
from experiments.contact_film.plate import need


def ease(a, b, x):
    u = np.clip((x - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def blur(frame, x, y):
    return cv2.GaussianBlur(frame, (0, 0), float(x), sigmaY=float(y))


def face(original, mount, coverage, foreground, visible, trail):
    """Input RGB16, uint16 planes, and a two-component relative travel in pixels."""
    for frame in (original, mount):
        need(frame.shape == (*coverage.shape, 3) and frame.dtype == np.uint16, "expected RGB16")
    for plane in (coverage, foreground, visible):
        need(
            plane.ndim == 2 and plane.shape == coverage.shape and plane.dtype == np.uint16,
            "expected mask",
        )
    need(np.shape(trail) == (2,) and math.hypot(*trail) < 14, "bad motion")
    a, fg, seen = (m.astype("f") / 65535 for m in (coverage, foreground, visible))
    need(np.max(np.abs(a * (1 - fg) - seen)) < 2 / 65535, "inconsistent visibility")
    # Restrict the filters to visible support. Partly obscured pixels can
    # receive a correction but can never lend colour to adjacent metal.
    weight = seen * (foreground == 0) * (coverage > 0)
    if not weight.any():
        return original.copy()
    source = original.astype("f") / 65535
    projection = mount.astype("f") / 65535

    def local(image, x, y):
        denominator = np.maximum(1e-4, blur(weight, x, y))
        return blur(image * weight[:, :, None], x, y) / denominator[:, :, None]

    def light(image):
        return (image @ np.float32([0.2126, 0.7152, 0.0722]))[:, :, None]

    # Estimate the projected vertical fraction at every column. The apparent
    # rim moves with the mount and is narrower near its tips.
    y = np.arange(a.shape[0], dtype="f")[:, None]
    height = a.sum(axis=0)
    centre = (a * y).sum(axis=0) / np.maximum(0.01, height)
    v = (y - centre) / np.maximum(1, height)
    # Separate the moving highlight from surface colour. The same extra
    # softness applies to the ruby, so the moving highlight cannot stay sharp.
    sigma = math.hypot(0.45, 0.55 * max(0.0, abs(trail[1]) - 0.5))
    # When the narrow filter loses support against a fingertip, fall
    # back smoothly to the broader mask shared by the lighting estimate.
    # A clamped denominator alone would leave a one-pixel black seam.
    support = ease(0.1, 0.82, blur(weight, 0.58, sigma))[:, :, None]
    wider = local(projection, 3.5, 2)
    soft = wider + support * (local(projection, 0.58, sigma) - wider)
    red = ease(0.12, 0.38, soft[:, :, 0] - soft[:, :, 1]) * ease(0.01, -0.18, v)
    base = soft * np.float32([0.90, 0.93, 0.82])
    texture = np.clip(source - local(source, 2.2, 1.25), -0.09, 0.09) * support
    shading = local(source, 3.5, 2)
    lift = light(shading) - light(local(base, 4, 2))
    front = ease(-0.24, 0.14, v)[:, :, None]
    alloy = base * 0.64 + shading * 0.36 + texture * 0.76 + lift * (0.13 + 0.18 * front)
    enamel = alloy + (soft - alloy) * red[:, :, None]
    # Preserve the filmed rim. Reduce transfer gracefully at a blurred
    # occluder or a vanishing sliver without writing on covered pixels.
    amount = np.maximum(red, 1 - ease(0.03, 0.36, v)) * seen * np.minimum(1, 2 * a)
    confidence = ease(0.03, 0.42, blur(weight, 3.5, 2))
    # A broad secondary envelope prevents the binary support boundary
    # from reading like a cut through a moving, defocused finger.
    margin = blur((foreground == 0).astype("f"), 7.5, 4.5)
    amount *= confidence * ease(0.32, 0.97, margin)
    result = source + (enamel - source) * amount[:, :, None]
    output = np.rint(np.clip(result, 0, 1) * 65535).astype("uint16")
    output[amount == 0] = original[amount == 0]
    need(
        np.array_equal(output[foreground == 65535], original[foreground == 65535]),
        "foreground leak",
    )
    return output


def transfer(root, live, doc, source):
    """Write a new lossless Live roll inside a fresh stage, preserving the owner."""
    plate.original(source)
    rows = plate.read(live / "measurements.json")["frames"]
    clock = plate.conform(plate.probe(source))
    need([v["source"] for v in rows] == [v["source"] for v in clock], "wrong source time")
    wanted = {v["source"]: v for v in rows}
    receipts = []
    for i, rgb in plate.frames(source):
        if i not in wanted:
            continue
        entry = wanted[i]
        f = entry["frame"]
        need(
            f == len(receipts) + 1 and hashlib.sha256(rgb).hexdigest() == entry["input_rgb"],
            "wrong plate",
        )
        name = f"{f:04}.png"
        values = []
        for plane in ("Live", "Coverage", "Foreground", "Visible"):
            item = f"{plane}/{name}"
            need(plate.digest(live / item) == doc["files"][item], "changed layer")
            values.append(
                weave.load(live / item, (1080, 1920), 3)
                if plane == "Live"
                else weave.load(live / item, attach.SIZE[::-1], 1)
            )
        mounted, alpha, fg, visible = values
        original = rgb.astype("uint16") * 257
        patch = face(
            original[attach.BOX], mounted[attach.BOX], alpha, fg, visible, entry["tracked"]["trail"]
        )
        changed = np.any(original[attach.BOX] != patch, axis=2)
        need(not (changed & ((fg == 65535) | (visible == 0))).any(), "outside footprint")
        original[attach.BOX] = patch
        target = root / "Live" / name
        weave.save(target, original)
        receipts.append(
            {"frame": f, "source": i, "changed": int(changed.sum()), "image": plate.digest(target)}
        )
    need(len(receipts) == 142 and len(wanted) == 142, "incomplete transfer")
    plate.original(source)
    return receipts
