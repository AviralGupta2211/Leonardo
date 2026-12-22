"""Fixed bezel, occlusion, contact shadow and focus match for the watch."""

import json

import cv2
import numpy as np

from experiments.iv_track import PLANE

# Constant work window, large enough for the reported solve and injected slip.
ROI = np.s_[288:840, 492:1300]
Y, X = np.indices((552, 808), dtype=np.float32)
X += 492
Y += 288
LOCAL = np.array([[1.0, 0.0, -492.0], [0.0, 1.0, -288.0], [0.0, 0.0, 1.0]])
DEFAULT = {
    "gain": 0.52,
    "warmth": [1.02, 0.995, 0.94],
    "blur": 1.38,
    "penumbra": 5.1,
    "shadow_offset": [3, 6],
    "shadow_strength": 0.72,
    "grain": 1.65,
    "size": 0.91,
    "recess_px": 13.0,
}


def smooth(x):
    t = np.clip(x, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def to_linear(plate):
    v = plate.astype(np.float32) / 255
    return np.where(v < 0.081, v / 4.5, ((v + 0.099) / 1.099) ** (1 / 0.45))


def display(linear):
    v = np.clip(linear, 0.0, 1.0)
    return np.round(255 * np.where(v < 0.018, 4.5 * v, 1.099 * v**0.45 - 0.099)).astype(np.uint8)


def matte(plate):
    b, g, r = cv2.split(plate.astype(np.float32))
    # Separate warm orange lettering from the real hand by connectivity.
    score = np.minimum(r - g, r - b)
    count, labels, stats, _ = cv2.connectedComponentsWithStats((score > 10).astype(np.uint8))
    if count < 2 or max(stats[1:, 4]) < 2000:
        raise ValueError("Foreground missing")
    mask = (labels == 1 + stats[1:, 4].argmax()).astype(np.uint8)
    extent = cv2.dilate(mask, np.ones((7, 7), np.uint8))
    # The plate is 4:2:0. Smooth chroma stair-steps while protecting the
    # photographed red core and using full-resolution luma near its edges.
    chroma = cv2.GaussianBlur(score, (0, 0), 1.25)
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    weight = smooth((chroma - 2) / 68) * (0.77 + 0.23 * smooth((luma - 12) / 54))
    return np.where(score >= 75, 1.0, weight) * extent


def shadow(alpha, grade):
    k = grade["penumbra"]
    blur = cv2.GaussianBlur(alpha, (0, 0), k)
    x, y = grade["shadow_offset"]
    return cv2.warpAffine(blur, np.float32([[1, 0, x], [0, 1, y]]), blur.shape[::-1])


def project(warp, plane):
    m = warp @ plane
    inv = np.linalg.inv(m).astype(np.float32)
    w = inv[2, 0] * X + inv[2, 1] * Y + inv[2, 2]
    x = (inv[0, 0] * X + inv[0, 1] * Y + inv[0, 2]) / w
    y = (inv[1, 0] * X + inv[1, 1] * Y + inv[1, 2]) / w
    # The top of the physical bezel sits at z = .084. Project that
    # plane instead of animating an aperture in the composite.
    sine = 0.655
    radius = cv2.magnitude(x, y + 0.084 * (1 - sine**2) ** 0.5 / sine)
    return m, radius, smooth((1.027 - radius) / 0.042)


def read_cg(file):
    encoded = cv2.imread(str(file), cv2.IMREAD_UNCHANGED)
    if encoded is None or encoded.shape != (720, 960, 3) or encoded.dtype != np.uint16:
        raise ValueError(f"Expected the 16-bit AgX dial render at {file}")
    v = encoded.astype(np.float32) / 65535
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def composite(plate, cg, warp, frame, grade=DEFAULT, plane=PLANE, *, hide=True, lag=None):
    # AgX is already baked into the CGI. Blend display-light values using a
    # documented transfer approximation, without pretending to recover camera RAW.
    orig = plate[ROI]
    # The movement sits below the photographed hand. Its axis projects
    # slightly lower than the red hub under this oblique viewing angle.
    inset = np.array(plane, dtype=float, copy=True)
    inset[1, 2] += grade["recess_px"]
    m, radius, alpha = project(warp, inset @ np.diag([grade["size"], grade["size"], 1.0]))
    src = np.array(
        [
            [2.1 / 960, 0, -479.5 * 2.1 / 960],
            [0, 2.1 / (960 * 0.655), -359.5 * 2.1 / (960 * 0.655)],
            [0, 0, 1],
        ]
    )
    lit = cv2.warpPerspective(cg, LOCAL @ m @ src, alpha.shape[::-1], flags=cv2.INTER_LINEAR)
    key = matte(orig)
    shade = shadow(key if lag is None else lag, grade)
    # Approximate the shallow focal plane and darken the rim of the well.
    lighting = (1 - 0.36 * radius**3) * grade["gain"]
    lighting *= 1 - grade["shadow_strength"] * shade
    lighting *= 1 - 0.36 * smooth((radius - 0.82) / 0.17)
    lit *= np.maximum(lighting, 0.0)[..., None] * np.float32(grade["warmth"])
    # A low-amplitude reflection across the crystal and a masked local exposure
    # reading allow the plate highlights to move independently of the mechanism.
    bgr = to_linear(orig)
    glass = cv2.GaussianBlur(np.minimum(bgr, 0.045) * (1 - key[..., None]), (0, 0), 9)
    lit += 0.29 * glass + np.float32([0.0064, 0.0034, 0.0023])
    focus = smooth((np.abs(Y - 465 + 0.17 * (X - 740)) - 38) / 248)
    sharp = cv2.GaussianBlur(lit, (0, 0), grade["blur"])
    soft = cv2.GaussianBlur(lit, (0, 0), grade["blur"] * 2.65)
    lit = sharp + (soft - sharp) * focus[..., None]
    if hide:
        # The silver hands can cross the northern edge of the glass. Preserve
        # neutral highlights locally, excluding the lettering below the hub.
        pivot = m[1, 2] / m[2, 2]
        silver = smooth((np.min(orig, axis=2).astype(np.float32) - 24) / 45) * smooth(
            (pivot - 98 - Y) / 30
        )
        alpha = alpha * (1 - np.maximum(key, silver))
    # Retain the captured foreground and every pixel outside the local edit.
    value = bgr + (lit - bgr) * alpha[..., None]
    result = display(value).astype(np.float32)
    grain = np.random.default_rng(151 + frame).standard_normal(alpha.shape, dtype=np.float32)
    result += ((grade["grain"] * alpha) * grain)[..., None]
    out = plate.copy()
    out[ROI] = np.where(
        alpha[..., None] > 0, np.clip(np.rint(result), 0, 255).astype(np.uint8), orig
    )
    return out, {"foreground": key, "shadow": shade, "coverage": alpha}


def save_png(path, im):
    if not cv2.imwrite(str(path), im, [cv2.IMWRITE_PNG_COMPRESSION, 2]):
        raise OSError(f"Could not save {path}")


def assemble(root, frames=range(96), folder="continuous", cg_dir=None, grade=DEFAULT):
    cv2.setNumThreads(3)
    info = json.loads((root / "track.json").read_text())
    dest = root / folder
    dest.mkdir(exist_ok=True)
    layers = root / (folder + "-layers")
    for group in ("foreground", "shadow", "coverage"):
        (layers / group).mkdir(parents=True, exist_ok=True)
    (layers / "grade.json").write_text(json.dumps(grade, indent=2) + "\n")
    for f in frames:
        pic = f"{f:04d}.png"
        src = root / "plate" / pic
        plate = cv2.imread(str(src))
        cg = read_cg((cg_dir or root / "dial") / pic)
        warp = np.asarray(info["tracks"][f]["homography"])
        out, masks = composite(plate, cg, warp, f, grade, np.array(info["plane"]))
        save_png(dest / pic, out)
        for group, mask in masks.items():
            save_png(layers / group / pic, np.rint(mask * 65535).astype(np.uint16))
