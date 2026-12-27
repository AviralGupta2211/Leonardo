"""Synthetic operator runs. The Blender process and the finishing pipeline are doubles."""

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.iris import __main__ as runner
from experiments.iris import finish


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as file:
        file.write(data if isinstance(data, str) else json.dumps(data))
    return digest(path)


def author(root, **changes):
    identity = write(root / "Scene.blend", "owned scene")
    spec = {
        "width": 1920,
        "samples": 144,
        "gain": 0.012,
        "objects": 27,
        "blender": "4.5.18 LTS",
        "sha256": identity,
        "sources": {
            n: digest(finish.HERE / n)
            for n in ("scene.py", "barrel.py", "diaphragm.py", "closeup.csv")
        },
    }
    write(root / "scene.json", spec | changes)
    return identity


def plate(root, number, device="Apple M2 Max", *, folder=1, **changes):
    path = root / f"Plates/{folder:02}/{number:04}.png"
    row = {
        "shot": folder,
        "frame": number,
        "hardware": device,
        "seconds": 2,
        "scene": digest(root / "Scene.blend"),
        "sha256": write(path, f"plate {number}" if folder == 1 else f"{folder}/{number}"),
    }
    write(path.with_suffix(".json"), row | changes)
    return path


def publish(root):
    """Minimal original release for the real identity checks, with one synthetic picture."""
    screen = root / "Screen"
    exposures = {
        "scene": digest(root / "Scene.blend"),
        "scene_manifest": digest(root / "scene.json"),
    }
    takes, deliveries = [], {}
    for name, cut in finish.TAKES:
        project = write(root / f"{name}.blend", name)
        if name != "Undo":
            folder = screen / name
            picture = write(folder / "Pictures/0001.png", name)
            signature = hashlib.sha256(picture.encode()).hexdigest()
            archive = folder / "Delivery"
            movies = {n: {"sha256": write(archive / n, n)} for n in ("Iris.mp4", "Master.mov")}
            deliveries[name] = {"files": movies}
            write(archive / "delivery.json", deliveries[name])
        else:
            signature = takes[0]["picture_files"]
        takes.append({"name": name, "cut": cut, "project": project, "picture_files": signature})
    return write(
        screen / "production.json",
        {"exposures": exposures, "takes": takes, "deliveries": deliveries},
    )


