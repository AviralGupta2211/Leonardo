"""CPU-only composition checks and a tiny in-process replay of the Kernel3 CLI."""

from itertools import product

import pytest
from PIL import Image

from experiments import (
    alloy_transfer,
    fusion_shader,
    quota_record,
    relay_shader,
    signal_record,
    veto_shader,
    witness_math,
)
from experiments import kernel3_record as record
from experiments import kernel3_shader as shader


@pytest.fixture(scope="module")
def table():
    return alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode()


def test_only_veto_changes_and_both_budgets_share_the_same_trace(table):
    fusion = fusion_shader.source(table)
    assert shader.source(table, "identity") == fusion
    programs = {v: shader.source(table, v) for v in shader.VARIANTS}
    assert len(set(programs.values())) == 6
    for name, data in programs.items():
        assert data.count(b"shadow.intersect(") == data.count(b"closest.intersect(") == 1
        assert data.count(b"kernel void ") == 2
        assert b"vetoWork" not in data and b"relay_filter" not in data
        assert data.split(b"        bool glossy=")[1] == fusion.split(b"        bool glossy=")[1]
        for mode in ("joint", "tangent"):
            relay = relay_shader.source(table, mode)
            veto = veto_shader.source(relay, name)
            # Reversing just the Fusion guide edits must recover the exact
            # Veto program up to the kernel entry point, including phase and MIS.
            start = b"        if(!depth) {"
            end = b"        float nv=saturate(-dot(dir,ns));"
            head, rest = data.split(start)
            guide, tail = rest.split(end)
            assert guide == fusion.split(start)[1].split(end)[0]
            assert head.replace(b",bool guidesOnly)", b")") == veto.split(start)[0]
            assert tail.split(b"kernel void ")[0] == veto.split(end)[1].split(b"kernel void ")[0]


def test_reject_bad_composition(table, monkeypatch):
    with pytest.raises(ValueError, match="variant"):
        shader.source(table, "uniform")
    with pytest.raises(ValueError, match="Unexpected"):
        shader.source(table.replace(b"float prior=0;", b"float prior=1;"), "identity")
    source = veto_shader.source
    monkeypatch.setattr(
        veto_shader, "source", lambda data, v: source(data, v).replace(b"prior=r.w;", b"prior=0;")
    )
    with pytest.raises(ValueError, match="outside direct lighting"):
        shader.source(table, "strong")


def test_reference_box_is_tight_even_with_opposing_channel_errors():
    values = [(255, 0, 30), (0, 245, 35), (0, 10, 82), (255, 180, 82)]
    x, identity, a, b = [Image.new("RGB", (1, 1), color) for color in values]
    sx, si = (witness_math.measure(im, a, b)["signed_mse"] for im in (x, identity))
    result = record.paired(x, identity, a, b, sx, si)
    # Exhaust all independent endpoint choices. The extrema need not occur
    # at either whole reference frame.
    changes = []
    for target in product(*zip(values[2], values[3], strict=True)):
        diff = sum((u - t) ** 2 - (v - t) ** 2 for u, v, t in zip(*values[:2], target, strict=True))
        changes.append(diff / (3 * 255**2))
    assert result["reference_box_delta_min"] == min(changes)
    assert result["reference_box_delta_max"] == max(changes)
    assert result["signed_mse_delta"] == pytest.approx(sx - si)
    assert result["peak_abs_rgb8"] == 255
    assert not any(record.paired(x, x, a, b, sx, sx).values())
    with pytest.raises(ValueError, match="aligned"):
        record.paired(x, identity, a.convert("L"), b, sx, si)


