"""Verify all CONTACT capture entry points without Blender or a real project."""

import importlib

import pytest

pytest.importorskip("numpy")
bench = importlib.import_module("experiments.contact_film.bench")
element = importlib.import_module("experiments.contact_film.element")
recut = importlib.import_module("experiments.contact_film.recut")
PIN = "ab" * 32
SOURCE = "cc" * 32


@pytest.fixture(params=[(bench, "make"), (element, "film"), (recut, "expose")])
def camera(request, tmp_path, monkeypatch):
    program, render = request.param
    dest = tmp_path / "take"
    args = [] if program is bench else [str(tmp_path / "original"), SOURCE]
    calls = []

    def fake(name, result=None):
        def record(*args):
            calls.append((name, args))
            return result

        monkeypatch.setattr(program, name, record)

    fake(render)
    fake("build", PIN)
    fake("reopen")
    if program is element:
        fake("instructions", ["angle"])
    return program, render, dest, [*args, str(dest)], calls


@pytest.mark.parametrize(
    "options",
    [
        ["--verify"],
        ["--owner", ""],
        ["--owner", "", "--verify"],
        ["--owner", " "],
        ["--verify", "--owner", "d" * 63],
        ["--verify", "--owner", "X" * 64],
    ],
)
def test_reject_before_source_or_destination_access(camera, tmp_path, options):
    program, _, _, args, calls = camera
    with pytest.raises(SystemExit) as error:
        program.main([*args, *options])
    assert error.value.code == 2
    assert not calls and not list(tmp_path.iterdir())


@pytest.mark.parametrize("mode", ["create", "resume", "verify"])
def test_create_resume_and_verify_are_distinct(camera, mode, capsys):
    program, render, dest, args, calls = camera
    if program is not bench:
        (dest.parent / "original").mkdir()
    if mode != "create":
        dest.mkdir()
        args.extend(["--owner", PIN])
    if mode == "verify":
        args.append("--verify")
    program.main(args)
    work = [(name, args) for name, args in calls if name != "instructions"]
    expected = {"create": ["build", render], "resume": [render], "verify": ["reopen"]}
    assert [name for name, _ in work] == expected[mode]
    start = 2 if program is recut else 0
    assert work[-1][1][start : start + 2] == (dest, PIN)
    assert capsys.readouterr().out == (f"VERIFIED {PIN}\n" if mode == "verify" else "")
