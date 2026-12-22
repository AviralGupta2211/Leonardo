"""CPU visibility and one-frame prediction on an audited Forge hero pair."""

import argparse
import ctypes as ct
import json
import math
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean, median
from time import perf_counter, process_time

from PIL import Image, ImageChops
from PIL import __version__ as pillow_version

from . import alloy_control, forge_design, take_metrics
from .alloy_cycles import digest, write
from .alloy_extract import TRIANGLE
from .lathe_schema import unique

SIZE = (1920, 1080)
REASONS = ("miss", "outside", "object", "material", "depth", "normal", "edge", "risk", "quiet")
ARMS = ("fresh", "hold", "raw", "hold_visible", "visible", "quiet", "feedback")


@dataclass
class Warp:
    color: Image.Image
    reason: Image.Image
    moving: Image.Image
    xy: ct.Array

    def mask(self, first):
        return self.reason.point([255 * (i >= REASONS.index(first)) for i in range(256)])

    def source(self, x, y):
        start = 2 * (y * self.color.width + x)
        return list(self.xy[start : start + 2])


class Raster:
    """Own two native hit buffers. Advance exactly once for each adjacent pose."""

    def __init__(self, library, size, objects, mesh):
        w, h = self.size = size
        if sys.byteorder != "little" or not (2 <= w <= 8192 and 2 <= h <= 8192):
            raise ValueError("Expected little-endian host and supported raster size")
        ends = []
        total = 0
        for obj in objects:
            if obj["offset"] != total or type(obj["count"]) is not int or obj["count"] <= 0:
                raise ValueError("Broken object range")
            total += obj["count"]
            ends.append(total)
        self.count = len(ends)
        if not 1 <= self.count <= 256 or total > 2_000_000 or len(mesh) != total * TRIANGLE.size:
            raise ValueError("Invalid triangle data")
        self.lib = lib = ct.CDLL(str(library.resolve(strict=True)))
        ptr, integer = ct.c_void_p, ct.c_int
        lib.anchor_new.argtypes = [integer, integer, integer, ct.POINTER(integer), ct.c_char_p]
        lib.anchor_new.restype = ptr
        lib.anchor_delete.argtypes = [ptr]
        lib.anchor_delete.restype = None
        lib.anchor_render.argtypes = [ptr, ct.POINTER(ct.c_double)]
        lib.anchor_render.restype = integer
        lib.anchor_warp.argtypes = [ptr, ct.c_char_p, ptr, ptr, ptr, ptr]
        lib.anchor_warp.restype = integer
        self.handle = lib.anchor_new(w, h, self.count, (integer * self.count)(*ends), mesh)
        if not self.handle:
            raise MemoryError("Native raster allocation failed")
        self.frame = None
        self.ready = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.handle:
            self.lib.anchor_delete(self.handle)
            self.handle = None

    def advance(self, frame):
        number = frame["frame"]
        if not self.handle or (self.frame is not None and number != self.frame + 1):
            raise ValueError("Expected adjacent frames on an open raster")
        camera, poses = frame["camera"], frame["transforms"]
        if (
            len(camera) != 16
            or not 0.001 < camera[3] < 10
            or len(poses) != self.count
            or any(len(pose) != 12 for pose in poses)
        ):
            raise ValueError("Invalid camera or instance count")
        values = [*camera, *(v for pose in poses for v in pose)]
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Nonfinite transform")
        if not self.lib.anchor_render(self.handle, (ct.c_double * len(values))(*values)):
            raise MemoryError("Render failed")
        self.ready = self.frame is not None
        self.frame = number

    def warp(self, prior):
        if not self.ready or not self.handle or prior.size != self.size or prior.mode != "RGB":
            raise ValueError("Expected two poses and a matching RGB history")
        n = math.prod(self.size)
        rgb = (ct.c_ubyte * (3 * n))()
        reason, motion = (ct.c_ubyte * n)(), (ct.c_ubyte * n)()
        xy = (ct.c_float * (2 * n))()
        if not self.lib.anchor_warp(self.handle, prior.tobytes(), rgb, reason, motion, xy):
            raise MemoryError("Warp failed")
        return Warp(
            Image.frombytes("RGB", self.size, bytes(rgb)),
            Image.frombytes("L", self.size, bytes(reason)),
            Image.frombytes("L", self.size, bytes(motion)).point([0] + [255] * 255),
            xy,
        )


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def inputs(root, shot):
    """Bind the two independent products to the same reopened Blender project."""
    design, export, cycles = root / "design", root / f"export{shot}", root / f"cycles{shot}"
    source = alloy_control.inputs(design, shot)
    receipt = read(design / f"{shot}-receipt.json")
    plan = forge_design.read_plan((design / f"{shot}.json").read_bytes())
    if (
        receipt["preset"] != "hero"
        or receipt["shot"] != shot
        or plan["goal"]["direction"] != forge_design.SHOTS[shot]
    ):
        raise ValueError("Wrong Forge layout")
    scene_path, triangles = export / "scene.json", export / "tri.bin"
    for path in (scene_path, triangles, design / f"{shot}.blend", design / f"{shot}.json"):
        if digest(path) != receipt["sha256"][str(path.relative_to(root))]:
            raise ValueError("Mismatched Forge export or project")
    scene = read(scene_path)
    count = forge_design.validate_export(scene, triangles, source["project"], plan, "hero")
    result_path = cycles / "result.json"
    result = read(result_path)
    expected = dict(
        source,
        frames=list(range(1, 97)),
        size=list(SIZE),
        backend="cycles",
        pixel_filter_type="BOX",
        camera="Track",
        samples=8,
        adaptive=0.05,
        denoise=True,
        seed=37,
        use_animated_seed=False,
        view="AgX",
        look=alloy_control.LOOK,
    )
    if (
        any(result[k] != v for k, v in expected.items())
        or [row["frame"] for row in result["writes"]] != expected["frames"]
    ):
        raise ValueError("Wrong reference project, timeline or render settings")
    bindings = dict(
        source,
        triangles=count,
        mesh_sha256=scene["triangles"],
        export_sha256=digest(scene_path),
        reference_receipt_sha256=digest(result_path),
        reference_render_wall_s=result["wall_s"],
    )
    return scene, triangles.read_bytes(), result["writes"], bindings


