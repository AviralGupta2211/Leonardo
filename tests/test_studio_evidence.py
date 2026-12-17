"""Replay real PNG measurements with synthetic project and movie files."""

import json
from dataclasses import asdict

import pytest
from PIL import Image, ImageStat

from experiments import studio_evidence as evidence
from leonardo.studio.images import observe
from leonardo.studio.language import interpret
from leonardo.studio.runtime import Settings, read, sha, write


@pytest.fixture(autouse=True)
def no_movies(monkeypatch):
    monkeypatch.setattr(evidence, "verify_movie", lambda path, cfg: {})


def save(path, value):
    path.write_text(json.dumps(value, sort_keys=True))


def seal(folder, item):
    hashes = {
        str(p.relative_to(folder)): sha(p)
        for p in folder.rglob("*")
        if p.is_file() and p.name != "checksums.json"
    }
    save(folder / "checksums.json", hashes)
    item.update(evidence=sha(folder / "checksums.json"), project=hashes["shot.blend"])


def run(root, *attempts, plan=None, count=1):
    plan = plan or interpret("A mug, locked camera")
    report = {"plan": plan, "takes": [], "human_edits_inside_loop": 0, "elapsed_s": 1}
    for i, (level, ev, accepted) in enumerate(attempts):
        folder = root / f"take-{i:02}"
        (folder / "frames").mkdir(parents=True)
        settings = asdict(Settings(width=256, frames=2, ev=ev))
        write(folder / "plan.json", plan)
        write(folder / "settings.json", settings)
        (folder / "shot.blend").write_bytes(b"project")
        (folder / "preview.mp4").write_bytes(b"movie")
        render = {
            "plan_sha256": sha(folder / "plan.json"),
            "engine": "CYCLES",
            "samples": 12,
            "version": "4.5",
            "objects": 5,
            "device": "CPU",
            "assets": {},
        }
        write(folder / "render.json", render)
        rows = []
        for n in (1, 2):
            image = Image.new("RGB", (256, 144), (level,) * 3)
            if level != 100:  # Reserve flat gray for an unrepairable blank frame.
                image.paste((level - 20,) * 3, (0, 0, 127 + n, 144))
            image.save(folder / f"frames/frame_{n:04}.png")
            rows.append(
                {
                    "frame": n,
                    "bbox": [0.25, 0.25, 0.75, 0.75],
                    "visible_hero_count": count,
                    "heroes": {str(j): {} for j in range(count)},
                }
            )
        geometry = {
            "frames": rows,
            "passed": True,
            "errors": [],
            "hero_count": count,
            "framing": {"min_margin": 0.25},
            "frame_start": 1,
            "frame_step": 1,
            "frame_end": 2,
            "fps": 24.0,
            "resolution": [256, 144],
            "resolution_percentage": 100,
            "render_samples": 12,
            "engine": "CYCLES",
            "version": "4.5",
            "object_count": 5,
            "family": plan["family"],
            "camera": plan["camera"],
        }
        write(folder / "geometry.json", geometry)
        pixels = observe(folder / "frames", 2, (256, 144), plan["family"] == "kinetic")
        write(folder / "pixels.json", pixels)
        item = {
            "take": folder.name,
            "render": render,
            "settings": settings,
            "margin": 0.25,
            "p95": pixels["p95"],
            "technical_pass": pixels["passed"],
            "defects": pixels["defects"],
            "accepted": accepted,
        }
        seal(folder, item)
        report["takes"].append(item)
        if accepted:
            report["selected"] = folder.name
            report["status"] = "technical_pass" if pixels["passed"] else "unresolved"
    write(root / "report.json", report)
    return report


DARK = (45, -3.0, True)
PASS = (160, -1.0, True)
REJECT = (55, -1.0, False)


