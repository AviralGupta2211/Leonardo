"""Check relationships in the published measurements. This does not reopen private media."""

import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median


def need(test, label):
    if not test:
        raise ValueError(label)


def digest(value):
    need(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value), "digest")


def screenings(data):
    fmt = data["format"]
    need(
        fmt
        == {
            "width": 1920,
            "height": 1080,
            "fps": 24,
            "frames": 360,
            "sample_rate": 48000,
            "channel_samples": 720000,
            "tiles_per_frame": 144,
        },
        "format",
    )
    versions = data["versions"]
    names = ["Cut", "Revision", "Directed", "Candidate", "Follow", "Polish"]
    need([v["version"] for v in versions] == names, "missing version")
    for i, row in enumerate(versions):
        expected = [1, (61, 65)[i], 133, 205, 277] if i < 2 else [1, 61, 130, 208, 277]
        need(row["starts"] == expected and row["exact_repeats"] == 0, "cut or repeated frame")
        for field in ("record", "delivery", "lossless", "pcm"):
            digest(row[field])
        need(
            0 <= row["editor_peak"] <= 1 and row["mix_peak"] == 0 and 0 <= row["padding"] < 1024,
            "timeline",
        )
        need(
            len(row["tracked_fraction_by_shot"]) == 5
            and all(0 < f <= 1 for f in row["tracked_fraction_by_shot"]),
            "motion coverage",
        )
        need(set(row["files"]) == {"Iris.mp4", "Master.mov"}, "missing movie")
        for name, film in row["files"].items():
            digest(film["sha256"])
            need(film["bytes"] > 0 and 1 <= film["worst_frame"] <= 360, "movie data")
            need(0 < film["min_y_db"] <= film["median_y_db"], "PSNR")
            limit = 2 if name.endswith(".mp4") else 0.75
            need(0 <= film["max_tile"] <= limit, "color")
            need(
                film["max_cue_samples"] == 0
                and abs(film["seat_px"]) <= 4
                and 0 <= film["max_pupil_relative"] <= 0.05,
                "event",
            )
    need(len({r["delivery"] for r in versions}) == 6, "duplicate delivery")
    cut, roll, note, ramp, follow, polish = versions
    need(cut["record"] == roll["record"] and cut["lossless"] != roll["lossless"], "opening")
    edits = data["edits"]
    need(edits["first_changed"] == [61, 62, 63, 64] and edits["first_undo"] == 360, "first undo")
    need(edits["directed_changed"] == [130, 131, 132, 205, 206, 207], "director note")
    need(edits["directed_undo_sha256"] == cut["lossless"], "second undo")
    need(note["lossless"] not in {cut["lossless"], ramp["lossless"]}, "direction")
    need(edits["vs_note_count"] == 38 and edits["vs_original_count"] == 44, "focus edit")
    need(ramp["lossless"] == follow["lossless"] != polish["lossless"], "picture lock")
    need(len({r["pcm"] for r in versions[:4]}) == 1, "original mix")
    need(len({r["pcm"] for r in versions}) == 3, "sound trials")
    need(edits["balanced"]["pcm"] == polish["pcm"], "balanced audio")
    need({160, 168, 176} <= set(edits["relit"]) <= set(range(149, 188)), "light interval")
    recovery = data["recovery"]
    need(
        recovery["full"]
        and recovery["unchanged_files"] == 784
        and recovery["receipts"][0] == cut["record"]
        and recovery["shot"] == 2
        and recovery["new_frame"] == 57
        and 0 <= recovery["peak_delta_codes"] <= 1 / 257,
        "recovery",
    )


def studies(data):
    plates, rig = data["plates"], data["rig"]
    need(sum(s["frames"] for s in plates["shots"]) == plates["plates"] == 392, "plate count")
    need(math.isclose(sum(s["seconds"] for s in plates["shots"]), plates["seconds"]), "time")
    need(rig["misses"] == rig["inner_hits"] == 0 and rig["usd_gauge"]["passed"], "rig")
    pupil = data["pupil"]
    need(
        pupil["model"]["ok"] and not any(pupil["negative_control_passed_as_good"].values()), "pupil"
    )
    for kind in ("pictures", "decoded"):
        takes = data["retime"]["results"]
        first, last = (takes[name][kind] for name in ("Original", "Retimed"))
        need(
            first["above_half_pitch"] > 0
            and last["above_half_pitch"] == 0
            and last["peak_cycles"] < 0.49
            and last["total"] >= 0.95 * first["total"] > 0,
            "grip",
        )
        key = "movie" if kind == "decoded" else kind
        need(data["phase"]["Sleeve"][key]["ambiguous"] == 31, "inconclusive motion")
    need(data["operator"]["passed"] and data["operator"]["min_tracks"] >= 24, "operator")
    long = data["long_shutter"]
    need(not long["met_target"] and long["unreadable"] == [100], "rejected shutter")
    exposure = data["local_exposure"]
    rows = exposure["rows"]
    need([r["frame"] for r in rows] == [78, 86, 93, 103], "exposure frames")
    need(all(r["rows_300_exact"] and r["offset_match"] for r in rows), "protected markings")
    need(all(0 <= r["prediction"] < r["baseline"] for r in rows), "prediction")
    ratios = [r["prediction"] / r["baseline"] for r in rows]
    need(math.isclose(median(ratios), exposure["summary"]["median_mae_ratio"]), "crop error")
    need(
        median(ratios) <= 0.6
        and median(r["fine_ratio"] for r in rows) <= 0.6
        and median(r["broad_ratio"] for r in rows) >= 0.75,
        "band limits",
    )
    method = Path(__file__).resolve().parents[2] / "experiments/iris/sleeve.py"
    need(hashlib.sha256(method.read_bytes()).hexdigest() == exposure["method"], "prediction method")
    light = data["lighting"]
    for name in ("control", "linked"):
        trial = light[name]
        need([s["frame"] for s in trial["rows"]] == [160, 168, 176], "light frames")
        passed = all(
            r["before"] > 0
            and 0 <= r["after"] <= 0.2 * r["before"]
            and 0 <= r["relative_radius_error"] <= 0.03
            and 0.8 <= r["surround_ratio"] <= 1.2
            for r in trial["rows"]
        )
        need(passed == trial["met_target"] == (name == "linked"), "light control")
    need(light["rerendered"] == 39 and light["seconds"] > 0, "lighting work")
    for origin in ("plates", "Iris.mp4", "Master.mov"):
        need(light["pupil"][origin]["ok"], "aperture action")


def check(data):
    need(data["version"] == 1, "report version")
    screenings(data)
    studies(data)


if __name__ == "__main__":
    check(json.loads(Path(__file__).with_name("measurements.json").read_bytes()))
    print("IRIS summary consistent. Six edits and twelve exports. Creative approval remains open.")
