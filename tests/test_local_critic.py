"""Local critic contract tests. No runner, network, model or render is needed."""

import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / "experiments" / "local_critic.py"
spec = importlib.util.spec_from_file_location("local_critic", SCRIPT)
critic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(critic)

ANSWER = {
    "evidence": "The gold circle fills the frame.",
    "fit": "partial",
    "reason": "There is no blue background.",
    "suggestion": "Try a blue backdrop.",
    "uncertainty": "Motion cannot be checked.",
}


@pytest.mark.parametrize("count, chosen", [(4, [1, 33, 64, 96]), (3, [1, 49, 96])])
def test_sample_by_number_without_loading_the_whole_directory(tmp_path, count, chosen):
    for number in range(96, 0, -1):
        (tmp_path / f"frame_{number}.png").touch()
    for other in ("cover.png", ".frame_1.png", "frame_20.txt"):
        (tmp_path / other).touch()
    (tmp_path / "folder_200.jpg").mkdir()
    total, paths = critic.select_frames(tmp_path, count)
    assert total == 96
    assert [path.name for path in paths] == [f"frame_{i}.png" for i in chosen]


def test_sequence_must_have_three_distinct_frames(tmp_path):
    for n in (10, 40):
        (tmp_path / f"{n}.png").touch()
    with pytest.raises(ValueError, match="at least three"):
        critic.select_frames(tmp_path, 4)
    (tmp_path / "20.PNG").touch()
    assert [f.stem for f in critic.select_frames(tmp_path, 4)[1]] == ["10", "20", "40"]
    (tmp_path / "other_010.jpeg").touch()
    with pytest.raises(ValueError, match="Ambiguous"):
        critic.select_frames(tmp_path, 4)


def test_contact_sheet_is_ordered_and_does_not_crop_or_stretch(tmp_path):
    paths = [tmp_path / f"{n}.png" for n in range(4)]
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    for i, path in enumerate(paths):
        Image.new("RGB", (80, 40) if i != 2 else (20, 40), colors[i]).save(path)
    sheet = critic.contact_sheet(paths)
    assert sheet.size == (160, 144)
    assert [sheet.getpixel((x, y)) for y in (50, 122) for x in (40, 120)] == colors
    assert sheet.getpixel((2, 122)) == critic.BACKGROUND
    assert sheet.getpixel((79, 71)) == colors[0]
    assert sheet.crop((0, 0, 80, 32)).getextrema()[0][1] == 255
    stack = critic.contact_sheet(paths[:3])
    assert stack.size == (80, 216)
    assert stack.getpixel((40, 200)) == colors[2]


def test_single_image_loses_metadata_and_composites_alpha(tmp_path):
    image = tmp_path / "unlabelled.png"
    tile = Image.new("RGBA", (2400, 1200), (255, 0, 0, 0))
    exif = Image.Exif()
    exif[270] = "private description"
    tile.save(image, exif=exif)
    total, frames = critic.select_frames(image, 4)
    assert (total, frames) == (1, [image])
    sheet = critic.contact_sheet(frames)
    assert sheet.size == (1024, 512)
    assert sheet.mode == "RGB" and not sheet.getexif()
    assert sheet.getpixel((100, 100)) == critic.BACKGROUND


def test_unverified_runner_and_partial_weights_rejected(tmp_path, monkeypatch):
    runner = tmp_path / critic.RUNNER
    runner.parent.mkdir()
    runner.write_bytes(b"test stub")
    with pytest.raises(ValueError, match="unverified"):
        critic.check_runtime(tmp_path)
    monkeypatch.setattr(critic, "RUNNER_SHA256", hashlib.sha256(runner.read_bytes()).hexdigest())
    (tmp_path / critic.MODEL).write_bytes(b"partial download")
    with pytest.raises(ValueError, match="wrong-size"):
        critic.check_runtime(tmp_path)


def test_rejects_invalid_inputs_before_inference(tmp_path, monkeypatch):
    monkeypatch.setattr(critic, "check_runtime", lambda _: None)
    monkeypatch.setattr(critic, "infer", lambda *_: pytest.fail("unexpected inference"))
    bad_image = tmp_path / "broken.png"
    bad_image.write_bytes(b"not a PNG")
    with pytest.raises(OSError):
        critic.review(bad_image, "Sun", tmp_path, 4, False, None)
    with pytest.raises(ValueError, match="new output"):
        critic.review(bad_image, "Sun", tmp_path, 4, False, tmp_path)
    with pytest.raises(ValueError, match="brief"):
        critic.review(bad_image, "é" * 751, tmp_path, 4, False, None)
    assert bad_image.read_bytes() == b"not a PNG"
    assert not list(tmp_path.glob("critic-*"))


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "{}",
        "incomplete {",
        "[]",
        '{"fit":"matches"}',
        json.dumps(dict(ANSWER, evidence=" ")),
        json.dumps(dict(ANSWER, suggestion=1)),
        json.dumps(dict(ANSWER, fit="pass")),
        json.dumps(dict(ANSWER, extra=True)),
    ],
)
def test_never_accepts_invalid_judgments(bad):
    with pytest.raises(ValueError, match="invalid"):
        critic.parse_critique(bad)


