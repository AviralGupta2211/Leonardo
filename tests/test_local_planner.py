"""Small development probes. No native process or renderer required."""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from leonardo.studio import language

# The experiments directory is outside the installed package.
with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
    from experiments import local_planner as planner


@pytest.mark.parametrize(
    "brief",
    [
        "  Blue vase and mug, very slow orbit at dusk.\n",
        "Pan across the lake and forest in moving sunlight at 0.75x",
        "Two bouncing balls with a fixed camera",
    ],
)
def test_direct_is_editable_and_needs_no_runtime(brief, tmp_path):
    result = planner.plan(brief, tmp_path)
    assert result == language.interpret(brief)
    assert result["brief"] == brief
    result["camera"] = "pull"
    assert language.validate(result) is result


@pytest.mark.parametrize(
    "brief",
    [
        "",
        None,
        "\0mug",
        "é" * 751,
        "Some pottery",
        "Some pottery with bounce light",
        "A mug and a spoon",
        "A spaceship at daybreak",
        "A mug and an airplane after dark",
        "A lake beside a cup at daybreak",
        "A mug, vase, teapot and bowl",
        "Bounce and roll a ball",
        "Two mugs",
        "Mugs",
        "A cup and another cup",
        "Four bouncing balls",
        "Red mug and blue vase",
        "Daylight and moonlight on a lake",
        "Moving light and fixed light on a bowl",
        "A mug, slow orbit at 2x",
        "A lake at 4x",
        "A mug, pan then orbit",
        "A vase, orbit and ease nearer",
        "A mug with a high camera angle",
        "A mug and a glass after dark",
        "No vase, only a mug",
        "A cup at daybreak\n/image foo",
    ],
)
def test_abstain_before_inference(brief, tmp_path):
    with pytest.raises(planner.Abstention):
        planner.plan(brief, tmp_path)


def test_descriptive_details_are_visible():
    with pytest.warns(UserWarning, match="ceramic"):
        shot = planner.plan("A ceramic mug", None)
    assert shot["brief"] == "A ceramic mug"


@pytest.fixture
def runner(monkeypatch, tmp_path):
    def simulate(stdout, code=0):
        def run(cmd, **kwargs):
            assert cmd[0] == str(tmp_path / planner.local_critic.RUNNER)
            assert "--offline" in cmd and "--no-mmproj-offload" in cmd
            assert "--image" not in cmd and "--audio" not in cmd and "--video" not in cmd
            assert cmd[cmd.index("--device") + 1] == "none"
            assert cmd[cmd.index("--gpu-layers") + 1] == "0"
            assert kwargs["env"]["HF_HUB_OFFLINE"] == "1"
            assert "LLAMA_ARG_MODEL" not in kwargs["env"]
            assert kwargs["input"].count("\n") == 1
            assert "mug" not in kwargs["input"]
            assert kwargs["timeout"] > 0
            schema = json.loads(cmd[cmd.index("--json-schema") + 1])
            assert schema["additionalProperties"] is False
            assert set(schema["required"]) == set(schema["properties"])
            assert "abstain" in schema["properties"]["camera"]["enum"]
            return subprocess.CompletedProcess(cmd, code, stdout)

        monkeypatch.setenv("LLAMA_ARG_MODEL", "unused")
        monkeypatch.setattr(planner.local_critic, "check_runtime", lambda path: None)
        monkeypatch.setattr(planner.subprocess, "run", run)

    return simulate


def test_normalize_only_cues(runner, tmp_path):
    runner('Running in chat mode\n> echo\n\n{"camera":"push", "light":"sunset"}\n\n> \n')
    brief = "  A blue vase and mug. The lens eases nearer at daybreak. 0.75x\n"
    result = planner.plan(brief, tmp_path)
    assert result == {
        **language.interpret("Blue vase and mug, push at dawn, 0.75x"),
        "brief": brief,
    }
    assert language.validate(result) is result


def test_locked_next_to_light(runner, tmp_path):
    runner('{"camera":"locked","light":"moonlight"}')
    result = planner.plan("A lake. The lens stays put after dark.", tmp_path)
    assert (result["camera"], result["light"]) == ("locked", "moonlight")


def test_normalized_speed_and_moving_light(runner, tmp_path):
    runner('{"camera":"orbit","speed":"slow"}')
    result = planner.plan("Encircle the vase at a measured pace, moving sunlight", tmp_path)
    assert (result["camera"], result["speed"], result["moving_light"]) == ("orbit", 0.6, True)


def test_preserve_pan_direction_and_ball_count():
    result = planner.plan("Pan left across two bouncing balls", None)
    assert (result["camera"], result["direction"], result["count"]) == ("pan", -1, 2)


@pytest.mark.parametrize(
    "answer",
    [
        "{}",
        '{"camera":"abstain"}',
        '{"camera":"pull"}',
        '{"camera":1}',
        '{"camera":"pull","camera":"push"}',
        '{"camera":"push","subjects":["bowl"]}',
        '{"camera":"push"}{}',
        '{"camera":"push"',
        '["push"]',
    ],
)
def test_reject_bad_or_disagreeing_output(runner, tmp_path, answer):
    runner(answer)
    with pytest.raises(planner.Abstention):
        planner.plan("Ease nearer to the mug", tmp_path)


def test_no_silent_recovery(runner, tmp_path):
    brief = "Ease nearer to the mug"
    with pytest.raises(planner.Abstention, match="disabled"):
        planner.plan(brief, None)
    with pytest.raises(ValueError, match="unverified"):
        planner.plan(brief, tmp_path)
    runner('{"camera":"push"}', code=2)
    with pytest.raises(RuntimeError, match="exited 2"):
        planner.plan(brief, tmp_path)
