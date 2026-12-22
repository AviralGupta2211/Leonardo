"""Synthetic risk, film and intersection checks. No renderer or archive needed."""

import json
import math

import pytest
from PIL import Image

from experiments import alloy_transfer, fusion_shader, priority
from experiments import priority_score as score
from experiments import priority_shader as shader


def test_cold_only_and_pin(tmp_path):
    def estimate(rgb, previous, out):
        assert rgb[0] == 3 and previous is None
        for i in range(len(out)):
            out[i] = i

    data = bytes([3]) * (1920 * 1080 * 3)
    masks = priority.cold(estimate, data)
    assert masks["priority"][-1] == 10 and masks["inverted"][0] == 10
    with pytest.raises(ValueError, match="detector output"):
        priority.cold(lambda *args: None, data)
    with pytest.raises(ValueError, match="preview size"):
        priority.cold(estimate, data[:-1])
    with pytest.raises(ValueError, match="Changed detector"):
        priority.compile_detector(priority.HERE / "priority.py", tmp_path)


@pytest.mark.parametrize("risk", [range(shader.COUNT), [1] * shader.COUNT])
def test_exact_clipped_area_and_opposite_ties(risk):
    masks = shader.allocate(risk)
    assert masks["uniform"] == bytes([4]) * 8160
    for arm in ("priority", "inverted"):
        m = masks[arm]
        assert m[:8040].count(10) == 2010 and m[8040:].count(10) == 30
        assert sum(m[:8040]) * 256 + sum(m[8040:]) * 128 == 8294400
        words = shader.words(m)
        assert len(words) == 255
        assert bytes(2 + 8 * ((words[i // 32] >> (i % 32)) & 1) for i in range(8160)) == m
    assert not any(x == y == 10 for x, y in zip(masks["priority"], masks["inverted"], strict=True))
    with pytest.raises(ValueError):
        shader.allocate([math.inf, *risk[1:]])


def test_metal_pose_selection_rng_and_normalization():
    table = alloy_transfer.source([0.5] * alloy_transfer.SIZE).encode()
    identity = fusion_shader.source(table)
    assert shader.program(identity) == identity
    ms = shader.allocate(range(8160))
    planes = [(shader.pose_key([i + 1]), ms["priority" if i % 2 else "inverted"]) for i in range(6)]
    beauty = shader.program(identity, planes)
    counter = shader.program(identity, planes, counts=True)
    for program in (beauty, counter):
        for i, (key, _) in enumerate(planes):
            assert f"case {key}u: base={i * 255}u;".encode() in program
        assert b"as_type<uint>(shot[0].x)" in program
        assert b"for(uint s=0;s<spp;s++)" in program
        assert b"uint key=scramble(p+seed*2147483u);" in program
        assert b"float2 sample=pairSample(key,s,0);" in program
        assert b"float inv=1.0f/float(spp);" in program
        assert b"float guideInv=inv;" in program
        assert b"(color-albedo)*inv" in program and b"albedo*inv" in program
    assert (
        beauty.split(b"inline uchar3 relayAgX")[1] == identity.split(b"inline uchar3 relayAgX")[1]
    )
    for c in b"xyzw":
        assert counter.count(f"counts.{chr(c)}++".encode()) == 1
    with pytest.raises(ValueError, match="Ambiguous"):
        shader.program(identity, planes[:5] + planes[:1])


def test_actual_work_and_shifted_count_rejection():
    mask = shader.allocate(range(8160))["priority"]
    # Maximum work on 10-spp tiles and primary misses everywhere else.
    image = Image.new("RGB", shader.SIZE, (0, 2, 2))
    for i, n in enumerate(mask):
        if n == 10:
            x, y = 16 * (i % 120), 16 * (i // 120)
            image.paste((80, 30 + 128, 10 + 128), (x, y, x + 16, y + 16))
    pixels = 1920 * 1080
    assert shader.totals(image, mask) == {
        "primary": 4 * pixels,
        "primary_hits": 10 * pixels // 4,
        "closest": 9 * pixels,
        "shadow": 20 * pixels,
        "total": 29 * pixels,
    }
    with pytest.raises(ValueError, match="per-pixel"):
        shader.totals(image, mask[1:] + mask[:1])
    image.putpixel((1919, 1079), (81, 158, 138))
    with pytest.raises(ValueError, match="intersection"):
        shader.totals(image, mask)


def test_recurrent_requires_agreement_and_records_clipped_worst():
    a = Image.new("RGB", (32, 24))
    b = a.copy()
    b.paste("white", (0, 0, 16, 16))
    image = a.copy()
    image.paste("gray", (0, 0, 16, 16))
    image.paste("white", (16, 16, 32, 24))
    row, failures = score.measure(1, image, a, b)
    assert row["failures_both"] == 2 and failures == {3}
    assert row["worst_recurrent_xyxy"] == [16, 16, 32, 24]
    assert row["peak_rgb8"] == 255 and row["max_tile_mae"] == 1
    clean, failures = score.measure(1, a, a, b)
    assert not failures and clean["worst_recurrent_ssim"] is None
    json.dumps([row, clean], allow_nan=False)


def test_capture_schedule_without_worker(tmp_path, monkeypatch):
    calls = []

    def fake(args):
        calls.append((args.dest.parent.name, args.name, args.dest.name.split("-")[-1]))
        assert args.frames == "1,48,96" and args.height == 1080
        assert (args.seed, args.mode, args.samples) == (37, 1, 4)
        assert args.iterations == (2 if calls[-1][0] == "beauty" else 0)
        assert args.shader.read_bytes() == b"example"

    monkeypatch.setattr(priority.relay_run, "run", fake)
    programs = {(stage, arm): b"example" for stage in priority.STAGES for arm in shader.ARMS}
    priority.capture(tmp_path, tmp_path / "run", {}, {}, programs)
    assert calls == [(s, shot, a) for s in priority.STAGES for shot, a in priority.ORDER]
    assert len(set(calls)) == 12


def test_paired_report_replayed_from_synthetic_receipts(tmp_path, monkeypatch):
    """Exercise all 36 frame reads and catch a substituted counter shader."""
    from experiments.halo_run import write

    size = (32, 16)
    ref = Image.new("RGB", size)
    controls = {(s, f): (ref, ref) for s in priority.SHOTS for f in priority.FRAMES}
    masks = {f"{s}-{f}": shader.allocate(range(8160)) for s, f in controls}
    manifest = {
        "build": {"sha256": {"relay": "worker"}},
        "shaders": {f"{s}-{a}": s + a for s in priority.STAGES for a in shader.ARMS},
    }
    images = {}

    def receipt(args):
        stage = args.dest.parent.name
        arm = args.dest.name.split("-")[-1]
        writes = []
        for f in priority.FRAMES:
            image = ref.copy()
            if arm == "uniform":
                image.paste("white", (0, 0, 16, 16))
            if arm == "inverted":
                image.paste("white", (16, 0, 32, 16))
            path = args.dest / f"frame_{f:04d}.png"
            images[path] = image
            writes.append({"sha256": path.name, "worker": {"setup_s": 1, "gpu_s": 0.25}})
        return {
            "code": {"relay": "worker", args.shader.name: stage + arm},
            "device": "test",
            "project": args.name,
            "triangles": "mesh",
            "wall_s": 4,
            "worker": {"wall_s": 3},
            "setup_s": 0.5,
            "writes": writes,
        }

    previous = tmp_path / "previous.json"
    write(previous, {"reference_sha256": {}})
    monkeypatch.setattr(score, "PREVIOUS", previous)
    monkeypatch.setattr(score.quota_record, "references", lambda p: (controls, {}))
    monkeypatch.setattr(score.quota_record, "verify", receipt)
    monkeypatch.setattr(score.quota_record, "pinned", lambda path, h: images[path])
    monkeypatch.setattr(shader, "totals", lambda image, mask: {"primary": 2048, "total": 4000})
    report = score.score(tmp_path, tmp_path, manifest, {}, masks)
    summary = report["summary"]
    assert len(images) == 36
    assert summary["priority"]["resolved"] == 6 and summary["priority"]["recurrent"] == 0
    assert summary["inverted"]["introduced"] == summary["inverted"]["resolved"] == 6
    assert summary["priority"]["delta_vs_inverted"]["recurrent"] == -6
    assert summary["uniform"]["beauty"]["worker_setup_s"] == 2
    assert summary["priority"]["rays"]["primary"] == 6 * 2048
    json.dumps(report, allow_nan=False)
    manifest["shaders"]["counts-inverted"] = "changed"
    with pytest.raises(ValueError, match="Mismatched"):
        score.score(tmp_path, tmp_path, manifest, {}, masks)


def test_complete_nonoverlapping_planning_charges():
    manifest = {"poses": {"pose": {}}}
    planning = {
        "detect_and_rank_s": {"pose": 0.5},
        "decode_verify_s": {"original": 1, "edit": 1},
        "compile_load_s": 1,
        "generate_all_shaders_s": 0.5,
        "stage_files_s": 0.01,
        "shared_plan_wall_s": 4,
    }
    priority.check_costs(planning, manifest)
    for changes in (
        {"detect_and_rank_s": {}},
        {"shared_plan_wall_s": 3},
        {"compile_load_s": 0},
        {"stage_files_s": math.nan},
    ):
        with pytest.raises(ValueError, match="planning charges"):
            priority.check_costs({**planning, **changes}, manifest)


@pytest.mark.parametrize("split", list(shader.SPLITS))
def test_split_sweep_keeps_exact_budget(split):
    lo, hi = shader.SPLITS[split]
    masks = shader.allocate(range(shader.COUNT), split)
    for name in ("priority", "inverted"):
        m = masks[name]
        assert set(m) == {lo, hi}
        for group in (m[: shader.FULL], m[shader.FULL :]):
            assert sum(group) == 4 * len(group)
            assert group.count(hi) * (hi - lo) == (4 - lo) * len(group)
        words = shader.words(m)
        assert (
            bytes(lo + (hi - lo) * ((words[i // 32] >> (i % 32)) & 1) for i in range(len(m))) == m
        )
    assert masks["priority"][: shader.FULL] == masks["inverted"][: shader.FULL][::-1]
    assert masks["priority"][shader.FULL :] == masks["inverted"][shader.FULL :][::-1]
    poses = [(i, masks["priority"]) for i in range(6)]
    assert f"return {lo}u+{hi - lo}u*".encode() in shader.lookup(poses)
    other = "5/3" if split == "10/2" else "10/2"
    poses[3] = (3, shader.allocate(range(shader.COUNT), other)["inverted"])
    with pytest.raises(ValueError):
        shader.lookup(poses)
