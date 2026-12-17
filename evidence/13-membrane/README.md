# A ball on a deforming support

The [third author's k2 request](../11-drafts/third.json) produced a [rigid-floor draft](../11-drafts/unseen/checks/k2-procedural.json). The brief has since been disclosed. This separate experiment adds a deformable surface and tests its motion. It cannot improve the earlier holdout score.

[Watch the four-second HD result](flex-hd/preview.mp4) or [inspect the first compression](flex-hd/frame_0013.png).

![First compression of the blue fabric](flex-hd/frame_0013.png)

## What the controller chooses

A constrained drop experiment uses an initially flat square, a wooden frame and one rubber sphere. The CLI reads ball, drop, fabric and lateral lighting cues. Ball size and color, fabric color, trajectory family, camera, timing and material style are fixed. Other direction remains unverified, and outputs retain partial status. The controller searches mass, stiffness and damping without model inference or a manual choice. The [search record](flex-hd/solution.json) retains costs for all 45 combinations including 32 infeasible ones.

The reduced dynamics treat the membrane center as a single damped mass with spring tension. The ball falls freely until contact. Contact couples both velocities, and the ball separates when the reaction cannot hold it. Time stepping resolves events inside the display interval. Search favors two visible diminishing rebounds, distinct contact and a quiet final second. Refining the selected trajectory from 8 to 16 and then 32 substeps per frame changed the sampled positions by at most about 0.54 and 0.052 micrometers. This measures numerical agreement within a reduced model. It cannot validate the material law.

For the editable mesh the ball drives two relative shape keys, a rounded logarithmic pocket and radial compression folds. The square boundary remains fixed. The camera looks across the front rail, high enough to show the ball at maximum depression. Reopen the saved project to edit the keys, lights and materials. Changes to simulation coefficients require running the solver again.

## Results

| Run | Samples | Search s | Complete wall s | CPU s | Reopened motion |
|---|---:|---:|---:|---:|---|
| [640 × 360](flex-96/preview.mp4) | 8 | .108 | 71.884 | 73.75 | [Pass](flex-96/check.json) |
| [1280 × 720](flex-hd/preview.mp4) | 16 | .112 | 226.131 | 228.71 | [Pass](flex-hd/check.json) |

Each run produced 96 PNGs, a review movie at 24 fps and an editable Blender scene with no manual edits or retries. Each observer reopened the saved project and measured world-space vertices on every integer frame without importing the solver. Maximum depression was 209.63 mm and the final depression was 32.70 mm. After first contact the two peak separations were 297.03 and 81.12 mm. No sampled vertex penetrated the sphere. Maximum edge displacement was below 0.00004 mm. The camera was fixed with over 11% measured margin. Replaying both records reproduced their numerical audit, hashes, film dimensions, frame counts and original pixel checks.

The ball and center fold are visible at impact, with a dark contact shadow. The textile edges and radiating creases look regular. Coverage tests project sampled points and nominal support corners. They cannot certify point visibility, face interiors, subframe clearance, force accuracy, real-world realism or full creative acceptance. There is no cloth-simulator baseline or compute reduction claim. CPU time includes waited child processes. Total GPU work, memory high-water mark and energy are unknown.

## Run offline

Use the [Studio environment](../08-studio/README.md) and clean engine export at `29cbce0480c475b712de3537a3158752b315dbfc`. With dependencies installed and the network disabled, run the following from its root. Use new output directories. Use CPU where Metal is unavailable and keep timing records separate.

```sh
export PYTHONPATH="$PWD/src"
brief=$(python -c 'import json; print(json.load(open("evidence/11-drafts/third.json"))["k2"])')
leonardo membrane "$brief" --device METAL --width 640 --samples 8 --repairs 0 --out flex-96
leonardo membrane "$brief" --device METAL --width 1280 --samples 16 --repairs 0 --out flex-hd
```

Exit 4 records a technically passing partial draft. Exit 3 flags an unresolved result. Review `report.json` and `take-00/check.json` on each run. A new output directory is required to preserve earlier attempts. Each [manifest](flex-hd/checksums.json) identifies the full sequence and project retained on the render machine. Serialization, Monte Carlo noise and timings may vary.
