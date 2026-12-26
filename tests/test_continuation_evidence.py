"""Public receipt checks that need neither retained scene files nor a GPU."""

import json
from pathlib import Path
from statistics import fmean

import pytest
from PIL import Image

from experiments import continuation_bench as bench
from experiments import continuation_ladder as ladder
from experiments import continuation_score as score
from experiments import continuation_verify as verify
from experiments import continuation_view as view
from experiments.halo_run import digest, write
from experiments.lathe_record import read

PUBLIC = Path(__file__).resolve().parents[1] / "evidence/160-transport"


def test_rebuild_screen_clock_and_check_the_reference_binding():
    timing = read(PUBLIC / "timing.json")
    build = read(PUBLIC / "build.json")
    arms = {p: [] for p in bench.ARMS}
    for run, (tag, settings) in zip(timing["runs"], bench.plan(), strict=True):
        assert run["run_id"] == tag
        r = run["receipt"]
        assert r["build"] == digest(PUBLIC / "build.json")
        verify.pinned(r, build)
        verify.check_costs(r)
        bench.settings_valid(r, settings)
        assert bench.costs(r) == run["cost"]
        arms[tag.split("-")[-1]].append(run)
    assert timing["speed_credit"] is timing["includes_final_delivery"] is False
    for arm, rows in arms.items():
        assert len(rows) == 4
        totals = timing["summary"][arm]
        assert totals["frame_count"] == 36
        assert fmean(x["cost"]["batch_wall_s"] / 9 for x in rows) == pytest.approx(
            totals["batch_wall_per_frame_s"]
        )
        # Use the workers directly, independently of the per-job cost and mean calculations.
        for field, skip in (("all_per_frame_s", 0), ("post_first_per_frame_s", 1)):
            workers = [w["worker"] for run in rows for w in run["receipt"]["writes"][skip:]]
            assert len(workers) == (32 if skip else 36)
            for key in bench.SPANS:
                mean = fmean(w[key] for w in workers)
                assert totals[field][key] == pytest.approx(mean, rel=1e-14, abs=0)
    for key in ("scene.json", "agx.png"):
        with pytest.raises(ValueError, match="archived"):
            verify.pinned({**r, "code": {**r["code"], key: "0" * 64}}, build)


@pytest.mark.parametrize(
    "report,arm,group,stage",
    [
        ("timing", "full", "post_first_per_frame_s", "trace_s"),
        ("timing", "extra", "all_per_frame_s", "reconstruction_span_s"),
        ("timing", "tiered", "post_first_per_frame_s", "display_s"),
        ("ladder", "deep16", "mean_gpu_stages", "trace_s"),
        ("ladder", "full4", "mean_gpu_stages", "display_s"),
        ("ladder", "full8", "mean_gpu_delta_vs_full4", "reconstruction_span_s"),
    ],
)
def test_reject_stale_published_means(report, arm, group, stage):
    reports = {name: read(PUBLIC / f"{name}.json") for name in ("timing", "ladder")}
    summary = reports[report]["summary"][arm][group]
    assert summary[stage] != 0
    summary[stage] = 0
    with pytest.raises(ValueError, match="timing summary"):
        view._timed_runs(reports["timing"], reports["ladder"])


def test_ladder_timings_must_match_receipts_even_when_the_mean_is_unchanged():
    data = read(PUBLIC / "ladder.json")
    first, other = data["results"]["deep16"][0]["seeds"]
    assert first["gpu_stages"] != other["gpu_stages"]
    first["gpu_stages"], other["gpu_stages"] = other["gpu_stages"], first["gpu_stages"]
    with pytest.raises(ValueError, match="ladder stages"):
        view._timed_runs(read(PUBLIC / "timing.json"), data)


