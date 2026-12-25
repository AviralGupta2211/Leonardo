import json
import sys

import pytest
from PIL import Image, ImageDraw

from leonardo.cli import main
from leonardo.create import loop
from leonardo.create.contract import ContractError
from leonardo.create.loop import CommandAuthor, FileAuthor, Job, Waiting, advance, start, unfence
from tests.test_create_contract import BRIEF, GOOD

PROGRAM = "def build(kit):\n    return {}\n"


class Scripted:
    """Answers from a fixed list and records which files were requested."""

    def __init__(self, **answers):
        self.answers, self.asked, self.requests = answers, [], {}

    def answer(self, request, path):
        self.asked.append(path.name)
        self.requests[path.name] = request.read_text()
        value = self.answers[path.stem.replace("-", "_")]
        value = value.pop(0) if isinstance(value, list) else value
        path.write_text(value if isinstance(value, str) else json.dumps(value))


@pytest.fixture
def blender(monkeypatch):
    """Stand-in workers. A program containing BAD fails one measured check."""

    def launch(script, argument, log, **_):
        log.write_text("")
        if script == "worker.py":
            broken = "CRASH" in (argument / "program.py").read_text()
            result = {"ok": not broken, "error": "NameError: x", "line": 2}
            (argument / "build.json").write_text(json.dumps(result))
            (argument / "scene.blend").write_bytes(b"project")
        elif script == "measure.py":
            bad = "BAD" in (argument / "program.py").read_text()
            row = {"check": "color", "object": "Ball", "passed": not bad, "observed": {"seen": 9}}
            facts = {"ok": True, "frames": [1, 96], "blender": "4.5", "checks": [row]}
            facts["crops"] = []
            (argument / "measure.json").write_text(json.dumps(facts))
        else:
            task = json.loads(argument.read_text())
            for f in task["frames"]:
                im = Image.new("RGB", (task["width"], task["height"]), (90, 120, 150))
                ImageDraw.Draw(im).rectangle((f, 40, f + 160, 200), fill=(230, 180, 60))
                im.save(argument.parent / f"{f:04d}.png")
        return {"exit": 0, "wall_s": 1.0, "network_blocked": True}

    monkeypatch.setattr(loop, "launch", launch)


def test_a_failed_check_is_repaired_and_every_take_is_kept(tmp_path, blender):
    root = start(tmp_path / "job", Job(BRIEF, looks=0))
    author = Scripted(requirements=GOOD, program_1=PROGRAM + "# BAD\n", program_2=PROGRAM)
    result = advance(root, author)
    assert (result["status"], result["take"], result["takes"]) == ("checked", 2, 2)
    assert result["creative_acceptance"] == "not reviewed"
    assert result["unquoted_words"] == ["drops", "bounces", "glows", "softly"]
    assert '"seen": 9' in author.requests["program-2.py"]
    assert "# BAD" in author.requests["program-2.py"]
    assert (root / "take-1/report.json").is_file()
    assert advance(root, FileAuthor()) == result  # finished jobs never run again


def test_guard_and_build_errors_reach_the_author(tmp_path, blender):
    root = start(tmp_path / "job", Job(BRIEF, takes=3, looks=0))
    author = Scripted(
        requirements=GOOD, program_1="import os\n" + PROGRAM, program_2=PROGRAM + "# CRASH\n",
        program_3=PROGRAM + "# BAD\n",
    )  # fmt: skip
    result = advance(root, author)
    assert "import os is not available" in author.requests["program-2.py"]
    assert "NameError: x (program line 2)" in author.requests["program-3.py"]
    assert result["status"] == "unresolved" and result["take"] == 3
    assert [c["check"] for c in result["failed"]] == ["color"]


def test_a_look_can_ask_for_a_better_take_but_never_replaces_a_pass_with_a_failure(
    tmp_path, blender
):
    look = {"verdict": "revise", "defects": ["The rim is cropped"]}
    root = start(tmp_path / "job", Job(BRIEF, takes=2))
    author = Scripted(
        requirements=GOOD, program_1=PROGRAM, look_1=look, program_2=PROGRAM + "# BAD\n"
    )
    result = advance(root, author)
    assert "The rim is cropped" in author.requests["program-2.py"]
    assert (result["status"], result["take"]) == ("checked", 1)


def test_requirements_lock_and_retry(tmp_path, blender):
    vague = {**GOOD, "checks": GOOD["checks"][:1]}
    root = start(tmp_path / "job", Job(BRIEF, looks=0))
    author = Scripted(requirements=[vague, GOOD], program_1=PROGRAM + "# BAD\n")
    with pytest.raises(KeyError):  # no answer scripted for the second program
        advance(root, author)
    assert "at least three" in author.requests["requirements.json"]
    (root / "requirements.json").write_text(json.dumps({**GOOD, "airborne": []}))
    with pytest.raises(ContractError, match="locked"):
        advance(root, author)


def test_a_program_cannot_change_after_it_ran(tmp_path, blender):
    root = start(tmp_path / "job", Job(BRIEF, looks=0))
    with pytest.raises(KeyError):
        advance(root, Scripted(requirements=GOOD, program_1=PROGRAM + "# BAD\n"))
    (root / "program-1.py").write_text(PROGRAM)
    with pytest.raises(ValueError, match="changed after it ran"):
        advance(root, Scripted())


def test_file_author_waits_and_resumes(tmp_path, blender, monkeypatch, capsys):
    out = tmp_path / "job"
    monkeypatch.setattr(sys, "argv", ["leonardo", "create", str(out), "--brief", BRIEF])
    with pytest.raises(SystemExit) as stop:
        main()
    assert stop.value.code == 4
    need = json.loads(capsys.readouterr().out)
    assert need["status"] == "waiting" and need["write"].endswith("requirements.json")
    (out / "requirements.json").write_text(json.dumps(GOOD))
    with pytest.raises(Waiting) as wait:
        advance(out, FileAuthor())
    assert wait.value.path.name == "program-1.py"


def test_command_author_reads_stdin_and_unwraps_one_block(tmp_path):
    request, path = tmp_path / "request.md", tmp_path / "answer.py"
    request.write_text("hello")
    code = "import sys; print('Sure:\\n```python\\n' + sys.stdin.read() + '\\n```\\nDone')"
    author = CommandAuthor(f'{sys.executable} -c "{code}"')
    author.answer(request, path)
    assert path.read_text() == "hello\n"
    assert unfence("plain") == "plain\n"
    with pytest.raises(RuntimeError, match="exit 3"):
        CommandAuthor(f'{sys.executable} -c "raise SystemExit(3)"').answer(request, path)


def test_picture_checks_catch_black_flat_and_frozen_frames(tmp_path):
    for f, color in ((1, (0, 0, 0)), (2, (0, 0, 0))):
        Image.new("RGB", (32, 32), color).save(tmp_path / f"{f:04d}.png")
    rows = {c["check"]: c["passed"] for c in loop.picture_checks(tmp_path, [1, 2], True)}
    assert rows == {"exposure": False, "contrast": False, "picture_moves": False}


@pytest.mark.parametrize(
    "bad", [{"brief": " "}, {"seconds": 0}, {"seconds": float("nan")}, {"fps": 5}, {"takes": 0}]
)
def test_job_limits(tmp_path, bad):
    with pytest.raises(ValueError):
        start(tmp_path / "job", Job(**{"brief": BRIEF, **bad}))
    assert not (tmp_path / "job").exists()
