"""Synthetic landmark exports with independent cut schedules and known displacements."""

import csv
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from experiments.studio_exchange.landmarks import FIELDS, check


@pytest.fixture
def files(tmp_path):
    with tempfile.TemporaryDirectory(dir=tmp_path.resolve()) as folder:
        yield Path(folder) / "Reference.csv", Path(folder) / "Observed.csv"


def _rows(film="Forge"):
    frames, last, original, revised, tail = {
        "Forge": (96, 24, 37, 40, [73]),
        "Iris": (360, 174, 61, 65, [133, 205, 277]),
    }[film]
    for edit, second in (("Original", original), ("Revision", revised)):
        for frame in range(1, frames + 1):
            lens = 1 + sum(frame >= start for start in [second, *tail])
            for part in (last, 1):
                for vertex in (3, 0, 7, 2):
                    key = [edit, frame, f"Lens{lens:02}", f"Part{part:03}", vertex]
                    v = 512 + (vertex - 3) * frame / 10
                    yield key + [1, "-.5", f"{vertex - 1:+d}E-3", 1024, v]


def _write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        writer.writerows(rows)


@pytest.mark.parametrize("film,count", [("Forge", 1536), ("Iris", 5760)])
def test_both_edits_inclusive_limits_and_worst_points(files, film, count):
    assert FIELDS[:5] == ("edit", "frame", "lens", "part", "vertex")
    assert FIELDS[5:] == ("x_m", "y_m", "z_m", "u_px", "v_px")
    rows = list(_rows(film))
    rows[0][8:] = [0, 1080]
    rows[1][8:] = [1920, 0]
    rows[8], rows[9] = rows[9], rows[8]
    _write(files[0], rows)
    rows[0][8:] = ["-6e-2", "1080.08"]  # Only the reference must lie inside the image.
    rows[-1][5:7] = ["1.000012", "-0.499984"]
    _write(files[1], rows)
    result = check(film, *files)
    assert result["passed"] is True and result["rows"] == count
    assert result["world_m"] == 0.00002 and result["screen_px"] == 0.1
    assert result["worst"]["world_m"] == dict(zip(FIELDS[:5], rows[-1][:5], strict=True))
    assert result["worst"]["screen_px"]["frame"] == 1


@pytest.mark.parametrize(
    "values,world,screen",
    [
        ([100, -50, 0.2, 1024, 512], math.dist((1, -0.5, 0.002), (100, -50, 0.2)), 0),
        ([1, -0.5, 0.002, 1024, 568], 0, 56),  # Bottom-left origin
        ([1, -0.5, "0.00202000001", 1024, 512], 0.00002000001, 0),
        ([1, -0.5, 0.002, "1024.10000001", 512], 0, 0.10000001),
        ([1.000012, -0.499984, 0.002015, 1024.08, 512.08], 0.000025, math.hypot(0.08, 0.08)),
    ],
)
def test_units_origin_and_euclidean_drift(files, values, world, screen):
    rows = list(_rows())
    _write(files[0], rows)
    rows[8 * (96 + 39)][5:] = values
    _write(files[1], rows)
    result = check("Forge", *files)
    assert result["passed"] is False
    assert result["world_m"] == pytest.approx(world)
    assert result["screen_px"] == pytest.approx(screen)


@pytest.mark.parametrize(
    "before,after,passed",
    [
        ([0, 0], [2e-5, 1e-34], False),
        ([1.2e-5, 1.6e-5], [1e-100, -1e-101], True),
    ],
)
def test_small_components_at_world_limit(files, before, after, passed):
    rows = list(_rows())
    rows[0][5:7] = before
    _write(files[0], rows)
    rows[0][5:7] = after
    _write(files[1], rows)
    assert check("Forge", *files)["passed"] is passed


@pytest.mark.parametrize(
    "index,column,value",
    [
        (0, "edit", "Revision"),
        (8, "frame", 1),
        (36 * 8, "lens", "Lens01"),
        ((96 + 36) * 8, "lens", "Lens02"),
        (0, "part", "Part000"),
        (0, "part", "Part025"),
        (0, "part", "Part1"),
        (0, "vertex", -1),
        (0, "vertex", "3.0"),
        (1, "vertex", 3),  # Repeats the first point
        (0, "u_px", -0.000001),
        (0, "u_px", 1921),
        (0, "v_px", -1),
        (0, "v_px", 1080.0001),
    ],
)
def test_matching_invalid_exports_cannot_pass(files, index, column, value):
    rows = list(_rows())
    rows[index][FIELDS.index(column)] = value
    for path in files:
        _write(path, rows)
    with pytest.raises(ValueError):
        check("Forge", *files)


@pytest.mark.parametrize("value", ["NaN", "-inf", "1e999", "1_0", " 1", "", "1,2", "1\n", "１"])
def test_invalid_observed_number(files, value):
    rows = list(_rows())
    _write(files[0], rows)
    rows[0][5] = value
    _write(files[1], rows)
    with pytest.raises(ValueError):
        check("Forge", *files)


def test_swapped_points_in_one_export(files):
    rows = list(_rows())
    _write(files[0], rows)
    rows[0], rows[1] = rows[1], rows[0]
    _write(files[1], rows)
    with pytest.raises(ValueError, match="identity mismatch"):
        check("Forge", *files)


@pytest.mark.parametrize("change", ["omit", "truncate", "extra", "short", "wide", "blank"])
def test_shared_shape_errors(files, change):
    rows = list(_rows())
    if change == "omit":
        del rows[6]
    elif change == "truncate":
        del rows[-8:]
    elif change == "extra":
        rows.append(rows[-1])
    elif change == "short":
        rows[1].pop()
    elif change == "wide":
        rows[1].append("")
    else:
        rows.append([])
    for path in files:
        _write(path, rows)
    with pytest.raises(ValueError):
        check("Forge", *files)


@pytest.mark.parametrize("bad", [b"", b"frame,edit", b"\xff,frame", b'"edi"t,frame'])
def test_reject_bad_csv_header(files, bad):
    _write(files[0], _rows())
    files[1].write_bytes(files[0].read_bytes().replace(b"edit,frame", bad, 1))
    with pytest.raises(ValueError):
        check("Forge", *files)


def test_distinct_regular_files_without_links(files):
    ref, obs = files
    _write(ref, _rows())
    obs.hardlink_to(ref)
    link = obs.with_name("link")
    link.symlink_to(obs.parent, target_is_directory=True)
    other = obs.with_name("other.csv")
    _write(other, _rows())
    alias = obs.with_name("alias.csv")
    alias.symlink_to(other)
    for candidate in (ref, obs, alias, link / other.name, other.parent):
        with pytest.raises(ValueError):
            check("Forge", ref, candidate)
    with pytest.raises(ValueError):
        check("Unknown", ref, other)


def test_cli_json_and_exit_codes(files):
    def run(code):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "experiments.studio_exchange.landmarks", "Forge", *files],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == code and not result.stderr
        return json.loads(result.stdout)

    rows = list(_rows())
    for path in files:
        _write(path, rows)
    assert run(0) == {"passed": True, "rows": 1536, "world_m": 0.0, "screen_px": 0.0, "worst": {}}
    rows[0][-1] = 1
    _write(files[1], rows)
    assert run(1)["screen_px"] == 511
    _write(files[1], rows[:-1])
    assert run(2)["error"]
