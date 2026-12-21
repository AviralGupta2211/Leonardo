"""Offline clock comparison only. This never certifies the movie or scene.

Use window_run.checked / window_record separately for artifact and quality
checks. A forecast replay checks consistency, not when the forecast was saved.
"""

import hashlib
import json
import math
from pathlib import Path
from statistics import covariance, mean

from . import autofilm as model
from .lathe_schema import require, unique


def _directory(folder, bounds):
    """Normalize a Window arm without opening any movie or image."""
    data = model.read(folder / "result.json")
    raw = (folder / "plan.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == data["plan_sha256"], "Changed plan")
    plan = json.loads(raw, object_pairs_hook=unique)
    expected = model.schedule(data["job"]["mode"], bounds)
    require(model.canonical(plan) == model.canonical(expected), "Changed projection or schedule")
    writes = data["writes"]
    require([w["frame"] for w in writes] == model.JOB["frames"], "Incomplete timeline")
    require(all(0 < w["seconds"] < math.inf for w in writes), "Invalid render duration")
    require(
        all(0 <= w[k] < math.inf for w in writes for k in ("read_s", "finish_s"))
        and sum(w["read_s"] + w["finish_s"] for w in writes) <= data["worker"]["wall_s"],
        "Invalid assembly duration",
    )
    return {
        **data,
        "render_write_s": sum(w["seconds"] for w in writes),
        "rects": [w["rect"] for w in writes],
        "archive": data["sink"],
    }


def _compare(forecast, rows):
    clocks = {}
    source = None
    for row in rows:
        job, settings = row["job"], row["settings"]
        model.validate_profile(job, settings)
        mode = job["mode"]
        plan = model.schedule(mode, forecast["bounds"])
        encoded = (json.dumps(plan, allow_nan=False, indent=2) + "\n").encode()
        require(hashlib.sha256(encoded).hexdigest() == row["plan_sha256"], "Stale plan receipt")
        require(mode not in clocks, "Duplicate mode")
        identity = [job[k] for k in ("shot", "project", "parent", "build_sha256", "scene_sha256")]
        require(all(isinstance(v, str) and v for v in identity), "Missing project identity")
        key = (*identity, settings["meshes"])
        require(source is None or source == key, "Mixed stages")
        source = key
        arm = forecast["arms"][mode]
        fraction = arm["submitted_pixels"] / (1920 * 1080 * 96)
        require(
            model.digest(row["rects"]) == arm["rects_sha256"]
            and row["size_runs"] == arm["size_changes"] + 1
            and row["rect_runs"] == arm["rect_changes"] + 1
            and row["fraction"] == row["planned_fraction"] == fraction,
            "Changed film schedule",
        )
        probe = row["archive"]["probe"]
        require(
            row["sky_rgb"] == model.PROFILE["sky_rgb"]
            and row["trim"] == model.PROFILE["trim"]
            and row["unique_rgb"] == 96
            and [probe["width"], probe["height"]] == model.JOB["size"]
            and probe["avg_frame_rate"] == probe["r_frame_rate"] == "24/1"
            and probe["nb_frames"] == probe["nb_read_frames"] == "96"
            and probe["codec_name"] == "h264"
            and probe["pix_fmt"] == "gbrp",
            "Expected complete Window movie",
        )
        observed = row["wall_s"]
        require(type(observed) in (float, int) and 0 < observed < math.inf, "Bad wall clock")
        archive = row["archive"]
        times = (
            row["driver_cpu_s"],
            row["children_cpu_s"],
            row["prep_s"],
            row["worker"]["wall_s"],
            row["render_write_s"],
            row["plan_s"],
            archive["encode_s"],
            archive["verify_s"],
            archive["wall_s"],
        )
        require(
            all(type(t) in (float, int) and 0 < t < math.inf for t in times)
            and row["plan_s"] + row["render_write_s"] <= row["worker"]["wall_s"]
            and row["worker"]["wall_s"] <= archive["encode_s"]
            and archive["encode_s"] + archive["verify_s"] <= archive["wall_s"]
            and row["prep_s"] + archive["wall_s"] <= observed,
            "Inconsistent saved-scene wall clock",
        )
        predicted = arm["predicted_wall_s"]
        clocks[mode] = {
            "predicted_wall_s": predicted,
            "observed_wall_s": observed,
            "observed_minus_predicted_s": round(observed - predicted, 6),
        }
    require(set(clocks) - {"native"}, "Need a cropped arm to match projected bounds")
    selected = forecast["selected"]
    saving = None
    if "native" in clocks and selected in clocks:
        saving = clocks["native"]["observed_wall_s"] - clocks[selected]["observed_wall_s"]
    return {
        "model": forecast["model"],
        "forecast_sha256": model.digest(forecast),
        "shot": source[0],
        "project": source[1],
        "selected": selected,
        "predicted_saving_s": forecast["predicted_saving_s"],
        "observed_saving_s": saving,
        "clocks": clocks,
        "quality_assessed": False,
    }


def _film(forecast, shot):
    require(model.digest(shot["bounds"]) == forecast["bounds_sha256"], "Changed projected bounds")
    rows = ({**r, "settings": shot["settings"]} for r in shot["arms"])
    return _compare(forecast, rows)


def report(forecast, sources, shot=None):
    """Replay before opening observations. A native-only plan has null bounds."""
    replay = model.replay(forecast, forecast["bounds"])
    if shot is not None:
        require(len(sources) == 1, "Expected one film.json")
        return _film(replay, model.read(sources[0])[shot])
    return _compare(replay, (_directory(path, replay["bounds"]) for path in sources))


def calibration():
    """Reproduce frozen coefficients from exactly the ten GEAR receipts."""
    raw = (Path(__file__).resolve().parents[1] / "evidence/56-window/film.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == model.TRAINING_SHA256, "Changed training evidence")
    film = json.loads(raw, object_pairs_hook=unique)
    comparisons = {}
    mp, changes, wall = [], [], []
    for name in ("original", "edit"):
        shot = film[name]
        forecast = model.predict(shot["bounds"], validated_window=True)
        comparisons[name] = _film(forecast, shot)
        for mode in model.MODES:
            arm = forecast["arms"][mode]
            mp.append(arm["submitted_pixels"] / 1e6)
            changes.append(arm["size_changes"])
            wall.append(comparisons[name]["clocks"][mode]["observed_wall_s"])

    # Two centered normal equations, with one common intercept for the take.
    xx, xy, yy = covariance(mp, mp), covariance(mp, changes), covariance(changes, changes)
    xw, yw = covariance(mp, wall), covariance(changes, wall)
    det = xx * yy - xy * xy
    per_mp = (xw * yy - yw * xy) / det
    per_change = (yw * xx - xw * xy) / det
    base = mean(wall) - per_mp * mean(mp) - per_change * mean(changes)
    fitted = [round(v, 9) for v in (base, per_mp, per_change)]
    require(fitted == [model.BASE_S, model.PER_MP_S, model.PER_CHANGE_S], "Changed fit")
    return {
        "training_sha256": model.TRAINING_SHA256,
        "base_s": fitted[0],
        "per_mp_s": fitted[1],
        "per_change_s": fitted[2],
        "in_sample": comparisons,
    }
