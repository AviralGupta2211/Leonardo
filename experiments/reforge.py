"""Prospective Rapid windows and a benchmark-only Direct escalation oracle."""

from hashlib import sha256
from time import perf_counter

from PIL import ImageChops, ImageFilter

from . import rescue_metric, take_metrics
from .interval_plan import area, dimensions
from .lathe_schema import require

FRAMES = (47, 48, 49)
SIZE = (1920, 1080)
FULL = (0, 0, *SIZE)
BLOCK = take_metrics._BLOCK
PAD = 32


def plan(image, neighbor):
    """Highest summed motion plus high-frequency luma over a 24 by 16 block window."""
    require(
        image.size == neighbor.size == SIZE and image.mode == neighbor.mode == "RGB",
        "Expected full HD RGB previews",
    )
    luma = image.convert("L")
    motion = ImageChops.difference(luma, neighbor.convert("L"))
    detail = ImageChops.difference(luma, luma.filter(ImageFilter.BoxBlur(2)))
    grid = ImageChops.add(motion, detail).reduce(BLOCK)
    # Summed area table. Ties stay at the first position in scan order.
    sums = [[0] * (grid.width + 1)]
    best = -1
    for y in range(1, grid.height + 1):
        row = [0]
        sums.append(row)
        for x in range(1, grid.width + 1):
            row.append(
                grid.getpixel((x - 1, y - 1)) + row[-1] + sums[y - 1][x] - sums[y - 1][x - 1]
            )
            if x >= 24 and y >= 16:
                score = row[x] - row[x - 24] - sums[y - 16][x] + sums[y - 16][x - 24]
                if score > best:
                    best = score
                    left, top = (x - 24) * BLOCK, (y - 16) * BLOCK
    w, h = SIZE
    right, bottom = left + 24 * BLOCK, min(h, top + 16 * BLOCK)
    core = [left, top, right, bottom]
    border = [max(0, left - PAD), max(0, top - PAD), min(w, right + PAD), min(h, bottom + PAD)]
    return {
        "core": core,
        "border": border,
        "stress": best,
        "core_fraction": area(core) / area(FULL),
        "render_fraction": area(border) / area(FULL),
    }


def compose(candidate, tile, region):
    x, y, u, v = region["core"]
    a, b, c, d = region["border"]
    require(
        0 <= a <= x < u <= c <= candidate.width
        and 0 <= b <= y < v <= d <= candidate.height
        and tile.size == dimensions(region["border"])
        and tile.mode == candidate.mode == "RGB",
        "Invalid crop geometry or format",
    )
    result = candidate.copy()
    result.paste(tile.crop((x - a, y - b, u - a, v - b)), (x, y))
    return result


def defects(row):
    """Temporal error belongs to the incoming transition, absent on the first probe."""
    limits = take_metrics._LIMITS
    checks = {
        "max_luma_mae": row["luma_mae"],
        "max_rgb_mae": row["rgb_mae"],
        "max_tile_mae": row["max_tile_mae"],
        "max_temporal_mae": row["temporal_mae"],
    }
    failed = [k for k, value in checks.items() if value is not None and value > limits[k]]
    if row["ssim"] < limits["min_ssim"]:
        failed.append("min_ssim")
    if row["min_block_ssim"] < limits["min_ssim"]:
        failed.append("min_block_ssim")
    return failed