def reference(root, shot, record):
    path = root / f"cycles{shot}" / f"frame_{record['frame']:04d}.png"
    if digest(path) != record["sha256"]:
        raise ValueError("Reference hash mismatch")
    return take_metrics._read(path, SIZE)


@contextmanager
def clock(row, phase):
    start, cpu = perf_counter(), process_time()
    yield
    row[phase] = {"wall_s": perf_counter() - start, "cpu_s": process_time() - cpu}


def predict(engine, prior):
    """Freeze colors and masks before opening the next reference image."""
    warp = engine.warp(prior)
    visible = warp.mask("risk")
    return warp, {
        "hold": (prior, Image.new("L", prior.size, 255)),
        "raw": (warp.color, warp.mask("object")),
        "hold_visible": (prior, visible),
        "visible": (warp.color, visible),
        "quiet": (warp.color, warp.mask("quiet")),
    }


def score(frame, truth, predictions, residuals, rows, moving):
    """Use exact fresh RGB on misses. Report conditional error separately."""
    zero = Image.new("L", truth.size)
    feedback = None
    for arm in ARMS:
        color, mask = predictions[arm] if predictions and arm != "fresh" else (truth, zero)
        candidate = Image.composite(color, truth, mask) if predictions and arm != "fresh" else truth
        metrics, residuals[arm] = take_metrics._measure(frame, truth, candidate, residuals.get(arm))
        metrics["reused"] = mask.histogram()[255]
        # A single rejected pixel lowers a full 16x16 binary tile below 255.
        metrics["whole_tiles"] = mask.reduce(16).histogram()[255]
        metrics["moving_reused"] = 0
        metrics["moving_error_codes"] = 0
        if moving is not None and metrics["reused"]:
            metrics["moving_reused"] = mask.histogram(mask=moving)[255]
            hist = ImageChops.difference(candidate, truth).histogram(mask=moving)
            metrics["moving_error_codes"] = sum((i % 256) * n for i, n in enumerate(hist))
        rows[arm].append(metrics)
        if arm == "feedback":
            feedback = candidate
    return feedback


def witness(warp, truth, mask, frame):
    """Largest single-channel error inside a stratum, with a replay coordinate."""
    if not mask.getbbox():
        return None
    error = ImageChops.difference(warp.color, truth)
    peak, channel = max(
        (max(i for i, n in enumerate(band.histogram(mask=mask)) if n), k)
        for k, band in enumerate(error.split())
    )
    locations = error.getchannel(channel).point([255 * (i == peak) for i in range(256)])
    valid = ImageChops.darker(mask, locations)
    y = valid.getbbox()[1]
    x = valid.crop((0, y, valid.width, y + 1)).getbbox()[0]
    return {
        "frame": frame,
        "xy": [x, y],
        "source_xy": warp.source(x, y),
        "reason": REASONS[warp.reason.getpixel((x, y))],
        "moving": bool(warp.moving.getpixel((x, y))),
        "predicted": warp.color.getpixel((x, y)),
        "reference": truth.getpixel((x, y)),
        "max_channel_error": peak / 255,
    }


def ratio(total, count):
    return total / count if count else None


def summarize(rows, size, moving_pixels):
    result = take_metrics._summary(rows, size)
    # These are residual diagnostics with ideal fallback, never gate decisions.
    for field in ("passed", "protocol_passed", "frame_metrics", "visual_review_required"):
        result.pop(field)
    reused = sum(row["reused"] for row in rows)
    moving = sum(row["moving_reused"] for row in rows)
    pixels = math.prod(size)
    result.update(
        whole_tile_fraction=sum(row["whole_tiles"] for row in rows)
        / (math.ceil(size[0] / 16) * math.ceil(size[1] / 16) * (len(rows) - 1)),
        transition_coverage=reused / (pixels * (len(rows) - 1)),
        sequence_coverage=reused / (pixels * len(rows)),
        min_transition_coverage=min(row["reused"] for row in rows[1:]) / pixels,
        reused_rgb_mae=ratio(sum(row["rgb_mae"] for row in rows) * pixels, reused),
        moving_coverage=ratio(moving, moving_pixels),
        moving_reused_rgb_mae=ratio(sum(row["moving_error_codes"] for row in rows), moving * 765),
    )
    return result


