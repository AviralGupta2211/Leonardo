"""Audit the published conditional traces without a renderer or private exports."""

import json
from hashlib import sha256
from itertools import product
from math import fsum
from pathlib import Path
from statistics import fmean

import pytest

from experiments import continuation_score as score
from experiments import continuation_verify as verify
from experiments import lobe_control, lobe_shader, lobe_study
from experiments.halo_run import digest
from experiments.lathe_record import matches, read

ROOT = Path(__file__).resolve().parents[1] / "evidence"
OLD, NEW = ROOT / "160-transport", ROOT / "167-lobes"
LADDER = read(OLD / "ladder.json")
STUDY = read(NEW / "lobe-study.json")
MODES = {"full": 2, "deep": 3, "two": 2, "budget": 3}
STAGES = ("trace_s", "reconstruction_span_s", "display_s")
POSES = list(product(("original", "edit"), (1, 48, 96)))


def receipt_hash(receipt):
    # The compact report sorts keys. Restore the original result.json wire order.
    def order(data, fields):
        assert set(data) == set(fields.split())
        return {k: data[k] for k in fields.split()}

    fields = "schema build name scene project triangles code frames size policy word "
    r = order(receipt, fields + "samples seed mode capture profile writes worker wall_s setup_s")
    r["code"] = order(r["code"], f"agx.png relay trace.metal {r['name']}-report.json scene.json")
    r["worker"] = order(r["worker"], "wall_s cpu_s peak_rss_bytes")
    r["writes"] = [order(w, "frame sha256 filter_s display_png_s worker") for w in r["writes"]]
    stage = "device wall_s gpu_s pose_s trace_s reconstruction_span_s display_s setup_s index"
    for w in r["writes"]:
        w["worker"] = order(w["worker"], stage)
    return sha256((json.dumps(r, indent=2, allow_nan=False) + "\n").encode()).hexdigest()


def test_native_receipts_and_all_72_fixed_depth_repeats():
    build = read(OLD / "build.json")
    assert lobe_shader.FUSION == build["sha256"]["fusion.metal"]
    assert lobe_shader.MODES == {**MODES, "identity": 3, "word": 3}
    shader = "55d47299af64e5fb3c3e3aa72ee6f4d8625541d03b9f223ef8a0ac8190592e18"
    assert STUDY["schema"] == "lobe-study/1" and STUDY["speed_credit"] is False
    assert STUDY["protocol_passed"] is None and set(STUDY["studies"]) == {"4", "8", "16"}
    assert len(STUDY["runs"]) == len({x["run_id"] for x in STUDY["runs"]}) == 48
    devices = set()
    for run, (tag, settings) in zip(STUDY["runs"], lobe_study.plan(), strict=True):
        r = run["receipt"]
        assert tag == run["run_id"] and receipt_hash(r) == run["sha256"]
        assert settings["selected"] == "1,48,96"
        matches(r, {k: v for k, v in settings.items() if k != "selected"})
        matches(r, {"scene": "hero", "size": [1920, 1080], "frames": [1, 48, 96]})
        matches(r, {"profile": 2, "word": 0, "capture": False, "mode": MODES[r["policy"]]})
        assert r["schema"] == "lobe/1" and r["build"] == digest(OLD / "build.json")
        verify.pinned(r, build)
        verify.check_costs(r)
        original = r["policy"] in ("full", "deep")
        assert r["code"]["relay"] == build["sha256"]["relay"]
        assert r["code"]["trace.metal"] == (build["sha256"]["fusion.metal"] if original else shader)
        for i, w in enumerate(r["writes"]):
            matches(w, {"frame": r["frames"][i], "filter_s": 0.0})
            matches(w["worker"], {"index": i + 1})
            devices.add(w["worker"]["device"])
    assert len(devices) == 1

    def fixed(report):
        return {
            (r["policy"], r["samples"], r["name"], r["seed"], w["frame"]): w["sha256"]
            for item in report["runs"]
            if (r := item["receipt"])["policy"] in ("full", "deep")
            for w in r["writes"]
            if w["frame"] in (1, 48, 96)
        }

    assert len(fixed(STUDY)) == 72 and fixed(STUDY) == fixed(LADDER)


def check_gates(row, sides):
    for gate, limit in STUDY["thresholds"].items():
        field = score.FIELDS[gate]
        if gate == "max_temporal_mae":
            assert all(s[field] is s["gates"][gate] is None for s in sides)
            assert row[gate] is row["gates"][gate] is None
            continue
        low = gate.startswith("min_")
        assert row[gate] == (min if low else max)(s[field] for s in sides)
        for s in sides:
            assert s["gates"][gate] is (s[field] >= limit if low else s[field] <= limit)
        assert row["gates"][gate] is all(s["gates"][gate] for s in sides)


