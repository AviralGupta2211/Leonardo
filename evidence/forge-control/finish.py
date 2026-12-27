"""Export a new Forge sequence through Leonardo and validate the decoded edit against a clean build."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import cv2
import foley
import numpy as np
from PIL import Image

if not __debug__:
    raise SystemExit("Run without Python optimization so every verification is active")
CODE, STAGE, PLAN, DEST = [Path(p).resolve() for p in sys.argv[1:]]
sys.path[:0] = [str(CODE / "previs/finish"), str(CODE / "evidence/219-moving-edit")]
import judge
import parts
import polish
import recut
import sound


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pictures(path, count=96, rgb=False):
    track = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v",
        "-show_entries", "stream=width,height,time_base:frame=pts", "-of", "json", str(path)]))
    stream, = track["streams"]
    assert (stream["width"], stream["height"]) == (1920, 1080)
    assert [f["pts"] * Fraction(stream["time_base"]) for f in track["frames"]] == [Fraction(i, 24) for i in range(count)]
    hashes = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0",
                                      "-fps_mode", "passthrough", *(["-pix_fmt", "rgb24"] if rgb else []),
                                      "-f", "framehash", "-hash", "sha256", "-"], text=True)
    frames = [line.split(",")[-1].strip() for line in hashes.splitlines() if line[:1].isdigit()]
    assert len(frames) == len(set(frames)) == count
    return frames


def movie(where):
    file = where / "film.mp4"
    hashes = pictures(file)
    pcm = judge.wave(where / "sound.wav")
    coded = judge.coded_sound(file)
    assert pcm.shape == (192000, 2)
    assert 192000 <= len(coded) < 194048
    pos = 0
    for at, length in judge.sound_clock(file):
        assert pos == at and length > 0
        pos += length
    assert pos == len(coded)
    assert pcm.any() and coded.any()
    return {"frames": hashes, "pcm": hashlib.sha256(pcm.tobytes()).hexdigest(),
            "coded": hashlib.sha256(coded.tobytes()).hexdigest(), "coded_samples": len(coded)}


def inputs(project, takes):
    shots = {"Survey": (1, 39), "Contact": (37, 72), "Drive": (73, 96)}
    manifest = json.loads((project / "frames.json").read_text())
    assert len(manifest["frames"]) == 99 and digest(project / "Forge-Studio.blend") == manifest["identity"]
    takes.mkdir()
    for name, (a, b) in shots.items():
        expected = []
        for i in range(a, b + 1):
            image = f"{name}/{i:04d}.png"
            assert digest(project / image) == manifest["frames"][image]["sha256"]
            with Image.open(project / image) as source:
                assert source.mode == "RGB" and source.size == (1920, 1080)
                expected.append(hashlib.sha256(source.tobytes()).hexdigest())
        target = takes / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-n", "-framerate", "24", "-start_number", str(a),
                        "-i", str(project / name / "%04d.png"), "-frames:v", str(b - a + 1), "-c:v", "libx264rgb",
                        "-qp", "0", "-preset", "ultrafast", "-g", "12", "-bf", "0", str(target)], check=True)
        assert pictures(target, b - a + 1, rgb=True) == expected
    return {p.name: digest(p) for p in sorted(takes.iterdir())}


def check_order(project, file, first_close):
    """Check the final visible sequence against the original PNGs without consulting the plan reader."""
    assert first_close in (37, 40)
    size = (480, 270)

    def luma(image):
        assert image is not None
        reduced = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY)

    source = {}
    for shot in ("Survey", "Contact", "Drive"):
        for path in (project / shot).glob("*.png"):
            source[shot, int(path.stem)] = luma(cv2.imread(str(path)))
    reader = cv2.VideoCapture(str(file))
    errors = []
    try:
        for n in range(1, 97):
            key = ("Survey" if n < first_close else "Contact" if n < 73 else "Drive", n)
            good, image = reader.read()
            assert good
            actual = luma(image)
            distances = {name: float(cv2.absdiff(actual, frame).mean()) for name, frame in source.items()}
            assert min(distances, key=distances.get) == key, f"unexpected shot or frame at {n}"
            predicted = distances.pop(key)
            assert min(distances.values()) > predicted
            errors.append(predicted)
        assert not reader.read()[0]
    finally:
        reader.release()
    return {"unique_nearest_png": len(errors), "largest_mean_luma_difference": round(max(errors), 4),
            "frame_one_based": errors.index(max(errors)) + 1}


def compression_score(reference, delivered):
    """Describe only the luma change due to viewing compression."""
    log = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-xerror", "-i", str(reference), "-i", str(delivered),
         "-lavfi", "psnr=stats_file=-", "-an", "-f", "null", "-"], text=True)
    rows = [dict(s.split(":", 1) for s in line.split()) for line in log.splitlines() if line.startswith("n:")]
    assert [int(r["n"]) for r in rows] == list(range(1, 97))
    scores = [float(r["psnr_y"]) for r in rows]
    def value(db):
        return float(db) if np.isfinite(db) else "identical"

    return {"lowest_y_psnr_db": value(min(scores)), "frame_one_based": scores.index(min(scores)) + 1,
            "median_frame_y_psnr_db": value(np.median(scores))}


def edit():
    DEST.mkdir()
    takes = DEST / "takes"
    original = inputs(STAGE, takes)
    foley.make(PLAN, DEST)
    plan = {"format": "previs-polish/1", "film": "Forge / Contact",
            "size": [1920, 1080], "fps": 24, "crf": 0,
            "look": dict.fromkeys(["grain", "vignette", "bloom", "halation", "soft", "fringe"], 0),
            "pieces": [{"take": name + ".mp4", "frames": total, "from": 0, "view": [[1, 0.5, 0.5]]}
                       for name, total in [("Survey", 36), ("Contact", 36), ("Drive", 24)]],
            "loudness": {"lufs": -19.0, "peak_db": -1.5},
            "sound": [{"file": "Bearings.wav", "gain": -3, "fade": [0.085, 0.22]},
                      {"file": "Mesh.wav", "gain": 0, "fade": [0.065, 0.15]}]}
    recut.write(plan, DEST / "initial.json")
    start = recut.convert(DEST / "initial.json")
    final = recut.roll(start, 1, 3)
    for name, data in [("approved", start), ("later", final), ("view", {**final, "crf": 12})]:
        recut.write(data, DEST / (name + ".json"))
    report = {"frames": 96, "lossless_rgb_inputs": 99, "size": plan["size"], "fps": 24, "audio": "48 kHz stereo, original mechanical foley",
              "master_samples_per_channel": 192000, "inputs_sha256": original, "edits": {}}
    with tempfile.TemporaryDirectory(dir=DEST) as temp:
        work = Path(temp)
        active = work / "active"

        def make(label, file, folder=active, engine=parts.make):
            row = engine(DEST / (file + ".json"), takes, folder, jobs=4, wav=True)
            stats = row.get("reuse")
            counts = {}
            if stats:
                counts = {"made": stats["pictures"]["made"], "coded": stats["coded_again"],
                          "sounds_made": stats["sound"]["made"]}
            report["edits"][label] = counts
            print(label, counts, flush=True)
            return movie(folder)

        approved = make("approved", "approved")
        report["approved_order"] = check_order(STAGE, active / "film.mp4", 37)
        later = make("trim", "later")
        changed = [i for i, (p, q) in enumerate(zip(approved["frames"], later["frames"], strict=True)) if p != q]
        assert changed == [36, 37, 38] and report["edits"]["trim"]["made"] == 3
        assert approved["pcm"] == later["pcm"] and approved["coded"] == later["coded"]
        assert later == make("plain", "later", work / "plain", polish.polish)
        assert approved == make("undo", "approved") and report["edits"]["undo"]["made"] == 0
        assert report["edits"]["undo"]["coded"] == report["edits"]["trim"]["sounds_made"] == 0
        delivery = make("delivery", "view")
        assert delivery == make("fresh_delivery", "view", work / "fresh")
        assert delivery["pcm"] == approved["pcm"] and delivery["coded"] == approved["coded"]
        assert original == {p.name: digest(p) for p in sorted(takes.iterdir())}
        report["order"] = check_order(STAGE, active / "film.mp4", 40)
        report["compression"] = compression_score(work / "plain/film.mp4", active / "film.mp4")
        shutil.copyfile(active / "film.mp4", DEST / "Forge-Contact.mp4")
        shutil.copyfile(active / "sound.wav", DEST / "Mix.wav")
        loud, peak = sound.loudness(sound.read(DEST / "Forge-Contact.mp4"))
        assert -24 <= loud <= -16 and peak <= -1
        assert digest(DEST / "Forge-Contact.mp4") == digest(active / "film.mp4")
        assert digest(DEST / "Mix.wav") == digest(active / "sound.wav")
        report.update(changed_zero_based=changed, clean_lossless_match=True, clean_coded_match=True,
                      undo_exact=True, same_audio=True, lufs=float(loud), peak_db=float(peak),
                      master=later, delivery=delivery)
        (DEST / "checks.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        print("Verified", changed, "LUFS", loud, "peak", peak)


if __name__ == "__main__":
    edit()
