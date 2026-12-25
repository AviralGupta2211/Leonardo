"""Faces and objects on pictures drawn here, so every position is known.

The models are never fetched by a test: without their files in the cache these tests are skipped.
"""

import os
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import detect
import media


def cached(weights: media.Weights) -> bool:
    root = os.environ.get("PREVIS_CACHE") or Path.home() / ".cache" / "previs"
    return (Path(root) / weights.name).is_file()


needs_yunet = pytest.mark.skipif(not cached(media.YUNET), reason="YuNet is not in the cache")
needs_yolox = pytest.mark.skipif(not cached(detect.YOLOX), reason="YOLOX is not in the cache")


def head(size: int = 200, at: tuple[int, int] = (320, 170), frame: tuple[int, int] = (640, 360), *,
         key: float = 0.0, fill: float = 0.8, angle: float = 0.0,
         wall: float = 0.08) -> np.ndarray:
    """A shaded egg with a plain face, `size` pixels tall, in front of a wall.

    Light is linear: `fill` from everywhere plus `key` from `angle` degrees round, positive from the
    right of the picture. `wall` is how much light the wall sends back.
    """
    width, height = frame
    y, x = np.mgrid[:height, :width].astype(np.float32)
    u, v = (x - at[0]) / (size * 0.37), (y - at[1]) / (size / 2)
    skin = np.ones((height, width, 3), np.float32) * np.float32([0.62, 0.36, 0.25])

    def paint(px, py, rx, ry, colour, soft=0.15):
        cover = np.clip((1 - ((u - px) / rx) ** 2 - ((v - py) / ry) ** 2) / soft, 0, 1)[..., None]
        skin[:] = skin * (1 - cover) + np.float32(colour) * cover

    for side in (-0.38, 0.38):
        paint(side, -0.38, 0.25, 0.035, (0.06, 0.04, 0.03))  # brow
        paint(side, -0.20, 0.19, 0.075, (0.85, 0.82, 0.80))  # eye
        paint(side, -0.20, 0.08, 0.075, (0.03, 0.02, 0.02))
        paint(side / 4, 0.17, 0.05, 0.03, (0.18, 0.08, 0.06))  # nostril
    paint(0, 0.45, 0.30, 0.06, (0.45, 0.12, 0.12))  # mouth
    paint(0, 0.45, 0.27, 0.012, (0.12, 0.03, 0.03))
    paint(0, -0.98, 0.85, 0.32, (0.05, 0.035, 0.03), 0.3)  # hairline
    turn = np.radians(angle)
    normal = np.stack([u / 0.75, v, np.sqrt(np.clip(1 - u * u - v * v, 0, 1)) / 0.85], -1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True) + 1e-6
    light = fill + key * np.clip(normal @ np.float32([np.sin(turn), 0, np.cos(turn)]), 0, None)
    out = np.full((height, width, 3), wall, np.float32)
    out[((u / 1.12) ** 2 + ((v + 0.1) / 1.08) ** 2) < 1] = 0.006  # hair
    out[(abs(u) < 0.45) & (v > 0.6)] = 0.15  # neck
    out[((u / 2.1) ** 2 + ((v - 2.2) / 1.1) ** 2) < 1] = (0.01, 0.02, 0.07)  # shoulders
    face = u * u + v * v < 1
    out[face] = np.clip(skin * light[..., None], 0, 1)[face]
    return cv2.GaussianBlur((out ** (1 / 2.4) * 255).astype(np.uint8), (0, 0), 1)


def stop_sign(width: int = 640, height: int = 360, at: tuple[int, int] = (320, 130)) -> np.ndarray:
    frame = np.full((height, width, 3), (150, 190, 225), np.uint8)
    frame[at[1] + 120:] = (95, 120, 80)
    cv2.rectangle(frame, (at[0] - 6, at[1] + 70), (at[0] + 6, at[1] + 210), (120, 120, 120), -1)
    turn = np.arange(8) * np.pi / 4 + np.pi / 8
    for radius, colour in ((84, (255, 255, 255)), (77, (190, 20, 30))):
        ring = np.c_[at[0] + radius * np.cos(turn), at[1] + radius * np.sin(turn)]
        cv2.fillPoly(frame, [ring.round().astype(int)], colour, cv2.LINE_AA)
    cv2.putText(frame, "STOP", (at[0] - 57, at[1] + 16), cv2.FONT_HERSHEY_DUPLEX, 1.45,
                (255, 255, 255), 4, cv2.LINE_AA)
    return frame


@needs_yunet
@pytest.mark.parametrize("size", [40, 120, 300, 480])
def test_a_face_is_found_at_any_size(size):
    found = detect.faces(head(size, (400, 170)))
    assert len(found) == 1
    x0, y0, x1, y1 = found[0].box
    assert found[0].name == "face"
    assert found[0].score > 0.7
    assert (x0 + x1) / 2 == pytest.approx(400 / 640, abs=0.03)
    if size < 360:
        assert (y1 - y0) == pytest.approx(size / 360, rel=0.15)
    else:  # a face larger than the frame is boxed about as far as it can be seen
        assert 0.95 < y1 - y0 < size / 360


@needs_yunet
def test_the_five_points_are_where_the_face_has_them():
    right, left, nose, mouth_right, mouth_left = detect.faces(head(240))[0].points
    assert right == pytest.approx((286 / 640, 146 / 360), abs=0.03)  # the person's right eye
    assert left == pytest.approx((354 / 640, 146 / 360), abs=0.03)
    assert right[1] < nose[1] < mouth_right[1]
    assert mouth_right[0] < nose[0] < mouth_left[0]


@needs_yunet
def test_faces_in_a_tall_picture_and_in_an_empty_one():
    found = detect.faces(head(120, (90, 500), (360, 640)))
    assert len(found) == 1
    x0, y0, x1, y1 = found[0].box
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((90 / 360, 500 / 640), abs=0.03)
    assert detect.faces(np.full((360, 640, 3), 128, np.uint8)) == []


@needs_yolox
@pytest.mark.parametrize(("width", "height", "at"), [(640, 360, (320, 130)), (360, 640, (200, 300)),
                                                     (1280, 720, (900, 250))])
def test_an_object_is_found_in_any_shape_of_picture(width, height, at):
    found = detect.objects(stop_sign(width, height, at))
    assert [one.name for one in found] == ["stop sign"]
    wanted = ((at[0] - 80) / width, (at[1] - 80) / height, (at[0] + 80) / width,
              (at[1] + 80) / height)
    assert found[0].box == pytest.approx(wanted, abs=0.04)


@needs_yolox
def test_names_limit_the_answer():
    frame = stop_sign()
    assert detect.objects(frame, names={"stop sign", "person"})
    assert detect.objects(frame, names={"person"}) == []
    assert detect.objects(frame, names={"gorilla"}) == []  # not a COCO name, so never found
    assert detect.objects(frame, score=0.999) == []


def test_the_names_are_the_80_of_coco():
    assert len(detect.NAMES) == len(set(detect.NAMES)) == 80
    assert detect.NAMES.index("train") == 6
    assert detect.NAMES[-1] == "toothbrush"


def test_a_grey_picture_is_a_clear_error():
    with pytest.raises(media.ToolError, match="RGB"):
        detect.faces(np.zeros((90, 160), np.uint8))
    with pytest.raises(media.ToolError, match="RGB"):
        detect.objects(np.zeros((90, 160, 3), np.float32))