def test_cli_schedule_replay_and_provenance(tmp_path, monkeypatch, table):
    base, alloy, finish, oidn, frozen, dest, output = paths = [
        tmp_path / k for k in ("base", "alloy", "finish", "oidn", "build", "run", "out.json")
    ]
    (frozen / "kernels").mkdir(parents=True)
    original = frozen / "kernels/fusion.metal"
    original.write_bytes(fusion_shader.source(table))
    argv = list(map(str, paths))
    info = {"transfer": "shared", "sha256": {"relay": "mock"}}
    runs = []

    def verify_build(*args):
        assert args == (frozen, base, alloy, oidn)
        return info.copy()

    def run(args):
        assert args.root == frozen and args.control_root == base and args.finish == finish
        assert args.iterations == 2 and args.frames == "1,48,96" and args.height == 1080
        assert args.seed == 37 and args.shader.parent == dest
        budget, shot, variant = args.dest.name.split("-")
        assert args.name == shot and args.shader.name == f"fusion-{variant}.metal"
        assert (args.samples, args.mode) == {"rapid": (2, 1), "fine": (8, 2)}[budget]
        args.dest.mkdir()
        for frame in (1, 48, 96):
            color = (frame, args.samples, 0 if variant in ("identity", "exact") else 1)
            Image.new("RGB", (2, 1), color).save(args.dest / f"frame_{frame:04d}.png")
        runs.append((budget, shot, variant))

    def references(root):
        assert root == base and len(runs) == 24
        pair = (Image.new("RGB", (2, 1), "black"), Image.new("RGB", (2, 1), "white"))
        return {(s, f): pair for s in ("original", "edit") for f in (1, 48, 96)}, {}

    def receipt(args):
        return {
            "project": args.name,
            "triangles": "mesh",
            "code": {"relay": "mock", args.shader.name: quota_record.digest(args.shader)},
            "device": "mock",
            "worker": {"wall_s": 1},
            "wall_s": 2,
            "writes": [
                {"sha256": quota_record.digest(path), "worker": {"gpu_s": 0.1}}
                for path in sorted(args.dest.glob("*.png"))
            ],
        }

    monkeypatch.setattr(record, "build", lambda root: table)
    monkeypatch.setattr(record.fusion_record, "verify_build", verify_build)
    monkeypatch.setattr(record.relay_run, "inputs", lambda *args: ({}, {}))
    monkeypatch.setattr(quota_record, "aligned", lambda *args: None)
    monkeypatch.setattr(record.relay_run, "run", run)
    monkeypatch.setattr(quota_record, "references", references)
    monkeypatch.setattr(quota_record, "verify", receipt)
    pinned = quota_record.pinned
    monkeypatch.setattr(quota_record, "pinned", lambda path, sha: pinned(path, sha, (2, 1)))
    record.main([*argv, "--check"])
    assert not runs and not dest.exists() and not output.exists()
    record.main([*argv, "--render"])
    assert runs == list(signal_record.schedules(("rapid", "fine"), shader.VARIANTS))
    assert (dest / "fusion-identity.metal").read_bytes() == original.read_bytes()
    report = record.read(output)
    assert report["build"] == info
    for (budget, shot, variant), row in zip(runs, report["results"], strict=True):
        assert row["name"] == f"{budget}-{shot}-{variant}"
        assert row["profile_index"] == 2
        counts = row["counts_per_frame"]
        assert counts["additional_guide_rays"] == 0
        assert counts["spp_min"] == counts["spp_max"] == (2 if budget == "rapid" else 8)
        if variant != "identity":
            for probe in row["probes"]:
                assert probe["vs_identity"]["peak_abs_rgb8"] == (0 if variant == "exact" else 1)
    replay = tmp_path / "replay.json"
    record.main([*argv[:-1], str(replay)])
    assert record.read(replay) == report and len(runs) == 24
    fresh = [*argv[:-1], str(tmp_path / "fresh.json")]
    with pytest.raises(ValueError, match="fresh destination"):
        record.main([*fresh, "--render"])
    with pytest.raises(ValueError, match="fresh output"):
        record.main([*argv, "--render"])
    with pytest.raises(ValueError, match="inside build"):
        record.main([*argv[:-1], str(frozen / "mistake.json")])
    info["transfer"] = "copy"
    with pytest.raises(ValueError, match="since capture"):
        record.main(fresh)
    info["transfer"] = "shared"
    (dest / "fusion-exact.metal").write_bytes(b"stale")
    with pytest.raises(ValueError, match="Changed shader"):
        record.main(fresh)
