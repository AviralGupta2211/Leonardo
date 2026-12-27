# Can these twelve tools help a production?

Reviewed on 27 December 2026 for [#240](https://github.com/AviralGupta2211/Leonardo/issues/240).
The [original post](https://x.com/mika_systems/status/2136823578846699694) was inaccessible directly.
We used the [copy with the same author and status ID](https://teapawt.net/mika_systems/status/2136823578846699694),
resolved its twelve links in order and checked the projects on GitHub.
Each project link below freezes the source revision. A development branch can be ahead of a release.

**Leave all twelve installations out of Leonardo.** Two ideas merit an immediate, reversible test
with existing tools. Use a short public-domain camera sample and export our own animated scene
through Blender's built-in USD support. See the [production plan](../../docs/PRODUCTION_READINESS.md)
and [separate film exercise](https://github.com/AviralGupta2211/Leonardo/issues/241).

| Post | Pinned project | Decision | OSV matched / queried |
|---|---|---|---:|
| 1 | [MCP for Blender](https://github.com/ahujasid/mcp-for-blender/tree/ed60f22a78d1a30e57178622092dcb6bda0fa9e6) | Decline the live bridge | 8 / 35 |
| 2 | [OpenUSD](https://github.com/PixarAnimationStudios/OpenUSD/tree/c90657089762f2031ee24a0f253b545c18c53840) | Try self-authored USDA only | — |
| 3 | [Infinigen](https://github.com/princeton-vl/infinigen/tree/3a33ea7191a9cece395eb572ee6136643b3c2a80) | Defer generation | 5 / 159 |
| 4 | [BlenderGIS](https://github.com/domlysz/BlenderGIS/tree/2add45ffec547f419cc77563a7fe976fd6c8f0c4) | Decline activation | — |
| 5 | [MoGe](https://github.com/microsoft/MoGe/tree/7ff472ddecc2f05fa2efc5396337b3e0de5f7247) | Defer photo depth | 17 / 151 |
| 6 | [Camera Shakify](https://github.com/EatTheFuture/camera_shakify/tree/a59d9f91dd899dd5e8539dec1e7d5d2c69516920) | Try numeric motion only | — |
| 7 | [Gaffer](https://github.com/gregzaal/Gaffer/tree/f6633b80e9263607c358a11ae0531c02cc073c6f) | Decline activation | — |
| 8 | [SAM 3D Objects](https://github.com/facebookresearch/sam-3d-objects/tree/f91db411c50efee93d8db7aeb323885650f6f722) | Defer object recovery | 15 / 90 |
| 9 | [MPFB2](https://github.com/makehumancommunity/mpfb2/tree/30c159e4632ce72a6c0c6ec9650987cf432608cc) | Test a rig later | 0 / 1 (dev) |
| 10 | [FreeMoCap](https://github.com/freemocap/freemocap/tree/18901a2f4a1007aee25184de8ba37e7c535356b3) | Defer capture | 82 / 1,830 |
| 11 | [MMAudio](https://github.com/hkchengrex/MMAudio/tree/974010a026c731054592d8f777218bd9d85a6c24) | Exclude stock weights | — |
| 12 | [HyperFrames](https://github.com/heygen-com/hyperframes/tree/afa289a529646452fb9b69e71abe132c6bcf5f24) | Test local titles later | 17 / 1,050 |

A dash means no comparable exact public package keys in the selected inputs. A zero in the
MPFB2 row covers a single development dependency. Neither result clears the runtime.

## What matters at each boundary

1. **MCP for Blender.** The [socket](https://github.com/ahujasid/mcp-for-blender/blob/ed60f22a78d1a30e57178622092dcb6bda0fa9e6/README.md#L418-L428) accepts unauthenticated commands
   capable of running Python in Blender. A server-side check cannot protect every route to that socket.
   Version 2.7.0 is newer than the [historical write-path issue](https://github.com/advisories/GHSA-4h8q-hh2j-755w).
   Its lock includes Starlette 0.46.0 in a [published range](https://github.com/advisories/GHSA-2c2j-9gv5-cj73).
   We did not establish multipart HTTP exposure through stdio. Minimal [usage reporting](https://github.com/ahujasid/mcp-for-blender/blob/ed60f22a78d1a30e57178622092dcb6bda0fa9e6/README.md#L956-L968)
   defaults on. Opting into content collection grants [lasting training rights](https://github.com/ahujasid/mcp-for-blender/blob/ed60f22a78d1a30e57178622092dcb6bda0fa9e6/TERMS_AND_CONDITIONS.md#L116-L140).
   GPL-3.0-or-later code. Prefer reviewed, fixed Blender jobs with no listener or cloud uploads.
2. **OpenUSD.** The pinned [development version](https://github.com/PixarAnimationStudios/OpenUSD/blob/c90657089762f2031ee24a0f253b545c18c53840/cmake/defaults/Version.cmake#L11-L16) is 27.02.
   All 13 [repository notices](https://github.com/PixarAnimationStudios/OpenUSD/security/advisories)
   were here. Examples include [USDC resource exhaustion](https://github.com/PixarAnimationStudios/OpenUSD/security/advisories/GHSA-8878-wr6v-j5cm)
   and a [usdview fix at 26.11](https://github.com/PixarAnimationStudios/OpenUSD/security/advisories/GHSA-qgc5-vc49-x7jw).
   Blender 4.5.18 reports USD 0.25.2. Backports and affected viewer paths remain unverified.
   The [plug-in loader](https://github.com/PixarAnimationStudios/OpenUSD/blob/c90657089762f2031ee24a0f253b545c18c53840/pxr/base/plug/plugin.cpp#L216-L246) and external references
   expand trust. Avoid third-party stages and extra builds. Keep the original .blend and test only
   same-run, self-authored, reference-free ASCII. [Tomorrow Open Source Technology License 1.0](https://github.com/PixarAnimationStudios/OpenUSD/blob/c90657089762f2031ee24a0f253b545c18c53840/LICENSE.txt#L1-L12)
   covers the code. Asset rights travel separately.
3. **Infinigen.** Its [bpy 4.2.0 pin](https://github.com/princeton-vl/infinigen/blob/3a33ea7191a9cece395eb572ee6136643b3c2a80/pyproject.toml#L21-L41) conflicts with this Blender.
   The [legacy path](https://github.com/princeton-vl/infinigen/blob/3a33ea7191a9cece395eb572ee6136643b3c2a80/src/infinigen/core/execute_tasks.py#L230-L277) can enable drivers
   and unpickle terrain data. Do not accept scene caches or enable remote jobs. BSD-3-Clause core,
   separate component and [asset conditions](https://github.com/princeton-vl/infinigen/blob/3a33ea7191a9cece395eb572ee6136643b3c2a80/docs/source/StaticAssets.md#L198-L210) including
   a noncommercial example. Revisit one procedurally generated prop in a separate patched environment.
4. **BlenderGIS.** [Initialization](https://github.com/domlysz/BlenderGIS/blob/2add45ffec547f419cc77563a7fe976fd6c8f0c4/__init__.py#L102-L137) can replace the process-wide
   TLS verification context. The [native image library](https://github.com/domlysz/BlenderGIS/blob/2add45ffec547f419cc77563a7fe976fd6c8f0c4/core/lib/imageio/plugins/_freeimage.py#L31-L59)
   and [location queries](https://github.com/domlysz/BlenderGIS/blob/2add45ffec547f419cc77563a7fe976fd6c8f0c4/operators/io_get_dem.py#L104-L132) add binary provenance and
   coordinate, credential and log risks. GPL code grants no map rights. Use a cleared local height
   field until verification, offline operation and source terms are established.
5. **MoGe.** This estimates geometry from pictures. It cannot infer the unseen world reliably
   enough to certify a moving camera. [MoGe-3 excludes macOS](https://github.com/microsoft/MoGe/blob/7ff472ddecc2f05fa2efc5396337b3e0de5f7247/README.md#L51-L54).
   [Checkpoint loading](https://github.com/microsoft/MoGe/blob/7ff472ddecc2f05fa2efc5396337b3e0de5f7247/moge/model/v2.py#L97-L120) needs an independently verified artifact.
   The [MIT and Apache code terms differ from CC BY-NC-SA weights](https://github.com/microsoft/MoGe/blob/7ff472ddecc2f05fa2efc5396337b3e0de5f7247/README.md#L328-L332).
   Keep depth work on measured or synthetic scenes here.
6. **Camera Shakify.** The [farm helper](https://github.com/EatTheFuture/camera_shakify/blob/a59d9f91dd899dd5e8539dec1e7d5d2c69516920/farm_script.py#L75-L89) marks embedded text for
   auto-execution. Skip all GPL add-on code. The [data dedication](https://github.com/EatTheFuture/camera_shakify/blob/a59d9f91dd899dd5e8539dec1e7d5d2c69516920/LICENSE_DATA.md#L1-L5)
   separately covers [The Closeup](https://github.com/EatTheFuture/camera_shakify/blob/a59d9f91dd899dd5e8539dec1e7d5d2c69516920/shake_data.py#L11-L18) under CC0. We checked six literal
   channels, consecutive indices −1 through 437, six decimal places, finite magnitudes below 0.1
   and 24 fps without evaluating the module. Test 80 samples on a separate, mutable camera transform.
   Compare zero gain, limited gain and removal on the same dolly.
7. **Gaffer.** The [updater](https://github.com/gregzaal/Gaffer/blob/f6633b80e9263607c358a11ae0531c02cc073c6f/addon_updater.py#L776-L798) uses an unverified HTTPS context.
   [Metadata retrieval](https://github.com/gregzaal/Gaffer/blob/f6633b80e9263607c358a11ae0531c02cc073c6f/functions.py#L2119-L2199) and optional [debug uploads](https://github.com/gregzaal/Gaffer/blob/f6633b80e9263607c358a11ae0531c02cc073c6f/functions.py#L130-L145)
   can leave the machine. Keep analytic studio lights and local, cleared HDRIs. The GPL code and
   individual environment maps have different terms.
8. **SAM 3D Objects.** The [setup](https://github.com/facebookresearch/sam-3d-objects/blob/f91db411c50efee93d8db7aeb323885650f6f722/doc/setup.md#L3-L55) expects Linux and an NVIDIA GPU
   with at least 32 GB VRAM. There is [package patching](https://github.com/facebookresearch/sam-3d-objects/blob/f91db411c50efee93d8db7aeb323885650f6f722/patching/hydra#L7-L16) and a
   [pickle-capable checkpoint path](https://github.com/facebookresearch/sam-3d-objects/blob/f91db411c50efee93d8db7aeb323885650f6f722/sam3d_objects/model/io.py#L146-L166). Keep private plates
   out of the demo. Review [SAM's specific license](https://github.com/facebookresearch/sam-3d-objects/blob/f91db411c50efee93d8db7aeb323885650f6f722/LICENSE#L21-L44) and all auxiliary models
   before considering a prop reconstruction trial on other hardware.
9. **MPFB2.** [Mesh caches](https://github.com/makehumancommunity/mpfb2/blob/30c159e4632ce72a6c0c6ec9650987cf432608cc/src/mpfb/entities/meshcrossref.py#L267-L331) allow pickle.
   Use a fresh private cache, no downloaded packs or [MakeHuman discovery](https://github.com/makehumancommunity/mpfb2/blob/30c159e4632ce72a6c0c6ec9650987cf432608cc/src/mpfb/__init__.py#L233-L251).
   [GPL source and CC0 bundled graphics](https://github.com/makehumancommunity/mpfb2/blob/30c159e4632ce72a6c0c6ec9650987cf432608cc/LICENSE.md#L26-L89) make a synthetic rig a promising
   later test. Save a pose, reopen, revise a proportion and check skinning and contacts.
10. **FreeMoCap.** [Telemetry](https://github.com/freemocap/freemocap/blob/18901a2f4a1007aee25184de8ba37e7c535356b3/freemocap/system/telemetry/telemetry_config.py#L25-L38)
    defaults on. The UI lock includes Electron 35.7.5 in a [published range](https://github.com/advisories/GHSA-v93f-fgjr-hjrj).
    Specific exposure is unconfirmed. [Blender export](https://github.com/freemocap/freemocap/blob/18901a2f4a1007aee25184de8ba37e7c535356b3/freemocap/core/blender/export_to_blender.py#L74-L127)
    demands MediaPipe output. Check the detector before capture. Require participant permission,
    local processing, calibration, a supported UI and reviewed weights and exporter. AGPL application
    terms and footage permissions are distinct.
11. **MMAudio.** [Model downloads](https://github.com/hkchengrex/MMAudio/blob/974010a026c731054592d8f777218bd9d85a6c24/mmaudio/utils/download_utils.py#L13-L84) use moving
    targets without independent post-download verification. [MIT code and CC BY-NC checkpoints](https://github.com/hkchengrex/MMAudio/blob/974010a026c731054592d8f777218bd9d85a6c24/README.md#L181-L183)
    present separate decisions. Exclude stock checkpoints from client work. Keep dry, individually
    timed mechanical effects and measure timing after encoding.
12. **HyperFrames.** The [CLI](https://github.com/heygen-com/hyperframes/blob/afa289a529646452fb9b69e71abe132c6bcf5f24/packages/cli/package.json#L1-L118) is 0.10.79, newer than
    the threshold in a [preview isolation report](https://github.com/advisories/GHSA-wqfx-3862-jhhm).
    Treat HTML, scripts, browser downloads and native packages as executable. Optional [source sharing](https://github.com/heygen-com/hyperframes/blob/afa289a529646452fb9b69e71abe132c6bcf5f24/packages/cli/src/commands/share.ts#L64-L71)
    can include ignored files. Apache-2.0 code leaves font, library and imagery terms separate.
    Only consider a pinned, offline browser and an original title after comparing cost and editable
    control with a simple RGBA layer.

## Review method and limits

Before evaluating an integration we inspected the twelve complete Git tree listings, public
repository advisory lists, selected installation, runtime and rights files and dependency
metadata as data. We did not clone or execute any of these projects, enable an extension, open
a supplied scene or acquire weights. Only public ecosystem, package and version fields went to
[OSV querybatch](https://github.com/google/osv.dev/blob/master/docs/api/post-v1-querybatch.md).
No private files, paths or keys were submitted. This was a static screen. It cannot certify a
build, vendor backports, a binary, all transitive dependencies, exploitability, or rights clearance.

The twelve repository lists returned 13 notices, all for OpenUSD. A separate package search
can surface alerts absent from a repository's own list. We read 13 public manifests, including
docs, UI and development locks, at the exact commits in [snapshot.json](snapshot.json).
Of 3,860 entries, 3,812 yielded an exact query before deduplication. We used PyPI registry
entries from uv locks, simple exact requirements, npm registry locks and simple Bun versions.
Excluded paths include alternate indexes, VCS references, non-exact requirements, some build
variants, native libraries and model artifacts. We did not solve platform markers. FreeMoCap's
documentation tree contributes many matches. A project's counts overlap other projects.

**133 of 2,978 distinct ecosystem, name and version keys** returned at least one advisory ID
(48 of 453 PyPI and 85 of 2,525 npm). The 810 key-to-ID associations contain 648 distinct IDs
and may include aliases. None of these counts measures the number of reachable vulnerabilities.
For a future install, freeze the actual target environment, triage advisories on its resolved
dependency graph, verify package and asset provenance separately and test with egress denied.
A new revision requires a new assessment.

## Recheck locally

From the repository root, no package install or network needed for the frozen result.

```sh
python3.11 -B evidence/production-intake/replay.py
```

The verifier reconstructs the ordered query and answer records, checks their frozen digest
and index joins, and recomputes the totals. It detects accidental drift relative to the
reviewed verifier. It cannot authenticate upstream claims or refresh advisories. The snapshot
includes the full commit IDs, repository notices, byte lengths, Git blob IDs, manifest indices,
package keys, matching IDs and OSV modification times. It contains no downloaded source.

For a fresh review, retrieve just the named manifests at those commits. Compare each Git blob
ID and length. Use `extract` in [replay.py](replay.py) to select the exact entries, then follow
`rebuild` to lowercase names and replace runs of dots, underscores or hyphens in PyPI names
with a single hyphen. Deduplicate the keys and query them in lexical order in batches of 250.
Check every response length and page token.
Record the date and deltas separately. The optional `--source` mode is for the original
collection directory described by `rebuild`. That private working directory is unnecessary
for the offline replay and is excluded from this repository.