def diagnostics(reference, candidate, repaired, core):
    selected = rescue_metric.mask(reference.size, [core])
    floor = take_metrics._LIMITS["min_ssim"]
    before = rescue_metric.scores(reference, candidate)
    after = rescue_metric.scores(reference, repaired)
    hits = [flag and score < floor for flag, score in zip(selected, before, strict=True)]
    total = sum(s < floor for s in before)
    delta = ImageChops.difference(reference, repaired)
    local = delta.crop(core)
    # Report the inner two-pixel rim separately to expose boundary artifacts.
    inner = local.crop((2, 2, local.width - 2, local.height - 2))
    rim_error = take_metrics._sum_codes(local) - take_metrics._sum_codes(inner)
    rim_pixels = area(core) - inner.width * inner.height
    return {
        "failed_preview_blocks": total,
        "covered": sum(hits),
        "recall": sum(hits) / total if total else None,
        "fixed": sum(hit and s >= floor for hit, s in zip(hits, after, strict=True)),
        "failed_after_paste": sum(s < floor for s in after),
        "core_rgb_mae": take_metrics._sum_codes(local) / (area(core) * 3 * 255),
        "core_rim_rgb_mae": rim_error / (rim_pixels * 3 * 255),
        "core_peak_codes": max(hi for _, hi in local.getextrema()),
        "recomposed_peak_codes": max(hi for _, hi in delta.getextrema()),
    }


def evaluate(previews, plans, references, render):
    """Render one frame at a time. Only the selected result advances live history."""
    histories = {}
    rows = {k: [] for k in ("rapid", "crop_only", "selected")}
    attempts = []

    def measure(name, image):
        row, residual = take_metrics._measure(frame, ref, image, histories.get(name))
        histories[name] = residual
        rows[name].append(row)

    for frame in FRAMES:
        preview, region, ref = previews[frame], plans[frame], references[frame]
        tile, crop = render(frame, "crop", region["border"])
        start = perf_counter()
        repaired = compose(preview, tile, region)
        crop["paste_s"] = perf_counter() - start
        start = perf_counter()
        live, residual = take_metrics._measure(frame, ref, repaired, histories.get("selected"))
        failed = defects(live)
        crop.update(metrics=live, defects=failed, oracle_s=perf_counter() - start)
        entry = {"frame": frame, "crop": crop, "fallback": bool(failed)}
        chosen = repaired
        if failed:
            chosen, full = render(frame, "full", FULL)
            start = perf_counter()
            live, residual = take_metrics._measure(frame, ref, chosen, histories.get("selected"))
            full.update(metrics=live, defects=defects(live), oracle_s=perf_counter() - start)
            entry["full"] = full
        rows["selected"].append(live)
        histories["selected"] = residual
        start = perf_counter()
        measure("rapid", preview)
        measure("crop_only", repaired)
        entry.update(
            coverage=diagnostics(ref, preview, repaired, region["core"]),
            composite_rgb=sha256(repaired.tobytes()).hexdigest(),
            selected_rgb=sha256(chosen.tobytes()).hexdigest(),
            analysis_s=perf_counter() - start,
        )
        attempts.append(entry)

    scores = {k: take_metrics._summary(v, SIZE) for k, v in rows.items()}
    require(
        scores["selected"]["passed"]
        == all(not a.get("full", a["crop"])["defects"] for a in attempts),
        "Live decisions disagree with the timeline gates",
    )
    rejected = [a["crop"] for a in attempts if a["fallback"]]
    fulls = [a["full"] for a in attempts if a["fallback"]]
    crops = [a["crop"] for a in attempts]
    costs = {
        "fallback_frames": [a["frame"] for a in attempts if a["fallback"]],
        "total_render_s": sum(a["render_s"] for a in crops + fulls),
        "crop_render_s": sum(a["render_s"] for a in crops),
        "full_render_s": sum(a["render_s"] for a in fulls),
        "discarded_crop_render_s": sum(a["render_s"] for a in rejected),
        "failed_full_render_s": sum(a["render_s"] for a in fulls if a["defects"]),
        "discarded_crop_oracle_s": sum(a["oracle_s"] for a in rejected),
        "discarded_crop_read_paste_s": sum(a["read_s"] + a["paste_s"] for a in rejected),
        "oracle_gate_s": sum(a["oracle_s"] for a in crops + fulls),
        "analysis_s": sum(a["analysis_s"] for a in attempts),
        "rendered_frame_equivalents": sum(p["render_fraction"] for p in plans.values())
        + len(fulls),
    }
    return {"attempts": attempts, "quality": scores, "costs": costs}