@pytest.mark.parametrize("last,selected", [(PASS, "take-01"), (REJECT, "take-00")])
def test_replay_and_reject_self_consistent_false_decision(tmp_path, last, selected):
    report = run(tmp_path, DARK, last)
    assert evidence.collect(tmp_path)["run"]["selected"] == selected
    report["takes"][1]["accepted"] = not last[2]
    report["selected"] = "take-00" if last[2] else "take-01"
    report["status"] = "unresolved"
    save(tmp_path / "report.json", report)
    with pytest.raises(ValueError, match="acceptance"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize(
    "attempts",
    [
        [PASS, REJECT],  # success
        [DARK, REJECT, PASS],  # rejected repair
        [(45, 5, True), PASS],  # exposure already at limit
        [(100, 0, True), PASS],  # no proposal (flat frame)
        [DARK, (160, 0, True)],  # exposure differs from proposal
    ],
)
def test_impossible_continuation(tmp_path, attempts):
    run(tmp_path, *attempts)
    with pytest.raises(ValueError, match="stop|repair"):
        evidence.collect(tmp_path)


def test_budget_can_end_on_a_failure_but_cannot_hide_a_take(tmp_path):
    run(tmp_path, DARK)
    assert evidence.collect(tmp_path)["run"]["status"] == "unresolved"
    (tmp_path / "take-01").mkdir()
    with pytest.raises(ValueError, match="Incomplete"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("accepted", 1),
        ("accepted", False),
        ("technical_pass", 1),
        ("p95", 0.6),
        ("selected", "take-01"),
        ("status", "unresolved"),
        ("human_edits_inside_loop", 1),
    ],
)
def test_untrusted_report(tmp_path, field, value):
    report = run(tmp_path, PASS)
    target = report if field in report else report["takes"][0]
    target[field] = value
    save(tmp_path / "report.json", report)
    with pytest.raises(ValueError):
        evidence.collect(tmp_path)


@pytest.mark.parametrize("oldest", [True, False])
def test_original_diagnostics_rechecked_against_frames(tmp_path, oldest):
    report = run(tmp_path, PASS)
    folder = tmp_path / "take-00"
    old = read(folder / "pixels.json")
    for key in ("min_mean_luma", "max_mean_luma"):
        del old[key], old["thresholds"][key]
    if oldest:
        del old["max_drift"], old["visual_review_required"], old["defect_frames"]
        del old["thresholds"]["min_drift"]
        contrasts = []
        for file in (folder / "frames").glob("*.png"):
            with Image.open(file) as image:
                thumb = image.resize((192, 108), Image.Resampling.BOX)
                contrasts.append(max(ImageStat.Stat(thumb).stddev) / 255)
        old["min_contrast"] = min(contrasts)
    save(folder / "pixels.json", old)
    seal(folder, report["takes"][0])
    save(tmp_path / "report.json", report)
    check = evidence.collect(tmp_path)["checks"][0]
    assert check["original_pixels"] == old and "min_mean_luma" in check["pixels"]
    old["min_contrast"] += 0.001
    save(folder / "pixels.json", old)
    seal(folder, report["takes"][0])
    save(tmp_path / "report.json", report)
    with pytest.raises(ValueError, match="diagnostics"):
        evidence.collect(tmp_path)


def test_saved_render_must_match_settings_even_if_rehashed(tmp_path):
    report = run(tmp_path, PASS)
    item = report["takes"][0]
    item["render"]["samples"] = 1
    folder = tmp_path / "take-00"
    save(folder / "render.json", item["render"])
    seal(folder, item)
    save(tmp_path / "report.json", report)
    with pytest.raises(ValueError, match="artifacts"):
        evidence.collect(tmp_path)


