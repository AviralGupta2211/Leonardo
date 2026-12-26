# What the other agent needs to reread

These eight [snapshots](snapshots.json) are observations of public Leonardo work on December 26,
2026. They record branch IDs and owner comment IDs. They omit comment text, local paths,
account data and worker credentials. Live results will change.

| Case | Observation | Decision |
| --- | --- | --- |
| #161 at `403c29b` | Six successes on the observed head. GitHub's recorded PR base lagged the target by changes touching 20 paths. | Refresh both revisions and test with the target. |
| #166 at `fafb8bb` during CI | Six pending checks and a RESULT for an older head. | Ignore the old review. |
| #166 at that head after review | Six successes. Issue #164 now names the current commit. | It remains a draft. Check the review and claim separately. |
| #162 at `28bf15e` | Four successes and matching prior pins. | This branch has no native C++ coverage in its hosted checks. Read the native test evidence. |
| Same #162 with `--seen` | The unchanged status takes 47 bytes of JSON including the newline, down from 562. | Keep the previous context. |

Output size measures what an agent must reread. Each call still makes the GitHub requests.
There is no measured model-token saving or claim that Claude picked up a task. The first two
observations deliberately used earlier review pins. The last three used the then-current pair.

## Review finding and new readings

The sixth pilot reading caught Claude's move to `a67b7c0`. At that time #166 still passed
all six checks on `fafb8bb` and both agents had changed `previs/kit/capture.js`. The source
had to be tested with the newer film.

The six pilot rows predate a correction. They accepted extra text after the SHA in the
commit field. Independent review showed that a Git parent expression could falsely point to
the candidate. The strict version accepts one lowercase full SHA alone on a single commit
line. The two `strict` rows reread #162. The earlier informal RESULT appended a PR number,
so only the owner comment ID appears. The JSON size dropped from 508 bytes to 47 on repeat.
Preserve this distinction when comparing old snapshots. A result note carries no approval.

## Replay

Use the [operator instructions](../../docs/HANDOFF.md#check-a-proposed-change-before-either-agent-starts)
from a trusted full checkout. To reproduce the deterministic offline cases, run

```sh
python -m pytest -q tests/test_branch_diff.py tests/test_brief_read.py tests/test_coordination_*.py
```

The tests exercise local Git histories, pagination, races, stale notes, shared paths, malformed
messages and repeat reads. Exit status zero only means the observation succeeded. To roll back,
revert the brief change and use `coordinate head` and `coordinate inbox` separately.
