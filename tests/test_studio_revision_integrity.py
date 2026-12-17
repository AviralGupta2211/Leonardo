"""Host-only layout and revision checks with synthetic observations and pixel bands."""

import json
import runpy
import sys
from copy import deepcopy
from dataclasses import asdict
from itertools import islice
from pathlib import Path
from random import Random
from types import SimpleNamespace

import pytest
from PIL import Image

from experiments import art_revision as trial
from leonardo.studio.intent import parse
from leonardo.studio.language import interpret
from leonardo.studio.revision import revise
from leonardo.studio.runtime import Settings, read, sha, write

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "evidence/09-study/initial"
REQUEST = read(STUDY / "required.json")["revision"]["request"]


@pytest.mark.parametrize(
    "art, height",
    [
        (None, 17.0),
        ({"bare_ground": False, "palette": {}}, 17.0),
        ({"sun": "low"}, 1.65),
        ({"eye": "low"}, 0.75),
        ({"eye": "high"}, 32.0),
    ],
)
def test_sky_tint_preserves_forest_layout(monkeypatch, art, height):
    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "mathutils.noise", SimpleNamespace(noise=lambda xyz: 0.0))
    landscape = runpy.run_path(str(ROOT / "src/leonardo/studio/landscape.py"))
    plan = interpret("A simple pine forest")
    if art is not None:
        plan["art"] = art
    backup = deepcopy(plan)
    revised = revise(plan, "Make the sky lavender")
    assert plan == backup
    assert revised == dict(plan, art={**(art or {}), "sky": "lavender"})
    before, after = (landscape["_Valley"](p) for p in (plan, revised))
    assert before.eye == height
    assert before.camera() == after.camera()
    assert (before.close, before.grove) == (after.close, after.grove)
    for point in ((0, 5), (15, 35), (-21, 80)):
        assert before.ground(*point) == after.ground(*point)

    def trees(valley):
        return list(islice(landscape["_stands"](valley, Random(42)), 12))

    assert trees(before) == trees(after)


@pytest.fixture
def lake():
    return parse(read(STUDY / "sealed.json")["n2"])


def test_only_the_source_color_is_excluded_from_target_agreement(lake):
    backup = deepcopy(lake)
    for request in (
        "Make the lake reflection blue and change the sky from peach to lavender",
        "Make the lake reflection peach and change the sky from peach to lavender",
        "Make the lake reflection lavender and change the sky from peach to",
        "Change the sky from peach to lavender and the lake reflection blue",
        "Change the sky from peach to lavender and its river reflection",
    ):
        with pytest.raises(ValueError):
            revise(lake, request)
    same = "Make the lake reflection lavender and change the sky from peach to lavender"
    assert revise(lake, same) == revise(lake, REQUEST)
    assert lake == backup


def _take(root, plan, *, edited=False, change=None, status="technical_pass"):
    folder = root / "take-00"
    (folder / "frames").mkdir(parents=True)
    settings = asdict(Settings(width=320, frames=3))
    write(folder / "settings.json", settings)
    write(folder / "plan.json", plan)
    (folder / "shot.blend").write_bytes(plan["art"].get("sky", "").encode())
    frames = []
    for i in range(1, 4):
        row = {
            "frame": i,
            "camera_position": [0.0, -float(i), 0.75],
            "camera_rotation": [1, 0, 0, 0],
            "projection": [[1, 0], [0, 1]],
            "lens_mm": 32.0,
            "clip_range": [0.05, 5000.0],
            "world_bounds": [0, 0, 0, 1, 2, 3],
            "heroes": {
                name: {"visible": True, "bottom": 0.0}
                for name in ("Hero.Lake", "Hero.Mountain.Spurs", "Hero.Mountain.Divide")
            },
            "sun_direction": [0, 0, -1],
        }
        picture = Image.new("RGB", (320, 180), "purple" if edited else "orange")
        if i == 2 and change:
            change(row, picture)
        frames.append(row)
        picture.save(folder / "frames" / f"frame_{i:04}.png")
    write(
        folder / "geometry.json",
        {"passed": True, "frames": frames, "family": "landscape", "camera": "pull"},
    )
    hashes = {str(p.relative_to(folder)): sha(p) for p in folder.rglob("*") if p.is_file()}
    write(folder / "checksums.json", hashes)
    item = {
        "take": folder.name,
        "project": hashes["shot.blend"],
        "evidence": sha(folder / "checksums.json"),
        "technical_pass": status == "technical_pass",
        "settings": settings,
    }
    result = {
        "plan": plan,
        "status": status,
        "selected": folder.name,
        "takes": [item],
        "elapsed_s": 0.1,
    }
    write(root / "report.json", result)
    return result


@pytest.fixture
def experiment(tmp_path, monkeypatch, lake):
    source, out = tmp_path / "original", tmp_path / "edit"
    _take(source, lake)

    def execute(**options):
        def render(plan, target, cfg, *, repairs):
            assert repairs == 0 and cfg.frames == 3
            return _take(target, plan, edited=True, **options)

        monkeypatch.setattr(trial, "run", render)
        code = trial.main([str(source), str(out), "--requirements", str(STUDY / "required.json")])
        result = read(out / "edit.json")
        assert result["original_preserved"] is True
        assert result["original_sha256"] == sha(source / "take-00/shot.blend")
        assert result["new_sha256"] == sha(out / "take-00/shot.blend")
        assert (code == 0) == result["revision_passed"] == (result["status"] == "technical_pass")
        return result

    return execute


