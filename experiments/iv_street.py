"""Optional six-second phone-to-wrist film. All source media stay local.

Kentaro, Marunouchi, Tokyo shoot by iPhone 5s, CC BY 3.0. We use 48 consecutive
pictures of the edited street sequence without its audio, add an imaginary
motion display below the street name, and conform 30p to 24p without blending.
"""

import argparse
import os
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np

from experiments.iv_delivery import dump, encode, ffmpeg, verify
from experiments.iv_track import digest

SOURCE = "e9b7fb6dfa292756d7d84fc11a56426f5b829437cfe8402d2f9bcb9cab5462ee"
SIGN = np.float32([[109, 214], [299, 212], [302, 302], [111, 305]])
CHECKS = np.float32([[105, 211], [303, 209], [305, 306], [108, 309]])
START = 2868


def decode(video, folder):
    if digest(video) != SOURCE:
        raise ValueError("This hand-placed surface is only for the iPhone study")
    folder.mkdir(parents=True)
    ffmpeg(
        "-threads",
        2,
        "-i",
        video,
        "-vf",
        f"trim=start_frame={START}:end_frame={START + 48},setpts=PTS-STARTPTS",
        "-fps_mode",
        "passthrough",
        "-start_number",
        0,
        folder / "%04d.png",
    )


def solve(first, current):
    # Find translation on the street name above the display and test four
    # separate corners of the plaque below it. No access to the CG output.
    window = first[132:182, 118:286].astype(np.float32)
    nearby = current[112:202, 98:306].astype(np.float32)
    score = cv2.matchTemplate(nearby, window, cv2.TM_CCOEFF_NORMED)
    _, confidence, _, (x, y) = cv2.minMaxLoc(score)
    if confidence < 0.87 or not (0 < x < 40 and 0 < y < 40):
        raise ValueError("Street name lost. Do not carry the old insert through a cut.")

    def vertex(a, b, c):
        return float(0.5 * (a - c) / (a - 2 * b + c)) if a + c < 2 * b else 0.0

    dx = x - 20 + vertex(*score[y, x - 1 : x + 2])
    dy = y - 20 + vertex(*score[y - 1 : y + 2, x])
    shift = np.float32([dx, dy])
    opts = {"winSize": (29, 29), "maxLevel": 1}
    tracked, fwd, _ = cv2.calcOpticalFlowPyrLK(first, current, CHECKS, None, **opts)
    back, rev, _ = cv2.calcOpticalFlowPyrLK(current, first, tracked, None, **opts)
    valid = (fwd.ravel() == 1) & (rev.ravel() == 1) & (np.linalg.norm(CHECKS - back, axis=1) < 0.75)
    if valid.sum() < 3:
        raise ValueError("Insufficient witnesses")
    errors = np.linalg.norm((CHECKS + shift - tracked)[valid], axis=1)
    return {
        "shift": shift.tolist(),
        "confidence": confidence,
        "errors_px": errors.tolist(),
        "missing": int(4 - valid.sum()),
    }


def panel(plate, dial, offset):
    # Compose the display at 4x the coverage of the receiving plaque.
    board = np.zeros((368, 768, 3), np.float32)
    board[:] = [18, 9, 4]
    gear = cv2.resize(dial[70:650, 166:794], (490, 452), interpolation=cv2.INTER_AREA)
    v, u = np.indices((368, 490), np.float32)
    dist = np.hypot(u - 245, (v - 184) * 1.18)
    light = np.clip((224 - dist) / 40, 0, 1)[..., None]
    board[:, 278:] += gear[42:410] * light * np.float32([0.56, 0.60, 0.64])
    x = 36
    for char in "CALIBRE":
        cv2.putText(
            board,
            char,
            (x, 192),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.38,
            (185, 202, 208),
            3,
            cv2.LINE_AA,
        )
        x += cv2.getTextSize(char, cv2.FONT_HERSHEY_SIMPLEX, 1.38, 3)[0][0] + 9
    cv2.line(board, (38, 221), (x - 10, 221), (80, 131, 154), 2)
    # Keep the source's dark blue cast. Treat the low-resolution sign as a
    # dim emissive surface. Work in display codes here since the transfer is unknown.
    source = np.float32([[0, 0], [767, 0], [767, 367], [0, 367]])
    warp = cv2.getPerspectiveTransform(source, SIGN + np.float32(offset))
    canvas = cv2.warpPerspective(board, warp, (384, 400))
    blurred = cv2.GaussianBlur(canvas, (0, 0), 0.92)
    patch = plate[:400, :384, :].astype(np.float32)
    # Attenuate the old lettering inside the new screen while retaining
    # photographed reflections near its edge.
    support = cv2.warpPerspective(np.ones((368, 768), np.float32), warp, (384, 400))
    fade = cv2.GaussianBlur(support, (0, 0), 1.5)[..., None]
    patch = patch + 0.89 * fade * (np.float32([39, 17, 2]) - patch)
    result = plate.copy()
    result[:400, :384, :] = np.rint(np.clip(patch + blurred * 0.97, 0, 255)).astype(np.uint8)
    return result