@pytest.mark.parametrize("n,policy", product((4, 8, 16), MODES))
def test_measured_panel_matches_both_references_and_same_sample_baseline(n, policy):
    assert STUDY["thresholds"] == LADDER["settings"]["thresholds"] == score.LIMITS
    runs = {run["run_id"]: run["receipt"] for run in STUDY["runs"]}
    panel = STUDY["studies"][str(n)]
    results, summary = panel["results"], panel["summary"]
    assert results.keys() == summary.keys() == MODES.keys()
    poses, pool = results[policy], summary[policy]
    assert [(p["shot"], p["frame"]) for p in poses] == POSES
    for pose, base, ref in zip(poses, results["full"], LADDER["controls"], strict=True):
        shot, frame = pose["shot"], pose["frame"]
        control = STUDY["controls"][f"{shot}-{frame}"]
        assert {("name" if k == "shot" else k): v for k, v in ref.items()} == control
        assert control["references_qualified"] is False
        disputed = ref["disagreement"]
        assert pose["disagreement_intersection"] == pose["disagreement_union"] == disputed
        assert pose["recurrent_intersection"] + pose["recurrent_union"] == sum(
            r["recurrent"] for r in pose["seeds"]
        )
        for seed, r, full in zip((37, 271), pose["seeds"], base["seeds"], strict=True):
            assert r["seed"] == seed and r["run_id"] == f"lobe-{seed}-{shot}-{policy}{n}"
            w = runs[r["run_id"]]["writes"][[1, 48, 96].index(frame)]
            assert r["sha256"] == w["sha256"]
            if policy in ("full", "deep"):
                prior = LADDER["results"][f"{policy}{n}"][POSES.index((shot, frame))]
                old = prior["seeds"][(37, 271).index(seed)]
                assert all(r[k] == old[k] for k in ("sha256", "a", "b", "signed_mse", "recurrent"))
            assert r["stages"] == {k: w["worker"][k] for k in STAGES}
            assert r["stage_delta"] == {k: r["stages"][k] - full["stages"][k] for k in STAGES}
            check_gates(r, [r["a"], r["b"]])
            assert r["noise_floor"] == ref["noise_floor"]
            mse = (r["mse_xa"] + r["mse_xb"]) / 2 - ref["noise_floor"]
            assert r["signed_mse"] == pytest.approx(mse, abs=1e-18)
            assert 0 <= r["failures_both"] - r["recurrent"] <= r["failures_ab"] == disputed
            change = r["vs_full"]
            assert change["retained"] + change["wins"] == full["recurrent"]
            assert change["retained"] + change["losses"] == r["recurrent"]
            assert change["delta"] == {k: r[k] - full[k] for k in score.PAIRED}
    rows = [r for p in poses for r in p["seeds"]]
    check_gates(pool, [r[k] for r in rows for k in ("a", "b")])
    assert pool["gates"]["min_block_ssim"] is False
    assert pool["recurrent"] == sum(r["recurrent"] for r in rows)
    assert pool["signed_mse"] == fmean(r["signed_mse"] for r in rows)
    totals = score._pool(poses, summary["full"])
    totals["mean_stage_s"] = {k: fmean(r["stages"][k] for r in rows) for k in STAGES}
    tags = {r["run_id"] for r in rows}
    totals["total_s"] = pytest.approx(fsum(runs[t]["wall_s"] for t in tags), abs=1e-12)
    assert pool == totals


def test_native_history_coverage_and_error_bounds():
    path = NEW / "lobe-control.json"
    # Pin the eight measured rows and 22 private receipt hashes after offline raw replay.
    assert digest(path) == "4934760b5a78a4033bc44bf7f9bdb3d74d9916120658f187bd640b10c20d8656"
    report = read(path)
    assert report["schema"] == "lobe-control/1" and report["speed_credit"] is False
    assert report["identity_pixel_exact"] is True and report["build"] == digest(OLD / "build.json")
    plan = dict(lobe_control.plan())
    assert len(plan) == 22
    for group, old in zip(report["results"], read(OLD / "raw.json"), strict=True):
        assert group["shot"] == old["name"] and group["height"] == old["size"][1]
        assert all(group[k] == old[k] for k in ("scene", "project", "triangles"))
        tags = group["checksums"]
        assert len(set(tags.values())) == len(tags) == 11
        for tag in tags:
            spec = plan.pop(tag)
            assert spec["capture"] and spec["scene"] == old["scene"] and spec["name"] == old["name"]
            assert spec["height"] == group["height"]
            assert spec["selected"] == ",".join(map(str, old["frames"]))
            suffix = f"word{spec['word']}" if spec["policy"] == "word" else spec["policy"]
            assert tag == f"lobe-raw-{old['scene']}-{suffix}"
        for row, frame in zip(group["rows"], old["frames"], strict=True):
            assert row["frame"] == frame and row["detail_identical"] is True
            assert row["channels"] == 3 * old["size"][0] * group["height"]
            assert 0 < row["changed_channels"] <= row["channels"]
            assert 0 <= row["mean_abs"] <= row["max_abs"]
            assert 0 <= row["max_scaled"] <= 32 * 2**-23
