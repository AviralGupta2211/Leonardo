"""Recompute the learned recipe and audit the linked native evidence in host CI."""

import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from leonardo.discovery import bake, load_recipe, verify
from leonardo.reuse import choose_key

ROOT = Path("evidence/07-solstice")


def read(name):
    return json.loads((ROOT / f"{name}.json").read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_published_recipe_still_works():
    programs = load_recipe(read("recipe"))
    report = read("search")
    assert read("replay")["trials"] == report["trials"]
    results = verify(programs)
    for mode in programs:
        assert report["search"][mode]["program"] == read("recipe")["programs"][mode]
        for control, result in results[mode].items():
            assert result["passed"] == report["trials"][mode][control]["passed"]
    _, costs = bake(programs)
    for key, value in costs.items():
        if key != "bake_and_compare_s":
            assert value == pytest.approx(report["animation"][key])


def test_native_outputs_and_cache():
    render = read("render")
    audit = read("audit")
    assert render["frames"] == list(range(1, 97))
    assert audit["frame_count"] == 96
    assert audit["recipe_sha256"] == digest(ROOT / "recipe.json")
    for name in ("render", "verify", "mask", "benchmark"):
        assert audit["reports"][name] == digest(ROOT / f"{name}.json")
    for name in ("frame_0001.png", "frame_0049.png"):
        assert digest(ROOT / name) == audit["samples"][name]
        with Image.open(ROOT / name) as image:
            assert list(image.size) == render["resolution"]
            image.load()
    saved, mask, cache = read("verify"), read("mask"), read("benchmark")
    assert saved["passed"] and mask["passed"] and cache["passed"]
    assert saved["frames_checked"] == mask["frames_checked"] == cache["frames"] == 96
    assert saved["transform_keyframes"] == read("search")["animation"]["sparse_transform_keys"]
    assert saved["max_stroke_error_m"] <= 0.00151 and saved["max_projection_drift_mm"] <= 0.03
    assert mask["minimum_iou"] >= mask["required_iou"] > mask["wrong_lamp"]["iou"]
    assert cache["search"] == choose_key()
    assert cache["identical_repeat"] and not cache["mismatched_frames"]
    assert cache["dense_sha256"] == cache["cached_sha256"]
    assert {1, 21, 22, 49, 50, 76, 77} <= set(cache["traced_frames"])
    assert all(cache["changes_vs_first"].values()) and len(cache["traced_frames"]) < 96
