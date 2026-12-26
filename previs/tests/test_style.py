"""The style reader, on a clip whose cuts, moves, colours and sound are known."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import detect
import media
import style

W, H, FPS = 640, 272, 24
SECONDS = (2.0, 3.0, 1.5, 2.5)  # locked, a pan right, locked, a push in
pytestmark = pytest.mark.skipif(not (media.YUNET.file.exists() and detect.YOLOX.file.exists()),
                                reason="the detectors are not in the cache")


def wall(seed: int, colour: tuple) -> np.ndarray:
    """A wide mottled wall in shades of one colour."""
    rng, light = np.random.default_rng(seed), np.zeros((500, 1300), np.float32)
    for cells in (9, 30, 90):
        light += cv2.resize(rng.uniform(0.2, 0.45, (cells * 500 // 1300 + 2, cells)
                                        ).astype(np.float32), (1300, 500))
    return np.clip(light[..., None] * np.float32(colour), 0, 255).astype(np.uint8)


@pytest.fixture(scope="module")
def clip(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("style")
    teal, amber, sand = (40, 190, 180), (230, 150, 50), (225, 200, 160)
    with media.Writer(folder / "silent.mp4", W, H, FPS, crf=16) as out:
        for k, seconds in enumerate(SECONDS):
            picture, count = wall(k, (teal, amber, teal, sand)[k]), round(seconds * FPS)
            for n in range(count):
                x = 100 + (W * 0.12 * n / FPS if k == 1 else 0)  # 12 percent of the width a second
                grow = 1.3 ** (n / count) if k == 3 else 1.0
                move = np.float32([[grow, 0, -x * grow + W / 2 * (1 - grow)],
                                   [0, grow, -100 * grow + H / 2 * (1 - grow)]])
                out.write(cv2.warpAffine(picture, move, (W, H), flags=cv2.INTER_LINEAR))
    subprocess.run([*media.FFMPEG, "-i", folder / "silent.mp4", "-f", "lavfi", "-i",
                    f"sine=f=400:r=48000:d={sum(SECONDS)}", "-c:v", "copy", "-c:a", "aac",
                    folder / "one.mp4"], check=True)
    return folder / "one.mp4"


def test_a_known_clip_is_read_back(clip, tmp_path):
    read = style.measure([clip], tmp_path, name="Mottled walls", rights="made here")
    assert read == json.loads((tmp_path / "style.json").read_text())
    assert [round(shot["seconds"], 1) for shot in read["order"]] == list(SECONDS)
    assert read["cuts"]["median"]["value"] == pytest.approx(2.25, abs=0.05)
    assert [shot["camera"] for shot in read["order"]] == ["locked", "moving", "locked", "moving"]
    assert "right" in read["order"][1]["moves"][0] and "in" in read["order"][3]["moves"][0]
    share = {name: sum(one["share"] for one in read["colour"]["palette"]["value"]
                       if name in one["name"]) for name in ("turquoise", "sand")}
    assert share == {"turquoise": pytest.approx(3.5 / 9, abs=0.04),
                     "sand": pytest.approx(2.5 / 9, abs=0.04)}
    assert read["sound"]["loudness"]["value"] < -10
    for name in ("style.md", "palette.png", "cuts.txt", "cuts-1.jpg"):
        assert (tmp_path / name).stat().st_size > 100


def test_a_corrected_cut_list_is_believed(clip, tmp_path):
    listed = tmp_path / "cuts.txt"
    listed.write_text("one.mp4 2.0 6.5\n")
    read = style.measure([clip], tmp_path / "out", cut_list=listed)
    assert [round(shot["seconds"], 1) for shot in read["order"]] == [2.0, 4.5, 2.5]
    assert read["clips"][0]["cuts_checked_by_a_person"]


def test_words_for_a_prompt_hold_no_numbers():
    usual = {"n": 30, "ci95": None, "unit": "", "goes_to": ["words"], "confidence": "medium"}
    said = style.words({"light": {"face": {**usual, "value": 2.6, "usual": [0.3, 1.2]},
                                  "left_share": {**usual, "value": 0.95, "usual": [0.3, 0.7]}},
                        "colour": {"chroma": {**usual, "value": 0.02, "usual": [0.04, 0.09]}}})
    assert said == ["Light comes from the left of the picture and half the face falls into shadow.",
                    "Muted colour."]
    assert not re.search(r"\d", " ".join(said))


def test_a_web_address_is_refused(tmp_path):
    with pytest.raises(media.ToolError, match="only reads files on this"):
        style.measure(["https://example.com/film.mp4"], tmp_path)