def test_cli_uses_local_files_and_isolated_environment(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(critic, "check_runtime", lambda _: None)
    monkeypatch.setenv("LLAMA_ARG_MODEL_URL", "https://example.invalid/model")
    monkeypatch.setenv("HF_TOKEN", "never-pass-along")
    out = tmp_path / "new review"
    for index in range(4):
        Image.new("RGB", (64, 40)).save(tmp_path / f"frame_{index:04d}.png")
    brief = tmp_path / "brief.txt"
    target = 'A blue sky with "gold" – $(echo test)'
    brief.write_text(target, encoding="utf-8")

    def fake_run(cmd, **kwargs):
        work = Path(kwargs["cwd"])
        assert work.parent == tmp_path.resolve()
        assert cmd[0] == str(tmp_path.resolve() / critic.RUNNER)
        assert "--offline" in cmd and "--no-mmproj-offload" in cmd
        assert cmd[cmd.index("-m") + 1] == str(tmp_path.resolve() / critic.MODEL)
        assert cmd[cmd.index("--mmproj") + 1] == str(tmp_path.resolve() / critic.PROJECTOR)
        assert "-hf" not in cmd and target not in " ".join(cmd)
        assert kwargs["env"]["HF_HUB_OFFLINE"] == "1"
        assert {"LLAMA_ARG_MODEL_URL", "HF_TOKEN"}.isdisjoint(kwargs["env"])
        assert kwargs["stdin"] == subprocess.DEVNULL and not kwargs.get("shell")
        assert kwargs["timeout"] > 0
        prompt = (work / cmd[cmd.index("-f") + 1]).read_text(encoding="utf-8")
        assert json.dumps(target, ensure_ascii=False) in prompt and "Four sampled" in prompt
        assert "frame_0000" not in prompt
        with Image.open(work / cmd[cmd.index("--image") + 1]) as sheet:
            assert sheet.size == (128, 144)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(ANSWER), "model log")

    monkeypatch.setattr(critic.subprocess, "run", fake_run)
    critic.main(
        [str(tmp_path), "--runtime", str(tmp_path), "--brief-file", str(brief), "--out", str(out)]
    )
    report = json.loads(capsys.readouterr().out)
    assert report == json.loads((out / "critique.json").read_text())
    assert report["critique"] == ANSWER and report["brief"] == target
    assert report["input_count"] == 4 and report["samples"]["D"] == "frame_0003.png"
    assert report["sheet_sha256"] == hashlib.sha256((out / "sheet.png").read_bytes()).hexdigest()
    assert "Advisory" in report["limitations"]
    assert not list(tmp_path.glob("critic-*"))


@pytest.mark.parametrize("failure", ["timeout", "nonzero", "bad_json"])
def test_runner_failure_is_not_a_review(tmp_path, monkeypatch, capsys, failure):
    monkeypatch.setattr(critic, "check_runtime", lambda _: None)
    source = tmp_path / "still.png"
    Image.new("RGB", (64, 40)).save(source)
    out = tmp_path / "failed"

    def fail(cmd, **kwargs):
        assert "--no-mmproj-offload" not in cmd
        assert "one still" in (kwargs["cwd"] / "prompt.txt").read_text()
        if failure == "timeout":
            raise subprocess.TimeoutExpired(cmd, 240)
        if failure == "nonzero":
            return subprocess.CompletedProcess(cmd, 1, json.dumps(ANSWER), "failed to load")
        return subprocess.CompletedProcess(cmd, 0, "{", "")

    monkeypatch.setattr(critic.subprocess, "run", fail)
    with pytest.raises(SystemExit) as error:
        critic.main(
            [
                str(source),
                "--runtime",
                str(tmp_path),
                "--brief",
                "Sun",
                "--metal",
                "--out",
                str(out),
            ]
        )
    assert error.value.code == 2
    assert not capsys.readouterr().out
    assert not out.exists() and not list(tmp_path.glob("critic-*"))