def test_mean_preserving_frame_swap_fails_offline_and_before_publication(tmp_path):
    timing = read(PUBLIC / "timing.json")
    ladder_data = read(PUBLIC / "ladder.json")
    # Recreate the original screen receipts without any retained files or rendered images.
    for run in timing["runs"]:
        folder = tmp_path / run["run_id"]
        folder.mkdir()
        write(folder / "result.json", run["receipt"])
        assert digest(folder / "result.json") == run["sha256"]
    tag = "271-original-shallow"
    batch = next(r for r in timing["runs"] if r["run_id"] == tag)
    workers = {w["frame"]: w["worker"] for w in batch["receipt"]["writes"]}
    assert workers[48]["trace_s"] != workers[58]["trace_s"]
    for key in (*ladder.STAGES, "gpu_s"):
        workers[48][key], workers[58][key] = workers[58][key], workers[48][key]
    verify.check_costs(batch["receipt"])
    assert bench.costs(batch["receipt"]) == batch["cost"]
    with pytest.raises(ValueError, match=f"receipt SHA.*{tag}"):
        view._timed_runs(timing, ladder_data)

    write(tmp_path / "timing.json", timing)
    write(tmp_path / "ladder.json", ladder_data)
    write(tmp_path / "quality.json", read(PUBLIC / "quality.json"))
    with pytest.raises(ValueError, match=f"receipt mismatch.*{tag}"):
        view.build(tmp_path, tmp_path)
    assert not (tmp_path / "view.html").exists()


def test_offline_ladder_digest_covers_the_sorted_embedded_receipt():
    depth = read(PUBLIC / "ladder.json")
    run = next(r for r in depth["runs"] if r["run_id"] == "ladder-271-edit-deep16")
    run["receipt"]["worker"]["cpu_s"] += 0.001
    with pytest.raises(ValueError, match="receipt SHA.*ladder-271-edit-deep16"):
        view._timed_runs(read(PUBLIC / "timing.json"), depth)


@pytest.mark.parametrize("part", ["pose", "seed"])
def test_offline_timing_rejects_repeated_pose_or_seed_before_averaging(part):
    depth = read(PUBLIC / "ladder.json")
    poses = depth["results"]["deep8"]
    grid = poses if part == "pose" else poses[0]["seeds"]
    grid[0] = grid[1]
    with pytest.raises(ValueError, match="duplicate"):
        view._timed_runs(read(PUBLIC / "timing.json"), depth)


@pytest.mark.parametrize(("filename", "control"), [("quality", "full"), ("ladder", "full4")])
def test_intersections_and_both_reference_thresholds_remain_visible(filename, control):
    data = read(PUBLIC / (filename + ".json"))
    if filename == "ladder":
        view._timed_runs(read(PUBLIC / "timing.json"), data)
    assert data["speed_credit"] is False and data["protocol_passed"] is None
    assert data["settings"]["thresholds"] == score.LIMITS
    assert sum(c["disagreement"] for c in data["controls"]) == 921
    assert len(data["controls"]) == 6
    assert not any(x["references_qualified"] for x in data["controls"])
    baseline = data["summary"][control]
    for name, poses in data["results"].items():
        summary = data["summary"][name]
        assert len(poses) == 6
        assert all([r["seed"] for r in p["seeds"]] == list(ladder.SEEDS) for p in poses)
        recalculated = score._pool(poses, baseline)
        for key, v in recalculated.items():
            assert v == summary[key]
        assert summary["gates"]["max_temporal_mae"] is None
        assert summary["gates"]["min_block_ssim"] is False
        assert (
            baseline["recurrent"] - summary["vs_full"]["wins"] + summary["vs_full"]["losses"]
            == summary["recurrent"]
        )


def test_real_native_pngs_are_unmodified_and_untagged():
    data = read(PUBLIC / "ladder.json")
    for arm in ("full4", "full16"):
        path = PUBLIC / (arm + ".png")
        pose = next(p for p in data["results"][arm] if p["shot"] == "edit" and p["frame"] == 1)
        row = next(r for r in pose["seeds"] if r["seed"] == 271)
        assert digest(path) == row["sha256"]
        with Image.open(path) as img:
            assert img.size == (1920, 1080) and img.mode == "RGB" and not img.info
            img.verify()


def test_full_archive_does_not_promote_a_four_stratum_check_to_delivery():
    cases = read(PUBLIC / "raw.json")
    assert len(cases) == 2
    for item in cases:
        h, frames = verify.PROBES[item["scene"], item["name"]]
        assert item["size"] == [h * 16 // 9, h]
        assert [x["frame"] for x in item["rows"]] == frames
        assert item["control_pixel_exact"] and item["build"] == digest(PUBLIC / "build.json")
        for row in item["rows"]:
            assert row["signed_detail_identical"]
            assert len(row["changed_values"]) == 4 and min(row["changed_values"]) > 0
            assert row["max_scaled"] <= 16 * 2**-23
    for path in PUBLIC.glob("*.json"):
        doc = path.read_text()
        assert "/Users/" not in doc and "/private/tmp" not in doc
        json.loads(doc, parse_constant=lambda *_: pytest.fail("Invalid number"))