@pytest.mark.parametrize("status", ["technical_pass", "unresolved"])
def test_revision_also_requires_a_passing_render(experiment, status):
    result = experiment(status=status)
    assert result["geometry_stable"] and result["both_bands_cooler"]
    assert result["render_status"] == status
    assert result["revision_passed"] is (status == "technical_pass")


@pytest.mark.parametrize(
    "field",
    [
        "camera_position",
        "camera_rotation",
        "projection",
        "lens_mm",
        "clip_range",
        "world_bounds",
        "heroes",
        "sun_direction",
    ],
)
def test_protected_drift_on_one_frame_fails_revision(experiment, field):
    def change(row, picture):
        if field == "heroes":
            row[field]["Hero.Lake"]["bottom"] += 0.1
        elif field == "lens_mm":
            row[field] += 0.1
        elif field == "projection":
            row[field][0][0] += 1
        else:
            row[field][0] += 1

    result = experiment(change=change)
    assert result["render_status"] == "technical_pass" and result["both_bands_cooler"]
    assert result["differences"] == {field: [2]}
    assert not result["revision_passed"]


@pytest.mark.parametrize("band,box", [("sky", (80, 0, 240, 23)), ("water", (134, 108, 185, 136))])
def test_one_unchanged_band_on_one_frame_fails_revision(experiment, band, box):
    result = experiment(change=lambda row, picture: picture.paste("orange", box))
    assert result["geometry_stable"] and not result["revision_passed"]
    assert result["blue_minus_red_shift"][band][1] == 0


@pytest.mark.parametrize("columns,passed", [(16, False), (17, True)])
def test_strict_threshold_on_real_pixels(experiment, columns, passed):
    def change(row, picture):
        # At 16/160 columns the mean blue increase is 5.1/255, exactly 0.02.
        picture.paste((255, 165, 5), (80, 0, 240, 23))
        picture.paste((255, 165, 6), (80, 0, 80 + columns, 23))

    result = experiment(change=change)
    assert result["revision_passed"] is passed
    if not passed:
        assert result["blue_minus_red_shift"]["sky"][1] == 0.02


@pytest.mark.parametrize(
    "key,value",
    [
        ("subjects", ["mountain"]),
        ("subjects", ["lake"]),
        ("light", "daylight"),
        ("camera", "pan"),
        ("speed", 1.5),
        ("eye", "high"),
        ("still_water", False),
        ("sky", "pink"),
        ("palette", {}),
        ("sky", None),
    ],
)
def test_wrong_composition_refused_before_render(tmp_path, monkeypatch, lake, key, value):
    fields = lake if key in lake else lake["art"]
    if value is None:
        fields.pop(key)
    else:
        fields[key] = value
    if "mountain" not in lake["subjects"]:
        lake["art"].pop("palette")
    _take(tmp_path, lake)
    monkeypatch.setattr(trial, "run", lambda *a, **kw: pytest.fail("Unexpected render"))
    with pytest.raises(ValueError):
        trial.apply_edit(tmp_path, tmp_path / "out", REQUEST)


def test_missing_visible_lake_fails_even_with_passing_observer(experiment):
    with pytest.raises(SystemExit) as error:
        experiment(change=lambda row, picture: row["heroes"].pop("Hero.Lake"))
    assert error.value.code != 0


@pytest.mark.parametrize("request_text", ["Change the sky from peach to blue", "Slower camera"])
def test_other_valid_edits_cannot_pass_the_lake_trial(tmp_path, monkeypatch, lake, request_text):
    _take(tmp_path, lake)
    monkeypatch.setattr(trial, "run", lambda *a, **kw: pytest.fail("Unexpected render"))
    with pytest.raises(ValueError, match="peach to lavender"):
        trial.apply_edit(tmp_path, tmp_path / "out", request_text)


def test_saved_camera_change_is_rejected_even_if_observations_match(tmp_path, monkeypatch, lake):
    _take(tmp_path, lake)

    def render(plan, target, cfg, *, repairs):
        return _take(target, dict(plan, camera="push"), edited=True)

    monkeypatch.setattr(trial, "run", render)
    with pytest.raises(ValueError, match="Unexpected revised plan"):
        trial.apply_edit(tmp_path, tmp_path / "out", REQUEST)


def test_incomplete_original_manifest_is_refused(tmp_path, monkeypatch, lake):
    report = _take(tmp_path, lake)
    manifest = tmp_path / "take-00/checksums.json"
    hashes = read(manifest)
    del hashes["frames/frame_0002.png"]
    manifest.write_text(json.dumps(hashes))
    report["takes"][0]["evidence"] = sha(manifest)
    (tmp_path / "report.json").write_text(json.dumps(report))
    monkeypatch.setattr(trial, "run", lambda *a, **kw: pytest.fail("Unexpected render"))
    with pytest.raises(ValueError, match="Original take"):
        trial.apply_edit(tmp_path, tmp_path / "out", REQUEST)


def test_original_is_reverified_even_on_failure(tmp_path, monkeypatch, lake):
    _take(tmp_path, lake)

    def render(*args, **kwargs):
        (tmp_path / "take-00/shot.blend").write_bytes(b"changed")
        raise ValueError("failed render")

    monkeypatch.setattr(trial, "run", render)
    with pytest.raises(RuntimeError, match="Take changed"):
        trial.apply_edit(tmp_path, tmp_path / "out", REQUEST)
    assert not (tmp_path / "out/edit.json").exists()