def evaluate(engine, frames, load):
    prior = feedback = None
    rows = {arm: [] for arm in ARMS}
    residuals, costs, counts, worst = {}, [], [], {}
    moving_pixels = 0
    for pose in frames:
        number = pose["frame"]
        timing = {}
        predictions = {}
        with clock(timing, "raster"):
            engine.advance(pose)
        warp = None
        if prior is not None:
            with clock(timing, "predict"):
                warp, predictions = predict(engine, prior)
            with clock(timing, "feedback_control"):
                predictions["feedback"] = (engine.warp(feedback).color, predictions["visible"][1])
        with clock(timing, "verify_decode"):
            truth = load(number)
        with clock(timing, "score"):
            feedback = score(
                number, truth, predictions, residuals, rows, warp.moving if warp else None
            )
            if warp:
                histogram = warp.reason.histogram()
                moving = warp.moving.histogram()[255]
                moving_pixels += moving
                counts.append(dict(frame=number, moving=moving, **dict(zip(REASONS, histogram))))
                rejected = warp.reason.point([255 * (2 <= i <= 4) for i in range(256)])
                for group, mask in {
                    "visibility_reject": rejected,
                    "visible_moving": ImageChops.darker(warp.moving, predictions["visible"][1]),
                    "quiet": predictions["quiet"][1],
                }.items():
                    item = witness(warp, truth, mask, number)
                    if item and item["max_channel_error"] > worst.get(group, {}).get(
                        "max_channel_error", -1
                    ):
                        worst[group] = item
        costs.append(timing)
        prior = truth
    phases = {}
    for phase in ("raster", "predict", "feedback_control", "verify_decode", "score"):
        times = [r[phase] for r in costs if phase in r]
        wall = [r["wall_s"] for r in times]
        phases[phase] = {
            "calls": len(times),
            "wall_s": sum(wall),
            "cpu_s": sum(r["cpu_s"] for r in times),
            "mean_ms": fmean(wall) * 1000,
            "median_ms": median(wall) * 1000,
            "max_ms": max(wall) * 1000,
        }
    summary = {
        "frames": [frames[0]["frame"], frames[-1]["frame"]],
        "costs": phases,
        "raster_predict_wall_s": phases["raster"]["wall_s"] + phases["predict"]["wall_s"],
        "moving_pixels": moving_pixels,
        "classification": {k: sum(r[k] for r in counts) for k in REASONS},
        "counterexamples": worst,
        "arms": {k: summarize(v, engine.size, moving_pixels) for k, v in rows.items()},
    }
    # These pairs use identical RGB on nested masks. Subtraction isolates
    # the residual avoided by each successive rejection step.
    summary["excluded_rgb_mae"] = {}
    for outer, inner in (("raw", "visible"), ("visible", "quiet")):
        pairs = list(zip(rows[outer], rows[inner], strict=True))
        total = sum(a["rgb_mae"] - b["rgb_mae"] for a, b in pairs) * math.prod(engine.size)
        excluded = sum(a["reused"] - b["reused"] for a, b in pairs)
        summary["excluded_rgb_mae"][f"{outer}_minus_{inner}"] = ratio(total, excluded)
    return summary, {"costs": costs, "counts": counts, "metrics": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hero", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--stop", type=int, default=96)
    args = parser.parse_args()
    if not 1 <= args.start < args.stop <= 96:
        parser.error("Expected two or more consecutive frames within 1..96")
    args.out.mkdir(parents=True)
    report = {
        "scope": "Forge hero Cycles 8 RGB8, exact fallback, diagnostic only",
        "python": sys.version.split()[0],
        "pillow": pillow_version,
        "library_sha256": digest(args.library),
        "sources": {ext: digest(Path(__file__).with_suffix(ext)) for ext in (".py", ".cpp")},
        "shots": {},
    }
    for shot in ("original", "edit"):
        timing = {}
        with clock(timing, "setup"):
            scene, mesh, writes, bindings = inputs(args.hero, shot)
            raster = Raster(args.library, SIZE, scene["objects"], mesh)
        with raster, clock(timing, "evaluation"):
            summary, detail = evaluate(
                raster,
                scene["frames"][args.start - 1 : args.stop],
                lambda n, shot=shot, writes=writes: reference(args.hero, shot, writes[n - 1]),
            )
        summary.update(inputs=bindings, timing=timing)
        path = args.out / f"{shot}.json"
        write(path, detail)
        summary["detail_sha256"] = digest(path)
        report["shots"][shot] = summary
        print(
            shot,
            "raster + prediction seconds",
            round(summary["raster_predict_wall_s"], 3),
            flush=True,
        )
    write(args.out / "summary.json", report)


if __name__ == "__main__":
    main()
