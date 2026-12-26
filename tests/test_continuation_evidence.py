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
from experiments.halo_run import digest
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
        arms[tag.split("-")[-1]].append(run["cost"])
    assert timing["speed_credit"] is timing["includes_final_delivery"] is False
    for arm, rows in arms.items():
        assert len(rows) == 4
        totals = timing["summary"][arm]
        assert totals["frame_count"] == 36
        assert fmean(x["batch_wall_s"] / 9 for x in rows) == pytest.approx(
            totals["batch_wall_per_frame_s"]
        )
    for key in ("scene.json", "agx.png"):
        with pytest.raises(ValueError, match="archived"):
            verify.pinned({**r, "code": {**r["code"], key: "0" * 64}}, build)


@pytest.mark.parametrize(("filename", "control"), [("quality", "full"), ("ladder", "full4")])
def test_intersections_and_both_reference_thresholds_remain_visible(filename, control):
    data = read(PUBLIC / (filename + ".json"))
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
