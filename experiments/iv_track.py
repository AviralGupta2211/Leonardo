"""Shot-specific planar solve. Inputs are the original 24p Mixkit take, kept local."""

import hashlib
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

ORIGINAL = "1dea30d05587f185ded4a8166ba36fb39c37dacd6b6eb30dcb211fc9d0705b27"
START = 50
ANCHOR = 46
CENTER = (884, 585)
# The solve excludes 52 px around each of these geometric details.
WITNESSES = [(560, 563), (830, 705), (956, 713), (1210, 623), (584, 452), (587, 666)]
PLANE = np.array([[281, 73, 884], [21, 179, 585], [0, 0, 1]], np.float64)


def digest(file):
    with Path(file).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def extract(video, root):
    if digest(video) != ORIGINAL:
        raise ValueError("Unknown source. This solve requires Mixkit 28896, 1080p.")
    root = Path(root)
    folder = root / "plate"
    folder.mkdir(parents=True, exist_ok=True)
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                (
                    "stream=width,height,color_space,color_transfer,color_primaries,avg_frame_rate,nb_frames:"
                    "frame=best_effort_timestamp_time"
                ),
                "-of",
                "json",
                str(video),
            ]
        )
    )
    times = [float(f["best_effort_timestamp_time"]) for f in probe["frames"]]
    if len(times) != 303 or max(abs(t - i / 24) for i, t in enumerate(times)) > 1.0e-6:
        raise ValueError("Unexpected cadence")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-i",
            str(video),
            "-vf",
            (
                f"trim=start_frame={START}:end_frame={START + 96},setpts=PTS-STARTPTS,"
                "scale=in_color_matrix=bt709:in_range=tv:out_range=full,format=rgb24"
            ),
            "-fps_mode",
            "passthrough",
            "-start_number",
            "0",
            str(folder / "%04d.png"),
        ],
        check=True,
    )
    return {
        "source_sha256": ORIGINAL,
        "original_stream": probe["streams"][0],
        "pts_seconds": times[START : START + 96],
        "handles": [START, len(times) - START - 96],
    }


def needle_angle(bgr):
    # Largest saturated red island in the central dial, with a hub broader than its tip.
    small = cv2.resize(bgr, (960, 540))[97:390, 220:620].astype(np.float32)
    b, g, r = cv2.split(small)
    binary = ((r > 85) & (r - g > 34) & (r - b > 32)).astype("uint8")
    count, labels, stats, centers = cv2.connectedComponentsWithStats(binary)
    if count < 2:
        raise ValueError("Needle missing")
    idx = stats[1:, 4].argmax() + 1
    if stats[idx, 4] < 850:
        raise ValueError("Needle obscured")
    hub = cv2.minMaxLoc(cv2.distanceTransform((labels == idx).astype("uint8"), 1, 5))[-1]
    dx, dy = centers[idx] - hub
    return float(np.degrees(np.arctan2(dy, dx)))


def contact(angles):
    unwrapped = np.degrees(np.unwrap(np.radians(angles)))
    ref = np.median(unwrapped[:32])
    # A trigger needs sustained clockwise motion, not an isolated contour wobble.
    for i in range(32, 57):
        if min(unwrapped[i : i + 3]) > ref + 3 and unwrapped[i + 2] > ref + 6:
            return i
    raise ValueError("No confirmed onset. Keep native timing, reconsider the cut.")


def features(gray):
    zone = np.zeros_like(gray)
    # Stationary lettering and dial indices, away from the moving upper hands.
    for x, y, w, h in [
        (473, 402, 200, 309),
        (562, 672, 520, 103),
        (1037, 427, 250, 291),
        (1190, 714, 86, 47),
        (386, 89, 585, 176),
        (71, 256, 235, 436),
        (1170, 95, 172, 241),
    ]:
        zone[y : y + h, x : x + w] = 255
    for point in WITNESSES:
        cv2.circle(zone, point, 52, 0, -1)
    return cv2.goodFeaturesToTrack(gray, 350, 0.001, 9, mask=zone, blockSize=7).reshape(-1, 2)


def solve(reference, gray, anchors):
    opts = {"winSize": (31, 31), "maxLevel": 4, "criteria": (3, 35, 0.005)}
    check = np.float32(WITNESSES)
    points = np.vstack((anchors, check))
    tracked, status, _ = cv2.calcOpticalFlowPyrLK(reference, gray, points, None, **opts)
    back, rev, _ = cv2.calcOpticalFlowPyrLK(gray, reference, tracked, None, **opts)
    good = (
        (status.ravel() == 1) & (rev.ravel() == 1) & (np.linalg.norm(points - back, axis=1) < 0.7)
    )
    fit = good.copy()
    fit[len(anchors) :] = False
    if fit.sum() < 12:
        raise ValueError("Insufficient visible anchors")
    warp, inliers = cv2.findHomography(points[fit], tracked[fit], cv2.RANSAC, 1.15)
    if warp is None or inliers.sum() < 12:
        raise ValueError("Lost the dial")
    test = np.where(good[len(anchors) :])[0]
    seen = tracked[len(anchors) :][test]
    pred = cv2.perspectiveTransform(check[None, :, :], warp)[0][test]
    return {
        "homography": warp.tolist(),
        "inliers": int(inliers.sum()),
        "check_ids": test.tolist(),
        "check_xy": seen.tolist(),
        "errors_px": np.linalg.norm(pred - seen, axis=1).tolist(),
    }


def track(root, metadata):
    cv2.setNumThreads(2)
    cv2.setRNGSeed(151)
    root = Path(root)
    ref = cv2.imread(str(root / "plate" / f"{ANCHOR:04d}.png"), 0)
    anchors = features(ref)
    tracks = []
    for i in range(96):
        path = root / "plate" / f"{i:04d}.png"
        bgr = cv2.imread(str(path))
        row = solve(ref, cv2.imread(str(path), 0), anchors)
        row.update(frame=i, needle_deg=needle_angle(bgr))
        tracks.append(row)
    trigger = contact([t["needle_deg"] for t in tracks])
    record = {
        **metadata,
        "schema": 1,
        "anchor": ANCHOR,
        "fit_xy": anchors.tolist(),
        "check_xy": WITNESSES,
        "plane": PLANE.tolist(),
        "event": trigger,
        "tracks": tracks,
    }
    (root / "track.json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")
    return record
