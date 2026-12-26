"""Remove one sampling constraint at a time. Native worker and reconstruction stay fixed."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from . import duet, phase_shader, recon_iv_run, strata_run
from .lathe_schema import require
from .recon_iv_plan import SEEDS, SOURCES

POLICY = {"default": "original", "fast": "original"}
for _name in phase_shader.POLICIES[1:]:
    POLICY.update({_name: _name, _name + "-fast": _name})
ARMS = {arm: (4 if arm.endswith("fast") else 6, 0) for arm in POLICY}

program = duet._bind(strata_run.program, strata_shader=phase_shader)


@dataclass(frozen=True)
class Trial(recon_iv_run.Trial):
    policy: str = "original"

    def __post_init__(self):
        super().__post_init__()
        require(
            type(self.policy) is str
            and self.policy in phase_shader.POLICIES
            and self.samples == 4
            and self.height == 1080
            and self.quality in (4, 6)
            and self.variant == 0
            and not self.capture
            and (self.scene, self.name) in SOURCES
            and self.seed in SEEDS
            and self.selected == strata_run.SELECTED,
            "Wrong phase trial",
        )

    def _program(self, parent):
        return strata_run.location(parent, self.policy)

    def _setup(self, parent, finish):
        data, spec = super()._setup(parent, finish)
        path = self._program(parent)
        expected = program(parent, self.policy)
        require(
            path.is_file() and not path.is_symlink() and path.read_bytes() == expected,
            "Changed phase sampling program",
        )
        spec["schema"] = "phase-sampler/1"
        spec["code"] = {**spec["code"], path.name: sha256(expected).hexdigest()}
        return data, spec


def panel():
    # Preserve #177's order for anchors within each seed, rotating sources by arm.
    assignment = []
    for index, arm in enumerate(ARMS):
        offset = index % len(SOURCES)
        assignment.extend((arm, *s) for s in SOURCES[offset:] + SOURCES[:offset])
    for seed, schedule in zip(SEEDS, (assignment, assignment[::-1]), strict=True):
        for arm, scene, name in schedule:
            yield (
                arm,
                Trial(
                    f"phase-{scene}-{name}-{seed}-{arm}",
                    *ARMS[arm],
                    scene,
                    name,
                    selected=strata_run.SELECTED,
                    seed=seed,
                    policy=POLICY[arm],
                ),
            )


prepare = duet._bind(strata_run.prepare, strata_shader=phase_shader, program=program, panel=panel)


def capture(build, finish, parent):
    # A worker missing the optional sampler hook would ignore the chosen program.
    require(hasattr(recon_iv_run.Trial, "_program"), "Need the #177 worker hook")
    trials = prepare(build, finish, parent)
    require(len(trials) == 60, "Wrong phase panel")
    for trial in trials:
        trial.run(parent, finish)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("build", "finish", "parent"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    capture(args.build, args.finish, args.parent)
