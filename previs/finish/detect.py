"""Faces and everyday objects in a picture, on the CPU, with nothing but OpenCV.

    for face in faces(frame): ...                       # RGB uint8 in, fractions of the frame out
    for one in objects(frame, names={"person"}): ...    # the 80 everyday names of COCO

The two models are fetched once and checked by hash: YuNet for faces (MIT) and YOLOX-s for objects
(Apache 2.0). Neither can say who somebody is, and neither is asked to.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import cv2
import media
import numpy as np

YOLOX = media.Weights(
    "yolox_s.onnx",
    "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx",
    "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063", "Apache 2.0")

NAMES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant",
    "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone",
    "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
    "teddy bear", "hair drier", "toothbrush")

FACE_SIDES = (640, 224)  # YuNet sees faces of about 10 to 300 pixels, so close-ups need the second
OBJECT_SIDE = 640  # the size YOLOX-s was exported for
OVERLAP = 0.45  # two boxes sharing more than this are one thing


@dataclass(frozen=True)
class Found:
    """One face or object. Positions are fractions of the frame, origin at the top left."""

    name: str  # "face" or a COCO name such as "person", "train"
    box: tuple[float, float, float, float]  # x0, y0, x1, y1
    score: float
    points: tuple[tuple[float, float], ...] = ()  # right eye, left eye, nose, mouth corners


def _check(frame: np.ndarray) -> None:
    if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
        raise media.ToolError(f"expected an RGB uint8 picture, got {frame.shape} {frame.dtype}")


def _keep(boxes: np.ndarray, scores: np.ndarray, kinds: np.ndarray, score: float) -> np.ndarray:
    """Indices of the best box of every thing, strongest first. Boxes are x, y, width, height."""
    if not len(boxes):
        return np.zeros(0, int)
    best = cv2.dnn.NMSBoxesBatched(boxes.tolist(), scores.tolist(), kinds.tolist(), score, OVERLAP)
    return np.asarray(best, int).reshape(-1)


@lru_cache(maxsize=1)
def _yunet() -> cv2.FaceDetectorYN:
    return cv2.FaceDetectorYN.create(str(media.YUNET.path()), "", (320, 320), 0.5, 0.3, 200)


@lru_cache(maxsize=1)
def _yolox() -> cv2.dnn.Net:
    return cv2.dnn.readNetFromONNX(str(YOLOX.path()))


def faces(frame: np.ndarray, *, score: float = 0.7) -> list[Found]:
    """Faces from about 1.5 percent of the longer side up to a full close-up, strongest first."""
    _check(frame)
    model, rows = _yunet(), []
    for side in FACE_SIDES:
        scale = side / max(frame.shape[:2])
        size = [max(16, round(n * scale)) for n in frame.shape[1::-1]]
        small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA if scale < 1 else
                           cv2.INTER_LINEAR)
        model.setInputSize(size)
        model.setScoreThreshold(score)
        found = model.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))[1]
        if found is not None:
            rows.append(found / np.array([*size * 7, 1.0]))
    if not rows:
        return []
    rows = np.concatenate(rows).astype(float)
    # Boxes are compared in units of the frame, blown up because the comparison works in pixels.
    picks = _keep(rows[:, :4] * 1000, rows[:, 14], np.zeros(len(rows), int), score)
    return [Found("face", (r[0], r[1], r[0] + r[2], r[1] + r[3]), r[14],
                  tuple((r[k], r[k + 1]) for k in range(4, 14, 2)))
            for r in (list(map(float, rows[k])) for k in picks)]


@lru_cache(maxsize=1)
def _grid() -> tuple[np.ndarray, np.ndarray]:
    """Where each of the 8,400 answers of the model sits, and the size of its cell."""
    cells, steps = [], []
    for step in (8, 16, 32):
        n = OBJECT_SIDE // step
        y, x = np.mgrid[:n, :n]
        cells.append(np.c_[x.ravel(), y.ravel()])
        steps.append(np.full((n * n, 1), step))
    return np.concatenate(cells).astype(np.float32), np.concatenate(steps).astype(np.float32)


def objects(frame: np.ndarray, *, score: float = 0.35,
            names: set[str] | None = None) -> list[Found]:
    """Everyday objects, strongest first. `names` limits the answer; see NAMES for the choice."""
    _check(frame)
    height, width = frame.shape[:2]
    scale = OBJECT_SIDE / max(height, width)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    # The model was trained on BGR values of 0 to 255, picture at the top left, grey 114 around it.
    board = np.full((OBJECT_SIDE, OBJECT_SIDE, 3), 114, np.uint8)
    board[:size[1], :size[0]] = small[..., ::-1]
    model = _yolox()
    model.setInput(cv2.dnn.blobFromImage(board))
    raw = model.forward()[0]
    kinds = raw[:, 5:].argmax(1)
    scores = raw[:, 4] * raw[np.arange(len(raw)), 5 + kinds]
    good = scores >= score
    if names is not None:
        good &= np.isin(kinds, [k for k, name in enumerate(NAMES) if name in names])
    cells, steps = _grid()
    middle = (raw[good, :2] + cells[good]) * steps[good]
    extent = np.exp(raw[good, 2:4]) * steps[good]
    boxes, scores, kinds = np.c_[middle - extent / 2, extent], scores[good], kinds[good]
    found = []
    for k in _keep(boxes, scores, kinds, score):
        x, y, w, h = (boxes[k] / np.array([*size, *size])).tolist()
        box = tuple(min(max(v, 0.0), 1.0) for v in (x, y, x + w, y + h))
        found.append(Found(NAMES[kinds[k]], box, float(scores[k])))
    return found
