# Which frames keep the red lens in view?

[Issue #157](https://github.com/AviralGupta2211/Leonardo/issues/157) · Blender 4.5.18 LTS · macOS, M3 Pro

Both [original takes](../79-create/jobs/space-2) pass partial visibility. The first loses most
of the red lens above the image. The second keeps it inside throughout. The images show
frame 96 from the two saved *source programs*. Claude had already changed the shot in take 2.
The new verifier changes neither composition.

| Take 1, lens cropped | Take 2, lens in frame |
|---|---|
| ![Traffic light with red lamp above the frame](take-1.png) | ![Entire traffic light and hydrant](take-2.png) |

## What changed

An explicit `framed` rule on the red lens was already sufficient for these two takes on
[5b88567](https://github.com/AviralGupta2211/Leonardo/commit/5b885675650f2a64b894f4dec60558b4a1c29943).
They are controls for the new checks. The first take has 6.2% of the evaluated lens vertices
inside on frame 1. This percentage describes vertices, not visible screen area.

| Regression group | Base failures | Candidate failures |
|---|---:|---:|
| One cropped vertex among 4,096 | 1 / 1 | 0 / 1 |
| Visible or framed for only one frame, or missing on only one frame | 4 / 4 | 0 / 4 |
| Glass and a nearby opaque screen | 1 / 1 | 0 / 1 |
| Start-only framing and a later advisory warning | 1 / 1 | 0 / 1 |
| Near and far clipping, off-axis depth | 5 / 5 | 0 / 5 |
| Orthographic origins and closely spaced surfaces | 2 / 2 | 0 / 2 |
| Intentional close-up, moving dense panel and inconclusive bounds | 0 / 2 | 0 / 2 |

The candidate checks every required integer frame until a counterexample or witness settles the
answer. Whole-frame inclusion can be proved by the eight corners of a valid evaluated box inside
a convex frustum. An outside corner alone cannot reject an object. Ambiguous cases fall back to
the evaluated vertices. Ray tests start at the near plane and use parallel origins for orthographic
cameras. The current visibility test still samples faces and screen rays, with an approximate
glass rule. Advisory warnings sample three frames. This is a development check for perspective
and orthographic cameras. It does not validate subframes, hair, panoramas or creative quality.

## Cost and preserved pixels

| Local measure process including Blender startup | [Base](base.json) | [Candidate](fixed.json) |
|---|---:|---:|
| Take 1 | 1.957 s | 3.283 s |
| Take 2 | 2.114 s | 2.859 s |

One observation per take on a shared machine, with other tests running. These are diagnostic
costs. Both timelines have 96 frames. All eight decoded RGB probe hashes at frames 1, 32, 64
and 96 matched between revisions. PNG metadata is excluded. The two published frames omit
machine-specific metadata and have the same decoded RGB as the saved probes.

## Reproduction

Use an isolated Python 3.11 environment with the project dependencies, pytest and
`bpy==4.5.18` as in the Blender CI job. Run from the candidate repository root. The saved
programs are pinned by digest. Each run creates a fresh folder with the editable Blender scenes.

```sh
export LEONARDO_BPY_PYTHON="$(command -v python)"
git worktree add --detach ../framing-base 5b885675650f2a64b894f4dec60558b4a1c29943
PYTHONPATH=../framing-base/src python evidence/157-framing/replay.py output/framing-before
PYTHONPATH=src python evidence/157-framing/replay.py output/framing-after
PYTHONPATH=src python -m pytest -q tests/test_create_*.py
```

On the Mac, the replay used `--blender /path/to/Blender` and tests used the equivalent native
Blender command with factory startup and automatic script execution disabled. The complete
candidate creation suite passed 91 cases. To run only the 16 added tests against the base,
use the following from the candidate checkout. Expect 14 failures and two passes.

```sh
cases="$(mktemp -d)"
awk '/^SCENE = / {hide=1} /^FRAMING_SCENE = / {hide=0} !hide' \
  tests/test_create_blender.py > "$cases/test_base.py"
PYTHONPATH=../framing-base/src python -m pytest -q "$cases/test_base.py"
```

Revert the integration commit to restore the prior measurement logic. Keep production scenes,
source programs and takes unchanged.