def test_changed_png_with_same_verdict_and_p95_is_detected(tmp_path):
    report = run(tmp_path, PASS)
    folder = tmp_path / "take-00"
    path = folder / "frames/frame_0001.png"
    with Image.open(path) as image:
        changed = image.copy()
    changed.putpixel((0, 0), (120, 120, 120))
    changed.save(path)
    seal(folder, report["takes"][0])
    save(tmp_path / "report.json", report)
    with pytest.raises(ValueError, match="diagnostics"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize("brief,count", [("A bouncing ball", 3), ("A rolling ball", 1)])
def test_count_requires_explicit_pinned_compatibility(tmp_path, monkeypatch, brief, count):
    plan = interpret(brief)
    del plan["count"]
    report = run(tmp_path, PASS, plan=plan, count=count)
    digest = sha(tmp_path / "report.json")
    plan_path = tmp_path / "take-00/plan.json"
    original = sha(plan_path)
    with pytest.raises(ValueError, match="count"):
        evidence.collect(tmp_path, allow_legacy_count=True)
    monkeypatch.setitem(evidence._PRE_COUNT, digest, count)
    with pytest.raises(ValueError, match="count"):
        evidence.collect(tmp_path)
    result = evidence.collect(tmp_path, allow_legacy_count=True)
    assert result["legacy_count"]["observed_count"] == count
    assert result["run"] == report and result["report_sha256"] == digest
    assert sha(plan_path) == original == result["checks"][0]["manifest"]["plan.json"]
    assert "count" not in read(plan_path)


def test_new_count_must_match_geometry(tmp_path):
    run(tmp_path, PASS, plan=interpret("Two bouncing balls"), count=1)
    with pytest.raises(ValueError, match="count"):
        evidence.collect(tmp_path, allow_legacy_count=True)


@pytest.mark.parametrize(
    "file_missing,report_missing", [(True, True), (True, False), (False, True)]
)
def test_pre_scan_settings_replay_repairs_without_rewriting(tmp_path, file_missing, report_missing):
    report = run(tmp_path, DARK, PASS)
    for item in report["takes"]:
        folder = tmp_path / item["take"]
        if file_missing:
            settings = read(folder / "settings.json")
            del settings["reuse"]
            save(folder / "settings.json", settings)
            seal(folder, item)
        if report_missing:
            del item["settings"]["reuse"]
    save(tmp_path / "report.json", report)
    digest = sha(tmp_path / "report.json")
    result = evidence.collect(tmp_path)
    assert result["run"] == report and result["report_sha256"] == digest
    for item, check in zip(report["takes"], result["checks"], strict=True):
        assert sha(tmp_path / item["take"] / "settings.json") == check["manifest"]["settings.json"]


@pytest.mark.parametrize("key,value", [("framing", None), ("reuse", 0), ("reuse", True)])
def test_missing_reuse_only_means_false(tmp_path, key, value):
    report = run(tmp_path, PASS)
    item = report["takes"][0]
    folder = tmp_path / item["take"]
    settings = item["settings"].copy()
    del settings[key]
    if value is None:
        del item["settings"][key]
    else:
        item["settings"][key] = value
    save(folder / "settings.json", settings)
    seal(folder, item)
    save(tmp_path / "report.json", report)
    with pytest.raises(ValueError, match="settings"):
        evidence.collect(tmp_path)


def reseal_render(root, report):
    folder = root / "take-00"
    item = report["takes"][0]
    save(folder / "render.json", item["render"])
    seal(folder, item)
    save(root / "report.json", report)


def scan(root, plan=None):
    report = run(root, PASS, plan=plan or interpret("A mug, lens scan"))
    folder = root / "take-00"
    item = report["takes"][0]
    item["settings"].update(reuse=True, frames=3)
    save(folder / "settings.json", item["settings"])
    # At unit speed the endpoints are +/-18 px, with the middle frame centred.
    item["render"]["sensor"] = {
        "width": 292,
        "left": [0, 18, 36],
        "traced_pixels": 292 * 144,
        "output_pixels": 3 * 256 * 144,
        "projection_error_px": 0.0,
    }
    plate = Image.new("RGB", (292, 144), (160,) * 3)
    plate.paste((140,) * 3, (0, 0, 146, 144))
    plate.save(folder / "plate.png")
    geometry = read(folder / "geometry.json")
    geometry.update(frame_end=3, motion={"camera_moved": False, "hero_motion": 0.0})
    template = geometry["frames"][0]
    geometry["frames"] = []
    for n, shift in enumerate((-18, 0, 18), 1):
        plate.crop((18 + shift, 0, 274 + shift, 144)).save(folder / f"frames/frame_{n:04}.png")
        geometry["frames"].append(
            dict(
                template,
                frame=n,
                heroes={"Hero.Mug": {"relative_motion": 0.0}},
                hero_motion=0.0,
                camera_position=[0, -1, 0],
                camera_rotation=[1, 0, 0, 0],
                lens_mm=58.0,
                world_bounds=[0, 0, 0, 1, 1, 1],
                clip_range=[0.005, 5000],
                projection=[
                    [58 / 18, 0, 2 * shift / 256, 0],
                    [0, 58 / 18 * 256 / 144, 0, 0],
                    [0, 0, -1.000002, -0.01],
                    [0, 0, -1, 0],
                ],
            )
        )
    save(folder / "geometry.json", geometry)
    save(folder / "pixels.json", observe(folder / "frames", 3, (256, 144)))
    reseal_render(root, report)
    return report


def test_replay_scan_and_reject_rehashed_one_pixel_change(tmp_path):
    report = scan(tmp_path)
    assert evidence.collect(tmp_path)["run"] == report
    path = tmp_path / "take-00/plate.png"
    with Image.open(path) as image:
        changed = image.copy()
    changed.putpixel((291, 143), (160, 159, 160))  # Only the last crop sees this pixel.
    changed.save(path)
    reseal_render(tmp_path, report)
    with pytest.raises(ValueError, match="crop"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("left", [0, 17, 36]),
        ("left", [False, 18, 36]),
        ("left", [0, 18.0, 36]),
        ("width", 293),
        ("traced_pixels", 292 * 144.0),
        ("output_pixels", 2 * 256 * 144),
        ("projection_error_px", False),
        ("projection_error_px", -0.001),
        ("projection_error_px", 0.002),
    ],
)
def test_reject_rehashed_sensor_record(tmp_path, field, value):
    report = scan(tmp_path)
    report["takes"][0]["render"]["sensor"][field] = value
    reseal_render(tmp_path, report)
    with pytest.raises(ValueError, match="[Ss]ensor"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize("reuse", [True, False])
def test_sensor_must_agree_with_reuse(tmp_path, reuse):
    report = scan(tmp_path) if reuse else run(tmp_path, PASS)
    report["takes"][0]["render"]["sensor"] = None if reuse else {}
    reseal_render(tmp_path, report)
    with pytest.raises(ValueError, match="sensor"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize(
    "brief",
    ["A mug, locked camera", "A mug, lens scan in moving daylight", "A mountain, lens scan"],
)
def test_reuse_requires_static_tabletop_scan(tmp_path, brief):
    scan(tmp_path, interpret(brief))
    with pytest.raises(ValueError, match="static tabletop"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize("size", [(293, 144), (292, 145)])
def test_reject_extra_plate_pixels(tmp_path, size):
    report = scan(tmp_path)
    path = tmp_path / "take-00/plate.png"
    with Image.open(path) as image:
        enlarged = image.crop((0, 0, *size))
    enlarged.save(path)
    reseal_render(tmp_path, report)
    with pytest.raises(ValueError, match="dimensions"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize("field", ["projection", "subpixel", "camera_position", "hero_motion"])
def test_recheck_saved_scan_geometry(tmp_path, field):
    report = scan(tmp_path)
    path = tmp_path / "take-00/geometry.json"
    geometry = read(path)
    row = geometry["frames"][1]
    if field == "projection":
        row[field][0][2] += 2 / 256
    elif field == "subpixel":
        # Within the allowed tolerance, but inconsistent with a claimed zero error.
        row["projection"][0][2] += 2 * 0.001 / 256
    elif field == "camera_position":
        row[field][0] += 1
    else:
        row[field] = 1
    save(path, geometry)
    reseal_render(tmp_path, report)
    with pytest.raises(ValueError, match="projection|motion"):
        evidence.collect(tmp_path)


@pytest.mark.parametrize("damage", ["verdict", "coverage", "plan", "omitted", "lost", "invalid"])
def test_replay_cannot_elevate_a_partial_draft(tmp_path, damage):
    from leonardo.studio.draft import compile_brief

    draft = compile_brief(
        "A blue mug on a table. Keep the camera locked. Give it a smooth surface."
    )
    report = run(tmp_path, PASS, plan=draft["plan"])
    report.update(draft=draft, creative_acceptance="incomplete")
    save(tmp_path / "report.json", report)
    evidence.collect(tmp_path)
    if damage == "verdict":
        report["creative_acceptance"] = "accepted"
    elif damage == "coverage":
        report["draft"]["coverage"] = "complete"
    elif damage == "plan":
        report["draft"]["plan"]["seed"] = 89
    elif damage == "lost":
        report["draft"]["unresolved"] = report["draft"]["unresolved"][:1]
    elif damage == "invalid":
        report["draft"]["requirements"][0]["status"] = "accepted"
    else:
        del report["draft"]
    save(tmp_path / "report.json", report)
    with pytest.raises(ValueError):
        evidence.collect(tmp_path)
