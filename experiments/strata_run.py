"""Test four sampling policies on the same native 4 spp full-frame reconstruction worker.

Supply the trusted original build from recon_iv_native, a finish folder and a fresh parent.
Timing folders retain their own shader bytes. The immutable native build stays in place.
"""

import argparse
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from . import recon_iv_filter, recon_iv_run, strata_shader
from .lathe_schema import require
from .recon_iv_plan import FRAMES, SEEDS, SOURCES

POLICY = {
    "default": "original",
    "fast": "original",
    "camera": "camera",
    "camera-fast": "camera",
    "light": "light",
    "light-fast": "light",
    "joint": "joint",
    "joint-fast": "joint",
}
ARMS = {arm: (4 if arm.endswith("fast") else 6, 0) for arm in POLICY}
SELECTED = ",".join(map(str, FRAMES))


def program(parent, policy):
    frozen = (parent / "build" / "fusion.metal").read_bytes()
    return strata_shader.source(frozen, policy) + b"\n" + recon_iv_filter.source()


def location(parent, policy):
    return parent / "programs" / policy / "reconstruct.metal"


@dataclass(frozen=True)
class Trial(recon_iv_run.Trial):
    policy: str = "original"

    def __post_init__(self):
        super().__post_init__()
        require(
            type(self.policy) is str
            and self.policy in strata_shader.POLICIES
            and self.samples == 4
            and self.quality in (4, 6)
            and self.variant == 0
            and self.height == 1080
            and not self.capture
            and (self.scene, self.name) in SOURCES
            and self.seed in SEEDS
            and self.selected == SELECTED,
            "Invalid strata trial",
        )

    def _program(self, parent):
        return location(parent, self.policy)

    def _setup(self, parent, finish):
        # First recheck every original input including the unmodified program.
        data, spec = super()._setup(parent, finish)
        expected = program(parent, self.policy)
        path = self._program(parent)
        require(
            path.is_file() and not path.is_symlink() and path.read_bytes() == expected,
            "Changed sampling policy",
        )
        spec["schema"] = "strata/1"
        spec["code"] = {**spec["code"], path.name: sha256(expected).hexdigest()}
        return data, spec


def panel():
    # Rotate scenes and reverse all assignments on the second seed.
    assignments = []
    for i, arm in enumerate(ARMS):
        pivot = i % len(SOURCES)
        for scene, name in SOURCES[pivot:] + SOURCES[:pivot]:
            assignments.append((arm, scene, name))
    for seed, jobs in zip(SEEDS, (assignments, assignments[::-1]), strict=True):
        for arm, scene, name in jobs:
            yield (
                arm,
                Trial(
                    f"strata-{scene}-{name}-{seed}-{arm}",
                    *ARMS[arm],
                    scene,
                    name,
                    selected=SELECTED,
                    seed=seed,
                    policy=POLICY[arm],
                ),
            )


def prepare(build, finish, parent):
    build = build.resolve(strict=True)
    require(build.is_dir(), "Missing native build")
    parent.mkdir(mode=0o700)
    (parent / "build").symlink_to(build, target_is_directory=True)
    for policy in strata_shader.POLICIES:
        path = location(parent, policy)
        path.parent.mkdir(parents=True)
        with path.open("xb") as stream:
            stream.write(program(parent, policy))
    require(
        location(parent, "original").read_bytes() == (build / "reconstruct.metal").read_bytes(),
        "Different reference program",
    )
    jobs = [t for _, t in panel()]
    require(len({t.tag for t in jobs}) == len(jobs), "Repeated trial")
    for scene, name in SOURCES:
        recon_iv_run.setup(build, finish, scene, name)
    return jobs


def capture(build, finish, parent):
    for trial in prepare(build, finish, parent):
        trial.run(parent, finish)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("build", "finish", "parent"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    capture(args.build, args.finish, args.parent)