def street_sound(root):
    # Original synthetic pass-by and subdued traffic. No location recording.
    rng = np.random.default_rng(597)
    time = np.arange(288000) / 48000.0
    bed = np.zeros((288000, 2), np.int16)
    for ch in (0, 1):
        noise = rng.normal(0, 1, len(time))
        rumble = np.convolve(noise, np.hanning(301) / 9, mode="same")
        air = np.convolve(noise, np.hanning(19) / 2.5, mode="same")
        passby = np.exp(-(((time - 1.25 - 0.17 * ch) / 0.41) ** 2))
        sound = (
            0.007 * rumble
            + 0.0017 * air
            + 0.005 * passby * air
            + 0.009 * passby * np.sin(2 * np.pi * (147 * time - 8 * time**2))
        )
        bed[:, ch] = np.round(
            32767 * sound * np.clip(time / 0.1, 0, 1) * np.clip((2.87 - time) / 1.0, 0, 1)
        )
    with wave.open(str(root / "audio/mix.wav"), "rb") as f:
        mix = np.frombuffer(f.readframes(192000), dtype="<i2").reshape(-1, 2)
    full = bed.astype(np.int32)
    full[96000:] += mix
    if np.max(np.abs(full)) > 32767:
        raise ValueError("Clipped street mix")
    for name, data in [("street", bed), ("mix", full)]:
        with wave.open(str(root / "street" / (name + ".wav")), "wb") as f:
            f.setparams((2, 2, 48000, 288000, "NONE", ""))
            f.writeframes(data.astype("<i2").tobytes())


def integrate(root):
    cv2.setNumThreads(2)
    base = root / "street"
    picture = base / "lead"
    picture.mkdir()
    ref = cv2.imread(str(base / "plate/0000.png"), 0)
    rows = []
    for i in range(48):
        name = f"{i:04d}.png"
        frame = cv2.imread(str(base / "plate" / name))
        if frame is None or frame.shape != (720, 1280, 3):
            raise ValueError("Expected native 720p phone footage")
        row = solve(ref, cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        dial = cv2.imread(str(root / "dial" / f"{48 + i:04d}.png"))
        comp = panel(frame, dial, row["shift"])
        outside = np.any(frame != comp, axis=2)
        outside[188:330, 84:330] = False
        if np.any(outside):
            raise ValueError("Sign spilled outside the reserved area")
        row.update(
            frame=i,
            source_frame=START + i,
            dial_frame=48 + i,
            median_panel_code=float(np.median(frame[219:295, 115:296])),
        )
        rows.append(row)
        if not cv2.imwrite(
            str(picture / name),
            cv2.resize(comp, (1920, 1080), interpolation=cv2.INTER_LANCZOS4),
            [cv2.IMWRITE_PNG_COMPRESSION, 2],
        ):
            raise OSError(name)
    errors = np.array([v for row in rows for v in row["errors_px"]])
    summary = {
        "rows": rows,
        "source_sha256": SOURCE,
        "rms": float(np.sqrt(np.mean(errors**2))),
        "peak": float(errors.max()),
        "missing": sum(r["missing"] for r in rows),
        "max_movement": float(max(np.linalg.norm(r["shift"]) for r in rows)),
        "outside_window_changes": 0,
    }
    dump(base / "sign.json", summary)
    return summary


def city_cut(root):
    street_sound(root)
    seq = root / "city-edit"
    seq.mkdir()
    frames = []
    for f in range(144):
        key = "street/lead" if f < 48 else "insert" if 108 <= f < 120 else "continuous"
        i = f if f < 48 else f - 48
        media = root / key / f"{i:04d}.png"
        if not media.is_file():
            raise FileNotFoundError(media)
        (seq / f"{f:04d}.png").symlink_to(os.path.relpath(media, seq))
        frames.append({"frame": f, "source": key, "source_frame": i})
    dump(root / "street/timeline.json", {"fps": 24, "cue_sample": 192000, "frames": frames})
    movie = encode(root, "city-edit", "marunouchi", sound="street/mix.wav")
    report = verify(movie, cue=192000, frames=144)
    dump(root / "street/delivery.json", report)
    master = encode(root, "city-edit", "marunouchi", master=True, sound="street/mix.wav")
    dump(root / "street/master.json", verify(master, cue=192000, frames=144))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("video", type=Path)
    cli.add_argument("root", type=Path)
    cli.add_argument("--blender", default="blender")
    args = cli.parse_args()
    root = args.root.resolve()
    decode(args.video, root / "street/plate")
    integrate(root)
    print(city_cut(root))
    subprocess.run(
        [
            args.blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            Path(__file__).with_name("iv_city_edit.py"),
            "--",
            root,
        ],
        check=True,
    )
