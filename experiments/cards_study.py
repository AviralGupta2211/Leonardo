"""Bind local measurements to the exact projects, frame files and verified movies."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import fmean

from . import cards_metrics, take_metrics

PROBE = [1, 48, 96]
FULL = list(range(1, 97))


def require(condition, where):
    if not condition:
        raise ValueError(f"Inconsistent study inputs at {where}")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fold(hashes):
    return hashlib.sha256(b"".join(bytes.fromhex(v) for v in hashes)).hexdigest()


def load(path):
    return json.loads(path.read_text())


def metric(row, a, b, h, full):
    frames = FULL if full else PROBE
    size = [h * 16 // 9, h]
    rows = row["frame_metrics"]
    require(
        row["frame_numbers"] == [r["frame"] for r in rows] == frames
        and row["size"] == size
        and row["temporal_pairs"] == (95 if full else 0)
        and row["png_sha256"] == {"reference": a, "candidate": b},
        "metrics",
    )
    if full:
        rebuilt = take_metrics._summary(rows, size)
        require(
            all(row[k] == v for k, v in rebuilt.items()) and row["scoring"] == "full_pixel_limits",
            "limits",
        )
    else:
        require(row["scoring"] == "unscored_sparse", "diagnostic")
    result = {
        k: v
        for k, v in row.items()
        if k not in ("frame_metrics", "frame_numbers", "png_sha256", "diagnostic_method")
    }
    result.update(
        reference_digest=fold(a),
        candidate_digest=fold(b),
        mean_edge_error_fraction=fmean(r["diagnostic"]["edge_error_fraction"] or 0 for r in rows),
        low_structure_frames=[
            r["frame"] for r in rows if r["min_block_ssim"] < take_metrics._LIMITS["min_ssim"]
        ],
    )
    return result


def relative(controls, candidate, checks):
    if len(controls) != 2 or len(checks) != 3:
        raise ValueError("need the two controls and three comparisons")
    if not all(d["passed"] and d["protocol_passed"] and d["temporal_pairs"] == 95 for d in checks):
        return None
    fastest = min(d["process_wall_s"] for d in controls)
    return fastest / candidate["wall_s_with_hashes"]


class Study:
    def __init__(self, root):
        self.root = root
        self.png = {}
        self.sources = {
            key: sha(Path(__file__).parent / "cards" / f"{key}.json")
            for key in ("transit", "ticket")
        }
        self.projects = {}
        self.controls = {}
        self.analytic = {}
        self.movies = {}
        self.comparisons = {}
        self.gains = {}

    def project(self, key):
        base = self.root / key
        data = load(base / "prepared.json")
        audit = data["audit"]
        # Original timings predate explicit filter and fill fields. Those
        # four projects were reopened again without changing their hashes.
        if "camera_only_fill" not in audit:
            extra = load(base / "rechecked.json")
            require(all(extra[k] == v for k, v in audit.items()), key)
            data["recheck"] = extra
        else:
            extra = audit
        require(
            extra["camera_only_fill"] is key.startswith("only-")
            and extra["unit_box_filter"] is True,
            key,
        )
        require(
            audit["passed"]
            and audit["frames_checked"] == 96
            and audit["source_sha256"] == self.sources[key.removeprefix("only-")]
            and audit["blend_sha256"] == sha(base / "shot.blend"),
            key,
        )
        self.projects[key] = data

    def images(self, key, frames):
        base = self.root / key
        names = [f"frame_{i:04d}.png" for i in frames]
        require(sorted(f.name for f in base.glob("*.png")) == names, key)
        self.png[key] = [sha(base / name) for name in names]
        return load(base / "receipt.json")

    def cycles(self, key, project, h, n, seed=37, probe=True):
        frames = PROBE if probe else FULL
        data = self.images(key, frames)
        require(
            data["frames_digest"] == fold(self.png[key])
            and data["project_sha256"] == self.projects[project]["audit"]["blend_sha256"]
            and (data["height"], data["samples"], data["seed"], data["probe"], data["frame_count"])
            == (h, n, seed, probe, len(frames))
            and data["process_wall_s"] > 0
            and data["moving"],
            key,
        )
        self.controls[key] = data
        return data

    def series(self, key, source, h, probe=False):
        frames = PROBE if probe else FULL
        data = self.images(key, frames)
        bin_name = "series" if key == "t-probe" else "coverage"
        require(
            data["frames"] == frames
            and data["height"] == h
            and data["png_sha256"] == self.png[key]
            and data["source_sha256"] == self.sources[source]
            and data["executable_sha256"] == sha(self.root / bin_name)
            and data["raw_sha256"] == sha(self.root / key / "linear-display.rgb")
            and data["wall_s_with_hashes"] >= data["scene_to_last_png_s"] > 0,
            key,
        )
        data["frames_digest"] = fold(data.pop("png_sha256"))
        data["frame_count"] = len(data.pop("frames"))
        if not probe:
            witness = load(self.root / key / "witness.json")
            require(
                witness["status"] == "pass"
                and witness["frames"] == 96
                and witness["height"] == h
                and witness["scene_sha256"] == data["source_sha256"]
                and witness["raw_sha256"] == data["raw_sha256"]
                and witness["frozen_control"]["detected"],
                "witness",
            )
            data["witness"] = witness
        self.analytic[key] = data
        return data

    def movie(self, key, h):
        base = self.root / f"movie-{key}"
        data = load(base / "receipt.json")
        rgb = data.pop("rgb24_sha256")
        require(
            data.pop("png_sha256") == self.png[key]
            and data["height"] == h
            and data["fps"] == 24
            and data.pop("frames") == FULL
            and len(rgb) == 96
            and data.pop("decoded_rgb24_sha256") == rgb
            and data["movie_sha256"] == sha(base / "movie.mp4"),
            key,
        )
        if key in self.analytic:
            with (self.root / key / "linear-display.rgb").open("rb") as f:
                for digest in rgb:
                    require(
                        hashlib.sha256(f.read(h * 16 // 9 * h * 3)).hexdigest() == digest,
                        "movie and raw",
                    )
                require(not f.read(1), "trailing data")
        data.update(frames_digest=fold(self.png[key]), verified_rgb_digest=fold(rgb))
        self.movies[key] = data

    def measure(self, a, b, h=360, file=None, full=False):
        row = (
            load(self.root / file)
            if file
            else cards_metrics.compare(self.root / a, self.root / b, height=h, frames="1,48,96")
        )
        frames = FULL if full else PROBE

        def ordered(name):
            values = self.png[name]
            return values if len(values) == len(frames) else [values[i - 1] for i in frames]

        result = metric(row, ordered(a), ordered(b), h, full)
        self.comparisons[f"{a} vs {b}"] = result
        return result

    def calibrate(self):
        for name in ("transit", "ticket", "only-transit", "only-ticket"):
            self.project(name)
        for name in ("t-probe", "linear-probe"):
            self.series(name, "transit", 360, True)
        for n in (8, 32, 128, 512):
            for project in ("transit", "only-transit"):
                key = f"{project}-{n}"
                self.cycles(key, project, 360, n)
                self.measure(key, "t-probe")
                if project == "only-transit":
                    self.measure(key, "linear-probe")
        self.series("linear-360", "transit", 360)
        self.series("transit.720", "transit", 720)
        self.series("transit.1080", "transit", 1080)
        self.series("ticket.360", "ticket", 360)
        self.cycles("mid-probe", "only-transit", 720, 256)
        self.measure("mid-probe", "transit.720", 720, "mid-check.json")

    def pair(self, h, n, archive=True):
        pilot = n == 128
        arm = "linear-360" if h == 360 else "transit.1080"
        prefix = "control-128" if pilot else f"transit-{h}-{n}"
        refs = [f"{prefix}-{s}" for s in (37, 193)]
        controls = [
            self.cycles(key, "only-transit", h, n, s, False)
            for key, s in zip(refs, (37, 193), strict=True)
        ]
        file = "seeds128.json" if pilot else f"seeds-{prefix}.json"
        checks = [self.measure(*refs, h, file, True)]
        tag = str(n) if h == 360 else f"{h}-{n}"
        for key, s in zip(refs, (37, 193), strict=True):
            checks.append(self.measure(key, arm, h, f"match-{tag}-{s}.json", True))
        self.gains[prefix] = relative(controls, self.analytic[arm], checks)
        if archive:
            for name in (arm, *refs):
                self.movie(name, h)

    def collect(self):
        self.calibrate()
        self.pair(360, 128, False)
        self.pair(360, 256)
        self.pair(1080, 256)
        self.cycles("edit-probe", "only-ticket", 360, 256)
        self.measure("edit-probe", "ticket.360", 360, "edit-check.json")
        return {
            "project_builds": self.projects,
            "cycles": self.controls,
            "analytic": self.analytic,
            "comparisons": self.comparisons,
            "archives": self.movies,
            "qualified_component_ratio": self.gains,
            "cycles_total_s": sum(r["process_wall_s"] for r in self.controls.values()),
            "cycles_frames": sum(r["frame_count"] for r in self.controls.values()),
            "analytic_total_s": sum(r["wall_s_with_hashes"] for r in self.analytic.values()),
            "movie_total_s": sum(r["timings"]["wall_s"] for r in self.movies.values()),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    study = Study(args.root).collect()
    with args.output.open("x") as f:
        json.dump(study, f, indent=2, allow_nan=False)
        f.write("\n")