@pytest.fixture
def job(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    checkout = base / "checkout"
    (checkout / "output").mkdir(parents=True)
    binary = base / "trusted blender"
    binary.touch(mode=0o700)
    state = SimpleNamespace(
        root=base / "take with spaces", binary=binary, calls=[], device=None, fail=False
    )

    def blender(command, **kwargs):
        assert not kwargs.get("shell")
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert command[:9] == [
            binary,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            finish.HERE / "scene.py",
            "--",
        ]
        action, location, *options = command[9:]
        assert Path(location) == state.root
        state.calls.append((action, *options))
        if action == "make":
            assert state.root.parent.is_dir() and not state.root.exists()
            author(state.root)
        else:
            assert action == "render"
            if state.device:
                plate(state.root, 2, state.device)
        return subprocess.CompletedProcess(
            command, int(state.fail and action == "render"), stdout="stopped"
        )

    def complete(root, program, *, check):
        assert (root, program) == (state.root, binary)
        state.calls.append(("finish", check))
        if not check:
            publish(root)

    monkeypatch.setattr(runner, "CHECKOUT", checkout)
    monkeypatch.setattr(finish, "FRAMES", (1,))
    monkeypatch.setattr(subprocess, "run", blender)
    monkeypatch.setattr(finish, "finish", complete)
    return state


def invoke(job, action, *args):
    runner.main([action, str(job.root), *args, "--blender", str(job.binary)])


def blocked(job, action, *args):
    with pytest.raises(SystemExit) as error:
        invoke(job, action, *args)
    assert error.value.code != 0
    assert not job.calls


@pytest.mark.parametrize("internal", [False, True])
def test_build_and_verify(job, capsys, internal):
    if internal:
        job.root = runner.CHECKOUT / "output/first"
    invoke(job, "build")
    assert job.calls == [
        ("make", "--width", "1920", "--samples", "144", "--gain", "0.012"),
        ("render", "--device", "metal"),
        ("finish", False),
    ]
    release = digest(job.root / "Screen/production.json")
    assert capsys.readouterr().out.splitlines() == [
        f"Scene.blend SHA256 {digest(job.root / 'Scene.blend')}",
        f"Screen/production.json SHA256 {release}",
    ]
    job.calls.clear()
    invoke(job, "verify", release)
    assert job.calls == [("finish", True)]
    assert capsys.readouterr().out.strip() == f"Screen/production.json SHA256 {release}"


def test_interrupted_build_preserves_pin_and_resumes_cpu(job, capsys):
    job.device, job.fail = "CPU", True
    with pytest.raises(SystemExit):
        invoke(job, "build", "--device", "cpu")
    pin = digest(job.root / "Scene.blend")
    assert capsys.readouterr().out.strip() == f"Scene.blend SHA256 {pin}"
    assert not (job.root / "Screen").exists()
    job.calls.clear()
    job.fail, job.device = False, None
    invoke(job, "resume", pin, "--device", "cpu")
    assert job.calls == [("render", "--device", "cpu"), ("finish", False)]
    assert (job.root / "Plates/01/0002.png").read_text() == "plate 2"


@pytest.mark.parametrize("device", ["Apple M2 Max", "Apple M3 Max"])
def test_new_receipts_must_match_exact_old_metal_device(job, device):
    pin = author(job.root)
    old = plate(job.root, 1)
    job.device = device
    if device == "Apple M2 Max":
        invoke(job, "resume", pin)
        assert job.calls[-1] == ("finish", False)
    else:
        with pytest.raises(SystemExit):
            invoke(job, "resume", pin)
        assert job.calls == [("render", "--device", "metal")]
        assert not (job.root / "Screen").exists()
        assert old.read_text() == "plate 1"
        assert old.with_name("0002.png").read_text() == "plate 2"


@pytest.mark.parametrize(
    "case", ["occupied", "source", "metadata", "linked", "dangling", "traversal"]
)
def test_build_never_redirects_or_reuses(job, case):
    base = job.root.parent
    if case == "occupied":
        write(job.root / "old", "keep")
    elif case == "source":
        job.root = runner.CHECKOUT / "experiments/iris/fresh"
        job.root.parent.mkdir(parents=True)
    elif case == "metadata":
        job.root = runner.CHECKOUT / "output/.git/inside"
        job.root.parent.mkdir()
    elif case == "linked":
        (base / "link").symlink_to(runner.CHECKOUT / "output", target_is_directory=True)
        job.root = base / "link/new"
    elif case == "dangling":
        job.root.symlink_to(base / "missing")
    else:
        job.root = runner.CHECKOUT / "output/../new"
    blocked(job, "build")
    if case == "occupied":
        assert (job.root / "old").read_text() == "keep"


@pytest.mark.parametrize("case", ["relative", "linked", "nonexecutable"])
def test_binary_must_be_explicit_and_physical(job, case):
    if case == "relative":
        job.binary = Path("blender")
    elif case == "linked":
        alias = job.binary.with_name("alias")
        alias.symlink_to(job.binary)
        job.binary = alias
    else:
        job.binary.chmod(0o600)
    blocked(job, "build")


@pytest.mark.parametrize("action", ["resume", "verify"])
@pytest.mark.parametrize("pin", ["bad", "0" * 64])
def test_reject_pin_before_parsing_any_record(job, action, pin, monkeypatch):
    author(job.root)
    if action == "verify":
        write(job.root / "Screen/production.json", "{")
    monkeypatch.setattr(runner, "read", lambda path: pytest.fail(f"read {path} before pin"))
    blocked(job, action, pin)


@pytest.mark.parametrize(
    "change",
    [
        {"width": 960},
        {"samples": 145},
        {"gain": 0.01},
        {"objects": False},
        {"blender": "4.4"},
        {"sources": {}},
        {"sha256": "0" * 64},
        {"owner": "alternate"},
    ],
)
def test_resume_rejects_scene_drift(job, change):
    blocked(job, "resume", author(job.root, **change))


@pytest.mark.parametrize(
    "change",
    [
        {"frame": True},
        {"shot": 2},
        {"seconds": 0},
        {"hardware": "CPU"},
        {"hardware": "CUDA"},
        {"hardware": "Apple M2 Max, Apple M3 Max"},
        {"hardware": ""},
        {"sha256": "0" * 64},
        {"scene": "another scene"},
    ],
)
def test_bad_old_pair_prevents_even_the_first_missing_frame(job, change):
    pin = author(job.root)
    previous = plate(job.root, 3, **change)
    blocked(job, "resume", pin)
    assert previous.read_text() == "plate 3"


@pytest.mark.parametrize(
    "path",
    [
        "Screen",
        "Cut.blend",
        "Plates/01/0001.png",
        "Plates/01/0001.json",
        "Plates/06/0350.json",
        "Plates/01/0300.png",
    ],
)
def test_interrupted_or_occupied_outputs_are_preserved(job, path):
    pin = author(job.root)
    write(job.root / path, "untouched")
    blocked(job, "resume", pin)
    assert (job.root / path).read_text() == "untouched"


@pytest.mark.parametrize("path", ["Screen", "Plates", "Plates/01", "Audio", "Overlays"])
def test_resume_rejects_redirected_outputs(job, path):
    pin = author(job.root)
    link = job.root / path
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(job.root.parent / "absent", target_is_directory=True)
    blocked(job, "resume", pin)
    assert link.is_symlink()


def test_resume_rejects_preexisting_mixed_hardware(job):
    pin = author(job.root)
    plate(job.root, 1)
    plate(job.root, 2, "Apple M3 Max")
    blocked(job, "resume", pin)


@pytest.mark.parametrize(
    "path", ["Scene.blend", "scene.json", "Plates/01/0001.png", "Plates/01/0001.json"]
)
def test_resume_rejects_hardlinks(job, path):
    pin = author(job.root)
    plate(job.root, 1)
    (job.root / "alias").hardlink_to(job.root / path)
    blocked(job, "resume", pin)


@pytest.mark.parametrize(
    "path",
    [
        "Scene.blend",
        "scene.json",
        "Cut.blend",
        "Revision.blend",
        "Undo.blend",
        "Screen/Cut/Pictures/0001.png",
        "Screen/Revision/Delivery/Master.mov",
    ],
)
def test_verify_pins_projects_before_reopening(job, path):
    author(job.root)
    pin = publish(job.root)
    with (job.root / path).open("a") as stream:
        stream.write("changed")
    blocked(job, "verify", pin)


@pytest.mark.parametrize("path", ["Screen/production.json", "Screen/Cut/Delivery/Iris.mp4"])
def test_verify_rejects_linked_release(job, path):
    author(job.root)
    pin = publish(job.root)
    (job.root / "alias").hardlink_to(job.root / path)
    blocked(job, "verify", pin)


def test_verify_never_accepts_a_device_or_an_incomplete_receipt(job):
    author(job.root)
    pin = write(job.root / "Screen/production.json", "{")
    blocked(job, "verify", pin, "--device", "cpu")
    blocked(job, "verify", pin)


def test_resume_one_gap_with_every_handle(job):
    pin = author(job.root)
    for shot, (start, end) in enumerate(
        ((1, 64), (57, 136), (129, 208), (201, 280), (273, 360)), 1
    ):
        for frame in range(start, end + 1):
            if (shot, frame) != (1, 2):
                plate(job.root, frame, folder=shot)
    job.device = "Apple M2 Max"
    invoke(job, "resume", pin)
    assert job.calls == [("render", "--device", "metal"), ("finish", False)]
    result = finish.plates(job.root)
    assert result["plates"] == 392
    assert [shot["frames"] for shot in result["shots"]] == [64, 80, 80, 80, 88]


@pytest.mark.parametrize("invalid", ["{", "[]", "{}"])
def test_bad_receipt_stops_before_render(job, invalid):
    pin = author(job.root)
    write(job.root / "Plates/05/0360.png", "last")
    write(job.root / "Plates/05/0360.json", invalid)
    blocked(job, "resume", pin)


def test_resume_cannot_switch_metal_to_cpu(job):
    pin = author(job.root)
    plate(job.root, 1)
    blocked(job, "resume", pin, "--device", "cpu")


def test_changed_release_never_reports_success(job, monkeypatch, capsys):
    author(job.root)
    pin = publish(job.root)

    def changed(root, program, *, check):
        assert check
        with (root / "Screen/production.json").open("a") as stream:
            stream.write(" ")

    monkeypatch.setattr(finish, "finish", changed)
    with pytest.raises(SystemExit):
        invoke(job, "verify", pin)
    assert "SHA256" not in capsys.readouterr().out


def test_one_command_on_a_checkout_without_output(job, monkeypatch):
    clean = job.root.parent / "pristine"
    clean.mkdir()
    monkeypatch.setattr(runner, "CHECKOUT", clean)
    job.root = clean / "output/first"
    invoke(job, "build")
    assert (job.root / "Screen/production.json").is_file()
