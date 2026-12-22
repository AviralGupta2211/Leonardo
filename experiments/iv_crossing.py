"""Secondary human holdout test. One real thumb crosses a tiny brass stud.

LGR, Clicking a 1959 Cherry mechanical keyboard switch, CC BY 3.0.
The analysis crop is keyed in the original image. Playback is slowed to 24p
without synthesizing intermediate images. This is a manual roto fixture.
"""

import argparse
from pathlib import Path

import cv2
import numpy as np

from experiments.iv_composite import display, read_cg, save_png, smooth, to_linear
from experiments.iv_delivery import dump, ffmpeg
from experiments.iv_track import digest

SOURCE = "91d3e1b9d46139cd86c44e046b564c8024b9e2c4c347024610a8f3206af48796"
# Hand-authored centres in the 660x408 window. Only the retaining bracket is
# visible during the crossing. No claim of a solved track behind the thumb.
STUD = {
    322: [455, 318],
    326: [459, 310],
    329: [460, 307],
    332: [480, 305],
    335: [488, 302],
    341: [494, 298],
    345: [495, 295],
    348: [496, 292],
    352: [489, 284],
}
# Lower boundary of the soft thumb silhouette, parameterized about the fastener.
# Entries are the occluding edge's x location and the change per row.
EDGE = {
    322: [690, 0],
    332: [630, 0],
    334: [596, 0.1],
    335: [526, 0.4],
    336: [440, 0.45],
    337: [405, 0.25],
    338: [357, 0.16],
    339: [317, 0.25],
    341: [290, 0.20],
    342: [324, 0.22],
    343: [360, 0.19],
    344: [407, 0.11],
    345: [446, 0.01],
    346: [483, -0.1],
    347: [509, -0.22],
    348: [529, -0.25],
    349: [541, -0.27],
    350: [537, -0.27],
    352: [523, -0.28],
}


def interpolate(keys, i):
    frames = sorted(keys)
    return tuple(float(np.interp(i, frames, [keys[k][d] for k in frames])) for d in range(2))


def layers(i, stud=STUD, edge=EDGE):
    x, y = interpolate(stud, i)
    left, slope = interpolate(edge, i)
    v, u = np.mgrid[:408, :660].astype(np.float32)
    # Foreshortened dial, anchored to the head of the lower rivet.
    a = (u - x) / 60
    b = (v - y - (u - x) * 0.018) / 12
    aperture = smooth((1 - np.hypot(a, b)) / 0.19)
    visible = smooth((left + slope * (v - y) - u - 3) / 22)
    return a, b, aperture, visible


def render(bgr, dial, i, *, leak=False):
    a, b, aperture, visible = layers(i)
    tex = cv2.remap(
        dial,
        479.5 + a * 960 / 2.1,
        359.5 + b * (0.655 * 960 / 2.1),
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    point = to_linear(bgr)
    # Current illumination from the photographed bracket, independent of the
    # last visible state. Keep the highlight of the photographed fastener.
    light = np.mean(point[158:185, 159:281])
    tex = cv2.GaussianBlur(tex, (0, 0), 1.05) * np.clip(1.65 * light + 0.45, 0.45, 1.2)
    alpha = aperture if leak else aperture * visible
    out = display(point + (tex - point) * (0.88 * alpha[..., None]))
    out[alpha == 0] = bgr[alpha == 0]
    return out, visible, float(alpha.sum() / aperture.sum()), float(light)


def run(source, root, folder):
    if digest(source) != SOURCE:
        raise ValueError("Expected the original LGR clip")
    cv2.setNumThreads(2)
    for sub in ("source", "repair", "leak", "matte"):
        (folder / sub).mkdir(parents=True)
    ffmpeg(
        "-i",
        source,
        "-vf",
        "trim=start_frame=322:end_frame=353,setpts=PTS-STARTPTS,crop=660:408:960:330",
        "-fps_mode",
        "passthrough",
        "-start_number",
        322,
        folder / "source/%03d.png",
    )
    rows = []
    for i in range(322, 353):
        f = i - 322 + 60
        name = f"{i:03d}.png"
        plate = cv2.imread(str(folder / "source" / name))
        dial = read_cg(root / "dial" / f"{f:04d}.png")
        clean, visible, coverage, light = render(plate, dial, i)
        bad = render(plate, dial, i, leak=True)[0]
        save_png(folder / "repair" / name, clean)
        save_png(folder / "leak" / name, bad)
        save_png(folder / "matte" / name, np.rint(255 * (1 - visible)).astype(np.uint8))
        rows.append(
            {
                "source": i,
                "dial": f,
                "cg_sha256": digest(root / "dial" / f"{f:04d}.png"),
                "visibility": coverage,
                "illumination": light,
                "changed": int(np.count_nonzero(np.any(clean != plate, axis=2))),
                "leak_changed": int(np.count_nonzero(np.any(bad != plate, axis=2))),
            }
        )
    # Marked by inspecting the original crop apart from the contour generator.
    # A completely hidden stud must leave the thumb exactly intact.
    hidden = [r for r in rows if 338 <= r["source"] <= 343]
    pre, post = rows[10], rows[27]
    passed = (
        all(r["changed"] == 0 and r["leak_changed"] > 500 for r in hidden)
        and all(r["changed"] > 1000 for r in (pre, post))
        and len({r["cg_sha256"] for r in hidden}) == len(hidden)
    )
    record = {
        "source_sha256": SOURCE,
        "stud": STUD,
        "occluder": EDGE,
        "rows": rows,
        "hidden_frames": [r["source"] for r in hidden],
        "passed": passed,
    }
    dump(folder / "crossing.json", record)
    ffmpeg(
        "-framerate",
        24,
        "-start_number",
        322,
        "-i",
        folder / "leak/%03d.png",
        "-framerate",
        24,
        "-start_number",
        322,
        "-i",
        folder / "repair/%03d.png",
        "-filter_complex",
        "hstack=inputs=2,scale=1584:490:flags=lanczos",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        14,
        folder / "thumb.mp4",
    )
    if not passed:
        raise ValueError("Unexpected visibility at the thumb crossing")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("source", "root", "folder"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    run(args.source, args.root, args.folder)
