"""Paired native reconstruction screen on a frozen trace at 4 spp. No reference input."""

import argparse
from pathlib import Path

from .lathe_schema import require
from .recon_iv_run import Trial

ARMS = {
    "default": (0, 0),
    "high": (6, 0),
    "balanced": (5, 0),
    "fast": (4, 0),
    "linear": (6, 1),
    "guided": (6, 2),
    "detail": (6, 3),
}
SEEDS = (37, 271)
SOURCES = (("hero", "original"), ("hero", "edit"), ("fill", "edit"))
FRAMES = (1, 47, 48, 49, 58, 59, 68, 69, 96)
PAIRS = ((47, 48), (48, 49), (58, 59), (68, 69))


def panel():
    jobs = []
    for index, arm in enumerate(ARMS):
        order = SOURCES[index % 3 :] + SOURCES[: index % 3]
        jobs.extend((arm, *item) for item in order)
    for seed, ordered in zip(SEEDS, (jobs, jobs[::-1]), strict=True):
        for arm, scene, name in ordered:
            yield (
                arm,
                Trial(
                    f"screen-{scene}-{name}-{seed}-{arm}",
                    *ARMS[arm],
                    scene,
                    name,
                    selected=",".join(map(str, FRAMES)),
                    seed=seed,
                ),
            )


def controls():
    for scene, name, height, selected in (
        ("hero", "original", 360, "1,48"),
        ("fill", "edit", 1080, "58,69"),
    ):
        for arm, config in ARMS.items():
            yield (
                arm,
                Trial(
                    f"raw-{scene}-{arm}",
                    *config,
                    scene,
                    name,
                    height=height,
                    selected=selected,
                    capture=True,
                ),
            )


def capture(parent, finish):
    trials = [*controls(), *panel()]
    require(len({t.tag for _, t in trials}) == len(trials), "Duplicate trial")
    for _, trial in trials:
        p = parent / trial.tag
        require(not p.exists() and not p.is_symlink(), "Existing capture folder")
    for _, trial in trials:
        trial.run(parent, finish)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("finish", type=Path)
    args = parser.parse_args()
    capture(args.parent, args.finish)
