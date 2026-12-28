"""Offline controls for the directed Iris rehearsal. No Blender or model downloads."""

import json
import shutil
import wave

import pytest

from experiments.iris import edit, finish, titles


def test_sources_include_both_trim_handles():
    count = 0
    for i, (folder, _, lo, hi, _, _) in enumerate(edit.layout(61), 1):
        if folder == "Overlays":
            continue
        count += hi - lo
        for cut in range(57, 66):
            for f in range(1, 361):
                if finish.pick(f, cut) == i:
                    assert lo <= f < hi
    assert count == 392
    assert [f for f in range(1, 361) if finish.pick(f, 61) != finish.pick(f, 65)] == [
        61,
        62,
        63,
        64,
    ]
    for frame, cut in ((0, 61), (361, 61), (121, 56), (266, 66)):
        with pytest.raises(ValueError):
            finish.pick(frame, cut)


def test_title_safe_area_alpha_and_hold():
    assert titles.title(277).getbbox() is None
    word = titles.title(315)
    x, y, u, v = word.getbbox()
    assert x > 1030 and y > 108 and u < 1728 and v < 972
    assert word.mode == "RGBA" and word.getchannel("A").getextrema() == (0, 255)
    assert word.tobytes() == titles.title(360).tobytes()
    assert word.tobytes() != titles.title(296).tobytes()


def test_code_values_and_alpha():
    np = pytest.importorskip("numpy")
    rgb = np.array([[[1001, 65535, 7]] * 3], dtype=np.uint16)
    rgba = np.array([[[255, 255, 0, 0], [0, 0, 255, 128], [255, 0, 0, 255]]], dtype=np.uint8)
    actual = finish.composite(rgb, rgba)
    assert actual.tolist() == [[[1001, 65535, 7], [499, 32639, 32899], [65535, 0, 0]]]
    with pytest.raises(ValueError):
        finish.composite(rgb.astype("uint8"), rgba)


def test_editor_silent_padding_only(tmp_path):
    np = pytest.importorskip("numpy")
    tracks = tmp_path / "Audio"
    tracks.mkdir()

    def write(name, n, padded=False, shift=0):
        data = np.zeros((n, 2), dtype="<i2")
        if name in ("Mix", "Editor", "Contacts"):
            data[214000 + shift] = (18211, 7707)
        if padded:
            data[-1] = (0, 2)
        with wave.open(str(tracks / f"{name}.wav"), "wb") as audio:
            audio.setparams((2, 2, 48000, 0, "NONE", ""))
            audio.writeframes(data.tobytes())

    for name in ("Mix", "Contacts", "Air", "Focus", "Blades", "Mount"):
        write(name, 720000)
    editor = tracks / "Editor.wav"
    write("Editor", 720128)
    report = finish.verify_mix(tmp_path, editor)
    assert report["editor_silent_padding"] == 128
    assert report["max_pcm_delta"] == 0
    for n, pad, offset in (
        (719999, False, 0),
        (720128, True, 0),
        (720128, False, 1),
        (721024, False, 0),
    ):
        write("Editor", n, pad, offset)
        with pytest.raises(ValueError):
            finish.verify_mix(tmp_path, editor)


def test_cut_comparison_rejects_one_frame_or_stem_regression():
    def row(cut):
        data = [str(finish.pick(i, cut)) for i in range(1, 361)]
        return {"lossless": data, "preview": data.copy(), "mix": {"samples": 720000}}

    results = [row(i) for i in (61, 65, 61)]
    assert finish.compare(results)["preview"]["changed"] == [61, 62, 63, 64]
    for i, key in ((1, "lossless"), (2, "preview")):
        broken = [row(i) for i in (61, 65, 61)]
        broken[i][key][64] = "other"
        with pytest.raises(ValueError):
            finish.compare(broken)
    results[1]["mix"]["samples"] -= 1
    with pytest.raises(ValueError):
        finish.compare(results)


def test_reject_stale_handle_and_wrong_scene(tmp_path):
    def write(path, value):
        path.write_text(json.dumps(value))

    scene = tmp_path / "Scene.blend"
    scene.write_bytes(b"mock")
    ident = finish.sha(scene)
    sources = {
        n: finish.sha(finish.HERE / n)
        for n in ("scene.py", "diaphragm.py", "barrel.py", "closeup.csv")
    }
    write(
        tmp_path / "scene.json",
        {"sha256": ident, "width": 1920, "samples": 144, "sources": sources},
    )
    for i, (folder, _, lo, hi, _, _) in enumerate(edit.layout(61), 1):
        if folder == edit.TITLE:
            continue
        dr = tmp_path / folder
        dr.mkdir(parents=True)
        for f in range(lo, hi):
            pic = dr / f"{f:04}.png"
            pic.write_bytes(f"{i} {f}".encode())
            write(
                pic.with_suffix(".json"),
                {"frame": f, "shot": i, "sha256": finish.sha(pic), "scene": ident, "seconds": 1.25},
            )
    assert finish.plates(tmp_path)["seconds"] == 490
    shutil.copyfile(tmp_path / "Plates/02/0064.png", tmp_path / "Plates/01/0064.png")
    with pytest.raises(ValueError, match="stale"):
        finish.plates(tmp_path)
    scene.write_bytes(b"edited")
    with pytest.raises(ValueError, match="changed scene"):
        finish.plates(tmp_path)
